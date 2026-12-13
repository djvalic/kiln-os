# SPDX-License-Identifier: GPL-3.0-or-later
"""Count the instructions one control period of foc_loop.elf executes.

usage: count_cycles.py <foc_loop.elf | stepglue.elf | stagec.elf> [objdump]
  Needs the unicorn and pyelftools Python packages (pip install unicorn
  pyelftools). Runs the Cortex-M7 build (m7/foc_loop.cpp) in Unicorn's
  Cortex-M7 emulation: foc_m7_init(), then 400 periods of foc_m7_step() on
  axis 0 with a moving target and phase currents and angle from a simple
  model, and prints the instructions per period by function and by kind,
  and a cycle range from a coarse Cortex-M7 cost model.

With stepglue.elf (the step glue for three motors on a stand-in board,
stepglue_m7.c): sg_m7_setup(), then 400 periods of stepglue_control(), all
three motors stepping (the step pin calls are not counted: they run in
Klipper's step timer), per period and per motor. With stagec.elf (the same
with stage C built in) also the hybrid mode, in open loop and held closed.

The cycle range is an estimate (docs/creator5/simplefoc.md, "Cortex-M7"):
no pipeline, cache or memory model; code and data assumed in TCM.
"""
import collections
import math
import struct
import subprocess
import sys

from elftools.elf.elffile import ELFFile
from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB,
                     Uc)
from unicorn import arm_const as A

RET = 0x00001000  # return address: a page with nothing to run
PERIOD_US = 50
FLAGS = {"angle input": 0, "observer": 1, "angle input, fixed Ts": 2,
         "observer, fixed Ts": 3}

# Coarse Cortex-M7 costs, cycles per instruction: (low, high). The M7
# dual-issues most ALU, load and FPU pairs (low), or not (high).
# VDIV/VSQRT.F32 take 14 cycles (Cortex-M7 TRM, FPU instruction timing).
COST = {
    "fdiv": (14, 14), "fsqrt": (14, 14), "ddiv": (29, 29),
    "branch_taken": (1, 2), "other": (0.5, 1.0),
}


def disassemble(elf, objdump):
    """address -> (mnemonic, function) from objdump."""
    out = subprocess.run([objdump, "-d", "--no-show-raw-insn", "-C", elf],
                         check=True, capture_output=True, text=True).stdout
    ins, func = {}, "?"
    for line in out.splitlines():
        if line.endswith(">:"):
            func = line[line.index("<") + 1:-2]
            continue
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip().endswith(":"):
            try:
                addr = int(parts[0].strip()[:-1], 16)
            except ValueError:
                continue
            ins[addr] = (parts[1].strip(), func)
    return ins


def kind(mn):
    m = mn.split(".")[0]
    if m == "vdiv":
        return "ddiv" if mn.endswith("f64") else "fdiv"
    if m == "vsqrt":
        return "fsqrt"
    if m.startswith("v"):
        return "fpu"
    if m in ("ldr", "ldrb", "ldrh", "ldrd", "ldm", "ldmia", "pop", "vldr"):
        return "load"
    if m in ("str", "strb", "strh", "strd", "stm", "stmia", "push"):
        return "store"
    if m[:1] == "b" or m in ("cbz", "cbnz", "tbb", "tbh"):
        return "branch"
    return "alu"


class Machine:
    def __init__(self, path):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.uc.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_M7)
        self.uc.mem_map(0, 0x10000)  # RET page
        self.uc.mem_map(0x08000000, 0x100000)
        self.uc.mem_map(0x20000000, 0x40000)
        with open(path, "rb") as f:
            elf = ELFFile(f)
            for seg in elf.iter_segments():
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                    self.uc.mem_write(seg["p_vaddr"], seg.data())
            symtab = elf.get_section_by_name(".symtab")
            self.sym = {s.name: s["st_value"] for s in symtab.iter_symbols()}
        self.fpu_check()
        self.stack = 0x20040000

    def fpu_check(self):
        # On the MCU the glue must switch the FPU on (CPACR CP10/CP11):
        # Klipper's start-up leaves it off. Unicorn's M-profile model has
        # no system control space to write CPACR through and starts with
        # the FPU usable; check that by running a VMOV.F32 (then "b .").
        code = struct.pack("<HHH", 0xeeb0, 0x0a40, 0xe7fe)
        self.uc.mem_write(0x2000, code)
        self.uc.emu_start(0x2000 | 1, 0x2004)

    def call(self, name, r0=0, s0=None, r1=0):
        self.uc.reg_write(A.UC_ARM_REG_SP, self.stack)
        self.uc.reg_write(A.UC_ARM_REG_LR, RET | 1)
        self.uc.reg_write(A.UC_ARM_REG_R0, r0)
        self.uc.reg_write(A.UC_ARM_REG_R1, r1)
        if s0 is not None:
            bits = struct.unpack("<I", struct.pack("<f", s0))[0]
            self.uc.reg_write(A.UC_ARM_REG_S0, bits)
        self.uc.emu_start(self.sym[name] | 1, RET, count=50_000_000)

    def inputs(self, ia, ib, angle, t_us):
        base = self.sym["foc_m7_in"]
        self.uc.mem_write(base, struct.pack("<3f", ia, 0, 0))
        self.uc.mem_write(base + 12, struct.pack("<3f", ib, 0, 0))
        self.uc.mem_write(base + 24, struct.pack("<3f", angle, 0, 0))
        self.uc.mem_write(base + 36, struct.pack("<I", t_us & 0xFFFFFFFF))


def run(path, objdump, flags, periods=400):
    ins = disassemble(path, objdump)
    m = Machine(path)
    counts = collections.Counter()
    funcs = collections.Counter()
    last = [None]
    counting = [False]

    def hook(uc, addr, size, _):
        if not counting[0]:
            return
        mn, fn = ins.get(addr, ("?", "?"))
        k = kind(mn)
        counts[k] += 1
        funcs[fn] += 1
        prev = last[0]
        if prev is not None and addr != prev[0] + prev[1]:
            counts["branch_taken"] += 1
        last[0] = (addr, size)

    # Before the first instruction runs: Unicorn doesn't add a hook to
    # code it has already translated
    m.uc.hook_add(UC_HOOK_CODE, hook)
    m.inputs(0, 0, 0, 0)
    m.call("foc_m7_init", flags)
    t_us = struct.unpack("<I", m.uc.mem_read(m.sym["foc_m7_in"] + 36, 4))[0]
    counting[0] = True
    # 2 rev/s, 1 A of q current on a 50-pole-pair rotor
    for k in range(periods):
        t = k * PERIOD_US * 1e-6
        th = 2 * 2 * math.pi * t
        the = 50 * th
        ia, ib = -math.sin(the), math.cos(the)
        t_us += PERIOD_US
        m.inputs(ia, ib, th % (2 * math.pi), t_us)
        last[0] = None
        m.call("foc_m7_step", 0, th + 0.001)
    n = {k: v / periods for k, v in counts.items()}
    total = sum(v for k, v in n.items() if k != "branch_taken")
    lo = hi = 0.0
    for k, v in n.items():
        c_lo, c_hi = COST.get(k, COST["other"])
        lo += v * c_lo
        hi += v * c_hi
    return total, n, lo, hi, {f: c / periods for f, c in funcs.most_common(12)}


def cost(counts, periods, funcs):
    n = {k: v / periods for k, v in counts.items()}
    total = sum(v for k, v in n.items() if k != "branch_taken")
    lo = hi = 0.0
    for k, v in n.items():
        c_lo, c_hi = COST.get(k, COST["other"])
        lo += v * c_lo
        hi += v * c_hi
    return total, n, lo, hi, {f: c / periods for f, c in funcs.most_common(12)}


GLUE_MODES = {"open loop (stage B)": (1, False),
              "angle loop on a sensor": (2, False)}
# stagec.elf (stage C built in): the hybrid, in open loop with the observer
# running, and held in closed loop
STAGEC_MODES = {"hybrid, open loop + observer (stage C)": (3, False),
                "hybrid, closed loop (stage C)": (3, True)}


def run_glue(path, objdump, mode, periods=400, closed=False):
    """Instructions per stepglue_control() call, three motors."""
    ins = disassemble(path, objdump)
    m = Machine(path)
    counts = collections.Counter()
    funcs = collections.Counter()
    last = [None]
    counting = [False]

    def hook(uc, addr, size, _):
        if not counting[0]:
            return
        mn, fn = ins.get(addr, ("?", "?"))
        counts[kind(mn)] += 1
        funcs[fn] += 1
        prev = last[0]
        if prev is not None and addr != prev[0] + prev[1]:
            counts["branch_taken"] += 1
        last[0] = (addr, size)

    m.uc.hook_add(UC_HOOK_CODE, hook)
    base = m.sym["sg_m7_in"]
    m.call("sg_m7_setup", mode)
    if m.uc.reg_read(A.UC_ARM_REG_R0):
        raise SystemExit("sg_m7_setup failed")
    if closed:
        m.call("sg_m7_stagec_closed", 1)
    clock = struct.unpack("<I", m.uc.mem_read(base, 4))[0]
    per = 600 * PERIOD_US
    # 2 rev/s on every motor: 6400 steps/s at 16 microsteps, 1 A
    step_ticks = 600_000_000 // 6400
    next_step = clock + 1000
    for k in range(periods):
        clock += per
        while next_step <= clock:
            m.uc.mem_write(base, struct.pack("<I", next_step & 0xFFFFFFFF))
            for ch in range(3):
                m.call("sg_m7_step", ch, r1=next_step & 0xFFFFFFFF)
            next_step += step_ticks
        th = 2 * 2 * math.pi * k * PERIOD_US * 1e-6
        the = 50 * th
        ia, ib = -math.sin(the), math.cos(the)
        m.uc.mem_write(base, struct.pack("<I", clock & 0xFFFFFFFF))
        m.uc.mem_write(base + 4, struct.pack("<3f", ia, ia, ia))
        m.uc.mem_write(base + 16, struct.pack("<3f", ib, ib, ib))
        rotor = th % (2 * math.pi)
        m.uc.mem_write(base + 28, struct.pack("<3f", rotor, rotor, rotor))
        counting[0] = True
        last[0] = None
        m.call("sg_m7_period", clock & 0xFFFFFFFF)
        counting[0] = False
    on = m.uc.mem_read(base + 4 + 36 + 48, 3)
    if list(on) != [1, 1, 1]:
        raise SystemExit("stepglue.elf: motors not energized (%s)" % list(on))
    return cost(counts, periods, funcs)


def main():
    path = sys.argv[1]
    objdump = sys.argv[2] if len(sys.argv) > 2 else "arm-none-eabi-objdump"
    with open(path, "rb") as f:
        symtab = ELFFile(f).get_section_by_name(".symtab")
        names = {s.name for s in symtab.iter_symbols()}
    glue = "sg_m7_setup" in names
    if glue:
        print("Cortex-M7 step glue cost, emulated (instructions per"
              " stepglue_control(), three motors; cycles: a coarse estimate)")
        modes = dict(GLUE_MODES)
        if "sg_m7_stagec_closed" in names:
            modes.update(STAGEC_MODES)
        for name, (mode, closed) in modes.items():
            total, n, lo, hi, funcs = run_glue(path, objdump, mode,
                                               closed=closed)
            share = [c / 600 / PERIOD_US * 100 for c in (lo, hi)]
            print(f"  {name}: {total:.0f} instructions"
                  f" ({total / 3:.0f} per motor;"
                  f" fdiv {n.get('fdiv', 0):.0f}),"
                  f" est. {lo:.0f}-{hi:.0f} cycles,"
                  f" {lo / 600:.1f}-{hi / 600:.1f} us at 600 MHz,"
                  f" {share[0]:.0f}-{share[1]:.0f} % of the period")
            print("    by function: "
                  + ", ".join(f"{f} {c:.0f}" for f, c in funcs.items()))
        return
    print("Cortex-M7 loop cost, emulated (instructions executed per motor"
          " and period; cycles: a coarse estimate, no hardware)")
    for name, flags in FLAGS.items():
        total, n, lo, hi, funcs = run(path, objdump, flags)
        kinds = ", ".join(f"{k} {v:.0f}" for k, v in sorted(n.items())
                          if k != "branch_taken")
        print(f"  {name}: {total:.0f} instructions ({kinds}; taken branches"
              f" {n.get('branch_taken', 0):.0f}), est. {lo:.0f}-{hi:.0f}"
              f" cycles, {lo / 600:.1f}-{hi / 600:.1f} us at 600 MHz")
        print("    by function: "
              + ", ".join(f"{f} {c:.0f}" for f, c in funcs.items()))


if __name__ == "__main__":
    main()
