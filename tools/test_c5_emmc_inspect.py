#!/usr/bin/env python3
"""tools/install/creator5/c5-emmc-inspect.sh on eMMC images built here
(docs/creator5/install.md, "The inspector").

Each image is a sparse file with the Creator 5's layout: the boot ROM
block (INGE), a GPT at 0x200 with entries at 0x400, an SPL header (LPSM)
at 0x4400 with a banner and the partition table as the stock SPL holds
it, the ota flag, uImage headers with right CRCs over made-up bodies, and
squashfs superblocks. No byte of Flashforge's comes into it.

Checked: the flag rule (11 bytes "ota:kernel2" is slot B, anything else
slot A, as the SPL compares it), the running slot and whether the flag
agrees, the GPT against the SPL's table (userdata's size only noted), the
SPL's own table, whose SPL it is, kernel kinds and CRCs, roots, --full's
hashes and comparisons, exit codes, and that the image is the same before
and after every run (the script reads only).

usage: python3 tools/test_c5_emmc_inspect.py [--shell SH]
"""

import argparse
import re
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools/install/creator5/c5-emmc-inspect.sh")

LAYOUT = [
    ("kernel", 2048, 16384),
    ("rootfs", 18432, 204800),
    ("kernel2", 223232, 16384),
    ("rootfs2", 239616, 204800),
    ("ota", 444416, 2048),
    ("usershare", 446464, 2097152),
    ("userdata", 2543616, 11935744),
]
IMAGE_BYTES = (444416 + 2048) * 512  # through ota: what the script reads

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails += 1


def uimage(name, body, load=0x80F00000, bad_hcrc=False, bad_dcrc=False):
    dcrc = zlib.crc32(body) & 0xFFFFFFFF
    if bad_dcrc:
        dcrc ^= 1
    nm = name.encode().ljust(32, b"\0")
    hdr = (
        struct.pack(
            ">IIIIIIIBBBB",
            0x27051956,
            0,
            0,
            len(body),
            load,
            load,
            dcrc,
            5,
            5,
            2,
            0,
        )
        + nm
    )
    hcrc = zlib.crc32(hdr) & 0xFFFFFFFF
    if bad_hcrc:
        hcrc ^= 1
    return hdr[:4] + struct.pack(">I", hcrc) + hdr[8:] + body


def squashfs(used, comp=3, fill=b"R"):
    sb = bytearray(96)
    sb[0:4] = b"hsqs"
    sb[20:22] = struct.pack("<H", comp)
    sb[40:48] = struct.pack("<Q", used)
    return bytes(sb) + fill * (used - 96)


def spl(
    banner=b"U-Boot SPL 2013.07-00000-test (Jan 1 2026 - 00:00:00)",
    table=LAYOUT,
    extra=b"",
):
    """0x4400-0xA3FF: LPSM header, a banner, the {name, start, sectors}
    table (name pointers made up)"""
    s = bytearray(b"\xff" * 0x6000)
    s[0:8] = b"LPSM" + struct.pack("<I", 40)
    s[0x100 : 0x100 + 0x500] = bytes(0x500)
    t = b"".join(
        struct.pack("<III", 0x80005000 + 8 * i, st, sz)
        for i, (_, st, sz) in enumerate(table)
    )
    s[0x4000 : 0x4000 + len(banner) + 1] = b"\0" + banner
    s[0x4864 : 0x4864 + len(t)] = t
    s[0x5000 : 0x5000 + len(extra)] = extra
    return bytes(s)


def gpt(layout=LAYOUT):
    ents = b""
    for name, st, sz in layout:
        ents += (
            b"\x11" * 16
            + b"\x22" * 16
            + struct.pack("<QQQ", st, st + sz - 1, 0)
            + name.encode("utf-16-le").ljust(72, b"\0")
        )
    return b"EFI PART" + bytes(504), ents


def build(
    path,
    flag=b"ota:kernel\n\n",
    gpt_layout=LAYOUT,
    spl_bytes=None,
    kern_a=None,
    kern_b=None,
    root_a=None,
    root_b=None,
    first=True,
):
    with open(path, "wb") as f:
        f.truncate(IMAGE_BYTES)
        if first:
            f.seek(0)
            f.write(b"INGE" + bytes(508))
            h, e = gpt(gpt_layout)
            f.write(h)
            f.write(e)
            f.seek(0x4400)
            f.write(spl_bytes if spl_bytes is not None else spl())
        lba = {n: st for n, st, _ in LAYOUT}
        for part, data in (
            ("kernel", kern_a),
            ("kernel2", kern_b),
            ("rootfs", root_a),
            ("rootfs2", root_b),
            ("ota", flag),
        ):
            if data is not None:
                f.seek(lba[part] * 512)
                f.write(data)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(shell, img, *args):
    before = sha(img)
    p = subprocess.run(
        [shell, SCRIPT, *args, img], capture_output=True, text=True, check=False
    )
    check(
        f"read only ({' '.join(args) or 'headers'}, {os.path.basename(img)})",
        sha(img) == before,
    )
    kv = {}
    for line in p.stdout.splitlines():
        if "=" in line and not line.startswith("--"):
            k, v = line.split("=", 1)
            kv.setdefault(k, v)
    return p, kv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shell", default="sh")
    a = ap.parse_args()
    sh = a.shell
    if not shutil.which("hexdump"):
        # the script under test reads the eMMC's bytes with hexdump
        # (BusyBox's on the printer)
        print("needs hexdump on this computer (Debian, Ubuntu: bsdextrautils)")
        return 1
    T = tempfile.mkdtemp()
    img = os.path.join(T, "disk.img")
    k1 = uimage("Linux-5.10.186+", b"K" * 5000)
    k2 = uimage("Linux-5.10.186+", b"k" * 7000)
    r = squashfs(70000)

    # 1. as the backed-up unit: stock in both, flag ota:kernel (two newlines)
    build(img, kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check("exit 0", p.returncode == 0)
    check("first MiB ok", kv.get("first_mib") == "ok")
    check("Flashforge's SPL", kv.get("boot_loader") == "flashforge")
    check("SPL table matches", kv.get("spl_table") == "matches")
    check("GPT ok", kv.get("gpt") == "ok")
    check("GPT p4 line", kv.get("gpt_4") == "rootfs2 239616 204800 ok")
    check("flag text", kv.get("flag") == "ota:kernel")
    check("flag hex", kv.get("flag_hex") == "6f74613a6b65726e656c0a0a00000000")
    check("boots A", kv.get("boots") == "A")
    check(
        "image: not running",
        kv.get("running") == "none" and kv.get("flag_agrees") == "n/a",
    )
    check("kernel A stock", kv.get("kernel_A_kind") == "stock")
    check(
        "kernel A header",
        kv.get("kernel_A")
        == "uimage Linux-5.10.186+ size=5000 load=0x80f00000"
        " ep=0x80f00000 hcrc=ok",
    )
    check("root B", kv.get("root_B") == "squashfs used=70000 comp=lzo")
    check("no hashes without --full", "sha256" not in p.stdout)

    p, kv = run(sh, img, "--full")
    check(
        "full: dcrc ok",
        "dcrc=ok" in kv.get("kernel_A", "")
        and "dcrc=ok" in kv.get("kernel_B", ""),
    )
    check(
        "full: kernel sha",
        ("sha256=" + hashlib.sha256(k1).hexdigest()) in kv.get("kernel_A", ""),
    )
    check(
        "full: root sha",
        kv.get("root_A", "").endswith(
            "sha256=" + hashlib.sha256(r).hexdigest()
        ),
    )
    check("full: kernels differ", kv.get("same_kernel") == "no")
    check("full: roots same", kv.get("same_root") == "yes")

    # 2. the flag: only the first 11 bytes, exactly "ota:kernel2"
    for flag, want in (
        (b"ota:kernel2\n", "B"),
        (b"ota:kernel2", "B"),
        (b"ota:kernel2xyz", "B"),
        (b"ota:kernel\n", "A"),
        (b"ota:kernel3\n", "A"),
        (b"OTA:kernel2\n", "A"),
        (b" ota:kernel2", "A"),
        (b"\0" * 16, "A"),
        (b"\xff" * 16, "A"),
    ):
        build(
            img,
            flag=flag.ljust(16, b"\0") if flag[:1] != b"\xff" else flag,
            kern_a=k1,
            kern_b=k2,
            root_a=r,
            root_b=r,
        )
        p, kv = run(sh, img)
        check(f"flag {flag!r} boots {want}", kv.get("boots") == want)

    # 3. the running slot from the command line
    cl = os.path.join(T, "cmdline")
    build(img, flag=b"ota:kernel2\n", kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    for line, run_s, agrees in (
        ("console=ttyS0 root=/dev/mmcblk0p4 rootwait ro", "B", "yes"),
        ("root=/dev/mmcblk0p2 rootwait", "A", "no"),
        ("root=PARTLABEL=rootfs2", "B", "yes"),
        ("rdinit=/init c5.root=x", "none", "n/a"),
    ):
        with open(cl, "w") as f:
            f.write(line + "\n")
        p, kv = run(sh, img, "--cmdline", cl)
        check(
            f"running {run_s} ({line})",
            kv.get("running") == run_s and kv.get("flag_agrees") == agrees,
        )
        if agrees == "no":
            check("pending switch said", "a switch is pending" in p.stdout)
    p, kv = run(sh, img, "--cmdline", "-")
    check("--cmdline -: none", kv.get("running") == "none")

    # 4. GPT: a moved partition differs; userdata's size alone doesn't
    moved = [(n, st + (8 if n == "rootfs2" else 0), sz) for n, st, sz in LAYOUT]
    build(img, gpt_layout=moved, kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check(
        "moved rootfs2: differs",
        kv.get("gpt") == "differs" and kv.get("gpt_4", "").endswith("DIFFERS"),
    )
    check("moved rootfs2: said", "nothing may be installed" in p.stdout)
    big = [(n, st, sz * 2 if n == "userdata" else sz) for n, st, sz in LAYOUT]
    build(img, gpt_layout=big, kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check(
        "bigger userdata: ok",
        kv.get("gpt") == "ok"
        and kv.get("gpt_7") == "userdata 2543616 23871488 ok",
    )
    renamed = [
        ("rootfsB" if n == "rootfs2" else n, st, sz) for n, st, sz in LAYOUT
    ]
    build(img, gpt_layout=renamed, kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check("renamed p4: differs", kv.get("gpt") == "differs")

    # 5. the SPL: another table, Kiln's SPL, none
    t = [(n, st + (2048 if n == "kernel2" else 0), sz) for n, st, sz in LAYOUT]
    build(img, spl_bytes=spl(table=t), kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check(
        "SPL table differs: kernel2", kv.get("spl_table") == "differs: kernel2"
    )
    build(
        img,
        spl_bytes=spl(banner=b"U-Boot SPL 2026.01", extra=b"KILNCLK\0"),
        kern_a=k1,
        kern_b=k2,
        root_a=r,
        root_b=r,
    )
    p, kv = run(sh, img)
    check(
        "Kiln's SPL",
        kv.get("boot_loader") == "kiln" and kv.get("spl_table") == "unknown",
    )
    build(img, first=False, kern_a=k1, kern_b=k2, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check(
        "empty first MiB",
        kv.get("first_mib", "").startswith("missing:")
        and kv.get("boot_loader") == "unknown",
    )
    check("empty first MiB: GPT differs", kv.get("gpt") == "differs")

    # 6. kernels and roots
    build(
        img,
        kern_a=uimage("Linux-5.10.186+", b"K" * 5000, bad_hcrc=True),
        kern_b=uimage("Linux-6.6-creator5", b"x" * 3000, bad_dcrc=True),
        root_a=r,
        root_b=None,
    )
    p, kv = run(sh, img, "--full")
    check("bad header CRC", "hcrc=BAD" in kv.get("kernel_A", ""))
    check(
        "bad data CRC",
        "dcrc=BAD" in kv.get("kernel_B", "")
        and "hcrc=ok" in kv.get("kernel_B", ""),
    )
    check("Kiln's kernel kind", kv.get("kernel_B_kind") == "kiln")
    check("no root B", kv.get("root_B") == "none")
    check("no same_root without both", "same_root" not in kv)
    build(
        img,
        kern_a=k1,
        kern_b=uimage("Kiln U-Boot 2026.01", b"u" * 900, load=0x80100000),
        root_a=r,
        root_b=squashfs(500, comp=4),
    )
    p, kv = run(sh, img)
    check("U-Boot in kernel2", kv.get("kernel_B_kind") == "uboot")
    check("xz root", kv.get("root_B") == "squashfs used=500 comp=xz")
    build(img, kern_a=k1, kern_b=None, root_a=r, root_b=r)
    p, kv = run(sh, img)
    check(
        "no uImage in kernel2",
        kv.get("kernel_B") == "none" and kv.get("kernel_B_kind") == "none",
    )
    huge = bytearray(squashfs(96))
    huge[40:48] = struct.pack("<Q", 204800 * 512 + 1)
    build(img, kern_a=k1, kern_b=k2, root_a=r, root_b=bytes(huge))
    p, kv = run(sh, img, "--full")
    check(
        "root larger than the slot",
        "BAD(larger than the slot)" in kv.get("root_B", ""),
    )

    # 7. usage, unreadable disk
    p = subprocess.run(
        [sh, SCRIPT, os.path.join(T, "missing.img")],
        capture_output=True,
        text=True,
        check=False,
    )
    check("unreadable: exit 1", p.returncode == 1)
    p = subprocess.run(
        [sh, SCRIPT, "--bogus"], capture_output=True, text=True, check=False
    )
    check("usage: exit 2", p.returncode == 2)
    p = subprocess.run(
        [sh, SCRIPT, "a", "b"], capture_output=True, text=True, check=False
    )
    check("two disks: exit 2", p.returncode == 2)

    # 8. static: nothing in the script writes a device or mounts
    with open(SCRIPT) as f:
        src = f.read()
    # without comments (whole lines, and " # ..." after code)
    code = "\n".join(
        re.sub(r"\s#\s.*$", "", l)
        for l in src.splitlines()
        if not l.lstrip().startswith("#")
    )
    check("no dd of=", " of=" not in code)
    check("no mount", "mount" not in code)
    redirs = re.findall(r"\d?>>?\s*[^\s|;)]+", code)
    check(
        "redirections only to /dev/null and stderr",
        all(r.endswith("/dev/null") or r in ("2>&1", ">&2") for r in redirs),
    )

    for f in os.listdir(T):
        os.unlink(os.path.join(T, f))
    os.rmdir(T)
    print(f"{fails} failed" if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
