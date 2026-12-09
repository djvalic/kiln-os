# SPDX-License-Identifier: GPL-3.0-or-later
"""Count the instructions one control period of foc_loop.elf executes.

usage: count_cycles.py <foc_loop.elf> [objdump]
  Needs the unicorn and pyelftools Python packages (pip install unicorn
  pyelftools). Runs the Cortex-M7 build (m7/foc_loop.cpp) in Unicorn's
  Cortex-M7 emulation: foc_m7_init(), then 400 periods of foc_m7_step() on
  axis 0 with a moving target and phase currents and angle from a simple
  model, and prints the instructions per period by function and by kind,
  and a cycle range from a coarse Cortex-M7 cost model.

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
        self.f = open(path, "rb")
        self.elf = ELFFile(self.f)
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.uc.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_M7)
        self.uc.mem_map(0, 0x10000)  # RET page
        self.uc.mem_map(0x08000000, 0x100000)
        self.uc.mem_map(0x20000000, 0x40000)
        for seg in self.elf.iter_segments():
            if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                self.uc.mem_write(seg["p_vaddr"], seg.data())
        self.sym = {s.name: s["st_value"]
                    for s in self.elf.get_section_by_name(".symtab").iter_symbols()}
        # FPU on (CPACR CP10/CP11 full access), as the glue must do on the
        # MCU: Klipper's start-up leaves it off
        self.fpu_on()
        self.stack = 0x20040000
        self.trace = None

    def fpu_on(self):
        # Unicorn's M-profile model has no system control space to write
        # CPACR through; it starts with the FPU usable. Check: run VMOV.F32.
        code = struct.pack("<HHH", 0xeeb0, 0x0a40, 0xe7fe)  # vmov.f32 s0, s0; b .
        self.uc.mem_write(0x2000, code)
        self.uc.emu_start(0x2000 | 1, 0x2004)

    def call(self, name, r0=0, s0=None):
        self.uc.reg_write(A.UC_ARM_REG_SP, self.stack)
        self.uc.reg_write(A.UC_ARM_REG_LR, RET | 1)
        self.uc.reg_write(A.UC_ARM_REG_R0, r0)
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
        if k == "branch_taken":
            lo += v * COST[k][0]
            hi += v * COST[k][1]
        elif k in COST:
            lo += v * COST[k][0]
            hi += v * COST[k][1]
        else:
            lo += v * COST["other"][0]
            hi += v * COST["other"][1]
    return total, n, lo, hi, {f: c / periods for f, c in funcs.most_common(12)}


def main():
    path = sys.argv[1]
    objdump = sys.argv[2] if len(sys.argv) > 2 else "arm-none-eabi-objdump"
    print("Cortex-M7 loop cost, emulated (instructions executed per motor and period;"
          " cycles: a coarse estimate, no hardware)")
    for name, flags in FLAGS.items():
        total, n, lo, hi, funcs = run(path, objdump, flags)
        kinds = ", ".join(f"{k} {v:.0f}" for k, v in sorted(n.items()) if k != "branch_taken")
        print(f"  {name}: {total:.0f} instructions ({kinds}; taken branches"
              f" {n.get('branch_taken', 0):.0f}), est. {lo:.0f}-{hi:.0f} cycles,"
              f" {lo / 600:.1f}-{hi / 600:.1f} us at 600 MHz")
        print("    by function: " + ", ".join(f"{f} {c:.0f}" for f, c in funcs.items()))


if __name__ == "__main__":
    main()
