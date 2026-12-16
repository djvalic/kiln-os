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
tools/mainboard_isp.py - what the main boards' ROM boot loader flashers share.

Both printers wire the main board MCU's BOOT0 and NRST to the X2600's GPIO
50 and 49 and its USART to a ttyS port. Two flashers drive them:

  - tools/flash_n32.py (ad5x-flash-n32): the AD5X's N32G455, Nations ISP.
  - tools/flash_gd32.py (kiln-flash-gd32): the Creator 5's GD32H757, the
    GigaDevice USART boot loader protocol.

What they share is here: the sysfs GPIO writes, the ROM boot loader entry
(BOOT0 high, NRST pulse), the exit (BOOT0 low; NRST pulse), the raw serial
port, and the main board's lock. The functions behave exactly as they did
inside flash_n32.py before they moved (tools/test_flash_n32.py runs the
AD5X's tool side by side with its copy from before: the same pin writes,
sleeps, serial bytes, output and exit status).

Installed on both images as /usr/lib/ad5x/mainboard_isp.py (flashforge-x2600);
the tools find it next to themselves first (a checkout's tools/).
"""

import fcntl
import os
import select
import termios
import time

GPIO_ROOT = "/sys/class/gpio"
BOOT0_GPIO = 50
NRST_GPIO = 49


def gpio_export(gpio: int):
    """Exports a sysfs GPIO pin if not already exported."""
    gpio_dir = f"{GPIO_ROOT}/gpio{gpio}"
    if not os.path.exists(gpio_dir):
        try:
            with open(f"{GPIO_ROOT}/export", "w") as f:
                f.write(str(gpio))
        except OSError:
            pass


def gpio_set_direction(gpio: int, direction: str):
    """Sets direction for a sysfs GPIO pin."""
    gpio_dir = f"{GPIO_ROOT}/gpio{gpio}"
    gpio_export(gpio)
    time.sleep(0.01)
    with open(f"{gpio_dir}/direction", "w") as f:
        f.write(direction)


def gpio_set_value(gpio: int, value: int):
    """Sets value (0 or 1) for a sysfs GPIO pin."""
    gpio_dir = f"{GPIO_ROOT}/gpio{gpio}"
    gpio_export(gpio)
    with open(f"{gpio_dir}/value", "w") as f:
        f.write("1" if value else "0")


def gpio_get_value(gpio: int):
    """The pin's level as sysfs reads it (0 or 1), or None"""
    try:
        with open(f"{GPIO_ROOT}/gpio{gpio}/value") as f:
            v = f.read().strip()
    except OSError:
        return None
    return {"0": 0, "1": 1}.get(v)


def enter_isp_mode(boot0_pin: int = BOOT0_GPIO, nrst_pin: int = NRST_GPIO):
    """Configures GPIOs and resets MCU into ROM ISP bootloader."""
    gpio_set_direction(boot0_pin, "out")
    gpio_set_direction(nrst_pin, "out")

    # BOOT0 HIGH
    gpio_set_value(boot0_pin, 1)
    time.sleep(0.01)

    # Pulse NRST LOW then HIGH
    gpio_set_value(nrst_pin, 0)
    time.sleep(0.2)
    gpio_set_value(nrst_pin, 1)
    time.sleep(0.2)


def exit_isp_mode(boot0_pin: int = BOOT0_GPIO, nrst_pin: int = NRST_GPIO):
    """Drives BOOT0 LOW so subsequent reset runs application."""
    gpio_set_value(boot0_pin, 0)
    time.sleep(0.05)


def reset_mcu(nrst_pin: int = NRST_GPIO):
    """Pulses NRST so the chip restarts (after a failed attempt, BOOT0 low)."""
    gpio_set_value(nrst_pin, 0)
    time.sleep(0.2)
    gpio_set_value(nrst_pin, 1)
    time.sleep(0.2)


class SerialPort:
    """Raw POSIX serial port wrapper using standard termios.

    even_parity: 8E1 instead of 8N1. lock: flock the port, as pyserial's
    exclusive open (Klipper's) does; BlockingIOError when another holds it.
    strict: also allow 460800 baud, and refuse a rate not in the table
    (ValueError) instead of falling back to 9600. Off by default, so the
    AD5X's ad5x-flash-n32 behaves as before; the Creator 5's flasher sets it.
    """

    def __init__(self, port: str, baudrate: int = 9600,
                 even_parity: bool = False, lock: bool = False,
                 strict: bool = False):
        self.strict = strict
        self.port = port
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        if lock:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(self.fd)
                self.fd = -1
                raise
        self.configure(baudrate, even_parity)

    def configure(self, baudrate: int, even_parity: bool = False):
        baud_map = {
            9600: termios.B9600,
            19200: termios.B19200,
            38400: termios.B38400,
            57600: termios.B57600,
            115200: termios.B115200,
            230400: termios.B230400,
        }
        if self.strict:
            baud_map[460800] = termios.B460800
            if baudrate not in baud_map:
                raise ValueError(f"unsupported baud rate {baudrate}")
        b = baud_map.get(baudrate, termios.B9600)
        attr = termios.tcgetattr(self.fd)
        attr[0] = 0                      # iflag: raw
        attr[1] = 0                      # oflag: raw
        # cflag: 8N1, or 8E1 (PARENB without PARODD)
        attr[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        if even_parity:
            attr[2] |= termios.PARENB
        attr[3] = 0                      # lflag: raw, no echo
        attr[4] = b                      # ispeed
        attr[5] = b                      # ospeed
        attr[6][termios.VMIN] = 0        # non-blocking
        attr[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attr)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def write(self, data: bytes):
        os.write(self.fd, data)

    def write_all(self, data: bytes, timeout_s: float = 2.0):
        """Every byte, or OSError: the port is non-blocking, so one write
        may take only part of a frame."""
        deadline = time.monotonic() + timeout_s
        view = memoryview(data)
        while view:
            try:
                n = os.write(self.fd, view)
                view = view[n:]
                continue
            except BlockingIOError:
                pass
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OSError("serial write timed out")
            select.select([], [self.fd], [], remaining)

    def read_exact(self, count: int, timeout_s: float = 2.0) -> bytes:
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

    def flush(self):
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


MAINBOARD_LOCK = "/run/kiln/mainboard/lock"


def take_lock(path: str = MAINBOARD_LOCK):
    """The main board's flock (the Creator 5's kiln-mainboard-reset takes
    it for every NRST pulse). Returns the fd; BlockingIOError when another
    holds it."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o660)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise
    return fd
