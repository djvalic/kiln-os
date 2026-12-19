# Creator 5 main board: Kiln OS's own motor control (stage B), the host side
# (docs/creator5/stepglue.md, docs/creator5/mainboard-firmware.md)
#
# With Kiln's main board firmware built with motor control
# (tools/build_mcu.sh --printer creator5 --stage-b), the X, Y and Z motors
# are ordinary Klipper steppers on virtual pins, and the firmware turns
# their steps into winding currents (open-loop current control on
# SimpleFOC). This module configures that, one section per motor:
#
#   [stepper_x]
#   step_pin: motor0_step
#   dir_pin: motor0_dir
#   enable_pin: motor0_enable
#   #step_pulse_duration: leave unset (every toggle is a step)
#   ...
#
#   [creator5_motor stepper_x]
#   run_current: 1.8          # amp
#   hold_current: 1.5         # amp (default: run current)
#   #hold_delay: 0.5          # s without a step before hold current
#   #mode: open_loop          # off: configured, never energized;
#                             # hybrid: stage C (below)
#   phase_resistance: 1.7     # ohm
#   phase_inductance: 0.0026  # henry
#   torque_constant: 0.1729   # V s/rad (= N m/A, the back-EMF constant)
#   #bus_voltage: 24          # volt: the host's speed caps and MOTOR_PROBE
#                             # only; the firmware takes 24 V (stepglue_board)
#   #lead: 0.000075           # s, where on the step path each period aims
#   #ripple_1: 0, 0           # ripple correction, open loop: harmonic 1..8
#   #ripple_8: 0, 0           # of the electrical angle, cos and sin, mrad
#                             # electrical (within 300); MOTOR_RIPPLE sets
#                             # them live, MOTOR_RIPPLE_CALIBRATE measures
#                             # them (stepglue.md, section 12)
#   #ripple_1:                # or by motor speed (any harmonic): up to 6
#   #   50: 30.2, 39.7        # lines of mm/s: cos, sin, speeds rising;
#   #   100: 12.0, 20.5       # interpolated, held beyond the ends.
#                             # 'cos, sin / cos, sin': forward / reverse
#                             # (the stepper's position counting up / down)
#   #default_ripple_1:        # the same, used when ripple_K is unset: the
#   #default_ripple_8:        # terms a printer config ships (creator5.cfg);
#                             # SAVE_CONFIG writes ripple_K, which an
#                             # included file must not set (Klipper refuses
#                             # the save), so the shipped ones go here
#   #sense_offset: 0, 0       # mA, phases A and B: the current sense's
#                             # offset fixed (not learned), as calibrated;
#                             # unset: learned while moving
#
# The channel (power stage) is picked by the stepper's pins: motor<N>_step,
# motor<N>_dir and motor<N>_enable, N = 0, 1, 2, on the main mcu; enable
# not inverted (the motor is on while the pin is 1).
#
# It sends config_motor, motor_set_current and motor_set_mode after the
# stepper's own config_stepper (in that order, as the firmware wants them),
# asks the stepper for "step on both edges" (the firmware counts every
# toggle of the step pin as a step), and reads motor_status once a second:
# a fault, current cut by the bus voltage (open loop above its top speed),
# the longest control period. MOTOR_STATUS reports it, MOTOR_SET_CURRENT
# changes the currents. A firmware without the commands (Flashforge's: its
# motor setup is creator5_mclib's) stops the config before anything is sent.
#
# Limits are checked here first, for a clear message; the firmware checks
# them again (docs/creator5/stepglue.md, "Commands"). Run current at most
# 2.0 A on channels 0 and 1 (X, Y), our own margin well under the AT8236
# bridges' 4 A continuous (docs/creator5/hardware.md; how hot the board
# runs them is not measured), and 1.2 A on channel 2 (Z): the firmware's
# overcurrent trip is twice the run current
# but at most 2.0 A on Z, and at 1.4 A open-loop Z at 2 mm/s went past it
# ("Motor overcurrent", 2026-12-12; 1.2 A ran clean at 2-10 mm/s). Hold at
# most run.
#
# Speed cap until closed loop (docs/creator5/stepglue.md, section 4): open
# loop runs out of the bus voltage early, the back-EMF and the inductive
# drop adding up on one axis (about 430 mm/s of belt at 1.2 A, 345 mm/s at
# 1.8 A on the 21.6 V the board's drive makes of 24 V, DRIVE_SHARE). The
# config is refused when the toolhead could ask a motor
# for more than OPEN_LOOP_MARGIN of that top speed at the run current
# (CoreXY: a 45 degree move runs one motor sqrt(2) times faster than the
# toolhead), and so is a MOTOR_SET_CURRENT that would lower the top speed
# below the toolhead's velocity limit. This is the check creator5_mclib
# makes on the stock firmware, where it is only conservative (stock's
# control is closed loop); here it is the motor's real limit.
#
# MOTOR_PROBE STEPPER=... checks the board's bridge and sense wiring on a
# stopped motor (docs/creator5/stepglue.md, section 11): a fixed low
# voltage on one bridge input at a time, the current limited by the
# winding's resistance, both sense readings back. It works in mode off
# too, where nothing else can energize the motor.
#
# Mode hybrid (stage C, docs/creator5/stagec.md; firmware built with
# STEPGLUE_STAGEC): open loop at low speed, the back-EMF observer's closed
# loop above a crossover, and stall detection from the load angle. Options,
# hybrid only:
#
#   #crossover_speed: 2.5     # motor rev/s up to closed loop
#   #crossover_down: 2.0      # motor rev/s back to open loop
#   #stall_angle: 75          # electrical degrees of load angle ...
#   #stall_time: 0.0005       # ... for this long (s) is a stall
#   #stall_min_speed: 1.0     # motor rev/s: no stall detection below
#   #stall_shutdown: True     # a stall shuts Klipper down ("Motor stall")
#   #primed_time: 0           # s of closed loop from each move's start,
#                             # whatever the speed (0: off)
#   #dead_time_loss: 0        # volt, the driver's dead-time loss; with
#                             # phase_resistance, phase_inductance and
#                             # torque_constant, the model stage C uses
#
# The primed start (closed loop at once from rest, the observer set to the
# commanded angle) worked in the simulation but not on the printer: at
# 5 mm/s every one of 10 starts lost tracking and fell back, and X
# squeaked (2026-12-10). Off by default.
#
# Below about 1 rev/s there is no back-EMF to see, so no stall detection
# (Z at its usual speeds: 1 mm/s is 0.3 rev/s). The speed cap rises to
# where the voltage, with the firmware's field weakening at its limit,
# reaches HYBRID_SHARE of the drive's (hybrid_top_speed). Stage C runs on
# the configured motor values. MOTOR_IDENTIFY measures R, L and the
# driver's dead-time loss on an energized motor at rest and reports them
# next to those (APPLY=1 uses them: L depends on where the rotor rests,
# up to 13 % either way on the Creator 5, docs/creator5/stagec.md,
# section 6). MOTOR_STATUS reports stage C's state, estimates and counts,
# how the last fallback to open loop looked, and what held back the last
# move that passed the handover speed without one.
#
# On the printer: stage B has moved X and Y; stage C has run on X
# (docs/creator5/stagec.md, section 10). It stays in open loop until the
# current sense's offset has been learned: about 2 s of moves above 8 mm/s
# after each start of the firmware.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import functools
import logging
import math

CHANNELS = 3
# Our run current limits (the firmware's stepglue_board), amps
MAX_RUN_CURRENT = {0: 2.0, 1: 2.0, 2: 1.2}
MIN_RUN_CURRENT = 0.1
MAX_HOLD_DELAY = 60.

# Share of the open-loop top speed the toolhead may ask of a motor
# (a 10 % margin)
OPEN_LOOP_MARGIN = 0.9
# The highest winding voltage the board's drive makes, as a share of the
# bus: two minimum windows of 2.5 us in each 50 us period go to the current
# sense (creator5_motor.c, stepglue_board.vlimit_mv 21600 of 24000)
DRIVE_SHARE = 0.9

# MOTOR_PROBE: the board's PWM period (timer ticks, seconds), the window
# limits the firmware takes (WINDOW_MIN to PROBE_WINDOW_MAX), and the
# sense scale it assumes (4096 counts = 1.1 A)
PWM_TICKS = 15000
PWM_PERIOD = 0.00005
PROBE_WINDOW_MIN, PROBE_WINDOW_MAX = 750, 1875
SENSE_AMPS_PER_COUNT = 1.1 / 4096.
PROBE_NOT_READY = 1
PROBE_STATUS = {0: 'ok', 1: 'not ready (no zero measured: is the sense'
                ' zero in range?)',
                2: 'busy (the motor is energized: M84 first)',
                3: 'refused (arguments)', 4: 'stopped: a sense reading at a'
                ' rail'}

# Modes (motor_set_mode): the angle loop (2) needs a rotor angle sensor
# (simulation only); hybrid (3) is stage C
MODES = {'off': 0, 'open_loop': 1, 'hybrid': 3}
# Stage C's speed cap: motor speed up to this share of the bus voltage over
# the back-EMF constant (docs/creator5/stagec.md, section 5)
HYBRID_SHARE = 0.85
# The firmware's field weakening: d current up to this share of the run
# current (stagec.c, fw_id's limit)
FW_ID_SHARE = 0.9
# d currents tried between 0 and that limit
FW_ID_STEPS = 90
# Open loop aims 75 us ahead: the duty computed now is applied during the
# next period (stepglue.md, section 3)
DEFAULT_LEAD = 0.000075
MIN_LEAD, MAX_LEAD = -0.002, 0.0005

CMD_CONFIG = ("config_motor oid=%c channel=%c microsteps=%hu pole_pairs=%c"
              " r_mohm=%u l_uh=%u ke_uvs=%u lead_us=%hi")
CMD_CURRENT = ("motor_set_current oid=%c run_ma=%hu hold_ma=%hu"
               " hold_delay_ms=%hu")
CMD_MODE = "motor_set_mode oid=%c mode=%c"
CMD_QUERY = "motor_query oid=%c"
CMD_RIPPLE = "motor_set_ripple oid=%c harmonic=%c dir=%c cos=%hi sin=%hi"
CMD_QUERY_OFFSET = "motor_query_offset oid=%c"
RESP_OFFSET = "motor_offset oid=%c a_ma=%hi b_ma=%hi learned_ms=%hu"
# The ripple correction: harmonics 1..RIPPLE_K, mrad electrical; the
# firmware takes 1e-4 rad (0.1 mrad) within 3000
RIPPLE_K = 8
RIPPLE_MAX_MRAD = 300.
CMD_RIPPLE_KNOT = ("motor_set_ripple_knot oid=%c harmonic=%c dir=%c knot=%c"
                   " hz=%hu cos=%hi sin=%hi")
RIPPLE_KNOTS = 6
ZERO_TERM = ((0., 0.), (0., 0.))  # (forward, reverse), each (cos, sin)
# The firmware's directions (its position counting up, down, both)
FW_FWD, FW_REV, FW_BOTH = 0, 1, 2
CMD_OFFSET = "motor_set_offset oid=%c a_ma=%hi b_ma=%hi learn=%c"
OFFSET_MAX_MA = 200
CMD_PROBE = ("motor_probe channel=%c input=%c window=%hu settle=%hu"
             " periods=%hu")
RESP_PROBE = ("motor_probe_result channel=%c input=%c status=%c used=%hu"
              " sum_a=%i sum_b=%i zero_a=%hu zero_b=%hu")
CMD_STAGEC_CONFIG = ("motor_stagec_config oid=%c up_crps=%hu down_crps=%hu"
                     " stall_deg=%hu stall_dms=%hu stall_min_crps=%hu"
                     " stall_fault=%c primed_ms=%hu")
CMD_STAGEC_IDENTIFY = "motor_stagec_identify oid=%c apply=%c"
RESP_STAGEC_IDENTIFY = "motor_stagec_identify_result oid=%c ok=%c"
CMD_STAGEC_SET_MOTOR = ("motor_stagec_set_motor oid=%c r_uohm=%u l_nh=%u"
                        " ke_uvs=%u vdt_mv=%u")
CMD_STAGEC_FALLBACK = "motor_stagec_query_fallback oid=%c"
RESP_STAGEC_FALLBACK = ("motor_stagec_fallback oid=%c count=%hu why=%c"
                        " vel_mrad=%i acc_rad=%i load_mdeg=%i flux_pm=%hu")
CMD_STAGEC_MISSED = "motor_stagec_query_missed oid=%c"
RESP_STAGEC_MISSED = ("motor_stagec_missed oid=%c count=%hu why=%c"
                      " periods=%hu conf_max=%hu slow=%hu flux=%hu track=%hu"
                      " speed=%hu sense=%hu holdoff=%hu vel_mrad=%i"
                      " acc_rad=%i")
CMD_STAGEC_HANDOVER = "motor_stagec_query_handover oid=%c"
RESP_STAGEC_HANDOVER = ("motor_stagec_handover oid=%c count=%hu flags=%c"
                        " crps=%hu raw_mrad=%i peak_mrad=%i vel_mrad=%i"
                        " acc_rad=%i conf=%hu")
CMD_STAGEC_DROPPED = "motor_stagec_query_dropped oid=%c"
RESP_STAGEC_DROPPED = ("motor_stagec_dropped oid=%c count=%hu why=%c"
                       " fast=%hu open=%hu conf_max=%hu slow=%hu flux=%hu"
                       " track=%hu speed=%hu sense=%hu holdoff=%hu"
                       " vel_mrad=%i acc_rad=%i")
# The identification takes about 0.38 s at rest (stagec.c, ID_*_S)
IDENTIFY_WAIT = 0.5
IDENTIFY_TIMEOUT = 3.
CMD_STAGEC_QUERY = "motor_stagec_query oid=%c"
RESP_STAGEC_STATUS = (
    "motor_stagec_status oid=%c state=%c flags=%c load_mdeg=%i"
    " max_load_mdeg=%i alpha=%hu r_uohm=%u l_nh=%u ke_uvs=%u vdt_mv=%u"
    " ident_r_uohm=%i ident_l_nh=%i ident_vdt_mv=%i"
    " handovers=%hu fallbacks=%hu stalls=%hu vel_mrad=%i"
    " reclosures=%hu")
RESP_STATUS = ("motor_status oid=%c flags=%c fault=%c position=%i"
               " peak_ma=%hu loop_ticks=%u extrapolated=%hu saturated=%hu")
# Stock firmware's motor setup (creator5_mclib)
STOCK_CMD = "config_mclib oid=%c stepper=%u rs=%u ls=%u km=%u"

FLAGS = [(0x01, 'configured'), (0x02, 'ready'), (0x04, 'energized'),
         (0x08, 'hold'), (0x80, 'fault')]
FAULTS = {0: '', 1: 'overcurrent', 2: 'current sense', 3: 'control overrun',
          4: 'step queue overflow', 5: 'steps too close',
          6: 'motor control start-up', 7: 'stall'}
STAGEC_STATES = {0: 'open loop', 1: 'to closed loop', 2: 'closed loop',
                 3: 'to open loop', 4: 'identifying'}
STAGEC_FLAGS = [(0x04, 'observer confident'), (0x08, 'stalled'),
                (0x20, 'identified'), (0x40, 'identification failed')]
# Why the observer wasn't confident when the loop was given up (stagec.h)
STAGEC_WHY = [(0x01, 'too slow for the observer'),
              (0x02, 'flux magnitude off'),
              (0x04, 'tracker error'),
              (0x08, 'tracker speed off the commanded'),
              (0x10, 'load angle beyond the limit')]
# What held back a handover (stagec.h, STAGEC_MISS_*): the STAGEC_WHY
# reasons and these, with the field of motor_stagec_missed that counts it
STAGEC_MISS = [('slow', 'too slow for the observer'),
               ('flux', 'flux magnitude off'),
               ('track', 'tracker error'),
               ('speed', 'tracker speed off the commanded'),
               ('sense', 'current sense offset not known yet'),
               ('holdoff', 'waiting after a fallback')]
# Confident this long (periods) before a handover (stagec.c, CONF_PERIODS)
STAGEC_CONF_PERIODS = 40
QUERY_INTERVAL = 1.
# The main board's control rate (Klipper's src/stm32/creator5_motor.c,
# CONTROL_HZ: one control period per PWM period)
CONTROL_HZ = 20000.


def parse_pin(desc):
    """'!mcu:motor0_dir' -> ('mcu', 'motor0_dir', inverted); no chip
    prefix is the main mcu."""
    pin = desc.strip()
    inverted = False
    while pin and pin[0] in '^~!':
        inverted ^= pin[0] == '!'
        pin = pin[1:].strip()
    chip = 'mcu'
    if ':' in pin:
        chip, pin = [p.strip() for p in pin.split(':', 1)]
    return chip, pin, inverted


def motor_pin(chip, pin):
    """('mcu', 'motor1_dir') -> (1, 'dir'), else None"""
    if chip != 'mcu' or not pin.startswith('motor') or '_' not in pin:
        return None
    num, kind = pin[5:].split('_', 1)
    if not num.isdigit() or int(num) >= CHANNELS:
        return None
    if kind not in ('step', 'dir', 'enable'):
        return None
    return int(num), kind


# Pure functions of the config's motor data, asked for on every status
# poll (speed_cap): cached, the bisection costs tens of ms on the X2600
@functools.lru_cache(maxsize=64)
def open_loop_top_speed(rs, ls, ke, bus_voltage, current, full_steps,
                        travel_per_rev):
    """Motor travel speed (mm/s) where open loop runs out of the bus
    voltage at CURRENT (stepglue.md, section 4): the back-EMF and the
    inductive drop on one axis, (ke + p L i) w, with R i on the other,
    reach the bus voltage. p = full_steps / 4 pole pairs, w in rad/s of
    the motor, ke = the torque constant (V s/rad)."""
    pole_pairs = full_steps / 4.
    vr = rs * current
    if vr >= bus_voltage:
        return 0.
    w = math.sqrt(bus_voltage ** 2 - vr ** 2) / (ke + pole_pairs * ls
                                                  * current)
    return w * travel_per_rev / (2. * math.pi)


@functools.lru_cache(maxsize=64)
def hybrid_top_speed(rs, ls, ke, vlimit, current, full_steps,
                     travel_per_rev, share=None, fw_share=None):
    """Motor travel speed (mm/s) up to which stage C's steady state fits
    in SHARE of the winding voltage VLIMIT at CURRENT, with the firmware's
    field weakening (stagec.md, section 2, item 6): some d current from 0
    to FW_ID_SHARE of the run current (the firmware solves for the one it
    needs), with the q current that leaves of the run current, makes
    vd = R id - w L iq, vq = R iq + w L id + ke wm (w = p wm electrical)
    no longer than SHARE * VLIMIT."""
    if share is None:
        share = HYBRID_SHARE
    if fw_share is None:
        fw_share = FW_ID_SHARE
    pole_pairs = full_steps / 4.
    vmax = share * vlimit

    def fits(wm):
        we = pole_pairs * wm
        for k in range(FW_ID_STEPS + 1):
            i_d = -fw_share * current * k / FW_ID_STEPS
            i_q = math.sqrt(max(current ** 2 - i_d ** 2, 0.))
            vd = rs * i_d - we * ls * i_q
            vq = rs * i_q + we * ls * i_d + ke * wm
            if vd * vd + vq * vq <= vmax * vmax:
                return True
        return False

    if not fits(0.):
        return 0.
    lo, hi = 0., vmax / ke
    while fits(hi):
        lo, hi = hi, hi * 2.
        if hi > 1e5:
            break
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if fits(mid):
            lo = mid
        else:
            hi = mid
    return lo * travel_per_rev / (2. * math.pi)


def parse_gear_ratio(text):
    """Klipper's gear_ratio ("2.4:1", "80:16, 48:16") as one factor, or
    None when it doesn't parse"""
    if text is None or not text.strip():
        return 1.
    ratio = 1.
    try:
        for pair in text.split(','):
            g1, g2 = [float(v) for v in pair.split(':')]
            if g1 <= 0. or g2 <= 0.:
                return None
            ratio *= g1 / g2
    except ValueError:
        return None
    return ratio


def probe_findings(results, voltage, resistance):
    """What MOTOR_PROBE's four results say. RESULTS: {pin: (mean_a,
    mean_b)}, the mean sense readings (counts from the zero) with input
    PIN low; VOLTAGE the winding voltage applied, RESISTANCE the phase
    resistance. Returns (lines, as_assumed): as_assumed when inputs 0 and
    1 drive the winding read on sense A, 2 and 3 the one on sense B, the
    readings positive and each reading at least 3 times the other pin's
    (the firmware's assumptions, creator5_motor.c)."""
    lines = []
    expected = voltage / resistance
    bridge = {}
    as_assumed = True
    for pin in sorted(results):
        a, b = results[pin]
        big, small, name = (a, b, 'A') if abs(a) >= abs(b) else (b, a, 'B')
        amps = big * SENSE_AMPS_PER_COUNT
        clear = abs(big) >= 3 * abs(small) and abs(big) >= 20
        lines.append(
            "input %d low: sense A %+.0f, sense B %+.0f counts; %s reads it"
            " (%.3f A at 1.1 A per 4096 counts, %.2f of the %.3f A V/R"
            " gives)" % (pin, a, b, name if clear else "neither clearly",
                         amps, amps / expected if expected else 0.,
                         expected))
        if not clear:
            as_assumed = False
            continue
        bridge[pin] = name
        if (name == 'A') != (pin < 2):
            as_assumed = False
        if big < 0:
            as_assumed = False
            lines.append("  negative: the amplifier inverts (the firmware"
                         " assumes it doesn't)")
    pairs = {}
    for pin, name in bridge.items():
        pairs.setdefault(name, []).append(pin)
    for name in sorted(pairs):
        lines.append("sense %s: inputs %s" % (
            name, ", ".join(str(p) for p in sorted(pairs[name]))))
    if len(results) == 4:
        lines.append("as the firmware assumes" if as_assumed else
                     "NOT as the firmware assumes (inputs 0, 1 on sense A,"
                     " 2, 3 on sense B, positive): don't energize this motor"
                     " until the firmware's mapping is changed")
    return lines, as_assumed


def decode_stagec_status(params):
    """motor_stagec_status -> SI units (angles in electrical degrees)"""
    flags = params['flags']
    return {
        'state': STAGEC_STATES.get(params['state'],
                                   'state %d' % params['state']),
        'flags': [name for bit, name in STAGEC_FLAGS if flags & bit],
        'load_angle': params['load_mdeg'] / 1000.,
        'max_load_angle': params['max_load_mdeg'] / 1000.,
        'alpha': params['alpha'] / 1000.,
        'r': params['r_uohm'] / 1e6, 'l': params['l_nh'] / 1e9,
        'ke': params['ke_uvs'] / 1e6, 'vdt': params['vdt_mv'] / 1000.,
        'ident_r': params['ident_r_uohm'] / 1e6,
        'ident_l': params['ident_l_nh'] / 1e9,
        'ident_vdt': params['ident_vdt_mv'] / 1000.,
        'handovers': params['handovers'], 'fallbacks': params['fallbacks'],
        'stalls': params['stalls'],
        # firmware before the count sends none
        'reclosures': params.get('reclosures', 0),
        'velocity': params['vel_mrad'] / 1000.,
    }


def decode_stagec_fallback(params, pole_pairs, travel_per_rev):
    """motor_stagec_fallback -> the last fallback, the speed and
    acceleration as motor travel (mm/s, mm/s^2); None before the first"""
    if not params['count']:
        return None
    per_el_rad = travel_per_rev / (2. * math.pi * pole_pairs)
    return {
        'count': params['count'],
        'why': [name for bit, name in STAGEC_WHY if params['why'] & bit],
        'speed': params['vel_mrad'] / 1000. * per_el_rad,
        'accel': params['acc_rad'] * per_el_rad,
        'load_angle': params['load_mdeg'] / 1000.,
        'flux_ratio': params['flux_pm'] / 1000.,
    }


def decode_stagec_missed(params, pole_pairs, travel_per_rev, control_hz):
    """motor_stagec_missed -> the last missed handover: the time above the
    handover speed and what held it back (ms each), the longest confident
    run against the one needed (ms), the fastest speed and largest
    acceleration as motor travel; None before the first"""
    if not params['count']:
        return None
    per_el_rad = travel_per_rev / (2. * math.pi * pole_pairs)
    ms = 1000. / control_hz
    return {
        'count': params['count'],
        'time': params['periods'] * ms,
        'blocked': [(name, params[key] * ms) for key, name in STAGEC_MISS
                    if params[key]],
        'confident': params['conf_max'] * ms,
        'confident_needed': STAGEC_CONF_PERIODS * ms,
        'speed': params['vel_mrad'] / 1000. * per_el_rad,
        'accel': params['acc_rad'] * per_el_rad,
    }


def decode_stagec_handover(params, pole_pairs, travel_per_rev, control_hz):
    """motor_stagec_handover -> the last handover from open loop: the speed
    the decision used, the raw commanded speed then and its recent peak, the
    filtered speed and acceleration as motor travel, the observer's
    confident time (ms), the primed start and stepping flags; None before
    the first"""
    if not params['count']:
        return None
    per_el_rad = travel_per_rev / (2. * math.pi * pole_pairs)
    return {
        'count': params['count'],
        'primed': bool(params['flags'] & 0x01),
        'stepping': bool(params['flags'] & 0x02),
        'decision_speed': params['crps'] / 100. * travel_per_rev,
        'raw_speed': params['raw_mrad'] / 1000. * per_el_rad,
        'peak_speed': params['peak_mrad'] / 1000. * per_el_rad,
        'speed': params['vel_mrad'] / 1000. * per_el_rad,
        'accel': params['acc_rad'] * per_el_rad,
        'confident': params['conf'] * 1000. / control_hz,
    }


def decode_stagec_dropped(params, pole_pairs, travel_per_rev, control_hz):
    """motor_stagec_dropped -> the last dropped re-close: the time in the
    blend above the handover speed and what held the re-close back (ms
    each), the time fully open loop before the handover, the speed and
    acceleration when the blend ran out as motor travel; None before the
    first"""
    if not params['count']:
        return None
    per_el_rad = travel_per_rev / (2. * math.pi * pole_pairs)
    ms = 1000. / control_hz
    return {
        'count': params['count'],
        'fast': params['fast'] * ms,
        'open': params['open'] * ms,
        'blocked': [(name, params[key] * ms) for key, name in STAGEC_MISS
                    if params[key]],
        'confident': params['conf_max'] * ms,
        'speed': params['vel_mrad'] / 1000. * per_el_rad,
        'accel': params['acc_rad'] * per_el_rad,
    }


def decode_status(params, clock_freq):
    """motor_status -> the status dict's motor part"""
    flags = params['flags']
    return {
        'flags': [name for bit, name in FLAGS if flags & bit],
        'fault': FAULTS.get(params['fault'], 'fault %d' % params['fault']),
        'position': params['position'],
        'peak_current': params['peak_ma'] / 1000.,
        'loop_time': params['loop_ticks'] / clock_freq if clock_freq else 0.,
        'extrapolated': params['extrapolated'],
        'saturated': params['saturated'],
    }


class Creator5Motor:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.stepper_name = config.get_name().split()[-1]
        if not config.has_section(self.stepper_name):
            raise config.error("[%s]: no [%s] section"
                               % (config.get_name(), self.stepper_name))
        sconfig = config.getsection(self.stepper_name)
        self.channel = self._channel_from_pins(config, sconfig)
        self.microsteps = sconfig.getint('microsteps', note_valid=False)
        if self.microsteps not in [1 << i for i in range(9)]:
            raise config.error("[%s]: microsteps %d not supported by the"
                               " motor control (a power of two, 1-256)"
                               % (self.stepper_name, self.microsteps))
        self.full_steps = sconfig.getint('full_steps_per_rotation', 200,
                                         note_valid=False)
        if self.full_steps % 4 or not 4 <= self.full_steps <= 400:
            raise config.error("[%s]: full_steps_per_rotation %d is not a"
                               " two-phase motor's (4 full steps per pole"
                               " pair, 1-100 pole pairs)"
                               % (self.stepper_name, self.full_steps))
        self.pole_pairs = self.full_steps // 4
        # Motor constants, SI units, the firmware's ranges
        self.rs = config.getfloat('phase_resistance', minval=0.1,
                                  maxval=20.)
        self.ls = config.getfloat('phase_inductance', minval=0.0001,
                                  maxval=0.05)
        self.ke = config.getfloat('torque_constant', minval=0.001, maxval=2.)
        self.bus_voltage = config.getfloat('bus_voltage', 24., minval=20.,
                                           maxval=28.)
        self.mode = config.getchoice('mode', list(MODES), 'open_loop')
        self.stagec = None
        if self.mode == 'hybrid':
            up = config.getfloat('crossover_speed', 2.5, above=0.,
                                 maxval=20.)
            down = config.getfloat('crossover_down', 2.0, above=0.,
                                   below=up)
            self.stagec = {
                'up': up, 'down': down,
                'stall_angle': config.getfloat('stall_angle', 75., above=0.,
                                               maxval=180.),
                'stall_time': config.getfloat('stall_time', 0.0005,
                                              minval=0.0001, maxval=0.1),
                'stall_min_speed': config.getfloat('stall_min_speed', 1.,
                                                   minval=0., maxval=20.),
                'stall_shutdown': config.getboolean('stall_shutdown', True),
                'primed_time': config.getfloat('primed_time', 0., minval=0.,
                                               maxval=0.1),
                'dead_time_loss': config.getfloat('dead_time_loss', 0.,
                                                  minval=0., maxval=3.),
            }
        self.lead = config.getfloat('lead', DEFAULT_LEAD,
                                    minval=MIN_LEAD, maxval=MAX_LEAD)
        self.max_current = MAX_RUN_CURRENT[self.channel]
        self.run_current = config.getfloat('run_current',
                                           minval=MIN_RUN_CURRENT,
                                           maxval=self.max_current)
        # Above zero: Z sits on a geared lead screw
        self.hold_current = config.getfloat('hold_current',
                                            self.run_current, above=0.,
                                            maxval=self.run_current)
        read = [self._read_ripple(config, k) for k in range(1, RIPPLE_K + 1)]
        # per harmonic, each term a (forward, reverse) pair of (cos, sin):
        self.ripple = [r[0] for r in read]   # constants
        self.knots = [r[1] for r in read]    # schedules [(mm/s, fwd, rev)]
        self.sense_offset = self._read_offset(config)
        self.hold_delay = config.getfloat('hold_delay', 0.5, minval=0.,
                                          maxval=MAX_HOLD_DELAY)
        self._read_speed_limit(config, sconfig)
        self.mcu = self.stepper = None
        self.oid = None
        self.set_current_cmd = self.query_cmd = None
        self.ripple_cmd = self.offset_cmd = self.set_offset_cmd = None
        self.knot_cmd = None
        self.stagec_query_cmd = self.identify_cmd = None
        self.fallback_cmd = None
        self.missed_cmd = None
        self.dropped_cmd = None
        self.handover_cmd = None
        self.clock_freq = 0.
        self.status = {}
        self.last_warned = None
        self.query_timer = None
        # One motor_query at a time: Klipper's query helper registers its
        # response handler by name and oid, and a second query running at
        # the same time (the status timer and MOTOR_STATUS) removed the
        # first one's handler (KeyError, a shutdown)
        self.query_mutex = self.reactor.mutex()
        self.printer.load_object(config, 'force_move')
        self.printer.load_object(config, 'creator5_ripple_calibrate')
        self.printer.register_event_handler("klippy:mcu_identify",
                                            self._handle_mcu_identify)
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_mux_command("MOTOR_SET_CURRENT", "STEPPER",
                                   self.stepper_name,
                                   self.cmd_MOTOR_SET_CURRENT,
                                   desc=self.cmd_MOTOR_SET_CURRENT_help)
        gcode.register_mux_command("MOTOR_STATUS", "STEPPER",
                                   self.stepper_name, self.cmd_MOTOR_STATUS,
                                   desc=self.cmd_MOTOR_STATUS_help)
        gcode.register_mux_command("MOTOR_PROBE", "STEPPER",
                                   self.stepper_name, self.cmd_MOTOR_PROBE,
                                   desc=self.cmd_MOTOR_PROBE_help)
        gcode.register_mux_command("MOTOR_SENSE_OFFSET", "STEPPER",
                                   self.stepper_name,
                                   self.cmd_MOTOR_SENSE_OFFSET,
                                   desc=self.cmd_MOTOR_SENSE_OFFSET_help)
        gcode.register_mux_command("MOTOR_RIPPLE", "STEPPER",
                                   self.stepper_name, self.cmd_MOTOR_RIPPLE,
                                   desc=self.cmd_MOTOR_RIPPLE_help)
        if self.stagec is not None:
            gcode.register_mux_command("MOTOR_IDENTIFY", "STEPPER",
                                       self.stepper_name,
                                       self.cmd_MOTOR_IDENTIFY,
                                       desc=self.cmd_MOTOR_IDENTIFY_help)
        self.probe_cmd = None
        self.probe_wait = None

    @staticmethod
    def parse_ripple_pair(text):
        """'cos, sin' (mrad) -> pair; ValueError if not that."""
        pair = tuple(float(v) for v in text.split(','))
        if len(pair) != 2:
            raise ValueError("two numbers, cos and sin (mrad)")
        if max(abs(v) for v in pair) > RIPPLE_MAX_MRAD:
            raise ValueError("within %.0f mrad" % (RIPPLE_MAX_MRAD,))
        return pair

    @classmethod
    def parse_ripple_dirs(cls, text):
        """'cos, sin' (both directions) or 'cos, sin / cos, sin' (forward /
        reverse) -> (fwd, rev) pairs; ValueError if not that."""
        parts = text.split('/')
        if len(parts) > 2:
            raise ValueError("'cos, sin' or 'cos, sin / cos, sin'")
        pairs = tuple(cls.parse_ripple_pair(p) for p in parts)
        return (pairs[0], pairs[-1])

    @classmethod
    def parse_ripple_schedule(cls, text):
        """Lines (or '|'-separated) 'mm/s: cos, sin [/ cos, sin]' ->
        [(v, fwd, rev)]; ValueError if not that. '|', not ';': Klipper
        cuts a G-code line at its first ';' (a comment), quoted or not"""
        knots = []
        for item in text.replace('|', '\n').split('\n'):
            if not item.strip():
                continue
            v, sep, rest = item.partition(':')
            if not sep:
                raise ValueError("'%s': mm/s: cos, sin" % (item.strip(),))
            v = float(v)
            if v <= 0. or (knots and v <= knots[-1][0]):
                raise ValueError("speeds above 0 and rising")
            knots.append((v,) + cls.parse_ripple_dirs(rest))
        if not 1 <= len(knots) <= RIPPLE_KNOTS:
            raise ValueError("1 to %d speeds" % (RIPPLE_KNOTS,))
        return knots

    @classmethod
    def _read_ripple(cls, config, k):
        """ripple_K: a constant, or a schedule by speed (then the constant
        is 0) -> ((fwd, rev), knots); default_ripple_K when it is unset"""
        # Both read: Klipper refuses an option nothing reads, and a
        # printer's own ripple_K leaves the shipped default unused
        default = config.get('default_ripple_%d' % (k,), None)
        option = 'ripple_%d' % (k,)
        text = config.get(option, None)
        if text is None:
            option, text = 'default_ripple_%d' % (k,), default
        try:
            if text is None:
                return ZERO_TERM, []
            if ':' in text:
                return ZERO_TERM, cls.parse_ripple_schedule(text)
            return cls.parse_ripple_dirs(text), []
        except ValueError as e:
            raise config.error("%s: %s" % (option, e))

    def ripple_hz(self, speed):
        """Electrical Hz at a motor speed (mm/s)"""
        return speed / self.travel_per_rev * self.pole_pairs

    def fw_dirs(self):
        """The firmware's directions for forward and reverse (Klipper's
        position counting up, down): swapped on an inverted dir pin"""
        inverted = self.stepper is not None and \
            self.stepper.get_dir_inverted()[0]
        return (FW_REV, FW_FWD) if inverted else (FW_FWD, FW_REV)

    def knot_args(self, knots):
        """[(dir, i, hz, cos, sin)] for the firmware: one schedule for both
        directions when they agree, else one each; ValueError if two
        speeds round to one hz"""
        hzs = []
        for v, _, _ in knots:
            hz = int(round(self.ripple_hz(v)))
            if hz < 1 or hz > 65535 or (hzs and hz <= hzs[-1]):
                raise ValueError("%.1f mm/s: %d Hz electrical, not usable"
                                 % (v, hz))
            hzs.append(hz)
        if all(f == r for _, f, r in knots):
            return [(FW_BOTH, i, hz) + self.ripple_counts(kn[1])
                    for i, (hz, kn) in enumerate(zip(hzs, knots))]
        out = []
        for side, d in enumerate(self.fw_dirs()):
            out += [(d, i, hz) + self.ripple_counts(kn[1 + side])
                    for i, (hz, kn) in enumerate(zip(hzs, knots))]
        return out

    def term_args(self, term):
        """[(dir, cos, sin)] for the firmware's constant"""
        fwd, rev = term
        if fwd == rev:
            return [(FW_BOTH,) + self.ripple_counts(fwd)]
        return [(d,) + self.ripple_counts(p)
                for d, p in zip(self.fw_dirs(), (fwd, rev))]

    def set_ripple(self, k, term):
        """Harmonic k's constant (a (fwd, rev) pair of pairs), live (drops
        its schedule)"""
        term = (tuple(term[0]), tuple(term[1]))
        for a in self.term_args(term):
            self.ripple_cmd.send([self.oid, k] + list(a))
        self.ripple[k - 1] = term
        self.knots[k - 1] = []

    def set_ripple_schedule(self, k, knots):
        """Harmonic k by speed ([(v, fwd, rev)]), live; ValueError if
        unusable"""
        if self.knot_cmd is None:
            raise ValueError("the firmware has no ripple schedule"
                             " (motor_set_ripple_knot)")
        args = self.knot_args(knots)
        for a in args:
            self.knot_cmd.send([self.oid, k] + list(a))
        self.knots[k - 1] = [(v, tuple(f), tuple(r)) for v, f, r in knots]
        self.ripple[k - 1] = ZERO_TERM

    @staticmethod
    def term_text(fwd, rev):
        if fwd == rev:
            return "%.1f, %.1f" % fwd
        return "%.1f, %.1f / %.1f, %.1f" % (fwd + rev)

    def ripple_text(self):
        """The correction in use, for reports"""
        terms = []
        for k in range(1, RIPPLE_K + 1):
            if self.knots[k - 1]:
                terms.append("%d by speed: %s" % (k, ", ".join(
                    "%.0f mm/s (%s)" % (v, self.term_text(f, r))
                    for v, f, r in self.knots[k - 1])))
            elif self.ripple[k - 1] != ZERO_TERM:
                terms.append("%d: %s" % (k, self.term_text(
                    *self.ripple[k - 1])))
        return "; ".join(terms) or "off"

    def ripple_options(self):
        """{option: value} as the config takes them (SAVE_CONFIG)"""
        opts = {}
        for k in range(1, RIPPLE_K + 1):
            if self.knots[k - 1]:
                opts['ripple_%d' % (k,)] = "\n" + "\n".join(
                    "%.0f: %s" % (v, self.term_text(f, r))
                    for v, f, r in self.knots[k - 1])
            else:
                opts['ripple_%d' % (k,)] = self.term_text(
                    *self.ripple[k - 1])
        # the ripple terms hold for the offset they were found with
        # (1x is mostly the offset's error): kept together
        if self.sense_offset is not None:
            opts['sense_offset'] = "%d, %d" % self.sense_offset
        return opts

    def read_offset(self):
        """The firmware's sense offset: (a_ma, b_ma, learned_ms)"""
        with self.query_mutex:
            params = self.offset_cmd.send([self.oid])
        return params['a_ma'], params['b_ma'], params['learned_ms']

    def set_offset(self, a, b, learn):
        """The sense offset (mA), fixed, or learned on from there"""
        self.set_offset_cmd.send([self.oid, a, b, 1 if learn else 0])
        self.sense_offset = None if learn else (a, b)

    @staticmethod
    def _read_offset(config):
        text = config.get('sense_offset', None)
        if text is None:
            return None
        try:
            pair = tuple(int(round(float(v))) for v in text.split(','))
        except ValueError:
            pair = ()
        if len(pair) != 2:
            raise config.error("sense_offset: two numbers, phases A and B"
                               " (mA)")
        if max(abs(v) for v in pair) > OFFSET_MAX_MA:
            raise config.error("sense_offset: within %d mA"
                               % (OFFSET_MAX_MA,))
        return pair

    @staticmethod
    def ripple_counts(pair):
        return tuple(int(round(v * 10.)) for v in pair)

    def _channel_from_pins(self, config, sconfig):
        """The channel whose motor<N> pins the stepper uses: step, dir and
        enable all of the same N, enable not inverted."""
        name = self.stepper_name
        found = {}
        for option, kind in (('step_pin', 'step'), ('dir_pin', 'dir'),
                             ('enable_pin', 'enable')):
            desc = sconfig.get(option, None, note_valid=False)
            if desc is None:
                raise config.error("[%s]: %s must be motor<N>_%s"
                                   % (name, option, kind))
            chip, pin, inverted = parse_pin(desc)
            mp = motor_pin(chip, pin)
            if mp is None or mp[1] != kind:
                raise config.error(
                    "[%s]: %s %s is not a motor control pin (main board"
                    " motor0-%d_%s)" % (name, option, desc, CHANNELS - 1,
                                        kind))
            if kind == 'enable' and inverted:
                raise config.error("[%s]: enable_pin must not be inverted"
                                   " (the motor is on while the pin is 1)"
                                   % (name,))
            found[kind] = mp[0]
        if len(set(found.values())) != 1:
            raise config.error(
                "[%s]: step_pin, dir_pin and enable_pin must be one motor's"
                " (motor%d_step, motor%d_dir, motor%d_enable)"
                % ((name,) + (found['step'],) * 3))
        return found['step']

    def _read_speed_limit(self, config, sconfig):
        """The open-loop speed cap (above): the motor's travel per turn
        and the toolhead's velocity limit it must stay under; the config
        is refused when the run current's cap is below it."""
        rd = sconfig.getfloat('rotation_distance', note_valid=False)
        gear = parse_gear_ratio(sconfig.get('gear_ratio', None,
                                            note_valid=False))
        if not rd or rd <= 0. or gear is None:
            raise config.error("[%s]: rotation_distance/gear_ratio not"
                               " usable" % (self.stepper_name,))
        self.travel_per_rev = abs(rd) / gear
        pconfig = config.getsection('printer')
        kin = pconfig.get('kinematics', None, note_valid=False)
        max_v = pconfig.getfloat('max_velocity', None, note_valid=False)
        if self.stepper_name.startswith('stepper_z'):
            self.speed_factor = 1.
            self.limit_option = 'max_z_velocity'
            max_v = pconfig.getfloat('max_z_velocity', max_v,
                                     note_valid=False)
        else:
            # CoreXY: each motor runs at |vx +- vy|, up to sqrt(2) times
            # the toolhead's speed; limited_corexy holds each motor to
            # max_velocity itself
            self.speed_factor = math.sqrt(2.) if kin == 'corexy' else 1.
            self.limit_option = 'max_velocity'
        self.config_velocity = max_v
        if max_v is not None:
            err = self.check_speed(self.run_current, max_v)
            if err:
                raise config.error("[%s]: %s" % (config.get_name(), err))

    def speed_cap(self, run_current):
        """The toolhead velocity limit (mm/s) open loop allows at
        RUN_CURRENT, with the margin; no limit with the motor off"""
        if self.mode == 'off':
            return float('inf')
        if self.mode == 'hybrid':
            top = hybrid_top_speed(self.rs, self.ls, self.ke,
                                   DRIVE_SHARE * self.bus_voltage,
                                   run_current, self.full_steps,
                                   self.travel_per_rev)
            return top / self.speed_factor
        top = open_loop_top_speed(self.rs, self.ls, self.ke,
                                  DRIVE_SHARE * self.bus_voltage,
                                  run_current, self.full_steps,
                                  self.travel_per_rev)
        return OPEN_LOOP_MARGIN * top / self.speed_factor

    def check_speed(self, run_current, velocity):
        """An error text when VELOCITY (the toolhead's limit for this
        motor's axis) is above the cap at RUN_CURRENT, else None"""
        cap = self.speed_cap(run_current)
        if velocity <= cap:
            return None
        if self.mode == 'hybrid':
            return ("%s %.1f mm/s is above the closed-loop speed cap at run"
                    " current %.3f A: %.1f mm/s (the voltage reaches %d%% of"
                    " %.2f V with the field weakening at its limit%s;"
                    " docs/creator5/stagec.md, section 5). Lower %s"
                    % (self.limit_option, velocity, run_current, cap,
                       round(HYBRID_SHARE * 100),
                       DRIVE_SHARE * self.bus_voltage,
                       ", over sqrt(2) for CoreXY" if self.speed_factor > 1.
                       else "", self.limit_option))
        return ("%s %.1f mm/s is above the open-loop speed cap at run"
                " current %.3f A: %.1f mm/s (%d%% of the motor's top"
                " speed on %.2f V%s; docs/creator5/stepglue.md, section 4)."
                " Lower %s or the run current; the cap rises with closed"
                " loop (stage C)"
                % (self.limit_option, velocity, run_current, cap,
                   round(OPEN_LOOP_MARGIN * 100),
                   DRIVE_SHARE * self.bus_voltage,
                   ", over sqrt(2) for CoreXY" if self.speed_factor > 1.
                   else "", self.limit_option))

    def _velocity_now(self):
        """The toolhead's velocity limit for this motor's axis now"""
        if not self.stepper_name.startswith('stepper_z'):
            toolhead = self.printer.lookup_object('toolhead', None)
            if toolhead is not None:
                return toolhead.get_max_velocity()[0]
        return self.config_velocity

    def _handle_mcu_identify(self):
        force_move = self.printer.lookup_object('force_move')
        self.stepper = force_move.lookup_stepper(self.stepper_name)
        self.mcu = self.stepper.get_mcu()
        # Every toggle of the step pin is a step: ask for "step on both
        # edges" as Klipper's TMC drivers do (checked in _build_config)
        self.stepper.setup_default_pulse_duration(.000000100, True)
        # Steppers register theirs while the config is read, so this one
        # runs after them: config_motor follows config_stepper
        self.mcu.register_config_callback(self._build_config)

    def _check_firmware(self):
        """Kiln's motor control must be in the MCU's dictionary."""
        error = self.printer.config_error
        section = "[creator5_motor %s]" % (self.stepper_name,)
        if self.mcu.try_lookup_command(STOCK_CMD) is not None:
            raise error("%s: MCU '%s' runs Flashforge's firmware; its motors"
                        " are set up by [creator5_mclib], not this module"
                        % (section, self.mcu.get_name()))
        stepglue = self.mcu.get_constants().get('STEPGLUE')
        if stepglue is None or int(stepglue) != 1:
            raise error("%s: MCU '%s' has no motor control (no STEPGLUE):"
                        " not Kiln's main board firmware built with"
                        " --stage-b" % (section, self.mcu.get_name()))
        fmts = [CMD_CONFIG, CMD_CURRENT, CMD_MODE, CMD_QUERY]
        if self.mode == 'hybrid':
            stagec = self.mcu.get_constants().get('STEPGLUE_STAGEC')
            if stagec is None or int(stagec) != 1:
                raise error("%s: mode hybrid needs stage C in the firmware"
                            " of MCU '%s' (no STEPGLUE_STAGEC)"
                            % (section, self.mcu.get_name()))
            fmts += [CMD_STAGEC_CONFIG, CMD_STAGEC_IDENTIFY, CMD_STAGEC_QUERY,
                     CMD_STAGEC_SET_MOTOR, CMD_STAGEC_FALLBACK,
                     CMD_STAGEC_MISSED, CMD_STAGEC_DROPPED,
                     CMD_STAGEC_HANDOVER]
        for fmt in fmts:
            if self.mcu.try_lookup_command(fmt) is None:
                raise error("%s: MCU '%s' has no '%s'"
                            % (section, self.mcu.get_name(),
                               fmt.split()[0]))

    def config_cmds(self, oid):
        """The setup, in the order the firmware wants it."""
        cmds = [
            "config_motor oid=%d channel=%d microsteps=%d pole_pairs=%d"
            " r_mohm=%d l_uh=%d ke_uvs=%d lead_us=%d"
            % (oid, self.channel, self.microsteps, self.pole_pairs,
               round(self.rs * 1000.), round(self.ls * 1e6),
               round(self.ke * 1e6), round(self.lead * 1e6)),
            "motor_set_current oid=%d run_ma=%d hold_ma=%d hold_delay_ms=%d"
            % ((oid,) + self._current_args(self.run_current,
                                           self.hold_current)),
            "motor_set_mode oid=%d mode=%d" % (oid, MODES[self.mode]),
        ]
        # The ripple terms aren't here: sent after the config (ripple_sends),
        # see _handle_connect
        if self.sense_offset is not None:
            cmds.append("motor_set_offset oid=%d a_ma=%d b_ma=%d learn=0"
                        % ((oid,) + self.sense_offset))
        sc = self.stagec
        if sc is not None:
            # After motor_set_mode, which sets stage C up
            cmds.append(
                "motor_stagec_config oid=%d up_crps=%d down_crps=%d"
                " stall_deg=%d stall_dms=%d stall_min_crps=%d stall_fault=%d"
                " primed_ms=%d"
                % (oid, round(sc['up'] * 100.), round(sc['down'] * 100.),
                   round(sc['stall_angle']), round(sc['stall_time'] * 1e4),
                   round(sc['stall_min_speed'] * 100.),
                   1 if sc['stall_shutdown'] else 0,
                   round(sc['primed_time'] * 1000.)))
            # The model stage C uses: the configured values, not an
            # identification at wherever the rotor happens to rest
            cmds.append(
                "motor_stagec_set_motor oid=%d r_uohm=%d l_nh=%d ke_uvs=%d"
                " vdt_mv=%d"
                % (oid, round(self.rs * 1e6), round(self.ls * 1e9),
                   round(self.ke * 1e6), round(sc['dead_time_loss'] * 1e3)))
        return cmds

    def ripple_sends(self, clear=False):
        """The ripple terms as [(knot, args)], knot False for
        motor_set_ripple (a constant), True for motor_set_ripple_knot;
        args after the oid. clear: zero constants too (a constant drops
        the harmonic's schedule in the firmware)"""
        out = []
        for k, (term, knots) in enumerate(zip(self.ripple, self.knots), 1):
            if knots:
                out += [(True, [k] + list(a)) for a in self.knot_args(knots)]
            elif term != ZERO_TERM or clear:
                out += [(False, [k] + list(a)) for a in self.term_args(term)]
        return out

    def ripple_cmds(self, oid):
        """ripple_sends() as command text"""
        return [("motor_set_ripple_knot oid=%d harmonic=%d dir=%d knot=%d"
                 " hz=%d cos=%d sin=%d" if knot else
                 "motor_set_ripple oid=%d harmonic=%d dir=%d cos=%d sin=%d")
                % tuple([oid] + a) for knot, a in self.ripple_sends()]

    def _handle_connect(self):
        """The ripple terms, after the config: a few hundred knots in the
        config itself held it up long enough that commands timed from its
        start (queue_digital_out) reached the MCU late, a 'Timer too close'
        shutdown at every start (R9, docs/creator5/stepglue.md section 12).
        Every harmonic is sent, zeros too: an MCU kept over a RESTART still
        has the terms last set."""
        if self.ripple_cmd is None:
            return
        for knot, a in self.ripple_sends(clear=True):
            (self.knot_cmd if knot else self.ripple_cmd).send([self.oid] + a)

    def _current_args(self, run_current, hold_current):
        return (round(run_current * 1000.), round(hold_current * 1000.),
                round(self.hold_delay * 1000.))

    def _build_config(self):
        self._check_firmware()
        _, both_edges = self.stepper.get_pulse_duration()
        if not both_edges:
            raise self.printer.config_error(
                "[%s]: step_pulse_duration must be unset (or at most 100ns):"
                " the motor control counts every toggle of the step pin as"
                " a step" % (self.stepper_name,))
        for wanted, fmt, what in (
                (any(t != ZERO_TERM for t in self.ripple), CMD_RIPPLE,
                 "ripple_N set, but MCU '%s' has no ripple correction"
                 " (motor_set_ripple)"),
                (any(self.knots), CMD_RIPPLE_KNOT,
                 "ripple_N by speed, but MCU '%s' has no ripple schedule"
                 " (motor_set_ripple_knot)"),
                (self.sense_offset is not None, CMD_OFFSET,
                 "sense_offset set, but MCU '%s' can't fix the offset"
                 " (motor_set_offset)")):
            if wanted and self.mcu.try_lookup_command(fmt) is None:
                raise self.printer.config_error(
                    "[creator5_motor %s]: " % (self.stepper_name,)
                    + what % (self.mcu.get_name(),))
        for k, knots in enumerate(self.knots, 1):
            try:
                self.knot_args(knots)
            except ValueError as e:
                raise self.printer.config_error(
                    "[creator5_motor %s]: ripple_%d: %s"
                    % (self.stepper_name, k, e))
        self.oid = self.mcu.create_oid()
        for cmd in self.config_cmds(self.oid):
            self.mcu.add_config_cmd(cmd)
        self.set_current_cmd = self.mcu.lookup_command(CMD_CURRENT)
        self.query_cmd = self.mcu.lookup_query_command(CMD_QUERY, RESP_STATUS,
                                                       oid=self.oid)
        self.clock_freq = self.mcu.get_constant_float('CLOCK_FREQ')
        if self.mcu.try_lookup_command(CMD_RIPPLE) is not None:
            self.ripple_cmd = self.mcu.lookup_command(CMD_RIPPLE)
            self.offset_cmd = self.mcu.lookup_query_command(
                CMD_QUERY_OFFSET, RESP_OFFSET, oid=self.oid)
        if self.mcu.try_lookup_command(CMD_OFFSET) is not None:
            self.set_offset_cmd = self.mcu.lookup_command(CMD_OFFSET)
        if self.mcu.try_lookup_command(CMD_RIPPLE_KNOT) is not None:
            self.knot_cmd = self.mcu.lookup_command(CMD_RIPPLE_KNOT)
        if self.stagec is not None:
            self.stagec_query_cmd = self.mcu.lookup_query_command(
                CMD_STAGEC_QUERY, RESP_STAGEC_STATUS, oid=self.oid)
            self.identify_cmd = self.mcu.lookup_query_command(
                CMD_STAGEC_IDENTIFY, RESP_STAGEC_IDENTIFY, oid=self.oid)
            self.fallback_cmd = self.mcu.lookup_query_command(
                CMD_STAGEC_FALLBACK, RESP_STAGEC_FALLBACK, oid=self.oid)
            self.missed_cmd = self.mcu.lookup_query_command(
                CMD_STAGEC_MISSED, RESP_STAGEC_MISSED, oid=self.oid)
            self.dropped_cmd = self.mcu.lookup_query_command(
                CMD_STAGEC_DROPPED, RESP_STAGEC_DROPPED, oid=self.oid)
            self.handover_cmd = self.mcu.lookup_query_command(
                CMD_STAGEC_HANDOVER, RESP_STAGEC_HANDOVER, oid=self.oid)
        if self.mcu.try_lookup_command(CMD_PROBE) is not None:
            self.probe_cmd = self.mcu.lookup_command(CMD_PROBE)
            # One handler per MCU for every channel's results (the last
            # registration of a name wins), handing each to its section;
            # kept on the MCU object, which a RESTART makes anew
            waiters = getattr(self.mcu, 'creator5_probe_waiters', None)
            if waiters is None:
                waiters = self.mcu.creator5_probe_waiters = {}
                self.mcu.register_serial_response(
                    lambda params, w=waiters: _probe_result(w, params),
                    RESP_PROBE)
            waiters[self.channel] = self

    def _handle_ready(self):
        if self.query_cmd is None or self.mcu.is_fileoutput():
            return
        self.query_timer = self.reactor.register_timer(
            self._query_event, self.reactor.monotonic() + QUERY_INTERVAL)

    def query(self):
        """Ask the firmware for the motor's status; returns the decoded
        dict (also kept for get_status)."""
        with self.query_mutex:
            params = self.query_cmd.send([self.oid])
        self.status = decode_status(params, self.clock_freq)
        return self.status

    def _query_event(self, eventtime):
        try:
            st = self.query()
        except self.printer.command_error:
            return eventtime + QUERY_INTERVAL
        if st['saturated'] and (self.last_warned is None
                                or self.last_warned + 60. < eventtime):
            logging.warning(
                "creator5_motor %s: current cut by the bus voltage in %d"
                " control periods (open loop above its top speed at %.3f A;"
                " docs/creator5/stepglue.md, section 4)",
                self.stepper_name, st['saturated'], self.run_current)
            self.last_warned = eventtime
        return eventtime + QUERY_INTERVAL

    def check_currents(self, run_current, hold_current):
        """Raise ValueError unless the pair is within the limits."""
        if not MIN_RUN_CURRENT <= run_current <= self.max_current:
            raise ValueError("CURRENT %.3f A outside %.1f-%.2f A"
                             % (run_current, MIN_RUN_CURRENT,
                                self.max_current))
        if not 0. < hold_current <= run_current:
            raise ValueError("HOLDCURRENT %.3f A outside 0 < HOLDCURRENT"
                             " <= CURRENT (%.3f A)"
                             % (hold_current, run_current))

    cmd_MOTOR_RIPPLE_help = ("Set (HARMONIC= COS= SIN=, mrad electrical, or"
                             " HARMONIC= SCHEDULE=\"mm/s: cos, sin | ...\" by"
                             " speed) or report a main board motor's"
                             " ripple correction and its sense offset")

    def cmd_MOTOR_RIPPLE(self, gcmd):
        if self.ripple_cmd is None:
            raise gcmd.error("%s: the firmware has no ripple correction"
                             % (self.stepper_name,))
        k = gcmd.get_int('HARMONIC', None, minval=1, maxval=RIPPLE_K)
        schedule = gcmd.get('SCHEDULE', None)
        if schedule is not None:
            if k is None:
                raise gcmd.error("SCHEDULE needs HARMONIC=")
            try:
                self.set_ripple_schedule(
                    k, self.parse_ripple_schedule(schedule))
            except ValueError as e:
                raise gcmd.error("%s: SCHEDULE: %s" % (self.stepper_name, e))
        elif k is not None:
            lim = RIPPLE_MAX_MRAD
            pair = (gcmd.get_float('COS', 0., minval=-lim, maxval=lim),
                    gcmd.get_float('SIN', 0., minval=-lim, maxval=lim))
            self.set_ripple(k, (pair, pair))
        with self.query_mutex:
            params = self.offset_cmd.send([self.oid])
        gcmd.respond_info(
            "%s ripple (mrad electrical, cos, sin): %s; sense offset %+d /"
            " %+d mA (learned over %.1f s)"
            % (self.stepper_name, self.ripple_text(),
               params['a_ma'], params['b_ma'],
               params['learned_ms'] / 1000.))

    cmd_MOTOR_SENSE_OFFSET_help = ("Fix a main board motor's current sense"
                                   " offset (A= B= mA, LEARN=0) or let it be"
                                   " learned again (LEARN=1)")

    def cmd_MOTOR_SENSE_OFFSET(self, gcmd):
        if self.set_offset_cmd is None or self.offset_cmd is None:
            raise gcmd.error("%s: the firmware can't fix the sense offset"
                             % (self.stepper_name,))
        with self.query_mutex:
            now = self.offset_cmd.send([self.oid])
        lim = OFFSET_MAX_MA
        a = gcmd.get_int('A', now['a_ma'], minval=-lim, maxval=lim)
        b = gcmd.get_int('B', now['b_ma'], minval=-lim, maxval=lim)
        learn = gcmd.get_int('LEARN', 0, minval=0, maxval=1)
        self.set_offset(a, b, learn)
        gcmd.respond_info("%s sense offset %+d / %+d mA, %s"
                          % (self.stepper_name, a, b,
                             "learned from here" if learn else "fixed"))

    cmd_MOTOR_SET_CURRENT_help = ("Set or report a main board motor's run"
                                  " and hold current (amps)")

    def cmd_MOTOR_SET_CURRENT(self, gcmd):
        run_current = gcmd.get_float('CURRENT', None)
        hold_current = gcmd.get_float('HOLDCURRENT', None)
        if run_current is not None or hold_current is not None:
            if run_current is None:
                run_current = self.run_current
            if hold_current is None:
                hold_current = min(self.hold_current, run_current)
            try:
                self.check_currents(run_current, hold_current)
            except ValueError as e:
                raise gcmd.error("MOTOR_SET_CURRENT %s: %s"
                                 % (self.stepper_name, e))
            velocity = self._velocity_now()
            err = (self.check_speed(run_current, velocity)
                   if velocity is not None else None)
            if err:
                raise gcmd.error("MOTOR_SET_CURRENT %s: %s"
                                 % (self.stepper_name, err))
            if self.set_current_cmd is None:
                raise gcmd.error("MOTOR_SET_CURRENT %s: the main board is"
                                 " not configured" % (self.stepper_name,))
            # Change it between moves, not during one
            self.printer.lookup_object('toolhead').wait_moves()
            self.set_current_cmd.send(
                [self.oid] + list(self._current_args(run_current,
                                                     hold_current)))
            self.run_current, self.hold_current = run_current, hold_current
        gcmd.respond_info("%s: run current %.3f A, hold current %.3f A"
                          " (limit %.2f A)"
                          % (self.stepper_name, self.run_current,
                             self.hold_current, self.max_current))

    cmd_MOTOR_STATUS_help = "Report a main board motor's state"

    def cmd_MOTOR_STATUS(self, gcmd):
        if self.query_cmd is None:
            raise gcmd.error("MOTOR_STATUS %s: the main board is not"
                             " configured" % (self.stepper_name,))
        st = self.query()
        gcmd.respond_info(
            "%s (channel %d, %s): %s%s; position %d steps, peak %.3f A,"
            " longest control period %.1f us, extrapolated %d, current cut"
            " by the bus voltage %d (since the last query)"
            % (self.stepper_name, self.channel, self.mode,
               ", ".join(st['flags']) or "not configured",
               "; fault: " + st['fault'] if st['fault'] else "",
               st['position'], st['peak_current'], st['loop_time'] * 1e6,
               st['extrapolated'], st['saturated'])
            + self._offset_text())
        if self.stagec_query_cmd is not None:
            with self.query_mutex:
                params = self.stagec_query_cmd.send([self.oid])
            sc = decode_stagec_status(params)
            gcmd.respond_info(
                "%s stage C: %s%s; load angle %.1f deg (largest %.1f),"
                " R %.3f ohm, L %.2f mH, ke %.4f V s/rad, dead-time loss"
                " %.2f V; handovers %d (re-closed mid-blend %d), fallbacks %d,"
                " stalls %d (since the last query)"
                % (self.stepper_name, sc['state'],
                   "".join(", " + f for f in sc['flags']),
                   sc['load_angle'], sc['max_load_angle'], sc['r'],
                   sc['l'] * 1e3, sc['ke'], sc['vdt'], sc['handovers'],
                   sc['reclosures'], sc['fallbacks'], sc['stalls']))
            gcmd.respond_info(self._fallback_text())
            gcmd.respond_info(self._missed_text())
            gcmd.respond_info(self._dropped_text())
            gcmd.respond_info(self._handover_text())

    def _offset_text(self):
        # read only (MOTOR_SENSE_OFFSET sets it)
        if self.offset_cmd is None:
            return ""
        with self.query_mutex:
            params = self.offset_cmd.send([self.oid])
        return ("; sense offset %+d / %+d mA (learned %d ms)"
                % (params['a_ma'], params['b_ma'], params['learned_ms']))

    def _fallback_text(self):
        with self.query_mutex:
            params = self.fallback_cmd.send([self.oid])
        fb = decode_stagec_fallback(params, self.pole_pairs,
                                    self.travel_per_rev)
        if fb is None:
            return "%s stage C: no fallback since start-up" % (
                self.stepper_name,)
        return ("%s stage C: last fallback (#%d since start-up) at motor"
                " speed %.1f mm/s, acceleration %.0f mm/s^2: %s; load angle"
                " %.1f deg, flux %.0f %% of expected"
                % (self.stepper_name, fb['count'], fb['speed'], fb['accel'],
                   ", ".join(fb['why']) or "no reason recorded",
                   fb['load_angle'], fb['flux_ratio'] * 100.))

    def _missed_text(self):
        with self.query_mutex:
            params = self.missed_cmd.send([self.oid])
        mh = decode_stagec_missed(params, self.pole_pairs,
                                  self.travel_per_rev, CONTROL_HZ)
        if mh is None:
            return "%s stage C: no missed handover since start-up" % (
                self.stepper_name,)
        held = ", ".join("%s %.1f ms" % b for b in mh['blocked'])
        return ("%s stage C: last missed handover (#%d since start-up):"
                " %.1f ms above the handover speed, up to %.1f mm/s,"
                " acceleration up to %.0f mm/s^2, stayed open loop: %s;"
                " longest confident run %.1f ms of the %.1f ms needed"
                % (self.stepper_name, mh['count'], mh['time'], mh['speed'],
                   mh['accel'], held or "no reason recorded",
                   mh['confident'], mh['confident_needed']))

    def _handover_text(self):
        with self.query_mutex:
            params = self.handover_cmd.send([self.oid])
        ho = decode_stagec_handover(params, self.pole_pairs,
                                    self.travel_per_rev, CONTROL_HZ)
        if ho is None:
            return "%s stage C: no handover since start-up" % (
                self.stepper_name,)
        how = []
        if ho['primed']:
            how.append("primed start")
        if not ho['stepping']:
            how.append("no steps arriving")
        return ("%s stage C: last handover (#%d since start-up): decided at"
                " %.1f mm/s (filtered); commanded %.1f mm/s then, peak %.1f"
                " mm/s over the last 1.6-3.2 ms, filtered %.1f mm/s,"
                " acceleration %.0f mm/s^2; confident %.1f ms%s"
                % (self.stepper_name, ho['count'], ho['decision_speed'],
                   ho['raw_speed'], ho['peak_speed'], ho['speed'],
                   ho['accel'], ho['confident'],
                   "; " + ", ".join(how) if how else ""))

    def _dropped_text(self):
        with self.query_mutex:
            params = self.dropped_cmd.send([self.oid])
        dr = decode_stagec_dropped(params, self.pole_pairs,
                                   self.travel_per_rev, CONTROL_HZ)
        if dr is None:
            return "%s stage C: no dropped re-close since start-up" % (
                self.stepper_name,)
        if dr['fast']:
            held = ", ".join("%s %.1f ms" % b for b in dr['blocked'])
            back = ("%.1f ms of it above the handover speed, not re-closed:"
                    " %s; longest confident run %.1f ms"
                    % (dr['fast'], held or "no reason recorded",
                       dr['confident']))
        else:
            back = "never back above the handover speed in it"
        return ("%s stage C: last dropped re-close (#%d since start-up):"
                " the blend to open loop ran out at %.1f mm/s, acceleration"
                " %.0f mm/s^2; %s; open loop %.1f ms until the handover"
                % (self.stepper_name, dr['count'], dr['speed'], dr['accel'],
                   back, dr['open']))

    cmd_MOTOR_IDENTIFY_help = ("Measure a main board motor's resistance,"
                               " inductance and the driver's dead-time loss"
                               " and compare them with the configured"
                               " values (stage C; energized, at rest;"
                               " APPLY=1 uses them)")

    def cmd_MOTOR_IDENTIFY(self, gcmd):
        if self.identify_cmd is None:
            raise gcmd.error("MOTOR_IDENTIFY %s: the main board is not"
                             " configured" % (self.stepper_name,))
        apply = gcmd.get_int('APPLY', 0, minval=0, maxval=1)
        self.printer.lookup_object('toolhead').wait_moves()
        with self.query_mutex:
            params = self.identify_cmd.send([self.oid, apply])
        if not params['ok']:
            raise gcmd.error("MOTOR_IDENTIFY %s: stage C not started up yet"
                             " (energize the motor first)"
                             % (self.stepper_name,))
        reactor = self.printer.get_reactor()
        start = reactor.monotonic()
        reactor.pause(start + IDENTIFY_WAIT)
        while True:
            with self.query_mutex:
                sc = decode_stagec_status(
                    self.stagec_query_cmd.send([self.oid]))
            if sc['state'] != 'identifying' and (
                    'identified' in sc['flags']
                    or 'identification failed' in sc['flags']):
                break
            now = reactor.monotonic()
            if now > start + IDENTIFY_TIMEOUT:
                raise gcmd.error("MOTOR_IDENTIFY %s: no result after %.0f s"
                                 " (steps abort it: keep the motor at rest)"
                                 % (self.stepper_name, IDENTIFY_TIMEOUT))
            reactor.pause(now + 0.1)
        gcmd.respond_info(self.identify_text(sc, apply))
        if 'identification failed' in sc['flags']:
            raise gcmd.error("MOTOR_IDENTIFY %s: the results are out of"
                             " range (a third to three times the configured"
                             " values): not used" % (self.stepper_name,))

    def identify_text(self, sc, applied):
        """The identification's results next to the configured values"""
        def pct(measured, configured):
            return (measured / configured - 1.) * 100. if configured else 0.
        vdt = self.stagec['dead_time_loss']
        return ("%s identified at rest%s: R %.3f ohm (configured %.3f,"
                " %+.1f %%), L %.2f mH (configured %.2f, %+.1f %%),"
                " dead-time loss %.2f V (configured %.2f). L depends on"
                " where the rotor rests, up to 13 %% either way on the"
                " Creator 5 (docs/creator5/stagec.md, section 6)"
                % (self.stepper_name,
                   ", in use from now on" if applied
                   else " (not applied; APPLY=1 uses these values)",
                   sc['ident_r'], self.rs, pct(sc['ident_r'], self.rs),
                   sc['ident_l'] * 1e3, self.ls * 1e3,
                   pct(sc['ident_l'], self.ls), sc['ident_vdt'], vdt))

    cmd_MOTOR_PROBE_help = ("Check a stopped main board motor's bridge"
                            " and current sense wiring")

    def cmd_MOTOR_PROBE(self, gcmd):
        if self.probe_cmd is None:
            raise gcmd.error("MOTOR_PROBE %s: the main board is not"
                             " configured, or its firmware has no"
                             " motor_probe" % (self.stepper_name,))
        voltage = gcmd.get_float('VOLTAGE', 1.5, minval=1.0, maxval=3.0)
        hold = self.hold_current
        if voltage / self.rs > hold:
            raise gcmd.error(
                "MOTOR_PROBE %s: VOLTAGE %.2f V drives %.2f A through %.2f"
                " ohm, above the hold current %.2f A"
                % (self.stepper_name, voltage, voltage / self.rs, self.rs,
                   hold))
        duration = gcmd.get_float('TIME', 0.1, minval=0.01, maxval=2.)
        pins = gcmd.get('PIN', '0,1,2,3')
        try:
            pins = [int(p) for p in pins.split(',')]
        except ValueError:
            pins = [-1]
        if not pins or any(p not in range(4) for p in pins):
            raise gcmd.error("MOTOR_PROBE %s: PIN is 0-3 or a list of them"
                             % (self.stepper_name,))
        window = round(voltage / self.bus_voltage * PWM_TICKS)
        window = max(PROBE_WINDOW_MIN, min(PROBE_WINDOW_MAX, window))
        voltage = window / float(PWM_TICKS) * self.bus_voltage
        # The current settles in a few L/R
        settle = max(2, round(5. * self.ls / self.rs / PWM_PERIOD))
        periods = round(duration / PWM_PERIOD)
        toolhead = self.printer.lookup_object('toolhead')
        toolhead.wait_moves()
        results = {}
        for pin in pins:
            res = self._probe_one(pin, window, settle, periods)
            if res['status'] == PROBE_NOT_READY and not results:
                # The first probe started the power stage (no motor set
                # up, mode off): its zeros take 51 ms
                self.reactor.pause(self.reactor.monotonic() + 0.2)
                res = self._probe_one(pin, window, settle, periods)
            if res['status']:
                raise gcmd.error("MOTOR_PROBE %s input %d: %s" % (
                    self.stepper_name, pin,
                    PROBE_STATUS.get(res['status'], res['status'])))
            used = res['used'] or 1
            results[pin] = (res['sum_a'] / float(used),
                            res['sum_b'] / float(used))
        lines, _ = probe_findings(results, voltage, self.rs)
        gcmd.respond_info("%s (channel %d), %.2f V for %.2f s per input,"
                          " zeros %d / %d:\n%s"
                          % (self.stepper_name, self.channel, voltage,
                             duration, res['zero_a'], res['zero_b'],
                             "\n".join(lines)))

    def _probe_one(self, pin, window, settle, periods):
        """One motor_probe, sent once (no retries: a repeat after the
        result would probe again); its result or a timeout error"""
        completion = self.reactor.completion()
        self.probe_wait = completion
        try:
            self.probe_cmd.send([self.channel, pin, window, settle, periods])
            timeout = (settle + periods) * PWM_PERIOD + 1.
            res = completion.wait(self.reactor.monotonic() + timeout)
        finally:
            self.probe_wait = None
        if res is None:
            raise self.printer.command_error(
                "MOTOR_PROBE %s input %d: no result" % (self.stepper_name,
                                                         pin))
        return res

    def get_status(self, eventtime=None):
        status = {'channel': self.channel,
                  'mode': self.mode,
                  'run_current': self.run_current,
                  'hold_current': self.hold_current,
                  'max_current': self.max_current,
                  'speed_cap': (round(self.speed_cap(self.run_current), 1)
                                if self.mode != 'off' else None)}
        status.update(self.status)
        return status


def _probe_result(waiters, params):
    """motor_probe_result, from the serial thread: to the section's
    reactor (its completion is completed there)"""
    motor = waiters.get(params['channel'])
    completion = motor.probe_wait if motor is not None else None
    if completion is not None:
        motor.reactor.async_complete(completion, dict(params))


def load_config_prefix(config):
    return Creator5Motor(config)
