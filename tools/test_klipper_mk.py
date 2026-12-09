#!/usr/bin/env python3
"""buildroot/package/klipper/klipper.mk per printer, read by GNU make with
Buildroot's helpers stubbed: the install commands are the same text for
every printer and install klipper/shared (its modules, the plugin
catalog); each printer's one post-install hook installs
klipper/<printer>/extras/*.py into klippy/extras, and is run into a
scratch target as Buildroot would. No module is both shared and a
printer's; the Creator 5's each have their test. The printers are
check_printers.py's. The AD5X image's files are compared with the commit
before the split by tools/test_ad5x_identity.py.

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


def printers():
    out = subprocess.run([sys.executable,
                          os.path.join(ROOT, "tools", "check_printers.py"),
                          "--list"], capture_output=True, text=True,
                         check=True).stdout
    return out.split()


def main():
    if not shutil.which("make"):
        print("skip: no make")
        return 0
    tmp = tempfile.mkdtemp(prefix="kiln-klipper-mk-")
    try:
        ids = printers()
        res = {p: make(tmp, p) for p in ids}
        check("make reads klipper.mk for every printer (%s)"
              % " ".join(ids),
              all(r[0].returncode == 0 for r in res.values()),
              "".join(r[0].stderr for r in res.values()))
        cmds = {r[1]["CMDS"] for r in res.values()}
        cmd = next(iter(cmds))
        check("install commands: the same text for every printer",
              len(cmds) == 1)
        check("install commands: klipper/shared's modules and catalog",
              "$(KLIPPER_KILN)/shared/extras/*.py" in cmd
              and "$(KLIPPER_KILN)/shared/plugin-catalog.json" in cmd)
        check("install commands: no printer's folder or files in them",
              not any("$(KLIPPER_KILN)/%s" % p in cmd for p in ids)
              and "$(KLIPPER_PRINTER)" not in cmd and "creator5" not in cmd
              and "/usr/share/ad5x/config" not in cmd)
        shared = sorted(os.path.basename(f) for f in glob.glob(
            os.path.join(ROOT, "klipper", "shared", "extras", "*.py")))
        check("klipper/shared/extras has modules", len(shared) >= 5, shared)
        for p in ids:
            pr, out, mf, t = res[p]
            src = sorted(os.path.basename(f) for f in glob.glob(
                os.path.join(ROOT, "klipper", p, "extras", "*.py")))
            check("%s: one hook, installing klipper/%s/extras/*.py"
                  % (p, p),
                  out["HOOKS"] == "KLIPPER_INSTALL_PRINTER_EXTRAS"
                  and "/klipper/%s/extras/*.py" % p in out["HOOK"]
                  and "%s/usr/lib/klipper/klippy/extras" % t in out["HOOK"],
                  out)
            r = subprocess.run(["make", "-s", "-f", mf, "run-hook"],
                               capture_output=True, text=True, check=False)
            got = sorted(os.listdir(os.path.join(
                t, "usr/lib/klipper/klippy/extras")))
            check("%s hook run: every module installed, mode 0644" % p,
                  r.returncode == 0 and got == src and src and all(
                      os.stat(os.path.join(t, "usr/lib/klipper/klippy/extras",
                                           f)).st_mode
                      & 0o777 == 0o644 for f in got),
                  "%r %r %s" % (got, src, r.stderr))
            check("%s: no module both shared and the printer's" % p,
                  not set(src) & set(shared), set(src) & set(shared))
        for f in sorted(glob.glob(os.path.join(ROOT, "klipper", "creator5",
                                               "extras", "*.py"))):
            t = os.path.join(ROOT, "tools", "test_" + os.path.basename(f))
            check("Creator 5 module %s has %s" % (os.path.basename(f),
                                                  os.path.relpath(t, ROOT)),
                  os.path.exists(t))
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
