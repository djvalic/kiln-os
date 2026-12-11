# Creator 5: MOTOR_RIPPLE_CALIBRATE and MOTOR_RIPPLE_MEASURE, the X/Y
# motors' ripple correction measured with the toolhead's accelerometer
#
# Copyright (C) 2026  Hunter Laux
#
# This file may be distributed under the terms of the GNU GPLv3 license.
#
# Loaded by creator5_motor (no section of its own). Each CoreXY motor is
# measured alone (the toolhead along a diagonal turns one motor only):
#
# - Measuring: short passes out and back at one motor speed. The motor's
#   electrical angle at every accelerometer sample comes from the toolhead's
#   move history (the trapq), so each harmonic k of it is taken as a phasor
#   (the samples against e^-jk angle, Hann windowed over whole electrical
#   turns of each pass at speed), per axis and direction, and averaged over the passes:
#   what is locked to the motor's angle adds up, the rest averages away.
#   The noise level is the same at the half orders (k +- 0.5), where no
#   motor harmonic falls. Before each capture a settling run at the same
#   speed (SETTLE_S): the sense offset learning moves when a term changes.
# - Calibrating: per speed (SPEEDS, motor mm/s, low to high) and harmonic,
#   one capture with the terms in use and one each with every term's cos and
#   sin moved by PROBE_MRAD give each harmonic's phasors as a linear function
#   of its (cos, sin); the (cos, sin) that leaves the least over both
#   directions and all axes is tried, and kept only if a verify capture
#   shows its harmonic down by KEEP or more. A harmonic under 3 times its
#   noise, or one the probe doesn't move by twice it, is left as it is.
#   Every harmonic gets a schedule by speed (creator5_motor's ripple_N
#   lines); at a speed where a harmonic is above the measurable range it
#   carries the value from the slower speed. PASSES rounds of that (the
#   first, with more than one, for 1x alone: see JOINT).
# - Needs: X, Y and Z homed, no tool on the carriage (the measurement is of
#   the bare carriage), the bed lowered to Z= first (never raised), open
#   loop. The terms stay in use; SAVE_CONFIG keeps them.
#
# The coherent measurement (passes locked to the motor angle, phasors
# averaged, noise at the half orders) and keeping a change only for a clear
# gain follow justinh-rahb/u1-klipper's phase calibration (GPLv3) and
# OpenCreator's tuning notes; the code is our own (docs/borrowed.md,
# docs/creator5/stepglue.md section 12).
import logging
import math

STEPPERS = ('stepper_x', 'stepper_y')
# CoreXY: stepper_x turns with x + y, stepper_y with x - y
DIAGONAL = {'stepper_x': (1., 1.), 'stepper_y': (1., -1.)}
SPEEDS = (15., 30., 60., 100., 150., 200.)  # motor mm/s
HARMONICS = (1, 2, 3, 4, 5, 6, 7, 8)         # the firmware's terms
# One term for both directions: 1x comes from the current sense offset,
# learned over both directions' turns, so a term in one direction moves
# the other's 1x too (stepglue.md section 12, R6)
JOINT = (1,)
# 1x and the rest pull on each other (moving 1x moved B's 2x by 4 times,
# R7): with more than one pass, the first solves the JOINT harmonics alone,
# the others the rest with those held
MEASURED = (1, 2, 3, 4, 5, 6, 7, 8)          # MOTOR_RIPPLE_MEASURE
# Along the diagonal (DIAGONAL's sign): the motor's position counting up,
# creator5_motor's forward (its terms are (forward, reverse) pairs)
DIRS = ('fwd', 'back')
FREQ_SHARE = 0.4      # of the sample rate: the highest frequency measured
PROBE_MRAD = 20.      # the cos and sin steps
MAX_MRAD = 300.       # creator5_motor's RIPPLE_MAX_MRAD
KEEP = 0.8            # a new term kept at this share of the level or less
SIGNAL = 3.           # times the noise: a harmonic worth correcting
PROBE_SEEN = 2.       # times the noise: a probe that moves it
PASSES = 3            # per direction and capture
CRUISE_S = 0.5        # s at speed per pass, at least
CRUISE_TURNS = 10     # electrical turns at speed per pass, at least
SETTLE_S = 6.         # s of passes at speed before each capture
EDGE_S = 0.02         # s left out at each end of a pass at speed
HALF_TRAVEL = 75.     # mm along X and Y each way from the centre, at most
EDGE = 5.             # mm kept from the axis limits
BED_Z = 100.          # the bed lowered to at least this
TRAVEL_SPEED = 100.   # mm/s, moves between captures
Z_SPEED = 10.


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


def norm(v):
    return math.sqrt(sum(abs(x) ** 2 for x in v))


class Capture:
    """One capture's harmonic phasors and noise per direction"""
    def __init__(self, fe, fs):
        self.fe, self.fs = fe, fs
        self.p = {}       # (dir, k) -> [3 complex], mm/s^2 amplitude
        self.noise = {}   # (dir, k) -> mm/s^2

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

    def nm(self, d, k):
        """Displacement amplitude (nm) of harmonic k in direction d"""
        return norm(self.p[(d, k)]) / (2. * math.pi * k * self.fe) ** 2 * 1e6


class RippleCalibrate:
    def __init__(self, config):
        self.printer = config.get_printer()
        pconfig = config.getsection('printer')
        self.kinematics = pconfig.get('kinematics', None, note_valid=False)
        self.printer.load_object(config, 'motion_report')
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('MOTOR_RIPPLE_CALIBRATE', self.cmd_CALIBRATE,
                               desc=self.cmd_CALIBRATE_help)
        gcode.register_command('MOTOR_RIPPLE_MEASURE', self.cmd_MEASURE,
                               desc=self.cmd_MEASURE_help)

    cmd_CALIBRATE_help = ("Measure the X/Y motors' ripple correction with"
                          " the accelerometer (STEPPER= SPEEDS= PASSES="
                          " CHIP= Z=); SAVE_CONFIG keeps it")
    cmd_MEASURE_help = ("Measure the X/Y motors' ripple, harmonics 1-8 per"
                        " direction in nm (STEPPER= SPEEDS= CHIP= Z=)")

    # ---- checks ----

    def _motors(self, gcmd, need_terms):
        names = gcmd.get('STEPPER', None)
        names = STEPPERS if names is None else tuple(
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
        return motors

    def _speeds(self, gcmd, motors):
        text = gcmd.get('SPEEDS', None)
        try:
            speeds = SPEEDS if text is None else tuple(
                float(v) for v in text.split(','))
        except ValueError:
            raise gcmd.error("SPEEDS: motor mm/s, comma separated")
        if not speeds or any(b <= a for a, b in zip(speeds, speeds[1:])) \
                or speeds[0] <= 0. or len(speeds) > 6:
            raise gcmd.error("SPEEDS: 1 to 6 speeds above 0, rising")
        toolhead = self.printer.lookup_object('toolhead')
        max_v = toolhead.get_max_velocity()[0]
        for m in motors:
            try:
                m.knot_args([(v, (0., 0.), (0., 0.)) for v in speeds])
            except ValueError as e:
                raise gcmd.error("SPEEDS: %s" % (e,))
            # the toolhead runs the diagonal at v / sqrt(2)
            cap = m.speed_cap(m.run_current) * m.speed_factor
            for v in speeds:
                if v > cap:
                    raise gcmd.error(
                        "SPEEDS: %.0f mm/s is above %s's open-loop cap"
                        " (%.0f mm/s)" % (v, m.stepper_name, cap))
                if v / math.sqrt(2.) > max_v:
                    raise gcmd.error(
                        "SPEEDS: %.0f mm/s needs the toolhead at %.0f"
                        " mm/s, above max_velocity %.0f"
                        % (v, v / math.sqrt(2.), max_v))
        return speeds

    def _check_ready(self, gcmd):
        if self.kinematics != 'corexy':
            raise gcmd.error("The ripple measurement needs CoreXY"
                             " kinematics (%s)" % (self.kinematics,))
        toolhead = self.printer.lookup_object('toolhead')
        status = toolhead.get_status(self.printer.get_reactor().monotonic())
        if not all(a in status['homed_axes'] for a in 'xyz'):
            raise gcmd.error("Home X, Y and Z first")
        tc = self.printer.lookup_object('creator5_toolchange', None)
        if tc is not None and tc.tool_number() != -1:
            raise gcmd.error("Dock the tool first: the measurement is of"
                             " the bare carriage")
        return status

    def _setup(self, gcmd, need_terms):
        motors = self._motors(gcmd, need_terms)
        speeds = self._speeds(gcmd, motors)
        status = self._check_ready(gcmd)
        chip_name = gcmd.get('CHIP', 'lis2dw')
        chip = self.printer.lookup_object(chip_name, None)
        if chip is None or not hasattr(chip, 'start_internal_client'):
            raise gcmd.error("CHIP: no accelerometer '%s'" % (chip_name,))
        mr = self.printer.lookup_object('motion_report', None)
        dq = getattr(mr, 'dtrapqs', {}).get('toolhead')
        if dq is None:
            raise gcmd.error("No toolhead move history (motion_report)")
        try:
            import numpy  # noqa: F401
        except ImportError:
            raise gcmd.error("The ripple measurement needs numpy")
        lo, hi = status['axis_minimum'], status['axis_maximum']
        cx = gcmd.get_float('X', (lo[0] + hi[0]) / 2.)
        cy = gcmd.get_float('Y', (lo[1] + hi[1]) / 2.)
        h = min(HALF_TRAVEL, cx - lo[0] - EDGE, hi[0] - EDGE - cx,
                cy - lo[1] - EDGE, hi[1] - EDGE - cy)
        if h < 20.:
            raise gcmd.error("X/Y: too close to the axis limits for the"
                             " moves (%.0f mm)" % (h,))
        z = gcmd.get_float('Z', BED_Z, minval=lo[2], maxval=hi[2])
        toolhead = self.printer.lookup_object('toolhead')
        # the bed down first (Z up), never raised
        if toolhead.get_position()[2] < z:
            toolhead.manual_move([None, None, z], Z_SPEED)
            toolhead.wait_moves()
        return motors, speeds, chip, dq, (cx, cy, h)

    # ---- moves and captures ----

    def _pass_ends(self, m, v, path):
        """The two ends of a pass at motor speed v, on the motor's
        diagonal around the centre"""
        toolhead = self.printer.lookup_object('toolhead')
        cx, cy, h = path
        dx, dy = DIAGONAL[m.stepper_name]
        u = v / math.sqrt(2.)                 # toolhead speed
        accel = toolhead.get_max_velocity()[1]
        fe = m.ripple_hz(v)
        cruise = max(CRUISE_S, CRUISE_TURNS / fe) + 2. * EDGE_S
        # toolhead mm along the diagonal, per axis
        half = (u * u / accel + u * cruise) / math.sqrt(2.) / 2.
        half = min(half, h)
        return ([cx - half * dx, cy - half * dy],
                [cx + half * dx, cy + half * dy])

    def _capture(self, chip, dq, m, v, path, orders):
        """Phasors of ORDERS for motor m at v (mm/s): Capture"""
        import numpy as np
        toolhead = self.printer.lookup_object('toolhead')
        p0, p1 = self._pass_ends(m, v, path)
        u = v / math.sqrt(2.)
        toolhead.manual_move(p0, TRAVEL_SPEED)
        pass_s = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / u
        for _ in range(max(1, int(math.ceil(SETTLE_S / (2. * pass_s))))):
            toolhead.manual_move(p1, u)
            toolhead.manual_move(p0, u)
        toolhead.wait_moves()
        aclient = chip.start_internal_client()
        start = toolhead.get_last_move_time()
        for _ in range(PASSES):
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
        dx, dy = DIAGONAL[m.stepper_name]
        scale = 2. * math.pi * m.pole_pairs / m.travel_per_rev
        # half orders too: the noise level
        all_orders = sorted(set(o for k in orders
                                for o in (k - .5, k, k + .5)))
        sums = {}
        for mv in moves:
            along = mv.x_r * dx + mv.y_r * dy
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
            theta = scale * (x + y * dx * dy)  # stepper_y: x - y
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
                acc_sum = sums.setdefault((d, o), [[0j] * 3, 0])
                acc_sum[0] = [a + b for a, b in zip(acc_sum[0], vecs)]
                acc_sum[1] += 1
        for k in orders:
            if k * fe > FREQ_SHARE * fs:
                continue
            for d in DIRS:
                if (d, k) not in sums:
                    continue
                vec, n = sums[(d, k)]
                cap.p[(d, k)] = [x / n for x in vec]
                nz = [norm([x / sums[(d, o)][1] for x in sums[(d, o)][0]])
                      for o in (k - .5, k + .5) if (d, o) in sums]
                cap.noise[(d, k)] = sum(nz) / len(nz) if nz else 0.
        return cap

    # ---- MOTOR_RIPPLE_MEASURE ----

    def cmd_MEASURE(self, gcmd):
        motors, speeds, chip, dq, path = self._setup(gcmd, False)
        for m in motors:
            total = {}
            for v in speeds:
                cap = self._capture(chip, dq, m, v, path, MEASURED)
                parts = []
                for d in DIRS:
                    hs = []
                    for k in MEASURED:
                        if (d, k) in cap.p:
                            hs.append("h%d %.0f" % (k, cap.nm(d, k)))
                            total[k] = total.get(k, 0.) + cap.nm(d, k)
                    parts.append("%s %s" % (d, " ".join(hs)))
                gcmd.respond_info("%s %.0f mm/s (nm): %s" % (
                    m.stepper_name, v, " | ".join(parts)))
            gcmd.respond_info(
                "%s summed over speeds and directions (nm): %s; h2-h8 %.0f"
                % (m.stepper_name, " ".join("h%d %.0f" % (k, total[k])
                                            for k in sorted(total)),
                   sum(x for k, x in total.items() if k >= 2)))

    # ---- MOTOR_RIPPLE_CALIBRATE ----

    def cmd_CALIBRATE(self, gcmd):
        passes = gcmd.get_int('PASSES', 3, minval=1, maxval=4)
        motors, speeds, chip, dq, path = self._setup(gcmd, True)
        configfile = self.printer.lookup_object('configfile')
        for m in motors:
            self._calibrate(gcmd, chip, dq, m, speeds, passes, path)
            for option, value in sorted(m.ripple_options().items()):
                configfile.set('creator5_motor ' + m.stepper_name, option,
                               value)
        gcmd.respond_info("MOTOR_RIPPLE_CALIBRATE: done, the terms are in"
                          " use; SAVE_CONFIG keeps them")

    def _calibrate(self, gcmd, chip, dq, m, speeds, passes, path):
        """Each harmonic and direction on its own (JOINT harmonics: one
        term for both): at speed a direction sees only its own terms (the
        firmware blends the two only below a few Hz), so one probe of both
        serves both"""
        name = m.stepper_name
        # units (k, d): d a DIRS index, or None for both (JOINT)
        units = []
        for k in HARMONICS:
            units += [(k, None)] if k in JOINT else [
                (k, d) for d in range(len(DIRS))]

        def dirs(u):
            return [DIRS[d] for d in
                    (range(len(DIRS)) if u[1] is None else (u[1],))]

        def start(u, v):
            if u[1] is not None:
                return term_at(m, u[0], v, u[1])
            ts = [term_at(m, u[0], v, d) for d in range(len(DIRS))]
            return clamp(sum(ts) / len(ts))
        # Start from what is in use: terms[u][v], cos + j sin
        terms = {u: {v: start(u, v) for v in speeds} for u in units}
        measurable = {u: set() for u in units}

        def term(t, k, d):
            """unit's terms for harmonic k in direction d (DIRS index)"""
            return t[(k, None)] if (k, None) in t else t[(k, d)]

        def meas(b, u):
            return all(b.measurable(dn, u[0]) for dn in dirs(u))

        def vec(b, u):
            return [x for dn in dirs(u) for x in b.vec(dn, u[0])]

        def carried(u, tu):
            """tu at each speed; a speed u isn't measured at carries the
            slower speed's value"""
            out, last = [], None
            for v in speeds:
                c = tu[v]
                if (v not in measurable[u] and last is not None
                        and measurable[u]):
                    c = last
                out.append(c)
                last = c
            return out

        def apply(t):
            for k in HARMONICS:
                uf = (k, None) if (k, None) in t else (k, 0)
                ur = (k, None) if (k, None) in t else (k, 1)
                fwd = carried(uf, term(t, k, 0))
                rev = carried(ur, term(t, k, 1))
                m.set_ripple_schedule(k, [
                    (v, (f.real, f.imag), (r.real, r.imag))
                    for v, f, r in zip(speeds, fwd, rev)])

        def with_step(v, us, step):
            t = {u: dict(terms[u]) for u in units}
            for u in us:
                t[u][v] = clamp(terms[u][v] + step)
            return t

        def label(u):
            return "%dx" % (u[0],) if u[1] is None else "%dx %s" % (
                u[0], DIRS[u[1]])

        a = PROBE_MRAD
        try:
            for p in range(1, passes + 1):
                for v in speeds:
                    stage = [u for u in units if passes == 1
                             or (u[0] in JOINT) == (p == 1)]
                    # A speed not measured yet runs the slower speed's
                    # value (carried): make that its term, so the probes
                    # below step from what the base capture ran
                    for u in stage:
                        if v not in measurable[u] and measurable[u]:
                            terms[u][v] = carried(u, terms[u])[
                                speeds.index(v)]
                    apply(terms)
                    b0 = self._capture(chip, dq, m, v, path, HARMONICS)
                    us = [u for u in stage if meas(b0, u)]
                    for u in us:
                        measurable[u].add(v)

                    def lvl(b, u):
                        return norm(vec(b, u))

                    def nz(u):
                        return math.sqrt(sum(b0.noise_level(dn, u[0]) ** 2
                                             for dn in dirs(u)))
                    worth = [u for u in us if lvl(b0, u) >= SIGNAL * nz(u)]
                    notes = ["%s %.0f (noise %.0f)" % (label(u), lvl(b0, u),
                                                       nz(u))
                             for u in us if u not in worth]
                    tried = []
                    cand = {u: dict(terms[u]) for u in units}
                    if worth:
                        ks = sorted(set(u[0] for u in worth))
                        apply(with_step(v, worth, a))
                        bc = self._capture(chip, dq, m, v, path, ks)
                        apply(with_step(v, worth, 1j * a))
                        bs = self._capture(chip, dq, m, v, path, ks)
                        for u in worth:
                            if not (meas(bc, u) and meas(bs, u)):
                                notes.append("%s: lost in a probe"
                                             % (label(u),))
                                continue
                            p0 = vec(b0, u)
                            moved = max(norm([x - y for x, y in
                                              zip(vec(b, u), p0)])
                                        for b in (bc, bs))
                            if moved < PROBE_SEEN * nz(u):
                                notes.append("%s %.0f: the probe doesn't"
                                             " move it" % (label(u),
                                                           lvl(b0, u)))
                                continue
                            step = solve(p0, vec(bc, u), vec(bs, u), a)
                            if step is None:
                                notes.append("%s %.0f: no solution"
                                             % (label(u), lvl(b0, u)))
                                continue
                            cand[u][v] = clamp(terms[u][v] + step)
                            tried.append(u)
                    if tried:
                        apply(cand)
                        bv = self._capture(chip, dq, m, v, path,
                                           sorted(set(u[0] for u in tried)))
                        for u in tried:
                            after = (lvl(bv, u) if meas(bv, u)
                                     else float('inf'))
                            kept = after <= KEEP * lvl(b0, u)
                            if kept:
                                terms[u][v] = cand[u][v]
                            notes.append("%s %.0f -> %.0f%s" % (
                                label(u), lvl(b0, u), after,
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
