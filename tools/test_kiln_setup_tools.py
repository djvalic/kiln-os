#!/usr/bin/env python3
"""The setup wizard on a printer with several hotends ([kiln_setup] with
[kiln_tools]; klipper/common/extras/ad5x_setup.py): the steps picked (no
one-nozzle probe or Z offset step), the self-check's heater test (every
hotend, at most max_heating at once, the bed with the first group; only the
tool in use without idle_heating) and tool sensor check, and the PID step
(pid_tools_gcode or PID_CALIBRATE per hotend, then the bed), on stand-ins.

usage: python3 tools/test_kiln_setup_tools.py
"""
import importlib
import logging
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", "common", "extras")]
sys.modules["extras"] = extras
setup = importlib.import_module("extras.ad5x_setup")

logging.disable(logging.CRITICAL)
fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class CommandError(Exception):
    pass


HOTENDS = ['extruder', 'extruder1', 'extruder2', 'extruder3']


class Heater:
    def __init__(self, name, rate):
        self.name, self.temp, self.target, self.rate = name, 25., 0., rate

    def get_status(self, eventtime):
        return {'temperature': self.temp, 'target': self.target}


class Heaters:
    def __init__(self, world):
        self.world = world

    def set_temperature(self, heater, temp, wait=False):
        heater.target = temp
        self.world.log.append(("set", heater.name, temp))

    def turn_off_all_heaters(self):
        tools = self.world.tools
        self.world.log.append(("all off", list(tools.queue) if tools
                               else None))
        for h in self.world.heaters.values():
            h.target = 0.


class Tools:
    def __init__(self, idle_heating=True, max_heating=2, mounted=-1):
        self.hotends = list(HOTENDS)
        self.idle_heating, self.max_heating = idle_heating, max_heating
        self.m = mounted
        self.changer = types.SimpleNamespace(
            explain=lambda: "T0 docked, T1 docked, T2 docked, T3 docked")
        # Hotends heating up outside the test: tool -> seconds still to go
        self.outside = {}
        self.queue = [[3, 200.]]

    def mounted(self):
        return self.m

    def heating_up(self, eventtime, skip=()):
        return sum(1 for k, left in self.outside.items()
                   if left > 0 and k not in skip)

    def clear_queue(self):
        self.queue = []


class Printer:
    command_error = CommandError

    def __init__(self, objects):
        self.objects = objects

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def lookup_objects(self, module):
        return [(n, o) for n, o in self.objects.items()
                if n == module or n.startswith(module + ' ')]


class World:
    """The wizard object with its printer and G-code stubbed"""
    def __init__(self, tools, objects=(), rates=None, pid_tools=""):
        self.log, self.t = [], 0.
        rates = rates or {}
        self.heaters = {n: Heater(n, rates.get(n, 2.))
                        for n in HOTENDS + ['heater_bed']}
        self.tools = tools
        objs = {'heaters': Heaters(self), 'toolhead': object()}
        if tools is not None:
            objs['kiln_tools'] = tools
        for name in objects:
            objs[name] = object()
        w = object.__new__(setup.AD5XSetup)
        w.printer = Printer(objs)
        w.kiln = True
        w.reactor = types.SimpleNamespace(monotonic=lambda: self.t)
        w.check_time, w.check_watch = 10., 10.
        w.check_nozzle_temp, w.check_bed_temp = 120., 50.
        w.nozzle_rise, w.bed_rise = 3., .5
        w.pid_nozzle, w.pid_bed = 220., 60.
        w.pid_tools_gcode = pid_tools
        w.start_gcode = "PRINT_START"
        w.plugin_steps = {}
        w.progress_fn = None
        w.pending_save = False
        w.results = {}
        w._set = lambda msg, progress=None: None
        w._act = lambda action: None
        w._batch = lambda: False
        w._home = lambda z=False: self.log.append(("home",))
        w._to_centre = lambda: self.log.append(("centre",))
        w._heater = lambda n: self.heaters[n]
        w._temp = lambda h: h.temp
        w._result = w.results.__setitem__
        w._pause = self.pause
        w._gcode = self.gcode
        w._autosave = lambda s: self.saved.get(s, {})
        w._accelerometer = lambda: 'lis2dw' in objects
        self.saved = {}
        self.wizard = w

    def pause(self, seconds):
        self.t += seconds
        if self.tools is not None:
            for k in self.tools.outside:
                self.tools.outside[k] -= seconds
        heating = [h for h in self.heaters.values() if h.target > 0]
        self.log.append(("heating", tuple(sorted(
            h.name for h in heating if h.name != 'heater_bed'))))
        for h in self.heaters.values():
            if h.target > 0:
                h.temp += h.rate * seconds

    def gcode(self, script):
        self.log.append(("gcode", script))
        if script.startswith("TOOLS_PID_CALIBRATE"):
            for n in HOTENDS:
                self.saved[n] = {'pid_kp': '20', 'pid_ki': '1',
                                 'pid_kd': '30'}
        elif script.startswith("PID_CALIBRATE"):
            name = script.split("HEATER=")[1].split()[0]
            self.saved[name] = {'pid_kp': '21', 'pid_ki': '2',
                                'pid_kd': '31'}


# --- The steps -------------------------------------------------------------
ALL = ('probe', 'bed_mesh', 'gcode_macro PRINT_START', 'resonance_tester',
       'lis2dw', 'kiln_nozzle', 'extruder1')
w = World(Tools(), ALL).wizard
steps = w._kiln_steps()
check("several hotends: no probe or zoffset step, no nozzle step (%s)"
      % (steps,), steps == ("selfcheck", "pid", "mesh", "shaper", "summary",
                            "finish"))
w = World(None, ALL[:-1]).wizard
steps = w._kiln_steps()
check("one hotend: probe and zoffset as before (%s)" % (steps,),
      "probe" in steps and "zoffset" in steps and "nozzle" in steps)
w = World(Tools(), ()).wizard
w.kiln = False
check("the AD5X's wizard ([ad5x_setup]): no kiln_tools seen",
      w._tools() is None)

# --- Self-check: heater test -----------------------------------------------
world = World(Tools())
checks = []


def add(name, ok, detail, required=True):
    checks.append((name, ok, detail, required))


world.wizard._tool_checks(add, world.wizard._tools())
world.wizard._multi_heater_test(add, world.wizard._tools())
names = [c[0] for c in checks]
check("tool sensors checked, agreeing", checks[0][:2] == ("Tool sensors",
                                                          True))
check("a check per hotend and the bed (%s)" % (names,),
      names[1:] == ["Nozzle heater T%d" % n for n in range(4)]
      + ["Bed heater"])
check("every heater rose: all pass", all(c[1] for c in checks))
most = max(len(e[1]) for e in world.log if e[0] == "heating")
check("never more than two hotends heating at once (max %d)" % (most,),
      most == 2)
groups = []
for e in world.log:
    if e[0] == "heating" and e[1] and e[1] not in groups:
        groups.append(e[1])
check("in two groups, T0+T1 then T2+T3 (%s)" % (groups,),
      groups == [('extruder', 'extruder1'), ('extruder2', 'extruder3')])
check("every heater off at the end",
      all(h.target == 0. for h in world.heaters.values()))

world = World(Tools(max_heating=0))
checks = []
world.wizard._multi_heater_test(add, world.wizard._tools())
most = max(len(e[1]) for e in world.log if e[0] == "heating")
check("max_heating 0: all four at once", most == 4)

world = World(Tools(idle_heating=False, mounted=2))
checks = []
world.wizard._multi_heater_test(add, world.wizard._tools())
tested = [e[1] for e in world.log if e[0] == "set" and e[2] > 0]
check("no idle heating: only the tool in use heats (%s)" % (tested,),
      sorted(tested) == ['extruder2', 'heater_bed'])
skipped = [c for c in checks if "not tested" in c[2]]
check("... the others reported not tested, not required",
      len(skipped) == 3 and not any(c[3] for c in skipped))

world = World(Tools(), rates={'extruder3': 0.})
checks = []
world.wizard._multi_heater_test(add, world.wizard._tools())
bad = [c[0] for c in checks if not c[1]]
check("a hotend that doesn't heat fails its own check (%s)" % (bad,),
      bad == ["Nozzle heater T3"])

tools = Tools()
tools.outside = {3: 30.}     # T3 heating up to an idle temperature
world = World(tools)
checks = []
world.wizard._multi_heater_test(add, tools)
first = [i for i, e in enumerate(world.log) if e[0] == "set" and e[2] > 0]
waited = sum(1 for e in world.log[:first[0]] if e[0] == "heating")
check("a hotend heating up outside the test: the first group waits for it"
      " (%d s), never three at once" % (waited,), waited >= 30)
check("... the group with that hotend itself doesn't wait for it",
      all(c[1] for c in checks))

tools = Tools(max_heating=0)
tools.outside = {3: 30.}
world = World(tools)
checks = []
world.wizard._multi_heater_test(add, tools)
first = [i for i, e in enumerate(world.log) if e[0] == "set" and e[2] > 0]
check("max_heating 0: no wait", first[0] == 0)

# --- Abort -----------------------------------------------------------------
tools = Tools()
world = World(tools)
w = world.wizard
w.state, w.label = "idle", "Setup"
w._abort()
check("abort with nothing running: kiln_tools' queue emptied before the"
      " heaters went off (%s)" % (world.log,),
      tools.queue == [] and ("all off", []) in world.log)

tools = Tools(mounted=-2)
checks = []
world = World(tools)
world.wizard._tool_checks(add, tools)
check("tool sensors disagreeing: fails, naming them",
      checks[0][1] is False and "T0 docked" in checks[0][2])

# --- PID -------------------------------------------------------------------
world = World(Tools(), pid_tools="TOOLS_PID_CALIBRATE TARGET={target:g} "
              "TOOLS={tools}")
world.wizard._multi_pid('both', world.wizard._tools())
cmds = [e[1] for e in world.log if e[0] == "gcode"]
check("pid_tools_gcode for the hotends, then the bed (%s)" % (cmds,),
      cmds == ["TOOLS_PID_CALIBRATE TARGET=220 TOOLS=0,1,2,3",
               "PID_CALIBRATE HEATER=heater_bed TARGET=60"])
check("... the result names every tool and the bed",
      all("T%d Kp=20" % n in world.wizard.results['pid'] for n in range(4))
      and "bed Kp=21" in world.wizard.results['pid']
      and world.wizard.pending_save)
check("... no move to the centre (the changer moves the tools)",
      ("centre",) not in world.log)

world = World(Tools())
world.wizard._multi_pid('extruder2', world.wizard._tools())
cmds = [e[1] for e in world.log if e[0] == "gcode"]
check("no pid_tools_gcode, one hotend named: PID_CALIBRATE it in place",
      cmds == ["PID_CALIBRATE HEATER=extruder2 TARGET=220"])

world = World(Tools())
world.wizard._multi_pid('bed', world.wizard._tools())
cmds = [e[1] for e in world.log if e[0] == "gcode"]
check("HEATERS=bed: the bed only",
      cmds == ["PID_CALIBRATE HEATER=heater_bed TARGET=60"])

world = World(Tools(idle_heating=False, mounted=0))
try:
    world.wizard._multi_pid('nozzle', world.wizard._tools())
    err = None
except CommandError as e:
    err = str(e)
check("no idle heating, no pid_tools_gcode: a docked tool refused (%s)"
      % (err,), err and "T1 is not in use" in err
      and not any(e[0] == "gcode" for e in world.log))

world = World(Tools())
try:
    world.wizard._multi_pid('hotend9', world.wizard._tools())
    err = None
except CommandError as e:
    err = str(e)
check("an unknown HEATERS value is refused", err and "HEATERS is" in err)

# --- Steps from Kiln's modules and plugins (register_step kiln=) ----------
class ConfigError(Exception):
    pass


def reg_world():
    w = World(Tools(), ALL).wizard
    w.printer.config_error = ConfigError
    w.connected = True
    return w


def h(params):
    return None


def p_step(params):
    return None


def try_reg(w, *a, **k):
    try:
        return w.register_step(*a, **k)
    except ConfigError as e:
        return "error: %s" % (e,)


# Kiln's modules as on the Creator 5
w = reg_world()
w.register_step("purge_spot", "Purge spot", h, after="mesh", kiln=True)
w.register_step("tool_offsets", "Tool offsets", h, after="shaper", kiln=True)
w.register_step("wiper", "Wiper", h, kiln=True)
w.register_step("filament", "Filament", h, replaces=True, kiln=True)
check("Kiln's module steps in place (%s)" % (w.steps,),
      w.steps == ("selfcheck", "pid", "mesh", "purge_spot", "shaper",
                  "tool_offsets", "filament", "wiper", "summary", "finish"))
order = w.steps
for name in ("purge_spot", "tool_offsets", "wiper", "filament"):
    r = try_reg(w, name, "Plugin " + name, p_step, replaces=True)
    check("a plugin replaces Kiln's %s (%s)" % (name, r), r is True
          and w.plugin_steps[name]['handler'] is p_step)
check("... each in the same place (%s)" % (w.steps,), w.steps == order)
r = try_reg(w, "wiper", "again", p_step, replaces=True)
check("a second plugin replacing it is refused (%s)" % (r,),
      "another plugin replaced" in str(r))
r = try_reg(w, "tool_offsets", "x", p_step)
check("a plugin adding a Kiln step's name needs replaces=True (%s)" % (r,),
      "replaces=True to take its place" in str(r))

# The plugin first, Kiln's module after (connect order)
w = reg_world()
r1 = try_reg(w, "tool_offsets", "Plugin", p_step, replaces=True)
r2 = try_reg(w, "tool_offsets", "Kiln", h, after="shaper", kiln=True)
r3 = try_reg(w, "filament", "Plugin", p_step, replaces=True)
r4 = try_reg(w, "filament", "Kiln", h, replaces=True, kiln=True)
check("plugin first: Kiln's module steps yield (%s %s %s %s)"
      % (r1, r2, r3, r4), (r1, r2, r3, r4) == (True, False, True, False)
      and w.plugin_steps['tool_offsets']['handler'] is p_step
      and w.plugin_steps['filament']['handler'] is p_step)
check("... in Kiln's places (%s)" % (w.steps,),
      w.steps.index("tool_offsets") == w.steps.index("shaper") + 1
      and "filament" in w.steps)
w = reg_world()
r = try_reg(w, "tool_offsets", "Plugin", p_step, replaces=True)
check("a plugin replacing a module step the printer lacks: before the "
      "summary (%s)" % (w.steps,), r is True
      and w.steps[-3:] == ("tool_offsets", "summary", "finish"))
w = reg_world()
r = try_reg(w, "selfcheck", "x", p_step, replaces=True)
check("selfcheck still can't be replaced (%s)" % (r,), "error" in str(r))
r = try_reg(w, "my_step", "Mine", p_step, after="mesh")
check("a plugin's own step as before (%s)" % (w.steps,), r is True
      and w.steps.index("my_step") == w.steps.index("mesh") + 1)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
