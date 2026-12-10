#!/usr/bin/env python3
"""lib/printer.sh against its copy from before kiln_creator5 and
KILN_CODENAME (test_printer_gate/printer.sh.ca24253): the AD5X reads it
as before.

- Sourced alone, on many os-release files (AD5X, Creator5, Creator5Pro,
  another name, quoted, bare, empty, no line, no file, two lines, CRLF,
  blanks, no newline): KILN_PRINTER, kiln_printer, kiln_ad5x, ad5x_only
  NAME start/stop (output and status) and every other variable the
  helper leaves set are the same, but for the two new names
  (KILN_CODENAME, kiln_creator5) and the one intended change:
  VERSION_CODENAME Creator5Pro (kiln-model's on a 5 Pro) is now the
  creator5 family, not a printer of its own. kiln_ad5x is false there
  before and after.
- Every AD5X start-up script that sources it (test_printer_gate.py's
  list), run with each copy under os-release AD5X, no codename and no
  file, through the slots, kernels and stub exit statuses of
  test_printer_gate.py: the same exit status, output, programs with
  their arguments, and shell trace (sh -x) but for printer.sh's own lines.
- No file of the AD5X's (its start-up scripts and programs, the recovery
  OS's package) uses the new names, nor the device tree check
  (kiln_dt_check and its helpers, tools/test_image_compat.py).

Not as root (as test_printer_gate.py).

usage: python3 tools/test_printer_sh.py [--shell SH]
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_printer_gate as gate

ROOT = gate.ROOT
NEW = os.path.join(gate.LIB, "printer.sh")
OLD = os.path.join(ROOT, "tools", "test_printer_gate", "printer.sh.ca24253")
RECOVERY = os.path.join(ROOT, "buildroot", "package", "ad5x-recovery")

BASE = 'NAME="Kiln OS"\nVERSION=1.2.2\n'
CASES = [
    ("AD5X quoted", BASE + 'VERSION_CODENAME="AD5X"\n'),
    ("AD5X bare", BASE + "VERSION_CODENAME=AD5X\n"),
    ("AD5X single quotes", BASE + "VERSION_CODENAME='AD5X'\n"),
    ("AD5X no newline", BASE + 'VERSION_CODENAME="AD5X"'),
    ("AD5X CRLF", BASE.replace("\n", "\r\n") + 'VERSION_CODENAME="AD5X"\r\n'),
    ("AD5X trailing blank", BASE + 'VERSION_CODENAME="AD5X" \n'),
    ("AD5X first of two",
     BASE + 'VERSION_CODENAME="AD5X"\nVERSION_CODENAME="Creator5"\n'),
    ("AD5X lower case", BASE + 'VERSION_CODENAME="ad5x"\n'),
    ("Creator5", BASE + 'VERSION_CODENAME="Creator5"\n'),
    ("Creator5 bare", BASE + "VERSION_CODENAME=Creator5\n"),
    ("Creator5 first of two",
     BASE + 'VERSION_CODENAME="Creator5"\nVERSION_CODENAME="AD5X"\n'),
    ("Creator5Pro", BASE + 'VERSION_CODENAME="Creator5Pro"\n'),
    ("Creator5Pro bare", BASE + "VERSION_CODENAME=Creator5Pro\n"),
    ("Creator5Max", BASE + 'VERSION_CODENAME="Creator5Max"\n'),
    ("another printer", BASE + 'VERSION_CODENAME="Foo"\n'),
    ("a blank in it", BASE + 'VERSION_CODENAME="Foo Bar"\n'),
    ("empty", BASE + 'VERSION_CODENAME=""\n'),
    ("empty bare", BASE + "VERSION_CODENAME=\n"),
    ("no line", BASE),
    ("indented line", BASE + '  VERSION_CODENAME="Creator5"\n'),
    ("empty file", ""),
    ("no file", None),
]
# lib/printer.sh's device tree check (docs/printers.md, "Image
# compatibility"): the Creator 5's S05kiln-model calls it, no AD5X file
DT_NAMES = ("kiln_dt_check", "kiln_dt_verdict", "kiln_dt_board",
            "kiln_desc_value")
# The one intended change: these are now the creator5 family
INTENDED = {"Creator5Pro", "Creator5Pro bare"}

PROBE = r'''
(set -o posix) 2>/dev/null && set -o posix
. "$1"
echo "printer=$(kiln_printer) var=$KILN_PRINTER"
kiln_ad5x; echo "ad5x=$?"
ad5x_only Sxx start; echo "start=$?"
ad5x_only Sxx stop; echo "stop=$?"
set | grep -v -e '^KILN_CODENAME=' -e '^_=' -e '^PPID=' -e '^BASH' \
	-e '^SHLVL=' -e '^PWD=' -e '^OLDPWD=' -e '^LINENO=' -e '^RANDOM=' \
	-e '^SECONDS=' -e '^EPOCH' -e '^SRANDOM=' -e '^PIPESTATUS=' \
	-e '^FUNCNAME=' -e '^OPTIND=' | sed 's/^/set: /'
'''


def probe(shell, tmp, lib, content):
    rel = os.path.join(tmp, "os-release.probe")
    if content is None:
        rel = os.path.join(tmp, "missing")
    else:
        with open(rel, "w", newline="") as f:
            f.write(content)
    p = subprocess.run([shell, "-c", PROBE, "sh", lib],
                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                            "KILN_OS_RELEASE": rel},
                       capture_output=True, text=True, check=False)
    return p.stdout.splitlines(), p.stderr, p.returncode


def new_only(shell, tmp, content):
    """KILN_CODENAME and kiln_creator5 under the new copy"""
    rel = os.path.join(tmp, "os-release.probe")
    if content is None:
        rel = os.path.join(tmp, "missing")
    else:
        with open(rel, "w", newline="") as f:
            f.write(content)
    p = subprocess.run(
        [shell, "-c",
         '. "$1"; echo "[$KILN_CODENAME]"; kiln_creator5; echo "c5=$?"',
         "sh", NEW], env={"PATH": "/nonexistent", "KILN_OS_RELEASE": rel},
        capture_output=True, text=True, check=False)
    return p.stdout.splitlines()


def test_sourced(shell, tmp):
    for name, content in CASES:
        a = probe(shell, tmp, NEW, content)
        b = probe(shell, tmp, OLD, content)
        if name in INTENDED:
            # The same but the family's name in KILN_PRINTER and the lines
            # that show it; kiln_ad5x and every status the same
            def fam(lines):
                return [ln.replace("Creator5Pro", "creator5") for ln in lines]
            ok = (fam(b[0]) == a[0] and a[1:] == b[1:]
                  and "printer=creator5 var=creator5" in a[0]
                  and "ad5x=1" in a[0])
            gate.check("sourced: %s: creator5 now (was Creator5Pro), "
                       "the rest as before" % name, ok,
                       "new %r\nold %r" % (a, b))
        else:
            gate.check("sourced: %s: as before" % name, a == b,
                       "new %r\nold %r" % (a, b))
    # The new names
    want = {
        "AD5X quoted": ["[AD5X]", "c5=1"],
        "Creator5": ["[Creator5]", "c5=0"],
        "Creator5Pro": ["[Creator5Pro]", "c5=0"],
        "Creator5Max": ["[Creator5Max]", "c5=1"],
        "another printer": ["[Foo]", "c5=1"],
        "empty": ["[]", "c5=1"],
        "no line": ["[]", "c5=1"],
        "no file": ["[]", "c5=1"],
        "Creator5 first of two": ["[Creator5]", "c5=0"],
    }
    for name, content in CASES:
        if name in want:
            got = new_only(shell, tmp, content)
            gate.check("new: %s: KILN_CODENAME, kiln_creator5" % name,
                       got == want[name], "got %r" % (got,))


def run_pair(shell, tmp, stubs, script, args, rel, slot, kernel, rc,
             new, old):
    """Run a script with the new and the old printer.sh; return both runs and
    whether they agree. S07 starts background jobs (the heartbeat, the
    screen): how much of their trace lands before the script ends depends on
    timing, so a pair whose status, output and calls agree but whose trace
    doesn't is run again (up to 3 tries) before it counts as different."""
    for _try in range(3):
        runs = []
        for lib, helper in (new, old):
            r = gate.run(shell, tmp, stubs, lib, script, args, rel, slot,
                         kernel, rc)
            trace = gate.strip([ln.replace(lib, "L") for ln in r[3]],
                               {ln.replace(lib, "L") for ln in helper})
            runs.append((r, trace))
        (a, ta), (b, tb) = runs
        visible = a[0] == b[0] and a[1] == b[1] and a[2] == b[2]
        same = visible and (
            ta == tb or sorted("".join(ta).replace(" ", ""))
            == sorted("".join(tb).replace(" ", "")))
        if same or not visible:
            break
    return a, b, same


def test_scripts(shell, tmp):
    stubs, lib_new, rels = gate.setup(tmp)
    lib_old = os.path.join(tmp, "lib-old")
    shutil.copytree(lib_new, lib_old)
    shutil.copy(OLD, os.path.join(lib_old, "printer.sh"))
    worlds = [(slot, kernel, rc) for slot in ("", "A", "B")
              for kernel in ("own", "stock") for rc in (0, 1)]
    for name in gate.AD5X_ONLY + gate.PARTLY:
        script = gate.script(name)
        for key in ("AD5X", "none", "no file", "Creator5"):
            h_new = gate.helper_lines(shell, tmp, stubs, lib_new, rels[key])
            h_old = gate.helper_lines(shell, tmp, stubs, lib_old, rels[key])
            bad = []
            for slot, kernel, rc in worlds:
                for args in (["start"], ["stop"]):
                    a, b, same = run_pair(shell, tmp, stubs, script, args,
                                          rels[key], slot, kernel, rc,
                                          (lib_new, h_new), (lib_old, h_old))
                    if not same:
                        bad.append("slot %r kernel %s rc %d %s: rc %s/%s, out "
                                   "%r/%r, "
                                   "calls %r/%r" % (slot, kernel, rc, args[0],
                                                    a[0], b[0],
                                                    a[1], b[1], a[2][:6],
                                                    b[2][:6]))
            gate.check("script: %s, os-release %s: the same with either "
                       "printer.sh "
                       "(%d runs)" % (name, key, 2 * len(worlds)), not bad,
                       "\n".join(bad[:3]))


def test_static():
    users = []
    for d in (os.path.join(gate.PKG, "init.d"), gate.AD5X_INITD,
              os.path.join(gate.PKG, "bin"),
              os.path.join(gate.PKG, "lib"), RECOVERY):
        for root, _, files in os.walk(d):
            for f in files:
                p = os.path.join(root, f)
                if p == NEW:
                    continue
                try:
                    text = gate.read(p)
                except (OSError, UnicodeDecodeError):
                    continue
                if ("KILN_CODENAME" in text or "kiln_creator5" in text
                        or "kiln_has" in text):
                    users.append(os.path.relpath(p, ROOT))
                # the device tree check: not called (comments may name it)
                code = "\n".join(ln for ln in text.splitlines()
                                  if not ln.lstrip().startswith("#"))
                if any(n in code for n in DT_NAMES):
                    users.append(os.path.relpath(p, ROOT))
    gate.check("static: no AD5X file uses KILN_CODENAME, kiln_creator5, "
               "kiln_has or the device tree check (%s)" % ", ".join(DT_NAMES),
               not users, "%r" % users)
    mk = gate.read(gate.RECOVERY_MK)
    gate.check("static: the recovery OS doesn't install printer.sh",
               "printer.sh" not in mk)


def test_kiln_has(shell, tmp):
    """kiln_has CAP against each printer's merged description
    (board/common/printer-desc.sh, as post-build writes it)"""
    board = os.path.join(ROOT, "buildroot", "board")
    desc_sh = os.path.join(board, "common", "printer-desc.sh")
    ids = subprocess.run([sys.executable,
                          os.path.join(ROOT, "tools", "check_printers.py"),
                          "--list"], capture_output=True, text=True,
                         check=False).stdout.split()
    for printer in ids:
        merged = subprocess.run(["sh", "-c",
                                 '. "$1"; kiln_desc_merge "$2" "$3"', "sh",
                                 desc_sh, board, printer],
                                capture_output=True, text=True,
                                check=False).stdout
        f = os.path.join(tmp, "printer.conf." + printer)
        with open(f, "w") as fh:
            fh.write("# header\n" + merged)
        caps = {k[len("KILN_HAS_"):]: v.strip("'") for k, _, v in
                (line.partition("=") for line in merged.splitlines())
                if k.startswith("KILN_HAS_")}
        script = ('. "$1"; for c in %s NOPE; do kiln_has $c; '
                  'echo "$c=$?"; done; '
                  'echo "left=${kiln_l-unset}"' % " ".join(caps))
        p = subprocess.run([shell, "-c", script, "sh", NEW],
                           env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                "KILN_OS_RELEASE": os.path.join(tmp, "missing"),
                                "KILN_PRINTER_DESC": f},
                           capture_output=True, text=True, check=False)
        got = dict(line.split("=", 1) for line in p.stdout.splitlines())
        want = {c: "0" if v == "yes" else "1" for c, v in caps.items()}
        want.update(NOPE="1", left="unset")
        gate.check("kiln_has: %s's description, %d capabilities, "
                   "no variable left"
                   % (printer, len(caps)), got == want and len(caps) > 5,
                   "%r" % {k: (got.get(k), v) for k, v in want.items()
                           if got.get(k) != v})
    p = subprocess.run([shell, "-c", '. "$1"; kiln_has IFS; echo "$?"',
                        "sh", NEW],
                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                            "KILN_OS_RELEASE": os.path.join(tmp, "missing"),
                            "KILN_PRINTER_DESC": os.path.join(tmp, "missing")},
                       capture_output=True, text=True, check=False)
    gate.check("kiln_has: no description, false", p.stdout.strip() == "1")


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])
    if os.geteuid() == 0:
        print("test_printer_sh: not as root (see the header)")
        return 2
    tmp = tempfile.mkdtemp(prefix="kiln-printer-sh-")
    try:
        test_sourced(shell, tmp)
        test_static()
        test_kiln_has(shell, tmp)
        test_scripts(shell, tmp)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % gate.fails if gate.fails else "all passed")
    return 1 if gate.fails else 0


if __name__ == "__main__":
    sys.exit(main())
