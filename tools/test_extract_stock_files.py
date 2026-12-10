#!/usr/bin/env python3
"""tools/extract-stock-files.sh against fake stock sources built here
(docs/stock-files.md). No printer, no network: the SSH source is a
stand-in command (KILN_SSH) that runs the remote shell on a folder
(KILN_STOCK_REMOTE_ROOT). Every file is made up here; no byte of
Flashforge's comes into it.

The sources: a backup folder with partition trees (usershare/, userdata/,
rootfs/) and images (kernel.img ..., boot.img); a backup folder of
partition images (ext4, squashfs, one split into .img.000 ...); a
whole-eMMC image with a GPT, plain and gzip'ed; a printer over the
stand-in SSH; an update package, plain and encrypted (openssl). Image
sources need mke2fs and mksquashfs, the encrypted package openssl: each
is skipped without them.

Checked for each: the copies and their places, the highest version for
a * folder, a link followed inside the source, uImage and squashfs
lengths, hash verify (one or a list), size-only verify, per-unit files,
mismatch and missing reports, the exit code, EXTRACTED.txt and
SHA256SUMS; that the source is the same afterwards and that nothing is
written outside the target folder; the SSH commands are read-only. Then
the target rules (another tool's folder, an earlier run, --force, a
target inside the source), and that every location of the real
manifests (ad5x, creator5) is found in a source that has it.

usage: python3 tools/test_extract_stock_files.py
"""
import gzip
import hashlib
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools", "extract-stock-files.sh")

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails += 1
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def have(cmd):
    return shutil.which(cmd) is not None


# --- the fake printer's files -----------------------------------------------
HEX_OLD = b":020000040801F1\n:00000001FF\n"
HEX_NEW = b":020000040801F1\n:04000000DEADBEEFC4\n:00000001FF\n"
FILES = {
    "usershare": {
        "PROGRAM/control/1.2.9/a.hex": HEX_OLD,
        "PROGRAM/control/1.10.0/a.hex": HEX_NEW,    # 1.10.0 > 1.2.9
        "PROGRAM/control/1.10.0/b.bin": b"B" * 100,
        "PROGRAM/control/1.10.0/md5sum.list": b"x  ./a.hex\n",
        "etc/shadow": b"root:$1$unit$abc:1:0:99999:7:::\n",
        "sizeonly": b"12345",
        "badsize": b"123456",
    },
    "userdata": {
        "config/printer.cfg": b"[extruder]\n#*# z_offset = 1.0\n",
    },
    "rootfs": {
        "usr/lib/libx.so.9.1": b"\x7fELF lib",
        "module_driver/soc_fb.ko": b"\x7fELF ko",
    },
}
LINKS = {"rootfs": {"usr/lib/libx.so.9": "libx.so.9.1"}}
KERNEL = b"K" * 3000
UIMAGE = (struct.pack(">IIII", 0x27051956, 0, 0, len(KERNEL)) +
          b"\0" * 48 + KERNEL)
OTA = b"ota:kernel\n\n" + b"\0" * 4


def manifest():
    """The test printer's manifest; its hashes are those of FILES"""
    u = FILES["usershare"]
    rows = [
        ("usershare:/PROGRAM/control/*/a.hex", "-",
         sha(HEX_OLD) + "," + sha(HEX_NEW), "control-*.tar*:a.hex"),
        ("usershare:/PROGRAM/control/*/b.bin", str(len(u[
            "PROGRAM/control/1.10.0/b.bin"])), sha(b"not it"),
         "control-*.tar*:b.bin"),
        ("usershare:/PROGRAM/control/*/md5sum.list", "-", "-",
         "control-*.tar*:md5sum.list"),
        ("usershare:/etc/shadow", "varies", "varies", "-"),
        ("usershare:/sizeonly", "5", "-", "-"),
        ("usershare:/badsize", "5", "-", "-"),
        ("usershare:/PROGRAM/control/*/gone.hex", "-", "-",
         "control-*.tar*:gone.hex"),
        ("userdata:/config/printer.cfg", "varies", "varies", "-"),
        ("userdata:/firmwareRes/config/none.json", "varies", "varies", "-"),
        ("rootfs:/usr/lib/libx.so.9", "-",
         sha(FILES["rootfs"]["usr/lib/libx.so.9.1"]), "-"),
        ("rootfs:/module_driver/soc_fb.ko", "-", "-", "-"),
        ("part:kernel:uimage", str(len(UIMAGE)), sha(UIMAGE), "-"),
        ("part:rootfs:squashfs", "-", "-", "-"),
        ("part:ota:16", "16", sha(OTA), "-"),
        ("disk:0:4096", "varies", "varies", "-"),
    ]
    out = ["# test printer", "# LOCATION  SIZE  SHA256  PACKAGE  USED-BY"
           "  PURPOSE"]
    for loc, size, h, pkg in rows:
        out.append("%s  %s  %s  %s  test  %s" % (loc, size, h, pkg, loc))
    return "\n".join(out) + "\n"


# location -> (status in an image or folder source, the copy's place)
EXPECT = {
    "usershare:/PROGRAM/control/*/a.hex":
        ("ok", "usershare/PROGRAM/control/1.10.0/a.hex"),
    "usershare:/PROGRAM/control/*/b.bin":
        ("MISMATCH", "usershare/PROGRAM/control/1.10.0/b.bin"),
    "usershare:/PROGRAM/control/*/md5sum.list":
        ("copied", "usershare/PROGRAM/control/1.10.0/md5sum.list"),
    "usershare:/etc/shadow": ("copied", "usershare/etc/shadow"),
    "usershare:/sizeonly": ("copied", "usershare/sizeonly"),
    "usershare:/badsize": ("MISMATCH", "usershare/badsize"),
    "usershare:/PROGRAM/control/*/gone.hex": ("MISSING", None),
    "userdata:/config/printer.cfg": ("copied", "userdata/config/printer.cfg"),
    "userdata:/firmwareRes/config/none.json": ("MISSING", None),
    "rootfs:/usr/lib/libx.so.9": ("ok", "rootfs/usr/lib/libx.so.9.1"),
    "rootfs:/module_driver/soc_fb.ko":
        ("copied", "rootfs/module_driver/soc_fb.ko"),
    "part:kernel:uimage": ("ok", "part/kernel.img"),
    "part:rootfs:squashfs": ("copied", "part/rootfs.img"),
    "part:ota:16": ("ok", "part/ota.img"),
    "disk:0:4096": ("copied", "disk/0+4096.bin"),
}


def content(where):
    """What the copy at WHERE must hold"""
    if where.startswith("part/kernel"):
        return UIMAGE
    if where == "part/ota.img":
        return OTA
    fs, _, path = where.partition("/")
    path = LINKS.get(fs, {}).get(path, path)
    if path in FILES.get(fs, {}):
        return FILES[fs][path]
    return None


# --- building sources -------------------------------------------------------
def write_tree(top, fs):
    for rel, data in FILES[fs].items():
        p = os.path.join(top, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
    for rel, target in LINKS.get(fs, {}).items():
        os.symlink(target, os.path.join(top, rel))


def ext4(tree, out):
    subprocess.run(["mke2fs", "-q", "-F", "-t", "ext4", "-d", tree, out,
                    "8M"], check=True, capture_output=True)


def squashfs(tree, out):
    subprocess.run(["mksquashfs", tree, out, "-quiet", "-noappend",
                    "-all-root"], check=True, capture_output=True)


def fake_squashfs():
    """A squashfs superblock alone: the length is all part: reads"""
    used = 4096
    sb = b"hsqs" + b"\0" * 36 + struct.pack("<Q", used)
    return sb + b"\0" * (used - len(sb)) + b"TAIL-NOT-COPIED"


def partitions(tmp, real_fs):
    """NAME -> bytes of each partition; ext4/squashfs when REAL_FS"""
    parts = {"kernel": UIMAGE + b"\xff" * 1000, "ota": OTA + b"\0" * 496}
    if real_fs:
        for fs in ("usershare", "userdata", "rootfs"):
            t = os.path.join(tmp, "tree-" + fs)
            write_tree(t, fs)
            img = os.path.join(tmp, fs + ".fs")
            (squashfs if fs == "rootfs" else ext4)(t, img)
            with open(img, "rb") as f:
                parts[fs] = f.read()
            shutil.rmtree(t)
            os.unlink(img)
    else:
        parts["rootfs"] = fake_squashfs()
    return parts


def boot_area():
    return bytes(range(256)) * 16    # 4096 bytes


def gpt_image(parts, out, compress=False):
    """A whole-eMMC image: boot area, a GPT at LBA 1, the partitions"""
    names = ["kernel", "rootfs", "ota", "usershare", "userdata"]
    lba = 64
    entries = b""
    layout = []
    for n in names:
        if n not in parts:
            continue
        data = parts[n]
        sectors = (len(data) + 511) // 512 + 8
        e = (b"\x11" * 16 + b"\x22" * 16 + struct.pack("<QQQ", lba,
             lba + sectors - 1, 0) + n.encode("utf-16-le").ljust(72, b"\0"))
        entries += e
        layout.append((lba, data))
        lba += sectors
    hdr = (b"EFI PART" + b"\0" * 64 + struct.pack("<QII", 2, 128, 128))
    img = bytearray(lba * 512)
    img[0:4096] = boot_area()
    img[512:512 + len(hdr)] = hdr
    img[1024:1024 + len(entries)] = entries
    for start, data in layout:
        img[start * 512:start * 512 + len(data)] = data
    if compress:
        with gzip.open(out, "wb") as f:
            f.write(img)
    else:
        with open(out, "wb") as f:
            f.write(img)


def backup_dir(tmp, kind):
    """kind "trees": folders and raw images; "images": NAME.img files"""
    d = os.path.join(tmp, "backup-" + kind)
    os.makedirs(d)
    if kind == "trees":
        for fs in FILES:
            write_tree(os.path.join(d, fs), fs)
        parts = partitions(tmp, False)
    else:
        parts = partitions(tmp, True)
    for n, data in parts.items():
        if kind == "trees" and n in ("usershare", "userdata"):
            continue
        if n == "userdata" and kind == "images":
            # split as ad5x-backup does on FAT
            half = len(data) // 2
            for i, chunk in enumerate((data[:half], data[half:])):
                with open(os.path.join(d, "%s.img.%03d" % (n, i)), "wb") as f:
                    f.write(chunk)
            continue
        with open(os.path.join(d, n + ".img"), "wb") as f:
            f.write(data)
    with open(os.path.join(d, "boot.img"), "wb") as f:
        f.write(boot_area() + b"\0" * 4096)
    return d


FAKE_REMOTE = r"""#!/bin/sh
# Stand-in for ssh: skips the options and the host, logs the command and
# runs it with sh (the paths in it already carry KILN_STOCK_REMOTE_ROOT)
while [ $# -gt 0 ]; do
	case $1 in -o) shift 2 ;; -*) shift ;; *) break ;; esac
done
shift    # the host
printf '%s\n' "$*" >> "$FAKE_REMOTE_LOG"
exec sh -c "$*"
"""


def remote_printer(tmp, parts):
    """A printer's file system as the SSH source sees it"""
    r = os.path.join(tmp, "printer")
    write_tree(os.path.join(r, "usr/prog"), "usershare")
    write_tree(os.path.join(r, "usr/data"), "userdata")
    write_tree(r, "rootfs")
    blk = os.path.join(r, "sys/class/block")
    os.makedirs(os.path.join(r, "dev"))
    disk = bytearray(boot_area() + b"\0" * 4096)
    for i, n in enumerate(["kernel", "rootfs", "kernel2", "rootfs2",
                           "ota"], 1):
        dev = "mmcblk0p%d" % i
        os.makedirs(os.path.join(blk, dev))
        with open(os.path.join(blk, dev, "uevent"), "w") as f:
            f.write("MAJOR=179\nDEVNAME=%s\nDEVTYPE=partition\n"
                    "PARTNAME=%s\n" % (dev, n))
        with open(os.path.join(r, "dev", dev), "wb") as f:
            f.write(parts.get(n, b"\0" * 512))
    with open(os.path.join(r, "dev", "mmcblk0"), "wb") as f:
        f.write(disk)
    return r


def package(tmp, encrypt_with=None):
    """An update package: an outer tar with control-1.10.0.tar.xz in it"""
    d = os.path.join(tmp, "pkg-build")
    os.makedirs(d, exist_ok=True)
    inner = os.path.join(d, "control-1.10.0.tar.xz")
    with tarfile.open(inner, "w:xz") as t:
        for rel, data in FILES["usershare"].items():
            if rel.startswith("PROGRAM/control/1.10.0/"):
                name = "./1.10.0/" + rel.rsplit("/", 1)[1]
                p = os.path.join(d, "member")
                with open(p, "wb") as f:
                    f.write(data)
                t.add(p, arcname=name)
    old = os.path.join(d, "control-1.2.9.tar.xz")
    with tarfile.open(old, "w:xz") as t:
        p = os.path.join(d, "member")
        with open(p, "wb") as f:
            f.write(HEX_OLD)
        t.add(p, arcname="./a.hex")
    outer = os.path.join(d, "outer.tar")
    with tarfile.open(outer, "w") as t:
        t.add(inner, arcname="control-1.10.0.tar.xz")
        t.add(old, arcname="control-1.2.9.tar.xz")
        p = os.path.join(d, "flashforge_init.sh")
        with open(p, "w") as f:
            f.write("#!/bin/sh\n")
        t.add(p, arcname="flashforge_init.sh")
    out = os.path.join(tmp, "Test-1.0.0.tgz")
    if encrypt_with:
        pf = os.path.join(d, "pass")
        with open(pf, "w") as f:
            f.write(encrypt_with + "\n")
        subprocess.run(["openssl", "des3", "-salt", "-md", "md5", "-pass",
                        "file:" + pf, "-in", outer, "-out", out],
                       check=True, capture_output=True)
    else:
        shutil.copy(outer, out)
    shutil.rmtree(d)
    return out


# --- running and checking ---------------------------------------------------
def snapshot(top, skip=None):
    """path -> (type, size, mtime, sha) under TOP, without SKIP"""
    out = {}
    for r, ds, fs in os.walk(top):
        if skip and os.path.abspath(r).startswith(skip):
            ds[:] = []
            continue
        for n in ds + fs:
            p = os.path.join(r, n)
            if skip and os.path.abspath(p).startswith(skip):
                continue
            st = os.lstat(p)
            h = None
            if stat.S_ISREG(st.st_mode):
                with open(p, "rb") as f:
                    h = sha(f.read())
            out[os.path.relpath(p, top)] = (stat.S_IFMT(st.st_mode),
                                            st.st_size, st.st_mtime_ns, h)
    return out


class Sandbox:
    """A fake repository with the script and the test manifests, HOME and
    TMPDIR of its own; everything a run may touch is under ROOT"""

    def __init__(self, base):
        self.root = os.path.join(base, "sandbox")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(os.path.join(self.repo, "tools"))
        os.makedirs(os.path.join(self.repo, "stock"))
        shutil.copy(SCRIPT, os.path.join(self.repo, "tools"))
        self.add_printer("testp", manifest())
        for p in ("ad5x", "creator5"):
            self.add_printer(p, read(os.path.join(
                ROOT, "buildroot/board", p, "stock-files.txt"), "r"))
        for d in ("home", "tmp", "cwd"):
            os.makedirs(os.path.join(self.root, d))
        self.log = os.path.join(self.root, "remote.log")
        self.fake = os.path.join(self.root, "fake-remote")
        with open(self.fake, "w") as f:
            f.write(FAKE_REMOTE)
        os.chmod(self.fake, 0o755)

    def add_printer(self, p, text):
        d = os.path.join(self.repo, "buildroot/board", p)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "stock-files.txt"), "w") as f:
            f.write(text)

    def run(self, *args, env=None):
        e = dict(os.environ, HOME=os.path.join(self.root, "home"),
                 TMPDIR=os.path.join(self.root, "tmp"),
                 FAKE_REMOTE_LOG=self.log)
        e.pop("KILN_SSH", None)
        e.pop("KILN_STOCK_REMOTE_ROOT", None)
        e.update(env or {})
        return subprocess.run(
            ["bash", os.path.join(self.repo, "tools",
                                  "extract-stock-files.sh")] + list(args),
            cwd=os.path.join(self.root, "cwd"), env=e,
            capture_output=True, text=True, check=False)


def report(out_dir):
    """location -> (status, where) from EXTRACTED.txt"""
    got = {}
    with open(os.path.join(out_dir, "EXTRACTED.txt")) as f:
        for line in f:
            if line.startswith("#"):
                continue
            m = re.match(r"^(\S+)\s+(\S+)(?: -> (\S+))?", line)
            if m:
                got[m.group(2)] = (m.group(1), m.group(3))
    return got


def run_source(sb, name, src, expect, env=None, args=()):
    """Run on SRC into the default target; check it all"""
    out = os.path.join(sb.repo, "stock", "testp")
    shutil.rmtree(out, ignore_errors=True)
    # the default target's parent, repo/stock/, is made by the script
    before = snapshot(sb.root, skip=os.path.dirname(out))
    r = sb.run(*args, "testp", src, env=env)
    after = snapshot(sb.root, skip=os.path.dirname(out))
    if os.path.exists(sb.log):
        before.pop("remote.log", None)
        after.pop("remote.log", None)
    check("%s: exit 1 (a mismatch and missing files)" % name,
          r.returncode == 1, r.stdout + r.stderr)
    check("%s: nothing written outside the target, the source unchanged"
          % name, before == after,
          sorted(set(before.items()) ^ set(after.items()))[:6])
    if not os.path.exists(os.path.join(out, "EXTRACTED.txt")):
        check("%s: EXTRACTED.txt" % name, False, r.stdout + r.stderr)
        return
    got = report(out)
    for loc, (status, where) in expect.items():
        g = got.get(loc)
        check("%s: %s %s" % (name, loc, status),
              g is not None and g[0] == status and
              (where is None or g[1] == where), g)
        if status in ("ok", "copied", "MISMATCH") and where:
            p = os.path.join(out, where)
            want = content(where)
            if want is not None:
                with open(p, "rb") as f:
                    check("%s: %s holds the source's bytes" % (name, where),
                          f.read() == want)
    sums = {}
    with open(os.path.join(out, "SHA256SUMS")) as f:
        for line in f:
            h, p = line.split()
            sums[p] = h
    good = all(os.path.exists(os.path.join(out, p)) and
               sha(read(os.path.join(out, p))) == h
               for p, h in sums.items())
    check("%s: SHA256SUMS lists every copy, rightly" % name,
          good and len(sums) == sum(1 for s, _ in got.values()
                                    if s in ("ok", "copied", "MISMATCH")))
    check("%s: no work files left" % name,
          not os.path.exists(os.path.join(out, ".work")))
    if "part:rootfs:squashfs" in expect and \
            expect["part:rootfs:squashfs"][0] == "copied":
        with open(os.path.join(out, "part/rootfs.img"), "rb") as f:
            data = f.read()
        used = struct.unpack("<Q", data[40:48])[0]
        check("%s: the squashfs copied to bytes_used" % name,
              len(data) == used)


def main():
    if not have("bash"):
        print("skip: no bash")
        return 0
    real_fs = have("mke2fs") and have("mksquashfs") and have("debugfs") \
        and have("unsquashfs")
    with tempfile.TemporaryDirectory() as base:
        sb = Sandbox(base)
        src = os.path.join(sb.root, "src")
        os.makedirs(src)

        # 1. a backup folder with trees and raw partition images
        run_source(sb, "trees", backup_dir(src, "trees"), EXPECT)

        # 2. the stand-in SSH printer
        parts = partitions(src, False)
        r = remote_printer(src, parts)
        env = {"KILN_SSH": sb.fake, "KILN_STOCK_REMOTE_ROOT": r}
        # the printer follows its own links: the copy keeps the link's name
        sexp = dict(EXPECT)
        sexp["rootfs:/usr/lib/libx.so.9"] = ("ok", "rootfs/usr/lib/libx.so.9")
        run_source(sb, "ssh", "ssh:root@printer", sexp, env=env)
        with open(sb.log) as f:
            cmds = f.read()
        bad = [c for c in cmds.splitlines()
               if re.search(r"(^|[;&|]\s*)(rm|mv|cp|touch|mkdir|chmod|tee|"
                            r"mount|umount|sync|echo [^;]*>)\b|\bof=|"
                            r"[^2]>\s*[^&/]", c)]
        check("ssh: only reading commands on the printer", not bad, bad[:3])
        check("ssh: the stand-in was used", "cat " in cmds and "dd if=" in cmds)

        # 3. image sources: partition images, a whole eMMC (plain, gzip)
        if real_fs:
            run_source(sb, "images", backup_dir(src, "images"), EXPECT)
            parts = partitions(src, True)
            img = os.path.join(src, "emmc.img")
            gpt_image(parts, img)
            run_source(sb, "whole image", img, EXPECT)
            gz = os.path.join(src, "gz")
            os.makedirs(gz)
            gpt_image(parts, os.path.join(gz, "mmcblk0-all.img.gz"), True)
            run_source(sb, "folder with a gzip'ed whole image", gz, EXPECT)
        else:
            print("skip: image sources (mke2fs, mksquashfs, debugfs and "
                  "unsquashfs wanted)")

        # 4. update packages
        pexp = {}
        for loc, (status, where) in EXPECT.items():
            if loc.startswith("usershare:/PROGRAM/control/"):
                m = loc.rsplit("/", 1)[1]
                pexp[loc] = (status, None if where is None
                             else "package/control-1.10.0/" + m)
            else:
                pexp[loc] = ("skipped", None)
        for k in list(FILES["usershare"]):
            if k.startswith("PROGRAM/control/1.10.0/"):
                FILES.setdefault("package", {})[
                    "control-1.10.0/" + k.rsplit("/", 1)[1]] = \
                    FILES["usershare"][k]
        run_source(sb, "package", package(src), pexp)
        if have("openssl"):
            enc = package(src, encrypt_with="test-password")
            pf = os.path.join(src, "passfile")
            with open(pf, "w") as f:
                f.write("test-password\n")
            run_source(sb, "encrypted package", enc, pexp,
                       args=("--passfile", pf))
            out = os.path.join(sb.repo, "stock", "testp")
            shutil.rmtree(out)
            r2 = sb.run("testp", enc)
            check("encrypted package without a password: exit 2, said so,"
                  " no target left", r2.returncode == 2 and
                  "--passfile" in r2.stderr and not os.path.exists(out),
                  r2.stderr)
        else:
            print("skip: encrypted package (no openssl)")

        # 5. the target folder
        tb = backup_dir(os.path.join(src, "t"), "trees")
        other = os.path.join(sb.root, "cwd", "mine")
        os.makedirs(other)
        with open(os.path.join(other, "keep"), "w") as f:
            f.write("mine")
        r2 = sb.run("-o", other, "testp", tb)
        check("a folder of someone else's: refused (2), left alone",
              r2.returncode == 2 and os.listdir(other) == ["keep"],
              r2.stderr)
        t = os.path.join(sb.root, "cwd", "out")
        sb.run("-o", t, "testp", tb)
        r2 = sb.run("-o", t, "testp", tb)
        check("an earlier run's folder without --force: refused (2)",
              r2.returncode == 2 and "--force" in r2.stderr, r2.stderr)
        with open(os.path.join(t, "stale"), "w") as f:
            f.write("x")
        r2 = sb.run("--force", "-o", "out", "testp", tb)
        check("--force: replaced (relative -o from the current folder)",
              r2.returncode == 1 and not os.path.exists(
                  os.path.join(t, "stale")) and
              os.path.exists(os.path.join(t, "EXTRACTED.txt")), r2.stderr)
        r2 = sb.run("-o", os.path.join(tb, "x"), "testp", tb)
        check("a target inside the source: refused (2)",
              r2.returncode == 2 and not os.path.exists(
                  os.path.join(tb, "x")), r2.stderr)
        r2 = sb.run("nosuch", tb)
        check("an unknown printer: refused (2)", r2.returncode == 2)

        # 6. a source where everything is as the manifest says: exit 0
        clean = "\n".join(
            line for line in manifest().splitlines()
            if not re.search(r"b\.bin|badsize|gone\.hex|none\.json", line))
        sb.add_printer("clean", clean + "\n")
        r2 = sb.run("-o", os.path.join(sb.root, "cwd", "clean"), "clean", tb)
        check("all present and matching: exit 0",
              r2.returncode == 0 and "0 mismatched, 0 missing" in r2.stdout,
              r2.stdout + r2.stderr)

        # 7. the real manifests: each location found in a source that has
        # it (made-up contents, so hashes don't match)
        for p in ("ad5x", "creator5"):
            pr = os.path.join(src, "real-" + p)
            os.makedirs(os.path.join(pr, "dev"))
            blk = os.path.join(pr, "sys/class/block")
            mount = {"usershare": "usr/prog", "userdata": "usr/data",
                     "rootfs": ""}
            n = 0
            with open(os.path.join(sb.repo, "buildroot/board", p,
                                   "stock-files.txt")) as f:
                locs = [line.split()[0] for line in f
                        if line.strip() and not line.startswith("#")]
            for loc in locs:
                kind, _, rest = loc.partition(":")
                if kind in mount:
                    rel = rest.lstrip("/").replace("*", "9.9.9")
                    fp = os.path.join(pr, mount[kind], rel)
                    os.makedirs(os.path.dirname(fp), exist_ok=True)
                    with open(fp, "wb") as fh:
                        fh.write(b"made up")
                elif kind == "part":
                    name, how = rest.split(":")
                    n += 1
                    dev = "mmcblk0p%d" % n
                    os.makedirs(os.path.join(blk, dev))
                    with open(os.path.join(blk, dev, "uevent"), "w") as fh:
                        fh.write("DEVNAME=%s\nPARTNAME=%s\n" % (dev, name))
                    data = {"uimage": UIMAGE,
                            "squashfs": fake_squashfs()}.get(how)
                    with open(os.path.join(pr, "dev", dev), "wb") as fh:
                        fh.write(data or b"\0" * int(how))
                elif kind == "disk":
                    off, ln = (int(x) for x in rest.split(":"))
                    with open(os.path.join(pr, "dev", "mmcblk0"), "wb") as fh:
                        fh.write(b"\0" * (off + ln))
            out = os.path.join(sb.root, "cwd", "real-" + p)
            r2 = sb.run("-o", out, p, "ssh:printer",
                        env={"KILN_SSH": sb.fake,
                             "KILN_STOCK_REMOTE_ROOT": pr})
            got = report(out) if os.path.exists(
                os.path.join(out, "EXTRACTED.txt")) else {}
            missing = [loc for loc in locs
                       if got.get(loc, ("MISSING",))[0] in ("MISSING",
                                                            "skipped")]
            check("%s's manifest: all %d locations found" % (p, len(locs)),
                  got and not missing, missing or r2.stderr)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
