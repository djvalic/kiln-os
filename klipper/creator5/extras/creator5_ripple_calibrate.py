# Creator 5: MOTOR_RIPPLE_CALIBRATE, the X/Y motors' ripple correction
# measured with the toolhead's accelerometer
#
# Copyright (C) 2026  Hunter Laux
#
# This file may be distributed under the terms of the GNU GPLv3 license.
#
# Loaded by creator5_motor (no section of its own). For each of the CoreXY
# motors alone (the toolhead along a diagonal turns one motor only) it
# measures the vibration at harmonics 1..4 of the electrical angle and sets
# the correction terms (creator5_motor's ripple_N) that cancel it:
#
# - Harmonic 1 changes with speed: one knot per speed (SPEEDS, motor mm/s),
#   ripple_1 by speed. Harmonics 2..4 hold across speeds: constants,
#   measured at the first speed.
# - Each term from the vibration's magnitude alone, at the terms in use and
#   with each moved by +a, -a and +ja (four captures; |H + c G|^2 gives the
#   c that cancels it), then a fifth capture with the new terms; each
#   capture after a settling run at its speed (SETTLE_S); a term is
#   kept only if its band dropped by KEEP or more. PASSES rounds of that
#   (the harmonics pull on each other a little).
# - Needs: X, Y and Z homed, no tool on the carriage (the measurement is of
#   the bare carriage), the bed lowered to Z= first (never raised), open
#   loop. The terms stay in use; SAVE_CONFIG keeps them.
#
# The method (magnitude-only solve per harmonic, bands at harmonics of the
# electrical frequency, keeping a change only for a clear gain) follows the
# ideas of justinh-rahb/u1-klipper's phase calibration (GPLv3) and
# OpenCreator's tuning notes; the code is our own (docs/borrowed.md,
# docs/creator5/stepglue.md section 12).
import logging
import math

STEPPERS = ('stepper_x', 'stepper_y')
# CoreXY: stepper_x turns with x + y, stepper_y with x - y
DIAGONAL = {'stepper_x': (1., 1.), 'stepper_y': (1., -1.)}
SPEEDS = (50., 100., 150., 200.)  # motor mm/s
HARMONICS = (1, 2, 3, 4)
PROBE_MRAD = 20.                  # the +-a, +ja step
MAX_MRAD = 300.                   # creator5_motor's RIPPLE_MAX_MRAD
KEEP = 0.8                        # a new term kept at this share or less
BAND_HZ = 4.                      # each harmonic's band, +-
SEGMENT = 4096                    # Welch segment (samples)
RUN_S = 6.                        # s at speed per capture, at least
# s at speed before each capture: the sense offset learning (creator5_motor,
# time constant 2 s) settles after a term changes; the first seconds after a
# change read up to 60 % off, settled ones repeat within 1 %
SETTLE_S = 6.
HALF_TRAVEL = 75.                 # mm along X and Y each way from the centre
EDGE = 5.                         # mm kept from the axis limits
BED_Z = 100.                      # the bed lowered to at least this
TRAVEL_SPEED = 100.               # mm/s, moves between captures
Z_SPEED = 10.


def welch_psd(x, fs, nperseg=SEGMENT):
    """One-sided power spectral density of the columns of x, summed (a
    Hann-windowed Welch average, half-overlapping segments, each less its
    mean): (freqs, psd)"""
    import numpy as np
    n = x.shape[0]
    nper = min(nperseg, 1 << int(math.log(n, 2)))
    win = 0.5 - 0.5 * np.cos(2. * np.pi * np.arange(nper) / nper)
    step = nper // 2
    starts = range(0, n - nper + 1, step)
    acc = np.zeros(nper // 2 + 1)
    for s in starts:
        seg = x[s:s + nper]
        seg = (seg - seg.mean(0)) * win[:, None]
        acc += (np.abs(np.fft.rfft(seg, axis=0)) ** 2).sum(1)
    p = acc / len(starts) / (fs * (win ** 2).sum())
    p[1:-1] *= 2.
    return np.fft.rfftfreq(nper, 1. / fs), p


def bands(samples, fe, ks=HARMONICS):
    """RMS acceleration (mm/s^2) within BAND_HZ of each harmonic k of the
    electrical frequency fe: {k: level, or None above the band limit}"""
    import numpy as np
    d = np.asarray(samples, dtype=float)
    t, a = d[:, 0], d[:, 1:4]
    fs = 1. / np.median(np.diff(t))
    f, p = welch_psd(a, fs)
    df = f[1] - f[0]
    out = {}
    for k in ks:
        if k * fe + BAND_HZ >= fs / 2.:
            out[k] = None
            continue
        sel = (f > k * fe - BAND_HZ) & (f < k * fe + BAND_HZ)
        out[k] = math.sqrt(p[sel].sum() * df)
    return out


def solve(m0, mp, mm, mj, a):
    """The step from c0 to the c that minimises |H + c G| (the levels at
    c0, c0 + a, c0 - a, c0 + ja), or None when the levels show no gain"""
    g2 = ((mp ** 2 + mm ** 2) / 2. - m0 ** 2) / a ** 2
    if g2 <= 0.:
        return None
    re = (mp ** 2 - mm ** 2) / (4. * a)
    im = -(mj ** 2 - m0 ** 2 - a ** 2 * g2) / (2. * a)
    return complex(-re / g2, im / g2)


def clamp(c, lim):
    """Within +-lim, to 0.1 mrad (the firmware's step, the config's form)"""
    return complex(round(max(-lim, min(lim, c.real)), 1),
                   round(max(-lim, min(lim, c.imag)), 1))


def interp_knots(knots, v):
    """Harmonic 1 at speed v from [(v, cos, sin)] as the firmware does it"""
    if v <= knots[0][0]:
        return complex(knots[0][1], knots[0][2])
    for (v0, c0, s0), (v1, c1, s1) in zip(knots, knots[1:]):
        if v <= v1:
            f = (v - v0) / (v1 - v0)
            return complex(c0 + f * (c1 - c0), s0 + f * (s1 - s0))
    return complex(knots[-1][1], knots[-1][2])


class RippleCalibrate:
    def __init__(self, config):
        self.printer = config.get_printer()
        pconfig = config.getsection('printer')
        self.kinematics = pconfig.get('kinematics', None, note_valid=False)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('MOTOR_RIPPLE_CALIBRATE', self.cmd_CALIBRATE,
                               desc=self.cmd_CALIBRATE_help)

    cmd_CALIBRATE_help = ("Measure the X/Y motors' ripple correction with"
                          " the accelerometer (STEPPER= SPEEDS= PASSES="
                          " CHIP= Z=); SAVE_CONFIG keeps it")

    # ---- checks ----

    def _motors(self, gcmd):
        names = gcmd.get('STEPPER', None)
        names = STEPPERS if names is None else tuple(
            n.strip() for n in names.split(',') if n.strip())
        motors = []
        for name in names:
            if name not in STEPPERS:
                raise gcmd.error("STEPPER: %s, not one of %s"
                                 % (name, ", ".join(STEPPERS)))
            m = self.printer.lookup_object('creator5_motor ' + name, None)
            if m is None or m.ripple_cmd is None or m.knot_cmd is None:
                raise gcmd.error("%s: no ripple correction in this"
                                 " firmware" % (name,))
            if m.mode != 'open_loop':
                raise gcmd.error("%s: the ripple correction is open loop"
                                 " only (mode %s)" % (name, m.mode))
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
                m.knot_args([(v, 0., 0.) for v in speeds])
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
            raise gcmd.error("MOTOR_RIPPLE_CALIBRATE needs CoreXY"
                             " kinematics (%s)" % (self.kinematics,))
        toolhead = self.printer.lookup_object('toolhead')
        status = toolhead.get_status(self.printer.get_reactor().monotonic())
        if not all(a in status['homed_axes'] for a in 'xyz'):
            raise gcmd.error("Home X, Y and Z first")
        tc = self.printer.lookup_object('creator5_toolchange', None)
        if tc is not None and tc.tool_number() != -1:
            raise gcmd.error("Dock the tool first: the calibration is of"
                             " the bare carriage")
        return status

    def _path(self, gcmd, status):
        """Centre, half travel along each axis, the bed's Z"""
        lo, hi = status['axis_minimum'], status['axis_maximum']
        cx = gcmd.get_float('X', (lo[0] + hi[0]) / 2.)
        cy = gcmd.get_float('Y', (lo[1] + hi[1]) / 2.)
        h = min(HALF_TRAVEL, cx - lo[0] - EDGE, hi[0] - EDGE - cx,
                cy - lo[1] - EDGE, hi[1] - EDGE - cy)
        if h < 20.:
            raise gcmd.error("X/Y: too close to the axis limits for the"
                             " moves (%.0f mm)" % (h,))
        z = gcmd.get_float('Z', BED_Z, minval=lo[2], maxval=hi[2])
        return cx, cy, h, z

    # ---- moves and captures ----

    def _capture(self, chip, name, v, path):
        """The accelerometer over runs of motor NAME alone at v (mm/s)"""
        import numpy as np
        toolhead = self.printer.lookup_object('toolhead')
        cx, cy, h, _ = path
        dx, dy = DIAGONAL[name]
        p0 = [cx - h * dx, cy - h * dy]
        p1 = [cx + h * dx, cy + h * dy]
        toolhead.manual_move(p0, TRAVEL_SPEED)
        travel = 4. * h  # the motor's mm per run

        def runs(seconds):
            for _ in range(max(1, int(math.ceil(seconds * v
                                                / (2. * travel))))):
                toolhead.manual_move(p1, v / math.sqrt(2.))
                toolhead.manual_move(p0, v / math.sqrt(2.))
        runs(SETTLE_S)
        toolhead.wait_moves()
        aclient = chip.start_internal_client()
        runs(RUN_S)
        aclient.finish_measurements()
        if not aclient.has_valid_samples():
            raise self.printer.command_error(
                "MOTOR_RIPPLE_CALIBRATE: no accelerometer data")
        return np.array([tuple(s) for s in aclient.get_samples()])

    # ---- the calibration ----

    def cmd_CALIBRATE(self, gcmd):
        motors = self._motors(gcmd)
        speeds = self._speeds(gcmd, motors)
        passes = gcmd.get_int('PASSES', 2, minval=1, maxval=4)
        status = self._check_ready(gcmd)
        chip_name = gcmd.get('CHIP', 'lis2dw')
        chip = self.printer.lookup_object(chip_name, None)
        if chip is None or not hasattr(chip, 'start_internal_client'):
            raise gcmd.error("CHIP: no accelerometer '%s'" % (chip_name,))
        path = self._path(gcmd, status)
        try:
            import numpy  # noqa: F401
        except ImportError:
            raise gcmd.error("MOTOR_RIPPLE_CALIBRATE needs numpy")
        toolhead = self.printer.lookup_object('toolhead')
        # the bed down first (Z up), never raised
        pos = toolhead.get_position()
        if pos[2] < path[3]:
            toolhead.manual_move([None, None, path[3]], Z_SPEED)
            toolhead.wait_moves()
        configfile = self.printer.lookup_object('configfile')
        for m in motors:
            self._calibrate(gcmd, chip, m, speeds, passes, path)
            for option, value in sorted(m.ripple_options().items()):
                configfile.set('creator5_motor ' + m.stepper_name, option,
                               value)
        gcmd.respond_info("MOTOR_RIPPLE_CALIBRATE: done, the terms are in"
                          " use; SAVE_CONFIG keeps them")

    def _calibrate(self, gcmd, chip, m, speeds, passes, path):
        name = m.stepper_name
        lim = MAX_MRAD
        # Start from what is in use
        if m.knots:
            h1 = {v: interp_knots(m.knots, v) for v in speeds}
        else:
            h1 = {v: complex(*m.ripple[0]) for v in speeds}
        hk = {k: complex(*m.ripple[k - 1]) for k in HARMONICS[1:]}

        def apply(h1, hk):
            for k, c in sorted(hk.items()):
                m.set_ripple(k, (c.real, c.imag))
            m.set_ripple_schedule([(v, h1[v].real, h1[v].imag)
                                   for v in speeds])

        def measure(v, fe, ks, delta):
            t1 = dict(h1)
            tk = dict(hk)
            for k in ks:
                if k == 1:
                    t1[v] = clamp(h1[v] + delta, lim)
                else:
                    tk[k] = clamp(hk[k] + delta, lim)
            apply(t1, tk)
            return bands(self._capture(chip, name, v, path), fe, ks)

        a = PROBE_MRAD
        try:
            for p in range(1, passes + 1):
                for i, v in enumerate(speeds):
                    fe = m.ripple_hz(v)
                    ks = list(HARMONICS if i == 0 else (1,))
                    b0 = measure(v, fe, ks, 0j)
                    ks = [k for k in ks if b0[k] is not None]
                    if not ks:
                        continue
                    bp = measure(v, fe, ks, a)
                    bm = measure(v, fe, ks, -a)
                    bj = measure(v, fe, ks, 1j * a)
                    cand1, candk = dict(h1), dict(hk)
                    tried = []
                    for k in ks:
                        cur = h1[v] if k == 1 else hk[k]
                        d = solve(b0[k], bp[k], bm[k], bj[k], a)
                        if d is None:
                            continue
                        c = clamp(cur + d, lim)
                        if k == 1:
                            cand1[v] = c
                        else:
                            candk[k] = c
                        tried.append(k)
                    skipped = ["%dx no gain seen (%.0f; +a %.0f, -a %.0f,"
                               " +ja %.0f)" % (k, b0[k], bp[k], bm[k], bj[k])
                               for k in ks if k not in tried]
                    if not tried:
                        apply(h1, hk)
                        gcmd.respond_info("%s pass %d, %.0f mm/s: %s" % (
                            name, p, v, ", ".join(skipped)))
                        continue
                    apply(cand1, candk)
                    bv = bands(self._capture(chip, name, v, path), fe, ks)
                    notes = []
                    for k in ks:
                        kept = k in tried and bv[k] <= KEEP * b0[k]
                        if kept:
                            if k == 1:
                                h1[v] = cand1[v]
                            else:
                                hk[k] = candk[k]
                        if k in tried:
                            notes.append("%dx %.0f -> %.0f%s" % (
                                k, b0[k], bv[k], "" if kept else " (not kept)"))
                    notes += skipped
                    apply(h1, hk)
                    gcmd.respond_info("%s pass %d, %.0f mm/s: %s" % (
                        name, p, v, ", ".join(notes)))
                    logging.info("MOTOR_RIPPLE_CALIBRATE %s pass %d %.0f"
                                 " mm/s: %s", name, p, v, ", ".join(notes))
        except Exception:
            # back to the terms kept so far (the firmware may be gone)
            try:
                apply(h1, hk)
            except Exception:
                logging.exception("MOTOR_RIPPLE_CALIBRATE: restoring %s",
                                  name)
            raise
        gcmd.respond_info("%s ripple (mrad electrical, cos, sin): %s"
                          % (name, m.ripple_text()))


def load_config(config):
    return RippleCalibrate(config)
