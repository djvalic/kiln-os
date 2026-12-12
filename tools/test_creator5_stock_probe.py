#!/usr/bin/env python3
"""creator5_stock_probe (klipper/creator5/extras/creator5_stock_probe.py),
with a stand-in printer: at identify it lets the stock toolhead firmware's
probe pin through only when the MCU's dictionary has the stock firmware's
probe commands, and stops Klipper with a config error otherwise; and
probe-stock.cfg, the only file with stock's probe, uses it.

usage: python3 tools/test_creator5_stock_probe.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_stock_probe  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
    pass


class Mcu:
    def __init__(self, commands):
        self.commands = commands

    def try_lookup_command(self, fmt):
        return fmt if fmt in self.commands else None


class Printer:
    config_error = ConfigError

    def __init__(self, objects):
        self.objects, self.handlers = objects, {}

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def register_event_handler(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)


class Config:
    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def get(self, option, default=None):
        return self.options.get(option, default)


STOCK = set(creator5_stock_probe.STOCK_PROBE_CMDS) | {"config_endstop oid=%c"}


def identify(objects, options=None):
    """(error or None, the module)"""
    printer = Printer(objects)
    mod = creator5_stock_probe.load_config(Config(printer, options or {}))
    try:
        for cb in printer.handlers["klippy:mcu_identify"]:
            cb()
    except ConfigError as e:
        return str(e), mod
    return None, mod


err, mod = identify({"mcu eboard": Mcu(STOCK)})
check("stock toolhead firmware: no error", err is None)
check("stock: status says so", mod.get_status() == {"mcu": "eboard",
                                                     "stock_firmware": True})
err, mod = identify({"mcu eboard": Mcu({"config_endstop oid=%c"})})
check("mainline toolhead firmware: config error naming both commands",
      err is not None and "set_trigger_threshold" in err
      and "endstop_recover_state" in err and "PG0" in err
      and mod.get_status()["stock_firmware"] is False)
err, _ = identify(
    {"mcu eboard": Mcu({creator5_stock_probe.STOCK_PROBE_CMDS[0]})})
check("one of the two commands only: config error",
      err is not None and "endstop_recover_state" in err
      and "set_trigger_threshold" not in err)
err, _ = identify({"mcu eboard": Mcu(
    {c.replace("%i", "%u") for c in creator5_stock_probe.STOCK_PROBE_CMDS})})
check("the commands with other parameters: config error", err is not None)
err, _ = identify({})
check("no [mcu eboard]: config error", err is not None and "mcu eboard" in err)
err, _ = identify({"mcu tool": Mcu(STOCK)}, {"mcu": "tool"})
check("mcu: another name", err is None)
err, _ = identify({"mcu": Mcu(STOCK)}, {"mcu": "mcu"})
check("mcu: the main [mcu]", err is None)

# The config files: the probe only in probe-stock.cfg, with the check,
# Z's endstop on it and Z homing
k5 = os.path.join(ROOT, "klipper", "creator5")


def sections(name):
    with open(os.path.join(k5, name)) as f:
        return [ln.strip() for ln in f if ln.startswith("[")]


COMMON = ["[safe_z_home]", "[gcode_macro _KILN_CARRIAGE_EMPTY]",
          "[gcode_macro G28]", "[gcode_macro PROBE]",
          "[gcode_macro PROBE_ACCURACY]", "[gcode_macro PROBE_CALIBRATE]",
          "[gcode_macro BED_MESH_CALIBRATE]"]
check("probe-stock.cfg: the check, the probe, Z's endstop, the shared"
      " homing and guards",
      sections("probe-stock.cfg") == [
          "[creator5_stock_probe]", "[probe]", "[stepper_z]",
          "[include probe-common.cfg]"])
check("probe-kiln.cfg: the pin probe, Z's endstop, the shared homing and"
      " guards",
      sections("probe-kiln.cfg") == [
          "[creator5_pin_probe]", "[stepper_z]", "[include probe-common.cfg]"])
check("probe-common.cfg: Z homing and the carriage guards",
      sections("probe-common.cfg") == COMMON)
with open(os.path.join(k5, "probe-stock.cfg")) as f:
    check("probe-stock.cfg: the stock pin", "pin: ^!eboard:PG0\n" in f.read())
for name in sorted(os.listdir(k5)):
    if name.endswith(".cfg") and name != "probe-stock.cfg":
        with open(os.path.join(k5, name)) as f:
            text = f.read()
        live = [ln for ln in text.splitlines()
                if not ln.lstrip().startswith("#")]
        # probe-kiln.cfg: Kiln's own probe (creator5_pin_probe), never
        # stock's [probe] or its PG0
        endstop_ok = (name == "probe-kiln.cfg"
                      or not any("probe:z_virtual_endstop" in ln
                                 for ln in live))
        check("%s: no [probe], no PG0%s" % (
                  name, "" if name == "probe-kiln.cfg"
                  else ", no probe endstop"),
              "[probe]" not in live and not any("PG0" in ln for ln in live)
              and endstop_ok)

# Every macro name and rename_existing in the Creator 5 configs reaches
# Klipper as itself: its parser takes letters then a number as a classic
# command, so "_C5_X" would run as "_C5" ("Unknown command", only a message:
# the macro's lines after it run without it)
import re
args_r = re.compile('([A-Z_]+|[A-Z*])')


def klipper_cmd(line):
    parts = args_r.split(line.upper())
    return ''.join(parts[1:3]).strip()


for name in sorted(os.listdir(k5)):
    if not name.endswith(".cfg"):
        continue
    with open(os.path.join(k5, name)) as f:
        text = f.read()
    names = re.findall(r"^\[gcode_macro (\S+)\]", text, re.M)
    names += re.findall(r"^rename_existing:\s*(\S+)", text, re.M)
    for n in names:
        traditional = re.match(r"^[A-Z]\d", n.upper()) is not None
        check("%s: %s reaches Klipper as itself" % (name, n),
              traditional or klipper_cmd(n) == n.upper())

# _KILN_CARRIAGE_EMPTY rendered as Klipper renders it: it stops the command
# with a tool on the carriage, and while no switch reads pressed (Klipper
# shows them all released until the first switch report after a restart)
def macro_gcode(cfg, macro):
    with open(os.path.join(k5, cfg)) as f:
        lines = f.read().splitlines()
    i = lines.index("[gcode_macro %s]" % macro) + 1
    while not lines[i].startswith("gcode:"):
        i += 1
    body = []
    for ln in lines[i + 1:]:
        if ln and not ln[0].isspace():
            break
        body.append(ln)
    return "\n".join(body)


try:
    import jinja2
except ImportError:
    jinja2 = None
    print("skip _KILN_CARRIAGE_EMPTY render (no jinja2)")
if jinja2 is not None:
    class MacroError(Exception):
        pass

    def raise_error(msg):
        raise MacroError(msg)

    env = jinja2.Environment('{%', '%}', '{', '}',
                             extensions=['jinja2.ext.do'])
    guard = env.from_string(macro_gcode("probe-common.cfg",
                                        "_KILN_CARRIAGE_EMPTY"))

    def guard_says(dock, grip):
        printer = {}
        for n in range(4):
            printer['gcode_button dock_t%d' % n] = {
                'state': 'PRESSED' if n in dock else 'RELEASED'}
            printer['gcode_button grip_t%d' % n] = {
                'state': 'PRESSED' if n in grip else 'RELEASED'}
        try:
            guard.render(printer=printer, params={'CMD': 'PROBE'},
                         action_raise_error=raise_error)
        except MacroError as e:
            return str(e)
        return None

    check("_KILN_CARRIAGE_EMPTY: all four docked, it runs",
          guard_says({0, 1, 2, 3}, set()) is None)
    said = guard_says({0, 2, 3}, {1}) or ""
    check("_KILN_CARRIAGE_EMPTY: T1 on the carriage, it stops",
          said.startswith("PROBE: T1 is on the carriage"))
    said = guard_says(set(), set()) or ""
    check("_KILN_CARRIAGE_EMPTY: no switch pressed (not reported yet), it"
          " stops", said.startswith("PROBE: T0 reads neither"))
    said = guard_says({0, 1, 3}, set()) or ""
    check("_KILN_CARRIAGE_EMPTY: T2 neither docked nor on the carriage, it"
          " stops", said.startswith("PROBE: T2 reads neither"))
    said = guard_says({0, 1, 2, 3}, {3}) or ""
    check("_KILN_CARRIAGE_EMPTY: T3 docked and on the carriage, it stops",
          said.startswith("PROBE: T3 reads both"))
    said = guard_says({0, 1, 3}, {2}) or ""
    check("_KILN_CARRIAGE_EMPTY: T2 on the carriage, the rest docked, it"
          " stops", said.startswith("PROBE: T2 is on the carriage"))

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
