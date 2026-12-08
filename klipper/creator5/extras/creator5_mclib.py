# Creator 5 main board: motor setup for the stock GD32 firmware's motor
# control (docs/creator5/klipper.md)
#
# The Creator 5's main board MCU drives the X, Y and Z motors itself
# (field-oriented current control, no driver chips). Its stock firmware
# declares a few commands for the per-motor setup; this module sends them,
# one [creator5_mclib <stepper>] section per motor:
#
#   [creator5_mclib stepper_x]
#   phase_resistance: 1.7     # ohm
#   phase_inductance: 0.0026  # henry
#   torque_constant: 0.1729   # N*m/A (= V/(rad/s))
#   bus_voltage: 24           # volt
#   run_current: 1.8          # amp
#   hold_current: 1.5         # amp
#   #interpolate: True
#   #stall_threshold:         # volt; unset = stall detection off
#
# Our own code, written from the firmware's data dictionary (command names,
# parameters, the "stepper" enumeration) and the stock config's values.
# Differences from stock's host module, on purpose:
# - current caps well below the firmware's (it takes any value, stock's
#   host allows 4 A): MAX_RUN_CURRENT per motor, also for MCLIB_SET_CURRENT;
#   hold current above zero (Z must not drop) and never above run current,
#   checked in amps;
# - stall_threshold scaled once (volt -> mV); unset sends the value stock
#   runs X and Y with (no stall seen with it);
# - an endstop on a stall flag (the firmware's virtual pins PJ3/PJ7/PJ11)
#   is refused: homing needs a real switch or the probe;
# - the firmware must declare the commands and the motor, or Klipper stops
#   at start with a config error (a board flashed with other firmware is
#   never sent these commands);
# - no resonance damping commands besides "off" (stock sets them from a
#   factory calibration we don't have).
#
# Untested on a printer.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.

# The firmware's motor names ("stepper" enumeration of its dictionary).
# extruder (3) is left out: the Creator 5's extruder motor is on the
# toolhead board, not on this MCU.
MOTORS = ('stepper_x', 'stepper_y', 'stepper_z')

# Hard current limits, amps. Stock runs X/Y at 1.8 A (hold 1.5 A), Z at
# 1.3 A (hold 1.1 A); its config's notes give 1.5-2 A as the motors' range.
MAX_RUN_CURRENT = {'stepper_x': 2.0, 'stepper_y': 2.0, 'stepper_z': 1.5}

# Klipper microsteps -> the firmware's code (mstep=)
MICROSTEP_CODE = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6, 128: 7,
                  256: 8}

# Stall detection off: the threshold the stock host sends for a motor
# without stall_threshold (it scales its bus voltage default twice:
# 24 V -> 24000 mV -> 24000000), i.e. what X and Y run with on stock. Kept
# as the "off" value because the firmware is known to run with it; a real
# threshold is in mV like the bus voltage (an assumption: stock scales both
# the same way).
STALL_OFF = 24000000

# The firmware's stall flags, exposed as virtual endstop pins
STALL_PINS = ('PJ3', 'PJ7', 'PJ11')

CMD_CONFIG = "config_mclib oid=%c stepper=%u rs=%u ls=%u km=%u"
CMD_MICROSTEP = "mclib_config_microstep oid=%c interpolate=%c mstep=%u"
CMD_CURRENT = "mclib_set_current oid=%c run_current=%u hold_current=%u"
CMD_STALL = "mclib_config_stalldetect oid=%c stallthrs=%u"
CMD_DAMP = ("mclib_set_resonance_damp oid=%c tdx=%c amp=%u phase1=%u"
            " phase2=%u")
DAMP_HARMONICS = (1, 2, 4)


def milli(value):
    """Volt/amp/ohm -> the firmware's milli units, rounded (not cut:
    1.7 * 1000 is 1699.999...)."""
    return int(round(value * 1000.))


def micro(value):
    return int(round(value * 1000000.))


def parse_pin(desc):
    """'^!mcu:PJ3' -> ('mcu', 'PJ3'); no chip prefix is the main mcu."""
    pin = desc.strip()
    while pin and pin[0] in '^~!':
        pin = pin[1:].strip()
    chip = 'mcu'
    if ':' in pin:
        chip, pin = [p.strip() for p in pin.split(':', 1)]
    return chip, pin.upper()


class Creator5Mclib:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.stepper_name = config.get_name().split()[-1]
        if not config.has_section(self.stepper_name):
            raise config.error("[%s]: no [%s] section"
                               % (config.get_name(), self.stepper_name))
        self.motor = config.getchoice('motor', list(MOTORS),
                                      self.stepper_name
                                      if self.stepper_name in MOTORS
                                      else None)
        sconfig = config.getsection(self.stepper_name)
        # The stepper's own settings this module depends on
        microsteps = sconfig.getint('microsteps', note_valid=False)
        if microsteps not in MICROSTEP_CODE:
            raise config.error("[%s]: microsteps %d not supported by the"
                               " motor control" % (self.stepper_name,
                                                   microsteps))
        self.mstep = MICROSTEP_CODE[microsteps]
        endstop = sconfig.get('endstop_pin', None, note_valid=False)
        if endstop is not None:
            chip, pin = parse_pin(endstop)
            if chip == 'mcu' and pin in STALL_PINS:
                raise config.error(
                    "[%s]: endstop_pin %s is the motor control's stall flag;"
                    " home on a switch or the probe" % (self.stepper_name,
                                                        endstop))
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
                                               maxval=self.bus_voltage)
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
        return {'run_current': self.run_current,
                'hold_current': self.hold_current,
                'max_current': self.max_current}


def load_config_prefix(config):
    return Creator5Mclib(config)
