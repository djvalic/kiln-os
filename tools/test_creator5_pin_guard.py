#!/usr/bin/env python3
"""creator5_pin_guard (klipper/creator5/extras/creator5_pin_guard.py), with
a stand-in printer, reactor and endstop: it arms the probe's endstop once
the pin reads clear and the holdoff after homing has passed; steps aside at
a homing move's start (queued moves finished first); a trigger, or a dropped
link, shuts Klipper down; its own disarming does not.

usage: python3 tools/test_creator5_pin_guard.py
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
# Klipper's mcu module: only its multi-board trsync expiry is used
klipper_mcu = types.ModuleType("mcu")
klipper_mcu.TRSYNC_TIMEOUT = 0.050
sys.modules["mcu"] = klipper_mcu
import creator5_pin_guard as pg  # noqa: E402

fails = 0
sentinel = object()


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
    pass


class CommandError(Exception):
    pass


class Section:
    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def getfloat(self, option, default=sentinel, minval=None, maxval=None):
        v = float(self.options.get(option, default))
        if ((minval is not None and v < minval)
                or (maxval is not None and v > maxval)):
            raise ConfigError("%s out of range" % option)
        return v


class Pending(Exception):
    pass


class Completion:
    """Resolved by the test; wait() returns the result (is_failure), and
    stays pending (as a real wait blocks) until then"""
    def __init__(self):
        self.result = None

    def wait(self):
        if self.result is None:
            raise Pending()
        return self.result


class Reactor:
    NOW, NEVER = 0., 9e99

    def __init__(self):
        self.now = 100.
        self.timers, self.callbacks = [], []

    def monotonic(self):
        return self.now

    def register_timer(self, cb, waketime):
        self.timers.append(cb)
        return cb

    def register_callback(self, cb):
        self.callbacks.append(cb)

    def run_timers(self):
        for cb in self.timers:
            cb(self.now)

    def run_callbacks(self):
        cbs, self.callbacks = self.callbacks, []
        for cb in cbs:
            try:
                cb(self.now)
            except Pending:
                self.callbacks.append(cb)


class Mcu:
    def estimated_print_time(self, eventtime):
        return eventtime - 90.


class Endstop:
    def __init__(self):
        self.pressed = False
        self.starts, self.waits, self.expiries = [], [], []
        self.completion = None

    def get_mcu(self):
        return Mcu()

    def query_endstop(self, print_time):
        return self.pressed

    def home_start(self, print_time, sample_time, sample_count, rest_time,
                   triggered=True):
        self.starts.append((print_time, rest_time, triggered))
        self.expiries.append(klipper_mcu.TRSYNC_TIMEOUT)
        self.completion = Completion()
        return self.completion

    def home_wait(self, home_end_time):
        # The trsync ends past its end time: the completion resolves
        self.waits.append(home_end_time)
        self.completion.result = False
        return 0.


class Toolhead:
    def __init__(self):
        self.waits = 0
        self.homed = 'xyz'
        self.pos = [130., 130., 10., 0.]

    def wait_moves(self):
        self.waits += 1

    def get_status(self, eventtime):
        return {'homed_axes': self.homed}

    def get_position(self):
        return list(self.pos)


class DumpTrapQ:
    """motion_report's toolhead trapq: the live position, None when its
    history is empty (idle a while)"""
    def __init__(self):
        self.pos = None

    def get_trapq_position(self, print_time):
        return (self.pos, 0.) if self.pos is not None else (None, None)


class MotionReport:
    def __init__(self):
        self.dtrapqs = {'toolhead': DumpTrapQ()}


class GCode:
    def __init__(self):
        self.commands, self.said = {}, []

    def register_command(self, cmd, func, desc=None):
        self.commands[cmd] = func


class Probe:
    def __init__(self, endstop):
        self.mcu_probe = type('W', (), {})()
        self.mcu_probe.mcu_endstop = endstop


class Printer:
    command_error = CommandError

    def __init__(self, probe=True):
        self.reactor = Reactor()
        self.gcode = GCode()
        self.toolhead = Toolhead()
        self.endstop = Endstop()
        self.handlers = {}
        self.shutdown_msg = None
        self.report = MotionReport()
        self.objects = {'gcode': self.gcode, 'toolhead': self.toolhead,
                        'motion_report': self.report}
        if probe:
            self.objects['probe'] = Probe(self.endstop)

    def get_reactor(self):
        return self.reactor

    def lookup_object(self, name, default=sentinel):
        if name in self.objects:
            return self.objects[name]
        if default is sentinel:
            raise KeyError(name)
        return default

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def send(self, event, *args):
        for cb in self.handlers.get(event, []):
            cb(*args)

    def config_error(self, msg):
        return ConfigError(msg)

    def is_shutdown(self):
        return self.shutdown_msg is not None

    def invoke_shutdown(self, msg):
        self.shutdown_msg = msg
        self.send("klippy:shutdown")


def make(options=None):
    p = Printer()
    mod = pg.load_config(Section(p, dict(options or {})))
    p.send("klippy:connect")
    p.send("klippy:ready")
    return p, mod


# --- Arming ------------------------------------------------------------
p, mod = make()
p.reactor.run_timers()
check("not armed within the holdoff after start", not mod.armed
      and not p.endstop.starts)
p.reactor.now += 2.5
p.reactor.run_timers()
check("armed after the holdoff, the pin clear",
      mod.armed and len(p.endstop.starts) == 1
      and p.endstop.starts[0][2] is True
      and mod.get_status()['state'] == 'armed')
p.reactor.run_timers()
check("armed once only", len(p.endstop.starts) == 1)
# Armed for hours, not seconds: a short host stall must not expire the
# link between the boards (seen at 50 ms on the unit, 2026-12-11)
check("armed with the guard's longer link expiry",
      p.endstop.expiries == [pg.LINK_TIMEOUT] and pg.LINK_TIMEOUT >= 0.25)
check("Klipper's own expiry left as it was",
      klipper_mcu.TRSYNC_TIMEOUT == 0.050)

p, mod = make()
p.endstop.pressed = True
p.reactor.now += 2.5
p.reactor.run_timers()
check("the pin pressed: not armed", not mod.armed
      and mod.get_status()['state'] == 'pin pressed')
p.endstop.pressed = False
p.reactor.run_timers()
check("the pin clear again: armed", mod.armed)

# Stock's pin triggers on a change from where it was armed: only with Z
# homed and the bed clear of the pin
p, mod = make()
p.toolhead.homed = 'xy'
p.reactor.now += 2.5
p.reactor.run_timers()
check("Z unhomed: not armed", not mod.armed
      and mod.get_status()['state'] == 'waiting: Z not homed')
p.toolhead.homed = 'xyz'
p.toolhead.pos[2] = 1.
p.reactor.run_timers()
check("the bed 1 mm from the pin (idle): not armed", not mod.armed
      and "within 2.0 mm" in mod.get_status()['state'])
p.toolhead.pos[2] = 20.
p.report.dtrapqs['toolhead'].pos = (130., 130., 0.5)
p.reactor.run_timers()
check("moving: the live position counts (0.5 mm, commanded 20): not armed",
      not mod.armed)
p.report.dtrapqs['toolhead'].pos = (130., 130., 2.5)
p.reactor.run_timers()
check("live 2.5 mm: armed", mod.armed)

# --- A trigger, a dropped link -----------------------------------------
p, mod = make()
p.reactor.now += 2.5
p.reactor.run_timers()
p.endstop.completion.result = False
p.reactor.run_callbacks()
check("a trigger shuts Klipper down, saying so",
      p.shutdown_msg is not None and "triggered outside homing"
      in p.shutdown_msg and mod.get_status()['trips'] == 1)

p, mod = make()
p.reactor.now += 2.5
p.reactor.run_timers()
p.endstop.completion.result = True
p.reactor.run_callbacks()
check("a dropped link shuts down with its own message",
      p.shutdown_msg is not None and "link" in p.shutdown_msg)

# --- Homing takes the pin ----------------------------------------------
p, mod = make()
p.reactor.now += 2.5
p.reactor.run_timers()
first = p.endstop.completion
p.send("homing:homing_move_begin", None)
check("homing start: queued moves finished, then disarmed",
      p.toolhead.waits == 1 and len(p.endstop.waits) == 1
      and not mod.armed)
p.reactor.run_callbacks()
check("its own disarming doesn't shut down", p.shutdown_msg is None)
p.reactor.now += 5.
p.reactor.run_timers()
check("not re-armed during the homing move", not mod.armed)
p.send("homing:homing_move_end", None)
p.reactor.now += 1.
p.reactor.run_timers()
check("not re-armed within the holdoff after it", not mod.armed)
p.reactor.now += 1.5
p.reactor.run_timers()
check("re-armed after the holdoff", mod.armed
      and p.endstop.completion is not first)
first.result = False
p.reactor.run_callbacks()
check("the old trsync's completion is ignored", p.shutdown_msg is None)

p, mod = make()
p.send("homing:homing_move_begin", None)
check("homing start while not armed: nothing to stop",
      p.toolhead.waits == 0 and not p.endstop.waits)

# --- Z unhomed while armed (idle timeout, M84, RESTART) -------------------
# Seen on the unit, 2026-12-11: the idle timeout turned the motors off and
# the guard stayed armed with Z unhomed
p, mod = make()
p.reactor.now += 2.5
p.reactor.run_timers()
p.toolhead.homed = ''
p.send("stepper_enable:motor_off")
check("motors off: disarmed at once, without a shutdown",
      not mod.armed and len(p.endstop.waits) == 1
      and p.shutdown_msg is None)
p.reactor.run_callbacks()
p.reactor.run_timers()
check("then waits for Z homed", not mod.armed
      and mod.get_status()['state'] == 'waiting: Z not homed'
      and p.shutdown_msg is None)

p, mod = make()
p.reactor.now += 2.5
p.reactor.run_timers()
p.toolhead.homed = 'xy'
p.reactor.run_timers()
p.reactor.run_callbacks()
check("Z unhomed some other way: the check disarms it",
      not mod.armed and len(p.endstop.waits) == 1
      and p.shutdown_msg is None)
p.reactor.run_timers()
p.reactor.run_callbacks()
check("disarmed once only", len(p.endstop.waits) == 1
      and mod.get_status()['state'] == 'waiting: Z not homed')

# --- Config ------------------------------------------------------------
try:
    pg.load_config(Section(Printer(probe=False), {})).printer.send(
        "klippy:connect")
    check("no [probe]: config error", False)
except ConfigError:
    check("no [probe]: config error", True)

p, mod = make()
said = []
p.gcode.commands['PIN_GUARD'](type('G', (), {
    'respond_info': lambda self, m: said.append(m)})())
check("PIN_GUARD reports the state", said and "pin guard:" in said[0])

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
