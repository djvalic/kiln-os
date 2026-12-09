#!/usr/bin/env python3
# Copyright (C) 2026 Hunter Laux <hunterlaux@gmail.com>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""
tools/flash_gd32.py (kiln-flash-gd32) - the Creator 5 main board's GD32H757
through the chip's ROM boot loader (docs/creator5/mainboard-firmware.md,
"The flasher").

  kiln-flash-gd32 --identify      read only: boot loader, chip ID, option
                                  bytes, the application's vector table
  kiln-flash-gd32 --read FILE     read only: the main flash into FILE (a
                                  backup of stock's firmware)
  kiln-flash-gd32 --write BIN     erase the sectors BIN needs, write, read
                                  back and compare
  kiln-flash-gd32 --verify BIN    read only: compare the flash with BIN

Every mode: the main board's lock (/run/kiln/mainboard/lock, the one
kiln-mainboard-reset takes for a pulse) and the port's flock (Klipper's
exclusive open) first, or nothing is done (exit 4); BOOT0 (GPIO 50) high
and an NRST (GPIO 49) pulse, 8E1, sync; the boot loader's Get, Get Version
and Get ID; the option bytes read. At the end, on every path (errors,
SIGINT, SIGTERM, SIGHUP): BOOT0 low and an NRST pulse, so the application
starts. This is the only Kiln tool that drives BOOT0 high
(kiln-mainboard-reset refuses to).

The protocol (sources in docs/borrowed.md, "Facts"):
  - Sync: 0x7F, answered with ACK 0x79 (NACK is 0x1F). 8 data bits, even
    parity, 1 stop bit. GigaDevice's AN027 (GD32F4) uses 57600 baud; the
    boot loader takes its speed from the 0x7F. The default here, 230400, is
    past ST's AN3155 (115200) and was measured on the board (BAUD below).
  - A command is its code and the code's complement; ACK or NACK. An
    address is 4 bytes, MSB first, plus their XOR. Get 0x00, Get Version
    0x01, Get ID 0x02, Read Memory 0x11 (N-1 and its complement, then N
    bytes, N <= 256), Write Memory 0x31 (N-1, the data, their XOR; N <=
    256), Erase 0x43 / Extended Erase 0x44 (count-1 and page numbers, two
    bytes each MSB first for 0x44, then their XOR). Which erase the chip
    has is read from Get's list, not assumed.
  - GD32H757: main flash at 0x08000000, 960 sectors of 4 KiB (3840 KiB);
    the boot loader in system memory at 0x1FF00000; option bytes as the
    flash controller's registers (FMC 0x52002000): OBSTAT0_EFT/MDF (SPC
    0xAA none, 0xCC high, others low; SCR bit 21), DCRPADDR_EFT and
    SCRADDR_EFT (an area only when start < end), WP_EFT (bit = 0:
    sectors protected), BTADDR_EFT (BOOT_ADDR0 low half, BOOT_ADDR1 high
    half, address >> 16).

What it never does, by construction: commands outside an allowlist are
never sent (read-only modes: Get, Get Version, Get ID, Read Memory;
--write adds Write Memory and the erase); Go, Write/Readout
Protect/Unprotect and the special (mass) erase codes are in no list;
Write Memory only to the main flash, never to the option bytes. --write
is refused unless the option bytes show no protection (SPC 0xAA, no SCR,
no DCRP or secure area, no write protection, no pending change) and the
boot addresses are the factory ones (0x08000000 / 0x1FF00000). The boot
loader returns only OBSTAT0_EFT as the chip holds it, so all six are read
first from the running application (Klipper's debug_read, before BOOT0 is
touched), and OBSTAT0_EFT again through the boot loader, which must match.
--no-app-check skips the application's read, for a board whose
application doesn't run: then only OBSTAT0_EFT is checked.
The vector table (the first 256 bytes) is written last: an interrupted
write leaves sector 0 starting erased, so the chip doesn't run half an
image.

Exit status: 0 done, 1 failed (no answer, a NACK, a timeout, a
mismatch), 2 usage or not a Creator 5, 3 refused (protection, option
bytes unreadable, not an image for 0x08000000, FILE exists), 4 the lock
or the port is held (Klipper, a reset, another flash), 128 + the signal
when interrupted. Nothing runs without one of the four modes.
"""

import argparse
import json
import os
import signal
import struct
import sys
import time


def _shared_dir():
    """tools/ in a checkout, /usr/lib/ad5x on a printer"""
    here = os.path.dirname(os.path.realpath(__file__))
    for d in (here, "/usr/lib/ad5x"):
        if os.path.isfile(os.path.join(d, "mainboard_isp.py")):
            return d
    return here


sys.path.insert(0, _shared_dir())
# The BOOT0/NRST, serial port and lock code the AD5X's flash_n32.py shares
from mainboard_isp import (  # noqa: E402
    BOOT0_GPIO,
    MAINBOARD_LOCK,
    NRST_GPIO,
    SerialPort,
    enter_isp_mode,
    exit_isp_mode,
    gpio_get_value,
    reset_mcu,
    take_lock,
)

PORT = "/dev/ttyS2"
# 230400: 460800 verified the whole flash on a 5 Pro (2026-12-08), 921600
# NACKed; the default is one step below the fastest that passed.
BAUD = 230400
BAUDS = (9600, 19200, 38400, 57600, 115200, 230400, 460800)

ACK, NACK, SYNC = 0x79, 0x1F, 0x7F
CMD_GET, CMD_GET_VERSION, CMD_GET_ID = 0x00, 0x01, 0x02
CMD_READ, CMD_WRITE, CMD_ERASE, CMD_EXT_ERASE = 0x11, 0x31, 0x43, 0x44
CMD_NAMES = {0x00: "Get", 0x01: "Get Version", 0x02: "Get ID",
             0x11: "Read Memory", 0x21: "Go", 0x31: "Write Memory",
             0x43: "Erase", 0x44: "Extended Erase", 0x63: "Write Protect",
             0x73: "Write Unprotect", 0x82: "Readout Protect",
             0x92: "Readout Unprotect"}
READ_ONLY = frozenset((CMD_GET, CMD_GET_VERSION, CMD_GET_ID, CMD_READ))
WRITING = READ_ONLY | {CMD_WRITE, CMD_ERASE, CMD_EXT_ERASE}

FLASH_BASE = 0x08000000
SECTOR = 4096
FLASH_SECTORS = 960                     # 3840 KiB, the GD32H757's
BLOCK = 256                             # Read/Write Memory's maximum
DENSITY = 0x1FF0F7E0                    # main flash size in KiB, high half
FMC = 0x52002000
OB_REGS = (("OBSTAT0_EFT", 0x1C), ("OBSTAT0_MDF", 0x20),
           ("DCRPADDR_EFT", 0x28), ("SCRADDR_EFT", 0x30),
           ("WP_EFT", 0x38), ("BTADDR_EFT", 0x40))
SPC_NONE, SPC_HIGH = 0xAA, 0xCC
WP_ALL = 0x3FFFFFFF                     # bits 0-29, 1 = not protected
BTADDR_FACTORY = 0x1FF00800             # BOOT0 low 0x0800, high 0x1FF0
ERASE_GROUP = 8                         # sectors per erase command
# The running application's view of the option bytes: Klipper's debug_read
# (stock's firmware and mainline both have it) on the application's link.
# The ROM boot loader doesn't return the live registers except OBSTAT0_EFT
# (docs/creator5/mainboard-firmware.md, "The probe").
APP_BAUD = 230400
KLIPPY_DIR = "/usr/lib/klipper/klippy"
DEBUG_READ = "debug_read order=%c addr=%u"
APP_FAKE_ENV = "KILN_FLASH_GD32_APP"    # tests: a JSON file, not the board

OK, FAILED, USAGE, REFUSED, BUSY = 0, 1, 2, 3, 4


class RomError(Exception):
    """The boot loader didn't answer as the protocol says"""


class Nack(RomError):
    pass


class Interrupted(BaseException):
    """A signal: the finally blocks put BOOT0 low and reset the chip"""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def xor(data) -> int:
    x = 0
    for b in data:
        x ^= b
    return x


class Rom:
    """The ROM boot loader's commands, each one checked against an
    allowlist before a byte of it is sent."""

    def __init__(self, ser, allowed):
        self.ser = ser
        self.allowed = frozenset(allowed)
        self.commands = ()
        self.flash_size = FLASH_SECTORS * SECTOR

    def _ack(self, what, timeout):
        r = self.ser.read_exact(1, timeout_s=timeout)
        if not r:
            raise RomError(f"{what}: no answer in {timeout:g} s")
        if r[0] == NACK:
            raise Nack(f"{what}: NACK")
        if r[0] != ACK:
            raise RomError(f"{what}: 0x{r[0]:02X}, not ACK")

    def _send(self, data):
        self.ser.write_all(bytes(data))

    def _command(self, code, timeout=1.0):
        if code not in self.allowed:
            raise AssertionError(f"command 0x{code:02X} not allowed here")
        if self.commands and code not in self.commands:
            raise RomError(f"{CMD_NAMES.get(code, hex(code))} (0x{code:02X})"
                           " is not in the boot loader's command list")
        self.ser.flush()
        self._send((code, code ^ 0xFF))
        self._ack(CMD_NAMES.get(code, f"0x{code:02X}"), timeout)

    def _address(self, addr, what):
        a = struct.pack(">I", addr)
        self._send(a + bytes((xor(a),)))
        self._ack(f"{what} at 0x{addr:08X}", 1.0)

    def sync(self, timeout=1.0):
        """0x7F once: True on ACK, the byte (or None) otherwise"""
        self.ser.flush()
        self._send((SYNC,))
        r = self.ser.read_exact(1, timeout_s=timeout)
        if r and r[0] == ACK:
            return True
        return r[0] if r else None

    def get(self):
        self._command(CMD_GET)
        n = self.ser.read_exact(1)
        if not n:
            raise RomError("Get: no length")
        body = self.ser.read_exact(n[0] + 1)
        if len(body) != n[0] + 1:
            raise RomError("Get: short answer")
        self._ack("Get (end)", 1.0)
        self.commands = tuple(body[1:])
        return body[0], self.commands

    def get_version(self):
        self._command(CMD_GET_VERSION)
        body = self.ser.read_exact(3)
        if len(body) != 3:
            raise RomError("Get Version: short answer")
        self._ack("Get Version (end)", 1.0)
        return tuple(body)

    def get_id(self):
        self._command(CMD_GET_ID)
        n = self.ser.read_exact(1)
        if not n:
            raise RomError("Get ID: no length")
        pid = self.ser.read_exact(n[0] + 1)
        if len(pid) != n[0] + 1:
            raise RomError("Get ID: short answer")
        self._ack("Get ID (end)", 1.0)
        return pid

    def read(self, addr, length):
        if not 1 <= length <= BLOCK:
            raise AssertionError("read length")
        self._command(CMD_READ)
        self._address(addr, "Read Memory")
        n = length - 1
        self._send((n, n ^ 0xFF))
        self._ack(f"Read Memory of {length} bytes", 1.0)
        data = self.ser.read_exact(length, timeout_s=2.0)
        if len(data) != length:
            raise RomError(f"Read Memory at 0x{addr:08X}: {len(data)} of "
                           f"{length} bytes")
        return data

    def write(self, addr, data):
        """Main flash only: never the option bytes or anything else"""
        end = FLASH_BASE + self.flash_size
        if not (1 <= len(data) <= BLOCK and len(data) % 4 == 0
                and FLASH_BASE <= addr and addr + len(data) <= end):
            raise AssertionError(f"write of {len(data)} at 0x{addr:08X}")
        self._command(CMD_WRITE)
        self._address(addr, "Write Memory")
        n = len(data) - 1
        frame = bytes((n,)) + bytes(data)
        self._send(frame + bytes((xor(frame),)))
        self._ack(f"Write Memory at 0x{addr:08X}", 2.0)

    def erase(self, sectors):
        """Sector numbers from 0x08000000; never a special (mass) erase"""
        if not sectors or len(sectors) > ERASE_GROUP or any(
                not 0 <= s < self.flash_size // SECTOR for s in sectors):
            raise AssertionError(f"erase {sectors}")
        timeout = 2.0 + 0.5 * len(sectors)
        if CMD_EXT_ERASE in self.commands:
            self._command(CMD_EXT_ERASE)
            frame = struct.pack(">H", len(sectors) - 1)
            frame += b"".join(struct.pack(">H", s) for s in sectors)
        elif CMD_ERASE in self.commands:
            if max(sectors) > 0xFF:
                raise RomError("Erase (0x43) numbers pages in one byte: "
                               f"sector {max(sectors)} is out of its reach")
            self._command(CMD_ERASE)
            frame = bytes((len(sectors) - 1,)) + bytes(sectors)
        else:
            raise RomError("the boot loader lists no erase command")
        self._send(frame + bytes((xor(frame),)))
        self._ack(f"erase of sectors {sectors[0]}-{sectors[-1]}", timeout)


def read_word(rom, addr):
    """(value, None) or (None, why)"""
    try:
        return struct.unpack("<I", rom.read(addr, 4))[0], None
    except Nack:
        return None, "NACK"


def rom_eft(rom):
    """OBSTAT0_EFT through the boot loader (None: NACKed): the one option
    byte register it returns as the application reads it"""
    return read_word(rom, FMC + dict(OB_REGS)["OBSTAT0_EFT"])[0]


def check_rom_eft(eft, app):
    """Lines and refusals for the boot loader's OBSTAT0_EFT, against the
    application's when there is one"""
    if eft is None:
        return (["  OBSTAT0_EFT   not readable (NACK)"],
                ["OBSTAT0_EFT not readable through the boot loader"])
    lines, refuse = describe_option_bytes({"OBSTAT0_EFT": eft})
    if app is not None and app["OBSTAT0_EFT"] != eft:
        refuse.append(f"OBSTAT0_EFT differs: application "
                      f"0x{app['OBSTAT0_EFT']:08X}, boot loader 0x{eft:08X}")
    return lines, refuse


class AppError(Exception):
    """The running application didn't give the option bytes"""


def app_option_bytes(port):
    """{name: value} of OB_REGS, read by the running application with
    debug_read (32 bit), after Klipper's identify handshake. Sends nothing
    else, and only these six addresses. AppError when it can't."""
    fake = os.environ.get(APP_FAKE_ENV)
    if fake:
        with open(fake) as f:
            d = json.load(f)
        if "error" in d:
            raise AppError(d["error"])
        return {name: d[name] for name, _ in OB_REGS}
    if KLIPPY_DIR not in sys.path:
        sys.path.insert(0, KLIPPY_DIR)
    try:
        import reactor
        import serial
        import serialhdl
    except ImportError as e:
        raise AppError(
            f"Klipper's host code isn't in {KLIPPY_DIR} ({e})") from e
    r = reactor.Reactor()
    ser = serialhdl.SerialReader(r)
    out = {}

    def job(eventtime):
        try:
            dev = serial.Serial(baudrate=APP_BAUD, timeout=0, exclusive=True)
            dev.port = port
            dev.rts = False
            dev.open()
        except (OSError, serial.SerialException) as e:
            out["error"] = f"can't open {port}: {e}"
            r.end()
            return
        try:
            if not ser._start_session(dev):
                out["error"] = "no answer to Klipper's identify"
                return
            try:
                ser.get_msgparser().lookup_command(DEBUG_READ)
            except Exception:
                out["error"] = "the firmware has no debug_read"
                return
            vals = {}
            for name, off in OB_REGS:
                res = ser.send_with_response(
                    f"debug_read order=2 addr={FMC + off}", "debug_result")
                vals[name] = res["val"] & 0xFFFFFFFF
            out["values"] = vals
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {e}"
        finally:
            ser.disconnect()
            r.end()

    r.register_callback(job)
    r.run()
    r.finalize()
    if "values" not in out:
        raise AppError(out.get("error", "no answer"))
    return out["values"]


def area(v):
    """(start, end) of a DCRP or secure area register, or None if off"""
    start, end = v & 0x7FF, (v >> 16) & 0x7FF
    return (start, end) if start < end else None


def describe_option_bytes(ob):
    """Lines for the option bytes and the reasons a write is refused"""
    lines, refuse = [], []
    missing = [k for k, v in ob.items() if v is None]
    for k, v in ob.items():
        if v is None:
            lines.append(f"  {k:<13} not readable (NACK)")
            continue
        text = ""
        if k.startswith("OBSTAT0"):
            spc = (v >> 8) & 0xFF
            level = {SPC_NONE: "no protection", SPC_HIGH: "HIGH (permanent)"
                     }.get(spc, "low")
            text = f"SPC 0x{spc:02X} ({level}), SCR {(v >> 21) & 1}"
            if k == "OBSTAT0_EFT":
                if spc != SPC_NONE:
                    refuse.append(f"security protection SPC 0x{spc:02X}")
                if v >> 21 & 1:
                    refuse.append("secure access mode (SCR) on")
        elif k in ("DCRPADDR_EFT", "SCRADDR_EFT"):
            a = area(v)
            text = "no area" if a is None else f"area {a[0]}-{a[1]}"
            if a is not None:
                refuse.append(f"{k[:-4]} area {a[0]}-{a[1]}")
        elif k == "WP_EFT":
            unprot = v & WP_ALL
            text = ("no sector protected" if unprot == WP_ALL else
                    f"protected groups 0x{WP_ALL & ~unprot:08X}")
            if unprot != WP_ALL:
                refuse.append(f"erase/program protection (WP_EFT 0x{v:08X})")
        elif k == "BTADDR_EFT":
            text = (f"BOOT0 low -> 0x{(v & 0xFFFF) << 16:08X}, high -> "
                    f"0x{(v >> 16) << 16:08X}")
            if v != BTADDR_FACTORY:
                refuse.append("boot addresses not the factory 0x08000000 / "
                              "0x1FF00000")
        lines.append(f"  {k:<13} 0x{v:08X}  {text}")
    eft, mdf = ob.get("OBSTAT0_EFT"), ob.get("OBSTAT0_MDF")
    if eft is not None and mdf is not None and eft != mdf:
        refuse.append("a pending option byte change (OBSTAT0_MDF differs)")
    if missing:
        refuse.insert(0, "option bytes not readable: " + ", ".join(missing))
    return lines, refuse


def check_image(image, flash_size):
    """Reasons BIN is not an image for 0x08000000 (empty when it is)"""
    problems = []
    if not image:
        return ["empty"]
    if len(image) > flash_size:
        problems.append(f"{len(image)} bytes, the flash has {flash_size}")
    if len(image) < 8:
        return problems + ["shorter than a vector table"]
    sp, reset = struct.unpack_from("<II", image, 0)
    if not (0x20000000 < sp <= 0x20020000 or 0x24000000 < sp <= 0x24080000):
        problems.append(f"initial stack pointer 0x{sp:08X} not in DTCM or "
                        "AXI SRAM")
    if not (reset & 1 and FLASH_BASE <= reset < FLASH_BASE + len(image)):
        problems.append(f"reset vector 0x{reset:08X} not a Thumb address "
                        "inside the image")
    return problems


def read_flash(rom, length, progress=True):
    out = bytearray()
    addr = FLASH_BASE
    while len(out) < length:
        n = min(BLOCK, length - len(out))
        out += rom.read(addr, n)
        addr += n
        if progress and (len(out) % 16384 == 0 or len(out) == length):
            print(f"\rReading: {len(out) // 1024}/{length // 1024} KiB",
                  end="", flush=True)
    if progress:
        print()
    return bytes(out)


def compare(want, got):
    """(first differing address, differing bytes) or None"""
    bad = [i for i in range(len(want)) if want[i] != got[i]]
    if not bad:
        return None
    return FLASH_BASE + bad[0], len(bad)


def padded(image):
    rem = len(image) % 8
    return image + b"\xff" * ((8 - rem) % 8)


def write_flash(rom, image):
    """Erase, write (the vector table's block last), read back"""
    data = padded(image)
    sectors = list(range((len(data) + SECTOR - 1) // SECTOR))
    print(f"Erasing {len(sectors)} sectors "
          f"(0x{FLASH_BASE:08X}-0x{FLASH_BASE + len(sectors) * SECTOR:08X})"
          "...", flush=True)
    for i in range(0, len(sectors), ERASE_GROUP):
        rom.erase(sectors[i:i + ERASE_GROUP])
    blocks = [(off, data[off:off + BLOCK])
              for off in range(0, len(data), BLOCK)]
    order = blocks[1:] + blocks[:1]
    done = 0
    for off, block in order:
        if block != b"\xff" * len(block):
            rom.write(FLASH_BASE + off, block)
        done += 1
        if done % 64 == 0 or done == len(order):
            print(f"\rWriting: {done}/{len(order)} blocks", end="",
                  flush=True)
    print()
    print("Reading back...", flush=True)
    got = read_flash(rom, len(data))
    return compare(data, got)


def os_release_codename(path=None):
    path = path or os.environ.get("KILN_OS_RELEASE", "/usr/lib/os-release")
    try:
        with open(path) as f:
            for line in f:
                if line.startswith("VERSION_CODENAME="):
                    return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return ""


def parse_length(text):
    try:
        n = int(text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if n <= 0:
        raise argparse.ArgumentTypeError("must be above 0")
    return n


def enter_rom(ser, baud, attempts=3):
    """BOOT0 high, NRST pulse, 8E1, 0x7F: True once ACKed"""
    rom = Rom(ser, ())
    for i in range(attempts):
        print(f"Entering the ROM boot loader (BOOT0 high, NRST pulse), "
              f"try {i + 1}...", flush=True)
        enter_isp_mode(BOOT0_GPIO, NRST_GPIO)
        time.sleep(0.1)     # 300 ms after NRST in all, as AN027 waits
        ser.configure(baud, even_parity=True)
        r = rom.sync()
        if r is True:
            print(f"Boot loader synced at {baud} 8E1.")
            return True
        print("  no answer to 0x7F" if r is None else
              f"  0x7F answered with 0x{r:02X}, not ACK")
    return False


def leave_rom():
    """BOOT0 low, NRST pulse; True when BOOT0 reads low afterwards"""
    ok = True
    for attempt in range(2):
        try:
            exit_isp_mode(BOOT0_GPIO, NRST_GPIO)
            break
        except OSError as e:
            print(f"Error: can't drive BOOT0 (GPIO {BOOT0_GPIO}) low: {e}",
                  file=sys.stderr)
            if attempt:
                ok = False
    try:
        reset_mcu(NRST_GPIO)
    except OSError as e:
        print(f"Error: NRST (GPIO {NRST_GPIO}) pulse failed: {e}",
              file=sys.stderr)
        ok = False
    level = gpio_get_value(BOOT0_GPIO)
    if level != 0:
        print(f"Error: BOOT0 (GPIO {BOOT0_GPIO}) reads {level}, not 0: the "
              "next reset may start the ROM boot loader. Run "
              "kiln-mainboard-reset --setup, or power-cycle.",
              file=sys.stderr)
        ok = False
    return ok


def identify(rom, flash_size):
    vt, why = None, None
    try:
        vt = rom.read(FLASH_BASE, 8)
    except Nack:
        why = "NACK (read protection?)"
    if vt is not None:
        sp, reset = struct.unpack("<II", vt)
        print(f"Application at 0x{FLASH_BASE:08X}: stack 0x{sp:08X}, reset "
              f"0x{reset:08X}" + (" (erased)" if vt == b"\xff" * 8 else ""))
    else:
        print(f"Application at 0x{FLASH_BASE:08X}: not readable, {why}")
    print(f"Main flash: {flash_size // 1024} KiB")


def session(args, ser, mode, image):
    rom = Rom(ser, WRITING if mode == "write" else READ_ONLY)
    if not enter_rom(ser, args.baud):
        print("Error: the ROM boot loader didn't answer. Nothing written.",
              file=sys.stderr)
        return FAILED
    version, cmds = rom.get()
    print(f"Boot loader: protocol 0x{version:02X}, commands "
          + " ".join(f"{c:02X}" for c in cmds))
    ver, o1, o2 = rom.get_version()
    print(f"Get Version: 0x{ver:02X} (0x{o1:02X} 0x{o2:02X})")
    print("Chip ID: 0x" + rom.get_id().hex().upper())
    density, _ = read_word(rom, DENSITY)
    if density is not None:
        kib = density >> 16
        print(f"Density word 0x{density:08X}: {kib} KiB")
        if 0 < kib * 1024 <= FLASH_SECTORS * SECTOR and kib % 4 == 0:
            rom.flash_size = kib * 1024
    else:
        print(f"Density word 0x{DENSITY:08X}: not readable, assuming "
              f"{rom.flash_size // 1024} KiB")
    app, app_err = getattr(args, "app_ob", None), getattr(args, "app_err",
                                                          None)
    refuse = []
    if app is not None:
        print("Option bytes, read by the running application (debug_read):")
        lines, r = describe_option_bytes(app)
        for line in lines:
            print(line)
        refuse += r
    elif mode in ("identify", "write"):
        print(f"Option bytes from the running application: not read "
              f"({app_err}).")
        if not getattr(args, "no_app_check", False):
            refuse.append(f"option bytes not read from the application "
                          f"({app_err})")
    print("Through the boot loader (OBSTAT0_EFT, the one it returns as the "
          "chip holds it):")
    lines, r = check_rom_eft(rom_eft(rom), app)
    for line in lines:
        print(line)
    refuse += r
    print("Writing would be " + ("REFUSED: " + "; ".join(refuse) if refuse
                                 else "allowed (no protection)"))

    if mode == "identify":
        identify(rom, rom.flash_size)
        print("Read only: nothing written.")
        return OK
    if mode == "read":
        length = args.length or rom.flash_size
        if length > rom.flash_size:
            print(f"Error: --length {length} is beyond the flash "
                  f"({rom.flash_size}).", file=sys.stderr)
            return USAGE
        print(f"Reading {length} bytes from 0x{FLASH_BASE:08X} into "
              f"{args.read} (read only)...", flush=True)
        try:
            data = read_flash(rom, length)
        except Nack as e:
            print(f"Error: {e} (read protection?). {args.read} not written.",
                  file=sys.stderr)
            return FAILED
        part = args.read + ".part"
        with open(part, "wb") as f:
            f.write(data)
        os.replace(part, args.read)
        print(f"Saved {args.read} ({length} bytes). Nothing written to the "
              "chip.")
        return OK
    if mode == "verify":
        if len(image) > rom.flash_size:
            print(f"Error: {args.verify} is larger than the flash.",
                  file=sys.stderr)
            return USAGE
        print(f"Comparing {len(image)} bytes with the flash (read only)...",
              flush=True)
        diff = compare(image, read_flash(rom, len(image)))
        if diff:
            print(f"MISMATCH: {diff[1]} bytes differ, the first at "
                  f"0x{diff[0]:08X}.")
            return FAILED
        print(f"Verified: the flash holds {args.verify}.")
        return OK

    # write
    problems = check_image(image, rom.flash_size)
    if problems:
        print(f"Error: {args.write} is not an image for 0x{FLASH_BASE:08X}: "
              + "; ".join(problems) + ". Nothing written.", file=sys.stderr)
        return REFUSED
    if refuse:
        print("Error: writing refused: " + "; ".join(refuse) + ". Nothing "
              "written; option bytes are never written by this tool.",
              file=sys.stderr)
        return REFUSED
    missing = [CMD_NAMES[c] for c in (CMD_READ, CMD_WRITE) if c not in cmds]
    if CMD_EXT_ERASE not in cmds and CMD_ERASE not in cmds:
        missing.append("Erase/Extended Erase")
    elif CMD_EXT_ERASE not in cmds and len(padded(image)) > 256 * SECTOR:
        missing.append("Extended Erase (Erase 0x43 reaches 256 sectors)")
    if missing:
        print("Error: the boot loader doesn't list " + ", ".join(missing)
              + ". Nothing written.", file=sys.stderr)
        return REFUSED
    diff = write_flash(rom, image)
    if diff:
        print(f"Error: read-back MISMATCH: {diff[1]} bytes differ, the first "
              f"at 0x{diff[0]:08X}. Run --write again; the ROM boot loader "
              "stays reachable.", file=sys.stderr)
        return FAILED
    print(f"Written and verified: {len(image)} bytes from {args.write}.")
    return OK


def run(args, mode, image):
    try:
        lock_fd = take_lock(args.lock)
    except BlockingIOError:
        print(f"Busy: the main board's lock {args.lock} is held (a reset or "
              "another flash). Nothing done.")
        return BUSY
    except OSError as e:
        print(f"Error: {args.lock}: {e}", file=sys.stderr)
        return FAILED
    try:
        try:
            ser = SerialPort(args.port, args.baud, even_parity=True,
                             lock=True, strict=True)
        except BlockingIOError:
            print(f"Busy: another program holds {args.port} (Klipper: stop "
                  "it first). Nothing done.")
            return BUSY
        except OSError as e:
            print(f"Error: {args.port}: {e}", file=sys.stderr)
            return FAILED
        if mode in ("identify", "write") and not args.no_app_check:
            # Before BOOT0 is touched: the application's own view of the
            # option bytes, on the same port (ours closed meanwhile)
            ser.close()
            print("Reading the option bytes from the running application "
                  f"(Klipper's debug_read, {APP_BAUD} baud)...", flush=True)
            try:
                args.app_ob = app_option_bytes(args.port)
            except AppError as e:
                args.app_err = str(e)
            if mode == "write":
                why = ([f"option bytes not read from the application "
                        f"({args.app_err}); --no-app-check skips this for a "
                        "board whose application doesn't run"]
                       if args.app_ob is None else
                       describe_option_bytes(args.app_ob)[1])
                if why:
                    print("Error: writing refused: " + "; ".join(why) +
                          ". Nothing done; BOOT0 not touched.",
                          file=sys.stderr)
                    return REFUSED
            try:
                ser = SerialPort(args.port, args.baud, even_parity=True,
                                 lock=True, strict=True)
            except BlockingIOError:
                print(f"Busy: another program took {args.port}. Nothing "
                      "done.")
                return BUSY
        elif args.no_app_check:
            args.app_err = "skipped (--no-app-check)"
            print("Warning: --no-app-check: write protection, a pending "
                  "option byte change and the boot addresses are not "
                  "checked; the boot loader can't show them. The write is "
                  "still read back.", file=sys.stderr)
        rc, ok = FAILED, False
        try:
            # BOOT0 may go high from here: every way out puts it low
            rc = session(args, ser, mode, image)
        except Interrupted as e:
            name = signal.Signals(e.signum).name
            print(f"\nInterrupted ({name}).", file=sys.stderr)
            rc = 128 + e.signum
        except (RomError, OSError) as e:
            print(f"\nError: {e}.", file=sys.stderr)
            rc = FAILED
        finally:
            # No second signal while the pins are put back
            signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
            try:
                ser.close()
                ok = leave_rom()
            finally:
                signal.pthread_sigmask(signal.SIG_UNBLOCK, SIGNALS)
            if ok:
                print("BOOT0 low, NRST pulsed: the main board starts its "
                      "application.")
            elif rc == OK:
                rc = FAILED
        return rc
    finally:
        os.close(lock_fd)


SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def on_signal(signum, _frame):
    raise Interrupted(signum)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="kiln-flash-gd32", allow_abbrev=False,
        description="The Creator 5 main board's GD32H757 through its ROM "
        "boot loader (BOOT0 GPIO 50, NRST GPIO 49, USART0 on the port).")
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument("--identify", action="store_true",
                   help="read only: boot loader, chip ID, option bytes")
    m.add_argument("--read", metavar="FILE",
                   help="read only: the main flash into FILE (new file)")
    m.add_argument("--write", metavar="BIN",
                   help="erase, write BIN at 0x08000000, read back")
    m.add_argument("--verify", metavar="BIN",
                   help="read only: compare the flash with BIN")
    ap.add_argument("--length", type=parse_length, metavar="BYTES",
                    help="--read: this many bytes (default: all the flash)")
    ap.add_argument("--port", default=PORT, help="(default: %(default)s)")
    ap.add_argument("--baud", type=int, default=BAUD, choices=BAUDS,
                    help="(default: %(default)s, 8E1)")
    ap.add_argument("--lock", default=MAINBOARD_LOCK, metavar="PATH",
                    help="the main board's lock (%(default)s)")
    ap.add_argument("--no-app-check", action="store_true",
                    help="--write: don't read the option bytes from the "
                    "running application first (for a board whose "
                    "application doesn't run); only OBSTAT0_EFT is checked")
    args = ap.parse_args(argv)
    args.app_ob, args.app_err = None, None
    if args.length and not args.read:
        ap.error("--length goes with --read")
    if args.no_app_check and not args.write:
        ap.error("--no-app-check goes with --write")

    codename = os_release_codename()
    if codename not in ("Creator5", "Creator5Pro"):
        print("kiln-flash-gd32: the Creator 5's main board only, not this "
              f"printer ({codename or 'no codename'}). Nothing done.",
              file=sys.stderr)
        return USAGE

    mode = next(k for k in ("identify", "read", "write", "verify")
                if getattr(args, k))
    image = None
    if mode in ("write", "verify"):
        path = getattr(args, mode)
        try:
            with open(path, "rb") as f:
                image = f.read()
        except OSError as e:
            print(f"Error: {e}", file=sys.stderr)
            return USAGE
        if not image:
            print(f"Error: {path} is empty.", file=sys.stderr)
            return USAGE
        problems = check_image(image, FLASH_SECTORS * SECTOR)
        if mode == "write" and problems:
            print(f"Error: {path} is not an image for 0x{FLASH_BASE:08X}: "
                  + "; ".join(problems) + ". Nothing done.", file=sys.stderr)
            return REFUSED
    if mode == "read" and os.path.lexists(args.read):
        print(f"Error: {args.read} exists; a backup never overwrites a "
              "file. Nothing done.", file=sys.stderr)
        return REFUSED

    for s in SIGNALS:
        signal.signal(s, on_signal)
    try:
        return run(args, mode, image)
    except Interrupted as e:
        # Before BOOT0 was touched, or after it was put back
        print(f"\nInterrupted ({signal.Signals(e.signum).name}).",
              file=sys.stderr)
        return 128 + e.signum


if __name__ == "__main__":
    sys.exit(main())
