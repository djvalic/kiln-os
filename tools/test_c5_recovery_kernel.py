#!/usr/bin/env python3
"""The Creator 5 recovery OS's S00ad5x-recovery-kernel (chainload of the
image's 6.6 from the stock 5.10, docs/creator5/recovery-os.md).

Runs the script against a made-up tree: /proc and /sys through AD5X_PROC
and AD5X_SYS, the libraries from package/ad5x-system/lib, userdata as a
folder (mount and umount are stubs), slot B and the boot flag as files,
insmod, rmmod, reboot and ad5x-bootlog stubs. The jump is a plain file
here, so it is always "refused": every start ends on the stock kernel,
which leaves for slot B when slot B holds a system.

usage: python3 tools/test_c5_recovery_kernel.py [--shell SH]
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S00 = os.path.join(ROOT, "buildroot/package/ad5x-recovery/creator5/S00ad5x-recovery-kernel")
LIB = os.path.join(ROOT, "buildroot/package/ad5x-system/lib")

STOCK_A = ("console=ttyS0,115200n8 loglevel=8 mem=236M@0x0 "
           "rmem=16M@0xec00000 rtos_size=4M@0xfc00000 init=/linuxrc "
           "root=/dev/mmcblk0p2 rootwait rootfstype=squashfs ro "
           "lpj=11476992")
WANT = ("console=ttyS0,115200n8 loglevel=8 mem=252M@0x0 "
        "rtos_size=4M@0xfc00000 init=/linuxrc root=/dev/mmcblk0p2 "
        "rootwait rootfstype=squashfs ro lpj=11476992 "
        "fbcon=rotate:3 ad5x.kernel=own panic=10 loglevel=5 "
        "ad5x.ram=256 ad5x.memmode=standard")

STUBS = {
    "insmod": 'echo "insmod $*" >> "$TEST_CALLS"\nexit "${TEST_INSMOD_RC:-0}"\n',
    "rmmod": 'echo "rmmod $*" >> "$TEST_CALLS"\nexit 0\n',
    "mount": 'echo "mount $*" >> "$TEST_CALLS"\nexit "${TEST_MOUNT_RC:-0}"\n',
    "umount": 'echo "umount $*" >> "$TEST_CALLS"\nexit 0\n',
    "ad5x-bootlog": 'echo "bootlog $*" >> "$TEST_CALLS"\nexit 0\n',
    # reboot -f doesn't come back
    "reboot": 'echo "reboot $*" >> "$TEST_CALLS"\nkill -TERM $PPID\nexit 0\n',
    "sync": "exit 0\n",
}

fails = 0


def uimage(good=True):
    """a legacy uImage header (and a little body); header CRC right or not"""
    body = b"\0" * 256
    hdr = struct.pack(">IIIIIIIBBBB32s", 0x27051956, 0, 0, len(body),
                      0x80F00000, 0x80F00000, zlib.crc32(body), 5, 5, 2, 0,
                      b"Linux-5.10.186+")
    crc = zlib.crc32(hdr) ^ (0 if good else 1)
    return hdr[:4] + struct.pack(">I", crc) + hdr[8:] + body


def check(name, cond, detail=""):
    global fails
    if cond:
        print("ok   " + name)
    else:
        fails += 1
        print("FAIL " + name)
        if detail != "":
            print("     %r" % (detail,))


def run(shell, case):
    w = tempfile.mkdtemp(prefix="kiln-c5reckernel-")
    for d in ("proc", "sys/module/chainload/parameters",
              "sys/devices/system/cpu/cpu1", "lib/kernel66", "stubs",
              "data/ad5x/recovery", "dev"):
        os.makedirs(os.path.join(w, d))
    with open(os.path.join(w, "dev/ota"), "w") as f:
        f.write("ota:kernel\n")
    with open(os.path.join(w, "dev/rootfs2"), "wb") as f:
        f.write(b"hsqs" + bytes(60) if case.get("b_ok", True) else bytes(64))
    with open(os.path.join(w, "dev/kernel2"), "wb") as f:
        f.write(uimage())
    with open(os.path.join(w, "proc/cmdline"), "w") as f:
        f.write(case.get("cmdline", STOCK_A) + "\n")
    with open(os.path.join(w, "proc/uptime"), "w") as f:
        f.write("1.92 3.00\n")
    with open(os.path.join(w, "proc/kallsyms"), "w") as f:
        f.write("80012340 T kernel_restart_prepare\n")
    with open(os.path.join(w, "sys/devices/system/cpu/cpu1/online"), "w") as f:
        f.write("1\n")
    with open(os.path.join(w, "sys/module/chainload/parameters/go"), "w") as f:
        f.write("0\n")
    lib = os.path.join(w, "lib")
    for n in ("kernel.sh", "slot.sh", "memory.sh", "chainload.sh"):
        shutil.copy(os.path.join(LIB, n), lib)
    with open(os.path.join(lib, "slot.sh"), "a") as f:
        f.write('\npart() { [ -e "$TEST_W/dev/$1" ] || [ "$1" = userdata ] && echo "$TEST_W/dev/$1"; }\n')
    if case.get("kernel66", True):
        for n, c in (("xImage", "x"), ("chainload.ko", "c"),
                     ("release", "6.6.18-rt23-c5\n")):
            with open(os.path.join(lib, "kernel66", n), "w") as f:
                f.write(c)
    bench = case.get("bench")
    if bench is not None:
        bd = os.path.join(w, "data/ad5x/bench")
        os.makedirs(bd)
        os.makedirs(os.path.join(w, "sys/module/chainload_uboot/parameters"))
        with open(os.path.join(w, "sys/module/chainload_uboot/parameters/go"), "w") as f:
            f.write("0\n")
        sums = []
        for n in ("chainload_uboot.ko", "u-boot-kernel-slot.img"):
            with open(os.path.join(bd, n), "w") as f:
                f.write(n)
            h = hashlib.sha256(n.encode()).hexdigest()
            if bench == "badsum" and n.endswith(".img"):
                h = "0" * 64
            sums.append("%s  %s\n" % (h, n))
        with open(os.path.join(bd, "SHA256SUMS"), "w") as f:
            f.writelines(sums)
        open(os.path.join(bd, "uboot-chainload-once"), "w").close()
    rec = os.path.join(w, "data/ad5x/recovery")
    for n, c in case.get("records", {}).items():
        with open(os.path.join(rec, n), "w") as f:
            f.write(c)
    for n, body in STUBS.items():
        p = os.path.join(w, "stubs", n)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(p, 0o755)
    calls = os.path.join(w, "calls")
    open(calls, "w").close()
    env = {
        "PATH": os.path.join(w, "stubs") + ":" + os.environ.get("PATH", ""),
        "TEST_W": w, "TEST_CALLS": calls, "AD5X_LIB": lib,
        "AD5X_PROC": os.path.join(w, "proc"), "AD5X_SYS": os.path.join(w, "sys"),
        "AD5X_RUN_DATA": os.path.join(w, "data"),
        "AD5X_KERNEL": case.get("kernel", "5.10.186+"), "LANG": "C",
    }
    for k in ("insmod_rc", "mount_rc"):
        if k in case:
            env["TEST_" + k.upper()] = str(case[k])
    p = subprocess.run([shell, S00, "start"], env=env, capture_output=True,
                       text=True, timeout=60, check=False)
    with open(calls) as f:
        called = f.read().splitlines()
    records = {n: open(os.path.join(rec, n)).read() for n in os.listdir(rec)}
    with open(os.path.join(w, "sys/module/chainload/parameters/go")) as f:
        go = f.read().strip()
    with open(os.path.join(w, "sys/devices/system/cpu/cpu1/online")) as f:
        cpu1 = f.read().strip()
    with open(os.path.join(w, "dev/ota")) as f:
        called.append("flag " + f.read().strip())
    gu = os.path.join(w, "sys/module/chainload_uboot/parameters/go")
    if os.path.exists(gu):
        with open(gu) as f:
            called.append("go_uboot " + f.read().strip())
    bd = os.path.join(w, "data/ad5x/bench")
    if os.path.isdir(bd):
        called.append("bench " + " ".join(sorted(os.listdir(bd))))
    shutil.rmtree(w)
    return p, called, records, go, cpu1


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])

    p, called, rec, go, cpu1 = run(shell, {})
    ins = [c for c in called if c.startswith("insmod")]
    check("stock kernel: the image's 6.6 staged with slot A's line in Kiln's"
          " memory, turned console, own", ins and ('cmdline="%s"' % WANT) in ins[0]
          and "kernel66/xImage" in ins[0] and "krp=0x80012340" in ins[0], called)
    check("userdata mounted for the guard before staging",
          called.index(ins[0]) > called.index(next(c for c in called
                                                   if c.startswith("mount"))),
          called)
    check("the jump tried, CPUs offline", go == "1" and cpu1 == "0", (go, cpu1))
    check("jump refused: chainload.ko out, kernel-pending removed",
          "rmmod chainload" in called and "kernel-pending" not in rec,
          (called, rec))
    check("... then to slot B: flag ota:kernel2, restart",
          "flag ota:kernel2" in called and "reboot -f" in called, called)

    p, called, rec, go, cpu1 = run(shell, {"b_ok": False})
    check("slot B without a root: the flag stays on A, no restart, exit 0",
          "flag ota:kernel" in called and "reboot -f" not in called
          and p.returncode == 0, (called, p.returncode))

    p, called, rec, go, cpu1 = run(shell, {"records": {
        "kernel-pending": "1.88s 6.6.18-rt23-c5\n"}})
    check("6.6 didn't come back last time: no jump, marker gone, logged,"
          " to slot B", not any(c.startswith("insmod") for c in called)
          and go == "0" and "kernel-pending" not in rec
          and "1.88s 6.6.18-rt23-c5 unfinished" in rec.get("kernel.log", "")
          and "flag ota:kernel2" in called and "reboot -f" in called,
          (called, rec))

    p, called, rec, go, cpu1 = run(shell, {
        "kernel": "6.6.18-rt23-c5", "cmdline": WANT,
        "records": {"kernel-pending": "1.88s 6.6.18-rt23-c5\n"}})
    check("on 6.6: kernel-pending removed, no chainload, flag untouched",
          "kernel-pending" not in rec and go == "0" and "flag ota:kernel" in called
          and not any(c.startswith("insmod") for c in called), (called, rec))

    p, called, rec, go, cpu1 = run(shell, {"mount_rc": 1})
    check("userdata doesn't mount: the jump all the same, no marker",
          go == "1" and any(c.startswith("insmod") for c in called)
          and rec == {}, (called, rec))

    p, called, rec, go, cpu1 = run(shell, {"insmod_rc": 1})
    check("staging fails: no marker, no jump, to slot B",
          go == "0" and "kernel-pending" not in rec
          and "reboot -f" in called, (called, rec))

    p, called, rec, go, cpu1 = run(shell, {"bench": "ok"})
    ins = [c for c in called if c.startswith("insmod")]
    check("bench once-file: deleted, U-Boot proper staged from the bench"
          " folder and its jump tried, flag on slot B before it",
          ins and "chainload_uboot.ko" in ins[0]
          and "u-boot-kernel-slot.img" in ins[0] and "krp=0x80012340" in ins[0]
          and "go_uboot 1" in called
          and not any("uboot-chainload-once" in c for c in called
                      if c.startswith("bench "))
          and any("bench: jumping to U-Boot proper" in c for c in called),
          called)
    check("bench jump refused: flag back on A, then 6.6 as usual",
          any("jump refused: boot flag back on slot A" in c for c in called)
          and len(ins) == 2 and "kernel66/xImage" in ins[1], called)

    p, called, rec, go, cpu1 = run(shell, {"bench": "badsum"})
    ins = [c for c in called if c.startswith("insmod")]
    check("bench files not as SHA256SUMS: once-file deleted, nothing of"
          " U-Boot staged, 6.6 as usual",
          len(ins) == 1 and "kernel66/xImage" in ins[0] and "go_uboot 0" in called
          and not any("uboot-chainload-once" in c for c in called
                      if c.startswith("bench ")), called)

    p, called, rec, go, cpu1 = run(shell, {})
    check("no once-file: no U-Boot proper", not any(
        "chainload_uboot" in c for c in called), called)

    p, called, rec, go, cpu1 = run(shell, {"kernel66": False})
    check("no 6.6 in the image: nothing staged, to slot B",
          go == "0" and not any(c.startswith("insmod") for c in called)
          and "reboot -f" in called, called)

    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
