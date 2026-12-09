#!/usr/bin/env python3
"""tools/flash_n32.py (ad5x-flash-n32), the AD5X's main board flasher,
side by side with its copy from before its GPIO, ROM entry and serial code
moved to tools/mainboard_isp.py (test_flash_n32/flash_n32.py.144f012).

Each case runs both tools against the same fake N32 ISP boot loader on a
pty and a fake /sys/class/gpio (tools/isp_harness.py): --check, flashes
with and without verify, --erase-all, --no-run, --app-go, -b, the baud
sweep with late answers, no answer at all, erase failures and timeouts, a
download NACKed then accepted, a download without an answer, a CRC
mismatch, the UID pin (pinned, mismatched, written), NationsCommand's
legacy options, --no-gpio, pins not yet exported, usage errors, and
SIGINT in the middle of a write. Same exit status, same output, same
bytes to the board, the same pin writes and sleeps in the same order,
the same termios settings.

Nothing here touches a serial port or a GPIO of the computer.

usage: python3 tools/test_flash_n32.py
"""
import os
import shutil
import signal
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import isp_harness as H  # noqa: E402

NEW = os.path.join(ROOT, "tools", "flash_n32.py")
OLD = os.path.join(ROOT, "tools", "test_flash_n32", "flash_n32.py.144f012")

fails = 0


def check(name, cond, info=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and info:
        print("     " + str(info).replace("\n", "\n     "))
    fails += not cond


TMP = tempfile.mkdtemp(prefix="test_flash_n32.")

GET_INF = (0x10, 0x00)
ERASE, DWNLD, CRC, SYS_RESET, APP_GO = ((0x30, 0), (0x31, 0), (0x32, 0),
                                        (0x50, 0), (0x51, 0))
UID = bytes(range(0x30, 0x3C))
INFO = bytes([0x00, 0x22, 0x24]) + bytes(range(16)) + UID


def frame_reply(cmd, data=b"", status=0xA0):
    body = bytes([0xAA, 0x55, cmd[0], cmd[1]]) + struct.pack("<H", len(data))
    body += data + bytes([status, 0x00])
    x = 0
    for b in body:
        x ^= b
    return body + bytes([x])


class FakeN32(H.PtyFake):
    """The N32's ISP boot loader. answer_from: GET_INF requests before the
    first answer. status: {cmd: [status, ...]} in turn (default 0xA0);
    silent: {cmd: n} the n-th request of cmd (from 1) gets no answer, 0:
    every one. sigint_at: (cmd, n) SIGINT to the tool at that request."""

    def __init__(self, answer_from=0, status=None, silent=None,
                 sigint_at=None, info=INFO):
        super().__init__()
        self.answer_from = answer_from
        self.status = {k: list(v) for k, v in (status or {}).items()}
        self.silent = dict(silent or {})
        self.sigint_at = sigint_at
        self.info = info
        self.counts = {}
        self.requests = []

    def process(self, buf):
        while buf:
            if buf[0] != 0xAA:
                del buf[0]
                continue
            if len(buf) < 10:
                return
            length = struct.unpack_from("<H", buf, 4)[0]
            if len(buf) < 11 + length:
                return
            frame = bytes(buf[:11 + length])
            del buf[:11 + length]
            cmd = (frame[2], frame[3])
            n = self.counts[cmd] = self.counts.get(cmd, 0) + 1
            self.requests.append((cmd, frame[6:10].hex(), len(frame)))
            if self.sigint_at == (cmd, n) and self.proc:
                self.proc.send_signal(signal.SIGINT)
                continue
            if cmd == GET_INF and n <= self.answer_from:
                continue
            s = self.silent.get(cmd)
            if s is not None and (s == 0 or s == n):
                continue
            st = self.status.get(cmd)
            status = st.pop(0) if st else 0xA0
            data = self.info if cmd == GET_INF else b""
            self.send(frame_reply(cmd, data, status))


def firmware(name, size):
    path = os.path.join(TMP, name)
    with open(path, "wb") as f:
        f.write(bytes((i * 7 + 3) & 0xFF for i in range(size)))
    return path


FW = firmware("fw.bin", 3000)            # 24 chunks, the last short
FW_ODD = firmware("odd.bin", 1001)       # padding to 16
FW_BIG = firmware("big.bin", 512 * 1024 + 1)
EMPTY = firmware("empty.bin", 0)


def side_by_side(name, argv, fake_kw=None, gpio_kw=None, port="/dev/ttyS2",
                 uid=None, expect=None):
    results = []
    for tool in (OLD, NEW):
        tmp = tempfile.mkdtemp(dir=TMP)
        gpio = H.FakeGpio(tmp, **(gpio_kw or {}))
        args = list(argv)
        if uid is not None:
            uid_path = os.path.join(tmp, "uid")
            if uid:
                with open(uid_path, "w") as f:
                    f.write(uid + "\n")
            args += ["--uid-file", uid_path]
        fake = FakeN32(**(fake_kw or {}))
        r = H.run_tool(tool, args, fake, gpio, tmp, port=port,
                       argv0="ad5x-flash-n32")
        fake.close()
        r["rx"] = bytes(fake.rx)
        r["out"] = r["out"].replace(tmp, "TMP")
        r["err"] = r["err"].replace(tmp, "TMP")
        if "Traceback" in r["err"]:
            r["err"] = r["err"].strip().splitlines()[-1]
        if uid is not None:
            try:
                with open(os.path.join(tmp, "uid")) as f:
                    r["pin"] = f.read()
            except OSError:
                r["pin"] = None
        r["levels"] = (gpio.value(H.NRST), gpio.value(H.BOOT0))
        results.append(r)
    o, n = results
    keys = ("rc", "out", "err", "rx", "trace", "termios", "levels") + (
        ("pin",) if uid is not None else ())
    same = all(o[k] == n[k] for k in keys)
    diff = "" if same else "\n".join(
        "%s:\n  old %r\n  new %r" % (k, o[k], n[k]) for k in keys
        if o[k] != n[k] and k != "rx") + (
        "\nrx differs" if o["rx"] != n["rx"] else "")
    check("AD5X %s: same as before" % name, same, diff)
    if expect is not None:
        check("AD5X %s: %s" % (name, expect[1]), expect[0](n),
              {k: n[k] for k in ("rc", "out", "err")})
    return n


def rc_is(code):
    return lambda r: r["rc"] == code


# The cases
side_by_side("--check", ["--check"],
             expect=(lambda r: r["rc"] == 0 and "UID: " + UID.hex() in r["out"]
                     and r["levels"] == ("1", "0"), "connected, BOOT0 low"))
side_by_side("flash, default port", [FW],
             expect=(lambda r: r["rc"] == 0 and "Chip verification succeeded"
                     in r["out"], "written and verified"))
side_by_side("flash, odd size", [FW_ODD])
side_by_side("flash -p and -b", ["-p", "/dev/ttyS1", "-b", "115200", FW],
             port="/dev/ttyS1")
side_by_side("flash --erase-all --no-verify", [FW, "--erase-all",
                                               "--no-verify"])
side_by_side("flash --no-run", [FW, "--no-run"])
side_by_side("flash --app-go", [FW, "--app-go"])
side_by_side("flash --no-gpio", [FW, "--no-gpio"],
             expect=(lambda r: not [x for x in r["trace"] if x[0].isdigit()],
                     "no pin written"))
side_by_side("pins not exported", [FW], gpio_kw=dict(exported=False),
             expect=(lambda r: "export 50" in r["trace"], "exported"))
side_by_side("answer at the 5th baud", [FW], dict(answer_from=4))
side_by_side("no answer at all", ["--check"], dict(answer_from=99),
             expect=(rc_is(1), "fails"))
side_by_side("erase status error", [FW], dict(status={ERASE: [0xB1]}),
             expect=(rc_is(1), "fails"))
side_by_side("erase without an answer", [FW], dict(silent={ERASE: 1}),
             expect=(rc_is(1), "fails"))
side_by_side("download NACK then ACK", [FW], dict(status={DWNLD: [0xB0]}),
             expect=(rc_is(0), "retried"))
side_by_side("download three NACKs", [FW],
             dict(status={DWNLD: [0xB0, 0xB0, 0xB0]}),
             expect=(rc_is(1), "fails"))
side_by_side("download without an answer", [FW], dict(silent={DWNLD: 5}),
             expect=(rc_is(1), "stops"))
side_by_side("CRC mismatch", [FW], dict(status={CRC: [0xB2]}),
             expect=(rc_is(1), "fails"))
side_by_side("reset without an answer", [FW], dict(silent={SYS_RESET: 0}),
             expect=(rc_is(0), "still done"))
side_by_side("UID pinned, same", [FW], uid=UID.hex())
side_by_side("UID pinned, other", [FW], uid="00" * 12,
             expect=(rc_is(1), "refused"))
side_by_side("UID pin written", [FW], uid="",
             expect=(lambda r: r["pin"] == UID.hex() + "\n", "pinned"))
side_by_side("short chip info", ["--check"], dict(info=INFO[:20]),
             expect=(rc_is(1), "refused"))
side_by_side("legacy -c --pn", ["-c", "--pn", "/dev/ttyS2"])
side_by_side("legacy -d --fn -r -g", ["-d", "--fn", FW, "-r", "-g"])
side_by_side("no firmware", [], expect=(rc_is(2), "usage"))
side_by_side("empty firmware", [EMPTY], expect=(rc_is(1), "refused"))
side_by_side("firmware too large", [FW_BIG], expect=(rc_is(1), "refused"))
side_by_side("missing firmware", [os.path.join(TMP, "nothing.bin")])
side_by_side("--help", ["--help"])
side_by_side("SIGINT during the write", [FW],
             dict(sigint_at=(DWNLD, 10)),
             expect=(lambda r: r["levels"] == ("1", "0") and r["rc"] != 0,
                     "BOOT0 low and NRST high after the interrupt"))

shutil.rmtree(TMP, ignore_errors=True)
print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
