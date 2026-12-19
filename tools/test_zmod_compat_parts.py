#!/usr/bin/env python3
"""zmod-compat's parts (klipper/plugins/zmod-compat, plugin.json "parts"):
on each printer's own device description (buildroot/board/<printer>/
device.toml through kiln_device.py json) the plugin manager loads the
AD5X's macros (ad5x.cfg, filament.ifs) on the AD5X only, the Creator 5's
START_PRINT and END_PRINT (creator5.cfg, tool.multi) on the Creator 5
only; ad5x.cfg is the plugin.cfg it was, so nothing changes on the AD5X;
the Creator 5's core config has no zMod names left.

usage: python3 tools/test_zmod_compat_parts.py
"""
import configparser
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
SHIPPED = os.path.join(ROOT, "klipper", "plugins")
PLUGIN = os.path.join(SHIPPED, "zmod-compat")
# zmod-compat's plugin.cfg before the split
BASE = "origin/creator5-rc6"

logging.disable(logging.CRITICAL)
fails = 0
TMP = tempfile.mkdtemp()


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def sections(path=None, text=None):
    if text is None:
        with open(path) as f:
            text = f.read()
    text = "\n".join(line.split('#', 1)[0] for line in text.split('\n'))
    p = configparser.RawConfigParser(strict=False,
                                     inline_comment_prefixes=(';', '#'))
    p.read_string(text)
    return p.sections()


def device(printer):
    out = os.path.join(TMP, printer + ".json")
    with open(out, "w") as f:
        subprocess.run([sys.executable, os.path.join(
            ROOT, "buildroot", "board", "common", "kiln_device.py"), "json",
            os.path.join(ROOT, "buildroot", "board", printer,
                         "device.toml")], stdout=f, check=True)
    return ap.read_device(out, os.path.join(TMP, "none.json"),
                          os.path.join(TMP, "none.json"))


def on(printer):
    dev = device(printer)
    user = os.path.join(TMP, printer + "-user")
    os.makedirs(user, exist_ok=True)
    found = ap.scan(SHIPPED, user, roots_dir=os.path.join(TMP, "roots"),
                    catalog_file=os.path.join(TMP, "none.json"), device=dev)
    cfg = os.path.join(TMP, printer + "-plugins.cfg")
    with open(cfg, "w") as f:
        f.write("[include %s/zmod-compat/plugi[n].cfg]\n" % (SHIPPED,))
    active, skipped, _, text = ap.write_active(
        cfg, SHIPPED, user, found=found, device=dev)
    return found['zmod-compat'], active, skipped, text


info, active, skipped, text = on("ad5x")
check("AD5X: loads, no error, not blocked (%s %s)" % (info['error'],
                                                     info['blocked']),
      not info['error'] and not info['blocked'] and active == ['zmod-compat'])
check("AD5X: only ad5x.cfg (%s)" % (info['parts_on'],),
      info['parts_on'] == ['ad5x.cfg'])
check("AD5X: plugins-active.cfg includes ad5x.cfg, not creator5.cfg",
      "zmod-compat/ad5x.cfg" in text and "creator5.cfg" not in text)
info, active, skipped, text = on("creator5")
check("Creator 5: loads, no error, not blocked (%s %s)"
      % (info['error'], info['blocked']),
      not info['error'] and not info['blocked'] and active == ['zmod-compat'])
check("Creator 5: only creator5.cfg (%s)" % (info['parts_on'],),
      info['parts_on'] == ['creator5.cfg'])
check("Creator 5: plugins-active.cfg includes creator5.cfg, not ad5x.cfg",
      "zmod-compat/creator5.cfg" in text and "ad5x.cfg" not in text)
check("AD5X without a device.json (the fallback): ad5x.cfg",
      ap.parts_on(info, ap.read_device(os.path.join(TMP, "none.json")))
      == ['ad5x.cfg'])

res = subprocess.run(["git", "-C", ROOT, "show",
                      BASE + ":klipper/plugins/zmod-compat/plugin.cfg"],
                     capture_output=True, text=True, check=False)
with open(os.path.join(PLUGIN, "ad5x.cfg")) as f:
    new = f.read()
if res.returncode:
    print("skip ad5x.cfg against the old plugin.cfg: no %s here" % (BASE,))
else:
    old = res.stdout
    check("ad5x.cfg: the old plugin.cfg's sections, in order",
          sections(text=old) == sections(text=new))
    check("ad5x.cfg: the old plugin.cfg's text below its first line",
          old.split('\n', 1)[1] == new.split('\n', 2)[2])
check("plugin.cfg: no section left", sections(os.path.join(PLUGIN,
                                                        "plugin.cfg")) == [])
c5 = sections(os.path.join(PLUGIN, "creator5.cfg"))
check("creator5.cfg: START_PRINT and END_PRINT (%s)" % (c5,),
      c5 == ['gcode_macro START_PRINT', 'gcode_macro END_PRINT'])
core = sections(os.path.join(ROOT, "klipper", "creator5", "print.cfg"))
check("the Creator 5's print.cfg: no START_PRINT or END_PRINT",
      'gcode_macro START_PRINT' not in core
      and 'gcode_macro END_PRINT' not in core)
check("reserved names are checked in parts too",
      ap.reserved_names(PLUGIN, parts=['ad5x.cfg', 'creator5.cfg']) == [])

print("all passed" if not fails else "%d failed" % (fails,))
sys.exit(1 if fails else 0)
