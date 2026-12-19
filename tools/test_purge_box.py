#!/usr/bin/env python3
# purge_box (klipper/creator5/extras/purge_box.py): TRASH_OFFSET and the
# setup wizard's purge spot check, against fakes (no Klipper needed).
import ast
import os
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'klipper', 'creator5',
                                'extras'))
import purge_box as pb  # noqa: E402

FAILED = []


def check(name, ok):
    print("%s %s" % ("ok  " if ok else "FAIL", name))
    if not ok:
        FAILED.append(name)


class CommandError(Exception):
    pass


class GCmd:
    def __init__(self, params):
        self.params = params

    def get_float(self, name, default=None):
        return float(self.params[name]) if name in self.params else default

    def get_int(self, name, default=None):
        return int(self.params[name]) if name in self.params else default

    def error(self, msg):
        return CommandError(msg)

    def respond_info(self, msg):
        pass


class Toolhead:
    def __init__(self, p):
        self.p, self.pos, self.homed = p, [100., 100., 10., 0.], 'xyz'

    def get_status(self, et):
        return {'homed_axes': self.homed}

    def get_position(self):
        return list(self.pos)

    def manual_move(self, coord, speed):
        for i, v in enumerate(coord):
            if v is not None:
                self.pos[i] = v
        self.p.moves.append(tuple(self.pos[:2]))

    def wait_moves(self):
        pass


class SaveVariables:
    def __init__(self, saved):
        self.vars = dict(saved)

    def get_status(self, et):
        return {'variables': dict(self.vars)}


class GCode:
    def __init__(self, p):
        self.p, self.commands = p, {}

    def register_command(self, name, fn, desc=None):
        self.commands[name] = fn

    def run_script_from_command(self, script):
        self.p.run(script)


class Reactor:
    def monotonic(self):
        return 0.


class Printer:
    def __init__(self, saved=None):
        self.moves, self.ran, self.handlers = [], [], {}
        self.shutdown = False
        self.gcode = GCode(self)
        self.objects = {'gcode': self.gcode, 'toolhead': Toolhead(self),
                        'save_variables': SaveVariables(saved or {})}

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def load_object(self, config, name):
        return self.objects[name]

    def register_event_handler(self, ev, cb):
        self.handlers.setdefault(ev, []).append(cb)

    def get_reactor(self):
        return Reactor()

    def is_shutdown(self):
        return self.shutdown

    def run(self, script):
        for line in script.splitlines():
            self.ran.append(line)
            words = shlex.split(line)
            if words[0] == 'FAIL':
                raise CommandError("FAIL ran")
            if words[0] == 'SAVE_VARIABLE':
                kv = dict(w.split('=', 1) for w in words[1:])
                self.objects['save_variables'].vars[kv['VARIABLE']] = \
                    ast.literal_eval(kv['VALUE'])
            elif words[0] in self.gcode.commands:
                self.gcode.commands[words[0]](GCmd(dict(
                    w.split('=', 1) for w in words[1:])))


class Section:
    def __init__(self, p, opts):
        self.p, self.opts = p, opts

    def get_printer(self):
        return self.p

    def getfloat(self, name, default=None, above=None):
        return float(self.opts[name]) if name in self.opts else default

    def getfloatlist(self, name, default, count=None):
        if name not in self.opts:
            return default
        return [float(v) for v in self.opts[name].split(',')]

    def get(self, name, default=None):
        return self.opts.get(name, default)

    def error(self, msg):
        return CommandError(msg)


OPTS = {'x': '274', 'y': '250', 'offset_y': '-2, 5', 'clear_x': '250',
        'speed': '600', 'prepare_gcode': 'PREPARE',
        'done_gcode': 'LEAVE'}


class Setup:
    def __init__(self, p, answers):
        self.p, self.answers = p, list(answers)
        self.asked, self.results, self.done = [], [], None
        self.aborted = False

    def register_step(self, name, label, handler, **kw):
        self.name, self.kw, self.step = name, kw, handler
        return True

    def run_gcode(self, script):
        # As the wizard: stops on Abort
        if self.aborted:
            raise CommandError("Abort")
        self.p.run(script)

    def _gcode_raw(self, script):
        self.p.run(script)

    def status(self, message=None, progress=None, action=None):
        pass

    def home(self):
        self.p.ran.append("G28")

    def ask(self, title, text, buttons, prompt=None):
        if not self.answers:
            self.aborted = True
            raise CommandError("Abort")
        ans = self.answers.pop(0)
        assert ans in [b[1] for b in buttons], (ans, buttons)
        self.asked.append(text)
        return ans

    def result(self, text):
        self.results.append(text)

    def step_done(self, message=None):
        self.done = message


def make(saved=None, opts=None, answers=()):
    p = Printer(saved)
    o = dict(OPTS)
    o.update(opts or {})
    s = Setup(p, answers)
    p.objects['kiln_setup'] = s
    mod = pb.load_config(Section(p, o))
    for cb in p.handlers.get("klippy:connect", []):
        cb()
    return p, mod, s


def step(p, s):
    try:
        s.step({})
        return None
    except CommandError as e:
        return str(e)


# --- TRASH_OFFSET ---------------------------------------------------------
p, mod, s = make()
p.run("TRASH_OFFSET X=1 Y=2")
check("TRASH_OFFSET X= Y=: set and saved",
      (mod.dx, mod.dy) == (1., 2.)
      and p.objects['save_variables'].vars['trash_offset']
      == {'x': 1., 'y': 2.})
p.run("TRASH_OFFSET X=3 Y=1 SAVE=0")
check("TRASH_OFFSET SAVE=0: set for the session, not saved",
      (mod.dx, mod.dy) == (3., 1.)
      and p.objects['save_variables'].vars['trash_offset']
      == {'x': 1., 'y': 2.})
try:
    p.run("TRASH_OFFSET Y=-3")
    err = None
except CommandError as e:
    err = str(e)
check("TRASH_OFFSET below the C5's Y range (-2): refused",
      err and "Y -2 to 5" in err and mod.dy == 1.)

# --- The wizard step ------------------------------------------------------
p, mod, s = make()
check("registered as purge_spot after the bed mesh",
      s.name == 'purge_spot' and s.kw.get('after') == 'mesh')
err = step(p, s)
check("needs an answer: no answers is an abort", err is not None)

p, mod, s = make(saved={'trash_offset': {'x': 1., 'y': 0.}},
                 answers=["ok"])
err = step(p, s)
check("right first time: prepared, to the spot, saved as it was, out (%s)"
      % (err,), err is None and p.ran[0] == "PREPARE"
      and "TRASH_OFFSET MOVE=1 SAVE=0" in p.ran and p.ran[-1] == "LEAVE"
      and p.objects['save_variables'].vars['trash_offset']
      == {'x': 1., 'y': 0.} and "X275.0 Y250.0" in s.results[0])

p, mod, s = make(answers=["xp", "xp", "step", "ym", "ok"])
err = step(p, s)
check("X+ twice (1 mm), 0.2 mm steps, Y- once: offset +2 / -0.2 saved (%s)"
      % (err,), err is None and (mod.dx, mod.dy) == (2., -.2)
      and p.objects['save_variables'].vars['trash_offset']
      == {'x': 2., 'y': -.2}
      and p.moves[-1] == (276., 249.8))

p, mod, s = make(answers=["ym", "ym", "ym", "ok"])
err = step(p, s)
check("Y- past the range stops at -2 and says why (%s)" % (err,),
      err is None and mod.dy == -2.
      and "as far as it goes" in s.asked[-1][1])

p, mod, s = make(saved={'trash_offset': {'x': 1., 'y': 1.}},
                 answers=["xp", "yp"])
err = step(p, s)
check("Abort after jogging: the spot as it was, nothing saved (%s)" % (err,),
      err is not None and (mod.dx, mod.dy) == (1., 1.)
      and p.objects['save_variables'].vars['trash_offset']
      == {'x': 1., 'y': 1.} and p.ran.count("LEAVE") == 1
      and p.ran[-1] == "LEAVE")

p, mod, s = make(saved={'trash_offset': {'x': 4., 'y': 3.}},
                 answers=["reset", "ok"])
err = step(p, s)
check("Factory spot: offset 0, saved (%s)" % (err,),
      err is None and (mod.dx, mod.dy) == (0., 0.)
      and p.objects['save_variables'].vars['trash_offset'] == {})

p, mod, s = make(opts={'prepare_gcode': ''}, answers=["ok"])
err = step(p, s)
check("no prepare_gcode: homes", err is None and p.ran[0] == "G28")

p, mod, s = make(answers=["xp", "ok"])
err = step(p, s)
check("Accept: done_gcode once (%s)" % (err,),
      err is None and p.ran.count("LEAVE") == 1)

p, mod, s = make(opts={'prepare_gcode': 'FAIL'}, answers=["ok"])
err = step(p, s)
check("an error before any move: no done_gcode (%s)" % (err,),
      err == "FAIL ran" and "LEAVE" not in p.ran)

p, mod, s = make(answers=["step"])
ask = s.ask


def ask_unhomed(*a, **kw):
    p.objects['toolhead'].homed = 'z'     # motors off while it waited
    return ask(*a, **kw)


s.ask = ask_unhomed
err = step(p, s)
check("Abort with X/Y not homed: no done_gcode (%s)" % (err,),
      err == "Abort" and "LEAVE" not in p.ran)

p, mod, s = make(answers=["xp"])
p.shutdown = True
err = step(p, s)
check("Abort after a shutdown: no done_gcode (%s)" % (err,),
      err == "Abort" and "LEAVE" not in p.ran)

p, mod, s = make(opts={'done_gcode': 'FAIL'}, answers=["xp"])
err = step(p, s)
check("done_gcode failing on Abort: the Abort is what is raised (%s)"
      % (err,), err == "Abort" and p.ran.count("FAIL") == 1
      and (mod.dx, mod.dy) == (0., 0.))

# Jogging out at X past clear_x moves out along X before Y
p, mod, s = make(answers=["yp", "ok"])
p.objects['toolhead'].pos = [274., 250., 10., 0.]
err = step(p, s)
check("a Y jog at the spot goes out to clear_x, along Y, back in (%s)"
      % (p.moves,), err is None and p.moves[-3:] == [
          (250., 250.), (250., 251.), (274., 251.)])

print("all passed" if not FAILED else "%d failed" % (len(FAILED),))
sys.exit(1 if FAILED else 0)
