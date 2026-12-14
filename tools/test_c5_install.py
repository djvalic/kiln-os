#!/usr/bin/env python3
"""tools/install/creator5/c5-install.sh on eMMC images built here
(docs/creator5/install.md, phase 1).

Each printer is made up: an image file of the eMMC's start (GPT to ota)
with the Creator 5's layout, the known SPL banner and table, made-up stock
kernels (uImages with right CRCs) and roots, the ota flag; a sysfs tree
for it; partition "devices" (C5_DEV/mmcblk0pN: small files naming the
image and the partition's sectors, which the dd and mount stand-ins below
read and write as the kernel's partition devices: inside the partition
only, a write past its end fails with ENOSPC); stock's files (device
tree, app_startup.sh, /etc/ota_bin); a bundle with a made-up Creator 5
root and SHA256SUMS. mount and umount are stand-ins that unpack the
made-up squashfs images (test_install_lib.py), so nothing needs root and
no block device is touched. No Flashforge byte is used.

Checked: --check on a good printer (what each step would do, nothing
written); every refusal (exit 3, nothing written); the install's writes
and read-backs (p3 = p1's kernel, p4 = the image, the stock copy, the
state, the flag left alone, nothing else on the disk changed; every
write through a partition device, none on the whole disk); a write
bounded by a short partition device; a second
run; a stop (kill -9) at every point of steps 1-4, then the install run
again and the undo; the undo (with --purge, with the flag on B, with
another root in p4); --set-flag (refused without --accept-risk, before
the install, over a changed slot; then written and read back);
--stock (one write, read back, also from slot B); the install again
after --stock (the update path); an image file without sysfs (--check
only); and in every run that the first MiB, p1, p2, the flag sector's
rest and what follows are never written.

usage: python3 tools/test_c5_install.py [--shell SH] [--busybox ROOTFS]
  --busybox ROOTFS  also run everything with ROOTFS/bin/busybox (its sh
                    and applets) under qemu-mipsel-static; skipped
                    without qemu or the BusyBox
Not as root.
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_c5_emmc_inspect as insp
import test_install_lib as tl

ROOT = tl.ROOT
SCRIPT = os.path.join(ROOT, "tools/install/creator5/c5-install.sh")
INSPECT = os.path.join(ROOT, "tools/install/creator5/c5-emmc-inspect.sh")
LAYOUT = insp.LAYOUT
LBA = {n: st for n, st, _ in LAYOUT}
P3, P4, OTA = LBA["kernel2"] * 512, LBA["rootfs2"] * 512, LBA["ota"] * 512
KB, RB = 8 << 20, 100 << 20
IMAGE_BYTES = insp.IMAGE_BYTES
SPL_BANNER = (
    b"U-Boot SPL 2013.07-00437-g6b5883518-dirty (Nov 11 2025 - 18:29:19)"
)

K1 = tl.uimage("Linux-5.10.186+", b"K" * 6000)
K2 = tl.uimage("Linux-5.10.186+", b"k" * 5000)
STOCK = tl.fake_squashfs(
    {"etc/ota_bin/x.sh": b"#!/bin/sh\n", "usr/prog/a": b"stock\n"}, pad=9000
)
STOCK_B = tl.fake_squashfs(
    {"etc/ota_bin/x.sh": b"#!/bin/sh\n", "usr/prog/a": b"older stock\n"},
    pad=8000,
)
OSR = b'NAME="Kiln OS"\nVERSION_CODENAME="Creator5"\n'


def description(printer):
    """the device.json the build writes (board/common/post-build.sh)"""
    board = os.path.join(ROOT, "buildroot", "board")
    return subprocess.run(
        [sys.executable, os.path.join(board, "common", "kiln_device.py"),
         "json", os.path.join(board, printer, "device.toml")],
        capture_output=True, check=True).stdout


DESC = description("creator5")


def kiln_root(osr=OSR, release=True, recovery=False, linuxrc=True, pad=30000,
              desc=DESC):
    files = {"usr/lib/os-release": osr} if osr is not None else {}
    if desc is not None:
        files["etc/kiln/device.json"] = desc
    if release:
        files["etc/ad5x-release"] = b"Kiln OS v9.9.9 (test)\n"
    if recovery:
        files["etc/ad5x-recovery"] = b""
    return tl.fake_squashfs(
        files, {"linuxrc": "bin/busybox"} if linuxrc else {}, pad=pad
    )


IMG = kiln_root()

# --------------------------------------------- partition devices, stand-ins
# A partition "device" is a small file: MAGIC DISK START SECTORS. dd and
# mount below treat it as the kernel treats /dev/mmcblk0pN: a window on
# DISK that ends where the partition ends.
MAGIC = "FAKE-BLOCKDEV "
BLOCKDEV = r"""
MAGIC = b"FAKE-BLOCKDEV "
def blockdev(p):
    try:
        with open(p, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if not head.startswith(MAGIC):
        return None
    disk, start, n = head[len(MAGIC):].split()
    return disk.decode(), int(start) * 512, int(n) * 512
"""
# dd: a shell front (fast: the inspector's many reads of the disk image)
# logs every of= to FAKE_DDLOG and hands a call with a partition device
# (a file in FAKE_DEVDIR) to .dd-blockdev; anything else goes to the real
# dd, FAKE_REAL_DD (an absolute path, never this file: no name lookup, no
# chain of stand-ins)
DD = r"""#!/bin/sh
for a; do
	case $a in
	of=*) [ -n "$FAKE_DDLOG" ] && echo "$a" >> "$FAKE_DDLOG" ;;
	esac
done
for a; do
	case $a in
	if=*|of=*)
		f=${a#*=}
		if [ "${f%/*}" = "$FAKE_DEVDIR" ] && [ -f "$f" ]; then
			exec python3 "${0%/*}/.dd-blockdev" "$@"
		fi ;;
	esac
done
case $FAKE_REAL_DD in
/*) [ "$FAKE_REAL_DD" -ef "$0" ] || exec "$FAKE_REAL_DD" "$@" ;;
esac
echo "dd stand-in: FAKE_REAL_DD unset or this file" >&2
exit 99
"""
# .dd-blockdev: dd on a partition device (if= reads stop at its end, of=
# writes past it fail as ENOSPC after what fits)
DD_BLOCKDEV = (
    "#!/usr/bin/env python3\nimport os, sys\n"
    + BLOCKDEV
    + r"""
ops = {}
for a in sys.argv[1:]:
    k, sep, v = a.partition("=")
    if not sep or k not in ("if", "of", "bs", "count", "skip", "seek", "conv"):
        sys.stderr.write("dd stand-in: unknown operand %s\n" % a)
        sys.exit(1)
    ops[k] = v
src, dst = ops.get("if"), ops.get("of")
bi = blockdev(src) if src else None
bo = blockdev(dst) if dst else None
bs = int(ops.get("bs", "512"))
want = int(ops["count"]) * bs if "count" in ops else None
skip, seek = int(ops.get("skip", "0")) * bs, int(ops.get("seek", "0")) * bs
conv = set(c for c in ops.get("conv", "").split(",") if c)
if conv - {"notrunc", "fsync"}:
    sys.stderr.write("dd stand-in: conv %s\n" % ops["conv"])
    sys.exit(1)
if bi:
    disk, base, size = bi
    n = max(0, size - skip)
    n = n if want is None else min(n, want)
    with open(disk, "rb") as f:
        f.seek(base + skip)
        data = f.read(n)
elif src == "/dev/zero":
    data = bytes(want)
else:
    with open(src, "rb") as f:
        f.seek(skip)
        data = f.read(-1 if want is None else want)
if bo:
    disk, base, size = bo
    room = max(0, size - seek)
    with open(disk, "r+b") as f:
        f.seek(base + seek)
        f.write(data[:room])
        f.flush()
        os.fsync(f.fileno())
    if len(data) > room:
        sys.stderr.write(
            "dd: error writing '%s': No space left on device\n" % dst
        )
        sys.exit(1)
elif dst:
    with open(dst, "r+b" if os.path.exists(dst) else "w+b") as f:
        if "notrunc" not in conv:
            f.truncate(seek)
        f.seek(seek)
        f.write(data)
else:
    sys.stdout.buffer.write(data)
sys.stderr.write("%d+0 records in\n%d+0 records out\n" % (
    len(data) // bs, len(data) // bs))
"""
)
# mount: a partition device's window copied out, then the squashfs
# stand-in (.mount-image, test_install_lib.py's) on the copy
MOUNT = (
    "#!/usr/bin/env python3\nimport os, subprocess, sys, tempfile\n"
    + BLOCKDEV
    + r"""
a = sys.argv[1:]
# a kernel without a loop driver (stock's on a 5 Pro): loop mounts fail
if os.environ.get("FAKE_NO_LOOP") and any(
        a[k] == "-o" and "loop" in a[k + 1].split(",")
        for k in range(len(a) - 1)):
    sys.stderr.write("mount: can't setup loop device: No such device or address\n")
    sys.exit(1)
i = 0
while i < len(a):
    if a[i] in ("-t", "-o"):
        i += 2
        continue
    bd = blockdev(a[i])
    if bd:
        disk, base, size = bd
        fd, tmp = tempfile.mkstemp()
        with open(disk, "rb") as f, os.fdopen(fd, "wb") as o:
            f.seek(base)
            o.write(f.read(size))
        a[i] = tmp
        break
    i += 1
else:
    tmp = None
inner = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".mount-image")
rc = subprocess.call([sys.executable, inner] + a)
if tmp:
    os.unlink(tmp)
sys.exit(rc)
"""
)
# the host's dd, found before the stand-ins are on PATH
HOST_DD = shutil.which("dd")

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails += 1
        if detail:
            print("     " + detail.strip().replace("\n", "\n     "))


def rd(path, off, n):
    with open(path, "rb") as f:
        f.seek(off)
        return f.read(n)


def h(b):
    return hashlib.sha256(b).hexdigest()


def region_sha(path, off, n):
    s = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(off)
        while n > 0:
            b = f.read(min(n, 1 << 20))
            if not b:
                break
            s.update(b)
            n -= len(b)
    return s.hexdigest()


def protected(path):
    """the first MiB, p1, p2, the flag sector's rest of p5 and what follows
    (never written by the installer)"""
    return region_sha(path, 0, P3), region_sha(
        path, OTA + 512, IMAGE_BYTES - OTA - 512
    )


def writes(pr):
    """the of= of every dd since the last call (FAKE_DDLOG), the probe's
    in C5_TMP left out: (path, "blockdev" or "file")"""
    try:
        with open(pr.j("ddlog")) as f:
            out = [
                line.rstrip("\n")[3:]
                for line in f
                if not line.startswith("of=" + pr.j("tmp"))
            ]
        os.unlink(pr.j("ddlog"))
    except FileNotFoundError:
        out = []

    def kind(p):
        try:
            is_dev = rd(p, 0, len(MAGIC)) == MAGIC.encode()
            return "blockdev" if is_dev else "file"
        except OSError:
            return "file"

    return [(p, kind(p)) for p in out]


class Printer:
    """a made-up Creator 5 under BASE (removed first)"""

    def __init__(self, base, **c):
        self.base = base
        self.c = c
        if os.path.exists(base):
            shutil.rmtree(base)
        os.makedirs(base)
        j = self.j
        self.disk = j("mmcblk0")
        spl_b = insp.spl(
            banner=c.get("banner", SPL_BANNER),
            table=c.get("spl_table", LAYOUT),
            extra=c.get("spl_extra", b""),
        )
        insp.build(
            self.disk,
            flag=c.get("flag", b"ota:kernel\n\n"),
            gpt_layout=c.get("gpt_layout", LAYOUT),
            spl_bytes=spl_b,
            kern_a=c.get("k1", K1),
            kern_b=c.get("k2", K2),
            root_a=c.get("r1", STOCK),
            root_b=c.get("r2", STOCK),
            first=c.get("first", True),
        )
        sys_layout = c.get("sys_layout", LAYOUT)
        for i, (name, st, sz) in enumerate(sys_layout, 1):
            if c.get("sys_missing") == name:
                continue
            d = j("sys/class/block", f"mmcblk0p{i}")
            os.makedirs(d)
            dev = c.get("devname", {}).get(name, f"mmcblk0p{i}")
            with open(os.path.join(d, "uevent"), "w") as f:
                f.write(
                    f"MAJOR=179\nMINOR={i}\nDEVNAME={dev}\nDEVTYPE=partition\nPARTN={i}\nPARTNAME={name}\n"
                )
            with open(os.path.join(d, "start"), "w") as f:
                f.write(f"{st}\n")
            with open(os.path.join(d, "size"), "w") as f:
                f.write(f"{sz}\n")
        os.makedirs(j("dev"))
        # the partition devices: the kernel's view (sysfs's), or a size
        # of their own (dev_sectors: a device shorter than the partition)
        for i, (name, st, sz) in enumerate(sys_layout, 1):
            if c.get("dev_missing") == name:
                continue
            sz = c.get("dev_sectors", {}).get(name, sz)
            with open(j("dev", f"mmcblk0p{i}"), "w") as f:
                f.write(f"{MAGIC}{self.disk} {st} {sz}\n")
        with open(j("cmdline"), "w") as f:
            f.write(
                c.get(
                    "cmdline",
                    "console=ttyS0,115200n8 init=/linuxrc "
                    "root=/dev/mmcblk0p2 rootwait ro\n",
                )
            )
        with open(j("mounts"), "w") as f:
            f.write(
                "/dev/root / squashfs ro 0 0\n"
                + c.get("mounts", "").replace("{dev}", j("dev"))
            )
        os.makedirs(j("dt"))
        with open(j("dt/compatible"), "wb") as f:
            f.write(c.get("dt", b"ingenic,x2600\0"))
        with open(j("app_startup.sh"), "w") as f:
            f.write(
                c.get("app", '#!/bin/sh\nMACHINE=Creator5Pro\r\nPID=0029\n')
            )
        os.makedirs(j("proc/1"))
        os.symlink(c.get("proc_root", "/"), j("proc/1/root"))
        with open(j("proc/devices"), "w") as f:
            f.write("Block devices:\n%s179 mmc\n"
                    % ("" if c.get("no_loop") else "  7 loop\n"))
        os.makedirs(j("root/etc"))
        if not c.get("not_stock"):
            os.makedirs(j("root/etc/ota_bin"))
        if c.get("kiln"):
            with open(j("root/etc/ad5x-release"), "w") as f:
                f.write("Kiln OS v1\n")
        os.makedirs(j("data"))
        b = j("bundle")
        os.makedirs(b)
        img = c.get("img", IMG)
        if img is not None:
            with open(os.path.join(b, "rootfs.squashfs"), "wb") as f:
                f.write(img)
                if c.get("img_size"):
                    f.truncate(c["img_size"])
            if c.get("sums", True):
                with open(os.path.join(b, "rootfs.squashfs"), "rb") as f:
                    s = h(f.read())
                if c.get("bad_sum"):
                    s = h(b"other")
                name = c.get("sums_name", "rootfs.squashfs")
                with open(os.path.join(b, "SHA256SUMS"), "w") as f:
                    f.write(f"{s}  {name}\n")
        self.orig = {
            "p3": region_sha(self.disk, P3, KB),
            "p4_stock": h(rd(self.disk, P4, len(c.get("r2", STOCK)))),
            "flag": rd(self.disk, OTA, 512),
        }

    def j(self, *p):
        return os.path.join(self.base, *p)

    def env(self, stubs, bbdir, **over):
        e = {
            "PATH": ":".join(
                [stubs] + ([bbdir] if bbdir else []) + [os.environ["PATH"]]
            ),
            "HOME": self.base,
            "LC_ALL": "C",
            "C5_SYS": self.j("sys"),
            "C5_DEV": self.j("dev"),
            "C5_MOUNTS": self.j("mounts"),
            "C5_CMDLINE": self.j("cmdline"),
            "C5_DT": self.j("dt"),
            "C5_PROC": self.j("proc"),
            "C5_USERDATA": self.j("data"),
            "C5_ROOT": self.j("root"),
            "C5_APP_STARTUP": self.j("app_startup.sh"),
            "C5_TMP": self.j("tmp"),
            "FAKE_REAL_DD": os.path.join(bbdir, "dd") if bbdir else HOST_DD,
            "FAKE_DDLOG": self.j("ddlog"),
            "FAKE_DEVDIR": self.j("dev"),
            "FAKE_DF_KB": "9999999",
        }
        e.update(over)
        return {k: v for k, v in e.items() if v is not None}


class Runner:
    def __init__(self, sh, stubs, bbdir, base):
        self.sh, self.stubs, self.bbdir, self.base = sh, stubs, bbdir, base

    def printer(self, **c):
        return Printer(self.base, **c)

    def run(self, pr, *args, env=None, script=SCRIPT):
        before = protected(pr.disk)
        p = subprocess.run(
            [
                self.sh,
                script,
                "--dir",
                pr.j("bundle"),
                "--disk",
                pr.disk,
                *args,
            ],
            env=pr.env(self.stubs, self.bbdir, **(env or {})),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        if protected(pr.disk) != before:
            check(
                f"first MiB, p1, p2, p5's rest untouched ({' '.join(args)})",
                False,
            )
        return p.returncode, p.stdout + p.stderr

    def inspect(self, pr, *args):
        p = subprocess.run(
            [self.sh, INSPECT, *args, "--cmdline", "-", pr.disk],
            env=pr.env(self.stubs, self.bbdir),
            capture_output=True,
            text=True,
            check=False,
        )
        kv = {}
        for line in p.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv.setdefault(k, v)
        return kv


def state(pr):
    try:
        with open(pr.j("data/ad5x/install/state")) as f:
            return dict(
                line.rstrip("\n").split("=", 1) for line in f if "=" in line
            )
    except FileNotFoundError:
        return {}


def installed_ok(r, pr, name, img=IMG):
    """the disk and files after steps 1-4"""
    d = pr.disk
    check(f"{name}: p3 = p1's kernel", rd(d, P3, len(K1)) == K1)
    check(f"{name}: p4 = the image", rd(d, P4, len(img)) == img)
    check(f"{name}: flag unchanged", rd(d, OTA, 512) == pr.orig["flag"])
    s = pr.j("data/ad5x/stock")
    ok = (
        os.path.isfile(os.path.join(s, "kernel2.img"))
        and tl.tree(s).get("kernel2.img") == pr.orig["p3"]
        and tl.tree(s).get("rootfs.squashfs") == h(pr.c.get("r1", STOCK))
    )
    check(f"{name}: stock saved (kernel2.img = p3 before, rootfs = p2)", ok)
    st = state(pr)
    check(
        f"{name}: state root-written",
        st.get("state") == "root-written"
        and st.get("root_sha") == h(img)
        and st.get("root_size") == str(len(img)),
        repr(st),
    )
    kv = r.inspect(pr, "--full")
    check(
        f"{name}: inspector: kernel_B whole, same_kernel, boots A",
        "hcrc=ok dcrc=ok" in kv.get("kernel_B", "")
        and kv.get("same_kernel") == "yes"
        and kv.get("boots") == "A",
    )


def as_before(r, pr, name, stock_r2=STOCK):
    """p3, p4's root and the flag as on the made-up stock printer"""
    d = pr.disk
    check(f"{name}: p3 as before", region_sha(d, P3, KB) == pr.orig["p3"])
    check(
        f"{name}: p4's root as before",
        h(rd(d, P4, len(stock_r2))) == pr.orig["p4_stock"],
    )
    check(f"{name}: flag slot A", rd(d, OTA, 11) != b"ota:kernel2")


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
    T = tempfile.mkdtemp(prefix="test-c5-install-")
    try:
        stubs = tl.make_stubs(
            os.path.join(T, "stubs"), names=("umount", "id", "df", "sync")
        )
        tl.write_exec(os.path.join(stubs, ".mount-image"), tl.MOUNT)
        tl.write_exec(os.path.join(stubs, "mount"), MOUNT)
        tl.write_exec(os.path.join(stubs, "dd"), DD)
        tl.write_exec(os.path.join(stubs, ".dd-blockdev"), DD_BLOCKDEV)
        if not HOST_DD or os.path.dirname(HOST_DD) == stubs:
            print("no dd on PATH")
            return 1
        shells = [(a.shell, None, a.shell)]
        if a.busybox:
            bb = tl.busybox_dir(a.busybox, os.path.join(T, "bb"))
            if bb:
                shells.append((os.path.join(bb, "sh"), bb, "busybox"))
            else:
                print(
                    "skip busybox: no qemu-mipsel-static or",
                    os.path.join(a.busybox, "bin/busybox"),
                )
        for sh, bbdir, label in shells:
            print(f"== {label}")
            cases(
                Runner(sh, stubs, bbdir, os.path.join(T, "printer")), T, label
            )
        static()
    finally:
        shutil.rmtree(T, ignore_errors=True)
    print(f"{fails} failed" if fails else "all passed")
    return 1 if fails else 0


def cases(r, T, label):
    # ---------------------------------------------------------------- --check
    pr = r.printer()
    before = region_sha(pr.disk, 0, IMAGE_BYTES)
    rc, out = r.run(pr, "--check")
    check("check: exit 0, CHECK OK", rc == 0 and "CHECK OK" in out, out)
    for want in (
        "step 1: would save to",
        "kernel2.img (p3 as it is",
        "step 2: would make",
        f"step 3: would write p1's kernel ({len(K1)} bytes, sha256 {h(K1)})"
        f" into p3 ({pr.j('dev/mmcblk0p3')}, sector 223232 of mmcblk0)",
        f"step 4: would write the image ({len(IMG)} bytes)"
        f" into p4 ({pr.j('dev/mmcblk0p4')}, sector 239616 of mmcblk0)",
        "step 6: not done by the install",
        "Creator5Pro",
    ):
        check(f"check says: {want[:60]}", want in out, out)
    check(
        "check: disk unchanged", region_sha(pr.disk, 0, IMAGE_BYTES) == before
    )
    check("check: nothing on userdata", os.listdir(pr.j("data")) == [])

    # ---------------------------------------------------------------- refusals
    moved = [(n, st + (8 if n == "rootfs2" else 0), sz) for n, st, sz in LAYOUT]
    big_k = tl.uimage("Linux-5.10.186+", b"K" * 6000)
    bad_dcrc = big_k[:-1] + b"X"
    refusals = [
        ("not root", {}, {"FAKE_UID": "1000"}, "run as root"),
        ("in a chroot", {"proc_root": T}, {"C5_ROOT": ""}, "inside a chroot"),
        ("another device tree", {"dt": b"ingenic,x2000\0"}, {}, "device tree"),
        ("an AD5X", {"app": "MACHINE=AD5X\n"}, {}, "machine name is 'AD5X'"),
        (
            "no machine name",
            {"app": "#!/bin/sh\n"},
            {},
            "machine name is 'unknown'",
        ),
        ("Kiln OS running", {"kiln": True}, {}, "runs Kiln OS"),
        (
            "not stock",
            {"not_stock": True},
            {},
            "doesn't look like the stock firmware",
        ),
        (
            "sysfs: rootfs2 moved",
            {"sys_layout": moved},
            {},
            "partition rootfs2 at 239624:204800",
        ),
        (
            "sysfs: no kernel2",
            {"sys_missing": "kernel2"},
            {},
            "no eMMC partition 'kernel2'",
        ),
        (
            "sysfs: kernel2 on another disk",
            {"devname": {"kernel2": "mmcblk1p3"}},
            {},
            "partition kernel2 is mmcblk1p3",
        ),
        ("GPT: rootfs2 moved", {"gpt_layout": moved}, {}, "the GPT differs"),
        (
            "unknown SPL build",
            {
                "banner": b"U-Boot SPL 2013.07-00437-gaaaaaaaaa"
                b" (Jan 1 2026 - 00:00:00)"
            },
            {},
            "unknown SPL",
        ),
        (
            "Kiln's SPL",
            {"banner": b"U-Boot SPL 2026.01", "spl_extra": b"KILNCLK\0"},
            {},
            "doesn't hold Flashforge's SPL",
        ),
        (
            "SPL table differs",
            {
                "spl_table": [
                    (n, st + (2048 if n == "kernel2" else 0), sz)
                    for n, st, sz in LAYOUT
                ]
            },
            {},
            "partition table: differs: kernel2",
        ),
        (
            "empty first MiB",
            {"first": False},
            {},
            "first MiB isn't as expected",
        ),
        (
            "stock in slot B",
            {
                "flag": b"ota:kernel2\n",
                "cmdline": "root=/dev/mmcblk0p4 rootwait\n",
            },
            {},
            "stock runs from slot B",
        ),
        (
            "not started from the eMMC",
            {"cmdline": "rdinit=/init\n"},
            {},
            "not running from slot A or B",
        ),
        ("flag pending", {"flag": b"ota:kernel2\n"}, {}, "a switch is pending"),
        (
            "slot A kernel: data CRC",
            {"k1": bad_dcrc},
            {},
            "isn't a whole stock kernel",
        ),
        (
            "slot A kernel: Kiln's",
            {"k1": tl.uimage("Linux-6.6-creator5", b"x" * 3000)},
            {},
            "isn't a whole stock kernel",
        ),
        (
            "slot A root: none",
            {"r1": b"\0" * 512},
            {},
            "slot A's root (p2) isn't a squashfs",
        ),
        (
            "slot B root: none",
            {"r2": b"\0" * 512},
            {},
            "slot B's root (p4) isn't a squashfs",
        ),
        (
            "p4 mounted",
            {"mounts": "{dev}/mmcblk0p4 /mnt squashfs ro 0 0\n"},
            {},
            "mmcblk0p4 is mounted",
        ),
        (
            "p3 mounted",
            {"mounts": "{dev}/mmcblk0p3 /mnt vfat ro 0 0\n"},
            {},
            "mmcblk0p3 is mounted",
        ),
        (
            "p5 mounted",
            {"mounts": "{dev}/mmcblk0p5 /mnt vfat ro 0 0\n"},
            {},
            "mmcblk0p5 is mounted",
        ),
        (
            "no partition device p4",
            {"dev_missing": "rootfs2"},
            {},
            "no partition device",
        ),
        ("no image", {"img": None}, {}, "no image"),
        (
            "image not squashfs",
            {"img": b"\x7fELF" + bytes(100)},
            {},
            "is not a squashfs image",
        ),
        ("image too big", {"img_size": RB + 1}, {}, "slot B's root holds"),
        ("no SHA256SUMS", {"sums": False}, {}, "no "),
        (
            "image not in SHA256SUMS",
            {"sums_name": "other.squashfs"},
            {},
            "isn't listed in",
        ),
        ("image damaged", {"bad_sum": True}, {}, "is damaged"),
        (
            "an AD5X image",
            {"img": kiln_root(osr=b'VERSION_CODENAME="AD5X"\n')},
            {},
            "VERSION_CODENAME 'AD5X'",
        ),
        (
            "an image without codename",
            {"img": kiln_root(osr=b'NAME="Kiln OS"\n')},
            {},
            "VERSION_CODENAME 'none'",
        ),
        (
            "the recovery OS",
            {"img": kiln_root(recovery=True)},
            {},
            "the recovery OS",
        ),
        (
            "not Kiln OS",
            {"img": kiln_root(release=False)},
            {},
            "no /etc/ad5x-release",
        ),
        ("no /linuxrc", {"img": kiln_root(linuxrc=False)}, {}, "no /linuxrc"),
        ("image doesn't mount", {}, {"FAKE_MOUNT_FAIL": "1"}, "can't mount"),
        # image compatibility (device.json): a device tree that is
        # another Kiln printer's board refuses the image
        (
            "the image on an AD5X's device tree",
            {"dt": b"flashforge,ad5x\0ingenic,x2600\0"},
            {},
            "an image for flashforge,creator5; this printer's device tree"
            " is 'flashforge,ad5x ingenic,x2600', another printer's",
        ),
        (
            "an image whose boards are the AD5X's",
            {"dt": b"flashforge,creator5\0ingenic,x2600\0",
             "img": kiln_root(desc=description("ad5x"))},
            {},
            "an image for flashforge,ad5x; this printer's device tree",
        ),
        ("too little space", {}, {"FAKE_DF_KB": "1000"}, "MiB free, needs"),
    ]
    for name, c, env, want in refusals:
        pr = r.printer(**c)
        before = region_sha(pr.disk, 0, IMAGE_BYTES)
        rc, out = r.run(pr, "--check", env=env)
        check(
            f"refused: {name}",
            rc == 3 and "NOT DONE" in out and want in out,
            f"exit {rc}\n{out}",
        )
        rc2, out2 = r.run(pr, "--yes", env=env)
        check(
            f"refused: {name}: the install too, nothing written",
            rc2 == 3
            and region_sha(pr.disk, 0, IMAGE_BYTES) == before
            and not os.path.exists(pr.j("data/ad5x")),
            f"exit {rc2}\n{out2}",
        )
    # image compatibility: accepted where the tree names this printer, or
    # names no Kiln printer (stock's 5.10: the codename decides), and for
    # an image without a description (before it)
    for name, c in (
        ("Kiln's tree of the Creator 5",
         {"dt": b"flashforge,creator5\0ingenic,x2600\0"}),
        ("stock's tree", {"dt": b"ingenic,x2600\0"}),
        ("a tree with other strings",
         {"dt": b"ingenic,x2600\0ingenic,halley6\0"}),
        ("an image without a description", {"img": kiln_root(desc=None)}),
    ):
        pr = r.printer(**c)
        rc, out = r.run(pr, "--check")
        check(f"image compatibility: {name}: check OK",
              rc == 0 and "CHECK OK" in out, f"exit {rc}\n{out}")
    if label != "busybox":
        # a dd without conv=fsync (BusyBox built without it)
        pr = r.printer()
        sd = os.path.join(T, "nofsync")
        os.makedirs(sd, exist_ok=True)
        tl.write_exec(
            os.path.join(sd, "dd"),
            '#!/bin/sh\ncase "$*" in *fsync*) '
            'echo "dd: invalid conv" >&2; exit 1 ;; esac\n'
            'exec /bin/dd "$@"\n',
        )
        rc, out = r.run(
            pr,
            "--check",
            env={"PATH": sd + ":" + pr.env(r.stubs, r.bbdir)["PATH"]},
        )
        check(
            "refused: dd without conv=fsync",
            rc == 3 and "conv=fsync" in out,
            out,
        )

    # ------------------------------------- no loop driver (stock's on a 5 Pro)
    nl = {"FAKE_NO_LOOP": "1"}
    p2 = r.printer(no_loop=True)
    rc, out = r.run(p2, "--check", env=nl)
    check("no loop driver: check OK, contents checked after step 4",
          rc == 0 and "CHECK OK" in out
          and "no loop driver in this kernel" in out, out)
    rc, out = r.run(p2, "--yes", env=nl)
    check("no loop driver: install exit 0", rc == 0, out)
    installed_ok(r, p2, "no loop driver")
    p2 = r.printer(no_loop=True,
                   img=kiln_root(osr=b'VERSION_CODENAME="AD5X"\n'))
    rc, out = r.run(p2, "--yes", env=nl)
    check("no loop driver, an AD5X image: fails after step 4",
          rc == 1 and "p4 after writing: VERSION_CODENAME 'AD5X'" in out,
          out)
    check("no loop driver, an AD5X image: not root-written, flag on stock",
          state(p2).get("state") == "kernel2-written"
          and rd(p2.disk, OTA, 512) == p2.orig["flag"], repr(state(p2)))
    rc, out = r.run(p2, "--undo", "--yes", env=nl)
    check("no loop driver, an AD5X image: undo exit 0", rc == 0, out)
    as_before(r, p2, "no loop driver, AD5X image undone")
    # a loop driver whose mount fails: refused before any write, as before
    p2 = r.printer()
    rc, out = r.run(p2, "--yes", env=nl)
    check("loop driver but the loop mount fails: refused, nothing written",
          rc == 3 and "can't mount" in out
          and region_sha(p2.disk, P3, KB) == p2.orig["p3"], out)

    # -------------------------------------------------------------- the install
    pr = r.printer()
    rc, out = r.run(pr, "--yes")
    check("install: exit 0", rc == 0, out)
    installed_ok(r, pr, "install")
    check(
        "install: test boot printed",
        "chainload-c5.sh stage root=/dev/mmcblk0p4 ad5x.noslot" in out,
    )
    check(
        "install: the flag not moved, said",
        "NOT moved" in out and "--set-flag --accept-risk" in out,
    )
    check(
        "install: p3 beyond the uImage as before",
        rd(pr.disk, P3 + len(K1), 4096) == bytes(4096),
    )
    st = pr.j("data/ad5x/stock")
    check(
        "install: no rootfs2.squashfs (p4 = p2)",
        not os.path.exists(os.path.join(st, "rootfs2.squashfs")),
    )
    with open(os.path.join(st, "MANIFEST.txt")) as f:
        man = f.read()
    check(
        "install: MANIFEST p4_from",
        "p4_from=rootfs.squashfs" in man
        and "spl_banner=U-Boot SPL 2013.07-00437" in man,
    )
    p = subprocess.run(
        ["sha256sum", "-c", "SHA256SUMS"],
        cwd=st,
        capture_output=True,
        check=False,
    )
    check("install: SHA256SUMS checks", p.returncode == 0)
    with open(pr.j("data/ad5x/install/install.log")) as f:
        lg = f.read()
    check(
        "install: log has every step",
        all(f"step {n}/6" in lg for n in range(1, 7))
        and "=== Kiln OS installer" in lg,
    )
    check(
        "install: no tmp log left behind",
        not os.path.exists(pr.j("tmp/install.log")),
    )
    # a second run checks, doesn't write
    before = region_sha(pr.disk, 0, IMAGE_BYTES)
    files = tl.tree(st)
    rc, out = r.run(pr, "--check")
    check(
        "second run: check says nothing to do",
        rc == 0
        and "step 3: nothing" in out
        and "step 4: nothing" in out
        and "step 1: nothing" in out,
        out,
    )
    rc, out = r.run(pr, "--yes")
    check(
        "second run: exit 0, nothing rewritten",
        rc == 0
        and "p3 already holds" in out
        and "p4 already holds" in out
        and region_sha(pr.disk, 0, IMAGE_BYTES) == before
        and tl.tree(st) == files,
        out,
    )
    clean = region_sha(pr.disk, 0, IMAGE_BYTES)

    # ---------------------------------------------------------------- the undo
    rc, out = r.run(pr, "--undo", "--yes")
    check("undo: exit 0", rc == 0, out)
    as_before(r, pr, "undo")
    check(
        "undo: state undone, copies kept",
        state(pr).get("state") == "undone" and os.path.isdir(st),
    )
    kv = r.inspect(pr, "--full")
    check(
        "undo: inspector: kernel_B sha as before",
        kv.get("kernel_B", "").endswith("sha256=" + h(K2)),
    )
    rc, out = r.run(pr, "--undo", "--yes")
    check(
        "undo again: nothing to write",
        rc == 0 and "p4 already holds" in out and "p3 already holds" in out,
        out,
    )
    rc, out = r.run(pr, "--undo", "--purge", "--yes")
    check(
        "undo --purge: copies and state gone, log in C5_TMP",
        rc == 0
        and not os.path.exists(pr.j("data/ad5x/stock"))
        and not os.path.exists(pr.j("data/ad5x/install"))
        and os.path.isfile(pr.j("tmp/install.log")),
        out,
    )
    as_before(r, pr, "undo --purge")
    rc, out = r.run(pr, "--undo", "--yes")
    check(
        "undo with nothing saved: refused",
        rc == 3 and "no saved stock system" in out,
        out,
    )

    # another stock root in p4: saved on its own, put back by the undo
    pr = r.printer(r2=STOCK_B)
    rc, out = r.run(pr, "--yes")
    st = pr.j("data/ad5x/stock")
    check(
        "p4 differs from p2: rootfs2.squashfs saved",
        rc == 0 and tl.tree(st).get("rootfs2.squashfs") == h(STOCK_B),
        out,
    )
    r.run(pr, "--undo", "--yes")
    as_before(r, pr, "p4 differs: undo", stock_r2=STOCK_B)

    # the saved copies don't match or are damaged
    pr = r.printer()
    r.run(pr, "--yes")
    with open(pr.j("data/ad5x/stock/kernel2.img"), "r+b") as f:
        f.write(b"X")
    rc, out = r.run(pr, "--check")
    check(
        "damaged stock copy: install refused",
        rc == 3 and "damaged or incomplete" in out,
        out,
    )
    rc, out = r.run(pr, "--undo", "--yes")
    check(
        "damaged stock copy: undo refused",
        rc == 3 and "damaged or incomplete" in out,
        out,
    )
    pr = r.printer()
    r.run(pr, "--yes")
    with open(pr.disk, "r+b") as f:  # p2 changed after the copy (stock updated)
        f.seek(LBA["rootfs"] * 512 + 200)
        f.write(b"Z")
    rc, out = r.run(pr, "--check")
    check(
        "stock copy of another p2: refused",
        rc == 3 and "isn't this printer's slot A" in out,
        out,
    )

    # ---------------------------------------------------------------- stops
    for point, slot in (
        ("s1-copied", None),
        ("s1-done", None),
        ("s2-done", None),
        ("s3-zeroed", "p3"),
        ("s3-body", "p3"),
        ("s4-zeroed", "p4"),
        ("s4-body", "p4"),
    ):
        pr = r.printer()
        rc, out = r.run(pr, "--yes", env={"C5_TEST_STOP": point})
        check(
            f"stop at {point}: killed",
            rc != 0 and f"stopping at {point}" in out,
            f"exit {rc}\n{out}",
        )
        check(
            f"stop at {point}: flag on stock",
            rd(pr.disk, OTA, 512) == pr.orig["flag"],
        )
        kv = r.inspect(pr)
        if slot == "p3":
            check(
                f"stop at {point}: no uImage in p3",
                kv.get("kernel_B") == "none",
                kv.get("kernel_B", ""),
            )
        if slot == "p4":
            check(
                f"stop at {point}: no squashfs in p4",
                kv.get("root_B") == "none",
                kv.get("root_B", ""),
            )
        rc, out = r.run(pr, "--yes")
        check(f"stop at {point}: run again: exit 0", rc == 0, out)
        installed_ok(r, pr, f"stop at {point}, run again")
        check(
            f"stop at {point}, run again: disk as a clean install",
            region_sha(pr.disk, 0, IMAGE_BYTES) == clean,
        )
        pr = r.printer()
        r.run(pr, "--yes", env={"C5_TEST_STOP": point})
        rc, out = r.run(pr, "--undo", "--purge", "--yes")
        if point == "s1-copied":
            check(
                f"stop at {point}: undo: nothing saved, refused",
                rc == 3 and "no saved stock system" in out,
                out,
            )
        else:
            check(f"stop at {point}: undo: exit 0", rc == 0, out)
        as_before(r, pr, f"stop at {point}, undo")
    # a stop in the undo, then the undo again
    for point in ("undo-p4-body", "undo-p3-zeroed"):
        pr = r.printer()
        r.run(pr, "--yes")
        rc, out = r.run(pr, "--undo", "--yes", env={"C5_TEST_STOP": point})
        check(
            f"undo stopped at {point}",
            rc != 0 and f"stopping at {point}" in out,
            out,
        )
        rc, out = r.run(pr, "--undo", "--yes")
        check(f"undo stopped at {point}: undo again: exit 0", rc == 0, out)
        as_before(r, pr, f"undo stopped at {point}, again")

    # --------------------------------------------------------------- --set-flag
    pr = r.printer()
    before = region_sha(pr.disk, 0, IMAGE_BYTES)
    rc, out = r.run(pr, "--set-flag", "--yes")
    check(
        "set-flag without --accept-risk: refused, the rule said",
        rc == 3 and "section 5" in out,
        out,
    )
    rc, out = r.run(pr, "--set-flag", "--accept-risk", "--yes")
    check(
        "set-flag before the install: refused",
        rc == 3 and "steps 1-4 aren't done" in out,
        out,
    )
    check(
        "set-flag refused: disk unchanged",
        region_sha(pr.disk, 0, IMAGE_BYTES) == before,
    )
    r.run(pr, "--yes")
    rc, out = r.run(pr, "--set-flag", "--yes")
    check(
        "set-flag after the install, no --accept-risk: refused",
        rc == 3 and rd(pr.disk, OTA, 512) == pr.orig["flag"],
        out,
    )
    with open(pr.disk, "r+b") as f:  # p4 changed after the install
        f.seek(P4 + 5000)
        f.write(b"!")
    rc, out = r.run(pr, "--set-flag", "--accept-risk", "--yes")
    check(
        "set-flag over a changed p4: refused",
        rc == 3 and "isn't as installed" in out,
        out,
    )
    r.run(pr, "--yes")  # writes p4 again
    rc, out = r.run(pr, "--set-flag", "--accept-risk", "--yes")
    flag = rd(pr.disk, OTA, 512)
    check("set-flag: exit 0", rc == 0, out)
    check(
        "set-flag: 'ota:kernel2' and a newline, the rest of the sector kept",
        flag == b"ota:kernel2\n" + pr.orig["flag"][12:],
    )
    check("set-flag: inspector boots B", r.inspect(pr).get("boots") == "B")
    check("set-flag: state flag-set", state(pr).get("state") == "flag-set")
    rc, out = r.run(pr, "--check")
    check(
        "flag on B, stock still running: install refused (pending)",
        rc == 3 and "a switch is pending" in out,
        out,
    )

    # ---------------------------------------------------------------- --stock
    before = region_sha(pr.disk, 0, OTA)
    rc, out = r.run(pr, "--stock", "--yes")
    check("stock: exit 0", rc == 0, out)
    check(
        "stock: the flag sector as on stock again",
        rd(pr.disk, OTA, 512) == pr.orig["flag"],
    )
    check(
        "stock: one write (nothing before the flag changed)",
        region_sha(pr.disk, 0, OTA) == before,
    )
    check("stock: inspector boots A", r.inspect(pr).get("boots") == "A")
    check("stock: state stock", state(pr).get("state") == "stock")
    rc, out = r.run(pr, "--stock", "--yes")
    check(
        "stock again: nothing written",
        rc == 0 and "nothing written" in out,
        out,
    )
    # from Kiln OS in slot B (flag on B, running B: no stock files there)
    r.run(pr, "--set-flag", "--accept-risk", "--yes")
    with open(pr.j("cmdline"), "w") as f:
        f.write("root=/dev/mmcblk0p4 rootwait\n")
    rc, out = r.run(
        pr,
        "--stock",
        "--yes",
        env={"C5_APP_STARTUP": pr.j("none"), "C5_DT": pr.j("none")},
    )
    check(
        "stock from slot B: exit 0, flag on A",
        rc == 0 and rd(pr.disk, OTA, 512) == pr.orig["flag"],
        out,
    )
    rc, out = r.run(pr, "--stock", "--yes", env={"FAKE_UID": "1000"})
    check("stock: not root, refused", rc == 3, out)
    pr2 = Printer(
        r.base + "-2", banner=b"U-Boot SPL 2013.07-other", flag=b"ota:kernel2\n"
    )
    rc, out = r.run(pr2, "--stock", "--yes")
    check(
        "stock: unknown SPL, refused, nothing written",
        rc == 3 and rd(pr2.disk, OTA, 12) == b"ota:kernel2\n",
        out,
    )
    # the update path: stock again, the install again
    with open(pr.j("cmdline"), "w") as f:
        f.write("root=/dev/mmcblk0p2 rootwait\n")
    img2 = kiln_root(pad=45000)
    with open(pr.j("bundle/rootfs.squashfs"), "wb") as f:
        f.write(img2)
    with open(pr.j("bundle/SHA256SUMS"), "w") as f:
        f.write(f"{h(img2)}  rootfs.squashfs\n")
    rc, out = r.run(pr, "--yes")
    check(
        "after --stock: install a new image: exit 0",
        rc == 0 and "step 1: stock already saved" in out,
        out,
    )
    installed_ok(r, pr, "update", img=img2)
    check(
        "update: kernel2.img still the first p3",
        tl.tree(pr.j("data/ad5x/stock")).get("kernel2.img") == pr.orig["p3"],
    )
    # a set flag, and stock runs again: Kiln OS didn't finish starting
    r.run(pr, "--set-flag", "--accept-risk", "--yes")
    with open(pr.disk, "r+b") as f:  # try-once put the flag back
        f.seek(OTA)
        f.write(b"ota:kernel\n")
    rc, out = r.run(pr, "--check")
    check(
        "after a failed start: refused without --retry",
        rc == 3 and "--retry" in out,
        out,
    )
    rc, out = r.run(pr, "--check", "--retry")
    check("after a failed start: --retry", rc == 0 and "CHECK OK" in out, out)
    # undo with the flag on B (right after --set-flag)
    pr = r.printer()
    r.run(pr, "--yes")
    r.run(pr, "--set-flag", "--accept-risk", "--yes")
    rc, out = r.run(pr, "--undo", "--yes")
    check(
        "undo with the flag on B: exit 0",
        rc == 0 and "flag back on slot A" in out,
        out,
    )
    as_before(r, pr, "undo with the flag on B")
    check(
        "undo with the flag on B: the flag sector as before",
        rd(pr.disk, OTA, 512) == pr.orig["flag"],
    )

    # ----------------------------------------------------- image file, no sysfs
    pr = r.printer()
    before = region_sha(pr.disk, 0, IMAGE_BYTES)
    rc, out = r.run(pr, "--check", env={"C5_SYS": None})
    check(
        "image file without sysfs: --check OK, said",
        rc == 0
        and "CHECK OK" in out
        and "check only" in out
        and "step 3: would write" in out,
        out,
    )
    for args in (["--yes"], ["--stock", "--yes"], ["--undo", "--yes"]):
        rc, out = r.run(pr, *args, env={"C5_SYS": None})
        check(
            f"image file without sysfs: {args[0]} refused, nothing written",
            rc == 3
            and "no partition devices to write through" in out
            and region_sha(pr.disk, 0, IMAGE_BYTES) == before
            and not writes(pr),
            out,
        )

    # ------------------------------------------------- the partition devices
    pr = r.printer()
    p3, p4, p5 = (pr.j(f"dev/mmcblk0p{i}") for i in (3, 4, 5))
    writes(pr)
    rc, out = r.run(pr, "--yes")
    w = writes(pr)
    check(
        "devices: the install writes p3 and p4 through their devices only",
        rc == 0
        and w
        and all(k == "blockdev" for _, k in w)
        and {d for d, _ in w} == {p3, p4},
        repr(w) + "\n" + out,
    )
    rc, out = r.run(pr, "--set-flag", "--accept-risk", "--yes")
    w = writes(pr)
    check(
        "devices: the flag written through p5 only, one write",
        rc == 0
        and w == [(p5, "blockdev")]
        and rd(pr.disk, OTA, 12) == b"ota:kernel2\n",
        repr(w) + "\n" + out,
    )
    rc, out = r.run(pr, "--undo", "--yes")
    w = writes(pr)
    check(
        "devices: the undo writes p5, p4, p3 through their devices only",
        rc == 0
        and w
        and all(k == "blockdev" for _, k in w)
        and {d for d, _ in w} == {p3, p4, p5},
        repr(w) + "\n" + out,
    )
    as_before(r, pr, "devices: undo")

    # a p4 device shorter than the image (16 KiB): the device, not the
    # installer's arithmetic, stops the write at its end
    short = 32
    pr = r.printer(dev_sectors={"rootfs2": short})
    before = rd(pr.disk, 0, IMAGE_BYTES)
    rc, out = r.run(pr, "--yes")
    after = rd(pr.disk, 0, IMAGE_BYTES)
    end = P4 + short * 512
    check(
        "short device: the install fails writing p4's body",
        rc == 1 and "mmcblk0p4 (the body" in out,
        out,
    )
    check(
        "short device: nothing past the device's end written",
        after[end:] == before[end:],
    )
    check(
        "short device: no squashfs magic left in p4 (header zeroed)",
        after[P4 : P4 + 4] == bytes(4),
    )
    check(
        "short device: before p4 only p3 changed (step 3)",
        after[:P3] == before[:P3] and after[P3 : P3 + len(K1)] == K1,
    )

    # ---------------------------------------------------------------- usage
    for args in (
        ["--bogus"],
        ["--check", "--undo"],
        ["--purge"],
        ["--accept-risk"],
        ["--dir"],
    ):
        p = subprocess.run(
            [r.sh, SCRIPT, *args], capture_output=True, text=True, check=False
        )
        check(f"usage: {' '.join(args)}: exit 2", p.returncode == 2)
    p = subprocess.run(
        [r.sh, SCRIPT, "--help"], capture_output=True, text=True, check=False
    )
    check(
        "--help: the header",
        p.returncode == 0
        and "usage: c5-install.sh" in p.stdout
        and "C5_TEST_STOP" in p.stdout,
    )


def static():
    """every write is one of four dd lines (dwrite_last's three, to its
    partition device, flag_write's one, to p5's); none to the whole disk;
    dwrite_last only into p3 and p4"""
    with open(SCRIPT) as f:
        src = f.read()
    code = "\n".join(
        re.sub(r"\s#\s.*$", "", line)
        for line in src.splitlines()
        if not line.lstrip().startswith("#")
    )
    check("static: nothing written to the whole disk", 'of="$DISK"' not in code)
    check(
        "static: three dd writes in dwrite_last, one to p5",
        len(re.findall(r'of="\$2"', code)) == 3
        and len(re.findall(r'of="\$PDEV5"', code)) == 1,
    )
    check(
        "static: no other of=", len(re.findall(r"\bof=", code)) == 5
    )  # + the probe in C5_TMP
    calls = re.findall(r"^\s*dwrite_last (\S+) (\S+) (\S+)", code, re.M)
    check(
        "static: dwrite_last only into p3 and p4, bounded by their sizes",
        calls
        and all(
            (dev, n) in (('"$PDEV3"', "$KBYTES"), ('"$PDEV4"', "$RBYTES"))
            for _, dev, n in calls
        ),
        repr(calls),
    )
    flags = re.findall(r"flag_write ([^\s;]+)", code)
    check(
        "static: the flag written only as ota:kernel / ota:kernel2",
        sorted(set(flags) - {"TEXT:"}) == ["ota:kernel", "ota:kernel2"],
        repr(flags),
    )
    i = code.index("if [ $mode = flag ]; then")
    j = code.index("flag_write ota:kernel2", i)
    check(
        "static: --accept-risk checked before the flag write",
        i < code.index('[ -n "$accept" ] || refuse', i) < j,
    )


if __name__ == "__main__":
    sys.exit(main())
