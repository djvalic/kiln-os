#!/usr/bin/env python3
"""Every printer Kiln OS builds for (a buildroot/board/<printer>/device.toml,
docs/devices.md) has what the repository's own tools expect of it:
  - every case $KILN_PRINTER in the start scripts and board scripts names
    known printers (or *), never a codename;
  - tools/tests.list (tools/test_printer.sh): every tools/test_* file,
    each for "all", known printers, or "-" (listed, not run by
    test_printer.sh);
  - its stock-files manifest, where it has one (buildroot/board/<printer>/
    stock-files.txt, docs/stock-files.md): in the format its header gives
    (lint_stock_files); stock/ (tools/extract-stock-files.sh) git-ignored;
  - its probe slot (plugin API 1.23): [klipper] probe_config, when set, is
    a file in klipper/<printer>/, and a probe feature found at start
    ("runtime") needs one.
The device files themselves are kiln_device.py check's
(buildroot/board/common/kiln_device.py).

usage: python3 tools/check_printers.py [--list]
  --list  print the printers' ids, one per line, and nothing else
"""
import os
import re
import sys
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(ROOT, "buildroot", "board")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def printers():
    """the board folders with a device.toml (docs/devices.md)"""
    return sorted(d for d in os.listdir(BOARD)
                  if os.path.isfile(os.path.join(BOARD, d, "device.toml")))

STOCK_FORMAT = "LOCATION  SIZE  SHA256  PACKAGE  USED-BY  PURPOSE"
_SHA = r'[0-9a-f]{64}'
_STOCK_LOC = re.compile(
    r'^(?:(?:usershare|userdata|rootfs):/'
    r'[A-Za-z0-9._+@,*-]+(?:/[A-Za-z0-9._+@,*-]+)*'
    r'|part:[a-z0-9]+:(?:uimage|squashfs|[1-9][0-9]*)'
    r'|disk:[0-9]+:[1-9][0-9]*)$')


def lint_stock_files(text):
    """Problems in a stock-files.txt's text, as "LINE: what" strings"""
    bad = []
    if STOCK_FORMAT not in text:
        bad.append("0: the header doesn't give the format (%s)"
                   % STOCK_FORMAT)
    seen = {}
    entries = 0
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        entries += 1
        f = s.split(None, 5)
        if len(f) < 6:
            bad.append("%d: %d fields, 6 wanted (%s)" % (n, len(f), s))
            continue
        loc, size, sha, pkg, users, _purpose = f
        if not _STOCK_LOC.match(loc) or any(
                c in (".", "..") for c in loc.split(":", 1)[1].split("/")):
            bad.append("%d: location %s" % (n, loc))
        if loc in seen:
            bad.append("%d: %s again (line %d)" % (n, loc, seen[loc]))
        seen.setdefault(loc, n)
        if not re.match(r'^(?:[0-9]+|-|varies)$', size):
            bad.append("%d: size %s" % (n, size))
        if not re.match(r'^(?:%s(?:,%s)*|-|varies)$' % (_SHA, _SHA), sha):
            bad.append("%d: sha256 %s" % (n, sha))
        elif len(set(sha.split(","))) != len(sha.split(",")):
            bad.append("%d: a hash twice" % n)
        if (sha == "varies") != (size == "varies"):
            bad.append("%d: size and sha256 vary per unit together" % n)
        if pkg != "-":
            if not re.match(r'^[A-Za-z0-9._*+-]+:[A-Za-z0-9._+-]+$', pkg):
                bad.append("%d: package member %s" % (n, pkg))
            if sha == "varies" or not loc.startswith(
                    ("usershare:", "userdata:", "rootfs:")):
                bad.append("%d: a package carries no per-unit file and no"
                           " raw partition data" % n)
        if not re.match(r'^[A-Za-z0-9._-]+(?:,[A-Za-z0-9._-]+)*$', users):
            bad.append("%d: used-by %s" % (n, users))
    if not entries:
        bad.append("0: no entries")
    return bad



def main():
    ids = printers()
    if "--list" in sys.argv:
        print("\n".join(ids))
        return 0
    check("buildroot/board: printers with a device.toml", len(ids) >= 2, ids)
    for p in ids:
        path = os.path.join(BOARD, p, "stock-files.txt")
        if os.path.exists(path):
            with open(path) as f:
                bad = lint_stock_files(f.read())
            check("%s: stock-files.txt in its format" % p, not bad,
                  "\n".join(bad))
    # plugin API 1.23's probe slot (docs/plugin-api.md "Probe plugins"):
    # [klipper] probe_config is a file of the printer's own config folder
    # (klipper/<printer>/, installed in /usr/share/kiln/klipper/<printer>/),
    # and a probe found at start (probe.eddy runtime) has a slot to go in
    for p in ids:
        with open(os.path.join(BOARD, p, "device.toml"), "rb") as f:
            dev = tomllib.load(f)
        stock = dev.get("klipper", {}).get("probe_config", "")
        prefix = "/usr/share/kiln/klipper/%s/" % p
        if stock:
            check("%s: probe_config is a file of klipper/%s/" % (p, p),
                  stock.startswith(prefix) and os.path.isfile(os.path.join(
                      ROOT, "klipper", p, stock[len(prefix):])), stock)
        probes = [k for k, v in dev.get("features", {}).items()
                  if k.startswith("probe.") and k != "probe.bed"
                  and (v == "runtime" or (isinstance(v, dict)
                                          and v.get("present") == "runtime"))]
        if probes:
            check("%s: a probe found at start (%s) has a probe slot "
                  "(probe_config)" % (p, ", ".join(probes)), bool(stock))
    # case $KILN_PRINTER arms name printers (lib/printer.sh's ids), never a
    # codename: Creator5Pro is the creator5 family there. None is fine: the
    # scripts gate with kiln_ad5x / kiln_creator5 today.
    arms = []
    dirs = [os.path.join(ROOT, "buildroot", "package", d)
            for d in ("kiln-system", "flashforge-x2600", "ad5x-system")]
    dirs.append(BOARD)
    for d in dirs:
        for r, _, fs in os.walk(d):
            if "rootfs-overlay" in r:
                continue
            for fn in fs:
                path = os.path.join(r, fn)
                try:
                    with open(path) as fh:
                        text = fh.read()
                except (UnicodeDecodeError, OSError):
                    continue
                for m in re.finditer(r'case "?\$\{?KILN_PRINTER\}?"? in\n(.*?)\besac\b',  # noqa: E501
                                     text, re.S):
                    for line in m.group(1).splitlines():
                        a = re.match(r'^\s*([^()#\s][^()#]*?)\)', line)
                        if a:
                            for alt in a.group(1).split("|"):
                                arms.append((os.path.relpath(path, ROOT), alt.strip()))  # noqa: E501
    bad = [a for a in arms if a[1] not in ids and a[1] != "*"]
    check("case $KILN_PRINTER arms name known printers only (%d arms)" % len(arms),  # noqa: E501
          not bad, bad)
    # tools/tests.list: every test in tools/ is there, for declared printers
    listed = {}
    with open(os.path.join(ROOT, "tools", "tests.list")) as f:
        for line in f:
            w = line.split("--")[0].split()
            if w and not w[0].startswith("#"):
                listed[w[0]] = w[1:]
    tests = sorted(f for f in os.listdir(os.path.join(ROOT, "tools"))
                   if f.startswith("test_") and os.path.isfile(os.path.join(ROOT, "tools", f))  # noqa: E501
                   and f.endswith((".py", ".sh")))
    check("tools/tests.list lists every tools/test_* (tools/test_printer.sh)",
          all(t in listed for t in tests if t != "test_printer.sh"),
          [t for t in tests if t not in listed and t != "test_printer.sh"])
    # "-" alone: listed on purpose, not run by tools/test_printer.sh (the
    # builder's, or it needs a built image, hardware, the network or
    # arguments; tools/tests.list's header)
    def declared(ps):
        return ps == ["-"] or (ps and all(p == "all" or p in ids for p in ps))
    check("tools/tests.list: each test for all, declared printers or -",
          all(declared(ps) for ps in listed.values()),
          {t: ps for t, ps in listed.items() if not declared(ps)})
    with open(os.path.join(ROOT, ".gitignore")) as f:
        ignored = f.read().split()
    check(".gitignore: stock/ (tools/extract-stock-files.sh: Flashforge's"
          " files stay local)", "/stock/" in ignored)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
