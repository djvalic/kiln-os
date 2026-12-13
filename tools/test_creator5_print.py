#!/usr/bin/env python3
"""creator5_print (klipper/creator5/extras/creator5_print.py), the Creator
5's heater rules and print start waits, on a stand-in printer: which tool
reads on the carriage; KILN_TOOL_TEMP heating only that tool (a docked
tool's temperature kept or, STRICT, refused), off always allowed, the
waits (M109's, MINIMUM/MAXIMUM), a cancel and the tool leaving the carriage
ending them; KILN_REQUIRE_TOOL; _PRINT_START_SLEEP; the docked heater
check; the cancel endpoint wrapper; batch mode.

usage: python3 tools/test_creator5_print.py
"""
import importlib
import logging
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# As klippy/extras on the printer: the Creator 5's modules next to Kiln's
# shared ones (kiln_print_start), as one package
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", "creator5", "extras"),
                   os.path.join(ROOT, "klipper", "extras")]
sys.modules["extras"] = extras
cp = importlib.import_module("extras.creator5_print")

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

    def register_timer(self, callback, waketime):
        self.timers.append(callback)
        return callback

    def pause(self, waketime):
        self.t = max(self.t + 0.001, waketime)
        self.printer.tick(self.t)
        return self.t


class GCode:
    def __init__(self):
        self.commands, self.said, self.ran = {}, [], []

    def register_command(self, cmd, func, desc=None):
        self.commands[cmd] = func

    def run_script_from_command(self, line):
        self.ran.append(line)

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

    def get_float(self, name, default=sentinel, minval=None):
        v = self.get(name, default)
        return None if v is None else float(v)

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


class Heater:
    def __init__(self, name):
        self.name, self.temp, self.target = name, 25., 0.
        self.rate = 10.     # C per second toward the target in tick()

    def get_temp(self, eventtime):
        return self.temp, self.target

    def set_temp(self, degrees):
        self.target = degrees

    def check_busy(self, eventtime):
        return abs(self.temp - self.target) > 1.


class Extruder:
    def __init__(self, heater):
        self.heater = heater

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
    def get_last_move_time(self):
        return 0.


class Webhooks:
    def __init__(self):
        self.calls = []
        self._endpoints = {"pause_resume/cancel":
                           lambda req: self.calls.append(req)}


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
        for n in range(4):
            self.objects['gcode_button dock_t%d' % n] = self.docks[n]
            self.objects['gcode_button grip_t%d' % n] = self.grips[n]
            self.objects[names[n]] = Extruder(self.heater_objs[names[n]])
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


def make(options=None, batch=False):
    p = Printer(batch=batch)
    mod = cp.load_config(Section(p, options or {}))
    p.objects['creator5_print'] = mod
    for h in p.handlers.get("klippy:connect", []):
        h()
    for h in p.handlers.get("klippy:ready", []):
        h()
    return p, mod


def run(p, cmd, **params):
    try:
        p.gcode.commands[cmd](GCmd(p.gcode, params))
        return None
    except CommandError as e:
        return str(e)


def target(p, name):
    return p.heater_objs[name].target


# --- Which tool is on the carriage ----------------------------------------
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
p2 = Printer()
mod2 = cp.load_config(Section(p2, {}))
check("before connect: -2, nothing on the carriage", mod2.mounted() == -2
      and not mod2.on_carriage(0))

# --- KILN_TOOL_TEMP --------------------------------------------------------
p, mod = make()
err = run(p, "KILN_TOOL_TEMP", T="1", S="220")
check("T1 docked: nothing heated, no error, its 220 kept",
      err is None and target(p, 'extruder1') == 0.
      and mod.tool_temps[1] == 220. and "never heated" in p.gcode.said[-1])
err = run(p, "KILN_TOOL_TEMP", HEATER="extruder2", S="230", STRICT="1")
check("STRICT (SET_HEATER_TEMPERATURE) on a docked tool: refused",
      err and "T2 is not on the carriage" in err
      and target(p, 'extruder2') == 0.)
err = run(p, "KILN_TOOL_TEMP", S="200")
check("no T, carriage empty: refused, nothing heated",
      err and "no tool on the carriage" in err
      and all(h.target == 0. for h in p.heater_objs.values()))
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
check("S0 with no tool named and none on: every hotend off",
      err is None and all(p.heater_objs[n].target == 0. for n in
                          ('extruder', 'extruder1', 'extruder2',
                           'extruder3')))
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
p.mount(0)


def leave(t):
    if p.heater_objs['extruder'].temp > 100.:
        p.set_tool(0, False, False)


p.on_tick = leave
err = run(p, "KILN_TOOL_TEMP", T="0", S="220", WAIT="1")
check("the tool leaving the carriage while heating: heater off, error",
      err and "left the carriage" in err
      and p.heater_objs['extruder'].target == 0.)
p, mod = make()
p.mount(0)
p.on_tick = lambda t: setattr(mod.cancel_watch, 'active', t > 102.)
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
p.on_tick = lambda t: setattr(mod.cancel_watch, 'active', t > 101.5)
err = run(p, "_PRINT_START_HEAT", HEATER="heater_bed", MINIMUM="99")
check("_PRINT_START_HEAT: a cancel ends it", err == "Print start cancelled")

# --- KILN_REQUIRE_TOOL ----------------------------------------------------
p, mod = make()
check("REQUIRE T=-1 with all docked: ok",
      run(p, "KILN_REQUIRE_TOOL", T="-1") is None)
err = run(p, "KILN_REQUIRE_TOOL", T="2", WHAT="PRINT_START")
check("REQUIRE T=2 with the carriage empty: names both",
      err == "PRINT_START: expected T2 on the carriage, but the carriage"
      " is empty")
p.mount(1)
err = run(p, "KILN_REQUIRE_TOOL", T="-1")
check("REQUIRE T=-1 with T1 on", err and "T1 is on the carriage" in err)
check("REQUIRE T=1 with T1 on: ok", run(p, "KILN_REQUIRE_TOOL", T="1")
      is None)
p.set_tool(1, True, True)
err = run(p, "KILN_REQUIRE_TOOL", T="1")
check("REQUIRE with switches disagreeing: lists them",
      err and "T1 both switches" in err and "T0 docked" in err)

# --- _PRINT_START_SLEEP ----------------------------------------------------
p, mod = make()
t0 = p.reactor.t
err = run(p, "_PRINT_START_SLEEP", SECONDS="5", MSG="Heat soak")
check("sleep 5 s, a countdown, the line cleared at the end",
      err is None and p.reactor.t - t0 >= 5.
      and "M117 Heat soak 0:05" in p.gcode.ran
      and p.gcode.ran[-1] == "M117")
t0 = p.reactor.t
p.on_tick = lambda t: setattr(mod.cancel_watch, 'active', t > t0 + 2)
err = run(p, "_PRINT_START_SLEEP", SECONDS="600")
check("sleep: a cancel ends it", err == "Print start cancelled"
      and p.reactor.t - t0 < 5.)
p, mod = make(batch=True)
t0 = p.reactor.t
check("sleep in batch mode: none", run(p, "_PRINT_START_SLEEP",
                                       SECONDS="60") is None
      and p.reactor.t == t0)

# --- The docked heater check ----------------------------------------------
p, mod = make()
check_docked = p.reactor.timers[0]
p.heater_objs['extruder2'].target = 200.     # e.g. PID_CALIBRATE by hand
t = 200.
for i in range(3):
    check_docked(t + i)
check("a docked tool's target: kept for 2 s",
      p.heater_objs['extruder2'].target == 200.)
check_docked(t + 3)
check("... off once it read docked for docked_delay (3 s) in a row",
      p.heater_objs['extruder2'].target == 0.
      and "T2 off" in p.gcode.said[-1] and "T2 off" in mod.last_off)
p, mod = make()
check_docked = p.reactor.timers[0]
p.mount(1)
p.heater_objs['extruder1'].target = 220.
for i in range(10):
    check_docked(300. + i)
check("the tool on the carriage keeps its target",
      p.heater_objs['extruder1'].target == 220.)
p.set_tool(1, False, False)      # one reading off (switch bounce)
check_docked(311.)
p.mount(1)
check_docked(312.)
p.set_tool(1, False, False)
check_docked(313.)
check_docked(314.)
check("a short off reading doesn't turn it off (2 s < 3 s)",
      p.heater_objs['extruder1'].target == 220.)
check_docked(315.)
check("... 2 s", p.heater_objs['extruder1'].target == 220.)
check_docked(316.)
check("3 s off the carriage: off", p.heater_objs['extruder1'].target == 0.)
p, mod = make({'docked_delay': 1})
p.heater_objs['extruder'].target = 150.
p.reactor.timers[0](400.)
check("docked_delay 1: kept at the first reading",
      p.heater_objs['extruder'].target == 150.)
p.reactor.timers[0](401.)
check("docked_delay 1: off a second later",
      p.heater_objs['extruder'].target == 0.)

# --- The cancel endpoint ---------------------------------------------------
class Req:
    pass


flags = []
p3 = Printer()
mod3 = cp.load_config(Section(p3, {}))
p3.objects['creator5_print'] = mod3
p3.webhooks._endpoints = {
    "pause_resume/cancel": lambda req: flags.append(mod3.cancel)}
for h_ in p3.handlers["klippy:connect"]:
    h_()
p3.webhooks._endpoints["pause_resume/cancel"](Req())
check("cancel: the flag is set while the endpoint runs, cleared after",
      flags == [True] and mod3.cancel is False
      and mod3.get_status(0)['cancel'] is False)
p4 = Printer()
mod4 = cp.load_config(Section(p4, {}))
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
del p.objects['gcode_button grip_t2']
mod = cp.load_config(Section(p, {}))
try:
    for h_ in p.handlers["klippy:connect"]:
        h_()
    ok = False
except ConfigError as e:
    ok = "grip_t2" in str(e)
check("config error: a grip button missing", ok)
try:
    cp.load_config(Section(Printer(), {'extruders': 'a, b'}))
    ok = False
except ConfigError:
    ok = True
check("config error: extruders needs four names", ok)
p, mod = make()
check("registers its four commands",
      sorted(k for k in p.gcode.commands) == sorted(
          ["KILN_TOOL_TEMP", "KILN_REQUIRE_TOOL", "_PRINT_START_HEAT",
           "_PRINT_START_SLEEP"]))

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
