#!/usr/bin/env python3
"""tools/flash_gd32.py (kiln-flash-gd32), the Creator 5 main board's
flasher, against a fake GD32 ROM boot loader on a pty and a fake
/sys/class/gpio (tools/isp_harness.py).

The fake answers only after an NRST release with BOOT0 high (it reads the
traced pin writes), speaks the USART boot loader protocol (sync, Get, Get
Version, Get ID, Read Memory, Write Memory, Erase, Extended Erase; ACK
0x79, NACK 0x1F, complements and XOR checksums checked), keeps a flash
image with erase-to-0xFF and program-clears-bits, and the flash
controller's option byte registers.

Checked: the install (Creator 5 image only), sync (first try, late, NACK,
none), every command and its NACK, a timeout in the middle of a read,
--identify (read only), --read into a file (and never over one),
--verify (match, mismatch), --write round trips (Extended Erase and the
one-byte Erase; the vector table written last; only the sectors needed;
never a mass erase, never outside the main flash), a write the chip
doesn't take (read-back mismatch), protected chips refused before any
erase or write (SPC low and high, SCR, DCRP and secure areas, write
protection, a pending option byte change, other boot addresses, option
bytes unreadable), an image that isn't one, the main board's lock and the
port held (by another: nothing done; by the flasher while it works), not a
Creator 5, usage errors, and BOOT0 low with an NRST pulse at the end of
every run that raised it, including SIGINT, SIGTERM and SIGHUP.

Nothing here touches a serial port, a GPIO or /run of the computer.

usage: python3 tools/test_flash_gd32.py
"""
import fcntl
import json
import os
import shutil
import signal
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import isp_harness as H  # noqa: E402

TOOL = os.path.join(ROOT, "tools", "flash_gd32.py")
POST = os.path.join(ROOT, "buildroot", "board", "creator5", "post-build.sh")
POST_SHARED = os.path.join(ROOT, "buildroot", "board", "common", "post-build.sh")
SYSMK = os.path.join(ROOT, "buildroot", "package", "ad5x-system",
                     "ad5x-system.mk")

fails = 0


def check(name, cond, info=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and info:
        print("     " + str(info).replace("\n", "\n     "))
    fails += not cond


TMP = tempfile.mkdtemp(prefix="test_flash_gd32.")

ACK, NACK = 0x79, 0x1F
FLASH_BASE, SECTOR = 0x08000000, 4096
FMC = 0x52002000
DENSITY = 0x1FF0F7E0
OB = {"OBSTAT0_EFT": 0x1C, "OBSTAT0_MDF": 0x20, "DCRPADDR_EFT": 0x28,
      "SCRADDR_EFT": 0x30, "WP_EFT": 0x38, "BTADDR_EFT": 0x40}
# Our unit's values (register dump state (a), 2026-12-09)
STOCK_OB = {"OBSTAT0_EFT": 0x01C6AAD0, "OBSTAT0_MDF": 0x01C6AAD0,
            "DCRPADDR_EFT": 0xFF, "SCRADDR_EFT": 0xFF,
            "WP_EFT": 0x3FFFFFFF, "BTADDR_EFT": 0x1FF00800}
# What the real ROM boot loader answers at those addresses (the probe,
# 2026-12-09): only OBSTAT0_EFT is the live register; BTADDR_EFT NACKed
ROM_VIEW = {"OBSTAT0_EFT": 0x01C6AAD0, "OBSTAT0_MDF": 0xD0,
            "DCRPADDR_EFT": 0xFF, "SCRADDR_EFT": 0xFF, "WP_EFT": 0xFF,
            "BTADDR_EFT": None}
ALL_CMDS = (0x00, 0x01, 0x02, 0x11, 0x21, 0x31, 0x44, 0x63, 0x73, 0x82,
            0x92)
NEVER = {0x21, 0x63, 0x73, 0x82, 0x92, 0x50, 0x51, 0xA1}
READ_ONLY = {0x00, 0x01, 0x02, 0x11}
KIB = 64                                   # the fake's flash size


def xor(data):
    x = 0
    for b in data:
        x ^= b
    return x


def image(size, sp=0x2400B340, seed=1):
    data = bytearray((i * 13 + seed) & 0xFF for i in range(size))
    struct.pack_into("<II", data, 0, sp, FLASH_BASE + 0x3B9)
    return bytes(data)


STOCK = image(46600, seed=5)               # like mainBoardGD.bin, 45.5 KB


class FakeRom(H.PtyFake):
    """The GD32's ROM boot loader behind USART0.

    commands: what Get lists. ob: option byte registers by name (None:
    NACKed). sync_from: sync attempts (0x7F after a reset) ignored first;
    sync_reply: the answer (None: none). nack: command codes NACKed.
    silent: (code, n) the n-th such command gets its first ACK and then
    nothing. sig: (code, n, signal) sent to the tool at that command.
    read_protect: flash reads NACKed. drop_writes: addresses whose writes
    are ACKed but not done. probe: paths tried with flock at the first
    Get."""

    def __init__(self, commands=ALL_CMDS, ob=None, sync_from=0,
                 sync_reply=ACK, nack=(), silent=None, sig=None,
                 read_protect=False, drop_writes=(), probe=(),
                 density=KIB << 16, flash=STOCK):
        super().__init__()
        self.commands = bytes(commands)
        self.ob = dict(ROM_VIEW if ob is None else ob)
        self.sync_from, self.sync_reply = sync_from, sync_reply
        self.nack, self.silent, self.sig = set(nack), silent, sig
        self.read_protect = read_protect
        self.drop_writes = set(drop_writes)
        self.probe, self.probed = probe, {}
        self.density = density
        self.flash = bytearray(b"\xff" * (KIB * 1024))
        self.flash[:len(flash)] = flash
        self.codes, self.events = [], []
        self.writes, self.erases = [], []
        self.app_rx = bytearray()
        self.resets, self.syncs = 0, 0
        self.counts = {}
        self.trace_path = None
        self.gen = None
        self.need = 0

    def state(self):
        lines = H.read_trace(self.trace_path)
        return H.chip_state(lines, self.gpio.initial)

    def process(self, buf):
        mode, resets, _ = self.state()
        if resets != self.resets:
            self.resets = resets
            self.gen = None
        if mode != "rom":
            self.app_rx += buf
            del buf[:]
            return
        if self.gen is None:
            self.gen = self.rom()
            self.need = next(self.gen)
        while len(buf) >= self.need:
            chunk = bytes(buf[:self.need])
            del buf[:self.need]
            self.need = self.gen.send(chunk)

    def mem(self, addr, n):
        if FLASH_BASE <= addr and addr + n <= FLASH_BASE + len(self.flash):
            if self.read_protect:
                return None
            return bytes(self.flash[addr - FLASH_BASE:addr - FLASH_BASE + n])
        if n == 4 and addr == DENSITY and self.density is not None:
            return struct.pack("<I", self.density)
        for name, off in OB.items():
            if addr == FMC + off and n == 4 and self.ob.get(name) is not None:
                return struct.pack("<I", self.ob[name])
        return None

    def rom(self):
        while True:     # sync: 0x7F as the first byte after a reset
            b = yield 1
            if b != b"\x7f":
                self.events.append("junk %s" % b.hex())
                continue
            self.syncs += 1
            if self.syncs <= self.sync_from or self.sync_reply is None:
                continue
            self.send([self.sync_reply])
            if self.sync_reply == ACK:
                break
        self.events.append("sync")
        while True:
            c = yield 2
            code = c[0]
            if c[0] ^ c[1] != 0xFF:
                self.events.append("bad complement %s" % c.hex())
                self.send([NACK])
                continue
            self.codes.append(code)
            n = self.counts[code] = self.counts.get(code, 0) + 1
            if self.probe and not self.probed:
                for p in self.probe:
                    fd = os.open(p, os.O_RDWR | os.O_NOCTTY)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        self.probed[p] = "free"
                    except BlockingIOError:
                        self.probed[p] = "held"
                    os.close(fd)
            if self.sig and self.sig[:2] == (code, n):
                self.proc.send_signal(self.sig[2])
                yield 10 ** 9           # never answers again
            if code in self.nack or code not in self.commands:
                self.send([NACK])
                continue
            self.send([ACK])
            if self.silent == (code, n):
                yield 10 ** 9
            if code == 0x00:
                self.send(bytes([len(self.commands), 0x31]) + self.commands
                          + bytes([ACK]))
            elif code == 0x01:
                self.send([0x31, 0, 0, ACK])
            elif code == 0x02:
                self.send([1, 0x04, 0x6A, ACK])
            elif code == 0x11:
                a = yield 5
                addr = struct.unpack(">I", a[:4])[0]
                data = self.mem(addr, 4)  # the address alone first
                if xor(a[:4]) != a[4] or self.mem(addr, 1) is None and \
                        data is None:
                    self.send([NACK])
                    continue
                self.send([ACK])
                ln = yield 2
                if ln[0] ^ ln[1] != 0xFF:
                    self.send([NACK])
                    continue
                data = self.mem(addr, ln[0] + 1)
                if data is None:
                    self.send([NACK])
                    continue
                self.send([ACK])
                self.events.append("read %08x %d" % (addr, ln[0] + 1))
                self.send(data)
            elif code == 0x31:
                a = yield 5
                addr = struct.unpack(">I", a[:4])[0]
                inside = FLASH_BASE <= addr < FLASH_BASE + len(self.flash)
                if xor(a[:4]) != a[4] or not inside:
                    self.events.append("write refused %08x" % addr)
                    self.send([NACK])
                    continue
                self.send([ACK])
                nb = yield 1
                d = yield nb[0] + 2
                data, cs = d[:-1], d[-1]
                if xor(nb + data) != cs:
                    self.send([NACK])
                    continue
                self.writes.append((addr, len(data)))
                if addr not in self.drop_writes:
                    off = addr - FLASH_BASE
                    for i, v in enumerate(data):
                        self.flash[off + i] &= v
                self.send([ACK])
            elif code == 0x44:
                h = yield 2
                cnt = struct.unpack(">H", h)[0]
                if cnt >= 0xFFF0:
                    cs = yield 1
                    self.events.append("SPECIAL ERASE %04x" % cnt)
                    self.send([NACK])
                    continue
                p = yield 2 * (cnt + 1)
                cs = yield 1
                if xor(h + p) != cs[0]:
                    self.send([NACK])
                    continue
                pages = list(struct.unpack(">%dH" % (cnt + 1), p))
                self.do_erase(pages)
            elif code == 0x43:
                h = yield 1
                if h[0] == 0xFF:
                    cs = yield 1
                    self.events.append("GLOBAL ERASE")
                    self.send([NACK])
                    continue
                p = yield h[0] + 1
                cs = yield 1
                if xor(h + p) != cs[0]:
                    self.send([NACK])
                    continue
                self.do_erase(list(p))

    def do_erase(self, pages):
        self.erases.append(pages)
        for s in pages:
            if s * SECTOR < len(self.flash):
                self.flash[s * SECTOR:(s + 1) * SECTOR] = b"\xff" * SECTOR
        self.send([ACK])


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def release(name, codename):
    path = os.path.join(TMP, "os-release." + name)
    with open(path, "w") as f:
        f.write('NAME="Kiln OS"\n' + (
            'VERSION_CODENAME="%s"\n' % codename if codename else ""))
    return path


REL_C5 = release("c5", "Creator5")
REL_C5PRO = release("c5pro", "Creator5Pro")
REL_AD5X = release("ad5x", "AD5X")
REL_NONE = release("none", None)


def write_file(name, data):
    path = os.path.join(TMP, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


NEW_IMG = image(10000, seed=9)              # 3 sectors, 40 blocks
NEW_BIN = write_file("klipper.bin", NEW_IMG)
STOCK_BIN = write_file("stock.bin", STOCK)
BAD_BIN = write_file("bad.bin", b"\x00" * 64)
EMPTY_BIN = write_file("empty.bin", b"")
BIG_BIN = write_file("big.bin", image(12 * 1024 * 1024))


def run(argv, fake=None, rel=REL_C5, gpio_kw=None, hold_lock=False,
        hold_port=False, app=None):
    """The tool against fake; returns the result dict with the fake. app:
    the running application's option bytes (default STOCK_OB), or
    {"error": text} when it doesn't answer"""
    tmp = tempfile.mkdtemp(dir=TMP)
    app_file = os.path.join(tmp, "app.json")
    with open(app_file, "w") as f:
        json.dump(STOCK_OB if app is None else app, f)
    gpio = H.FakeGpio(tmp, **(gpio_kw or {}))
    lock = os.path.join(tmp, "run", "lock")
    os.makedirs(os.path.dirname(lock))
    fake = fake or FakeRom()
    fake.probe = tuple(lock if p == "LOCK" else fake.path if p == "PORT"
                       else p for p in fake.probe)
    held = []
    if hold_lock:
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        held.append(fd)
    if hold_port:
        fd = os.open(fake.path, os.O_RDWR | os.O_NOCTTY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        held.append(fd)
    argv = [a.replace("TMPDIR", tmp) for a in argv]
    r = H.run_tool(TOOL, ["--lock", lock] + argv, fake, gpio, tmp,
                   argv0="kiln-flash-gd32", env={"KILN_OS_RELEASE": rel,
                                                 "KILN_FLASH_GD32_APP":
                                                 app_file})
    for fd in held:
        os.close(fd)
    fake.close()
    r["fake"] = fake
    r["tmp"] = tmp
    r["levels"] = (gpio.value(H.NRST), gpio.value(H.BOOT0))
    r["pins"] = [x for x in r["trace"] if x[:1].isdigit()]
    r["state"] = H.chip_state(r["trace"], gpio.initial)
    return r


def pins_touched(r):
    return bool(r["pins"])


def boot0_restored(r):
    """Every BOOT0 high is followed by BOOT0 low and then an NRST pulse;
    the chip ends running its application with BOOT0 low"""
    pins = r["pins"]
    highs = [i for i, x in enumerate(pins) if x == "50 value 1"]
    if not highs:
        return r["levels"][1] == "0"
    lows = [i for i, x in enumerate(pins) if x == "50 value 0"
            and i > highs[-1]]
    if not lows:
        return False
    after = pins[lows[0]:]
    pulse = ("49 value 0" in after and "49 value 1" in after and
             after.index("49 value 0") < len(after) - 1 -
             after[::-1].index("49 value 1"))
    return (pulse and r["levels"] == ("1", "0") and
            r["state"][0] == "app")


def nothing_written(r):
    f = r["fake"]
    return not f.writes and not f.erases and not (set(f.codes) & {
        0x31, 0x43, 0x44})


def never_sent(r):
    f = r["fake"]
    return (not set(f.codes) & NEVER and not any(
        e.startswith(("SPECIAL", "GLOBAL", "write refused", "bad"))
        for e in f.events))


def show(r):
    return "rc %s\nout %s\nerr %s\nevents %s" % (
        r["rc"], r["out"][-1500:], r["err"][-800:], r["fake"].events[-8:])


# 1. Static
check("syntax", compile(slurp(TOOL), TOOL, "exec") is not None)
check("executable", os.access(TOOL, os.X_OK))
post = slurp(POST)
check("Creator 5 post-build installs kiln-flash-gd32",
      "/../tools/flash_gd32.py\" \\\n\t\"$1/usr/bin/kiln-flash-gd32\""
      in post)
check("the shared post-build doesn't (the AD5X's)", "flash_gd32" not in
      slurp(POST_SHARED))
check("ad5x-system installs the shared mainboard_isp.py",
      "/usr/lib/ad5x/mainboard_isp.py" in slurp(SYSMK))

# 2. --identify: read only
r = run(["--identify"], FakeRom(probe=("LOCK", "PORT")))
f = r["fake"]
check("identify: done", r["rc"] == 0, show(r))
check("identify: commands, ID, option bytes, vector table printed",
      "commands 00 01 02 11 21 31 44 63 73 82 92" in r["out"]
      and "Chip ID: 0x046A" in r["out"] and "SPC 0xAA (no protection)"
      in r["out"] and "stack 0x2400B340, reset 0x080003B9" in r["out"]
      and "BOOT0 low -> 0x08000000, high -> 0x1FF00000" in r["out"]
      and "Writing would be allowed" in r["out"], r["out"])
check("identify: only read-only commands", set(f.codes) <= READ_ONLY,
      f.codes)
check("identify: nothing written", nothing_written(r))
check("identify: 8E1 on the port", r["termios"][-1] == "termios 8E1",
      r["termios"])
check("identify: BOOT0 high, then NRST low and high, before the sync",
      r["pins"][:5] == ["50 direction out", "49 direction out",
                        "50 value 1", "49 value 0", "49 value 1"],
      r["pins"])
check("identify: BOOT0 low and NRST pulsed at the end", boot0_restored(r),
      r["pins"])
check("identify: the lock and the port held while it works",
      f.probed and all(v == "held" for v in f.probed.values()), f.probed)
check("identify: the chip runs its application afterwards",
      r["state"][0] == "app" and r["state"][1] == 2, r["state"])
check("identify: 300 ms from NRST release to the sync",
      "sleep 0.2" in r["trace"] and "sleep 0.1" in r["trace"])

r = run(["--identify"], FakeRom(ob={k: None for k in STOCK_OB},
                                density=None))
check("identify, option bytes NACKed: still done, writing refused",
      r["rc"] == 0 and "REFUSED: OBSTAT0_EFT not readable" in r["out"]
      and "not readable, assuming 3840 KiB" in r["out"], show(r))
r = run(["--identify"], FakeRom(read_protect=True,
                                ob=dict(STOCK_OB, OBSTAT0_EFT=0x01C6BBD0,
                                        OBSTAT0_MDF=0x01C6BBD0)))
check("identify, read protection: reported", r["rc"] == 0 and
      "SPC 0xBB (low)" in r["out"] and "not readable, NACK" in r["out"],
      show(r))
r = run(["--identify"], gpio_kw=dict(exported=False))
check("identify, pins not exported yet: exports them, done",
      r["rc"] == 0 and "export 50" in r["trace"] and boot0_restored(r),
      show(r))

# 3. Sync
r = run(["--identify"], FakeRom(sync_from=1))
check("sync on the second try", r["rc"] == 0 and r["state"][1] == 3
      and "try 2" in r["out"], show(r))
r = run(["--identify"], FakeRom(sync_reply=None))
check("no answer to 0x7F: three tries, fails", r["rc"] == 1 and
      r["out"].count("no answer to 0x7F") == 3 and boot0_restored(r),
      show(r))
r = run(["--identify"], FakeRom(sync_reply=NACK))
check("0x7F NACKed: fails", r["rc"] == 1 and "answered with 0x1F" in
      r["out"] and boot0_restored(r), show(r))

# 4. Each command NACKed, a timeout
for code, name in ((0x00, "Get"), (0x01, "Get Version"), (0x02, "Get ID")):
    r = run(["--identify"], FakeRom(nack=(code,)))
    check("%s NACKed: fails, BOOT0 restored" % name, r["rc"] == 1 and
          "%s: NACK" % name in r["err"] and boot0_restored(r), show(r))
r = run(["--read", "TMPDIR/x.bin"], FakeRom(nack=(0x11,)))
check("Read Memory NACKed: fails, no file", r["rc"] == 1 and not
      os.path.exists(os.path.join(r["tmp"], "x.bin")) and
      boot0_restored(r), show(r))
r = run(["--read", "TMPDIR/x.bin"], FakeRom(silent=(0x11, 20)))
check("Read Memory without an answer: fails, BOOT0 restored",
      r["rc"] == 1 and "no answer" in r["err"] and boot0_restored(r)
      and not os.path.exists(os.path.join(r["tmp"], "x.bin")), show(r))

# 5. --read
r = run(["--read", "TMPDIR/backup.bin"])
data = slurp(os.path.join(r["tmp"], "backup.bin"), "rb") \
    if r["rc"] == 0 else b""
check("read: the whole flash (density word) into the file",
      r["rc"] == 0 and data == bytes(r["fake"].flash) and
      len(data) == KIB * 1024, show(r))
check("read: read only", set(r["fake"].codes) <= READ_ONLY and
      nothing_written(r) and boot0_restored(r))
r = run(["--read", "TMPDIR/part.bin", "--length", "0x1001"])
data = slurp(os.path.join(r["tmp"], "part.bin"), "rb") \
    if r["rc"] == 0 else b""
check("read --length 0x1001", r["rc"] == 0 and data == STOCK[:0x1001],
      show(r))
r = run(["--read", "TMPDIR/x.bin", "--length", str(KIB * 1024 + 1)])
check("read --length beyond the flash: usage", r["rc"] == 2, show(r))
exists = write_file("exists.bin", b"keep")
r = run(["--read", exists])
check("read into an existing file: refused, nothing done",
      r["rc"] == 3 and not pins_touched(r) and not r["fake"].rx and
      slurp(exists, "rb") == b"keep", show(r))
r = run(["--read", "TMPDIR/p.bin"], FakeRom(read_protect=True))
check("read, flash NACKed: fails", r["rc"] == 1 and "read protection" in
      r["err"] and boot0_restored(r), show(r))

# 6. --verify
r = run(["--verify", STOCK_BIN])
check("verify: match", r["rc"] == 0 and "Verified" in r["out"] and
      set(r["fake"].codes) <= READ_ONLY, show(r))
r = run(["--verify", NEW_BIN])
check("verify: mismatch", r["rc"] == 1 and "MISMATCH" in r["out"] and
      "the first at 0x08000008" in r["out"] and nothing_written(r), show(r))

# 7. --write round trips
for label, cmds in (("Extended Erase", ALL_CMDS),
                    ("Erase 0x43", tuple(c if c != 0x44 else 0x43
                                         for c in ALL_CMDS))):
    r = run(["--write", NEW_BIN], FakeRom(commands=cmds,
                                          probe=("LOCK", "PORT")))
    f = r["fake"]
    want = NEW_IMG + b"\xff" * (-len(NEW_IMG) % 8)
    check("write (%s): done" % label, r["rc"] == 0 and
          "Written and verified" in r["out"], show(r))
    check("write (%s): the flash holds the image, the rest erased" % label,
          bytes(f.flash[:len(want)]) == want and
          bytes(f.flash[len(want):3 * SECTOR]) == b"\xff" *
          (3 * SECTOR - len(want)) and
          bytes(f.flash[3 * SECTOR:len(STOCK)]) == STOCK[3 * SECTOR:])
    check("write (%s): sectors 0-2 erased, nothing else" % label,
          f.erases == [[0, 1, 2]] and (0x44 if cmds == ALL_CMDS else 0x43)
          in f.codes, f.erases)
    check("write (%s): 256-byte blocks inside the flash, the vector table "
          "last" % label, f.writes[-1] == (FLASH_BASE, 256) and
          all(FLASH_BASE <= a and n <= 256 and n % 4 == 0
              for a, n in f.writes) and len(f.writes) == 40, f.writes[-3:])
    check("write (%s): read back after the last write" % label,
          f.events[-1].startswith("read") and never_sent(r))
    check("write (%s): BOOT0 restored, lock and port held" % label,
          boot0_restored(r) and all(v == "held" for v in f.probed.values()))
gap = bytearray(image(3 * SECTOR + 100, seed=3))
gap[SECTOR:2 * SECTOR] = b"\xff" * SECTOR
GAP_BIN = write_file("gap.bin", bytes(gap))
r = run(["--write", GAP_BIN])
check("write: erased blocks skipped, still compared",
      r["rc"] == 0 and len(r["fake"].writes) == 33 and
      bytes(r["fake"].flash[:len(gap)]) == bytes(gap), show(r))
r = run(["--write", STOCK_BIN], FakeRom(flash=NEW_IMG))
check("write stock back", r["rc"] == 0 and
      bytes(r["fake"].flash[:len(STOCK)]) == STOCK, show(r))
r = run(["--write", NEW_BIN], FakeRom(drop_writes=(FLASH_BASE + 0x1000,)))
check("write the chip doesn't take: MISMATCH, fails",
      r["rc"] == 1 and "MISMATCH" in r["err"] and "0x08001000" in r["err"]
      and boot0_restored(r), show(r))
r = run(["--write", NEW_BIN], FakeRom(nack=(0x31,)))
check("Write Memory NACKed: fails", r["rc"] == 1 and
      "Write Memory: NACK" in r["err"] and boot0_restored(r), show(r))
r = run(["--write", NEW_BIN], FakeRom(nack=(0x44,)))
check("Extended Erase NACKed: fails, nothing written",
      r["rc"] == 1 and not r["fake"].writes and boot0_restored(r), show(r))
r = run(["--write", NEW_BIN], FakeRom(silent=(0x31, 7)))
check("Write Memory without an answer: fails", r["rc"] == 1 and
      boot0_restored(r), show(r))

# 8. Protected chips: refused before any erase or write
refusals = (
    ("SPC low", dict(STOCK_OB, OBSTAT0_EFT=0x01C6BBD0,
                     OBSTAT0_MDF=0x01C6BBD0), "SPC 0xBB"),
    ("SPC high", dict(STOCK_OB, OBSTAT0_EFT=0x01C6CCD0,
                      OBSTAT0_MDF=0x01C6CCD0), "SPC 0xCC"),
    ("secure access mode", dict(STOCK_OB, OBSTAT0_EFT=0x01E6AAD0,
                                OBSTAT0_MDF=0x01E6AAD0), "SCR"),
    ("a DCRP area", dict(STOCK_OB, DCRPADDR_EFT=0x00100002), "DCRPADDR"),
    ("a secure area", dict(STOCK_OB, SCRADDR_EFT=0x00050000), "SCRADDR"),
    ("write protection", dict(STOCK_OB, WP_EFT=0x3FFFFFFE), "WP_EFT"),
    ("a pending change", dict(STOCK_OB, OBSTAT0_MDF=0x01C6BBD0),
     "pending"),
    ("other boot addresses", dict(STOCK_OB, BTADDR_EFT=0x1FF02400),
     "boot addresses"),
)
# Seen by the application: refused before BOOT0 is touched
for label, ob, why in refusals:
    r = run(["--write", NEW_BIN],
            FakeRom(ob=dict(ROM_VIEW, OBSTAT0_EFT=ob["OBSTAT0_EFT"])),
            app=ob)
    check("write refused, %s (application): BOOT0 not touched" % label,
          r["rc"] == 3 and why in r["err"] and not pins_touched(r) and
          nothing_written(r) and not r["fake"].rx, show(r))
r = run(["--write", NEW_BIN], app={"error": "no answer to Klipper's identify"})
check("write refused, the application doesn't answer: BOOT0 not touched",
      r["rc"] == 3 and "no answer to Klipper's identify" in r["err"] and
      "--no-app-check" in r["err"] and not pins_touched(r) and
      not r["fake"].rx, show(r))
# Seen through the boot loader: refused before any erase
for label, rom, why in (
        ("OBSTAT0_EFT NACKed", dict(ROM_VIEW, OBSTAT0_EFT=None),
         "OBSTAT0_EFT not readable"),
        ("OBSTAT0_EFT differs from the application's",
         dict(ROM_VIEW, OBSTAT0_EFT=0x01C6BBD0), "OBSTAT0_EFT differs")):
    r = run(["--write", NEW_BIN], FakeRom(ob=rom))
    check("write refused, %s" % label, r["rc"] == 3 and why in r["err"]
          and nothing_written(r) and boot0_restored(r) and
          bytes(r["fake"].flash[:len(STOCK)]) == STOCK, show(r))
# --no-app-check: the application isn't asked; OBSTAT0_EFT still checked
r = run(["--write", NEW_BIN, "--no-app-check"],
        app={"error": "must not be read"})
check("--no-app-check: written with a warning, the application not read",
      r["rc"] == 0 and "Warning: --no-app-check" in r["err"] and
      "must not be read" not in r["out"] + r["err"] and
      bytes(r["fake"].flash[:len(NEW_IMG)]) == NEW_IMG, show(r))
r = run(["--write", NEW_BIN, "--no-app-check"],
        FakeRom(ob=dict(ROM_VIEW, OBSTAT0_EFT=0x01C6CCD0)))
check("--no-app-check: SPC 0xCC through the boot loader still refused",
      r["rc"] == 3 and "SPC 0xCC" in r["err"] and nothing_written(r) and
      boot0_restored(r), show(r))
r = run(["--identify", "--no-app-check"])
check("usage: --no-app-check without --write", r["rc"] == 2 and
      not pins_touched(r), show(r))
# --identify when the application doesn't answer: done, writing refused
r = run(["--identify"], app={"error": "no answer to Klipper's identify"})
check("identify, application silent: done, says writing is refused",
      r["rc"] == 0 and "not read (no answer to Klipper's identify)" in
      r["out"] and "REFUSED: option bytes not read from the application"
      in r["out"] and boot0_restored(r), show(r))
r = run(["--write", NEW_BIN], FakeRom(commands=(0, 1, 2, 0x11, 0x31)))
check("write refused, no erase listed", r["rc"] == 3 and
      nothing_written(r), show(r))
r = run(["--write", BAD_BIN])
check("write refused, not an image: nothing done", r["rc"] == 3 and
      "not an image" in r["err"] and not pins_touched(r) and
      not r["fake"].rx, show(r))
r = run(["--write", BIG_BIN])
check("write refused, larger than the flash", r["rc"] == 3 and
      not pins_touched(r), show(r))

# 9. Signals: BOOT0 low and an NRST pulse on the way out
for sig, code, n in ((signal.SIGINT, 0x11, 30), (signal.SIGTERM, 0x31, 5),
                     (signal.SIGHUP, 0x44, 1)):
    mode = ["--read", "TMPDIR/s.bin"] if code == 0x11 else \
        ["--write", NEW_BIN]
    r = run(mode, FakeRom(sig=(code, n, sig)))
    check("%s during %s: exit %d, BOOT0 low, NRST pulsed" % (
        sig.name, "the read" if code == 0x11 else "the write",
        128 + sig), r["rc"] == 128 + sig and boot0_restored(r) and
        "Interrupted (%s)" % sig.name in r["err"], show(r))

# 10. Busy, printer, usage
r = run(["--identify"], hold_lock=True)
check("the main board's lock held: busy, nothing done", r["rc"] == 4 and
      not pins_touched(r) and not r["fake"].rx, show(r))
r = run(["--write", NEW_BIN], hold_port=True)
check("the port held (Klipper): busy, nothing done", r["rc"] == 4 and
      "Klipper" in r["out"] and not pins_touched(r) and not r["fake"].rx,
      show(r))
r = run(["--identify"], rel=REL_C5PRO)
check("Creator 5 Pro: done", r["rc"] == 0, show(r))
for label, rel in (("AD5X", REL_AD5X), ("no codename", REL_NONE),
                   ("no os-release", os.path.join(TMP, "missing"))):
    r = run(["--identify"], rel=rel)
    check("%s: refused, nothing done" % label, r["rc"] == 2 and
          not pins_touched(r) and not r["fake"].rx, show(r))
for label, argv in (("no mode", []), ("two modes", ["--identify",
                                                     "--verify", NEW_BIN]),
                    ("--length without --read", ["--identify", "--length",
                                                 "4"]),
                    ("empty BIN", ["--verify", EMPTY_BIN]),
                    ("missing BIN", ["--write", "TMPDIR/none.bin"]),
                    ("unknown baud", ["--identify", "--baud", "1234"])):
    r = run(argv)
    check("usage: %s" % label, r["rc"] == 2 and not pins_touched(r), show(r))
r = run(["--identify", "--baud", "115200"])
check("--baud 115200", r["rc"] == 0, show(r))
r = run(["--identify", "--baud", "460800"])
check("--baud 460800", r["rc"] == 0, show(r))
r = run(["--identify", "--baud", "921600"])
check("usage: --baud 921600 (NACKed on the board)",
      r["rc"] == 2 and not pins_touched(r), show(r))

# The shared SerialPort: strict (this tool's) takes 460800 and refuses an
# unknown rate; without it (ad5x-flash-n32's) an unknown rate is still 9600.
import pty, termios  # noqa: E401,E402
from mainboard_isp import SerialPort  # noqa: E402
_m, _s = pty.openpty()
_name = os.ttyname(_s)
_p = SerialPort(_name, 460800, even_parity=True, strict=True)
check("strict: 460800 set",
      termios.tcgetattr(_p.fd)[5] == termios.B460800)
try:
    _p.configure(1234, even_parity=True)
    check("strict: unknown rate refused", False, "no ValueError")
except ValueError:
    check("strict: unknown rate refused", True)
_p.close()
_p = SerialPort(_name, 1234)
check("not strict: unknown rate falls back to 9600, as before",
      termios.tcgetattr(_p.fd)[5] == termios.B9600)
_p.close()
_p = SerialPort(_name, 460800)
check("not strict: 460800 falls back to 9600, as before",
      termios.tcgetattr(_p.fd)[5] == termios.B9600)
_p.close()
os.close(_m)
os.close(_s)

shutil.rmtree(TMP, ignore_errors=True)
print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
