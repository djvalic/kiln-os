#!/usr/bin/env python3
"""Write unit.cfg (per-printer calibration) from the stock settings file.

usage: ad5x_unit_cfg.py [SETTINGS_JSON] [-o unit.cfg]
       ad5x_unit_cfg.py --printer creator5 [STOCK_DIR] [-o unit.cfg]
       ad5x_unit_cfg.py --printer creator5 --save-config [STOCK_DIR]

The AD5X (the default): the stock app keeps each printer's calibration in
/usr/prog/config/Adventurer5M.json. With no file (or a missing one) the
stock defaults are written.

The Creator 5 (docs/creator5/start-scripts.md): stock keeps it on userdata
(STOCK_DIR: /data on an installed printer), in its Klipper printer.cfg's
SAVE_CONFIG block and in firmwareRes/config/*.json. unit.cfg gets the
numbers under Kiln's names: the tools' measured positions and Z offsets
and the four tool docks (for creator5_toolchange) as variables, the
hotends' PID values over creator5.cfg's, and stock's input
shaper and bed heater PID as data only (commented-out sections: not
active, each with how to turn it on). --save-config prints a SAVE_CONFIG
block for Kiln's printer.cfg instead (the bed mesh as the "default"
profile), or nothing. Only
numbers (and the shaper and mesh types, from Klipper's lists) move, each
checked; stock's files are only read, never copied. Without STOCK_DIR: the
image's default (zeros, no PID).

Runs on the laptop and on the printer (installed as /usr/bin/ad5x-unit-cfg;
S05ad5x-data runs it at first boot).
"""
import argparse
import configparser
import json
import math
import os
import sys

# (variable, settings section, key, meaning)
FIELDS = [
    ("z_offset", "leftExtruderOffset", "zProbeOffset",
     "Z offset tuned on the screen; applied at print start"),
    ("cut_x_offset", "leftExtruderOffset", "CutXOffset",
     "cutter position, X (cut at X -2.5 + this)"),
    ("cut_y_offset", "leftExtruderOffset", "CutYOffset",
     "cutter position, Y (cut at Y -7.5 + this)"),
    ("x_offset", "leftExtruderOffset", "xOffset",
     "purge box position, X"),
    ("y_offset", "leftExtruderOffset", "yOffset",
     "purge box position, Y"),
]


def read_settings(path):
    if not path:
        return {}, "stock defaults (no settings file)"
    try:
        with open(path) as f:
            return json.load(f), path
    except (OSError, ValueError) as e:
        print("ad5x_unit_cfg: %s: %s; using stock defaults" % (path, e),
              file=sys.stderr)
        return {}, "stock defaults (%s unreadable)" % path


def render_unit(title, source, macro, rows, extra=""):
    """unit.cfg's form, every printer's: a header, a macro of variables
    (each after a comment: where it is from, what it is) that prints them,
    then EXTRA (the printer's own sections). ROWS: (variable, comment,
    value)."""
    out = [
        "# Per-printer calibration, from %s." % title,
        "# Source: %s" % source,
        "# Written by ad5x-unit-cfg; edit by hand if needed (it is only",
        "# generated when this file doesn't exist).",
        "[gcode_macro %s]" % macro,
        "description: Per-printer calibration values (read by other macros)",
    ]
    for var, comment, value in rows:
        out.append("# %s" % comment)
        out.append("variable_%s: %s" % (var, round(value, 4)))
    out += ["gcode:", "  RESPOND MSG=\"unit: %s\"" % ", ".join(
        "%s={%s}" % (v, v)
        for v, _, _ in rows), ""]
    return "\n".join(out) + extra


def render(settings, source):
    """The AD5X's unit.cfg"""
    rows = []
    for var, section, key, meaning in FIELDS:
        value = settings.get(section, {}).get(key, 0.0)
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0.0
        rows.append((var, "%s.%s: %s" % (section, key, meaning), value))
    return render_unit("the stock settings file", source, "_AD5X_UNIT", rows)


# --- the Creator 5 ----------------------------------------------------------

C5_MACRO = "_KILN_UNIT"
C5_JSON_DIR = os.path.join("firmwareRes", "config")
C5_PRINTER_CFG = os.path.join("config", "printer.cfg")
HOTENDS = ("extruder", "extruder1", "extruder2", "extruder3")
AXES = ("x", "y", "z")
# Klipper's (klippy/extras/shaper_defs.py, bed_mesh.py)
SHAPERS = ("zv", "mzv", "zvd", "ei", "2hump_ei", "3hump_ei")
MESH_ALGOS = ("lagrange", "bicubic")
SAVE_CONFIG_HEAD = (
    "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
    "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n"
    "#*#\n")

# (variable, stock file, key, meaning). Stock counts its tools 1-4 in
# zoffset.json and 0-3 in extruder.json; Kiln's are T0-T3 (extruder,
# extruder1-3).
C5_FIELDS = (
    [("z_offset", "general.json", "zAxisOffset",
      "Z offset set on stock's screen")]
    + [("z_offset_t%d" % t, "zoffset.json", "z_offset_t%d" % (t + 1),
        "tool %d's Z offset set on stock's screen" % t) for t in range(4)]
    + [("t%d_%s" % (t, a), "extruder.json", "t%d_offset_%s" % (t, a),
        "tool %d's nozzle position from stock's tool calibration, %s"
        % (t, a.upper())) for t in range(4) for a in AXES]
    + [("station_%s" % a, "extruder.json", "%s_station_pos" % a,
        "stock's tool calibration reference position, %s" % a.upper())
       for a in AXES]
    + [("probe_z_offset", "printer.cfg", "[probe] z_offset",
        "probe Z offset from stock's SAVE_CONFIG")])


def warn(msg):
    print("ad5x_unit_cfg: %s" % msg, file=sys.stderr)


def number(text, lo, hi):
    """A finite number in [lo, hi], else None"""
    if isinstance(text, bool):
        return None
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or not lo <= v <= hi:
        return None
    return v


def integer(text, lo, hi):
    try:
        v = int(str(text).strip())
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def read_json_lead(path):
    """Stock's JSON files: one object, then a /* comment */. {} when
    missing or unreadable."""
    try:
        with open(path, errors="replace") as f:
            text = f.read()
    except OSError:
        return {}
    try:
        obj, _ = json.JSONDecoder().raw_decode(text.lstrip())
    except ValueError as e:
        warn("%s: %s; left out" % (path, e))
        return {}
    return obj if isinstance(obj, dict) else {}


def read_save_config(path):
    """The SAVE_CONFIG block of a Klipper printer.cfg, as a ConfigParser
    (empty when there is none)"""
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    try:
        with open(path, errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return cp
    block, inside = [], False
    for line in lines:
        if not inside:
            inside = line.startswith("#*# <") and "SAVE_CONFIG" in line
            continue
        if not line.startswith("#*#"):
            break
        line = line[4:] if line.startswith("#*# ") else line[3:]
        if block or line.startswith("["):   # past the header's lines
            block.append(line)
    try:
        cp.read_string("\n".join(block))
    except configparser.Error as e:
        warn("%s: SAVE_CONFIG block: %s; left out" % (path, e))
        return configparser.RawConfigParser(strict=False, interpolation=None)
    return cp


def stock_values(stock, sc):
    """{variable: value} for the unit macro"""
    files, vals = {}, {}
    for var, fname, key, _ in C5_FIELDS:
        if fname == "printer.cfg":
            raw = sc.get("probe", "z_offset", fallback=None) \
                if sc.has_section("probe") else None
        else:
            if fname not in files:
                files[fname] = read_json_lead(
                    os.path.join(stock, C5_JSON_DIR, fname))
            raw = files[fname].get(key)
        if raw is None:
            continue
        v = number(raw, -1000., 1000.)
        if v is None:
            warn("%s %s: %r is no number in range; left out"
                 % (fname, key, raw))
            continue
        vals[var] = v
    return vals


# The tool docks: stock's calibrated position of each (extruder.json; tool
# 0's keys have no number). Imported only as a set of four that looks like
# the docks (docs/creator5/stock-klipper.md "Tool docks": X about 297, Y
# about 56/105/155/205, measured on a Creator 5 Pro), else left out with
# the reason: creator5_toolchange then refuses a change.
DOCK_KEYS = [("x_check_pos%s" % ("%d" % t if t else ""),
              "y_check_pos%s" % ("%d" % t if t else "")) for t in range(4)]
DOCK_X = (285., 310.)       # the docks' band in X (Kiln's X max is 310)
DOCK_Y = (20., 250.)
DOCK_X_SPREAD = 5.          # the four docks' X, at most this apart
DOCK_PITCH = (40., 60.)     # Y from one dock to the next


def stock_docks(stock):
    """[(variable, comment, value)] of the four docks, or [] (a warning
    says why)"""
    ext = read_json_lead(os.path.join(stock, C5_JSON_DIR, "extruder.json"))
    if not any(k in ext for pair in DOCK_KEYS for k in pair):
        if ext:
            warn("extruder.json: no dock positions; docks left out")
        return []
    xs, ys = [], []
    for kx, ky in DOCK_KEYS:
        x, y = number(ext.get(kx), *DOCK_X), number(ext.get(ky), *DOCK_Y)
        if x is None or y is None:
            warn("extruder.json %s, %s: %r, %r not a dock position (X %g-%g,"
                 " Y %g-%g); docks left out" % (kx, ky, ext.get(kx),
                                               ext.get(ky), DOCK_X[0],
                                               DOCK_X[1], DOCK_Y[0],
                                               DOCK_Y[1]))
            return []
        xs.append(x)
        ys.append(y)
    if max(xs) - min(xs) > DOCK_X_SPREAD:
        warn("extruder.json docks: X %s more than %g mm apart; docks left out"
             % (", ".join("%g" % x for x in xs), DOCK_X_SPREAD))
        return []
    pitch = [b - a for a, b in zip(ys, ys[1:])]
    if not all(DOCK_PITCH[0] <= d <= DOCK_PITCH[1] for d in pitch):
        warn("extruder.json docks: Y %s not rising %g-%g mm a dock; docks"
             " left out" % (", ".join("%g" % y for y in ys), DOCK_PITCH[0],
                            DOCK_PITCH[1]))
        return []
    rows = []
    for t, (kx, ky) in enumerate(DOCK_KEYS):
        for a, key, v in (("x", kx, xs[t]), ("y", ky, ys[t])):
            rows.append(("dock_%s_t%d" % (a, t),
                         "extruder.json %s: tool %d's dock from stock's"
                         " calibration, %s (creator5_toolchange)"
                         % (key, t, a.upper()), v))
    return rows


def stock_pid(sc, heater):
    """(kp, ki, kd) of a heater in stock's SAVE_CONFIG, or None"""
    if not sc.has_section(heater):
        return None
    if sc.get(heater, "control", fallback="pid").strip() != "pid":
        return None
    pid = [number(sc.get(heater, "pid_k" + k, fallback=None), 0., 10000.)
           for k in "pid"]
    if None in pid or pid[0] == 0.:
        warn("[%s]: PID values not usable; left out" % heater)
        return None
    return tuple(pid)


def hotend_pids(sc):
    """[(hotend, kp, ki, kd)] from stock's SAVE_CONFIG"""
    out = []
    for h in HOTENDS:
        pid = stock_pid(sc, h)
        if pid:
            out.append((h,) + pid)
    return out


def data_only(intro, section, opts):
    """A section written commented out: kept as data, not active"""
    out = "\n" + "".join("# %s\n" % ln for ln in intro)
    out += "#[%s]\n" % section
    out += "".join("#%s: %s\n" % (k, v) for k, v in opts)
    return out


SHAPER_INTRO = (
    "Stock's input shaper (its SAVE_CONFIG), kept as data only: NOT active",
    "(measured under stock's motor control). To use it, remove the \"#\" in",
    "front of the section's lines below; Klipper applies it from the next",
    "start. To measure Kiln's own instead, leave them commented and run",
    "SHAPER_CALIBRATE, then SAVE_CONFIG (into printer.cfg; Klipper refuses",
    "that while this file sets the shaper).")
BED_PID_INTRO = (
    "Stock's bed heater PID (its SAVE_CONFIG), kept as data only: NOT",
    "active, the bed heater is off (creator5.cfg's [heater_bed] is",
    "commented out). Once [heater_bed] is configured, remove the \"#\" in",
    "front of the section's lines below to start from stock's values.")


def render_c5(stock):
    """The Creator 5's unit.cfg"""
    sc = configparser.RawConfigParser()
    vals = {}
    source = "image defaults (no stock files)"
    if stock:
        sc = read_save_config(os.path.join(stock, C5_PRINTER_CFG))
        vals = stock_values(stock, sc)
        source = "stock's files in %s" % stock
    rows = [(var, "%s %s: %s" % (fname, key, meaning), vals.get(var, 0.0))
            for var, fname, key, meaning in C5_FIELDS]
    if stock:
        rows += stock_docks(stock)
    extra = ""
    pids = hotend_pids(sc)
    if pids:
        extra = ("\n# The hotends' PID values from stock's SAVE_CONFIG, over"
                 " creator5.cfg's.\n# Klipper's SAVE_CONFIG can't change"
                 " them here (an included file):\n# after PID_CALIBRATE,"
                 " put the new values in this file.\n")
        extra += "\n".join(
            "[%s]\npid_Kp: %s\npid_Ki: %s\npid_Kd: %s\n"
            % (h, round(kp, 4), round(ki, 4), round(kd, 4))
            for h, kp, ki, kd in pids)
    shaper = stock_shaper(sc)
    if shaper:
        extra += data_only(SHAPER_INTRO, "input_shaper", shaper)
    bed = stock_pid(sc, "heater_bed")
    if bed:
        extra += data_only(BED_PID_INTRO, "heater_bed", [
            ("control", "pid"), ("pid_Kp", round(bed[0], 4)),
            ("pid_Ki", round(bed[1], 4)), ("pid_Kd", round(bed[2], 4))])
    return render_unit("stock's calibration files", source, C5_MACRO, rows,
                       extra)


def stock_mesh(sc):
    """Stock's bed mesh profile ("default", else another of its names) as
    [(option, text)], or None"""
    names = sorted((s for s in sc.sections() if s.startswith("bed_mesh ")),
                   key=lambda s: (s != "bed_mesh default", s))
    for name in names:
        def g(k, name=name):
            return sc.get(name, k, fallback=None)
        if integer(g("version"), 1, 1) is None:
            warn("[%s]: version %r, not 1; left out" % (name, g("version")))
            continue
        xc, yc = integer(g("x_count"), 3, 100), integer(g("y_count"), 3, 100)
        rows = [r for r in (g("points") or "").splitlines() if r.strip()]
        pts = [[number(p, -10., 10.) for p in r.split(",")] for r in rows]
        lims = [number(g(k), -50., 500.)
                for k in ("min_x", "max_x", "min_y", "max_y")]
        pps = [integer(g(k), 0, 10) for k in ("mesh_x_pps", "mesh_y_pps")]
        algo = (g("algo") or "").strip()
        tension = number(g("tension"), 0., 2.)
        if (None in (xc, yc, tension) or None in lims or None in pps
                or algo not in MESH_ALGOS or len(pts) != yc
                or any(len(r) != xc or None in r for r in pts)
                or lims[0] >= lims[1] or lims[2] >= lims[3]):
            warn("[%s]: not a usable mesh; left out" % name)
            continue
        points = "\n" + "\n".join(
            "\t  " + ", ".join("%.6f" % p for p in r) for r in pts)
        return [("version", "1"), ("points", points),
                ("x_count", str(xc)), ("y_count", str(yc)),
                ("mesh_x_pps", str(pps[0])), ("mesh_y_pps", str(pps[1])),
                ("algo", algo), ("tension", repr(tension)),
                ("min_x", repr(lims[0])), ("max_x", repr(lims[1])),
                ("min_y", repr(lims[2])), ("max_y", repr(lims[3]))]
    return None


def stock_shaper(sc):
    """Stock's input shaper as [(option, text)], or None"""
    if not sc.has_section("input_shaper"):
        return None
    out = []
    for a in ("x", "y"):
        t = (sc.get("input_shaper", "shaper_type_" + a, fallback="mzv")
             .strip().lower())
        f = number(sc.get("input_shaper", "shaper_freq_" + a, fallback=None),
                   1., 300.)
        if t not in SHAPERS or f is None:
            warn("[input_shaper] %s: not usable; left out" % a.upper())
            return None
        out += [("shaper_type_" + a, t), ("shaper_freq_" + a, repr(f))]
    return out


def render_save_config(stock):
    """A SAVE_CONFIG block for Kiln's printer.cfg, or "" with nothing to
    carry over"""
    if not stock:
        return ""
    sc = read_save_config(os.path.join(stock, C5_PRINTER_CFG))
    sections = []
    mesh = stock_mesh(sc)
    if mesh:
        sections.append(("bed_mesh default", mesh))
    # Not the input shaper: Klipper would apply it from here. It goes into
    # unit.cfg as data only (render_c5).
    if not sections:
        return ""
    out = SAVE_CONFIG_HEAD
    for name, opts in sections:
        out += "#*# [%s]\n" % name
        for k, v in opts:
            for line in ("%s = %s" % (k, v)).split("\n"):
                out += ("#*# " + line).rstrip() + "\n"
        out += "#*#\n"
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("settings", nargs="?")
    ap.add_argument("-o", "--output", default="-")
    ap.add_argument("--printer", default="ad5x", choices=("ad5x", "creator5"))
    ap.add_argument("--save-config", action="store_true",
                    help="the Creator 5's SAVE_CONFIG block instead")
    args = ap.parse_args()
    if args.printer == "ad5x":
        if args.save_config:
            ap.error("--save-config is the Creator 5's")
        text = render(*read_settings(args.settings))
    elif args.save_config:
        text = render_save_config(args.settings)
    else:
        text = render_c5(args.settings)
    if args.output == "-":
        sys.stdout.write(text)
    else:
        with open(args.output, "w") as f:
            f.write(text)


if __name__ == "__main__":
    main()
