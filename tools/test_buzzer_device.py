#!/usr/bin/env python3
# The buzzer's PWM channel from the printer's description (docs/sound.md,
# docs/devices.md): lib/device.sh's kiln_feature_param reads device.json
# feature_params as kiln_device.py writes it, S35ad5x-sound writes
# PWM=pwmchip<chip>/pwm<channel> from it, and S70helixscreen's line turns
# that into HELIX_PWM_SOUND=<chip>:<channel>. Every device.toml in
# buildroot/board: the values it gives. The AD5X and the Creator 5: chip 0,
# channel 13, as before the description had them. A description without
# them (or no device.json): the same 0 and 13.
#
#   tools/test_buzzer_device.py [--shell SH]
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "buildroot", "package", "ad5x-system")
LIB = os.path.join(PKG, "lib")
KD = os.path.join(ROOT, "buildroot", "board", "common", "kiln_device.py")
S70 = os.path.join(PKG, "init.d", "S70helixscreen")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond:
        fails += 1
        if detail:
            print("     " + detail)


def param(shell, jfile, feature, name, default):
    script = ('. "%s/device.sh"; kiln_feature_param "$1" "$2" "$3"; '
              'echo "rc=$?"' % LIB)
    env = dict(os.environ, KILN_DEVICE_JSON=jfile)
    out = subprocess.run([shell, "-c", script, "sh", feature, name, default],
                         env=env, capture_output=True, text=True,
                         check=False).stdout
    lines = out.strip().split("\n")
    return lines[0], lines[-1]


def read(path):
    with open(path) as f:
        return f.read()


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def sed_n(script, path):
    return subprocess.run(["sed", "-n", script, path], capture_output=True,
                          text=True, check=False).stdout.strip()


def helix_line():
    """S70helixscreen's sed line that turns the conf into N:M"""
    text = read(S70)
    m = re.search(r"pwm=\$\(sed -n '([^']*)'", text)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shell", default="sh")
    a = ap.parse_args()
    sed = helix_line()
    check("S70helixscreen: has the PWM= line", sed is not None)
    with tempfile.TemporaryDirectory() as tmp:
        for toml in sorted(glob.glob(os.path.join(
                ROOT, "buildroot", "board", "*", "device.toml"))):
            dev = os.path.basename(os.path.dirname(toml))
            jfile = os.path.join(tmp, dev + ".json")
            out = subprocess.run([sys.executable, KD, "json", toml],
                                 capture_output=True, text=True, check=True)
            write(jfile, out.stdout)
            want = json.loads(out.stdout).get("feature_params", {}).get(
                "sound.buzzer", {})
            chip, rc1 = param(a.shell, jfile, "sound.buzzer", "pwm_chip", "0")
            ch, rc2 = param(a.shell, jfile, "sound.buzzer", "pwm_channel",
                            "13")
            check("%s: chip %s channel %s, as device.json says"
                  % (dev, chip, ch),
                  chip == str(want.get("pwm_chip", 0))
                  and ch == str(want.get("pwm_channel", 13)))
            if dev in ("ad5x", "creator5"):
                check("%s: chip 0, channel 13 (PC12, PWM 13)" % dev,
                      (chip, ch, rc1, rc2) == ("0", "13", "rc=0", "rc=0"))
            # another feature's parameter, next to it
            if "filament.lanes" in json.loads(out.stdout).get(
                    "feature_params", {}):
                n, _ = param(a.shell, jfile, "filament.lanes", "count", "x")
                check("%s: filament.lanes count %s" % (dev, n),
                      n == str(json.loads(out.stdout)["feature_params"]
                               ["filament.lanes"]["count"]))
            conf = os.path.join(tmp, dev + ".conf")
            write(conf, "PWM=pwmchip%s/pwm%s\n" % (chip, ch))
            got = sed_n(sed, conf)
            check("%s: HELIX_PWM_SOUND=%s" % (dev, got),
                  got == "%s:%s" % (chip, ch))
        # no parameters, no file: the defaults, status 1
        nop = os.path.join(tmp, "none.json")
        write(nop, json.dumps({"feature_params": {}, "features": {
            "sound.buzzer": True}}, indent=2) + "\n")
        for jf, what in ((nop, "no feature_params"),
                         (os.path.join(tmp, "missing.json"), "no device.json")):
            v, rc = param(a.shell, jf, "sound.buzzer", "pwm_channel", "13")
            check("%s: the default 13, status 1" % what,
                  (v, rc) == ("13", "rc=1"))
        # the AD5X's conf from before (pwmchip0/pwm13) still gives 0:13
        old = os.path.join(tmp, "old.conf")
        write(old, "PWM=pwmchip0/pwm13\n")
        got = sed_n(sed, old)
        check("conf PWM=pwmchip0/pwm13: HELIX_PWM_SOUND=0:13", got == "0:13")
        bad = os.path.join(tmp, "bad.conf")
        write(bad, "ALSA=default\n")
        got = sed_n(sed, bad)
        check("conf without PWM=: no HELIX_PWM_SOUND", got == "")
    print("all passed" if not fails else "%d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
