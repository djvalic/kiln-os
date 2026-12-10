#!/usr/bin/env python3
"""Lint ratchet: fail only on findings that are new against the baseline.

usage: lint_baseline.py [--update] [--report] [--all-levels]

Runs ruff (ruff.toml; tracked .py files and the Python programs without
.py), shellcheck (.shellcheckrc; every tracked script whose first line is
#!/bin/sh or a bash one) and two small checks of our own over the
tracked files, and counts the findings per tool, rule and
file. tools/lint-baseline.json holds the counts of today's code. A count
above its baseline (or a rule and file not in it) fails; a count below it
is reported, and --update writes the lower numbers back, so the baseline
only ever goes down.

  --update      write tools/lint-baseline.json from this run
  --report      print Markdown tables (per rule, per folder) and exit 0
  --all-levels  shellcheck info and style findings too (report only; the
                baseline counts warnings and errors)

Frozen copies under tools/test_*/ (old versions of files that tests run
side by side with today's) are left out: they stay byte-identical.

Our own checks:
  WS001  trailing whitespace (not in patch files or recovery-ui/i18n,
         where it is data)
  WS002  no newline at the end of the file
  JM001  a public gcode_macro (no leading _) without description:
  JM002  a gcode_macro whose gcode: template does not compile (Jinja2,
         Klipper's delimiters); skipped when jinja2 is not installed

Tools: RUFF and SHELLCHECK (environment) or ruff and shellcheck on PATH.
Their versions are in the baseline; a different version is reported,
as its counts may differ. Nothing here changes a file except --update.
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = os.path.join(REPO, "tools", "lint-baseline.json")
SHEBANG_RE = re.compile(rb"^#!\s*(/bin/sh|/bin/bash|/usr/bin/env bash)\b")
NO_WS_CHECK = (".patch", ".diff", ".png", ".jpg", ".gz", ".bin", ".hex",
               ".mid", ".raw", ".ico", ".woff2", ".ttf", ".dict")
NO_WS_PATHS = ("recovery-ui/i18n/", "buildroot/package/kiln-rust-bin/files/")
# tools/test_*/: frozen copies of old files (printer.sh.ca24253, ...) that
# side-by-side tests compare against, kept byte-identical: not linted
FROZEN = re.compile(r"^tools/test_[^/]+/")
MACRO_FILES = re.compile(r"^klipper/(.*\.cfg|plugins/[^/]+/plugin\.cfg)$|"
                         r"^tools/plugin-template/.*\.cfg$")


def tracked():
    out = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], check=True,
                         stdout=subprocess.PIPE).stdout
    return [p for p in out.decode().split("\0")
            if p and os.path.isfile(os.path.join(REPO, p))
            and not FROZEN.match(p)]


def tool(name):
    path = os.environ.get(name.upper()) or shutil.which(name)
    if not path:
        sys.exit("lint_baseline: %s not found (set %s or put it on PATH)"
                 % (name, name.upper()))
    return path


def version(path):
    out = subprocess.run([path, "--version"], check=True,
                         stdout=subprocess.PIPE, text=True).stdout
    m = re.search(r"(\d+\.\d+\.\d+)", out)
    return m.group(1) if m else out.strip()


def run_ruff(path, files, found):
    # Tracked files only: a stray script in the worktree is not a finding.
    # Programs in the image without .py (ad5x-sound, ...) are Python too.
    py = [p for p in files if p.endswith(".py") or (
        "." not in os.path.basename(p) and first_line(p).startswith(
            b"#!/usr/bin/env python3"))]
    res = subprocess.run([path, "check", "--output-format", "json",
                          "--exit-zero", "--force-exclude"] + py, cwd=REPO,
                         check=True, stdout=subprocess.PIPE, text=True)
    for f in json.loads(res.stdout):
        rel = os.path.relpath(f["filename"], REPO)
        found[("ruff", f["code"] or "syntax", rel)] += 1


def first_line(p):
    with open(os.path.join(REPO, p), "rb") as f:
        return f.readline(200)


def shell_files(files):
    """Scripts with a sh or bash first line, and the sourced .sh libraries
    without one (lib/*.sh: checked as sh)"""
    scripts, libs = [], []
    for p in files:
        if p.endswith((".patch", ".md")):
            continue
        line = first_line(p)
        if SHEBANG_RE.match(line):
            scripts.append(p)
        elif p.endswith(".sh") and not line.startswith(b"#!"):
            libs.append(p)
    return scripts, libs


def run_shellcheck(path, files, found, all_levels):
    level = "style" if all_levels else "warning"
    scripts, libs = shell_files(files)
    for args, names in (([], scripts), (["-s", "sh"], libs)):
        for i in range(0, len(names), 50):
            run_shellcheck_batch(path, args + ["-S", level],
                                 names[i:i + 50], found, all_levels)


def run_shellcheck_batch(path, args, names, found, all_levels):
    # check=False: shellcheck exits 1 when it has findings
    res = subprocess.run([path, "-f", "json1"] + args + names, cwd=REPO,
                         check=False, stdout=subprocess.PIPE, text=True)
    for c in json.loads(res.stdout)["comments"]:
        key = "SC%d" % c["code"]
        if all_levels:
            key += ":" + c["level"]
        found[("shellcheck", key, c["file"])] += 1


def run_own(files, found):
    try:
        import jinja2
        env = jinja2.Environment("{%", "%}", "{", "}")
    except ImportError:
        env = None
    for p in files:
        if p.endswith(NO_WS_CHECK) or p.startswith(NO_WS_PATHS):
            continue
        with open(os.path.join(REPO, p), "rb") as f:
            data = f.read()
        if b"\0" in data[:8192]:
            continue
        if data and not data.endswith(b"\n"):
            found[("own", "WS002", p)] += 1
        for line in data.split(b"\n"):
            if line.rstrip(b"\r") != line.rstrip(b"\r").rstrip(b" \t"):
                found[("own", "WS001", p)] += 1
        if MACRO_FILES.match(p):
            check_macros(p, data.decode("utf-8", "replace"), env, found)


def check_macros(p, text, env, found):
    for sec in re.split(r"^(?=\[)", text, flags=re.M):
        m = re.match(r"\[gcode_macro ([^\]\s]+)\]", sec)
        if not m:
            continue
        if not m.group(1).startswith("_") and not re.search(
                r"^description\s*:", sec, re.M):
            found[("own", "JM001", p)] += 1
        g = re.search(r"^gcode\s*:[^\n]*\n((?:[ \t][^\n]*\n|\n)*)", sec, re.M)
        if env is not None and g:
            # Klipper's config reader drops whole-line # and ; comments
            body = "\n".join(line.strip() for line in g.group(1).split("\n")
                             if not line.strip().startswith(("#", ";")))
            try:
                env.from_string(body)
            except Exception:
                found[("own", "JM002", p)] += 1


def folder(path):
    parts = path.split("/")
    if parts[0] in ("klipper", "tools", "moonraker") and len(parts) > 2:
        return "/".join(parts[:2]) + "/"
    if parts[0] == "buildroot" and len(parts) > 3:
        return "/".join(parts[:3]) + "/"
    return parts[0] + ("/" if len(parts) > 1 else "")


def report(found, versions):
    print("Tools: " + ", ".join("%s %s" % kv
                                for kv in sorted(versions.items())))
    for name in sorted({k[0] for k in found}):
        rules = collections.Counter()
        dirs = collections.Counter()
        for (t, code, path), n in found.items():
            if t == name:
                rules[code] += n
                dirs[folder(path)] += n
        print("\n### %s: %d findings\n" % (name, sum(rules.values())))
        print("| Rule | Count |\n|---|---:|")
        for code, n in sorted(rules.items(), key=lambda kv: (-kv[1], kv[0])):
            print("| %s | %d |" % (code, n))
        print("\n| Folder | Count |\n|---|---:|")
        for d, n in sorted(dirs.items(), key=lambda kv: (-kv[1], kv[0])):
            print("| %s | %d |" % (d, n))


def main(argv):
    update = "--update" in argv
    all_levels = "--all-levels" in argv
    files = tracked()
    ruff, shellcheck = tool("ruff"), tool("shellcheck")
    versions = {"ruff": version(ruff), "shellcheck": version(shellcheck)}
    found = collections.Counter()
    run_ruff(ruff, files, found)
    run_shellcheck(shellcheck, files, found, all_levels)
    run_own(files, found)
    if "--report" in argv:
        report(found, versions)
        return 0
    if all_levels:
        sys.exit("lint_baseline: --all-levels is for --report only")
    counts = {"%s:%s:%s" % k: n for k, n in sorted(found.items())}
    if update:
        with open(BASELINE, "w") as f:
            json.dump({"tools": versions, "counts": counts}, f, indent=1,
                      sort_keys=True)
            f.write("\n")
        print("lint_baseline: wrote %d entries, %d findings"
              % (len(counts), sum(counts.values())))
        return 0
    with open(BASELINE) as f:
        base = json.load(f)
    for name, v in versions.items():
        if base["tools"].get(name) != v:
            print("lint_baseline: note: %s %s, the baseline was made with %s"
                  % (name, v, base["tools"].get(name)))
    old = base["counts"]
    worse = [(k, old.get(k, 0), n) for k, n in counts.items()
             if n > old.get(k, 0)]
    better = [(k, n, counts.get(k, 0)) for k, n in old.items()
              if counts.get(k, 0) < n]
    for k, was, now in worse:
        print("NEW  %s: %d (baseline %d)" % (k, now, was))
    if better:
        print("lint_baseline: %d counts went down; run with --update to "
              "keep them down" % len(better))
    print("lint_baseline: %d findings, baseline %d, %d new"
          % (sum(counts.values()), sum(old.values()),
             sum(now - was for _, was, now in worse)))
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
