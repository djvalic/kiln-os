#!/usr/bin/env python3
"""creator5_toolchange (klipper/creator5/extras/creator5_toolchange.py), the
Creator 5 tool change, with a stand-in printer: the toolchanger and tool
T<n> status fields read off the dock and grip switches, every refusal (and
that nothing moves or runs when refused), the dock positions (this
section's, or unit.cfg's imported from stock), the dry-run plans in stock's
observed order, a run on the stand-in (no motor anywhere; the switches
follow the carriage as they did on stock), T0-T3 and the draft config in
toolchanger.cfg.

usage: python3 tools/test_creator5_toolchange.py
"""
import configparser
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_toolchange as tc  # noqa: E402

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
        if isinstance(v, str):
            return v.lower() in ('1', 'true', 'yes')
        return bool(v)

    def getfloat(self, option, default=sentinel, minval=None, maxval=None,
                 above=None):
        v = self.get(option, default)
        if v is None:
            return None
        v = float(v)
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)
                or (above is not None and v <= above)):
            raise ConfigError("%s out of range" % (option,))
        return v


class Reactor:
    NOW = 0.
    NEVER = 9999999999999999.

    def __init__(self):
        self.now = 100.
        self.timers = []

    def monotonic(self):
        return self.now

    def register_timer(self, callback, waketime):
        self.timers.append(callback)
        return callback

    def pause(self, waketime):
        self.now = max(self.now, waketime)
        return self.now


class GCode:
    error = CommandError

    def __init__(self, printer):
        self.printer = printer
        self.commands, self.ran, self.said = {}, [], []
        self.hook = None

    def register_command(self, cmd, func, desc=None):
        self.commands[cmd] = func

    def run_script_from_command(self, line):
        self.ran.append(line)
        if self.hook:
            self.hook(line)

    def respond_info(self, msg, log=True):
        self.said.append(msg)


class GCmd:
    error = CommandError

    def __init__(self, gcode, **params):
        self.gcode, self.params = gcode, params

    def get(self, name, default=sentinel):
        if name in self.params:
            return self.params[name]
        if default is sentinel:
            raise CommandError("missing %s" % (name,))
        return default

    def get_float(self, name, default=sentinel):
        return float(self.get(name, default))

    def get_int(self, name, default=sentinel):
        return int(self.get(name, default))

    def respond_info(self, msg, log=True):
        self.gcode.said.append(msg)


class Coord(tuple):
    pass


class Toolhead:
    """Records what would move; nothing here drives anything."""
    def __init__(self):
        self.homed = 'xyz'
        self.pos = [150., 100., 20., 0.]
        self.moves, self.waits = [], 0

    def get_status(self, eventtime):
        return {'homed_axes': self.homed,
                'axis_maximum': Coord((305., 255., 260., 0.))}

    def get_position(self):
        return list(self.pos)

    def manual_move(self, coord, speed):
        self.moves.append((tuple(coord), speed))
        for i, v in enumerate(coord):
            if v is not None:
                self.pos[i] = v

    def wait_moves(self):
        self.waits += 1


class GCodeMove:
    def __init__(self):
        self.resets = 0

    def reset_last_position(self):
        self.resets += 1


class Button:
    def __init__(self, pressed=False):
        self.pressed = pressed

    def get_status(self, eventtime):
        return {'state': 'PRESSED' if self.pressed else 'RELEASED'}


class Heater:
    def __init__(self):
        self.temperature, self.target = 25., 0.

    def get_status(self, eventtime):
        return {'temperature': self.temperature, 'target': self.target}


class Extruder:
    def __init__(self):
        self.heater = Heater()

    def get_heater(self):
        return self.heater


class RunoutHelper:
    def __init__(self):
        self.sensor_enabled = True


class MotionSensor:
    resets = 0

    def _update_filament_runout_pos(self, eventtime=None):
        self.resets += 1

    def __init__(self):
        self.runout_helper = RunoutHelper()


class Floor:
    """[creator5_nozzle_floor]: each tool's drop below the probe pin"""
    def __init__(self):
        self.drops = [2.9, 3.0, 2.8, 3.1]

        self.offsets = [(0., 0., 2.9), (0.1, -0.2, 3.0),
                        (-0.3, 0.05, 2.8), (0.25, 0.15, 3.1)]

    def floor_for(self, n):
        return self.drops[n]

    def tool_offset(self, n):
        return self.offsets[n]


class Printer:
    def __init__(self, grip=True):
        self.reactor = Reactor()
        self.gcode = GCode(self)
        self.toolhead = Toolhead()
        self.handlers = {}
        self.objects = {'gcode': self.gcode, 'toolhead': self.toolhead,
                        'gcode_move': GCodeMove(),
                        'creator5_nozzle_floor': Floor()}
        for n in range(4):
            self.objects['gcode_button dock_t%d' % (n,)] = Button(True)
            self.objects['gcode_button grip_t%d' % (n,)] = Button(False)
        for name in ('extruder', 'extruder1', 'extruder2', 'extruder3'):
            self.objects[name] = Extruder()
        for n in range(4):
            self.objects['filament_motion_sensor motion_t%d' % (n,)] = (
                MotionSensor())
        if grip:
            self.objects['manual_stepper gear_stepper'] = object()
            self.objects['output_pin grip_motor_vref'] = object()

    def get_reactor(self):
        return self.reactor

    def lookup_object(self, name, default=sentinel):
        if name in self.objects:
            return self.objects[name]
        if default is sentinel:
            raise KeyError(name)
        return default

    def add_object(self, name, obj):
        if name in self.objects:
            raise ConfigError("Printer object '%s' already created" % name)
        self.objects[name] = obj

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def config_error(self, msg):
        return ConfigError(msg)

    def connect(self):
        for cb in self.handlers.get("klippy:connect", []):
            cb()

    # The switches of tool n (0-3)
    def set_tool(self, n, dock, grip):
        self.objects['gcode_button dock_t%d' % (n,)].pressed = dock
        self.objects['gcode_button grip_t%d' % (n,)].pressed = grip

    def heater(self, name):
        return self.objects[name].heater


# The docks as measured on a Creator 5 Pro with stock driving (2026-12-09;
# stock's extruder.json, rounded as ad5x-unit-cfg writes them)
DOCK_X = [297.3943, 296.9713, 296.9082, 297.3249]
DOCK_Y = [55.6661, 105.36, 155.4572, 205.1493]
GEOMETRY = {'dock_x': ", ".join(map(str, DOCK_X)),
            'dock_y': ", ".join(map(str, DOCK_Y))}


class Macro:
    """[gcode_macro _KILN_UNIT]: its status is its variables"""
    def __init__(self, variables):
        self.variables = variables

    def get_status(self, eventtime):
        return dict(self.variables)


def unit_docks(xs=DOCK_X, ys=DOCK_Y):
    v = {'z_offset': 0.0, 't0_x': 0.0}
    for n in range(4):
        v['dock_x_t%d' % n], v['dock_y_t%d' % n] = xs[n], ys[n]
    return Macro(v)


def make(options=None, geometry=True, grip=True, connect=True, unit=None):
    p = Printer(grip=grip)
    if unit is not None:
        p.objects['gcode_macro _KILN_UNIT'] = unit
    opts = dict(GEOMETRY) if geometry else {}
    opts.update(options or {})
    mod = tc.load_config(Section(p, opts))
    if connect:
        p.connect()
    return p, mod


def run(p, cmd, **params):
    """Run a command; its error text, or None."""
    try:
        p.gcode.commands[cmd](GCmd(p.gcode, **params))
    except CommandError as e:
        return str(e)
    return None


def nothing_moved(p):
    return not p.toolhead.moves and not p.gcode.ran


def status(p, name):
    return p.objects[name].get_status(p.reactor.monotonic())


# --- Status fields --------------------------------------------------------
p, mod = make({'enable': True})
st = status(p, 'toolchanger')
check("toolchanger has HelixScreen's fields",
      set(st) >= {'status', 'tool_number', 'tool_numbers', 'tool_names'})
check("all docked: ready, tool_number -1, T0-T3",
      st['status'] == 'ready' and st['tool_number'] == -1
      and st['tool_numbers'] == [0, 1, 2, 3]
      and st['tool_names'] == ['T0', 'T1', 'T2', 'T3'])
t0 = status(p, 'tool T0')
check("tool T0 has HelixScreen's fields",
      set(t0) >= {'active', 'mounted', 'detect_state', 'extruder', 'fan'})
check("tool T0..T3 name their extruder and the part fan",
      [status(p, 'tool T%d' % n)['extruder'] for n in range(4)]
      == ['extruder', 'extruder1', 'extruder2', 'extruder3']
      and t0['fan'] == 'fan')
check("no per-tool offsets published (none measured yet)",
      not any(k.startswith('gcode_') for k in t0))
p.set_tool(2, False, True)
check("T2 gripped, out of its dock: tool_number 2",
      status(p, 'toolchanger')['tool_number'] == 2)
t2 = status(p, 'tool T2')
check("tool T2 mounted, active, present",
      t2['mounted'] and t2['active'] and t2['detect_state'] == 'present'
      and t2['dock_state'] == 'carriage')
check("tool T0 not mounted, absent, docked",
      not status(p, 'tool T0')['mounted']
      and status(p, 'tool T0')['detect_state'] == 'absent'
      and status(p, 'tool T0')['dock_state'] == 'docked')
p.set_tool(1, True, True)
check("a tool docked and gripped: -2",
      status(p, 'toolchanger')['tool_number'] == -2)
p.set_tool(1, False, True)
check("two tools on the carriage: -2",
      status(p, 'toolchanger')['tool_number'] == -2)
p.set_tool(1, False, False)
check("a tool neither docked nor gripped is away; carriage still T2",
      status(p, 'toolchanger')['tool_number'] == 2
      and status(p, 'tool T1')['dock_state'] == 'away')
own = status(p, 'creator5_toolchange') if 'creator5_toolchange' in p.objects \
    else mod.get_status(0.)
check("own object: enabled, dry_run, docks, plan",
      own['enabled'] and own['dry_run']
      and own['docks'] == ['docked', 'away', 'carriage', 'docked']
      and own['last_plan'] == [])

# --- Kiln's tool changer interface (kiln_tools reads `toolchanger`) -------
p, mod = make()
view = p.objects['toolchanger']
for n in range(4):
    p.set_tool(n, True, False)
check("interface: all docked, mounted -1", view.mounted() == -1)
p.set_tool(2, False, True)
check("interface: T2 on the carriage, the rest docked: 2",
      view.mounted() == 2 and mod.mounted() == 2)
p.set_tool(0, False, False)
check("interface: T2 on, T0 away: -2 (tool_number still says 2)",
      view.mounted() == -2 and mod.tool_number() == 2)
p.set_tool(0, True, True)
check("interface: T0 both switches: -2", view.mounted() == -2)
check("interface: explain() names each tool's switches",
      view.explain() == "T0 both switches, T1 docked, T2 on the carriage,"
      " T3 docked")
p.set_tool(0, True, False)
p.set_tool(1, False, True)
check("interface: two on the carriage: -2", view.mounted() == -2)
p2, mod2 = make(connect=False)
check("interface: before the switches are read: -2",
      p2.objects['toolchanger'].mounted() == -2)

# --- Refusals: nothing moves, nothing runs ---------------------------------


def refused(name, options, setup, cmd, contains, **params):
    p, mod = make(options)
    setup(p)
    err = run(p, cmd, **params)
    check("refused: %s" % (name,),
          err is not None and contains in err and nothing_moved(p)
          and mod.last_plan == [])


ON = {'enable': True}
refused("enable not set (default)", {}, lambda p: None, "SELECT_TOOL",
        "enable: False", T="1")
refused("enable not set, UNSELECT_TOOL", {}, lambda p: p.set_tool(0, False,
        True), "UNSELECT_TOOL", "enable: False")
refused("enable False even with dry_run False",
        {'dry_run': False}, lambda p: None, "SELECT_TOOL", "enable", T="1")


def unhomed(p):
    p.toolhead.homed = 'xy'


refused("not homed (z missing)", ON, unhomed, "SELECT_TOOL", "z not homed",
        T="1")
refused("homed_axes: xy, nothing homed",
        {'enable': True, 'homed_axes': 'xy'},
        lambda p: setattr(p.toolhead, 'homed', ''), "SELECT_TOOL",
        "xy not homed", T="1")
refused("UNSELECT_TOOL: X/Y not homed", ON,
        lambda p: (p.set_tool(0, False, True),
                   setattr(p.toolhead, 'homed', 'z')),
        "UNSELECT_TOOL", "xy not homed")
refused("T0 -> T1 with Z unhomed (a pickup needs Z)", ON,
        lambda p: (p.set_tool(0, False, True), unhomed(p)),
        "SELECT_TOOL", "z not homed", T="1")
refused("no [creator5_nozzle_floor]", ON,
        lambda p: p.objects.pop('creator5_nozzle_floor'), "SELECT_TOOL",
        "creator5_nozzle_floor", T="1")


def hot(p):
    p.heater('extruder2').temperature = 180.


def target(p):
    p.heater('extruder1').target = 200.


p, mod = make(ON)
target(p)
err = run(p, "SELECT_TOOL", T="1")
check("a docked tool with a target set: the change runs (%s)" % (err,),
      err is None and "CHECK T1 carriage" in mod.last_plan)
refused("switches disagree", ON, lambda p: p.set_tool(3, True, True),
        "SELECT_TOOL", "disagree", T="1")
refused("target not in its dock", ON, lambda p: p.set_tool(1, False, False),
        "SELECT_TOOL", "T1 is not in its dock", T="1")
p, mod = make(ON, geometry=False)
err = run(p, "SELECT_TOOL", T="1")
check("refused: dock positions not set (none here, no unit macro)",
      err and "dock positions not set" in err and nothing_moved(p))
p, mod = make(ON, geometry=False, unit=Macro({'z_offset': 0.0}))
err = run(p, "SELECT_TOOL", T="1")
check("refused: dock positions not set (unit.cfg without imported docks)",
      err and "dock positions not set" in err and "_KILN_UNIT" in err
      and nothing_moved(p))
v = unit_docks().variables
del v['dock_y_t3']
p, mod = make(ON, geometry=False, unit=Macro(v))
err = run(p, "SELECT_TOOL", T="1")
check("refused: dock positions not set (unit.cfg with three of four)",
      err and "dock positions not set" in err and nothing_moved(p))
p, mod = make({'enable': True, 'approach_x': 290})
err = run(p, "SELECT_TOOL", T="1")
check("refused: approach_x not clear of the docks",
      err and "approach_x 290.0" in err and nothing_moved(p))
p, mod = make(ON, grip=False)
err = run(p, "SELECT_TOOL", T="1")
check("refused: no grip motor (toolchanger.cfg)",
      err and "manual_stepper gear_stepper" in err and nothing_moved(p))
p, mod = make(ON)
for bad in ("4", "-1", "x", "T9"):
    err = run(p, "SELECT_TOOL", T=bad)
    check("refused: SELECT_TOOL T=%s" % (bad,),
          err is not None and nothing_moved(p))
err = run(p, "SELECT_TOOL")
check("refused: SELECT_TOOL without T", err and "missing" in err)
p, mod = make({})
run(p, "SELECT_TOOL", T="1")
check("a refusal is in last_error",
      mod.get_status(0.)['last_error'].startswith("SELECT_TOOL T=1 refused"))

p, mod = make(ON)
hot(p)
check("a hot hotend with its heater off doesn't stop a change (dry run)",
      run(p, "SELECT_TOOL", T="1") is None and nothing_moved(p)
      and mod.last_plan)

# --- Dry run: the plans ----------------------------------------------------
RELEASE = ["SET_PIN PIN=grip_motor_vref VALUE=0.35",
           "MANUAL_STEPPER STEPPER=gear_stepper ENABLE=1 SET_POSITION=0"
           " MOVE=-0.100 SPEED=0.500 ACCEL=1.500 STOP_ON_ENDSTOP=home",
           "G4 P200",
           "SET_PIN PIN=grip_motor_vref VALUE=0.05"]
GRIP = ["SET_PIN PIN=grip_motor_vref VALUE=0.25",
        "MANUAL_STEPPER STEPPER=gear_stepper ENABLE=1 SET_POSITION=0"
        " MOVE=0.070 SPEED=0.250 ACCEL=1.500"]
SAVE = "SAVE_GCODE_STATE NAME=creator5_toolchange"
IN_DOCK = tc.IN_DOCK
BACK = ["PHASE done", "MOVE X=150.000 Y=100.000 SPEED=100.0",
        "RESTORE_GCODE_STATE NAME=creator5_toolchange MOVE=1"
        " MOVE_SPEED=10.000"]


def off(n=None):
    """The last step: the new tool's offset, zeros with no tool"""
    x, y, z = Floor().offsets[n] if n is not None else (0., 0., 0.)
    return ["SET_GCODE_OFFSET X=%.4f Y=%.4f Z=%.4f MOVE=0" % (x, y, z)]


# Stock's order, observed (docs/creator5/stock-klipper.md "Tool docks"):
# from X 250 at the dock's Y in along X to the dock, grip (dock and grip
# switch both closed), out along X to X 250 (the dock switch opens); put
# back: in (the dock switch closes), release, out (the grip switch opens)


def front(n):
    """From X <= approach_x (the stand-in's 150): one move to the lane"""
    return ["MOVE X=250.000 Y=%.3f SPEED=100.0" % DOCK_Y[n]]


def inside(n):
    return "MOVE X=%.3f Y=%.3f SPEED=20.0" % (DOCK_X[n], DOCK_Y[n])


def out(n):
    return "MOVE X=250.000 Y=%.3f SPEED=20.0" % DOCK_Y[n]


def pick(n, released=False):
    """released: right after a drop, whose release opened the grip"""
    ext = ['extruder', 'extruder1', 'extruder2', 'extruder3'][n]
    return (["PHASE picking"] + front(n) + ([] if released else RELEASE)
            + [inside(n)] + GRIP
            + ["CHECK T%d %s" % (n, IN_DOCK), out(n),
               "CHECK T%d carriage" % n,
               "ACTIVATE_EXTRUDER EXTRUDER=%s" % ext,
               "SYNC_EXTRUDER_MOTION EXTRUDER=extruder MOTION_QUEUE=%s" % ext,
               "SET_FILAMENT_SENSOR SENSOR=motion_t%d ENABLE=1" % n,
               "RESET SENSOR T%d" % n])


def drop(n):
    return (["PHASE dropping", "SET_FILAMENT_SENSOR SENSOR=motion_t%d ENABLE=0"
             % n] + front(n) + [inside(n)]
            + ["CHECK T%d %s" % (n, IN_DOCK)] + RELEASE
            + [out(n), "CHECK T%d docked" % n])


p, mod = make(ON)
err = run(p, "SELECT_TOOL", T="1")
check("dry run is the default", mod.dry_run and err is None)
check("dry run: nothing moved, nothing ran", nothing_moved(p))
check("dry run: pick T1 from an empty carriage",
      mod.last_plan == [SAVE] + pick(1) + BACK + off(1))
check("dry run: plan on the console and in status",
      "dry run, nothing moved" in p.gcode.said[-1]
      and mod.get_status(0.)['last_plan'] == mod.last_plan)
check("dry run: status stays ready",
      status(p, 'toolchanger')['status'] == 'ready')

# The bed above the new tool's floor (Z 1 against T1's drop of 3.0): down
# to the floor first, and it stays there
p, mod = make(ON)
p.toolhead.pos[2] = 1.
run(p, "SELECT_TOOL", T="1")
check("dry run: below T1's floor and travel_z: the bed down to travel_z"
      " first, back to the floor after",
      mod.last_plan == [SAVE, "MOVE Z=10.000 SPEED=20.0"] + pick(1)
      + ["PHASE done", "MOVE X=150.000 Y=100.000 SPEED=100.0",
         "MOVE Z=3.000 SPEED=10.0",
         "RESTORE_GCODE_STATE NAME=creator5_toolchange MOVE=0"] + off(1))

# No measured height for the new tool (the nozzle floor's 5 mm default):
# the offset is cleared, not guessed
p, mod = make(ON)
p.objects['creator5_nozzle_floor'].offsets[2] = None
run(p, "SELECT_TOOL", T="2")
check("dry run: a tool with no measured offset gets zeros",
      mod.last_plan[-1] == off()[0])

# Putting a tool back with Z unhomed (the recovery after a restart): X/Y
# only, no Z move anywhere
p, mod = make(ON)
p.set_tool(1, False, True)
p.toolhead.homed = 'xy'
err = run(p, "UNSELECT_TOOL")
check("dry run: UNSELECT_TOOL with Z unhomed docks T1, no Z move",
      err is None and mod.last_plan == [SAVE] + drop(1)
      + ["PHASE done", "MOVE X=150.000 Y=100.000 SPEED=100.0",
         "RESTORE_GCODE_STATE NAME=creator5_toolchange MOVE=0"] + off())

p, mod = make(ON)
p.set_tool(2, False, True)
run(p, "SELECT_TOOL", T="T0")
check("dry run: T2 -> T0 drops T2, then picks T0 (T=T0 form)",
      mod.last_plan == [SAVE] + drop(2) + pick(0, True) + BACK + off(0)
      and nothing_moved(p))

p, mod = make(ON)
p.set_tool(3, False, True)
run(p, "SELECT_TOOL", TOOL='"tool T1"')
check("dry run: klipper-toolchanger's TOOL=\"tool T1\" form",
      mod.last_plan == [SAVE] + drop(3) + pick(1, True) + BACK + off(1))

# RETURN=0: the plan ends in the docks' lane, nothing back over the plate
p, mod = make(ON)
p.set_tool(3, False, True)
run(p, "SELECT_TOOL", T="1", RETURN="0")
check("dry run: RETURN=0 stays in the lane (no move after the pick-up)",
      mod.last_plan == [SAVE] + drop(3) + pick(1, True)
      + ["PHASE done",
         "RESTORE_GCODE_STATE NAME=creator5_toolchange MOVE=0"] + off(1))

# Always straight into and out of a dock: every move with an end past
# approach_x (the docks' side) runs along X only, at that dock's Y, from or
# to the lane at approach_x
def straight_in(plan):
    import re
    at = None
    for line in plan:
        m = re.match(r"MOVE (.*) SPEED", line)
        if not m:
            continue
        v = dict((k, float(x)) for k, x in
                 (a.split("=") for a in m.group(1).split()))
        new = (v.get('X', at[0] if at else None),
               v.get('Y', at[1] if at else None))
        if at and new[0] is not None and new[1] is not None:
            past = max(at[0] or 0, new[0]) > 250.001
            if past and (new[1] != at[1] or min(at[0], new[0]) > 250.001
                         and 'Y' in v):
                return "%s from %s" % (line, at)
            if past and new[1] not in DOCK_Y and new[0] in DOCK_X:
                return "%s off a dock's Y" % (line,)
        at = new
    return None


for start in ((150., 100.), (100., 240.), (240., 10.), (290., 250.)):
    for cur, tgt in ((-1, 0), (-1, 3), (1, 2), (3, 0), (2, -1)):
        p, mod = make(ON)
        p.toolhead.pos[0], p.toolhead.pos[1] = start
        if cur >= 0:
            p.set_tool(cur, False, True)
        for back in ("1", "0"):
            if tgt >= 0:
                run(p, "SELECT_TOOL", T=str(tgt), RETURN=back)
            else:
                run(p, "UNSELECT_TOOL", RETURN=back)
            plan = [("MOVE X=%.3f Y=%.3f SPEED=0" % start)] + mod.last_plan
            why = straight_in(plan)
            check("straight into and out of the docks: from %s, T%d -> T%d,"
                  " RETURN=%s (%s)" % (start, cur, tgt, back, why),
                  why is None)

# Started in front of the docks (X past approach_x): the return stops at
# approach_x, never back in front of them
p, mod = make(ON)
p.toolhead.pos[0] = 290.
p.set_tool(3, False, True)
run(p, "UNSELECT_TOOL")
check("dry run: from X 290: X to approach_x first, then the lane",
      mod.last_plan[3:5] == ["MOVE X=250.000 SPEED=100.0",
                             "MOVE X=250.000 Y=%.3f SPEED=100.0"
                             % DOCK_Y[3]])
check("dry run: from X 290 the return stops at approach_x 250 (%s)"
      % (mod.last_plan[-4:],),
      "MOVE X=250.000 SPEED=100.0" in mod.last_plan
      and "MOVE X=290.000 SPEED=100.0" not in mod.last_plan
      and "RESTORE_GCODE_STATE NAME=creator5_toolchange MOVE=1"
      not in " ".join(mod.last_plan))

p, mod = make(ON)
p.set_tool(3, False, True)
run(p, "UNSELECT_TOOL")
check("dry run: UNSELECT_TOOL docks T3",
      mod.last_plan == [SAVE] + drop(3) + BACK + off() and nothing_moved(p))

# The imported docks: unit.cfg's [gcode_macro _KILN_UNIT] variables lift
# the refusal; the defaults stay off and a dry run
p, mod = make({}, geometry=False, unit=unit_docks())
check("unit.cfg's docks: enable still False, dry_run still True",
      not mod.enable and mod.dry_run
      and "enable: False" in (run(p, "SELECT_TOOL", T="1") or "")
      and nothing_moved(p))
p, mod = make(ON, geometry=False, unit=unit_docks())
run(p, "TOOLCHANGE_INFO")
check("unit.cfg's docks: TOOLCHANGE_INFO says a change is allowed",
      "a change now: allowed" in p.gcode.said[-1])
p.set_tool(2, False, True)
err = run(p, "SELECT_TOOL", T="1")
check("unit.cfg's docks: dry run T2 -> T1 in stock's order, nothing moved",
      err is None and mod.last_plan == [SAVE] + drop(2) + pick(1, True) + BACK + off(1)  # noqa: E501
      and nothing_moved(p))
p, mod = make(ON, unit=unit_docks([280.] * 4, [10., 20., 30., 40.]))
run(p, "SELECT_TOOL", T="1")
check("dock_x/dock_y here win over unit.cfg's",
      mod.last_plan == [SAVE] + pick(1) + BACK + off(1))
p, mod = make({'enable': True, 'approach_x': 240}, geometry=False,
              unit=unit_docks())
run(p, "SELECT_TOOL", T="0")
check("approach_x moves the lane in front of the docks",
      "MOVE X=240.000 Y=%.3f SPEED=20.0" % DOCK_Y[0] in mod.last_plan
      and "MOVE X=250.000 SPEED=100.0" not in mod.last_plan)

p, mod = make({'enable': True, 'z_hop': 5})
run(p, "SELECT_TOOL", T="2")
check("dry run: z_hop lifts first",
      mod.last_plan[1] == "MOVE Z=25.000 SPEED=20.0")
p, mod = make({'enable': True, 'z_hop': 5})
p.toolhead.pos[2] = 258.
run(p, "SELECT_TOOL", T="2")
check("dry run: z_hop capped just below Z max (as the AD5X's IFS lift)",
      mod.last_plan[1] == "MOVE Z=259.999 SPEED=20.0")

p, mod = make(ON)
p.set_tool(1, False, True)
err = run(p, "SELECT_TOOL", T="1")
check("already mounted: nothing to do",
      err is None and "already mounted" in p.gcode.said[-1]
      and mod.last_plan == [] and nothing_moved(p))
# A print's own T<n> with that tool heated: answered before the gate
p, mod = make(ON)
p.set_tool(1, False, True)
p.heater('extruder1').target = 220.
err = run(p, "SELECT_TOOL", T="1")
check("already mounted and heated (a print's T1): nothing to do, no error",
      err is None and "already mounted" in p.gcode.said[-1]
      and nothing_moved(p))
err = run(p, "SELECT_TOOL", T="2")
check("... and a change to another tool runs while heated (%s)" % (err,),
      err is None and "CHECK T2 carriage" in mod.last_plan)
# Hot tools, docked or on the carriage: no heater check (2026-12-17)
p, mod = make(ON)
p.set_tool(0, False, True)
p.heater('extruder').target = 240.     # the leaving tool, printing hot
p.heater('extruder1').target = 200.    # docked, preheated
p.heater('extruder3').target = 150.    # docked, a standby temperature
err = run(p, "SELECT_TOOL", T="1")
check("hot tools (T0 on at 240, T1 and T3 docked at 200 and 150): the"
      " change runs (%s)" % (err,), err is None
      and "CHECK T1 carriage" in mod.last_plan)
p, mod = make(ON)
err = run(p, "UNSELECT_TOOL")
check("UNSELECT_TOOL with nothing mounted: nothing to do",
      err is None and "no tool mounted" in p.gcode.said[-1]
      and nothing_moved(p))

# --- dry_run: False on the stand-in (records only; no motor anywhere) ------


class Docks:
    """The stand-in's switches following the carriage and the grip motor,
    as they did on stock: a tool's dock switch is closed while the tool is
    in its dock (left there, or on the carriage at the dock); its grip
    switch while the tool is on the carriage, or gripped at its dock. The
    tool goes along with the carriage out of its dock only when gripped."""
    def __init__(self, p, carrying):
        self.p, self.carrying, self.held = p, carrying, carrying
        self.at = None
        th = p.toolhead
        move = th.manual_move

        def manual_move(coord, speed):
            move(coord, speed)
            self.moved()
        th.manual_move = manual_move
        p.gcode.hook = self.gcode
        self.update()

    def dock_at(self):
        x, y = self.p.toolhead.pos[:2]
        for n in range(4):
            if abs(y - DOCK_Y[n]) < 0.01 and x >= DOCK_X[n] - 0.5:
                return n
        return None

    def moved(self):
        was, self.at = self.at, self.dock_at()
        if was is not None and self.at != was:
            if self.held == was:
                self.carrying = was
            elif self.carrying == was:
                self.carrying = None
        self.update()

    def gcode(self, line):
        if line.startswith("MANUAL_STEPPER"):
            self.held = None if "MOVE=-" in line else self.at
            self.update()

    def update(self):
        for n in range(4):
            here = self.at == n
            dock = self.carrying != n or here
            grip = self.carrying == n or (here and self.held == n)
            self.p.set_tool(n, dock, grip)


p, mod = make({'enable': True, 'dry_run': False})
p.set_tool(2, False, True)
Docks(p, 2)
err = run(p, "SELECT_TOOL", T="1")
moved = [m for m in p.toolhead.moves]
check("run: T2 -> T1 completes on the stand-in", err is None)
check("run: the moves are the plan's",
      len(moved) == sum(1 for s in mod.last_plan if s.startswith("MOVE")))
check("run: the G-code lines are the plan's",
      p.gcode.ran == [s for s in mod.last_plan
                      if not s.startswith(("MOVE", "CHECK", "PHASE",
                                           "RESET SENSOR"))])
helper = p.lookup_object('filament_motion_sensor motion_t1').runout_helper
check("run: the picked-up tool's motion sensor starts fresh (filament"
      " present, its runout distance counted from the pick-up)",
      helper.filament_present is True
      and p.lookup_object('filament_motion_sensor motion_t1').resets == 1)
check("run: T1 on the carriage, status ready",
      status(p, 'toolchanger')['tool_number'] == 1
      and status(p, 'toolchanger')['status'] == 'ready' and mod.phase == '')

p, mod = make({'enable': True, 'dry_run': False})
p.set_tool(2, False, True)
err = run(p, "SELECT_TOOL", T="1")     # the switches never change
check("run: a failed check stops the change (no dock switch at the dock:"
      " no release)",
      err and "T2 is carriage, expected %s" % (IN_DOCK,) in err
      and not any(r.startswith("MANUAL_STEPPER") for r in p.gcode.ran))
check("run: status error, last_error set",
      status(p, 'toolchanger')['status'] == 'error'
      and "failed" in mod.last_error)
check("run: after a failure, no further move, G-code state restored"
      " without a move, then every heater off",
      p.gcode.ran[-2:] == ["RESTORE_GCODE_STATE NAME=creator5_toolchange"
                           " MOVE=0", "TURN_OFF_HEATERS"]
      and not any("ACTIVATE_EXTRUDER" in r for r in p.gcode.ran)
      and p.toolhead.moves[-1][0] == (DOCK_X[2], DOCK_Y[2], None))

p, mod = make({'enable': True, 'dry_run': False})
d = Docks(p, None)
p.gcode.hook = None       # the grip motor does nothing
err = run(p, "SELECT_TOOL", T="0")
check("run: a grip that doesn't close stops the change at the dock",
      err and "T0 is docked, expected %s" % (IN_DOCK,) in err
      and p.toolhead.moves[-1][0] == (DOCK_X[0], DOCK_Y[0], None))

# --- TOOLS_PID_CALIBRATE ---------------------------------------------------


class ConfigFile:
    def __init__(self):
        self.pending = {}

    def get_status(self, eventtime):
        return {'save_config_pending_items': self.pending}


class PrintStats:
    def __init__(self, state):
        self.state = state

    def get_status(self, eventtime):
        return {'state': self.state}


EXTRUDERS = ['extruder', 'extruder1', 'extruder2', 'extruder3']


def pid_bench(options=None, carrying=None):
    """A real-mode module on the stand-in, with the switches following the
    carriage (Docks), PID_CALIBRATE heating its heater and leaving a
    result, and SET_HEATER_TEMPERATURE setting its target (the hotend
    stays hot)."""
    p, mod = make(dict({'enable': True, 'dry_run': False}, **(options or {})))
    if carrying is not None:
        p.set_tool(carrying, False, True)
    docks = Docks(p, carrying)
    cfg = ConfigFile()
    p.objects['configfile'] = cfg
    for name in EXTRUDERS:
        p.heater(name).max_temp = 330.
    heated = []

    def hook(line):
        docks.gcode(line)
        if line.startswith("PID_CALIBRATE"):
            name = line.split("HEATER=")[1].split()[0]
            heated.append((name, status(p, 'toolchanger')['tool_number']))
            p.heater(name).temperature = 222.
        if line.startswith("SET_HEATER_TEMPERATURE"):
            name = line.split("HEATER=")[1].split()[0]
            p.heater(name).target = float(line.split("TARGET=")[1])
            n = EXTRUDERS.index(name)
            # as Klipper's pid_calibrate.py sets them: capital K
            cfg.pending[name] = {'control': 'pid', 'pid_Kp': '2%d.5' % n,
                                 'pid_Ki': '4.%d' % n, 'pid_Kd': '3%d.0' % n}
    p.gcode.hook = hook
    return p, mod, heated


for name, opts, setup, contains, params in (
        ("dry_run True", {'dry_run': True}, None, "dry_run: False", {}),
        ("enable False", {'enable': False}, None, "enable: True", {}),
        ("TARGET above max_temp - 10", {}, None, "TARGET 330", {'TARGET': '330'}),  # noqa: E501
        ("TARGET below 100", {}, None, "TARGET 50", {'TARGET': '50'}),
        ("TOOLS=4", {}, None, "TOOLS", {'TOOLS': '4'}),
        ("TOOLS=1,1", {}, None, "at most once", {'TOOLS': '1,1'}),
        ("TOOLS=a", {}, None, "tool numbers", {'TOOLS': 'a'}),
        ("a print running", {}, lambda p: p.objects.__setitem__(
            'print_stats', PrintStats('printing')), "print", {}),
        ("not homed", {}, lambda p: setattr(p.toolhead, 'homed', ''),
         "home", {}),
):
    p, mod, heated = pid_bench(opts)
    if setup:
        setup(p)
    err = run(p, "TOOLS_PID_CALIBRATE", **params)
    check("PID refused: %s" % (name,), err is not None and contains in err
          and not p.gcode.ran and not p.toolhead.moves)

p, mod, heated = pid_bench()
err = run(p, "TOOLS_PID_CALIBRATE")
check("PID: all four complete", err is None)
check("PID: each hotend heated only with its own tool on the carriage",
      heated == [(EXTRUDERS[n], n) for n in range(4)])
check("PID: TARGET 220 by default",
      all("TARGET=220" in r for r in p.gcode.ran
          if r.startswith("PID_CALIBRATE")))
order = [r.split()[0] for r in p.gcode.ran
         if r.startswith(("PID_CALIBRATE", "SET_HEATER_TEMPERATURE"))]
check("PID: heater off right after each tune",
      order == ["PID_CALIBRATE", "SET_HEATER_TEMPERATURE"] * 4)
check("PID: every tool back in its dock at the end",
      status(p, 'toolchanger')['tool_number'] == -1
      and mod.get_status(0.)['docks'] == ['docked'] * 4)
res = mod.get_status(0.)['pid_results']
check("PID: results per tool in the status",
      sorted(res) == ['T0', 'T1', 'T2', 'T3']
      and res['T2'] == {'pid_kp': 22.5, 'pid_ki': 4.2, 'pid_kd': 32.0})
check("PID: the summary names SAVE_CONFIG and all four",
      "SAVE_CONFIG" in p.gcode.said[-1]
      and all("T%d %s: pid_Kp" % (n, EXTRUDERS[n]) in p.gcode.said[-1]
              for n in range(4)))

p, mod, heated = pid_bench()
err = run(p, "TOOLS_PID_CALIBRATE", TOOLS="2", TARGET="250")
check("PID: TOOLS=2 TARGET=250 tunes T2 only",
      err is None and heated == [('extruder2', 2)]
      and any("TARGET=250" in r for r in p.gcode.ran))

p, mod, heated = pid_bench()
err = run(p, "TOOLS_PID_CALIBRATE", TOOLS="1,2")
check("PID: docks each tool hot, heater off, no wait for it to cool",
      err is None and p.heater('extruder1').temperature == 222.
      and p.heater('extruder1').target == 0.
      and heated == [('extruder1', 1), ('extruder2', 2)]
      and p.reactor.now < 200.)

p, mod, heated = pid_bench()
hook = p.gcode.hook
p.gcode.hook = lambda line: None if line.startswith("MANUAL_STEPPER") \
    else hook(line)                    # the grip motor does nothing
err = run(p, "TOOLS_PID_CALIBRATE")
check("PID: a pick-up that fails heats nothing, heaters off",
      err is not None and not heated
      and p.gcode.ran[-1] == "TURN_OFF_HEATERS")

# --- Config ----------------------------------------------------------------
for name, opts in (("homed_axes: xa", {'homed_axes': 'xa'}),
                   ("dock_x with 3 values", {'dock_x': "1, 2, 3"}),
                   ("dock_x not numbers", {'dock_x': "a, b, c, d"}),
                   ("dock_y with 1 value", {'dock_y': "250"}),
                   ("approach_x out of range", {'approach_x': 400}),
                   ("extruders with 3 names", {'extruders': "e, e1, e2"})):
    try:
        make(opts)
        ok = False
    except ConfigError:
        ok = True
    check("config error: %s" % (name,), ok)
p = Printer()
del p.objects['filament_motion_sensor motion_t3']
tc.load_config(Section(p, dict(GEOMETRY)))
try:
    p.connect()
    ok = False
except ConfigError as e:
    ok = "filament_motion_sensor motion_t3" in str(e)
check("config error at connect: a motion sensor missing", ok)

# The motion sensors follow the carriage
p, mod = make(ON)
ready_timers = len(p.reactor.timers)
for cb in p.handlers.get("klippy:ready", []):
    cb()
follow = [t for t in p.reactor.timers[ready_timers:]
          if getattr(t, '__name__', '') == 'follow_carriage']


def enabled(p):
    return [p.objects['filament_motion_sensor motion_t%d' % n]
            .runout_helper.sensor_enabled for n in range(4)]


p.set_tool(3, False, True)
for t in follow:
    t(p.reactor.monotonic())
check("at start (a timer after ready): only the carriage's tool's motion"
      " sensor enabled (T3 on: %s)" % (enabled(p),),
      len(follow) == 1 and enabled(p) == [False, False, False, True])
p.set_tool(3, True, False)
mod.follow_carriage()
check("nothing on the carriage: every motion sensor off",
      enabled(p) == [False] * 4)
p.set_tool(3, False, True)
p.set_tool(1, False, True)
mod.follow_carriage()
check("the switches disagree (two tools on): every motion sensor off",
      enabled(p) == [False] * 4)

p = Printer()
del p.objects['gcode_button grip_t2']
tc.load_config(Section(p, dict(GEOMETRY)))
try:
    p.connect()
    ok = False
except ConfigError as e:
    ok = "grip_t2" in str(e)
check("config error at connect: a switch missing", ok)
p = Printer()
p.objects['toolchanger'] = object()
try:
    tc.load_config(Section(p, dict(GEOMETRY)))
    ok = False
except ConfigError:
    ok = True
check("config error: a [toolchanger] already there", ok)

# --- The config files ------------------------------------------------------
# [creator5_toolchange] is in creator5.cfg (every Creator 5 loads it, for
# TOOL_RECOVER), off and a dry run; toolchanger.cfg adds T0-T3, which run
# print.cfg's _KILN_TOOL_CHANGE (cold: SELECT_TOOL only).
cfg = configparser.RawConfigParser(strict=False)
cfg.read(os.path.join(ROOT, "klipper", "creator5", "creator5.cfg"))
sec = cfg['creator5_toolchange']
check("creator5.cfg: [creator5_toolchange] enable False, dry_run True",
      sec.get('enable') == 'False' and sec.get('dry_run') == 'True')
check("creator5.cfg: no dock positions set (unit.cfg's apply)",
      not any(k in sec for k in ('dock_x', 'dock_y', 'approach_x')))
cfg = configparser.RawConfigParser(strict=False)
cfg.read(os.path.join(ROOT, "klipper", "creator5", "toolchanger.cfg"))
check("toolchanger.cfg: no [creator5_toolchange] of its own",
      not cfg.has_section('creator5_toolchange'))
for n in range(4):
    body = cfg['gcode_macro T%d' % n].get('gcode', '').strip()
    check("toolchanger.cfg: T%d runs _KILN_TOOL_CHANGE T=%d" % (n, n),
          body == "_KILN_TOOL_CHANGE T=%d" % n)
p, mod = make(ON)
for n in range(4):
    p.gcode.ran = []
    run(p, "SELECT_TOOL", T=str(n))
    check("T%d (SELECT_TOOL as _KILN_TOOL_CHANGE sends it): plan picks T%d"
          % (n, n),
          "CHECK T%d carriage" % n in mod.last_plan and nothing_moved(p))
for f in ("creator5.cfg", "printer.cfg", "creator5-pro.cfg"):
    with open(os.path.join(ROOT, "klipper", "creator5", f)) as fh:
        text = fh.read()
    lines = [ln.strip() for ln in text.splitlines()
             if not ln.lstrip().startswith('#')]
    fcfg = configparser.RawConfigParser(strict=False)
    fcfg.read_string(text)
    enabled = (fcfg.has_section('creator5_toolchange')
               and fcfg['creator5_toolchange'].get('enable') != 'False')
    check("%s doesn't include toolchanger.cfg or enable a change" % (f,),
          not any("toolchanger.cfg" in ln for ln in lines) and not enabled)
with open(os.path.join(ROOT, "klipper", "creator5", "print.cfg")) as fh:
    pcfg = configparser.RawConfigParser(strict=False)
    pcfg.read_string(fh.read())
check("print.cfg: _KILN_TOOL_CHANGE changes with SELECT_TOOL T=<n>",
      "SELECT_TOOL T={t}"
      in pcfg['gcode_macro _KILN_TOOL_CHANGE'].get('gcode', ''))

# --- TOOL_RECOVER ------------------------------------------------------
import json  # noqa: E402
import tempfile  # noqa: E402


class Kin:
    def __init__(self, toolhead):
        self.toolhead = toolhead

    def clear_homing_state(self, axes):
        self.toolhead.homed = "".join(a for a in self.toolhead.homed
                                      if a not in axes)


class SafeZHome:
    def __init__(self, p):
        self.p = p
        self.home_x_pos, self.home_y_pos = 130., 130.
        self.z_hop, self.z_hop_speed, self.speed = 10., 3., 100.
        self.homed = []

    def prev_G28(self, gcmd):
        axes = "".join(a.lower() for a in "XYZ" if a in gcmd.params)
        self.homed.append(axes)
        self.p.toolhead.homed = "".join(sorted(set(self.p.toolhead.homed)
                                               | set(axes)))
        self.p.log.append("HOME " + axes)


def recover_printer(homed='', tool=1, saved_z=None, zmax=260.):
    p, mod = make({'enable': True, 'dry_run': False})
    p.log = []
    th = p.toolhead
    th.homed = homed
    th.kin = Kin(th)
    th.get_kinematics = lambda: th.kin

    def set_position(pos, homing_axes=""):
        th.pos = list(pos)
        th.homed = "".join(sorted(set(th.homed) | set(homing_axes)))
        p.log.append("SET Z=%.2f homing=%s" % (pos[2], homing_axes))
    th.set_position = set_position
    base_move = th.manual_move

    def manual_move(coord, speed):
        base_move(coord, speed)
        p.log.append("MOVE " + " ".join(
            "%s=%.2f" % (a, v) for a, v in zip("XYZ", coord)
            if v is not None))
    th.manual_move = manual_move
    th.get_status = lambda et: {'homed_axes': th.homed,
                                'axis_maximum': Coord((305., 255., zmax,
                                                       0.))}
    p.gcode.create_gcode_command = (
        lambda cmd, line, params: GCmd(p.gcode, **params))
    p.objects['safe_z_home'] = SafeZHome(p)
    p.set_tool(tool, False, True) if tool >= 0 else None
    mod.saved_z = saved_z

    def park(gcmd, what, target, recovering=False, back=True):
        p.log.append("%s (homed %s%s)" % (what, th.homed,
                                          "" if back else ", no return"))
        if not recovering:
            raise CommandError("park without recovering=True")
        if 'x' not in th.homed or 'y' not in th.homed:
            raise CommandError("park before X/Y homed")
        p.set_tool(tool, True, False)
    mod._change = park
    return p, mod


p, mod = recover_printer(tool=-1)
err = run(p, "TOOL_RECOVER")
check("TOOL_RECOVER, carriage empty: nothing to do",
      err is None and not p.log and "carriage is empty" in p.gcode.said[-1])

# Every Creator 5 loads [creator5_toolchange] off and a dry run, with
# recover: True: TOOL_RECOVER runs there all the same
p, mod = recover_printer()
mod.dry_run, mod.enable = True, False
err = run(p, "TOOL_RECOVER")
check("TOOL_RECOVER runs with changes off and a dry run (recover: True)",
      err is None and "UNSELECT_TOOL (homed xy, no return)" in p.log)

p, mod = recover_printer()
mod.recover = False
check("TOOL_RECOVER refused with recover: False",
      "recover" in (run(p, "TOOL_RECOVER") or "") and not p.log)

p, mod = recover_printer()
p.heater('extruder1').target = 200.
err = run(p, "TOOL_RECOVER")
check("TOOL_RECOVER runs with a heater target set (%s)" % (err,),
      err is None and "UNSELECT_TOOL (homed xy, no return)" in p.log)

p, mod = recover_printer()
p.objects.pop('safe_z_home')
check("TOOL_RECOVER refused without [safe_z_home]",
      "safe_z_home" in (run(p, "TOOL_RECOVER") or "") and not p.log)

p, mod = recover_printer()
err = run(p, "TOOL_RECOVER")
check("TOOL_RECOVER, no saved Z: 10 mm down blind, X/Y, park (no way"
      " back to the home corner), Z",
      err is None and p.log == [
          "SET Z=0.00 homing=z", "MOVE Z=10.00", "HOME xy",
          "UNSELECT_TOOL (homed xy, no return)", "MOVE X=130.00 Y=130.00",
          "HOME z",
          "MOVE Z=10.00"]
      and "_KILN_CARRIAGE_EMPTY CMD=TOOL_RECOVER" in p.gcode.ran)

p, mod = recover_printer(saved_z=255.)
run(p, "TOOL_RECOVER")
check("TOOL_RECOVER, saved Z 255 (Z max 260): down to 259 only",
      p.log[:2] == ["SET Z=255.00 homing=z", "MOVE Z=259.00"])

p, mod = recover_printer(saved_z=259.5)
run(p, "TOOL_RECOVER")
check("TOOL_RECOVER, saved Z within the margin of Z max: recover_min_lift"
      " (2 mm) down all the same, past Z max",
      p.log[:3] == ["SET Z=259.50 homing=z", "MOVE Z=261.50", "HOME xy"])

p, mod = recover_printer(homed='xyz')
p.toolhead.pos[2] = 40.
run(p, "TOOL_RECOVER")
check("TOOL_RECOVER, Z homed: the bed 10 mm down from where it is, X/Y"
      " re-homed, park, Z",
      p.log[:2] == ["MOVE Z=50.00", "HOME xy"] and "HOME z" in p.log)

# The saved Z: written at a stop with Z homed, read and removed at start
tmp = tempfile.mkdtemp()
zfile = os.path.join(tmp, 'z.json')
p, mod = make({'enable': True, 'last_z_file': zfile})
p.toolhead.pos[2] = 42.5
p.toolhead.homed = 'xy'
mod._note_z(0.)
mod._save_z()
check("saved Z: nothing written with Z unhomed", not os.path.exists(zfile))
p.toolhead.homed = 'xyz'
mod._note_z(0.)
p.toolhead.homed = ''
mod._save_z()
with open(zfile) as f:
    check("saved Z: the last Z noted while homed is written at a stop"
          " (even with Z unhomed by then: motors off first)",
          json.load(f) == {'z': 42.5})
mod._handle_ready()
check("saved Z: read at start, and the file removed",
      mod.saved_z == 42.5 and not os.path.exists(zfile))
mod._handle_ready()
check("saved Z: none after a start without a file (a power cut)",
      mod.saved_z is None)
os.rmdir(tmp)

print("%d failed" % (fails,) if fails else "all passed")
sys.exit(1 if fails else 0)
