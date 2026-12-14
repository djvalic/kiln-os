#!/usr/bin/env python3
"""The AD5X's own start-up scripts on another printer (lib/printer.sh,
docs/creator5/start-scripts.md).

- lib/printer.sh: KILN_PRINTER from os-release's VERSION_CODENAME (AD5X,
  Creator5, Creator5Pro, quoted or not, empty, no line, no file, another
  name). Against its earlier copy: tools/test_printer_sh.py.
- Static: each AD5X-only script sources printer.sh and calls ad5x_only
  before anything but umask and plain assignments; the recovery OS installs
  none of them (its image, and so its content ID, stays as it was).
- Run, with every program a stub that only logs its arguments (PATH holds
  nothing else) and the test's own folders for AD5X_LIB, AD5X_DATA,
  AD5X_SYS...: under os-release AD5X, without a codename and without the
  file, each script and the same script with its gate lines taken out run
  the same programs with the same arguments, print the same and end the
  same, through every slot (none, A, B), kernel (own, stock) and stub exit
  status (0, 1); the shell's trace (sh -x) is the same too, but for
  printer.sh's own lines. Under os-release Creator5 each AD5X-only script
  runs no program and prints one line ("start") or none ("stop");
  S07ad5x-board shows its logo but neither drives PC11 nor uses stock's
  tools.
- The boot slot scripts (S00ad5x-kernel, S01ad5x-tryboot, S99ad5x-booted,
  S99ad5x-update-recovery) are gated with slot_scripts instead: the same as
  without the gate under the AD5X's os-release, as above; under Creator5
  without a slot nothing, and with one the same as under the AD5X's, but
  for S00ad5x-kernel on the stock kernel (the Creator 5's own pass:
  tools/test_c5_stock_pass.py) and without the AD5X's boot loader notice.

Not as root: the stubs do the work, but the scripts' own redirections
(echo > /sys/..., /run/...) would then reach the system.

usage: python3 tools/test_printer_gate.py [--shell SH]
"""
import collections
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "buildroot", "package", "ad5x-system")
INITD = os.path.join(PKG, "init.d")
LIB = os.path.join(PKG, "lib")
RECOVERY_MK = os.path.join(ROOT, "buildroot", "package", "ad5x-recovery",
                           "ad5x-recovery.mk")

# Nothing at all on another printer
AD5X_ONLY = ["S60ad5x-eboard",
             "S99ad5x-install-recovery", "S99ad5x-stock-copy"]
# The AD5X's and an installed Creator 5's (slot_scripts)
SLOT_SCRIPTS = ["S00ad5x-kernel", "S01ad5x-tryboot", "S99ad5x-booted",
                "S99ad5x-update-recovery"]
# Calls a slot script makes on the AD5X only (S99ad5x-update-recovery: the
# boot loader notice, Kiln's boot loader being the AD5X's)
AD5X_CALLS = ("ad5x-bootloader-notice",)
# Its AD5X-only part gated inside
PARTLY = ["S07ad5x-board", "S68ad5x-update-agent"]
# Per-printer steps, with their own test (tools/test_data_setup.py)
OWN_TEST = ["S05ad5x-data"]

STUBS = """
awk basename cat chmod chown cmp cp cut date dd dirname env find flock grep
gzip head id insmod ip iw kill ln losetup ls mkdir mkswap modprobe mount mv
nice nmcli od pidof python3 readlink rm rmdir rmmod sed sha256sum sleep sort
start-stop-daemon stat swapon sync tail tee touch tr udhcpc umount uname uniq
wc wget xargs zcat ifconfig sh
ad5x-boot-recovery ad5x-bootlog ad5x-bootloader-notice ad5x-clock
ad5x-fb-show ad5x-kernel ad5x-mcu ad5x-mcu-version ad5x-memory
ad5x-stock-copy ad5x-update ad5x-vendor ad5x-webui cmd_fb cmd_gpio
cmd_jpeg_display kiln-agent
""".split()

# S68ad5x-update-agent's requests that are the AD5X's alone
AGENT_AD5X_REQUESTS = ["install", "kernel-retry", "boot-recovery",
                       "return-stock", "memory-mode", "ifs-firmware"]
# Programs only the AD5X's requests run
AD5X_PROGRAMS = ("ad5x-update", "ad5x-kernel", "ad5x-boot-recovery",
                 "ad5x-memory", "ad5x-mcu", "kiln-agent")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + detail.replace("\n", "\n     "))
    fails += not cond


def read(path):
    with open(path) as f:
        return f.read()


GATE_SOURCE = re.compile(r"^\. \S*/printer\.sh\n", re.M)
GATE_CALL = re.compile(r'^\s*(ad5x_only|slot_scripts) \S+ "\$1" \|\| exit 0\n',
                       re.M)
# S00ad5x-kernel: the Creator 5's pass on the stock kernel
GATE_C5 = re.compile(r'^\tkiln_creator5 && \[ \$KERNEL = stock \] && '
                     r'c5_stock_pass\n', re.M)
GATE_S07 = re.compile(r'if ! kiln_ad5x; then\n\s*echo "board: no '
                      r'heartbeat[^\n]*\n\s*elif ')
# S68ad5x-update-agent: the AD5X's requests refused elsewhere (a function
# and its call), the Rust agent and a daily package's step the AD5X's
# only, start-up counted as finished elsewhere
GATE_S68_BLOCK = re.compile(r"^# The AD5X's own requests on another printer"
                            r".*?^}\n\n", re.M | re.S)
GATE_S68_LINE = re.compile(r"^\s*kiln_ad5x \|\| [^\n]*\n", re.M)
GATE_S68_INLINE = re.compile(r"! kiln_ad5x \|\| ")


def degate(text):
    """The script with its gate lines taken out: as it was before them."""
    text = GATE_SOURCE.sub("", text)
    text = GATE_CALL.sub("", text)
    text = GATE_C5.sub("", text)
    text = GATE_S07.sub("if ", text)
    text = GATE_S68_BLOCK.sub("", text)
    text = GATE_S68_LINE.sub("", text)
    text = GATE_S68_INLINE.sub("", text)
    return text


def code_lines(text):
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and not s.startswith("#!/"):
            yield s


# --- lib/printer.sh ---------------------------------------------------

def printer_of(shell, tmp, content):
    rel = os.path.join(tmp, "os-release.unit")
    env = {"PATH": "/nonexistent"}
    if content is None:
        env["KILN_OS_RELEASE"] = os.path.join(tmp, "missing")
    else:
        with open(rel, "w") as f:
            f.write(content)
        env["KILN_OS_RELEASE"] = rel
    p = subprocess.run(
        [shell, "-c", '. "$1"; kiln_printer; kiln_ad5x && echo yes || echo no; '
         'ad5x_only Sxx start; echo rc=$?; ad5x_only Sxx stop; echo rc=$?',
         "sh", os.path.join(LIB, "printer.sh")],
        env=env, capture_output=True, text=True, check=False)
    return p.stdout.splitlines(), p.stderr


def test_helper(shell, tmp):
    base = 'NAME="Kiln OS"\nVERSION=1.2.2\n'
    cases = [
        ("AD5X quoted", base + 'VERSION_CODENAME="AD5X"\n', "ad5x"),
        ("AD5X bare", base + "VERSION_CODENAME=AD5X\n", "ad5x"),
        ("Creator5 quoted", base + 'VERSION_CODENAME="Creator5"\n', "creator5"),
        ("Creator5 single quotes", base + "VERSION_CODENAME='Creator5'\n",
         "creator5"),
        ("Creator5 no newline", base + 'VERSION_CODENAME="Creator5"',
         "creator5"),
        ("Creator5Pro (kiln-model's on a 5 Pro)",
         base + 'VERSION_CODENAME="Creator5Pro"\n', "creator5"),
        ("empty codename", base + 'VERSION_CODENAME=""\n', "ad5x"),
        ("no codename", base, "ad5x"),
        ("no file", None, "ad5x"),
        ("another printer", base + 'VERSION_CODENAME="Foo"\n', "Foo"),
        ("the first line counts", base + 'VERSION_CODENAME="Creator5"\n'
         'VERSION_CODENAME="AD5X"\n', "creator5"),
    ]
    for name, content, want in cases:
        out, err = printer_of(shell, tmp, content)
        if want == "ad5x":
            exp = ["ad5x", "yes", "rc=0", "rc=0"]
        else:
            exp = [want, "no", "Sxx: the AD5X's only, nothing to do on this "
                   "printer (%s)" % want, "rc=1", "rc=1"]
        check("printer.sh: %s -> %s" % (name, want), out == exp and not err,
              "got %r, stderr %r" % (out, err))


# --- static -------------------------------------------------------------

PRE_GATE_OK = re.compile(r"^(umask 022|"
                         r"[A-Z_][A-Z0-9_]*=(\$\{[A-Z0-9_]+:-[^}$`]*\}|"
                         r"[^$`;&|()]*))$")


def test_static():
    for name in AD5X_ONLY:
        lines = list(code_lines(read(os.path.join(INITD, name))))
        i = next((n for n, s in enumerate(lines)
                  if GATE_SOURCE.match(s + "\n")), None)
        ok = (i is not None and i + 1 < len(lines)
              and lines[i + 1] == 'ad5x_only %s "$1" || exit 0' % name
              and all(PRE_GATE_OK.match(s) for s in lines[:i]))
        check("static: %s gates before anything else" % name, ok,
              "lines before the gate: %r"
              % (lines[:i] if i is not None else lines[:5]))
    for name in SLOT_SCRIPTS:
        lines = list(code_lines(read(os.path.join(INITD, name))))
        i = next((n for n, s in enumerate(lines)
                  if GATE_SOURCE.match(s + "\n")), None)
        ok = (i is not None and i + 1 < len(lines)
              and lines[i + 1] == 'slot_scripts %s "$1" || exit 0' % name
              and all(PRE_GATE_OK.match(s) for s in lines[:i]))
        check("static: %s gates (slot_scripts) before anything else" % name,
              ok, "lines before the gate: %r"
              % (lines[:i] if i is not None else lines[:5]))
    s00 = read(os.path.join(INITD, "S00ad5x-kernel"))
    start = s00.index('case "$1" in\nstart)\n')
    check("static: S00ad5x-kernel's Creator 5 pass comes right after the "
          "slot check",
          s00[start:].startswith('case "$1" in\nstart)\n'
                                 '\t[ -n "$SLOT" ] || exit 0\n'
                                 '\tkiln_creator5 && [ $KERNEL = stock ] && '
                                 'c5_stock_pass\n'))
    s07 = read(os.path.join(INITD, "S07ad5x-board"))
    check("static: S07ad5x-board gates the heartbeat and stock's tools",
          GATE_S07.search(s07) is not None and GATE_CALL.search(s07) is not None
          and s07.index("ad5x_only S07ad5x-board")
          < s07.index("ad5x-vendor dir tools"))
    s68 = read(os.path.join(INITD, "S68ad5x-update-agent"))
    body = re.search(r"^agent_once\(\) \{\n(.*?)^\}\n", s68, re.M | re.S)
    refused = re.search(r"^not_ad5x_requests\(\) \{\n.*?for r in ([^;]*);",
                        s68, re.M | re.S)
    check("static: S68ad5x-update-agent refuses the AD5X's requests first",
          body is not None and body.group(1).splitlines()[0].strip()
          == "kiln_ad5x || not_ad5x_requests" and refused is not None
          and refused.group(1).split() == AGENT_AD5X_REQUESTS,
          "agent_once: %r" % (body.group(1)[:80] if body else None,))
    rust = re.search(r"^rust_agent\(\) \{\n(.*?)^\}\n", s68, re.M | re.S)
    check("static: S68ad5x-update-agent starts kiln-agent on the AD5X only",
          rust is not None and re.search(
              r"^\s*kiln_ad5x \|\| \{[^\n]*return 0; \}$",
              rust.group(1), re.M) is not None
          and rust.group(1).index("kiln_ad5x") < rust.group(1).index('"$bin" run'))
    step = re.search(r"^\tinstall-app\)\n\t\t(.*)$", s68, re.M)
    check("static: S68ad5x-update-agent's install-app step is the AD5X's only",
          step is not None and step.group(1).startswith("kiln_ad5x || {")
          and step.group(1).endswith("exit 0; }"))
    # every script that uses the helper is named above
    users = sorted(n for n in os.listdir(INITD)
                   if "printer.sh" in read(os.path.join(INITD, n)))
    check("static: the scripts that use printer.sh are the listed ones",
          users == sorted(AD5X_ONLY + SLOT_SCRIPTS + PARTLY + OWN_TEST),
          "users: %r" % users)
    # the recovery OS: none of them, nor printer.sh (its content ID)
    mk = read(RECOVERY_MK)
    shared = re.search(r"for s in ([^;]*); do", mk)
    shared = shared.group(1).split() if shared else []
    check("static: the recovery OS installs none of the gated scripts",
          shared and not set(shared) & set(AD5X_ONLY + SLOT_SCRIPTS + PARTLY
                                           + OWN_TEST),
          "shared: %r" % shared)
    check("static: the recovery OS doesn't install printer.sh",
          "printer.sh" not in mk)
    for name in AD5X_ONLY + SLOT_SCRIPTS + PARTLY:
        left = "\n".join(code_lines(degate(read(os.path.join(INITD, name)))))
        check("static: %s without its gate has no printer.sh left" % name,
              not re.search(r"printer\.sh|kiln_ad5x|kiln_creator5|ad5x_only|"
                            r"slot_scripts|KILN_PRINTER", left))


# --- runs ---------------------------------------------------------------

def setup(tmp):
    stubs = os.path.join(tmp, "stubs")
    os.makedirs(stubs)
    real_sleep = shutil.which("sleep")
    for s in STUBS:
        p = os.path.join(stubs, s)
        with open(p, "w") as f:
            f.write('#!/bin/sh\nprintf "%%s\\n" "%s $*" >> "$TEST_CALLS"\n' % s)
            # sleep blocks for good: a loop in the background (a heartbeat)
            # stops at its first sleep, so every run traces the same
            f.write('exec %s 3600\n' % real_sleep if s == "sleep"
                    else 'exit "${TEST_RC:-0}"\n')
        os.chmod(p, 0o755)
    lib = os.path.join(tmp, "lib")
    shutil.copytree(LIB, lib)
    # the slot this run pretends to be on (the same for both scripts)
    with open(os.path.join(lib, "slot.sh"), "a") as f:
        f.write('\n[ -n "${TEST_SLOT+x}" ] && { SLOT=$TEST_SLOT; OTHER=; '
                '[ "$SLOT" = A ] && OTHER=B; [ "$SLOT" = B ] && OTHER=A; }\n')
    rels = {}
    for key, content in (("AD5X", 'NAME="Kiln OS"\nVERSION_CODENAME="AD5X"\n'),
                         ("Creator5",
                          'NAME="Kiln OS"\nVERSION_CODENAME="Creator5"\n'),
                         ("none", 'NAME="Kiln OS"\n')):
        p = os.path.join(tmp, "os-release." + key)
        with open(p, "w") as f:
            f.write(content)
        rels[key] = p
    rels["no file"] = os.path.join(tmp, "os-release.missing")
    return stubs, lib, rels


def run(shell, tmp, stubs, lib, script, args, rel, slot, kernel, rc):
    work = tempfile.mkdtemp(dir=tmp)
    calls = os.path.join(work, "calls")
    open(calls, "w").close()
    for d in ("data", "sys", "dev", "run", "share"):
        os.makedirs(os.path.join(work, d))
    env = {
        "PATH": stubs, "HOME": work, "LANG": "C",
        "TEST_CALLS": calls, "TEST_RC": str(rc), "TEST_SLOT": slot,
        "KILN_OS_RELEASE": rel, "AD5X_LIB": lib, "AD5X_KERNEL": kernel,
        "AD5X_DATA": os.path.join(work, "data"),
        "AD5X_SYS": os.path.join(work, "sys"),
        "AD5X_DEV": os.path.join(work, "dev"),
        "AD5X_RUN": os.path.join(work, "run"),
        "AD5X_SHARE": os.path.join(work, "share"),
        "AD5X_RECOVERY_IMG": os.path.join(work, "share"),
    }
    outf, errf = os.path.join(work, "out"), os.path.join(work, "err")
    # O_APPEND: the script and its background jobs write at once
    with open(outf, "a") as o, open(errf, "a") as e:
        p = subprocess.Popen([shell, "-x", script] + args, env=env, cwd=work,
                             stdout=o, stderr=e, start_new_session=True)
        timeout = False
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            timeout = True
        # background jobs: done when only blocked sleeps are left
        for _ in range(300):
            if all(c == "sleep" for c in group(p.pid)):
                break
            time.sleep(0.01)
        else:
            timeout = True
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    out, err = read(outf), read(errf)
    if timeout:
        err += "\nTIMEOUT"
    # background jobs' lines come in any order: compared as sets of lines
    # the work folder and the script's own folder ($0) read the same in
    # every run
    sdir = os.path.dirname(script)

    def norm(text):
        text = text.replace(work, "W").replace(sdir, "S")
        # the shell's own errors name the line, which the gate moved
        return re.sub(r"^(S/\S+): \d+: ", r"\1: N: ", text, flags=re.M)
    trace = [norm(ln) for ln in err.splitlines()]
    with open(calls) as f:
        called = [norm(ln) for ln in f.read().splitlines()]
    shutil.rmtree(work)
    return p.returncode, sorted(norm(out).splitlines()), sorted(called), trace


def group(pgid):
    """the programs (comm) of the processes in process group PGID"""
    names = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            stat = read("/proc/%s/stat" % pid)
        except OSError:
            continue
        comm = stat[stat.index("(") + 1:stat.rindex(")")]
        fields = stat[stat.rindex(")") + 2:].split()
        if fields[0] != "Z" and int(fields[2]) == pgid:
            names.append(comm)
    return names


def helper_lines(shell, tmp, stubs, lib, rel):
    """printer.sh's own trace lines under this os-release"""
    os.makedirs(os.path.join(tmp, "snippet"), exist_ok=True)
    snippet = os.path.join(tmp, "snippet", "gate")
    with open(snippet, "w") as f:
        f.write('. %s/printer.sh\nkiln_printer >/dev/null\nkiln_ad5x\n'
                'kiln_creator5\nad5x_only Sxx "$1"\nslot_scripts Sxx "$1"\n'
                % lib)
    _, _, _, trace = run(shell, tmp, stubs, lib, snippet, ["start"], rel, "",
                         "own", 0)
    return set(trace)


GATE_TRACE = re.compile(r"^\++ (\. \S*/printer\.sh|ad5x_only \S+ \S*|"
                        r"slot_scripts \S+ \S*|kiln_ad5x|kiln_creator5|"
                        r"kiln_printer)$")


def strip(trace, helper):
    return sorted(ln for ln in trace
                  if ln not in helper and not GATE_TRACE.match(ln))


def same_trace(a, b, helper):
    """The same lines; or, where a pipeline's parts traced into each
    other's lines (they write at once, even mid-word), the same characters"""
    a, b = strip(a, helper), strip(b, helper)
    return a == b or sorted("".join(a).replace(" ", "")) == \
        sorted("".join(b).replace(" ", ""))


def test_runs(shell, tmp):
    stubs, lib, rels = setup(tmp)
    worlds = [(slot, kernel, rc) for slot in ("", "A", "B")
              for kernel in ("own", "stock") for rc in (0, 1)]
    for name in AD5X_ONLY + SLOT_SCRIPTS + PARTLY:
        os.makedirs(os.path.join(tmp, "new"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "old"), exist_ok=True)
        new = os.path.join(tmp, "new", name)
        old = os.path.join(tmp, "old", name)
        shutil.copy(os.path.join(INITD, name), new)
        with open(old, "w") as f:
            f.write(degate(read(new)))
        for key in ("AD5X", "none", "no file"):
            helper = helper_lines(shell, tmp, stubs, lib, rels[key])
            bad = []
            for slot, kernel, rc in worlds:
                for args in (["start"], ["stop"]):
                    a = run(shell, tmp, stubs, lib, new, args, rels[key], slot,
                            kernel, rc)
                    b = run(shell, tmp, stubs, lib, old, args, rels[key], slot,
                            kernel, rc)
                    same = (a[0] == b[0] and a[1] == b[1] and a[2] == b[2]
                            and same_trace(a[3], b[3], helper))
                    if not same:
                        diff = sorted((
                            collections.Counter(strip(a[3], helper))
                            - collections.Counter(strip(b[3], helper))
                        ).elements())
                        bad.append("slot %r kernel %s rc %d %s: rc %s/%s, "
                                   "out %r/%r, calls %r/%r, trace only in "
                                   "the new: %r" % (
                                       slot, kernel, rc, args[0], a[0], b[0],
                                       a[1], b[1], a[2][:6], b[2][:6],
                                       diff[:6]))
            check("run: %s, os-release %s: as without the gate (%d runs)"
                  % (name, key, 2 * len(worlds)), not bad, "\n".join(bad[:3]))
        bad = []
        for slot, kernel, rc in worlds:
            for args in (["start"], ["stop"]):
                code, out, called, trace = run(
                    shell, tmp, stubs, lib, new, args, rels["Creator5"], slot,
                    kernel, rc)
                where = "slot %r kernel %s rc %d %s" % (slot, kernel, rc,
                                                        args[0])
                if name in SLOT_SCRIPTS:
                    if name == "S00ad5x-kernel" and kernel == "stock" and slot:
                        continue    # tools/test_c5_stock_pass.py
                    if not slot:
                        if code != 0 or out or called:
                            bad.append("%s: rc %s, out %r, calls %r"
                                       % (where, code, out, called))
                        continue
                    b = run(shell, tmp, stubs, lib, new, args, rels["AD5X"],
                            slot, kernel, rc)
                    if any(c.split()[0] in AD5X_CALLS for c in called):
                        bad.append("%s: AD5X-only calls %r" % (where, called))
                    b = (b[0], b[1], [c for c in b[2]
                                      if c.split()[0] not in AD5X_CALLS])
                    if (code, out, called) != b[:3]:
                        bad.append("%s: rc %s/%s, out %r/%r, calls %r/%r"
                                   % (where, code, b[0], out, b[1],
                                      called[:6], b[2][:6]))
                elif name in AD5X_ONLY:
                    want = (["%s: the AD5X's only, nothing to do on this "
                             "printer "
                             "(creator5)" % name] if args == ["start"] else [])
                    if code != 0 or out != want or called:
                        bad.append("%s: rc %s, out %r, calls %r"
                                   % (where, code, out, called))
                elif name == "S68ad5x-update-agent":
                    ad5x = [c for c in called
                            if c.split()[0] in AD5X_PROGRAMS]
                    if code != 0 or out or ad5x:
                        bad.append("%s: rc %s, out %r, AD5X programs %r"
                                   % (where, code, out, ad5x))
                else:
                    gpio = [c for c in called if c.startswith("cmd_gpio")]
                    pc11 = [t for t in trace
                            if "pc11_sysfs" in t or "class/gpio" in t]
                    if code != 0 or gpio or pc11 or any("ad5x-vendor" in c
                                                        for c in called):
                        bad.append("%s: rc %s, gpio %r %r"
                                   % (where, code, gpio, pc11[:3]))
                    if args == ["start"] and kernel == "own" and \
                            "board: no heartbeat on this printer (creator5)" \
                            not in out:
                        bad.append("%s: no heartbeat line: %r" % (where, out))
        check("run: %s, os-release Creator5: %s (%d runs)" % (
            name, "as on the AD5X with a slot, nothing without"
            if name in SLOT_SCRIPTS else "nothing" if name in AD5X_ONLY else
            "no AD5X program" if name == "S68ad5x-update-agent" else
            "no PC11, no stock tools", 2 * len(worlds)), not bad,
            "\n".join(bad[:3]))


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])
    if os.geteuid() == 0:
        print("test_printer_gate: not as root (see the header)")
        return 2
    tmp = tempfile.mkdtemp(prefix="kiln-gate-")
    try:
        test_helper(shell, tmp)
        test_static()
        test_runs(shell, tmp)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
