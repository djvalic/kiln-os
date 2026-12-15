# Creator 5: MOTOR_RIPPLE_CALIBRATE and MOTOR_RIPPLE_MEASURE, the X, Y
# and Z motors' ripple correction measured with the toolhead's
# accelerometer
#
# Copyright (C) 2026  Hunter Laux
#
# This file may be distributed under the terms of the GNU GPLv3 license.
#
# Loaded by creator5_motor (no section of its own). Each motor is
# measured alone: a CoreXY motor with the toolhead along a diagonal (that
# turns one motor only), Z (STEPPER=stepper_z, on its own) with the head
# parked at the home corner (X=, Y=; the accelerometer feels the frame
# there) and the bed moving down and back from the lowered Z= (Z
# speeds: Z_SPEEDS, max_z_velocity, max_z_accel):
#
# - Measuring: short passes out and back at one motor speed. The motor's
#   electrical angle at every accelerometer sample comes from the toolhead's
#   move history (the trapq), so each harmonic k of it is taken as a phasor
#   (the samples against e^-jk angle, Hann windowed over whole electrical
#   turns of each pass at speed), per axis and direction, and averaged over
#   the passes: what is locked to the motor's angle adds up, the rest
#   averages away.
#   The noise level is the same at the half orders (k +- 0.5), where no
#   motor harmonic falls. The sense offset is fixed (creator5_motor fixes
#   it once learned and holds 1x back until then), so a capture follows a
#   term change at once; while it is still learned (sense_offset unset on
#   a firmware that can't fix it) a settling run at the same speed
#   (SETTLE_S) comes first, the learning moving when 1x changes.
# - Calibrating: per speed (SPEEDS, motor mm/s, low to high) and harmonic,
#   one capture with the terms in use and one each with every term's cos and
#   sin moved by PROBE_MRAD give each harmonic's phasors as a linear function
#   of its (cos, sin) per direction; the (cos, sin) that leaves the least
#   over all axes is tried (COUPLED harmonics: each direction's term probed
#   on its own, the pair that leaves the least over both directions, steps
#   the probes can't see left out), and kept only if a verify capture
#   shows its harmonic down by KEEP or more. A harmonic under 3 times its
#   noise, or one the probe doesn't move by twice it, is left as it is.
#   Every harmonic gets a schedule by speed (creator5_motor's ripple_N
#   lines); at a speed where a harmonic is above the measurable range it
#   carries the value from the slower speed. PASSES rounds of that (with
#   a learned offset, the first for 1x alone: see COUPLED); a capture
#   whose terms are those of one already taken is reused. With SWEEP=1,
#   1x runs at its own speeds, picked from a sweep before the passes
#   (pick_knots; off by default: on our printer it didn't beat SPEEDS,
#   stepglue.md section 12, R10). With a learned offset 1x runs over
#   PASSES_COUPLED moves, and its decisions take the scatter of those
#   moves as the noise, not the half orders.
# - Needs: X, Y and Z homed, the sense offset fixed (about 2 s of X/Y
#   moves after a start), no tool on the carriage for CALIBRATE (the
#   terms are the bare carriage's; MEASURE reads with one on too), the bed
#   lowered to Z= first (never raised), open loop. The terms stay in use;
#   SAVE_CONFIG keeps them.
#
# The coherent measurement (passes locked to the motor angle, phasors
# averaged, noise at the half orders) and keeping a change only for a clear
# gain follow justinh-rahb/u1-klipper's phase calibration (GPLv3) and
# OpenCreator's tuning notes; the code is our own (docs/borrowed.md,
# docs/creator5/stepglue.md section 12).
import logging
import math

STEPPERS = ('stepper_x', 'stepper_y', 'stepper_z')
XY_STEPPERS = ('stepper_x', 'stepper_y')   # without STEPPER=
# Each motor's path in toolhead x, y, z: CoreXY's stepper_x turns with
# x + y, stepper_y with x - y; Z with z. The motor's position is the dot
# product with it, the toolhead's speed the motor's over its length
DIRECTION = {'stepper_x': (1., 1., 0.), 'stepper_y': (1., -1., 0.),
             'stepper_z': (0., 0., 1.)}
SPEEDS = (15., 30., 60., 100., 150., 200.)  # motor mm/s
# Z: 15 electrical Hz per mm/s (8 mm / 2.4 per turn, 50 pole pairs), so
# low speeds; at 15 mm/s only 1x and 2x fit under FREQ_SHARE of 1600 Hz
Z_SPEEDS = (2., 3., 5., 7., 10., 15.)
HARMONICS = (1, 2, 3, 4, 5, 6, 7, 8)         # the firmware's terms
# Forward and reverse solved together: 1x comes from the current sense
# offset, learned over both directions' turns, so a term in one direction
# moves the other's 1x too (stepglue.md section 12, R6). Each direction's
# term is probed on its own and both directions' responses solved at once.
COUPLED = (1,)        # only while the offset is learned (sense_offset unset)
SWEPT = (1,)          # SWEEP=1: the harmonics given the sweep's speeds
# 1x and the rest pull on each other (moving 1x moved B's 2x by 4 times,
# R7): with more than one pass, the first solves the COUPLED harmonics
# alone, the others the rest with those held
MEASURED = (1, 2, 3, 4, 5, 6, 7, 8)          # MOTOR_RIPPLE_MEASURE
# Along the motor's path (DIRECTION's sign): the motor's position counting up,
# creator5_motor's forward (its terms are (forward, reverse) pairs)
DIRS = ('fwd', 'back')
FREQ_SHARE = 0.4      # of the sample rate: the highest frequency measured
PROBE_MRAD = 20.      # the cos and sin steps, the offset learned
# ... the offset fixed: twice the response (the learning cancelled about
# half), so half the step; a 20 mrad 1x probe at 60 mm/s shook the
# toolhead hard enough to make the probe pin chatter (stepglue.md 12)
PROBE_FIXED_MRAD = 10.
# ... and more below PROBE_FULL_V, as (PROBE_FULL_V / v)^2 up to
# PROBE_MAX_MRAD: the probe's acceleration goes as the frequency squared,
# so at 15 mm/s 10 mrad didn't move 1x past the noise (Y: "the probe
# doesn't move it" in every pass) while 40 there shakes less than 10 at
# 60 mm/s
PROBE_FULL_V = 60.
PROBE_MAX_MRAD = 40.


def probe_mrad(v, fixed):
    """The probe step (mrad) at motor speed v; fixed: the sense offset"""
    if not fixed:
        return PROBE_MRAD
    return min(PROBE_MAX_MRAD,
               max(PROBE_FIXED_MRAD,
                   PROBE_FIXED_MRAD * (PROBE_FULL_V / v) ** 2))
# OFFSET=1: the sense offset learned with 1x off, at one speed, then fixed
# (and saved with the terms: 1x is mostly the offset's error, so terms
# hold for the offset they were found with). Learned at the start of a run
# it froze 27 to 38 mA apart from run to run; the learning's time constant
# in moves is about 5 s (stepglue.md section 12)
LEARN_SPEED = 60.     # motor mm/s
Z_LEARN_SPEED = 10.
LEARN_S = 20.
MAX_MRAD = 300.       # creator5_motor's RIPPLE_MAX_MRAD
KEEP = 0.8            # a new term kept at this share of the level or less
SIGNAL = 3.           # times the noise: a harmonic worth correcting
PROBE_SEEN = 2.       # times the noise: a probe that moves it
PASSES = 3            # per direction and capture
# COUPLED harmonics: more passes, the noise from their scatter (SE_MOVES or
# more): at 15 and 30 mm/s 1x was 2 to 3 times the half orders' level and
# left alone, but the half orders there carry the belt teeth (order 0.403),
# not noise in 1x (stepglue.md section 12, the noise floor)
PASSES_COUPLED = 8
SE_MOVES = 6
# 1x's speeds from a sweep (SWEEP=1): SWEEP_POINTS from SWEEP_LOW to the
# top speed, then the ends and where 1x is largest, KNOT_RATIO apart
SWEEP_LOW = 10.
SWEEP_POINTS = 12
KNOTS = 6
KNOT_RATIO = 1.25
CRUISE_S = 0.5        # s at speed per pass, at least
CRUISE_TURNS = 10     # electrical turns at speed per pass, at least
SETTLE_S = 6.         # s of passes at speed before a capture whose 1x
                      # term differs from the last capture's (the speed
                      # or the term changed): the sense offset learning
                      # follows 1x (3 of its 2 s time constants); 2x to 8x
                      # terms leave the turn's mean voltage, so the
                      # offset, alone (stepglue.md section 4)
EDGE_S = 0.02         # s left out at each end of a pass at speed
HALF_TRAVEL = 75.     # mm along X and Y each way from the centre, at most
EDGE = 5.             # mm kept from the axis limits
BED_Z = 100.          # the bed lowered to at least this
TRAVEL_SPEED = 100.   # mm/s, moves between captures
Z_SPEED = 10.
Z_HALF_TRAVEL = 20.   # mm each way from the Z pass centre, at most
Z_PARK = (5., 5.)     # the head for Z: the home corner


def is_z(m):
    return m.stepper_name == 'stepper_z'


def path_len(m):
    return math.sqrt(sum(c * c for c in DIRECTION[m.stepper_name]))


def path_speed(m, v):
    """The toolhead's speed (mm/s) that turns motor m at v"""
    return v / path_len(m)


def clamp(c, lim=MAX_MRAD):
    """Within +-lim, to 0.1 mrad (the firmware's step, the config's form)"""
    return complex(round(max(-lim, min(lim, c.real)), 1),
                   round(max(-lim, min(lim, c.imag)), 1))


def interp_knots(knots, v):
    """A term at speed v from [(v, cos, sin)] as the firmware does it"""
    if v <= knots[0][0]:
        return complex(knots[0][1], knots[0][2])
    for (v0, c0, s0), (v1, c1, s1) in zip(knots, knots[1:]):
        if v <= v1:
            f = (v - v0) / (v1 - v0)
            return complex(c0 + f * (c1 - c0), s0 + f * (s1 - s0))
    return complex(knots[-1][1], knots[-1][2])


def term_at(motor, k, v, d):
    """Harmonic k's term in use at speed v in direction d (DIRS' index:
    0 forward, 1 reverse), cos + j sin"""
    knots = motor.knots[k - 1]
    if knots:
        return interp_knots([(kn[0],) + tuple(kn[1 + d]) for kn in knots], v)
    return complex(*motor.ripple[k - 1][d])


def phasors(acc, theta, orders, span):
    """Each order's phasor per axis over the samples given, theta covering
    SPAN (rad, whole turns) from theta[0]: 2 sum(w acc e^-j order theta) /
    sum(w) -> {order: [3 complex]}. w is a Hann window over the span: with
    plain whole turns, the up to a sample the ends miss them by leaks 0.1 %
    of each order into the others, as much as the small ones at 15 mm/s
    (h5, h6 next to h1, h2, h4)."""
    import numpy as np
    w = np.sin(np.pi * (theta - theta[0]) / span) ** 2
    a = acc - (acc * w[:, None]).sum(0) / w.sum()
    out = {}
    for o in orders:
        e = w * np.exp(-1j * o * theta)
        out[o] = list(2. * (a * e[:, None]).sum(0) / w.sum())
    return out


def solve(p0, pc, ps, a):
    """The (dcos, dsin) as dcos + j dsin that minimises
    |p0 + u dcos + w dsin|, u and w the responses to a cos and a sin step of
    a (lists of complex), or None"""
    u = [(x - y) / a for x, y in zip(pc, p0)]
    w = [(x - y) / a for x, y in zip(ps, p0)]

    def dot(x, y):
        return sum((xi.conjugate() * yi).real for xi, yi in zip(x, y))
    m11, m12, m22 = dot(u, u), dot(u, w), dot(w, w)
    det = m11 * m22 - m12 * m12
    if m11 <= 0. or m22 <= 0. or det <= 1e-9 * m11 * m22:
        return None
    b1, b2 = -dot(u, p0), -dot(w, p0)
    return complex((b1 * m22 - b2 * m12) / det, (m11 * b2 - m12 * b1) / det)


def solve_n(p0, probes, a, floor):
    """The real steps [dcos0, dsin0, dcos1, ...] that minimise |p0 + sum
    step_i r_i|, r_i = (probes[i] - p0) / a; directions of the step that
    move the phasors less than floor (mm/s^2) over a step of a are left
    out (the learned offset may take a mix of the terms back) -> (steps,
    kept directions), or (None, 0)"""
    import numpy as np
    p = np.array(p0)
    cols = [(np.array(q) - p) / a for q in probes]
    j = np.array([np.concatenate([c.real, c.imag]) for c in cols]).T
    b = -np.concatenate([p.real, p.imag])
    u, sv, vt = np.linalg.svd(j, full_matrices=False)
    keep = sv * a >= floor
    if not keep.any():
        return None, 0
    x = vt[keep].T @ ((u[:, keep].T @ b) / sv[keep])
    return [float(v) for v in x], int(keep.sum())


def norm(v):
    return math.sqrt(sum(abs(x) ** 2 for x in v))


def sweep_speeds(top):
    """SWEEP_POINTS speeds, SWEEP_LOW to TOP, evenly spaced in log speed
    (whole mm/s, TOP as given)"""
    r = (top / SWEEP_LOW) ** (1. / (SWEEP_POINTS - 1))
    return sorted(set(float(round(SWEEP_LOW * r ** i))
                      for i in range(SWEEP_POINTS - 1)) | {float(top)})


def pick_knots(level, n=KNOTS, ratio=KNOT_RATIO):
    """Speeds for a schedule from {speed: level}: the lowest and highest,
    then one at a time the speed furthest (in log speed) from those taken,
    weighed by its level to the 1/4 (a peak pulls a term towards it, but
    the range stays covered: the terms are interpolated between), at least
    RATIO apart, at most N, rising"""
    vs = sorted(level)
    out = [vs[0], vs[-1]] if len(vs) > 1 else list(vs)
    med = sorted(level.values())[len(vs) // 2] or 1.

    def score(v):
        gap = min(abs(math.log(v / w)) for w in out)
        if gap < math.log(ratio):
            return None
        return gap * (max(level[v], 1e-9) / med) ** 0.25
    while len(out) < n:
        cand = [(score(v), v) for v in vs if v not in out]
        cand = [(sc, v) for sc, v in cand if sc is not None]
        if not cand:
            break
        out.append(max(cand)[1])
    return sorted(out)


class Capture:
    """One capture's harmonic phasors and noise per direction"""
    def __init__(self, fe, fs):
        self.fe, self.fs = fe, fs
        self.p = {}       # (dir, k) -> [3 complex], mm/s^2 amplitude
        self.noise = {}   # (dir, k) -> mm/s^2, the half orders' level
        self.se = {}      # (dir, k) -> (mm/s^2, moves): the mean's scatter

    def measurable(self, d, k):
        return (d, k) in self.p

    def vec(self, d, k):
        """Harmonic k's phasors in direction d, per axis"""
        return self.p[(d, k)]

    def level(self, d, k):
        """mm/s^2 of harmonic k in direction d (over the axes)"""
        return norm(self.vec(d, k))

    def noise_level(self, d, k):
        return self.noise[(d, k)]

    def scatter(self, d, k):
        """The standard error of harmonic k's mean over the moves (mm/s^2),
        or None with fewer than SE_MOVES moves"""
        se, n = self.se.get((d, k), (0., 0))
        return se if n >= SE_MOVES else None

    def nm(self, d, k):
        """Displacement amplitude (nm) of harmonic k in direction d"""
        return self.to_nm(norm(self.p[(d, k)]), k)

    def noise_nm(self, d, k):
        """The noise floor under nm(d, k), in nm"""
        return self.to_nm(self.noise[(d, k)], k)

    def to_nm(self, a, k):
        return a / (2. * math.pi * k * self.fe) ** 2 * 1e6


def above_noise(r, n):
    """A reading r with noise n in it: the part that isn't noise (noise
    adds in power, a reading never comes out under it on average)"""
    return math.sqrt(max(0., r * r - n * n))


class RippleCalibrate:
    def __init__(self, config):
        self.printer = config.get_printer()
        pconfig = config.getsection('printer')
        self.kinematics = pconfig.get('kinematics', None, note_valid=False)
        self.max_z_v = pconfig.getfloat('max_z_velocity', None,
                                        note_valid=False)
        self.max_z_accel = pconfig.getfloat('max_z_accel', None,
                                            note_valid=False)
        self.printer.load_object(config, 'motion_report')
        self._caps = {}       # terms signature -> (Capture, passes, orders)
        self._settled = None  # the last capture's motor, speed and 1x terms
        self.tool = -1
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('MOTOR_RIPPLE_CALIBRATE', self.cmd_CALIBRATE,
                               desc=self.cmd_CALIBRATE_help)
        gcode.register_command('MOTOR_RIPPLE_MEASURE', self.cmd_MEASURE,
                               desc=self.cmd_MEASURE_help)

    cmd_CALIBRATE_help = ("Measure the X/Y (or STEPPER=stepper_z) motors'"
                          " ripple correction with the accelerometer"
                          " (STEPPER= SPEEDS= PASSES= CHIP= Z= X= Y=);"
                          " SAVE_CONFIG keeps it")
    cmd_MEASURE_help = ("Measure the X/Y (or STEPPER=stepper_z) motors'"
                        " ripple, harmonics 1-8 per direction in nm, each"
                        " with its noise floor (STEPPER= SPEEDS= LENGTH="
                        " SETTLE= CHIP= Z= X= Y=)")

    # ---- checks ----

    def _motors(self, gcmd, need_terms):
        names = gcmd.get('STEPPER', None)
        names = XY_STEPPERS if names is None else tuple(
            n.strip() for n in names.split(',') if n.strip())
        motors = []
        for name in names:
            if name not in STEPPERS:
                raise gcmd.error("STEPPER: %s, not one of %s"
                                 % (name, ", ".join(STEPPERS)))
            m = self.printer.lookup_object('creator5_motor ' + name, None)
            if m is None:
                raise gcmd.error("%s: no creator5_motor" % (name,))
            if need_terms:
                if m.ripple_cmd is None or m.knot_cmd is None:
                    raise gcmd.error("%s: no ripple correction in this"
                                     " firmware" % (name,))
                if m.mode != 'open_loop':
                    raise gcmd.error("%s: the ripple correction is open"
                                     " loop only (mode %s)" % (name, m.mode))
            motors.append(m)
        if any(is_z(m) for m in motors) and len(motors) > 1:
            raise gcmd.error("STEPPER: stepper_z is measured on its own")
        return motors

    def _speeds(self, gcmd, motors):
        text = gcmd.get('SPEEDS', None)
        try:
            default = Z_SPEEDS if is_z(motors[0]) else SPEEDS
            speeds = default if text is None else tuple(
                float(v) for v in text.split(','))
        except ValueError:
            raise gcmd.error("SPEEDS: motor mm/s, comma separated")
        if not speeds or any(b <= a for a, b in zip(speeds, speeds[1:])) \
                or speeds[0] <= 0. or len(speeds) > 6:
            raise gcmd.error("SPEEDS: 1 to 6 speeds above 0, rising")
        toolhead = self.printer.lookup_object('toolhead')
        max_v = toolhead.get_max_velocity()[0]
        if is_z(motors[0]) and self.max_z_v is not None:
            max_v = min(max_v, self.max_z_v)
        for m in motors:
            try:
                m.knot_args([(v, (0., 0.), (0., 0.)) for v in speeds])
            except ValueError as e:
                raise gcmd.error("SPEEDS: %s" % (e,))
            # the toolhead runs the diagonal at v / sqrt(2), Z at v
            cap = m.speed_cap(m.run_current) * m.speed_factor
            for v in speeds:
                if v > cap:
                    raise gcmd.error(
                        "SPEEDS: %.0f mm/s is above %s's open-loop cap"
                        " (%.0f mm/s)" % (v, m.stepper_name, cap))
                # limited_corexy holds each X/Y motor to max_velocity
                per_motor = (self.kinematics == 'limited_corexy'
                             and not is_z(m))
                need = v if per_motor else path_speed(m, v)
                if need > max_v:
                    raise gcmd.error(
                        "SPEEDS: %.0f mm/s needs %s at %.0f"
                        " mm/s, above %s %.0f"
                        % (v, "the motor" if per_motor else "the toolhead",
                           need, "max_z_velocity" if is_z(m)
                           else "max_velocity", max_v))
        return speeds

    def _check_ready(self, gcmd, tool_ok):
        if self.kinematics not in ('corexy', 'limited_corexy'):
            raise gcmd.error("The ripple measurement needs CoreXY"
                             " kinematics (%s)" % (self.kinematics,))
        toolhead = self.printer.lookup_object('toolhead')
        status = toolhead.get_status(self.printer.get_reactor().monotonic())
        if not all(a in status['homed_axes'] for a in 'xyz'):
            raise gcmd.error("Home X, Y and Z first")
        tc = self.printer.lookup_object('creator5_toolchange', None)
        tool = -1 if tc is None else tc.tool_number()
        if tool != -1 and not tool_ok:
            raise gcmd.error("Dock the tool first: the terms are for"
                             " the bare carriage")
        return status, tool

    def _setup(self, gcmd, need_terms):
        self._caps, self._settled = {}, None
        motors = self._motors(gcmd, need_terms)
        speeds = self._speeds(gcmd, motors)
        # MEASURE reads with a tool on too (the extra mass; the terms
        # are the bare carriage's, CALIBRATE refuses one)
        status, self.tool = self._check_ready(gcmd, not need_terms)
        chip_name = gcmd.get('CHIP', 'lis2dw')
        chip = self.printer.lookup_object(chip_name, None)
        if chip is None or not hasattr(chip, 'start_internal_client'):
            raise gcmd.error("CHIP: no accelerometer '%s'" % (chip_name,))
        mr = self.printer.lookup_object('motion_report', None)
        dq = getattr(mr, 'dtrapqs', {}).get('toolhead')
        if dq is None:
            raise gcmd.error("No toolhead move history (motion_report)")
        # numpy's first import holds the host for about a second (MIPS):
        # never while a move runs, or the MCU's timers fall behind (a
        # 'Timer too close' shutdown with the bed still moving)
        self.printer.lookup_object('toolhead').wait_moves()
        try:
            import numpy  # noqa: F401
        except ImportError:
            raise gcmd.error("The ripple measurement needs numpy")
        lo, hi = status['axis_minimum'], status['axis_maximum']
        zmode = is_z(motors[0])
        z = gcmd.get_float('Z', BED_Z, minval=lo[2], maxval=hi[2])
        if zmode:
            # the head parked; the bed from Z= down and back, never above
            cx = gcmd.get_float('X', Z_PARK[0], minval=lo[0], maxval=hi[0])
            cy = gcmd.get_float('Y', Z_PARK[1], minval=lo[1], maxval=hi[1])
            h = min(Z_HALF_TRAVEL, (hi[2] - EDGE - z) / 2.)
            if h < 5.:
                raise gcmd.error("Z: too close to position_max for the"
                                 " moves (%.0f mm)" % (h,))
            centre = (cx, cy, z + h)
        else:
            cx = gcmd.get_float('X', (lo[0] + hi[0]) / 2.)
            cy = gcmd.get_float('Y', (lo[1] + hi[1]) / 2.)
            h = min(HALF_TRAVEL, cx - lo[0] - EDGE, hi[0] - EDGE - cx,
                    cy - lo[1] - EDGE, hi[1] - EDGE - cy)
            if h < 20.:
                raise gcmd.error("X/Y: too close to the axis limits for the"
                                 " moves (%.0f mm)" % (h,))
            centre = (cx, cy, None)
        toolhead = self.printer.lookup_object('toolhead')
        # the bed down first (Z up), never raised
        if toolhead.get_position()[2] < z:
            toolhead.manual_move([None, None, z], Z_SPEED)
            toolhead.wait_moves()
        if zmode:
            toolhead.manual_move([cx, cy, None], TRAVEL_SPEED)
            toolhead.wait_moves()
        return motors, speeds, chip, dq, (centre, h)

    # ---- moves and captures ----

    def _pass_ends(self, m, v, path):
        """The two ends of a pass at motor speed v, on the motor's path
        around the centre ([x, y, z], None: that axis stays)"""
        toolhead = self.printer.lookup_object('toolhead')
        centre, h = path
        dirn = DIRECTION[m.stepper_name]
        u = path_speed(m, v)                  # toolhead speed
        accel = toolhead.get_max_velocity()[1]
        if is_z(m) and self.max_z_accel is not None:
            accel = min(accel, self.max_z_accel)
        fe = m.ripple_hz(v)
        cruise = max(CRUISE_S, CRUISE_TURNS / fe) + 2. * EDGE_S
        # toolhead mm along the path, per axis
        half = (u * u / accel + u * cruise) / path_len(m) / 2.
        half = min(half, h)
        ends = []
        for sgn in (-1., 1.):
            ends.append([None if c is None or (d == 0. and is_z(m))
                         else c + sgn * half * d
                         for c, d in zip(centre, dirn)])
        return ends[0], ends[1]

    @staticmethod
    def _dist(p0, p1):
        return math.sqrt(sum((b - a) ** 2 for a, b in zip(p0, p1)
                             if a is not None and b is not None))

    def _terms_sig(self, m, v, ks):
        return (m.stepper_name, v) + tuple(
            term_at(m, k, v, d) for k in ks for d in range(len(DIRS)))

    def _capture(self, chip, dq, m, v, path, orders, passes=PASSES,
                 reuse=False, settle=None):
        """Phasors of ORDERS for motor m at v (mm/s) over PASSES passes
        each way: Capture. REUSE: a capture already taken with the same
        terms in use at v (and as many passes) serves again"""
        key = self._terms_sig(m, v, HARMONICS)
        if reuse and key in self._caps:
            cap, n, ks = self._caps[key]
            if n >= passes and set(orders) <= set(ks):
                logging.info("MOTOR_RIPPLE capture %s %.0f mm/s: reused",
                             m.stepper_name, v)
                return cap
        import numpy as np
        reactor = self.printer.get_reactor()
        t0 = reactor.monotonic()
        toolhead = self.printer.lookup_object('toolhead')
        p0, p1 = self._pass_ends(m, v, path)
        u = path_speed(m, v)
        toolhead.manual_move(p0, TRAVEL_SPEED)
        pass_s = self._dist(p0, p1) / u
        sig1 = self._terms_sig(m, v, (1,))
        if settle is None:
            # a fixed sense offset doesn't follow the terms: no settling
            settle = (SETTLE_S if sig1 != self._settled
                      and m.sense_offset is None else 0.)
        self._settled = sig1
        for _ in range(int(math.ceil(settle / (2. * pass_s)))):
            toolhead.manual_move(p1, u)
            toolhead.manual_move(p0, u)
        toolhead.wait_moves()
        aclient = chip.start_internal_client()
        start = toolhead.get_last_move_time()
        for _ in range(passes):
            toolhead.manual_move(p1, u)
            toolhead.manual_move(p0, u)
        aclient.finish_measurements()
        end = toolhead.get_last_move_time()
        if not aclient.has_valid_samples():
            raise self.printer.command_error(
                "Ripple measurement: no accelerometer data")
        s = np.array([tuple(x) for x in aclient.get_samples()])
        t, acc = s[:, 0], s[:, 1:4]
        fs = 1. / np.median(np.diff(t))
        fe = m.ripple_hz(v)
        cap = Capture(fe, fs)
        moves, _ = dq.extract_trapq(start, end)
        dx, dy, dz = DIRECTION[m.stepper_name]
        scale = 2. * math.pi * m.pole_pairs / m.travel_per_rev
        # half orders too: the noise level
        all_orders = sorted(set(o for k in orders
                                for o in (k - .5, k, k + .5)))
        sums = {}
        for mv in moves:
            along = mv.x_r * dx + mv.y_r * dy + mv.z_r * dz
            if (mv.accel != 0. or abs(along) < .5
                    or abs(mv.start_v - u) > .01 * u
                    or mv.move_t < 2. * EDGE_S):
                continue
            d = DIRS[0] if along > 0 else DIRS[1]
            sel = ((t > mv.print_time + EDGE_S)
                   & (t < mv.print_time + mv.move_t - EDGE_S))
            ts = t[sel]
            if len(ts) < 16:
                continue
            dist = mv.start_v * (ts - mv.print_time)
            x = mv.start_x + mv.x_r * dist
            y = mv.start_y + mv.y_r * dist
            z = mv.start_z + mv.z_r * dist
            theta = scale * (x * dx + y * dy + z * dz)
            # whole turns, an even count (the half orders fit too)
            turns = int(abs(theta[-1] - theta[0]) / (2. * math.pi))
            turns -= turns % 2
            if turns < 2:
                continue
            span = turns * 2. * math.pi
            keep = abs(theta - theta[0]) < span
            ph = phasors(acc[sel][keep], theta[keep], all_orders,
                         span if theta[-1] > theta[0] else -span)
            for o, vecs in ph.items():
                acc_sum = sums.setdefault((d, o), [[0j] * 3, 0, []])
                acc_sum[0] = [a + b for a, b in zip(acc_sum[0], vecs)]
                acc_sum[1] += 1
                acc_sum[2].append(vecs)
        for k in orders:
            if k * fe > FREQ_SHARE * fs:
                continue
            for d in DIRS:
                if (d, k) not in sums:
                    continue
                vec, n, each = sums[(d, k)]
                mean = [x / n for x in vec]
                cap.p[(d, k)] = mean
                if n >= 2:
                    var = sum(abs(x - mu) ** 2 for v_ in each
                              for x, mu in zip(v_, mean)) / (n - 1)
                    cap.se[(d, k)] = (math.sqrt(var / n), n)
                nz = [norm([x / sums[(d, o)][1] for x in sums[(d, o)][0]])
                      for o in (k - .5, k + .5) if (d, o) in sums]
                cap.noise[(d, k)] = sum(nz) / len(nz) if nz else 0.
        self._caps[key] = (cap, passes, tuple(orders))
        logging.info("MOTOR_RIPPLE capture %s %.0f mm/s: settle %.0f s,"
                     " %d passes, %.1f s", m.stepper_name, v, settle,
                     passes, reactor.monotonic() - t0)
        return cap

    # ---- MOTOR_RIPPLE_MEASURE ----

    def cmd_MEASURE(self, gcmd):
        # LENGTH times the passes: the noise floor falls with its square
        # root (4 halves it)
        length = gcmd.get_int('LENGTH', 1, minval=1, maxval=8)
        # SETTLE=: s of passes before every capture (default: SETTLE_S at
        # each speed)
        settle = gcmd.get_float('SETTLE', None, minval=0., maxval=30.)
        motors, speeds, chip, dq, path = self._setup(gcmd, False)
        if self.tool != -1:
            gcmd.respond_info("T%d on the carriage (the terms in use are"
                              " the bare carriage's)" % (self.tool,))
        for m in motors:
            total, floor, clean = {}, {}, {}
            for v in speeds:
                cap = self._capture(chip, dq, m, v, path, MEASURED,
                                    PASSES * length, settle=settle)
                parts = []
                for d in DIRS:
                    hs = []
                    for k in MEASURED:
                        if (d, k) in cap.p:
                            r, n = cap.nm(d, k), cap.noise_nm(d, k)
                            hs.append("h%d %.0f/%.0f" % (k, r, n))
                            total[k] = total.get(k, 0.) + r
                            floor[k] = floor.get(k, 0.) + n
                            clean[k] = clean.get(k, 0.) + above_noise(r, n)
                    parts.append("%s %s" % (d, " ".join(hs)))
                gcmd.respond_info("%s %.0f mm/s (nm, reading/noise): %s" % (
                    m.stepper_name, v, " | ".join(parts)))

            def line(t):
                return "%s; h2-h8 %.0f" % (
                    " ".join("h%d %.0f" % (k, t[k]) for k in sorted(t)),
                    sum(x for k, x in t.items() if k >= 2))
            gcmd.respond_info(
                "%s summed over speeds and directions (nm): %s\n"
                "  noise floor: %s\n  above the noise: %s"
                % (m.stepper_name, line(total), line(floor), line(clean)))

    # ---- MOTOR_RIPPLE_CALIBRATE ----

    def cmd_CALIBRATE(self, gcmd):
        passes = gcmd.get_int('PASSES', 3, minval=1, maxval=4)
        sweep = gcmd.get_int('SWEEP', 0, minval=0, maxval=1)
        # (checked before anything moves)
        motors = self._motors(gcmd, True)
        if sweep and is_z(motors[0]):
            raise gcmd.error("SWEEP: X/Y only")
        # OFFSET=1 (the default while an offset is learned and the
        # firmware can fix it): learn it with 1x off and fix it; 1x starts
        # from zero
        offset = gcmd.get_int(
            'OFFSET', int(any(m.sense_offset is None
                              and m.set_offset_cmd is not None
                              for m in motors)),
            minval=0, maxval=1)
        if offset:
            for m in motors:
                if m.set_offset_cmd is None or m.offset_cmd is None:
                    raise gcmd.error("%s: the firmware can't fix the sense"
                                     " offset" % (m.stepper_name,))
        motors, speeds, chip, dq, path = self._setup(gcmd, True)
        configfile = self.printer.lookup_object('configfile')
        for m in motors:
            if offset:
                self._learn_offset(gcmd, m, path)
            spd = {k: list(speeds) for k in HARMONICS}
            if sweep and speeds[-1] > SWEEP_LOW:
                knots = self._sweep(gcmd, chip, dq, m, speeds[-1], path)
                for k in SWEPT:
                    spd[k] = knots
            self._calibrate(gcmd, chip, dq, m, spd, passes, path)
            for option, value in sorted(m.ripple_options().items()):
                configfile.set('creator5_motor ' + m.stepper_name, option,
                               value)
        gcmd.respond_info("MOTOR_RIPPLE_CALIBRATE: done, the terms are in"
                          " use; SAVE_CONFIG keeps them")

    def _learn_offset(self, gcmd, m, path):
        """m's sense offset learned with 1x off over LEARN_S at
        LEARN_SPEED, then fixed"""
        m.set_ripple(1, ((0., 0.), (0., 0.)))
        a, b, _ = m.read_offset()
        m.set_offset(a, b, True)
        toolhead = self.printer.lookup_object('toolhead')
        speed = Z_LEARN_SPEED if is_z(m) else LEARN_SPEED
        p0, p1 = self._pass_ends(m, speed, path)
        u = path_speed(m, speed)
        toolhead.manual_move(p0, TRAVEL_SPEED)
        pass_s = self._dist(p0, p1) / u
        for _ in range(int(math.ceil(LEARN_S / (2. * pass_s)))):
            toolhead.manual_move(p1, u)
            toolhead.manual_move(p0, u)
        toolhead.wait_moves()
        a2, b2, _ = m.read_offset()
        m.set_offset(a2, b2, False)
        self._settled = None
        line = ("%s sense offset learned at %.0f mm/s with 1x off: %+d /"
                " %+d mA (from %+d / %+d), fixed" % (
                    m.stepper_name, speed, a2, b2, a, b))
        gcmd.respond_info(line)
        logging.info("MOTOR_RIPPLE_CALIBRATE %s", line)

    def _sweep(self, gcmd, chip, dq, m, top, path):
        """1x over SWEEP_POINTS speeds from SWEEP_LOW to TOP: the speeds
        for the COUPLED harmonics' terms (pick_knots)"""
        vs = sweep_speeds(top)
        level = {}
        for v in vs:
            cap = self._capture(chip, dq, m, v, path, SWEPT)
            level[v] = sum(cap.nm(d, k) for d in DIRS for k in SWEPT
                           if cap.measurable(d, k))
        knots = pick_knots(level)
        line = "%s sweep (nm, %s): %s; terms at %s mm/s" % (
            m.stepper_name, "+".join("%dx" % k for k in SWEPT),
            " ".join("%g: %.0f" % (v, level[v]) for v in vs),
            ", ".join("%g" % v for v in knots))
        gcmd.respond_info(line)
        logging.info("MOTOR_RIPPLE_CALIBRATE %s", line)
        return knots

    def _calibrate(self, gcmd, chip, dq, m, spd, passes, path):
        """Each harmonic and direction on its own (COUPLED harmonics: both
        directions' terms solved together): at speed a direction sees only
        its own terms (the firmware blends the two only below a few Hz),
        so one probe of both serves both"""
        name = m.stepper_name
        nd = len(DIRS)
        # With the sense offset fixed, 1x's directions are apart and 1x no
        # longer moves the rest through it: one stage, every harmonic
        coupled = COUPLED if m.sense_offset is None else ()
        # units (k, d), d a DIRS index; groups: units solved together
        units = [(k, d) for k in HARMONICS for d in range(nd)]
        groups = [tuple((k, d) for d in range(nd)) if k in coupled
                  else ((k, d),) for k in HARMONICS
                  for d in ((None,) if k in coupled else range(nd))]
        # Start from what is in use: terms[u][v], cos + j sin, at each
        # harmonic's own speeds spd[k]
        terms = {u: {v: term_at(m, u[0], v, u[1]) for v in spd[u[0]]}
                 for u in units}
        measurable = {u: set() for u in units}
        # speeds each unit's base capture ran at: only those can carry (a
        # speed not reached yet runs its own term, the one it started with)
        visited = {u: set() for u in units}

        def gdirs(g):
            return [DIRS[u[1]] for u in g]

        def meas(b, g):
            return all(b.measurable(dn, g[0][0]) for dn in gdirs(g))

        def vec(b, g):
            return [x for dn in gdirs(g) for x in b.vec(dn, g[0][0])]

        def carried(u, tu):
            """tu at each speed; a speed u was captured at but isn't
            measurable at (above the measurable range) carries the slower
            speed's value"""
            out, last = [], None
            for v in spd[u[0]]:
                c = tu[v]
                if (v in visited[u] and v not in measurable[u]
                        and last is not None and measurable[u]):
                    c = last
                out.append(c)
                last = c
            return out

        def apply(t):
            for k in HARMONICS:
                fwd = carried((k, 0), t[(k, 0)])
                rev = carried((k, 1), t[(k, 1)])
                m.set_ripple_schedule(k, [
                    (v, (f.real, f.imag), (r.real, r.imag))
                    for v, f, r in zip(spd[k], fwd, rev)])

        def with_step(v, steps):
            t = {u: dict(terms[u]) for u in units}
            for u, step in steps:
                t[u][v] = clamp(terms[u][v] + step)
            return t

        def label(g):
            k = g[0][0]
            return "%dx" % (k,) if len(g) > 1 else "%dx %s" % (
                k, DIRS[g[0][1]])

        fixed = m.sense_offset is not None
        try:
            for p in range(1, passes + 1):
                pstage = [g for g in groups if passes == 1 or not coupled
                          or (g[0][0] in coupled) == (p == 1)]
                for v in sorted(set(v for g in pstage
                                    for v in spd[g[0][0]])):
                    stage = [g for g in pstage if v in spd[g[0][0]]]
                    a = probe_mrad(v, fixed)
                    npass = (PASSES_COUPLED if any(
                        g[0][0] in coupled for g in stage) else PASSES)
                    apply(terms)
                    b0 = self._capture(chip, dq, m, v, path, HARMONICS,
                                       npass, reuse=True)
                    gs = [g for g in stage if meas(b0, g)]
                    for g in stage:
                        for u in g:
                            visited[u].add(v)
                    for g in gs:
                        for u in g:
                            measurable[u].add(v)

                    def lvl(b, g):
                        return norm(vec(b, g))

                    def nz(g):
                        """The noise in group g's level: its scatter over
                        the moves when there are enough, the half orders'
                        level otherwise"""
                        k = g[0][0]
                        se = [b0.scatter(dn, k) for dn in gdirs(g)]  # noqa: B023
                        if all(x is not None for x in se):
                            return math.sqrt(sum(x * x for x in se))
                        return math.sqrt(sum(b0.noise_level(dn, k) ** 2  # noqa: B023
                                             for dn in gdirs(g)))
                    worth = [g for g in gs if lvl(b0, g) >= SIGNAL * nz(g)]
                    notes = ["%s %.0f (noise %.0f)" % (label(g), lvl(b0, g),
                                                       nz(g))
                             for g in gs if g not in worth]
                    tried = []
                    cand = {u: dict(terms[u]) for u in units}
                    # Probe rounds: round i steps each group's i-th unit
                    # (cos, then sin); a group's other units stay put
                    probes = {}
                    for i in range(max([len(g) for g in worth] or [0])):
                        rg = [g for g in worth if len(g) > i]
                        ks = sorted(set(g[0][0] for g in rg))
                        for s_ in (a, 1j * a):
                            apply(with_step(v, [(g[i], s_) for g in rg]))
                            b = self._capture(chip, dq, m, v, path, ks,
                                              npass)
                            for g in rg:
                                probes.setdefault(g, []).append(b)
                    for g in worth:
                        bs = probes[g]
                        if not all(meas(b, g) for b in bs):
                            notes.append("%s: lost in a probe" % (label(g),))
                            continue
                        p0 = vec(b0, g)
                        moved = max(norm([x - y for x, y in
                                          zip(vec(b, g), p0)]) for b in bs)
                        if moved < PROBE_SEEN * nz(g):
                            notes.append("%s %.0f: the probe doesn't move"
                                         " it" % (label(g), lvl(b0, g)))
                            continue
                        if len(g) == 1:
                            step = solve(p0, vec(bs[0], g), vec(bs[1], g), a)
                            steps = None if step is None else [step]
                        else:
                            x, _ = solve_n(p0, [vec(b, g) for b in bs], a,
                                           PROBE_SEEN * nz(g))
                            steps = None if x is None else [
                                complex(x[2 * i], x[2 * i + 1])
                                for i in range(len(g))]
                        if steps is None:
                            notes.append("%s %.0f: no solution"
                                         % (label(g), lvl(b0, g)))
                            continue
                        for u, step in zip(g, steps):
                            cand[u][v] = clamp(terms[u][v] + step)
                        tried.append(g)
                    if tried:
                        apply(cand)
                        # every harmonic: the next pass's base, if kept
                        bv = self._capture(chip, dq, m, v, path, HARMONICS,
                                           npass)
                        for g in tried:
                            after = (lvl(bv, g) if meas(bv, g)
                                     else float('inf'))
                            kept = after <= KEEP * lvl(b0, g)
                            if kept:
                                for u in g:
                                    terms[u][v] = cand[u][v]
                            notes.append("%s %.0f -> %.0f%s" % (
                                label(g), lvl(b0, g), after,
                                "" if kept else " (not kept)"))
                    apply(terms)
                    line = "%s pass %d, %.0f mm/s: %s" % (
                        name, p, v, ", ".join(notes) or "nothing to do")
                    gcmd.respond_info(line)
                    logging.info("MOTOR_RIPPLE_CALIBRATE %s", line)
        except Exception:
            # back to the terms kept so far (the firmware may be gone)
            try:
                apply(terms)
            except Exception:
                logging.exception("MOTOR_RIPPLE_CALIBRATE: restoring %s",
                                  name)
            raise
        gcmd.respond_info("%s ripple (mrad electrical, cos, sin, forward /"
                          " reverse): %s" % (name, m.ripple_text()))


def load_config(config):
    return RippleCalibrate(config)
