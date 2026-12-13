#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""creator5_motor (klipper/creator5/extras/creator5_motor.py), the host
side of Kiln's own Creator 5 main board motor control (stage B), with a
stand-in printer: the commands it sends and their units and order, the
channel picked by the motor<N> pins, step on both edges, the current
limits (config and MOTOR_SET_CURRENT), the modes, the firmware check
(Kiln's stage B dictionary only, never Flashforge's), motor_status
decoding and MOTOR_STATUS, and the open-loop speed cap (max_velocity
against the run current, at config time and for MOTOR_SET_CURRENT;
docs/creator5/stepglue.md, section 4).

usage: python3 tools/test_creator5_motor.py [KLIPPY DICT]

With KLIPPY (a Klipper checkout's klippy/, best at klipper.mk's commit;
needs greenlet, cffi and gcc) and DICT (a stage B main board dictionary,
mainboard-stageb.dict from tools/build_mcu.sh --printer creator5
--stage-b) it also runs Klipper's batch mode with the module on the three
motors: the steppers step on both edges, the setup follows config_stepper,
a move steps, MOTOR_SET_CURRENT sends, and a sense pin is refused.
"""
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_motor  # noqa: E402

fails = 0


class Logged(logging.Handler):
    def __init__(self):
        logging.Handler.__init__(self)
        self.records = []

    def emit(self, record):
        self.records.append(record.getMessage())


logged = Logged()
logging.getLogger().addHandler(logged)
logging.getLogger().propagate = False
for h in list(logging.getLogger().handlers):
    if h is not logged:
        logging.getLogger().removeHandler(h)


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
    pass


class CommandError(Exception):
    pass


sentinel = object()


class Section:
    """Klipper's ConfigWrapper getters, with its range checks."""

    def __init__(self, printer, name, options, sections):
        self.printer, self.name = printer, name
        self.options, self.sections = options, sections
        self.error = ConfigError

    def get_printer(self):
        return self.printer

    def get_name(self):
        return self.name

    def has_section(self, name):
        return name in self.sections

    def getsection(self, name):
        return Section(self.printer, name, self.sections[name], self.sections)

    def _raw(self, option, default):
        if option in self.options:
            return self.options[option]
        if default is sentinel:
            raise ConfigError("Option '%s' in section '%s' must be specified"
                              % (option, self.name))
        return default

    def get(self, option, default=sentinel, note_valid=True):
        return self._raw(option, default)

    def _num(self, conv, option, default, minval=None, maxval=None,
             above=None, below=None):
        v = self._raw(option, default)
        if v is None or v is default:
            return v
        v = conv(v)
        if minval is not None and v < minval:
            raise ConfigError("%s below minimum %s" % (option, minval))
        if maxval is not None and v > maxval:
            raise ConfigError("%s above maximum %s" % (option, maxval))
        if above is not None and v <= above:
            raise ConfigError("%s must be above %s" % (option, above))
        if below is not None and v >= below:
            raise ConfigError("%s must be below %s" % (option, below))
        return v

    def getint(self, option, default=sentinel, minval=None, maxval=None,
               note_valid=True):
        return self._num(int, option, default, minval, maxval)

    def getfloat(self, option, default=sentinel, minval=None, maxval=None,
                 above=None, below=None, note_valid=True):
        return self._num(float, option, default, minval, maxval, above,
                         below)

    def getboolean(self, option, default=sentinel, note_valid=True):
        v = self._raw(option, default)
        if isinstance(v, bool):
            return v
        if v.lower() not in ('true', 'false', '1', '0', 'yes', 'no'):
            raise ConfigError("%s is not a boolean" % (option,))
        return v.lower() in ('true', '1', 'yes')

    def getchoice(self, option, choices, default=sentinel, note_valid=True):
        c = self._raw(option, default)
        if c not in choices:
            raise ConfigError("Choice '%s' for option '%s' in section '%s'"
                              " is not a valid choice"
                              % (c, option, self.name))
        return c


class GCode:
    def __init__(self):
        self.mux = {}

    def register_mux_command(self, cmd, key, value, func, desc=None):
        self.mux[(cmd, key, value)] = func


class GCmd:
    error = CommandError

    def __init__(self, **params):
        self.params, self.said = params, []

    def get_float(self, name, default=sentinel, minval=None, maxval=None):
        if name not in self.params:
            return default
        v = float(self.params[name])
        if (minval is not None and v < minval
                or maxval is not None and v > maxval):
            raise CommandError("%s out of range" % (name,))
        return v

    def get(self, name, default=sentinel):
        return self.params.get(name, default)

    def get_int(self, name, default=sentinel, minval=None, maxval=None):
        v = self.get_float(name, default, minval, maxval)
        return v if v is default else int(v)

    def respond_info(self, msg):
        self.said.append(msg)


class Toolhead:
    def __init__(self):
        self.waits = 0
        self.max_velocity = 210.

    def get_max_velocity(self):
        return self.max_velocity, 5000.

    def wait_moves(self):
        self.waits += 1


class Cmd:
    def __init__(self, sent, reply=None):
        self.sent, self.reply = sent, reply

    def send(self, data=(), minclock=0, reqclock=0):
        self.sent.append(list(data))
        return self.reply


# Kiln's stage B main board dictionary (stepglue_klipper.c) and
# Flashforge's (creator5_mclib's commands)
KILN_CMDS = set([creator5_motor.CMD_CONFIG, creator5_motor.CMD_CURRENT,
                 creator5_motor.CMD_MODE, creator5_motor.CMD_QUERY])
KILN_CONSTANTS = {'STEPGLUE': '1', 'CLOCK_FREQ': '600000000',
                  'STEPPER_STEP_BOTH_EDGE': '1'}
STOCK_CMDS = set([creator5_motor.STOCK_CMD])
# ... built with stage C (STEPGLUE_STAGEC)
STAGEC_CMDS = KILN_CMDS | set([creator5_motor.CMD_STAGEC_CONFIG,
                               creator5_motor.CMD_STAGEC_IDENTIFY,
                               creator5_motor.CMD_STAGEC_QUERY,
                               creator5_motor.CMD_STAGEC_SET_MOTOR,
                               creator5_motor.CMD_STAGEC_FALLBACK,
                               creator5_motor.CMD_STAGEC_MISSED,
                               creator5_motor.CMD_STAGEC_DROPPED,
                               creator5_motor.CMD_STAGEC_HANDOVER])
STAGEC_CONSTANTS = dict(KILN_CONSTANTS, STEPGLUE_STAGEC='1')
STAGEC_STATUS = {'oid': 5, 'state': 2, 'flags': 0x05, 'load_mdeg': -12500,
                 'max_load_mdeg': 41250, 'alpha': 1000, 'r_uohm': 1712000,
                 'l_nh': 2580000, 'ke_uvs': 171000, 'vdt_mv': 420,
                 'ident_r_uohm': 0, 'ident_l_nh': 0, 'ident_vdt_mv': 0,
                 'handovers': 4, 'fallbacks': 1, 'stalls': 0,
                 'vel_mrad': 785400, 'reclosures': 2}
# A fallback at 300 mm/s motor speed decelerating at 10,000 mm/s^2 (50
# pole pairs, 40.318 mm a turn: 2337.61 el. rad/s, -77920 el. rad/s^2),
# the flux 62 % of expected
STAGEC_FALLBACK = {'oid': 5, 'count': 3, 'why': 0x06, 'vel_mrad': 2337610,
                   'acc_rad': -77920, 'load_mdeg': 23400, 'flux_pm': 620}
# A missed handover: 600 periods (30 ms) above the handover speed, up to
# 300 mm/s, accelerating at up to 20,000 mm/s^2 (155841 el. rad/s^2);
# held back by the flux check for 40 periods and the speed check for 240,
# confident for 12 periods at most
STAGEC_MISSED = {'oid': 5, 'count': 2, 'why': 0x0a, 'periods': 600,
                 'conf_max': 12, 'slow': 0, 'flux': 40, 'track': 0,
                 'speed': 240, 'sense': 0, 'holdoff': 0,
                 'vel_mrad': 2337610, 'acc_rad': 155841}
# A dropped re-close: the blend ran out at 120 mm/s accelerating at
# 30,000 mm/s^2 (935.0 el. rad/s, 233762 el. rad/s^2), 60 periods (3 ms)
# above the handover speed in it, the tracker error for 20 of them,
# confident for 30 periods at most, then 50 periods (2.5 ms) open loop
# The last handover: decided at 2.6 rev/s filtered (104.8 mm/s) with the
# commanded speed 85 mm/s (662.3 el. rad/s), a 300 mm/s peak (2337.6) in the
# last periods, 86 mm/s filtered (670.1), 30,000 mm/s^2 (233761 el. rad/s^2),
# confident 40 periods (2 ms), steps arriving, not primed
STAGEC_HANDOVER = {'oid': 5, 'count': 7, 'flags': 0x02, 'crps': 260,
                   'raw_mrad': 662323, 'peak_mrad': 2337610,
                   'vel_mrad': 670115, 'acc_rad': 233761, 'conf': 40}
STAGEC_DROPPED = {'oid': 5, 'count': 4, 'why': 0x04, 'fast': 60, 'open': 50,
                  'conf_max': 30, 'slow': 0, 'flux': 0, 'track': 20,
                  'speed': 0, 'sense': 0, 'holdoff': 0,
                  'vel_mrad': 935044, 'acc_rad': 233762}
STATUS = {'oid': 5, 'flags': 0x07, 'fault': 0, 'position': -1234,
          'peak_ma': 1650, 'loop_ticks': 4500, 'extrapolated': 12,
          'saturated': 3}


class MCU:
    def __init__(self, cmds=KILN_CMDS, constants=KILN_CONSTANTS,
                 fileoutput=False):
        self.cmds, self.constants = cmds, dict(constants)
        self.config_cmds, self.callbacks, self.sent = [], [], []
        self.queries = []
        self.oids = 5
        self.fileoutput = fileoutput

    def get_name(self):
        return "mcu"

    def register_config_callback(self, cb):
        self.callbacks.append(cb)

    def create_oid(self):
        self.oids += 1
        return self.oids - 1

    def add_config_cmd(self, cmd):
        self.config_cmds.append(cmd)

    def try_lookup_command(self, fmt):
        return Cmd(self.sent) if fmt in self.cmds else None

    def lookup_command(self, fmt):
        assert fmt in self.cmds
        return Cmd(self.sent)

    def lookup_query_command(self, msgformat, respformat, oid=None):
        assert msgformat in self.cmds
        reply = {creator5_motor.RESP_STATUS: STATUS,
                 creator5_motor.RESP_STAGEC_STATUS: STAGEC_STATUS,
                 creator5_motor.RESP_STAGEC_IDENTIFY:
                 {'oid': 5, 'ok': 1},
                 creator5_motor.RESP_STAGEC_FALLBACK: STAGEC_FALLBACK,
                 creator5_motor.RESP_STAGEC_MISSED: STAGEC_MISSED,
                 creator5_motor.RESP_STAGEC_DROPPED: STAGEC_DROPPED,
                 creator5_motor.RESP_STAGEC_HANDOVER: STAGEC_HANDOVER,
                 creator5_motor.RESP_OFFSET:
                 {'oid': 5, 'a_ma': 72, 'b_ma': -3, 'learned_ms': 2000}}
        return Cmd(self.queries, dict(reply[respformat]))

    def get_constants(self):
        return self.constants

    def get_constant_float(self, name):
        return float(self.constants[name])

    def is_fileoutput(self):
        return self.fileoutput

    def register_serial_response(self, cb, msg, oid=None):
        self.responses = getattr(self, 'responses', {})
        self.responses[msg] = cb


class ProbeCmd(Cmd):
    """motor_probe on a stand-in board: BOARD(channel, pin, window,
    settle, periods) gives the result's fields (None: no answer), sent
    back through the registered response handler, as the serial thread
    would"""

    def __init__(self, mcu):
        Cmd.__init__(self, mcu.probes)
        self.mcu = mcu

    def send(self, data=(), minclock=0, reqclock=0):
        Cmd.send(self, data)
        res = self.mcu.board(*data)
        if res is not None:
            params = {'channel': data[0], 'input': data[1], 'zero_a': 8190,
                      'zero_b': 8201}
            params.update(res)
            self.mcu.responses[creator5_motor.RESP_PROBE](params)


class ProbeMCU(MCU):
    def __init__(self, board):
        MCU.__init__(self, cmds=KILN_CMDS | {creator5_motor.CMD_PROBE})
        self.board, self.probes = board, []

    def lookup_command(self, fmt):
        if fmt == creator5_motor.CMD_PROBE:
            return ProbeCmd(self)
        return MCU.lookup_command(self, fmt)


class Stepper:
    def __init__(self, mcu, pulse=None):
        self.mcu = mcu
        # Klipper's stepper.py: a step_pulse_duration from the config
        # (None: unset) and the both-edge decision at its _build_config
        self.pulse = pulse
        self.req_both = False
        self.both = False
        self.inverted = False

    def get_dir_inverted(self):
        return self.inverted, self.inverted

    def get_mcu(self):
        return self.mcu

    def setup_default_pulse_duration(self, pulse_duration, step_both_edge):
        if self.pulse is None:
            self.pulse = pulse_duration
        self.req_both = step_both_edge

    def build_config(self):
        # stepper.py: both edges when asked for, the pulse at most 500 ns
        # and the MCU declaring STEPPER_STEP_BOTH_EDGE
        if self.pulse is None:
            self.pulse = .000002
        self.both = (self.req_both and self.pulse <= .0000005
                     and 'STEPPER_STEP_BOTH_EDGE' in self.mcu.constants)

    def get_pulse_duration(self):
        return self.pulse, self.both


class ForceMove:
    def __init__(self, stepper):
        self.stepper = stepper

    def lookup_stepper(self, name):
        return self.stepper


class Completion:
    result = None

    def wait(self, waketime=None):
        return self.result


class Mutex:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Reactor:
    def __init__(self):
        self.timers = []
        self.async_completed = 0
        self.now = 100.

    def monotonic(self):
        return self.now

    def completion(self):
        return Completion()

    def mutex(self):
        return Mutex()

    def async_complete(self, completion, result):
        self.async_completed += 1
        completion.result = result

    def pause(self, waketime):
        self.paused = getattr(self, 'paused', 0) + 1
        self.now = max(self.now, waketime)
        for hook in getattr(self, 'on_pause', []):
            hook(self.now)

    def register_timer(self, cb, waketime):
        self.timers.append((cb, waketime))
        return cb


class Printer:
    config_error = ConfigError
    command_error = CommandError

    def __init__(self, stepper):
        self.gcode, self.toolhead = GCode(), Toolhead()
        self.force_move = ForceMove(stepper)
        self.reactor = Reactor()
        self.handlers = {}

    def get_reactor(self):
        return self.reactor

    def lookup_object(self, name, default=None):
        return {'gcode': self.gcode, 'toolhead': self.toolhead,
                'force_move': self.force_move}.get(name, default)

    def load_object(self, config, name):
        return self.lookup_object(name)

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)


# The stock motors' values (stock config [mclib stepper_*])
STOCK_XY = {'phase_resistance': '1.7', 'phase_inductance': '0.0026',
            'torque_constant': '0.1729', 'bus_voltage': '24',
            'run_current': '1.8', 'hold_current': '1.5'}
PINS = {'stepper_x': ('motor0_step', 'motor0_dir', 'motor0_enable'),
        'stepper_y': ('motor1_step', '!motor1_dir', 'motor1_enable'),
        'stepper_z': ('motor2_step', 'motor2_dir', 'motor2_enable')}
STEPPER = {'microsteps': '16', 'endstop_pin': 'PA15',
           'rotation_distance': '40.318'}
Z_STEPPER = {'rotation_distance': '8', 'gear_ratio': '2.4:1'}
PRINTER = {'kinematics': 'corexy', 'max_velocity': '210',
           'max_z_velocity': '20'}


def make(stepper='stepper_x', options=None, stepper_opts=None, mcu=None,
         extra_options=None, printer_opts=None, pulse=None):
    mcu = mcu or MCU()
    st = Stepper(mcu, pulse)
    printer = Printer(st)
    opts = dict(STOCK_XY if options is None else options)
    opts.update(extra_options or {})
    sopts = dict(STEPPER)
    step, dirp, enable = PINS.get(stepper, PINS['stepper_x'])
    sopts.update({'step_pin': step, 'dir_pin': dirp, 'enable_pin': enable})
    if stepper == 'stepper_z':
        sopts.update(Z_STEPPER)
    sopts.update(stepper_opts or {})
    sopts = dict((k, v) for k, v in sopts.items() if v is not None)
    popts = dict(PRINTER)
    popts.update(printer_opts or {})
    popts = dict((k, v) for k, v in popts.items() if v is not None)
    sections = {stepper: sopts, 'printer': popts}
    config = Section(printer, "creator5_motor " + stepper, opts, sections)
    obj = creator5_motor.load_config_prefix(config)
    return obj, printer, mcu, st


def connect(printer, mcu, st):
    """Klipper's order: identify handlers, then the config callbacks
    (the stepper's own first: it registered while the config was read)."""
    for cb in printer.handlers["klippy:mcu_identify"]:
        cb()
    st.build_config()
    for cb in mcu.callbacks:
        cb()
    for cb in printer.handlers.get("klippy:connect", []):
        cb()


def raises(exc, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except exc as e:
        return str(e) or True
    return False


# ---- The setup sent at start: stock's motor values, the firmware's units ----
obj, printer, mcu, st = make()
connect(printer, mcu, st)
check("setup: channel 0, 16 microsteps, 50 pole pairs, mOhm, uH, uV s/rad,"
      " lead 75 us; currents in mA, hold after 500 ms; open loop",
      mcu.config_cmds == [
          "config_motor oid=5 channel=0 microsteps=16 pole_pairs=50"
          " r_mohm=1700 l_uh=2600 ke_uvs=172900 lead_us=75",
          "motor_set_current oid=5 run_ma=1800 hold_ma=1500"
          " hold_delay_ms=500",
          "motor_set_mode oid=5 mode=1"])
check("both edges asked for, at 100 ns", st.req_both and st.pulse == 1e-7)
check("status before a query",
      obj.get_status() == {'channel': 0, 'mode': 'open_loop',
                           'run_current': 1.8, 'hold_current': 1.5,
                           'max_current': 2.0, 'speed_cap': 214.6})

# Rounded, not cut: 0.0029 H * 1e6 is 2899.999... in floating point
obj = make(extra_options={'phase_inductance': '0.0029',
                          'run_current': '1.15', 'hold_current': '0.29',
                          'hold_delay': '1.5', 'lead': '-0.0001'})[0]
cmds = obj.config_cmds(0)
check("units rounded (2.9 mH -> 2900 uH, 1.15 A -> 1150 mA, 0.29 -> 290),"
      " hold delay 1500 ms, lead -100 us",
      "l_uh=2900" in cmds[0] and "lead_us=-100" in cmds[0]
      and cmds[1] == ("motor_set_current oid=0 run_ma=1150 hold_ma=290"
                      " hold_delay_ms=1500"))
check("mode off sent as 0, no speed cap",
      make(extra_options={'mode': 'off'})[0].config_cmds(0)[2]
      == "motor_set_mode oid=0 mode=0"
      and make(extra_options={'mode': 'off'},
               printer_opts={'max_velocity': '600'})[0]
      .get_status()['speed_cap'] is None)
check("mode angle refused (needs stage C)",
      raises(ConfigError, make, extra_options={'mode': 'angle'}))
check("microsteps 32 sent",
      "microsteps=32" in make(stepper_opts={'microsteps': '32'})[0]
      .config_cmds(0)[0])
check("microsteps 3 refused",
      raises(ConfigError, make, stepper_opts={'microsteps': '3'}))
check("microsteps 512 refused",
      raises(ConfigError, make, stepper_opts={'microsteps': '512'}))
check("full_steps_per_rotation 400 -> 100 pole pairs (cap at 120 mm/s)",
      "pole_pairs=100" in make(stepper_opts={
          'full_steps_per_rotation': '400'},
          printer_opts={'max_velocity': '120'})[0].config_cmds(0)[0])
check("full_steps_per_rotation 202 refused",
      raises(ConfigError, make,
             stepper_opts={'full_steps_per_rotation': '202'}))
for opt, bad in (('phase_resistance', '0.05'), ('phase_resistance', '25'),
                 ('phase_inductance', '0.00005'),
                 ('phase_inductance', '0.06'), ('torque_constant', '0.0005'),
                 ('torque_constant', '2.5'), ('lead', '0.001'),
                 ('lead', '-0.003'), ('hold_delay', '61'),
                 ('bus_voltage', '36')):
    check("%s %s refused (firmware's range)" % (opt, bad),
          raises(ConfigError, make, extra_options={opt: bad}))

# ---- Channel from the pins ----
o = make('stepper_y')[0]
check("stepper_y on motor1_*: channel 1 (dir inverted is fine)",
      o.channel == 1 and "channel=1" in o.config_cmds(0)[0])
o = make('stepper_z', extra_options={'run_current': '1.2',
                                     'hold_current': '1.0'})[0]
check("stepper_z on motor2_*: channel 2, limit 1.2 A",
      o.channel == 2 and o.max_current == 1.2)
check("mcu: prefix accepted",
      make(stepper_opts={'step_pin': 'mcu:motor0_step'})[0].channel == 0)
check("pins of two channels refused",
      raises(ConfigError, make, stepper_opts={'dir_pin': 'motor1_dir'}))
check("a stock PJ pin refused",
      raises(ConfigError, make, stepper_opts={'step_pin': 'PJ4'}))
check("step pin on another board refused",
      raises(ConfigError, make, stepper_opts={
          'step_pin': 'eboard:motor0_step'}))
check("motor3 refused (three channels)",
      raises(ConfigError, make, stepper_opts={
          'step_pin': 'motor3_step', 'dir_pin': 'motor3_dir',
          'enable_pin': 'motor3_enable'}))
check("step pin given as a dir pin refused",
      raises(ConfigError, make, stepper_opts={'step_pin': 'motor0_dir'}))
check("inverted enable refused",
      raises(ConfigError, make, stepper_opts={
          'enable_pin': '!motor0_enable'}))
check("no enable pin refused",
      raises(ConfigError, make, stepper_opts={'enable_pin': None}))
check("no [stepper_x] section refused",
      raises(ConfigError, creator5_motor.load_config_prefix,
             Section(Printer(Stepper(MCU())), "creator5_motor stepper_x",
                     STOCK_XY, {'printer': PRINTER})))

# ---- Current limits in the config ----
check("X run current 2.0 A (limit) taken (at 200 mm/s: cap 201.2)",
      make(extra_options={'run_current': '2.0'},
           printer_opts={'max_velocity': '200'})[0].run_current == 2.0)
check("X run current 2.1 A refused",
      raises(ConfigError, make, extra_options={'run_current': '2.1'}))
check("Z run current 1.3 A refused (limit 1.2 A: the 2.0 A trip)",
      raises(ConfigError, make, 'stepper_z', extra_options={
          'run_current': '1.3', 'hold_current': '1.0'}))
check("run current below 0.1 A refused",
      raises(ConfigError, make, extra_options={'run_current': '0.05',
                                               'hold_current': '0.05'}))
check("hold above run refused",
      raises(ConfigError, make, extra_options={'run_current': '1.0',
                                               'hold_current': '1.2'}))
check("hold 0 refused",
      raises(ConfigError, make, extra_options={'hold_current': '0'}))
check("hold defaults to run",
      make(options=dict((k, v) for k, v in STOCK_XY.items()
                        if k != 'hold_current'))[0].hold_current == 1.8)

# ---- Firmware check: Kiln's stage B dictionary only ----
obj, printer, mcu, st = make(mcu=MCU(cmds=STOCK_CMDS, constants={}))
err = raises(ConfigError, connect, printer, mcu, st)
check("Flashforge's firmware refused, pointing at creator5_mclib (%s)" % err,
      err and "creator5_mclib" in err and not mcu.config_cmds)
obj, printer, mcu, st = make(mcu=MCU(cmds=set(), constants={}))
err = raises(ConfigError, connect, printer, mcu, st)
check("stage A firmware (no STEPGLUE) refused (%s)" % err,
      err and "STEPGLUE" in err and not mcu.config_cmds)
obj, printer, mcu, st = make(mcu=MCU(cmds=KILN_CMDS - set(
    [creator5_motor.CMD_MODE])))
err = raises(ConfigError, connect, printer, mcu, st)
check("a missing command refused (%s)" % err,
      err and "motor_set_mode" in err and not mcu.config_cmds)
c = dict(KILN_CONSTANTS)
c['STEPGLUE'] = '2'
obj, printer, mcu, st = make(mcu=MCU(constants=c))
check("another STEPGLUE version refused",
      raises(ConfigError, connect, printer, mcu, st))

# ---- Mode hybrid (stage C) ----
def hybrid(extra=None, **kw):
    opts = {'mode': 'hybrid'}
    opts.update(extra or {})
    kw.setdefault('mcu', MCU(cmds=STAGEC_CMDS, constants=STAGEC_CONSTANTS))
    return make(extra_options=opts, **kw)


obj, printer, mcu, st = hybrid()
connect(printer, mcu, st)
check("hybrid: mode 3, then stage C's defaults in its units, then the"
      " configured motor values (dead-time loss 0 by default)",
      mcu.config_cmds[2:] == [
          "motor_set_mode oid=5 mode=3",
          "motor_stagec_config oid=5 up_crps=250 down_crps=200 stall_deg=75"
          " stall_dms=5 stall_min_crps=100 stall_fault=1 primed_ms=0",
          "motor_stagec_set_motor oid=5 r_uohm=1700000 l_nh=2600000"
          " ke_uvs=172900 vdt_mv=0"])
check("hybrid: dead_time_loss sent in mV",
      hybrid({'dead_time_loss': '0.18'})[0].config_cmds(0)[4]
      .endswith(" vdt_mv=180"))
check("hybrid: dead_time_loss above 3 V refused",
      raises(ConfigError, hybrid, {'dead_time_loss': '3.5'}))
check("hybrid: options sent",
      hybrid({'crossover_speed': '3', 'crossover_down': '2',
              'stall_angle': '60', 'stall_time': '0.001',
              'stall_min_speed': '1.5', 'stall_shutdown': 'False',
              'primed_time': '0.02'})[0]
      .config_cmds(0)[3]
      == "motor_stagec_config oid=0 up_crps=300 down_crps=200 stall_deg=60"
      " stall_dms=10 stall_min_crps=150 stall_fault=0 primed_ms=20")
check("hybrid: crossover_down at or above crossover_speed refused",
      raises(ConfigError, hybrid, {'crossover_down': '2.5'}))
check("stage C options ignored outside hybrid",
      len(make(extra_options={'stall_angle': '60'})[0].config_cmds(0)) == 3)
def stagec_fits(v_mm_s, current, rs=1.7, ls=0.0026, ke=0.1729, pp=50,
                rd=40.318):
    """Whether some d current from 0 to 0.9 x CURRENT (stagec.c's fw_id
    limit), with the q current that leaves, keeps the firmware's
    steady-state winding voltage within 0.85 x 21.6 V at motor speed
    V_MM_S: a scan independent of creator5_motor's own"""
    wm = v_mm_s / rd * 2 * math.pi
    for k in range(1001):
        i_d = -0.9 * current * k / 1000.
        i_q = math.sqrt(current ** 2 - i_d ** 2)
        vd = rs * i_d - pp * wm * ls * i_q
        vq = rs * i_q + pp * wm * ls * i_d + ke * wm
        if math.hypot(vd, vq) <= 0.85 * 21.6:
            return True
    return False


for amps in (1.8, 1.2, 0.5):
    cap = hybrid()[0].speed_cap(amps) * math.sqrt(2)
    check("hybrid: closed-loop cap at %.1f A (%.1f mm/s toolhead): the"
          " field-weakened voltage fits 0.85 x 21.6 V just below it, not"
          " just above" % (amps, cap / math.sqrt(2)),
          stagec_fits(cap * 0.995, amps)
          and not stagec_fits(cap * 1.005, amps))
check("hybrid: the cap stays above the open-loop one and above the cap"
      " without field weakening (0.85 x 21.6 V / ke)",
      hybrid()[0].speed_cap(1.8) > make()[0].speed_cap(1.8)
      and hybrid()[0].speed_cap(1.8) * math.sqrt(2)
      > 0.85 * 21.6 / 0.1729 / (2 * math.pi) * 40.318)
check("hybrid: max_velocity 500 taken (open loop refuses it)",
      raises(ConfigError, make, printer_opts={'max_velocity': '500'})
      and hybrid(printer_opts={'max_velocity': '500'})[0])
err = raises(ConfigError, hybrid, printer_opts={'max_velocity': '1000'})
check("hybrid: max_velocity 1000 refused at 1.8 A, closed-loop cap (%s)" % err,
      err and "closed-loop speed cap" in err)
obj, printer, mcu, st = hybrid(mcu=MCU(cmds=STAGEC_CMDS))
err = raises(ConfigError, connect, printer, mcu, st)
check("hybrid on a stage B firmware (no STEPGLUE_STAGEC) refused (%s)" % err,
      err and "STEPGLUE_STAGEC" in err and not mcu.config_cmds)
check("MOTOR_IDENTIFY only in hybrid",
      ("MOTOR_IDENTIFY", "STEPPER", "stepper_x") not in make()[1].gcode.mux)
obj, printer, mcu, st = hybrid()
connect(printer, mcu, st)
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: stage C line (%s)" % g.said[1:2],
      len(g.said) == 6 and "closed loop, observer confident" in g.said[1]
      and "load angle -12.5 deg (largest 41.2)" in g.said[1]
      and "R 1.712 ohm, L 2.58 mH" in g.said[1]
      and "handovers 4 (re-closed mid-blend 2), fallbacks 1, stalls 0"
      in g.said[1])
old_fw = dict(STAGEC_STATUS)
del old_fw['reclosures']
check("stage C status from firmware without the re-close count reads 0",
      creator5_motor.decode_stagec_status(old_fw)['reclosures'] == 0)
check("hybrid MOTOR_STATUS: the last fallback in mm/s, mm/s^2 and why (%s)"
      % g.said[2:],
      "last fallback (#3 since start-up) at motor speed 300.0 mm/s,"
      " acceleration -10000 mm/s^2: flux magnitude off, tracker error;"
      " load angle 23.4 deg, flux 62 % of expected" in g.said[2])
obj.fallback_cmd.reply['count'] = 0
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: no fallback yet",
      "no fallback since start-up" in g.said[2])
obj.fallback_cmd.reply['count'] = 3
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: the last missed handover, what held it back in ms"
      " (%s)" % g.said[3:],
      "last missed handover (#2 since start-up): 30.0 ms above the handover"
      " speed, up to 300.0 mm/s, acceleration up to 20000 mm/s^2, stayed"
      " open loop: flux magnitude off 2.0 ms, tracker speed off the"
      " commanded 12.0 ms; longest confident run 0.6 ms of the 2.0 ms"
      " needed" in g.said[3])
obj.missed_cmd.reply['count'] = 0
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: no missed handover yet",
      "no missed handover since start-up" in g.said[3])
obj.missed_cmd.reply['count'] = 2
check("hybrid MOTOR_STATUS: the last dropped re-close (%s)" % g.said[4:],
      "last dropped re-close (#4 since start-up): the blend to open loop ran"
      " out at 120.0 mm/s, acceleration 30000 mm/s^2; 3.0 ms of it above the"
      " handover speed, not re-closed: tracker error 1.0 ms; longest"
      " confident run 1.5 ms; open loop 2.5 ms until the handover"
      in g.said[4])
obj.dropped_cmd.reply['fast'] = 0
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: a dropped re-close never back above the handover"
      " speed (%s)" % g.said[4:],
      "never back above the handover speed in it; open loop 2.5 ms"
      in g.said[4])
obj.dropped_cmd.reply['count'] = 0
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: no dropped re-close yet",
      "no dropped re-close since start-up" in g.said[4])
obj.dropped_cmd.reply.update(count=4, fast=60)
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: the last handover (%s)" % g.said[5:],
      g.said[5].endswith(
          "last handover (#7 since start-up): decided at 104.8 mm/s"
          " (filtered); commanded 85.0 mm/s then, peak 300.0 mm/s over the"
          " last 1.6-3.2 ms, filtered 86.0 mm/s, acceleration 30000 mm/s^2;"
          " confident 2.0 ms"))
obj.handover_cmd.reply.update(flags=0x01)
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: a primed handover with no steps arriving (%s)"
      % g.said[5:], g.said[5].endswith("; primed start, no steps arriving"))
obj.handover_cmd.reply['count'] = 0
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("hybrid MOTOR_STATUS: no handover yet",
      "no handover since start-up" in g.said[5])
obj.handover_cmd.reply.update(count=7, flags=0x02)
_, printer4, mcu4, st4 = hybrid(mcu=MCU(cmds=STAGEC_CMDS - set(
    [creator5_motor.CMD_STAGEC_HANDOVER]), constants=STAGEC_CONSTANTS))
err = raises(ConfigError, connect, printer4, mcu4, st4)
check("hybrid on a firmware without motor_stagec_query_handover refused (%s)"
      % err, err and "motor_stagec_query_handover" in err)
_, printer3, mcu3, st3 = hybrid(mcu=MCU(cmds=STAGEC_CMDS - set(
    [creator5_motor.CMD_STAGEC_DROPPED]), constants=STAGEC_CONSTANTS))
err = raises(ConfigError, connect, printer3, mcu3, st3)
check("hybrid on a firmware without motor_stagec_query_dropped refused (%s)"
      % err, err and "motor_stagec_query_dropped" in err)
_, printer2, mcu2, st2 = hybrid(mcu=MCU(cmds=STAGEC_CMDS - set(
    [creator5_motor.CMD_STAGEC_MISSED]), constants=STAGEC_CONSTANTS))
err = raises(ConfigError, connect, printer2, mcu2, st2)
check("hybrid on a firmware without motor_stagec_query_missed refused (%s)"
      % err, err and "motor_stagec_query_missed" in err)
# The identification: running, then done (flags 0x20) with its results
sq = obj.stagec_query_cmd.reply
sq.update(state=4, flags=0x10)


def ident_done(now):
    if now >= 100.5:
        sq.update(state=0, flags=0x20, ident_r_uohm=1634000,
                  ident_l_nh=3170000, ident_vdt_mv=240)


printer.reactor.on_pause = [ident_done]
g = GCmd()
printer.gcode.mux[("MOTOR_IDENTIFY", "STEPPER", "stepper_x")](g)
check("MOTOR_IDENTIFY: sent after the moves, not applied by default",
      [5, 0] in mcu.queries and printer.toolhead.waits == 1)
check("MOTOR_IDENTIFY: waits for the result, reports it against the"
      " configured values (%s)" % g.said,
      len(g.said) == 1 and "(not applied; APPLY=1 uses these values)"
      in g.said[0]
      and "R 1.634 ohm (configured 1.700, -3.9 %)" in g.said[0]
      and "L 3.17 mH (configured 2.60, +21.9 %)" in g.said[0]
      and "dead-time loss 0.24 V (configured 0.00)" in g.said[0])
sq.update(state=4, flags=0x10)
printer.reactor.now = 100.
g = GCmd(APPLY='1')
printer.gcode.mux[("MOTOR_IDENTIFY", "STEPPER", "stepper_x")](g)
check("MOTOR_IDENTIFY APPLY=1: sent with apply, says so",
      mcu.queries.count([5, 1]) == 1 and "in use from now on" in g.said[0])
sq.update(state=4, flags=0x10)
printer.reactor.on_pause = []
printer.reactor.now = 100.
err = raises(CommandError, printer.gcode.mux[
    ("MOTOR_IDENTIFY", "STEPPER", "stepper_x")], GCmd())
check("MOTOR_IDENTIFY: no result in time is an error (%s)" % err,
      err and "no result after" in err)
sq.update(state=0, flags=0x40)
err = raises(CommandError, printer.gcode.mux[
    ("MOTOR_IDENTIFY", "STEPPER", "stepper_x")], GCmd())
check("MOTOR_IDENTIFY: results out of range are an error (%s)" % err,
      err and "out of range" in err)
obj.identify_cmd.reply['ok'] = 0
check("MOTOR_IDENTIFY before start-up: error",
      raises(CommandError, printer.gcode.mux[
          ("MOTOR_IDENTIFY", "STEPPER", "stepper_x")], GCmd()))
check("stall fault decoded", creator5_motor.FAULTS[7] == 'stall')

# ---- Step on both edges ----
obj, printer, mcu, st = make(pulse=0.000002)
err = raises(ConfigError, connect, printer, mcu, st)
check("step_pulse_duration 2 us refused (%s)" % err,
      err and "step_pulse_duration" in err and not mcu.config_cmds)
obj, printer, mcu, st = make(pulse=0.0000001)
connect(printer, mcu, st)
check("step_pulse_duration 100 ns taken", len(mcu.config_cmds) == 3)

# ---- MOTOR_SET_CURRENT ----
obj, printer, mcu, st = make()
connect(printer, mcu, st)
cmd = printer.gcode.mux[("MOTOR_SET_CURRENT", "STEPPER", "stepper_x")]
g = GCmd()
cmd(g)
check("no parameters: report only", not mcu.sent and g.said
      and "run current 1.800 A, hold current 1.500 A" in g.said[0])
g = GCmd(CURRENT='1.2')
cmd(g)
check("CURRENT 1.2: sent in mA, hold lowered with it, after the moves",
      mcu.sent == [[5, 1200, 1200, 500]] and printer.toolhead.waits == 1
      and obj.hold_current == 1.2)
mcu.sent[:] = []
check("CURRENT 2.5 refused",
      raises(CommandError, cmd, GCmd(CURRENT='2.5')) and not mcu.sent)
check("HOLDCURRENT above run refused",
      raises(CommandError, cmd, GCmd(HOLDCURRENT='1.5')) and not mcu.sent)
check("HOLDCURRENT 0 refused",
      raises(CommandError, cmd, GCmd(HOLDCURRENT='0')) and not mcu.sent)
printer.toolhead.max_velocity = 210.
err = raises(CommandError, cmd, GCmd(CURRENT='2.0'))
check("CURRENT 2.0 refused at 210 mm/s (cap 201.2): %s" % err,
      err and "201.2" in err and not mcu.sent)
printer.toolhead.max_velocity = 200.
cmd(GCmd(CURRENT='2.0'))
check("CURRENT 2.0 taken after SET_VELOCITY_LIMIT 200",
      mcu.sent == [[5, 2000, 1200, 500]])
obj, printer, mcu, st = make()
check("MOTOR_SET_CURRENT before the config refused",
      raises(CommandError, printer.gcode.mux[
          ("MOTOR_SET_CURRENT", "STEPPER", "stepper_x")],
          GCmd(CURRENT='1.0')))
check("MOTOR_STATUS before the config refused",
      raises(CommandError, printer.gcode.mux[
          ("MOTOR_STATUS", "STEPPER", "stepper_x")], GCmd()))

# ---- Status ----
obj, printer, mcu, st = make()
connect(printer, mcu, st)
for cb in printer.handlers["klippy:ready"]:
    cb()
check("status polled once a second after ready",
      len(printer.reactor.timers) == 1
      and printer.reactor.timers[0][1] == 101.)
nxt = printer.reactor.timers[0][0](101.)
s = obj.get_status()
check("motor_status decoded (flags, position, peak, loop time, counters)",
      mcu.queries == [[5]] and nxt == 102.
      and s['flags'] == ['configured', 'ready', 'energized']
      and s['fault'] == '' and s['position'] == -1234
      and s['peak_current'] == 1.65 and abs(s['loop_time'] - 7.5e-6) < 1e-12
      and s['extrapolated'] == 12 and s['saturated'] == 3
      and s['run_current'] == 1.8)
check("current cut by the bus voltage logged once (%s)" % logged.records,
      len(logged.records) == 1 and "bus voltage in 3" in logged.records[0])
printer.reactor.timers[0][0](102.)
check("... and not again within a minute", len(logged.records) == 1)
g = GCmd()
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("MOTOR_STATUS reports it (%s)" % g.said,
      g.said and "energized" in g.said[0] and "-1234" in g.said[0]
      and "7.5 us" in g.said[0])
check("faults decoded",
      creator5_motor.decode_status(dict(STATUS, flags=0x81, fault=2),
                                   6e8)['fault'] == 'current sense'
      and creator5_motor.decode_status(dict(STATUS, flags=0x81, fault=3),
                                       6e8)['flags'] == ['configured',
                                                         'fault'])
obj, printer, mcu, st = make(mcu=MCU(fileoutput=True))
connect(printer, mcu, st)
for cb in printer.handlers["klippy:ready"]:
    cb()
check("no polling in batch mode", not printer.reactor.timers)

# ---- Speed cap (stepglue.md section 4; klipper.md, the same table) ----
cap = make()[0].speed_cap
check("cap at 1.8 A: 214.6 mm/s (21.60 V)", round(cap(1.8), 1) == 214.6)
check("cap at 1.2 A: 267.0 mm/s", round(cap(1.2), 1) == 267.0)
check("cap at 2.0 A: 201.2 mm/s", round(cap(2.0), 1) == 201.2)
err = raises(ConfigError, make, printer_opts={'max_velocity': '300'})
check("max_velocity 300 at 1.8 A refused (%s)" % err,
      err and "214.6" in err and "21.60 V" in err)
check("max_velocity 280 at 1.2 A refused (cap 267.0)",
      raises(ConfigError, make, extra_options={'run_current': '1.2',
                                               'hold_current': '1.0'},
             printer_opts={'max_velocity': '280'}))
check("cartesian: no sqrt(2), 300 at 1.8 A taken (cap 303.5)",
      round(make(printer_opts={'max_velocity': '300',
                               'kinematics': 'cartesian'})[0]
            .speed_cap(1.8), 1) == 303.5)
z = make('stepper_z', extra_options={'run_current': '1.2',
                                     'hold_current': '1.0'})[0]
check("Z at 1.2 A: max_z_velocity cap 31.2 mm/s",
      round(z.speed_cap(1.2), 1) == 31.2)
err = raises(ConfigError, make, 'stepper_z', extra_options={
    'run_current': '1.2', 'hold_current': '1.0'},
    printer_opts={'max_z_velocity': '40'})
check("max_z_velocity 40 refused (%s)" % err,
      err and "max_z_velocity" in err)
check("no max_velocity: nothing to check",
      make(printer_opts={'max_velocity': None})[0].run_current == 1.8)
check("unusable gear_ratio refused",
      raises(ConfigError, make, stepper_opts={'gear_ratio': 'x'}))

# ---- MOTOR_PROBE (stepglue.md section 11) ----
def wired(mean_a, mean_b):
    """A board whose inputs 0, 1 drive sense A and 2, 3 sense B, with
    MEAN_A / MEAN_B counts per period on the driven winding's pin"""
    def board(channel, pin, window, settle, periods):
        used = periods
        a, b = (mean_a, 3) if pin < 2 else (-4, mean_b)
        return {'status': 0, 'used': used, 'sum_a': int(a * used),
                'sum_b': int(b * used)}
    return board


def probe_cmd(board, **params):
    obj, printer, mcu, st = make(mcu=ProbeMCU(board))
    connect(printer, mcu, st)
    gcmd = GCmd(**params)
    cmd = printer.gcode.mux[("MOTOR_PROBE", "STEPPER", "stepper_x")]
    try:
        cmd(gcmd)
        err = None
    except CommandError as e:
        err = str(e)
    return err, gcmd, mcu, printer


err, gcmd, mcu, printer = probe_cmd(wired(2800, 2790))
check("MOTOR_PROBE: four inputs, 1.5 V = 938 of 15000 ticks, settle 5 L/R"
      " (153 periods), 0.1 s (2000 periods), on channel 0",
      err is None and mcu.probes == [[0, p, 938, 153, 2000]
                                     for p in range(4)])
check("MOTOR_PROBE: waits for the moves first", printer.toolhead.waits == 1)
check("MOTOR_PROBE: result through the reactor, as the firmware assumes",
      printer.reactor.async_completed == 4 and gcmd.said
      and "as the firmware assumes" in gcmd.said[0]
      and "sense A: inputs 0, 1" in gcmd.said[0]
      and "zeros 8190 / 8201" in gcmd.said[0])


def swapped(channel, pin, window, settle, periods):
    a, b = (3, 2800) if pin in (0, 2) else (2800, 3)
    return {'status': 0, 'used': periods, 'sum_a': a * periods,
            'sum_b': b * periods}


err, gcmd, mcu, printer = probe_cmd(swapped)
check("MOTOR_PROBE: other pairs reported, NOT as assumed",
      err is None and "NOT as the firmware assumes" in gcmd.said[0]
      and "sense B: inputs 0, 2" in gcmd.said[0])
err, gcmd, mcu, printer = probe_cmd(wired(-2800, -2790))
check("MOTOR_PROBE: negative readings: the amplifier inverts, NOT as"
      " assumed", "inverts" in gcmd.said[0]
      and "NOT as the firmware assumes" in gcmd.said[0])
err, gcmd, mcu, printer = probe_cmd(wired(2800, 2790), PIN='2', TIME='0.5')
check("MOTOR_PROBE PIN=2 TIME=0.5: one input, 10000 periods",
      mcu.probes == [[0, 2, 938, 153, 10000]])
err, gcmd, mcu, printer = probe_cmd(
    lambda *a: {'status': 2, 'used': 0, 'sum_a': 0, 'sum_b': 0})
check("MOTOR_PROBE: an energized motor: error, M84 named (%s)" % err,
      err and "M84" in err and len(mcu.probes) == 1)
err, gcmd, mcu, printer = probe_cmd(wired(2800, 2790), VOLTAGE='3.0')
check("MOTOR_PROBE VOLTAGE=3.0 on X: 1.76 A, above hold 1.5 A: refused,"
      " nothing sent", err and "above the hold current" in err
      and not mcu.probes)
err, gcmd, mcu, printer = probe_cmd(wired(2800, 2790), PIN='4')
check("MOTOR_PROBE PIN=4 refused", err and "PIN" in err and not mcu.probes)
calls = []


def first_not_ready(channel, pin, window, settle, periods):
    calls.append(pin)
    if len(calls) == 1:
        return {'status': 1, 'used': 0, 'sum_a': 0, 'sum_b': 0}
    return wired(2800, 2790)(channel, pin, window, settle, periods)


err, gcmd, mcu, printer = probe_cmd(first_not_ready)
check("MOTOR_PROBE: power stage started by the first probe: asks again once"
      " after 0.2 s", err is None and calls == [0, 0, 1, 2, 3]
      and printer.reactor.paused == 1)
err, gcmd, mcu, printer = probe_cmd(
    lambda *a: {'status': 1, 'used': 0, 'sum_a': 0, 'sum_b': 0})
check("MOTOR_PROBE: still not ready: error, two tries (%s)" % err,
      err and "not ready" in err and len(mcu.probes) == 2)
err, gcmd, mcu, printer = probe_cmd(lambda *a: None)
check("MOTOR_PROBE: no answer: error", err and "no result" in err)
obj, printer, mcu, st = make()
connect(printer, mcu, st)
gcmd = GCmd()
check("MOTOR_PROBE on a firmware without it: error",
      "motor_probe" in str(raises(
          CommandError, printer.gcode.mux[("MOTOR_PROBE", "STEPPER",
                                           "stepper_x")], gcmd)))

# Two motors on one MCU: one handler, each result to its own section
pmcu = ProbeMCU(wired(2800, 2790))
x, xprinter, _, xst = make(mcu=pmcu)
connect(xprinter, pmcu, xst)
pmcu.callbacks = []
y, yprinter, _, yst = make('stepper_y', mcu=pmcu)
connect(yprinter, pmcu, yst)
gcmd = GCmd(PIN='0')
yprinter.gcode.mux[("MOTOR_PROBE", "STEPPER", "stepper_y")](gcmd)
check("two motors, one MCU: one handler; Y's result to Y",
      len(pmcu.responses) == 1 and pmcu.probes[-1][0] == 1
      and yprinter.reactor.async_completed == 1
      and xprinter.reactor.async_completed == 0)
pmcu2 = ProbeMCU(wired(2800, 2790))
x2, p2, _, st2 = make(mcu=pmcu2)
connect(p2, pmcu2, st2)
check("a new MCU object (RESTART): its own handler",
      len(pmcu2.responses) == 1)
check("probe findings: a reading under 3x the other pin's is unclear",
      "neither clearly" in creator5_motor.probe_findings(
          {0: (100, 60)}, 1.5, 1.7)[0][0])

BATCH_MOTOR = """
[creator5_motor %s]
run_current: %s
hold_current: %s
phase_resistance: 1.7
phase_inductance: 0.0026
torque_constant: 0.1729
"""
BATCH_CFG = """[mcu]
serial: /dev/null
[force_move]
enable_force_move: True
[printer]
kinematics: corexy
max_velocity: 210
max_accel: 5000
max_z_velocity: 20
max_z_accel: 100
[stepper_x]
step_pin: motor0_step
dir_pin: motor0_dir
enable_pin: motor0_enable
microsteps: 16
rotation_distance: 40.318
endstop_pin: PA15
position_endstop: 0
position_max: 300
[stepper_y]
step_pin: motor1_step
dir_pin: !motor1_dir
enable_pin: motor1_enable
microsteps: 16
rotation_distance: 40.484
endstop_pin: PE0
position_endstop: 0
position_max: 300
[stepper_z]
step_pin: motor2_step
dir_pin: motor2_dir
enable_pin: motor2_enable
microsteps: 16
rotation_distance: 8
gear_ratio: 2.4:1
endstop_pin: PE1
position_endstop: 0
position_max: 300
%s
[output_pin extra]
pin: %s
""" % ("".join(BATCH_MOTOR % m for m in (
    ("stepper_x", "1.8", "1.5"), ("stepper_y", "1.8", "1.5"),
    ("stepper_z", "1.2", "1.0"))), "%s")


def batch(klippy, dict_path, pin, x_extra=""):
    """Klipper's batch mode with the module copied into a copy of
    klippy/; returns (rc, log, the commands sent). X_EXTRA: more
    options for [creator5_motor stepper_x]."""
    tmp = tempfile.mkdtemp()
    try:
        kdir = os.path.join(tmp, "klippy")
        shutil.copytree(klippy, kdir, ignore=shutil.ignore_patterns(
            "*.pyc", "__pycache__", "*.so", "*.o"))
        shutil.copy(os.path.join(ROOT, "klipper", "creator5", "extras",
                                 "creator5_motor.py"),
                    os.path.join(kdir, "extras"))
        cfg = os.path.join(tmp, "printer.cfg")
        with open(cfg, "w") as f:
            f.write((BATCH_CFG % (pin,)).replace(
                "[creator5_motor stepper_x]\n",
                "[creator5_motor stepper_x]\n" + x_extra))
        gcode = os.path.join(tmp, "in.gcode")
        with open(gcode, "w") as f:
            f.write("SET_KINEMATIC_POSITION X=100 Y=100 Z=10\n"
                    "G1 X110 F6000\n"
                    "MOTOR_SET_CURRENT STEPPER=stepper_x CURRENT=1.5\n")
        out, log = os.path.join(tmp, "out"), os.path.join(tmp, "klippy.log")
        rc = subprocess.run(
            [sys.executable, os.path.join(kdir, "klippy.py"), cfg, "-i",
             gcode, "-o", out, "-d", dict_path, "-l", log], cwd=tmp,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=300, check=False).returncode
        sent = []
        if rc == 0:
            sent = subprocess.run(
                [sys.executable, os.path.join(kdir, "parsedump.py"),
                 dict_path, out], cwd=tmp, capture_output=True, text=True,
                timeout=120, check=False).stdout.splitlines()
        with open(log) as f:
            return rc, f.read(), sent
    finally:
        shutil.rmtree(tmp)


if len(sys.argv) > 2:
    klippy, dict_path = sys.argv[1], os.path.abspath(sys.argv[2])
    rc, log, sent = batch(klippy, dict_path, "PD2")
    check("batch: the config loads with the stage B dictionary (rc %d)"
          % rc, rc == 0)
    steppers = [c for c in sent if c.startswith("config_stepper ")]
    check("batch: three steppers on motor<N>_step, both edges, 100 ns",
          len(steppers) == 3 and all(
              "invert_step=4294967295 step_pulse_ticks=60" in c
              for c in steppers))
    motor = [c.split()[0] for c in sent
             if c.split()[0] in ("config_motor", "motor_set_current",
                                 "motor_set_mode")]
    check("batch: config_motor, motor_set_current, motor_set_mode per motor",
          motor[:9] == ["config_motor", "motor_set_current",
                        "motor_set_mode"] * 3)
    first = [i for i, c in enumerate(sent) if c.startswith("config_motor ")]
    last = [i for i, c in enumerate(sent)
            if c.startswith("config_stepper ")]
    check("batch: after the steppers' config_stepper",
          first and last and min(first) > max(last))
    check("batch: the Z motor on channel 2 at 1.2/1.0 A",
          any("channel=2" in c for c in sent)
          and any(c.startswith("motor_set_current ")
                  and c.endswith("run_ma=1200 hold_ma=1000 hold_delay_ms=500")
                  for c in sent))
    check("batch: the move steps",
          any(c.startswith("queue_step ") for c in sent))
    check("batch: MOTOR_SET_CURRENT sent",
          any(c.startswith("motor_set_current ") and "run_ma=1500" in c
              for c in sent))
    with open(dict_path) as f:
        has_stagec = '"STEPGLUE_STAGEC"' in f.read()
    rc, log, sent = batch(klippy, dict_path, "PD2", "mode: hybrid\n")
    if has_stagec:
        check("batch: X in mode hybrid, motor_stagec_config after its"
              " motor_set_mode (rc %d)" % rc,
              rc == 0 and any(
                  a.startswith("motor_set_mode ") and a.endswith("mode=3")
                  and b.startswith("motor_stagec_config ")
                  and b.endswith("stall_fault=1 primed_ms=0")
                  for a, b in zip(sent, sent[1:])))
    else:
        check("batch: mode hybrid refused without stage C",
              rc != 0 and "STEPGLUE_STAGEC" in log)
    rc, log, sent = batch(klippy, dict_path, "PB0")
    check("batch: PB0 (current sense) refused",
          rc != 0 and "pin PB0 is reserved for motor_sense" in log)

# ---- Ripple correction ----
RIPPLE_CMDS = KILN_CMDS | set([creator5_motor.CMD_RIPPLE,
                               creator5_motor.CMD_QUERY_OFFSET])
obj, printer, mcu, st = make(mcu=MCU(cmds=RIPPLE_CMDS),
                             extra_options={'ripple_1': '12.5, -3',
                                            'ripple_3': '0, 4.04'})
connect(printer, mcu, st)
check("ripple options sent after the mode, 0.1 mrad counts, zero terms not",
      obj.ripple_cmds(5) == [
          "motor_set_ripple oid=5 harmonic=1 dir=2 cos=125 sin=-30",
          "motor_set_ripple oid=5 harmonic=3 dir=2 cos=0 sin=40"])
check("ripple terms not in the config (they held it up: a 'Timer too"
      " close' at start), sent after it",
      mcu.config_cmds[3:] == [] and mcu.sent[:2] == [[5, 1, 2, 125, -30],
                                                     [5, 2, 2, 0, 0]])
check("... every harmonic, zeros too (an MCU kept over a RESTART has the"
      " terms last set)",
      sorted(a[1] for a in mcu.sent) == list(range(1, 9))
      and [5, 3, 2, 0, 40] in mcu.sent and [5, 8, 2, 0, 0] in mcu.sent)
check("no ripple options: nothing extra sent",
      len(make()[0].config_cmds(0)) == 3)
check("ripple over 300 mrad refused",
      raises(ConfigError, make, extra_options={'ripple_2': '301, 0'}))
check("ripple: one number refused",
      raises(ConfigError, make, extra_options={'ripple_2': '5'}))
ripple = printer.gcode.mux[("MOTOR_RIPPLE", "STEPPER", "stepper_x")]
g = GCmd(HARMONIC='4', COS='-7.5', SIN='20')
mcu.sent[:] = []
ripple(g)
check("MOTOR_RIPPLE sets one harmonic live and reports the table and offset",
      mcu.sent == [[5, 4, 2, -75, 200]] and "4: -7.5, 20.0" in g.said[0]
      and "1: 12.5, -3.0" in g.said[0] and "+72 / -3 mA" in g.said[0])
check("MOTOR_RIPPLE harmonic 9 refused",
      raises(CommandError, ripple, GCmd(HARMONIC='9')))
check("MOTOR_RIPPLE over 300 mrad refused",
      raises(CommandError, ripple, GCmd(HARMONIC='1', COS='400')))
obj, printer, mcu, st = make()
connect(printer, mcu, st)
check("MOTOR_RIPPLE on a firmware without it: an error",
      raises(CommandError, printer.gcode.mux[
          ("MOTOR_RIPPLE", "STEPPER", "stepper_x")], GCmd()))
check("ripple options on a firmware without it: refused at connect",
      raises(Exception, lambda: connect(*make(
          extra_options={'ripple_1': '1, 0'})[1:])))

# ---- Ripple by speed ----
KNOT_CMDS = RIPPLE_CMDS | set([creator5_motor.CMD_RIPPLE_KNOT])
obj, printer, mcu, st = make(mcu=MCU(cmds=KNOT_CMDS),
                             extra_options={'ripple_1': '\n50: 30.2, 39.7\n'
                                            '100: -12, 4\n150: 0, 0',
                                            'ripple_2': '1, 2',
                                            'ripple_4': '15: 5, 6'})
connect(printer, mcu, st)
check("ripple by speed: knots sent per harmonic in electrical Hz (40.318"
      " mm/rev, 50 pole pairs), no constant for those harmonics",
      sorted(obj.ripple_cmds(5)) == sorted([
          "motor_set_ripple oid=5 harmonic=2 dir=2 cos=10 sin=20",
          "motor_set_ripple_knot oid=5 harmonic=1 dir=2 knot=0 hz=62 cos=302"
          " sin=397",
          "motor_set_ripple_knot oid=5 harmonic=1 dir=2 knot=1 hz=124"
          " cos=-120 sin=40",
          "motor_set_ripple_knot oid=5 harmonic=1 dir=2 knot=2 hz=186 cos=0"
          " sin=0",
          "motor_set_ripple_knot oid=5 harmonic=4 dir=2 knot=0 hz=19 cos=50"
          " sin=60"]))
check("ripple by speed: SAVE_CONFIG form",
      obj.ripple_options() == {
          'ripple_1': "\n50: 30.2, 39.7\n100: -12.0, 4.0\n150: 0.0, 0.0",
          'ripple_2': "1.0, 2.0", 'ripple_3': "0.0, 0.0",
          'ripple_4': "\n15: 5.0, 6.0", 'ripple_5': "0.0, 0.0",
          'ripple_6': "0.0, 0.0", 'ripple_7': "0.0, 0.0",
          'ripple_8': "0.0, 0.0"})
for bad, why in (('100: 1, 2\n50: 1, 2', "speeds not rising"),
                 ('0: 1, 2', "speed 0"),
                 ('50: 1', "one number"),
                 ('50: 301, 0', "over 300 mrad"),
                 ('\n'.join('%d: 0, 0' % (v,) for v in range(10, 80, 10)),
                  "7 speeds"),
                 ('50: 1, 2\n50.2: 1, 2', "two speeds, one Hz")):
    check("ripple by speed: %s refused" % (why,),
          raises(ConfigError, lambda: connect(*make(
              mcu=MCU(cmds=KNOT_CMDS),
              extra_options={'ripple_3': bad})[1:])))
check("ripple by speed on a firmware without it: refused at connect",
      raises(Exception, lambda: connect(*make(
          mcu=MCU(cmds=RIPPLE_CMDS),
          extra_options={'ripple_2': '50: 1, 0'})[1:])))
ripple = printer.gcode.mux[("MOTOR_RIPPLE", "STEPPER", "stepper_x")]
mcu.sent[:] = []
def klipper_params(line):
    """A G-code line's extended parameters the way Klipper's gcode.py
    takes them: cut at the first ';', then shell-style words with '#'
    and ';' as comments"""
    import shlex
    cpos = line.find(';')
    if cpos >= 0:
        line = line[:cpos]
    s = shlex.shlex(line.split(None, 1)[1], posix=True)
    s.whitespace_split = True
    s.commenters = '#;'
    return dict(w.split('=', 1) for w in s)


g = GCmd(**klipper_params('MOTOR_RIPPLE STEPPER=stepper_x HARMONIC=3'
                          ' SCHEDULE="60: 1, 2 | 200: 3, 4"'))
del g.params['STEPPER']
ripple(g)
check("MOTOR_RIPPLE HARMONIC=3 SCHEDULE= sends the knots live and reports"
      " them",
      mcu.sent == [[5, 3, 2, 0, 74, 10, 20], [5, 3, 2, 1, 248, 30, 40]]
      and "3 by speed: 60 mm/s (1.0, 2.0), 200 mm/s (3.0, 4.0)" in g.said[0])
mcu.sent[:] = []
g = GCmd(HARMONIC='1', COS='5', SIN='6')
ripple(g)
check("MOTOR_RIPPLE HARMONIC=1 COS= SIN= replaces harmonic 1's schedule"
      " only",
      mcu.sent == [[5, 1, 2, 50, 60]] and obj.knots[0] == []
      and "1: 5.0, 6.0" in g.said[0] and "3 by speed" in g.said[0])
check("MOTOR_RIPPLE: a bad SCHEDULE refused",
      raises(CommandError, ripple,
             GCmd(HARMONIC='1', SCHEDULE='60: 1, 2 | 30: 1, 2')))
check("(why '|': rows split by ';' leave the line cut at a G-code comment,"
      " a quote unclosed: Klipper's \"Malformed command\")",
      raises(ValueError, klipper_params,
             'MOTOR_RIPPLE HARMONIC=1 SCHEDULE="60: 1, 2; 200: 3, 4"'))
check("MOTOR_RIPPLE: SCHEDULE without HARMONIC refused",
      raises(CommandError, ripple, GCmd(SCHEDULE='60: 1, 2')))

# ---- Ripple per direction ----
for inverted, fw in ((False, (0, 1)), (True, (1, 0))):
    obj, printer, mcu, st = make(mcu=MCU(cmds=KNOT_CMDS),
                                 extra_options={
                                     'ripple_1': '\n50: 1, 2 / 3, 4\n'
                                     '100: 5, 6 / 7, 8',
                                     'ripple_2': '1, 2 / -1, -2'})
    st.inverted = inverted
    connect(printer, mcu, st)
    check("per direction (dir pin %s): forward to the firmware's %s, reverse"
          " to its %s, a schedule each" % (
              "inverted" if inverted else "as is",
              ("up", "down")[fw[0]], ("up", "down")[fw[1]]),
          sorted(obj.ripple_cmds(5)) == sorted([
              "motor_set_ripple oid=5 harmonic=2 dir=%d cos=10 sin=20"
              % (fw[0],),
              "motor_set_ripple oid=5 harmonic=2 dir=%d cos=-10 sin=-20"
              % (fw[1],),
              "motor_set_ripple_knot oid=5 harmonic=1 dir=%d knot=0 hz=62"
              " cos=10 sin=20" % (fw[0],),
              "motor_set_ripple_knot oid=5 harmonic=1 dir=%d knot=1 hz=124"
              " cos=50 sin=60" % (fw[0],),
              "motor_set_ripple_knot oid=5 harmonic=1 dir=%d knot=0 hz=62"
              " cos=30 sin=40" % (fw[1],),
              "motor_set_ripple_knot oid=5 harmonic=1 dir=%d knot=1 hz=124"
              " cos=70 sin=80" % (fw[1],)]))
check("per direction: SAVE_CONFIG form and report",
      obj.ripple_options()['ripple_1']
      == "\n50: 1.0, 2.0 / 3.0, 4.0\n100: 5.0, 6.0 / 7.0, 8.0"
      and obj.ripple_options()['ripple_2'] == "1.0, 2.0 / -1.0, -2.0"
      and "2: 1.0, 2.0 / -1.0, -2.0" in obj.ripple_text()
      and "50 mm/s (1.0, 2.0 / 3.0, 4.0)" in obj.ripple_text())
check("per direction: a schedule line with both the same reads as one",
      creator5_motor.Creator5Motor.parse_ripple_schedule("50: 1, 2 / 1, 2")
      == [(50., (1., 2.), (1., 2.))])
check("per direction: three pairs refused",
      raises(ConfigError, make, extra_options={'ripple_2': '1, 2 / 3, 4 / 5, 6'}))

# ---- Fixed sense offset ----
OFS_CMDS = RIPPLE_CMDS | set([creator5_motor.CMD_OFFSET])
obj, printer, mcu, st = make(mcu=MCU(cmds=OFS_CMDS),
                             extra_options={'sense_offset': '84.6, -12'})
connect(printer, mcu, st)
check("sense_offset sent last, rounded mA, learning off",
      mcu.config_cmds[-1] == "motor_set_offset oid=5 a_ma=85 b_ma=-12 learn=0")
check("sense_offset over 200 mA refused",
      raises(ConfigError, make, extra_options={'sense_offset': '201, 0'}))
check("sense_offset on a firmware without it: refused at connect",
      raises(Exception, lambda: connect(*make(
          mcu=MCU(cmds=RIPPLE_CMDS),
          extra_options={'sense_offset': '1, 0'})[1:])))
g = GCmd()
mcu.sent[:] = []
printer.gcode.mux[("MOTOR_STATUS", "STEPPER", "stepper_x")](g)
check("MOTOR_STATUS: the sense offset, read only (%s)" % g.said[0],
      g.said[0].endswith("; sense offset +72 / -3 mA (learned 2000 ms)")
      and mcu.sent == [])
so = printer.gcode.mux[("MOTOR_SENSE_OFFSET", "STEPPER", "stepper_x")]
mcu.sent[:] = []
g = GCmd(A='90')
so(g)
check("MOTOR_SENSE_OFFSET A=90: B kept from the firmware, learning off",
      mcu.sent == [[5, 90, -3, 0]] and "fixed" in g.said[0])
mcu.sent[:] = []
so(GCmd(LEARN='1'))
check("MOTOR_SENSE_OFFSET LEARN=1: learning from the offset in use",
      mcu.sent == [[5, 72, -3, 1]] and obj.sense_offset is None)
check("learned: no sense_offset in SAVE_CONFIG's options",
      'sense_offset' not in obj.ripple_options())
check("read_offset: the firmware's offset and learning time",
      obj.read_offset() == (72, -3, 2000))
mcu.sent[:] = []
obj.set_offset(70, -5, False)
check("set_offset fixed: sent, and saved with the ripple terms (they hold"
      " for it)", mcu.sent == [[5, 70, -5, 0]] and obj.sense_offset == (70, -5)
      and obj.ripple_options()['sense_offset'] == "70, -5")

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
