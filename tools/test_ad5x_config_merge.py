#!/usr/bin/env python3
"""The AD5X's Klipper config, merged as Klipper merges it, side by side
with a base commit (default: HEAD): what moving macros between the files
(into klipper/common/, shared with the Creator 5) must not change.

From /usr/share/ad5x/config/ad5x.cfg, every [include] is read in place
(Klipper's configfile: a glob relative to the including file, files in
sorted order, the include's own line dropped). Installed paths are
mapped back to their sources by klipper.mk's install lines at that
commit; the printer's macros/*.cfg are the templates (klipper/macros/);
a path that matches nothing (plugins-active.cfg, nozzle.cfg) is skipped,
as Klipper skips a glob with no match. Both merged configs are parsed as
Klipper parses them (RawConfigParser, strict=False, ';' and '#' inline
comments) and compared: the same sections with the same options and
values, so every macro renders the same. Section order may change only
for the moved sections (gcode_macro order doesn't change what runs; a
section defined twice is reported).

usage: python3 tools/test_ad5x_config_merge.py [BASE]
"""
import configparser
import difflib
import fnmatch
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
START = "/usr/share/ad5x/config/ad5x.cfg"
USER_MACROS = "/home/klipper/printer_data/config/macros/"
fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


class Tree:
    """The repository's files: at a commit (rev) or as they are (None)"""
    def __init__(self, rev):
        self.rev = rev
        if rev is None:
            self.files = None
        else:
            out = subprocess.run(["git", "-C", ROOT, "ls-tree", "-r",
                                  "--name-only", rev, "klipper",
                                  "buildroot/package/klipper"],
                                 capture_output=True, text=True, check=True)
            self.files = out.stdout.split()

    def read(self, rel):
        if self.rev is None:
            with open(os.path.join(ROOT, rel)) as f:
                return f.read()
        return subprocess.run(["git", "-C", ROOT, "show",
                               "%s:%s" % (self.rev, rel)],
                              capture_output=True, text=True,
                              check=True).stdout

    def glob(self, pattern):
        if self.rev is None:
            return sorted(os.path.relpath(p, ROOT) for p in
                          glob.glob(os.path.join(ROOT, pattern)))
        return sorted(f for f in self.files if fnmatch.fnmatch(f, pattern))

    def installed(self):
        """klipper.mk: installed path -> source, the 0644 files from
        $(KLIPPER_AD5X)"""
        mk = self.read("buildroot/package/klipper/klipper.mk")
        mk = mk.replace("\\\n", " ")
        m = {}
        for src, dst in re.findall(
                r"\$\(INSTALL\) -D -m 0644 \$\(KLIPPER_AD5X\)/(\S+)\s+"
                r"\$\(TARGET_DIR\)(/\S+)", mk):
            m[dst] = "klipper/" + src
        return m


def expand(tree, installed, path, seen):
    """path's text with its includes read in place, as Klipper does"""
    if path.startswith(USER_MACROS):
        src = "klipper/macros/" + path[len(USER_MACROS):]
    else:
        src = installed.get(path)
    if src is None:
        raise KeyError(path)
    if path in seen:
        raise RuntimeError("include loop at " + path)
    out = []
    for line in tree.read(src).splitlines(keepends=True):
        m = re.match(r"\[include\s+(\S.*?)\s*\]\s*$", line)
        if not m:
            out.append(line)
            continue
        pat = m.group(1)
        if not pat.startswith("/"):
            pat = os.path.join(os.path.dirname(path), pat)
        names = sorted(p for p in set(installed) | user_macros(tree)
                       if fnmatch.fnmatch(p, pat))
        for p in names:
            out.append("\n" + expand(tree, installed, p, seen | {path})
                       + "\n")
    return "".join(out)


def user_macros(tree):
    return {USER_MACROS + os.path.basename(p)
            for p in tree.glob("klipper/macros/*.cfg")}


def merged(tree):
    text = expand(tree, tree.installed(), START, frozenset())
    cfg = configparser.RawConfigParser(strict=False,
                                       inline_comment_prefixes=(';', '#'))
    cfg.read_string(text)
    heads = re.findall(r"^\[([^\]]+)\]", text, re.M)
    dup = sorted({h for h in heads if heads.count(h) > 1
                  and not h.startswith("include")})
    return cfg, dup


old, old_dup = merged(Tree(BASE))
new, new_dup = merged(Tree(None))
osecs, nsecs = old.sections(), new.sections()
check("AD5X config at %s: %d sections" % (BASE, len(osecs)),
      len(osecs) > 100, osecs[:5])
check("the same sections", set(osecs) == set(nsecs),
      "only before: %s\nonly now: %s"
      % (sorted(set(osecs) - set(nsecs)), sorted(set(nsecs) - set(osecs))))
diff = [s for s in osecs if s in nsecs
        and dict(old.items(s)) != dict(new.items(s))]
check("every section's options and values the same", not diff,
      "\n".join("%s:\n  %s\n  %s" % (s, dict(old.items(s)),
                                     dict(new.items(s))) for s in diff))
# Sections whose place changed: those outside the longest run both
# orders share. Only macros may move (the order of the other sections is
# the order Klipper loads its objects in).
order_old = [x for x in osecs if x in nsecs]
order_new = [x for x in nsecs if x in osecs]
kept = set()
for blk in difflib.SequenceMatcher(None, order_old, order_new,
                                   autojunk=False).get_matching_blocks():
    kept.update(order_old[blk.a:blk.a + blk.size])
moved = [x for x in order_new if x not in kept]
check("only gcode_macro sections in a new place",
      all(x.startswith("gcode_macro ") for x in moved), moved)
check("sections defined twice: as before", old_dup == new_dup,
      (old_dup, new_dup))
if moved:
    print("info in a new place: " + ", ".join(moved))
print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
