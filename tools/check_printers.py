#!/usr/bin/env python3
"""Every printer Kiln OS builds for has its pieces, and its description
agrees with the code that reads it (docs/printers.md).

The printers are the BR2_KILN_PRINTER choices in buildroot/Config.in.
For each one it checks:
  - the description chain (buildroot/board/<printer>/printer.conf up to
    board/common/printer.conf; board/common/printer-desc.sh merges it):
    only keys the root declares, capabilities yes or no, KILN_PRINTER
    the folder's name, a codename of its own; its variants' files;
  - its folders and files (docs/printers.md, "The per-printer folders"):
    the defconfig (BR2_KILN_PRINTER_<PRINTER>, hostname, patch folders,
    post-build scripts: board/common's then its own), the fragment for a
    generated defconfig, board/<printer>/post-build.sh and post-image.sh,
    buildroot/patches/<printer>/, klipper/<printer>/, docs/<printer>/;
  - KILN_DT_COMPATIBLE: the first compatible string of each of its
    kernels' device trees (kernel-ingenic66/<printer>.dts first, the
    trees kernel-mainline/patches/<printer>/ add), nothing else; each
    string one printer's; KILN_DT_KNOWN all of them, set by no file;
  - lib/printer.sh maps each of its codenames (and its variants') to it;
  - kiln-model knows exactly the codenames of the printer that has
    MODEL_DETECTION and its variants; its extras are declared
    capabilities (the unit description it binds sets them);
  - device.toml (kiln-port-kit's profile), where there is one: the id and
    the device tree compatible;
  - Moonraker's kiln_os: the AD5X's codename; the feature names every
    printer offers; each capability-tied feature exists;
  - every case $KILN_PRINTER in the start scripts and board scripts names
    declared printers (or *), never a codename;
  - tools/tests.list (tools/test_printer.sh): every tools/test_* file,
    each for "all" or declared printers;
  - its stock-files manifest (buildroot/board/<printer>/stock-files.txt,
    docs/stock-files.md): there, and in the format its header gives
    (lint_stock_files); stock/ (tools/extract-stock-files.sh) git-ignored.

usage: python3 tools/check_printers.py [--list]
  --list  print the printers' ids, one per line, and nothing else
"""
import ast
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(ROOT, "buildroot", "board")
DESC_SH = os.path.join(BOARD, "common", "printer-desc.sh")
# The defconfig the others are generated from (tools/make_defconfig.py)
BASE_PRINTER = "ad5x"

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def printers():
    with open(os.path.join(ROOT, "buildroot", "Config.in")) as f:
        text = f.read()
    return re.findall(r'default "([a-z0-9_-]+)" if BR2_KILN_PRINTER_', text)


def sh(script, *args):
    p = subprocess.run(["sh", "-c", script, "sh"] + list(args),
                       capture_output=True, text=True, check=False)
    return p.returncode, p.stdout, p.stderr


def merged(name):
    """The merged description of NAME (a printer or PRINTER/VARIANT)"""
    rc, out, err = sh('. "$1"; kiln_desc_merge "$2" "$3"', DESC_SH, BOARD, name)
    if rc != 0:
        return None, err
    d = {}
    for line in out.splitlines():
        k, _, v = line.partition("=")
        d[k] = v.strip("'")
    return d, ""


def chain(name):
    rc, out, err = sh('. "$1"; kiln_desc_chain "$2" "$3"', DESC_SH, BOARD, name)
    return out.split() if rc == 0 else None


def keys_of(path):
    with open(path) as f:
        return re.findall(r'^(KILN_[A-Z0-9_]+)=', f.read(), re.M)


def plain_assignments(path):
    """Only comments, blank lines and KEY=value (no commands, no $)"""
    bad = []
    with open(path) as f:
        for n, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if not re.match(r'^KILN_[A-Z0-9_]+='
                            r'("[^"$`\\]*"|\'[^\']*\'|[^\s"\'$`\\;&|]*)$', s):
                bad.append("%d: %s" % (n, s))
    return bad


def defconfig(printer):
    cfg = {}
    p = os.path.join(ROOT, "buildroot", "configs", printer + "_defconfig")
    if not os.path.exists(p):
        return None
    with open(p) as f:
        for line in f:
            m = re.match(r'^(BR2_\w+)=(.*)$', line.strip())
            if m:
                cfg[m.group(1)] = m.group(2).strip('"')
    return cfg


def dt_compatible(printer):
    p = os.path.join(ROOT, "kernel-ingenic66", printer + ".dts")
    if not os.path.exists(p):
        return None
    with open(p) as f:
        text = f.read()
    # the root node's compatible: the first one after "/ {"
    m = re.search(r'^/\s*\{(.*?)^\s*compatible\s*=\s*"([^"]+)"', text,
                  re.M | re.S)
    return m.group(2) if m else None


def mainline_dt_compatibles(printer):
    """The first compatible string of each device tree that
    kernel-mainline/patches/<printer>/ creates ({file: string})"""
    d = os.path.join(ROOT, "kernel-mainline", "patches", printer)
    out = {}
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        with open(os.path.join(d, fn), errors="replace") as f:
            text = f.read()
        for m in re.finditer(r'^\+\+\+ b/(\S+\.dts)\n(.*?)(?=^diff |\Z)',
                             text, re.M | re.S):
            c = re.search(r'^\+/\s*\{(.*?)^\+\s*compatible\s*=\s*"([^"]+)"',
                          m.group(2), re.M | re.S)
            if c:
                out[m.group(1)] = c.group(2)
    return out


def printer_sh_family(codename):
    with tempfile.NamedTemporaryFile("w", suffix=".os-release",
                                     delete=False) as f:
        f.write('NAME=Buildroot\nVERSION_CODENAME="%s"\n' % codename)
        osr = f.name
    try:
        rc, out, _ = sh('KILN_OS_RELEASE="$2"; . "$1"; kiln_printer',
                        os.path.join(ROOT, "buildroot/package/ad5x-system/"
                                     "lib/printer.sh"), osr)
        return out.strip()
    finally:
        os.unlink(osr)


def kiln_os_consts():
    with open(os.path.join(ROOT, "moonraker", "components", "kiln_os.py")) as f:
        tree = ast.parse(f.read())
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            try:
                out[n.targets[0].id] = ast.literal_eval(n.value)
            except ValueError:
                pass
    return out


# The stock-files manifest (docs/stock-files.md): LOCATION SIZE SHA256
# PACKAGE USED-BY PURPOSE...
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
    check("buildroot/Config.in declares printers", len(ids) >= 2, ids)
    root = os.path.join(BOARD, "common", "printer.conf")
    vocab = keys_of(root)
    check("board/common/printer.conf: plain assignments",
          not plain_assignments(root), plain_assignments(root))
    codenames = {}
    descs = {}
    for p in ids:
        d, err = merged(p)
        check("%s: the description chain merges" % p, d is not None, err)
        if d is None:
            continue
        descs[p] = d
        files = chain(p)
        for f in files:
            rel = os.path.relpath(f, ROOT)
            bad = plain_assignments(f)
            check("%s: %s: plain assignments" % (p, rel), not bad, bad)
            extra = [k for k in keys_of(f) if k not in vocab]
            check("%s: %s: only keys board/common/printer.conf declares"
                  % (p, rel), not extra, extra)
        check("%s: the chain starts at board/common" % p,
              files[0] == root, files)
        check("%s: KILN_PRINTER is the folder's name" % p,
              d["KILN_PRINTER"] == p, d["KILN_PRINTER"])
        for k, v in d.items():
            if k.startswith("KILN_HAS_"):
                check("%s: %s is yes or no" % (p, k),
                      v in ("yes", "no"), v)
        check("%s: a codename and a name" % p,
              d["KILN_CODENAME"] and d["KILN_NAME"])
        codenames.setdefault(d["KILN_CODENAME"], []).append(p)
        vdir = os.path.join(BOARD, p, "variants")
        have = sorted(f[:-5] for f in os.listdir(vdir)
                      if f.endswith(".conf")) \
            if os.path.isdir(vdir) else []
        check("%s: KILN_VARIANTS lists the files in variants/" % p,
              sorted(d["KILN_VARIANTS"].split()) == have,
              (d["KILN_VARIANTS"], have))
        for v in have:
            vd, err = merged(p + "/" + v)
            vf = os.path.join(vdir, v + ".conf")
            check("%s/%s: merges, with %s as its parent" % (p, v, p),
                  vd is not None and chain(p + "/" + v)[-2]
                  == os.path.join(BOARD, p, "printer.conf"),
                  err)
            if vd is None:
                continue
            extra = [k for k in keys_of(vf) if k not in vocab]
            check("%s/%s: only declared keys, plain assignments" % (p, v),
                  not extra and not plain_assignments(vf),
                  extra + plain_assignments(vf))
            check("%s/%s: the printer's id" % (p, v), vd["KILN_PRINTER"] == p)
            codenames.setdefault(vd["KILN_CODENAME"], []).append(p + "/" + v)
            descs[p + "/" + v] = vd

        # folders and files
        cfg = defconfig(p)
        check("%s: buildroot/configs/%s_defconfig" % (p, p), cfg is not None)
        if cfg is not None:
            check("%s: the defconfig picks it" % p,
                  cfg.get("BR2_KILN_PRINTER_" + p.upper()) == "y")
            check("%s: hostname %s" % (p, p),
                  cfg.get("BR2_TARGET_GENERIC_HOSTNAME") == p)
            ext = "$(BR2_EXTERNAL_AD5X_PATH)"
            check("%s: patch folders shared, then %s" % (p, p),
                  cfg.get("BR2_GLOBAL_PATCH_DIR", "").split() ==
                  ["%s/patches/shared" % ext, "%s/patches/%s" % (ext, p)])
            check("%s: post-build scripts board/common's, then board/%s's"
                  % (p, p),
                  cfg.get("BR2_ROOTFS_POST_BUILD_SCRIPT", "").split() ==
                  ["%s/board/common/post-build.sh" % ext,
                   "%s/board/%s/post-build.sh" % (ext, p)],
                  cfg.get("BR2_ROOTFS_POST_BUILD_SCRIPT"))
            check("%s: its own post-image script" % p,
                  cfg.get("BR2_ROOTFS_POST_IMAGE_SCRIPT") ==
                  "%s/board/%s/post-image.sh" % (ext, p))
        if p != BASE_PRINTER:
            check("%s: board/%s/defconfig.fragment" % (p, p),
                  os.path.exists(os.path.join(BOARD, p, "defconfig.fragment")))
        for rel in ("buildroot/board/%s/post-build.sh" % p,
                    "buildroot/board/%s/post-image.sh" % p,
                    "buildroot/patches/%s" % p,
                    "klipper/%s" % p,
                    "docs/%s" % p):
            check("%s: %s" % (p, rel), os.path.exists(os.path.join(ROOT, rel)))
        sf = os.path.join(BOARD, p, "stock-files.txt")
        check("%s: board/%s/stock-files.txt (docs/stock-files.md)" % (p, p),
              os.path.exists(sf))
        if os.path.exists(sf):
            with open(sf) as fh:
                bad = lint_stock_files(fh.read())
            check("%s: stock-files.txt in its format" % p, not bad, bad)
        # KILN_DT_COMPATIBLE: the first string of each of its kernels'
        # trees, the 6.6 one first; nothing else
        dtl = d["KILN_DT_COMPATIBLE"].split()
        dtc = dt_compatible(p)
        check("%s: KILN_DT_COMPATIBLE starts with kernel-ingenic66/%s.dts's "
              "compatible %s" % (p, p, dtc),
              dtl[:1] == [dtc], dtl)
        trees = {"kernel-ingenic66/%s.dts" % p: dtc}
        trees.update(mainline_dt_compatibles(p))
        for t, c in sorted(trees.items()):
            check("%s: %s's compatible %s is in KILN_DT_COMPATIBLE"
                  % (p, t, c), c in dtl, dtl)
        check("%s: KILN_DT_COMPATIBLE names its trees only, once each" % p,
              len(set(dtl)) == len(dtl)
              and set(dtl) <= set(trees.values()), (dtl, trees))
        check("%s: KILN_DT_COMPATIBLE strings are vendor,model" % p,
              dtl and all(re.match(r'^[a-z0-9-]+,[A-Za-z0-9._+-]+$', x)
                          for x in dtl), dtl)
        toml = os.path.join(BOARD, p, "device.toml")
        if os.path.exists(toml):
            try:
                import tomllib
            except ImportError:
                print("skip %s: device.toml (no tomllib)" % p)
            else:
                with open(toml, "rb") as f:
                    t = tomllib.load(f)
                check("%s: device.toml id and dt_compatible" % p,
                      t["device"]["id"] == p and
                      t["device"]["dt_compatible"][0]
                      == d["KILN_DT_COMPATIBLE"].split()[0],
                      t["device"])

    # Each board string names one printer (a variant has its printer's);
    # KILN_DT_KNOWN is printer-desc.sh's, set by no description
    owner = {}
    for p in descs:
        if "/" not in p:
            for x in descs[p]["KILN_DT_COMPATIBLE"].split():
                owner.setdefault(x, []).append(p)
    check("KILN_DT_COMPATIBLE: each string one printer's",
          all(len(v) == 1 for v in owner.values()), owner)
    for n, d in sorted(descs.items()):
        check("%s: KILN_DT_KNOWN is every printer's strings" % n,
              d["KILN_DT_KNOWN"].split() == sorted(owner), d["KILN_DT_KNOWN"])
    setters = []
    for r, _, fs in os.walk(BOARD):
        for fn in fs:
            f = os.path.join(r, fn)
            if fn.endswith(".conf") and f != root and \
                    "KILN_DT_KNOWN" in keys_of(f):
                setters.append(os.path.relpath(f, ROOT))
    check("KILN_DT_KNOWN: set by no description", not setters, setters)
    for c, who in sorted(codenames.items()):
        check("codename %s: one printer or variant" % c, len(who) == 1, who)
    for _name, d in sorted(descs.items()):
        fam = printer_sh_family(d["KILN_CODENAME"])
        check("lib/printer.sh: codename %s is %s"
              % (d["KILN_CODENAME"], d["KILN_PRINTER"]),
              fam == d["KILN_PRINTER"], fam)
    check("lib/printer.sh: no codename is ad5x (images before the codename)",
          printer_sh_family("") == "ad5x")

    # kiln-model: the codenames of the printer with MODEL_DETECTION
    km = os.path.join(BOARD, "creator5", "kiln-model", "kiln-model")
    with open(km) as f:
        m = re.search(r'model_name\(\) \{\s*case "\$1" in\s*([^)]*)\)',
                      f.read())
    known = sorted(x.strip() for x in m.group(1).split("|")) if m else None
    want = sorted(d["KILN_CODENAME"] for n, d in descs.items()
                  if d["KILN_HAS_MODEL_DETECTION"] == "yes")
    check("kiln-model: the model names are the description's codenames",
          known == want, (known, want))
    # its extras are capabilities (the unit description it binds sets
    # KILN_HAS_<EXTRA>), each one a variant of that printer can have
    with open(km) as f:
        m = re.search(r'^EXTRAS="([^"]*)"', f.read(), re.M)
    extras = m.group(1).split() if m else []
    check("kiln-model: its extras are declared capabilities",
          extras and all("KILN_HAS_" + e.upper() in vocab for e in extras),
          extras)
    for n, d in sorted(descs.items()):
        if "/" in n and d["KILN_HAS_MODEL_DETECTION"] == "yes":
            check("%s: a variant has some of kiln-model's extras" % n,
                  any(d["KILN_HAS_" + e.upper()] == "yes" for e in extras))

    k = kiln_os_consts()
    check("kiln_os: AD5X_CODENAME is the AD5X's",
          k.get("AD5X_CODENAME") == descs.get("ad5x", {}).get("KILN_CODENAME"))
    every = set(descs[ids[0]]["KILN_FEATURES_ALL"].split())
    check("kiln_os: every printer's features are in FEATURES",
          every <= set(k.get("FEATURES", ())),
          every - set(k.get("FEATURES", ())))
    caps = k.get("FEATURE_CAPABILITIES")
    if caps is not None:
        check("kiln_os: FEATURE_CAPABILITIES names declared capabilities",
              all("KILN_HAS_" + c in vocab for c in caps.values()), caps)
        check("kiln_os: no feature is both everyone's and a capability's",
              not every & set(caps))
    # case $KILN_PRINTER arms name printers (lib/printer.sh's ids), never a
    # codename: Creator5Pro is the creator5 family there
    arms = []
    dirs = [os.path.join(ROOT, "buildroot", "package", "ad5x-system"), BOARD]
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
                for m in re.finditer(r'case "?\$\{?KILN_PRINTER\}?"? in\n'
                                     r'(.*?)\besac\b', text, re.S):
                    for line in m.group(1).splitlines():
                        a = re.match(r'^\s*([^()#\s][^()#]*?)\)', line)
                        if a:
                            for alt in a.group(1).split("|"):
                                arms.append((os.path.relpath(path, ROOT),
                                             alt.strip()))
    bad = [a for a in arms if a[1] not in ids and a[1] != "*"]
    check("case $KILN_PRINTER arms name declared printers only (%d arms)"
          % len(arms), arms and not bad, bad)
    # tools/tests.list: every test in tools/ is there, for declared printers
    listed = {}
    with open(os.path.join(ROOT, "tools", "tests.list")) as f:
        for line in f:
            w = line.split("--")[0].split()
            if w and not w[0].startswith("#"):
                listed[w[0]] = w[1:]
    tests = sorted(f for f in os.listdir(os.path.join(ROOT, "tools"))
                   if f.startswith("test_")
                   and os.path.isfile(os.path.join(ROOT, "tools", f))
                   and f.endswith((".py", ".sh")))
    check("tools/tests.list lists every tools/test_* (tools/test_printer.sh)",
          all(t in listed for t in tests if t != "test_printer.sh"),
          [t for t in tests if t not in listed and t != "test_printer.sh"])
    check("tools/tests.list: each test for all or declared printers",
          all(ps and all(p == "all" or p in ids for p in ps)
              for ps in listed.values()),
          {t: ps for t, ps in listed.items()
           if not ps or any(p != "all" and p not in ids for p in ps)})
    with open(os.path.join(ROOT, ".gitignore")) as f:
        ignored = f.read().split()
    check(".gitignore: stock/ (tools/extract-stock-files.sh: Flashforge's"
          " files stay local)", "/stock/" in ignored)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
