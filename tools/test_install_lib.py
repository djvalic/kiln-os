#!/usr/bin/env python3
"""tools/install/install-lib.sh: the AD5X's installer (ad5x-install.sh)
sourcing it behaves as its copy from before the shared helpers
(tools/test_install_lib/ad5x-install.sh.7a4babf).

Both copies run, one after the other, in the same made-up printer: a sysfs
tree with the AD5X's partitions, the partitions as plain files, stock's
files, an install bundle (a recovery image, a main OS .zip, SHA256SUMS, a
stand-in ad5x-vendor), and stand-ins on PATH for id, mount, umount,
reboot, df, date and sync (mount unpacks the made-up squashfs images: a
superblock and a tar). Each case compares the exit status, the output,
and every file afterwards (partitions, the stock copy, logs, state)
byte for byte. Cases: --check, the install (stock in slot A or B, with
--reboot), a second run, and every refusal (not root, device tree,
machine name, a moved or missing partition, userdata's size, the running
root, Kiln OS already, not stock, the flag, a mounted slot, no kernel, the
sums, the space, an older stock copy). No Flashforge byte is used.

Also the helpers the Creator 5's test uses (test_c5_install.py): the
made-up squashfs, the PATH stand-ins and the BusyBox runner.

usage: python3 tools/test_install_lib.py [--shell SH] [--busybox ROOTFS]
  --busybox ROOTFS  run both with ROOTFS/bin/busybox (its sh and applets)
                    under qemu-mipsel-static, the way the printer runs them
Not as root.
"""

import argparse
import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW = os.path.join(ROOT, "tools/install/ad5x-install.sh")
LIB = os.path.join(ROOT, "tools/install/install-lib.sh")
OLD = os.path.join(ROOT, "tools/test_install_lib/ad5x-install.sh.7a4babf")

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails += 1
        if detail:
            print("     " + detail.replace("\n", "\n     "))


# --------------------------------------------------------------- made up images
def uimage(name, body, load=0x80F00000):
    """a legacy uImage with right header and data CRCs"""
    hdr = struct.pack(
        ">IIIIIIIBBBB",
        0x27051956,
        0,
        0,
        len(body),
        load,
        load,
        zlib.crc32(body) & 0xFFFFFFFF,
        5,
        5,
        2,
        0,
    ) + name.encode().ljust(32, b"\0")
    hcrc = zlib.crc32(hdr) & 0xFFFFFFFF
    return hdr[:4] + struct.pack(">I", hcrc) + hdr[8:] + body


def fake_squashfs(files, links=None, pad=0):
    """a squashfs superblock (magic, bytes_used) and a tar of FILES
    {path: bytes} and LINKS {path: target}: what the mount stand-in
    unpacks. PAD bytes of filler make it bigger."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as t:
        for p, data in sorted(files.items()):
            ti = tarfile.TarInfo(p)
            ti.size = len(data)
            ti.mtime = 0
            t.addfile(ti, io.BytesIO(data))
        for p, tgt in sorted((links or {}).items()):
            ti = tarfile.TarInfo(p)
            ti.type = tarfile.SYMTYPE
            ti.linkname = tgt
            ti.mtime = 0
            t.addfile(ti)
    body = buf.getvalue() + b"\0" * pad
    sb = bytearray(96)
    sb[0:4] = b"hsqs"
    sb[20:22] = struct.pack("<H", 4)
    used = 96 + len(body)
    sb[40:48] = struct.pack("<Q", used)
    return bytes(sb) + body


# --------------------------------------------------------------- PATH stand-ins
MOUNT = r'''#!/usr/bin/env python3
# mount stand-in: -t squashfs [-o ...] SRC DIR unpacks a made-up squashfs
# (superblock + tar) from SRC, a file, or FAKE_DISK at the sector of
# mmcblk0pN (FAKE_LBAS: N:LBA ...)
import io, os, re, struct, sys, tarfile
a = sys.argv[1:]
pos = []
i = 0
while i < len(a):
    if a[i] in ("-t", "-o"):
        i += 2
        continue
    pos.append(a[i])
    i += 1
log = os.environ.get("FAKE_MOUNTLOG")
if log:
    with open(log, "a") as f:
        f.write(" ".join(a) + "\n")
if len(pos) != 2 or os.environ.get("FAKE_MOUNT_FAIL"):
    sys.exit(32)
src, dst = pos
m = re.search(r"mmcblk0p(\d+)$", src)
lbas = dict(e.split(":") for e in os.environ.get("FAKE_LBAS", "").split())
if os.path.isfile(src):
    f, off = open(src, "rb"), 0
elif m and os.environ.get("FAKE_DISK") and m.group(1) in lbas:
    f, off = open(os.environ["FAKE_DISK"], "rb"), int(lbas[m.group(1)]) * 512
else:
    sys.exit(32)
f.seek(off)
sb = f.read(96)
if sb[:4] != b"hsqs":
    sys.exit(32)
used = struct.unpack("<Q", sb[40:48])[0]
data = f.read(used - 96)
try:
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        if hasattr(tarfile, "data_filter"):
            t.extractall(dst, filter="tar")
        else:
            t.extractall(dst)
except tarfile.TarError:
    sys.exit(32)
'''
UMOUNT = r'''#!/usr/bin/env python3
import os, shutil, sys
d = sys.argv[-1]
if not os.path.isdir(d):
    sys.exit(1)
for n in os.listdir(d):
    p = os.path.join(d, n)
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    else:
        os.unlink(p)
'''
STUBS = {
    "mount": MOUNT,
    "umount": UMOUNT,
    "id": '#!/bin/sh\nif [ "$1" = -u ]; then echo "${FAKE_UID:-0}"; '
    'else exec /usr/bin/id "$@"; fi\n',
    "reboot": '#!/bin/sh\necho "reboot $*" >> "${FAKE_REBOOTLOG:-/dev/null}"\n',
    "df": '#!/bin/sh\n'
    'echo "Filesystem 1024-blocks Used Available Capacity Mounted on"\n'
    'echo "fake 9999999 1 ${FAKE_DF_KB:-9999999} 1% /"\n',
    "date": '#!/bin/sh\ncase "$1" in +*) echo "2026-01-01 00:00:00" ;; '
    '*) echo "Thu Jan  1 00:00:00 UTC 2026" ;; esac\n',
    "sync": "#!/bin/sh\nexit 0\n",
}


def write_exec(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


def make_stubs(d, names=None):
    os.makedirs(d, exist_ok=True)
    for n, text in STUBS.items():
        if names is None or n in names:
            write_exec(os.path.join(d, n), text)
    return d


def busybox_dir(rootfs, d):
    """a directory of BusyBox applets run under qemu-mipsel-static, and
    its sh; None when qemu or the BusyBox is missing"""
    bb = os.path.join(rootfs, "bin/busybox")
    q = shutil.which("qemu-mipsel-static")
    if not q or not os.path.isfile(bb):
        return None
    os.makedirs(d, exist_ok=True)
    write_exec(
        os.path.join(d, ".run"),
        # the applet's name by the shell itself: "basename" here would be
        # this wrapper again (an endless chain of them)
        f'#!/bin/sh\nexec {q} -L {rootfs} {bb} "${{0##*/}}" "$@"\n',
    )
    out = subprocess.run(
        [q, "-L", rootfs, bb, "--list"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for a in out:
        os.symlink(".run", os.path.join(d, a))
    return d


def tree(top, skip=()):
    """every file under TOP: relative path -> sha256 (symlinks: their
    target); for comparing two runs"""
    out = {}
    for dp, dns, fns in os.walk(top):
        dns.sort()
        for n in sorted(fns) + [
            d for d in dns if os.path.islink(os.path.join(dp, d))
        ]:
            p = os.path.join(dp, n)
            r = os.path.relpath(p, top)
            if r in skip:
                continue
            if os.path.islink(p):
                out[r] = "-> " + os.readlink(p)
            else:
                h = hashlib.sha256()
                with open(p, "rb") as f:
                    for b in iter(lambda: f.read(1 << 20), b""):
                        h.update(b)
                out[r] = h.hexdigest()
        for d in dns:
            if not os.listdir(os.path.join(dp, d)):
                out[os.path.relpath(os.path.join(dp, d), top) + "/"] = "dir"
    return out


# ---------------------------------------------------------------- the AD5X
AD5X_LAYOUT = [
    ("kernel", 2048, 16384),
    ("rootfs", 18432, 204800),
    ("kernel2", 223232, 16384),
    ("rootfs2", 239616, 204800),
    ("ota", 444416, 2048),
    ("usershare", 446464, 2097152),
    ("userdata", 2543616, 12238848),
]
STOCK_ROOT = fake_squashfs(
    {
        "etc/ota_bin/ota_local_method.sh": b"#!/bin/sh\n",
        "usr/prog/x": b"stock\n",
    },
    pad=7000,
)
MAIN_ROOT = fake_squashfs(
    {"etc/ad5x-release": b"Kiln OS v9.9.9 (test)\n"},
    {"linuxrc": "bin/busybox"},
    pad=20000,
)
RECOVERY_ROOT = fake_squashfs(
    {
        "etc/ad5x-release": b"Kiln OS recovery v9.9.9\n",
        "etc/ad5x-recovery": b"",
    },
    {"linuxrc": "bin/busybox"},
    pad=9000,
)


def ad5x_env(base, case):
    """a made-up AD5X under BASE (removed first); returns the env"""
    if os.path.exists(base):
        shutil.rmtree(base)
    os.makedirs(base)
    j = lambda *p: os.path.join(base, *p)  # noqa: E731
    layout = [list(e) for e in AD5X_LAYOUT]
    for e in layout:
        if case.get("move") == e[0]:
            e[1] += 8
        if case.get("userdata_size") and e[0] == "userdata":
            e[2] = case["userdata_size"]
    for i, (name, st, sz) in enumerate(layout, 1):
        if case.get("missing") == name:
            continue
        d = j("sys/class/block", f"mmcblk0p{i}")
        os.makedirs(d)
        with open(os.path.join(d, "uevent"), "w") as f:
            f.write(
                f"MAJOR=179\nMINOR={i}\nDEVNAME=mmcblk0p{i}\nDEVTYPE=partition\nPARTN={i}\nPARTNAME={name}\n"
            )
        with open(os.path.join(d, "start"), "w") as f:
            f.write(f"{st}\n")
        with open(os.path.join(d, "size"), "w") as f:
            f.write(f"{sz}\n")
    os.makedirs(j("dev"))
    sizes = {
        1: 8 << 20,
        2: 100 << 20,
        3: 8 << 20,
        4: 100 << 20,
        5: 1 << 20,
        6: 1 << 20,
        7: 1 << 20,
    }
    run_slot = case.get("run", "A")
    k_run = (
        b"" if case.get("no_kernel") else uimage("Linux-5.10.186+", b"K" * 6000)
    )
    contents = {
        1: k_run if run_slot == "A" else uimage("Linux-5.10.186+", b"k" * 5000),
        2: STOCK_ROOT,
        3: uimage("Linux-5.10.186+", b"k" * 5000) if run_slot == "A" else k_run,
        4: STOCK_ROOT,
        5: case.get(
            "flag", b"ota:kernel\n\n" if run_slot == "A" else b"ota:kernel2\n"
        ),
    }
    for i, sz in sizes.items():
        with open(j("dev", f"mmcblk0p{i}"), "wb") as f:
            f.truncate(sz)
            if i in contents:
                f.write(contents[i])
    with open(j("cmdline"), "w") as f:
        f.write(
            case.get(
                "cmdline",
                "console=ttyS0 root=/dev/mmcblk0p"
                f"{2 if run_slot == 'A' else 4} rootwait\n",
            )
        )
    with open(j("mounts"), "w") as f:
        f.write(
            "rootfs / rootfs rw 0 0\n"
            + case.get("mounts", "").replace("{dev}", j("dev"))
        )
    os.makedirs(j("dt"))
    with open(j("dt/compatible"), "wb") as f:
        f.write(case.get("dt", b"ingenic,x2600\0"))
    with open(j("app_startup.sh"), "w") as f:
        f.write(case.get("app", "#!/bin/sh\nMACHINE=AD5X\nPID=0026\n"))
    with open(j("meminfo"), "w") as f:
        f.write("MemTotal:         241000 kB\n")
    os.makedirs(j("root/etc/ota_bin"))
    if not case.get("not_stock"):
        with open(j("root/etc/ota_bin/ota_local_method.sh"), "w") as f:
            f.write("#!/bin/sh\n")
    if case.get("kiln"):
        with open(j("root/etc/ad5x-release"), "w") as f:
            f.write("Kiln OS v1\n")
    os.makedirs(j("data"))
    if case.get("state"):
        os.makedirs(j("data/ad5x/install"))
        with open(j("data/ad5x/install/state"), "w") as f:
            f.write(f"state={case['state']}\n")
    if case.get("old_stock"):
        os.makedirs(j("data/ad5x/stock"))
        for n, data in (
            ("rootfs.squashfs", b"older"),
            ("kernel.img", b"k"),
            ("boot.img", b"B"),
        ):
            with open(j("data/ad5x/stock", n), "wb") as f:
                f.write(data)
        with open(j("data/ad5x/stock/SHA256SUMS"), "w") as f:
            f.write(
                hashlib.sha256(b"older").hexdigest() + "  rootfs.squashfs\n"
            )
    b = j("bundle")
    os.makedirs(b)
    with open(os.path.join(b, "recovery.squashfs"), "wb") as f:
        f.write(RECOVERY_ROOT)
    zp = os.path.join(b, "ad5x-main-9.9.9.zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:
        for n, data in (
            ("rootfs.squashfs", MAIN_ROOT),
            (
                "SHA256SUMS",
                (
                    hashlib.sha256(MAIN_ROOT).hexdigest()
                    + "  rootfs.squashfs\n"
                ).encode(),
            ),
        ):
            z.writestr(
                zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0)), data
            )
    with open(os.path.join(b, "SHA256SUMS"), "w") as f:
        for n in ("recovery.squashfs", "ad5x-main-9.9.9.zip"):
            with open(os.path.join(b, n), "rb") as g:
                data = g.read()
            if case.get("bad_sum") == n:
                data += b"x"
            f.write(hashlib.sha256(data).hexdigest() + "  " + n + "\n")
    with open(os.path.join(b, "VERSION"), "w") as f:
        f.write("9.9.9\n")
    write_exec(
        os.path.join(b, "ad5x-vendor"),
        '#!/bin/sh\n[ "$1" = extract ] || exit 2\nmkdir -p "$3" &&\n'
        'ls "$2" | sed "s/^/x  /" > "$3/SHA256SUMS"\n'
        'echo "vendor: $2 -> $3 ($4)"\n',
    )
    with open(j("sysrq"), "w") as f:
        f.write("")
    env = {
        "PATH": os.environ["PATH"],
        "HOME": base,
        "LC_ALL": "C",
        "AD5X_SYS": j("sys"),
        "AD5X_DEV": j("dev"),
        "AD5X_CMDLINE": j("cmdline"),
        "AD5X_MOUNTS": j("mounts"),
        "AD5X_DT": j("dt"),
        "AD5X_USERDATA": j("data"),
        "AD5X_ROOT": j("root"),
        "AD5X_TMP": j("tmp"),
        "AD5X_APP_STARTUP": j("app_startup.sh"),
        "AD5X_MEMINFO": j("meminfo"),
        "AD5X_SYSRQ": j("sysrq"),
        "AD5X_REBOOT_WAIT": "0",
        "FAKE_REBOOTLOG": j("reboots"),
        "FAKE_MOUNTLOG": j("mountlog"),
        "FAKE_DF_KB": str(case.get("df_kb", 9999999)),
    }
    if case.get("uid"):
        env["FAKE_UID"] = str(case["uid"])
    if case.get("no_root"):
        env["AD5X_ROOT"] = (
            ""  # the chroot check runs (on this computer's /proc)
        )
    return env


AD5X_CASES = [
    ("check, stock in slot A", {}, ["--check"]),
    ("install, stock in slot A", {}, ["--yes"]),
    ("install and restart", {}, ["--yes", "--reboot"]),
    ("install, stock in slot B", {"run": "B"}, ["--yes"]),
    ("check, stock in slot B", {"run": "B"}, ["--check"]),
    ("second run after the switch", {"state": "flag-set"}, ["--yes"]),
    ("second run, --retry", {"state": "flag-set"}, ["--yes", "--retry"]),
    ("after a finished install", {"state": "done"}, ["--check"]),
    ("after a return to stock", {"state": "returned"}, ["--check"]),
    ("an unfinished earlier attempt", {"state": "slot-written"}, ["--yes"]),
    ("an older stock copy", {"old_stock": True}, ["--yes"]),
    ("not root", {"uid": 1000}, ["--check"]),
    ("another device tree", {"dt": b"ingenic,x2000\0"}, ["--check"]),
    ("another machine", {"app": "MACHINE=Creator5Pro\n"}, ["--check"]),
    ("rootfs2 moved", {"move": "rootfs2"}, ["--check"]),
    ("no kernel2 partition", {"missing": "kernel2"}, ["--check"]),
    ("userdata of another size", {"userdata_size": 11935744}, ["--check"]),
    ("userdata moved", {"move": "userdata"}, ["--check"]),
    ("running root unknown", {"cmdline": "root=/dev/sda1\n"}, ["--check"]),
    ("Kiln OS already", {"kiln": True}, ["--check"]),
    ("not stock", {"not_stock": True}, ["--check"]),
    ("flag names the other slot", {"flag": b"ota:kernel2\n"}, ["--check"]),
    (
        "slot B mounted",
        {"mounts": "{dev}/mmcblk0p4 /mnt squashfs ro 0 0\n"},
        ["--check"],
    ),
    ("no kernel in the running slot", {"no_kernel": True}, ["--check"]),
    ("recovery image damaged", {"bad_sum": "recovery.squashfs"}, ["--check"]),
    ("main zip damaged", {"bad_sum": "ad5x-main-9.9.9.zip"}, ["--check"]),
    ("too little space", {"df_kb": 1000}, ["--check"]),
    ("the chroot check (no AD5X_ROOT)", {"no_root": True}, ["--check"]),
    ("usage", {}, ["--bogus"]),
]


def run_ad5x(sh, script, base, case, args, stubs, bbdir, lib=LIB):
    env = ad5x_env(base, case)
    path = [stubs] + ([bbdir] if bbdir else []) + [env["PATH"]]
    env["PATH"] = ":".join(path)
    b = os.path.join(base, "bundle")
    shutil.copy(script, os.path.join(b, "ad5x-install.sh"))
    if script == NEW:
        shutil.copy(lib, os.path.join(b, "install-lib.sh"))
    p = subprocess.run(
        [sh, os.path.join(b, "ad5x-install.sh"), *args],
        env=env,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    files = tree(base, skip=("bundle/install-lib.sh", "bundle/ad5x-install.sh"))
    return p.returncode, p.stdout, p.stderr, files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shell", default="sh")
    ap.add_argument("--busybox", metavar="ROOTFS")
    a = ap.parse_args()
    if not a.busybox and not shutil.which("hexdump"):
        # the scripts under test read the eMMC's bytes with hexdump
        # (BusyBox's on the printer)
        print("needs hexdump on this computer (Debian, Ubuntu: bsdextrautils)")
        return 1
    if os.geteuid() == 0:
        print("not as root")
        return 1
    T = tempfile.mkdtemp(prefix="test-install-lib-")
    try:
        stubs = make_stubs(os.path.join(T, "stubs"))
        sh, bbdir = a.shell, None
        if a.busybox:
            bbdir = busybox_dir(a.busybox, os.path.join(T, "bb"))
            if not bbdir:
                print("skip: no qemu-mipsel-static or BusyBox in", a.busybox)
                return 0
            sh = os.path.join(bbdir, "sh")
        base = os.path.join(T, "printer")
        for name, case, args in AD5X_CASES:
            old = run_ad5x(sh, OLD, base, case, args, stubs, bbdir)
            new = run_ad5x(sh, NEW, base, case, args, stubs, bbdir)
            same = old == new
            detail = ""
            if not same:
                for lbl, x, y in (
                    ("exit", old[0], new[0]),
                    ("stdout", old[1], new[1]),
                    ("stderr", old[2], new[2]),
                ):
                    if x != y:
                        detail += f"{lbl}:\n--- old\n{x}\n--- new\n{y}\n"
                if old[3] != new[3]:
                    ks = sorted(set(old[3]) | set(new[3]))
                    detail += "files: " + ", ".join(
                        k for k in ks if old[3].get(k) != new[3].get(k)
                    )
            check(f"AD5X as before: {name} (exit {new[0]})", same, detail)

        # the cases mean something: a few outcomes of the new one
        def outcome(case, args):
            return run_ad5x(sh, NEW, base, case, args, stubs, bbdir)

        rc, out, _, files = outcome({}, ["--yes"])
        check(
            "install: exit 0, flag set",
            rc == 0 and "boot flag 'ota:kernel2'" in out,
        )
        rc, out, _, _ = outcome({"move": "rootfs2"}, ["--check"])
        check(
            "moved partition: refused (3)",
            rc == 3 and "boot loader expects" in out,
        )
        rc, out, _, _ = outcome({"userdata_size": 11935744}, ["--check"])
        check(
            "userdata size: noted, check OK",
            rc == 0 and "note: userdata" in out and "CHECK OK" in out,
        )
        rc, out, _, _ = outcome({"missing": "kernel2"}, ["--check"])
        check(
            "missing partition: refused",
            rc == 3 and "layout differs from the AD5X's" in out,
        )
        # without the shared file next to it: a clear error, nothing done
        env = ad5x_env(base, {})
        env["PATH"] = stubs + ":" + env["PATH"]
        b = os.path.join(base, "bundle")
        shutil.copy(NEW, os.path.join(b, "ad5x-install.sh"))
        p = subprocess.run(
            [sh, os.path.join(b, "ad5x-install.sh"), "--check"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        check(
            "no install-lib.sh: exit 1, said",
            p.returncode == 1 and "install-lib.sh is missing" in p.stderr,
        )
        # the comparison sees a change: a shared helper's message altered
        with open(LIB) as f:
            src = f.read()
        bad = os.path.join(T, "install-lib.sh.changed")
        with open(bad, "w") as f:
            f.write(
                src.replace("the boot loader expects", "the boot loader wants")
            )
        case = ({"move": "rootfs2"}, ["--check"])
        check(
            "a changed helper is caught",
            run_ad5x(sh, OLD, base, *case, stubs, bbdir)
            != run_ad5x(sh, NEW, base, *case, stubs, bbdir, lib=bad),
        )
        # the stick gets the shared file
        with open(os.path.join(ROOT, "tools/make_install_stick.sh")) as f:
            check(
                "make_install_stick.sh copies install-lib.sh",
                "tools/install/install-lib.sh" in f.read(),
            )
    finally:
        shutil.rmtree(T, ignore_errors=True)
    print(f"{fails} failed" if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
