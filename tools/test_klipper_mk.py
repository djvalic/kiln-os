#!/usr/bin/env python3
"""buildroot/package/klipper/klipper.mk per printer, read by GNU make with
Buildroot's helpers stubbed: the install commands are the same text for
the AD5X and the Creator 5 (the AD5X's), the AD5X gets no post-install
hook, and the Creator 5's one hook installs klipper/creator5/extras/*.py
(every module there, each with its test) into klippy/extras. Then the
hook is run into a scratch target as Buildroot would.

usage: python3 tools/test_klipper_mk.py
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MK = os.path.join(ROOT, "buildroot", "package", "klipper", "klipper.mk")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


HARNESS = """\
qstrip = $(strip $(subst ",,$(1)))
github = https://github.com/$(1)/$(2)/$(3)
generic-package =
INSTALL = install
TARGET_DIR = {target}
BR2_EXTERNAL_AD5X_PATH = {ext}
BR2_KILN_PRINTER = "{printer}"
include {mk}
$(info CMDS<<$(value KLIPPER_INSTALL_TARGET_CMDS)>>)
$(info HOOKS<<$(strip $(KLIPPER_POST_INSTALL_TARGET_HOOKS))>>)
$(info HOOK<<$(KLIPPER_INSTALL_PRINTER_EXTRAS)>>)
all: ; @:
run-hook: ; $(KLIPPER_INSTALL_PRINTER_EXTRAS)
"""


def make(tmp, printer, target="all"):
    t = os.path.join(tmp, printer)
    os.makedirs(os.path.join(t, "usr/lib/klipper/klippy/extras"), exist_ok=True)
    mf = os.path.join(tmp, "Makefile." + printer)
    with open(mf, "w") as f:
        f.write(HARNESS.format(target=t, ext=os.path.join(ROOT, "buildroot"),
                               printer=printer, mk=MK))
    p = subprocess.run(["make", "-s", "-f", mf, target], capture_output=True,
                       text=True, check=False)
    out = {}
    for key in ("CMDS", "HOOKS", "HOOK"):
        a = p.stdout.index(key + "<<") + len(key) + 2
        out[key] = p.stdout[a:p.stdout.index(">>", a)]
    return p, out, mf, t


def main():
    if not shutil.which("make"):
        print("skip: no make")
        return 0
    tmp = tempfile.mkdtemp(prefix="kiln-klipper-mk-")
    try:
        pa, ad5x, _, ta = make(tmp, "ad5x")
        pc, c5, mfc, tc = make(tmp, "creator5")
        check("make reads klipper.mk for both", pa.returncode == 0
              and pc.returncode == 0, pa.stderr + pc.stderr)
        check("install commands: the same text for both printers",
              ad5x["CMDS"] == c5["CMDS"] and "extras/*.py" in ad5x["CMDS"])
        check("install commands: no printer folder in them",
              "creator5" not in ad5x["CMDS"])
        check("AD5X: no post-install hook, nothing of the Creator 5's",
              ad5x["HOOKS"] == "" and ad5x["HOOK"].strip() == "")
        check("Creator 5: one hook, installing klipper/creator5/extras/*.py",
              c5["HOOKS"] == "KLIPPER_INSTALL_PRINTER_EXTRAS"
              and "/klipper/creator5/extras/*.py" in c5["HOOK"]
              and "%s/usr/lib/klipper/klippy/extras" % tc in c5["HOOK"], c5)
        p = subprocess.run(["make", "-s", "-f", mfc, "run-hook"],
                           capture_output=True, text=True, check=False)
        src = sorted(os.path.basename(f) for f in glob.glob(
            os.path.join(ROOT, "klipper", "creator5", "extras", "*.py")))
        got = sorted(os.listdir(
            os.path.join(tc, "usr/lib/klipper/klippy/extras")))
        check("Creator 5 hook run: every module installed", p.returncode == 0
              and got == src and len(src) >= 4,
              "%r %r %s" % (got, src, p.stderr))
        check("Creator 5 hook run: mode 0644", all(
            os.stat(os.path.join(tc, "usr/lib/klipper/klippy/extras", f))
            .st_mode & 0o777 == 0o644 for f in got))
        for f in src:
            t = os.path.join(ROOT, "tools", "test_" + f)
            check("Creator 5 module %s has %s" % (f, os.path.relpath(t, ROOT)),
                  os.path.exists(t))
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
