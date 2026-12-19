#!/usr/bin/env python3
"""A plugin for Trinamic X/Y drivers (klipper-phase-correction's kind:
it reads the drivers' registers) declares plugin.json "hardware"
{"requires": ["motion.drivers"], "params": {"motion.drivers.type":
"tmc"}}. On each printer's own device description (buildroot/board/<p>/
device.toml through kiln_device.py json) the plugin manager's groups
(ad5x_plugins.py sort_plugin) show it on the AD5X and the Neptune 4 Max
and hide it on the Creator 5, whose X/Y motors are its own motor
control's.

usage: python3 tools/test_plugin_tmc_drivers.py
"""
import importlib
import logging
import os
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", "common", "extras")]
sys.modules["extras"] = extras
ap = importlib.import_module("extras.ad5x_plugins")

logging.disable(logging.CRITICAL)
fails = 0
TMP = tempfile.mkdtemp()


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def device(printer):
    out = os.path.join(TMP, printer + ".json")
    with open(out, "w") as f:
        subprocess.run([sys.executable, os.path.join(
            ROOT, "buildroot", "board", "common", "kiln_device.py"), "json",
            os.path.join(ROOT, "buildroot", "board", printer,
                         "device.toml")], stdout=f, check=True)
    return ap.read_device(out, os.path.join(TMP, "none.json"),
                          os.path.join(TMP, "none.json"))


hardware, err = ap.parse_hardware({"requires": ["motion.drivers"],
                                   "params": {"motion.drivers.type": "tmc"}})
check("the declaration parses (%s)" % (err,), err is None)
for printer, group in (("ad5x", "fits"), ("neptune4max", "fits"),
                       ("creator5", "other")):
    dev = device(printer)
    srt = ap.sort_plugin(["*"], hardware, dev)
    check("%s: %s (%s)" % (printer, group, srt), srt['group'] == group
          and (group == "fits" or srt['reason'] == "hardware"))
dev = ap.read_device(os.path.join(TMP, "none.json"))
check("the AD5X without a device.json: Trinamic too",
      dev['params'].get('motion.drivers') == {'type': 'tmc'}
      and ap.sort_plugin(["*"], hardware, dev)['group'] == "fits")

print("all passed" if not fails else "%d failed" % (fails,))
sys.exit(1 if fails else 0)
