#!/usr/bin/env python3
# The Creator 5's purge spot never moves toward the docked T3: at the
# factory spot (X 274, Y 250) the head is already a few mm from it (checked
# on the printer 2026-12-19). creator5.cfg's [purge_box] ranges keep the
# spot at Y 250 or above with X fixed, and the wiper's keep_out in print.cfg
# runs to that same edge.
import configparser
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "klipper", "creator5")


def section(path, name):
    cp = configparser.RawConfigParser(strict=False,
                                      inline_comment_prefixes=("#",))
    text, keep = [], False
    with open(path) as f:
        for line in f:
            if line.startswith("["):
                keep = line.strip() == "[%s]" % (name,)
            if keep:
                text.append(line)
    cp.read_string("".join(text))
    return cp[name]


def nums(value):
    return [float(v)
            for v in value.replace("\n", " ").replace(",", " ").split()]


fails = []
box = section(os.path.join(DIR, "creator5.cfg"), "purge_box")
x, y = float(box["x"]), float(box["y"])
lo_x, hi_x = nums(box.get("offset_x", "-10, 10"))
lo_y, hi_y = nums(box.get("offset_y", "-10, 10"))
if (x, y) != (274., 250.):
    fails.append("factory spot moved to X%g Y%g: check its gap to T3 on the"
                 " printer first" % (x, y))
if y + lo_y < 250.:
    fails.append("purge spot can go to Y %g, toward the docked T3"
                 % (y + lo_y,))
if (lo_x, hi_x) != (0., 0.):
    fails.append("purge spot X range %g..%g: X spots are not measured"
                 % (lo_x, hi_x))
wipe = section(os.path.join(DIR, "print.cfg"), "kiln_nozzle_wipe")
ko = nums(wipe["keep_out"])
if ko[3] != y + lo_y:
    fails.append("wiper keep_out ends at Y %g, purge spot's lowest Y is %g"
                 % (ko[3], y + lo_y))

for f in fails:
    print("FAIL:", f)
print("%d failures" % (len(fails),) if fails else "ok")
sys.exit(1 if fails else 0)
