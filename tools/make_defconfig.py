#!/usr/bin/env python3
"""Make a printer's defconfig from its platform, the common base and a
fragment of what is its own.

usage: tools/make_defconfig.py [--check] [PRINTER...]

buildroot/board/PRINTER/defconfig.fragment holds only what PRINTER's image
does on top of what it starts from, which its header names:
  "# platform: NAME"  platform/NAME/platform.defconfig first: the CPU
                      family's lines (docs/devices.md, "Platforms");
  "# base: common"    then board/common/common.defconfig: what every
                      printer's main image has;
  "# base: X_defconfig"  instead of both: another printer's defconfig of
                      the same platform (it brings its platform with it).
A platform without "base: common" is the platform's lines alone (the
AD5X's recovery OS). This writes buildroot/configs/PRINTER_defconfig
("-" in PRINTER as "_": board/ad5x-recovery makes
ad5x_recovery_defconfig): those parts with the fragment on top, so `make
PRINTER_defconfig` works as for any defconfig and none of them can drift.
Without PRINTER, every board that has a fragment. --check writes nothing
and exits 1 when a committed defconfig differs from what it would write
(board/creator5/post-image.sh runs it, tools/test_kiln_device.py too).

The fragment, line by line:
  - the first comment block (up to the first blank line) is the new file's
    header, in place of the base's; its "# platform:" and "# base:" lines
    are left out;
  - "BR2_X=value" replaces the base's BR2_X line where it is; when the
    base has none, it goes after the fragment's previous option, or at
    the end when no option before it was in the base; a blank line
    before it in the fragment comes along;
  - "# BR2_X is not set" turns the base's BR2_X off where it is;
  - comment lines right above an option replace the comment lines right
    above it in the base (to say why it differs); a blank line ends them.

The output is plain text, not run through Buildroot: the parts' order and
comments stay, so `diff configs/ad5x_defconfig configs/PRINTER_defconfig`
shows exactly a fragment based on ad5x_defconfig.
"""
import argparse
import pathlib
import re
import sys

BR = pathlib.Path(__file__).resolve().parent.parent / "buildroot"
OPT = re.compile(r"^(BR2_[A-Za-z0-9_]+)=|^# (BR2_[A-Za-z0-9_]+) is not set$")
BASE = re.compile(r"^#\s*base:\s*(\S+)\s*$")
PLATFORM = re.compile(r"^#\s*platform:\s*(\S+)\s*$")
NAME = re.compile(r"^[a-z][a-z0-9]*$")


def key(line):
    m = OPT.match(line)
    return (m.group(1) or m.group(2)) if m else None


def is_comment(line):
    return line.startswith("#") and key(line) is None


def defconfig_name(printer):
    """board/PRINTER's defconfig: ad5x-recovery -> ad5x_recovery_defconfig"""
    return printer.replace("-", "_") + "_defconfig"


def printer_of(defconfig):
    """the board folder whose fragment makes DEFCONFIG, or None"""
    stem = defconfig[:-len("_defconfig")]
    for name in (stem, stem.replace("_", "-")):
        if (BR / "board" / name / "defconfig.fragment").is_file():
            return name
    return None


def parse_fragment(path):
    """(base, platform, header lines, [(comments, option line, gap)]):
    base is "common", a NAME_defconfig or None; gap is true when a blank
    line comes before the option's comments (or it is the first)."""
    lines = path.read_text().splitlines()
    header, base, platform, i = [], None, None, 0
    while i < len(lines) and is_comment(lines[i]):
        m, mp = BASE.match(lines[i]), PLATFORM.match(lines[i])
        if m:
            base = m.group(1)
        elif mp:
            platform = mp.group(1)
        else:
            header.append(lines[i])
        i += 1
    if base is not None and base != "common" and \
            not base.endswith("_defconfig"):
        sys.exit(f"{path}: base {base!r}: 'common' or a NAME_defconfig")
    if base is not None and base.endswith("_defconfig"):
        if platform is not None:
            sys.exit(f"{path}: 'platform:' and 'base: {base}' together "
                     f"(the base brings its own platform)")
    elif platform is None:
        sys.exit(f"{path}: no '# platform: NAME' line in the header "
                 f"(or '# base: NAME_defconfig')")
    elif not NAME.match(platform):
        sys.exit(f"{path}: platform {platform!r}: lower case letters and "
                 f"digits (platform/NAME/)")
    entries, notes, seen, gap = [], [], set(), True
    for n, line in enumerate(lines[i:], i + 1):
        if not line.strip():
            notes, gap = [], True
        elif is_comment(line):
            notes.append(line)
        elif key(line):
            if key(line) in seen:
                sys.exit(f"{path}:{n}: {key(line)} twice")
            seen.add(key(line))
            entries.append((notes, line, gap))
            notes, gap = [], False
        else:
            sys.exit(f"{path}:{n}: not an option or a comment: {line}")
    return base, platform, header, entries


def body(text):
    """TEXT without its first comment block (the file's header)"""
    lines = text.splitlines()
    start = 0
    while start < len(lines) and is_comment(lines[start]):
        start += 1
    return lines[start:]


def merge(base, header, entries, note):
    """BASE (lines, header taken off) with ENTRIES on top"""
    where = {}
    for n, line in enumerate(base):
        k = key(line)
        if k:
            if k in where:
                sys.exit(f"base defconfig: {k} twice")
            where[k] = n
    # replace in place; an option the base doesn't have goes after the
    # fragment's previous option, or at the end when there is none
    replace, after, anchor = {}, {}, None
    for notes, line, gap in entries:
        if key(line) in where:
            anchor = where[key(line)]
            replace[anchor] = (notes, line)
        else:
            after.setdefault(anchor, []).append((notes, line, gap))
    out = []
    for n, line in enumerate(base):
        if n in replace:
            notes, new = replace[n]
            if notes:
                while out and is_comment(out[-1]):
                    out.pop()
                out.extend(notes)
            out.append(new)
        else:
            out.append(line)
        for notes, new, gap in after.get(n, []):
            if gap:
                out.append("")
            out.extend(notes)
            out.append(new)
    if None in after:
        while out and not out[-1].strip():
            out.pop()
        for k, (notes, line, gap) in enumerate(after[None]):
            if gap or k == 0:
                out.append("")
            out.extend(notes)
            out.append(line)
    return "\n".join(header + note + out) + "\n"


def parts(printer):
    """(base lines, the files they come from, platform) of PRINTER's
    fragment"""
    base, platform, _, _ = parse_fragment(
        BR / "board" / printer / "defconfig.fragment")
    if base is not None and base != "common":
        other = printer_of(base)
        if other is not None:
            text = generate(other)
            platform = platform_of(other)
        else:
            text = (BR / "configs" / base).read_text()
        return body(text), [f"configs/{base}"], platform
    pf = BR / "platform" / platform / "platform.defconfig"
    if not pf.is_file():
        sys.exit(f"board/{printer}/defconfig.fragment: platform "
                 f"{platform!r}: no {pf.relative_to(BR)}")
    lines, files = body(pf.read_text()), [str(pf.relative_to(BR))]
    if base == "common":
        cf = BR / "board" / "common" / "common.defconfig"
        lines += body(cf.read_text())
        files.append(str(cf.relative_to(BR)))
    return lines, files, platform


def platform_of(printer):
    """the platform PRINTER's defconfig is made for (its own fragment's,
    or its base defconfig's); None for a hand-written base"""
    return parts(printer)[2]


def generate(printer):
    frag = BR / "board" / printer / "defconfig.fragment"
    _, _, header, entries = parse_fragment(frag)
    lines, files, _ = parts(printer)
    files.append(f"board/{printer}/defconfig.fragment")
    note = ["#", "# GENERATED by tools/make_defconfig.py from"]
    note += [f"#   {f}" for f in files]
    note += ["# Don't edit this file: edit those, then run "
             "tools/make_defconfig.py."]
    return merge(lines, header, entries, note)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="write nothing; exit 1 when a defconfig is stale")
    ap.add_argument("printers", nargs="*", metavar="PRINTER")
    a = ap.parse_args()
    printers = a.printers or sorted(
        p.parent.name for p in (BR / "board").glob("*/defconfig.fragment"))
    stale = 0
    for printer in printers:
        dst = BR / "configs" / defconfig_name(printer)
        text = generate(printer)
        old = dst.read_text() if dst.exists() else None
        if old == text:
            continue
        if a.check:
            print(f"make_defconfig: {dst.relative_to(BR.parent)} is stale: "
                  f"run tools/make_defconfig.py {printer}", file=sys.stderr)
            stale = 1
        else:
            dst.write_text(text)
            print(f"make_defconfig: wrote {dst.relative_to(BR.parent)}")
    return stale


if __name__ == "__main__":
    sys.exit(main())
