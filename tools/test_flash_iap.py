#!/usr/bin/env python3
"""tools/flash_iap.py (ad5x-flash-iap) against fake boards on ptys.

1. The AD5X, side by side with its copy from before the Creator 5
   (test_flash_iap/flash_iap.py.b73cff3): the eboard and the IFS (F37, no
   'A'), NAK and resend, a frame without an answer, EOT refused, 'A'
   answered with R or nothing, "Update :HD", no answer to 'C', --dry-run,
   the F37 refusals, positional port and baud, a .bin, usage errors; each
   under os-release AD5X, no codename and no file. Same exit status, same
   output (the poll dots counted as one), same bytes to the board. The
   HEX parser, CRC and frames of both on the same files.
2. The Creator 5 (--printer creator5, and by default under os-release
   Creator5): full writes on the heater, toolhead and level boards
   (frames decoded and compared with the image), the level board's ack
   0x01, its ack with the application's first bytes in one read, a wrong
   ack, no ack, "Update :HD", no answer to 'C', a frame without an
   answer, a NAK, no banner, noise, --detect and --dry-run (nothing
   written), --sync-test ('C' only), F37 refused (never sent, also on
   /dev/ttyS4 and as ad5x-flash-ifs), an image for another board, the
   port and the main board's lock held by another (nothing written) and
   held by the flasher while it writes, HUPCL cleared, nothing before a
   banner.
3. kiln-boards-flash (buildroot/board/creator5/boards-flash) with the
   real flasher on three fake boards and a kiln-boards-wake stand-in:
   order heater, toolhead, level; checksums and images checked before
   anything is written; a failure stops the rest; the version check;
   stock's images with md5sum.list; detect; sync-test; not a Creator 5.

Nothing here touches a serial port of the computer: every port is a pty.

usage: python3 tools/test_flash_iap.py
"""
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tty
import select

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW = os.path.join(ROOT, "tools", "flash_iap.py")
OLD = os.path.join(ROOT, "tools", "test_flash_iap", "flash_iap.py.b73cff3")
ENTRY = os.path.join(ROOT, "buildroot", "board", "creator5", "boards-flash",
                     "kiln-boards-flash")
LIB = os.path.join(ROOT, "buildroot", "package", "ad5x-system", "lib")

ACK, NAK, HD = b"\x06", b"\x15", b"\x07"

fails = 0


def check(name, cond, info=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and info:
        print("     " + str(info).replace("\n", "\n     "))
    fails += not cond


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


new = load(NEW, "flash_iap_new")
old = load(OLD, "flash_iap_old")

TMP = tempfile.mkdtemp(prefix="test_flash_iap.")


def os_release(name, text):
    path = os.path.join(TMP, "os-release." + name)
    with open(path, "w") as f:
        f.write(text)
    return path


REL_AD5X = os_release("ad5x", 'NAME="Kiln OS"\nVERSION_CODENAME="AD5X"\n')
REL_NONE = os_release("none", 'NAME="Kiln OS"\n')
REL_MISSING = os.path.join(TMP, "no-such-os-release")
REL_C5 = os_release("c5", 'NAME="Kiln OS"\nVERSION_CODENAME="Creator5"\n')
REL_C5PRO = os_release("c5pro", "VERSION_CODENAME=Creator5Pro\n")
REL_OTHER = os_release("other", "VERSION_CODENAME=noble\n")


# Images
def write_hex(path, base, data, gaps=(), start=None, segment=False):
    """Intel HEX of data at base, without the byte ranges in gaps
    (offsets); type 04 records (or type 02 with segment), a start record"""
    lines = []

    def rec(kind, addr, body):
        b = bytes([len(body), addr >> 8 & 0xff, addr & 0xff, kind]) + body
        lines.append(":" + (b + bytes([-sum(b) & 0xff])).hex().upper())

    upper = None
    for off in range(0, len(data), 16):
        chunk = bytearray(data[off:off + 16])
        keep = [i for i in range(len(chunk))
                if not any(a <= off + i < b for a, b in gaps)]
        if not keep:
            continue
        addr = base + off
        if addr >> 16 != upper:
            upper = addr >> 16
            if segment:
                rec(2, 0, struct.pack(">H", (upper << 12) & 0xffff))
            else:
                rec(4, 0, struct.pack(">H", upper))
        # contiguous runs only
        i = 0
        while i < len(keep):
            j = i
            while j + 1 < len(keep) and keep[j + 1] == keep[j] + 1:
                j += 1
            a = keep[i]
            rec(0, (addr + a) & 0xffff, bytes(chunk[a:keep[j] + 1]))
            i = j + 1
    if start is not None:
        rec(5, 0, struct.pack(">I", start))
    rec(1, 0, b"")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def firmware(base, stack, size, seed):
    body = bytearray(hashlib.sha256(seed.encode()).digest() * (size // 32 + 1))
    body = body[:size]
    reset = base + 0x101
    struct.pack_into("<II", body, 0, stack, reset)
    return bytes(body), reset


def make_hex(name, base, stack, size, gaps=(), **kw):
    data, reset = firmware(base, stack, size, name)
    path = os.path.join(TMP, name)
    write_hex(path, base, data, gaps, start=reset, **kw)
    image = bytearray(data)
    for a, b in gaps:
        image[a:b] = b"\xff" * (b - a)
    return path, bytes(image)


EB_HEX, EB_IMG = make_hex("eboard.hex", 0x08010000, 0x20020000, 5000)
IFS_HEX, IFS_IMG = make_hex("ifs.hex", 0x08004000, 0x20004000, 3100)
GAP_HEX, GAP_IMG = make_hex("gaps.hex", 0x08010000, 0x20020000, 70000,
                            gaps=((100, 300), (65500, 65600)))
SEG_HEX, SEG_IMG = make_hex("segment.hex", 0x0000F000, 0x20020000, 9000,
                            segment=True)
BIN = os.path.join(TMP, "eboard.bin")
with open(BIN, "wb") as f:
    f.write(EB_IMG)
HEATER_HEX, HEATER_IMG = make_hex("heaterboard.hex", 0x08010000,
                                  0x20020000, 6000)
TOOL_HEX, TOOL_IMG = make_hex("eboard-c5.hex", 0x08010000, 0x20020000,
                              5500)
LEVEL_HEX, LEVEL_IMG = make_hex("levelboard.hex", 0x08004000, 0x20004000,
                                3000)


class Fake(threading.Thread):
    """A board's IAP boot loader on a pty master. 'C' is answered with
    c_reply (None: never) after c_skip unanswered ones; each 1030-byte
    frame with the next of frame_replies[seq] (default ACK; None: no
    answer); EOT with eot_reply; 'A' with a_reply. With banner (the
    Creator 5's boot stage) "Ready\\r\\n" comes every period seconds from
    first on, until 'C' is answered. noise: bytes sent instead of the
    banner. probe: paths tried with flock at the first 'C'."""

    def __init__(self, c_reply=ACK, c_skip=0, frame_replies=None,
                 eot_reply=ACK, a_reply=ACK, banner=False, first=0.2,
                 period=0.5, noise=None, probe=()):
        super().__init__(daemon=True)
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        attrs = termios.tcgetattr(self.slave)
        attrs[2] |= termios.HUPCL
        termios.tcsetattr(self.slave, termios.TCSANOW, attrs)
        self.path = os.ttyname(self.slave)
        self.c_reply, self.c_skip = c_reply, c_skip
        self.frame_replies = {k: list(v) for k, v in
                              (frame_replies or {}).items()}
        self.eot_reply, self.a_reply = eot_reply, a_reply
        self.banner, self.first, self.period = banner, first, period
        self.noise = noise
        self.probe = tuple(self.path if p == "PORT" else p for p in probe)
        self.probed = {}
        self.rx = bytearray()
        self.events = []
        self.frames = []          # (seq, length, payload, crc ok)
        self.other = bytearray()  # bytes that are no command
        self.banners = 0
        self.rx_before_banner = 0
        self.synced = False
        self.stop = threading.Event()
        self.t0 = time.monotonic()

    def send(self, data):
        if data:
            os.write(self.master, data)

    def run(self):
        buf = bytearray()
        nxt = self.t0 + self.first
        while not self.stop.is_set():
            now = time.monotonic()
            if self.banner and not self.synced and not buf and now >= nxt:
                nxt += self.period
                if self.noise is not None:
                    self.send(self.noise)
                else:
                    self.send(b"Ready\r\n")
                    self.banners += 1
            r, _, _ = select.select([self.master], [], [], 0.005)
            if not r:
                continue
            try:
                data = os.read(self.master, 4096)
            except OSError:
                continue
            if not self.banners:
                self.rx_before_banner += len(data)
            self.rx += data
            buf += data
            self.process(buf)

    def process(self, buf):
        while buf:
            b = buf[0]
            if b == 0x01:
                if len(buf) < 1030:
                    return
                frame = bytes(buf[:1030])
                del buf[:1030]
                seq = frame[1]
                length = struct.unpack_from("<H", frame, 2)[0]
                payload = frame[4:1028]
                crc = struct.unpack_from("<H", frame, 1028)[0]
                self.frames.append((seq, length, payload[:length],
                                    crc == new.crc16_ccitt(payload)))
                self.events.append("F%d" % seq)
                replies = self.frame_replies.get(seq)
                self.send(replies.pop(0) if replies else ACK)
            elif b == ord("F"):
                if len(buf) < 5:
                    return
                if bytes(buf[:5]) == b"F37\r\n":
                    self.events.append("F37")
                    del buf[:5]
                else:
                    self.other.append(buf.pop(0))
            elif b == ord("C"):
                del buf[0]
                self.events.append("C")
                if self.probe and not self.probed:
                    for p in self.probe:
                        fd = os.open(p, os.O_RDWR | os.O_NOCTTY)
                        try:
                            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            self.probed[p] = "free"
                        except BlockingIOError:
                            self.probed[p] = "held"
                        os.close(fd)
                if self.c_skip:
                    self.c_skip -= 1
                    continue
                if self.c_reply is not None:
                    self.send(self.c_reply)
                    if self.c_reply == ACK:
                        self.synced = True
            elif b == 0x04:
                del buf[0]
                self.events.append("EOT")
                self.send(self.eot_reply)
            elif b == ord("A"):
                del buf[0]
                self.events.append("A")
                self.send(self.a_reply)
            else:
                self.other.append(buf.pop(0))

    def hupcl(self):
        return bool(termios.tcgetattr(self.slave)[2] & termios.HUPCL)

    def image(self):
        return b"".join(f[2] for f in self.frames)

    def close(self):
        self.stop.set()
        self.join(1)
        self.hupcl_at_close = self.hupcl()
        os.close(self.master)
        os.close(self.slave)


# Runs a flasher in its own process, with its device paths mapped to ptys
RUNNER = r"""
import errno, json, os, sys, termios
tool, argv0, mapping = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
real_open = os.open
def mapped_open(path, *a, **k):
    if path in mapping:
        path = mapping[path]
    elif str(path).startswith("/dev/tty"):
        # never a serial port of this computer
        raise FileNotFoundError(errno.ENOENT, "not mapped", path)
    return real_open(path, *a, **k)
os.open = mapped_open
# Each termios setting, 8N1 or 8E1, to a trace file. A pty refuses PARENB
# once it has been set up (EINVAL): it carries no parity anyway, so the
# setting is retried without it, for both tools alike.
real_set = termios.tcsetattr
def traced_set(fd, when, attr):
    with open(os.environ["TERMIOS_TRACE"], "a") as f:
        f.write("8E1\n" if attr[2] & termios.PARENB else "8N1\n")
    try:
        real_set(fd, when, attr)
    except termios.error as e:
        if e.args[0] != errno.EINVAL or not attr[2] & termios.PARENB:
            raise
        attr = list(attr)
        attr[2] &= ~termios.PARENB
        real_set(fd, when, attr)
termios.tcsetattr = traced_set
sys.argv = [argv0] + sys.argv[4:]
with open(tool) as f:
    code = compile(f.read(), tool, "exec")
exec(code, {"__name__": "__main__", "__file__": tool})
"""


def run_tool(tool, argv, mapping=None, argv0="ad5x-flash-iap",
             release=REL_AD5X, timeout=120):
    env = dict(os.environ)
    if release is None:
        env.pop("KILN_OS_RELEASE", None)
    else:
        env["KILN_OS_RELEASE"] = release
    trace = tempfile.mktemp(dir=TMP)
    env["TERMIOS_TRACE"] = trace
    t0 = time.monotonic()
    p = subprocess.run([sys.executable, "-c", RUNNER, tool, argv0,
                        json.dumps(mapping or {})] + argv,
                       capture_output=True, text=True, timeout=timeout,
                       env=env, check=False)
    took = time.monotonic() - t0
    global last_trace
    try:
        with open(trace) as f:
            last_trace = f.read().split()
        os.unlink(trace)
    except OSError:
        last_trace = []
    return p.returncode, p.stdout, p.stderr, took


last_trace = []


def norm(text):
    return re.sub(r"\.{2,}", ".", text)


# 1. The AD5X: the old and the new tool side by side
def side_by_side(name, argv, fake_kw=None, port="/dev/ttyS5",
                 argv0="ad5x-flash-iap", releases=(REL_AD5X,), expect=None):
    for rel in releases:
        results = []
        for tool in (OLD, NEW):
            fb = Fake(**(fake_kw or {}))
            fb.start()
            rc, out, err, took = run_tool(tool, argv, {port: fb.path},
                                          argv0=argv0, release=rel)
            fb.close()
            results.append(dict(rc=rc, out=norm(out), err=err,
                                rx=bytes(fb.rx), events=fb.events,
                                hupcl=fb.hupcl_at_close, took=took,
                                termios=last_trace))
        o, n = results
        for r in results:   # a traceback's own lines name the file
            if "Traceback" in r["err"]:
                r["err"] = r["err"].strip().splitlines()[-1]
        label = "AD5X %s (%s)" % (name, os.path.basename(rel)
                                  if rel else "host os-release")
        same = all(o[k] == n[k] for k in ("rc", "out", "err", "rx",
                                          "events", "hupcl", "termios"))
        diff = "" if same else "\n".join(
            "%s: old %r\n%snew %r" % (k, o[k], " " * len(k), n[k])
            for k in ("rc", "out", "err", "events", "hupcl", "termios")
            if o[k] != n[k]) + ("\nrx differs" if o["rx"] != n["rx"] else "")
        check(label + ": same as before", same, diff)
        if expect is not None:
            check(label + ": " + expect[1], expect[0](n), n)


ALL_RELEASES = (REL_AD5X, REL_NONE, REL_MISSING, REL_OTHER, None)

side_by_side("eboard flash, default port", [EB_HEX],
             releases=ALL_RELEASES,
             expect=(lambda r: r["rc"] == 0 and "Application started." in
                     r["out"] and r["events"][-1] == "A",
                     "written and started"))
side_by_side("eboard flash, -p", ["-p", "/dev/ttyS5", EB_HEX])
side_by_side("eboard, positional port and baud",
             [EB_HEX, "/dev/ttyS5", "230400"])
side_by_side("eboard, --port= and -b", [EB_HEX, "--port=/dev/ttyS5", "-b",
                                         "57600"])
side_by_side("eboard, prefix --po", [EB_HEX, "--po", "/dev/ttyS5"])
side_by_side("eboard, .bin", [BIN])
side_by_side("eboard, HEX with gaps", [GAP_HEX])
side_by_side("NAK then ACK", [EB_HEX],
             dict(frame_replies={1: [NAK, ACK], 3: [NAK, NAK, ACK]}),
             expect=(lambda r: r["events"].count("F1") == 2 and
                     r["events"].count("F3") == 3 and r["rc"] == 0,
                     "NAK'd frames sent again"))
side_by_side("ten NAKs", [EB_HEX], dict(frame_replies={2: [NAK] * 10}),
             expect=(lambda r: r["rc"] == 1 and "EOT" not in r["events"],
                     "stops, no EOT"))
side_by_side("frame without an answer", [EB_HEX],
             dict(frame_replies={2: [None]}),
             expect=(lambda r: r["rc"] == 1 and r["events"].count("F2") == 1
                     and "EOT" not in r["events"], "sent once, no EOT"))
side_by_side("EOT refused", [EB_HEX], dict(eot_reply=NAK),
             expect=(lambda r: r["rc"] == 1 and r["events"].count("EOT") == 3
                     and "A" not in r["events"], "three EOTs, no 'A'"))
side_by_side("'A' answered with R", [EB_HEX], dict(a_reply=b"R"),
             expect=(lambda r: r["rc"] == 1 and "STM32Write: success" in
                     r["out"], "written, exit 1"))
side_by_side("'A' without an answer", [EB_HEX], dict(a_reply=b""))
side_by_side("Update :HD", [EB_HEX], dict(c_reply=HD))
side_by_side("'C' answered late", [EB_HEX], dict(c_skip=2))
side_by_side("no answer to 'C'", [EB_HEX, "-w", "2"], dict(c_reply=None),
             expect=(lambda r: r["rc"] == 1 and set(r["rx"]) == {ord("C")},
                     "only 'C' written"))
side_by_side("--dry-run", [EB_HEX, "--dry-run"],
             expect=(lambda r: r["rc"] == 0 and r["events"] == ["C"],
                     "'C' only"))
side_by_side("--no-start", [EB_HEX, "--no-start"])
side_by_side("--f37 on the eboard refused", [EB_HEX, "--f37"])
side_by_side("IFS as ad5x-flash-ifs", [IFS_HEX], port="/dev/ttyS4",
             argv0="ad5x-flash-ifs", releases=(REL_AD5X, REL_NONE),
             expect=(lambda r: r["rc"] == 0 and r["events"][0] == "F37"
                     and "A" not in r["events"], "F37 first, no 'A'"))
side_by_side("IFS by port", ["-p", "/dev/ttyS4", IFS_HEX], port="/dev/ttyS4")
side_by_side("IFS --no-f37 --dry-run", [IFS_HEX, "--no-f37", "--dry-run"],
             port="/dev/ttyS4", argv0="ad5x-flash-ifs")
side_by_side("IFS --dry-run with F37 refused", [IFS_HEX, "--dry-run"],
             port="/dev/ttyS4", argv0="ad5x-flash-ifs")
side_by_side("IFS --start", [IFS_HEX, "--start"], port="/dev/ttyS4",
             argv0="ad5x-flash-ifs")
side_by_side("no arguments", [])
side_by_side("unknown option", [EB_HEX, "--bogus"])
side_by_side("--help", ["--help"])
side_by_side("missing file", [os.path.join(TMP, "nothing.hex")])

# --printer ad5x is the AD5X's own path
fb = Fake()
fb.start()
rc, out, err, _ = run_tool(NEW, ["--printer", "ad5x", EB_HEX],
                           {"/dev/ttyS5": fb.path})
fb.close()
check("AD5X --printer ad5x: the AD5X's flash", rc == 0 and fb.events[-1]
      == "A" and fb.image() == EB_IMG, out + err)
rc, out, err, _ = run_tool(NEW, ["--printer", "x5", EB_HEX])
check("--printer x5: usage error", rc == 2 and "not 'x5'" in err, err)

# The shared pieces on the same input
for path in (EB_HEX, IFS_HEX, GAP_HEX, SEG_HEX):
    check("parse_intel_hex %s: same as before" % os.path.basename(path),
          old.parse_intel_hex(path) == new.parse_intel_hex(path))
check("parse_intel_hex: the images as written",
      new.parse_intel_hex(GAP_HEX) == GAP_IMG
      and new.parse_intel_hex(SEG_HEX) == SEG_IMG)
check("hex_image: first address", new.hex_image(SEG_HEX)[0] == 0x0000F000
      and new.hex_image(GAP_HEX)[0] == 0x08010000)
empty = os.path.join(TMP, "empty.hex")
with open(empty, "w") as f:
    f.write(":00000001FF\n")
for mod in (old, new):
    try:
        mod.parse_intel_hex(empty)
        msg = None
    except ValueError as e:
        msg = str(e)
    if mod is old:
        old_msg = msg
check("parse_intel_hex, no data: same error", msg == old_msg and msg)
for seq, chunk in ((0, EB_IMG[:1024]), (7, b"\x00"), (255, b"\xaa" * 1000),
                   (256, b"x" * 1024)):
    check("build_iap_frame seq %d, %d bytes: same" % (seq, len(chunk)),
          old.build_iap_frame(seq, chunk) == new.build_iap_frame(seq, chunk))
check("crc16_ccitt: same, and XMODEM's check value",
      old.crc16_ccitt(GAP_IMG) == new.crc16_ccitt(GAP_IMG)
      and new.crc16_ccitt(b"123456789") == 0x31C3)


# 2. The Creator 5
C5_PORTS = {"eheaterboard": "/dev/ttyS4", "eboard": "/dev/ttyS5",
            "levelboard": "/dev/ttyS7"}
LOCK = os.path.join(TMP, "run", "mainboard", "lock")


def c5(argv, port, fake_kw=None, argv0="ad5x-flash-iap", release=REL_C5,
       printer=True, lock=LOCK):
    kw = dict(banner=True)
    kw.update(fake_kw or {})
    fb = Fake(**kw)
    fb.start()
    pre = ["--printer", "creator5"] if printer else []
    post = ["--lock", lock] if lock else []
    rc, out, err, took = run_tool(NEW, pre + argv + post, {port: fb.path},
                                  argv0=argv0, release=release)
    fb.close()
    return fb, rc, out + err, took


def c5_common(name, fb):
    check("%s: nothing written before a banner" % name,
          fb.rx_before_banner == 0)
    check("%s: no F37" % name, "F37" not in fb.events
          and b"F37" not in bytes(fb.rx))
    check("%s: HUPCL cleared" % name, not fb.hupcl_at_close)
    check("%s: nothing but commands and frames" % name, not fb.other,
          bytes(fb.other))


def written(fb, image):
    n = (len(image) + 1023) // 1024
    return (fb.image() == image and all(f[3] for f in fb.frames)
            and [f[0] for f in fb.frames] == list(range(n))
            and fb.events == ["C"] + ["F%d" % i for i in range(n)]
            + ["EOT", "A"])


for board, alias, path, image, ack in (
        ("eheaterboard", "heater", HEATER_HEX, HEATER_IMG, ACK),
        ("eboard", "toolhead", TOOL_HEX, TOOL_IMG, ACK),
        ("levelboard", "level", LEVEL_HEX, LEVEL_IMG, b"\x01")):
    port = C5_PORTS[board]
    fb, rc, out, took = c5(["--board", alias, "--write", path, "--listen",
                            "2"], port,
                           dict(a_reply=ack, probe=("PORT", LOCK)))
    c5_common("C5 %s write" % alias, fb)
    check("C5 %s write: every frame, EOT, 'A'; the image as built" % alias,
          written(fb, image), out)
    check("C5 %s write: started with ack 0x%02x, exit 0" % (alias, ack[0]),
          rc == 0 and "Application started (ack 0x%02x)" % ack[0] in out, out)
    check("C5 %s write: on %s by default" % (alias, port),
          ("on %s" % port) in out)
    check("C5 %s write: banner read at 8N1, then 8E1 for 'C'" % alias,
          last_trace == ["8N1", "8E1"], last_trace)
    check("C5 %s write: the port and the main board's lock held while it "
          "writes" % alias,
          fb.probed == {fb.path: "held", LOCK: "held"}, fb.probed)
    check("C5 %s write: after the banner (%.1f s)" % (alias, took),
          took < 5)

fb, rc, out, _ = c5(["--board", "level", "--write", LEVEL_HEX, "--listen",
                     "2"], "/dev/ttyS7",
                    dict(a_reply=b"\x01\xef\xdc", probe=()))
c5_common("C5 level ack then app output", fb)
check("C5 level ack then app output: started, the bytes logged",
      rc == 0 and written(fb, LEVEL_IMG) and "ack 0x01" in out
      and "first output: b'\\xef\\xdc'" in out, out)

fb, rc, out, _ = c5(["--board", "level", "--write", LEVEL_HEX, "--listen",
                     "2"], "/dev/ttyS7", dict(a_reply=ACK))
check("C5 level, ack 0x06 (the other boards'): written, start not "
      "confirmed, exit 3", rc == 3 and written(fb, LEVEL_IMG)
      and "not the board's ack 0x01" in out, out)

fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX, "--listen",
                     "2"], "/dev/ttyS4", dict(a_reply=b""))
check("C5 heater, no answer to 'A': exit 3", rc == 3
      and written(fb, HEATER_IMG) and "Start answer: nothing" in out, out)

fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX, "--listen",
                     "2"], "/dev/ttyS4", dict(a_reply=b"\x06\x00\x7e"))
check("C5 heater, ack with application bytes: exit 0", rc == 0
      and "first output" in out, out)

fb, rc, out, _ = c5(["--board", "toolhead", "--write", TOOL_HEX,
                     "--listen", "2"], "/dev/ttyS5", dict(c_reply=HD))
check("C5 Update :HD: exit 1, only 'C' written",
      rc == 1 and fb.events == ["C"] and "Update :HD" in out, out)

fb, rc, out, _ = c5(["--board", "toolhead", "--write", TOOL_HEX,
                     "--listen", "2", "--wait", "2"], "/dev/ttyS5",
                    dict(c_reply=None))
check("C5 no answer to 'C': exit 1, only 'C's written",
      rc == 1 and set(fb.events) == {"C"} and len(fb.events) >= 2
      and set(fb.rx) == {ord("C")}, out)

fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX, "--listen",
                     "2"], "/dev/ttyS4", dict(frame_replies={2: [None]}))
c5_common("C5 frame without an answer", fb)
check("C5 frame without an answer: sent once, no EOT, no 'A', exit 1",
      rc == 1 and fb.events == ["C", "F0", "F1", "F2"], out)

fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX, "--listen",
                     "2"], "/dev/ttyS4", dict(frame_replies={1: [NAK]}))
check("C5 NAK: the frame again, then done",
      rc == 0 and fb.events.count("F1") == 2 and fb.image()[1024:2048]
      == HEATER_IMG[1024:2048], out)

fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX, "--listen",
                     "2"], "/dev/ttyS4", dict(eot_reply=NAK))
check("C5 EOT refused: exit 1, no 'A'",
      rc == 1 and "A" not in fb.events, out)

fb, rc, out, took = c5(["--board", "level", "--write", LEVEL_HEX,
                        "--listen", "1"], "/dev/ttyS7", dict(banner=False))
check("C5 no banner: exit 2, nothing written", rc == 2 and fb.rx == b""
      and "quiet" in out, out)
check("C5 no banner: waited the listen time (%.1f s)" % took, 1 <= took < 3)

fb, rc, out, _ = c5(["--board", "level", "--write", LEVEL_HEX,
                     "--listen", "1"], "/dev/ttyS7",
                    dict(noise=b"\x00\xffRead\x7e", period=0.2))
check("C5 noise, no banner: exit 2, nothing written",
      rc == 2 and fb.rx == b"" and " noise (" in out, out)

fb, rc, out, took = c5(["--board", "level", "--write", LEVEL_HEX,
                        "--listen", "2.5"], "/dev/ttyS7",
                       dict(first=1.5, a_reply=b"\x01"))
check("C5 banner after 1.5 s: written", rc == 0
      and written(fb, LEVEL_IMG) and took >= 1.5, out)

for mode in ("--detect", "--dry-run"):
    fb, rc, out, _ = c5(["--board", "heater", mode, "--listen", "2"],
                        "/dev/ttyS4")
    check("C5 %s, boot stage: exit 0, nothing written" % mode,
          rc == 0 and fb.rx == b"" and "eheaterboard /dev/ttyS4 boot-stage"
          in out, out)
    fb, rc, out, _ = c5(["--board", "toolhead", mode, "--listen", "1"],
                        "/dev/ttyS5", dict(banner=False))
    check("C5 %s, application (silent): exit 2, nothing written" % mode,
          rc == 2 and fb.rx == b"" and "eboard /dev/ttyS5 quiet" in out, out)
fb, rc, out, _ = c5(["--board", "level", "--detect", "--listen", "2"],
                    "/dev/ttyS7", lock=None)
check("C5 --detect without --lock: the main board's lock not needed",
      rc == 0 and fb.rx == b"", out)

holder = os.open(LOCK, os.O_RDWR)
fcntl.flock(holder, fcntl.LOCK_EX)
fb, rc, out, _ = c5(["--board", "level", "--detect", "--listen", "1"],
                    "/dev/ttyS7")
check("C5 --detect while the main board's lock is held: still reads",
      rc == 0 and fb.rx == b"", out)
for mode in (["--write", LEVEL_HEX], ["--sync-test"]):
    fb, rc, out, took = c5(["--board", "level", "--listen", "2"] + mode,
                           "/dev/ttyS7")
    check("C5 %s while the main board's lock is held: busy, exit 4, "
          "nothing written" % mode[0],
          rc == 4 and fb.rx == b"" and "busy" in out and took < 1.5, out)
os.close(holder)

fb = Fake(banner=True)
fb.start()
holder = os.open(fb.path, os.O_RDWR | os.O_NOCTTY)
fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
for mode in (["--detect"], ["--write", HEATER_HEX]):
    rc, out, err, took = run_tool(
        NEW, ["--printer", "creator5", "--board", "heater", "--listen", "1",
              "--lock", LOCK] + mode, {"/dev/ttyS4": fb.path},
        release=REL_C5)
    check("C5 %s, port held (Klipper): busy, exit 4, nothing written"
          % mode[0], rc == 4 and fb.rx == b"" and " busy " in out, out + err)
os.close(holder)
fb.close()

fb, rc, out, _ = c5(["--board", "heater", "--sync-test", "--listen", "2"],
                    "/dev/ttyS4")
c5_common("C5 --sync-test", fb)
check("C5 --sync-test: 'C' only, exit 0", rc == 0 and fb.events == ["C"]
      and bytes(fb.rx) == b"C" and "Sync test" in out, out)

fb, rc, out, _ = c5(["--board", "heater", "--sync-test", "--listen", "2",
                     "--parity", "none"], "/dev/ttyS4")
check("C5 --parity none: 'C' at 8N1", rc == 0 and fb.events == ["C"]
      and last_trace == ["8N1", "8N1"], out)

# F37: refused, never sent
for argv0, argv in (("ad5x-flash-iap", ["--f37", "--detect"]),
                    ("ad5x-flash-iap", ["--f37", "--write", HEATER_HEX]),
                    ("ad5x-flash-ifs", ["--f37", "--detect"])):
    fb, rc, out, _ = c5(["--board", "heater", "--listen", "1"] + argv,
                        "/dev/ttyS4", argv0=argv0)
    check("C5 %s %s: refused, exit 8, nothing written" % (argv0,
                                                          " ".join(argv[:2])),
          rc == 8 and fb.rx == b"" and "F37 is never sent" in out, out)
fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX, "--listen",
                     "2", "--no-f37"], "/dev/ttyS4", argv0="ad5x-flash-ifs")
c5_common("C5 as ad5x-flash-ifs on /dev/ttyS4", fb)
check("C5 as ad5x-flash-ifs on /dev/ttyS4: written, no F37, 'A' sent",
      rc == 0 and written(fb, HEATER_IMG), out)

# By default on a Creator 5 (os-release), without --printer
for rel in (REL_C5, REL_C5PRO):
    fb, rc, out, _ = c5(["--board", "heater", "--write", HEATER_HEX,
                         "--listen", "2"], "/dev/ttyS4", release=rel,
                        printer=False)
    check("C5 by os-release %s: the Creator 5's flash"
          % os.path.basename(rel), rc == 0 and written(fb, HEATER_IMG), out)
    for argv0, argv in (("ad5x-flash-ifs", [HEATER_HEX]),
                        ("ad5x-flash-iap", ["-p", "/dev/ttyS4", HEATER_HEX]),
                        ("ad5x-flash-iap", [HEATER_HEX, "--dry-run"])):
        fb, rc, out, _ = c5(argv, "/dev/ttyS4", release=rel, printer=False,
                            argv0=argv0, lock=None)
        check("C5 by os-release, AD5X arguments %s %s: usage error, "
              "nothing written" % (argv0, " ".join(argv)),
              rc == 8 and fb.rx == b"", out)
fb, rc, out, _ = c5(["--board", "heater", "--detect", "--listen", "1"],
                    "/dev/ttyS4", release=REL_AD5X)
check("C5 --printer creator5 on an AD5X: refused, nothing written",
      rc == 8 and fb.rx == b"" and "this is an AD5X" in out, out)

# Images that don't fit
for name, path, board in (("heater image on the level board", HEATER_HEX,
                           "level"),
                          ("level image on the heater board", LEVEL_HEX,
                           "heater"),
                          ("an image at 0x08004000 (the AD5X IFS's) on the "
                           "toolhead", IFS_HEX, "toolhead"),
                          ("a .bin", BIN, "heater")):
    fb, rc, out, _ = c5(["--board", board, "--write", path, "--listen",
                         "1"], C5_PORTS[new.c5_board_name(board)])
    check("C5 %s: refused, exit 8, nothing written" % name,
          rc == 8 and fb.rx == b"", out)
bad_sp, _ = make_hex("bad-sp.hex", 0x08010000, 0x20010000, 3000)
bad_end, _ = make_hex("bad-end.hex", 0x08004000, 0x20004000, 0xC001)
for name, path, board, why in (
        ("stack 0x20010000", bad_sp, "eheaterboard", "stack pointer"),
        ("past the level board's flash", bad_end, "levelboard", "past")):
    rc, out, err, _ = run_tool(NEW, ["--printer", "creator5", "--board",
                                     board, "--check-image", path],
                               release=REL_C5)
    check("C5 --check-image, %s: refused" % name, rc == 8 and why in err,
          out + err)
rc, out, err, _ = run_tool(NEW, ["--printer", "creator5", "--board", "level",
                                 "--check-image", LEVEL_HEX], release=REL_C5)
check("C5 --check-image, fits: exit 0", rc == 0 and "3 frames" in out,
      out + err)

# Usage
for argv in ([], ["--board", "heater"], ["--board", "main", "--detect"],
             ["--board", "heater", "--detect", "--sync-test"],
             ["--board", "heater", "--detect", "--listen", "0"],
             ["--board", "heater", "--start", "--detect"],
             ["--board", "heater", "--det"]):
    rc, out, err, _ = run_tool(NEW, ["--printer", "creator5"] + argv,
                               release=REL_C5)
    check("C5 usage %s: exit 8" % " ".join(argv), rc == 8, out + err)
check("C5 --listen default 24 s", new.C5_LISTEN_S == 24.0)
check("C5 os_release_printer: as lib/printer.sh",
      [new.os_release_printer(p) for p in (REL_AD5X, REL_NONE, REL_MISSING,
                                           REL_C5, REL_C5PRO, REL_OTHER)]
      == ["ad5x", "ad5x", "ad5x", "creator5", "creator5", "noble"])


# 3. kiln-boards-flash
def entry_env(work, ports, wake_status="started", wake_version="v-test"):
    bins = os.path.join(work, "bin")
    os.makedirs(bins, exist_ok=True)
    with open(os.path.join(bins, "flasher"), "w") as f:
        f.write("#!/bin/sh\nexec '%s' -c '%s' '%s' ad5x-flash-iap '{}' \"$@\"\n"
                % (sys.executable, RUNNER.replace("'", "'\\''"), NEW))
    calls = os.path.join(work, "wake-calls")
    with open(os.path.join(bins, "wake"), "w") as f:
        f.write('#!/bin/sh\necho "$*" >> "%s"\nb=\nst=\n'
                'while [ $# -gt 0 ]; do case "$1" in --board) b=$2;; '
                '--state) st=$2;; esac; shift; done\n'
                'mkdir -p "$st"\nprintf "status=%%s\\nversion=%%s\\n" '
                '"${STUB_STATUS:-%s}" "${STUB_VERSION:-%s}" > "$st/$b"\n'
                'echo "$b x $STUB_STATUS"\n' % (calls, wake_status,
                                                wake_version))
    for n in ("flasher", "wake"):
        os.chmod(os.path.join(bins, n), 0o755)
    env = dict(os.environ)
    env.update(KILN_FLASH_IAP=os.path.join(bins, "flasher"),
               KILN_BOARDS_WAKE=os.path.join(bins, "wake"),
               KILN_BOARDS_LISTEN="2", KILN_RUN=os.path.join(work, "run"),
               KILN_MB_LOCK=os.path.join(work, "run", "mainboard", "lock"),
               AD5X_LIB=LIB, KILN_OS_RELEASE=REL_C5,
               TERMIOS_TRACE=os.path.join(work, "termios"),
               KILN_PORT_HEATER=ports.get("eheaterboard", "/nonexistent/4"),
               KILN_PORT_TOOLHEAD=ports.get("eboard", "/nonexistent/5"),
               KILN_PORT_LEVEL=ports.get("levelboard", "/nonexistent/7"))
    return env, calls


def bundle(work, files=None, version="v-test", sums=True):
    d = os.path.join(work, "bundle")
    os.makedirs(d, exist_ok=True)
    files = files or {"heaterboard.hex": HEATER_HEX, "eboard.hex": TOOL_HEX,
                      "levelboard.hex": LEVEL_HEX}
    lines = []
    for name, src in files.items():
        shutil.copy(src, os.path.join(d, name))
        with open(src, "rb") as f:
            lines.append("%s  %s\n" % (hashlib.sha256(f.read()).hexdigest(),
                                       name))
    if sums:
        with open(os.path.join(d, "SHA256SUMS"), "w") as f:
            f.writelines(lines)
    if version:
        with open(os.path.join(d, "VERSION"), "w") as f:
            f.write(version + "\n")
    return d


def entry(args, fakes=None, env_kw=None, **kw):
    """Runs kiln-boards-flash with fake boards (name: Fake kwargs)"""
    work = tempfile.mkdtemp(dir=TMP)
    boards = {}
    for name, fkw in (fakes or {}).items():
        k = dict(banner=True,
                 a_reply=b"\x01" if name == "levelboard" else ACK)
        k.update(fkw)
        boards[name] = Fake(**k)
        boards[name].start()
    env, calls = entry_env(work, {n: b.path for n, b in boards.items()},
                           **(env_kw or {}))
    env.update(kw.pop("env", {}))
    args = [a(work) if callable(a) else a for a in args]
    t0 = time.monotonic()
    p = subprocess.run(["sh", ENTRY] + args, capture_output=True, text=True,
                       env=env, timeout=300, check=False)
    for b in boards.values():
        b.close()
    wake = ""
    if os.path.exists(calls):
        with open(calls) as f:
            wake = f.read()
    return p.returncode, p.stdout + p.stderr, boards, wake, \
        time.monotonic() - t0, work


ALL3 = {"eheaterboard": {}, "eboard": {}, "levelboard": {}}

rc, out, b, wake, took, work = entry(["kiln", "--bundle", bundle], ALL3)
check("entry kiln: all three written, exit 0", rc == 0
      and written(b["eheaterboard"], HEATER_IMG)
      and written(b["eboard"], TOOL_IMG)
      and written(b["levelboard"], LEVEL_IMG), out)
check("entry kiln: verified with kiln-boards-wake, each board in turn",
      [ln.split()[1] for ln in wake.splitlines()]
      == ["eheaterboard", "eboard", "levelboard"], wake)
check("entry kiln: the log", os.path.exists(os.path.join(
    work, "run", "boards-flash.log")))
check("entry kiln: no F37 anywhere",
      all("F37" not in f.events for f in b.values()))

# Order: heater, toolhead, level whatever the order named
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", bundle, "level", "heater", "toolhead"], ALL3)
check("entry kiln level heater toolhead: written heater, toolhead, level",
      rc == 0 and [ln.split()[1] for ln in wake.splitlines()]
      == ["eheaterboard", "eboard", "levelboard"], wake + out)

rc, out, b, wake, took, work = entry(["kiln", "--bundle", bundle, "level"],
                                     ALL3)
check("entry kiln level: only the level board",
      rc == 0 and b["eheaterboard"].rx == b"" and b["eboard"].rx == b""
      and written(b["levelboard"], LEVEL_IMG), out)

# Checked before anything is written
def bad_sum(work):
    d = bundle(work)
    with open(os.path.join(d, "levelboard.hex"), "a") as f:
        f.write("\n")
    return d


rc, out, b, wake, took, work = entry(["kiln", "--bundle", bad_sum], ALL3)
check("entry kiln, level image not its checksum: nothing written at all",
      rc == 1 and all(f.rx == b"" for f in b.values())
      and "doesn't match SHA256SUMS" in out, out)

rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", lambda w: bundle(w, files={
        "heaterboard.hex": HEATER_HEX, "eboard.hex": TOOL_HEX,
        "levelboard.hex": HEATER_HEX})], ALL3)
check("entry kiln, level image for another board: nothing written at all",
      rc == 1 and all(f.rx == b"" for f in b.values())
      and "not an image for the levelboard" in out, out)

rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", lambda w: bundle(w, sums=False)], ALL3)
check("entry kiln, no SHA256SUMS: nothing written",
      rc == 1 and all(f.rx == b"" for f in b.values()), out)
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", lambda w: bundle(w, version=None)], ALL3)
check("entry kiln, no VERSION: nothing written",
      rc == 1 and all(f.rx == b"" for f in b.values()), out)
rc, out, b, wake, took, work = entry(["kiln"], ALL3,
                                     env={"KILN_BOARDS_FW": "/nonexistent"})
check("entry kiln, no bundle in the image: nothing written",
      rc == 1 and "no folder /nonexistent" in out, out)

# A failure stops the rest
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", bundle],
    {"eheaterboard": {"frame_replies": {1: [None]}}, "eboard": {},
     "levelboard": {}})
check("entry kiln, heater frame unanswered: toolhead and level untouched",
      rc == 1 and b["eboard"].rx == b"" and b["levelboard"].rx == b""
      and wake == "" and "flashing failed" in out, out)
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", bundle],
    {"eheaterboard": {}, "eboard": {"banner": False}, "levelboard": {}})
check("entry kiln, toolhead not in its boot stage: stops, level untouched",
      rc == 1 and written(b["eheaterboard"], HEATER_IMG)
      and b["eboard"].rx == b"" and b["levelboard"].rx == b""
      and "not waiting in its boot stage" in out, out)
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", bundle], ALL3, env={"STUB_VERSION": "v-other"})
check("entry kiln, the heater runs another version: stops",
      rc == 1 and b["eboard"].rx == b"" and "not v-test" in out, out)
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", bundle], ALL3, env={"STUB_STATUS": "no-app"})
check("entry kiln, no identify after the write: stops",
      rc == 1 and b["eboard"].rx == b"" and "doesn't answer" in out, out)
rc, out, b, wake, took, work = entry(
    ["kiln", "--bundle", bundle, "level"],
    {"levelboard": {"a_reply": ACK}})
check("entry kiln, level start not confirmed: kiln-boards-wake checks it "
      "with the full listen", rc == 0 and "--listen 2 " in wake, wake + out)


# Stock's images
def stock(work, md5=True, bad=False):
    d = os.path.join(work, "control")
    os.makedirs(d)
    lines = []
    for name, src in (("heaterBoard.hex", HEATER_HEX),
                      ("eBoard.hex", TOOL_HEX),
                      ("levelBoard.hex", LEVEL_HEX)):
        shutil.copy(src, os.path.join(d, name))
        with open(src, "rb") as f:
            h = hashlib.md5(f.read()).hexdigest()
        lines.append("%s  ./%s\n" % ("0" * 32 if bad and name[0] == "e"
                                     else h, name))
    if md5:
        with open(os.path.join(d, "md5sum.list"), "w") as f:
            f.writelines(lines)
    return d


rc, out, b, wake, took, work = entry(["stock", stock], ALL3,
                                     env={"STUB_VERSION": "stock-v"})
check("entry stock: all three written from stock's file names",
      rc == 0 and written(b["eheaterboard"], HEATER_IMG)
      and written(b["eboard"], TOOL_IMG)
      and written(b["levelboard"], LEVEL_IMG), out)
rc, out, b, wake, took, work = entry(
    ["stock", lambda w: stock(w, bad=True)], ALL3)
check("entry stock, eBoard.hex not its md5: nothing written",
      rc == 1 and all(f.rx == b"" for f in b.values())
      and "md5sum.list" in out, out)
rc, out, b, wake, took, work = entry(
    ["stock", lambda w: stock(w, md5=False), "heater"], ALL3)
check("entry stock without md5sum.list: said, then written",
      rc == 0 and "no md5sum.list entry" in out
      and written(b["eheaterboard"], HEATER_IMG), out)

# detect and sync-test
rc, out, b, wake, took, work = entry(
    ["detect"], {"eheaterboard": {}, "eboard": {"banner": False},
                 "levelboard": {"first": 0.6}})
check("entry detect: nothing written, one line each, exit 1",
      rc == 1 and all(f.rx == b"" for f in b.values())
      and "eheaterboard %s boot-stage" % b["eheaterboard"].path in out
      and "eboard %s quiet" % b["eboard"].path in out
      and "levelboard %s boot-stage" % b["levelboard"].path in out, out)
check("entry detect: all at once (%.1f s)" % took, took < 4.5)
rc, out, b, wake, took, work = entry(["detect"], ALL3)
check("entry detect, all waiting: exit 0", rc == 0, out)
rc, out, b, wake, took, work = entry(["sync-test", "toolhead"], ALL3)
check("entry sync-test toolhead: 'C' only on the toolhead",
      rc == 0 and b["eboard"].rx == b"C" and b["eheaterboard"].rx == b""
      and "power-cycle" in out, out)

# Usage, the printer, the lock
for args in ([], ["flash"], ["sync-test"], ["sync-test", "heater", "level"],
             ["kiln", "mainboard"], ["stock"]):
    rc, out, b, wake, took, work = entry(args)
    check("entry usage %r: exit 2" % (args,), rc == 2, out)
rc, out, b, wake, took, work = entry(["detect"], ALL3,
                                     env={"KILN_OS_RELEASE": REL_AD5X})
check("entry on an AD5X: exit 2, nothing written",
      rc == 2 and all(f.rx == b"" for f in b.values()), out)
work = tempfile.mkdtemp(dir=TMP)
os.makedirs(os.path.join(work, "run"))
held = os.open(os.path.join(work, "run", "boards-flash.lock"),
               os.O_RDWR | os.O_CREAT)
fcntl.flock(held, fcntl.LOCK_EX)
rc, out, b, wake, took, _ = entry(["detect"], ALL3,
                                  env={"KILN_RUN": os.path.join(work, "run")})
os.close(held)
check("entry while another runs: exit 3, nothing written",
      rc == 3 and all(f.rx == b"" for f in b.values()), out)

shutil.rmtree(TMP)
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
