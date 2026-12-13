#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a Creator 5 main board (GD32H757) firmware build before it is kept.

usage: check_c5_mainboard_image.py [--stage a|b|bench] ELF BIN DICT

tools/build_mcu.sh --printer creator5 runs this on klipper.elf,
klipper.bin and klipper.dict of the main board build and refuses to keep
the build if any check fails (docs/creator5/mainboard-firmware.md,
"Stage A status" and "Stage B status"). Exit status: 0 good, 1 a
finding, 2 usage.

--stage a (the default): no motor control in the build (no STEPGLUE
constant, no motor commands). --stage b (mainboard-stageb, built with
--stage-b): Kiln's step glue in it, as docs/creator5/stepglue.md
describes it: STEPGLUE 1, config_motor, motor_set_current,
motor_set_mode, motor_query and motor_probe, the nine
motor<N>_step/_dir/_enable pins, the sense pins reserved as well, and
the ADC0/1 interrupt on creator5_sense_irq (the control step).
--stage bench (mainboard-bench, built with --bench): stage A with the
watchdog and fault test commands, debug_test_hang and debug_test_fault,
both required; a bench build is told apart from a normal one by these
commands.

Layout (the chip's ROM boot loader writes the raw image at 0x08000000;
Flashforge's image has no boot stage of its own):
  - the loadable segments start at 0x08000000 and end inside the
    3840 KiB flash; the .bin is exactly that span (objcopy fills the
    alignment padding between .text and .data);
  - the initial stack pointer is inside the RAM (AXI SRAM, 0x24000000,
    128 KiB), 8-byte aligned;
  - the reset vector is a Thumb address inside the image.
Build properties (simplefoc.md section 4, mainboard-firmware.md 6):
  - hard-float ABI, and ResetHandler loads the SCB address (it enables
    the FPU there, before any other code runs);
  - no static constructors (.init_array, .ctors, .preinit_array);
  - NMI, HardFault, MemManage, BusFault and UsageFault go to
    creator5_fault (motor outputs off, then the watchdog);
  - the data dictionary: MCU gd32h757zg, 600 MHz, 230400 baud on PA10/PA9,
    the twelve motor pins reserved, no debug_test_* commands.
"""
import json
import re
import struct
import sys

FLASH_START = 0x08000000
FLASH_SIZE = 0x3C0000
RAM_START = 0x24000000
RAM_SIZE = 0x20000
SCB_BASE = 0xE000ED00
EF_ARM_ABI_FLOAT_HARD = 0x400
FAULT_VECTORS = {2: "NMI", 3: "HardFault", 4: "MemManage", 5: "BusFault",
                 6: "UsageFault"}
MOTOR_PINS = "PA0,PA1,PA2,PA3,PB6,PB7,PB8,PB9,PC6,PC7,PC8,PC9"
DICT_CONFIG = {
    "MCU": "gd32h757zg",
    "CLOCK_FREQ": 600000000,
    "SERIAL_BAUD": 230400,
    "ADC_MAX": 4095,
    "RESERVE_PINS_serial": "PA10,PA9",
    "RESERVE_PINS_motor": MOTOR_PINS,
}
CONSTRUCTOR_SECTIONS = (".init_array", ".ctors", ".preinit_array")
# Stage B (patch 0012, the step glue)
SENSE_PINS = "PA6,PA7,PB0,PB1,PC4,PC5"
BENCH_COMMANDS = ("debug_test_hang", "debug_test_fault")
MOTOR_COMMANDS = ("config_motor", "motor_set_current", "motor_set_mode",
                  "motor_query", "motor_probe")
MOTOR_VPINS = ["motor%d_%s" % (ch, kind) for ch in range(3)
               for kind in ("step", "dir", "enable")]
ADC0_1_VECTOR = 16 + 18  # exceptions, then IRQ 18 (ADC0_1_IRQn)


class Elf:
    """Just enough of a little-endian ELF32 reader."""

    def __init__(self, data):
        if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
            raise ValueError("not a little-endian ELF32 file")
        self.data = data
        (self.e_type, self.e_machine, _, self.e_entry, phoff, shoff,
         self.e_flags, _, phentsize, phnum, shentsize, shnum,
         shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
        self.segments = [struct.unpack_from("<8I", data, phoff + i * phentsize)
                         for i in range(phnum)]
        raw = [struct.unpack_from("<10I", data, shoff + i * shentsize)
               for i in range(shnum)]
        strtab = raw[shstrndx] if raw else None
        self.sections = []
        for sh in raw:
            name = self._str(strtab[4], sh[0]) if strtab else ""
            self.sections.append((name,) + sh)
        self.symbols = {}
        for sec in self.sections:
            if sec[2] != 2:  # SHT_SYMTAB
                continue
            link = self.sections[sec[7]]
            off, size, entsize = sec[5], sec[6], sec[10]
            for i in range(size // entsize):
                st_name, st_value, st_size, st_info, _, _ = struct.unpack_from(
                    "<IIIBBH", data, off + i * entsize)
                name = self._str(link[5], st_name)
                if name and (st_info & 0xf) == 2:  # STT_FUNC
                    self.symbols.setdefault(name, (st_value, st_size))

    def _str(self, off, idx):
        end = self.data.index(b"\0", off + idx)
        return self.data[off + idx:end].decode("latin-1")

    def func_bytes(self, name):
        """The bytes of a function (Thumb bit cleared), or None."""
        if name not in self.symbols:
            return None
        addr, size = self.symbols[name]
        addr &= ~1
        for p_type, p_offset, _, p_paddr, p_filesz, _, _, _ in self.segments:
            if p_type == 1 and p_paddr <= addr < p_paddr + p_filesz:
                start = p_offset + addr - p_paddr
                return self.data[start:start + size]
        return None

    def name_at(self, addr):
        addr &= ~1
        for name, (value, _) in self.symbols.items():
            if value & ~1 == addr:
                return name
        return None


def check(elf_data, bin_data, dictionary, stage="a"):
    """Return a list of problems (empty when the build is good)."""
    problems = []
    try:
        elf = Elf(elf_data)
    except (ValueError, struct.error, IndexError) as e:
        return ["ELF: %s" % (e,)]

    # Layout: loadable segments with file data, in flash
    loads = [(s[3], s[4]) for s in elf.segments if s[0] == 1 and s[4]]
    if not loads:
        return ["ELF: no loadable data"]
    lo = min(a for a, _ in loads)
    hi = max(a + n for a, n in loads)
    if lo != FLASH_START:
        problems.append("image starts at %#x, not %#x" % (lo, FLASH_START))
    if hi > FLASH_START + FLASH_SIZE:
        problems.append("image ends at %#x, past the flash (%#x)"
                        % (hi, FLASH_START + FLASH_SIZE))
    if len(bin_data) != hi - lo:
        problems.append(".bin is %d bytes, the image spans %d"
                        % (len(bin_data), hi - lo))
    if len(bin_data) < 8 * 4:
        return problems + [".bin too short for a vector table"]

    vectors = struct.unpack_from("<8I", bin_data, 0)
    sp, reset = vectors[0], vectors[1]
    if not (RAM_START < sp <= RAM_START + RAM_SIZE) or sp & 7:
        problems.append("stack pointer %#x not inside the RAM (%#x-%#x) or "
                        "not 8-byte aligned"
                        % (sp, RAM_START, RAM_START + RAM_SIZE))
    if not (reset & 1 and lo <= (reset & ~1) < lo + len(bin_data)):
        problems.append("reset vector %#x not a Thumb address inside the "
                        "image" % (reset,))

    # Build properties
    if not elf.e_flags & EF_ARM_ABI_FLOAT_HARD:
        problems.append("not a hard-float build (e_flags %#x)" % elf.e_flags)
    code = elf.func_bytes("ResetHandler")
    if code is None:
        problems.append("no ResetHandler symbol")
    elif struct.pack("<I", SCB_BASE) not in code and \
            struct.pack("<I", SCB_BASE + 0x88) not in code:
        problems.append("ResetHandler doesn't touch the SCB (FPU enable "
                        "missing?)")
    for sec in elf.sections:
        if sec[0].startswith(CONSTRUCTOR_SECTIONS) and sec[6]:
            problems.append("static constructors in %s (%d bytes)"
                            % (sec[0], sec[6]))
    for idx, what in sorted(FAULT_VECTORS.items()):
        name = elf.name_at(vectors[idx])
        if name != "creator5_fault":
            problems.append("%s vector goes to %s, not creator5_fault"
                            % (what, name or "%#x" % vectors[idx]))

    # Data dictionary
    config = dictionary.get("config", {})
    for key, want in sorted(DICT_CONFIG.items()):
        if config.get(key) != want:
            problems.append("dictionary %s is %r, not %r"
                            % (key, config.get(key), want))
    tests = sorted(c.split()[0] for c in dictionary.get("commands", {})
                   if c.startswith("debug_test_"))
    if stage == "bench":
        missing = [c for c in BENCH_COMMANDS if c not in tests]
        if missing:
            problems.append("test commands missing in a bench build: %s"
                            % ", ".join(missing))
        stage = "a"
    elif tests:
        problems.append("test commands in a normal build: %s"
                        % ", ".join(tests))

    # Motor control: only in stage B, and then all of it
    names = set(c.split()[0] for c in dictionary.get("commands", {}))
    motor_cmds = sorted(names.intersection(MOTOR_COMMANDS))
    pins = dictionary.get("enumerations", {}).get("pin", {})
    vpins = sorted(p for p in pins if p in MOTOR_VPINS)
    if stage == "a":
        if "STEPGLUE" in config or motor_cmds or vpins:
            problems.append("motor control in a stage A build (STEPGLUE %r,"
                            " commands %s)" % (config.get("STEPGLUE"),
                                               ", ".join(motor_cmds) or "-"))
        return problems
    if config.get("STEPGLUE") != 1:
        problems.append("dictionary STEPGLUE is %r, not 1"
                        % (config.get("STEPGLUE"),))
    missing = [c for c in MOTOR_COMMANDS if c not in names]
    if missing:
        problems.append("motor commands missing: %s" % ", ".join(missing))
    if vpins != sorted(MOTOR_VPINS):
        problems.append("motor pins %s, not motor0-2_step/_dir/_enable"
                        % (", ".join(vpins) or "none",))
    if config.get("RESERVE_PINS_motor_sense") != SENSE_PINS:
        problems.append("dictionary RESERVE_PINS_motor_sense is %r, not %r"
                        % (config.get("RESERVE_PINS_motor_sense"),
                           SENSE_PINS))
    if len(bin_data) >= (ADC0_1_VECTOR + 1) * 4:
        vec, = struct.unpack_from("<I", bin_data, ADC0_1_VECTOR * 4)
        name = elf.name_at(vec)
        # link-time optimization may make it file-local under its name
        # plus ".lto_priv.<n>": the same function
        if re.sub(r"\.lto_priv\.\d+$", "", name or "") != "creator5_sense_irq":
            problems.append("ADC0/1 interrupt goes to %s, not"
                            " creator5_sense_irq" % (name or "%#x" % vec,))
    return problems


def main(argv):
    stage = "a"
    if len(argv) > 2 and argv[1] == "--stage":
        stage = argv[2]
        argv = argv[:1] + argv[3:]
    if len(argv) != 4 or stage not in ("a", "b", "bench"):
        sys.stderr.write(__doc__)
        return 2
    with open(argv[1], "rb") as f:
        elf_data = f.read()
    with open(argv[2], "rb") as f:
        bin_data = f.read()
    with open(argv[3]) as f:
        dictionary = json.load(f)
    problems = check(elf_data, bin_data, dictionary, stage)
    what = {"a": "mainboard", "b": "mainboard (stage B)",
            "bench": "mainboard (bench)"}[stage]
    for p in problems:
        print("%s: %s" % (what, p), file=sys.stderr)
    if problems:
        return 1
    sp, reset = struct.unpack_from("<2I", bin_data, 0)
    print("%s: %#x-%#x (%d bytes), SP %#x, reset %#x: ok"
          % (what, FLASH_START, FLASH_START + len(bin_data), len(bin_data),
             sp, reset))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
