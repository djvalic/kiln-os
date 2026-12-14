# Code standards

How Kiln OS code is written, taken from what the best of the existing code
already does. Each rule names an example in the tree, how consistent the
code is today, and what checks it: **[tool]** (ruff, shellcheck or
`tools/lint_baseline.py`) or **[review]** (a reviewer checks it by hand).

The tools only fail on *new* findings: today's findings are recorded in
`tools/lint-baseline.json` and that count may only go down
([baseline](code-standards-baseline.md)). Existing code is not reformatted
for style. A cleanup happens only when the maintainer asks for it, as one
tool, one folder, one commit, listed in `.git-blame-ignore-revs`. The
stable branch (v1.1.x) gets no style changes, only what a fix needs.

```
python3 tools/lint_baseline.py            # fails on new findings only
python3 tools/lint_baseline.py --report   # counts per rule and folder
ruff check klipper/ad5x/extras/ad5x_log.py     # one file, all its findings
shellcheck buildroot/package/kiln-system/init.d/S61klipper
```

Tools: ruff 0.17.6, ShellCheck 0.12.0 (`RUFF=`, `SHELLCHECK=` or on
PATH). Config: `ruff.toml`, `.shellcheckrc`, `.editorconfig`.

## Every file

| Rule | Example | Today | Check |
|---|---|---|---|
| UTF-8, LF line ends, a newline at the end, no trailing whitespace | any | 2 JSON files have no final newline, 1 script has trailing spaces | [tool] WS001, WS002, `.editorconfig` |
| Patch files and `recovery-ui/i18n/*.txt` are exempt: their whitespace is data | `recovery-ui/i18n/de.txt:2` (`back<TAB>`) | | `.editorconfig` |
| Plain English in comments, messages and docs: short sentences, no jargon a user can't look up in docs/glossary.md | `klipper/common/extras/pcb_fan_watch.py:1-8` | consistent | [review] |
| `kiln_`/`ad5x_` names (modules, plugins, components, macros) belong to Kiln OS and its official plugins | `klipper/common/extras/ad5x_*.py`, `moonraker/components/kiln_*.py` | consistent; `tools/check_plugin.py` refuses them for others | [tool] plugin checks, [review] |
| A user-visible change has a CHANGELOG.md entry; a public macro, command or status field is in docs/plugin-api.md; the change has a `tools/test_*` next to it | `tools/test_plugin_api_doc.py` | | [tool] for the API doc, [review] for the rest |
| No home IP addresses in anything public (`<printer-ip>`, `192.0.2.x`) | | | [tool] `tools/export_public.sh` (kiln-os only) |

## Python

All tracked `.py` files are Kiln's own. Upstream Python (Klipper, Moonraker)
lives as patch files, and its style is never changed (see Patch files).

Target: Python 3.13, the builder's Debian trixie Python, which runs the tools
and imports `klipper/*/extras` in the tests. The printer has CPython 3.14
(Buildroot 2026.02.3). `tools/qemu/lan_print.py` runs on the stock
firmware's Python 3.8 and is checked as 3.8.

### Klipper side: `klipper/*/extras/*.py`, `klipper/plugins/*/extras/*.py`

These follow Klipper's own layout, because Klipper's CONTRIBUTING asks for
code that matches the existing code. `ruff format` is never run on them.

Plugin modules that kiln-host runs natively (kiln-config's `NATIVE_SHA256`:
today `klipper/plugins/nozzle-guard/extras/ad5x_nozzle_guard.py`) are
pinned byte for byte: any change, a comment too, makes kiln-host fall back
to Python klippy until a kiln-host pin with a new port. Leave them alone in
a style change; `tools/test_kiln_host_native.py` (builder step
`kiln-host-native`) fails when one no longer matches.

| Rule | Example | Today | Check |
|---|---|---|---|
| Header: what the module does, its commands, then `# This file may be distributed under the terms of the GNU GPLv3 license.` | `klipper/ad5x/extras/ad5x_log.py:1-19` | 15/15 | [review] |
| At most 80 columns (Klipper's `scripts/check_whitespace.py`) | | 26 lines over, 22 of them in `ifs.py` | [tool] E501 |
| No blank line between methods, one class per object, `load_config(config)` at the end | `klipper/common/extras/pcb_fan_watch.py:30,71` | 87 % of methods (418/481) | [review] |
| `%` formatting in log and error text, not f-strings | `klipper/ad5x/extras/ifs.py:697` | consistent | [review] (UP031 deliberately off) |
| Log lines start with the module name: `logging.info("ifs: ...")` | `klipper/ad5x/extras/ifs.py:697` | 115/118 | [review] |
| Bad config raises `config.error(...)`; G-code errors raise `gcmd.error(...)` | `klipper/ad5x/extras/ad5x_weight.py:31` | consistent | [review] |
| `except Exception:` only with `logging.exception(...)` or a comment saying why it is safe; never a silent `pass` | `klipper/common/extras/ad5x_resume.py:193` | 2 silent ones: `ad5x_log.py:195` says why, `ad5x_nozzle_guard.py:167` doesn't (kiln-host pins that file: comment it with its next port) | [tool] S110, S112 |
| `import logging, os` on one line is fine here (Klipper's habit) | | | E401 off for `klipper/` |
| Keyword arguments for `re.split`/`re.sub` counts and flags (positional ones are deprecated since 3.13) | | 3 positional, all in `ad5x_plugins.py`, `ad5x_setup.py` | [tool] B034 |
| Quotes: either. The code mixes them (about 57 % double); keep each file's habit | | | none (formatter `preserve`) |

### Moonraker side: `moonraker/components/*.py`, plugin components

Follow Moonraker's own style: `from __future__ import annotations`, type
hints, f-strings, double quotes, a blank line between methods,
`load_component(config)` at the end (`moonraker/components/kiln_lanes.py:65,381`).
Consistent in both files. [review]

### Tools, tests and the image's Python programs: `tools/`, `u-boot/tools/`, `kernel-mainline/tools/`, `recovery-ui/`, `buildroot/**.py`, `ad5x-system/bin/ad5x-{fb-progress,fb-show,sound,touch-units}`

| Rule | Example | Today | Check |
|---|---|---|---|
| A module docstring with a `usage:` line, then what it does | `tools/test_plugin_catalog.py:1-14` | 79/82 in tools/ | [review] |
| `if __name__ == "__main__":` and `sys.exit(main(...))` | `tools/lint_baseline.py` | 65/76 tools | [review] |
| Standard library only (the builder has Debian's `python3-*` packages, nothing from pip) | | consistent | [review] |
| Tests: `tools/test_<what>.py`, exit status 0 only if everything passed; read the usage line for the arguments (klippy dir, `KILN_OS`) | `tools/test_ifs_templates.py` | consistent | [review] |
| 80 columns | | 98 % of lines already; 641 over, 403 of them in tests | [tool] E501 |
| No unused imports or variables; no `# noqa` that suppresses nothing | | 8 F401, 4 F841, 17 RUF100 | [tool] |
| Files opened with `with` | | 129 without, 95 of them in tests | [tool] SIM115 |
| `subprocess.run(..., check=...)` written out | | 65 without | [tool] PLW1510 |
| Double quotes in new files | | 94 % in tools/ | none |

Ruff rule choice and the rules left out on purpose (UP, I, BLE001, PLR) are
explained in `ruff.toml`.

**Not checked yet:** types. ruff is not a type checker. A later step can run
`ty` (pre-1.0, so as warnings) on `tools/` and `moonraker/`, where hints exist.

## Jinja G-code macros: `klipper/*/*.cfg`, `klipper/ad5x/macros/*.cfg`, plugin `plugin.cfg`

No standard linter exists for these. `tools/lint_baseline.py` checks two
things itself. Everything else is checked in review.

| Rule | Example | Today | Check |
|---|---|---|---|
| 2 spaces of indent inside `gcode:`, 2 more per Jinja block | `klipper/ad5x/macros/system.cfg` | consistent (one file has a 7-space line) | `.editorconfig`, [review] |
| Every public macro (no leading `_`) has `description:` | `klipper/ad5x/macros/system.cfg:15` | 59/70 (missing: `BED_MESH_CALIBRATE`, `M190`, `SET_GCODE_OFFSET` overrides, `T0`-`T3` in ifs.cfg and bambufy-compat) | [tool] JM001 |
| The template compiles (Jinja2 with Klipper's `{% %}` / `{ }` delimiters) | | all compile | [tool] JM002 |
| Parameters read into `{% set %}` at the top, with `\|default(...)` and a type filter (`\|float`, `\|int`, `\|string`) | `klipper/ad5x/macros/print_start.cfg:113-141` | 98/110 macros read each parameter once (the rest test `is defined` first) | [review] |
| Values computed later may be `{% set %}` where needed (not every `set` can be at the top) | `klipper/ad5x/ad5x.cfg:684` | | [review] |
| `{% ... %}` with no whitespace control (`{%-`) | | 341/341 | [review] |
| Messages: `RESPOND MSG="NAME: what happened"`, errors `{action_raise_error("NAME: what to do")}`, in plain English | `klipper/ad5x/macros/system.cfg:122`, `klipper/ad5x/macros/quick_actions.cfg:28` | 86/124 start with the macro name; the rest are sentences for the console (`Z before print: ...`) | [review] |
| Public names are API: a macro, its parameters, `printer['gcode_macro X']` variables in docs/plugin-api.md never change without a deprecation path | docs/plugin-api.md "Print start helpers" | | [tool] `tools/test_plugin_api_doc.py` |
| Internal macros: `_KILN_<AREA>_<NAME>` for new ones (see "Code that disagrees" 1) | `klipper/ad5x/ad5x.cfg:584` `_KILN_START_DONE` | 2 of 40 internal macros | [review] |

## Shell

The dialect comes from the first line:

- `#!/bin/sh` (115 scripts): POSIX sh plus `local`. They run under BusyBox
  ash on the printer (`buildroot/package/*/init.d`, `bin`, `lib`; the
  rootfs overlay; `tools/bench`, `tools/install`) and under dash on the
  builder, where the tests run them. BusyBox's bash extensions (`[[ ]]`,
  arrays, `${x:0:1}`) are not used: today there are none. [tool]
  shellcheck as `sh`, SC3043 (`local`) allowed.
- Sourced libraries (`lib/*.sh`, `buildroot/board/ad5x/*.sh`, 15) have no
  first line and are checked as sh too. (A `# shellcheck shell=sh` line in
  each would let editors know; not added, as that edits the files.)
- `#!/bin/bash` / `#!/usr/bin/env bash` (53): laptop and builder tools.

| Rule | Example | Today | Check |
|---|---|---|---|
| Line 2 on: a comment saying what the script does and its usage | `buildroot/package/kiln-system/init.d/S61klipper` | 168/168 | [review] |
| Tabs for indent | | 155/168 (13 space-indented, mostly tests) | `.editorconfig` |
| `if ...; then` on one line; `case` patterns not indented; `cmd ;;` on the last command's line | `S61klipper` | 1403/1404; `;;` same line 84 % | [review] (shfmt not used: it would rewrite 160 of 168 scripts) |
| `$(...)`, never backticks | | none in sh scripts; about 25 in bash ones | [review] |
| Quote expansions, unless splitting is intended (then say so, or `set -- $x` on purpose) | | 1,712 SC2086 infos, mostly deliberate | [review]; the gate counts warnings only |
| `a= b= c=` to empty several variables is our idiom | `tools/install/ad5x-install.sh:60` | 152 lines | SC1007 off |
| Iterate over globs, not `$(ls ...)` | | 2 on the printer (`ad5x-recovery-auto:95`, `lib/logs.sh:13`) | [tool] SC2045 |
| bash tools start with `set -euo pipefail`; a test that counts failures itself uses `set -u` and says so | `tools/autobuild.sh:59` | 21 / 18 / 13 none (see "Code that disagrees" 4) | [review] |
| A `# shellcheck disable=SCnnnn` has a reason on the same or the line before | `tools/test_bench_spl_flash.sh:17` | 18 directives today | [review] |

## Rust

There is no `rust/` on this branch: kiln-host is its own repository
(github.com/djvalic/kiln-host, the `kiln-host` and `kiln-rust` packages).
The rules for that repository, to be set there:
`rustfmt.toml`, `[workspace.lints]` with `clippy::pedantic` at warn
(priority -1) and noisy lints allowed with a reason,
`cargo clippy --workspace --all-targets -- -D warnings` once clean, and
the x86 oracle and MIPS checks green (no skipping).
Code ported from Python that must stay bit-identical keeps its
floating-point order even where clippy suggests otherwise.

## Patch files: `buildroot/patches/<folder>/<package>/NNNN-*.patch`, `kernel-*/patches/<folder>`, `u-boot/patches/<folder>`, `klipper/mcu-patches/<folder>`

`<folder>` is `shared` (every printer) or the printer's own (`ad5x`, `creator5`); the
shared one is applied first. A change that is part shared, part one printer's is two
patches with the same number: `NNNN-name.patch` in `shared`, `NNNN-name-ad5x-part.patch`
in `ad5x` (`buildroot/patches/README.md`).

| Rule | Example | Today | Check |
|---|---|---|---|
| Made with `git format-patch` from the upstream tree: `From:`, `Subject:`, a body that says what and why, then the diff | `buildroot/patches/shared/klipper/0001-*.patch` | 260/305. Also: 17 mail-style headers without the commit line (6.6 kernel, one MCU patch), 9 with a plain description (Moonraker, python-streaming-form-data), 19 bare diffs with no description at all (16 HelixScreen, 3 kernel) | [review] |
| `From:`/`Signed-off-by:` use djvalic's noreply address for Kiln's own patches; upstream authors' patches keep their author | | All but one: MCU patch 0003 keeps `ad5x <ad5x@localhost>`, since `tools/build_mcu.sh` applies it with `git am` and its commit id is part of the pinned firmware version | [review] |
| Name: `NNNN-<area>-<what>.patch`; HelixScreen's numbers are grouped (00NN wizard era, 01NN later) | | HelixScreen prefixes: `ad5x-` 62, `kiln-` 31, none 12 | [review] |
| The upstream code inside a patch follows the upstream's style, never ours | | | [review] |
| Never reformatted, never touched by an editor's whitespace cleanup | | | `.editorconfig` |

## JSON: `klipper/plugin-catalog.json`, `plugin.json`, overlay settings

2-space indent, keys in a meaningful order (not sorted), short lists on one
line, a final newline (8/10 files). The catalog's content is checked by
`tools/test_plugin_catalog.py`. A plugin's `plugin.json` is checked by
`tools/check_plugin.py`. [tool] for the content, [review] for the layout.

## Docs and CHANGELOG.md

| Rule | Example | Today | Check |
|---|---|---|---|
| Prose wrapped at 80 columns (tables and code blocks excepted) | `docs/plugin-api.md` | 91 % of prose lines | `.editorconfig` hint, [review] |
| CHANGELOG entries: `- **What changed, in bold.** Why, for whom, how to use it.` with `(issue #N)` and thanks | `CHANGELOG.md:14` | 516/553 bold-led; wrapped since v1.0.1-rc4, older sections one line per entry | [review] |
| New entries go under `## Unreleased`; `tools/release.sh` renames it | `CHANGELOG.md:12` | | [review] |
| Old sections are not rewrapped | | | |

## Code that disagrees with itself (decided 2026-12-03)

The owner accepted the proposals below as written: they are the rules
now. Old code stays as it is; the rule applies to new code and to code a
change rewrites anyway.


1. **Internal macro names.** The rule says `_KILN_*`; the code has 2
   (`_KILN_START_DONE`, `_KILN_Z_MODE_SYNC`) against about 38 `_<AREA>_*`
   (`_PRINT_START_*`, `_CHECK_Z_*`, `_IFS_STATE`), several of them public
   API since plugin API 1.13. Proposal: keep every existing name; new
   internal macros use `_KILN_<AREA>_<NAME>`, so a user's or plugin's
   `_PRINT_START_X` can't collide.
2. **Python quotes.** Mixed in `klipper/*/extras` (57 % double). Proposal:
   no rule for existing files (`quote-style = "preserve"`), double quotes in
   new files.
3. **Blank lines between methods in tools/.** 876 with, 844 without.
   Proposal: Klipper layout only on the Klipper side; new tools and tests
   use one blank line (PEP 8, what u-boot/tools and Moonraker components do).
   No mass reformat.
4. **`set` at the top of bash tools.** `-euo pipefail` 21, `-u` or
   `-uo pipefail` 18, none 13. Proposal: `set -euo pipefail` for new tools.
   Tests that gather failures keep `set -u` with a comment.
5. **Redirections.** `> file` 2,121 against `>file` 1,508. Proposal: `> file`
   in new code (`space_redirects = true` in `.editorconfig`). Old lines stay.
6. **Patch headers and names**: see Patch files. Proposal: new patches
   follow the rule. Old ones are fixed only when their stack is rebased
   anyway. A rename changes the patch order and every stack's hash file.
7. **Test result lines.** `ALL PASS` (10), `N passed, M failed` (6), `OK`.
   Exit status is the contract. Proposal: no change.

## Tooling decisions (2026-12-03)

- The builder runs `tools/lint_baseline.py` as a warning first (a new
  finding is reported, the build goes on); it becomes blocking once the
  tool versions are pinned in the builder image. Not wired in yet.
- `ruff.toml`, `.editorconfig` and `.shellcheckrc` go into the public
  export so outside contributors get the same checks.
- ShellCheck's `local` and `a= b= c=` checks stay off for the whole tree
  (reasons in `.shellcheckrc`).
