#!/usr/bin/env python3
# kiln_tool_offsets (klipper/common/extras/kiln_tool_offsets.py): the setup
# wizard's per-tool offsets step, against fakes (no Klipper needed).
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'klipper', 'common', 'extras'))
import kiln_tool_offsets as kto  # noqa: E402

FAILED = []


def check(name, ok):
    print("%s %s" % ("ok  " if ok else "FAIL", name))
    if not ok:
        FAILED.append(name)


class CommandError(Exception):
    pass


class Tools:
    def __init__(self, count):
        self.count = count


class Sensor:
    def __init__(self, enabled):
        self.enabled = enabled

    def get_status(self, et):
        return {'enabled': self.enabled}


class Reactor:
    def monotonic(self):
        return 0.


class Printer:
    command_error = CommandError

    def __init__(self, count=4):
        self.handlers = {}
        self.objects = {}
        if count:
            self.objects['kiln_tools'] = Tools(count)

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def register_event_handler(self, ev, cb):
        self.handlers.setdefault(ev, []).append(cb)

    def get_reactor(self):
        return Reactor()


class Section:
    def __init__(self, p, opts):
        self.p, self.opts = p, opts

    def get_printer(self):
        return self.p

    def get(self, name, default=None):
        if name not in self.opts and default is None:
            raise CommandError("option %s missing" % (name,))
        return self.opts.get(name, default)

    def error(self, msg):
        return CommandError(msg)


class Setup:
    def __init__(self, answers):
        self.answers = list(answers)
        self.asked, self.tests, self.ran, self.results = [], [], [], []
        self.done = None
        self.fail = ()
        self.texts = []

    def register_step(self, name, label, handler, **kw):
        self.name, self.kw, self.step = name, kw, handler
        return True

    def ask(self, title, text, buttons, prompt=None):
        if not self.answers:
            raise CommandError("Abort")
        ans = self.answers.pop(0)
        assert ans in [b[1] for b in buttons], (ans, buttons, title)
        self.asked.append(title)
        self.texts.append((title, text, buttons))
        return ans

    def paper_test(self, command):
        self.tests.append(command)

    def run_gcode(self, script):
        self.ran.append(script)
        if script in self.fail:
            raise CommandError("failed: " + script)

    def status(self, message=None, progress=None, action=None):
        pass

    def result(self, text):
        self.results.append(text)

    def step_done(self, message=None):
        self.done = message

    def step_failed(self, message):
        raise CommandError(message)


OPTS = {'z_gcode': 'ZCAL T={tool}', 'xy_gcode': 'XYCAL TOOLS={tools}'}


def make(answers=(), opts=None, count=4, sensor=None):
    p = Printer(count)
    if sensor is not None:
        p.objects['bowl'] = Sensor(sensor)
    o = dict(OPTS)
    o.update(opts or {})
    s = Setup(answers)
    p.objects['kiln_setup'] = s
    mod = kto.load_config(Section(p, o))
    for cb in p.handlers.get('klippy:connect', []):
        cb()
    return p, mod, s


def run(s, params=None):
    try:
        s.step(params or {})
        return None
    except CommandError as e:
        return str(e)


p, mod, s = make()
check("registered as tool_offsets after the filament step, else after "
      "vibration compensation", s.name == 'tool_offsets'
      and s.kw.get('after') == ('filament', 'shaper'))
check("available with several tools", s.kw['available']())
p, mod, s = make(count=1)
check("not available with one tool", not s.kw['available']())
p, mod, s = make(count=0)
check("not available without [kiln_tools]", not s.kw['available']())

for bad in ({'z_gcode': 'ZCAL T={nozzle}'}, {'xy_gcode': 'X {tool}'}):
    try:
        make(opts=bad)
        err = None
    except CommandError as e:
        err = str(e)
    check("a template with an unknown field refused (%s)" % (bad,),
          err is not None and "may use only" in err)

p, mod, s = make(["test"] * 4 + ["print"])
err = run(s)
check("all four paper tests, then X/Y printed (%s)" % (err,),
      err is None and s.tests == ["ZCAL T=0", "ZCAL T=1", "ZCAL T=2",
                                  "ZCAL T=3"]
      and s.ran == ["XYCAL TOOLS=0,1,2,3"]
      and s.results == ["nozzle height set: T0, T1, T2, T3; X/Y aligned"])

p, mod, s = make(["test", "skip", "rest", "skip"])
err = run(s)
check("skip T1, skip the rest at T2, no X/Y (%s)" % (err,),
      err is None and s.tests == ["ZCAL T=0"] and s.ran == []
      and s.results == ["nozzle height set: T0; height skipped: T1, T2,"
                        " T3; X/Y skipped"])

p, mod, s = make(["test", "test", "skip"])
err = run(s, {'TOOLS': 'T1,3'})
check("TOOLS=T1,3: only those two, X/Y offered for them (%s)" % (err,),
      err is None and s.tests == ["ZCAL T=1", "ZCAL T=3"]
      and s.ran == [] and s.asked[-1] == "X/Y alignment of the tools")

p, mod, s = make(["test", "print"])
err = run(s, {'TOOLS': '2'})
check("one tool: no X/Y question", err is None and s.tests == ["ZCAL T=2"]
      and len(s.asked) == 1)

for bad in ('4', '1,1', 'x'):
    p, mod, s = make([])
    err = run(s, {'TOOLS': bad})
    check("TOOLS=%s refused" % (bad,), err and "tools 0-3" in err
          and not s.tests)

p, mod, s = make(["test"], opts={'xy_gcode': ''})
err = run(s, {'TOOLS': '0,1'})
check("abort during the questions: stops, nothing more (%s)" % (err,),
      err == "Abort" and s.tests == ["ZCAL T=0"] and s.done is None)

p, mod, s = make(["skip", "skip", "skip"], opts={'xy_gcode': ''})
err = run(s, {'TOOLS': '0,1,2'})
check("no xy_gcode: no X/Y question (%s)" % (err,),
      err is None and "X/Y alignment of the tools" not in s.asked
      and s.results == ["height skipped: T0, T1, T2"])

# --- The bed sensor's way ---------------------------------------------------
SENSOR = {'sensor_gcode': 'BOWL TOOLS={tools}', 'sensor_object': 'bowl',
          'sensor_text': 'S-TEXT', 'manual_text': 'M-TEXT',
          'sensor_warning': 'PLATE OFF, CLEAN NOZZLES',
          'sensor_ready': 'Plate off', 'sensor_after': 'PLATE ON',
          'sensor_after_ready': 'Plate on', 'sensor_after_gcode': 'G28 Z'}

try:
    make(opts={'sensor_gcode': 'BOWL'})
    err = None
except CommandError as e:
    err = str(e)
check("sensor_gcode without sensor_warning refused", err is not None)

p, mod, s = make(["sensor", "ready", "ready"], opts=SENSOR, sensor=True)
err = run(s)
title, text, buttons = s.texts[0]
check("the choice explains both ways, neither preselected",
      title == "How to align the tools"
      and any("S-TEXT" in t for t in text) and any("M-TEXT" in t for t in text)
      and [b[1] for b in buttons] == ["sensor", "manual"]
      and all(len(b) == 2 for b in buttons))
check("bed sensor: warning confirmed, measured, plate back, Z homed (%s)"
      % (err,), err is None and s.texts[1][1] == ["PLATE OFF, CLEAN NOZZLES"]
      and s.texts[1][2][0][0] == "Plate off"
      and s.ran == ["BOWL TOOLS=0,1,2,3", "G28 Z"]
      and s.texts[2][1] == ["PLATE ON"] and not s.tests
      and s.results == ["bed sensor: T0, T1, T2, T3 measured"]
      and mod.get_status(0)['sensor'])

p, mod, s = make(["sensor"], opts=SENSOR, sensor=True)
err = run(s)
check("no answer to the plate warning: nothing measured (%s)" % (err,),
      err == "Abort" and s.ran == [])

p, mod, s = make(["sensor", "ready", "ready"], opts=SENSOR, sensor=True)
s.fail = ("BOWL TOOLS=0,1,2,3",)
err = run(s)
check("a failed measurement: plate back asked, Z homed, then the error"
      " (%s)" % (err,), err and err.startswith("failed")
      and s.ran == ["BOWL TOOLS=0,1,2,3", "G28 Z"]
      and s.asked[-1] == "Before going on" and s.done is None)

p, mod, s = make(["manual", "skip", "skip", "skip", "skip", "skip"],
                 opts=SENSOR, sensor=True)
err = run(s)
check("paper test chosen: the paper test path (%s)" % (err,),
      err is None and "T0: nozzle height" in s.asked
      and "BOWL TOOLS=0,1,2,3" not in s.ran)

p, mod, s = make(["skip"] * 4 + ["skip"], opts=SENSOR, sensor=False)
err = run(s)
check("sensor not enabled: no choice, the paper test path (%s)" % (err,),
      err is None and "How to align the tools" not in s.asked
      and not mod.get_status(0)['sensor'])

p, mod, s = make(["skip"] * 4 + ["skip"], opts=SENSOR)
err = run(s)
check("sensor object missing: no choice", err is None
      and "How to align the tools" not in s.asked)

CLEAN = dict(SENSOR, clean_gcode='HEAT T={tool}',
             clean_done_gcode='OFF T={tool}')
p, mod, s = make(["sensor", "heat", "done", "done", "ready", "ready"],
                 opts=CLEAN, sensor=True)
err = run(s, {'TOOLS': '0,2'})
check("clean offered, each tool heated, wiped, off; then the plate (%s)"
      % (err,), err is None and s.asked[:4] == [
          "How to align the tools", "Clean the nozzles",
          "Clean T0's nozzle", "Clean T2's nozzle"]
      and s.ran == ["HEAT T=0", "OFF T=0", "HEAT T=2", "OFF T=2",
                    "BOWL TOOLS=0,2", "G28 Z"]
      and s.asked[4] == "Before the bed sensor")

p, mod, s = make(["sensor", "skip", "ready", "ready"], opts=CLEAN,
                 sensor=True)
err = run(s)
check("already clean: nothing heats (%s)" % (err,), err is None
      and s.ran == ["BOWL TOOLS=0,1,2,3", "G28 Z"])

p, mod, s = make(["sensor", "heat"], opts=CLEAN, sensor=True)
err = run(s)
check("abort while T0 is hot: T0 turned off, nothing measured (%s)"
      % (err,), err == "Abort" and s.ran == ["HEAT T=0", "OFF T=0"])

p, mod, s = make(["sensor", "heat"], opts=CLEAN, sensor=True)
s.fail = ("HEAT T=0",)
err = run(s)
check("heating fails: T0 turned off, the error (%s)" % (err,),
      err.startswith("failed") and s.ran == ["HEAT T=0", "OFF T=0"])

# --- Materials first: the printed test heats to each tool's material ------
class Mats:
    def __init__(self, types):
        self.materials = [{'type': t} for t in types]

    def status(self, n):
        return dict(self.materials[n])


def make_m(answers, types, opts=None):
    p, mod, s = make(answers, opts)
    p.objects['kiln_materials'] = Mats(types)
    return p, mod, s


p, mod, s = make_m(["stop"], ['PLA', None, 'PETG', None])
err = run(s, {'TOOLS': '0,1,2,3'})
check("a tool without material: stop before any paper test (%s)" % (err,),
      err and "Set the material of T1, T3 first" in err and not s.tests
      and s.asked == ["Materials first"]
      and "T1, T3 have no material set" in s.texts[0][1][0])
p, mod, s = make_m(["paper", "test", "test"], ['PLA', None, 'PETG', None])
err = run(s, {'TOOLS': '0,1'})
check("paper test only: no X/Y question or print (%s, %s)"
      % (err, s.results), err is None and len(s.tests) == 2
      and not s.ran and "X/Y alignment of the tools" not in s.asked
      and s.results == ["nozzle height set: T0, T1; X/Y skipped: no "
                        "material for T1"])
p, mod, s = make_m(["test", "test", "print"], ['PLA', 'PETG', None, None])
err = run(s, {'TOOLS': '0,1'})
check("materials set for the tools in the step: no question (%s)"
      % (s.asked,), err is None and "Materials first" not in s.asked
      and s.ran == ["XYCAL TOOLS=0,1"])
p, mod, s = make_m(["test"], [None, None, None, None],
                   opts={'xy_gcode': ''})
err = run(s, {'TOOLS': '0'})
check("no printed test: materials not needed (%s)" % (s.asked,),
      err is None and "Materials first" not in s.asked)

print("all passed" if not FAILED else "%d failed" % (len(FAILED),))
sys.exit(1 if FAILED else 0)
