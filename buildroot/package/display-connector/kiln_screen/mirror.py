"""display_connector with a view-only copy of the screen in a browser.

usage: cd /usr/lib/display_connector && python3 -m kiln_screen.mirror
       (S71neptune-display runs it so with SCREEN_MIRROR=yes; the page is
       at http://127.0.0.1:8092/, nginx's /screen/; KILN_SCREEN_PORT=N
       moves it)

Runs display_connector (its display.py, as "python3 -m display" does)
with two hooks on its serial protocol class, src.tjc.TJCProtocol: every
instruction it writes to the screen and every byte the screen sends back
also go into a Model (model.py), which web.py serves. display_connector
itself is not changed: the hooks call its own methods first-hand and
can't stop them (an error in the model is logged once and ignored).

View only: a touch from the browser is refused (web.py answers 403). The
model can be behind the screen (pages the screen opens by itself are only
seen at its next touch event), and a touch sent for the page the model
shows could start a move or a heater on a page the person at the printer
doesn't see.

What it can't show: the screen's own pictures, labels and buttons (they
are in its firmware), page changes and keyboards the screen handles
without telling the host, and anything it draws by itself (animations,
pressed buttons). Pages are learned from the host's "page" instructions
and from the page id in each touch event.
"""
import os
import runpy
import sys

from kiln_screen import firmware
from kiln_screen import model as m
from kiln_screen import web

_reported = set()


def _once(what, err):
    if what not in _reported:
        _reported.add(what)
        print("kiln_screen mirror: %s: %r (reported once)" % (what, err),
              file=sys.stderr, flush=True)


def install(scr_model, protocol_class):
    """Hook PROTOCOL_CLASS (src.tjc.TJCProtocol) so its write() and
    data_received() also feed SCR_MODEL. Returns the original methods."""
    orig_write = protocol_class.write
    orig_received = protocol_class.data_received

    def write(self, data, eol=True):
        if eol:  # without: a firmware upload's raw blocks
            try:
                scr_model.apply_command(bytes(data))
            except Exception as e:  # never in display_connector's way
                _once("host command", e)
        return orig_write(self, data, eol)

    def data_received(self, data):
        try:
            scr_model.panel_bytes(bytes(data))
        except Exception as e:  # never in display_connector's way
            _once("panel bytes", e)
        return orig_received(self, data)

    protocol_class.write = write
    protocol_class.data_received = data_received
    return orig_write, orig_received


def main():
    port = int(os.environ.get("KILN_SCREEN_PORT", "8092"))
    scr = m.Model("mirror", actions=m.Actions.load(os.getcwd()))
    try:
        web.serve(scr, "127.0.0.1", port)
        print("kiln_screen mirror: view on http://127.0.0.1:%d/" % port,
              file=sys.stderr, flush=True)
    except OSError as e:
        # the screen works without the page
        print("kiln_screen mirror: no web page (port %d: %s)" % (port, e),
              file=sys.stderr, flush=True)
    from src import tjc
    install(scr, tjc.TJCProtocol)
    # the screen's firmware written down, as without the mirror
    firmware.install_default()
    # As "python3 -m display": display.py's module code is the service
    runpy.run_module("display", run_name="__main__", alter_sys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
