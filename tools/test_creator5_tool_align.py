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
import inspect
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

    def getfloat(self, option, default=sentinel, above=None, minval=None,
                 maxval=None):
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

    def get_position(self):
        return self.pos[:3] + [0.]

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


class PinProbe:
    """The printer's probe (the pin): meets the build plate when it's on
    (printer.plate: its Z, else None)"""
    def __init__(self, printer):
        self.printer = printer
        self.mcu_probe = self

    def get_probe_params(self, gcmd=None):
        return {"probe_speed": 2.}


class Homing:
    def __init__(self, printer):
        self.printer = printer

    def probing_move(self, endstop, target, speed, check_movement=True):
        if endstop is self.printer.pin_probe:
            th = self.printer.toolhead
            self.printer.pin_moves.append((list(th.pos[:3]), list(target[:3]),
                                           self.printer.floor.zone))
            plate = self.printer.plate
            if plate is None or target[2] > plate:
                th.pos[:3] = list(target[:3])
                raise self.printer.command_error(
                    "No trigger on probe after full movement")
            th.pos[2] = plate
            return th.pos[:3] + [0.]
        # Klipper's check_movement fails a touch that leaves any attached
        # stepper still, which every touch does
        if check_movement:
            raise self.printer.command_error(
                "Probe triggered prior to movement")
        th = self.printer.toolhead
        self.printer.targets.append(list(target[:3]))
        self.printer.touch_zone.append(self.printer.floor.zone)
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


class Button:
    def __init__(self, pressed):
        self.pressed = pressed

    def get_status(self, eventtime=None):
        return {"state": "PRESSED" if self.pressed else "RELEASED"}


class Floor:
    """creator5_nozzle_floor's bowl zone: records it"""
    min_drop, max_drop, xy_offset_max = 2., 5., 3.

    def __init__(self):
        self.zone = None
        self.opened = []
        # creator5_nozzle_floor's one offset per tool: [x, y, z]
        self.saved = {}
        self.calls = []

    def drop_ok(self, z):
        return self.min_drop <= z <= self.max_drop

    def xy_offset_ok(self, x, y):
        return abs(x) <= self.xy_offset_max and abs(y) <= self.xy_offset_max

    def tool_offset(self, n):
        v = self.saved.get(n)
        return tuple(v) if v and v[2] is not None else None

    def set_tool_offset(self, n, x=None, y=None, z=None, what=None):
        self.calls.append((n, x, y, z))
        old = self.saved.get(n, [0., 0., None])
        self.saved[n] = [old[0] if x is None else x,
                         old[1] if y is None else y,
                         old[2] if z is None else z]

    def bowl_zone(self, cx, cy, radius, min_z):
        floor = self

        class Zone:
            def __enter__(self):
                floor.zone = (cx, cy, radius, min_z)
                floor.opened.append(floor.zone)

            def __exit__(self, *a):
                floor.zone = None
        return Zone()


class Printer:
    command_error = CommandError

    def __init__(self, bowl, homed="xyz", closed=False, carriage=0,
                 save_vars=True, floor=True, plate=None):
        self.bowl = bowl
        self.plate = plate
        self.pin_moves = []
        self.toolhead = Toolhead(homed)
        self.endstop = Endstop(closed)
        self.gcode = GCode()
        self.touches = 0
        self.targets, self.touch_zone = [], []
        self.handlers = {}
        self.floor = Floor()
        self.objects = {"gcode": self.gcode, "toolhead": self.toolhead,
                        "homing": Homing(self), "pins": Pins(self)}
        self.pin_probe = PinProbe(self)
        self.objects["probe"] = self.pin_probe
        if floor:
            self.objects["creator5_nozzle_floor"] = self.floor
        # carriage: the tool on it (the rest docked), None for empty
        for n in range(4):
            self.objects["gcode_button dock_t%d" % n] = Button(n != carriage)
            self.objects["gcode_button grip_t%d" % n] = Button(n == carriage)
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

    def is_shutdown(self):
        return False


def make(bowl, options=None, plate_checked=True, **kw):
    p = Printer(bowl, **kw)
    opts = {"enable": True}
    opts.update(options or {})
    m = ta.Creator5ToolAlign(Section(p, opts))
    # Most cases measure one target: as if the pin had passed the build
    # plate check this session
    m.plate_off = plate_checked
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
check("offsets: T0's drop below the pin, its floor Z minus the pin's"
      " (stock's log: 2.866)", close(off["PROBE"][2], 2.8663, 1e-4))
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
p, m = make(Bowl(14.7, 214.6, 7.0, 0.9, noise=0.004), carriage=1)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T1")
c = m.centers.get("T1")
check("measure T1 with 4 um noisy contacts: center within 10 um (%s)" % err,
      c is not None and close(c[0], 14.7, 0.01) and close(c[1], 214.6, 0.01))

# the probe pin, carriage empty: starts at stock's measured pin center
p, m = make(Bowl(28.07, 213.87, 7.05, -1.81), carriage=None)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
c = m.centers.get("PROBE")
check("measure PROBE: travels to 28.1, 214.0 at its height, then lowers",
      p.toolhead.moves[0] == [28.1, 214.0, 50.]
      and p.toolhead.moves[1] == [28.1, 214.0, 6.])
check("measure PROBE: center found (%s)" % err,
      c is not None and close(c[0], 28.07, 1e-3) and close(c[1], 213.87, 1e-3)
      and close(c[2], -1.81, 1e-9))
check("measure PROBE: Z touches search down to -3 (safe_z - z_search)",
      p.targets[0][2] == -3.)
check("measure PROBE: every touch inside the bowl's zone, opened once",
      len(p.floor.opened) == 1 and p.floor.opened[0] == (28.1, 214.0, 10., -3.5)
      and all(z is not None for z in p.touch_zone))
check("measure PROBE: the zone closed after", p.floor.zone is None)

# The build plate check: the pin probes over the bowl first
p, m = make(Bowl(28.07, 213.87, 7.05, -1.81), carriage=None,
            plate_checked=False)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
check("plate off: the pin probes down to -0.6 over the bowl, in the zone,"
      " finds nothing, then the bowl is measured (%s)" % err,
      err is None and p.pin_moves == [([28.1, 214.0, 6.], [28.1, 214.0, -0.6],
                                       (28.1, 214.0, 10., -3.5))]
      and m.plate_off and "PROBE" in m.centers
      and any("bowl is open" in o for o in g.out))
p, m = make(Bowl(28.07, 213.87, 7.05, -1.81), carriage=None,
            plate_checked=False, plate=0.02)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
check("plate on: the pin triggers at Z 0.02, refused before any bowl touch,"
      " back at safe_z (%s)" % err,
      err is not None and "build plate still on" in err and "0.02" in err
      and p.touches == 0 and not p.targets and not m.plate_off
      and "PROBE" not in m.centers and p.toolhead.pos[2] == 6.
      and p.floor.zone is None)
p, m = make(Bowl(15.2, 213.7, 7.05, 1.05), plate_checked=False)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a nozzle before the pin's plate check: refused, nothing moves (%s)"
      % err, err is not None and "TARGET=PROBE first" in err
      and not p.toolhead.moves)
p, m = make(Bowl(15.2, 213.7, 7.05, 1.05))
run(m, p, "TOOL_ALIGN_CLEAR")
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("TOOL_ALIGN_CLEAR forgets the plate check too (%s)" % err,
      err is not None and "TARGET=PROBE first" in err)
p, m = make(Bowl(28.07, 213.87, 7.05, -1.81), carriage=None,
            plate_checked=False)
del p.objects["probe"]
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
check("no probe pin: refused, nothing moved down (%s)" % err,
      err is not None and "no probe pin" in err and not p.toolhead.moves)

# the Z search stops at bowl_min_z
p, m = make(Bowl(28.07, 213.87, 7.05, -1.81), {"bowl_min_z": -2.5},
            carriage=None)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
check("bowl_min_z -2.5: the Z touch targets -2.5 (%s)" % err,
      p.targets[0][2] == -2.5)

# a nozzle's Z touch stops at nozzle_z_min (it hangs below the pin)
p, m = make(Bowl(15.2, 213.7, 7.05, 1.05))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("T0: the Z touches search down to Z 0, not -3 (%s)" % err,
      err is None and all(t[2] == 0. for t in p.targets
                          if t[0] == p.targets[0][0]
                          and t[1] == p.targets[0][1]))
p, m = make(Bowl(15.2, 213.7, 7.05, -0.5))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("T0: a floor below Z 0 is not reached: no trigger (%s)" % err,
      err is not None and "Z touch" in err)

# the bed higher than safe_z: raised first, then travel
p, m = make(Bowl(15.2, 213.7, 7.05, 1.05))
p.toolhead.pos = [100., 100., 3., 0.]
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("bed at Z 3: lowered to safe_z before the X/Y travel",
      p.toolhead.moves[0] == [100., 100., 6.]
      and p.toolhead.moves[1] == [15.1, 213.6, 6.])

# a failed touch: the zone closes
p, m = make(Bowl(15, 214, 12.0, 1), {"search_radius": 10})
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a failed touch: the zone closed", err is not None
      and p.floor.zone is None and len(p.floor.opened) == 1)

# --- refusals: nothing moves
for name, kw, opts, want in (
        ("enable False", {}, {"enable": False}, "enable is False"),
        ("not homed", {"homed": "xy"}, {}, "home X, Y and Z"),
        ("contact already closed", {"closed": True}, {}, "closed before"),
        ("T0 in its dock", {"carriage": None}, {}, "T0 isn't on the carriage"),
        ("T1 on, not T0", {"carriage": 1}, {}, "T0 isn't on the carriage"),
        ("no nozzle floor", {"floor": False}, {}, "creator5_nozzle_floor")):
    p, m = make(Bowl(15, 214, 7.05, 1), opts, **kw)
    g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
    check("refused, %s: %s" % (name, err), err is not None and want in err
          and not p.toolhead.moves and p.touches == 0)
p, m = make(Bowl(15, 214, 7.05, 1), carriage=2)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
check("refused: PROBE with T2 on the carriage (%s)" % err, err is not None
      and "T2 must be in its dock" in err and not p.toolhead.moves)
p, m = make(Bowl(15, 214, 7.05, 1), carriage=3)
p.objects["gcode_button dock_t3"].pressed = True
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T3")
check("refused: T3 reads both docked and on the carriage (%s)" % err,
      err is not None and "T3 isn't on the carriage" in err)
p, m = make(Bowl(15, 214, 7.05, 1))
g, err = run(m, p, "TOOL_ALIGN_QUERY")
check("TOOL_ALIGN_QUERY: open", g.out == ["bowl contact: open"])
p.endstop.closed = True
g, err = run(m, p, "TOOL_ALIGN_QUERY")
check("TOOL_ALIGN_QUERY: closed", g.out == ["bowl contact: closed"])
p, m = make(Bowl(15, 214, 7.05, 1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T9")
check("refused: an unknown target", err is not None and "TARGET" in err)

# --- the contact closes as a touch starts (no travel): refused
class StuckBowl(Bowl):
    def first_contact(self, start, end):
        return list(start)


p, m = make(StuckBowl(15, 214, 7.05, 1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a touch that closes without travel is refused (%s)" % err,
      err is not None and "as the touch started" in err
      and "T0" not in m.centers and p.floor.zone is None)

# --- a later pass searches only 0.6 past rim_radius
p, m = make(Bowl(15.4, 213.4, 7.05, 1.1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
rims = [t for t in p.targets if abs(t[2] - 1.7) < 1e-9]
d1 = max(math.hypot(t[0] - 15.1, t[1] - 213.6) for t in rims[:8])
c1 = m.centers["T0"]
d2 = max(math.hypot(t[0] - c1[0], t[1] - c1[1]) for t in rims[8:])
check("pass 1 rim touches head 9 mm out, pass 2 7.65 (%s)" % err,
      err is None and close(d1, 9., 1e-6) and close(d2, 7.65, 0.01))
class DeadBowl(Bowl):
    """The contact stops closing after pass 1"""
    def __init__(self, *a):
        Bowl.__init__(self, *a)
        self.rim_hits = 0

    def first_contact(self, start, end):
        if end[2] == start[2]:
            self.rim_hits += 1
            if self.rim_hits > 8:
                return None
        return Bowl.first_contact(self, start, end)


p, m = make(DeadBowl(15.1, 213.6, 7.05, 1.1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("the contact dies after pass 1: the touch stops 0.6 past the rim,"
      " lifted, refused (%s)" % err, err is not None and "rim touch 1" in err
      and close(p.targets[-1][0] - 15.1, 7.65, 0.01)
      and p.toolhead.pos[2] == 6.)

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

# --- filament on a nozzle's tip: touches the floor first, the rim wider
class BlobBowl(Bowl):
    def __init__(self, *a, blob=0.):
        Bowl.__init__(self, *a)
        self.blob = blob

    def first_contact(self, start, end):
        if self.blob and end[2] < start[2]:
            hit = Bowl.first_contact(self, start, end)
            if hit is not None:
                hit[2] += self.blob
            return hit
        r0 = self.r
        self.r = r0 + self.blob
        try:
            return Bowl.first_contact(self, start, end)
        finally:
            self.r = r0


def pin_then(nozzle_bowl, carriage=0):
    p, m = make(Bowl(28.3, 213.85, 7.07, -1.88), carriage=None)
    run(m, p, "TOOL_ALIGN_MEASURE", TARGET="PROBE")
    p.bowl = nozzle_bowl
    for n in range(4):
        p.objects["gcode_button dock_t%d" % n].pressed = n != carriage
        p.objects["gcode_button grip_t%d" % n].pressed = n == carriage
    return p, m


p, m = pin_then(BlobBowl(15.9, 213.5, 7.09, 1.37))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a clean nozzle 0.02 off the pin's radius passes (%s)" % err,
      err is None and "T0" in m.centers)
p, m = pin_then(BlobBowl(15.9, 213.5, 7.09, 1.37, blob=0.15))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a nozzle 0.17 wider than the pin: clean the tip (%s)" % err,
      err is not None and "clean the nozzle tip" in err
      and "the pin's 7.07" in err and "T0" not in m.centers)
p, m = make(BlobBowl(15.9, 213.5, 7.05, 1.37, blob=0.37))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("no pin measured: against rim_radius, still says clean (%s)" % err,
      err is not None and "expected 7.050" in err
      and "clean the nozzle tip" in err)
g, err = run(m, p, "TOOL_ALIGN_CLEAR")
check("clear forgets the radii too", not m.radii)

# --- an error with the nozzle down in the bowl: lifted to safe_z first
p, m = make(Bowl(15.1, 213.6, 5.0, 1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("an error in the bowl: lifted to safe_z inside the zone, then closed",
      err is not None and p.toolhead.pos[2] == 6. and p.floor.zone is None)

# --- a circle of the wrong size: refused (not the bowl, or a missed rim)
p, m = make(Bowl(15.1, 213.6, 5.0, 1))
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("a rim 5 mm out is refused against rim_radius 7.05 (%s)" % err,
      err is not None and "expected 7.050" in err and "T0" not in m.centers)

# --- results and save
p, m = make(Bowl(15, 214, 7.05, 1))
m.centers = dict(log)
g, err = run(m, p, "TOOL_ALIGN_RESULTS")
text = "\n".join(g.out)
check("results: T1's offset line",
      "T1 offset from T0: X -0.337 Y +0.182 Z +0.100" in text)
check("results: the probe pin's offsets",
      "x_offset -12.845 y_offset -0.296; T0's nozzle 2.866 below it"
      in text)
check("results: home Z again once the plate is back on",
      "home Z again once the plate is back on" in text)
g, err = run(m, p, "TOOL_ALIGN_SAVE")
r = {n: [round(v, 4) for v in p.floor.saved[n]] for n in p.floor.saved}
check("save: each tool's one offset, X/Y from T0 and Z from the pin's"
      " (T0 2.8663) (%s, %s)" % (r, err), err is None
      and r == {0: [0., 0., 2.8663], 1: [-0.3371, 0.1816, 2.966],
                2: [-0.1744, -0.1238, 3.0142], 3: [-0.1163, -0.2723, 2.8528]})
check("save: only the pin's record besides (no tool_align_t<n>), no"
      " spaces (%s)" % (p.gcode.scripts,), p.gcode.scripts == [
          "SAVE_VARIABLE VARIABLE=tool_align_probe"
          " VALUE=[-12.8445,-0.2955,2.8663]"])
check("save: says it replaces what earlier calibrations set",
      "replacing what any earlier calibration set" in g.out[-1])
p, m = make(Bowl(15, 214, 7.05, 1))
p.floor.saved[0] = [0.4, 0.1, 3.05]
m.centers = {t: log[t] for t in ("T0", "T2")}
g, err = run(m, p, "TOOL_ALIGN_SAVE")
check("save without the pin: T0's saved height the base, T0's X/Y back to"
      " 0 (%s)" % (p.floor.calls,), err is None and [
          (c[0], round(c[1], 4), round(c[2], 4), round(c[3], 4))
          for c in p.floor.calls] == [(0, 0., 0., 3.05),
                                      (2, -0.1744, -0.1238, 3.1979)]
      and not p.gcode.scripts)
p, m = make(Bowl(15, 214, 7.05, 1))
m.centers = {t: log[t] for t in ("T0", "T2")}
g, err = run(m, p, "TOOL_ALIGN_SAVE")
check("save without the pin or a T0 height: X/Y only, says so (%s)"
      % (p.floor.calls,), err is None
      and [c[3] for c in p.floor.calls] == [None, None]
      and "no heights" in g.out[-1])
p, m = make(Bowl(15, 214, 7.05, 1))
m.centers = dict(log)
m.centers["T3"] = (15.1354, 213.4607, 4.)
g, err = run(m, p, "TOOL_ALIGN_SAVE")
check("save: one height out of range: nothing saved at all (%s)" % err,
      err is not None and "nothing saved" in err and not p.floor.calls
      and not p.gcode.scripts)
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

# --- the rise trigger (Kiln's level board firmware): freqcount_mcu set,
# creator5_rise_trigger armed before every touch, one session per
# measurement
class FakeRise(Endstop):
    REST = 1391450.

    def __init__(self, printer, held_after=None):
        Endstop.__init__(self)
        self.printer = printer
        self.log = []
        self.session = False
        self.arms = 0
        self.held_after = held_after
        self.last_armed = None

    def start_session(self):
        self.session = True
        self.log.append("start")

    def end_session(self):
        self.session = False
        self.log.append("end")

    def arm(self, what):
        if not self.session:
            raise CommandError("armed outside a session")
        self.arms += 1
        self.log.append(("arm", self.printer.touches))
        if self.held_after is not None and self.arms > self.held_after:
            raise CommandError("%s: the bowl still reads pressed" % (what,))
        self.last_armed = self.REST + 2000.
        return self.REST

    def rest_value(self):
        if not self.session:
            raise CommandError("read outside a session")
        return self.REST

    def is_pressed(self, value):
        return (self.last_armed is not None
                and abs(value - self.REST) >= 2000.)

    def describe_trigger(self):
        if self.last_armed is None:
            return None
        return "below %.0f or above %.0f Hz" % (self.REST - 2000.,
                                                 self.REST + 2000.)

    def get_status(self):
        return {"rest_hz": self.REST, "trigger_hz": self.last_armed}


made = []


def fake_rise(config, held_after=None):
    r = FakeRise(config.get_printer(), held_after)
    made.append(r)
    return r


REAL_MAKE_RISE = ta._make_rise
ta._make_rise = fake_rise
RISE = {"freqcount_mcu": "levelboard", "freqcount_mode": "frequency"}
p, m = make(Bowl(16.2, 213.1, 7.05, 1.1), RISE)
rise = made[-1]
check("rise: no contact pin set up", not hasattr(p, "pin"))
check("rise: the trigger gets every kinematic stepper",
      len(rise.steppers) == 3)
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
c = m.centers.get("T0")
check("rise: measure T0, no error (%s)" % err, err is None)
check("rise: center within 1 um of the bowl's",
      c is not None and close(c[0], 16.2, 1e-3) and close(c[1], 213.1, 1e-3))
check("rise: armed once before every touch (%d arms, %d touches)"
      % (rise.arms, p.touches),
      rise.arms == p.touches == 2 * 8 + 3
      and [e[1] for e in rise.log if e[0] == "arm"] == list(range(p.touches)))
check("rise: one session around the measurement",
      rise.log[0] == "start" and rise.log[-1] == "end"
      and rise.log.count("start") == 1)
check("rise: status carries the rest and trigger values",
      m.get_status(0).get("trigger_hz") == FakeRise.REST + 2000.)
g, err = run(m, p, "TOOL_ALIGN_QUERY")
check("rise: TOOL_ALIGN_QUERY reports Hz and open, session closed (%s)"
      % (g.out,), err is None and g.out and "1391450 Hz now" in g.out[0]
      and "open" in g.out[0] and not rise.session)
check("rise: TOOL_ALIGN_QUERY names both thresholds (%s)" % (g.out,),
      g.out and "trigger below 1389450 or above 1393450 Hz" in g.out[0])
check("the bowl's trigger defaults to either direction",
      "direction='either'" in inspect.getsource(REAL_MAKE_RISE))

ta._make_rise = lambda config: fake_rise(config, held_after=3)
p, m = make(Bowl(16.2, 213.1, 7.05, 1.1), RISE)
rise = made[-1]
g, err = run(m, p, "TOOL_ALIGN_MEASURE", TARGET="T0")
check("rise: the rim still pressed at the 4th touch: refused (%s)" % err,
      err is not None and "still reads pressed" in err and p.touches == 3)
check("rise: after the refusal, the session ends and the toolhead is back"
      " at safe_z",
      rise.log[-1] == "end" and not rise.session
      and close(p.toolhead.pos[2], 6, 1e-9) and "T0" not in m.centers)

print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
