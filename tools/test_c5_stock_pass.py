#!/usr/bin/env python3
"""S00ad5x-kernel's pass on the stock kernel of an installed Creator 5
(c5_stock_pass, docs/creator5/install.md "Try-once before the chainload").

Runs a copy of the script whose /proc, /sys, /run and /tmp/kdata paths point
into a made-up tree: the slots are files (an ota flag, kernel and kernel2
uImages with a right or wrong header CRC, rootfs and rootfs2 with or
without the squashfs magic), insmod, mount, umount, reboot, sleep,
ad5x-bootlog and sync are stubs that log their arguments, the rest
(head, od, gzip, sed...) are the system's. Checks, case by case:

- the flag is on the other slot, read back, before chainload.ko is staged
  (insmod logs the flag it finds), and the command line is the stock one
  with the Kiln memory words, the panel rotation and ad5x.kernel=own;
- pending is written before the jump, stale pending/started go into the
  history;
- a chainload that doesn't happen (no kernel in the image, insmod failing,
  the jump refused) restarts into the other slot (reboot -f), never goes
  on with Kiln OS on 5.10;
- when the other slot can't start (no squashfs, a bad uImage header) or
  the flag doesn't read back, the flag stays and nothing restarts: it
  stops (sleep), no loop;
- on the AD5X (os-release AD5X) none of this runs (the AD5X's own pass).

usage: python3 tools/test_c5_stock_pass.py [--shell SH]
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "buildroot", "package", "ad5x-system")
S00 = os.path.join(PKG, "init.d", "S00ad5x-kernel")
LIB = os.path.join(PKG, "lib")

STOCK_CMDLINE = ("console=ttyS0,115200n8 loglevel=8 mem=236M@0x0 "
                 "rmem=16M@0xec00000 rtos_size=4M@0xfc00000 init=/linuxrc "
                 "root=/dev/mmcblk0p4 rootwait rootfstype=squashfs ro "
                 "lpj=11476992")
WANT_CMDLINE = ("console=ttyS0,115200n8 loglevel=8 mem=252M@0x0 "
                "rtos_size=4M@0xfc00000 init=/linuxrc root=/dev/mmcblk0p4 "
                "rootwait rootfstype=squashfs ro lpj=11476992 "
                "fbcon=rotate:3 ad5x.kernel=own panic=10 loglevel=5 "
                "ad5x.ram=256 ad5x.memmode=standard")

STUBS = {
    "insmod": 'echo "insmod flag=$(head -c 11 "$TEST_W/dev/ota") $*" >> "$TEST_CALLS"\n'
              'exit "${TEST_INSMOD_RC:-0}"\n',
    # reboot -f doesn't come back
    "reboot": 'echo "reboot $*" >> "$TEST_CALLS"\nkill -TERM $PPID\nexit 0\n',
    # the stop's loop: one sleep is enough, then end the script
    "sleep": 'echo "sleep $*" >> "$TEST_CALLS"\nkill -TERM $PPID\nexit 0\n',
    "mount": 'echo "mount $*" >> "$TEST_CALLS"\nexit 0\n',
    "umount": 'echo "umount $*" >> "$TEST_CALLS"\nexit 0\n',
    "rmmod": 'echo "rmmod $*" >> "$TEST_CALLS"\nexit 0\n',
    "ad5x-bootlog": 'echo "bootlog $*" >> "$TEST_CALLS"\nexit 0\n',
    "sync": "exit 0\n",
    "chmod": "exit 0\n",
}

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def uimage(good=True):
    """a legacy uImage header (and a little body); header CRC right or not"""
    body = b"\0" * 256
    hdr = struct.pack(">IIIIIIIBBBB32s", 0x27051956, 0, 0, len(body),
                      0x80F00000, 0x80F00000, zlib.crc32(body), 5, 5, 2, 0,
                      b"Linux-5.10.186+")
    crc = zlib.crc32(hdr) ^ (0 if good else 1)
    return hdr[:4] + struct.pack(">I", crc) + hdr[8:] + body


def make_world(tmp, case):
    w = tempfile.mkdtemp(dir=tmp)
    for d in ("dev", "proc", "sys/module/chainload/parameters", "run",
              "kdata", "stubs", "lib/kernel66",
              "sys/devices/system/cpu/cpu1"):
        os.makedirs(os.path.join(w, d), exist_ok=True)
    # the slots: files named after their GPT names
    dev = os.path.join(w, "dev")
    if case.get("ota_dir"):
        os.makedirs(os.path.join(dev, "ota"))
    else:
        with open(os.path.join(dev, "ota"), "w") as f:
            f.write("ota:kernel2\n")
    with open(os.path.join(dev, "kernel"), "wb") as f:
        f.write(uimage(case.get("kernel_a_ok", True)))
    with open(os.path.join(dev, "kernel2"), "wb") as f:
        f.write(uimage())
    with open(os.path.join(dev, "rootfs"), "wb") as f:
        f.write((b"hsqs" if case.get("root_a_ok", True) else b"\0\0\0\0")
                + b"\0" * 60)
    with open(os.path.join(dev, "rootfs2"), "wb") as f:
        f.write(b"hsqs" + b"\0" * 60)
    with open(os.path.join(dev, "userdata"), "w") as f:
        f.write("")
    with open(os.path.join(w, "proc", "cmdline"), "w") as f:
        f.write(case.get("cmdline", STOCK_CMDLINE) + "\n")
    with open(os.path.join(w, "proc", "uptime"), "w") as f:
        f.write("4.20 3.00\n")
    with open(os.path.join(w, "proc", "kallsyms"), "w") as f:
        f.write("80012340 T kernel_restart_prepare\n")
    with open(os.path.join(w, "sys/devices/system/cpu/cpu1/online"), "w") as f:
        f.write("1\n")
    with open(os.path.join(w, "sys/module/chainload/parameters/go"), "w") as f:
        f.write("0\n")
    # the image's 6.6
    lib = os.path.join(w, "lib")
    for n in os.listdir(LIB):
        p = os.path.join(LIB, n)
        if os.path.isfile(p):
            shutil.copy(p, lib)
    if case.get("kernel66", True):
        for n, c in (("xImage", "x"), ("chainload.ko", "c"),
                     ("release", "6.6.18-rt23-c5\n")):
            with open(os.path.join(lib, "kernel66", n), "w") as f:
                f.write(c)
    # part NAME: the made-up slot files
    with open(os.path.join(lib, "slot.sh"), "a") as f:
        f.write('\npart() { [ -e "$TEST_W/dev/$1" ] && echo "$TEST_W/dev/$1"; }\n'
                'SLOT=B OTHER=A\n')
    rel = os.path.join(w, "os-release")
    with open(rel, "w") as f:
        f.write('NAME="Kiln OS"\nVERSION_CODENAME="%s"\n'
                % case.get("codename", "Creator5"))
    data = os.path.join(w, "kdata", "ad5x", "kernel")
    os.makedirs(data)
    for n, c in case.get("records", {}).items():
        with open(os.path.join(data, n), "w") as f:
            f.write(c)
    stubs = os.path.join(w, "stubs")
    for n, body in STUBS.items():
        p = os.path.join(stubs, n)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(p, 0o755)
    # the script, its system paths in the made-up tree
    with open(S00) as f:
        s = f.read()
    for a, b in (("/proc/", w + "/proc/"), ("/sys/", w + "/sys/"),
                 ("/run/", w + "/run/"), ("M=/tmp/kdata", "M=" + w + "/kdata")):
        s = s.replace(a, b)
    script = os.path.join(w, "S00ad5x-kernel")
    with open(script, "w") as f:
        f.write(s)
    return w, script, rel


def run(shell, tmp, case):
    w, script, rel = make_world(tmp, case)
    calls = os.path.join(w, "calls")
    open(calls, "w").close()
    env = {
        "PATH": os.path.join(w, "stubs") + ":" + os.environ.get("PATH", ""),
        "TEST_W": w, "TEST_CALLS": calls, "AD5X_LIB": os.path.join(w, "lib"),
        "AD5X_KERNEL": case.get("kernel", "5.10.186+"),
        "KILN_OS_RELEASE": rel, "LANG": "C",
        # lib/chainload.sh's /proc and /sys
        "AD5X_PROC": os.path.join(w, "proc"), "AD5X_SYS": os.path.join(w, "sys"),
    }
    if "insmod_rc" in case:
        env["TEST_INSMOD_RC"] = str(case["insmod_rc"])
    p = subprocess.run([shell, script, "start"], env=env, capture_output=True,
                       text=True, timeout=60, check=False)
    with open(calls) as f:
        called = f.read().splitlines()
    try:
        with open(os.path.join(w, "dev", "ota")) as f:
            flag = f.read()
    except (IsADirectoryError, OSError):
        flag = None
    kdir = os.path.join(w, "kdata", "ad5x", "kernel")
    records = {n: open(os.path.join(kdir, n)).read() for n in os.listdir(kdir)}
    with open(os.path.join(w, "sys/module/chainload/parameters/go")) as f:
        go = f.read().strip()
    with open(os.path.join(w, "sys/devices/system/cpu/cpu1/online")) as f:
        called.append("cpu1 online " + f.read().strip())
    return p, called, flag, records, go


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])
    tmp = tempfile.mkdtemp(prefix="kiln-c5pass-")
    try:
        # the normal start: flag to A, staged, pending, jump (refused here:
        # go is a plain file), so a restart into A
        p, called, flag, rec, go = run(shell, tmp, {})
        ins = [c for c in called if c.startswith("insmod")]
        check("flag on slot A before staging", flag == "ota:kernel\n"
              and ins and ins[0].startswith("insmod flag=ota:kernel "),
              (flag, ins))
        check("command line: stock's with Kiln's memory, rotation, own",
              ins and ('cmdline="%s"' % WANT_CMDLINE) in ins[0], ins)
        check("the image's 6.6 staged", ins and "image=" in ins[0]
              and ins[0].split("image=")[1].split()[0].endswith(
                  "kernel66/xImage") and "krp=0x80012340" in ins[0], ins)
        check("pending written with slot B and the release",
              rec.get("pending", "").endswith("slot B 6.6.18-rt23-c5\n"), rec)
        check("the jump tried", go == "1", go)
        check("jump refused: restart into slot A, no stop",
              "reboot -f" in called and not any(c.startswith("sleep")
                                                 for c in called), called)
        check("CPUs offline before the jump", "cpu1 online 0" in called, called)

        # stale records from a start that never finished
        p, called, flag, rec, go = run(shell, tmp, {"records": {
            "started": "12.3s slot B 6.6.18-rt23-c5\n",
            "unfinished": "1\n"}})
        check("stale started into the history, removed",
              "started" not in rec and "unfinished" not in rec
              and "12.3s slot B 6.6.18-rt23-c5 unfinished: found at the next "
              "stock pass" in rec.get("history", ""), rec)

        # no 6.6 in the image: restart into A, nothing staged
        p, called, flag, rec, go = run(shell, tmp, {"kernel66": False})
        check("no 6.6: flag A, restart, nothing staged",
              flag == "ota:kernel\n" and "reboot -f" in called
              and not any(c.startswith("insmod") for c in called)
              and "pending" not in rec, (flag, called))

        # staging fails: restart into A, no pending
        p, called, flag, rec, go = run(shell, tmp, {"insmod_rc": 1})
        check("insmod fails: flag A, restart, no pending, no jump",
              flag == "ota:kernel\n" and "reboot -f" in called
              and "pending" not in rec and go == "0", (flag, called, rec))

        # slot A can't start: flag stays on B, no restart loop, stops
        for name, case in (("no squashfs in rootfs", {"root_a_ok": False}),
                           ("bad uImage header in kernel",
                            {"kernel_a_ok": False})):
            p, called, flag, rec, go = run(shell, tmp, case)
            check("slot A %s: flag stays on B, chainload tried, no restart, "
                  "stops" % name,
                  flag == "ota:kernel2\n" and go == "1"
                  and "reboot -f" not in called
                  and any(c.startswith("sleep") for c in called),
                  (flag, called))

        # the flag can't be written (here: a directory): no restart, stops
        p, called, flag, rec, go = run(shell, tmp, {"ota_dir": True})
        check("flag doesn't read back: no restart, stops",
              "reboot -f" not in called
              and any(c.startswith("sleep") for c in called), called)

        # the AD5X: not this pass (its own: no flag write before staging)
        p, called, flag, rec, go = run(shell, tmp, {"codename": "AD5X"})
        ins = [c for c in called if c.startswith("insmod")]
        check("AD5X: no Creator 5 pass (flag untouched, no restart)",
              flag == "ota:kernel2\n" and "reboot -f" not in called
              and not any("fbcon=rotate:3" in c for c in ins), (flag, called))
        # ... but its own chainload (lib/chainload.sh, as before it)
        check("AD5X: its own chainload: stock line in Kiln's memory, pending,"
              " CPUs offline, the jump, chainload.ko out after the refusal",
              ins and ('cmdline="%s"' % WANT_CMDLINE.replace(
                  " fbcon=rotate:3", "")) in ins[0]
              and "krp=0x80012340" in ins[0]
              and rec.get("pending", "").endswith("slot B 6.6.18-rt23-c5\n")
              and go == "1" and "rmmod chainload" in called
              and "cpu1 online 0" in called, (ins, rec, go, called))

        # our kernel on the Creator 5: not this pass either
        p, called, flag, rec, go = run(shell, tmp, {
            "kernel": "6.6.18-rt23-c5", "cmdline": WANT_CMDLINE,
            "records": {"pending": "4.2s slot B 6.6.18-rt23-c5\n"}})
        check("6.6 on the Creator 5: pending becomes started, nothing else",
              flag == "ota:kernel2\n" and "started" in rec
              and "pending" not in rec and "reboot -f" not in called
              and not any(c.startswith("insmod") for c in called),
              (flag, rec, called))
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
