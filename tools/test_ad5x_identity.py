#!/usr/bin/env python3
"""The AD5X image's own files, side by side with a base commit.

Builds, for a base commit and for this tree, the part of a printer's root
that Kiln's own build steps make, the way Buildroot runs them:

  1. klipper.mk's install commands and post-install hooks (a stand-in
     Klipper source: klippy/, config/, docs/);
  2. ad5x-system.mk's install commands and its target-finalize hook;
  3. the root overlay (BR2_ROOTFS_OVERLAY, copied as Buildroot does);
  4. every BR2_ROOTFS_POST_BUILD_SCRIPT, in order, with BR2_CONFIG,
     BR2_EXTERNAL_AD5X_PATH and HOST_DIR as Buildroot sets them;

and the recovery image's (ad5x-recovery.mk, its overlay, its post-build).
Everything else in an image comes from packages Kiln doesn't change here.
Both trees are plain copies without git (so the build's commit reads
"unknown" in both), built with the same AD5X_VERSION and date, with and
without a recovery OS image to include.

Then compares file lists, types, modes, link targets and contents. The
AD5X's and the recovery OS's must be identical; the files the defconfigs
name (users table, BusyBox fragment, patch folders) must have the same
contents. The Creator 5's differences are printed (they are allowed: its
image isn't released), unless --strict-creator5.

usage: python3 tools/test_ad5x_identity.py [BASE]   (default: e558870,
       upstream's v1.3.0-rc3, the base of the Creator 5 work)
Needs: git, GNU make, rsync, python3 with PIL (make_install_screens.py).
"""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "e558870"
# Differences from BASE in the AD5X image that were reviewed and are on
# purpose: path in the image -> why. Keep this empty unless a change says
# so in its commit message.
AD5X_ALLOWED = {
    "usr/bin/ad5x-flash-iap":
        "flash_iap.py with the Creator 5's boards; the AD5X's path is proven "
        "the same side by side by test_flash_iap.py",
    # lib/printer.sh: KILN_CODENAME and kiln_creator5 for the Creator 5's
    # scripts, and Creator5Pro counted as the creator5 family. The AD5X
    # behaves the same: tools/test_printer_sh.py (printer.sh against its
    # frozen copy, every AD5X-only script the same)
    # slot_scripts: the boot slot scripts' gate, true on the AD5X as
    # ad5x_only (tools/test_printer_gate.py)
    "usr/lib/ad5x/printer.sh":
        "KILN_CODENAME, kiln_creator5 and slot_scripts added; the AD5X's"
        " answers the same",
    # The boot slot scripts also run on an installed Creator 5
    # (docs/creator5/install.md): gated with slot_scripts, and S00 has the
    # Creator 5's own pass on the stock kernel, one line that is false on
    # the AD5X. tools/test_printer_gate.py: on the AD5X every slot, kernel
    # and exit status runs, prints and traces as the script without its
    # gate; tools/test_c5_stock_pass.py: no Creator 5 pass on the AD5X.
    "etc/init.d/S00ad5x-kernel":
        "slot_scripts gate; the Creator 5's stock-kernel pass (not on the"
        " AD5X: test_printer_gate.py, test_c5_stock_pass.py)",
    # kiln_mem and the jump moved out of S00ad5x-kernel into a library the
    # Creator 5's recovery OS shares. test_c5_stock_pass.py's AD5X case
    # passes the same against the S00 from before the move (commit 171e381).
    # chain_jump also takes the module's name (the Creator 5 recovery's
    # bench start of U-Boot proper); without one it is chainload as before
    "usr/lib/ad5x/chainload.sh":
        "kiln_mem, chain_krp, chain_jump out of S00ad5x-kernel, unchanged"
        " for the AD5X (test_c5_stock_pass.py)",
    "etc/init.d/S01ad5x-tryboot":
        "slot_scripts gate (an installed Creator 5 too); the AD5X the same"
        " (test_printer_gate.py)",
    "etc/init.d/S99ad5x-booted":
        "slot_scripts gate (an installed Creator 5 too); the AD5X the same"
        " (test_printer_gate.py)",
    # Keeps an installed Creator 5's slot A (its own recovery OS) current
    # too; the boot loader notice stays the AD5X's (kiln_ad5x).
    "etc/init.d/S99ad5x-update-recovery":
        "slot_scripts gate (an installed Creator 5 too), boot loader notice"
        " on the AD5X only; the AD5X the same (test_printer_gate.py)",
    # The root agent on every printer, the AD5X's requests (updates, boot
    # flag, kernel, memory, IFS, the Rust agent) gated with kiln_ad5x.
    # tools/test_agent_printer.py: on the AD5X every request answers, runs,
    # logs and leaves files as the script without its gate;
    # tools/test_printer_gate.py: start and stop trace the same.
    # The buzzer is a part every printer shares (docs/sound.md): the
    # ad5x_only gate is gone (on the AD5X it let the script run), and the
    # PWM chip and channel come from the printer's description
    # (device.json feature_params "sound.buzzer", read by lib/device.sh)
    # instead of the code. tools/test_buzzer_device.py: the AD5X's gives
    # chip 0, channel 13, PWM=pwmchip0/pwm13 and HELIX_PWM_SOUND=0:13, as
    # before; a description without them falls back to the same.
    "etc/init.d/S35ad5x-sound":
        "the buzzer's PWM channel from device.json (the AD5X's: 0/13 as"
        " before), no printer gate",
    "etc/init.d/S70helixscreen":
        "HELIX_PWM_SOUND from S35ad5x-sound's conf file, whatever the"
        " channel (the AD5X's: 0:13 as before)",
    "usr/lib/ad5x/device.sh":
        "new: kiln_feature_param, the printer description's feature"
        " parameters for start scripts; kiln_part, a partition by its GPT"
        " name (S05ad5x-data's find_part)",
    "etc/kiln/device.json":
        "feature_params gains sound.buzzer pwm_chip 0, pwm_channel 13",
    "usr/share/kiln/features.json":
        "sound.buzzer gains its params (pwm_chip, pwm_channel)",
    "etc/init.d/S68ad5x-update-agent":
        "kiln_ad5x gates on the AD5X's own requests; the rest runs on every"
        " printer (plugins on the Creator 5)",
    # The AD5X's own steps gated with kiln_ad5x (the Creator 5's are its
    # own S05kiln-data). tools/test_data_setup.py: the AD5X runs as
    # v1.2.1's script.
    "etc/init.d/S05ad5x-data":
        "kiln_ad5x gates on the AD5X's own steps; usershare ro,noload on"
        " other printers; partitions by lib/device.sh's kiln_part",
    # The print start's cancel watch and heating wait moved to
    # kiln_print_start.py, shared with the Creator 5's creator5_print.
    # tools/test_kiln_print_start.py: _PRINT_START_HEAT's waits, a cancel,
    # a shutdown, errors, batch mode and the cancel endpoint answer, pause
    # and log as ad5x_soak.py from the base commit.
    "usr/lib/klipper/klippy/extras/ad5x_soak.py":
        "cancel watch and heating wait from kiln_print_start.py; proven the"
        " same side by side by test_kiln_print_start.py",
    # _PRINT_STATUS, _KILN_MOTION_RESET, M190 and _KILN_PAUSE moved from
    # ad5x.cfg to klipper/common/kiln-print.cfg (the Creator 5's print.cfg
    # includes it too), which ad5x.cfg includes in their place.
    # tools/test_ad5x_config_merge.py: the AD5X's merged config has the
    # same sections, options and values.
    "usr/share/ad5x/config/ad5x.cfg":
        "four shared macros moved to kiln-print.cfg, included; the merged"
        " config the same (test_ad5x_config_merge.py)",
    "usr/share/ad5x/config/kiln-print.cfg":
        "new: the print macros both printers share (from ad5x.cfg)",
    "usr/lib/klipper/klippy/extras/kiln_print_start.py":
        "new: the print start's cancel watch and heating wait (ad5x_soak's)",
    # ad5x_unit_cfg.py: only its Creator 5 part changed (stock's input
    # shaper as data only in unit.cfg, not in SAVE_CONFIG; the bed PID; the
    # tool docks from extruder.json).
    # tools/test_unit_cfg.py: the AD5X's output, errors and exit status as
    # recorded from the tool before the Creator 5's part, unchanged.
    "usr/bin/ad5x-unit-cfg":
        "Creator 5 import only (shaper as data, bed PID, tool docks); the"
        " AD5X's path is proven the same by test_unit_cfg.py's recorded AD5X"
        " cases",
    # flash_n32.py's GPIO, ROM entry and serial code moved to
    # mainboard_isp.py, shared with the Creator 5's flash_gd32.py.
    # tools/test_flash_n32.py: the AD5X's pin writes, sleeps, serial bytes,
    # output and exit status the same as its copy from 144f012.
    "usr/bin/ad5x-flash-n32":
        "imports mainboard_isp.py; proven the same side by side by"
        " test_flash_n32.py",
    "usr/lib/ad5x/mainboard_isp.py":
        "new: the main boards' BOOT0/NRST, ROM entry and serial code,"
        " moved out of flash_n32.py",
}


def allowed(path):
    """AD5X_ALLOWED's reason for a path, or None. A compiled module
    (__pycache__/NAME.cpython-*.pyc) is allowed with its NAME.py."""
    if path in AD5X_ALLOWED:
        return AD5X_ALLOWED[path]
    m = re.match(r"(.*/)__pycache__/([^/.]+)\.cpython-\d+\.pyc$", path)
    if m and m.group(1) + m.group(2) + ".py" in AD5X_ALLOWED:
        return "compiled " + m.group(2) + ".py"
    return None

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, check=False, **kw)
    if p.returncode != 0:
        raise RuntimeError("%s failed (%d):\n%s%s" % (
            " ".join(cmd)[:300], p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p.stdout


def export_base(base, dst):
    os.makedirs(dst)
    tar = subprocess.run(["git", "-C", ROOT, "archive", base], capture_output=True,
                         check=True).stdout
    subprocess.run(["tar", "-x", "-C", dst], input=tar, check=True)


def export_tree(dst):
    os.makedirs(dst)
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "-co",
                            "--exclude-standard"], capture_output=True,
                           check=True).stdout.split(b"\0")
    for f in files:
        if not f:
            continue
        f = f.decode()
        src = os.path.join(ROOT, f)
        if not os.path.lexists(src):
            continue
        d = os.path.join(dst, f)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        if os.path.islink(src):
            os.symlink(os.readlink(src), d)
        else:
            shutil.copy2(src, d)


def defconfig(tree, name):
    cfg = {}
    with open(os.path.join(tree, "buildroot", "configs", name + "_defconfig")) as f:
        for line in f:
            m = re.match(r'^(BR2_\w+)=(.*)$', line.strip())
            if m:
                v = m.group(2)
                if v.startswith('"') and v.endswith('"'):
                    v = v[1:-1]
                cfg[m.group(1)] = v.replace("$(BR2_EXTERNAL_AD5X_PATH)",
                                            os.path.join(tree, "buildroot"))
    return cfg


HARNESS = """\
qstrip = $(strip $(subst ",,$(1)))
UPPERCASE = $(shell echo $(1) | tr a-z A-Z)
github = https://github.com/$(1)/$(2)/$(3)
generic-package =
INSTALL = install
TARGET_DIR = {target}
BR2_EXTERNAL_AD5X_PATH = {ext}
BR2_KILN_PRINTER = "{printer}"
BR2_PACKAGE_AD5X_SYSTEM = {system}
BR2_PACKAGE_AD5X_RECOVERY = {recovery}
include {mks}
$(info HOOKS<<$(strip $({pkg}_POST_INSTALL_TARGET_HOOKS))>>)
$(info FINAL<<$(strip $(TARGET_FINALIZE_HOOKS))>>)
all: ; @:
install: ; $({pkg}_INSTALL_TARGET_CMDS)
hook-%: ; $($*)
"""


def make_pkg(tree, tmp, target, printer, pkg, mks, build, system="y", recovery=""):
    """Run PKG's install commands and hooks as Buildroot would; returns the
    target-finalize hooks it adds (run later, after every package)."""
    ext = os.path.join(tree, "buildroot")
    mf = os.path.join(tmp, "Makefile.%s.%s" % (pkg, printer))
    # $(@D), the package's build directory, as a plain path
    copies = []
    for m in mks:
        with open(os.path.join(ext, "package", m)) as f:
            text = f.read().replace("$(@D)", build)
        c = os.path.join(tmp, "%s.%s.%s" % (pkg, printer, os.path.basename(m)))
        with open(c, "w") as f:
            f.write(text)
        copies.append(c)
    with open(mf, "w") as f:
        f.write(HARNESS.format(
            target=target, ext=ext, printer=printer, pkg=pkg,
            system=system, recovery=recovery,
            mks=" ".join(copies)))
    out = run(["make", "-s", "-f", mf, "all"])
    hooks = out[out.index("HOOKS<<") + 7:out.index(">>", out.index("HOOKS<<"))].split()
    final = out[out.index("FINAL<<") + 7:out.index(">>", out.index("FINAL<<"))].split()
    run(["make", "-s", "-f", mf, "install"])
    for h in hooks:
        run(["make", "-s", "-f", mf, "hook-" + h])
    return [(mf, h) for h in final]


def fake_klipper(d):
    for p, text in (("klippy/klippy.py", "# klippy\n"),
                    ("klippy/extras/heaters.py", "# heaters\n"),
                    ("klippy/chelper/__init__.py", "SOURCE_FILES = []\n"),
                    ("klippy/chelper/c_helper.so", "so\n"),
                    ("config/example.cfg", "[printer]\n"),
                    ("docs/Config_Reference.md", "# docs\n")):
        f = os.path.join(d, p)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write(text)


def overlay(src, target):
    run(["rsync", "-a", "--ignore-times", "--exclude", ".git", "--chmod=u=rwX,go=rX",
         "--exclude", ".empty", "--exclude", "*~", src + "/", target + "/"])


def post_build(tree, tmp, target, cfg, printer, recovery_image):
    env = dict(os.environ)
    host = os.path.join(tmp, "host")
    os.makedirs(os.path.join(host, "bin"), exist_ok=True)
    py = os.path.join(host, "bin", "python3")
    if not os.path.exists(py):
        os.symlink(shutil.which("python3"), py)
    brc = os.path.join(tmp, "config." + printer)
    with open(brc, "w") as f:
        f.write('BR2_KILN_PRINTER="%s"\n' % printer)
    env.update(BR2_EXTERNAL_AD5X_PATH=os.path.join(tree, "buildroot"),
               BR2_CONFIG=brc, HOST_DIR=host, AD5X_VERSION="v9.9.9-identity",
               TARGET_DIR=target, GIT_CEILING_DIRECTORIES=os.path.dirname(tree),
               SOURCE_DATE_EPOCH="")
    env.pop("AD5X_RECOVERY_IMAGE", None)
    env.pop("AD5X_SWU_SIGNED", None)
    if recovery_image:
        env["AD5X_RECOVERY_IMAGE"] = recovery_image
    for s in cfg["BR2_ROOTFS_POST_BUILD_SCRIPT"].split():
        run(["sh", s, target], env=env, cwd=tmp)


def skeleton(target):
    """Buildroot's skeleton files the post-build scripts edit"""
    for p, text in (("etc/shadow", "root::::::::\ndaemon:*:::::::\n"),
                    ("etc/passwd", "root:x:0:0:root:/root:/bin/sh\n"),
                    # moonraker.mk's (unchanged here)
                    ("usr/share/ad5x/defaults/moonraker.conf", "[server]\n"),
                    ("usr/lib/os-release",
                     'NAME=Buildroot\nVERSION=2025.02\nID=buildroot\n'
                     'VERSION_ID=2025.02\nPRETTY_NAME="Buildroot 2025.02"\n')):
        f = os.path.join(target, p)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write(text)


def stage_main(tree, tmp, printer, recovery_image, suffix=""):
    """What Kiln's steps put into PRINTER's main root, from TREE."""
    tag = "%s-%s-%s%s" % (os.path.basename(tree), printer,
                          "rec" if recovery_image else "norec", suffix)
    # One build path for both trees, as in a real build: compiled bytecode
    # records it. Moved to its own name when done.
    target = os.path.join(tmp, "target")
    skeleton(target)
    kb = os.path.join(tmp, "klipper-src-" + tag)
    fake_klipper(kb)
    finals = make_pkg(tree, tmp, target, printer, "KLIPPER", ["klipper/klipper.mk"], kb)
    sb = os.path.join(tmp, "system-src-" + tag)
    shutil.copytree(os.path.join(tree, "buildroot/package/ad5x-system"), sb)
    with open(os.path.join(sb, "ad5x-fbstream"), "w") as f:
        f.write("binary\n")
    finals += make_pkg(tree, tmp, target, printer, "AD5X_SYSTEM",
                       ["ad5x-system/ad5x-system.mk"], sb)
    for mf, h in finals:
        run(["make", "-s", "-f", mf, "hook-" + h])
    cfg = defconfig(tree, printer)
    for d in cfg["BR2_ROOTFS_OVERLAY"].split():
        overlay(d, target)
    post_build(tree, tmp, target, cfg, printer, recovery_image)
    os.rename(target, os.path.join(tmp, "target-" + tag))
    return os.path.join(tmp, "target-" + tag), cfg


def stage_recovery(tree, tmp):
    target = os.path.join(tmp, "target")
    skeleton(target)
    rb = os.path.join(tmp, "recovery-src-" + os.path.basename(tree))
    shutil.copytree(os.path.join(tree, "buildroot/package/ad5x-recovery"), rb)
    with open(os.path.join(rb, "ad5x-ff-decrypt"), "w") as f:
        f.write("binary\n")
    finals = make_pkg(tree, tmp, target, "ad5x", "AD5X_RECOVERY",
                      ["ad5x-system/ad5x-system.mk", "ad5x-recovery/ad5x-recovery.mk"],
                      rb, system="", recovery="y")
    for mf, h in finals:
        run(["make", "-s", "-f", mf, "hook-" + h])
    cfg = defconfig(tree, "ad5x_recovery")
    for d in cfg["BR2_ROOTFS_OVERLAY"].split():
        overlay(d, target)
    post_build(tree, tmp, target, cfg, "ad5x", None)
    done = os.path.join(tmp, "target-%s-recovery" % os.path.basename(tree))
    os.rename(target, done)
    return done, cfg


def listing(target):
    out = {}
    for dp, dns, fns in os.walk(target):
        for n in dns + fns:
            p = os.path.join(dp, n)
            rel = os.path.relpath(p, target)
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", os.readlink(p))
            elif stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", oct(st.st_mode & 0o7777))
            else:
                with open(p, "rb") as f:
                    out[rel] = ("file", oct(st.st_mode & 0o7777),
                                hashlib.sha256(f.read()).hexdigest())
    return out


def diff(a, b):
    lines = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            lines.append("%s: %s -> %s" % (k, a.get(k, "missing"), b.get(k, "missing")))
    return lines


def file_contents(cfg, key):
    out = []
    for p in cfg.get(key, "").split():
        if os.path.isdir(p):
            out.append(("dir", sorted(listing(p).items())))
        elif os.path.exists(p):
            with open(p, "rb") as f:
                out.append(("file", hashlib.sha256(f.read()).hexdigest()))
        else:
            out.append(("missing", os.path.basename(p)))
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    strict_c5 = "--strict-creator5" in sys.argv
    base = args[0] if args else BASE
    for t in ("git", "make", "rsync"):
        if not shutil.which(t):
            print("skip: no %s" % t)
            return 0
    tmp = tempfile.mkdtemp(prefix="kiln-identity-")
    try:
        old = os.path.join(tmp, "base")
        new = os.path.join(tmp, "tree")
        export_base(base, old)
        export_tree(new)
        print("base %s, this tree (with its uncommitted files)" % base)
        for rec in (None, "with"):
            img = None
            if rec:
                rdir = os.path.join(tmp, "recovery-image")
                os.makedirs(rdir, exist_ok=True)
                img = os.path.join(rdir, "rootfs.squashfs")
                with open(img, "wb") as f:
                    f.write(b"hsqs" + b"\0" * 60)
                with open(os.path.join(rdir, "rootfs.id"), "w") as f:
                    f.write("0123abcd\n")
            label = "with a recovery OS image" if rec else "without a recovery OS image"
            # The recovery build's board (board/ad5x-recovery/post-image.sh)
            def board(name):
                if rec:
                    with open(os.path.join(rdir, "rootfs.hwrevision"), "w") as f:
                        f.write(name + " 1.0\n")
            board("ad5x")
            ta, ca = stage_main(old, tmp, "ad5x", img)
            tb, cb = stage_main(new, tmp, "ad5x", img)
            la, lb = listing(ta), listing(tb)
            d = [x for x in diff(la, lb)
                 if allowed(x.split(":")[0]) is None]
            check("AD5X main image, %s: %d paths, the same list, modes and contents"
                  % (label, len(lb)), not d and len(lb) > 100, "\n".join(d[:60]))
            for k in sorted(set(la) | set(lb)):
                if la.get(k) != lb.get(k) and allowed(k) is not None:
                    print("     allowed: %s (%s)" % (k, allowed(k)))
            for key in ("BR2_ROOTFS_USERS_TABLES",
                        "BR2_PACKAGE_BUSYBOX_CONFIG_FRAGMENT_FILES",
                        "BR2_GLOBAL_PATCH_DIR"):
                check("AD5X defconfig %s: the same contents" % key,
                      file_contents(ca, key) == file_contents(cb, key))
            same = {k: v for k, v in ca.items() if os.path.join(old, "") not in v}
            samb = {k: v for k, v in cb.items() if os.path.join(new, "") not in v}
            check("AD5X defconfig: every other line the same",
                  same == samb, "%r" % ({k: (same.get(k), samb.get(k)) for k in
                                         set(same) | set(samb) if same.get(k) != samb.get(k)}))
            if rec:
                # Another printer's recovery OS is refused (post-build.sh)
                board("creator5")
                try:
                    stage_main(new, tmp, "ad5x", img, "-other")
                    msg = "built"
                except RuntimeError as e:
                    msg = str(e)
                shutil.rmtree(os.path.join(tmp, "target"), ignore_errors=True)
                check("AD5X main image refuses the Creator 5's recovery OS",
                      "is the creator5's recovery OS" in msg, msg[-400:])
            ta, _ = stage_main(old, tmp, "creator5", img)
            tb, _ = stage_main(new, tmp, "creator5", img)
            d = diff(listing(ta), listing(tb))
            if strict_c5:
                check("Creator 5 image, %s: identical" % label, not d, "\n".join(d[:80]))
            else:
                print("info Creator 5 image, %s: %d differences" % (label, len(d)))
                for x in d:
                    print("     " + x)
        ra, _ = stage_recovery(old, tmp)
        rb, _ = stage_recovery(new, tmp)
        d = diff(listing(ra), listing(rb))
        check("recovery OS: %d paths, the same list, modes and contents"
              % len(listing(rb)), not d and len(listing(rb)) > 20, "\n".join(d[:60]))
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
