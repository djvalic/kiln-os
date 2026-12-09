#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/c5_swd.py, the host side of the Creator 5 SWD probe: exception
frames found on a stack, Klipper's timer list walked (a loop and a NULL
end), a whole report from a halted-core snapshot against a stand-in probe,
and, when a stage B build is present, the symbols of the real ELF
(SchedStatus under its LTO name, _stack_end).

usage: python3 tools/test_c5_swd.py   (or pytest)
"""
import glob
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c5_swd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fake_symbols():
    s = c5_swd.Symbols()
    s.funcs = [(0x08001000, 0x40, "irq_wait"), (0x08002000, 0x80,
                                                "creator5_sense_irq"),
               (0x08003000, 0x20, "periodic_event")]
    s._starts = [f[0] for f in s.funcs]
    s.by_name = {"SchedStatus": (0x24003E00, 12),
                 "_stack_end": (0x24020000, 0)}
    return s


def test_lookup():
    s = fake_symbols()
    assert s.lookup(0x08001005) == "irq_wait+0x4"
    assert s.lookup(0x08001040) is None
    assert s.lookup(0x08000000) is None
    assert s.fmt(0x08002011) == "0x08002011 creator5_sense_irq+0x10"


def test_exception_frames():
    sp = 0x2401FF00
    frame = [1, 2, 3, 4, 12, 0x08001003, 0x08001008, 0x01000000]
    stack = [0x11, 0x22, 0xFFFFFFF9] + frame + [0x99]
    frames = c5_swd.exception_frames(sp, stack)
    assert len(frames) == 1
    addr, f = frames[0]
    assert addr == sp + 12
    assert f["pc"] == 0x08001008 and f["lr"] == 0x08001003
    assert f["fp_frame"] is False
    # PSP returns and frames without the Thumb bit are not frames
    assert c5_swd.exception_frames(sp, [0xFFFFFFFD] + frame) == []
    bad = list(frame)
    bad[7] = 0
    assert c5_swd.exception_frames(sp, [0xFFFFFFF9] + bad) == []
    # FP frame flag
    _, f = c5_swd.exception_frames(sp, [0xFFFFFFE9] + frame)[0]
    assert f["fp_frame"] is True


def test_walk_timers():
    mem = {0x100: 0x200, 0x104: 0x08003001, 0x108: 1000,
           0x200: 0, 0x204: 0x08002001, 0x208: 500}
    timers, looped = c5_swd.walk_timers(mem.__getitem__, 0x100, 900)
    assert [t[0] for t in timers] == [0x100, 0x200]
    assert timers[0][3] == 100 and timers[1][3] == -400
    assert not looped
    mem[0x200] = 0x100
    timers, looped = c5_swd.walk_timers(mem.__getitem__, 0x100, 900)
    assert len(timers) == 2 and looped
    # waketime wrapped past 2^32
    mem2 = {0x100: 0, 0x104: 0, 0x108: 5}
    timers, _ = c5_swd.walk_timers(mem2.__getitem__, 0x100, 0xFFFFFFF0)
    assert timers[0][3] == 21


class FakeProbe:
    def __init__(self, mem):
        self.mem = mem

    def words(self, addr, n):
        return [self.mem.get(addr + 4 * i, 0) for i in range(n)]


def test_report():
    sp = 0x2401FFC0
    mem = {0x24003E00: 0x24001000, 0x24003E04: 0x24001000,
           0x24003E08: 0x00000001,
           0x24001000: 0, 0x24001004: 0x08003001, 0x24001008: 2000}
    frame = [0, 0, 0, 0, 0, 0x08001003, 0x08001008, 0x01000000]
    for i, w in enumerate([0xFFFFFFF9] + frame):
        mem[sp + 4 * i] = w
    regs = {"r%d" % i: "0x0" for i in range(13)}
    regs.update(sp=hex(sp), lr="0x08002005", pc="0x08002010",
                xpsr="0x01000026", msp=hex(sp), psp="0x0",
                special="0x00000001")
    words = {k: "0x0" for k in (
        "icsr", "shcsr", "cfsr", "hfsr", "syst_ctrl", "syst_load",
        "syst_val", "nvic_iabr0", "nvic_iabr1", "nvic_iabr2", "nvic_ispr0",
        "nvic_ispr1", "nvic_ispr2", "rcu_rstsck", "ctl_steps",
        "ctl_gap_max", "ctl_gap_at", "ctl_last", "overrun_why",
        "overrun_value", "overrun_took_max")}
    words["dwt_cyccnt"] = "0x3e8"
    words["overrun_why"] = "0x1"
    out = io.StringIO()
    c5_swd.report(FakeProbe(mem), fake_symbols(),
                  {"regs": regs, "words": words}, out)
    text = out.getvalue()
    assert "halted in IRQ22, PRIMASK 1" in text
    assert "pc  0x08002010 creator5_sense_irq+0x10" in text
    assert "interrupted pc 0x08001008 irq_wait+0x8" in text
    assert "overrun record: control silent" in text
    assert "timer 0x24001000 periodic_event+0x0" in text
    assert "(+1000 ticks)" in text


def test_real_elf():
    elfs = sorted(glob.glob(os.path.join(
        ROOT, "firmware/builds/creator5/*/mainboard-stageb.elf")),
        key=os.path.getmtime)
    if not elfs:
        print("  (no stage B build: real ELF test skipped)")
        return
    s = c5_swd.Symbols(elfs[-1])
    assert s.by_name["SchedStatus"][1] == 12
    assert s.by_name["_stack_end"][0] == 0x24020000
    sys_tick = s.by_name["SysTick_Handler"][0]
    assert s.lookup(sys_tick | 1).startswith("SysTick_Handler+")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
