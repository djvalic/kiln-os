#!/usr/bin/env python3
"""creator5_tool_align (klipper/creator5/extras/creator5_tool_align.py), the
Creator 5 Pro's tool alignment with the bowl, with a stand-in printer: the
circle fit (exact contacts, noisy ones, an outlier dropped, too few or
collinear contacts refused), the offsets (stock's calibration log on our
unit as the example), a measurement on a simulated bowl that isn't where
the config says (rim and floor touches found by the probing moves), the
probe pin through its offset, every refusal (nothing moves), a rim that is
never reached, and TOOL_ALIGN_SAVE's variables.

usage: python3 tools/test_creator5_tool_align.py
"""
import logging
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_tool_align as ta  # noqa: E402

logging.disable(logging.CRITICAL)
fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def close(a, b, tol):
    return abs(a - b) <= tol


class CommandError(Exception):
    pass


class ConfigError(Exception):
    pass


sentinel = object()


class Section:
    error = ConfigError

    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def get(self, option, default=sentinel):
        if option in self.options:
            return str(self.options[option])
        if default is sentinel:
            raise ConfigError(option)
        return default

    def getboolean(self, option, default=sentinel):
        v = self.get(option, default)
        return v if isinstance(v, bool) else str(v).lower() in ("1", "true")

    def getfloat(self, option, default=sentinel, above=None, minval=None):
        return float(self.get(option, default))

    def getint(self, option, default=sentinel, minval=None):
        return int(self.get(option, default))


class Bowl:
    """A bowl as the toolhead sees it: rim circle (cx, cy, r), floor at z."""

    def __init__(self, cx, cy, r, floor, noise=0.):
        self.cx, self.cy, self.r = cx, cy, r
        self.floor, self.noise = floor, noise

    def first_contact(self, start, end):
        """Where a straight move from start to end first touches the rim or
        the floor, or None."""
        (x0, y0, z0), (x1, y1, z1) = start, end
        if z1 < z0 and x0 == x1 and y0 == y1:
            # straight down: inside the rim the floor, outside the rim top
            inside = math.hypot(x0 - self.cx, y0 - self.cy) < self.r
            if inside and z1 <= self.floor:
                return [x0, y0, self.floor + self.noise * random.gauss(0, 1)]
            return None
        if z0 != z1:
            return None
        # horizontal from inside: leaves the circle at t
        dx, dy = x1 - x0, y1 - y0
        fx, fy = x0 - self.cx, y0 - self.cy
        a = dx * dx + dy * dy
        b = 2 * (fx * dx + fy * dy)
        c = fx * fx + fy * fy - self.r * self.r
        if c >= 0:
            return [x0, y0, z0]  # already at or beyond the rim
        t = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
        if t > 1:
            return None
        n = self.noise * random.gauss(0, 1)
        return [x0 + dx * t + n, y0 + dy * t + n, z0]


class Toolhead:
    def __init__(self, homed="xyz"):
        self.pos = [100., 100., 50., 0.]
        self.homed = homed
        self.moves = []

    def manual_move(self, xyz, speed):
        for i, v in enumerate(xyz):
            if v is not None:
                self.pos[i] = v
        self.moves.append(list(self.pos[:3]))

    def get_status(self, eventtime):
        return {"homed_axes": self.homed}

    def get_last_move_time(self):
        return 0.

    def get_kinematics(self):
        return self

    def get_steppers(self):
        return ["stepper_a", "stepper_b", "stepper_z"]


class Endstop:
    def __init__(self, closed=False):
        self.closed = closed
        self.steppers = []

    def add_stepper(self, s):
        self.steppers.append(s)

    def query_endstop(self, t):
        return self.closed


class Homing:
    def __init__(self, printer):
        self.printer = printer

    def probing_move(self, endstop, target, speed):
        th = self.printer.toolhead
        hit = self.printer.bowl.first_contact(th.pos[:3], target[:3])
        if hit is None:
            raise self.printer.command_error(
                "No trigger on probe after full movement")
        th.pos[:3] = hit
        self.printer.touches += 1
        return hit + [0.]


class GCodeCmd:
    def __init__(self, params):
        self.params = params
        self.out = []
        self.error = CommandError

    def get(self, name, default=sentinel):
        if name in self.params:
            return self.params[name]
        if default is sentinel:
            raise CommandError("missing " + name)
        return default

    def respond_info(self, msg):
        self.out.append(msg)


class GCode:
    error = CommandError

    def __init__(self):
        self.commands = {}
        self.scripts = []

    def register_command(self, name, fn, desc=None):
        self.commands[name] = fn

    def run_script_from_command(self, s):
        self.scripts.append(s)


class Pins:
    def __init__(self, printer):
        self.printer = printer

    def setup_pin(self, kind, pin):
        self.printer.pin = pin
        return self.printer.endstop


class Reactor:
    def monotonic(self):
        return 0.


class Probe:
    def get_offsets(self):
        return (-13., -4., 0.)


class Printer:
    command_error = CommandError

    def __init__(self, bowl, homed="xyz", closed=False, probe=True,
                 save_vars=True):
        self.bowl = bowl
        self.toolhead = Toolhead(homed)
        self.endstop = Endstop(closed)
        self.gcode = GCode()
        self.touches = 0
        self.handlers = {}
        self.objects = {"gcode": self.gcode, "toolhead": self.toolhead,
                        "homing": Homing(self), "pins": Pins(self)}
        if probe:
            self.objects["probe"] = Probe()
        if save_vars:
            self.objects["save_variables"] = object()

    def lookup_object(self, name, default=sentinel):
        if name in self.objects:
            return self.objects[name]
        if default is sentinel:
            raise ConfigError(name)
        return default

    def register_event_handler(self, ev, fn):
        self.handlers[ev] = fn

    def get_reactor(self):
        return Reactor()


def make(bowl, options=None, **kw):
    p = Printer(bowl, **kw)
    opts = {"enable": True}
    opts.update(options or {})
    m = ta.Creator5ToolAlign(Section(p, opts))
    if "klippy:mcu_identify" in p.handlers:
        p.handlers["klippy:mcu_identify"]()
    return p, m


def run(m, p, cmd, **params):
    g = GCodeCmd(params)
    try:
        p.gcode.commands[cmd](g)
    except CommandError as e:
        return g, str(e)
    return g, None


# --- the circle fit
pts = [(10 + 3 * math.cos(a), 20 + 3 * math.sin(a))
       for a in [i * 2 * math.pi / 8 for i in range(8)]]
cx, cy, r, worst = ta.fit_circle(pts)
check("fit: exact contacts give the center and radius",
      close(cx, 10, 1e-9) and close(cy, 20, 1e-9) and close(r, 3, 1e-9)
      and worst < 1e-9)
random.seed(1)
noisy = [(x + random.gauss(0, 0.005), y + random.gauss(0, 0.005))
         for x, y in pts]
cx, cy, r, worst = ta.fit_circle(noisy)
check("fit: 5 um noise, center within 10 um",
      close(cx, 10, 0.01) and close(cy, 20, 0.01))
bad = list(noisy)
bad[3] = (bad[3][0] + 0.4, bad[3][1])
cx, cy, r, worst, dropped = ta.fit_circle_robust(bad, 0.05)
check("fit: an outlier 0.4 mm out is dropped", len(dropped) == 1
      and close(cx, 10, 0.01) and close(cy, 20, 0.01))
try:
    ta.fit_circle_robust([(x + random.gauss(0, 0.2), y + random.gauss(0, 0.2))
                          for x, y in pts], 0.05)
    check("fit: contacts all over the place are refused", False)
except ta.FitError:
    check("fit: contacts all over the place are refused", True)
try:
    ta.fit_circle(pts[:2])
    check("fit: two contacts are refused", False)
except ta.FitError:
    check("fit: two contacts are refused", True)
try:
    ta.fit_circle([(0, 0), (1, 1), (2, 2), (3, 3)])
    check("fit: collinear contacts are refused", False)
except ta.FitError:
    check("fit: collinear contacts are refused", True)

# --- offsets from stock's calibration log on our unit (run 1)
log = {"PROBE": (28.0962, 214.0285, -1.8191), "T0": (15.2517, 213.7330, 1.0472),
       "T1": (14.9146, 213.9146, 1.1469), "T2": (15.0773, 213.6092, 1.1951),
       "T3": (15.1354, 213.4607, 1.0337)}
off = ta.offsets(log)
check("offsets: T1 relative to T0 (stock's log)",
      close(off["T1"][0], -0.3371, 1e-4) and close(off["T1"][1], 0.1816, 1e-4)
      and close(off["T1"][2], 0.0997, 1e-4))
check("offsets: the pin's x_offset from the log is about -12.84"
      " (stock's [probe] says -13)",
      close(off["PROBE"][0], -12.8445, 1e-3)
      and close(off["PROBE"][1], -0.2955, 1e-3))
check("offsets: none without T0", ta.offsets({"T1": (1, 2, 3)}) == {})

# --- a measurement on a simulated bowl, 1.2 mm off the configured center
bowl = Bowl(16.2, 213.1, 7.05, 1.1)
p, m = make(bowl)
check("the contact gets every kinematic stepper", len(p.endstop.steppers) == 3)
check("the contact pin is stock's by default", p.pin == "^!levelboard:PD0")
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
c = m.centers.get("T0")
check("measure T0: no error (%s)" % err, err is None)
check("measure T0: center within 1 um of the bowl's",
      c is not None and close(c[0], 16.2, 1e-3) and close(c[1], 213.1, 1e-3))
check("measure T0: Z is the floor", c is not None and close(c[2], 1.1, 1e-9))
check("measure T0: 2 passes of 8 rim touches and 3 Z touches",
      p.touches == 2 * 8 + 3)
check("measure T0: ends at safe_z", close(p.toolhead.pos[2], 6, 1e-9))

# noisy contacts
random.seed(2)
p, m = make(Bowl(14.7, 214.6, 7.0, 0.9, noise=0.004))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T1")
c = m.centers.get("T1")
check("measure T1 with 4 um noisy contacts: center within 10 um (%s)" % err,
      c is not None and close(c[0], 14.7, 0.01) and close(c[1], 214.6, 0.01))

# the probe pin: the toolhead goes to the bowl minus the pin's offset
p, m = make(Bowl(28.1, 218.0, 7.05, -1.8))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
c = m.centers.get("PROBE")
check("measure PROBE: starts at the nominal bowl minus [probe]'s offset",
      close(p.toolhead.moves[1][0], 15.1 + 13, 1e-9)
      and close(p.toolhead.moves[1][1], 213.6 + 4, 1e-9))
check("measure PROBE: center found (%s)" % err,
      c is not None and close(c[0], 28.1, 1e-3) and close(c[1], 218.0, 1e-3))

# --- refusals: nothing moves
for name, kw, opts, want in (
        ("enable False", {}, {"enable": False}, "enable is False"),
        ("not homed", {"homed": "xy"}, {}, "home X, Y and Z"),
        ("contact already closed", {"closed": True}, {}, "closed before")):
    p, m = make(Bowl(15, 214, 7.05, 1), opts, **kw)
    g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
    check("refused, %s: %s" % (name, err), err is not None and want in err
          and not p.toolhead.moves and p.touches == 0)
p, m = make(Bowl(15, 214, 7.05, 1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T9")
check("refused: an unknown target", err is not None and "TARGET" in err)

# --- a rim out of reach: the touch reports it and the measurement stops
p, m = make(Bowl(15, 214, 12.0, 1), {"search_radius": 10})
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a rim beyond search_radius: rim touch 1 reports no trigger (%s)" % err,
      err is not None and "rim touch 1" in err and "T0" not in m.centers)

# --- stock's geometry: T0 in its factory log (center 15.25, 213.73, floor
# 1.05, rim 7.05 out), started from the default nominal center
p, m = make(Bowl(15.25, 213.73, 7.05, 1.05))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
c = m.centers.get("T0")
check("stock's T0 geometry: found from the defaults (%s)" % err,
      c is not None and close(c[0], 15.25, 1e-3) and close(c[1], 213.73, 1e-3)
      and close(c[2], 1.05, 1e-9))
check("stock's T0 geometry: the rim touched 0.6 mm above the floor",
      any(close(mv[2], 1.65, 1e-9) for mv in p.toolhead.moves))

# --- a circle of the wrong size: refused (not the bowl, or a missed rim)
p, m = make(Bowl(15.1, 213.6, 5.0, 1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a rim 5 mm out is refused against rim_radius 7.05 (%s)" % err,
      err is not None and "expected 7.05" in err and "T0" not in m.centers)

# --- results and save
p, m = make(Bowl(15, 214, 7.05, 1))
m.centers = dict(log)
g, err = run(m, p, "TOOL_ALIGN_RESULTS")
text = "\n".join(g.out)
check("results: T1's offset line",
      "T1 offset from T0: X -0.337 Y +0.182 Z +0.100" in text)
check("results: the probe pin's offsets",
      "x_offset -12.845 y_offset -0.296" in text)
g, err = run(m, p, "TOOL_ALIGN_SAVE")
check("save: one SAVE_VARIABLE per offset, no spaces in values",
      len(p.gcode.scripts) == 4 and all(" " not in s.split("VALUE=")[1]
                                         for s in p.gcode.scripts))
check("save: T1's variable",
      "SAVE_VARIABLE VARIABLE=tool_align_t1 VALUE=[-0.3371,0.1816,0.0997]"
      in p.gcode.scripts)
p, m = make(Bowl(15, 214, 7.05, 1), save_vars=False)
m.centers = dict(log)
g, err = run(m, p, "TOOL_ALIGN_SAVE")
check("save: refused without [save_variables]",
      err is not None and "save_variables" in err)
p, m = make(Bowl(15, 214, 7.05, 1))
g, err = run(m, p, "TOOL_ALIGN_SAVE")
check("save: refused with nothing measured", err is not None)
m.centers = dict(log)
st = m.get_status(0)
check("status: centers and offsets", set(st["centers"]) == set(log)
      and "T3" in st["offsets"] and "PROBE" in st["offsets"])

print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
