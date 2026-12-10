# Creator 5 Pro: tool alignment on the bowl

How the Creator 5 Pro measures its four nozzles' offsets and its probe pin's offset, as stock
does it and as Kiln's `creator5_tool_align` does it. Everything here was checked on our unit
(a Pro) on 2026-12-10 unless a line says otherwise. Our own code; no Flashforge code is copied.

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
- **The level board** waits in Flashforge's boot stage after every reset; `kiln-boards-wake
  --board levelboard` starts its application (worked on the printer). Kiln's level board
  firmware (patches 0008, 0009) counts the same oscillator ([board-firmware.md](board-firmware.md)
  section 6).
- Not known: whether a Creator 5 without the Pro extras has the bowl.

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

[klipper.md](klipper.md#tool-alignment) has the commands. What it does, against stock's:

| | Stock | Kiln |
|---|---|---|
| Touch | `ESTOP`: one axis, 3 touches within 0.02 mm | Klipper `probing_move` on `PD0` (every kinematic stepper attached), one touch |
| Rim directions | +X, +Y, −X, −Y | `points` (8) evenly around |
| Center | midpoints of opposite touches | least-squares circle, one bad contact at most dropped |
| Passes | 2 | `passes` (2), the second from the first's center |
| Rim height | floor touch + 0.6 mm | `wall_z` 0.6 |
| Size check | none seen | the fitted radius against `rim_radius` 7.05 ± `rim_tolerance` 0.3 |
| Start | not logged (pin: 28.5, 214.5) | `bowl_x`, `bowl_y` 15.1, 213.6; the pin through `[probe]`'s offset |
| Result | `calibration-mgr-test-SN….txt`, applied with `SET_GCODE_OFFSET` | `TOOL_ALIGN_RESULTS`, `TOOL_ALIGN_SAVE` to `[save_variables]`; applying them on a tool change is the tool change's next step |

The defaults are stock's numbers above. Not run on the printer yet: it needs Z, homing and tool
changes on Kiln's main board firmware, and on Kiln's level board firmware a trigger from the
oscillator counter in place of stock's `PD0`. `tools/test_creator5_tool_align.py` runs it on a
simulated bowl, including stock's T0 from the log.

## Open

- The `TARGET`s the app sends, and the nozzles' start points.
- Whether the app's circle fit is used, and what it does with the radius.
- Whether the non-Pro has the bowl.
- The cup's diameter and depth, and the tips' radii (the routine only needs the 7.05 mm
  contact radius).
