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
        return v

    def getint(self, option, default=sentinel, minval=None, maxval=None,
               note_valid=True):
        return self._num(int, option, default, minval, maxval)

    def getfloat(self, option, default=sentinel, minval=None, maxval=None,
                 above=None, below=None, note_valid=True):
        return self._num(float, option, default, minval, maxval, above)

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

    def get_float(self, name, default=sentinel):
        if name in self.params:
            return float(self.params[name])
        return default

    def respond_info(self, msg):
        self.said.append(msg)


class Toolhead:
    def __init__(self):
        self.waits = 0
        self.max_velocity = 230.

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
        assert respformat == creator5_motor.RESP_STATUS
        return Cmd(self.queries, dict(STATUS))

    def get_constants(self):
        return self.constants

    def get_constant_float(self, name):
        return float(self.constants[name])

    def is_fileoutput(self):
        return self.fileoutput


class Stepper:
    def __init__(self, mcu, pulse=None):
        self.mcu = mcu
        # Klipper's stepper.py: a step_pulse_duration from the config
        # (None: unset) and the both-edge decision at its _build_config
        self.pulse = pulse
        self.req_both = False
        self.both = False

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


class Reactor:
    def __init__(self):
        self.timers = []

    def monotonic(self):
        return 100.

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
PRINTER = {'kinematics': 'corexy', 'max_velocity': '230',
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
                           'max_current': 2.0, 'speed_cap': 238.9})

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
o = make('stepper_z', extra_options={'run_current': '1.3',
                                     'hold_current': '1.1'})[0]
check("stepper_z on motor2_*: channel 2, limit 1.5 A",
      o.channel == 2 and o.max_current == 1.5)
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
check("X run current 2.0 A (limit) taken (at 200 mm/s: cap 224.1)",
      make(extra_options={'run_current': '2.0'},
           printer_opts={'max_velocity': '200'})[0].run_current == 2.0)
check("X run current 2.1 A refused",
      raises(ConfigError, make, extra_options={'run_current': '2.1'}))
check("Z run current 1.6 A refused (limit 1.5 A)",
      raises(ConfigError, make, 'stepper_z', extra_options={
          'run_current': '1.6', 'hold_current': '1.0'}))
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
printer.toolhead.max_velocity = 230.
err = raises(CommandError, cmd, GCmd(CURRENT='2.0'))
check("CURRENT 2.0 refused at 230 mm/s (cap 224.1): %s" % err,
      err and "224.1" in err and not mcu.sent)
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
check("cap at 1.8 A: 238.9 mm/s", round(cap(1.8), 1) == 238.9)
check("cap at 1.2 A: 296.9 mm/s", round(cap(1.2), 1) == 296.9)
check("cap at 2.0 A: 224.1 mm/s", round(cap(2.0), 1) == 224.1)
err = raises(ConfigError, make, printer_opts={'max_velocity': '300'})
check("max_velocity 300 at 1.8 A refused (%s)" % err,
      err and "238.9" in err)
check("max_velocity 300 at 1.2 A refused (cap 296.9)",
      raises(ConfigError, make, extra_options={'run_current': '1.2',
                                               'hold_current': '1.0'},
             printer_opts={'max_velocity': '300'}))
check("cartesian: no sqrt(2), 300 at 1.8 A taken (cap 337.9)",
      round(make(printer_opts={'max_velocity': '300',
                               'kinematics': 'cartesian'})[0]
            .speed_cap(1.8), 1) == 337.9)
z = make('stepper_z', extra_options={'run_current': '1.3',
                                     'hold_current': '1.1'})[0]
check("Z at 1.3 A: max_z_velocity cap 33.4 mm/s",
      round(z.speed_cap(1.3), 1) == 33.4)
err = raises(ConfigError, make, 'stepper_z', extra_options={
    'run_current': '1.3', 'hold_current': '1.1'},
    printer_opts={'max_z_velocity': '40'})
check("max_z_velocity 40 refused (%s)" % err,
      err and "max_z_velocity" in err)
check("no max_velocity: nothing to check",
      make(printer_opts={'max_velocity': None})[0].run_current == 1.8)
check("unusable gear_ratio refused",
      raises(ConfigError, make, stepper_opts={'gear_ratio': 'x'}))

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
max_velocity: 230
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
    ("stepper_z", "1.3", "1.1"))), "%s")


def batch(klippy, dict_path, pin):
    """Klipper's batch mode with the module copied into a copy of
    klippy/; returns (rc, log, the commands sent)."""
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
            f.write(BATCH_CFG % (pin,))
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
    check("batch: the Z motor on channel 2 at 1.3/1.1 A",
          any("channel=2" in c for c in sent)
          and any(c.startswith("motor_set_current ")
                  and c.endswith("run_ma=1300 hold_ma=1100 hold_delay_ms=500")
                  for c in sent))
    check("batch: the move steps",
          any(c.startswith("queue_step ") for c in sent))
    check("batch: MOTOR_SET_CURRENT sent",
          any(c.startswith("motor_set_current ") and "run_ma=1500" in c
              for c in sent))
    rc, log, sent = batch(klippy, dict_path, "PB0")
    check("batch: PB0 (current sense) refused",
          rc != 0 and "pin PB0 is reserved for motor_sense" in log)

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
