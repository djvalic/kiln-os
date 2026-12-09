#!/usr/bin/env python3
"""Stage A's watchdog and fault tests on the Creator 5 main board, with
the bench build (docs/creator5/mainboard-firmware.md, "Stage A").

usage: c5_mainboard_bench.py (--status | --hang | --fault)
       [--port /dev/ttyS2] [--baud 230400] [--wait SECONDS]

Needs the bench build on the board (tools/build_mcu.sh --printer
creator5 --bench, mainboard-bench.bin, written with kiln-flash-gd32) and
Klipper stopped. It talks to the board as Klipper's host does (identify,
then commands) and refuses to do anything but --status unless the board
answers with both bench commands, debug_test_hang and debug_test_fault,
and MCU gd32h757zg: a normal build has neither.

  --status  reads the reset source flags (RCU_RSTSCK, 0x58024474) and
            says which are set. Read only.
  --hang    clears the flags (one debug_write of RSTFC, bit 24, keeping
            the register's other bits), checks they read back clear,
            sends debug_test_hang (interrupts off, an endless loop), and
            reconnects: the free watchdog must reset the board.
  --fault   the same with debug_test_fault (a hard fault: the fault
            handler turns the motor outputs off and waits for the
            watchdog).

After --hang or --fault it prints how long the board took to answer
again and the flags. The result is good when the free watchdog flag
(FWDGTRSTF, bit 29) is set and no other reset flag is: exit 0. Any other
result exits 1, a refusal or no board 2. The board is left running its
bench build, unconfigured; Klipper's FIRMWARE_RESTART or a reset brings it
back as usual. The motor outputs and heaters are not this tool's to
measure: that needs a scope (stage A exit criteria).

Copyright (C) 2026  Kiln OS contributors

This file may be distributed under the terms of the GNU GPLv3 license.
"""
import argparse
import sys
import time

RSTSCK = 0x58024474                 # RCU 0x58024400 + 0x74
RSTFC = 1 << 24
FLAGS = ((25, "BORRSTF", "brown-out"), (26, "EPRSTF", "pin (NRST)"),
         (27, "PORRSTF", "power-on"), (28, "SWRSTF", "software"),
         (29, "FWDGTRSTF", "free watchdog"),
         (30, "WWDGTRSTF", "window watchdog"),
         (31, "LPRSTF", "low power"))
FLAG_MASK = 0xFE000000
FWDGT = 1 << 29
BENCH_COMMANDS = ("debug_test_hang", "debug_test_fault")
MCU = "gd32h757zg"
ORDER_32 = 2                        # debug_read/write order: 32 bit
OK, BAD, REFUSED = 0, 1, 2


class BenchError(Exception):
    pass


def describe(value):
    """'FWDGTRSTF (free watchdog)' etc. for the set reset flags"""
    names = ["%s (%s)" % (n, what) for bit, n, what in FLAGS
             if value >> bit & 1]
    return ", ".join(names) or "none"


def verdict(flags):
    return (flags & FLAG_MASK) == FWDGT


def check_board(info):
    """Reasons this board must not run the tests (empty: go ahead)"""
    reasons = []
    if info.get("mcu") != MCU:
        reasons.append("MCU %r, not %r" % (info.get("mcu"), MCU))
    missing = [c for c in BENCH_COMMANDS if c not in info.get("commands", ())]
    if missing:
        reasons.append("not the bench build (no %s)" % ", ".join(missing))
    return reasons


def run_test(transport, command, wait, out=print, clock=time.monotonic,
             sleep=time.sleep):
    """Clear the reset flags, send command, reconnect, return the flags."""
    info = transport.connect()
    reasons = check_board(info)
    if reasons:
        raise BenchError("refused: " + "; ".join(reasons))
    before = transport.read32(RSTSCK)
    out("reset flags before: %s" % (describe(before),))
    transport.write32(RSTSCK, (before & ~FLAG_MASK) | RSTFC)
    cleared = transport.read32(RSTSCK)
    if cleared & FLAG_MASK:
        raise BenchError("the flags didn't clear (%s)" % (describe(cleared),))
    out("flags cleared; sending %s" % (command,))
    transport.send(command)
    t0 = clock()
    transport.disconnect()
    deadline = t0 + wait
    while True:
        sleep(0.2)
        try:
            transport.connect()
            break
        except BenchError as e:
            if clock() > deadline:
                raise BenchError("no answer within %.0f s after %s"
                                 % (wait, command)) from e
    took = clock() - t0
    after = transport.read32(RSTSCK)
    out("answered again after %.2f s; reset flags: %s" % (took,
                                                          describe(after)))
    return after, took


class KlipperTransport:
    """Klipper's serialhdl on the printer, as mcu-identify.py uses it.
    Sends only identify, debug_read and debug_write of RSTSCK, and the two
    bench commands."""

    def __init__(self, port, baud, klippy="/usr/lib/klipper/klippy"):
        self.port, self.baud = port, baud
        if klippy not in sys.path:
            sys.path.insert(0, klippy)
        import reactor
        import serialhdl
        import serial
        self.serial_mod, self.reactor_mod = serial, reactor
        self.serialhdl = serialhdl
        self.reactor = None
        self.ser = None

    def connect(self):
        self.disconnect()
        r = self.reactor = self.reactor_mod.Reactor()
        ser = self.serialhdl.SerialReader(r)
        try:
            dev = self.serial_mod.Serial(baudrate=self.baud, timeout=0,
                                         exclusive=True)
            dev.port = self.port
            dev.rts = False
            dev.open()
        except (OSError, self.serial_mod.SerialException) as e:
            raise BenchError("can't open %s: %s" % (self.port, e)) from e
        if not ser._start_session(dev):
            dev.close()
            raise BenchError("no answer to identify")
        self.ser = ser
        mp = ser.get_msgparser()
        # messages_by_name: every command and response name the
        # firmware's data dictionary declares
        return {"mcu": mp.get_constants().get("MCU"),
                "commands": list(mp.messages_by_name)}

    def read32(self, addr):
        res = self.ser.send_with_response(
            "debug_read order=%d addr=%d" % (ORDER_32, addr), "debug_result")
        return res["val"] & 0xFFFFFFFF

    def write32(self, addr, value):
        if addr != RSTSCK:
            raise BenchError("refusing a write to %#x" % (addr,))
        self.ser.send("debug_write order=%d addr=%d val=%d"
                      % (ORDER_32, addr, value))
        self.read32(addr)           # an answer after the write: it's done

    def send(self, command):
        if command not in BENCH_COMMANDS:
            raise BenchError("refusing %r" % (command,))
        self.ser.send(command)
        time.sleep(0.1)

    def disconnect(self):
        if self.ser is not None:
            try:
                self.ser.disconnect()
            except Exception as e:     # a board gone mid-test: nothing to close
                print("(disconnect: %s)" % (e,), file=sys.stderr)
            self.ser = None
        if self.reactor is not None:
            self.reactor.finalize()
            self.reactor = None


def main(argv=None, transport=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument("--status", action="store_true")
    m.add_argument("--hang", action="store_true")
    m.add_argument("--fault", action="store_true")
    ap.add_argument("--port", default="/dev/ttyS2")
    ap.add_argument("--baud", type=int, default=230400)
    ap.add_argument("--wait", type=float, default=10.)
    args = ap.parse_args(argv)
    try:
        transport = transport or KlipperTransport(args.port, args.baud)
        if args.status:
            transport.connect()
            out("reset flags: %s" % (describe(transport.read32(RSTSCK)),))
            return OK
        cmd = "debug_test_hang" if args.hang else "debug_test_fault"
        flags, _ = run_test(transport, cmd, args.wait, out)
    except BenchError as e:
        out("error: %s" % (e,))
        return REFUSED
    finally:
        if transport is not None:
            transport.disconnect()
    if verdict(flags):
        out("good: the free watchdog reset the board")
        return OK
    out("NOT as expected: want the free watchdog flag alone")
    return BAD


if __name__ == "__main__":
    sys.exit(main())
