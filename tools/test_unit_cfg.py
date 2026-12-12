#!/usr/bin/env python3
"""ad5x-unit-cfg (tools/ad5x_unit_cfg.py), unit.cfg from stock's
calibration, per printer.

- The AD5X: the same output, errors and exit status as the AD5X's tool
  before the Creator 5's part (2d64164): its default is klipper/ad5x/unit.cfg,
  and a settings file, an unreadable one and a missing one give the
  texts below, recorded from that tool.
- The Creator 5: its default is klipper/creator5/unit.cfg; from made-up
  stock files (the format of stock's, none of their content) the numbers
  land under Kiln's names, each checked (the four tool docks only as a
  plausible set, else none, with the reason); the input shaper and the bed
  heater's PID are in unit.cfg as data only (commented out: Klipper doesn't
  apply them); the SAVE_CONFIG block holds the mesh ("default") only, in
  Klipper's format, and is empty when nothing usable is there. More cases
  run through S05ad5x-data in test_data_setup.py.

usage: python3 tools/test_unit_cfg.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "ad5x_unit_cfg.py")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def run(*args, cwd=None):
    p = subprocess.run([sys.executable, TOOL] + list(args), cwd=cwd,
                       capture_output=True, text=True, check=False)
    return p.returncode, p.stdout, p.stderr


def read(p):
    with open(p) as f:
        return f.read()


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)


# --- the AD5X: as before ------------------------------------------------

AD5X_A = """\
# Per-printer calibration, from the stock settings file.
# Source: a.json
# Written by ad5x-unit-cfg; edit by hand if needed (it is only
# generated when this file doesn't exist).
[gcode_macro _AD5X_UNIT]
description: Per-printer calibration values (read by other macros)
# leftExtruderOffset.zProbeOffset: Z offset tuned on the screen; applied at print start
variable_z_offset: -0.125
# leftExtruderOffset.CutXOffset: cutter position, X (cut at X -2.5 + this)
variable_cut_x_offset: 1.5
# leftExtruderOffset.CutYOffset: cutter position, Y (cut at Y -7.5 + this)
variable_cut_y_offset: 0.0
# leftExtruderOffset.xOffset: purge box position, X
variable_x_offset: 3.1416
# leftExtruderOffset.yOffset: purge box position, Y
variable_y_offset: 1.0
gcode:
  RESPOND MSG="unit: z_offset={z_offset}, cut_x_offset={cut_x_offset}, cut_y_offset={cut_y_offset}, x_offset={x_offset}, y_offset={y_offset}"
"""  # noqa: E501  (the tool's output as it is)


def test_ad5x(tmp):
    rc, out, err = run()
    check("AD5X default: klipper/ad5x/unit.cfg", rc == 0 and err == ""
          and out == read(os.path.join(ROOT, "klipper", "ad5x", "unit.cfg")))
    write(os.path.join(tmp, "a.json"),
          '{"leftExtruderOffset": {"zProbeOffset": -0.125, "CutXOffset": "1.5",'
          ' "CutYOffset": null, "xOffset": 3.14159265, "yOffset": true},'
          ' "other": 1}\n')
    rc, out, err = run("a.json", cwd=tmp)
    check("AD5X settings file: as before",
          rc == 0 and out == AD5X_A and err == "", out + err)
    rc, out2, err = run("a.json", "-o", "u.cfg", cwd=tmp)
    check("AD5X -o: the same text in the file", rc == 0 and out2 == ""
          and read(os.path.join(tmp, "u.cfg")) == AD5X_A)
    default = read(os.path.join(ROOT, "klipper", "ad5x", "unit.cfg"))
    write(os.path.join(tmp, "d.json"), "nope\n")
    rc, out, err = run("d.json", cwd=tmp)
    check("AD5X unreadable file: defaults, as before",
          rc == 0 and out == default.replace(
              "stock defaults (no settings file)",
              "stock defaults (d.json unreadable)")
          and err == "ad5x_unit_cfg: d.json: Expecting value: line 1 column 1"
          " (char 0); using stock defaults\n", err)
    rc, out, err = run("missing.json", cwd=tmp)
    check("AD5X missing file: defaults, as before",
          rc == 0 and "Source: stock defaults (missing.json unreadable)" in out
          and err.startswith("ad5x_unit_cfg: missing.json: [Errno 2]"))
    # AD5X's files with a trailing comment stay unreadable, as before
    write(os.path.join(tmp, "b.json"),
          '{"leftExtruderOffset": {"zProbeOffset": 0.2}}\n/* c */\n')
    rc, out, err = run("b.json", cwd=tmp)
    check("AD5X JSON with a comment after it: defaults, as before",
          rc == 0 and "variable_z_offset: 0.0" in out and "unreadable" in out)
    rc, out, err = run("--save-config")
    check("AD5X --save-config: refused", rc == 2 and out == "")


# --- the Creator 5 ----------------------------------------------------------

STOCK_CFG = """[include printer.base.cfg]

#*# <---------------------- SAVE_CONFIG ---------------------->
#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.
#*#
#*# [bed_mesh other]
#*# version = 1
#*# points =
#*# 	  1.0, 1.0, 1.0
#*# 	  1.0, 1.0, 1.0
#*# 	  1.0, 1.0, 1.0
#*# x_count = 3
#*# y_count = 3
#*# mesh_x_pps = 0
#*# mesh_y_pps = 0
#*# algo = lagrange
#*# tension = 0.2
#*# min_x = 0.0
#*# max_x = 100.0
#*# min_y = 0.0
#*# max_y = 100.0
#*#
#*# [bed_mesh default]
#*# version = 1
#*# points =
#*# 	  0.5, -0.25, 0.125, 0.0
#*# 	  0.0, 0.0, 0.0, 0.0
#*# 	  -0.5, 0.25, -0.125, 0.75
#*# x_count = 4
#*# y_count = 3
#*# mesh_x_pps = 3
#*# mesh_y_pps = 3
#*# algo = bicubic
#*# tension = 0.5
#*# min_x = 5.0
#*# max_x = 245.0
#*# min_y = 6.0
#*# max_y = 244.0
#*#
#*# [input_shaper]
#*# shaper_type_x = 2hump_ei
#*# shaper_freq_x = 70
#*# shaper_freq_y = 50.25
#*#
#*# [extruder1]
#*# control = pid
#*# pid_kp = 21
#*# pid_ki = 0
#*# pid_kd = 3.33333
#*#
#*# [extruder3]
#*# control = watermark
#*#
#*# [heater_bed]
#*# control = pid
#*# pid_kp = 60.5
#*# pid_ki = 1.25
#*# pid_kd = 700
#*#
#*# [probe]
#*# z_offset = nan
"""


def stock(tmp, cfg=STOCK_CFG, files=None):
    d = tempfile.mkdtemp(dir=tmp)
    if cfg is not None:
        write(os.path.join(d, "config", "printer.cfg"), cfg)
    for n, t in (files or {}).items():
        write(os.path.join(d, "firmwareRes", "config", n), t)
    return d


def test_creator5(tmp):
    rc, out, err = run("--printer", "creator5")
    check("Creator 5 default: klipper/creator5/unit.cfg", rc == 0 and err == ""
          and out == read(os.path.join(ROOT, "klipper", "creator5",
                                       "unit.cfg")))
    check("Creator 5 default: no PID, every value 0.0",
          "[extruder" not in out and all(
              ln.endswith(": 0.0") for ln in out.splitlines()
              if ln.startswith("variable_")) and out.count("variable_") == 21)
    rc, out, err = run("--printer", "creator5", "--save-config")
    check("Creator 5 --save-config without stock files: nothing",
          rc == 0 and out == "")

    d = stock(tmp, files={
        "extruder.json": '{\n   "t1_offset_x" : 14.96540832519531,\n'
                         '   "t1_offset_z" : -1.0e-5,\n'
                         '   "t0_offset_y" : "12",\n'
                         '   "t3_offset_y" : false,\n'
                         '   "y_station_pos" : 213.9\n}\n'
                         '/* Printer Extruder Offset Config */\n',
        "zoffset.json": '{"z_offset_t4": -0.02}\n',
        "general.json": "{ broken\n"})
    rc, out, err = run("--printer", "creator5", d)
    check("Creator 5: numbers under Kiln's names, rounded to 4 places",
          rc == 0 and "variable_t1_x: 14.9654\n" in out
          and "variable_t1_z: -0.0\n" in out
          and "variable_t0_y: 12.0\n" in out
          and "variable_station_y: 213.9\n" in out
          and "variable_z_offset_t3: -0.02\n" in out
          and "variable_z_offset: 0.0\n" in out,
          out + err)
    check("Creator 5: comments name stock's file and key",
          "# extruder.json t1_offset_x: tool 1's nozzle position from stock's"
          " tool calibration, X\nvariable_t1_x:" in out
          and "# zoffset.json z_offset_t4: tool 3's Z offset" in out)
    check("Creator 5: a bool, NaN, broken JSON are left out, with a note",
          "variable_t3_y: 0.0\n" in out
          and "variable_probe_z_offset: 0.0\n" in out
          and "t3_offset_y: False is no number" in err
          and "[probe] z_offset: 'nan' is no number" in err
          and "general.json: " in err, err)
    check("Creator 5: PID of a usable hotend only, after the macro",
          "[extruder1]\npid_Kp: 21.0\npid_Ki: 0.0\npid_Kd: 3.3333\n" in out
          and "[extruder3]" not in out and "[extruder]\n" not in out
          and out.index("[extruder1]") > out.index("gcode:"), out)
    shaper = ("#[input_shaper]\n#shaper_type_x: 2hump_ei\n"
              "#shaper_freq_x: 70.0\n#shaper_type_y: mzv\n"
              "#shaper_freq_y: 50.25\n")
    bed = "[heater_bed]\npid_Kp: 60.5\npid_Ki: 1.25\npid_Kd: 700.0\n"
    check("Creator 5: the shaper as data only, commented out, after the"
          " hotends (Klipper's default type where unset)",
          shaper in out and out.index(shaper) > out.index("[extruder1]")
          and "Stock's input shaper (its SAVE_CONFIG), kept as data only:"
          " NOT active" in out, out)
    check("Creator 5: the bed PID over creator5.cfg's, after the hotends,"
          " before the shaper's data",
          bed in out and out.index("[extruder1]") < out.index(bed)
          < out.index("# Stock's input shaper"), out)
    check("Creator 5: no active input_shaper section",
          not any(ln.startswith("[input_shaper")
                  for ln in out.splitlines()))
    check("Creator 5: every data-only line is a comment",
          all(ln.startswith("#") for ln in
              out[out.index("# Stock's input shaper"):].splitlines()
              if ln.strip()), out)
    rc, blk, err = run("--printer", "creator5", "--save-config", d)
    want = (
        "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
        "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are "
        "auto-generated.\n"
        "#*#\n"
        "#*# [bed_mesh default]\n#*# version = 1\n#*# points =\n"
        "#*# \t  0.500000, -0.250000, 0.125000, 0.000000\n"
        "#*# \t  0.000000, 0.000000, 0.000000, 0.000000\n"
        "#*# \t  -0.500000, 0.250000, -0.125000, 0.750000\n"
        "#*# x_count = 4\n#*# y_count = 3\n#*# mesh_x_pps = 3\n"
        "#*# mesh_y_pps = 3\n"
        "#*# algo = bicubic\n#*# tension = 0.5\n#*# min_x = 5.0\n"
        "#*# max_x = 245.0\n"
        "#*# min_y = 6.0\n#*# max_y = 244.0\n#*#\n")
    check("Creator 5 SAVE_CONFIG: the default mesh first choice, no shaper"
          " (Klipper would apply it)", rc == 0 and blk == want, blk + err)
    # Klipper's own reading of an autosave block: every line "#*#" or "#*# ..."
    check("Creator 5 SAVE_CONFIG: Klipper's line format",
          all(ln == "#*#" or ln.startswith("#*# ") for ln in blk.splitlines()))

    # a mesh under stock's own name is taken when there is no "default"
    d = stock(tmp,
              STOCK_CFG.replace("[bed_mesh default]", "[bed_mesh MESH_DATA]"))
    rc, blk, err = run("--printer", "creator5", "--save-config", d)
    check("Creator 5 SAVE_CONFIG: another name's mesh becomes 'default'",
          "#*# [bed_mesh default]\n#*# version = 1\n#*# points =\n"
          "#*# \t  0.500000" in blk
          and blk.count("[bed_mesh") == 1)
    for name, change in (
            ("too few points in a row",
             ("0.5, -0.25, 0.125, 0.0", "0.5, -0.25, 0.125")),
            ("a point out of range", ("0.5, -0.25", "50.5, -0.25")),
            ("an unknown algo", ("algo = bicubic", "algo = spline")),
            ("min above max", ("min_x = 5.0", "min_x = 300.0")),
            ("version 2", ("#*# version = 1\n#*# points =\n#*# \t  0.5",
                           "#*# version = 2\n#*# points =\n#*# \t  0.5"))):
        d = stock(tmp, STOCK_CFG.replace(*change))
        rc, blk, err = run("--printer", "creator5", "--save-config", d)
        check("Creator 5 SAVE_CONFIG, %s: the other mesh instead" % name,
              rc == 0 and "#*# \t  1.000000, 1.000000, 1.000000" in blk
              and "[bed_mesh default]" in blk and "0.500000" not in blk,
              blk + err)
    d = stock(tmp,
              STOCK_CFG.replace("shaper_freq_y = 50.25", "shaper_freq_y = 900")
              .replace("pid_kp = 60.5", "pid_kp = 0"))
    rc, out, err = run("--printer", "creator5", d)
    check("Creator 5: a shaper out of range and a bed PID of 0 are left out",
          rc == 0 and "input_shaper]" not in out and "heater_bed]" not in out
          and "[input_shaper] Y: not usable" in err
          and "[heater_bed]: PID values not usable" in err, out + err)
    d = stock(tmp, "[printer]\n#*# [input_shaper]\n")
    rc, blk, err = run("--printer", "creator5", "--save-config", d)
    check("Creator 5 SAVE_CONFIG: no block in stock's file, nothing",
          rc == 0 and blk == "")
    d = stock(tmp, STOCK_CFG + "[after]\n#*# [extruder]\n#*# pid_kp = 1\n")
    rc, out, err = run("--printer", "creator5", d)
    check("Creator 5: the block ends at its first other line",
          "[extruder]\n" not in out)
    d = stock(tmp, None)
    rc, out, err = run("--printer", "creator5", d)
    check("Creator 5: a folder without stock's files: zeros, its path named",
          rc == 0 and "Source: stock's files in %s\n" % d in out
          and "[extruder" not in out and "dock" not in out)
    test_creator5_docks(tmp)


# The four docks, as stock's extruder.json keeps them (tool 0's keys have no
# number); the values measured on a Creator 5 Pro, 2026-12-09
DOCKS = {"x_check_pos": 297.394287109375, "y_check_pos": 55.666126251220703,
         "x_check_pos1": 296.97134399414062,
         "y_check_pos1": 105.36000061035156,
         "x_check_pos2": 296.90823364257812,
         "y_check_pos2": 155.45716857910156,
         "x_check_pos3": 297.32485961914062,
         "y_check_pos3": 205.14933776855469}


def ext_json(values):
    return ("{\n" + ",\n".join('   "%s" : %s' % (k, v)
                                for k, v in values.items())
            + "\n}\n/* Printer Extruder Offset Config */\n")


def test_creator5_docks(tmp):
    d = stock(tmp, None, {"extruder.json": ext_json(
        dict(DOCKS, t0_offset_x=1.5))})
    rc, out, err = run("--printer", "creator5", d)
    want = "".join(
        "# extruder.json %s_check_pos%s: tool %d's dock from stock's"
        " calibration, %s (creator5_toolchange)\nvariable_dock_%s_t%d: %s\n"
        % (a, "%d" % t if t else "", t, a.upper(), a, t, v)
        for t, (x, y) in enumerate(((297.3943, 55.6661), (296.9713, 105.36),
                                    (296.9082, 155.4572),
                                    (297.3249, 205.1493)))
        for a, v in (("x", x), ("y", y)))
    check("Creator 5 docks: the four, under dock_x_t<n>/dock_y_t<n>, after"
          " the other values",
          rc == 0 and "variable_probe_z_offset: 0.0\n" + want + "gcode:\n"
          in out and "variable_t0_x: 1.5\n" in out and err == "", out + err)
    check("Creator 5 docks: printed by the macro too",
          ", dock_x_t0={dock_x_t0}, dock_y_t0={dock_y_t0}," in out
          and out.count("variable_") == 29)
    d = stock(tmp, None, {"extruder.json": ext_json({"t0_offset_x": 1.5})})
    rc, out, err = run("--printer", "creator5", d)
    check("Creator 5 docks: none in extruder.json, left out with a note",
          rc == 0 and "variable_dock" not in out
          and "extruder.json: no dock positions; docks left out" in err,
          out + err)
    for name, change, reason in (
            ("a Y out of the band", {"y_check_pos3": 300.5},
             "y_check_pos3: 297.3248596191406, 300.5 not a dock position"),
            ("an X out of the band", {"x_check_pos1": 250.0},
             "x_check_pos1, y_check_pos1: 250.0,"),
            ("a value missing", {"y_check_pos": None},
             "x_check_pos, y_check_pos: 297.394287109375, None"),
            ("a bool", {"x_check_pos2": "true"}, "True,"),
            ("NaN", {"x_check_pos2": '"nan"'}, "'nan',"),
            ("X more than 5 mm apart", {"x_check_pos3": 303.0},
             "X 297.394, 296.971, 296.908, 303 more than 5 mm apart"),
            ("Y not rising", {"y_check_pos1": 155.0, "y_check_pos2": 105.0},
             "not rising 40-60 mm a dock"),
            ("Y too close", {"y_check_pos1": 60.0},
             "not rising 40-60 mm a dock"),
            ("Y too far apart", {"y_check_pos3": 230.0},
             "not rising 40-60 mm a dock")):
        vals = dict(DOCKS, **change)
        if vals.get("y_check_pos", 0) is None:
            del vals["y_check_pos"]
        d = stock(tmp, None, {"extruder.json": ext_json(vals)})
        rc, out, err = run("--printer", "creator5", d)
        check("Creator 5 docks: %s: all four left out, the reason logged"
              % name,
              rc == 0 and "variable_dock" not in out
              and "docks left out" in err and reason in err, out + err)


def main():
    tmp = tempfile.mkdtemp(prefix="kiln-unit-")
    try:
        test_ad5x(tmp)
        test_creator5(tmp)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
