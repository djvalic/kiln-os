#!/usr/bin/env python3
# Test of klipper/creator5/extras/creator5_ripple_calibrate.py
# (MOTOR_RIPPLE_CALIBRATE) on a stand-in printer: the accelerometer reads a
# plant whose vibration at harmonic k of the electrical angle is
# |E_k(v) + G_k c_k| for the motor's terms in use (creator5_motor's own
# methods set them). Python 3 with numpy (skipped without it, as
# Klipper's own SHAPER_CALIBRATE needs it too).
#
# Copyright (C) 2026  Hunter Laux
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import cmath
import math
import os
import sys

try:
    import numpy as np
except ImportError:
    print("skipped: needs numpy")
    sys.exit(0)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_motor  # noqa: E402
import creator5_ripple_calibrate as rc  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond:
        fails += 1


class CommandError(Exception):
    pass


def raises(fn, *args):
    try:
        fn(*args)
    except CommandError:
        return True
    return False


# ---- the plant ----
ROT, PP, FS = 40.318, 50, 1600.


def e1(v):
    """harmonic 1's vibration without correction: falls and turns with
    speed (mm/s^2, complex)"""
    return 1500. * (60. / v) ** 0.6 * cmath.exp(1j * (0.4 + v / 120.))


PLANT = {
    'stepper_x': {1: (e1, 50. * cmath.exp(0.7j)),
                  2: (lambda v: 900. * cmath.exp(2.0j), 40. * cmath.exp(-1.1j)),
                  3: (lambda v: 0j, 20. * cmath.exp(0.3j)),
                  4: (lambda v: 1000. * cmath.exp(-0.5j), 50. * cmath.exp(2.5j))},
}
PLANT['stepper_y'] = {k: (lambda v, f=f: 0.7 * f(v), g * 1j)
                      for k, (f, g) in PLANT['stepper_x'].items()}
NOISE = 8.  # mm/s^2 RMS per axis, white


def terms(m, v):
    out = {k: complex(*m.ripple[k - 1]) for k in (1, 2, 3, 4)}
    if m.knots:
        out[1] = rc.interp_knots(m.knots, v)
    return out


def level(name, m, v, k):
    f, g = PLANT[name][k]
    return abs(f(v) + g * terms(m, v)[k])


# ---- the stand-in printer ----
class Cmd:
    def __init__(self, log):
        self.log = log

    def send(self, args):
        self.log.append(list(args))


class FakeMotor:
    """creator5_motor's ripple methods on a stand-in"""
    ripple_hz = creator5_motor.Creator5Motor.ripple_hz
    knot_args = creator5_motor.Creator5Motor.knot_args
    set_ripple = creator5_motor.Creator5Motor.set_ripple
    set_ripple_schedule = creator5_motor.Creator5Motor.set_ripple_schedule
    ripple_text = creator5_motor.Creator5Motor.ripple_text
    ripple_options = creator5_motor.Creator5Motor.ripple_options
    ripple_counts = staticmethod(creator5_motor.Creator5Motor.ripple_counts)

    def __init__(self, name):
        self.stepper_name = name
        self.sent = []
        self.ripple_cmd = self.knot_cmd = Cmd(self.sent)
        self.oid = 3
        self.mode = 'open_loop'
        self.run_current = 1.2
        self.speed_factor = math.sqrt(2.)
        self.travel_per_rev = ROT
        self.pole_pairs = PP
        self.ripple = [(0., 0.)] * 4
        self.knots = []

    def speed_cap(self, run_current):
        return 250. / self.speed_factor


class Toolhead:
    def __init__(self, printer):
        self.printer = printer
        self.pos = [130., 130., 10., 0.]
        self.moves = []   # (from, to, speed)
        self.time = 0.
        self.homed = 'xyz'

    def get_position(self):
        return list(self.pos)

    def manual_move(self, coord, speed):
        new = list(self.pos)
        for i, c in enumerate(coord):
            if c is not None:
                new[i] = c
        self.moves.append((list(self.pos), list(new), speed))
        dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(self.pos[:3],
                                                           new[:3])))
        self.time += dist / speed
        self.pos = new

    def wait_moves(self):
        pass

    def get_last_move_time(self):
        return self.time

    def get_max_velocity(self):
        return 300., 20000.

    def get_status(self, eventtime):
        return {'homed_axes': self.homed,
                'axis_minimum': (0., 0., -2., 0.),
                'axis_maximum': (260., 260., 262., 0.)}


class Client:
    def __init__(self, chip):
        self.chip = chip
        self.start = len(chip.printer.toolhead.moves)
        self.samples = None

    def finish_measurements(self):
        th = self.chip.printer.toolhead
        self.chip.captures += 1
        if self.chip.fail_at == self.chip.captures:
            raise CommandError("accelerometer gone")
        runs = th.moves[self.start:]
        (x0, y0, _, _), (x1, y1, _, _), feed = runs[0]
        name = 'stepper_x' if (x1 - x0) * (y1 - y0) > 0 else 'stepper_y'
        self.chip.seen.append((name, runs))
        v = feed * math.sqrt(2.)
        m = self.chip.printer.motors[name]
        dur = sum(math.hypot(b[0] - a[0], b[1] - a[1]) / s
                  for a, b, s in runs)
        t = np.arange(int(dur * FS)) / FS
        rng = self.chip.rng
        acc = rng.normal(0., NOISE, (t.size, 3))
        fe = v / ROT * PP
        for k in (1, 2, 3, 4):
            if k * fe >= FS / 2:
                continue
            a = level(name, m, v, k) * math.sqrt(2.)
            ph = rng.uniform(0, 2 * math.pi)
            acc[:, k % 3] += a * np.sin(2 * math.pi * k * fe * t + ph)
        self.samples = [(ti,) + tuple(r) for ti, r in zip(t, acc)]

    def has_valid_samples(self):
        return bool(self.samples)

    def get_samples(self):
        return self.samples


class Chip:
    def __init__(self, printer):
        self.printer = printer
        self.rng = np.random.default_rng(1)
        self.captures = 0
        self.fail_at = None
        self.seen = []
        self.settle_speeds = []

    def start_internal_client(self):
        moves = self.printer.toolhead.moves
        self.settle_speeds.append(moves[-1][2] if moves else None)
        return Client(self)


class Gcode:
    def __init__(self):
        self.commands = {}

    def register_command(self, name, fn, desc=None):
        self.commands[name] = fn


class GCmd:
    def __init__(self, **params):
        self.params = params
        self.said = []

    def get(self, name, default=None):
        return self.params.get(name, default)

    def get_int(self, name, default=None, minval=None, maxval=None):
        v = int(self.params.get(name, default))
        if (minval is not None and v < minval) or (
                maxval is not None and v > maxval):
            raise CommandError("%s out of range" % (name,))
        return v

    def get_float(self, name, default=None, minval=None, maxval=None):
        v = float(self.params.get(name, default))
        if (minval is not None and v < minval) or (
                maxval is not None and v > maxval):
            raise CommandError("%s out of range" % (name,))
        return v

    def respond_info(self, text):
        self.said.append(text)

    def error(self, text):
        return CommandError(text)


class Configfile:
    def __init__(self):
        self.saved = {}

    def set(self, section, option, value):
        self.saved[(section, option)] = value


class Toolchange:
    def __init__(self):
        self.tool = -1

    def tool_number(self):
        return self.tool


class Reactor:
    def monotonic(self):
        return 0.


class Printer:
    def __init__(self, kinematics='corexy'):
        self.kinematics = kinematics
        self.gcode = Gcode()
        self.toolhead = Toolhead(self)
        self.chip = Chip(self)
        self.configfile = Configfile()
        self.toolchange = Toolchange()
        self.motors = {n: FakeMotor(n) for n in rc.STEPPERS}

    def get_reactor(self):
        return Reactor()

    def command_error(self, text):
        return CommandError(text)

    def lookup_object(self, name, default=None):
        objs = {'gcode': self.gcode, 'toolhead': self.toolhead,
                'lis2dw': self.chip, 'configfile': self.configfile,
                'creator5_toolchange': self.toolchange}
        for n, m in self.motors.items():
            objs['creator5_motor ' + n] = m
        return objs.get(name, default)


class Section:
    def __init__(self, values):
        self.values = values

    def get(self, option, default=None, note_valid=True):
        return self.values.get(option, default)


class Config:
    def __init__(self, printer):
        self.printer = printer

    def get_printer(self):
        return self.printer

    def getsection(self, name):
        return Section({'kinematics': self.printer.kinematics}
                       if name == 'printer' else {})


def make(kinematics='corexy'):
    printer = Printer(kinematics)
    rc.load_config(Config(printer))
    return printer, printer.gcode.commands['MOTOR_RIPPLE_CALIBRATE']


# ---- the band measure and the solve ----
t = np.arange(16000) / FS
sig = np.zeros((t.size, 3))
sig[:, 0] = 300. * math.sqrt(2.) * np.sin(2 * math.pi * 74.4 * t)
b = rc.bands(np.column_stack([t, sig]), 74.4)
check("bands: an RMS 300 sine at the electrical frequency reads 300 at 1x,"
      " nothing at 2x..4x (%.1f, %.2f)" % (b[1], b[2]),
      abs(b[1] - 300.) < 6. and b[2] < 1. and b[3] < 1. and b[4] < 1.)
check("bands: a harmonic above the band limit is None",
      rc.bands(np.column_stack([t, sig]), 250.)[4] is None)
H, G = 700. * cmath.exp(0.3j), 40. * cmath.exp(-1.2j)
c0, a = 5 + 2j, 20.
lv = [abs(H + G * (c0 + d)) for d in (0, a, -a, 1j * a)]
d = rc.solve(lv[0], lv[1], lv[2], lv[3], a)
check("solve: the step to the c that cancels H + c G exactly",
      d is not None and abs(H + G * (c0 + d)) < 1e-6)
check("solve: no gain seen, no step", rc.solve(10., 10., 10., 10., a) is None)

# ---- a calibration ----
printer, cal = make()
th = printer.toolhead
mx, my = printer.motors['stepper_x'], printer.motors['stepper_y']
before = {(n, v, k): level(n, printer.motors[n], v, k)
          for n in rc.STEPPERS for v in rc.SPEEDS for k in (1, 2, 3, 4)}
g = GCmd()
cal(g)
after = {(n, v, k): level(n, printer.motors[n], v, k)
         for n in rc.STEPPERS for v in rc.SPEEDS for k in (1, 2, 3, 4)}
for n in rc.STEPPERS:
    r1 = max(after[(n, v, 1)] / before[(n, v, 1)] for v in rc.SPEEDS)
    check("%s: 1x down to a fifth or less at every speed (worst %.2f)"
          % (n, r1), r1 <= 0.2)
    for k in (2, 4):
        r = max(after[(n, v, k)] / before[(n, v, k)] for v in rc.SPEEDS)
        check("%s: %dx down to a fifth or less (worst %.2f)" % (n, k, r),
              r <= 0.2)
    m = printer.motors[n]
    check("%s: no error at 3x, no 3x term kept (%.1f, %.1f)"
          % ((n,) + m.ripple[2]), m.ripple[2] == (0., 0.))
    check("%s: harmonic 1 by speed, one knot per speed"
          % (n,), [kn[0] for kn in m.knots] == list(rc.SPEEDS))
    opts = {o: v for (s, o), v in printer.configfile.saved.items()
            if s == 'creator5_motor ' + n}
    check("%s: SAVE_CONFIG gets ripple_1 by speed and ripple_2..4" % (n,),
          sorted(opts) == ['ripple_1', 'ripple_2', 'ripple_3', 'ripple_4']
          and opts['ripple_1'].count('\n') == len(rc.SPEEDS)
          and creator5_motor.Creator5Motor.parse_ripple_schedule(
              opts['ripple_1']) == m.knots)
moves = th.moves
check("the bed lowered to Z 100 first, X/Y left alone in that move",
      moves[0][1][2] == 100. and moves[0][0][:2] == moves[0][1][:2])
check("Z untouched after that",
      all(mv[1][2] == 100. for mv in moves))
ok_diag = True
for name, runs in printer.chip.seen:
    for a, b_, s in runs:
        dx, dy = b_[0] - a[0], b_[1] - a[1]
        sgn = 1 if name == 'stepper_x' else -1
        ok_diag &= abs(abs(dx) - abs(dy)) < 1e-9 and dx * dy * sgn > 0
check("each capture runs one motor alone: (1, 1) for stepper_x, (1, -1)"
      " for stepper_y", ok_diag and len(printer.chip.seen) > 0)
check("each capture follows a settling run at its own speed",
      all(s == runs[0][2] for s, (_, runs) in
          zip(printer.chip.settle_speeds, printer.chip.seen)))
speeds = sorted(set(round(s * math.sqrt(2.), 6)
                    for _, runs in printer.chip.seen for _, _, s in runs))
check("captures at the motor speeds asked (toolhead at v / sqrt 2)",
      speeds == list(rc.SPEEDS))
check("all moves inside the axis limits less the edge",
      all(rc.EDGE <= p <= 260. - rc.EDGE
          for mv in moves for p in mv[1][:2]))
check("a line per motor, pass and speed, and a closing line",
      len(g.said) == 2 * 2 * len(rc.SPEEDS) + 2 + 1
      and "SAVE_CONFIG" in g.said[-1])

# A second run starts from what the first left: nothing much to gain
printer.chip.seen[:] = []
lv0 = level('stepper_x', mx, 100., 1)
g = GCmd(STEPPER='stepper_x', PASSES='1')
cal(g)
check("a second run on stepper_x alone keeps it (1x at 100 mm/s %.1f ->"
      " %.1f)" % (lv0, level('stepper_x', mx, 100., 1)),
      level('stepper_x', mx, 100., 1) <= max(lv0, 3 * NOISE)
      and all(n == 'stepper_x' for n, _ in printer.chip.seen))

# A failure part way: the terms go back to what was kept
printer, cal = make()
mx = printer.motors['stepper_x']
mx.set_ripple(2, (3., 4.))
printer.chip.fail_at = 3  # in the +a / -a probes of the first speed
check("a failed capture: an error", raises(cal, GCmd()))
check("... and the terms in use back to the start",
      mx.ripple[1] == (3., 4.) and mx.ripple[0] == (0., 0.)
      and all(kn[1:] == (0., 0.) for kn in mx.knots))

# Refusals
for what, setup, params in (
        ("not homed", lambda p: setattr(p.toolhead, 'homed', 'xy'), {}),
        ("a tool on the carriage",
         lambda p: setattr(p.toolchange, 'tool', 2), {}),
        ("stepper_z", None, {'STEPPER': 'stepper_z'}),
        ("speeds not rising", None, {'SPEEDS': '100,50'}),
        ("a speed over the open-loop cap", None, {'SPEEDS': '50,300'}),
        ("a motor in hybrid mode",
         lambda p: setattr(p.motors['stepper_y'], 'mode', 'hybrid'), {}),
        ("no accelerometer", None, {'CHIP': 'adxl345'})):
    printer, cal = make()
    if setup:
        setup(printer)
    check("refused: %s, nothing moved" % (what,),
          raises(cal, GCmd(**params)) and not printer.toolhead.moves)
printer, cal = make('cartesian')
check("refused: not CoreXY", raises(cal, GCmd()))
printer, cal = make()
printer.toolhead.pos[2] = 150.
cal(GCmd(STEPPER='stepper_y', PASSES='1', SPEEDS='120'))
check("a bed already lower stays (never raised)",
      all(mv[1][2] == 150. for mv in printer.toolhead.moves))

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
