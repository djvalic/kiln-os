"""A stand-in TJC screen on a pseudo-terminal, shown in a browser.

usage: python3 -m kiln_screen.emulator [--dc DIR] [--link PATH]
           [--host 127.0.0.1] [--port 8092] [--fw-version 1.2.14]

  --dc DIR       display_connector's folder (display.py, src/): its touch
                 tables give each page its buttons (default: the current
                 folder)
  --link PATH    also make PATH a link to the pseudo-terminal (a fixed
                 name for display_connector.cfg's serial_port)
  --host, --port where the page is served (http://HOST:PORT/)
  --fw-version   what the screen answers for its firmware version
                 (information.lversion.txt); display_connector warns on
                 the screen when it isn't one it knows

Prints the pseudo-terminal's path; point display_connector at it
([general] serial_port in display_connector.cfg). It answers as the
screen does: comok to "connect", 01 to each instruction after bkcmd=3,
70/71 to "get", 66 to "sendme". Clicks in the page are sent back as the
screen's touch events (65 touch, 72 number, 67 touch position). Stop with
Ctrl-C.
"""
import argparse
import os
import signal
import sys
import threading
import tty

from kiln_screen import model as m
from kiln_screen import web


class Panel:
    """The pseudo-terminal end the screen would be."""

    def __init__(self, scr_model, link=None):
        self.model = scr_model
        self.master, self.slave = os.openpty()
        # raw: no echo, no line editing, bytes as they are
        tty.setraw(self.slave)
        self.path = os.ttyname(self.slave)
        self.link = link
        if link:
            if os.path.islink(link):
                os.unlink(link)
            os.symlink(self.path, link)
        self._wlock = threading.Lock()
        self._buf = b""
        self._stop = False
        # The slave stays open here too: without it, reads on the master
        # fail (EIO) whenever display_connector closes its end
        self.thread = threading.Thread(target=self._run, name="tjc-panel",
                                       daemon=True)

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self._stop = True
        for fd in (self.slave, self.master):
            try:
                os.close(fd)
            except OSError:
                pass
        if self.link and os.path.islink(self.link):
            os.unlink(self.link)

    def send(self, data):
        """Bytes from the screen to the host."""
        if not data:
            return
        with self._wlock:
            os.write(self.master, data)

    def _run(self):
        while not self._stop:
            try:
                data = os.read(self.master, 4096)
            except OSError:
                if self._stop:
                    return
                continue
            if not data:
                continue
            self._buf += data
            while True:
                cmd, eol, rest = self._buf.partition(m.EOL)
                if not eol:
                    break
                self._buf = rest
                result = self.model.apply_command(cmd)
                self.send(m.reply_bytes(result, self.model.system["bkcmd"]))
            if len(self._buf) > 65536:  # a host that never sends FF FF FF
                self._buf = b""

    def touch(self, kind, *numbers):
        """A touch from the web page, sent as the screen sends it."""
        if kind == "touch":
            data = m.touch_event(*numbers)
        elif kind == "number":
            data = m.number_event(*numbers)
        else:
            # the screen reports positions only after sendxy=1
            if self.model.system.get("sendxy") != 1:
                return
            data = m.xy_event(numbers[0], numbers[1], True) + \
                m.xy_event(numbers[0], numbers[1], False)
        self.model.panel_bytes(data)
        self.send(data)


def main(argv):
    ap = argparse.ArgumentParser(
        prog="kiln_screen.emulator",
        description="A stand-in TJC screen for display_connector.")
    ap.add_argument("--dc", default=None,
                    help="display_connector's folder (for its touch tables)")
    ap.add_argument("--link", default=None,
                    help="a link to the pseudo-terminal")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8092)
    ap.add_argument("--fw-version", default="1.2.14")
    args = ap.parse_args(argv)
    actions = m.Actions.load(args.dc or os.getcwd())
    scr = m.Model("emulator", actions=actions, fw_version=args.fw_version,
                  touch=True)
    panel = Panel(scr, link=args.link).start()
    server = web.serve(scr, args.host, args.port, on_touch=panel.touch)
    host, port = server.server_address[:2]
    print("pty: %s" % (args.link or panel.path), flush=True)
    print("web: http://%s:%d/" % (host, port), flush=True)
    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *a: done.set())
    try:
        done.wait()
    except KeyboardInterrupt:
        pass
    server.shutdown()
    panel.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
