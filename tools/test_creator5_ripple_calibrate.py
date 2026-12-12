#!/usr/bin/env python3
# Test of klipper/creator5/extras/creator5_ripple_calibrate.py
# (MOTOR_RIPPLE_CALIBRATE, MOTOR_RIPPLE_MEASURE) on a stand-in printer: the
# toolhead plans trapezoid moves into a move history (trapq) as Klipper
# does, and the accelerometer reads, along those moves, a plant whose
# vibration at harmonic k of the motor's electrical angle is
# Re(P e^jk angle), P = E(speed, direction) + G_cos cos_k + G_sin sin_k for
# the terms in use at that speed (creator5_motor's own methods set them),
# per axis, plus noise. Python 3 with numpy (skipped without it, as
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
ROT, PP, FS, ACCEL = 40.318, 50, 1600., 5000.
Z_ROT, Z_MAX_V, Z_ACCEL = 8. / 2.4, 20., 300.
NOISE = 20.  # mm/s^2 RMS per axis, white
AX = {1: (1., .4j, .2), 2: (.3, 1., .5j), 3: (.6, .6, .3), 4: (.2j, .5, 1.),
      5: (1., 0, 0), 6: (0, 1., 0), 7: (0, 0, 1.), 8: (.5, .5, 0)}


def err_amp(k, v):
    """mm/s^2 without correction: 1x falls with speed, 4x peaks low, 3x is
    none at all"""
    return {1: 900. * (60. / v) ** 0.5, 2: 500. + 4. * v,
            3: 0., 4: 1200. * math.exp(-((v - 20.) / 25.) ** 2) + 200.,
            5: 60., 6: 40., 7: 0., 8: 0.}[k]


def plant(name, k, v, d):
    """(E, G_cos, G_sin) as 3-vectors of complex, per mrad"""
    s = 0.7 if name == 'stepper_y' else 1.
    ph = 0.3 * k + v / 90. + (0.8 if d == 'back' else 0.)
    e = s * err_amp(k, v) * cmath.exp(1j * ph)
    g = 30. * (1. + v / 100.) * cmath.exp(1j * (1.1 * k + v / 150.
                                               + (0.5 if d == 'back' else 0)))
    gs = -1j * g * (1. + 0.15j)  # not quite -j g: no complex-gain shortcut
    ax = AX[k]
    return ([e * a for a in ax], [g * a for a in ax], [gs * a for a in ax])


# 1x: the other direction's term moves it too (the learned sense offset,
# stepglue.md section 12, R6), by this share of its own gain
CROSS_1X = 0.6 * cmath.exp(0.7j)


def phasor(name, m, k, v, d):
    e, gc, gs = plant(name, k, v, d)
    i = rc.DIRS.index(d)
    c = rc.term_at(m, k, v, i)
    out = [x + y * c.real + z * c.imag for x, y, z in zip(e, gc, gs)]
    if k == 1 and m.sense_offset is None:
        o = rc.term_at(m, k, v, 1 - i)
        out = [x + CROSS_1X * (y * o.real + z * o.imag)
               for x, y, z in zip(out, gc, gs)]
    return out


def level(name, m, k, v):
    return rc.norm(phasor(name, m, k, v, 'fwd') + phasor(name, m, k, v,
                                                         'back'))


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
    fw_dirs = creator5_motor.Creator5Motor.fw_dirs
    term_args = creator5_motor.Creator5Motor.term_args
    term_text = staticmethod(creator5_motor.Creator5Motor.term_text)
    set_offset = creator5_motor.Creator5Motor.set_offset

    def __init__(self, name):
        self.stepper_name = name
        self.sent = []
        self.ripple_cmd = self.knot_cmd = Cmd(self.sent)
        self.oid = 3
        self.mode = 'open_loop'
        self.run_current = 1.2
        z = name == 'stepper_z'
        self.speed_factor = 1. if z else math.sqrt(2.)
        self.travel_per_rev = Z_ROT if z else ROT
        self.pole_pairs = PP
        self.stepper = None
        self.ripple = [creator5_motor.ZERO_TERM] * 8
        self.knots = [[] for _ in range(8)]
        # the offset learned (no fixing command: OFFSET=0); a motor with
        # the command gets it fixed by the calibration's OFFSET=1
        self.set_offset_cmd = self.offset_cmd = None
        self.sense_offset = None
        self.offset = (100, 120)
        self.offset_log = []

    def read_offset(self):
        return self.offset + (2000,)

    def speed_cap(self, run_current):
        return 250. / self.speed_factor


class Seg:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Toolhead:
    def __init__(self, printer):
        self.printer = printer
        self.pos = [130., 130., 10., 0.]
        self.moves = []   # (from, to, speed)
        self.segs = []    # the trapq
        self.time = 1.
        self.homed = 'xyz'

    def get_position(self):
        return list(self.pos)

    def manual_move(self, coord, speed):
        new = list(self.pos)
        for i, c in enumerate(coord):
            if c is not None:
                new[i] = c
        self.moves.append((list(self.pos), list(new), speed))
        d = [b - a for a, b in zip(self.pos[:3], new[:3])]
        dist = math.sqrt(sum(x * x for x in d))
        if dist:
            r = [x / dist for x in d]
            v = min(speed, math.sqrt(ACCEL * dist))
            ta, da = v / ACCEL, v * v / (2. * ACCEL)
            dc = dist - 2. * da
            at = 0.
            for t, sv, acc in ((ta, 0., ACCEL), (dc / v, v, 0.),
                               (ta, v, -ACCEL)):
                if t <= 0.:
                    continue
                p = [a + ri * at for a, ri in zip(self.pos[:3], r)]
                self.segs.append(Seg(print_time=self.time, move_t=t,
                                     start_v=sv, accel=acc, start_x=p[0],
                                     start_y=p[1], start_z=p[2], x_r=r[0],
                                     y_r=r[1], z_r=r[2]))
                at += sv * t + .5 * acc * t * t
                self.time += t
        self.pos = new

    def wait_moves(self):
        pass

    def get_last_move_time(self):
        return self.time

    def get_max_velocity(self):
        return 300., ACCEL

    def get_status(self, eventtime):
        return {'homed_axes': self.homed,
                'axis_minimum': (0., 0., -2., 0.),
                'axis_maximum': (260., 260., 262., 0.)}


class DumpTrapQ:
    def __init__(self, toolhead):
        self.toolhead = toolhead

    def extract_trapq(self, start, end):
        return ([s for s in self.toolhead.segs
                 if s.print_time < end and s.print_time + s.move_t > start],
                None)


class MotionReport:
    def __init__(self, toolhead):
        self.dtrapqs = {'toolhead': DumpTrapQ(toolhead)}


class Client:
    def __init__(self, chip):
        self.chip = chip
        self.start = chip.printer.toolhead.time
        self.samples = None

    def finish_measurements(self):
        chip = self.chip
        th = chip.printer.toolhead
        chip.captures += 1
        if chip.fail_at == chip.captures:
            raise CommandError("accelerometer gone")
        t = np.arange(self.start, th.time, 1. / FS)
        acc = chip.rng.normal(0., NOISE, (t.size, 3))
        segs = [s for s in th.segs if s.print_time + s.move_t > self.start]
        names = set()
        for s in segs:
            sel = (t >= s.print_time) & (t < s.print_time + s.move_t)
            if not sel.any():
                continue
            dt = t[sel] - s.print_time
            dist = s.start_v * dt + .5 * s.accel * dt * dt
            speed = s.start_v + s.accel * dt
            x = s.start_x + s.x_r * dist
            y = s.start_y + s.y_r * dist
            z = s.start_z + s.z_r * dist
            if abs(s.z_r) > .5:
                name, mm, along, vk = 'stepper_z', z, s.z_r, speed.max()
            else:
                name = 'stepper_x' if s.x_r * s.y_r > 0 else 'stepper_y'
                mm = x + y if name == 'stepper_x' else x - y
                along = s.x_r + (s.y_r if name == 'stepper_x' else -s.y_r)
                vk = speed.max() * math.sqrt(2.)
            names.add(name)
            m = chip.printer.motors[name]
            theta = 2. * math.pi * PP * mm / m.travel_per_rev
            d = 'fwd' if along > 0 else 'back'
            # the plant at the pass's speed (it changes only on the ramps)
            vk = max(vk, .5)
            fe = vk / m.travel_per_rev * PP
            for k in AX:
                if k * fe >= FS / 2:
                    continue
                p = phasor(name, m, k, vk, d)
                e = np.exp(1j * k * theta)
                for i in range(3):
                    acc[sel, i] += (p[i] * e).real
        chip.seen.append((names, self.start, th.time))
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
        self.settled = []

    def start_internal_client(self):
        # the moves so far and each motor's 1x terms (the settle rule)
        self.settled.append((list(self.printer.toolhead.moves), {
            n: (tuple(tuple(kn) for kn in m.knots[0]), tuple(m.ripple[0]))
            for n, m in self.printer.motors.items()}))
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
        if name not in self.params:
            return default  # as Klipper's: the default unchecked
        v = float(self.params[name])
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
        self.motion_report = MotionReport(self.toolhead)
        self.motors = {n: FakeMotor(n) for n in rc.STEPPERS}

    def get_reactor(self):
        return Reactor()

    def command_error(self, text):
        return CommandError(text)

    def load_object(self, config, name):
        return self.lookup_object(name)

    def lookup_object(self, name, default=None):
        objs = {'gcode': self.gcode, 'toolhead': self.toolhead,
                'lis2dw': self.chip, 'configfile': self.configfile,
                'creator5_toolchange': self.toolchange,
                'motion_report': self.motion_report}
        for n, m in self.motors.items():
            objs['creator5_motor ' + n] = m
        return objs.get(name, default)


class Section:
    def __init__(self, values):
        self.values = values

    def get(self, option, default=None, note_valid=True):
        return self.values.get(option, default)

    def getfloat(self, option, default=None, note_valid=True):
        return self.values.get(option, default)


class Config:
    def __init__(self, printer):
        self.printer = printer

    def get_printer(self):
        return self.printer

    def getsection(self, name):
        return Section({'kinematics': self.printer.kinematics,
                        'max_z_velocity': Z_MAX_V,
                        'max_z_accel': Z_ACCEL}
                       if name == 'printer' else {})


def make(kinematics='corexy'):
    printer = Printer(kinematics)
    rc.load_config(Config(printer))
    return (printer, printer.gcode.commands['MOTOR_RIPPLE_CALIBRATE'],
            printer.gcode.commands['MOTOR_RIPPLE_MEASURE'])


def fe_of(v):
    return v / ROT * PP


def measurable(k, v):
    return k * fe_of(v) <= rc.FREQ_SHARE * FS


# ---- the solve ----
rng = np.random.default_rng(7)
p0 = list(rng.normal(size=6) + 1j * rng.normal(size=6))
u = list(rng.normal(size=6) + 1j * rng.normal(size=6))
w = list(rng.normal(size=6) + 1j * rng.normal(size=6))
dc, ds = 3.5, -7.25
target = [p - (x * dc + y * ds) for p, x, y in zip(p0, u, w)]
a = 20.
d = rc.solve(target, [t + x * a for t, x in zip(target, u)],
             [t + y * a for t, y in zip(target, w)], a)
check("solve: the least-squares (cos, sin) step, exact on a linear model"
      " (%.3f, %.3f)" % (d.real, d.imag),
      abs(d - complex(-dc, -ds)) > 0 and rc.norm(
          [t + x * d.real + y * d.imag for t, x, y in zip(target, u, w)])
      <= rc.norm([t + x * (d.real + .01) + y * d.imag
                  for t, x, y in zip(target, u, w)]))
exact = [x * dc + y * ds for x, y in zip(u, w)]
d = rc.solve(exact, [t + x * a for t, x in zip(exact, u)],
             [t + y * a for t, y in zip(exact, w)], a)
check("solve: cancels an error it can reach exactly (%.3f, %.3f)"
      % (d.real, d.imag), abs(d - complex(-dc, -ds)) < 1e-9)
check("solve: no response, no step", rc.solve(p0, p0, p0, a) is None)

# solve_n: a coupled pair, exact on a linear model; a direction of the
# step that moves nothing (a common mode taken back) left out
gf = [0.4 + 0.1j, 0.2j, -0.3, 0.1]
gb = [0.1j, 0.5, 0.2 + 0.2j, -0.4j]
zero = (3. - 2j, -1. + 4j)   # the terms that cancel it


def model(tf, tb):
    return [gx * (tf.real - zero[0].real) + (-1j * gx) * (tf.imag
            - zero[0].imag) + gy * (tb.real - zero[1].real)
            + (-1j * gy) * (tb.imag - zero[1].imag) + 0.3 * gx * gy
            * (tb.real - zero[1].real) for gx, gy in zip(gf, gb)]
x, nk = rc.solve_n(model(0, 0), [model(a_, 0) for a_ in (a, 1j * a)]
                   + [model(0, a_) for a_ in (a, 1j * a)], a, 1e-6)
check("solve_n: the coupled pair's steps reach the model's zero (%s)"
      % (x,), nk == 4 and abs(complex(x[0], x[1]) - zero[0]) < 1e-9
      and abs(complex(x[2], x[3]) - zero[1]) < 1e-9)
r0 = [1 + 2j, -0.5j, 0.3, 2 - 1j]


def common(tf, tb):
    d = tf - tb   # only the difference reaches the phasors
    return [r + gx * d.real + (-1j * gx) * d.imag for r, gx in zip(r0, gf)]
x, nk = rc.solve_n(common(0, 0), [common(a_, 0) for a_ in (a, 1j * a)]
                   + [common(0, a_) for a_ in (a, 1j * a)], a, 1e-3)
check("solve_n: a step mix that moves nothing is left out (2 of 4 kept,"
      " the pair moves apart only)", nk == 2
      and abs(complex(x[0], x[1]) + complex(x[2], x[3])) < 1e-9)
check("solve_n: nothing moves, no step",
      rc.solve_n(r0, [r0] * 4, a, 1e-3) == (None, 0))

# ---- the sweep's speeds and the terms' speeds ----
vs = rc.sweep_speeds(200.)
pm = [rc.probe_mrad(v, True) for v in (15., 30., 60., 120.)]
check("probe step, offset fixed: %s mrad at 15/30/60/120 mm/s, larger"
      " below PROBE_FULL_V up to PROBE_MAX_MRAD" % (pm,),
      pm == [rc.PROBE_MAX_MRAD, 4 * rc.PROBE_FIXED_MRAD,
             rc.PROBE_FIXED_MRAD, rc.PROBE_FIXED_MRAD])
check("probe step, offset learned: PROBE_MRAD at any speed",
      {rc.probe_mrad(v, False) for v in (15., 120.)} == {rc.PROBE_MRAD})
check("sweep speeds: %d from %g to 200, rising, in log steps (%s)"
      % (rc.SWEEP_POINTS, rc.SWEEP_LOW, vs),
      len(vs) == rc.SWEEP_POINTS and vs[0] == rc.SWEEP_LOW
      and vs[-1] == 200. and vs == sorted(vs))
gap_ok = lambda ks: all(b / a >= rc.KNOT_RATIO - 1e-9
                        for a, b in zip(ks, ks[1:]))
ks = rc.pick_knots({v: 1. for v in vs})
check("pick_knots, flat: the ends and %d spread between (%s)"
      % (rc.KNOTS - 2, ks), len(ks) == rc.KNOTS and ks[0] == vs[0]
      and ks[-1] == vs[-1] and gap_ok(ks))
ks = rc.pick_knots({v: 1e6 * v ** -2.5 for v in vs})
check("pick_knots, falling: more terms at the slow end (%s)" % (ks,),
      len(ks) == rc.KNOTS and gap_ok(ks)
      and sum(v < 50. for v in ks) > sum(v >= 50. for v in ks))
peaks = {v: 100. for v in vs}
peaks[39.] = peaks[88.] = 2000.
ks = rc.pick_knots(peaks)
check("pick_knots: the peaks taken (%s)" % (ks,),
      39. in ks and 88. in ks and gap_ok(ks))
check("pick_knots: fewer speeds than terms, all of them",
      rc.pick_knots({10.: 1., 20.: 5., 40.: 2.}) == [10., 20., 40.])
check("pick_knots: speeds closer than the ratio, not both",
      rc.pick_knots({10.: 1., 11.: 9., 100.: 1.}) == [10., 100.])

# ---- MOTOR_RIPPLE_MEASURE: the plant read back ----
printer, cal, meas = make()
g = GCmd(STEPPER='stepper_x', SPEEDS='15,60,150')
meas(g)
ok = True
worst = 0.
for line in g.said[:-1]:
    v = float(line.split()[1])
    for part in line.split(': ', 1)[1].split(' | '):
        dname, *hs = part.split()
        for i in range(0, len(hs), 2):
            k, nm = int(hs[i][1:]), float(hs[i + 1].split('/')[0])
            want = rc.norm(phasor('stepper_x', printer.motors['stepper_x'],
                                  k, v, dname)) \
                / (2 * math.pi * k * fe_of(v)) ** 2 * 1e6
            if want > 50.:
                err = abs(nm - want) / want
                worst = max(worst, err)
                ok &= err < 0.05
check("MOTOR_RIPPLE_MEASURE reads each harmonic's displacement per"
      " direction within 5 %% (worst %.1f %%)" % (worst * 100), ok)
check("MOTOR_RIPPLE_MEASURE: a line per speed and a summary with h2-h8",
      len(g.said) == 4 and "h2-h8" in g.said[-1])
summ = g.said[-1]


def sums(label):
    part = summ.split(label, 1)[1].split('\n')[0]
    return float(part.split('h2-h8 ')[1].split()[0])
floor1 = sums('noise floor:')
check("MOTOR_RIPPLE_MEASURE: reading, noise floor and above the noise"
      " summed (%s)" % (summ.replace('\n', ' / '),),
      sums('above the noise:') <= sums('(nm):') and floor1 > 0.)
noise_vals = [float(x.split('/')[1]) for line in g.said[:-1]
              for x in line.split() if '/' in x and x[0].isdigit()]
check("MOTOR_RIPPLE_MEASURE: each reading with its noise",
      len(noise_vals) > 20 and all(n >= 0. for n in noise_vals))
printer, cal, meas = make()
g4 = GCmd(STEPPER='stepper_x', SPEEDS='15,60,150', LENGTH='4')
meas(g4)
summ = g4.said[-1]
floor4 = sums('noise floor:')
check("MOTOR_RIPPLE_MEASURE LENGTH=4: the noise floor about halved"
      " (%.0f to %.0f nm)" % (floor1, floor4),
      0.3 < floor4 / floor1 < 0.75)
check("MOTOR_RIPPLE_MEASURE: nothing above 40 % of the sample rate"
      " (150 mm/s: h1 to h3)",
      "h4" not in g.said[2] and "h3" in g.said[2])

# ---- a calibration ----
printer, cal, meas = make()
th = printer.toolhead
before = {(n, k, v): level(n, printer.motors[n], k, v)
          for n in rc.XY_STEPPERS for k in rc.HARMONICS for v in rc.SPEEDS}
before_d = {(n, k, v, d): rc.norm(phasor(n, printer.motors[n], k, v, d))
            for n in rc.XY_STEPPERS for k in rc.HARMONICS for v in rc.SPEEDS
            for d in rc.DIRS}
start_m = make()[0].motors
g = GCmd(SWEEP='1')
cal(g)
for n in rc.XY_STEPPERS:
    m = printer.motors[n]
    k1 = [kn[0] for kn in m.knots[0]]
    check("%s: 1x's speeds from the sweep: %s (the ends, 6, at least %.2f"
          " times apart)" % (n, k1, rc.KNOT_RATIO),
          len(k1) == rc.KNOTS and k1[0] == rc.SWEEP_LOW
          and k1[-1] == rc.SPEEDS[-1]
          and all(b / a >= rc.KNOT_RATIO - 1e-9 for a, b in zip(k1, k1[1:])))
    rs = [rc.norm(phasor(n, m, 1, v, d))
          / rc.norm(phasor(n, start_m[n], 1, v, d))
          for v in k1 if measurable(1, v) for d in rc.DIRS]
    check("%s: 1x down to a tenth or less at its speeds, each direction"
          " (worst %.2f)" % (n, max(rs)), max(rs) <= 0.1)
    rs = [rc.norm(phasor(n, m, 1, v, d)) / before_d[(n, 1, v, d)]
          for v in rc.SPEEDS if measurable(1, v) for d in rc.DIRS]
    check("%s: 1x down to a third or less between them (interpolated, worst"
          " %.2f)" % (n, max(rs)), max(rs) <= 0.33)
    for k in (2, 4):
        rs = [rc.norm(phasor(n, m, k, v, d)) / before_d[(n, k, v, d)]
              for v in rc.SPEEDS if measurable(k, v) for d in rc.DIRS]
        check("%s: %dx down to a tenth or less at every speed it's"
              " measurable at, each direction (worst %.2f)"
              % (n, k, max(rs)), max(rs) <= 0.1)
    for k in (1, 2):
        check("%s: %dx forward and reverse terms apart (the plant's"
              " directions differ)" % (n, k),
              all(abs(rc.term_at(m, k, v, 0) - rc.term_at(m, k, v, 1)) > 1.
                  for v in rc.SPEEDS))
    check("%s: no 3x error, every 3x knot left at 0" % (n,),
          all(kn[1:] == ((0., 0.), (0., 0.)) for kn in m.knots[2]))
    k4 = m.knots[3]
    check("%s: 4x carried from 100 mm/s at 150 and 200 (above 640 Hz)"
          % (n,), k4[4][1:] == k4[3][1:] and k4[5][1:] == k4[3][1:])
    opts = {o: v for (s, o), v in printer.configfile.saved.items()
            if s == 'creator5_motor ' + n}
    check("%s: SAVE_CONFIG gets every harmonic by speed" % (n,),
          sorted(opts) == ['ripple_%d' % k for k in range(1, 9)]
          and all(creator5_motor.Creator5Motor.parse_ripple_schedule(
              opts['ripple_%d' % k]) == m.knots[k - 1] for k in range(1, 9)))
moves = th.moves
check("the bed lowered to Z 100 first, X/Y left alone in that move",
      moves[0][1][2] == 100. and moves[0][0][:2] == moves[0][1][:2])
check("Z untouched after that", all(mv[1][2] == 100. for mv in moves))
check("each capture runs one motor alone",
      all(len(names) == 1 for names, _, _ in printer.chip.seen))
ok_diag = True
for a_, b_, s in moves[1:]:
    dx, dy = b_[0] - a_[0], b_[1] - a_[1]
    ok_diag &= s == rc.TRAVEL_SPEED or abs(abs(dx) - abs(dy)) < 1e-9
check("every pass on a diagonal (travel between them aside)", ok_diag)
speeds = sorted(set(round(s * math.sqrt(2.), 6) for _, _, s in moves[1:]
                    if s != rc.TRAVEL_SPEED))
check("passes at the motor speeds asked and the sweep's (toolhead at"
      " v / sqrt 2)", set(rc.SPEEDS) <= set(speeds)
      and set(speeds) <= set(rc.SPEEDS) | set(rc.sweep_speeds(rc.SPEEDS[-1])))
# A capture at a new speed or with new 1x terms follows SETTLE_S of passes
# at its speed; one at the same speed and 1x terms (a 2x to 8x probe or
# check) goes straight on (the sense offset follows 1x only)
settle_ok, short = True, 0
prev, last = 0, None
for moves_then, ones in printer.chip.settled:
    new = moves_then[prev:]
    prev = len(moves_then)
    run = [mv for mv in new if mv[2] not in (rc.TRAVEL_SPEED, rc.Z_SPEED)]
    if not run:
        settle_ok = False
        continue
    sp = run[-1][2]
    tsum = sum(math.hypot(b_[0] - a_[0], b_[1] - a_[1]) / s
               for a_, b_, s in run if s == sp)
    now = (sp, ones)
    if now == last:
        short += 1
    else:
        settle_ok &= tsum >= rc.SETTLE_S
    last = now
check("a capture at a new speed or with new 1x terms follows at least"
      " SETTLE_S of passes at its speed (%d without)" % (short,),
      settle_ok and short > 0)
check("all moves inside the axis limits less the edge",
      all(rc.EDGE <= p <= 260. - rc.EDGE for mv in moves for p in mv[1][:2]))
check("per motor a sweep line, a line per 1x speed (pass 1), a line per"
      " pass and speed (passes 2, 3) and a summary; then a closing line",
      len(g.said) == 2 * (1 + rc.KNOTS + 2 * len(rc.SPEEDS) + 1) + 1
      and "SAVE_CONFIG" in g.said[-1])

# The sense offset fixed (as the firmware runs once it has learned it):
# 1x per direction like the rest, one stage, no settling
def motion_s(printer):
    return sum(math.dist(a[:3], b[:3]) / sp
               for a, b, sp in printer.toolhead.moves)


learned_s = motion_s(printer)
printer, cal, meas = make()
for m in printer.motors.values():
    m.set_offset_cmd, m.offset_cmd = Cmd(m.offset_log), object()
    m.set_ripple(1, ((40., 50.), (40., 50.)))
g = GCmd()
cal(g)
fixed_s = motion_s(printer)
mx = printer.motors['stepper_x']
check("OFFSET (default, an offset learned): learned with 1x off, then"
      " fixed: %s" % (mx.offset_log,),
      mx.offset_log[:2] == [[3, 100, 120, 1], [3, 100, 120, 0]]
      and mx.sense_offset == (100, 120)
      and any("sense offset learned at 60 mm/s with 1x off" in line
              for line in g.said))
learn_ok = False
moves = printer.toolhead.moves
for i, (a_, b_, sp) in enumerate(moves):
    if abs(sp - rc.LEARN_SPEED / math.sqrt(2.)) < 1e-9:
        run = [mv for mv in moves[i:] if mv[2] == sp]
        learn_ok = sum(math.dist(x[:2], y[:2]) / sp
                       for x, y, _ in run[:len(run)]) >= rc.LEARN_S
        break
check("... over LEARN_S of passes at LEARN_SPEED", learn_ok)
opts = {o: v for (s_, o), v in printer.configfile.saved.items()
        if s_ == 'creator5_motor stepper_x'}
check("... and saved with the terms (sense_offset)",
      opts.get('sense_offset') == "100, 120")
fixed_s -= 2 * rc.LEARN_S
worst = 0.
for n in rc.XY_STEPPERS:
    m = printer.motors[n]
    for k in (1, 2, 4):
        for v in rc.SPEEDS:
            if measurable(k, v):
                for d in rc.DIRS:
                    worst = max(worst, rc.norm(phasor(n, m, k, v, d))
                                / rc.norm(phasor(n, start_m[n], k, v, d)))
check("offset fixed: 1x, 2x, 4x down to a tenth or less, each direction"
      " (worst %.2f)" % (worst,), worst <= 0.1)
check("offset fixed: 1x with the rest from the first pass",
      any(" pass 1, " in line and "1x fwd" in line and "2x fwd" in line
          for line in g.said))
check("offset fixed: no settling, %.0f s of moves against %.0f learned"
      % (fixed_s, learned_s), fixed_s < 0.5 * learned_s)
printer, cal, meas = make()
check("refused: OFFSET=1 on a firmware that can't fix the offset, nothing"
      " moved", raises(cal, GCmd(OFFSET='1')) and not printer.toolhead.moves)

# One pass from no terms on the (linear) plant: every step it tries is kept
# (a speed measured the first time steps from the value it ran, not from
# the one it was carrying)
printer, cal, meas = make()
g = GCmd(PASSES='1')
cal(g)
check("one pass: every step tried is kept",
      not any("not kept" in line for line in g.said)
      and any(" -> " in line for line in g.said))

# Nothing kept: every speed's term as it started (a speed not reached yet
# runs its own term, not the slower speed's: R9 copied 15 mm/s's 1x to
# every speed when no 1x step was kept)
printer, cal, meas = make()
start = {}
for n in rc.XY_STEPPERS:
    m = printer.motors[n]
    for k in (1, 2, 4):
        sched = [(v, (10. * k + i, -3. * i), (5. * k - i, 2. * i))
                 for i, v in enumerate(rc.SPEEDS)]
        m.set_ripple_schedule(k, sched)
        start[(n, k)] = [tuple(kn) for kn in m.knots[k - 1]]
keep = rc.KEEP
rc.KEEP = -1.
try:
    g = GCmd(SWEEP='0')
    cal(g)
finally:
    rc.KEEP = keep
diff = [(n, k, kn[0]) for (n, k) in start
        for kn, kn0 in zip(printer.motors[n].knots[k - 1], start[(n, k)])
        if tuple(kn) != kn0]
check("nothing kept: every term as it started, but where the harmonic is"
      " above the measurable range (carried) %s" % (diff,),
      all(not measurable(k, v) for _, k, v in diff))

# A failure part way: the terms go back to what was kept
printer, cal, meas = make()
mx = printer.motors['stepper_x']
mx.set_ripple(2, ((3., 4.), (3., 4.)))
printer.chip.fail_at = 2  # the cos probe of the first speed
check("a failed capture: an error", raises(cal, GCmd()))
check("... and the terms in use back to the start (2x 3, 4 at every speed)",
      all(kn[1:] == ((3., 4.), (3., 4.)) for kn in mx.knots[1])
      and all(kn[1:] == ((0., 0.), (0., 0.)) for kn in mx.knots[0]))

# Refusals
for what, setup, params in (
        ("not homed", lambda p: setattr(p.toolhead, 'homed', 'xy'), {}),
        ("a tool on the carriage",
         lambda p: setattr(p.toolchange, 'tool', 2), {}),
        ("stepper_z with stepper_x", None,
         {'STEPPER': 'stepper_x,stepper_z'}),
        ("stepper_z over max_z_velocity", None,
         {'STEPPER': 'stepper_z', 'SPEEDS': '5,25'}),
        ("stepper_z with SWEEP=1", None,
         {'STEPPER': 'stepper_z', 'SWEEP': '1'}),
        ("speeds not rising", None, {'SPEEDS': '100,50'}),
        ("7 speeds", None, {'SPEEDS': '10,20,30,40,50,60,70'}),
        ("a speed over the open-loop cap", None, {'SPEEDS': '50,300'}),
        ("a motor in hybrid mode",
         lambda p: setattr(p.motors['stepper_y'], 'mode', 'hybrid'), {}),
        ("no accelerometer", None, {'CHIP': 'adxl345'})):
    printer, cal, meas = make()
    if setup:
        setup(printer)
    check("refused: %s, nothing moved" % (what,),
          raises(cal, GCmd(**params)) and not printer.toolhead.moves)
printer, cal, meas = make('cartesian')
check("refused: not CoreXY", raises(cal, GCmd()))
printer, cal, meas = make()
printer.toolchange.tool = 2
g = GCmd(STEPPER='stepper_x', SPEEDS='60')
meas(g)
check("MEASURE with a tool on: reads, and says which tool",
      printer.toolhead.moves and g.said[0].startswith("T2 on the carriage")
      and len(g.said) == 3)
printer, cal, meas = make()
printer.toolhead.pos[2] = 150.
meas(GCmd(STEPPER='stepper_y', SPEEDS='120'))
check("a bed already lower stays (never raised)",
      all(mv[1][2] == 150. for mv in printer.toolhead.moves))

# ---- Z: the head parked, the bed moving ----
printer, cal, meas = make()
th = printer.toolhead
mz = printer.motors['stepper_z']


def z_level(v):
    return sum(level('stepper_z', mz, k, v) for k in rc.HARMONICS
               if k * v / Z_ROT * PP <= rc.FREQ_SHARE * FS)


zb = {v: z_level(v) for v in rc.Z_SPEEDS}
g = GCmd(STEPPER='stepper_z', Z='60')
cal(g)
za = {v: z_level(v) for v in rc.Z_SPEEDS}
check("Z: calibrated at Z_SPEEDS, the ripple down at each (%s)" % (
      ", ".join("%g: %.0f -> %.0f" % (v, zb[v], za[v])
                for v in rc.Z_SPEEDS),),
      all(za[v] < .5 * zb[v] for v in rc.Z_SPEEDS))
check("Z: a schedule by speed in Z's own terms, X/Y untouched",
      len(mz.knots[1]) == len(rc.Z_SPEEDS)
      and all(not printer.motors[n].knots[k]
              for n in rc.XY_STEPPERS for k in range(8)))
first_z = [i for i, mv in enumerate(th.moves) if mv[1][2] != mv[0][2]]
park = [i for i, mv in enumerate(th.moves)
        if (mv[1][0], mv[1][1]) == rc.Z_PARK]
check("Z: the bed lowered to Z= before the head moves, then parked at the"
      " corner %s" % (rc.Z_PARK,),
      th.moves[0][1][2] == 60. and th.moves[0][1][:2] == [130., 130.]
      and park and park[0] == 1)
check("Z: after parking only Z moves, the bed never above Z=",
      all(mv[1][:2] == list(rc.Z_PARK) for mv in th.moves[2:])
      and all(mv[1][2] >= 60. for mv in th.moves))
check("Z: within position_max less the edge",
      all(mv[1][2] <= 262. - rc.EDGE for mv in th.moves))
check("Z: every capture saw Z only",
      all(names == {'stepper_z'} for names, _, _ in printer.chip.seen))
printer, cal, meas = make()
g = GCmd(STEPPER='stepper_z', SPEEDS='2,10', X='20', Y='30')
meas(g)
check("Z MEASURE: X=/Y= park the head there, a line per speed",
      printer.toolhead.moves[1][1][:2] == [20., 30.] and len(g.said) == 3)
check("Z MEASURE at 10 mm/s: 150 Hz electrical, h4 the last under 640 Hz",
      "h4" in g.said[1] and "h5" not in g.said[1])

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
