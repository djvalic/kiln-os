#!/usr/bin/env python3
"""A printer's device.toml (profile_version 2): check it, and make what the
build generates from it (docs/devices.md).

usage: kiln_device.py check DEVICE.toml...    (several: no shared id,
                                          codename or "vendor,model")
       kiln_device.py json DEVICE.toml          /etc/kiln/device.json
       kiln_device.py get DEVICE.toml KEY       one value for a shell script
       kiln_device.py page DEVICE.toml          the device's docs page
       kiln_device.py features                  /usr/share/kiln/features.json

buildroot/board/<device>/device.toml is the one source for what a printer
is: its id, codename, status, maintainers and hardware features. The build
(board/common/post-build.sh) writes from it /etc/kiln/device.json (read by
Moonraker's kiln_os and the update scripts) and os-release's
VERSION_CODENAME; tools/make_swu.sh tags the update with the device id the
root's device.json names. Nothing of it is copied by hand.

Format: kiln-port-kit's profile (profile/devices/template.toml) with
profile_version = 2, which adds to [device] codename, status and
maintainers, makes [features] the feature names of the registry
(klipper/common/features.toml, below), quoted because
they are dotted ("filament.ifs" = true; true: always there; "runtime":
optional, found at start by the device's probe-features; false or not
listed: never), moves version 1's descriptive [features] strings to
[feature_notes], and adds to [updates] board and hw_revision (the
package's SWUpdate board section and /etc/hwrevision). The other tables
are version 1's and are not checked here (kiln-port-kit does).
A feature may also be an inline table, { present = true, count = 4 }:
present is the value above, the rest are its parameters, checked against
the registry's; device.json has them as feature_params (plugin.json
"hardware" "params" ask for them). [device] dt_compatible is device.json's
compatible, which plugin.json "devices" matches (plugin API 1.22).
An implementation implies its role (the registry's "implements"):
"filament.ifs" = true makes
"filament.lanes" true in device.json, "runtime" makes it at least
"runtime"; a role set false under its implementation is refused.

[soc] platform names the CPU family the device is built for: its folder
buildroot/platform/NAME/ (docs/devices.md, "Platforms"; "x2600" for the
Ingenic X2600). Required for a device in Kiln's tree (board/<id>/), where
the folder must exist; a profile elsewhere (kiln-port-kit's devices/) may
leave it out. Added within version 2: a file without it is still version 2.

[klipper] host is the Klipper host the device starts by default:
"klippy" (Python, the default when it isn't there) or "kiln-host" (Kiln's
Rust host, docs/kiln-host.md; only with [kiln] kiln_host = true). The
device's maintainer sets "kiln-host" after their own kiln-host tests; for
an official device the owner approves it. The owner's switch on the
printer beats it either way. device.json has it as klipper_host.

[klipper] probe_config (plugin API 1.23) is the stock probe file's path on
the printer, for a device whose printer.cfg includes the probe slot
(probe-active.cfg): Kiln's plugin manager writes that file, with this
include or, when a plugin provides the probe, without it
(docs/plugin-api.md "Probe plugins"). device.json has it as probe_config,
only when set, so the AD5X's device.json stays as it was.

[kiln] root_agent = true: the image runs Kiln's root update agent in its
device mode (S68ad5x-update-agent; docs/devices.md, "Root agent"): the
plugins' root scripts, Moonraker's restart for plugins and, with [updates]
package, Kiln OS updates through the device's own installer
(/usr/lib/kiln/device/os-update). The AD5X's agent always runs in full and
doesn't set it. [updates] package names the format of the device's Kiln OS
update file, published as kiln-os-<version>-<id>-update.<package> (only
"squashfs" today: a system image for the slot that isn't running); it needs
root_agent. device.json has it as updates.package, only when set, so the
AD5X's device.json stays as it was.

[boot] confirm is when a start of Kiln OS counts as working, so the boot
loader doesn't fall back: "ssh" (the default: SSH is up) or
"printer-stack" (a floor of checks at every start, and Moonraker and
Klipper answering at the first start of a new release; docs/boot-slots.md,
"Boot confirmation"). The build writes it into /etc/kiln/health.conf, not
device.json, so the AD5X's device.json stays as it was.

KEY for get: id, codename, name, status, board, hw_revision, klipper_host,
platform, root_agent ("true" or "false"), package ("" when unset),
chainload_cmdline, vendor_kernel_runs_recovery, vendor_kernel_runs_main,
confirm, asset_prefix ("" when unset).
[release] asset_prefix is the maker and model in the device's release
file names,
kiln-os-<version>-<asset_prefix>-update.zip ("flashforge-ad5x"): lower
case words joined by "-", ending in "-<id>", one per printer. Required
for a device in Kiln's tree, like [soc] platform; tools/release.sh reads
it with get, and device.json has it as release.asset_prefix, which
Moonraker's kiln_os reads to find the printer's update file
(docs/releasing.md, "File names").

Python 3.11 or newer (tomllib), standard library only: the build runs it
with Buildroot's host Python. Exit codes: 0 fine, 1 invalid, 2 usage or
a file that can't be read.
"""
import json
import pathlib
import re
import sys
import tomllib

PROFILE_VERSION = 2
# The feature names (docs/devices.md, "Feature names") are the registry,
# klipper/common/features.toml: dotted, the area first (filament, tool,
# probe, motion, chamber, fan, os ...), each with its parameters, whether
# it is an implementation of a role and whether an owner can add it. A new
# name is added there first, so devices, plugins and screens use the same
# word; a device.toml with a name not listed there is refused, one that
# doesn't list a name doesn't have that feature. KILN_FEATURES_TOML points
# at another registry (tests).
REGISTRY = pathlib.Path(__file__).resolve().parents[3] / "klipper" / \
    "common" / "features.toml"
REGISTRY_VERSION = 1
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
PARAM_TYPES = ("int", "number", "string", "bool", "list")
# The first draft's short names, never published (device.json and Kiln's
# API 1.20 have the dotted names only): refused with the name to use
RENAMED = {
    "ifs": "filament.ifs", "tool_changer": "tool.multi",
    "load_cell": "probe.load_cell", "eddy_probe": "probe.eddy",
    "tmc_drivers": "motion.drivers", "chamber_heater": "chamber.heater",
    "chamber_fans": "fan.exhaust and fan.circulation",
    "power_relay": "power.relay", "ethernet": "net.ethernet",
    "return_stock": "os.return_stock", "boot_recovery": "os.boot_recovery",
    "extended_memory": "os.extended_memory",
}
RUNTIME = "runtime"
# [klipper] host: the Klipper hosts a device may start by default
HOSTS = ("klippy", "kiln-host")
# [boot] confirm: when a start counts as working (/etc/kiln/health.conf,
# docs/boot-slots.md "Boot confirmation"); the first is the default
CONFIRMS = ("ssh", "printer-stack")
STATUSES = ("official", "community", "experimental")
# [updates] package: the formats a device's Kiln OS update file may have
# (docs/devices.md, "Root agent"); the AD5X's zip and swu keep their names
PACKAGES = ("squashfs",)
ID_RE = re.compile(r"^[a-z][a-z0-9]*$")
# [release] asset_prefix: maker and model, "flashforge-ad5x"
ASSET_PREFIX_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)+$")
# [soc] platform: buildroot/platform/NAME/ (docs/devices.md, "Platforms")
PLATFORM_RE = ID_RE
CODENAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")
# device.json's own format version (its readers check it); fields are
# only added within it (compatible and feature_params in 1.22)
JSON_SCHEMA = 1
COMPATIBLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*,[a-z0-9][a-z0-9_.-]*$")
PARAM_CHECK = {
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float))
    and not isinstance(v, bool),
    "string": lambda v: isinstance(v, str),
    "bool": lambda v: isinstance(v, bool),
    "list": lambda v: isinstance(v, list),
}


class Invalid(Exception):
    pass


def _since_ok(val):
    return isinstance(val, str) and re.match(r"^\d+\.\d+$", val) is not None


def load_registry(path=None):
    """The feature registry: name -> {meaning, params, implements, since,
    addable}, in the file's order; Invalid with every problem found.
    params: name -> a type from PARAM_TYPES or a list of allowed words;
    implements: the roles an implementation gives ([] for a role);
    addable: False when the entry doesn't say (a new name hides a plugin
    rather than promise a part nobody can fit)."""
    import os
    path = pathlib.Path(path or os.environ.get("KILN_FEATURES_TOML")
                        or REGISTRY)
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise Invalid(f"{path}: not TOML: {e}") from None
    errs = []
    if data.get("registry_version") != REGISTRY_VERSION:
        errs.append(f"registry_version is {data.get('registry_version')!r}, "
                    f"not {REGISTRY_VERSION}")
    out = {}
    for name, ent in data.items():
        if name == "registry_version":
            continue
        if not isinstance(ent, dict) or not NAME_RE.match(name):
            errs.append(f"{name}: not a feature entry (a quoted dotted "
                        "name and its table)")
            continue
        unknown = sorted(set(ent) - {"meaning", "params", "implements",
                                     "since", "addable", "alias_of",
                                     "deprecated_by"})
        if unknown:
            errs.append(f"{name}: unknown keys {', '.join(unknown)}")
        if not isinstance(ent.get("meaning"), str) or not ent["meaning"]:
            errs.append(f"{name}: meaning missing")
        if not _since_ok(ent.get("since")):
            errs.append(f"{name}: since {ent.get('since')!r}: the plugin "
                        "API version that added it (major.minor)")
        addable = ent.get("addable", False)
        if not isinstance(addable, bool):
            errs.append(f"{name}: addable {addable!r}: true or false")
        params = ent.get("params", {})
        if not isinstance(params, dict):
            errs.append(f"{name}: params: a table of name = type")
            params = {}
        for pname, ptype in params.items():
            if pname == "present":
                errs.append(f"{name}: params: present is not a parameter")
            elif isinstance(ptype, list):
                if not ptype or not all(isinstance(w, str) and w
                                        for w in ptype):
                    errs.append(f"{name}: params {pname}: a list of words")
            elif ptype not in PARAM_TYPES:
                errs.append(f"{name}: params {pname} = {ptype!r}: one of "
                            + ", ".join(PARAM_TYPES) + " or a list of words")
        impl = ent.get("implements", [])
        if not isinstance(impl, list) or \
                not all(isinstance(r, str) for r in impl):
            errs.append(f"{name}: implements: a list of feature names")
            impl = []
        out[name] = {"meaning": ent.get("meaning", ""),
                     "params": dict(params), "implements": list(impl),
                     "since": ent.get("since", ""),
                     "addable": addable is True}
    for name, ent in out.items():
        for role in ent["implements"]:
            if role not in out:
                errs.append(f"{name}: implements {role}, which is not in "
                            "the registry")
            elif out[role]["implements"]:
                errs.append(f"{name}: implements {role}, which is an "
                            "implementation itself")
    if errs:
        raise Invalid(f"{path}:\n  " + "\n  ".join(errs))
    return out


_REGISTRY = {}


def registry():
    """The default registry (REGISTRY or KILN_FEATURES_TOML), read once"""
    if "r" not in _REGISTRY:
        _REGISTRY["r"] = load_registry()
    return _REGISTRY["r"]


def __getattr__(attr):
    # FEATURES (every name, the registry's order) and IMPLIES (an
    # implementation -> the roles it gives), from the registry
    if attr == "FEATURES":
        return tuple(registry())
    if attr == "IMPLIES":
        return {n: tuple(e["implements"]) for n, e in registry().items()
                if e["implements"]}
    raise AttributeError(attr)


def features_json(reg=None):
    """/usr/share/kiln/features.json: the registry for readers on the
    printer (the plugin manager's "addable"); the same bytes each time"""
    reg = registry() if reg is None else reg
    out = {"registry_version": REGISTRY_VERSION,
           "features": {n: {k: v for k, v in e.items()
                            if k != "implements" or v}
                        for n, e in reg.items()}}
    return json.dumps(out, indent=2, sort_keys=True) + "\n"


def load(path):
    """The parsed device.toml; Invalid with every problem found."""
    path = pathlib.Path(path)
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise Invalid(f"{path}: not TOML: {e}") from None
    errs = []
    if data.get("profile_version") != PROFILE_VERSION:
        errs.append(f"profile_version is {data.get('profile_version')!r}, "
                    f"not {PROFILE_VERSION}")
    dev = data.get("device", {})
    did = dev.get("id")
    if not isinstance(did, str) or not ID_RE.match(did):
        errs.append(f"[device] id {did!r}: lower case letters and digits")
    elif path.parent.name not in (did, "devices") and \
            path.parent.parent.name == "board":
        errs.append(f"[device] id {did!r} is not its folder's name "
                    f"({path.parent.name})")
    code = dev.get("codename")
    if not isinstance(code, str) or not CODENAME_RE.match(code):
        errs.append(f"[device] codename {code!r}: letters and digits "
                    "(os-release VERSION_CODENAME)")
    if dev.get("status") not in STATUSES:
        errs.append(f"[device] status {dev.get('status')!r}: one of "
                    + ", ".join(STATUSES))
    mt = dev.get("maintainers")
    if not isinstance(mt, list) or not mt or \
            not all(isinstance(m, str) and m for m in mt):
        errs.append("[device] maintainers: a list of names, at least one")
    if not isinstance(dev.get("name"), str) or not dev.get("name"):
        errs.append("[device] name missing")
    try:
        reg = registry()
    except (Invalid, OSError) as e:
        raise Invalid(f"{path}: the feature registry can't be read: "
                      f"{e}") from None
    names = tuple(reg)
    implies = {n: e["implements"] for n, e in reg.items() if e["implements"]}
    feats = data.get("features")
    if not isinstance(feats, dict):
        errs.append("[features] missing")
        feats = {}
    for name, val in feats.items():
        if name in RENAMED:
            errs.append(f"[features] {name}: renamed, \"{RENAMED[name]}\" "
                        "(docs/devices.md, \"Feature names\")")
        elif isinstance(val, dict) and any(n.startswith(name + ".")
                                           for n in names):
            errs.append(f"[features] {name}.*: quote the dotted name "
                        f"(\"{name}.{next(iter(val), '')}\" = ...)")
        elif name not in names:
            errs.append(f"[features] {name}: not a feature name (add it to "
                        "klipper/common/features.toml and docs/devices.md "
                        "first; a description "
                        "goes in [feature_notes])")
        elif isinstance(val, dict):
            errs += param_errors(name, val, reg[name]["params"])
        elif val is not True and val is not False and val != RUNTIME:
            errs.append(f"[features] {name} = {val!r}: true, false, "
                        f"\"{RUNTIME}\" or {{ present = ..., parameters }}")
    for impl, roles in implies.items():
        for role in roles:
            if present(feats.get(impl, False)) is not False and \
                    present(feats.get(role)) is False:
                errs.append(f"[features] {role} = false, but {impl} is "
                            f"{present(feats[impl])!r}: {impl} implies "
                            f"{role}")
    comp = compatible(data)
    if not isinstance(comp, list) or not comp or not all(
            isinstance(c, str) and COMPATIBLE_RE.match(c) for c in comp):
        errs.append(f"[device] dt_compatible {comp!r}: a list of "
                    "\"vendor,model\" strings, the printer's first "
                    "(device.json compatible)")
    notes = data.get("feature_notes", {})
    if not isinstance(notes, dict) or \
            not all(isinstance(v, str) for v in notes.values()):
        errs.append("[feature_notes]: strings only")
    upd = data.get("updates", {})
    board = upd.get("board")
    if board != did:
        errs.append(f"[updates] board {board!r}: the device id ({did!r}), "
                    "the update package's SWUpdate board section")
    hw = upd.get("hw_revision")
    if not isinstance(hw, str) or not re.match(r"^[0-9][0-9.]*$", hw):
        errs.append(f"[updates] hw_revision {hw!r}: a revision such as "
                    "\"1.0\" (/etc/hwrevision)")
    errs += platform_errors(path, data)
    errs += release_errors(path, data)
    kl = data.get("klipper", {})
    host = kl.get("host", HOSTS[0]) if isinstance(kl, dict) else None
    if host not in HOSTS:
        errs.append(f"[klipper] host {host!r}: one of " + ", ".join(HOSTS))
    elif host == "kiln-host" and \
            data.get("kiln", {}).get("kiln_host") is not True:
        errs.append("[klipper] host \"kiln-host\" needs [kiln] kiln_host "
                    "= true (the image has kiln-host)")
    probe = kl.get("probe_config") if isinstance(kl, dict) else None
    if probe is not None and not (
            isinstance(probe, str) and probe.startswith("/")
            and probe.endswith(".cfg") and "\n" not in probe):
        errs.append(f"[klipper] probe_config {probe!r}: the stock probe "
                    "file's absolute path on the printer (.cfg)")
    errs += agent_errors(data)
    boot = data.get("boot", {})
    conf = boot.get("confirm", CONFIRMS[0]) if isinstance(boot, dict) \
        else None
    if conf not in CONFIRMS:
        errs.append(f"[boot] confirm {conf!r}: one of " + ", ".join(CONFIRMS))
    if errs:
        raise Invalid(f"{path}:\n  " + "\n  ".join(errs))
    return data


def platform_errors(path, data):
    """[soc] platform: a name, and in Kiln's tree (board/<id>/device.toml)
    required, with its folder buildroot/platform/NAME/"""
    soc = data.get("soc", {})
    plat = soc.get("platform") if isinstance(soc, dict) else None
    in_tree = path.parent.parent.name == "board"
    if plat is None:
        return ["[soc] platform missing: the CPU family's folder name in "
                "buildroot/platform/ (docs/devices.md, \"Platforms\")"] \
            if in_tree else []
    if not isinstance(plat, str) or not PLATFORM_RE.match(plat):
        return [f"[soc] platform {plat!r}: lower case letters and digits "
                "(buildroot/platform/NAME/)"]
    folder = path.parent.parent.parent / "platform" / plat
    if in_tree and not folder.is_dir():
        return [f"[soc] platform {plat!r}: no folder platform/{plat}/ "
                "next to board/"]
    return []


def release_errors(path, data):
    """[release] asset_prefix: maker and model, ending in the device id;
    required in Kiln's tree (board/<id>/device.toml)"""
    rel = data.get("release", {})
    if not isinstance(rel, dict):
        return ["[release]: a table"]
    pre = rel.get("asset_prefix")
    if pre is None:
        return ["[release] asset_prefix missing: maker and model for the "
                "release file names (\"flashforge-ad5x\")"] \
            if path.parent.parent.name == "board" else []
    did = data.get("device", {}).get("id")
    if not isinstance(pre, str) or not ASSET_PREFIX_RE.match(pre) or \
            not pre.endswith(f"-{did}"):
        return [f"[release] asset_prefix {pre!r}: maker and model in lower "
                f"case joined by \"-\", ending in the device id "
                f"(\"maker-{did}\")"]
    return []


def asset_prefix(data):
    """[release] asset_prefix, "" when unset"""
    rel = data.get("release", {})
    return rel.get("asset_prefix", "") if isinstance(rel, dict) else ""


def agent_errors(data):
    """[kiln] root_agent and [updates] package (docs/devices.md, "Root
    agent")"""
    errs = []
    kiln = data.get("kiln", {})
    agent = kiln.get("root_agent", False) if isinstance(kiln, dict) \
        else False
    if not isinstance(agent, bool):
        errs.append(f"[kiln] root_agent {agent!r}: true or false")
    if agent is True and data.get("device", {}).get("id") == "ad5x":
        errs.append("[kiln] root_agent: the AD5X's agent always runs in "
                    "full; the key is for other printers")
    upd = data.get("updates", {})
    pkg = upd.get("package") if isinstance(upd, dict) else None
    if pkg is not None:
        if pkg not in PACKAGES:
            errs.append(f"[updates] package {pkg!r}: one of "
                        + ", ".join(PACKAGES))
        elif agent is not True:
            errs.append("[updates] package needs [kiln] root_agent = true "
                        "(the agent installs the update)")
    return errs


def root_agent(data):
    """[kiln] root_agent: the image runs the root agent's device mode"""
    kiln = data.get("kiln", {})
    return isinstance(kiln, dict) and kiln.get("root_agent") is True


def present(val):
    """A [features] value's presence: true, false or "runtime" (an
    inline table's present)"""
    if isinstance(val, dict):
        return val.get("present")
    return val


def param_errors(name, val, params):
    """What is wrong with a feature's inline table { present = ...,
    parameters } against the registry's parameters"""
    errs = []
    pres = val.get("present")
    if pres is not True and pres is not False and pres != RUNTIME:
        errs.append(f"[features] {name}: present {pres!r}: true, false or "
                    f"\"{RUNTIME}\"")
    for key, v in val.items():
        if key == "present":
            continue
        want = params.get(key)
        if want is None:
            errs.append(f"[features] {name}: {key} is not one of its "
                        "parameters (klipper/common/features.toml)")
        elif isinstance(want, list):
            if v not in want:
                errs.append(f"[features] {name}: {key} = {v!r}: one of "
                            + ", ".join(want))
        elif not PARAM_CHECK[want](v):
            errs.append(f"[features] {name}: {key} = {v!r}: {want}")
    return errs


def compatible(data):
    """device.json compatible: [device] dt_compatible (the device tree's
    compatible list), the printer's own "vendor,model" first; plugin.json
    "devices" matches any of them"""
    return data.get("device", {}).get("dt_compatible")


def clashes(datas):
    """Problems between printers: two device.toml files with the same id,
    codename (either case), own "vendor,model" (dt_compatible's first) or
    release asset_prefix.
    The id names the update package each printer accepts and, for a
    second device on, its file names (docs/devices.md "Device ids"), so
    two printers must never share one."""
    errs, seen = [], {}
    for path, data in datas:
        dev = data.get("device", {})
        dtc = dev.get("dt_compatible") or [None]
        for what, val in (("id", dev.get("id")),
                          ("codename", str(dev.get("codename")).lower()),
                          ("dt_compatible", dtc[0]),
                          ("asset_prefix", asset_prefix(data) or None)):
            if val is None:
                continue
            other = seen.setdefault((what, val), path)
            if other != path:
                table = "release" if what == "asset_prefix" else "device"
                errs.append(f"{path}: [{table}] {what} {val!r} is "
                            f"{other}'s already")
    return errs


def feature_params(data):
    """feature -> its parameters, for the features device.toml gives
    parameters ({ present = true, count = 4 })"""
    out = {}
    for name, val in data["features"].items():
        if isinstance(val, dict):
            ps = {k: v for k, v in val.items() if k != "present"}
            if ps:
                out[name] = ps
    return out


def klipper_host(data):
    """The Klipper host the device starts by default ([klipper] host)"""
    return data.get("klipper", {}).get("host", HOSTS[0])


def features(data):
    """every feature name: true, false or "runtime"; a name not listed is
    false, an implementation's role at least what the implementation is"""
    feats = data["features"]
    reg = registry()
    out = {n: present(feats.get(n, False)) for n in reg}
    for impl, e in reg.items():
        roles = e["implements"]
        for role in roles:
            if out[role] is not True and out[impl] is not False:
                out[role] = out[impl]
    return out


def device_json(data):
    """/etc/kiln/device.json: the same bytes for the same device.toml"""
    dev, upd = data["device"], data["updates"]
    out = {
        "schema": JSON_SCHEMA,
        "id": dev["id"],
        "codename": dev["codename"],
        "name": dev["name"],
        "status": dev["status"],
        "maintainers": list(dev["maintainers"]),
        "features": features(data),
        # plugin API 1.22: what plugin.json "devices" matches, and the
        # features' parameters ("hardware" "params")
        "compatible": list(compatible(data)),
        "feature_params": feature_params(data),
        "klipper_host": klipper_host(data),
        "updates": {"board": upd["board"],
                    "hw_revision": upd["hw_revision"]},
    }
    # Only when set (a device whose agent installs its updates): the
    # AD5X's device.json stays the same bytes
    if upd.get("package") is not None:
        out["updates"]["package"] = upd["package"]
    # plugin API 1.23, only when set: the stock probe file of the probe
    # slot (docs/plugin-api.md "Probe plugins")
    probe = data.get("klipper", {}).get("probe_config")
    if probe is not None:
        out["probe_config"] = probe
    # The release file names' maker and model (Moonraker's kiln_os looks
    # for kiln-os-TAG-PREFIX-update.* first, then the old name)
    if asset_prefix(data):
        out["release"] = {"asset_prefix": asset_prefix(data)}
    return json.dumps(out, indent=2, sort_keys=True) + "\n"


def get(data, key):
    dev, upd = data["device"], data["updates"]
    boot = data.get("boot", {})
    vals = {"id": dev["id"], "codename": dev["codename"],
            "name": dev["name"], "status": dev["status"],
            "board": upd["board"], "hw_revision": upd["hw_revision"],
            "klipper_host": klipper_host(data),
            "platform": data.get("soc", {}).get("platform", ""),
            "root_agent": "true" if root_agent(data) else "false",
            "package": upd.get("package", ""),
            # what Kiln's kernel's command line adds when it is chainloaded,
            # by the main OS and the recovery OS ([boot.kernel]
            # chainload_cmdline: the Creator 5's console rotation); empty
            # without one
            "chainload_cmdline": boot.get("kernel", {}).get(
                "chainload_cmdline", ""),
            # whether the recovery OS does its job on the vendor kernel
            # ([boot.vendor_kernel] runs_recovery_os; true unless false)
            "vendor_kernel_runs_recovery":
                "false" if boot.get("vendor_kernel", {}).get(
                    "runs_recovery_os") is False else "true",
            # whether the main OS runs on the vendor kernel, or only
            # chainloads Kiln's ([boot.vendor_kernel] runs_main_os; true
            # unless false)
            "vendor_kernel_runs_main":
                "false" if boot.get("vendor_kernel", {}).get(
                    "runs_main_os") is False else "true",
            # when a start counts as working ([boot] confirm: "ssh" or
            # "printer-stack"); the build's /etc/kiln/health.conf, not
            # device.json
            "confirm": boot.get("confirm", CONFIRMS[0]),
            # the release file names' maker and model ([release]
            # asset_prefix); empty without one
            "asset_prefix": asset_prefix(data)}
    if key not in vals:
        raise KeyError(key)
    return vals[key]


def page(data):
    """The device's docs page (docs/<device>/device.md), Markdown"""
    dev = data["device"]
    notes = data.get("feature_notes", {})
    status = data.get("kiln", {}).get("status", {})
    word = {True: "yes", False: "no", RUNTIME: "found at start"}
    lines = [
        f"# {dev['name']}",
        "",
        "Generated from `buildroot/board/"
        f"{dev['id']}/device.toml` by `buildroot/board/common/"
        f"kiln_device.py page`; edit that file, not this one.",
        "",
    ]
    if dev["status"] == "experimental" and \
            data.get("updates", {}).get("package"):
        # Its update file is in each release (the update builder; for the
        # Neptune 4 Max tools/release.sh --neptune4max), off on a printer
        # until its owner turns updates on
        lines += [
            "**Experimental.** Kiln OS is in bring-up on this printer: no "
            "install files are published for it; each release carries its "
            "update file, installed only where the printer's owner turned "
            "updates on, and nothing here is for a printer you rely on "
            "(`docs/devices.md`, \"Status\").",
            "",
        ]
    elif dev["status"] == "experimental":
        lines += [
            "**Experimental.** Kiln OS is in bring-up on this printer: no "
            "install or update files are published for it, and nothing here "
            "is for a printer you rely on (`docs/devices.md`, \"Status\").",
            "",
        ]
    lines += [
        "| | |",
        "|---|---|",
        f"| Device id | `{dev['id']}` |",
        f"| Codename | `{dev['codename']}` (os-release `VERSION_CODENAME`) |",
        f"| Status | {dev['status']} |",
        f"| Maintainers | {', '.join(dev['maintainers'])} |",
        f"| Klipper host by default | `{klipper_host(data)}` "
        "(`docs/kiln-host.md`) |",
        f"| Platform | `{data.get('soc', {}).get('platform', '')}` "
        "(`buildroot/platform/`, `docs/devices.md`) |",
        "",
        "## Features",
        "",
        "| Feature | | Notes |",
        "|---|---|---|",
    ]
    for n, val in features(data).items():
        note = notes.get(n, "").replace("|", "\\|")
        lines.append(f"| `{n}` | {word[val]} | {note} |")
    if status:
        lines += ["", "## Port stages", "", "| Stage | |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in status.items()]
    return "\n".join(lines) + "\n"


def main(argv):
    if not argv or argv[0] not in ("check", "json", "get", "page",
                                   "features") or \
            (len(argv) < 2 and argv[0] != "features"):
        sys.stderr.write(__doc__.split("\n\n")[1] + "\n")
        return 2
    cmd = argv[0]
    try:
        if cmd == "features":
            sys.stdout.write(features_json(
                load_registry(argv[1]) if len(argv) > 1 else None))
            return 0
        if cmd == "check":
            datas = [(p, load(p)) for p in argv[1:]]
            errs = clashes(datas)
            if errs:
                raise Invalid("; ".join(errs))
            return 0
        data = load(argv[1])
        if cmd == "json":
            sys.stdout.write(device_json(data))
        elif cmd == "page":
            sys.stdout.write(page(data))
        else:
            if len(argv) != 3:
                sys.stderr.write("kiln_device: get DEVICE.toml KEY\n")
                return 2
            print(get(data, argv[2]))
    except Invalid as e:
        sys.stderr.write(f"kiln_device: {e}\n")
        return 1
    except KeyError as e:
        sys.stderr.write(f"kiln_device: no key {e}\n")
        return 2
    except OSError as e:
        sys.stderr.write(f"kiln_device: {e}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
