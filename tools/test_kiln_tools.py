#!/usr/bin/env python3
"""kiln_tools and kiln_print_start (klipper/common/extras/), Kiln's
multi-tool temperatures and print start waits, on a stand-in printer with a
stand-in tool changer (Kiln's interface: mounted(), explain(), as the
Creator 5's creator5_toolchange gives it): KILN_TOOL_TEMP for the tool in
use or any other, idle temperatures, the device description's idle_heating
and max_heating, the heat-up queue, the waits (M109's, MINIMUM/MAXIMUM) and
a cancel ending them; KILN_REQUIRE_TOOL; _PRINT_START_SLEEP; the cancel
endpoint wrapper; batch mode.

usage: python3 tools/test_kiln_tools.py
"""
import importlib
import logging
import os
import sys
import json
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# As klippy/extras on the printer, one package
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", "common", "extras")]
sys.modules["extras"] = extras
kt = importlib.import_module("extras.kiln_tools")
kps = importlib.import_module("extras.kiln_print_start")
TMP = tempfile.mkdtemp()


def device_file(params):
    """A device.json with these "tool.multi" parameters (None: none)"""
    path = os.path.join(TMP, "device-%d.json" % (len(os.listdir(TMP)),))
    data = {'id': 'test', 'features': {'tool.multi': True}}
    if params is not None:
        data['feature_params'] = {'tool.multi': params}
    with open(path, 'w') as f:
        json.dump(data, f)
    return path


# The Creator 5's description (buildroot/board/creator5/device.toml)
C5_DEVICE = device_file({'count': 4, 'kind': 'docked_head',
                         'idle_heating': True, 'max_heating': 2})

logging.disable(logging.CRITICAL)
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
    error = ConfigError

    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def get(self, option, default=sentinel):
        if option in self.options:
            return str(self.options[option])
        if default is sentinel:
            raise ConfigError(option)
        return default

    def getboolean(self, option, default=sentinel):
        v = self.get(option, default)
        if isinstance(v, bool):
            return v
        if str(v).lower() in ('true', '1', 'yes'):
            return True
        if str(v).lower() in ('false', '0', 'no'):
            return False
        raise ConfigError("%s: not a boolean" % (option,))

    def getint(self, option, default=sentinel, minval=None, maxval=None):
        v = int(self.get(option, default))
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)):
            raise ConfigError("%s out of range" % (option,))
        return v

    def getfloat(self, option, default=sentinel, minval=None, maxval=None,
                 above=None):
        v = float(self.get(option, default))
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)):
            raise ConfigError("%s out of range" % (option,))
        return v


class Reactor:
    NOW = 0.
    NEVER = 9e18

    def __init__(self, printer):
        self.printer, self.t, self.timers = printer, 100., []

    def monotonic(self):
        return self.t

    class Timer:
        def __init__(self, callback, waketime):
            self.callback, self.waketime = callback, waketime

    def register_timer(self, callback, waketime):
        timer = self.Timer(callback, waketime)
        self.timers.append(timer)
        return timer

    def update_timer(self, timer, waketime):
        timer.waketime = waketime

    def pause(self, waketime):
        self.t = max(self.t + 0.001, waketime)
        self.printer.tick(self.t)
        for timer in self.timers:
            if timer.waketime <= self.t:
                timer.waketime = timer.callback(self.t)
        return self.t


class GCode:
    def __init__(self):
        self.commands, self.said, self.ran = {}, [], []

    def register_command(self, cmd, func, desc=None):
        if func is None:
            return self.commands.pop(cmd, None)
        self.commands[cmd] = func
        return None

    def run_script_from_command(self, line):
        self.ran.append(line)

    def create_gcode_command(self, command, commandline, params):
        return GCmd(self, params)

    def respond_info(self, msg, log=True):
        self.said.append(msg)


class GCmd:
    def __init__(self, gcode, params):
        self.gcode, self.params = gcode, params

    def error(self, msg):
        return CommandError(msg)

    def get(self, name, default=sentinel):
        if name in self.params:
            return str(self.params[name])
        if default is sentinel:
            raise CommandError("missing " + name)
        return default

    def get_float(self, name, default=sentinel, minval=None, maxval=None):
        v = self.get(name, default)
        return None if v is None else float(v)

    def get_command_parameters(self):
        return dict(self.params)

    def get_int(self, name, default=sentinel, minval=None, maxval=None):
        v = int(self.get(name, default))
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)):
            raise CommandError("%s out of range" % (name,))
        return v

    def respond_info(self, msg, log=True):
        self.gcode.said.append(msg)


class Button:
    def __init__(self):
        self.pressed = False

    def get_status(self, eventtime):
        return {'state': 'PRESSED' if self.pressed else 'RELEASED'}


class Changer:
    """A Kiln tool changer from dock and grip switches (the Creator 5's
    rules: creator5_toolchange.mounted())"""
    def __init__(self, printer):
        self.p = printer
        self.ready = True

    def _state(self, n):
        dock, grip = self.p.docks[n].pressed, self.p.grips[n].pressed
        return ("both" if dock and grip else "carriage" if grip
                else "docked" if dock else "away")

    def mounted(self):
        if not self.ready:
            return -2
        states = [self._state(n) for n in range(4)]
        on = [n for n, st in enumerate(states) if st == "carriage"]
        if not on and states.count("docked") == 4:
            return -1
        if len(on) == 1 and states.count("docked") == 3:
            return on[0]
        return -2

    def explain(self):
        return ", ".join("T%d %s" % (n, self._state(n)) for n in range(4))


class Heater:
    def __init__(self, name):
        self.name, self.temp, self.target = name, 25., 0.
        self.rate = 10.     # C per second toward the target in tick()
        self.min_temp, self.max_temp = 0., 300.
        self.fail = None    # set_temp raises this (a heater's own error)

    def get_temp(self, eventtime):
        return self.temp, self.target

    def set_temp(self, degrees):
        # Klipper's heaters.py Heater.set_temp
        if degrees and (degrees < self.min_temp or degrees > self.max_temp):
            raise CommandError("Requested temperature (%.1f) out of range"
                               " (%.1f:%.1f)" % (degrees, self.min_temp,
                                                 self.max_temp))
        if degrees and self.fail:
            raise CommandError(self.fail)
        self.target = degrees

    def check_busy(self, eventtime):
        return abs(self.temp - self.target) > 1.


class ExtruderStepper:
    """The one extruder motor (on [extruder]): Klipper's pressure advance"""
    def __init__(self):
        # Klipper: 0 until its connect handler applies the config's
        self.pressure_advance = self.pressure_advance_smooth_time = 0.
        self.config_pa = 0.02
        self.config_smooth_time = 0.02


class Extruder:
    def __init__(self, heater, motor=False):
        self.heater = heater
        self.extruder_stepper = ExtruderStepper() if motor else None

    def get_heater(self):
        return self.heater


class Heaters:
    def __init__(self, printer):
        self.printer = printer

    def set_temperature(self, heater, temp, wait=False):
        heater.set_temp(temp)

    def lookup_heater(self, name):
        if name not in self.printer.heater_objs:
            raise ConfigError("Unknown heater '%s'" % (name,))
        return self.printer.heater_objs[name]


class Toolhead:
    active = 'extruder'     # Klipper's after a start

    def get_last_move_time(self):
        return 0.

    def get_extruder(self):
        name = self.active

        class Active:
            def get_name(self):
                return name
        return Active()


class Webhooks:
    def __init__(self):
        self.calls = []
        self._endpoints = {"pause_resume/cancel": self.calls.append}


class Printer:
    def __init__(self, batch=False):
        self.reactor = Reactor(self)
        self.gcode = GCode()
        self.webhooks = Webhooks()
        self.batch = batch
        self.shutdown = False
        self.docks = [Button() for _ in range(4)]
        self.grips = [Button() for _ in range(4)]
        for b in self.docks:
            b.pressed = True
        names = ['extruder', 'extruder1', 'extruder2', 'extruder3']
        self.heater_objs = {n: Heater(n) for n in names}
        self.heater_objs['heater_bed'] = Heater('heater_bed')
        self.objects = {'gcode': self.gcode, 'webhooks': self.webhooks,
                        'heaters': Heaters(self), 'toolhead': Toolhead()}
        self.objects['toolchanger'] = Changer(self)
        for n in range(4):
            self.objects[names[n]] = Extruder(self.heater_objs[names[n]],
                                              motor=n == 0)
        self.handlers = {}
        self.on_tick = None

    def get_reactor(self):
        return self.reactor

    def lookup_object(self, name, default=sentinel):
        if name in self.objects:
            return self.objects[name]
        if default is sentinel:
            raise ConfigError("no " + name)
        return default

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    # Klipper's Printer.config_error is the exception class
    config_error = ConfigError

    def get_start_args(self):
        return {'debugoutput': 'out'} if self.batch else {}

    def is_shutdown(self):
        return self.shutdown

    def tick(self, t):
        for h in self.heater_objs.values():
            d = h.target - h.temp if h.target > 0 else 25. - h.temp
            h.temp += max(-h.rate, min(h.rate, d))
        if self.on_tick:
            self.on_tick(t)

    def set_tool(self, n, dock, grip):
        self.docks[n].pressed, self.grips[n].pressed = dock, grip

    def mount(self, n):
        for i in range(4):
            self.set_tool(i, i != n, i == n)


HOTENDS = "extruder, extruder1, extruder2, extruder3"


def make(options=None, batch=False, printer=None):
    p = printer or Printer(batch=batch)
    opts = {'hotends': HOTENDS, 'device_file': C5_DEVICE}
    opts.update(options or {})
    p.objects['kiln_print_start'] = kps.load_config(Section(p, {}))
    mod = kt.load_config(Section(p, opts))
    p.objects['kiln_tools'] = mod

    def turn_off_heaters(gcmd):     # Klipper's (heaters.py)
        for h in p.heater_objs.values():
            h.target = 0.
    p.gcode.commands['TURN_OFF_HEATERS'] = turn_off_heaters
    applied = p.pa_applied = []

    def set_pa(gcmd):               # Klipper's mux, EXTRUDER=extruder
        applied.append(dict(gcmd.params))
    p.gcode.commands['SET_PRESSURE_ADVANCE'] = set_pa
    p.gcode.commands['ACTIVATE_EXTRUDER'] = lambda gcmd: None
    for h in p.handlers.get("klippy:connect", []):
        h()
    for h in p.handlers.get("klippy:ready", []):
        h()
    return p, mod


def cancel_at(p, t, when):
    """the print start's cancel watch goes active after when"""
    p.objects['kiln_print_start'].cancel_watch.active = t > when


def run(p, cmd, **params):
    try:
        p.gcode.commands[cmd](GCmd(p.gcode, params))
        return None
    except CommandError as e:
        return str(e)


def target(p, name):
    return p.heater_objs[name].target


# --- Which tool is in use: the changer's mounted() ------------------------
p, mod = make()
check("all docked: mounted -1", mod.mounted() == -1)
p.mount(2)
check("T2 on the carriage: mounted 2", mod.mounted() == 2
      and mod.get_status(0)['mounted'] == 2)
p.set_tool(2, True, True)
check("T2 with both switches: -2", mod.mounted() == -2)
p.set_tool(2, False, False)
check("T2 away: -2", mod.mounted() == -2)
p.mount(1)
p.set_tool(3, False, True)
check("two tools on the carriage: -2", mod.mounted() == -2)
p.mount(-1)
for n in range(4):
    p.set_tool(n, False, False)
check("every switch released (after a restart): -2", mod.mounted() == -2)


class StatusChanger:
    """klipper-toolchanger's object: a status, no mounted()"""
    def __init__(self):
        self.n = 1

    def get_status(self, eventtime):
        return {'tool_number': self.n}


p = Printer()
p.objects['toolchanger'] = StatusChanger()
p, mod = make(printer=p)
check("a changer without mounted(): its status' tool_number (1)",
      mod.mounted() == 1)
p.objects['toolchanger'].n = 7
check("... a number out of range reads -2", mod.mounted() == -2)


class ActiveExtruder:
    def __init__(self, name):
        self.name = name

    def get_name(self):
        return self.name


p = Printer()
del p.objects['toolchanger']
p.objects['toolhead'].get_extruder = lambda: ActiveExtruder('extruder3')
p, mod = make(printer=p)
check("no changer: the toolhead's active extruder (T3)", mod.mounted() == 3)
err = run(p, "KILN_TOOL_TEMP", S="200")
check("... and no T heats it", err is None and target(p, 'extruder3') == 200.)

# --- KILN_TOOL_TEMP --------------------------------------------------------
p, mod = make()
err = run(p, "KILN_TOOL_TEMP", T="1", S="220")
check("T1 docked: heated in its dock, its 220 kept",
      err is None and target(p, 'extruder1') == 220.
      and mod.tool_temps[1] == 220.)
err = run(p, "KILN_TOOL_TEMP", HEATER="extruder2", S="230", STRICT="1",
          CLEAN="1")
check("HEATER= (SET_HEATER_TEMPERATURE) on a docked tool: heated; the old"
      " STRICT= and CLEAN= are ignored", err is None
      and target(p, 'extruder2') == 230. and mod.tool_temps[2] == 230.)
p, mod = make()
err = run(p, "KILN_TOOL_TEMP", S="200")
check("no T, carriage empty: Klipper's active extruder (T0 after a start)"
      " heats, as stock Klipper's M104 (%s)" % (err,),
      err is None and target(p, 'extruder') == 200.
      and mod.tool_temps[0] == 200.
      and all(p.heater_objs[n].target == 0. for n in
              ('extruder1', 'extruder2', 'extruder3')))
p.objects['toolhead'].active = 'extruder2'
run(p, "KILN_TOOL_TEMP", S="210")
check("no T, carriage empty, extruder2 last active: T2 heats",
      target(p, 'extruder2') == 210.)
p.heater_objs['extruder'].target = 0.
p.heater_objs['extruder2'].target = 0.
p.objects['toolhead'].active = 'extruder'
p.mount(3)
err = run(p, "KILN_TOOL_TEMP", S="240")
check("no T: the tool on the carriage (T3) heats",
      err is None and target(p, 'extruder3') == 240.
      and target(p, 'extruder') == 0.)
err = run(p, "KILN_TOOL_TEMP", T="T3", S="0")
check("S0 turns it off (T=T3 form)", err is None
      and target(p, 'extruder3') == 0.)
p.heater_objs['extruder1'].target = 200.    # set by something else
p.heater_objs['extruder3'].target = 200.
p.mount(-1)
err = run(p, "KILN_TOOL_TEMP", S="0")
check("S0 with no tool named and none on: the active extruder (T0) off,"
      " the others as they were (stock Klipper)",
      err is None and target(p, 'extruder') == 0.
      and target(p, 'extruder1') == 200. and target(p, 'extruder3') == 200.)
p.heater_objs['extruder2'].target = 180.
err = run(p, "KILN_TOOL_TEMP", T="2", S="0")
check("S0 for a docked tool: allowed", err is None
      and target(p, 'extruder2') == 0.)
check("T=5 refused", "no tool T5" in run(p, "KILN_TOOL_TEMP", T="5", S="1"))
check("T=x refused", "not a tool" in run(p, "KILN_TOOL_TEMP", T="x", S="1"))
check("HEATER=heater_bed refused (not a hotend)",
      "not a hotend" in run(p, "KILN_TOOL_TEMP", HEATER="heater_bed", S="1"))
err = run(p, "KILN_TOOL_TEMP", T="0", S="215", STORE="1")
check("STORE=1 keeps only", err is None and mod.tool_temps[0] == 215.
      and target(p, 'extruder') == 0.)
check("STORE=1 needs T", "T= missing" in run(p, "KILN_TOOL_TEMP", S="1",
                                              STORE="1"))
run(p, "KILN_TOOL_TEMP", RESET="1")
check("RESET=1 forgets them", mod.tool_temps == [0.] * 4
      and mod.get_status(0)['tool_temps'] == [0.] * 4)

# Waits
p, mod = make()
p.mount(0)
err = run(p, "KILN_TOOL_TEMP", T="0", S="220", WAIT="1")
h = p.heater_objs['extruder']
check("WAIT=1 returns once the hotend settles", err is None
      and h.target == 220. and abs(h.temp - 220.) <= 1.)
p, mod = make()
err = run(p, "KILN_TOOL_TEMP", T="2", S="220", WAIT="1")
h = p.heater_objs['extruder2']
check("WAIT=1 for a docked tool: waits for it in its dock", err is None
      and h.target == 220. and abs(h.temp - 220.) <= 1.)
p, mod = make()
p.mount(0)
p.on_tick = lambda t: cancel_at(p, t, 102.)
err = run(p, "KILN_TOOL_TEMP", T="0", S="300", WAIT="1")
check("a cancel ends the wait", err == "Print start cancelled")
p, mod = make(batch=True)
p.mount(0)
err = run(p, "KILN_TOOL_TEMP", T="0", S="220", WAIT="1")
check("batch mode: target set, no wait", err is None
      and target(p, 'extruder') == 220.
      and p.heater_objs['extruder'].temp == 25.)

# _PRINT_START_HEAT
p, mod = make()
p.heater_objs['heater_bed'].target = 60.
err = run(p, "_PRINT_START_HEAT", HEATER="heater_bed", MINIMUM="59")
check("_PRINT_START_HEAT MINIMUM: until the bed is there",
      err is None and p.heater_objs['heater_bed'].temp >= 59.)
p.heater_objs['heater_bed'].target = 0.
p.heater_objs['heater_bed'].temp = 90.
err = run(p, "_PRINT_START_HEAT", HEATER="heater_bed", MAXIMUM="40")
check("_PRINT_START_HEAT MAXIMUM: a cooling wait",
      err is None and p.heater_objs['heater_bed'].temp <= 40.)
check("_PRINT_START_HEAT: an unknown heater is a command error",
      "Unknown heater" in run(p, "_PRINT_START_HEAT", HEATER="nope"))
p.heater_objs['heater_bed'].target = 100.
p.on_tick = lambda t: cancel_at(p, t, 101.5)
err = run(p, "_PRINT_START_HEAT", HEATER="heater_bed", MINIMUM="99")
check("_PRINT_START_HEAT: a cancel ends it", err == "Print start cancelled")

# --- KILN_REQUIRE_TOOL ----------------------------------------------------
p, mod = make()
check("REQUIRE T=-1 with all docked: ok",
      run(p, "KILN_REQUIRE_TOOL", T="-1") is None)
err = run(p, "KILN_REQUIRE_TOOL", T="2", WHAT="PRINT_START")
check("REQUIRE T=2 with the carriage empty: names both",
      err == "PRINT_START: expected T2 in use, but no tool is in use")
p.mount(1)
err = run(p, "KILN_REQUIRE_TOOL", T="-1")
check("REQUIRE T=-1 with T1 on", err and "T1 is in use" in err)
check("REQUIRE T=1 with T1 on: ok", run(p, "KILN_REQUIRE_TOOL", T="1")
      is None)
p.set_tool(1, True, True)
err = run(p, "KILN_REQUIRE_TOOL", T="1")
check("REQUIRE with the sensors disagreeing: the changer's explain()",
      err and "sensors disagree" in err and "T1 both" in err
      and "T0 docked" in err)

# --- _PRINT_START_SLEEP ----------------------------------------------------
p, mod = make()
t0 = p.reactor.t
err = run(p, "_PRINT_START_SLEEP", SECONDS="5", MSG="Heat soak")
check("sleep 5 s, a countdown, the line cleared at the end",
      err is None and p.reactor.t - t0 >= 5.
      and "M117 Heat soak 0:05" in p.gcode.ran
      and p.gcode.ran[-1] == "M117")
t0 = p.reactor.t
p.on_tick = lambda t: cancel_at(p, t, t0 + 2)
err = run(p, "_PRINT_START_SLEEP", SECONDS="600")
check("sleep: a cancel ends it", err == "Print start cancelled"
      and p.reactor.t - t0 < 5.)
p, mod = make(batch=True)
t0 = p.reactor.t
check("sleep in batch mode: none", run(p, "_PRINT_START_SLEEP",
                                       SECONDS="60") is None
      and p.reactor.t == t0)

# --- No dock rules: nothing turns a docked hotend off -------------------
p, mod = make()
check("one timer, idle (the heat-up queue's; no docked heater check)",
      len(p.reactor.timers) == 1
      and p.reactor.timers[0].waketime == p.reactor.NEVER)
check("status: the tools' fields (the cancel is kiln_print_start's)",
      sorted(mod.get_status(0)) == ['count', 'heat_queue', 'hotends',
                                    'idle_heating', 'idle_temps',
                                    'max_heating', 'mounted',
                                    'pressure_advance',
                                    'pressure_advance_smooth_time',
                                    'tool_temps']
      and p.objects['kiln_print_start'].get_status(0) == {'cancel': False})

# --- At most two hotends heating up at once (the 24 V supply) -------------
p, mod = make()
p.mount(0)
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="170", IDLE="1")
err = run(p, "KILN_TOOL_TEMP", T="2", S="170", IDLE="1")
check("a third heat-up waits in the queue, with a console line (%s)"
      % (err,), err is None and target(p, 'extruder2') == 0.
      and mod.get_status(0)['heat_queue'] == [[2, 170.]]
      and "fewer than 2 hotends" in p.gcode.said[-1]
      and mod.idle_temps[2] == 170.)
run(p, "KILN_TOOL_TEMP", T="3", S="160", IDLE="1")
check("... and a fourth behind it", mod.heat_queue == [[2, 170.], [3, 160.]])
run(p, "KILN_TOOL_TEMP", T="2", S="170", IDLE="1")
check("asked again: T2 keeps its place in the queue",
      mod.heat_queue == [[2, 170.], [3, 160.]])
seen = []
p.on_tick = lambda t: seen.append(sum(
    1 for h in p.heater_objs.values()
    if h.target > 0 and h.temp < h.target - 10.))
err = run(p, "KILN_TOOL_TEMP", T="2", S="170", WAIT="1")
check("WAIT=1 for a queued tool: keeps its place, waits its turn, then for"
      " the heat (%s)" % (err,), err is None
      and target(p, 'extruder2') == 170. and seen and seen[0] == 2
      and abs(p.heater_objs['extruder2'].temp - 170.) <= 1.)
for _ in range(40):
    p.reactor.pause(p.reactor.t + 1.)
check("all four end at their targets, never more than two heating up"
      " (max %s)" % (max(seen),), max(seen) <= 2
      and [target(p, n) for n in ('extruder', 'extruder1', 'extruder2',
                                  'extruder3')] == [240., 170., 170., 160.]
      and mod.heat_queue == [])
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="240")
run(p, "KILN_TOOL_TEMP", T="2", S="240")
run(p, "KILN_TOOL_TEMP", T="2", S="0")
check("S0 for a queued tool: dropped from the queue, off",
      mod.heat_queue == [] and target(p, 'extruder2') == 0.)
run(p, "KILN_TOOL_TEMP", T="3", S="240")
run(p, "TURN_OFF_HEATERS")
for _ in range(40):
    p.reactor.pause(p.reactor.t + 1.)
check("TURN_OFF_HEATERS empties the queue: nothing heats afterwards",
      mod.heat_queue == [] and all(h.target == 0.
                                   for h in p.heater_objs.values()))
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="240")
run(p, "KILN_TOOL_TEMP", T="2", S="240")
run(p, "KILN_TOOL_TEMP", RESET="1")
check("RESET=1 empties the queue", mod.heat_queue == [])
p, mod = make()
p.heater_objs['extruder'].temp = 235.
p.heater_objs['extruder'].target = 240.     # holding, not heating up
run(p, "KILN_TOOL_TEMP", T="1", S="240")
run(p, "KILN_TOOL_TEMP", T="2", S="240")
check("a hotend holding its temperature doesn't count",
      target(p, 'extruder2') == 240. and mod.heat_queue == [])
run(p, "KILN_TOOL_TEMP", T="3", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="170")
check("lowering a target applies at once, even with two heating up",
      target(p, 'extruder1') == 170.)
# --- The queue and the heaters' own limits (PR #125 review) ---------------
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="240")
err = run(p, "KILN_TOOL_TEMP", T="2", S="350")
check("above max_temp: refused at once, not queued, not kept (%s)" % (err,),
      err is not None and "out of range (0.0:300.0)" in err
      and mod.heat_queue == [] and mod.tool_temps[2] == 0.)
err = run(p, "KILN_TOOL_TEMP", T="2", S="350", IDLE="1")
check("IDLE=1 above max_temp: refused, no idle temperature (%s)" % (err,),
      err is not None and "out of range" in err and mod.idle_temps[2] == 0.)
err = run(p, "KILN_TOOL_TEMP", T="2", S="350", STORE="1")
check("STORE=1 above max_temp: refused, nothing kept (%s)" % (err,),
      err is not None and "out of range" in err and mod.tool_temps[2] == 0.)
p.heater_objs['extruder3'].min_temp = 50.
err = run(p, "KILN_TOOL_TEMP", T="3", S="20")
check("below min_temp: refused too (%s)" % (err,),
      err is not None and "out of range" in err and mod.heat_queue == [])
check("S0 is never out of range",
      run(p, "KILN_TOOL_TEMP", T="3", S="0") is None)
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="240")
run(p, "KILN_TOOL_TEMP", T="2", S="240")
run(p, "KILN_TOOL_TEMP", T="3", S="230")
p.heater_objs['extruder2'].fail = "Heater extruder2 not heating"
for _ in range(40):
    p.reactor.pause(p.reactor.t + 1.)
check("a queued heat-up that fails is dropped alone, with a console line;"
      " the next one still heats (%s)" % (p.gcode.said[-3:],),
      mod.heat_queue == [] and target(p, 'extruder2') == 0.
      and target(p, 'extruder3') == 230.
      and any("T2: the queued 240 C was not set" in m
              for m in p.gcode.said))
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="240")
p.heater_objs['extruder2'].fail = "Heater extruder2 not heating"
err = run(p, "KILN_TOOL_TEMP", T="2", S="240", WAIT="1")
check("WAIT=1 whose queued heat-up failed: an error, not a return with the"
      " hotend at 0 (%s)" % (err,),
      err is not None and "dropped" in err and target(p, 'extruder2') == 0.)
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="0", S="240")
run(p, "KILN_TOOL_TEMP", T="1", S="240")
run(p, "KILN_TOOL_TEMP", T="2", S="240")
p.shutdown = True
for cb in p.handlers.get("klippy:shutdown", []):
    cb()
check("klippy:shutdown empties the queue", mod.heat_queue == [])
p.shutdown = False
run(p, "KILN_TOOL_TEMP", T="2", S="240")
p.heater_objs['extruder2'].fail = "MCU shutdown"
p.shutdown = True
for _ in range(40):
    p.reactor.pause(p.reactor.t + 1.)
check("a failure in a shutdown: the queue emptied, the timer stops",
      mod.heat_queue == [])
p, mod = make({'max_heating': 0})
for n in range(4):
    run(p, "KILN_TOOL_TEMP", T=str(n), S="240")
check("max_heating 0: no limit", all(h.target == 240. for k, h in
                                     p.heater_objs.items()
                                     if k.startswith('extruder')))

# --- Idle temperatures (KILN_TOOL_TEMP IDLE=1) -----------------------------
p, mod = make()
err = run(p, "KILN_TOOL_TEMP", T="2", S="170", IDLE="1")
check("IDLE=1 on a docked tool: held at 170, kept as its idle",
      err is None and target(p, 'extruder2') == 170.
      and mod.idle_temps[2] == 170. and mod.get_status(0)['idle_temps'][2]
      == 170.)
err = run(p, "KILN_TOOL_TEMP", T="1", S="200", IDLE="1")
check("IDLE=200: no upper limit (idle_max is gone)", err is None
      and target(p, 'extruder1') == 200. and mod.idle_temps[1] == 200.)
err = run(p, "KILN_TOOL_TEMP", T="2", S="0", IDLE="1")
check("IDLE S=0: idle dropped, hotend off", err is None
      and mod.idle_temps[2] == 0. and target(p, 'extruder2') == 0.)
run(p, "KILN_TOOL_TEMP", T="3", S="160", IDLE="1")
run(p, "KILN_TOOL_TEMP", RESET="1")
check("RESET=1 forgets the idle temperatures", mod.idle_temps == [0.] * 4)
# --- Preheat in the dock (M104 T<n>) ---------------------------------------
p, mod = make()
run(p, "KILN_TOOL_TEMP", T="2", S="170", IDLE="1")
err = run(p, "KILN_TOOL_TEMP", T="2", S="240")
check("M104 T2 S240 with T2 docked at its idle: heated to 240 there, kept",
      err is None and target(p, 'extruder2') == 240.
      and mod.tool_temps[2] == 240. and mod.idle_temps[2] == 170.)
p.mount(2)
check("picked up: stays at 240", target(p, 'extruder2') == 240.)
run(p, "KILN_TOOL_TEMP", T="2", S="0")
check("S0: off, the kept temperature stays for a later pick-up",
      target(p, 'extruder2') == 0. and mod.tool_temps[2] == 240.)

# --- A standby temperature (OrcaSlicer's ooze prevention) -------------------
p, mod = make()
p.mount(1)
run(p, "KILN_TOOL_TEMP", T="2", S="240", STORE="1")
run(p, "KILN_TOOL_TEMP", T="2", S="180")
check("M104 T2 S180 to parked T2 with 240 kept: heats to 180, keeps 240",
      target(p, 'extruder2') == 180. and mod.tool_temps[2] == 240.)
run(p, "KILN_TOOL_TEMP", T="2", S="250", WAIT="1")
check("M109 T2 S250: kept", mod.tool_temps[2] == 250.)
run(p, "KILN_TOOL_TEMP", S="230")
check("M104 S230 to the tool in use: kept", mod.tool_temps[1] == 230.)

# --- The cancel endpoint ---------------------------------------------------
class Req:
    pass


flags = []
p3 = Printer()
mod3 = kps.load_config(Section(p3, {}))
p3.webhooks._endpoints = {
    "pause_resume/cancel": lambda req: flags.append(mod3.cancel)}
for h_ in p3.handlers["klippy:connect"]:
    h_()
p3.webhooks._endpoints["pause_resume/cancel"](Req())
check("cancel: the flag is set while the endpoint runs, cleared after",
      flags == [True] and mod3.cancel is False
      and mod3.get_status(0)['cancel'] is False)
p4 = Printer()
mod4 = kps.load_config(Section(p4, {}))
p4.webhooks._endpoints = {}
try:
    for h_ in p4.handlers["klippy:connect"]:
        h_()
    ok = p4.webhooks._endpoints == {}
except Exception:
    ok = False
check("no cancel endpoint: nothing wrapped, no error", ok)

# --- Config ----------------------------------------------------------------
p = Printer()
del p.objects['extruder2']
mod = kt.load_config(Section(p, {'hotends': HOTENDS}))
try:
    for h_ in p.handlers["klippy:connect"]:
        h_()
    ok = False
except ConfigError as e:
    ok = "extruder2" in str(e)
check("config error: a hotend missing", ok)
for bad in ("extruder", "extruder, extruder", "extruder, , extruder2"):
    try:
        kt.load_config(Section(Printer(), {'hotends': bad}))
        ok = False
    except ConfigError:
        ok = True
    check("config error: hotends %r" % (bad,), ok)
p, mod = make()
check("kiln_tools registers its two commands, kiln_print_start its two;"
      " TURN_OFF_HEATERS, SET_PRESSURE_ADVANCE and ACTIVATE_EXTRUDER are"
      " wrapped (one shared motor)",
      sorted(k for k in p.gcode.commands) == sorted(
          ["KILN_TOOL_TEMP", "KILN_REQUIRE_TOOL", "_PRINT_START_HEAT",
           "_PRINT_START_SLEEP", "TURN_OFF_HEATERS", "SET_PRESSURE_ADVANCE",
           "ACTIVATE_EXTRUDER"])
      and p.gcode.commands['SET_PRESSURE_ADVANCE'].__name__
      == 'cmd_SET_PRESSURE_ADVANCE')
p, mod = make({'hotends': 'extruder, extruder1'})
check("two hotends: count 2, T2 refused",
      mod.get_status(0)['count'] == 2
      and "no tool T2" in run(p, "KILN_TOOL_TEMP", T="2", S="200"))

# --- The device description: idle_heating, max_heating --------------------
p, mod = make()
check("the Creator 5's description: idle heating, at most 2",
      mod.idle_heating is True and mod.max_heating == 2)
for desc, params in (("no device.json", None),
                     ("no tool.multi parameters", {})):
    path = (os.path.join(TMP, "missing.json") if params is None
            else device_file(params))
    p, mod = make({'device_file': path})
    check("%s: only the tool in use heats, no limit" % (desc,),
          mod.idle_heating is False and mod.max_heating == 0)
p, mod = make({'device_file': device_file({'idle_heating': 'yes',
                                           'max_heating': 9})})
check("wrong types or out of range in the description: the defaults",
      mod.idle_heating is False and mod.max_heating == 0)
p, mod = make({'max_heating': 3, 'idle_heating': 'False'})
check("the config overrides the description",
      mod.max_heating == 3 and mod.idle_heating is False)

# --- Without idle heating --------------------------------------------------
p, mod = make({'device_file': device_file({'idle_heating': False})})
p.mount(0)
err = run(p, "KILN_TOOL_TEMP", T="1", S="220")
check("a docked tool: 220 kept for its pick-up, not heated, said (%s)"
      % (err,), err is None and target(p, 'extruder1') == 0.
      and mod.tool_temps[1] == 220.
      and "T1 is not in use" in p.gcode.said[-1])
err = run(p, "KILN_TOOL_TEMP", T="1", S="220", WAIT="1")
check("... WAIT=1 for it returns, nothing heated",
      err is None and target(p, 'extruder1') == 0.)
err = run(p, "KILN_TOOL_TEMP", T="1", S="170", IDLE="1")
check("idle temperatures refused", err and "idle_heating" in err
      and target(p, 'extruder1') == 0.)
check("IDLE=1 S=0 still allowed (off)",
      run(p, "KILN_TOOL_TEMP", T="1", S="0", IDLE="1") is None)
err = run(p, "KILN_TOOL_TEMP", S="240")
check("the tool in use heats", err is None and target(p, 'extruder') == 240.)
p.mount(1)
err = run(p, "KILN_TOOL_TEMP", S="220")
check("after a change, the new tool in use heats",
      err is None and target(p, 'extruder1') == 220.)
p, mod = make({'device_file': device_file({'idle_heating': False}),
               'max_heating': 1})
p.mount(0)
run(p, "KILN_TOOL_TEMP", T="0", S="240")
p.mount(1)
run(p, "KILN_TOOL_TEMP", T="1", S="240")
check("queued behind the heating T0", mod.heat_queue == [[1, 240.]])
p.mount(2)
for _ in range(40):
    p.reactor.pause(p.reactor.t + 1.)
check("put away while it waited: dropped from the queue, not heated",
      mod.heat_queue == [] and target(p, 'extruder1') == 0.)

# --- Pressure advance per tool on the shared motor --------------------------
p, mod = make()
check("PA: every tool starts at the motor's own (0.02)",
      mod.pa == [0.02] * 4 and mod.motor == 'extruder')
p.mount(1)
p.pa_applied[:] = []
run(p, "SET_PRESSURE_ADVANCE", ADVANCE="0.045")
check("PA without EXTRUDER=: the tool in use's (T1), on the motor",
      mod.pa[1] == 0.045 and p.pa_applied
      and p.pa_applied[-1]['EXTRUDER'] == 'extruder'
      and p.pa_applied[-1]['ADVANCE'] == "0.045000")
p.pa_applied[:] = []
run(p, "SET_PRESSURE_ADVANCE", EXTRUDER="extruder2", ADVANCE="0.06")
check("PA EXTRUDER=extruder2 (parked): kept for T2, the motor untouched",
      mod.pa[2] == 0.06 and p.pa_applied == [])
run(p, "ACTIVATE_EXTRUDER", EXTRUDER="extruder2")
check("ACTIVATE_EXTRUDER extruder2 (the pick-up): T2's PA on the motor",
      p.pa_applied and p.pa_applied[-1]['ADVANCE'] == "0.060000")
run(p, "SET_PRESSURE_ADVANCE", T="3", ADVANCE="0.03", SMOOTH_TIME="0.03")
check("PA T=3: kept with its smooth time",
      mod.pa[3] == 0.03 and mod.pa_smooth[3] == 0.03)
p.mount(-1)
p.pa_applied[:] = []
act = mod._active()
err = run(p, "SET_PRESSURE_ADVANCE", ADVANCE="0.1")
check("PA with no tool in use and none named: kept for the active"
      " extruder's tool (T%s), the motor untouched" % (act,),
      err is None and act is not None and mod.pa[act] == 0.1
      and p.pa_applied == [])
p, mod = make({'pressure_advance': "0.02, 0.03, 0.04, 0.05"})
check("PA from config, one per tool", mod.pa == [0.02, 0.03, 0.04, 0.05]
      and mod.get_status(0)['pressure_advance'] == mod.pa)
try:
    make({'pressure_advance': "0.02, 0.03"})
    ok = False
except ConfigError:
    ok = True
check("PA config: two values for four hotends refused", ok)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
