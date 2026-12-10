#!/usr/bin/env python3
"""A printer's device.toml (profile_version 2): check it, and make what the
build generates from it (docs/devices.md).

usage: kiln_device.py check DEVICE.toml...
       kiln_device.py json DEVICE.toml          /etc/kiln/device.json
       kiln_device.py get DEVICE.toml KEY       one value for a shell script
       kiln_device.py page DEVICE.toml          the device's docs page

buildroot/board/<device>/device.toml is the one source for what a printer
is: its id, codename, status, maintainers and hardware features. The build
(board/common/post-build.sh) writes from it /etc/kiln/device.json (read by
Moonraker's kiln_os and the update scripts) and os-release's
VERSION_CODENAME; tools/make_swu.sh tags the update with the device id the
root's device.json names. Nothing of it is copied by hand.

Format: kiln-port-kit's profile (profile/devices/template.toml) with
profile_version = 2, which adds to [device] codename, status and
maintainers, makes [features] the feature names below, quoted because
they are dotted ("filament.ifs" = true; true: always there; "runtime":
optional, found at start by the device's probe-features; false or not
listed: never), moves version 1's descriptive [features] strings to
[feature_notes], and adds to [updates] board and hw_revision (the
package's SWUpdate board section and /etc/hwrevision). The other tables
are version 1's and are not checked here (kiln-port-kit does).
An implementation implies its role (IMPLIES): "filament.ifs" = true makes
"filament.lanes" true in device.json, "runtime" makes it at least
"runtime"; a role set false under its implementation is refused.

[klipper] host is the Klipper host the device starts by default:
"klippy" (Python, the default when it isn't there) or "kiln-host" (Kiln's
Rust host, docs/kiln-host.md; only with [kiln] kiln_host = true). The
device's maintainer sets "kiln-host" after their own kiln-host tests; for
an official device the owner approves it. The owner's switch on the
printer beats it either way. device.json has it as klipper_host.

KEY for get: id, codename, name, status, board, hw_revision, klipper_host.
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
# The feature names (docs/devices.md, "Feature names"): dotted, the area
# first (filament, tool, probe, motion, chamber, fan, os ...). A new name
# is added here and to docs/devices.md first, so devices, plugins and
# screens use the same word; a device.toml with a name not listed here is
# refused, one that doesn't list a name doesn't have that feature.
FEATURES = (
    "filament.ifs", "filament.lanes", "tool.multi",
    "probe.bed", "probe.load_cell", "probe.eddy", "probe.tare",
    "safety.nozzle_force",
    "motion.drivers", "motion.current_control", "motion.stall_detect",
    "chamber.heater", "chamber.door", "fan.exhaust", "fan.circulation",
    "power.relay", "net.ethernet", "camera",
    "os.return_stock", "os.boot_recovery", "os.extended_memory",
)
# An implementation and the role it implies: a printer with an IFS has
# filament lanes, one with a load cell or an eddy probe a bed probe
IMPLIES = {
    "filament.ifs": ("filament.lanes",),
    "probe.load_cell": ("probe.bed",),
    "probe.eddy": ("probe.bed",),
}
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
STATUSES = ("official", "community", "experimental")
ID_RE = re.compile(r"^[a-z][a-z0-9]*$")
CODENAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")
# device.json's own format version (its readers check it)
JSON_SCHEMA = 1


class Invalid(Exception):
    pass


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
    feats = data.get("features")
    if not isinstance(feats, dict):
        errs.append("[features] missing")
        feats = {}
    for name, val in feats.items():
        if name in RENAMED:
            errs.append(f"[features] {name}: renamed, \"{RENAMED[name]}\" "
                        "(docs/devices.md, \"Feature names\")")
        elif isinstance(val, dict) and any(n.startswith(name + ".")
                                           for n in FEATURES):
            errs.append(f"[features] {name}.*: quote the dotted name "
                        f"(\"{name}.{next(iter(val), '')}\" = ...)")
        elif name not in FEATURES:
            errs.append(f"[features] {name}: not a feature name (add it to "
                        "FEATURES and docs/devices.md first; a description "
                        "goes in [feature_notes])")
        elif val is not True and val is not False and val != RUNTIME:
            errs.append(f"[features] {name} = {val!r}: true, false or "
                        f"\"{RUNTIME}\"")
    for impl, roles in IMPLIES.items():
        for role in roles:
            if feats.get(impl, False) is not False and \
                    feats.get(role) is False:
                errs.append(f"[features] {role} = false, but {impl} is "
                            f"{feats[impl]!r}: {impl} implies {role}")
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
    kl = data.get("klipper", {})
    host = kl.get("host", HOSTS[0]) if isinstance(kl, dict) else None
    if host not in HOSTS:
        errs.append(f"[klipper] host {host!r}: one of " + ", ".join(HOSTS))
    elif host == "kiln-host" and \
            data.get("kiln", {}).get("kiln_host") is not True:
        errs.append("[klipper] host \"kiln-host\" needs [kiln] kiln_host "
                    "= true (the image has kiln-host)")
    if errs:
        raise Invalid(f"{path}:\n  " + "\n  ".join(errs))
    return data


def klipper_host(data):
    """The Klipper host the device starts by default ([klipper] host)"""
    return data.get("klipper", {}).get("host", HOSTS[0])


def features(data):
    """every feature name: true, false or "runtime"; a name not listed is
    false, an implementation's role at least what the implementation is"""
    feats = data["features"]
    out = {n: feats.get(n, False) for n in FEATURES}
    for impl, roles in IMPLIES.items():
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
        "klipper_host": klipper_host(data),
        "updates": {"board": upd["board"],
                    "hw_revision": upd["hw_revision"]},
    }
    return json.dumps(out, indent=2, sort_keys=True) + "\n"


def get(data, key):
    dev, upd = data["device"], data["updates"]
    vals = {"id": dev["id"], "codename": dev["codename"],
            "name": dev["name"], "status": dev["status"],
            "board": upd["board"], "hw_revision": upd["hw_revision"],
            "klipper_host": klipper_host(data)}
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
    if dev["status"] == "experimental":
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
    if len(argv) < 2 or argv[0] not in ("check", "json", "get", "page"):
        sys.stderr.write(__doc__.split("\n\n")[1] + "\n")
        return 2
    cmd = argv[0]
    try:
        if cmd == "check":
            for p in argv[1:]:
                load(p)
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
