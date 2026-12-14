#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""The touchscreen held at power on (board/flashforge/ad5x/touchhold.h and
the touch rule in bootlogic.c), on the laptop.

Builds ad5x_start_cli.c and bootlogic_cli.c against a U-Boot tree with
Kiln's patches: USRC (default build.sh's, $WORK/u-boot-2026.10, WORK
default ~/workspace/u-boot-ad5x-build). The pulse patterns are the
Creator 5's GT911 as measured from Linux on 2026-12-14 (driver unbound):
a finger on the screen ~72 falling edges a second, low ~97 %; after the
finger is gone, with a report unread, ~25 a second, low ~99 %; never
touched, high. The AD5X's TSC2007 PENIRQ: low while pressed.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("WORK",
                      os.path.expanduser("~/workspace/u-boot-ad5x-build"))
USRC = os.environ.get("USRC", os.path.join(WORK, "u-boot-2026.10"))
BOARD = os.path.join(USRC, "board/flashforge/ad5x")
MACH = os.path.join(USRC, "arch/mips/mach-jz47xx/include/mach")

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail
                                                   and not ok else ""))
    fails += not ok


def build(tmp):
    start = os.path.join(tmp, "start")
    logic = os.path.join(tmp, "logic")
    subprocess.run(["cc", "-O1", "-Wall", "-Werror", "-I", BOARD, "-I", MACH,
                    "-o", start, os.path.join(HERE, "ad5x_start_cli.c")],
                   check=True)
    subprocess.run(["cc", "-O1", "-Wall", "-Werror", "-I", BOARD, "-o", logic,
                    os.path.join(HERE, "bootlogic_cli.c"),
                    os.path.join(BOARD, "bootlogic.c")], check=True)
    return start, logic


def touch(start, mode, n, pattern):
    out = subprocess.run([start], input=f"touch {mode} {n} {pattern}\n",
                         capture_output=True, text=True, check=True).stdout
    held, at, blocks, lows, edges = (int(x) for x in out.split())
    return held, at, blocks, lows, edges


def pulses(period, high):
    """one pulse per PERIOD samples, HIGH samples high, the rest low"""
    return "1" * high + "0" * (period - high)


def decide(logic, **kw):
    text = "".join(f"{k} {v}\n" for k, v in kw.items())
    out = subprocess.run([logic, "decide"], input=text, capture_output=True,
                         text=True, check=True).stdout
    return dict(line.split(" ", 1) if " " in line else (line, "")
                for line in out.split("--state--")[0].splitlines())


def main():
    with tempfile.TemporaryDirectory() as tmp:
        start, logic = build(tmp)
        us, block, pct, pmin = (int(x) for x in subprocess.run(
            [start], input="touchconst\n", capture_output=True, text=True,
            check=True).stdout.split())
        check("constants: 100 us, 10000 samples, 80 %, 50 edges",
              (us, block, pct, pmin) == (100, 10000, 80, 50))
        two_s = 2 * block

        # the Creator 5 (pulses): 10 kHz sampling
        held72 = pulses(139, 4)       # ~72 a second, ~97 % low
        after25 = pulses(400, 4)      # ~25 a second, ~99 % low
        r = touch(start, "pulses", two_s, held72)
        check("C5: finger held: held in the first block",
              r[0] == 1 and r[1] == block, r)
        r = touch(start, "pulses", two_s, after25)
        check("C5: finger gone, report unread (25/s, 99 % low): not held",
              r[0] == 0 and r[2] == 2 and 20 <= r[4] <= 30, r)
        r = touch(start, "pulses", two_s, "1")
        check("C5: never touched: not held", r[0] == 0 and r[4] == 0, r)
        r = touch(start, "pulses", two_s, "0")
        check("C5: line stuck low: not held", r[0] == 0, r)
        tap = held72 * (3000 // len(held72)) + after25 * 50
        r = touch(start, "pulses", two_s, tap)
        check("C5: a 0.3 s tap then released: not held", r[0] == 0, r)
        r = touch(start, "pulses", two_s, after25 * 25 + held72 * 200)
        check("C5: held from 1 s on: held in the second block",
              r[0] == 1 and r[1] == two_s, r)
        r = touch(start, "pulses", two_s, pulses(200, 4))
        check("C5: exactly 50 edges a block: held", r[0] == 1, r)
        r = touch(start, "pulses", two_s, pulses(205, 4))
        check("C5: 48 edges a block: not held", r[0] == 0, r)

        # the AD5X (level)
        r = touch(start, "level", two_s, "0")
        check("AD5X: pressed: held in the first block",
              r[0] == 1 and r[1] == block, r)
        r = touch(start, "level", two_s, "1")
        check("AD5X: not pressed: not held", r[0] == 0, r)
        r = touch(start, "level", two_s, "0" * 8000 + "1" * 2000)
        check("AD5X: 80 % low: held", r[0] == 1, r)
        r = touch(start, "level", two_s, "0" * 7900 + "1" * 2100)
        check("AD5X: 79 % low: not held", r[0] == 0, r)
        r = touch(start, "level", two_s, held72)
        check("AD5X rule on GT911 pulses: held (why the C5 needs pulses)",
              r[0] == 1, r)
        r = touch(start, "level", two_s, after25)
        check("AD5X rule on a released GT911: held too (wrong for C5)",
              r[0] == 1, r)
        r = touch(start, "level", block - 1, "0")
        check("AD5X: less than one block: not held",
              r[0] == 0 and r[2] == 0, r)
        r = touch(start, "off", two_s, "0")
        check("no touch-hold node: never held", r[0] == 0 and r[2] == 0, r)

        # the rule (bootlogic.c)
        base = dict(flag_b=1, data_ok=1, have_66=1, rel_66="6.6.18-rt23",
                    slot_a_ok=1, ram_mib=256)
        d = decide(logic, **base, touch_held=1)
        check("held, flag B, slot A ok: recovery, touch, flag kept",
              d["target"] == "recovery" and d["touch"] == "1" and
              d["write_flag"] == "0", d)
        d = decide(logic, **base, touch_held=1, state_tries=1,
                   state_kernel="66")
        check("held with an unconfirmed start: state cleared",
              d["target"] == "recovery" and d["state_changed"] == "1" and
              d["state_tries"] == "0", d)
        d = decide(logic, **dict(base, flag_b=0), touch_held=1)
        check("held, flag A: recovery, touch, flag kept",
              d["target"] == "recovery" and d["touch"] == "1" and
              d["write_flag"] == "0", d)
        d = decide(logic, **dict(base, slot_a_ok=0), touch_held=1)
        check("held, slot A not startable: the main OS as without it",
              d["target"] == "main" and d["touch"] == "0", d)
        d = decide(logic, **base)
        check("not held: the main OS", d["target"] == "main" and
              d["touch"] == "0", d)
    print("all passed" if not fails else f"{fails} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
