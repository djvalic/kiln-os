#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/check_c5_mainboard_image.py, the Creator 5 main board build check
that tools/build_mcu.sh runs: a real build passes, and each kind of broken
build (moved image, stack outside the RAM, reset vector outside the image,
soft float, no FPU enable, static constructors, a fault vector not on the
safe-state handler, wrong dictionary constants, motor pins not reserved,
test commands) is refused.

usage: python3 tools/test_check_c5_mainboard_image.py [BUILD_DIR [KLIPPY]]

BUILD_DIR holds mainboard.elf, mainboard.bin and mainboard.dict, as
tools/build_mcu.sh --printer creator5 writes them; the default is the
newest firmware/builds/creator5/<version>/ that has them ("-" for the
default when KLIPPY follows).

With KLIPPY (a Klipper checkout's klippy/, best at klipper.mk's commit;
needs greenlet, cffi, pyserial and gcc) it also runs Klipper's batch mode
with the build's dictionary: a config that uses any motor pin stops with
"reserved for motor", one with a heater pin and the bed thermistor loads.
"""
import copy
import glob
import json
import os
import contextlib
import io
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import check_c5_mainboard_image as chk  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def find_build():
    dirs = [d for d in glob.glob(os.path.join(ROOT, "firmware", "builds",
                                              "creator5", "*"))
            if os.path.exists(os.path.join(d, "mainboard.elf"))]
    return max(dirs, key=os.path.getmtime) if dirs else None


def refused(name, elf, bin_, dct, needle):
    problems = chk.check(elf, bin_, dct)
    hit = any(needle in p for p in problems)
    check("%s: refused (%s)" % (name, "; ".join(problems) or "no finding"),
          hit)


def patch_word(data, off, value):
    b = bytearray(data)
    struct.pack_into("<I", b, off, value)
    return bytes(b)


BATCH_CFG = """[mcu]
serial: /dev/null
[printer]
kinematics: none
max_velocity: 1
max_accel: 1
[output_pin test]
pin: %s
[temperature_sensor bed]
sensor_type: Generic 3950
sensor_pin: PC3
"""


def batch(klippy, dict_path, pin):
    """Klipper's batch mode with this config; returns (rc, log text)."""
    tmp = tempfile.mkdtemp()
    try:
        cfg = os.path.join(tmp, "printer.cfg")
        with open(cfg, "w") as f:
            f.write(BATCH_CFG % (pin,))
        gcode = os.path.join(tmp, "in.gcode")
        with open(gcode, "w") as f:
            f.write("G4 P1\n")
        log = os.path.join(tmp, "klippy.log")
        rc = subprocess.run(
            [sys.executable, os.path.join(klippy, "klippy.py"), cfg,
             "-i", gcode, "-o", os.path.join(tmp, "out"), "-d", dict_path,
             "-l", log], cwd=os.path.dirname(os.path.abspath(klippy)),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=120, check=False).returncode
        with open(log) as f:
            return rc, f.read()
    finally:
        shutil.rmtree(tmp)


def main():
    build = sys.argv[1] if len(sys.argv) > 1 else None
    if build in (None, "-"):
        build = find_build()
    if not build:
        # Nothing built yet: skipped, as the other tests skip a missing
        # prerequisite (a BUILD_DIR given on the command line must exist)
        print("skipped: no build (run tools/build_mcu.sh --printer creator5)")
        return 0
    with open(os.path.join(build, "mainboard.elf"), "rb") as f:
        elf = f.read()
    with open(os.path.join(build, "mainboard.bin"), "rb") as f:
        bin_ = f.read()
    with open(os.path.join(build, "mainboard.dict")) as f:
        dct = json.load(f)
    print("build: %s" % (build,))

    problems = chk.check(elf, bin_, dct)
    check("the build passes (%s)" % ("; ".join(problems) or "no finding"),
          not problems)

    e = chk.Elf(elf)
    sp, reset = struct.unpack_from("<2I", bin_, 0)
    check("SP is the top of the 128 KiB AXI SRAM", sp == 0x24020000)
    check("ResetHandler is the reset vector",
          e.name_at(reset) == "ResetHandler")
    check("motor pins reserved in the dictionary",
          dct["config"].get("RESERVE_PINS_motor") == chk.MOTOR_PINS)

    # Layout
    refused("stack pointer in flash", elf, patch_word(bin_, 0, 0x08001000),
            dct, "stack pointer")
    refused("stack pointer past the RAM", elf,
            patch_word(bin_, 0, 0x24020000 + 8), dct, "stack pointer")
    refused("unaligned stack pointer", elf,
            patch_word(bin_, 0, 0x2401fffc), dct, "stack pointer")
    refused("reset vector outside the image", elf,
            patch_word(bin_, 4, 0x08100001), dct, "reset vector")
    refused("reset vector without the Thumb bit", elf,
            patch_word(bin_, 4, reset & ~1), dct, "reset vector")
    refused(".bin shorter than the image", elf, bin_[:-4], dct, ".bin is")
    # Move the first loadable segment's physical address
    b = bytearray(elf)
    phoff, = struct.unpack_from("<I", elf, 28)
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type, _, _, p_paddr, p_filesz = struct.unpack_from("<5I", elf, off)
        if p_type == 1 and p_filesz and p_paddr == 0x08000000:
            struct.pack_into("<I", b, off + 12, 0x08010000)
            break
    refused("image linked at 0x08010000", bytes(b), bin_, dct,
            "image starts at")

    # Build properties
    b = bytearray(elf)
    flags, = struct.unpack_from("<I", elf, 36)
    struct.pack_into("<I", b, 36, flags & ~chk.EF_ARM_ABI_FLOAT_HARD)
    refused("soft-float build", bytes(b), bin_, dct, "hard-float")
    code = e.func_bytes("ResetHandler")
    b = bytearray(elf)
    start = elf.index(code)
    b[start:start + len(code)] = code.replace(
        struct.pack("<I", chk.SCB_BASE), b"\0\0\0\0")
    refused("ResetHandler without the FPU enable", bytes(b), bin_, dct,
            "SCB")
    # Rename a section that has a size (.stack) to .ctors
    b = bytearray(elf)
    shstrndx, = struct.unpack_from("<H", elf, 50)
    for sec in e.sections:
        if sec[0] == ".stack" and sec[6]:
            name_off = e.sections[shstrndx][5] + sec[1]
            b[name_off:name_off + 6] = b".ctors"
            break
    refused("static constructors", bytes(b), bin_, dct, "constructors")
    refused("HardFault on the default handler", elf,
            patch_word(bin_, 3 * 4, e.symbols["DefaultHandler"][0] | 1),
            dct, "HardFault vector")
    refused("NMI on the default handler", elf,
            patch_word(bin_, 2 * 4, e.symbols["DefaultHandler"][0] | 1),
            dct, "NMI vector")

    # Dictionary
    for key, value in [("MCU", "stm32h743xx"), ("CLOCK_FREQ", 400000000),
                       ("SERIAL_BAUD", 250000),
                       ("RESERVE_PINS_serial", "PB7,PB6")]:
        d = copy.deepcopy(dct)
        d["config"][key] = value
        refused("dictionary %s %r" % (key, value), elf, bin_, d, key)
    d = copy.deepcopy(dct)
    del d["config"]["RESERVE_PINS_motor"]
    refused("motor pins not reserved", elf, bin_, d, "RESERVE_PINS_motor")
    d = copy.deepcopy(dct)
    d["config"]["RESERVE_PINS_motor"] = "PA0,PA1,PA2,PA3"
    refused("only some motor pins reserved", elf, bin_, d,
            "RESERVE_PINS_motor")
    d = copy.deepcopy(dct)
    d["commands"]["debug_test_hang"] = 99
    refused("test command in the build", elf, bin_, d, "test commands")

    # The command line
    with contextlib.redirect_stderr(io.StringIO()):
        check("usage error without arguments", chk.main(["x"]) == 2)
    check("command line passes the build",
          chk.main(["x", os.path.join(build, "mainboard.elf"),
                    os.path.join(build, "mainboard.bin"),
                    os.path.join(build, "mainboard.dict")]) == 0)

    # Klipper's host side refuses the motor pins
    if len(sys.argv) > 2:
        klippy = sys.argv[2]
        dict_path = os.path.join(build, "mainboard.dict")
        for pin in chk.MOTOR_PINS.split(","):
            rc, log = batch(klippy, dict_path, pin)
            check("batch: %s refused" % pin,
                  rc != 0 and "pin %s is reserved for motor" % pin in log)
        rc, log = batch(klippy, dict_path, "PD2")
        check("batch: PD2 output and PC3 thermistor load", rc == 0)

    print("%d failure(s)" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
