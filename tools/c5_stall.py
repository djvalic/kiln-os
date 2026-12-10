#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the Creator 5 main board's stall capture (stage B) and decode it.

usage (on the printer, Klipper stopped, next to klippy/):
  c5_stall.py [--port /dev/ttyS2] [--clear] ELF

When Klipper's timer system or main loop stops, the stage B firmware's
priority-0 stall watch copies the board's state into the DTCM, which
the watchdog's reset leaves alone (docs/creator5/stepglue.md,
"Diagnostics"): the SysTick and interrupt registers, the first
interrupted exception frame, 48 interrupted PCs (1 ms apart),
Klipper's first 64 KiB of RAM and its stack. This reads it with
debug_read and prints, against the ELF of the build on the board:
where the main code was (by function), SchedStatus, the timer list
walked in the copy, exception frames and code addresses on the copied
stack. With patch 0014 it also reads the fault handlers' record
(DTCM 0x20000600: the fault status registers, the flash controller's
words and the faulting frame). --clear zeroes both records' magic
afterwards (a new run's capture is then told apart).
Exit status: 0 a capture or a fault record decoded, 1 neither, 2 usage.
"""
import argparse
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c5_swd

REC = 0x20000200
MAGIC = 0x57A11ED0
RAM, RAM_SIZE, RAM_COPY = 0x24000000, 0x10000, 0x20008000
STACK_SIZE, STACK_COPY = 0x1000, 0x20018000
SAMPLES = 48
FIELDS = ("magic", "count", "at", "why", "syst_ctrl", "syst_load",
          "syst_val", "icsr", "shcsr", "cfsr", "basepri", "heartbeat",
          "steps_start", "steps_end", "ctl_last", "nvic_iabr0")
WHY = {1: "Klipper's timers stopped", 2: "the main loop stopped"}
# After the samples (patch 0014): the flash controller's words and PRIMASK
# at detection
TAIL = ("fmc_ctl", "fmc_stat", "fmc_64", "primask")
# Then SysTick's count and DWT's, 1 us after each step of the capture
PROBE_STEPS = ("entry", "CTRL read", "LOAD read", "SCB/NVIC reads",
               "flash controller reads", "RAM copy")
# The fault handlers' record (patch 0014, creator5_mainboard.c)
FAULT_REC = 0x20000600
FAULT_MAGIC = 0xFA171ED0
FAULT_FIELDS = ("magic", "count", "ipsr", "exc_return", "cfsr", "hfsr",
                "mmfar", "bfar", "afsr", "sp", "fmc_ctl", "fmc_stat",
                "fmc_64", "shcsr", "primask", "basepri")
CFSR_BITS = {0: "IACCVIOL", 1: "DACCVIOL", 3: "MUNSTKERR", 4: "MSTKERR",
             5: "MLSPERR", 7: "MMARVALID", 8: "IBUSERR", 9: "PRECISERR",
             10: "IMPRECISERR", 11: "UNSTKERR", 12: "STKERR",
             13: "LSPERR", 15: "BFARVALID", 16: "UNDEFINSTR",
             17: "INVSTATE", 18: "INVPC", 19: "NOCP", 24: "UNALIGNED",
             25: "DIVBYZERO"}
HFSR_BITS = {1: "VECTTBL", 30: "FORCED", 31: "DEBUGEVT"}


def bits(value, names):
    s = [n for b, n in sorted(names.items()) if value & (1 << b)]
    return " ".join(s) if s else "none"


def decode_fault(read_words, syms, out=sys.stdout):
    """The fault handlers' record: False when there is none."""
    def p(*a):
        print(*a, file=out)

    head = read_words(FAULT_REC, len(FAULT_FIELDS) + 8)
    rec = dict(zip(FAULT_FIELDS, head))
    if rec["magic"] != FAULT_MAGIC:
        p("no fault record (magic 0x%08x)" % rec["magic"])
        return False
    frame = dict(zip(("r0", "r1", "r2", "r3", "r12", "lr", "pc", "xpsr"),
                     head[len(FAULT_FIELDS):]))
    p("FAULT record #%d: %s (exception %d), EXC_RETURN 0x%08x, sp 0x%08x" % (
        rec["count"], c5_swd.ipsr_name(rec["ipsr"] & 0x1FF),
        rec["ipsr"] & 0x1FF, rec["exc_return"], rec["sp"]))
    p("  CFSR 0x%08x (%s)" % (rec["cfsr"], bits(rec["cfsr"], CFSR_BITS)))
    p("  HFSR 0x%08x (%s)" % (rec["hfsr"], bits(rec["hfsr"], HFSR_BITS)))
    p("  MMFAR 0x%08x%s  BFAR 0x%08x%s  AFSR 0x%08x" % (
        rec["mmfar"], "" if rec["cfsr"] & (1 << 7) else " (not valid)",
        rec["bfar"], "" if rec["cfsr"] & (1 << 15) else " (not valid)",
        rec["afsr"]))
    p("  SHCSR 0x%08x PRIMASK %d BASEPRI 0x%02x" % (
        rec["shcsr"], rec["primask"] & 1, rec["basepri"]))
    p("  flash controller: CTL 0x%08x STAT 0x%08x word 0x64 0x%08x (raw)" % (
        rec["fmc_ctl"], rec["fmc_stat"], rec["fmc_64"]))
    if not any(frame.values()):
        p("  no stacked frame (the stack pointer was outside the RAM)")
        return True
    p("  faulting code: in %s" % c5_swd.ipsr_name(frame["xpsr"] & 0x1FF))
    p("    pc %s" % syms.fmt(frame["pc"]))
    p("    lr %s" % syms.fmt(frame["lr"]))
    p("    r0 %08x r1 %08x r2 %08x r3 %08x r12 %08x xpsr %08x" % (
        frame["r0"], frame["r1"], frame["r2"], frame["r3"], frame["r12"],
        frame["xpsr"]))
    return True


class CopyMem:
    """Words of Klipper's RAM at the time of the capture, read from their
    copies in the DTCM through read_words(addr, n)."""

    def __init__(self, read_words, stack_start):
        self.read_words = read_words
        self.stack_start = stack_start
        self.blocks = {}

    def where(self, addr):
        if RAM <= addr < RAM + RAM_SIZE:
            return RAM_COPY + addr - RAM
        if self.stack_start <= addr < self.stack_start + STACK_SIZE:
            return STACK_COPY + addr - self.stack_start
        return None

    def word(self, addr):
        dt = self.where(addr)
        if dt is None:
            raise KeyError("0x%08x not in the copy" % addr)
        base = dt & ~0xFF
        if base not in self.blocks:
            self.blocks[base] = self.read_words(base, 64)
        return self.blocks[base][(dt - base) >> 2]


def decode(read_words, syms, out=sys.stdout):
    def p(*a):
        print(*a, file=out)

    head = read_words(REC, len(FIELDS) + 8)
    rec = dict(zip(FIELDS, head))
    if rec["magic"] != MAGIC:
        if rec["why"] not in WHY:
            p("no stall capture (magic 0x%08x, captures counted %d)" % (
                rec["magic"], rec["count"]))
            return False
        p("INCOMPLETE capture: started (%s) but the %d samples never"
          " finished; the state at detection, the frame and the RAM copy"
          " are from then, the samples are not" % (
              WHY[rec["why"]], SAMPLES))
    frame = dict(zip(("r0", "r1", "r2", "r3", "r12", "lr", "pc", "xpsr"),
                     head[len(FIELDS):]))
    base = REC + 4 * (len(FIELDS) + 8)
    pcs = read_words(base, SAMPLES)
    lrs = read_words(base + 4 * SAMPLES, SAMPLES)
    xpsrs = read_words(base + 8 * SAMPLES, SAMPLES)
    tail = dict(zip(TAIL, read_words(base + 12 * SAMPLES, len(TAIL))))
    probe = read_words(base + 12 * SAMPLES + 4 * len(TAIL),
                       2 * len(PROBE_STEPS))
    p("stall capture #%d at clock %d: %s" % (
        rec["count"], rec["at"], WHY.get(rec["why"], rec["why"])))
    p("  control steps during the %d ms of samples: %d (20 per ms when"
      " running); last step at clock %d" % (
          SAMPLES, rec["steps_end"] - rec["steps_start"], rec["ctl_last"]))
    p("  main loop heartbeat %d; active interrupts (IABR0) 0x%08x" % (
        rec["heartbeat"], rec["nvic_iabr0"]))
    p("  SysTick ctrl 0x%08x load 0x%08x val 0x%08x" % (
        rec["syst_ctrl"], rec["syst_load"], rec["syst_val"]))
    p("  ICSR 0x%08x (pending vector %d, %s)  SHCSR 0x%08x  CFSR 0x%08x"
      "  BASEPRI 0x%02x" % (
          rec["icsr"], (rec["icsr"] >> 12) & 0x1FF,
          "SysTick pending" if rec["icsr"] & (1 << 26) else
          "SysTick not pending", rec["shcsr"], rec["cfsr"], rec["basepri"]))
    p("  PRIMASK %d; flash controller: CTL 0x%08x STAT 0x%08x word 0x64"
      " 0x%08x (raw)" % (tail["primask"] & 1, tail["fmc_ctl"],
                         tail["fmc_stat"], tail["fmc_64"]))
    n = len(PROBE_STEPS)
    p("  SysTick after each capture step (1 us after it; VAL counts down"
      " 1 per clock when running):")
    prev = rec["syst_val"]
    for k, name in enumerate(PROBE_STEPS):
        val, t = probe[k], probe[n + k]
        p("    %-24s VAL 0x%06x (%+d)  at +%d clocks" % (
            name, val, val - prev, (t - rec["at"]) & 0xFFFFFFFF))
        prev = val
    p("first interrupted frame: in %s" % c5_swd.ipsr_name(
        frame["xpsr"] & 0x1FF))
    p("  pc %s" % syms.fmt(frame["pc"]))
    p("  lr %s" % syms.fmt(frame["lr"]))
    p("  r0 %08x r1 %08x r2 %08x r3 %08x r12 %08x xpsr %08x" % (
        frame["r0"], frame["r1"], frame["r2"], frame["r3"], frame["r12"],
        frame["xpsr"]))
    modes = collections.Counter(c5_swd.ipsr_name(x & 0x1FF) for x in xpsrs)
    p("interrupted context over %d ms: %s" % (SAMPLES, ", ".join(
        "%s x%d" % (n, k) for n, k in modes.most_common())))
    p("interrupted code:")
    where = collections.Counter(
        (syms.lookup(pc) or "0x%08x" % pc) for pc in pcs)
    for name, k in where.most_common(12):
        p("  %3d  %s" % (k, name))
    callers = collections.Counter(
        (syms.lookup(lr) or "0x%08x" % lr).split("+")[0] for lr in lrs)
    p("  their lr: " + ", ".join(
        "%s x%d" % (n, k) for n, k in callers.most_common(6)))

    stack_start = syms.by_name.get("_stack_start", (0x2401F000, 0))[0]
    mem = CopyMem(read_words, stack_start)
    if "SchedStatus" in syms.by_name:
        ss = syms.by_name["SchedStatus"][0]
        tl, li, flags = mem.word(ss), mem.word(ss + 4), mem.word(ss + 8)
        p("SchedStatus: timer_list 0x%08x last_insert 0x%08x tasks_status %d"
          " tasks_busy %d shutdown %d" % (
              tl, li, flags & 0xFF, (flags >> 8) & 0xFF,
              (flags >> 16) & 0xFF))

        def safe_word(a):
            try:
                return mem.word(a)
            except KeyError:
                return 0
        timers, looped = c5_swd.walk_timers(safe_word, tl, rec["at"])
        for t, func, wake, diff in timers:
            p("  timer 0x%08x %-36s wake 0x%08x (%+d ticks)" % (
                t, syms.lookup(func) or "0x%08x" % func, wake, diff))
        if looped:
            p("  (the list loops)")
        if timers and timers[-1][0] and mem.where(timers[-1][0]) is None:
            p("  (the walk left the copied RAM)")
    # The main stack: the copy from the lowest word in use upward
    stack = mem.read_words(STACK_COPY, STACK_SIZE // 4)
    first = next((i for i, w in enumerate(stack) if w), len(stack))
    sp = stack_start + 4 * first
    used = stack[first:]
    p("stack copy from its lowest nonzero word 0x%08x (%d bytes; words below\n"
      "  the stack pointer at the time can be stale)" % (
        sp, 4 * len(used)))
    for addr, f in c5_swd.exception_frames(sp, used, max_frames=6):
        p("  exception frame at 0x%08x: interrupted %s pc %s lr %s" % (
            addr, c5_swd.ipsr_name(f["xpsr"] & 0x1FF), syms.fmt(f["pc"]),
            syms.fmt(f["lr"])))
    code = [(sp + 4 * i, w) for i, w in enumerate(used)
            if w & 1 and syms.lookup(w)]
    p("  code addresses on the stack (innermost first):")
    for addr, w in code[:30]:
        p("    0x%08x: %s" % (addr, syms.fmt(w)))
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", default="/dev/ttyS2")
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("elf")
    a = ap.parse_args(argv)
    syms = c5_swd.Symbols(a.elf)
    sys.path.insert(0, os.environ.get("KLIPPY_DIR", "/usr/lib/klipper/klippy"))
    import reactor
    import serial
    import serialhdl
    r = reactor.Reactor()
    ser = serialhdl.SerialReader(r)
    result = []

    def read_words(addr, n):
        return [ser.send_with_response(
            "debug_read order=2 addr=%d" % (addr + 4 * i),
            "debug_result")["val"] & 0xFFFFFFFF for i in range(n)]

    def run(eventtime):
        try:
            dev = serial.Serial(baudrate=230400, timeout=0, exclusive=True)
            dev.port = a.port
            dev.rts = False
            dev.open()
            if not ser._start_session(dev):
                print("no answer from the main board on %s" % a.port)
                return
            fault = decode_fault(read_words, syms)
            stall = decode(read_words, syms)
            result.append(fault or stall)
            if a.clear:
                ser.send("debug_write order=2 addr=%d val=0" % REC)
                ser.send("debug_write order=2 addr=%d val=0" % FAULT_REC)
        finally:
            ser.disconnect()
            r.end()
    r.register_callback(run)
    r.run()
    r.finalize()
    return 0 if result and result[0] else 1


if __name__ == "__main__":
    sys.exit(main())
