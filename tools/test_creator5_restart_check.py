#!/usr/bin/env python3
"""creator5_restart_check
(klipper/creator5/extras/creator5_restart_check.py), the shutdown when a
board restarts while Klipper is ready, with a stand-in printer, reactor and
boards: the options, that the boards are looked up at connect and asked
only once Klipper is ready, that answers are handled in the reactor (not
the serial thread), "configured" left alone and "not configured" shutting
down with the board's name, nothing after a shutdown, and the draft config
that enables it.

usage: python3 tools/test_creator5_restart_check.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_restart_check as rc  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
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

    def getfloat(self, option, default=sentinel, minval=None, maxval=None):
        v = float(self.get(option, default))
        if (minval is not None and v < minval) or (
                maxval is not None and v > maxval):
            raise ConfigError("%s out of range" % (option,))
        return v


class Reactor:
    NOW = 0.
    NEVER = 9999999999999999.

    def __init__(self):
        self.timers, self.async_callbacks = [], []

    def register_timer(self, callback, waketime):
        t = [callback, waketime]
        self.timers.append(t)
        return t

    def unregister_timer(self, t):
        self.timers.remove(t)

    def register_async_callback(self, callback):
        self.async_callbacks.append(callback)

    def run_timers(self, eventtime):
        for t in list(self.timers):
            if t in self.timers and t[1] <= eventtime:
                t[1] = t[0](eventtime)

    def run_async(self):
        cbs, self.async_callbacks = self.async_callbacks, []
        for cb in cbs:
            cb(0.)


class Command:
    def __init__(self, mcu, msg):
        self.mcu, self.msg = mcu, msg

    def send(self, data=(), minclock=0, reqclock=0):
        self.mcu.sent.append(self.msg)


class Response:
    def __init__(self, mcu, cb, msg):
        self.mcu, self.cb, self.msg = mcu, cb, msg
        mcu.responses.append(self)

    def unregister(self):
        self.mcu.responses.remove(self)


class MCU:
    def __init__(self, name):
        self.name, self.sent, self.responses = name, [], []

    def lookup_command(self, msg):
        return Command(self, msg)

    def register_serial_response(self, cb, msg, oid=None):
        return Response(self, cb, msg)

    def answer(self, is_config, is_shutdown=0):
        """The board's reply, delivered as Klipper's serial thread does"""
        for r in list(self.responses):
            r.cb({'is_config': is_config, 'crc': 1, 'is_shutdown':
                  is_shutdown, 'move_count': 1024})


class Printer:
    config_error = ConfigError

    def __init__(self, mcus):
        self.reactor = Reactor()
        self.objects = {}
        for m in mcus:
            self.objects['mcu' if m.name == 'mcu' else 'mcu ' + m.name] = m
        self.handlers = {}
        self.shutdown_msgs = []

    def get_reactor(self):
        return self.reactor

    def lookup_object(self, name):
        if name not in self.objects:
            raise ConfigError("Unknown config object '%s'" % (name,))
        return self.objects[name]

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)

    def send_event(self, event):
        for cb in self.handlers.get(event, []):
            cb()

    def is_shutdown(self):
        return bool(self.shutdown_msgs)

    def invoke_shutdown(self, msg):
        self.shutdown_msgs.append(msg)
        self.send_event("klippy:shutdown")


def setup(options, names=('mcu',)):
    mcus = {n: MCU(n) for n in names}
    printer = Printer(mcus.values())
    obj = rc.load_config(Section(printer, options))
    return printer, obj, mcus


# 1. Options
p, obj, _ = setup({})
check("default: the main board, every 2 s",
      obj.mcu_names == ['mcu'] and obj.interval == 2.)
p, obj, _ = setup({'mcus': 'mcu, eboard ,eheaterboard', 'interval': '5'},
                  ('mcu', 'eboard', 'eheaterboard'))
check("mcus: a comma-separated list", obj.mcu_names ==
      ['mcu', 'eboard', 'eheaterboard'] and obj.interval == 5.)
for label, opts in (("empty mcus", {'mcus': ' , '}),
                    ("interval below 0.5", {'interval': '0.1'}),
                    ("interval above 30", {'interval': '60'})):
    try:
        setup(opts)
        check("config error: " + label, False)
    except ConfigError:
        check("config error: " + label, True)
p, obj, _ = setup({'mcus': 'mcu, nosuch'})
try:
    p.send_event("klippy:connect")
    check("an unknown board: a config error at connect", False)
except ConfigError as e:
    check("an unknown board: a config error at connect",
          "[mcu nosuch]" in str(e))

# 2. Nothing before ready
p, obj, m = setup({'mcus': 'mcu, eboard'}, ('mcu', 'eboard'))
p.send_event("klippy:connect")
check("at connect: no handler, no timer, nothing sent",
      not m['mcu'].responses and not p.reactor.timers and
      not m['mcu'].sent)

# 3. Ready: every board asked, answers handled in the reactor
p.send_event("klippy:ready")
check("at ready: a handler per board and a timer",
      len(m['mcu'].responses) == 1 and len(m['eboard'].responses) == 1
      and len(p.reactor.timers) == 1)
p.reactor.run_timers(0.)
check("first check: get_config to each board",
      m['mcu'].sent == ['get_config'] and m['eboard'].sent == ['get_config'])
check("next check after the interval", p.reactor.timers[0][1] == 2.)
p.reactor.run_timers(1.)
check("not before the interval", len(m['mcu'].sent) == 1)
p.reactor.run_timers(2.)
check("again after the interval", len(m['mcu'].sent) == 2)
m['mcu'].answer(1)
m['eboard'].answer(1, is_shutdown=1)
check("an answer isn't handled in the serial thread",
      obj.checks == 0 and len(p.reactor.async_callbacks) == 2)
p.reactor.run_async()
check("configured (even reporting shutdown): no action",
      not p.shutdown_msgs and obj.checks == 2 and obj.last_restart == '')

# 4. A board that restarted
m['eboard'].answer(0)
check("not configured: nothing until the reactor runs it",
      not p.shutdown_msgs)
p.reactor.run_async()
check("not configured: shutdown naming the board", p.shutdown_msgs ==
      ["MCU 'eboard' restarted: no longer configured"])
check("after the shutdown: handlers removed, timer stopped",
      not m['mcu'].responses and not m['eboard'].responses
      and not p.reactor.timers)
st = obj.get_status()
check("status", st == {'mcus': ['mcu', 'eboard'], 'interval': 2.,
                       'checks': 3, 'last_restart': 'eboard'})

# 5. Quiet once Klipper is shut down for another reason
p, obj, m = setup({})
p.send_event("klippy:connect")
p.send_event("klippy:ready")
p.reactor.run_timers(0.)
m['mcu'].answer(0)
p.invoke_shutdown("something else")
p.reactor.run_async()
check("an answer after another shutdown: ignored",
      p.shutdown_msgs == ["something else"] and obj.last_restart == '')
check("another shutdown stops it", not p.reactor.timers and
      not m['mcu'].responses)

# 6. FIRMWARE_RESTART: a new object, ready again, checks again
p, obj, m = setup({})
p.send_event("klippy:connect")
p.send_event("klippy:ready")
p.reactor.run_timers(0.)
m['mcu'].answer(1)
p.reactor.run_async()
check("a fresh start checks and stays ready", not p.shutdown_msgs and
      obj.checks == 1)

# 7. The draft config enables it for the boards it declares (the level
# board stays out until creator5.cfg has its [mcu levelboard])
with open(os.path.join(ROOT, "klipper", "creator5", "creator5.cfg")) as f:
    cfg = f.read()
sec = cfg.split("[creator5_restart_check]", 1)
check("creator5.cfg has [creator5_restart_check]", len(sec) == 2)
check("for the main board, toolhead and heater boards", len(sec) == 2 and
      "mcus: mcu, eboard, eheaterboard\n" in sec[1].split("\n[")[0])

print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
