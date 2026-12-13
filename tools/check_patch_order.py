#!/usr/bin/env python3
"""Check that the per-printer patch folders keep the series' number order.

usage: check_patch_order.py [-v]
       check_patch_order.py --apply SERIES SOURCE [--printer ad5x]

Every patch series is split into shared/ and a folder per printer
(buildroot/patches/README.md). A build applies shared/ first, then the
printer's folder; read in number order the series is the order it was
written in. Both orders give the same tree only while the numbers stay
consistent across the folders, except in the series of FOLDER_ORDER_ONLY:
there a printer's patches were regenerated on top of every shared patch
when the series was split, so they apply in folder order only (the order
Buildroot uses) and --apply checks that one. Without sources this checks,
for every series (buildroot/patches/<folder>/<package>,
kernel-ingenic66/patches, kernel-mainline/patches, klipper/mcu-patches):

  - every file is NNNN-name.patch (a README.md is allowed);
  - a number is used once across all folders, except the two-file forms:
    NNNN-name.patch in shared/ with NNNN-name-<printer>-part.patch in that
    printer's folder, and NNNN-name-strings.patch in shared/ for the
    NNNN-name.patch of a printer (or on its own);
  - klipper/mcu-patches has no such pairs at all: tools/build_mcu.sh
    git am's both folders sorted by file name, and the commit chain (the
    firmware version) must stay the one the flat folder gave;
  - no patch sits directly in a split folder (kernel-ingenic66/patches,
    kernel-mainline/patches, klipper/mcu-patches, buildroot/patches and
    its shared/ and printer folders): the builds apply shared/ and the
    printer's folder only, so such a patch would be left out without a
    word (a branch from before the split adding one, PR #119's dwc2 fix).

-v also lists the files a printer's patch changes that a shared patch
with a higher number changes too: there the two orders apply hunks to
the same file in a different order, which --apply checks.

--apply SERIES SOURCE applies the series to SOURCE (a directory, or a
.tar, .tar.gz, .tar.xz... with one top folder) twice, in folder order and
in number order (shared/ first at an equal number), with patch -p1, and
compares the two trees. SERIES is a name as the check prints it (e.g.
helixscreen, kernel-mainline, mcu-patches). Patches are applied as
Buildroot's apply-patches.sh does. Exit status: 0 good, 1 a finding (a
patch that doesn't apply in one of the orders, or trees that differ),
2 usage.
"""
import argparse
import collections
import filecmp
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

# Series whose printer patches apply after ALL of shared/ only: split by
# rebasing the printer patches onto the whole shared series (helixscreen:
# ad5x/0001 has context from shared/0005)
FOLDER_ORDER_ONLY = {"helixscreen"}

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = re.compile(r"^(\d{4})-.+\.patch$")


def series():
    """{name: {folder: dir}} for every series in the tree."""
    out = {}
    top = os.path.join(REPO, "buildroot/patches")
    for folder in sorted(os.listdir(top)):
        fdir = os.path.join(top, folder)
        if not os.path.isdir(fdir):
            continue
        for pkg in sorted(os.listdir(fdir)):
            if os.path.isdir(os.path.join(fdir, pkg)):
                out.setdefault(pkg, {})[folder] = os.path.join(fdir, pkg)
    for name, path in (("kernel-ingenic66", "kernel-ingenic66/patches"),
                       ("kernel-mainline", "kernel-mainline/patches"),
                       ("mcu-patches", "klipper/mcu-patches")):
        top = os.path.join(REPO, path)
        out[name] = {f: os.path.join(top, f) for f in sorted(os.listdir(top))
                     if os.path.isdir(os.path.join(top, f))}
    return out


# The split folders (series() above): patches go in their subfolders
SPLIT_TOPS = ("kernel-ingenic66/patches", "kernel-mainline/patches",
              "klipper/mcu-patches", "buildroot/patches")


def stray(repo=REPO):
    """Patch files directly in a split folder, where no build applies
    them: [(path from the repository, why)]"""
    tops = [os.path.join(repo, t) for t in SPLIT_TOPS]
    br = os.path.join(repo, "buildroot/patches")
    if os.path.isdir(br):
        # buildroot/patches/<folder>/: Buildroot reads <package>/ there
        tops += [os.path.join(br, f) for f in sorted(os.listdir(br))
                 if os.path.isdir(os.path.join(br, f))]
    out = []
    for top in tops:
        if not os.path.isdir(top):
            continue
        for f in sorted(os.listdir(top)):
            path = os.path.join(top, f)
            if f.endswith(".patch") and not os.path.isdir(path):
                out.append((os.path.relpath(path, repo),
                            "not in shared/ or a printer's folder: "
                            "no build applies it"))
    return out


def patches(folders, printer):
    """(number, folder, path) of shared/ and the printer's, in number order."""
    out = []
    for folder in dict.fromkeys(("shared", printer)):
        d = folders.get(folder)
        for f in sorted(os.listdir(d)) if d else ():
            m = NAME.match(f)
            if m:
                out.append((int(m.group(1)), folder != "shared",
                            os.path.join(d, f)))
    return sorted(out)


def check(name, folders):
    errors = []
    by_number = collections.defaultdict(list)
    for folder, d in folders.items():
        for f in sorted(os.listdir(d)):
            # README.md, and Buildroot's download hashes for the package
            # (<package>.hash: a global patch folder may hold them)
            if f in ("README.md", f"{name}.hash"):
                continue
            m = NAME.match(f)
            if not m:
                errors.append(f"{folder}/{f}: not NNNN-name.patch")
                continue
            by_number[m.group(1)].append((folder, f[:-len(".patch")]))
    for number, files in sorted(by_number.items()):
        if len(files) == 1:
            continue
        if name == "mcu-patches":
            errors.append(f"{number}: {len(files)} files; build_mcu.sh "
                          "needs one per number")
            continue
        stems, mains = set(), []
        for folder, stem in files:
            if folder != "shared" and stem.endswith(f"-{folder}-part"):
                stems.add(stem[:-len(f"-{folder}-part")])
            elif folder == "shared" and stem.endswith("-strings"):
                stems.add(stem[:-len("-strings")])
            else:
                stems.add(stem)
                mains.append(folder)
        parts = [fo for fo, st in files
                 if fo != "shared" and st.endswith(f"-{fo}-part")]
        if len(stems) != 1 or len(mains) > 1 or (parts
                                                 and mains != ["shared"]):
            errors.append(f"{number}: used by " + ", ".join(
                f"{fo}/{st}.patch" for fo, st in files))
    return errors


def touched(path):
    files = set()
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("+++ ") or line.startswith("--- "):
                p = line[4:].split("\t")[0].strip()
                if p != "/dev/null":
                    files.add(p.split("/", 1)[1] if "/" in p else p)
    return files


def overlaps(folders, printer):
    """(printer patch, shared patch, file): a later shared patch on the same
    file."""
    out = []
    ps = patches(folders, printer)
    for n, own, path in ps:
        if not own:
            continue
        mine = touched(path)
        for n2, own2, path2 in ps:
            if not own2 and n2 > n:
                for f in sorted(mine & touched(path2)):
                    out.append((os.path.basename(path), os.path.basename(path2),
                                f))
    return out


def unpack(source, dest):
    if os.path.isdir(source):
        shutil.copytree(source, dest, symlinks=True,
                        ignore=shutil.ignore_patterns(".git"))
        return
    with tarfile.open(source) as t:
        tops = {m.name.split("/", 1)[0] for m in t.getmembers()}
        t.extractall(dest + ".x", filter="tar")
    inner = dest + ".x/" + tops.pop() if len(tops) == 1 else dest + ".x"
    os.rename(inner, dest)


def apply(order, source, dest):
    """Apply as Buildroot's apply-patches.sh does; None, or why it failed."""
    unpack(source, dest)
    for path in order:
        with open(path, "rb") as f:
            r = subprocess.run(["patch", "-g0", "-p1", "-E",
                                "--no-backup-if-mismatch",
                                "-t", "-N", "-s", "-d", dest], stdin=f,
                               capture_output=True, check=False)
        if r.returncode:
            why = (r.stdout + r.stderr).decode().strip()
            return f"{os.path.basename(path)} doesn't apply: {why}"
    return None


def differ(a, b, rel=""):
    c = filecmp.dircmp(os.path.join(a, rel), os.path.join(b, rel))
    out = [os.path.join(rel, f)
           for f in c.left_only + c.right_only + c.funny_files]
    out += [os.path.join(rel, f) for f in c.common_files
            if not filecmp.cmp(os.path.join(a, rel, f), os.path.join(b, rel, f),
                               shallow=False)]
    for d in c.common_dirs:
        out += differ(a, b, os.path.join(rel, d))
    return out


def main():
    ap = argparse.ArgumentParser(usage=__doc__.split("\n\n")[1])
    ap.add_argument("-v", action="store_true")
    ap.add_argument("--apply", nargs=2, metavar=("SERIES", "SOURCE"))
    ap.add_argument("--printer", default="ad5x")
    args = ap.parse_args()
    all_series = series()

    if args.apply:
        name, source = args.apply
        if name not in all_series:
            sys.exit(f"unknown series {name}: " + ", ".join(sorted(all_series)))
        ps = patches(all_series[name], args.printer)
        folder_order = [p for _, own, p in sorted(ps, key=lambda x: x[1])]
        number_order = [p for _, _, p in ps]
        with tempfile.TemporaryDirectory() as tmp:
            if name in FOLDER_ORDER_ONLY:
                e = apply(folder_order, source, os.path.join(tmp, "folders"))
                print(f"{name} ({args.printer}): {len(ps)} patches, "
                      + (f"folder order: {e}" if e else
                         "apply in folder order (number order "
                         "not expected for this series)"))
                return 1 if e else 0
            failed = [f"{name} in {o} order: {e}" for o, e in (
                ("folder",
                 apply(folder_order, source, os.path.join(tmp, "folders"))),
                ("number",
                 apply(number_order, source, os.path.join(tmp, "numbers"))))
                if e]
            if failed:
                print("\n".join(failed))
                return 1
            diff = differ(os.path.join(tmp, "folders"),
                          os.path.join(tmp, "numbers"))
        for f in diff:
            print(f"{name}: {f} differs between folder and number order")
        print(f"{name} ({args.printer}): {len(ps)} patches, "
              + ("same tree in both orders" if not diff
                 else f"{len(diff)} files differ"))
        return 1 if diff else 0

    bad = 0
    for path, why in stray():
        print(f"{path}: {why}")
        bad += 1
    for name, folders in sorted(all_series.items()):
        errors = check(name, folders)
        for e in errors:
            print(f"{name}: {e}")
        bad += len(errors)
        printers = [f for f in folders if f != "shared"] or ["shared"]
        for printer in printers:
            ov = overlaps(folders, printer)
            if ov and args.v:
                for mine, later, f in ov:
                    print(f"{name} ({printer}): {mine} and later {later} "
                          f"both change {f}")
            n = len(patches(folders, printer))
            print(f"{name} ({printer}): {n} patches"
                  + (f", {len(ov)} file overlaps out of number order "
                     "(--apply checks them)" if ov else ""))
    print("check_patch_order: " + ("OK" if not bad else f"{bad} findings"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
