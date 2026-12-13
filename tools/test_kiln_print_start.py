#!/usr/bin/env python3
"""kiln_print_start (klipper/extras/kiln_print_start.py), the print start's
cancel watch and heating wait that ad5x_soak (AD5X) and creator5_print
(Creator 5) share, and ad5x_soak side by side with its copy from before
the move (git BASE, default e558870): _PRINT_START_HEAT's waits (MINIMUM,
MAXIMUM, M109's), a cancel, a shutdown, a wrong heater, batch mode, the
cancel endpoint wrapper and printer.ad5x_soak.cancel answer, pause and
log the same. creator5_print's side: tools/test_creator5_print.py.

usage: python3 tools/test_kiln_print_start.py [BASE]
"""
import importlib
import logging
import os
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = sys.argv[1] if len(sys.argv) > 1 else "e558870"
fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def package(name, paths):
    """paths as one package (klippy/extras on the printer)"""
    pkg = types.ModuleType(name)
    pkg.__path__ = paths
    sys.modules[name] = pkg
    return pkg


# --- stand-ins ---------------------------------------------------------------

class ConfigError(Exception):
    pass


class CommandError(Exception):
    pass


class Log(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class Reactor:
    def __init__(self, printer):
        self.printer, self.t = printer, 100.

    def monotonic(self):
        return self.t

    def pause(self, waketime):
        self.printer.trace.append(("pause", round(waketime, 3)))
        self.t = max(self.t + 0.001, waketime)
        self.printer.tick(self.t)
        return self.t


class GCode:
    error = CommandError

    def __init__(self):
        self.commands = {}

    def register_command(self, cmd, func, desc=None):
        self.commands[cmd] = func

    def run_script_from_command(self, script):
        pass


class Webhooks:
    def __init__(self, cancel=True):
        self._endpoints = {}
        if cancel:
            self._endpoints["pause_resume/cancel"] = self.orig

    def register_endpoint(self, path, cb):
        self._endpoints[path] = cb

    def orig(self, web_request):
        web_request.append(self.owner.get_status(0)['cancel'])


class Heater:
    """Heats 10 C a second towards its target; busy until 3 s there"""
    def __init__(self, printer, temp=20.):
        self.printer, self.temp, self.target, self.there = printer, temp, \
            0., None

    def tick(self, t):
        if self.target > self.temp:
            self.temp = min(self.target, self.temp + 10.)
        elif self.target <= 0.:
            self.temp = max(20., self.temp - 5.)
        if self.target > 0. and self.temp >= self.target:
            self.there = self.there or t
        else:
            self.there = None

    def get_temp(self, eventtime):
        self.printer.trace.append(("temp", self.temp, self.target))
        return self.temp, self.target

    def check_busy(self, eventtime):
        return self.there is None or eventtime - self.there < 3.


class Heaters:
    def __init__(self, printer):
        self.printer = printer

    def lookup_heater(self, name):
        if name not in self.printer.heater_objs:
            raise ConfigError("Unknown heater '%s'" % (name,))
        return self.printer.heater_objs[name]


class Toolhead:
    def __init__(self, printer):
        self.printer = printer

    def get_last_move_time(self):
        self.printer.trace.append(("lmt",))
        return 0.


class Printer:
    config_error = ConfigError

    def __init__(self, batch=False, cancel=True):
        self.trace = []
        self.reactor = Reactor(self)
        self.gcode = GCode()
        self.webhooks = Webhooks(cancel)
        self.batch = batch
        self.shutdown = False
        self.heater_objs = {'heater_bed': Heater(self),
                            'extruder': Heater(self)}
        self.objects = {'gcode': self.gcode, 'webhooks': self.webhooks,
                        'heaters': Heaters(self),
                        'toolhead': Toolhead(self)}
        self.handlers = {}
        self.on_tick = None

    def tick(self, t):
        for h in self.heater_objs.values():
            h.tick(t)
        if self.on_tick:
            self.on_tick(t)

    def get_reactor(self):
        return self.reactor

    def lookup_object(self, name, default=ConfigError):
        if name in self.objects:
            return self.objects[name]
        if default is ConfigError:
            raise ConfigError("no " + name)
        return default

    def register_event_handler(self, event, cb):
        self.handlers[event] = cb

    def get_start_args(self):
        return {'debugoutput': 'x'} if self.batch else {}

    def is_shutdown(self):
        return self.shutdown


class Section:
    def __init__(self, printer):
        self.printer = printer

    def get_printer(self):
        return self.printer


class GCmd:
    error = CommandError

    def __init__(self, params):
        self.params = params

    def get(self, name, default=ConfigError):
        if name in self.params:
            return self.params[name]
        if default is ConfigError:
            raise CommandError("Error on '%s': missing" % (name,))
        return default

    def get_float(self, name, default=ConfigError):
        v = self.get(name, default)
        return None if v is None else float(v)

    def respond_info(self, msg):
        pass


# --- the two ad5x_soak ----------------------------------------------------

def base_soak(tmp):
    src = subprocess.run(["git", "-C", ROOT, "show",
                          BASE + ":klipper/extras/ad5x_soak.py"],
                         capture_output=True, text=True, check=True).stdout
    d = os.path.join(tmp, "base")
    os.makedirs(d)
    with open(os.path.join(d, "ad5x_soak.py"), "w") as f:
        f.write(src)
    package("base_extras", [d])
    return importlib.import_module("base_extras.ad5x_soak")


package("extras", [os.path.join(ROOT, "klipper", "extras")])
kps = importlib.import_module("extras.kiln_print_start")
new = importlib.import_module("extras.ad5x_soak")


def scenario(mod, setup, params, batch=False, cancel=True):
    """Run _PRINT_START_HEAT on a fresh stand-in: (error, trace, log,
    cancel flags seen by the endpoint, status cancel after)"""
    log = Log()
    root = logging.getLogger()
    root.addHandler(log)
    root.setLevel(logging.INFO)
    try:
        p = Printer(batch=batch, cancel=cancel)
        soak = mod.load_config(Section(p))
        p.webhooks.owner = soak
        p.handlers["klippy:connect"]()
        setup(p, soak)
        err = None
        try:
            p.gcode.commands["_PRINT_START_HEAT"](GCmd(params))
        except (CommandError, ConfigError) as e:
            err = (type(e).__name__, str(e))
        seen = []
        ep = p.webhooks._endpoints.get("pause_resume/cancel")
        if ep is not None:
            ep(seen)
        return (err, p.trace, log.lines, seen,
                soak.get_status(0)['cancel'])
    finally:
        root.removeHandler(log)
        root.setLevel(logging.WARNING)


def nothing(p, soak):
    pass


def bed(target):
    def setup(p, soak):
        p.heater_objs['heater_bed'].target = target
    return setup


def cancel_at(t, target=60.):
    def setup(p, soak):
        p.heater_objs['heater_bed'].target = target

        def tick(now):
            if now > t:
                # a cancel arriving: as the wrapped endpoint's flag
                if hasattr(soak, "cancel_watch"):
                    soak.cancel_watch.active = True
                else:
                    soak.cancel = True
        p.on_tick = tick
    return setup


def shutdown_at(t):
    def setup(p, soak):
        p.heater_objs['heater_bed'].target = 200.

        def tick(now):
            if now > t:
                p.shutdown = True
        p.on_tick = tick
    return setup


def hot(p, soak):
    h = p.heater_objs['heater_bed']
    h.temp, h.target = 90., 0.


SCENARIOS = [
    ("MINIMUM: until the bed is there", bed(60.),
     {'HEATER': 'heater_bed', 'MINIMUM': '59'}, {}),
    ("MAXIMUM: a cooling wait", hot,
     {'HEATER': 'heater_bed', 'MAXIMUM': '40'}, {}),
    ("MINIMUM and MAXIMUM", bed(60.),
     {'HEATER': 'heater_bed', 'MINIMUM': '30', 'MAXIMUM': '50'}, {}),
    ("M109's wait: settled at the target", bed(60.),
     {'HEATER': 'heater_bed'}, {}),
    ("M109's wait without a target: at once", nothing,
     {'HEATER': 'extruder'}, {}),
    ("a cancel ends the wait", cancel_at(102.),
     {'HEATER': 'heater_bed', 'MINIMUM': '199'}, {}),
    ("a cancel before the wait", cancel_at(0.),
     {'HEATER': 'heater_bed', 'MINIMUM': '199'}, {}),
    ("a shutdown ends the wait", shutdown_at(103.),
     {'HEATER': 'heater_bed'}, {}),
    ("an unknown heater: a command error", nothing,
     {'HEATER': 'nope'}, {}),
    ("no HEATER: a command error", nothing, {}, {}),
    ("batch mode: at once", bed(60.),
     {'HEATER': 'heater_bed', 'MINIMUM': '59'}, {'batch': True}),
    ("no cancel endpoint: logged, not wrapped", bed(60.),
     {'HEATER': 'heater_bed', 'MINIMUM': '59'}, {'cancel': False}),
]

with tempfile.TemporaryDirectory() as tmp:
    old = base_soak(tmp)
    for name, setup, params, kw in SCENARIOS:
        a = scenario(old, setup, params, **kw)
        b = scenario(new, setup, params, **kw)
        check("ad5x_soak as %s's: %s" % (BASE, name), a == b,
              "%s\n/\n%s" % (a, b))
    # the scenarios do what they say (not two equally broken copies)
    err, trace, log, seen, after = scenario(
        new, cancel_at(102.), {'HEATER': 'heater_bed', 'MINIMUM': '199'})
    check("a cancel: 'Print start cancelled' within a second",
          err == ("CommandError", "Print start cancelled")
          and sum(1 for t in trace if t[0] == "pause") <= 4, (err, trace))
    err, trace, log, seen, after = scenario(
        new, bed(60.), {'HEATER': 'heater_bed', 'MINIMUM': '59'})
    check("the endpoint: cancel true while the original runs, false after",
          seen == [True] and after is False, (seen, after))
    err, trace, log, seen, after = scenario(
        new, shutdown_at(103.), {'HEATER': 'heater_bed'})
    check("a shutdown: 'Shutdown while heating'",
          err == ("CommandError", "Shutdown while heating"), err)
    err, trace, log, seen, after = scenario(
        new, bed(60.), {'HEATER': 'heater_bed', 'MINIMUM': '59'},
        cancel=False)
    check("no endpoint: one log line naming ad5x_soak",
          seen == [] and log == ["ad5x_soak: no pause_resume/cancel"
                                 " endpoint; a cancel waits for the print"
                                 " start to end"], (seen, log))

# kiln_print_start on its own
p = Printer()
w = kps.CancelWatch(p, "x")
w.check(CommandError)
check("CancelWatch.check: nothing without a cancel", True)
w.active = True
try:
    w.check(CommandError)
    check("CancelWatch.check raises the error given", False)
except CommandError as e:
    check("CancelWatch.check raises the error given",
          str(e) == "Print start cancelled")
p = Printer()
p.objects.pop('webhooks')
kps.CancelWatch(p, "x").hook()
check("CancelWatch.hook without webhooks: nothing", True)
p = Printer()
h = p.heater_objs['heater_bed']
h.target = 60.
kps.wait_heater(p, h, lambda: None, CommandError, minimum=59.)
check("wait_heater MINIMUM: returns at the temperature, a pause a second",
      h.temp >= 59. and [t for t in p.trace if t[0] == "pause"]
      == [("pause", 101. + i) for i in range(4)], p.trace)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
