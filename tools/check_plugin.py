#!/usr/bin/env python3
"""Check a Kiln OS plugin folder before you copy it to the printer.

Uses the plugin manager's own rules (klipper/common/extras/ad5x_plugins.py: the
same name, plugin.json, requires_os, plugin.cfg and extras checks that
decide whether the printer loads or skips the plugin), adds a few of its
own (unknown plugin.json keys, command names Klipper refuses, Python
syntax), then runs the plugin's tests (test_*.py
and tests/test_*.py) with KILN_TOOLS set to this tools/ folder, so a test
can load the plugin through Kiln's plugin manager (tools/plugin-template).

One line per finding: "<name>: error: ..." or "<name>: warning: ...".
Exit 0 when there are no errors (warnings allowed), 1 otherwise.

plugin.json without "name" is an error, unless a catalog entry for this
plugin says "name_optional": true (name_optional_entry): the printer then
names the plugin after its folder, as it does for any plugin without one.

Names starting with kiln_ or ad5x_ (modules, components, sections,
macros) are errors, as on the printer, unless the plugin is official:
shipped (klipper/plugins/) or in klipper/plugin-catalog.json from Kiln's
own repositories (by plugin.json's name), or checked with --official.

usage: check_plugin.py [--no-tests] [--official] [--klippy DIR] PLUGIN_DIR...
  --klippy DIR  a Klipper klippy/ folder: also check module names against
                Klipper's own modules (else only Kiln OS's)
  --official    a Kiln OS plugin not in the catalog yet: kiln_ and ad5x_
                names allowed
  MOONRAKER_SRC (environment): a Moonraker source tree; also check
                component names against Moonraker's own
"""
import ast
import configparser
import difflib
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TEST_TIMEOUT = 300
CATALOG = os.path.join(REPO, "klipper", "plugin-catalog.json")


def core_extras():
    """Kiln's own Klipper modules a plugin's may not clash with: every
    printer's (klipper/common/extras, klipper/<printer>/extras)."""
    base = os.path.join(REPO, "klipper")
    return sorted(os.path.join(base, d, "extras") for d in os.listdir(base)
                  if os.path.isdir(os.path.join(base, d, "extras")))


def load_manager():
    """klipper/common/extras/ad5x_plugins.py, imported without Klipper."""
    path = os.path.join(REPO, "klipper", "common", "extras", "ad5x_plugins.py")
    spec = importlib.util.spec_from_file_location("ad5x_plugins", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load_manager()


def load_device_tool():
    """buildroot/board/common/kiln_device.py: the feature registry and the
    printers Kiln OS knows"""
    path = os.path.join(REPO, "buildroot", "board", "common",
                        "kiln_device.py")
    spec = importlib.util.spec_from_file_location("kiln_device", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def known_printers(kd):
    """compatible name -> printer, for every device.toml in the tree"""
    out = {}
    board = os.path.join(REPO, "buildroot", "board")
    for d in sorted(os.listdir(board)):
        path = os.path.join(board, d, "device.toml")
        if not os.path.isfile(path):
            continue
        try:
            data = kd.load(path)
        except (kd.Invalid, OSError, ValueError) as e:
            # kiln_device's own tests catch a broken device.toml
            logging.info("check_plugin: %s: %s", path, e)
            continue
        for c in kd.compatible(data)[:1]:
            out[c] = data["device"]["name"]
    return out


def known_plugins():
    """Shipped plugin names and the catalog's (for requires/conflicts)."""
    names = set()
    shipped = os.path.join(REPO, "klipper", "plugins")
    if os.path.isdir(shipped):
        names.update(os.listdir(shipped))
    names.update(ap.read_catalog(os.path.join(REPO, "klipper",
                                              "plugin-catalog.json")))
    return names


def command_name_ok(name):
    """Klipper's rule for a command name (klippy/gcode.py register_command):
    G-code style (letter + number, M300) or upper case letters, digits and
    _ with no digit as the first or second character."""
    cmd = name.upper()
    try:
        float(cmd[1:])
        if cmd[0].isalpha() and cmd[1].isdigit():
            return True
    except (ValueError, IndexError):
        pass
    return (cmd.replace('_', 'A').isalnum() and not cmd[0].isdigit()
            and not cmd[1:2].isdigit())


def defines(path, names):
    """Whether a module (or package __init__) defines one of these
    functions at the top (load_config: Klipper makes objects for its
    sections; load_component: a Moonraker component)."""
    if os.path.isdir(path):
        path = os.path.join(path, "__init__.py")
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
    except (OSError, SyntaxError, ValueError):
        return False
    return any(isinstance(n, ast.FunctionDef) and n.name in names
               for n in tree.body)


def name_optional_entry(name, origin, catalog=CATALOG):
    """The catalog entry that lets this plugin's plugin.json leave out
    "name" ("name_optional": true, a key only the build reads; the printer
    ignores it), or None. The entry named like the plugin's folder decides,
    and only for a clone of its own url; a folder named otherwise (the
    review clone of update_community_pins.py) passes when every entry for
    its origin says so. Without a known origin: None."""
    if not origin:
        return None
    try:
        with open(catalog) as f:
            entries = json.load(f).get("plugins") or []
    except (OSError, ValueError, AttributeError):
        return None
    entries = [p for p in entries if isinstance(p, dict)
               and isinstance(p.get("url"), str)]
    named = [p for p in entries if p.get("name") == name]
    if not named:
        named = [p for p in entries if ap.same_repo(origin, p["url"])]
    if named and all(p.get("name_optional") is True and
                     ap.same_repo(origin, p["url"]) for p in named):
        return named[0]["name"]
    return None


def official(name, path):
    """Whether the printer counts the plugin as Kiln OS's own: shipped
    (in this repository's klipper/plugins/) or in its catalog from Kiln's
    own repositories."""
    shipped = os.path.join(REPO, "klipper", "plugins")
    source = "shipped" if os.path.dirname(os.path.abspath(path)) == \
        shipped else "user"
    return ap.is_official(name, source, ap.read_catalog(
        os.path.join(REPO, "klipper", "plugin-catalog.json")))


class Checker:
    def __init__(self, path, klippy=None, run_tests=True, official=False,
                 catalog=CATALOG):
        self.dir = os.path.abspath(path)
        self.catalog = catalog
        self.name = os.path.basename(self.dir.rstrip(os.sep))
        self.klippy = klippy
        self.run_tests = run_tests
        self.official = official
        self.errors = self.warnings = 0
        self.lines = []
        self.sections = []

    def error(self, msg):
        self.errors += 1
        self.lines.append("%s: error: %s" % (self.name, msg))

    def warn(self, msg):
        self.warnings += 1
        self.lines.append("%s: warning: %s" % (self.name, msg))

    def note(self, msg):
        self.lines.append("%s: %s" % (self.name, msg))

    def rel(self, path):
        return os.path.relpath(path, self.dir)

    def run(self):
        if not os.path.isdir(self.dir):
            self.error("%s is not a folder" % (self.dir,))
            return self
        self.repo_name()
        if not ap.NAME_RE.match(self.name):
            self.error("folder name '%s' is not a plugin name (a-z, 0-9, - "
                       "and _, starting with a letter or digit, at most 48)"
                       % (self.name,))
        self.check_json()
        self.check_cfg()
        if not os.path.isfile(os.path.join(self.dir, "README.md")):
            self.warn("no README.md (what it does, how to use it)")
        self.check_python()
        self.check_extras()
        self.check_module_dirs()
        self.check_submodules()
        self.check_moonraker()
        self.check_names()
        self.check_root()
        self.check_binaries()
        if self.run_tests and not self.errors:
            self.tests()
        return self

    def repo_name(self):
        """A git repository is cloned under the plugin's name (kiln-notify
        as notify): check it under plugin.json's name."""
        if not os.path.exists(os.path.join(self.dir, ".git")):
            return
        try:
            name = json.loads(ap.read_regular(
                os.path.join(self.dir, "plugin.json"))).get("name")
        except (OSError, ValueError, AttributeError):
            return
        if isinstance(name, str) and ap.NAME_RE.match(name) and \
                name != self.name:
            self.note("git repository %s: checked as %s (clone it as %s)"
                      % (self.name, name, name))
            self.name = name

    # plugin.json
    def check_json(self):
        meta = ap.read_metadata(self.dir, self.name)
        if meta['error']:
            self.error(meta['error'])
        try:
            data = json.loads(ap.read_regular(
                os.path.join(self.dir, "plugin.json")))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for key in ap.unknown_keys(data):
            if key == 'root_actions':
                self.error("plugin.json: root_actions (named root actions) "
                           "were removed in plugin API 1.6; put root "
                           "scripts in root/ (docs/plugin-root-hooks.md)")
                continue
            near = difflib.get_close_matches(key, ap.PLUGIN_JSON_KEYS, 1)
            self.error("plugin.json: unknown key '%s'%s" % (
                key, " (did you mean '%s'?)" % near[0] if near else ""))
        if 'name' not in data:
            entry = name_optional_entry(self.name, self.origin(),
                                        self.catalog)
            if entry:
                self.note("plugin.json: no name, allowed by catalog entry "
                          "%s (name_optional): the printer names it after "
                          "its folder" % (entry,))
            else:
                self.error("plugin.json: no name (set \"name\": \"%s\")"
                           % (self.name,))
        for key in ('description', 'version', 'author', 'url',
                    'requires_os'):
            if key in data and not isinstance(data[key], str):
                self.error("plugin.json: %s must be a string" % (key,))
        for key in ('description', 'version'):
            if not data.get(key):
                self.warn("plugin.json: no %s (LIST_PLUGINS shows it)"
                          % (key,))
        req = meta['requires_os']
        if not req:
            self.warn("plugin.json: no requires_os (set \"%s\", this "
                      "system's plugin API)" % (ap.PLUGIN_API_VERSION,))
        elif not meta['error'] and not ap.api_compatible(req):
            have = ap.parse_version(ap.PLUGIN_API_VERSION)
            need = ap.parse_version(req)
            self.error("plugin.json: requires_os %s doesn't fit plugin API "
                       "%s: %s" % (req, ap.PLUGIN_API_VERSION,
                                   "a newer Kiln OS is needed" if
                                   need[0] == have[0] else
                                   "the major version differs"))
        known = known_plugins()
        for key in ('requires', 'conflicts'):
            val = data.get(key)
            if val is not None and not isinstance(val, (list, str)):
                self.error("plugin.json: %s must be a list of plugin names"
                           % (key,))
                continue
            for other in meta[key]:
                if not ap.NAME_RE.match(other):
                    self.error("plugin.json: %s: '%s' is not a plugin name"
                               % (key, other))
                elif other == self.name:
                    self.error("plugin.json: %s names the plugin itself"
                               % (key,))
                elif key == 'requires' and other not in known:
                    self.warn("plugin.json: requires '%s', which is neither "
                              "shipped nor in the catalog" % (other,))
        if 'owns_ifs' in data and not isinstance(data['owns_ifs'], bool):
            self.error("plugin.json: owns_ifs must be true or false")
        self.check_hosts(data)
        self.check_devices(data, meta)
        if 'module_dirs' in data:
            dirs, err = ap.parse_module_dirs(data['module_dirs'])
            if err:
                self.error("plugin.json: module_dirs: %s" % (err,))
            for d in dirs:
                if not os.path.isdir(os.path.join(self.dir, *d.split('/'))):
                    self.warn("plugin.json: module_dirs: %s is not there "
                              "(fine if the plugin fetches it itself; its "
                              "modules load once it is)" % (d,))

    # plugin.json devices, hardware and parts (plugin API 1.22,
    # docs/plugin-api.md "Which printers"): the printers and features
    # named must be ones Kiln OS knows
    def check_devices(self, data, meta):
        fields = [k for k in ap.DECLARE_KEYS if k in data]
        if ap.is_legacy(meta['requires_os']):
            if fields:
                self.warn("plugin.json: %s need%s plugin API 1.22: set "
                          "\"requires_os\": \"1.22\" (with an older one "
                          "Kiln ignores %s and the plugin is a legacy "
                          "plugin)" % (", ".join(fields),
                                       "s" if len(fields) == 1 else "",
                                       "it" if len(fields) == 1 else "them"))
            else:
                self.note("plugin.json: no devices or hardware: on a "
                          "printer other than the AD5X its owner must "
                          "confirm it (ENABLE_PLUGIN FORCE=1)")
            return
        if 'devices' not in data and 'hardware' not in data:
            self.warn("plugin.json: no devices or hardware: on a printer "
                      "other than the AD5X its owner must confirm it "
                      "(ENABLE_PLUGIN FORCE=1); say \"devices\": "
                      "[\"flashforge,ad5x\"] or [\"*\"]")
        if meta['error']:
            return      # read_metadata's error says what is malformed
        kd = load_device_tool()
        try:
            reg = kd.registry()
        except kd.Invalid as e:
            self.error("the feature registry: %s" % (e,))
            return
        printers = known_printers(kd)
        for dev in meta['devices'] or []:
            if dev != ap.ANY_DEVICE and dev not in printers:
                self.warn("plugin.json: devices: %s is not a printer Kiln "
                          "OS knows (%s)" % (dev, ", ".join(
                              "%s: %s" % kv for kv in sorted(
                                  printers.items()))))
        needs = [("hardware", meta['hardware'])] + [
            ("parts: " + fn, n) for fn, n in sorted(
                (meta['parts'] or {}).items())]
        for where, n in needs:
            if not n:
                continue
            names = list(n.get('requires', [])) + list(n.get('uses', []))
            for group in n.get('requires_any', []):
                names.extend(group)
            for name in names:
                self.check_feature(where, name, reg)
            for key in sorted(n.get('params', {})):
                feat, _, pname = key.rpartition('.')
                if self.check_feature(where, feat, reg) and \
                        pname not in reg[feat]['params']:
                    self.error("plugin.json: %s: %s has no parameter %s%s"
                               % (where, feat, pname, " (it has %s)" % (
                                   ", ".join(sorted(reg[feat]['params'])),)
                                   if reg[feat]['params'] else ""))
        for fn in sorted(meta['parts'] or {}):
            if not os.path.isfile(os.path.join(self.dir, *fn.split('/'))):
                self.error("plugin.json: parts: %s is not there" % (fn,))

    def check_feature(self, where, name, reg):
        if name in reg:
            return True
        near = difflib.get_close_matches(name, list(reg), 1)
        self.error("plugin.json: %s: %s is not a feature name (docs/"
                   "devices.md \"Feature names\")%s" % (
                       where, name, " (did you mean %s?)" % near[0]
                       if near else ""))
        return False

    # plugin.json hosts (plugin API 1.13, docs/kiln-host.md): the Klipper
    # hosts the plugin is written for. A system before 1.13 ignores the
    # key, so it needs no requires_os.
    def check_hosts(self, data):
        if 'hosts' not in data:
            return
        val = data['hosts']
        if not isinstance(val, list) or not val:
            self.error("plugin.json: hosts must be a list of %s"
                       % (" and ".join('"%s"' % h for h in ap.HOSTS),))
            return
        seen = []
        for h in val:
            if h not in ap.HOSTS:
                self.error("plugin.json: hosts: %s is not a Klipper host "
                           "(%s)" % (json.dumps(h), ", ".join(ap.HOSTS)))
            elif h in seen:
                self.error("plugin.json: hosts: %s twice" % (h,))
            else:
                seen.append(h)
        if 'kiln-host' not in seen:
            return
        if data.get('module_dirs'):
            self.error("plugin.json: hosts lists kiln-host, but module_dirs "
                       "modules run on Python klippy only")
        ext = os.path.join(self.dir, "extras")
        mods = ap.extras_modules(ext) if os.path.isdir(ext) else []
        if mods:
            self.warn("plugin.json: hosts lists kiln-host, but extras/%s "
                      "runs there only through a native port in kiln-host "
                      "that follows this exact file; without one the "
                      "printer runs Python klippy" % (mods[0][1],))

    # root/: scripts that run as root (docs/plugin-root-hooks.md), packed
    # the way the plugin manager sends them to root
    def check_root(self):
        path = os.path.join(self.dir, "root")
        if not os.path.lexists(path):
            return
        if not os.path.islink(path) and not os.path.isdir(path):
            self.error("root is not a folder")
            return
        try:
            ap.pack_root(path)
        except (OSError, ValueError) as e:
            self.error("%s; the printer can't send root/ to root, so the "
                       "plugin can't be enabled" % (e,))
            return
        if not ap.has_root(self.dir):
            self.warn("root/ has none of %s: the printer ignores it"
                      % (", ".join(ap.ROOT_HOOKS),))
            return
        req = ap.parse_version(
            ap.read_metadata(self.dir, self.name)['requires_os'])
        if not req or req < (1, 6):
            self.warn("root/ scripts need plugin API 1.6: set \"requires_os\": "
                      "\"1.6\" (an older Kiln OS enables the plugin without "
                      "running them)")
        self.check_boot_scripts(path, req)
        self.note("runs code as root: enabled only with ENABLE_PLUGIN "
                  "NAME=%s ROOT=1 (docs/plugin-root-hooks.md)" % (self.name,))

    # Compiled files (docs/plugins.md "Programs built from source"): each
    # needs a SOURCES file in its folder or a folder above it in the plugin,
    # and the plugin a build script that rebuilds it. What SOURCES says
    # (the upstream source, its version or commit, the patches, the
    # compiler) is checked at review; here only that it is there.
    COMPILED_MAGIC = ((b"\x7fELF", "a program or library (ELF)"),
                      (b"\x00asm", "WebAssembly"),
                      (b"\xcf\xfa\xed\xfe", "a Mach-O program"),
                      (b"\xfe\xed\xfa\xcf", "a Mach-O program"))

    def compiled_files(self):
        found = []
        for top, dirs, files in os.walk(self.dir):
            dirs[:] = [d for d in dirs if d != ".git"]
            for f in files:
                path = os.path.join(top, f)
                if os.path.islink(path) or not os.path.isfile(path):
                    continue
                try:
                    with open(path, "rb") as fh:
                        head = fh.read(4)
                except OSError:
                    continue
                for magic, what in self.COMPILED_MAGIC:
                    if head.startswith(magic):
                        found.append((path, what))
                        break
        return sorted(found)

    def has_build_script(self):
        for top in (self.dir, os.path.join(self.dir, "tools")):
            try:
                names = os.listdir(top)
            except OSError:
                continue
            for f in names:
                if (f == "Makefile" or f.startswith("build")) and \
                        os.path.isfile(os.path.join(top, f)):
                    return True
        return False

    def check_binaries(self):
        found = self.compiled_files()
        if not found:
            return
        for path, what in found:
            d = os.path.dirname(path)
            while True:
                if os.path.isfile(os.path.join(d, "SOURCES")):
                    break
                if d == self.dir or not d.startswith(self.dir):
                    self.error("%s is %s with no SOURCES file next to it or "
                               "above it: say what it is built from (docs/"
                               "plugins.md \"Programs built from source\")"
                               % (self.rel(path), what))
                    break
                d = os.path.dirname(d)
        if not self.has_build_script():
            self.error("compiled files (%s) but no build script (tools/"
                       "build*, build* or a Makefile) that makes them again "
                       "from their source" % (", ".join(
                           self.rel(p) for p, _ in found[:3])
                           + (", ..." if len(found) > 3 else ""),))

    # Boot scripts a plugin's install.sh copies into plugins-root/init.d
    # (S69ad5x-plugin-boot) or plugins-root/init.d-early
    # (S06ad5x-early-hooks, plugin API 1.16, issue #98). Kept in root/ as
    # root/init.d/ and root/init.d-early/ by convention: their names are
    # checked as root checks them at boot (lib/plugin-root.sh, pr_scripts).
    BOOT_SCRIPT_RE = re.compile(
        r"^S[0-9][0-9]([a-z0-9][a-z0-9_-]*)(\.[A-Za-z0-9._-]*)?$")

    def check_boot_scripts(self, root, req):
        early = False
        for sub in ("init.d", "init.d-early"):
            d = os.path.join(root, sub)
            if not os.path.isdir(d):
                continue
            early = early or sub == "init.d-early"
            for fn in sorted(os.listdir(d)):
                m = self.BOOT_SCRIPT_RE.match(fn)
                if not m or m.group(1) != self.name:
                    self.warn("root/%s/%s: a boot script is named S<NN>%s or "
                              "S<NN>%s.<suffix>; root skips any other name"
                              % (sub, fn, self.name, self.name))
        if not early:
            for base, _dirs, files in os.walk(root):
                for fn in files:
                    try:
                        with open(os.path.join(base, fn), "rb") as f:
                            if b"init.d-early" in f.read(1 << 20):
                                early = True
                    except OSError:
                        pass
        if early and (not req or req < (1, 16)):
            self.warn("early boot scripts (plugins-root/init.d-early) need "
                      "plugin API 1.16: set \"requires_os\": \"1.16\" (an "
                      "older Kiln OS has no such folder and never runs them)")

    # plugin.cfg
    def check_cfg(self):
        path = os.path.join(self.dir, "plugin.cfg")
        if not os.path.isfile(path):
            self.error("no plugin.cfg (required, may hold only comments); "
                       "the printer doesn't see this folder as a plugin")
            self.sections = []
            return
        err = ap.cfg_error(path)
        if err:
            self.error(err)
            self.sections = []
            return
        # plugin.cfg, then its parts (plugin API 1.22) that are there
        try:
            with open(os.path.join(self.dir, "plugin.json")) as f:
                parts = json.load(f).get("parts")
        except (OSError, ValueError, AttributeError):
            parts = None
        parts = sorted(fn for fn in (parts if isinstance(parts, dict)
                                     else {})
                       if isinstance(fn, str) and os.path.isfile(
                           os.path.join(self.dir, *fn.split('/'))))
        self.sections = []
        for label in ["plugin.cfg"] + parts:
            fpath = os.path.join(self.dir, *label.split('/'))
            if label != "plugin.cfg":
                err = ap.cfg_error(fpath)
                if err:
                    self.error(err.replace("plugin.cfg", label, 1))
                    continue
            text = ap.read_regular(fpath)
            text = "\n".join(l.split('#', 1)[0] for l in text.split('\n'))
            parser = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=(';', '#'))
            parser.read_string(text, fpath)
            self.sections += parser.sections()
            for sec in parser.sections():
                words = sec.split()
                if words[0] == "gcode_macro" and len(words) > 1 and \
                        not command_name_ok(words[1]):
                    self.error("%s: [%s]: Klipper refuses this command "
                               "name (letters, digits and _, no digit as "
                               "the first or second character)"
                               % (label, sec))

    # Python files: syntax only, nothing is run
    def check_python(self):
        for sub in ("extras", "python", os.path.join("moonraker",
                                                     "components"), "tests"):
            base = os.path.join(self.dir, sub)
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                for fn in sorted(files):
                    if not fn.endswith(".py"):
                        continue
                    path = os.path.join(root, fn)
                    try:
                        with open(path, encoding="utf-8") as f:
                            compile(f.read(), path, "exec")
                    except SyntaxError as e:
                        self.error("%s:%s: %s" % (self.rel(path), e.lineno,
                                                  e.msg))
                    except (OSError, ValueError) as e:
                        self.error("%s: %s" % (self.rel(path), e))

    # extras/: Klipper modules
    def check_extras(self):
        ext = os.path.join(self.dir, "extras")
        if not os.path.isdir(ext):
            return
        cores = core_extras()
        if self.klippy:
            cores.append(os.path.join(self.klippy, "extras"))
        prefix = self.name.replace('-', '_')
        capitals = []
        lower = {}
        for mod, fn in ap.extras_modules(ext):
            if not ap.MODULE_RE.match(mod):
                self.warn("extras/%s is not loaded: module names are "
                          "letters, digits and _, starting with a letter"
                          % (fn,))
                continue
            if mod != mod.lower():
                capitals.append(fn)
            if mod.lower() in lower:
                self.error("extras/%s and extras/%s: names that differ only "
                           "in case are one name to the printer: Klipper "
                           "would stop" % (lower[mod.lower()], fn))
            lower.setdefault(mod.lower(), fn)
            if any(ap.is_core_module(mod, c) for c in cores):
                self.error("extras/%s has the name of a Klipper or Kiln OS "
                           "module; rename it (%s_...)" % (fn, prefix))
            elif mod.lower().startswith(ap.RESERVED_PREFIXES):
                pass    # check_names
            elif not mod.startswith(prefix):
                self.warn("extras/%s: start module names with the plugin "
                          "name (%s_...) so they don't clash with other "
                          "plugins" % (fn, prefix))
            if defines(os.path.join(ext, fn), (
                    "load_config", "load_config_prefix")) and not any(
                    s.split()[0] == mod for s in self.sections):
                self.warn("extras/%s: plugin.cfg has no [%s] section, so "
                          "Klipper makes no object of it" % (fn, mod))
        if capitals:
            self.need_api((1, 7), "a module name with capitals (%s)" % (
                ", ".join("extras/" + fn for fn in capitals),))
        if not self.klippy:
            self.note("Klipper's own module names not checked (--klippy "
                      "DIR)")

    def need_api(self, version, what):
        """Warn when plugin.json's requires_os is older than version."""
        req = ap.parse_version(
            ap.read_metadata(self.dir, self.name)['requires_os'])
        if not req or req < version:
            want = "%d.%d" % version
            self.warn("%s needs plugin API %s: set \"requires_os\": \"%s\" "
                      "(an older Kiln OS loads the plugin without it)"
                      % (what, want, want))

    # plugin.json module_dirs (plugin API 1.7): more Klipper module
    # folders, imported when needed; names that would stop Klipper, and
    # links the printer doesn't follow out of the plugin folder
    def check_module_dirs(self):
        dirs = ap.module_dirs(self.dir)
        if not dirs:
            return
        self.need_api((1, 7), "plugin.json module_dirs")
        cores = core_extras()
        if self.klippy:
            cores.append(os.path.join(self.klippy, "extras"))
        # lower-case name -> where (the printer takes names that differ
        # only in case for one)
        seen = {}
        ext = os.path.join(self.dir, "extras")
        if os.path.isdir(ext):
            seen.update((mod.lower(), "extras/" + fn)
                        for mod, fn in ap.extras_modules(ext)
                        if ap.MODULE_RE.match(mod))
        for d in dirs:
            if not os.path.isdir(d):
                continue
            rel = self.rel(d)
            if not ap.inside(d, self.dir):
                self.error("%s leads out of the plugin folder (a link): the "
                           "printer doesn't load its modules" % (rel,))
                continue
            for mod, fn in ap.extras_modules(d):
                if not ap.MODULE_RE.match(mod):
                    continue
                if not ap.inside(os.path.join(d, fn), self.dir):
                    self.error("%s/%s leads out of the plugin folder (a "
                               "link): the printer doesn't load it"
                               % (rel, fn))
                elif any(ap.is_core_module(mod, c) for c in cores):
                    self.error("%s/%s has the name of a Klipper or Kiln OS "
                               "module (in any case): Klipper would stop"
                               % (rel, fn))
                elif mod.lower() in seen:
                    self.error("%s/%s: %s has a module of that name too "
                               "(in any case): Klipper would stop"
                               % (rel, fn, seen[mod.lower()]))
                seen.setdefault(mod.lower(), "%s/%s" % (rel, fn))

    # .gitmodules (plugin API 1.7): INSTALL_PLUGIN and UPDATE_PLUGIN fetch
    # the submodules, https only; what they would refuse is a warning (a
    # plugin installed by hand still loads)
    def check_submodules(self):
        if not ap.has_submodules(self.dir):
            return
        self.need_api((1, 7), ".gitmodules (submodules fetched by "
                      "INSTALL_PLUGIN and UPDATE_PLUGIN)")
        for err in ap.submodule_errors(self.dir, self.origin()):
            self.warn("%s: INSTALL_PLUGIN and UPDATE_PLUGIN refuse it"
                      % (err,))

    def origin(self):
        """The plugin's own git URL (relative submodule URLs are resolved
        against it): its clone's origin, else plugin.json url."""
        if os.path.exists(os.path.join(self.dir, ".git")):
            rc, out = ap.run_git(["git", "-C", self.dir, "config", "--get",
                                  "remote.origin.url"])
            if rc == 0 and out:
                return out
        url = ap.read_metadata(self.dir, self.name)["url"]
        return url or None

    # moonraker.conf and moonraker/components/
    def check_moonraker(self):
        conf = os.path.join(self.dir, "moonraker.conf")
        msections = []
        if os.path.isfile(conf):
            parser = configparser.ConfigParser(
                strict=False, interpolation=None,
                inline_comment_prefixes=('#', ';'))
            try:
                parser.read_string(ap.read_regular(conf), conf)
                msections = parser.sections()
            except (configparser.Error, OSError, ValueError) as e:
                self.error("moonraker.conf doesn't parse: %s" % (
                    " ".join(str(e).split())[:200],))
        comps = os.path.join(self.dir, "moonraker", "components")
        if not os.path.isdir(comps):
            return
        kiln = os.path.join(REPO, "moonraker", "components")
        msrc = os.environ.get("MOONRAKER_SRC")
        theirs = os.path.join(msrc, "moonraker", "components") if msrc \
            else None
        for fn in sorted(os.listdir(comps)):
            path = os.path.join(comps, fn)
            if fn.endswith(".py") and os.path.isfile(path):
                mod = fn[:-3]
            elif os.path.isfile(os.path.join(path, "__init__.py")):
                mod = fn
            else:
                continue
            if mod == "__init__":
                continue
            if ap.is_core_module(mod, kiln) or (
                    theirs and ap.is_core_module(mod, theirs)):
                self.error("moonraker/components/%s has the name of a "
                           "Moonraker or Kiln OS component, which wins; "
                           "rename it" % (fn,))
            if defines(path, ("load_component",)) and not any(
                    s.split()[0] == mod for s in msections):
                self.warn("moonraker/components/%s: moonraker.conf has no "
                          "[%s] section, so Moonraker doesn't load it"
                          % (fn, mod))

    # kiln_ / ad5x_ names (the plugin manager's reserved_names)
    def check_names(self):
        names = ap.reserved_names(self.dir)
        if not names:
            return
        if self.official or official(self.name, self.dir):
            self.note("official Kiln OS plugin: may use %s names (%s)" % (
                " and ".join(ap.RESERVED_PREFIXES), ", ".join(names)))
            return
        for where in names:
            self.error("%s: names starting with %s are kept for Kiln OS and "
                       "its official plugins; the printer won't enable this "
                       "plugin. Rename it (%s_...)" % (
                           where, " or ".join(ap.RESERVED_PREFIXES),
                           self.name.replace('-', '_')))

    # the plugin's own tests
    def tests(self):
        found = []
        for sub in ("", "tests"):
            base = os.path.join(self.dir, sub)
            if os.path.isdir(base):
                found += [os.path.join(base, fn) for fn in sorted(
                    os.listdir(base)) if re.match(r"test_.*\.py$", fn)]
        if not found:
            self.note("no tests (test_*.py or tests/test_*.py)")
            return
        env = dict(os.environ, KILN_TOOLS=HERE, PYTHONDONTWRITEBYTECODE="1")
        for path in found:
            try:
                res = subprocess.run(
                    [sys.executable, path], cwd=self.dir, env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    timeout=TEST_TIMEOUT)
            except subprocess.TimeoutExpired:
                self.error("%s: no result after %d s" % (self.rel(path),
                                                         TEST_TIMEOUT))
                continue
            out = res.stdout.decode("utf-8", "replace").strip().splitlines()
            last = out[-1] if out else ""
            if res.returncode == 0:
                self.note("%s: passed%s" % (self.rel(path),
                                            " (%s)" % last if last else ""))
            else:
                fails = [l for l in out if "FAIL" in l or "Error" in l]
                self.error("%s failed (exit %d): %s" % (
                    self.rel(path), res.returncode,
                    (fails or [last])[0][:200]))
                if os.environ.get("CHECK_PLUGIN_VERBOSE"):
                    self.lines += ["    " + l for l in out[-30:]]


def main(argv):
    # The plugin manager logs what it ignores; the findings say it
    logging.disable(logging.WARNING)
    args, klippy, run_tests = [], os.environ.get("KLIPPY_DIR"), True
    is_official = False
    it = iter(argv[1:])
    for a in it:
        if a == "--no-tests":
            run_tests = False
        elif a == "--official":
            is_official = True
        elif a == "--klippy":
            klippy = next(it, None)
        elif a in ("-h", "--help"):
            sys.stdout.write(__doc__)
            return 0
        else:
            args.append(a)
    if not args:
        sys.stderr.write("usage: check_plugin.py [--no-tests] [--official] "
                         "[--klippy DIR] PLUGIN_DIR...\n")
        return 2
    if klippy and not os.path.isdir(os.path.join(klippy, "extras")):
        sys.stderr.write("check_plugin.py: %s has no extras/ (give the "
                         "klippy folder)\n" % (klippy,))
        return 2
    rc = 0
    for path in args:
        c = Checker(path, klippy, run_tests, is_official).run()
        for line in c.lines:
            print(line)
        if c.errors:
            print("%s: FAILED (%d error%s, %d warning%s)" % (
                c.name, c.errors, "s" * (c.errors != 1), c.warnings,
                "s" * (c.warnings != 1)))
            rc = 1
        else:
            print("%s: OK (%d warning%s, plugin API %s)" % (
                c.name, c.warnings, "s" * (c.warnings != 1),
                ap.PLUGIN_API_VERSION))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
