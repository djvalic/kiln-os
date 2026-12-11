#!/usr/bin/env python3
"""purge_box (klipper/creator5/extras/purge_box.py), the purge spot with a
saved offset, on a stand-in printer: the options; the saved offset read at
connect (and ignored out of range); TRASH_OFFSET X/Y, DX/DY, RESET and the
range check; saving only on a change; MOVE=1 refused without the homed
axes, the move order with clear_x and z; and the Creator 5 config.

usage: python3 tools/test_purge_box.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import purge_box as pb  # noqa: E402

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
    def __init__(self, printer, options):
        self.printer, self.options = printer, options
        self.error = ConfigError

    def get_printer(self):
        return self.printer

    def get(self, option, default=sentinel):
        if option in self.options:
            return self.options[option]
        if default is sentinel:
            raise ConfigError(option)
        return default

    def getfloat(self, option, default=sentinel, above=None):
        v = self.get(option, default)
        if v is None:
            return None
        v = float(v)
        if above is not None and v <= above:
            raise ConfigError("%s out of range" % (option,))
        return v

    def getfloatlist(self, option, default=sentinel, count=None):
        v = self.get(option, default)
        if isinstance(v, str):
            v = [float(p) for p in v.split(',')]
        if count is not None and len(v) != count:
            raise ConfigError("%s needs %d values" % (option, count))
        return tuple(v)


class SaveVariables:
    def __init__(self, variables):
        self.variables = dict(variables)
        self.saves = []

    def get_status(self, eventtime):
        return {'variables': self.variables}


class Gcode:
    def __init__(self, sv):
        self.sv, self.commands = sv, {}

    def register_command(self, name, fn, desc=None):
        self.commands[name] = fn

    def run_script_from_command(self, script):
        # SAVE_VARIABLE VARIABLE=<name> VALUE="<literal>"
        head, value = script.split(' VALUE=', 1)
        name = head.split('VARIABLE=')[1]
        self.sv.saves.append((name, value.strip('"')))
        self.sv.variables[name] = ast.literal_eval(value.strip('"'))


class Toolhead:
    def __init__(self, homed, pos):
        self.homed, self.pos, self.moves = homed, list(pos), []

    def get_status(self, eventtime):
        return {'homed_axes': self.homed}

    def get_position(self):
        return list(self.pos)

    def manual_move(self, coord, speed):
        for i, c in enumerate(coord):
            if c is not None:
                self.pos[i] = c
        self.moves.append(tuple(coord))

    def wait_moves(self):
        pass


class Reactor:
    def monotonic(self):
        return 1.


class Printer:
    def __init__(self, variables, homed='xy', pos=(100., 100., 0.)):
        self.sv = SaveVariables(variables)
        self.gcode = Gcode(self.sv)
        self.toolhead = Toolhead(homed, pos)
        self.handlers = {}

    def get_reactor(self):
        return Reactor()

    def load_object(self, config, name):
        return self.lookup_object(name)

    def lookup_object(self, name, default=sentinel):
        return {'save_variables': self.sv, 'gcode': self.gcode,
                'toolhead': self.toolhead}[name]

    def register_event_handler(self, event, cb):
        self.handlers[event] = cb


class Gcmd:
    def __init__(self, params):
        self.params, self.lines = params, []

    def error(self, msg):
        return CommandError(msg)

    def get_float(self, name, default):
        return float(self.params[name]) if name in self.params else default

    def get_int(self, name, default):
        return int(self.params[name]) if name in self.params else default

    def respond_info(self, msg):
        self.lines.append(msg)


def setup(options=None, variables=None, **kw):
    printer = Printer(variables or {}, **kw)
    opts = {'x': '274', 'y': '250'}
    opts.update(options or {})
    box = pb.load_config(Section(printer, opts))
    printer.handlers["klippy:connect"]()
    return printer, box


def run(box, **params):
    g = Gcmd({k: str(v) for k, v in params.items()})
    box.cmd_TRASH_OFFSET(g)
    return g


def raises(fn):
    try:
        fn()
    except (CommandError, ConfigError) as e:
        return str(e)
    return None


# Options
p, box = setup()
s = box.get_status(0)
check("factory spot with no saved offset", (s['x'], s['y']) == (274., 250.))
check("default ranges +-10", s['offset_x'] == [-10., 10.]
      and s['offset_y'] == [-10., 10.])
check("TRASH_OFFSET registered", 'TRASH_OFFSET' in p.gcode.commands)
check("x is required", raises(lambda: pb.load_config(
    Section(Printer({}), {'y': '1'}))) is not None)
check("a range without 0 refused", raises(
    lambda: setup({'offset_x': '1, 5'})) is not None)
check("homed_axes letters checked", raises(
    lambda: setup({'homed_axes': 'xq'})) is not None)

# Saved offset at connect
p, box = setup(variables={'trash_offset': {'x': 2.5, 'y': -3.}})
check("saved offset used", (box.dx, box.dy) == (2.5, -3.)
      and box.position() == (276.5, 247.))
p, box = setup(variables={'trash_offset': {'x': 40., 'y': 0.}})
check("saved offset out of range ignored", box.position() == (274., 250.))
p, box = setup(variables={'trash_offset': 'junk'})
check("a saved value that isn't a dict ignored", box.position() == (274., 250.))
p, box = setup(variables={'trash_offset': {'x': 'a'}})
check("a saved value that isn't a number ignored",
      box.position() == (274., 250.))

# TRASH_OFFSET
p, box = setup()
g = run(box, DX=1)
check("DX steps and saves", box.position() == (275., 250.)
      and p.sv.variables['trash_offset'] == {'x': 1., 'y': 0.})
check("reply names the spot", "X275.00 Y250.00" in g.lines[0])
run(box, DY=-2)
check("DY adds to the kept X", p.sv.variables['trash_offset'] ==
      {'x': 1., 'y': -2.})
run(box, X=-4, Y=3)
check("X/Y absolute", box.position() == (270., 253.))
n = len(p.sv.saves)
run(box)
check("no change, no save", len(p.sv.saves) == n)
err = raises(lambda: run(box, X=11))
check("out of range refused", err is not None and "-10 to 10" in err)
check("refused keeps the offset", box.position() == (270., 253.))
run(box, RESET=1)
check("RESET back to the factory spot, saved as {}",
      box.position() == (274., 250.) and p.sv.variables['trash_offset'] == {})
run(box, DX=0.1234)
check("offset rounded to 3 places", box.dx == 0.123)

# MOVE=1
p, box = setup(homed='')
err = raises(lambda: run(box, DX=1, MOVE=1))
check("MOVE refused when not homed", err is not None and "X and Y" in err)
check("refused MOVE changes nothing", box.position() == (274., 250.)
      and not p.sv.saves and not p.toolhead.moves)
p, box = setup()
run(box, MOVE=1)
check("no clear_x: X and Y together", p.toolhead.moves == [(274., 250., None)])
p, box = setup({'clear_x': '250'}, pos=(297., 105., 0.))
run(box, MOVE=1)
check("clear_x: out to clear_x, then Y, then X", p.toolhead.moves == [
    (250., None, None), (None, 250., None), (274., None, None)])
p, box = setup({'clear_x': '250'}, pos=(100., 100., 0.))
run(box, MOVE=1)
check("clear_x: already in front, Y then X", p.toolhead.moves == [
    (None, 250., None), (274., None, None)])
p, box = setup({'z': '10'}, homed='xy')
run(box, MOVE=1)
check("z left alone when Z isn't homed", p.toolhead.moves == [
    (274., 250., None)])
p, box = setup({'z': '10'}, homed='xyz')
run(box, MOVE=1)
check("z first when Z is homed", p.toolhead.moves == [
    (None, None, 10.), (274., 250., None)])

# The Creator 5 config
cfg = open(os.path.join(ROOT, "klipper", "creator5", "creator5.cfg")).read()
check("creator5.cfg has [purge_box]", "\n[purge_box]\n" in cfg)
check("creator5.cfg has [save_variables]", "\n[save_variables]\n" in cfg)
sec = cfg.split("\n[purge_box]\n", 1)[-1].split("\n[", 1)[0]
check("Creator 5 spot X 274 Y 250, clear_x 250",
      "\nx: 274" in "\n" + sec and "\ny: 250" in sec
      and "\nclear_x: 250" in sec)

print("%d failed" % (fails,) if fails else "all passed")
sys.exit(1 if fails else 0)
