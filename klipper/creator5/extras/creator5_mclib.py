# Creator 5 main board: motor setup for the stock GD32 firmware's motor
# control (docs/creator5/klipper.md)
#
# The Creator 5's main board MCU drives the X, Y and Z motors itself
# (sensorless field-oriented current control, no driver chips). Its stock
# firmware declares a few commands for the per-motor setup; this module
# sends them, one [creator5_mclib <stepper>] section per motor:
#
#   [creator5_mclib stepper_x]
#   phase_resistance: 1.7     # ohm
#   phase_inductance: 0.0026  # henry
#   torque_constant: 0.1729   # as stock's config gives it
#   bus_voltage: 24           # volt
#   run_current: 1.8          # amp
#   hold_current: 1.5         # amp
#   #interpolate: True
#   #stall_threshold:         # amp; unset = stall detection off
#
# Our own code, written from the firmware's data dictionary (command names,
# parameters, the "stepper" enumeration), the stock config's values and
# published facts about the stock firmware (docs/borrowed.md, "Facts"):
# - the motor is picked by the stepper's pins: port J has one group of four
#   virtual pins per motor (step, dir, enable, stall flag): PJ0-3 is the
#   firmware's stepper_y, PJ4-7 stepper_x, PJ8-11 stepper_z;
# - current flows only while the motor's enable pin is written 0 (Klipper
#   enable_pin with "!"), at run current; a nonzero write switches it off;
# - the firmware clamps hold to run current but not run current: the caps
#   here (MAX_RUN_CURRENT, also for MCLIB_SET_CURRENT) are the only ones;
# - stallthrs/1000 is compared with a filtered motor current: a stall is
#   flagged while that current is below the threshold; 0 never flags;
# - resonance damping is only applied on X and Y; we send it off.
#
# Differences from stock's host module, on purpose: the current caps; hold
# current checked in amps and above zero; stall detection off with 0
# (stock's X/Y value, 24000000, is a threshold so high that the stall flag
# is always raised); an endstop on a stall flag is refused; a firmware
# without the commands or the motor stops the config before anything is
# sent; values the firmware doesn't guard (motor index, zero inductance,
# microstep exponent) are range-checked here.
#
# Speed cap until closed loop (docs/creator5/stepglue.md, section 4): our
# own motor control's stage B drives the motors open loop, where the
# back-EMF and the inductive drop add up on one axis and run out of the bus
# voltage early (about 460 mm/s of belt at 1.2 A, 370 mm/s at 1.8 A on
# 24 V). The config is refused when the toolhead could ask a motor for more
# than OPEN_LOOP_MARGIN of that top speed at the configured run current
# (CoreXY: a 45 degree move runs one motor sqrt(2) times faster than the
# toolhead), and so is an MCLIB_SET_CURRENT that would lower the top speed
# below the toolhead's velocity limit. With the stock firmware's own
# field-oriented control the cap is conservative; it rises when stage C
# (closed loop) lands.
#
# Nothing here can help when the main board hangs: the stock firmware has no
# watchdog and no motor shutdown handler, so motors that are enabled stay
# energized until NRST or a power cycle (docs/creator5/klipper.md).
#
# Untested on a printer.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import math

# Port J groups (step, dir, enable, stall) -> the firmware's motor name
# ("stepper" enumeration of its dictionary). PJ12-14 (the firmware's
# extruder) is left out: the Creator 5's extruder is on the toolhead board.
PJ_GROUPS = {0: 'stepper_y', 4: 'stepper_x', 8: 'stepper_z'}

# Hard current limits, amps. Stock runs X/Y at 1.8 A (hold 1.5 A), Z at
# 1.3 A (hold 1.1 A); its config's notes give 1.5-2 A as the motors' range.
MAX_RUN_CURRENT = {'stepper_x': 2.0, 'stepper_y': 2.0, 'stepper_z': 1.5}

# Share of the open-loop top speed the toolhead may ask of a motor
# (a 10 % margin)
OPEN_LOOP_MARGIN = 0.9

# Klipper microsteps -> the firmware's exponent (mstep=)
MICROSTEP_CODE = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6, 128: 7,
                  256: 8}

# Stall detection off: the firmware flags a stall while |filtered current|
# < stallthrs/1000, so 0 never flags.
STALL_OFF = 0

CMD_CONFIG = "config_mclib oid=%c stepper=%u rs=%u ls=%u km=%u"
CMD_MICROSTEP = "mclib_config_microstep oid=%c interpolate=%c mstep=%u"
CMD_CURRENT = "mclib_set_current oid=%c run_current=%u hold_current=%u"
CMD_STALL = "mclib_config_stalldetect oid=%c stallthrs=%u"
CMD_DAMP = ("mclib_set_resonance_damp oid=%c tdx=%c amp=%u phase1=%u"
            " phase2=%u")
# tdx 1, 2, 4: the 1st, 2nd and 4th harmonic (the firmware uses tdx >> 1)
DAMP_HARMONICS = (1, 2, 4)


def milli(value):
    """Volt/amp/ohm -> the firmware's milli units, rounded (not cut:
    1.7 * 1000 is 1699.999...)."""
    return int(round(value * 1000.))


def micro(value):
    return int(round(value * 1000000.))


def parse_pin(desc):
    """'^!mcu:PJ3' -> ('mcu', 'PJ3', inverted); no chip prefix is the main
    mcu."""
    pin = desc.strip()
    inverted = False
    while pin and pin[0] in '^~!':
        inverted ^= pin[0] == '!'
        pin = pin[1:].strip()
    chip = 'mcu'
    if ':' in pin:
        chip, pin = [p.strip() for p in pin.split(':', 1)]
    return chip, pin.upper(), inverted


def pj_index(chip, pin):
    """Port J pin number on the main mcu, or None."""
    if chip != 'mcu' or not pin.startswith('PJ') or not pin[2:].isdigit():
        return None
    n = int(pin[2:])
    return n if n < 16 else None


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


def stall_pins():
    return ['PJ%d' % (base + 3,) for base in sorted(PJ_GROUPS)]


class Creator5Mclib:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.stepper_name = config.get_name().split()[-1]
        if not config.has_section(self.stepper_name):
            raise config.error("[%s]: no [%s] section"
                               % (config.get_name(), self.stepper_name))
        sconfig = config.getsection(self.stepper_name)
        self.motor = self._motor_from_pins(config, sconfig)
        microsteps = sconfig.getint('microsteps', note_valid=False)
        if microsteps not in MICROSTEP_CODE:
            raise config.error("[%s]: microsteps %d not supported by the"
                               " motor control" % (self.stepper_name,
                                                   microsteps))
        self.mstep = MICROSTEP_CODE[microsteps]
        # Motor constants, SI units in the config
        self.rs = config.getfloat('phase_resistance', minval=0.1,
                                  maxval=20.)
        self.ls = config.getfloat('phase_inductance', minval=0.0001,
                                  maxval=0.1)
        self.km = config.getfloat('torque_constant', minval=0.01,
                                  maxval=2.)
        self.bus_voltage = config.getfloat('bus_voltage', 24., minval=20.,
                                           maxval=28.)
        self.max_current = MAX_RUN_CURRENT[self.motor]
        self.run_current = config.getfloat('run_current', above=0.,
                                           maxval=self.max_current)
        self.hold_current = config.getfloat('hold_current',
                                            self.run_current, above=0.,
                                            maxval=self.run_current)
        self.interpolate = config.getboolean('interpolate', True)
        self.stall_threshold = config.getfloat('stall_threshold', None,
                                               above=0.,
                                               maxval=self.max_current)
        self._read_speed_limit(config, sconfig)
        self.mcu = None
        self.oid = None
        self.set_current_cmd = None
        self.printer.load_object(config, 'force_move')
        self.printer.register_event_handler("klippy:mcu_identify",
                                            self._handle_mcu_identify)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_mux_command("MCLIB_SET_CURRENT", "STEPPER",
                                   self.stepper_name,
                                   self.cmd_MCLIB_SET_CURRENT,
                                   desc=self.cmd_MCLIB_SET_CURRENT_help)

    def _motor_from_pins(self, config, sconfig):
        """The firmware motor whose port J group the stepper uses; its
        step, dir and enable pins must be that group's, enable inverted,
        and its endstop not a stall flag."""
        name = self.stepper_name

        def pin(option):
            return parse_pin(sconfig.get(option, note_valid=False))
        chip, step, _ = pin('step_pin')
        n = pj_index(chip, step)
        if n not in PJ_GROUPS:
            raise config.error(
                "[%s]: step_pin %s is not a motor control step pin (main"
                " board PJ0, PJ4 or PJ8)" % (name, step))
        for option, offset in (('dir_pin', 1), ('enable_pin', 2)):
            c, p, inv = pin(option)
            if pj_index(c, p) != n + offset:
                raise config.error("[%s]: %s must be PJ%d with step_pin %s"
                                   % (name, option, n + offset, step))
            if option == 'enable_pin' and not inv:
                raise config.error(
                    "[%s]: enable_pin must be !PJ%d (the motor is on while"
                    " the pin is 0)" % (name, n + offset))
        endstop = sconfig.get('endstop_pin', None, note_valid=False)
        if endstop is not None:
            c, p, _ = parse_pin(endstop)
            if c == 'mcu' and p in stall_pins():
                raise config.error(
                    "[%s]: endstop_pin %s is the motor control's stall flag;"
                    " home on a switch or the probe" % (name, endstop))
        return PJ_GROUPS[n]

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
        self.full_steps = sconfig.getint('full_steps_per_rotation', 200,
                                         note_valid=False)
        self.travel_per_rev = abs(rd) / gear
        pconfig = config.getsection('printer')
        kin = pconfig.get('kinematics', None, note_valid=False)
        max_v = pconfig.getfloat('max_velocity', None, note_valid=False)
        if self.motor == 'stepper_z':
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
        RUN_CURRENT, with the margin"""
        top = open_loop_top_speed(self.rs, self.ls, self.km,
                                  self.bus_voltage, run_current,
                                  self.full_steps, self.travel_per_rev)
        return OPEN_LOOP_MARGIN * top / self.speed_factor

    def check_speed(self, run_current, velocity):
        """An error text when VELOCITY (the toolhead's limit for this
        motor's axis) is above the cap at RUN_CURRENT, else None"""
        cap = self.speed_cap(run_current)
        if velocity <= cap:
            return None
        return ("%s %.1f mm/s is above the open-loop speed cap at run"
                " current %.3f A: %.1f mm/s (%d%% of the motor's top"
                " speed on %.0f V%s; docs/creator5/stepglue.md, section 4)."
                " Lower %s or the run current; the cap rises with closed"
                " loop (stage C)"
                % (self.limit_option, velocity, run_current, cap,
                   round(OPEN_LOOP_MARGIN * 100), self.bus_voltage,
                   ", over sqrt(2) for CoreXY" if self.speed_factor > 1.
                   else "", self.limit_option))

    def _velocity_now(self):
        """The toolhead's velocity limit for this motor's axis now"""
        if self.motor != 'stepper_z':
            toolhead = self.printer.lookup_object('toolhead', None)
            if toolhead is not None:
                return toolhead.get_max_velocity()[0]
        return self.config_velocity

    def _handle_mcu_identify(self):
        force_move = self.printer.lookup_object('force_move')
        stepper = force_move.lookup_stepper(self.stepper_name)
        self.mcu = stepper.get_mcu()
        # Steppers register theirs while the config is read, so this one
        # runs after them: the motor setup follows config_stepper, as stock
        self.mcu.register_config_callback(self._build_config)

    def _check_firmware(self):
        """The commands and the motor must be in the MCU's dictionary."""
        error = self.printer.config_error
        for fmt in (CMD_CONFIG, CMD_MICROSTEP, CMD_CURRENT, CMD_STALL,
                    CMD_DAMP):
            if self.mcu.try_lookup_command(fmt) is None:
                raise error("[creator5_mclib %s]: MCU '%s' has no '%s': not"
                            " the Creator 5 main board's motor control"
                            " firmware" % (self.stepper_name,
                                           self.mcu.get_name(),
                                           fmt.split()[0]))
        motors = self.mcu.get_enumerations().get('stepper', {})
        if self.motor not in motors:
            raise error("[creator5_mclib %s]: MCU '%s' has no motor '%s'"
                        % (self.stepper_name, self.mcu.get_name(),
                           self.motor))

    def config_cmds(self, oid):
        """The setup, in the order stock sends it."""
        stall = (STALL_OFF if self.stall_threshold is None
                 else milli(self.stall_threshold))
        cmds = [
            "config_mclib oid=%d stepper=%s rs=%u ls=%u km=%u"
            % (oid, self.motor, milli(self.rs), micro(self.ls),
               micro(self.km)),
            "mclib_config_microstep oid=%d interpolate=%d mstep=%u"
            % (oid, self.interpolate, self.mstep),
            "mclib_set_current oid=%d run_current=%u hold_current=%u"
            % (oid, milli(self.run_current), milli(self.hold_current)),
            "mclib_config_stalldetect oid=%d stallthrs=%u" % (oid, stall),
        ]
        for tdx in DAMP_HARMONICS:
            cmds.append("mclib_set_resonance_damp oid=%d tdx=%d amp=0"
                        " phase1=0 phase2=0" % (oid, tdx))
        return cmds

    def _build_config(self):
        self._check_firmware()
        self.oid = self.mcu.create_oid()
        for cmd in self.config_cmds(self.oid):
            self.mcu.add_config_cmd(cmd)
        self.set_current_cmd = self.mcu.lookup_command(CMD_CURRENT)

    def check_currents(self, run_current, hold_current):
        """Raise ValueError unless the pair is within the limits."""
        if not 0. < run_current <= self.max_current:
            raise ValueError("CURRENT %.3f A outside 0 < CURRENT <= %.2f A"
                             % (run_current, self.max_current))
        if not 0. < hold_current <= run_current:
            raise ValueError("HOLDCURRENT %.3f A outside 0 < HOLDCURRENT"
                             " <= CURRENT (%.3f A)"
                             % (hold_current, run_current))

    cmd_MCLIB_SET_CURRENT_help = ("Set or report a main board motor's run"
                                  " and hold current (amps)")

    def cmd_MCLIB_SET_CURRENT(self, gcmd):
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
                raise gcmd.error("MCLIB_SET_CURRENT %s: %s"
                                 % (self.stepper_name, e))
            velocity = self._velocity_now()
            err = (self.check_speed(run_current, velocity)
                   if velocity is not None else None)
            if err:
                raise gcmd.error("MCLIB_SET_CURRENT %s: %s"
                                 % (self.stepper_name, err))
            if self.set_current_cmd is None:
                raise gcmd.error("MCLIB_SET_CURRENT %s: the main board is not"
                                 " configured" % (self.stepper_name,))
            # Change it between moves, not during one
            self.printer.lookup_object('toolhead').wait_moves()
            self.set_current_cmd.send([self.oid, milli(run_current),
                                       milli(hold_current)])
            self.run_current, self.hold_current = run_current, hold_current
        gcmd.respond_info("%s: run current %.3f A, hold current %.3f A"
                          " (limit %.2f A)"
                          % (self.stepper_name, self.run_current,
                             self.hold_current, self.max_current))

    def get_status(self, eventtime=None):
        return {'motor': self.motor,
                'run_current': self.run_current,
                'hold_current': self.hold_current,
                'max_current': self.max_current,
                'speed_cap': round(self.speed_cap(self.run_current), 1)}


def load_config_prefix(config):
    return Creator5Mclib(config)
