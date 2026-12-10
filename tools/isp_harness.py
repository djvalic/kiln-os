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
"""Test helpers for the main boards' ROM boot loader flashers
(tools/test_flash_n32.py, tools/test_flash_gd32.py); not a test itself.

  - run_tool(): runs a flasher in its own process with its serial port
    mapped to a pty, /sys/class/gpio mapped to a fake tree, every pin
    write, export and sleep traced (in order, in one file), every termios
    setting traced, and sleeps shortened. Nothing touches a serial port,
    a GPIO or /run of this computer.
  - FakeGpio: the fake tree (pins exported or not, their levels).
  - chip_state(): what the traced pin writes did to the chip: in reset,
    running its application, or in the ROM boot loader.
  - PtyFake: a board on a pty master, for the fakes to subclass.
"""
import json
import os
import select
import subprocess
import sys
import tempfile
import threading
import time
import tty

BOOT0, NRST = 50, 49

RUNNER = r"""
import builtins, errno, json, os, re, sys, termios, time
tool, argv0, mapping = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
GPIO = "/sys/class/gpio"
FAKE = os.environ["FAKE_GPIO"]
TRACE = os.environ["PIN_TRACE"]
real_open = builtins.open


def note(line):
    with real_open(TRACE, "a") as f:
        f.write(line + "\n")


def fake_path(p):
    if isinstance(p, str) and (p == GPIO or p.startswith(GPIO + "/")):
        return FAKE + p[len(GPIO):]
    if isinstance(p, str) and p.startswith("/sys/"):
        raise PermissionError(errno.EACCES, "not faked", p)
    return p


class Traced:
    def __init__(self, f, pin, name):
        self.f, self.pin, self.name = f, pin, name

    def write(self, s):
        n = self.f.write(s)
        self.f.flush()
        v = s.strip()
        # sysfs: "out" and "low" drive the pin low, "high" high
        level = {"out": "0", "low": "0", "high": "1"}.get(v)
        if self.name == "direction" and level is not None:
            with real_open("%s/gpio%s/value" % (FAKE, self.pin), "w") as g:
                g.write(level)
        note("%s %s %s" % (self.pin, self.name, v))
        return n

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.f.close()

    def close(self):
        self.f.close()


class Export:
    def write(self, s):
        n = s.strip()
        d = "%s/gpio%s" % (FAKE, n)
        if not os.path.isdir(d):
            os.mkdir(d)
            with real_open(d + "/direction", "w") as f:
                f.write("in\n")
            level = "1" if n == "49" else "0"   # NRST's pull-up
            with real_open(d + "/value", "w") as f:
                f.write(level + "\n")
        note("export %s" % n)
        return len(s)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def close(self):
        pass


def fake_open(p, mode="r", *a, **k):
    q = fake_path(p)
    if q is not p and ("w" in mode or "a" in mode):
        rel = p[len(GPIO) + 1:]
        if rel == "export":
            return Export()
        m = re.match(r"gpio(\d+)/(value|direction)$", rel)
        if m:
            return Traced(real_open(q, mode, *a, **k), m.group(1),
                          m.group(2))
    return real_open(q, mode, *a, **k)


builtins.open = fake_open
for name in ("exists", "isdir", "isfile", "lexists"):
    real = getattr(os.path, name)
    setattr(os.path, name,
            (lambda real: lambda p: real(fake_path(p)))(real))
real_sleep = time.sleep


def short_sleep(x):
    note("sleep %g" % x)
    real_sleep(min(x, float(os.environ.get("SLEEP_CAP", "0.005"))))


time.sleep = short_sleep
real_os_open = os.open


def mapped_open(path, *a, **k):
    if path in mapping:
        path = mapping[path]
    elif str(path).startswith(("/dev/tty", "/sys/", "/run/")):
        # never a serial port, a pin or /run of this computer
        raise FileNotFoundError(errno.ENOENT, "not mapped", path)
    return real_os_open(path, *a, **k)


os.open = mapped_open
# Each termios setting, 8N1 or 8E1, to the trace. A pty refuses PARENB
# once it has been set up (EINVAL): it carries no parity anyway, so the
# setting is retried without it, for every tool alike.
real_set = termios.tcsetattr


def traced_set(fd, when, attr):
    note("termios " + ("8E1" if attr[2] & termios.PARENB else "8N1"))
    try:
        real_set(fd, when, attr)
    except termios.error as e:
        if e.args[0] != errno.EINVAL or not attr[2] & termios.PARENB:
            raise
        attr = list(attr)
        attr[2] &= ~termios.PARENB
        real_set(fd, when, attr)


termios.tcsetattr = traced_set
sys.argv = [argv0] + sys.argv[4:]
with real_open(tool) as f:
    code = compile(f.read(), tool, "exec")
exec(code, {"__name__": "__main__", "__file__": tool})
"""


class FakeGpio:
    """A fake /sys/class/gpio: an export file and, unless exported=False,
    gpio49 (NRST) and gpio50 (BOOT0) as outputs at nrst/boot0"""

    def __init__(self, root, exported=True, nrst=1, boot0=0,
                 direction="out"):
        self.dir = os.path.join(root, "gpio")
        os.makedirs(self.dir)
        with open(os.path.join(self.dir, "export"), "w"):
            pass
        self.initial = {NRST: nrst, BOOT0: boot0}
        if exported:
            for pin, level in ((NRST, nrst), (BOOT0, boot0)):
                d = os.path.join(self.dir, "gpio%d" % pin)
                os.mkdir(d)
                with open(os.path.join(d, "direction"), "w") as f:
                    f.write(direction + "\n")
                with open(os.path.join(d, "value"), "w") as f:
                    f.write("%d\n" % level)

    def value(self, pin):
        try:
            with open(os.path.join(self.dir, "gpio%d" % pin, "value")) as f:
                return f.read().strip()
        except OSError:
            return None


def read_trace(path):
    try:
        with open(path) as f:
            return f.read().splitlines()
    except OSError:
        return []


def chip_state(lines, initial=None):
    """(mode, resets, levels) after the traced pin writes: mode "reset"
    (NRST low), "rom" (NRST released while BOOT0 was high) or "app" """
    levels = dict(initial or {NRST: 1, BOOT0: 0})
    mode, resets = "app", 0
    for line in lines:
        parts = line.split()
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        pin, name, v = int(parts[0]), parts[1], parts[2]
        if pin not in levels:
            continue
        if name == "value":
            new = 1 if v == "1" else 0
        elif v in ("out", "low"):
            new = 0
        elif v == "high":
            new = 1
        else:
            new = levels[pin]
        if pin == NRST and levels[NRST] == 0 and new == 1:
            resets += 1
            mode = "rom" if levels[BOOT0] == 1 else "app"
        levels[pin] = new
    if levels[NRST] == 0:
        mode = "reset"
    return mode, resets, levels


class PtyFake(threading.Thread):
    """A board on a pty master; subclasses implement process(buf), which
    takes what it understands from buf. proc: the tool's process."""

    def __init__(self):
        super().__init__(daemon=True)
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        self.path = os.ttyname(self.slave)
        self.rx = bytearray()
        self.buf = bytearray()
        self.proc = None
        self.stop = threading.Event()

    def send(self, data):
        if data:
            os.write(self.master, bytes(data))

    def run(self):
        while not self.stop.is_set():
            r, _, _ = select.select([self.master], [], [], 0.005)
            if not r:
                self.idle()
                continue
            try:
                data = os.read(self.master, 4096)
            except OSError:
                continue
            self.rx += data
            self.buf += data
            self.process(self.buf)

    def idle(self):
        pass

    def process(self, buf):
        raise NotImplementedError

    def close(self):
        self.stop.set()
        self.join(2)
        os.close(self.master)
        os.close(self.slave)


def run_tool(tool, argv, fake, gpio, tmp, port="/dev/ttyS2",
             argv0="tool", env=None, timeout=300):
    """Runs tool with argv against fake (a PtyFake, started here) and gpio
    (a FakeGpio). Returns dict(rc, out, err, trace, termios, took)."""
    trace = tempfile.mktemp(dir=tmp, prefix="trace.")
    open(trace, "w").close()
    fake.trace_path = trace
    fake.gpio = gpio
    e = dict(os.environ)
    e.update(FAKE_GPIO=gpio.dir, PIN_TRACE=trace)
    e.update(env or {})
    t0 = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, "-c", RUNNER, tool, argv0,
         json.dumps({port: fake.path})] + list(argv),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e)
    fake.proc = proc
    if not fake.is_alive():
        fake.start()
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        err += "\n(killed: timeout)"
    took = time.monotonic() - t0
    lines = read_trace(trace)
    return dict(rc=proc.returncode, out=out, err=err, took=took,
                trace=[x for x in lines if not x.startswith("termios ")],
                termios=[x for x in lines if x.startswith("termios ")])
