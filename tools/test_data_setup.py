#!/usr/bin/env python3
"""S05ad5x-data, /data's setup, per printer (lib/printer.sh,
docs/creator5/start-scripts.md, docs/data-layout.md).

The script and the libraries it sources (rootpw.sh, logs.sh, printer.sh)
run on a fixture root: every absolute path of theirs under /data, /usr,
/tmp, /proc, /sys, /run and /etc gets the root's folder in front, but
the included configs' paths (text for printer.cfg and plugins.cfg). mount,
umount, chown and ad5x-clock are stubs that log their arguments, as is
ad5x-unit-cfg (it writes a marker file); the file tools are the host's, and
ad5x-config-templates and ad5x-moonraker-migrate the repository's. The
image's files come from the repository: klipper.mk's and moonraker.mk's
first-boot files in /usr/share/ad5x/defaults, then
board/creator5/post-build.sh run on the root, as in the Creator 5 build.

- The AD5X: under os-release AD5X, without a codename, without the file
  and without printer.sh, the script and the AD5X's script from before the
  per-printer steps (test_data_setup/S05ad5x-data.v1.2.1, unchanged since
  v1.0.1-rc3) end the same, print the same, call the same stubs with the
  same arguments and leave the same files (paths, modes, contents) in
  /data, /run and /tmp, on each fixture: a fresh partition, a current
  config, an old full printer.cfg with its SAVE_CONFIG block and ifs.cfg,
  a Creator 5 printer.cfg, zMod's bambufy, no partitions, USB test mode,
  usershare mounted by the script.
- The Creator 5 (Creator5, and Creator5Pro as kiln-model binds it): the
  first boot writes printer.cfg (klipper/creator5's) and moonraker.conf
  and nothing of the AD5X's (unit.cfg, local.cfg, plugins.cfg, macros/);
  usershare is mounted ro,noload; no klipper.enable; stock's files on
  userdata (/data/config) and usershare are left as they were; an AD5X
  printer.cfg is kept as a backup without carrying its SAVE_CONFIG block
  over; a current one, absolute or relative include, is kept with its
  block, and a second boot changes nothing.
- Another printer: the shared steps only, no Klipper config.

Not as root (chown is a stub; the rest only writes in the fixture).

usage: python3 tools/test_data_setup.py [--shell SH]
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "buildroot", "package", "ad5x-system")
SCRIPT = os.path.join(PKG, "init.d", "S05ad5x-data")
BEFORE = os.path.join(ROOT, "tools", "test_data_setup", "S05ad5x-data.v1.2.1")
KLIPPER = os.path.join(ROOT, "klipper")
C5 = os.path.join(KLIPPER, "creator5")
MOONRAKER_CONF = os.path.join(ROOT, "moonraker", "moonraker.conf")

STUBS = ["mount", "umount", "chown", "ad5x-clock"]
# Absolute paths that go under the fixture root (not /dev: /dev/null),
# but those that are text, not a file the script opens: what printer.cfg
# includes (grep patterns) and what plugins.cfg gets
PATH_RE = re.compile(r"(?<![\w./$}])/(?=(?:data|usr|tmp|proc|sys|run|etc)(?:[/\s'\"]|$))"
                     r"(?!usr/share/ad5x/(?:config|plugins)/|usr/share/kiln/klipper/)")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def read(path):
    with open(path) as f:
        return f.read()


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def rooted(text, r):
    return PATH_RE.sub(r + "/", text)


# --- the image ------------------------------------------------------------

def image(tmp):
    """/usr of a Creator 5 image (the AD5X's files are in it too), and the
    tools: stubs, the repository's helpers, a fixed clock"""
    img = os.path.join(tmp, "image")
    d = os.path.join(img, "usr", "share", "ad5x", "defaults")
    os.makedirs(os.path.join(d, "macros"))
    for f in ("printer.cfg", "unit.cfg", "local.cfg", "plugins.cfg"):
        shutil.copy(os.path.join(KLIPPER, f), d)
    for f in sorted(os.listdir(os.path.join(KLIPPER, "macros"))):
        if f.endswith(".cfg"):
            shutil.copy(os.path.join(KLIPPER, "macros", f), os.path.join(d, "macros"))
    shutil.copy(MOONRAKER_CONF, d)
    p = subprocess.run(["sh", os.path.join(ROOT, "buildroot", "board", "creator5",
                                           "post-build.sh"), img],
                       env={"PATH": os.environ["PATH"],
                            "BR2_EXTERNAL_AD5X_PATH": os.path.join(ROOT, "buildroot")},
                       capture_output=True, text=True)
    check("post-build.sh runs", p.returncode == 0, p.stderr)
    bins = os.path.join(tmp, "bin")
    os.makedirs(bins)
    for s in STUBS:
        write(os.path.join(bins, s),
              '#!/bin/sh\nprintf "%%s\\n" "%s $*" >> "$TEST_CALLS"\nexit 0\n' % s, 0o755)
    # ad5x-unit-cfg JSON -o OUT
    write(os.path.join(bins, "ad5x-unit-cfg"),
          '#!/bin/sh\nprintf "%%s\\n" "ad5x-unit-cfg $*" >> "$TEST_CALLS"\n'
          'printf "# unit.cfg from %%s\\n" "$1" > "$3"\n', 0o755)
    real_date = shutil.which("date")
    write(os.path.join(bins, "date"),
          '#!/bin/sh\nexec %s -u -d @1765152000 "$@"\n' % real_date, 0o755)
    for b in ("ad5x-config-templates", "ad5x-moonraker-migrate"):
        os.symlink(os.path.join(PKG, "bin", b), os.path.join(bins, b))
    return img, bins


# --- fixtures -----------------------------------------------------------------

STOCK_SHADOW = "root:$1$abcdefgh$0123456789012345678901:19000:0:99999:7:::\n"
OLD_FULL = """# an old full printer.cfg
[printer]
kinematics: corexy

#*# <---------------------- SAVE_CONFIG ---------------------->
#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.
#*#
#*# [bed_mesh default]
#*# version = 1
"""
C5_CURRENT = """[include /usr/share/kiln/klipper/creator5/creator5.cfg]
[include /run/kiln/klipper/*.cfg]

#*# <---------------------- SAVE_CONFIG ---------------------->
#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.
#*#
#*# [heater_bed]
#*# control = pid
"""
C5_HAND = """# a hand copy of klipper/creator5/
[include creator5.cfg]
"""
STOCK_PRINTER_CFG = "# stock's Klipper config\n[include printer.base.cfg]\n"


def fixture(r, img, kind):
    """A root R as the printer has it at this start"""
    os.makedirs(r)
    shutil.copytree(os.path.join(img, "usr"), os.path.join(r, "usr"), symlinks=True)
    lib = os.path.join(r, "usr", "lib", "ad5x")
    os.makedirs(lib)
    for f in ("rootpw.sh", "logs.sh", "printer.sh"):
        write(os.path.join(lib, f), rooted(read(os.path.join(PKG, "lib", f)), r))
    if kind.endswith("no printer.sh"):
        os.remove(os.path.join(lib, "printer.sh"))
    for d in ("data", "run", "proc", "tmp"):
        os.makedirs(os.path.join(r, d))
    write(os.path.join(r, "etc", "shadow"), "root:*:1:0:99999:7:::\n")
    mounts = "rootfs / rootfs rw 0 0\n"
    if not kind.startswith("no partitions"):
        write(os.path.join(r, "sys", "class", "block", "mmcblk0p7", "uevent"),
              "MAJOR=179\nPARTNAME=userdata\nDEVNAME=mmcblk0p7\n")
        write(os.path.join(r, "sys", "class", "block", "mmcblk0p6", "uevent"),
              "MAJOR=179\nPARTNAME=usershare\nDEVNAME=mmcblk0p6\n")
        os.makedirs(os.path.join(r, "sys", "fs", "pstore"))
    us = os.path.join(r, "tmp", "usershare")
    if kind.startswith("usb"):
        mounts += "/dev/sda1 %s/data ext4 rw 0 0\n" % r
    if not kind.startswith(("no partitions", "usershare mounted")):
        # in USB test mode (and here) usershare is already at /tmp/usershare
        write(os.path.join(us, "etc", "shadow"), STOCK_SHADOW)
        write(os.path.join(us, "config", "Adventurer5M.json"), '{"x": 1}\n')
    write(os.path.join(r, "proc", "mounts"), mounts)
    pd = os.path.join(r, "data", "ad5x", "printer_data", "config")
    # stock's own files on userdata: only ever read
    write(os.path.join(r, "data", "config", "printer.cfg"), STOCK_PRINTER_CFG)
    if kind.startswith("current"):
        write(os.path.join(pd, "printer.cfg"),
              read(os.path.join(img, "usr/share/ad5x/defaults/printer.cfg")) +
              "#*# <---------------------- SAVE_CONFIG ---------------------->\n#*# x\n")
        write(os.path.join(pd, "plugins.cfg"), "# mine\n")
        write(os.path.join(pd, "unit.cfg"), "# mine\n")
        write(os.path.join(pd, "local.cfg"), "# mine\n")
        write(os.path.join(pd, "moonraker.conf"), read(MOONRAKER_CONF))
    elif kind.startswith("old full"):
        write(os.path.join(pd, "printer.cfg"), OLD_FULL)
        write(os.path.join(pd, "ifs.cfg"), "# old ifs\n")
        write(os.path.join(pd, "backup-full-config-1", "printer.cfg"), "# earlier\n")
    elif kind.startswith("creator5 cfg"):
        write(os.path.join(pd, "printer.cfg"), C5_CURRENT)
    elif kind.startswith("creator5 hand"):
        write(os.path.join(pd, "printer.cfg"), C5_HAND)
    elif kind.startswith("ad5x cfg"):
        # a bring-up data.img: the AD5X's first boot files on a Creator 5
        write(os.path.join(pd, "printer.cfg"),
              read(os.path.join(img, "usr/share/ad5x/defaults/printer.cfg")) +
              "#*# <---------------------- SAVE_CONFIG ---------------------->\n#*# ad5x\n")
        write(os.path.join(pd, "ifs.cfg"), "# old ifs\n")
    if kind.startswith(("zmod", "creator5 cfg")):
        write(os.path.join(r, "data", "config", "mod_data", "plugins.cfg"),
              "[include plugins/bambufy/bambufy.cfg]\n")
        write(os.path.join(r, "data", "config", "mod_data", "variables.cfg"),
              "[Variables]\nbambufy_x = 1\n")
    return r


KINDS = ["fresh", "current", "old full", "creator5 cfg", "creator5 hand",
         "ad5x cfg", "zmod", "no partitions", "usb", "usershare mounted"]


def run(shell, tmp, img, bins, script, kind, rel, r=None):
    if r is None:
        r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, kind)
    calls = os.path.join(os.path.dirname(r), "calls")
    open(calls, "a").close()
    s = os.path.join(os.path.dirname(r), "S05ad5x-data")
    write(s, rooted(read(script), r), 0o755)
    env = {"PATH": bins + ":/usr/bin:/bin", "LANG": "C", "HOME": r,
           "TEST_CALLS": calls, "KILN_OS_RELEASE": rel}
    p = subprocess.run([shell, s, "start"], env=env, cwd=os.path.dirname(r),
                       capture_output=True, text=True, timeout=60)
    norm = lambda t: t.replace(r, "R")
    with open(calls) as f:
        called = norm(f.read()).splitlines()
    open(calls, "w").close()
    return r, p.returncode, norm(p.stdout), norm(p.stderr), called


def tree(r, tops=("data", "run", "tmp")):
    """{path: (kind, mode, sha256)} below R's TOPS"""
    out = {}
    for top in tops:
        base = os.path.join(r, top)
        for d, dirs, files in os.walk(base):
            for n in dirs + files:
                p = os.path.join(d, n)
                st = os.lstat(p)
                rel = os.path.relpath(p, r)
                if os.path.islink(p):
                    out[rel] = ("link", 0, os.readlink(p))
                elif os.path.isdir(p):
                    out[rel] = ("dir", st.st_mode & 0o7777, "")
                else:
                    with open(p, "rb") as f:
                        h = hashlib.sha256(f.read()).hexdigest()
                    out[rel] = ("file", st.st_mode & 0o7777, h)
    return out


def diff(a, b):
    keys = sorted(set(a) | set(b))
    return ["%s: %r / %r" % (k, a.get(k), b.get(k)) for k in keys if a.get(k) != b.get(k)]


def release(tmp, name, content):
    p = os.path.join(tmp, "os-release." + name)
    if content is not None:
        write(p, 'NAME="Kiln OS"\nVERSION=1.2.2\n' + content)
    return p


# --- the AD5X: as before --------------------------------------------------------

def test_ad5x(shell, tmp, img, bins):
    rels = [("AD5X", release(tmp, "AD5X", 'VERSION_CODENAME="AD5X"\n'), ""),
            ("no codename", release(tmp, "none", ""), ""),
            ("no file", release(tmp, "missing", None), ""),
            ("AD5X, no printer.sh", release(tmp, "AD5X", 'VERSION_CODENAME="AD5X"\n'),
             ", no printer.sh")]
    for name, rel, suffix in rels:
        for kind in KINDS:
            k = kind + suffix
            a = run(shell, tmp, img, bins, SCRIPT, k, rel)
            b = run(shell, tmp, img, bins, BEFORE, k, rel)
            d = diff(tree(a[0]), tree(b[0]))
            same = a[1:] == b[1:] and not d
            check("AD5X (%s), %s: as before" % (name, kind), same,
                  "rc %s/%s\nout %r\n/   %r\nerr %r\n/   %r\ncalls %r\n/     %r\nfiles %s"
                  % (a[1], b[1], a[2], b[2], a[3], b[3], a[4], b[4], d[:6]))
            if kind == "current":
                check("AD5X (%s), current: printer.cfg kept" % name,
                      "converted" not in a[2] and "backup-full-config-1" not in
                      os.listdir(os.path.join(a[0], "data/ad5x/printer_data/config")))
            # the AD5X's own steps did run where they apply
            if name == "AD5X" and kind == "fresh":
                cfg = os.path.join(a[0], "data/ad5x/printer_data/config")
                check("AD5X fresh: its first-boot files and macros",
                      all(os.path.exists(os.path.join(cfg, f)) for f in
                          ("printer.cfg", "unit.cfg", "local.cfg", "plugins.cfg",
                           "moonraker.conf", "macros", ".ad5x-templates.json")))
    # the reference really is what the AD5X ran up to now
    check("reference: v1.2.1's S05ad5x-data",
          "ad5x-unit-cfg /tmp/usershare/config/Adventurer5M.json" in read(BEFORE)
          and "printer.sh" not in read(BEFORE))


# --- the Creator 5 ----------------------------------------------------------------

def test_creator5(shell, tmp, img, bins):
    c5 = release(tmp, "Creator5", 'VERSION_CODENAME="Creator5"\n')
    pro = release(tmp, "Creator5Pro", 'VERSION_CODENAME="Creator5Pro"\n')
    want_cfg = read(os.path.join(C5, "printer.cfg"))
    img_k5 = os.path.join(img, "usr/share/kiln/klipper/creator5")
    check("image: klipper/creator5/*.cfg in /usr/share/kiln/klipper/creator5",
          sorted(os.listdir(img_k5)) == sorted(f for f in os.listdir(C5) if f.endswith(".cfg"))
          and "creator5-pro.cfg" in os.listdir(img_k5))
    check("image: Creator 5 first-boot files",
          sorted(os.listdir(os.path.join(img, "usr/share/kiln/defaults/creator5")))
          == ["moonraker.conf", "printer.cfg"])
    check("image: its printer.cfg includes creator5.cfg from the image",
          "[include /usr/share/kiln/klipper/creator5/creator5.cfg]" in want_cfg.splitlines())
    for name, rel in (("Creator5", c5), ("Creator5Pro", pro)):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "fresh", rel)
        cfg = os.path.join(r, "data/ad5x/printer_data/config")
        files = sorted(os.listdir(cfg))
        check("%s fresh: printer.cfg and moonraker.conf only" % name,
              rc == 0 and files == ["moonraker.conf", "printer.cfg"],
              "rc %s files %r err %r" % (rc, files, err))
        check("%s fresh: klipper/creator5's printer.cfg" % name,
              read(os.path.join(cfg, "printer.cfg")) == want_cfg)
        check("%s fresh: the image's moonraker.conf" % name,
              read(os.path.join(cfg, "moonraker.conf")) == read(MOONRAKER_CONF))
        check("%s fresh: no klipper.enable" % name,
              not os.path.exists(os.path.join(r, "data/ad5x/klipper.enable")))
        check("%s fresh: shared steps (host keys, plugin folder, password)" % name,
              os.path.isdir(os.path.join(r, "data/ad5x/ssh/hostkeys"))
              and os.path.isdir(os.path.join(r, "data/ad5x/plugins"))
              and "ad5x-data: root password from stock's settings" in out
              and "ad5x-clock restore" in calls)
    # usershare mounted by the script: without a journal replay
    for name, rel, opts in (("AD5X", release(tmp, "AD5X", 'VERSION_CODENAME="AD5X"\n'), "ro"),
                            ("Creator5", c5, "ro,noload")):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "usershare mounted", rel)
        want = "mount -t ext4 -o %s /dev/mmcblk0p6 R/tmp/usershare" % opts
        check("%s: usershare mounted %s" % (name, opts), want in calls, calls)
    # stock's files are only read
    for kind in KINDS:
        r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, kind)
        before = tree(r, ("data/config", "tmp/usershare"))
        run(shell, tmp, img, bins, SCRIPT, kind, c5, r)
        after = tree(r, ("data/config", "tmp/usershare"))
        check("Creator5, %s: stock's files untouched" % kind, before == after,
              diff(before, after)[:4])
    # an AD5X printer.cfg (bring-up data.img): kept as the backup, no block
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "ad5x cfg", c5)
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    check("Creator5, an AD5X printer.cfg: backed up, the Creator 5's instead",
          read(os.path.join(cfg, "printer.cfg")) == want_cfg
          and "#*# ad5x" in read(os.path.join(cfg, "backup-full-config-1/printer.cfg"))
          and os.path.exists(os.path.join(cfg, "backup-full-config-1/ifs.cfg"))
          and "ad5x-data: printer.cfg converted (old copy in backup-full-config-1)" in out,
          out)
    # a current one stays, at this boot and the next
    for kind, text in (("creator5 cfg", C5_CURRENT), ("creator5 hand", C5_HAND)):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, kind, c5)
        first = tree(r)
        r, rc2, out2, err2, calls = run(shell, tmp, img, bins, SCRIPT, kind, c5, r)
        cfg = os.path.join(r, "data/ad5x/printer_data/config")
        check("Creator5, %s: kept, no backup, the same at the next boot" % kind,
              read(os.path.join(cfg, "printer.cfg")) == text
              and not any(f.startswith("backup") for f in os.listdir(cfg))
              and "converted" not in out + out2 and first == tree(r),
              "%r %r" % (out, diff(first, tree(r))[:4]))
    # fresh, then a second boot: nothing changes
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "fresh", c5)
    first = tree(r)
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "fresh", c5, r)
    check("Creator5 second boot: nothing changes", first == tree(r) and "converted" not in out,
          diff(first, tree(r))[:4])
    # zMod's bambufy: no bambufy-compat (no plugins.cfg at all)
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "zmod", c5)
    check("Creator5, zMod: no plugins.cfg",
          not os.path.exists(os.path.join(r, "data/ad5x/printer_data/config/plugins.cfg")))


def test_other(shell, tmp, img, bins):
    rel = release(tmp, "Foo", 'VERSION_CODENAME="Foo"\n')
    for kind in ("fresh", "old full"):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, kind, rel)
        cfg = os.path.join(r, "data/ad5x/printer_data/config")
        files = sorted(os.listdir(cfg))
        want = [] if kind == "fresh" else ["ifs.cfg", "printer.cfg", "backup-full-config-1"]
        check("another printer, %s: no Klipper config written" % kind,
              rc == 0 and sorted(files) == sorted(want)
              and (kind == "fresh" or read(os.path.join(cfg, "printer.cfg")) == OLD_FULL)
              and os.path.isdir(os.path.join(r, "data/ad5x/ssh/hostkeys")),
              "rc %s files %r err %r" % (rc, files, err))


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])
    if os.geteuid() == 0:
        print("test_data_setup: not as root (see the header)")
        return 2
    tmp = tempfile.mkdtemp(prefix="kiln-data-")
    try:
        img, bins = image(tmp)
        test_ad5x(shell, tmp, img, bins)
        test_creator5(shell, tmp, img, bins)
        test_other(shell, tmp, img, bins)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
