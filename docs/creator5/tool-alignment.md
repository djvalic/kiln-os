# Creator 5: tool alignment on the bowl

How the Creator 5 (and the Pro) measures its four nozzles' offsets and its probe pin's offset, as stock
does it and as Kiln's `creator5_tool_align` does it. Everything here was checked on our unit
(a Pro) on 2026-12-10 unless a line says otherwise. Our own code; no Flashforge code is copied.

For X/Y there is a printed alternative: each tool prints a small cylinder and the probe pin
touches it from the sides ([klipper.md](klipper.md), "Printed cylinders measured with the pin").
It measures where the plastic lands; on our unit it found T3 0.33 mm off in X after the bowl.
The bowl still gives each tool's Z.

## The sensor

- **The bowl.** A shallow metal cup on a four-armed flexure, in a cross-shaped cutout of the
  bed at its edge, under the build plate (the plate comes off to reach it). A touch on the rim
  from any side deflects the arms.
- **Its sensor** is on the level board: an LC oscillator the board counts, and a detector in
  stock's level board firmware that reports a trigger as the virtual pin `PD0` (stock's
  `[e_stop]` uses `^!levelboard:PD0`; MF's recovery of that firmware). No electrical contact
  is involved.
- **Checked:** with mainline Klipper reading `PD0` as a button, a screwdriver touched to each
  side of the rim tripped it once per touch, and the sensor's reading (stock's `get_basic_param
  num=0`, about 46 040 at rest) jumped by up to 600 with each touch. Pressing the plate, with
  the plate on or off, moved neither.
- **The probe pin** on the toolhead is a different sensor: stock's bed probe (`[probe] pin:
  ^!eboard:PG0`, offsets −13, −4), an LC sensor on the toolhead board. Pushing the pin pulled
  that board's reading down (about 45 525 at rest, to 45 040); the bowl's didn't move.
- **The Creator 5 without the Pro extras has the bowl too** (the user, 2026-12-11).
- **The level board** waits in Flashforge's boot stage after every reset; `kiln-boards-wake
  --board levelboard` starts its application (worked on the printer). Kiln's level board
  firmware (patches 0008, 0009) counts the same oscillator ([board-firmware.md](board-firmware.md)
  section 6) and has no PD0. On it (2026-12-12): about 1 391 450 Hz at rest, noise about
  80 Hz; a touch on the rim raises it by 2.4 to 24 kHz, and it settles back over a few seconds
  after a firm one. A sideways push can lower it instead: by 2.9 kHz with the pin pushing the
  rim about 1 mm in +X (it stayed there about 30 s, then sprang back), by up to 8 kHz by hand.
  `creator5_tool_align` triggers on a change of `trigger_delta` either way
  (`creator5_rise_trigger` with `trigger_direction: either`; the probe pin uses the same module
  rise-only).

## Stock's routine

Sources: stock's Klipper log of the factory calibration on our unit (`/usr/data/logs/
printer.log.2` on the eMMC's `userdata` partition, read read-only), stock's `e_stop.py` and its
config (`printer.base.cfg`), its app's strings (`firmwareExe`) and its result file
(`calibration-mgr-test-SN….txt` in its config folder).

**One touch: `ESTOP AXES=<X|Y|Z> TARGET=<position>`** (`e_stop.py`):
- A probing move of one axis toward the absolute `TARGET` until `PD0` triggers (the config's
  `offset` is only the default target: X 10, Y −10, Z −8), at 5 mm/s (`speed`).
- Before moving, the trigger is checked up to 6 times; while it reads triggered, the module
  waits and reads the level board's sensor (`GET_BASIC_PARAM_LEVELBOARD`). Triggered all 6
  times: "Probe triggered prior to movement".
- After a touch it backs off 3 mm (`back_v`) and touches again: 3 touches (`sub_cycle_cnt`)
  that must agree within 0.02 mm (`error_v`), else it starts over, up to 10 times
  (`main_cycle_cnt`), then fails ("The estop is unqualified"). The result is their average.
- Not in the log: the `TARGET` values the app sends.

**One target** (the pin or a nozzle), as the log shows it:
1. From a start point, a Z touch down to the bowl's floor.
2. 0.6 mm above that floor touch, the rim touched along +X, +Y, −X, −Y, in that order.
3. The center: the midpoint of the two X touches and of the two Y touches.
4. Steps 1-3 again from that center (pass 2). The second pass's center and Z are the result.
   Axis-aligned touches measure chords, which come out short when the start is off-center in
   the other axis; the second pass, started at the center, measures the full width (its spans
   are 0.05 mm wider on average; the center moves 0.016 mm on average).

The app also has least-squares circle routines (`fitCircleByLeastSquares`, `fitCircleStable`,
from its strings); the log's results are the plain midpoints. Whether the app uses the circle
fit anywhere is not known.

**One run:** the pin (`TS`) first, then T0, T1, T2, T3. The log holds two runs; the result file
has both, one line per target.

## The factory runs on our unit

Each pass: the floor touch Z, the center, and the half-width between the opposite touches
(mm). Run 1 is passes 0-9, run 2 passes 10-19; pin first, then T0-T3, two passes each.

| Pass | Target | Z | Center X | Center Y | Half X | Half Y |
|---|---|---|---|---|---|---|
| 0 | pin | −1.818 | 28.087 | 214.021 | 7.031 | 7.076 |
| 1 | pin | −1.819 | 28.096 | 214.028 | 7.048 | 7.093 |
| 2 | T0 | 1.053 | 15.246 | 213.717 | 7.030 | 7.070 |
| 3 | T0 | 1.047 | 15.252 | 213.733 | 7.068 | 7.116 |
| 4 | T1 | 1.149 | 14.908 | 213.900 | 7.038 | 7.030 |
| 5 | T1 | 1.147 | 14.915 | 213.915 | 7.066 | 7.119 |
| 6 | T2 | 1.201 | 15.067 | 213.597 | 7.032 | 7.072 |
| 7 | T2 | 1.195 | 15.077 | 213.609 | 7.089 | 7.140 |
| 8 | T3 | 1.042 | 15.125 | 213.449 | 7.010 | 7.072 |
| 9 | T3 | 1.034 | 15.135 | 213.461 | 7.084 | 7.130 |
| 10 | pin | −1.802 | 28.065 | 213.860 | 7.028 | 7.080 |
| 11 | pin | −1.808 | 28.067 | 213.872 | 7.050 | 7.096 |
| 12 | T0 | 1.094 | 15.305 | 213.552 | 7.009 | 7.083 |
| 13 | T0 | 1.091 | 15.313 | 213.565 | 7.079 | 7.124 |
| 14 | T1 | 1.184 | 14.960 | 213.763 | 7.022 | 7.024 |
| 15 | T1 | 1.182 | 14.965 | 213.782 | 7.066 | 7.116 |
| 16 | T2 | 1.239 | 15.103 | 213.468 | 7.009 | 7.070 |
| 17 | T2 | 1.232 | 15.116 | 213.478 | 7.084 | 7.132 |
| 18 | T3 | 1.085 | 15.165 | 213.315 | 6.983 | 7.072 |
| 19 | T3 | 1.077 | 15.180 | 213.327 | 7.080 | 7.125 |

The pin's first pass started at 28.502, 214.501 (its first Z touch). The nozzles' start points
are not in the log.

**Offsets from the second passes** (each nozzle minus T0; the pin's as a probe offset, T0 minus
the pin; mm):

| | Run 1 X | Run 1 Y | Run 1 Z | Run 2 X | Run 2 Y | Run 2 Z |
|---|---|---|---|---|---|---|
| T1 | −0.337 | +0.182 | +0.100 | −0.348 | +0.216 | +0.091 |
| T2 | −0.174 | −0.124 | +0.148 | −0.197 | −0.088 | +0.141 |
| T3 | −0.116 | −0.272 | −0.014 | −0.133 | −0.239 | −0.014 |
| pin `x_offset`, `y_offset` | −12.845 | −0.296 | | −12.754 | −0.306 | |

**What the data says:**
- The rim meets a nozzle and the pin at the same distance from the center: half-widths 6.98 to
  7.09 mm in X and 7.02 to 7.14 mm in Y. That is the cup's inner radius minus the tip's
  radius; the cup's diameter itself (about 15 mm if the tips are about 0.5 mm in radius) is
  not measured.
- Y always measures wider than X, by 0.047 mm on average: a slightly oval cup or a small scale
  difference between the axes. Not known which.
- Between the two runs every center moved together, about 0.06 mm in X and 0.15 mm in Y; the
  offsets between tools repeat within 0.04 mm, the pin's X offset within 0.09 mm.
- The pin's X offset (−12.8) matches stock's `[probe]` (−13). Its Z (−1.82 against the
  nozzles' 1.03 to 1.24) is not a probe Z offset: a nozzle's cone and the pin meet a cup at
  heights set by their shapes.

## Kiln's routine: `creator5_tool_align`

[klipper.md](klipper.md#tool-alignment) has the commands and the steps. What it does, against
stock's:

| | Stock | Kiln |
|---|---|---|
| Touch | `ESTOP`: one axis, 3 touches within 0.02 mm | Klipper `probing_move` (every kinematic stepper attached, Klipper's no-movement check off), one touch; on `PD0` (stock's level board firmware) or on the frequency's change (Kiln's: armed at rest ± `trigger_delta` before each touch); the contact must read open before it and the touch travel 0.01 mm |
| Rim directions | +X, +Y, −X, −Y | `points` (8) evenly around |
| Center | midpoints of opposite touches | least-squares circle; one contact dropped only when the circle is off by more than `max_residual` (0.1 mm) |
| Passes | 2 | `passes` (2), the second from the first's center, its rim search only 0.6 mm past `rim_radius` |
| Rim height | floor touch + 0.6 mm | `wall_z` 0.6 |
| Size check | none seen | the radius against `rim_radius` 7.05 ± 0.3, and a nozzle's against the pin's of the same session ± `nozzle_tolerance` 0.1 (filament on the tip) |
| Start | not logged (pin: 28.5, 214.5) | `bowl_x`, `bowl_y` (nozzles) and `probe_bowl_x`, `probe_bowl_y` (the pin): stock's centers by default, the unit's measured ones on the bench |
| Plate | off (it covers the bowl) | off; Z homed on the bare bed for the run, again with the plate back on |
| Result | `calibration-mgr-test-SN….txt`, applied with `SET_GCODE_OFFSET` | `TOOL_ALIGN_RESULTS`, `TOOL_ALIGN_SAVE` to `[save_variables]`; applied after each tool change with `SET_GCODE_OFFSET` |

## Kiln's runs on our unit (2026-12-11)

Stock's main board firmware replaced by Kiln's, stock's level board firmware (`PD0`), plate off,
Z homed on the bare bed, every tool cold, 8 contacts, 2 passes, the second pass's result:

| Target | Center X | Center Y | Floor Z | Rim radius | Drop below the pin |
|---|---|---|---|---|---|
| pin | 28.333 | 213.851 | −1.879 | 7.076 | |
| T0 | 15.915 | 213.529 | 1.066 | 7.082 | 2.945 |
| T1 | 15.860 | 213.603 | 1.234 | 6.990 | 3.113 |
| T2 | 15.771 | 213.433 | 1.266 | 7.106 | 3.145 |
| T3 | 15.780 | 213.254 | 1.116 | 7.141 | 2.995 |

Offsets from T0 (mm), against stock's factory run 2:

| | Kiln X | Kiln Y | Kiln Z | Stock X | Stock Y | Stock Z |
|---|---|---|---|---|---|---|
| T1 | −0.055 | +0.074 | +0.169 | −0.348 | +0.216 | +0.091 |
| T2 | −0.143 | −0.096 | +0.200 | −0.197 | −0.088 | +0.141 |
| T3 | −0.134 | −0.275 | +0.050 | −0.133 | −0.239 | −0.014 |
| pin `x_offset`, `y_offset` | −12.419 | −0.322 | | −12.754 | −0.306 | |

What the runs showed:
- **Repeatability.** The pin's center over 6 runs within 0.015 mm (X 28.323–28.338), its floor
  within 0.005 mm. T1 picked up three times: within 0.016 mm in X, 0.006 in Y, 0.020 in Z. So
  Kiln's pickup seats a tool the same way each time, though not where stock's did: the pin's
  X offset differs by 0.34 mm and T1's by 0.29.
- **Filament on a tip.** T0, after a 10-minute soak at 220 °C, touched the floor at Z 1.55 and
  read the rim at 7.42 mm; heated and wiped, 1.066 and 7.082. T2 with a film of old filament
  read 7.185 (refused by `nozzle_tolerance`); wiped, 7.106. T1, not cleaned, moved between runs
  from 1.36 / 7.09 to 1.23 / 6.99 (cause not known).
- **The contacts' pattern.** The rim contacts sit off a circle by up to ±0.055 mm in a fixed
  pattern: the 45° and 225° directions read short, 135° and 315° long, the two diagonals 0.09 mm
  apart in diameter. On a CoreXY those are the directions where only one motor turns: one motor
  stopping later than the other at the trigger, or a slightly oval cup (stock's log has Y wider
  than X). Evenly spaced contacts still give the center when all are kept, which is why
  `max_residual` is 0.1.
- **The pin's floor touch** on the bare bed, −1.88, is close to stock's −1.81.

## Open

- The `TARGET`s the app sends, and the nozzles' start points.
- Whether the app's circle fit is used, and what it does with the radius.
- The cup's diameter and depth, and the tips' radii (the routine only needs the 7.05 mm
  contact radius).
- A run on Kiln's level board firmware (the either-way trigger): whether the centers match the
  PD0 runs', and whether the bowl's settling after a touch trips the held check.
