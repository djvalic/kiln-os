#!/usr/bin/env python3
"""c5_mainboard_bench.py (tools/), stage A's watchdog and fault tests,
against a stand-in board: refused on a normal build or another MCU,
--status reads only, the flags cleared (one write, to RSTSCK only, the
register's other bits kept) before the test command, the free watchdog
flag alone is good, any other reset flag or none is not, flags that don't
clear and a board that never answers again are errors, and the exit
statuses.

usage: python3 tools/test_c5_mainboard_bench.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c5_mainboard_bench as b  # noqa: E402

fails = 0


def check(name, cond, info=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and info:
        print("     %s" % (info,))
    fails += not cond


BENCH = ["identify", "debug_read", "debug_write", "debug_test_hang",
         "debug_test_fault", "get_clock"]
NORMAL = ["identify", "debug_read", "debug_write", "get_clock"]
STOCK_FLAGS = 0x1E000000 | 0x3        # BOR, pin, power-on, software; IRC32K


class Board:
    """A main board behind the transport API. reset: the flag the test
    command ends with (None: it never answers again). down: connects that
    fail after the command before it answers."""

    def __init__(self, commands=BENCH, mcu="gd32h757zg", reset=b.FWDGT,
                 clears=True, down=3):
        self.commands, self.mcu = commands, mcu
        self.reg = STOCK_FLAGS
        self.reset, self.clears, self.down = reset, clears, down
        self.log, self.connected, self.dead = [], False, False

    def connect(self):
        if self.dead:
            if self.reset is None or self.down > 0:
                self.down -= 1
                raise b.BenchError("no answer to identify")
            self.dead = False
            self.reg = (self.reg & ~b.FLAG_MASK) | self.reset
        self.connected = True
        self.log.append("connect")
        return {"mcu": self.mcu, "commands": list(self.commands)}

    def read32(self, addr):
        self.log.append("read %#x" % addr)
        return self.reg

    def write32(self, addr, value):
        self.log.append("write %#x %#x" % (addr, value))
        if value & b.RSTFC and self.clears:
            self.reg &= ~b.FLAG_MASK

    def send(self, cmd):
        self.log.append("send " + cmd)
        self.dead = True

    def disconnect(self):
        self.connected = False


def run(argv, board):
    out = []
    rc = b.main(argv, transport=board, out=out.append)
    return rc, "\n".join(out)


# Refusals
for label, board in (("a normal build", Board(commands=NORMAL)),
                     ("another MCU", Board(mcu="stm32f103xe"))):
    rc, out = run(["--hang"], board)
    check("refused: " + label, rc == 2 and "refused" in out and not any(
        e.startswith(("write", "send")) for e in board.log), (out, board.log))
rc, out = run(["--hang"], Board(commands=NORMAL))
check("refusal names the missing commands",
      "no debug_test_hang, debug_test_fault" in out, out)

# --status: read only, on any build
board = Board(commands=NORMAL)
rc, out = run(["--status"], board)
check("--status: reads the flags, writes nothing", rc == 0 and
      "BORRSTF (brown-out), EPRSTF (pin (NRST)), PORRSTF (power-on), "
      "SWRSTF (software)" in out and not any(
          e.startswith(("write", "send")) for e in board.log), (out, board.log))

# The watchdog test, good
board = Board()
rc, out = run(["--hang"], board)
check("--hang, watchdog reset: exit 0, good", rc == 0 and
      "good: the free watchdog reset the board" in out, out)
writes = [e for e in board.log if e.startswith("write")]
check("one write, to RSTSCK, RSTFC set, IRC32K bits kept",
      writes == ["write %#x %#x" % (b.RSTSCK, b.RSTFC | 0x3)], writes)
order = [e.split()[0] for e in board.log]
check("cleared and read back before the command",
      order.index("write") < len(order) - 1 - order[::-1].index("read") and
      board.log.index("send debug_test_hang") > board.log.index(
          "write %#x %#x" % (b.RSTSCK, b.RSTFC | 0x3)) + 1, board.log)
check("reconnects after the command and reads the flags",
      board.log[-2:] == ["connect", "read %#x" % b.RSTSCK], board.log)
check("reports the time to answer again", "answered again after" in out,
      out)
rc, out = run(["--fault"], Board())
check("--fault sends debug_test_fault", rc == 0 and
      "sending debug_test_fault" in out, out)

# Not as expected
rc, out = run(["--hang"], Board(reset=1 << 26))
check("a pin reset instead: exit 1", rc == 1 and "NOT as expected" in out
      and "EPRSTF" in out, out)
rc, out = run(["--hang"], Board(reset=b.FWDGT | (1 << 28)))
check("the watchdog flag with another: exit 1", rc == 1, out)
rc, out = run(["--hang"], Board(clears=False))
check("flags that don't clear: error, no command sent", rc == 2 and
      "didn't clear" in out, out)


# A board that never answers again: run_test with a fake clock
class Clock:
    t = 0.

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


c = Clock()
try:
    b.run_test(Board(reset=None), "debug_test_hang", 10., out=lambda s: None,
               clock=c, sleep=c.sleep)
    check("never answers: error", False)
except b.BenchError as e:
    check("never answers: error after the wait", "no answer within 10 s" in
          str(e) and 10. < c.t < 11., (str(e), c.t))

# describe() and verdict()
check("describe: none", b.describe(0x3) == "none")
check("verdict: FWDGT alone", b.verdict(b.FWDGT | 0x3) and
      not b.verdict(b.FWDGT | (1 << 31)) and not b.verdict(0))

print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
