#!/usr/bin/env python3
"""creator5_mclib (klipper/creator5/extras/creator5_mclib.py), the Creator 5
main board's motor setup, with a stand-in printer: the commands it sends and
their units, the current limits (config and MCLIB_SET_CURRENT), the stall
threshold, the motor picked by its port J pins, the refused stall-flag
endstops and the firmware check.

usage: python3 tools/test_creator5_mclib.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_mclib  # noqa: E402

fails = 0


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

    def getboolean(self, option, default=sentinel, note_valid=True):
        v = self._raw(option, default)
        if isinstance(v, str):
            return v.lower() in ("1", "true", "yes")
        return bool(v)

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

    def wait_moves(self):
        self.waits += 1


class Cmd:
    def __init__(self, sent):
        self.sent = sent

    def send(self, data=(), minclock=0, reqclock=0):
        self.sent.append(list(data))


# The stock firmware's commands (mainBoardGD.dict.json) and its motor names
STOCK_CMDS = set([creator5_mclib.CMD_CONFIG, creator5_mclib.CMD_MICROSTEP,
                  creator5_mclib.CMD_CURRENT, creator5_mclib.CMD_STALL,
                  creator5_mclib.CMD_DAMP])
STOCK_MOTORS = {'stepper_x': 0, 'stepper_y': 1, 'stepper_z': 2,
                'extruder': 3}


class MCU:
    def __init__(self, cmds=STOCK_CMDS, motors=STOCK_MOTORS):
        self.cmds, self.motors = cmds, motors
        self.config_cmds, self.callbacks, self.sent = [], [], []
        self.oids = 5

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

    def get_enumerations(self):
        return {'stepper': dict(self.motors)}


class Stepper:
    def __init__(self, mcu):
        self.mcu = mcu

    def get_mcu(self):
        return self.mcu


class ForceMove:
    def __init__(self, mcu):
        self.mcu = mcu

    def lookup_stepper(self, name):
        return Stepper(self.mcu)


class Printer:
    config_error = ConfigError
    command_error = CommandError

    def __init__(self, mcu):
        self.gcode, self.toolhead = GCode(), Toolhead()
        self.force_move = ForceMove(mcu)
        self.handlers = {}

    def lookup_object(self, name, default=None):
        return {'gcode': self.gcode, 'toolhead': self.toolhead,
                'force_move': self.force_move}.get(name, default)

    def load_object(self, config, name):
        return self.lookup_object(name)

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)


STOCK_XY = {'phase_resistance': '1.7', 'phase_inductance': '0.0026',
            'torque_constant': '0.1729', 'bus_voltage': '24',
            'run_current': '1.8', 'hold_current': '1.5'}
# Stock's pins: Klipper's stepper_x steps the PJ4 group (the firmware's
# stepper_x), stepper_y the PJ0 group (its stepper_y), stepper_z PJ8
PINS = {'stepper_x': ('PJ4', 'PJ5', '!PJ6'),
        'stepper_y': ('PJ0', '!PJ1', '!PJ2'),
        'stepper_z': ('PJ8', 'PJ9', '!PJ10')}
STEPPER = {'microsteps': '16', 'endstop_pin': 'PA15'}


def make(stepper='stepper_x', options=None, stepper_opts=None, mcu=None,
         extra_options=None):
    mcu = mcu or MCU()
    printer = Printer(mcu)
    opts = dict(STOCK_XY if options is None else options)
    opts.update(extra_options or {})
    sopts = dict(STEPPER)
    step, dirp, enable = PINS.get(stepper, PINS['stepper_x'])
    sopts.update({'step_pin': step, 'dir_pin': dirp, 'enable_pin': enable})
    sopts.update(stepper_opts or {})
    sections = {stepper: sopts}
    config = Section(printer, "creator5_mclib " + stepper, opts, sections)
    obj = creator5_mclib.load_config_prefix(config)
    return obj, printer, mcu


def connect(printer, mcu):
    for cb in printer.handlers["klippy:mcu_identify"]:
        cb()
    for cb in mcu.callbacks:
        cb()


def raises(exc, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except exc as e:
        return str(e) or True
    return False


# ---- The setup sent at start: stock's values, in the firmware's units ----
obj, printer, mcu = make()
connect(printer, mcu)
check("setup: stock X values in mOhm, uH, 1e-6, mA; stall off; no damping",
      mcu.config_cmds == [
          "config_mclib oid=5 stepper=stepper_x rs=1700 ls=2600 km=172900",
          "mclib_config_microstep oid=5 interpolate=1 mstep=4",
          "mclib_set_current oid=5 run_current=1800 hold_current=1500",
          "mclib_config_stalldetect oid=5 stallthrs=0",
          "mclib_set_resonance_damp oid=5 tdx=1 amp=0 phase1=0 phase2=0",
          "mclib_set_resonance_damp oid=5 tdx=2 amp=0 phase1=0 phase2=0",
          "mclib_set_resonance_damp oid=5 tdx=4 amp=0 phase1=0 phase2=0"])
check("status", obj.get_status() == {'motor': 'stepper_x',
                                     'run_current': 1.8, 'hold_current': 1.5,
                                     'max_current': 2.0})

# Rounded, not cut: 0.0029 H * 1e6 is 2899.999... in floating point
obj, printer, mcu = make(extra_options={'phase_inductance': '0.0029',
                                        'run_current': '1.15',
                                        'hold_current': '0.29'})
cmds = obj.config_cmds(0)
check("units rounded (2.9 mH -> 2900 uH, 1.15 A -> 1150 mA, 0.29 -> 290)",
      "ls=2900" in cmds[0] and "run_current=1150 hold_current=290" in cmds[2])

# Stall threshold: volts, scaled once (stock's Z 0.6 V -> 600 mV)
obj, printer, mcu = make('stepper_z', extra_options={
    'run_current': '1.3', 'hold_current': '1.1', 'stall_threshold': '0.6'},
    stepper_opts={'endstop_pin': 'probe:z_virtual_endstop'})
check("stall_threshold 0.6 A sent as 600",
      obj.config_cmds(0)[3] == "mclib_config_stalldetect oid=0 stallthrs=600")
check("stall_threshold above the current cap refused",
      raises(ConfigError, make, extra_options={'stall_threshold': '2.5'}))
check("interpolate off sent as 0",
      "interpolate=0" in make(extra_options={'interpolate': 'False'})[0]
      .config_cmds(0)[1])
check("microsteps 32 -> mstep 5",
      "mstep=5" in make(stepper_opts={'microsteps': '32'})[0]
      .config_cmds(0)[1])
check("microsteps 3 refused",
      raises(ConfigError, make, stepper_opts={'microsteps': '3'}))

# ---- Current limits in the config ----
check("X run current 2.0 A (cap) taken",
      make(extra_options={'run_current': '2.0'})[0].run_current == 2.0)
check("X run current 2.1 A refused",
      raises(ConfigError, make, extra_options={'run_current': '2.1'}))
check("stock's 4 A refused",
      raises(ConfigError, make, extra_options={'run_current': '4'}))
check("Z run current 1.6 A refused (cap 1.5 A)",
      raises(ConfigError, make, 'stepper_z', extra_options={
          'run_current': '1.6', 'hold_current': '1.0'}))
check("hold above run refused",
      raises(ConfigError, make, extra_options={'run_current': '1.0',
                                               'hold_current': '1.2'}))
check("hold 0 refused",
      raises(ConfigError, make, extra_options={'hold_current': '0'}))
opts = dict(STOCK_XY)
del opts['hold_current']
check("hold defaults to run", make(options=opts)[0].hold_current == 1.8)
check("phase resistance 0 refused",
      raises(ConfigError, make, extra_options={'phase_resistance': '0'}))
check("bus voltage 48 V refused",
      raises(ConfigError, make, extra_options={'bus_voltage': '48'}))

# ---- Motor names ----
check("Klipper's stepper_y on PJ0-2 is the firmware's stepper_y",
      make('stepper_y')[0].motor == 'stepper_y')
check("the motor follows the pins, not the section name",
      make('stepper_y', stepper_opts={'step_pin': 'PJ4', 'dir_pin': 'PJ5',
                                      'enable_pin': '!PJ6'})[0].motor
      == 'stepper_x')
check("stepper_z on PJ8-10", make('stepper_z', extra_options={
    'run_current': '1.3', 'hold_current': '1.1'})[0].motor == 'stepper_z')
for opts, what in (({'step_pin': 'PJ12', 'dir_pin': 'PJ13',
                     'enable_pin': '!PJ14'}, "the firmware's extruder (PJ12)"),
                   ({'step_pin': 'PJ5'}, "a step pin off a group start"),
                   ({'step_pin': 'eboard:PJ4'}, "another MCU's PJ4"),
                   ({'step_pin': 'PB14'}, "a real pin"),
                   ({'dir_pin': 'PJ1'}, "dir from another group"),
                   ({'enable_pin': '!PJ2'}, "enable from another group"),
                   ({'enable_pin': 'PJ6'}, "enable not inverted"),
                   ({'enable_pin': '!!PJ6'}, "enable inverted twice")):
    check("refused: %s" % what,
          raises(ConfigError, make, stepper_opts=opts))

# ---- No homing on the stall flags ----
for pin in ('PJ3', '^!PJ7', 'mcu:PJ11', '!mcu: pj3'):
    check("endstop_pin %s refused" % pin,
          raises(ConfigError, make, stepper_opts={'endstop_pin': pin}))
for pin in ('PA15', '!eboard:PA15', 'eboard:PJ3', 'probe:z_virtual_endstop'):
    check("endstop_pin %s taken" % pin,
          bool(make(stepper_opts={'endstop_pin': pin})[0]))

# ---- Firmware check ----
obj, printer, mcu = make(mcu=MCU(cmds=STOCK_CMDS - set(
    [creator5_mclib.CMD_STALL])))
check("firmware without mclib_config_stalldetect: config error",
      "mclib_config_stalldetect" in str(raises(ConfigError, connect,
                                               printer, mcu)))
check("... and nothing sent", mcu.config_cmds == [])
obj, printer, mcu = make(mcu=MCU(motors={'stepper_y': 1, 'stepper_z': 2}))
check("firmware without motor stepper_x: config error",
      raises(ConfigError, connect, printer, mcu))

# ---- MCLIB_SET_CURRENT ----
obj, printer, mcu = make()
mux = printer.gcode.mux[("MCLIB_SET_CURRENT", "STEPPER", "stepper_x")]
check("MCLIB_SET_CURRENT before the MCU is configured: error",
      raises(CommandError, mux, GCmd(CURRENT='1.0')))
connect(printer, mcu)
g = GCmd(CURRENT='1.2', HOLDCURRENT='0.8')
mux(g)
check("sets 1.2 / 0.8 A as mA after the moves",
      mcu.sent == [[5, 1200, 800]] and printer.toolhead.waits == 1)
check("reports", "run current 1.200 A, hold current 0.800 A" in g.said[0])
for params, what in (({'CURRENT': '2.5'}, "over the cap"),
                     ({'CURRENT': '4'}, "stock's 4 A"),
                     ({'CURRENT': '0'}, "zero"),
                     ({'HOLDCURRENT': '1.5'}, "hold above run"),
                     ({'CURRENT': '1.0', 'HOLDCURRENT': '0'}, "hold zero")):
    mcu.sent[:] = []
    check("MCLIB_SET_CURRENT %s refused, nothing sent" % what,
          raises(CommandError, mux, GCmd(**params)) and mcu.sent == []
          and obj.run_current == 1.2)
mcu.sent[:] = []
mux(GCmd(CURRENT='0.5'))
check("lowering run below hold lowers hold with it",
      mcu.sent == [[5, 500, 500]] and obj.hold_current == 0.5)
mcu.sent[:] = []
g = GCmd()
mux(g)
check("no parameters: report only", mcu.sent == [] and len(g.said) == 1)

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
