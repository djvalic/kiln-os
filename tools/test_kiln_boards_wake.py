#!/usr/bin/env python3
"""kiln-boards-wake (buildroot/board/creator5/kiln-boards-wake), the
Creator 5's small-board waker, against fake boards on ptys: the banner's
timing, acks 0x06 and 0x01, no banner, garbage, an answer that is not one
byte, a board that never acks, a port another program holds, all three
boards at once. Each case checks that HUPCL ends up cleared, that "A" is
never written before a banner (nor more than once per banner), that
nothing else is written to the boot stage, that identify is asked only
where no boot stage is waiting, and how long it took.

With a Klipper checkout's klippy/ as the argument (greenlet, cffi,
pyserial, gcc) it also runs the real identify (klippy's serialhdl, on a
copy) against a fake Klipper application, in a separate process.

usage: python3 tools/test_kiln_boards_wake.py [KLIPPY_DIR]
"""
import contextlib
import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tty
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WAKER = os.path.join(ROOT, "buildroot", "board", "creator5", "kiln-boards-wake",
                     "kiln-boards-wake")


def load():
    loader = importlib.machinery.SourceFileLoader("kiln_boards_wake", WAKER)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


wake = load()
wake.ACK_WAIT = 0.4
wake.APP_START = 0.0

fails = 0
last = ""      # the last run's output and log, shown with a failure


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and last:
        print("     " + last.replace("\n", "\n     "))
    fails += not cond


# Klipper's framing, for the fake application (msgproto.py's format)
def crc16(buf):
    crc = 0xffff
    for data in buf:
        data ^= crc & 0xff
        data ^= (data & 0x0f) << 4
        data &= 0xff
        crc = ((data << 8) | (crc >> 8)) ^ (data >> 4) ^ (data << 3)
        crc &= 0xffff
    return bytes([crc >> 8, crc & 0xff])


def vlq(v):
    out = []
    for shift in (28, 21, 14, 7):
        if v >= (3 << (shift - 2)) or v < -(1 << (shift - 2)):
            out.append(((v >> shift) & 0x7f) | 0x80)
    out.append(v & 0x7f)
    return bytes(out)


def parse_vlq(buf, pos):
    c = buf[pos]
    pos += 1
    v = c & 0x7f
    if (c & 0x60) == 0x60:
        v |= -0x20
    while c & 0x80:
        c = buf[pos]
        pos += 1
        v = (v << 7) | (c & 0x7f)
    return v, pos


DICT = zlib.compress(json.dumps({
    "version": "v0.0-fake", "build_versions": "",
    "commands": {"identify offset=%u count=%c": 1},
    "responses": {"identify_response offset=%u data=%.*s": 0},
    "config": {"MCU": "fake", "CLOCK_FREQ": 72000000, "SERIAL_BAUD": 230400},
}).encode())


# The same with the stock toolhead firmware's probe commands
DICT_FF = zlib.compress(json.dumps({
    "version": "v0.0-fake-ff", "build_versions": "",
    "commands": {"identify offset=%u count=%c": 1,
                 "set_trigger_threshold threshold=%i": 2,
                 "endstop_recover_state oid=%c": 3},
    "responses": {"identify_response offset=%u data=%.*s": 0},
    "config": {"MCU": "fake", "CLOCK_FREQ": 72000000, "SERIAL_BAUD": 230400},
}).encode())


class FakeBoard(threading.Thread):
    """A small board on a pty master: banners from `first` every `period`
    seconds (`banner`, or `garbage` instead), answers each 'A' with the next
    of `replies` (a single byte acks and starts the application, as does a
    longer reply that starts with `ack_first`: the ack and the application's
    first output in one write), and the application answers Klipper's
    identify when `app`."""

    def __init__(self, first=0.2, period=0.5, banner=b"Ready\r\n",
                 replies=(b"\x06",), garbage=None, app=False, running=False,
                 split=False, ack_first=None, dictionary=DICT):
        super().__init__(daemon=True)
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        attrs = termios.tcgetattr(self.slave)
        attrs[2] |= termios.HUPCL          # as a serial port starts
        termios.tcsetattr(self.slave, termios.TCSANOW, attrs)
        self.path = os.ttyname(self.slave)
        self.first, self.period, self.banner = first, period, banner
        self.replies, self.garbage, self.app = list(replies), garbage, app
        self.split, self.ack_first = split, ack_first
        self.state = "app" if running else "boot"
        self.banners = 0
        self.boot_rx = b""        # what the host wrote to the boot stage
        self.a_early = 0          # 'A's before any banner
        self.a_extra = 0          # 'A's with no banner since the last one
        self.a_since_banner = 0
        self.app_rx = b""
        self.identifies = 0
        self.dictionary = dictionary
        self.stop = threading.Event()
        self.t0 = time.monotonic()

    def hupcl(self):
        if self.slave is None:
            return self.hupcl_at_close
        return bool(termios.tcgetattr(self.slave)[2] & termios.HUPCL)

    def send(self, data):
        os.write(self.master, data)

    def run(self):
        nxt = self.t0 + self.first
        pending = b""
        while not self.stop.is_set():
            now = time.monotonic()
            if self.state == "boot" and now >= nxt:
                nxt += self.period
                if self.garbage is not None:
                    self.send(self.garbage)
                elif self.split:
                    self.send(self.banner[:3])
                    time.sleep(0.01)
                    self.send(self.banner[3:])
                else:
                    self.send(self.banner)
                if self.garbage is None:
                    self.banners += 1
                    self.a_since_banner = 0
            r, _, _ = select.select([self.master], [], [], 0.005)
            if not r:
                continue
            try:
                data = os.read(self.master, 256)
            except OSError:
                continue
            if self.state == "boot":
                for c in data:
                    self.boot_rx += bytes([c])
                    if c != ord("A"):
                        continue
                    if not self.banners:
                        self.a_early += 1
                    self.a_since_banner += 1
                    if self.a_since_banner > 1:
                        self.a_extra += 1
                    reply = self.replies.pop(0) if self.replies else None
                    if reply:
                        self.send(reply)
                        if b"Ready" in reply:
                            self.banners += 1
                            self.a_since_banner = 0
                        if len(reply) == 1 or (self.ack_first is not None
                                               and reply[:1] == self.ack_first):
                            self.state = "app"
                continue
            self.app_rx += data
            pending += data
            pending = self.answer(pending)

    def answer(self, buf):
        while b"\x7e" in buf:
            block, buf = buf.split(b"\x7e", 1)
            if not self.app or len(block) < 4 or block[0] != len(block) + 1:
                continue
            seq = block[1] & 0x0f
            payload = block[2:-2]
            pos = 0
            while pos < len(payload):
                msgid, pos = parse_vlq(payload, pos)
                if msgid != 1:
                    break
                offset, pos = parse_vlq(payload, pos)
                count, pos = parse_vlq(payload, pos)
                self.identifies += 1
                chunk = self.dictionary[offset:offset + count]
                msg = vlq(0) + vlq(offset) + bytes([len(chunk)]) + chunk
                head = bytes([len(msg) + 5, 0x10 | ((seq + 1) & 0x0f)]) + msg
                self.send(head + crc16(head) + b"\x7e")
            # then the ack, as Klipper's command_dispatch() ends
            head = bytes([5, 0x10 | ((seq + 1) & 0x0f)])
            self.send(head + crc16(head) + b"\x7e")
        return buf

    def close(self):
        self.stop.set()
        self.join(1)
        self.hupcl_at_close = self.hupcl()
        os.close(self.master)
        os.close(self.slave)
        self.slave = None


class Stub:
    """identify() stand-in: answers per port, records what it was asked."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, port, baud, klippy):
        self.calls.append((port, baud))
        no = (False, "no answer to identify at %d" % baud)
        return self.answers.get(port, no)


def run(argv, stub):
    global last
    wake.identify = stub
    out, err = io.StringIO(), io.StringIO()
    t0 = time.monotonic()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = wake.main(argv + ["-v"])
    last = out.getvalue() + err.getvalue()
    return rc, out.getvalue(), time.monotonic() - t0


def one(board, argv, stub_ok=True, **kw):
    fb = FakeBoard(**kw)
    fb.start()
    stub = Stub({fb.path: (True, "v0.0-fake")} if stub_ok else {})
    rc, out, took = run(["--board", board, "--port", fb.path] + argv, stub)
    fb.close()
    return fb, stub, rc, out, took


def common(name, fb):
    check("%s: HUPCL cleared" % name, not fb.hupcl())
    check("%s: no 'A' before a banner" % name, fb.a_early == 0)
    check("%s: at most one 'A' per banner" % name, fb.a_extra == 0)
    check("%s: nothing but 'A' to the boot stage" % name,
          set(fb.boot_rx) <= {ord("A")})


# 1. heater board: banner, 'A', ack 0x06, identify at 230400
fb, stub, rc, out, took = one("eheaterboard", ["--listen", "2"])
common("heater 0x06", fb)
check("heater 0x06: started, exit 0",
      rc == 0 and " started " in out and "ack 0x06" in out)
check("heater 0x06: one 'A'", fb.boot_rx == b"A")
check("heater 0x06: identify at 230400 on its port",
      stub.calls == [(fb.path, 230400)])
check("heater 0x06: done soon after the ack (%.1f s)" % took, took < 1.5)

# 2. level board: ack 0x01 accepted and logged
fb, stub, rc, out, took = one("level", ["--listen", "2"], replies=(b"\x01",))
common("level 0x01", fb)
check("level 0x01: started with ack 0x01", rc == 0 and "levelboard" in out
      and " started " in out and "ack 0x01" in out)

# 3. toolhead board: identify at 460800
fb, stub, rc, out, took = one("toolhead", ["--listen", "2"])
check("toolhead: identify at 460800",
      stub.calls == [(fb.path, 460800)] and rc == 0)

# 4. banner later than the window: nothing sent, identify finds nothing
fb, stub, rc, out, took = one("levelboard", ["--listen", "0.8"],
                              stub_ok=False, first=1.5)
common("late banner", fb)
check("late banner: nothing written to the boot stage", fb.boot_rx == b"")
check("late banner: silent, exit 4", rc == 4 and " silent " in out)
check("late banner: waited the window (%.1f s)" % took, 0.8 <= took < 1.4)

# 5. the same banner within a longer window: started
fb, stub, rc, out, took = one("levelboard", ["--listen", "2.5"],
                              first=1.5, replies=(b"\x01",))
common("banner after 1.5 s", fb)
check("banner after 1.5 s: started", rc == 0 and " started " in out)

# 6. no banner, application already running: identify, running
fb, stub, rc, out, took = one("eboard", ["--listen", "0.5"], running=True)
common("running", fb)
check("running: running, exit 0",
      rc == 0 and " running " in out and fb.boot_rx == b"")

# 7. garbage, never a banner: no 'A'
fb, stub, rc, out, took = one("eheaterboard", ["--listen", "1"], stub_ok=False,
                              garbage=b"\x00\xffRead\x7e", period=0.2)
common("garbage", fb)
check("garbage: no 'A', not started",
      fb.boot_rx == b"" and rc == 1 and " silent " in out)
check("garbage: ends on time, the line never quiet (%.1f s)" % took,
      took < 1.5)

# 8. a banner split over two reads
fb, stub, rc, out, took = one("eheaterboard", ["--listen", "2"], split=True)
common("split banner", fb)
check("split banner: started", rc == 0 and fb.boot_rx == b"A")

# 9. 'A' answered with two bytes, then a clean ack after the next banner
fb, stub, rc, out, took = one("levelboard", ["--listen", "2"],
                              replies=(b"\x13\x37", b"\x01"), period=0.4)
common("multi-byte answer", fb)
check("multi-byte answer: no ack; 'A' again after a banner, then started",
      fb.boot_rx == b"AA" and rc == 0 and "ack 0x01" in out)

# 9b. the level board's ack and the started application's first bytes in
# one read (as on the printer: b'\x01\xef\xdc'): started, the bytes logged
fb, stub, rc, out, took = one("levelboard", ["--listen", "2"],
                              replies=(b"\x01\xef\xdc",), ack_first=b"\x01")
common("ack then app output", fb)
check("ack then app output: one 'A', started with ack 0x01, exit 0",
      fb.boot_rx == b"A" and rc == 0 and " started " in out
      and "ack 0x01" in out)
check("ack then app output: the extra bytes logged",
      "application's output b'\\xef\\xdc'" in last)
check("ack then app output: identify asked", stub.calls == [(fb.path, 230400)])

# 9c. the same on the heater board, 0x06 first
fb, stub, rc, out, took = one("eheaterboard", ["--listen", "2"],
                              replies=(b"\x06\x00\x7e",), ack_first=b"\x06")
check("heater ack then app output: started with ack 0x06",
      fb.boot_rx == b"A" and rc == 0 and " started " in out
      and "ack 0x06" in out)

# 9d. another board's ack first (0x06 to the level board) is no ack
fb, stub, rc, out, took = one("levelboard", ["--listen", "2"],
                              replies=(b"\x06\xef", b"\x01"), period=0.4)
check("wrong ack first: no ack; 'A' again after a banner, then started",
      fb.boot_rx == b"AA" and rc == 0 and "ack 0x01" in out)

# 10. a board that banners but never acks: 3 'A's, no identify
fb, stub, rc, out, took = one("levelboard", ["--listen", "1"],
                              replies=(), period=0.3)
common("no ack", fb)
check("no ack: 'A' three times", fb.boot_rx == b"AAA")
check("no ack: no-ack, exit 4, identify never asked",
      rc == 4 and " no-ack " in out and stub.calls == [])

# 11. 'A' answered by the banner again (the boot stage ignored it)
fb, stub, rc, out, took = one("eheaterboard", ["--listen", "2"],
                              replies=(b"Ready\r\n", b"\x06"))
common("banner as answer", fb)
check("banner as answer: 'A' again, started",
      fb.boot_rx == b"AA" and rc == 0)

# 12. a port another program holds (klippy's exclusive open: flock)
fb = FakeBoard()
fb.start()
holder = os.open(fb.path, os.O_RDWR | os.O_NOCTTY)
fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
stub = Stub({})
rc, out, took = run(["--board", "level", "--port", fb.path,
                     "--listen", "1"], stub)
os.close(holder)
fb.close()
check("busy: left alone, exit 4", rc == 4 and " busy " in out
      and fb.boot_rx == b"" and stub.calls == [] and took < 0.5)

# 13. all three at once: opened together, banners on each, exit bits
boards = {"eheaterboard": FakeBoard(first=0.9, period=2),
          "eboard": FakeBoard(first=0.1, replies=()),
          "levelboard": FakeBoard(first=0.5, replies=(b"\x01",))}
saved = dict(wake.BOARDS)
for n, fb in boards.items():
    wake.BOARDS[n] = (fb.path,) + saved[n][1:]
for fb in boards.values():
    fb.start()
stub = Stub({fb.path: (True, "v0.0-fake") for fb in boards.values()})
rc, out, took = run(["--listen", "1.5"], stub)
for fb in boards.values():
    fb.close()
wake.BOARDS.update(saved)
for n, fb in boards.items():
    common("all three, " + n, fb)
check("all three: heater and level started, toolhead no-ack, exit 2",
      rc == 2 and out.count(" started ") == 2
      and "eboard %s no-ack" % boards["eboard"].path in out)
check("all three: one line each, in order",
      [ln.split()[0] for ln in out.splitlines()]
      == ["eheaterboard", "eboard", "levelboard"])
check("all three: in parallel (%.1f s)" % took, took < 3.5)

# 14. usage errors exit 8
for argv in (["--board", "mainboard"], ["--port", "/dev/null"],
             ["--board", "level", "--board", "heater", "--port", "/dev/null"],
             ["--listen", "0"]):
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            rc = wake.main(argv)
    except SystemExit as e:
        rc = e.code
    check("usage %s: exit 8" % " ".join(argv), rc == 8)

# 15. a port that doesn't exist
rc, out, took = run(["--board", "heater", "--port", "/nonexistent/tty",
                     "--listen", "1"], Stub({}))
check("missing port: error, exit 1", rc == 1 and " error " in out)

# 15b. --state: one file per board, the firmware from identify's answer
for answer, want in (((True, "v1 x", "flashforge"),
                      "status=running\nversion=v1 x\nfirmware=flashforge\n"),
                     ((True, "v2"), "status=running\nversion=v2\n"),
                     (None, "status=silent\n")):
    st = tempfile.mkdtemp()
    fb = FakeBoard(running=True)
    fb.start()
    stub = Stub({fb.path: answer} if answer else {})
    rc, out, took = run(["--board", "eboard", "--port", fb.path,
                         "--listen", "0.5", "--state", st + "/boards"], stub)
    fb.close()
    with open(os.path.join(st, "boards", "eboard")) as f:
        got = f.read()
    check("--state, %r: %r" % (answer, want.replace("\n", " ")),
          got == want or print(got))
    check("--state, %r: one file, no temporary left" % (answer,),
          os.listdir(os.path.join(st, "boards")) == ["eboard"])
    shutil.rmtree(st)
def mp_with(cmds):
    def lookup(self, f):
        if f not in cmds:
            raise KeyError(f)
        return f
    return type("MP", (), {"lookup_command": lookup})()


check("firmware_kind: stock's probe commands, Kiln's counter, or neither",
      wake.firmware_kind(mp_with(wake.FLASHFORGE_PROBE)) == "flashforge"
      and wake.firmware_kind(mp_with(wake.KILN_PROBE)) == "kiln"
      and wake.firmware_kind(mp_with(wake.KILN_PROBE[:1])) == "other"
      and wake.firmware_kind(mp_with(())) == "other")

# 15c. S60kiln-boards-wake: the probe include from the toolhead's firmware
S60 = os.path.join(os.path.dirname(WAKER), "S60kiln-boards-wake")


def s60(state, enable=True, probe_file=True, stale=False, noprobe_file=True,
        kiln_file=True):
    """Runs S60 on a fixture root with a kiln-boards-wake stand-in that
    writes STATE (the toolhead's file) or nothing; returns (root, stdout)"""
    r = tempfile.mkdtemp()
    k5 = os.path.join(r, "usr/share/kiln/klipper/creator5")
    os.makedirs(k5)
    if probe_file:
        open(os.path.join(k5, "probe-stock.cfg"), "w").close()
    if noprobe_file:
        open(os.path.join(k5, "z-no-probe.cfg"), "w").close()
    if kiln_file:
        open(os.path.join(k5, "probe-kiln.cfg"), "w").close()
    os.makedirs(os.path.join(r, "data/ad5x"))
    if enable:
        open(os.path.join(r, "data/ad5x/klipper.enable"), "w").close()
    if stale:
        os.makedirs(os.path.join(r, "run/kiln/klipper"))
        with open(os.path.join(r, "run/kiln/klipper/probe.cfg"), "w") as f:
            f.write("[include old]\n")
    bins = os.path.join(r, "bin")
    os.makedirs(bins)
    with open(os.path.join(bins, "kiln-boards-wake"), "w") as f:
        f.write('#!/bin/sh\nwhile [ "$1" != --state ]; do shift; done\n'
                'mkdir -p "$2"\n%s\necho "eboard /dev/ttyS5 running"\n'
                % ('printf "%%s" "%s" > "$2/eboard"' % state if state else ":"))
    os.chmod(os.path.join(bins, "kiln-boards-wake"), 0o755)
    with open(S60) as f:
        text = f.read().replace("/run/", r + "/run/").replace(
            "/data/", r + "/data/")
    script = os.path.join(r, "S60")
    with open(script, "w") as f:
        f.write(text)
    p = subprocess.run(["sh", script, "start"], capture_output=True, text=True,
                       check=False, env={"PATH": bins + ":/usr/bin:/bin",
                                         "KILN_C5_KLIPPER_DIR": k5})
    return r, p.returncode, p.stdout


# want: the file probe.cfg includes (the probe, or no probe and a
# placeholder Z endstop), or None for no probe.cfg at all
for name, kw, want in (
        ("stock toolhead", dict(state="status=running\nfirmware=flashforge\n"),
         "probe-stock.cfg"),
        ("Kiln toolhead", dict(state="status=running\nfirmware=kiln\n"),
         "probe-kiln.cfg"),
        ("Kiln toolhead, but no probe-kiln.cfg in the image",
         dict(state="status=running\nfirmware=kiln\n", kiln_file=False),
         "z-no-probe.cfg"),
        ("stale stock include, Kiln now",
         dict(state="status=running\nfirmware=kiln\n", stale=True),
         "probe-kiln.cfg"),
        ("mainline toolhead without the counter",
         dict(state="status=running\nfirmware=other\n"),
         "z-no-probe.cfg"),
        ("no answer", dict(state="status=silent\n"), "z-no-probe.cfg"),
        ("no state file", dict(state=None), "z-no-probe.cfg"),
        ("stale include, mainline now",
         dict(state="status=running\nfirmware=other\n", stale=True),
         "z-no-probe.cfg"),
        ("stock, but no probe-stock.cfg in the image",
         dict(state="status=running\nfirmware=flashforge\n", probe_file=False),
         "z-no-probe.cfg"),
        ("neither file in the image: no include (Klipper won't start)",
         dict(state="status=running\nfirmware=other\n", noprobe_file=False),
         None),
        ("Klipper off: nothing runs, a stale include goes",
         dict(state="status=running\nfirmware=flashforge\n", enable=False,
              stale=True), None)):
    r, rc, out = s60(**kw)
    inc = os.path.join(r, "run/kiln/klipper/probe.cfg")
    got = os.path.exists(inc)
    ok = rc == 0 and got == (want is not None)
    if want and got:
        with open(inc) as f:
            ok = ok and f.read() == (
                "[include %s/usr/share/kiln/klipper/creator5/%s]\n"
                % (r, want))
    check("S60, %s: %s" % (name, ("includes " + want) if want
                           else "no probe.cfg"),
          ok or print(rc, out))
    shutil.rmtree(r)

# 16. the real identify (klippy's serialhdl), separate process
klippy = sys.argv[1] if len(sys.argv) > 1 else None
if klippy:
    tmp = tempfile.mkdtemp()
    try:
        copy = os.path.join(tmp, "klippy")
        shutil.copytree(klippy, copy, ignore=shutil.ignore_patterns(
            "*.pyc", "c_helper.so"))
        for case, kw, want, rcw in (
                ("level, real identify",
                 dict(replies=(b"\x01",), app=True), "started", 0),
                ("level, acked, no application",
                 dict(replies=(b"\x01",)), "no-app", 4),
                ("level, no ack, real identify not sent",
                 dict(replies=(), app=True, period=0.3), "no-ack", 4),
                ("running, real identify",
                 dict(running=True, app=True), "running", 0),
                ("running, stock probe commands, real identify",
                 dict(running=True, app=True, dictionary=DICT_FF),
                 "running", 0)):
            fb = FakeBoard(**kw)
            fb.start()
            p = subprocess.run(
                [sys.executable, WAKER, "--board", "levelboard",
                 "--port", fb.path, "--listen", "1.5", "--klippy", copy, "-v",
                 "--state", os.path.join(tmp, "state")],
                check=False, capture_output=True, text=True, timeout=120)
            fb.close()
            with open(os.path.join(tmp, "state", "levelboard")) as f:
                state = f.read()
            check("%s: state file says %s" % (case, want),
                  ("status=%s\n" % want) in state or print(state))
            if want in ("started", "running"):
                kind = "flashforge" if "stock" in case else "other"
                check("%s: firmware=%s" % (case, kind),
                      ("firmware=%s\n" % kind) in state or print(state))
            check("%s: %s, exit %d" % (case, want, rcw),
                  p.returncode == rcw and (" %s " % want) in p.stdout)
            if want in ("started", "running"):
                check("%s: version from the dictionary" % case,
                      "v0.0-fake" in p.stdout)
                check("%s: identify answered" % case, fb.identifies >= 1)
            common(case, fb)
            if p.returncode != rcw:
                print(p.stdout + p.stderr)
    finally:
        shutil.rmtree(tmp)
else:
    print("skip real identify (no klippy/ given)")

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
