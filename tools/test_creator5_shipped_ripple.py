#!/usr/bin/env python3
# creator5.cfg ships default_ripple_2 to _8 for X, Y and Z (measured on
# our printer: a start for every Creator 5). Each parses with
# creator5_motor's own parser and stays within the firmware's limit; the 1x
# term and sense_offset (each board's current sense) are never shipped, and
# neither is a bare ripple_N: SAVE_CONFIG writes those, and Klipper refuses
# to save an option an included file sets. A printer's own ripple_N wins
# over the default.
import configparser
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_motor as cm  # noqa: E402

cp = configparser.RawConfigParser(strict=False,
                                  inline_comment_prefixes=("#",))
cp.read(os.path.join(ROOT, "klipper", "creator5", "creator5.cfg"))
klass = next(v for v in vars(cm).values()
             if isinstance(v, type) and hasattr(v, "parse_ripple_schedule"))

fails = []
for st in ("stepper_x", "stepper_y", "stepper_z"):
    sec = "creator5_motor %s" % (st,)
    if not cp.has_section(sec):
        fails.append("%s missing" % (sec,))
        continue
    for opt in ("default_ripple_1", "sense_offset"):
        if cp.has_option(sec, opt):
            fails.append("%s: %s is each board's own, not shipped"
                         % (sec, opt))
    for k in range(1, 9):
        if cp.has_option(sec, "ripple_%d" % (k,)):
            fails.append("%s: ripple_%d would block SAVE_CONFIG"
                         " (default_ripple_%d)" % (sec, k, k))
    for k in range(2, 9):
        opt = "default_ripple_%d" % (k,)
        if not cp.has_option(sec, opt):
            fails.append("%s: %s missing" % (sec, opt))
            continue
        try:
            knots = klass.parse_ripple_schedule(cp.get(sec, opt))
        except ValueError as e:
            fails.append("%s %s: %s" % (sec, opt, e))
            continue
        if len(knots) < 2:
            fails.append("%s %s: %d speeds" % (sec, opt, len(knots)))



class FakeConfig:
    def __init__(self, opts):
        self.opts, self.read = opts, set()

    def get(self, name, default=None):
        self.read.add(name)
        return self.opts.get(name, default)

    def error(self, msg):
        return ValueError(msg)


both = FakeConfig({"ripple_2": "10: 1, 2", "default_ripple_2": "10: 5, 6"})
own = klass._read_ripple(both, 2)
if "default_ripple_2" not in both.read:
    fails.append("default_ripple_2 unread when ripple_2 is set: Klipper"
                 " then rejects it as an invalid option")
dflt = klass._read_ripple(FakeConfig({"default_ripple_2": "10: 5, 6"}), 2)
none = klass._read_ripple(FakeConfig({}), 2)
if own[1][0][1] != (1., 2.):
    fails.append("a printer's own ripple_2 must win: %r" % (own,))
if dflt[1][0][1] != (5., 6.):
    fails.append("default_ripple_2 unused when ripple_2 is unset: %r"
                 % (dflt,))
if none[1]:
    fails.append("no terms: %r" % (none,))

for f in fails:
    print("FAIL:", f)
print("%d failures" % (len(fails),) if fails else "ok")
sys.exit(1 if fails else 0)
