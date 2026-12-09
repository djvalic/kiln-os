#!/usr/bin/env python3
"""creator5_mainboard_guard
(klipper/creator5/extras/creator5_mainboard_guard.py), the Creator 5 main
board's reset on a lost connection, with a stand-in printer and a stand-in
kiln-mainboard-reset: which shutdowns trigger it
(Klipper's "Lost communication with MCU 'mcu'" only, not the board's own
shutdown nor another board), the arguments it passes, that nothing runs
inside the shutdown handlers, the results by exit status, MAINBOARD_RESET
(refused while printing, a shutdown first when Klipper is ready), the
status object, and the draft config that enables it.

usage: python3 tools/test_creator5_mainboard_guard.py
"""
import os
import shutil
import stat
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_mainboard_guard as guard  # noqa: E402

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

    def get_name(self):
        return 'creator5_mainboard_guard'

    def get(self, option, default=sentinel):
        if option in self.options:
            return self.options[option]
        if default is sentinel:
            raise ConfigError(option)
        return default

    def getboolean(self, option, default=sentinel):
        v = self.get(option, default)
        if isinstance(v, str):
            return v.lower() in ('1', 'true', 'yes')
        return bool(v)


class Timer:
    def __init__(self, callback, waketime):
        self.callback, self.waketime = callback, waketime


class Reactor:
    """Klipper's reactor, enough for this module: callbacks queued, timers
    run by run_until_idle() in real time."""
    NOW = 0.
    NEVER = 9999999999999999.

    def __init__(self):
        self.callbacks, self.timers = [], []
        self.in_no_pause = False

    def monotonic(self):
        return time.monotonic()

    def register_callback(self, callback):
        self.callbacks.append(callback)

    def register_timer(self, callback, waketime=NEVER):
        t = Timer(callback, waketime)
        self.timers.append(t)
        return t

    def update_timer(self, timer, waketime):
        timer.waketime = waketime

    def run_until_idle(self, limit=15.):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            while self.callbacks:
                self.callbacks.pop(0)(self.monotonic())
            due = [t for t in self.timers if t.waketime < self.NEVER]
            if not due:
                return True
            t = min(due, key=lambda t: t.waketime)
            now = self.monotonic()
            if t.waketime > now:
                time.sleep(min(t.waketime - now, 0.05))
                continue
            t.waketime = t.callback(now)
        return False


class GCode:
    def __init__(self):
        self.commands, self.not_ready, self.said = {}, set(), []

    def register_command(self, cmd, func, when_not_ready=False, desc=None):
        self.commands[cmd] = func
        if when_not_ready:
            self.not_ready.add(cmd)

    def respond_info(self, msg, log=True):
        self.said.append(msg)


class GCmd:
    error = CommandError

    def __init__(self, **params):
        self.params = params

    def get(self, name, default=sentinel):
        if name in self.params:
            return self.params[name]
        if default is sentinel:
            raise CommandError("missing %s" % (name,))
        return default


class PrintStats:
    def __init__(self, state='standby'):
        self.state = state

    def get_status(self, eventtime):
        return {'state': self.state}


class Printer:
    def __init__(self, print_state='standby'):
        self.reactor = Reactor()
        self.gcode = GCode()
        self.handlers = {}
        self.objects = {'gcode': self.gcode,
                        'print_stats': PrintStats(print_state)}
        self.shutdown_msg = None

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

    def is_shutdown(self):
        return self.shutdown_msg is not None

    def invoke_shutdown(self, msg, details={}):  # noqa: B006  # klippy's
        """As klippy.py: once, the handlers called where nothing may
        pause."""
        if self.shutdown_msg is not None:
            return
        self.shutdown_msg = msg
        self.reactor.in_no_pause = True
        for cb in self.handlers.get("klippy:analyze_shutdown", []):
            cb(msg, details)
        self.reactor.in_no_pause = False


TMP = tempfile.mkdtemp()
ARGS = os.path.join(TMP, "args")


def fake_command(rc, delay=0., out="fake: done"):
    """A stand-in kiln-mainboard-reset: notes its arguments (one a line),
    prints a line, waits DELAY s and ends with RC."""
    path = os.path.join(TMP, "reset-%d-%s"
                        % (rc, str(delay).replace('.', '_')))
    with open(path, "w") as f:
        f.write('#!/bin/sh\nfor a in "$@"; do echo "$a"; done >> "%s"\n'
                'echo ---- >> "%s"\necho "%s"\nsleep %s\nexit %d\n'
                % (ARGS, ARGS, out, delay, rc))
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


def calls():
    if not os.path.exists(ARGS):
        return []
    with open(ARGS) as f:
        text = f.read()
    return [c.strip().split("\n") for c in text.split("----\n") if c.strip()]


def setup(options=None, print_state='standby', rc=0, delay=0., out=None):
    if os.path.exists(ARGS):
        os.remove(ARGS)
    printer = Printer(print_state)
    opts = {'command': fake_command(rc, delay, out or "fake: done")}
    opts.update(options or {})
    obj = guard.load_config(Section(printer, opts))
    return printer, obj


LOST = "Lost communication with MCU 'mcu'"

# 1. Registration
printer, obj = setup()
check("registers MAINBOARD_RESET", "MAINBOARD_RESET" in printer.gcode.commands)
check("MAINBOARD_RESET works in shutdown (when_not_ready)",
      "MAINBOARD_RESET" in printer.gcode.not_ready)
check("hooks klippy:analyze_shutdown",
      len(printer.handlers.get("klippy:analyze_shutdown", [])) == 1)
st = obj.get_status()
check("status: defaults", st == {'auto_reset': True, 'last_reset': None,
                                 'last_reason': '', 'last_result': '',
                                 'resets': 0})
check("default command",
      guard.DEFAULT_COMMAND == '/usr/bin/kiln-mainboard-reset')
check("the lost message as mcu.py words it",
      guard.LOST_MSG % ('mcu',) == LOST)

# 2. Lost communication with the main board: one automatic reset, started
# after the shutdown handlers, not in them
printer, obj = setup()
started_in = []
orig_popen = guard.subprocess.Popen


def spy_popen(*a, **k):
    started_in.append(printer.reactor.in_no_pause)
    return orig_popen(*a, **k)


guard.subprocess.Popen = spy_popen
printer.invoke_shutdown(LOST)
check("lost: nothing run inside the shutdown handlers", started_in == [])
printer.reactor.run_until_idle()
guard.subprocess.Popen = orig_popen
check("lost: run once, outside them", started_in == [False])
check("lost: arguments", calls() == [['--auto', '--reason', LOST]])
st = obj.get_status()
check("lost: result done", st['last_result'] == 'done')
check("lost: reason", st['last_reason'] == LOST)
check("lost: time", st['last_reset'] is not None
      and abs(st['last_reset'] - time.time()) < 30)
check("lost: counted", st['resets'] == 1)
check("lost: tells the console, with FIRMWARE_RESTART",
      any("FIRMWARE_RESTART" in s for s in printer.gcode.said))
check("lost: the command's output reported",
      any("fake: done" in s for s in printer.gcode.said))

# 3. Not a trigger: the board's own shutdown, a restart, other boards,
# a host-side shutdown
for msg in ("MCU shutdown", "MCU 'mcu' spontaneous restart",
            "Lost communication with MCU 'eboard'",
            "Lost communication with MCU 'eheaterboard'",
            "Shutdown due to M112 command",
            "Lost communication with MCU 'mcu' "):
    printer, obj = setup()
    printer.invoke_shutdown(msg)
    printer.reactor.run_until_idle()
    check("no trigger: %r" % (msg,), calls() == []
          and obj.get_status()['last_result'] == '')

# Klipper already in shutdown: no second event, nothing runs
printer, obj = setup()
printer.invoke_shutdown("MCU shutdown")
printer.invoke_shutdown(LOST)
printer.reactor.run_until_idle()
check("already in shutdown: nothing", calls() == [])

# 4. Off, another MCU name
printer, obj = setup({'auto_reset': 'False'})
printer.invoke_shutdown(LOST)
printer.reactor.run_until_idle()
check("auto_reset off: nothing", calls() == [])
check("auto_reset off: status", obj.get_status()['auto_reset'] is False)
printer, obj = setup({'mcu': 'main'})
printer.invoke_shutdown(LOST)
printer.reactor.run_until_idle()
check("mcu: main: 'mcu' is not it", calls() == [])
printer, obj = setup({'mcu': 'main'})
printer.invoke_shutdown("Lost communication with MCU 'main'")
printer.reactor.run_until_idle()
check("mcu: main: its loss triggers", len(calls()) == 1)

# 5. Results by exit status
for rc, result in ((4, 'rate_limited'), (3, 'lock_held'), (1, 'failed'),
                   (2, 'failed')):
    printer, obj = setup(rc=rc, out="fake: no")
    printer.invoke_shutdown(LOST)
    printer.reactor.run_until_idle()
    st = obj.get_status()
    check("exit %d: %s" % (rc, result), st['last_result'] == result)
    check("exit %d: not counted" % (rc,), st['resets'] == 0)
    check("exit %d: NOT reset said" % (rc,),
          any("NOT reset" in s and "fake: no" in s
              for s in printer.gcode.said))

# The command missing: failed, no exception into Klipper
printer, obj = setup({'command': os.path.join(TMP, 'missing')})
printer.invoke_shutdown(LOST)
printer.reactor.run_until_idle()
check("missing command: failed", obj.get_status()['last_result'] == 'failed')
check("missing command: said",
      any("can't run" in s for s in printer.gcode.said))

# A command that hangs is stopped
old_timeout = guard.COMMAND_TIMEOUT
guard.COMMAND_TIMEOUT = 0.5
printer, obj = setup(delay=5)
printer.invoke_shutdown(LOST)
t0 = time.monotonic()
printer.reactor.run_until_idle()
guard.COMMAND_TIMEOUT = old_timeout
check("hung command: stopped", time.monotonic() - t0 < 3
      and obj.get_status()['last_result'] == 'failed')

# 6. MAINBOARD_RESET
cmd = 'MAINBOARD_RESET'
printer, obj = setup(print_state='printing')
try:
    printer.gcode.commands[cmd](GCmd())
    refused = False
except CommandError:
    refused = True
printer.reactor.run_until_idle()
check("by hand while printing: refused", refused and calls() == [])
check("by hand while printing: no shutdown", not printer.is_shutdown())
printer, obj = setup(print_state='paused')
try:
    printer.gcode.commands[cmd](GCmd())
    refused = False
except CommandError:
    refused = True
check("by hand while paused: refused", refused and calls() == [])

printer, obj = setup(print_state='standby')
printer.gcode.commands[cmd](GCmd(REASON="test run"))
check("by hand, ready: Klipper shut down first",
      printer.shutdown_msg == "Main board reset by MAINBOARD_RESET")
printer.reactor.run_until_idle()
check("by hand, ready: run without --auto",
      calls() == [['--reason', 'test run']])
check("by hand, ready: done", obj.get_status()['last_result'] == 'done')

# In shutdown, print_stats still says printing: allowed (nothing prints)
printer, obj = setup(print_state='printing')
printer.invoke_shutdown("MCU shutdown")
printer.gcode.commands[cmd](GCmd())
printer.reactor.run_until_idle()
check("by hand in shutdown: run", calls() == [['--reason', 'MAINBOARD_RESET']])

# One at a time
printer, obj = setup(delay=0.5)
printer.invoke_shutdown("MCU shutdown")
printer.gcode.commands[cmd](GCmd())
try:
    printer.gcode.commands[cmd](GCmd())
    refused = False
except CommandError:
    refused = True
printer.reactor.run_until_idle()
check("one at a time: second refused", refused and len(calls()) == 1)
check("one at a time: the first one done",
      obj.get_status()['last_result'] == 'done')

# 7. The draft config enables it, default on
with open(os.path.join(ROOT, "klipper", "creator5", "creator5.cfg")) as f:
    cfg = f.read().split("\n")
check("creator5.cfg: [creator5_mainboard_guard]",
      "[creator5_mainboard_guard]" in cfg)
check("creator5.cfg: not switched off",
      not any(line.strip().startswith("auto_reset") and "false" in
              line.lower() for line in cfg))

shutil.rmtree(TMP)
if fails:
    print("%d failed" % (fails,))
    sys.exit(1)
print("all passed")
