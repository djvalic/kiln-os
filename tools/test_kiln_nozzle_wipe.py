#!/usr/bin/env python3
"""kiln_nozzle_wipe (klipper/common/extras/kiln_nozzle_wipe.py) on a
stand-in printer: the strokes' path per kind, a saved wiper read back and
refused when malformed (the reason kept and said), KILN_NOZZLE_WIPE (none
set up, PLAN=1, the run, refusals: not homed, no tool, axis limits,
keep-out), and the setup step
driven by scripted answers (kind, jog to start and end, lower to touch,
test, save; no wiper; jogs refused by keep-out and z_min; X/Y jogs at
jog_speed).

usage: python3 tools/test_kiln_nozzle_wipe.py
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
nw = importlib.import_module("extras.kiln_nozzle_wipe")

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
            raise ConfigError("no " + option)
        return default

    def getfloat(self, option, default=sentinel, minval=None, maxval=None,
                 above=None):
        v = float(self.get(option, default))
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)
                or (above is not None and v <= above)):
            raise ConfigError(option + " out of range")
        return v

    def getboolean(self, option, default=sentinel):
        v = self.get(option, default)
        return v if isinstance(v, bool) else str(v).lower() == 'true'


class V:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class GCmd:
    def __init__(self, params):
        self.params = params

    def get_int(self, name, default=sentinel, minval=None, maxval=None):
        if name not in self.params and default is sentinel:
            raise CommandError("no " + name)
        v = int(self.params.get(name, default))
        if (minval is not None and v < minval) or \
                (maxval is not None and v > maxval):
            raise CommandError(name + " out of range")
        return v

    def get_float(self, name, default=sentinel):
        if name not in self.params and default is sentinel:
            raise CommandError("no " + name)
        return float(self.params.get(name, default))

    def get_command_parameters(self):
        return {k: str(v) for k, v in self.params.items()}

    def respond_info(self, msg):
        said.append(msg)

    def error(self, msg):
        return CommandError(msg)


said = []


class Printer:
    command_error = CommandError

    def __init__(self, homed='xyz', mounted=0, saved=None):
        self.pos = [150., 150., 20.]
        self.origin = V(0., 0., 0.)
        self.homed = homed
        self.ran = []
        self.commands = {}
        self.handlers = {}
        tools = types.SimpleNamespace(mounted=lambda: self.mounted)
        self.mounted = mounted
        gcode = types.SimpleNamespace(
            register_command=lambda n, f, desc=None:
                self.commands.__setitem__(n, f),
            run_script_from_command=self.run)
        self.objects = {
            'gcode': gcode, 'kiln_tools': tools,
            'toolhead': types.SimpleNamespace(get_status=self.th_status),
            'gcode_move': types.SimpleNamespace(get_status=self.gm_status),
            'save_variables': types.SimpleNamespace(
                allVariables={} if saved is None
                else {'nozzle_wiper': saved})}

    def get_reactor(self):
        return types.SimpleNamespace(monotonic=lambda: 0.)

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)

    def th_status(self, eventtime):
        return {'homed_axes': self.homed, 'axis_minimum': V(0., 0., -2.),
                'axis_maximum': V(300., 260., 262.)}

    def gm_status(self, eventtime=None):
        return {'homing_origin': self.origin,
                'gcode_position': V(*self.pos)}

    def run(self, script):
        for line in script.splitlines():
            self.ran.append(line)
            if line.startswith("G1"):
                words = dict((w[0], float(w[1:]))
                             for w in line.split()[1:] if w[0] in 'XYZ')
                for i, a in enumerate('XYZ'):
                    if a in words:
                        self.pos[i] = words[a]


OPTS = {'keep_out': "\n256, 30, 400, 230", 'travel_z': 10}


def make(saved=None, options=None, **kw):
    p = Printer(saved=saved, **kw)
    opts = dict(OPTS)
    opts.update(options or {})
    mod = nw.load_config(Section(p, opts))
    for cb in p.handlers.get("klippy:connect", []):
        cb()
    return p, mod


def run(p, **params):
    try:
        p.commands['KILN_NOZZLE_WIPE'](GCmd(params))
        return None
    except CommandError as e:
        return str(e)


STRIP = {'kind': 'silicone', 'x': 200., 'y': 10., 'z': 1.2,
         'direction': 'x', 'length': 10., 'strokes': 2, 'step': 0.}

# --- The path --------------------------------------------------------------
check("silicone: there and back",
      nw.wiper_points(STRIP) == [(200., 10.), (210., 10.), (200., 10.)])
brush = dict(STRIP, kind='brush', strokes=3, step=1., direction='y')
pts = nw.wiper_points(brush)
check("brush along +y: rows one step to the left (-x) (%s)" % (pts,),
      pts == [(200., 10.), (200., 20.), (199., 20.), (199., 10.),
              (198., 10.), (198., 20.)])
check("check_wiper: a good one", nw.check_wiper(STRIP) == STRIP)
for bad in (dict(STRIP, kind='sponge'), dict(STRIP, length=80.),
            dict(STRIP, direction='z'), {'kind': 'silicone'},
            dict(STRIP, strokes=0)):
    check("check_wiper refuses %s" % (sorted(set(bad.items())
                                             - set(STRIP.items())) or
                                      "missing fields",),
          nw.check_wiper(bad) is None)

# --- Loading ---------------------------------------------------------------
p, mod = make()
check("nothing saved: not ready", mod.get_status(0)['ready'] is False)
p, mod = make(saved=dict(STRIP))
check("saved as a dict: ready", mod.wiper == STRIP)
p, mod = make(saved=repr(STRIP))
check("saved as text: read", mod.wiper == STRIP)
p, mod = make(saved=dict(STRIP, length=500.))
check("saved but malformed: none used, not ready, why kept (%s)"
      % (mod.get_status(0)['wiper_error'],),
      mod.wiper is None and mod.get_status(0)['ready'] is False
      and "500" in mod.get_status(0)['wiper_error'])
said[:] = []
run(p)
check("rejected saved wiper: KILN_NOZZLE_WIPE says it was not used, why,"
      " how to set it again, nothing moves (%s)" % (said,),
      not p.ran and "no wiper set up" not in said[-1]
      and "variables.cfg" in said[-1] and "not used" in said[-1]
      and "500" in said[-1] and "NOZZLE_WIPER_SETUP" in said[-1]
      and "KILN_NOZZLE_WIPER" in said[-1])
p.commands['KILN_NOZZLE_WIPER'](GCmd({}))
check("rejected saved wiper: KILN_NOZZLE_WIPER says the same (%s)" % (said,),
      "not used" in said[-1] and "500" in said[-1]
      and "no wiper set up" not in said[-1])
p.commands['KILN_NOZZLE_WIPER'](GCmd(dict(
    KIND='silicone', X=200, Y=10, Z=1.2, DIRECTION='x', LENGTH=10)))
check("rejected saved wiper: a new one saved clears the reason",
      mod.get_status(0)['ready'] and mod.get_status(0)['wiper_error'] is None)
for saved, want in ((dict(STRIP, kind='sponge'), "sponge"),
                    ("{'kind': ", "unreadable"),
                    ({'kind': 'silicone'}, "missing")):
    p, mod = make(saved=saved)
    check("rejected saved wiper: reason names %s (%s)"
          % (want, mod.wiper_error), mod.wiper is None
          and want in (mod.wiper_error or ""))
p, mod = make(saved=dict(STRIP, strokes='three'))
check("rejected saved wiper: a bad strokes value is named as strokes (%s)"
      % (mod.wiper_error,), "strokes" in (mod.wiper_error or "")
      and "step" not in (mod.wiper_error or ""))
p, mod = make()
mod.draft = {'kind': 'brush', 'x': 1.}

class _S:
    def run_gcode(self, line):
        pass
mod._save(_S(), dict(STRIP))
check("a wiper saved by the guided step drops an older KILN_NOZZLE_WIPER"
      " draft", mod.draft is None and mod.wiper == dict(STRIP))
p, mod = make()
check("nothing saved: no wiper_error, plain 'no wiper set up'",
      mod.get_status(0)['wiper_error'] is None
      and "no wiper set up" in mod._no_wiper())
for opts, what in (({'keep_out': "1, 2, 3"}, "keep_out not 4 numbers"),
                   ({'z_min': 9}, "z_min too close to travel_z")):
    try:
        make(options=opts)
        ok = False
    except ConfigError:
        ok = True
    check("config error: %s" % (what,), ok)

# --- KILN_NOZZLE_WIPE ------------------------------------------------------
p, mod = make()
said[:] = []
check("no wiper: a console line, nothing moves",
      run(p) is None and not p.ran and "no wiper" in said[-1])
p, mod = make(saved=dict(STRIP))
said[:] = []
check("PLAN=1: lists, no move", run(p, PLAN=1) is None and not p.ran
      and "G1 Z1.200" in said[-1])
p.pos = [150., 150., 0.5]
err = run(p)
check("the wipe: up to travel_z, over, down, strokes, up (%s)" % (err,),
      err is None and p.ran[0].startswith("SAVE_GCODE_STATE")
      and p.ran[2] == "G1 Z10.000 F300" and p.ran[3].startswith(
          "G1 X200.000 Y10.000") and p.ran[4] == "G1 Z1.200 F300"
      and p.ran[5].startswith("G1 X210.000 Y10.000")
      and p.ran[-2] == "G1 Z10.000 F300"
      and p.ran[-1].startswith("RESTORE_GCODE_STATE"))
p, mod = make(saved=dict(STRIP))
p.pos[2] = 40.
run(p)
check("never lowers on the way: travels at Z 40 when higher",
      p.ran[2] == "G1 Z40.000 F300")
p, mod = make(saved=dict(STRIP), options={
    'travel_gcode': "_KILN_SAFE_XY X={x} Y={y} F={speed}"})
run(p)
check("travel_gcode used to get there",
      "_KILN_SAFE_XY X=200.0 Y=10.0 F=6000.0" in p.ran)
for kw, saved, what, want in (
        ({'homed': 'xy'}, STRIP, "not homed", "home X, Y and Z"),
        ({'mounted': -1}, STRIP, "no tool in use", "no tool in use"),
        ({}, dict(STRIP, x=295.), "past X max", "X 305.00 is outside"),
        ({}, dict(STRIP, x=250., y=100.), "into the docks",
         "keep-out")):
    p, mod = make(saved=dict(saved), **kw)
    err = run(p)
    check("refused, %s: %s" % (what, err),
          err and want in err and not p.ran)
p, mod = make(saved=dict(STRIP))
p.origin = V(95., 0., 0.)
err = run(p)
check("the tool's offset counts toward the limits (%s)" % (err,),
      err and "outside" in err)


# --- The setup step --------------------------------------------------------
class Setup:
    """kiln_setup's step helpers, answering from a script"""
    def __init__(self, p, answers):
        self.p, self.answers = p, list(answers)
        self.statuses, self.asked, self.results = [], [], []
        self.done = None

    def register_step(self, name, label, handler, **kw):
        self.step = handler
        return True

    def run_gcode(self, script):
        self.p.run(script)

    def status(self, message=None, progress=None, action=None):
        self.statuses.append(message)

    def home(self):
        self.p.ran.append("G28")

    def ask(self, title, text, buttons, prompt=None):
        keys = [b[1] for b in buttons]
        ans = self.answers.pop(0)
        assert ans in keys, (ans, keys, title)
        self.asked.append(title)
        return ans

    def result(self, text):
        self.results.append(text)

    def step_done(self, message=None):
        self.done = message


def setup_run(answers, saved=None, options=None, **kw):
    p = Printer(saved=saved, **kw)
    opts = dict(OPTS)
    opts.update(options or {})
    s = Setup(p, answers)
    p.objects['kiln_setup'] = s
    mod = nw.load_config(Section(p, opts))
    for cb in p.handlers.get("klippy:connect", []):
        cb()
    err = None
    try:
        s.step({})
    except CommandError as e:
        err = str(e)
    return p, mod, s, err


p, mod, s, err = setup_run(["none"], saved=dict(STRIP))
check("setup, No wiper: the saved one removed",
      err is None and mod.wiper is None
      and 'SAVE_VARIABLE VARIABLE=nozzle_wiper VALUE="None"' in p.ran)

# start at 150,150,20: lift (already above), jog to 200,10: X+ x5 (10 mm),
# Y- x14 + step size changes; then end +10 X; then lower to 1.5 touch
start = (["silicone"] + ["xp"] * 5 + ["ym"] * 14 + ["here"]
         + ["xp", "here"])
# from Z 10 at 0.5 mm a step: 18 down = 1.0
lower = ["zm"] * 18 + ["here"]
p, mod, s, err = setup_run(start + lower + ["test", "save"],
                           options={'prepare_gcode': "_PREP"})
saved = [ln for ln in p.ran if ln.startswith("SAVE_VARIABLE")]
check("setup: prepare_gcode first", p.ran[0] == "_PREP")
check("setup: saved a silicone strip at X 200 Y 10, 10 mm along x, z ="
      " touch 1.0 - 0.3 (%s, %s)" % (err, mod.wiper),
      err is None and mod.wiper is not None
      and mod.wiper['x'] == 200. and mod.wiper['y'] == 10.
      and mod.wiper['direction'] == 'x' and mod.wiper['length'] == 10.
      and abs(mod.wiper['z'] - 0.7) < 1e-6 and len(saved) == 1)
check("setup: a test wipe ran before Save",
      any(ln.startswith("RESTORE_GCODE_STATE") for ln in p.ran))
check("setup: the steps asked in order",
      s.asked[0] == "Nozzle wiper" and "Start of the wipe" in s.asked
      and "End of the wipe" in s.asked and "Wipe height" in s.asked
      and s.asked[-1] == "Test the wipe")

p, mod, s, err = setup_run(["silicone"] + ["xp"] * 11 + ["here"]
                           + ["here"])
check("setup: a jog into the docks' keep-out is refused, said (%s)"
      % (s.statuses[-3:],),
      any("keep-out" in (m or "") for m in s.statuses)
      and p.pos[0] <= 256.)
check("setup: a stroke under 2 mm refused (%s)" % (err,),
      err and "the stroke is" in err)

p, mod, s, err = setup_run(["silicone", "here", "xp", "here"]
                           + ["zm"] * 12 + ["here", "save"],
                           options={'z_min': 8})
check("setup: never under z_min (%s, %s)" % (p.pos, mod.wiper),
      any("z_min" in (m or "") for m in s.statuses)
      and mod.wiper and mod.wiper['z'] >= 8)

# the answers: kind, X+ (10 mm), Y- (10 mm), start here, X+, end here,
# wipe height here, save. The G1 X lines: the lift to travel_z (z_speed),
# the three jogs, the way back to the start (travel_speed), the lifts
JOGS = ["silicone", "xp", "ym", "here", "xp", "here", "here", "save"]
p, mod, s, err = setup_run(JOGS, options={'travel_speed': 600})
xy = [ln for ln in p.ran if ln.startswith("G1 X")]
check("setup: jog_speed defaults to travel_speed (%s, %s)" % (err, xy),
      err is None and all(ln.endswith("F36000") for ln in xy[1:5]))
p, mod, s, err = setup_run(JOGS, options={'travel_speed': 600,
                                          'jog_speed': 50})
xy = [ln for ln in p.ran if ln.startswith("G1 X")]
check("setup: X/Y jogs at jog_speed, the way back to the start at"
      " travel_speed (%s, %s)" % (err, xy),
      err is None and all(ln.endswith("F3000") for ln in xy[1:4])
      and xy[4] == "G1 X160.000 Y140.000 Z10.000 F36000")
p, mod = make(saved=dict(STRIP), options={'travel_speed': 600,
                                          'jog_speed': 50})
run(p)
check("jog_speed leaves the wipe's travel at travel_speed",
      any(ln.startswith("G1 X200.000 Y10.000 F36000") for ln in p.ran))

p, mod, s, err = setup_run(["silicone"], homed='xy')
check("setup: not homed and no prepare_gcode: homes first",
      "G28" in p.ran)

# --- KILN_NOZZLE_WIPER: settings without the guided step -------------------
def wiper_cmd(p, **params):
    del said[:]
    try:
        p.commands['KILN_NOZZLE_WIPER'](GCmd(params))
        return None
    except CommandError as e:
        return str(e)


def saves(p):
    return [ln for ln in p.ran if ln.startswith("SAVE_VARIABLE")]


p, mod = make()
err = wiper_cmd(p)
check("WIPER: no parameters shows none set up, auto on (%s)" % (said,),
      err is None and "no wiper set up" in said[-1]
      and "after each purge on" in said[-1] and not saves(p))
err = wiper_cmd(p, X=200)
check("WIPER: no wiper and only X: kept as a draft, not saved, names"
      " what's still to give (%s)" % (said,), err is None
      and "KIND" in said[-1] and "DIRECTION" in said[-1]
      and mod.wiper is None and not saves(p)
      and not mod.get_status(0.)['ready'])
err = wiper_cmd(p, KIND='silicone', X=200, Y=10, Z=1.2, DIRECTION='x',
                LENGTH=10)
check("WIPER: a new silicone wiper saved with the kind's strokes (%s)"
      % (err,), err is None and mod.wiper == STRIP and len(saves(p)) == 1
      and "nozzle_wiper" in saves(p)[0])
p.ran[:] = []
pos = list(p.pos)
err = wiper_cmd(p, X=180, Y=12.5)
check("WIPER: X/Y moved, the rest kept, saved, nothing moves (%s)" % (err,),
      err is None and mod.wiper['x'] == 180. and mod.wiper['y'] == 12.5
      and mod.wiper['z'] == 1.2 and mod.wiper['kind'] == 'silicone'
      and len(saves(p)) == 1 and p.pos == pos
      and not any(ln.startswith("G1") for ln in p.ran))
err = wiper_cmd(p, X=250, Y=50)
check("WIPER: a stroke into the docks' keep-out refused, old kept (%s)"
      % (err,), err and "keep-out" in err and mod.wiper['x'] == 180.
      and mod.wiper['y'] == 12.5)
err = wiper_cmd(p, Z=-5)
check("WIPER: Z below z_min refused (%s)" % (err,),
      err and "z_min" in err and mod.wiper['z'] == 1.2)
err = wiper_cmd(p, LENGTH=80)
check("WIPER: a stroke over 50 mm refused (%s)" % (err,),
      err and "LENGTH" in err and mod.wiper['length'] == 10.)
err = wiper_cmd(p, DIRECTION='z')
check("WIPER: a bad direction refused (%s)" % (err,), err is not None)
err = wiper_cmd(p, KIND='sponge')
check("WIPER: an unknown kind refused (%s)" % (err,),
      err and "sponge" in err)
err = wiper_cmd(p, KIND='brush')
check("WIPER: a new kind takes its strokes and step (%s)" % (mod.wiper,),
      err is None and mod.wiper['kind'] == 'brush'
      and mod.wiper['strokes'] == 6 and mod.wiper['step'] == 1.)
p.ran[:] = []
err = wiper_cmd(p, AUTO=0)
check("WIPER: AUTO=0 turns the wipe after purges off, saved, wiper kept",
      err is None and mod.get_status(0.)['after_purge'] is False
      and saves(p) == ["SAVE_VARIABLE VARIABLE=nozzle_wiper_auto VALUE=0"]
      and mod.wiper is not None and "off" in said[-1])
err = wiper_cmd(p, AUTO=2)
check("WIPER: AUTO=2 refused", err is not None)
err = wiper_cmd(p, KIND='none')
check("WIPER: KIND=none removes the wiper, saved",
      err is None and mod.wiper is None
      and saves(p)[-1] == "SAVE_VARIABLE VARIABLE=nozzle_wiper VALUE=None"
      and not mod.get_status(0.)['ready'])
err = wiper_cmd(p, KIND='none', X=10)
check("WIPER: KIND=none with fields refused", err is not None)
p, mod = make(saved=STRIP)
p.objects['save_variables'].allVariables['nozzle_wiper_auto'] = 0
for cb in p.handlers.get("klippy:connect", []):
    cb()
check("WIPER: a saved AUTO=0 wins over after_purge's default at start",
      mod.get_status(0.)['after_purge'] is False)
p, mod = make(saved=STRIP, options={'after_purge': False})
check("WIPER: after_purge: False without a saved AUTO stays off",
      mod.get_status(0.)['after_purge'] is False)
p, mod = make(saved=STRIP)
p.origin = V(-0.5, 0.4, 3.)
err = wiper_cmd(p, X=255.8)
check("WIPER: the tool's offset counts (255.8 - 0.5 = 255.3 is clear of"
      " keep-out at 256) (%s)" % (err,), err is None)

# --- HERE=: from the nozzle's position now ---------------------------------
p, mod = make()
p.pos = [200., 10., 1.5]
wiper_cmd(p, KIND='silicone')
wiper_cmd(p, HERE='start')
p.pos = [210., 10.4, 9.]
wiper_cmd(p, HERE='end')
check("HERE: start and end kept as a draft, not saved yet (%s)" % (said,),
      mod.wiper is None and not saves(p) and "Z" in said[-1])
p.pos = [210., 10.4, 1.5]
err = wiper_cmd(p, HERE='touch')
check("HERE: TOUCH completes it: z = touch - press, +x 10 mm, saved (%s)"
      % (mod.wiper,), err is None and mod.wiper is not None
      and mod.wiper['x'] == 200. and mod.wiper['y'] == 10.
      and mod.wiper['direction'] == 'x' and mod.wiper['length'] == 10.
      and abs(mod.wiper['z'] - 1.2) < 1e-9 and len(saves(p)) == 1)
p, mod = make(homed='xy')
err = wiper_cmd(p, KIND='silicone', HERE='start')
check("HERE: refused unless X, Y and Z are homed (%s)" % (err,),
      err and "home" in err)
p, mod = make(mounted=-1)
err = wiper_cmd(p, KIND='silicone', HERE='start')
check("HERE: refused with no tool on (%s)" % (err,), err and "tool" in err)


# --- FIND=: a head moved by hand, found by homing X and Y ------------------
class CoreXYStepper:
    def __init__(self, name):
        self.name, self.cmd, self.mcu = name, 0., 0

    def get_name(self):
        return self.name

    def get_step_dist(self):
        return .0125

    def get_commanded_position(self):
        return self.cmd

    def get_mcu_position(self):
        return self.mcu


class CoreXY:
    def __init__(self):
        self.a = CoreXYStepper('stepper_x')
        self.b = CoreXYStepper('stepper_y')
        self.z = CoreXYStepper('stepper_z')

    def get_steppers(self):
        return [self.a, self.b, self.z]

    def calc_position(self, spos):
        a, b = spos['stepper_x'], spos['stepper_y']
        return [.5 * (a + b), .5 * (a - b), None]


def find_printer(hand, stale=(150., 150.), **kw):
    """The head moved by hand to hand (toolhead X/Y) with the motors off;
    Klipper still thinks it is at stale"""
    p, mod = make(homed='', **kw)
    kin = CoreXY()
    kin.a.cmd, kin.b.cmd = stale[0] + stale[1], stale[0] - stale[1]
    kin.a.mcu, kin.b.mcu = 123456, -7890
    p.objects['toolhead'].get_kinematics = lambda: kin
    run0 = p.run

    def run(script):
        if script.strip() == "G28 X Y":
            for cb in p.handlers.get("homing:home_rails_begin", []):
                cb(None, [])
            # the motors turn from the hand position to the endstops (0, 0)
            da, db = -(hand[0] + hand[1]), -(hand[0] - hand[1])
            kin.a.mcu += int(round(da / .0125))
            kin.b.mcu += int(round(db / .0125))
            kin.a.cmd = kin.b.cmd = 0.
            p.homed = 'xy'
            p.ran.append(script)
            return
        run0(script)
    p.run = run
    p.objects['gcode'].run_script_from_command = run
    return p, mod


p, mod = find_printer((212.5, 18.75))
p.origin = V(-0.5, 0.25, 3.)
err = wiper_cmd(p, KIND='silicone', FIND='start')
check("FIND=START: homes X and Y, the nozzle where the hand left it, less"
      " the tool's offset (%s, %s)" % (err, said),
      err is None and "G28 X Y" in p.ran and mod.draft
      and abs(mod.draft['x'] - 213.) < 1e-6
      and abs(mod.draft['y'] - 18.5) < 1e-6)
err = wiper_cmd(p, FIND='end')
check("FIND=END with X/Y homed: refused, says to turn the motors off (%s)"
      % (err,), err and "M84" in err)
p.homed = ''
kin = p.objects['toolhead'].get_kinematics()
hand2 = (212.5 + 12., 18.75)
da = -(hand2[0] + hand2[1]) - (-(212.5 + 18.75))
p2_hand = hand2


def run_end(script, _p=p, _kin=kin):
    if script.strip() == "G28 X Y":
        for cb in _p.handlers.get("homing:home_rails_begin", []):
            cb(None, [])
        _kin.a.mcu += int(round(-(p2_hand[0] + p2_hand[1]) / .0125))
        _kin.b.mcu += int(round(-(p2_hand[0] - p2_hand[1]) / .0125))
        _kin.a.cmd = _kin.b.cmd = 0.
        _p.homed = 'xy'
        return
    Printer.run(_p, script)


p.objects['gcode'].run_script_from_command = run_end
err = wiper_cmd(p, FIND='end')
check("FIND=END: +x 12 mm from the start (%s)" % (mod.draft,),
      err is None and mod.draft['direction'] == 'x'
      and abs(mod.draft['length'] - 12.) < 1e-6 and mod.wiper is None)
p, mod = find_printer((100., 100.), mounted=-1)
err = wiper_cmd(p, KIND='silicone', FIND='start')
check("FIND=: refused with no tool on, nothing homed (%s)" % (err,),
      err and "tool" in err and "G28 X Y" not in p.ran)
err = wiper_cmd(p, FIND='touch')
check("FIND=TOUCH refused (Z can't be found by hand)", err is not None)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
