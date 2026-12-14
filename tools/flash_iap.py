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
tools/flash_iap.py - Open-source firmware flasher for Flashforge IAP MCUs.

Flashes microcontroller firmware using the Flashforge In-Application Programming
(IAP) serial bootloader protocol. Used for both the toolhead board (eboard on
/dev/ttyS5) and the Intelligent Filament System (IFS MCU on /dev/ttyS4) on the
Flashforge Adventurer 5X. Replaces the closed-source vendor binaries
(IAPCommand, IFSCommand, ifsF37).

Protocol:
  - Bootloader Entry:
    - eboard: bootloader runs automatically at power-on; prints "Ready" and waits.
    - IFS: bootloader is entered either by power-cycling or sending "F37\\r\\n"
      at 115200 8N1 (which erases the bootloader's valid-app flag page at
      0x0800D000 and resets into the bootloader).
  - Synchronization (115200 8E1):
    - Host sends 'C' (0x43) once per second.
    - Bootloader replies with ACK (0x06) when ready to receive frames, or 0x07
      ("Update :HD", meaning no update written).
  - Frame Transmission (1030 bytes per frame):
    - Byte 0: 0x01 (SOH)
    - Byte 1: Sequence number (0-indexed uint8)
    - Byte 2..3: Unpadded byte count in this 1 KB block (uint16 little-endian;
      0x0400 = 1024 for full blocks, or remaining byte count on the final block)
    - Byte 4..1027: 1024 bytes firmware data (padded with 0xFF)
    - Byte 1028..1029: CRC-16-CCITT (poly 0x1021, init 0x0000, uint16 little-endian)
      computed over all 1024 data bytes (including 0xFF padding)
    - Bootloader returns ACK (0x06) on success, or NAK (0x15) on CRC error.
      Only a NAK'd frame is sent again. With no answer the write stops
      before EOT: the bootloader stays (on the IFS the flag page stays
      erased) but waits for the next frame and ignores 'C' until it is
      powered off; after a power-cycle it takes a new write
      (docs/ad5x/mcu-flashing.md, "Interrupted eboard flash").
  - End of Transmission:
    - Host sends EOT (0x04); bootloader acknowledges with ACK (0x06).
    - eboard: host sends 'A' (0x41) to start the application; bootloader
      acknowledges with ACK (0x06).
    - IFS: host sends nothing after EOT; the bootloader starts the application
      itself. Stock IFSCommand sends no 'A' (recorded under qemu 2026-11-04),
      and an 'A' after EOT left the IFS with an erased application.

Creator 5 (--printer creator5, or by default on a Creator 5 image: os-release
VERSION_CODENAME Creator5 or Creator5Pro; docs/creator5/board-firmware.md
section 5). The heater board (/dev/ttyS4), the toolhead board (eboard,
/dev/ttyS5) and the level board (/dev/ttyS7) carry the same boot stage and
the same IAP protocol, so the frame, CRC, 'C', frame and EOT code above is
shared. What is the Creator 5's own:
  - One board per run (--board), and one of --detect (or --dry-run),
    --sync-test or --write HEX: nothing is written without one of the last
    two. The AD5X's arguments and defaults don't apply; F37 is never sent
    (--f37 is refused), whatever the port or the program's name.
  - Every mode first listens at 115200 8N1 (HUPCL cleared, as kiln-boards-
    wake) for the boot stage's banner "Ready", up to --listen seconds (24:
    the banner repeats at intervals over 5 s). No banner, nothing written.
    --detect stops there: it only reads.
  - --sync-test then polls 'C' until 0x06 and stops (power-cycle before a
    write, as after an interrupted one); --write sends the image, EOT, and
    'A'. The ack to 'A' is the board's own: 0x06 on the heater and toolhead
    boards, 0x01 on the level board; the started application's first bytes
    may come in the same read.
  - --write takes a .hex only, and refuses one that doesn't start at the
    board's application address with stock's stack pointer.
  - The port is taken with flock (as kiln-boards-wake and pyserial's
    exclusive open: Klipper's), and --sync-test and --write hold the main
    board's lock (/run/kiln/mainboard/lock, kiln-mainboard-reset's) too:
    one board flash at a time, no main board reset during it.
  Exit status: 0 done (--detect: the boot stage waits), 1 failed, 2 no
  banner (nothing written), 3 written but the start not confirmed (check
  with kiln-boards-wake), 4 the port or the lock is held, 8 usage or a
  refused request.
"""

import argparse
import fcntl
import os
import select
import struct
import sys
import termios
import time

CMD_SOH = b"\x01"
CMD_EOT = b"\x04"
CMD_ACK = b"\x06"
CMD_START = b"A"
CMD_HD = b"\x07"
CMD_NAK = b"\x15"
CMD_POLL_CRC = b"\x43"  # 'C'

FRAME_DATA_SIZE = 1024
FRAME_TOTAL_SIZE = 1030  # SOH(1) + seq(1) + len(2) + data(1024) + crc(2)
# How long a frame's ACK or NAK may take. A frame is sent again only after a
# NAK: the bootloader writes every frame it accepts, so a frame resent after
# a late or lost ACK is written twice. That left the IFS with a broken
# application that still passes the bootloader's checks (2026-10-29, SWD
# only). Without an answer the write stops before EOT instead: power-cycle,
# then flash again.
FRAME_REPLY_S = 5.0
FRAME_NAK_RETRIES = 10


def crc16_ccitt(data: bytes, crc: int = 0) -> int:
    """Calculates CRC-16-CCITT / XMODEM (poly 0x1021, init 0x0000)."""
    for byte in data:
        crc ^= (byte << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def hex_image(hex_path: str):
    """(first address, image) of an Intel HEX file, as parse_intel_hex."""
    ext_addr = 0
    data_dict = {}

    with open(hex_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line.startswith(":"):
                continue
            byte_count = int(line[1:3], 16)
            addr = int(line[3:7], 16)
            record_type = int(line[7:9], 16)
            data_bytes = bytes.fromhex(line[9:9 + byte_count * 2])

            if record_type == 0x00:  # Data record
                full_addr = ext_addr + addr
                for offset, b in enumerate(data_bytes):
                    data_dict[full_addr + offset] = b
            elif record_type == 0x01:  # EOF
                break
            elif record_type == 0x02:  # Extended Segment Address
                ext_addr = int(line[9:13], 16) << 4
            elif record_type == 0x04:  # Extended Linear Address
                ext_addr = int(line[9:13], 16) << 16

    if not data_dict:
        raise ValueError(f"No valid data records found in {hex_path}")

    min_addr = min(data_dict.keys())
    max_addr = max(data_dict.keys())
    total_size = (max_addr - min_addr) + 1

    buf = bytearray(b"\xFF" * total_size)
    for addr, byte_val in data_dict.items():
        buf[addr - min_addr] = byte_val

    return min_addr, bytes(buf)


def parse_intel_hex(hex_path: str) -> bytes:
    """Parses an Intel HEX file into a contiguous byte image from min_addr to max_addr.

    Any gaps between records within [min_addr, max_addr] are filled with 0xFF.
    """
    return hex_image(hex_path)[1]


def load_firmware(path: str) -> bytes:
    """Loads unpadded firmware image from .hex or .bin."""
    if path.lower().endswith(".hex"):
        return parse_intel_hex(path)

    with open(path, "rb") as f:
        raw = f.read()
    if not raw:
        raise ValueError(f"Firmware file {path} is empty")
    return raw


def build_iap_frame(seq: int, chunk: bytes) -> bytes:
    """Builds a 1030-byte Flashforge IAP frame from a <= 1024-byte chunk.

    Header bytes [2..3] hold the unpadded chunk length (matching IAPCommand's
    end_addr - start_addr), while the 1024-byte payload is padded with 0xFF and
    CRC-16 is computed over all 1024 bytes.
    """
    if not (0 < len(chunk) <= FRAME_DATA_SIZE):
        raise ValueError(f"Invalid chunk length {len(chunk)}")
    valid_len = len(chunk)
    padded = chunk.ljust(FRAME_DATA_SIZE, b"\xFF")
    crc = crc16_ccitt(padded)
    frame = (
        CMD_SOH +
        bytes([seq & 0xFF]) +
        struct.pack("<H", valid_len) +
        padded +
        struct.pack("<H", crc)
    )
    assert len(frame) == FRAME_TOTAL_SIZE
    return frame


class SerialPort:
    """Raw POSIX serial port wrapper using standard termios."""

    def __init__(self, port: str, baudrate: int = 115200, even_parity: bool = True,
                 lock: bool = False):
        self.port = port
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        if lock:
            # The Creator 5's: as kiln-boards-wake and pyserial's exclusive
            # open (Klipper's). BlockingIOError when another holds the port.
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                self.close()
                raise
        self.configure(baudrate, even_parity=even_parity)

    def configure(self, baudrate: int, even_parity: bool = True):
        baud_map = {
            9600: termios.B9600,
            19200: termios.B19200,
            38400: termios.B38400,
            57600: termios.B57600,
            115200: termios.B115200,
            230400: termios.B230400,
        }
        b = baud_map.get(baudrate, termios.B115200)
        attr = termios.tcgetattr(self.fd)
        attr[0] = 0  # iflag: raw (INPCK clear, matching IAPCommand)
        attr[1] = 0  # oflag: raw
        cflag = termios.CS8 | termios.CREAD | termios.CLOCAL
        if even_parity:
            cflag |= termios.PARENB
        attr[2] = cflag
        attr[3] = 0  # lflag: raw, no echo
        attr[4] = b  # ispeed
        attr[5] = b  # ospeed
        attr[6][termios.VMIN] = 0
        attr[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attr)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def write(self, data: bytes):
        # The port is non-blocking: a short write would send half a frame
        # and desync the bootloader, so wait for room and send the rest.
        view = memoryview(data)
        while view:
            try:
                n = os.write(self.fd, view)
            except BlockingIOError:
                select.select([], [self.fd], [], 1.0)
                continue
            view = view[n:]

    def read_exact(self, count: int, timeout_s: float = 1.0) -> bytes:
        deadline = time.monotonic() + timeout_s
        buf = bytearray()
        while len(buf) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            r, _, _ = select.select([self.fd], [], [], max(0.01, remaining))
            if r:
                try:
                    chunk = os.read(self.fd, count - len(buf))
                except BlockingIOError:
                    continue
                if chunk:
                    buf.extend(chunk)
        return bytes(buf)

    def read_some(self, timeout_s: float) -> bytes:
        """What has come within timeout_s (up to 256 bytes), or b"" """
        r, _, _ = select.select([self.fd], [], [], max(0.0, timeout_s))
        if not r:
            return b""
        try:
            return os.read(self.fd, 256)
        except BlockingIOError:
            return b""

    def flush(self):
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def wait_frame_reply(ser, timeout_s: float) -> bytes:
    """The first ACK or NAK within timeout_s; other bytes are skipped.

    Returns the last other byte seen (or b"") when neither came."""
    deadline = time.monotonic() + timeout_s
    other = b""
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return other
        b = ser.read_exact(1, timeout_s=left)
        if b in (CMD_ACK, CMD_NAK):
            return b
        if b:
            other = b


def iap_connect(ser, port_name: str, wait_seconds) -> bytes:
    """Polls 'C' once per second until the bootloader answers.

    Returns CMD_ACK (ready for frames), CMD_HD ("Update :HD": nothing will be
    written) or b"" (no answer within wait_seconds). Shared by the AD5X and
    the Creator 5."""
    print(f"Connecting to bootloader on {port_name} (polling 'C')...", end="", flush=True)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        ser.flush()
        ser.write(CMD_POLL_CRC)
        print(".", end="", flush=True)
        resp = ser.read_exact(1, timeout_s=1.0)
        if resp == CMD_ACK:
            print(" Connected!")
            return CMD_ACK
        elif resp == CMD_HD:
            print("\nUpdate :HD ")
            return CMD_HD

    print(f"\nCan not connect to board within {wait_seconds}s.")
    return b""


def iap_write(ser, image: bytes) -> bool:
    """Sends the image in frames, then EOT; True when the bootloader acked
    every frame and the EOT. Shared by the AD5X and the Creator 5."""
    total_frames = (len(image) + FRAME_DATA_SIZE - 1) // FRAME_DATA_SIZE
    print(f"Writing {len(image)} bytes ({total_frames} frames)...")

    for frame_idx in range(total_frames):
        chunk = image[frame_idx * FRAME_DATA_SIZE : (frame_idx + 1) * FRAME_DATA_SIZE]
        frame = build_iap_frame(frame_idx, chunk)

        success = False
        for attempt in range(FRAME_NAK_RETRIES):
            ser.flush()
            ser.write(frame)
            resp = wait_frame_reply(ser, FRAME_REPLY_S)
            if resp == CMD_ACK:
                success = True
                break
            if resp != CMD_NAK:
                # The frame may have been written: sending it again would
                # write it twice. Stop before EOT, so the bootloader keeps
                # waiting for a new write.
                print(f"\n[Frame {frame_idx}] no ACK or NAK within {FRAME_REPLY_S:g} s "
                      f"(got {resp!r}); stopping without EOT. The bootloader is still "
                      "there but ignores 'C' until it is powered off: switch the "
                      "printer off and on (the IFS: or unplug and replug its cable), "
                      "then flash again.")
                return False
            print(f"\n[Frame {frame_idx}] NAK received, sending it again...")
            time.sleep(0.05)

        if not success:
            print(f"\nFailed to transmit frame {frame_idx}: {FRAME_NAK_RETRIES} NAKs.")
            return False

        pct = (frame_idx + 1) * 100 // total_frames
        print(f"\rTransmitted frame {frame_idx + 1}/{total_frames} ({pct}%)", end="", flush=True)

    print("\nAll frames transmitted. Sending EOT...")
    for _ in range(3):
        ser.flush()
        ser.write(CMD_EOT)
        resp = ser.read_exact(1, timeout_s=3.0)
        if resp == CMD_ACK:
            break
    else:
        print(f"Warning: EOT response was {resp!r} (expected ACK).")
        return False
    print("STM32Write: success.")
    return True


def flash_iap(port_name: str, firmware_path: str, baudrate: int = 115200,
              trigger_f37: bool = False, wait_seconds: int = 20,
              dry_run: bool = False, start_app: bool = True) -> bool:
    """Flashes firmware into MCU via Flashforge IAP protocol."""
    if trigger_f37 and port_name != "/dev/ttyS4":
        print("Error: F37 is only for the IFS on /dev/ttyS4; the eboard has no F37 entry.",
              file=sys.stderr)
        return False
    if dry_run and trigger_f37:
        print("Error: --dry-run on the IFS needs --no-f37: F37 erases the IFS "
              "bootloader flag page (0x0800D000) and requires a full flash write "
              "to boot the application again.", file=sys.stderr)
        return False

    print(f"Loading firmware: {firmware_path}...")
    image = load_firmware(firmware_path)

    print(f"Opening serial port {port_name} at {baudrate} baud...")
    ser = SerialPort(port_name, baudrate, even_parity=not trigger_f37)

    try:
        if trigger_f37:
            print("Sending 'F37' bootloader entry command (8N1)...")
            ser.flush()
            ser.write(b"F37\r\n")
            time.sleep(1.0)
            ser.configure(baudrate, even_parity=True)

        if iap_connect(ser, port_name, wait_seconds) != CMD_ACK:
            return False

        if dry_run:
            print("Dry-run: bootloader handshake verified. Exiting without writing.")
            return True

        if not iap_write(ser, image):
            return False

        if not start_app:
            # IFS: the bootloader starts the application itself (as with stock
            # IFSCommand); the caller checks that it then answers.
            print("No start command sent (the board starts its application itself).")
            return True

        # After EOT the bootloader waits for 'A' to start the application
        # (on hardware, without it the eboard stays in the bootloader until a
        # power cycle). Verified on the printer 2026-11-02.
        ser.flush()
        ser.write(CMD_START)
        resp = ser.read_exact(1, timeout_s=3.0)
        if resp == CMD_ACK:
            print("Application started.")
            return True

        print(f"Warning: start response was {resp!r} (expected ACK); power-cycle the board.")
        return False

    finally:
        ser.close()


# Creator 5: the heater, toolhead and level boards
# (docs/creator5/board-firmware.md section 5, docs/creator5/klipper.md "The
# small boards' boot stage"). Klipper's MCU name: its port, the boot stage's
# ack to 'A', the application's start address and stack pointer (stock's,
# checked by tools/build_mcu.sh too) and the end of the flash it may use.
C5_BOARDS = {
    "eheaterboard": dict(port="/dev/ttyS4", ack=0x06, app=0x08010000,
                         stack=0x20020000, end=0x08040000,
                         aliases=("heater",)),
    "eboard": dict(port="/dev/ttyS5", ack=0x06, app=0x08010000,
                   stack=0x20020000, end=0x08040000, aliases=("toolhead",)),
    "levelboard": dict(port="/dev/ttyS7", ack=0x01, app=0x08004000,
                       stack=0x20004000, end=0x08010000, aliases=("level",)),
}
C5_BOOT_BAUD = 115200
C5_BANNER = b"Ready"
C5_LISTEN_S = 24.0   # the banner repeats at intervals over 5 s
C5_QUIET_S = 0.05    # a banner or an answer is over when the line is quiet
C5_START_S = 3.0     # for the first byte after 'A'
C5_TALK_S = 2.0      # at most this long for the rest of the answer
C5_LOCK = "/run/kiln/mainboard/lock"
C5_OK, C5_FAILED, C5_NO_BOOT, C5_UNCONFIRMED, C5_BUSY, C5_USAGE = (
    0, 1, 2, 3, 4, 8)


def os_release_printer(path=None) -> str:
    """The printer family as lib/printer.sh's KILN_PRINTER: ad5x (codename
    AD5X or none), creator5 (Creator5, Creator5Pro) or the codename."""
    path = path or os.environ.get("KILN_OS_RELEASE", "/usr/lib/os-release")
    try:
        with open(path, newline="") as f:
            lines = f.read().split("\n")
    except OSError:
        return "ad5x"
    for line in lines:
        if line.startswith("VERSION_CODENAME="):
            name = line[len("VERSION_CODENAME="):]
            if name[:1] in ("\"", "'"):
                name = name[1:]
            if name[-1:] in ("\"", "'"):
                name = name[:-1]
            if name in ("", "AD5X"):
                return "ad5x"
            if name in ("Creator5", "Creator5Pro"):
                return "creator5"
            return name
    return "ad5x"


def c5_board_name(name: str):
    """Klipper's MCU name for NAME or one of its aliases, or None."""
    for board, info in C5_BOARDS.items():
        if name == board or name in info["aliases"]:
            return board
    return None


def c5_check_image(board: str, base: int, image: bytes) -> list:
    """What makes the image unfit for the board's boot stage (empty: fit)."""
    info = C5_BOARDS[board]
    problems = []
    if base != info["app"]:
        problems.append(f"it starts at {base:#x}, not at the board's "
                        f"application address {info['app']:#x}")
    elif base + len(image) > info["end"]:
        problems.append(f"it ends at {base + len(image):#x}, past "
                        f"{info['end']:#x}")
    elif len(image) < 8:
        problems.append("it is too short for a vector table")
    else:
        sp, reset = struct.unpack_from("<II", image, 0)
        if sp != info["stack"]:
            problems.append(f"its stack pointer is {sp:#x}, stock's is "
                            f"{info['stack']:#x}")
        if not (reset & 1 and base < (reset & ~1) < base + len(image)):
            problems.append(f"its reset vector {reset:#x} is outside it")
    return problems


def c5_listen(ser, seconds: float):
    """Reads only, up to `seconds`, for the boot stage's banner. Returns
    ("banner", when) once a banner came and the line is quiet again, or
    ("quiet", n) / ("noise", n) with n the bytes heard."""
    t0 = time.monotonic()
    deadline = t0 + seconds
    buf = b""
    heard = 0
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return ("noise" if heard else "quiet"), heard
        data = ser.read_some(min(left, 0.5))
        heard += len(data)
        buf = (buf + data)[-64:]
        if C5_BANNER in buf:
            when = time.monotonic() - t0
            # The rest of the banner ("\r\n") before anything is sent
            end = time.monotonic() + 1.0
            while ser.read_some(C5_QUIET_S) and time.monotonic() < end:
                pass
            return "banner", when


def c5_start(ser, ack: int) -> int:
    """'A' after EOT; the board's own ack (maybe with the started
    application's first bytes after it) means started."""
    ser.flush()
    ser.write(CMD_START)
    answer = ser.read_some(C5_START_S)
    end = time.monotonic() + C5_TALK_S
    while answer and time.monotonic() < end:
        more = ser.read_some(C5_QUIET_S)
        if not more:
            break
        answer += more
    if answer[:1] == bytes([ack]):
        print(f"Application started (ack 0x{ack:02x}).")
        if answer[1:]:
            print(f"Then the application's first output: {answer[1:]!r}")
        return C5_OK
    what = f"{answer!r}" if answer else "nothing"
    print(f"Start answer: {what}, not the board's ack 0x{ack:02x}. The image "
          "is written; check that the application runs (kiln-boards-wake), "
          "or power-cycle the printer and flash again.")
    return C5_UNCONFIRMED


def c5_take_lock(path: str):
    """The main board's flock (kiln-mainboard-reset's). Returns the fd;
    raises BlockingIOError when another holds it."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o660)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise
    return fd


def c5_load_image(board: str, firmware: str):
    """(image, 0), or (None, exit status) with the reason printed"""
    if not firmware.lower().endswith(".hex"):
        print(f"Error: {firmware}: the Creator 5's boards take a .hex "
              "(its addresses are checked)", file=sys.stderr)
        return None, C5_USAGE
    print(f"Loading firmware: {firmware}...")
    try:
        base, image = hex_image(firmware)
    except (OSError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return None, C5_FAILED
    problems = c5_check_image(board, base, image)
    if problems:
        print(f"Error: {firmware} is not an image for the {board}: "
              + "; ".join(problems) + ". Nothing written.", file=sys.stderr)
        return None, C5_USAGE
    frames = (len(image) + FRAME_DATA_SIZE - 1) // FRAME_DATA_SIZE
    print(f"{board}: image {base:#x}-{base + len(image):#x}, {len(image)} "
          f"bytes, {frames} frames")
    return image, C5_OK


def c5_flash(board: str, port: str, mode: str, firmware=None,
             listen: float = C5_LISTEN_S, wait: float = 20,
             even_parity: bool = True, lock_path: str = C5_LOCK) -> int:
    """One Creator 5 board: mode "detect" (reads only), "sync" ('C' until
    0x06, nothing else) or "write" (firmware, a .hex). Never sends F37."""
    info = C5_BOARDS[board]
    image = None
    if mode == "write":
        image, rc = c5_load_image(board, firmware)
        if image is None:
            return rc

    lock_fd = None
    if mode != "detect":
        try:
            lock_fd = c5_take_lock(lock_path)
        except BlockingIOError:
            print(f"{board} {port} busy (the main board's lock {lock_path} is "
                  "held: another flash or a reset). Nothing written.")
            return C5_BUSY
        except OSError as e:
            print(f"Error: {lock_path}: {e}", file=sys.stderr)
            return C5_FAILED
    try:
        try:
            ser = SerialPort(port, C5_BOOT_BAUD, even_parity=False, lock=True)
        except BlockingIOError:
            print(f"{board} {port} busy (another program holds the port: "
                  "Klipper, kiln-boards-wake). Nothing written.")
            return C5_BUSY
        except OSError as e:
            print(f"{board} {port} error ({e})")
            return C5_FAILED
        try:
            return c5_session(ser, board, port, info, mode, image, listen,
                              wait, even_parity)
        finally:
            ser.close()
    finally:
        if lock_fd is not None:
            os.close(lock_fd)


def c5_session(ser, board, port, info, mode, image, listen, wait,
               even_parity) -> int:
    print(f"{board}: listening on {port} for the boot stage's banner "
          f"(up to {listen:g} s, reading only)...", flush=True)
    state, what = c5_listen(ser, listen)
    if state == "banner":
        print(f"{board} {port} boot-stage (banner after {what:.1f} s)")
        if mode == "detect":
            return C5_OK
    else:
        detail = (f"{what} bytes, no banner" if state == "noise" else
                  "nothing heard")
        print(f"{board} {port} {state} ({detail} in {listen:g} s: the "
              "application runs, or the board has no power). Nothing "
              "written.")
        return C5_NO_BOOT

    ser.configure(C5_BOOT_BAUD, even_parity=even_parity)
    resp = iap_connect(ser, port, wait)
    if resp != CMD_ACK:
        return C5_FAILED
    if mode == "sync":
        print("Sync test: the boot stage answered 'C' with 0x06. Nothing "
              "written. Power-cycle the printer before a write.")
        return C5_OK

    if not iap_write(ser, image):
        return C5_FAILED
    return c5_start(ser, info["ack"])


def c5_main(argv, prog) -> int:
    ap = argparse.ArgumentParser(
        prog=prog, allow_abbrev=False,
        description="Flashforge IAP flasher, Creator 5 small boards "
        "(heater, toolhead, level board). Never sends F37.")
    ap.add_argument("--printer", choices=["creator5"], default="creator5",
                    help=argparse.SUPPRESS)
    ap.add_argument("--board", required=True, metavar="NAME",
                    help="eheaterboard (heater), eboard (toolhead) or "
                    "levelboard (level)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--detect", action="store_true",
                      help="only listen for the boot stage; write nothing")
    mode.add_argument("--dry-run", action="store_true",
                      help="the same as --detect")
    mode.add_argument("--sync-test", action="store_true",
                      help="after the banner, 'C' until 0x06; no image")
    mode.add_argument("--write", metavar="FIRMWARE.hex",
                      help="write this image, then start it with 'A'")
    mode.add_argument("--check-image", metavar="FIRMWARE.hex",
                      help="only check that the image fits the board; no "
                      "port is opened")
    ap.add_argument("-p", "--port", help="the board's port, if not its own")
    ap.add_argument("--listen", type=float, default=C5_LISTEN_S,
                    metavar="SECONDS",
                    help="how long to wait for the banner (%(default)g)")
    ap.add_argument("-w", "--wait", type=float, default=20,
                    metavar="SECONDS",
                    help="how long to poll 'C' (%(default)g)")
    ap.add_argument("--parity", choices=("even", "none"), default="even",
                    help="for 'C', the frames, EOT and 'A' (even, as "
                    "IAPCommand; the banner is always read at 8N1)")
    ap.add_argument("--lock", default=C5_LOCK, metavar="PATH",
                    help="the main board's lock (%(default)s)")
    ap.add_argument("--f37", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-f37", action="store_true", help=argparse.SUPPRESS)

    def usage(message):
        ap.print_usage(sys.stderr)
        print(f"{prog}: {message}", file=sys.stderr)
        sys.exit(C5_USAGE)
    ap.error = usage
    args = ap.parse_args(argv)
    if args.f37:
        usage("F37 is never sent on the Creator 5: its boards have no F37 "
              "entry, and /dev/ttyS4 is the heater board here, not an IFS")
    board = c5_board_name(args.board)
    if board is None:
        usage(f"unknown board {args.board!r}")
    if args.listen <= 0 or args.wait <= 0:
        usage("--listen and --wait must be above 0")
    if os_release_printer() == "ad5x":
        usage("this is an AD5X (os-release): its boards are flashed without "
              "--printer")
    if args.check_image:
        return c5_load_image(board, args.check_image)[1]
    if args.detect or args.dry_run:
        mode_name = "detect"
    elif args.sync_test:
        mode_name = "sync"
    else:
        mode_name = "write"
    return c5_flash(board, args.port or C5_BOARDS[board]["port"], mode_name,
                    firmware=args.write, listen=args.listen, wait=args.wait,
                    even_parity=args.parity == "even", lock_path=args.lock)


def take_printer(argv):
    """(--printer's value or None, argv without it)"""
    rest, printer = [], None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--printer" and i + 1 < len(argv):
            printer = argv[i + 1]
            i += 2
            continue
        if a.startswith("--printer="):
            printer = a[len("--printer="):]
        else:
            rest.append(a)
        i += 1
    return printer, rest


def main():
    prog = os.path.basename(sys.argv[0])
    printer, rest = take_printer(sys.argv[1:])
    if printer is None:
        # By default the image's printer; the AD5X's arguments otherwise
        if os_release_printer() == "creator5":
            sys.exit(c5_main(sys.argv[1:], prog))
        main_ad5x(sys.argv[1:])
        return
    if printer == "creator5":
        sys.exit(c5_main(rest, prog))
    if printer != "ad5x":
        print(f"{prog}: --printer is ad5x or creator5, not {printer!r}",
              file=sys.stderr)
        sys.exit(2)
    main_ad5x(rest)


def main_ad5x(argv):
    """The AD5X's arguments and defaults (eboard, IFS), as before the
    Creator 5."""
    prog = os.path.basename(sys.argv[0])
    default_port = "/dev/ttyS4" if "ifs" in prog else "/dev/ttyS5"
    default_f37 = True if "ifs" in prog else False

    parser = argparse.ArgumentParser(
        description="Flashforge IAP MCU Firmware Flasher (eboard / IFS)"
    )
    parser.add_argument("firmware", help="Path to firmware (.hex or .bin)")
    parser.add_argument("pos_port", nargs="?", default=None,
                        help=f"Serial port (positional, default: {default_port})")
    parser.add_argument("pos_baud", nargs="?", type=int, default=None,
                        help="Baud rate (positional, default: 115200)")
    parser.add_argument("-p", "--port", dest="opt_port", default=None,
                        help=f"Serial port (default: {default_port})")
    parser.add_argument("-b", "--baud", dest="opt_baud", type=int, default=None,
                        help="Baud rate (default: 115200)")
    parser.add_argument("--f37", dest="f37", action="store_true", default=None,
                        help="Send F37 bootloader entry command before sync")
    parser.add_argument("--no-f37", dest="no_f37", action="store_true",
                        help="Do not send F37 bootloader entry command")
    parser.add_argument("-w", "--wait", type=int, default=20,
                        help="Connection timeout in seconds (default: 20)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Handshake with bootloader and exit without flashing")
    parser.add_argument("--start", dest="start", action="store_true", default=None,
                        help="Send 'A' after EOT to start the application (eboard default)")
    parser.add_argument("--no-start", dest="start", action="store_false",
                        help="Send nothing after EOT (IFS default, as stock IFSCommand)")

    args = parser.parse_args(argv)

    port = args.opt_port or args.pos_port or default_port
    baud = args.opt_baud or args.pos_baud or 115200

    if args.no_f37:
        trigger_f37 = False
    elif args.f37 is not None:
        trigger_f37 = args.f37
    else:
        trigger_f37 = default_f37 or ("/dev/ttyS4" in port)

    is_ifs = "ifs" in prog or "/dev/ttyS4" in port
    start_app = (not is_ifs) if args.start is None else args.start

    success = flash_iap(
        port_name=port,
        firmware_path=args.firmware,
        baudrate=baud,
        trigger_f37=trigger_f37,
        wait_seconds=args.wait,
        dry_run=args.dry_run,
        start_app=start_app
    )
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
