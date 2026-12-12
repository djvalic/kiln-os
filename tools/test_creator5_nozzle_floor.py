#!/usr/bin/env python3
"""creator5_nozzle_floor (klipper/creator5/extras/creator5_nozzle_floor.py),
with a stand-in printer: each tool's drop below the probe pin (config,
unit.cfg, or the default), and the move check: with a tool on the carriage
and Z homed, no move ends below that tool's drop.

usage: python3 tools/test_creator5_nozzle_floor.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_nozzle_floor as nf  # noqa: E402

fails = 0
sentinel = object()


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
    pass


class MoveError(Exception):
    pass


class Section:
    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def error(self, msg):
        return ConfigError(msg)

    def get(self, option, default=sentinel):
        if option in self.options:
            return str(self.options[option])
        if default is sentinel:
            raise ConfigError("missing %s" % option)
        return default

    def getfloat(self, option, default=sentinel, minval=None, maxval=None,
                 above=None):
        v = float(self.get(option, default))
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)
                or (above is not None and v <= above)):
            raise ConfigError("%s out of range" % option)
        return v


class GCode:
    def __init__(self):
        self.commands, self.said = {}, []

    def register_command(self, cmd, func, desc=None):
        self.commands[cmd] = func


class GCmd:
    def __init__(self, gcode):
        self.gcode = gcode

    def respond_info(self, msg):
        self.gcode.said.append(msg)


class Button:
    def __init__(self):
        self.pressed = False

    def get_status(self, eventtime=None):
        return {'state': 'PRESSED' if self.pressed else 'RELEASED'}


class Move:
    def __init__(self, start, end):
        self.start_pos, self.end_pos = tuple(start), tuple(end)
        self.axes_d = [e - s for s, e in zip(start, end)]

    def move_error(self, msg="Move out of range"):
        return MoveError("%s: %.3f %.3f %.3f" % ((msg,) + self.end_pos[:3]))


class Kin:
    """Cartesian limits; its own check refuses nothing here, and counts"""
    def __init__(self):
        self.limits = [(0., 300.), (0., 255.), (-2., 262.)]
        self.checked = 0

    def check_move(self, move):
        self.checked += 1


class Toolhead:
    def __init__(self):
        self.kin = Kin()

    def get_kinematics(self):
        return self.kin


class Macro:
    def __init__(self, variables):
        self.variables = variables

    def get_status(self, eventtime):
        return dict(self.variables)


class CommandError(Exception):
    pass


class Printer:
    command_error = CommandError

    def __init__(self, unit=None):
        self.gcode = GCode()
        self.toolhead = Toolhead()
        self.handlers = {}
        self.objects = {'gcode': self.gcode, 'toolhead': self.toolhead}
        for n in range(4):
            self.objects['gcode_button grip_t%d' % (n,)] = Button()
        if unit is not None:
            self.objects['gcode_macro _KILN_UNIT'] = Macro(unit)

    def lookup_object(self, name, default=sentinel):
        if name in self.objects:
            return self.objects[name]
        if default is sentinel:
            raise KeyError(name)
        return default

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def config_error(self, msg):
        return ConfigError(msg)

    def start(self):
        for event in ("klippy:connect", "klippy:ready"):
            for cb in self.handlers.get(event, []):
                cb()

    def grip(self, n, pressed=True):
        self.objects['gcode_button grip_t%d' % (n,)].pressed = pressed


# unit.cfg's variables, in the range of stock's tool calibration on the
# tested unit (docs/creator5/tool-alignment.md: nozzles at the bowl 1.03 to
# 1.24; the pin, station_z, -1.808)
UNIT = {'t0_z': 1.035, 't1_z': 1.126, 't2_z': 1.176, 't3_z': 1.021,
        'station_z': -1.808}


def make(options=None, unit=UNIT):
    p = Printer(unit)
    mod = nf.load_config(Section(p, dict(options or {})))
    p.start()
    return p, mod


def try_move(p, z_from, z_to):
    kin = p.toolhead.kin
    before = kin.checked
    try:
        kin.check_move(Move((100., 100., z_from), (110., 100., z_to)))
    except MoveError as e:
        return str(e)
    return None if kin.checked == before + 1 else "base check skipped"


# --- The drops ---------------------------------------------------------
p, mod = make()
check("drops from unit.cfg: tool Z minus the pin's",
      [round(d, 3) for d in mod.drops] == [2.843, 2.934, 2.984, 2.829]
      and mod.sources == ['unit'] * 4)
p, mod = make(unit=None)
check("no unit macro: every drop is the default (5)",
      mod.drops == [5.] * 4 and mod.sources == ['default'] * 4)
p, mod = make(unit=dict((k, 0.) for k in UNIT))
check("unit.cfg's image defaults (all 0): out of range, the default",
      mod.drops == [5.] * 4 and mod.sources == ['default'] * 4)
bad = dict(UNIT, t2_z=4.)
p, mod = make(unit=bad)
check("a drop above max_drop (5.808): that tool gets the default",
      mod.drops[2] == 5. and mod.sources[2] == 'default'
      and mod.sources[0] == 'unit')
p, mod = make({'nozzle_drop': '3, 3.1, 3.2, 3.3'})
check("nozzle_drop in the config wins",
      mod.drops == [3., 3.1, 3.2, 3.3] and mod.sources == ['config'] * 4)
for name, opts in (("nozzle_drop: three values", {'nozzle_drop': '1,2,3'}),
                   ("nozzle_drop: not numbers", {'nozzle_drop': 'a,b,c,d'}),
                   ("nozzle_drop: below min_drop",
                    {'nozzle_drop': '0.2, 3, 3, 3'}),
                   ("default_drop above max_drop", {'default_drop': 6})):
    try:
        make(opts)
        check("config error: " + name, False)
    except ConfigError:
        check("config error: " + name, True)

# --- The floor ---------------------------------------------------------
p, mod = make()
check("carriage empty: no floor", mod.floor() is None
      and mod.get_status()['active'] is False)
p.grip(1)
check("T1 on the carriage: its drop is the floor",
      abs(mod.floor() - 2.934) < 1e-9 and mod.get_status()['active'])
p.grip(3)
check("two grips pressed: the larger drop",
      abs(mod.floor() - 2.934) < 1e-9)

# --- The move check ----------------------------------------------------
p, mod = make()
check("carriage empty: Z -1 passes (the configured limits apply)",
      try_move(p, 5., -1.) is None)
p.grip(0)
said = try_move(p, 5., 2.)
check("T0 on: a move ending at Z 2 (below 2.843) is refused",
      said is not None and said.startswith("Move out of range: Z 2.000"))
check("T0 on: a move ending at Z 2.9 passes", try_move(p, 5., 2.9) is None)
check("T0 on: exactly at the floor passes",
      try_move(p, 5., mod.drops[0]) is None)
said = try_move(p, 1., 1.)
check("T0 on, the bed already too high (Z 1): an X/Y-only move is refused",
      said is not None)
check("T0 on, a move down out of it (Z 1 -> 4) passes",
      try_move(p, 1., 4.) is None)
p.toolhead.kin.limits[2] = (1., -1.)
check("Z unhomed: no floor check (Z means nothing yet)",
      try_move(p, 0., 0.) is None)

# --- The bowl's zone (tool alignment) ------------------------------------
def zmove(p, start, end):
    try:
        p.toolhead.kin.check_move(Move(start, end))
    except MoveError as e:
        return str(e)
    return None


p, mod = make()
p.grip(0)
with mod.bowl_zone(15., 213., 10., -3.5):
    check("zone: the Z minimum lowered to -3.5",
          p.toolhead.kin.limits[2] == (-3.5, 262.))
    check("zone, T0 on: a Z touch at the bowl down to 1.0 passes",
          zmove(p, (15., 213., 6.), (15., 213., 1.)) is None)
    check("zone, T0 on: a rim touch inside the zone passes",
          zmove(p, (15., 213., 1.6), (24., 213., 1.6)) is None)
    check("zone: the status says so", mod.get_status()['bowl_zone'])
    said = zmove(p, (15., 213., 6.), (40., 213., 1.))
    check("zone, T0 on: a move ending outside it keeps the floor",
          said is not None and "floor" in said)
    said = zmove(p, (40., 213., 6.), (15., 213., 1.))
    check("zone, T0 on: a move starting outside it keeps the floor",
          said is not None and "floor" in said)
    p.grip(0, False)
    check("zone, carriage empty: the pin down to -3 in it passes",
          zmove(p, (15., 214., 6.), (15., 214., -3.)) is None)
    said = zmove(p, (28., 100., 6.), (28., 100., -2.5))
    check("zone, carriage empty: below -2 away from the bowl is refused",
          said is not None and "away from the bowl" in said)
    try:
        with mod.bowl_zone(15., 213., 10., -3.5):
            pass
        check("zone: a second one at once is refused", False)
    except CommandError:
        check("zone: a second one at once is refused", True)
check("zone closed: the Z minimum back, the floor back",
      p.toolhead.kin.limits[2] == (-2., 262.) and mod.zone is None
      and not mod.get_status()['bowl_zone'])
try:
    with mod.bowl_zone(15., 213., 10., -3.5):
        raise ValueError("a touch failed")
except ValueError:
    pass
check("zone closed after an error too", mod.zone is None
      and p.toolhead.kin.limits[2] == (-2., 262.))
with mod.bowl_zone(15., 213., 10., -3.5):
    p.toolhead.kin.limits[2] = (1., -1.)   # motors off mid-measurement
check("zone: Z unhomed meanwhile stays unhomed",
      p.toolhead.kin.limits[2] == (1., -1.))
try:
    with mod.bowl_zone(15., 213., 10., -3.5):
        pass
    check("zone: refused with Z unhomed", False)
except CommandError:
    check("zone: refused with Z unhomed", True)

# --- Drops from tool alignment, and the tool offsets ------------------
class SaveVariables:
    def __init__(self, variables):
        self.variables = variables

    def get_status(self, eventtime):
        return {'variables': dict(self.variables)}


# Kiln's bowl runs on our unit (docs/creator5/tool-alignment.md, 2026-12-11)
ALIGN = {'tool_align_probe': [-12.4186, -0.3225, 2.945],
         'tool_align_t1': [-0.055, 0.074, 0.1688],
         'tool_align_t2': [-0.1434, -0.096, 0.2],
         'tool_align_t3': [-0.1342, -0.2752, 0.05]}


def make_saved(variables, unit=UNIT):
    p = Printer(unit)
    p.objects['save_variables'] = SaveVariables(variables)
    mod = nf.load_config(Section(p, {}))
    p.start()
    return p, mod


p, mod = make_saved(ALIGN)
check("tool alignment first: drops T0's 2.945 plus each tool's Z from T0"
      " (%s)" % (mod.drops,),
      [round(d, 4) for d in mod.drops] == [2.945, 3.1138, 3.145, 2.995]
      and mod.sources == ['tool_align'] * 4)
off = mod.tool_offset(3)
check("tool_offset T3: X/Y from tool alignment, Z its drop (%s)" % (off,),
      off is not None and [round(v, 4) for v in off]
      == [-0.1342, -0.2752, 2.995])
check("tool_offset T0: X/Y 0, Z its drop",
      mod.tool_offset(0) == (0., 0., 2.945))
p, mod = make_saved({'tool_align_probe': [-12.4, -0.3]})
check("tool_align_probe without T0's drop (an old save): unit.cfg's drops",
      mod.sources == ['unit'] * 4)
check("... and tool_offset X/Y 0 without tool_align_t<n>",
      mod.tool_offset(2) == (0., 0., mod.drops[2]))
p, mod = make_saved({'tool_align_probe': [-12.4, -0.3, 2.945],
                     'tool_align_t2': [0., 0., 9.]})
check("a drop out of range from tool alignment: the next source (%s)"
      % (mod.sources,),
      mod.sources == ['tool_align', 'unit', 'unit', 'unit'])
p, mod = make_saved({}, unit={})
check("no measured drop: default_drop, and no tool offset",
      mod.sources == ['default'] * 4 and mod.tool_offset(1) is None)
p, mod = make_saved(ALIGN)
p.objects['save_variables'].variables['tool_align_t1'] = [0.1, 0.2, 0.3]
check("tool_offset reads the variables at the time (a TOOL_ALIGN_SAVE"
      " since start)", [round(v, 4) for v in mod.tool_offset(1)]
      == [0.1, 0.2, 3.245])

# --- NOZZLE_FLOOR ------------------------------------------------------
p, mod = make()
p.grip(2)
p.gcode.commands['NOZZLE_FLOOR'](GCmd(p.gcode))
out = p.gcode.said[-1]
check("NOZZLE_FLOOR: the drops and the floor now",
      "T2: drop 2.984 mm (unit)" in out and "floor now: Z 2.984" in out)

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
