#!/usr/bin/env python3
"""S05ad5x-data, /data's setup, and the Creator 5's S05kiln-data after it
(lib/printer.sh,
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
# The Creator 5's own steps, after it (in the Creator 5 image only; it
# does nothing on another printer)
C5_SCRIPT = os.path.join(ROOT, "buildroot", "board", "creator5", "data-setup",
                         "S05kiln-data")
BEFORE = os.path.join(ROOT, "tools", "test_data_setup", "S05ad5x-data.v1.2.1")
KLIPPER = os.path.join(ROOT, "klipper")
C5 = os.path.join(KLIPPER, "creator5")
MOONRAKER_CONF = os.path.join(ROOT, "moonraker", "moonraker.conf")
UNIT_TOOL = os.path.join(ROOT, "tools", "ad5x_unit_cfg.py")

STUBS = ["mount", "umount", "chown", "ad5x-clock"]
# Absolute paths that go under the fixture root (not /dev: /dev/null),
# but those that are text, not a file the script opens: what printer.cfg
# includes (grep patterns) and what plugins.cfg gets. A default in
# ${VAR:-/sys} goes under it too (lib/device.sh)
PATH_RE = re.compile(r"(?<![\w./$}])/"
                     r"(?=(?:data|usr|tmp|proc|sys|run|etc)(?:[/\s'\"}]|$))"
                     r"(?!usr/share/ad5x/(?:config|plugins)/"
                     r"|usr/share/kiln/klipper/)")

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
            shutil.copy(os.path.join(KLIPPER, "macros", f),
                        os.path.join(d, "macros"))
    shutil.copy(MOONRAKER_CONF, d)
    p = subprocess.run(["sh", os.path.join(ROOT, "buildroot", "board",
                                           "creator5", "post-build.sh"), img],
                       env={"PATH": os.environ["PATH"],
                            "BR2_EXTERNAL_AD5X_PATH":
                                os.path.join(ROOT, "buildroot")},
                       capture_output=True, text=True, check=False)
    check("post-build.sh runs", p.returncode == 0, p.stderr)
    bins = os.path.join(tmp, "bin")
    os.makedirs(bins)
    for s in STUBS:
        write(os.path.join(bins, s),
              '#!/bin/sh\nprintf "%%s\\n" "%s $*" >> "$TEST_CALLS"\nexit 0\n'
              % s, 0o755)
    # ad5x-unit-cfg JSON -o OUT (the AD5X's: a marker); the Creator 5's
    # (--printer creator5 ...) runs the repository's
    write(os.path.join(bins, "ad5x-unit-cfg"),
          '#!/bin/sh\nprintf "%%s\\n" "ad5x-unit-cfg $*" >> "$TEST_CALLS"\n'
          '[ "$1" = --printer ] && exec %s %s "$@"\n'
          'echo "# unit.cfg (stub)" > "$3"\n'
          % (sys.executable, UNIT_TOOL), 0o755)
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
# A Creator 5 stock's calibration, made up (the format of stock's files,
# none of their content): its printer.cfg's SAVE_CONFIG block and its
# JSON files (an object, then a comment), on userdata
STOCK_CAL_CFG = STOCK_PRINTER_CFG + """
[extruder]
#control: pid

#*# <---------------------- SAVE_CONFIG ---------------------->
#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.
#*#
#*# [bed_mesh MESH_DATA]
#*# version = 1
#*# points =
#*# \t  0.100000, 0.200000, 0.300000
#*# \t  -0.100000, 0.000000, 0.050000
#*# \t  0.010000, 0.020000, -0.030000
#*# x_count = 3
#*# y_count = 3
#*# mesh_x_pps = 2
#*# mesh_y_pps = 2
#*# algo = lagrange
#*# tension = 0.2
#*# min_x = 10.0
#*# max_x = 200.0
#*# min_y = 20.0
#*# max_y = 210.0
#*#
#*# [input_shaper]
#*# shaper_type_x = zv
#*# shaper_freq_x = 41.5
#*# shaper_type_y = ei
#*# shaper_freq_y = 55.0
#*#
#*# [extruder]
#*# control = pid
#*# pid_kp = 20.5
#*# pid_ki = 2.25
#*# pid_kd = 30.125
#*#
#*# [extruder2]
#*# control = pid
#*# pid_kp = abc
#*# pid_ki = 1
#*# pid_kd = 1
#*#
#*# [heater_bed]
#*# control = pid
#*# pid_kp = 11.0
#*# pid_ki = 1.0
#*# pid_kd = 99.0
#*#
#*# [probe]
#*# z_offset = 1.25
"""
STOCK_CAL_JSON = {
    "general.json": '{\n   "zAxisOffset" : 0.3,\n   "sound" : true\n}\n'
                    '/* c */\n',
    "zoffset.json": '{"z_offset_t1": 0.05, "z_offset_t2": 0.1,'
                    ' "z_offset_t3": -0.05, "z_offset_t4": "x"}\n/* c */\n',
    "extruder.json": '{"t0_offset_x": 10.123456, "t0_offset_y": 200.5,'
                     ' "t0_offset_z": 1.5, "t2_offset_y": 199.25,'
                     ' "x_station_pos": 25.0, "y_station_pos": 201.0,'
                     ' "z_station_pos": -2.0, "t3_offset_x": 1e9}\n/* c */\n',
}


def fixture(r, img, kind):
    """A root R as the printer has it at this start"""
    os.makedirs(r)
    shutil.copytree(os.path.join(img, "usr"), os.path.join(r, "usr"),
                    symlinks=True)
    lib = os.path.join(r, "usr", "lib", "ad5x")
    os.makedirs(lib)
    for f in ("rootpw.sh", "logs.sh", "printer.sh", "device.sh"):
        write(os.path.join(lib, f),
              rooted(read(os.path.join(PKG, "lib", f)), r))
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
    if "stock cal" in kind:
        # stock's calibration on userdata: /data, or (USB test mode) the
        # partition the script mounts at /tmp/userdata (here: already there)
        sd = os.path.join(r, "tmp", "userdata") if kind.startswith("usb") \
            else os.path.join(r, "data")
        write(os.path.join(sd, "config", "printer.cfg"), STOCK_CAL_CFG)
        for n, t in STOCK_CAL_JSON.items():
            write(os.path.join(sd, "firmwareRes", "config", n), t)
    if kind.startswith("usb"):
        mounts += "/dev/sda1 %s/data ext4 rw 0 0\n" % r
    if not kind.startswith(("no partitions", "usershare mounted")):
        # in USB test mode (and here) usershare is already at /tmp/usershare
        write(os.path.join(us, "etc", "shadow"), STOCK_SHADOW)
        write(os.path.join(us, "config", "Adventurer5M.json"), '{"x": 1}\n')
    write(os.path.join(r, "proc", "mounts"), mounts)
    pd = os.path.join(r, "data", "ad5x", "printer_data", "config")
    # stock's own files on userdata: only ever read
    if not os.path.exists(os.path.join(r, "data", "config", "printer.cfg")):
        write(os.path.join(r, "data", "config", "printer.cfg"),
              STOCK_PRINTER_CFG)
    if kind.startswith("current"):
        write(os.path.join(pd, "printer.cfg"),
              read(os.path.join(img, "usr/share/ad5x/defaults/printer.cfg")) +
              "#*# <---------------------- SAVE_CONFIG ---------------------->"
              "\n#*# x\n")
        write(os.path.join(pd, "plugins.cfg"), "# mine\n")
        write(os.path.join(pd, "unit.cfg"), "# mine\n")
        write(os.path.join(pd, "local.cfg"), "# mine\n")
        write(os.path.join(pd, "moonraker.conf"), read(MOONRAKER_CONF))
    elif kind.startswith("old full"):
        write(os.path.join(pd, "printer.cfg"), OLD_FULL)
        write(os.path.join(pd, "ifs.cfg"), "# old ifs\n")
        write(os.path.join(pd, "backup-full-config-1", "printer.cfg"),
              "# earlier\n")
    elif kind.startswith("creator5 cfg"):
        write(os.path.join(pd, "printer.cfg"), C5_CURRENT)
    elif kind.startswith("creator5 hand"):
        write(os.path.join(pd, "printer.cfg"), C5_HAND)
    elif kind.startswith("ad5x cfg"):
        # a bring-up data.img: the AD5X's first boot files on a Creator 5
        write(os.path.join(pd, "printer.cfg"),
              read(os.path.join(img, "usr/share/ad5x/defaults/printer.cfg")) +
              "#*# <---------------------- SAVE_CONFIG ---------------------->"
              "\n#*# ad5x\n")
        write(os.path.join(pd, "ifs.cfg"), "# old ifs\n")
    if kind.startswith(("zmod", "creator5 cfg")):
        write(os.path.join(r, "data", "config", "mod_data", "plugins.cfg"),
              "[include plugins/bambufy/bambufy.cfg]\n")
        write(os.path.join(r, "data", "config", "mod_data", "variables.cfg"),
              "[Variables]\nbambufy_x = 1\n")
    return r


KINDS = ["fresh", "current", "old full", "creator5 cfg", "creator5 hand",
         "ad5x cfg", "zmod", "no partitions", "usb", "usershare mounted",
         "stock cal", "usb stock cal"]
STOCK_TOPS = ("data/config", "data/firmwareRes", "tmp/usershare",
              "tmp/userdata")


def run(shell, tmp, img, bins, script, kind, rel, r=None):
    if r is None:
        r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, kind)
    calls = os.path.join(os.path.dirname(r), "calls")
    open(calls, "a").close()
    env = {"PATH": bins + ":/usr/bin:/bin", "LANG": "C", "HOME": r,
           "TEST_CALLS": calls, "KILN_OS_RELEASE": rel}
    # the start scripts in their order: S05ad5x-data, then S05kiln-data
    # (the Creator 5 image's; run here on every printer, where it must do
    # nothing but on the Creator 5)
    rc, out, err = 0, "", ""
    for n, src in (("S05ad5x-data", script), ("S05kiln-data", C5_SCRIPT)):
        s = os.path.join(os.path.dirname(r), n)
        write(s, rooted(read(src), r), 0o755)
        p = subprocess.run([shell, s, "start"], env=env,
                           cwd=os.path.dirname(r), capture_output=True,
                           text=True, timeout=60, check=False)
        rc, out, err = rc or p.returncode, out + p.stdout, err + p.stderr

    def norm(t):
        return t.replace(r, "R")

    with open(calls) as f:
        called = norm(f.read()).splitlines()
    open(calls, "w").close()
    return r, rc, norm(out), norm(err), called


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
    return ["%s: %r / %r" % (k, a.get(k), b.get(k))
            for k in keys if a.get(k) != b.get(k)]


def release(tmp, name, content):
    p = os.path.join(tmp, "os-release." + name)
    if content is not None:
        write(p, 'NAME="Kiln OS"\nVERSION=1.2.2\n' + content)
    return p


# --- the AD5X: as before ---------------------------------------------------

def test_ad5x(shell, tmp, img, bins):
    rels = [("AD5X", release(tmp, "AD5X", 'VERSION_CODENAME="AD5X"\n'), ""),
            ("no codename", release(tmp, "none", ""), ""),
            ("no file", release(tmp, "missing", None), ""),
            ("AD5X, no printer.sh",
             release(tmp, "AD5X", 'VERSION_CODENAME="AD5X"\n'),
             ", no printer.sh")]
    for name, rel, suffix in rels:
        for kind in KINDS:
            k = kind + suffix
            a = run(shell, tmp, img, bins, SCRIPT, k, rel)
            b = run(shell, tmp, img, bins, BEFORE, k, rel)
            d = diff(tree(a[0]), tree(b[0]))
            same = a[1:] == b[1:] and not d
            check("AD5X (%s), %s: as before" % (name, kind), same,
                  "rc %s/%s\nout %r\n/   %r\nerr %r\n/   %r\n"
                  "calls %r\n/     %r\nfiles %s"
                  % (a[1], b[1], a[2], b[2], a[3], b[3], a[4], b[4], d[:6]))
            if kind == "current":
                check("AD5X (%s), current: printer.cfg kept" % name,
                      "converted" not in a[2] and "backup-full-config-1" not in
                      os.listdir(os.path.join(
                          a[0], "data/ad5x/printer_data/config")))
            # the AD5X's own steps did run where they apply
            if name == "AD5X" and kind == "fresh":
                cfg = os.path.join(a[0], "data/ad5x/printer_data/config")
                check("AD5X fresh: its first-boot files and macros",
                      all(os.path.exists(os.path.join(cfg, f)) for f in
                          ("printer.cfg", "unit.cfg", "local.cfg",
                           "plugins.cfg", "moonraker.conf", "macros",
                           ".ad5x-templates.json")))
    # the reference really is what the AD5X ran up to now
    check("reference: v1.2.1's S05ad5x-data",
          "ad5x-unit-cfg /tmp/usershare/config/Adventurer5M.json"
          in read(BEFORE)
          and "printer.sh" not in read(BEFORE))


# --- the Creator 5 ---------------------------------------------------------

def test_creator5(shell, tmp, img, bins):
    c5 = release(tmp, "Creator5", 'VERSION_CODENAME="Creator5"\n')
    pro = release(tmp, "Creator5Pro", 'VERSION_CODENAME="Creator5Pro"\n')
    want_cfg = read(os.path.join(C5, "printer.cfg"))
    img_k5 = os.path.join(img, "usr/share/kiln/klipper/creator5")
    check("image: klipper/creator5/*.cfg in /usr/share/kiln/klipper/creator5",
          sorted(os.listdir(img_k5))
          == sorted(f for f in os.listdir(C5) if f.endswith(".cfg"))
          and "creator5-pro.cfg" in os.listdir(img_k5))
    check("image: Creator 5 first-boot files",
          sorted(os.listdir(os.path.join(
              img, "usr/share/kiln/defaults/creator5")))
          == ["moonraker.conf", "printer.cfg", "unit.cfg"])
    want_unit = read(os.path.join(C5, "unit.cfg"))
    p = subprocess.run([sys.executable, UNIT_TOOL, "--printer", "creator5"],
                       capture_output=True, text=True, check=False)
    check("image: its unit.cfg is ad5x-unit-cfg's default for the Creator 5",
          read(os.path.join(img, "usr/share/kiln/defaults/creator5/unit.cfg"))
          == want_unit == p.stdout)
    check("image: its printer.cfg includes creator5.cfg from the image",
          "[include /usr/share/kiln/klipper/creator5/creator5.cfg]"
          in want_cfg.splitlines())
    for name, rel in (("Creator5", c5), ("Creator5Pro", pro)):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT,
                                     "fresh", rel)
        cfg = os.path.join(r, "data/ad5x/printer_data/config")
        files = sorted(os.listdir(cfg))
        check("%s fresh: printer.cfg, unit.cfg and moonraker.conf only" % name,
              rc == 0 and files == ["moonraker.conf", "printer.cfg",
                                    "unit.cfg"],
              "rc %s files %r err %r" % (rc, files, err))
        unit = os.path.join(cfg, "unit.cfg")
        check("%s fresh: unit.cfg from stock's files on /data (none: zeros)"
              % name,
              "Source: stock's files in R/data\n" in read(unit).replace(r, "R")
              and "[extruder]" not in read(unit)
              and "variable_t0_x: 0.0" in read(unit))
        check("%s fresh: klipper/creator5's printer.cfg" % name,
              read(os.path.join(cfg, "printer.cfg")) == want_cfg)
        check("%s fresh: the image's moonraker.conf" % name,
              read(os.path.join(cfg, "moonraker.conf")) == read(MOONRAKER_CONF))
        check("%s fresh: no klipper.enable" % name,
              not os.path.exists(os.path.join(r, "data/ad5x/klipper.enable")))
        check("%s fresh: shared steps (host keys, plugin folder, password)"
              % name,
              os.path.isdir(os.path.join(r, "data/ad5x/ssh/hostkeys"))
              and os.path.isdir(os.path.join(r, "data/ad5x/plugins"))
              and "ad5x-data: root password from stock's settings" in out
              and "ad5x-clock restore" in calls)
    # usershare mounted by the script: without a journal replay
    for name, rel, opts in (("AD5X",
                             release(tmp, "AD5X", 'VERSION_CODENAME="AD5X"\n'),
                             "ro"),
                            ("Creator5", c5, "ro,noload")):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT,
                                     "usershare mounted", rel)
        want = "mount -t ext4 -o %s /dev/mmcblk0p6 R/tmp/usershare" % opts
        check("%s: usershare mounted %s" % (name, opts), want in calls, calls)
    # stock's files are only read
    for kind in KINDS:
        r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, kind)
        before = tree(r, STOCK_TOPS)
        run(shell, tmp, img, bins, SCRIPT, kind, c5, r)
        after = tree(r, STOCK_TOPS)
        check("Creator5, %s: stock's files untouched" % kind, before == after,
              diff(before, after)[:4])
    # an AD5X printer.cfg (bring-up data.img): kept as the backup, no block
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "ad5x cfg", c5)
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    check("Creator5, an AD5X printer.cfg: backed up, the Creator 5's instead",
          read(os.path.join(cfg, "printer.cfg")) == want_cfg
          and "#*# ad5x" in read(
              os.path.join(cfg, "backup-full-config-1/printer.cfg"))
          and os.path.exists(os.path.join(cfg, "backup-full-config-1/ifs.cfg"))
          and "kiln-data: printer.cfg converted (old copy in "
              "backup-full-config-1)" in out,
          out)
    # a current one stays, at this boot and the next
    for kind, text in (("creator5 cfg", C5_CURRENT),
                       ("creator5 hand", C5_HAND)):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, kind, c5)
        first = tree(r)
        r, rc2, out2, err2, calls = run(shell, tmp, img, bins, SCRIPT, kind,
                                        c5, r)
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
    check("Creator5 second boot: nothing changes",
          first == tree(r) and "converted" not in out, diff(first, tree(r))[:4])
    # zMod's bambufy: no bambufy-compat (no plugins.cfg at all)
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "zmod", c5)
    check("Creator5, zMod: no plugins.cfg",
          not os.path.exists(os.path.join(
              r, "data/ad5x/printer_data/config/plugins.cfg")))


def test_creator5_stock(shell, tmp, img, bins):
    """Stock's calibration into the first-boot config"""
    c5 = release(tmp, "Creator5", 'VERSION_CODENAME="Creator5"\n')
    want_cfg = read(os.path.join(C5, "printer.cfg"))
    for kind in ("stock cal", "usb stock cal"):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, kind, c5)
        cfg = os.path.join(r, "data/ad5x/printer_data/config")
        unit = read(os.path.join(cfg, "unit.cfg"))
        pc = read(os.path.join(cfg, "printer.cfg"))
        sd = "R/tmp/userdata" if kind.startswith("usb") else "R/data"
        check("%s: unit.cfg from stock's files in %s" % (kind, sd),
              "Source: stock's files in %s\n" % sd in unit.replace(r, "R")
              and "kiln-data: unit.cfg from stock's calibration" in out,
              out + err)
        for line in ("variable_z_offset: 0.3", "variable_z_offset_t0: 0.05",
                     "variable_z_offset_t1: 0.1", "variable_z_offset_t2: -0.05",
                     "variable_z_offset_t3: 0.0", "variable_t0_x: 10.1235",
                     "variable_t0_y: 200.5", "variable_t0_z: 1.5",
                     "variable_t1_x: 0.0", "variable_t2_y: 199.25",
                     "variable_t3_x: 0.0", "variable_station_x: 25.0",
                     "variable_station_z: -2.0",
                     "variable_probe_z_offset: 1.25",
                     "[gcode_macro _KILN_UNIT]",
                     "[extruder]\npid_Kp: 20.5\npid_Ki: 2.25\n"
                     "pid_Kd: 30.125\n",
                     "[heater_bed]\npid_Kp: 11.0\npid_Ki: 1.0\n"
                     "pid_Kd: 99.0\n"):
            check("%s: unit.cfg has %r" % (kind, line), line in unit, unit)
        for line in ("#[input_shaper]\n#shaper_type_x: zv\n"
                     "#shaper_freq_x: 41.5\n#shaper_type_y: ei\n"
                     "#shaper_freq_y: 55.0\n",):
            check("%s: unit.cfg has, commented out (data only), %r"
                  % (kind, line), line in unit, unit)
        check("%s: unit.cfg: no active shaper section" % kind,
              not any(ln.startswith("[input_shaper")
                      for ln in unit.splitlines()), unit)
        check("%s: unit.cfg: no unusable or foreign values" % kind,
              "[extruder2]" not in unit and "1000000000" not in unit
              and "ad5x_unit_cfg: zoffset.json z_offset_t4" in err
              and "ad5x_unit_cfg: [extruder2]: PID values not usable" in err,
              err)
        block = pc[len(want_cfg):]
        check("%s: printer.cfg is the default plus a SAVE_CONFIG block" % kind,
              pc.startswith(want_cfg)
              and block.startswith("\n#*# <---------------------- SAVE_CONFIG")
              and "kiln-data: printer.cfg: stock's calibration in its "
              "SAVE_CONFIG block" in out, pc)
        for line in ("#*# [bed_mesh default]", "#*# version = 1",
                     "#*# points =",
                     "#*# \t  0.100000, 0.200000, 0.300000",
                     "#*# \t  0.010000, 0.020000, -0.030000", "#*# x_count = 3",
                     "#*# mesh_x_pps = 2", "#*# algo = lagrange",
                     "#*# tension = 0.2",
                     "#*# min_x = 10.0", "#*# max_y = 210.0"):
            check("%s: SAVE_CONFIG has %r" % (kind, line),
                  line in block.splitlines(), block)
        check("%s: SAVE_CONFIG has only the mesh (not the shaper: Klipper"
              " would apply it)" % kind,
              sorted(l for l in block.splitlines() if l.startswith("#*# ["))
              == ["#*# [bed_mesh default]"]
              and all(l.startswith("#*#") for l in block.splitlines()[1:]),
              block)
        if kind.startswith("usb"):
            check("usb stock cal: userdata mounted ro,noload at /tmp/userdata, "
                  "then unmounted",
                  "mount -t ext4 -o ro,noload /dev/mmcblk0p7 R/tmp/userdata"
                  in calls
                  and "umount R/tmp/userdata" in calls
                  and not any("noatime" in c for c in calls),
                  calls)
        else:
            check("stock cal: no second mount of userdata",
                  not any("userdata" in c for c in calls), calls)
        check("%s: no klipper.enable" % kind,
              not os.path.exists(os.path.join(r, "data/ad5x/klipper.enable")))
        first = tree(r)
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, kind, c5, r)
        check("%s: a second boot changes nothing" % kind,
              first == tree(r) and "stock's calibration" not in out,
              diff(first, tree(r))[:4])
    # a printer.cfg the user changed: no block; unit.cfg (missing) still made
    r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, "stock cal")
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    write(os.path.join(cfg, "printer.cfg"), want_cfg + "# mine\n")
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "stock cal",
                                 c5, r)
    check("stock cal, printer.cfg changed by the user: left as it is",
          read(os.path.join(cfg, "printer.cfg")) == want_cfg + "# mine\n"
          and "SAVE_CONFIG" not in out
          and "variable_t0_x: 10.1235" in read(os.path.join(cfg, "unit.cfg")))
    # the user's unit.cfg: kept; the untouched printer.cfg still gets the block
    r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, "stock cal")
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    write(os.path.join(cfg, "unit.cfg"), "# mine\n")
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "stock cal",
                                 c5, r)
    check("stock cal, the user's unit.cfg: kept",
          read(os.path.join(cfg, "unit.cfg")) == "# mine\n"
          and "unit.cfg from stock" not in out
          and "#*# [bed_mesh default]"
          in read(os.path.join(cfg, "printer.cfg")))
    # an AD5X printer.cfg (bring-up data.img): the default replaces it, then
    # gets the block (it is the untouched first-boot copy now)
    r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, "stock cal")
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    write(os.path.join(cfg, "printer.cfg"), OLD_FULL)
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "stock cal",
                                 c5, r)
    pc = read(os.path.join(cfg, "printer.cfg"))
    check("stock cal, another printer's printer.cfg: backed up, default plus "
          "stock's block",
          pc.startswith(want_cfg) and pc.count("SAVE_CONFIG") == 1
          and "[input_shaper]" not in pc
          and "#*# \t  0.100000, 0.200000, 0.300000" in pc
          and read(os.path.join(cfg, "backup-full-config-1/printer.cfg"))
          == OLD_FULL, pc)
    # stock's SAVE_CONFIG without anything usable: no block at all
    r = fixture(tempfile.mkdtemp(dir=tmp) + "/r", img, "stock cal")
    write(os.path.join(r, "data/config/printer.cfg"),
          STOCK_CAL_CFG.replace("shaper_type_x = zv", "shaper_type_x = bogus")
          .replace("x_count = 3", "x_count = 4"))
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, "stock cal",
                                 c5, r)
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    check("stock cal, unusable mesh and shaper: printer.cfg stays the default",
          read(os.path.join(cfg, "printer.cfg")) == want_cfg
          and "not a usable mesh" in err
          and "[input_shaper] X: not usable" in err, err)
    # tmpfs (no partitions): nothing from stock, the image's unit.cfg
    r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT,
                                 "no partitions", c5)
    cfg = os.path.join(r, "data/ad5x/printer_data/config")
    check("no partitions: the image's unit.cfg, printer.cfg the default",
          read(os.path.join(cfg, "unit.cfg"))
          == read(os.path.join(C5, "unit.cfg"))
          and read(os.path.join(cfg, "printer.cfg")) == want_cfg)


def test_other(shell, tmp, img, bins):
    rel = release(tmp, "Foo", 'VERSION_CODENAME="Foo"\n')
    for kind in ("fresh", "old full"):
        r, rc, out, err, calls = run(shell, tmp, img, bins, SCRIPT, kind, rel)
        cfg = os.path.join(r, "data/ad5x/printer_data/config")
        files = sorted(os.listdir(cfg))
        want = [] if kind == "fresh" else ["ifs.cfg", "printer.cfg",
                                           "backup-full-config-1"]
        check("another printer, %s: no Klipper config written" % kind,
              rc == 0 and sorted(files) == sorted(want)
              and (kind == "fresh"
                   or read(os.path.join(cfg, "printer.cfg")) == OLD_FULL)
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
        test_creator5_stock(shell, tmp, img, bins)
        test_other(shell, tmp, img, bins)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
