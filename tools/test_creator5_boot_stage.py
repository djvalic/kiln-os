#!/usr/bin/env python3
"""creator5_boot_stage (klipper/creator5/extras/creator5_boot_stage.py),
the hook that runs kiln-boards-wake after a FIRMWARE_RESTART, with a
stand-in printer and a stand-in waker: its config checks, that the waker
runs only on the disconnect that follows a firmware restart (never on a
plain RESTART or exit), with the configured boards, and that a failing,
missing or hanging waker is logged, never raised.

usage: python3 tools/test_creator5_boot_stage.py
"""
import logging
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_boot_stage  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
    pass


class Printer:
    def __init__(self):
        self.handlers = {}

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)

    def send_event(self, event):
        for cb in self.handlers.get(event, []):
            cb()


class Config:
    error = ConfigError

    def __init__(self, options, sections=("mcu levelboard",)):
        self.printer = Printer()
        self.options, self.sections = options, sections

    def get_printer(self):
        return self.printer

    def get_name(self):
        return "creator5_boot_stage"

    def has_section(self, name):
        return name in self.sections

    def getlist(self, option, default):
        if option not in self.options:
            return default
        value = self.options[option].strip()
        return [p.strip() for p in value.split(",")] if value else []


class Records(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append((record.levelname, record.getMessage()))


log = Records()
logging.getLogger().addHandler(log)
logging.getLogger().setLevel(logging.INFO)

tmp = tempfile.mkdtemp()
calls = os.path.join(tmp, "calls")
waker = os.path.join(tmp, "kiln-boards-wake")
with open(waker, "w") as f:
    f.write('#!/bin/sh\necho "$*" >> %s\necho "levelboard /dev/ttyS7 started"\n'
            '[ -n "$SLEEP" ] && sleep "$SLEEP"\nexit "${RC:-0}"\n' % calls)
os.chmod(waker, 0o755)
creator5_boot_stage.WAKER = waker


def runs():
    if not os.path.exists(calls):
        return []
    with open(calls) as f:
        lines = f.read().splitlines()
    os.unlink(calls)
    return lines


def load(options, sections=("mcu levelboard",)):
    cfg = Config(options, sections)
    obj = creator5_boot_stage.load_config(cfg)
    return cfg.printer, obj


def refused(options, sections=("mcu levelboard",)):
    try:
        load(options, sections)
    except ConfigError:
        return True
    return False


# config
printer, obj = load({})
check("default: the level board", list(obj.mcus) == ["levelboard"])
check("unknown board refused", refused({"mcus": "mcu"}))
check("empty list refused", refused({"mcus": ""}))
check("board without [mcu] refused", refused({"mcus": "eboard"}))
check("two boards with sections", not refused(
    {"mcus": "levelboard, eboard"}, ("mcu levelboard", "mcu eboard")))

# a plain RESTART or exit: disconnect alone runs nothing
printer, obj = load({})
printer.send_event("klippy:disconnect")
check("disconnect alone: no waker", runs() == [])

# FIRMWARE_RESTART: nothing at the restart event, the waker at disconnect
printer.send_event("klippy:firmware_restart")
check("firmware restart: not yet (ports still open)", runs() == [])
printer.send_event("klippy:disconnect")
check("then disconnect: waker for the level board",
      runs() == ["--board levelboard"])
check("its output in the log", ("INFO", "creator5_boot_stage: levelboard "
      "/dev/ttyS7 started") in log.lines)
printer.send_event("klippy:disconnect")
check("once per firmware restart", runs() == [])

# the order klippy calls them in, with an MCU's handlers registered first
order = []
p = Printer()
p.register_event_handler("klippy:firmware_restart",
                         lambda: order.append("mcu reset"))
p.register_event_handler("klippy:disconnect",
                         lambda: order.append("mcu closed"))
cfg = Config({})
cfg.printer = p
creator5_boot_stage.load_config(cfg)
p.register_event_handler("klippy:disconnect",
                         lambda: order.append(runs() and "waker ran"))
p.send_event("klippy:firmware_restart")
p.send_event("klippy:disconnect")
check("after the MCU's reset and close",
      order == ["mcu reset", "mcu closed", "waker ran"])

# several boards
printer, obj = load({"mcus": "levelboard, eheaterboard"},
                    ("mcu levelboard", "mcu eheaterboard"))
printer.send_event("klippy:firmware_restart")
printer.send_event("klippy:disconnect")
check("two boards: both named",
      runs() == ["--board levelboard --board eheaterboard"])

# failures: logged, never raised
os.environ["RC"] = "4"
printer.send_event("klippy:firmware_restart")
printer.send_event("klippy:disconnect")
check("waker exit 4: warning logged", any(
    lvl == "WARNING" and "exited 4" in m for lvl, m in log.lines))
del os.environ["RC"]
runs()

os.environ["SLEEP"] = "3"
creator5_boot_stage.TIMEOUT = 0.5
printer.send_event("klippy:firmware_restart")
try:
    printer.send_event("klippy:disconnect")
    raised = False
except Exception:
    raised = True
check("hanging waker: timeout logged, not raised", not raised and any(
    lvl == "ERROR" and "failed" in m for lvl, m in log.lines))
del os.environ["SLEEP"]
runs()

creator5_boot_stage.WAKER = os.path.join(tmp, "missing")
log.lines.clear()
printer.send_event("klippy:firmware_restart")
printer.send_event("klippy:disconnect")
check("missing waker: error logged, not raised",
      any(lvl == "ERROR" for lvl, m in log.lines))

os.unlink(waker)
os.rmdir(tmp)
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
