#!/usr/bin/env python3
"""creator5_stock_probe (klipper/creator5/extras/creator5_stock_probe.py),
with a stand-in printer: at identify it lets the stock toolhead firmware's
probe pin through only when the MCU's dictionary has the stock firmware's
probe commands, and stops Klipper with a config error otherwise; and
probe-stock.cfg, the only file with the probe, uses it.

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


ps = sections("probe-stock.cfg")
check("probe-stock.cfg: the check, the probe, Z's endstop and homing",
      ps == ["[creator5_stock_probe]", "[probe]", "[stepper_z]",
             "[safe_z_home]", "[gcode_macro G28]"])
with open(os.path.join(k5, "probe-stock.cfg")) as f:
    check("probe-stock.cfg: the stock pin", "pin: ^!eboard:PG0\n" in f.read())
for name in sorted(os.listdir(k5)):
    if name.endswith(".cfg") and name != "probe-stock.cfg":
        with open(os.path.join(k5, name)) as f:
            text = f.read()
        live = [ln for ln in text.splitlines()
                if not ln.lstrip().startswith("#")]
        check("%s: no [probe], no PG0, no probe endstop" % name,
              "[probe]" not in live and not any("PG0" in ln for ln in live)
              and not any("probe:z_virtual_endstop" in ln for ln in live))

print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)
