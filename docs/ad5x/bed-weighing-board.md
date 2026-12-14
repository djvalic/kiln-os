# Bed weighing board (strain gauges) and the stock Z routine

How the stock AD5X tares its bed strain gauges and sets Z before a print,
recorded by running the stock app (`firmwareExe` 3.1.0) in the sandbox
(`tools/qemu/run_firmwareexe.sh -L -X ttyS7`). Behaviour and values only.
The reply format, the tare and the probe trigger have since been checked
on hardware (see "To confirm on hardware"); the rest is from the sandbox.

## The board

- Own host UART: **`/dev/ttyS7`, 9600 baud**, 8N1. Not a Klipper MCU and
  not in the stock Klipper config. Its trigger output is the probe pin
  (`[probe] pin: !PB3` on the mainboard), confirmed by a press test.
- The app sends a command followed by `\n`. A reply counts once it is
  **longer than 12 bytes and contains `ok`**; the app waits up to 1 s for
  more bytes and sends the command up to 5 times.
- (On the AD5M the same job is done with Klipper pins `level_h1` and
  `check_level_pin` and a `weightValue` sensor, see the ff5m project. The
  AD5X has none of these in its config.)

| Command | Use in the stock app | Reply |
|---|---|---|
| `H1` | Tare ("clear") the strain gauges | Not parsed beyond the rule above |
| `H7` | Read the gauges | The reading is the **fifth space-separated field**, an integer |
| `H2 S500` | Hidden "WeightAdjust" calibration screen | Unknown |
| `H3 S100`, `H3 S200` | Same screen | Unknown |

Exact reply text from a real board is still unknown; the sandbox runs used
`H1 ok. tare done` and `H7 ok. weight value: <n>`.

## Tare check ("checkLevelPinStatus")

Up to 10 times: send `H1`, then `H7`; done when |reading| < 31. If no try
succeeds the app cancels the print (bed mesh dropped, heaters and fan off,
motors off) and shows **"Leveling sensor cannot be cleared. Please check
the sensor."** With no board answering, the reading parses as 0 and the
check passes.

It runs right before every probing step: before each `PROBE_CALIBRATE` used
to measure Z, and before `BED_MESH_CALIBRATE`.

## Z routine before every print ("checkZ")

Z homes to its max endstop and keeps that zero. Each print then:

1. Home Z, X, Y. To the purge box, bed and nozzle to print temperature,
   purge 90 mm, retract 3 mm, wipe. Nozzle to 180, then brush it twice
   across the box (X65 to X78 at Y229).
2. `Z5`, move to **X60 Y-3** (front edge). Tare check, then
   `PROBE_CALIBRATE` followed at once by `ABORT`: the app only wants the
   `probe at X,Y is z=Z` line. Call it z1.
3. Part fan full, then **scrub the nozzle on the front edge**: `Z = z1 + 0.3`,
   X130 then X150 at F1200, `Z = z1 + 0.1`, nozzle to 140, 2 s, fan off,
   `Z5`.
4. Move to **X107.5 Y107.5** (bed centre). Tare check, probe again: z2.
5. diff = z2 minus the centre Z saved when the bed was last levelled
   (or, on a unit's first check, the centre point of the saved mesh
   minus 0.25). If **-0.5 <= diff <= 2.0**, `SET_GCODE_OFFSET Z=<diff>
   MOVE=1`; otherwise no offset, silently. Then `BED_MESH_PROFILE
   LOAD=MESH_DATA`, `Z50`, heat back to print temperature.

With "level before print" on, steps 2 and 3 run, then `BED_MESH_CALIBRATE`
(after its own tare check), `BED_MESH_OUTPUT`, `BED_MESH_PROFILE
LOAD=default`.

Either way the print then starts with `SET_GCODE_OFFSET Z=<zProbeOffset>
MOVE=1`: the per-unit Z offset tuned on the screen (0.025 on the
developer's printer). Klipper's `Z=` is absolute, so this replaces the drift offset from
step 5 a few seconds after it was set (both appear in the stock app's
log in the sandbox, drift first). On stock the drift therefore has no
effect on the print.

### Z before each print in Kiln: `KILN_Z_MODE`

Kiln's `PRINT_START` (`macros/print_start.cfg`) does one of four things,
a saved setting (`KILN_Z_MODE MODE=mesh|auto|stock|none`, kept as
`kiln_z_mode` in `variables.cfg`; `KILN_Z_MODE` alone shows it; issue
#111). The first three probe at standby (140 C) after the brush at the
box:

- `mesh` (the default): a new mesh of the print area
  (`BED_MESH_CALIBRATE ADAPTIVE=1`; the whole bed with `adaptive_mesh:
  0`), then the saved Z offset. No centre probe.
- `auto` (zMod's AutoZOffset, its `MESH_TEST` 4): tare, probe the bed
  centre, diff as in step 5. When |diff| is at most `auto_max` (0.30 mm,
  `_CHECK_Z_APPLY` in `local.cfg`; zMod uses < 0.31), the saved `default`
  mesh is loaded and diff is added to the saved Z offset for this print
  only: `_CHECK_Z_APPLY`'s `drift` holds it, so a baby-step during the
  print (`SET_GCODE_OFFSET Z_ADJUST=`, the only Z offset saved while
  printing, issue #111) is saved without it, and `PRINT_END`,
  `CANCEL_PRINT`, the screen's Z offset calibration
  (`_ZOFFSET_CAL_PREPARE`) and the next start set it back to 0. Further off, or no saved centre or
  `default` mesh (a fresh install): a mesh of the print area for this
  print instead, with a console line saying why; not an error. Unlike
  `stock`, no `max_rise` stop: an applied drift lifts the nozzle with the
  bed, and a larger one gets the new mesh.
- `stock`: tare, probe the centre, diff shown and not applied, as stock.
  Unlike stock, a drift above `max_rise` (0.5 mm) stops the start: the
  bed is that much higher than the mesh says and the first layer would go
  into it. No saved centre stops it too.
- `none` (asked on Discord; zMod's `MESH_TEST` 0): no tare, probe or
  mesh before the print. The saved `default` mesh (the last full
  `BED_MESH_CALIBRATE`) is loaded and the saved Z offset set; nothing is
  added. Without a saved `default` mesh the start stops before anything
  heats or moves. Nothing checks the bed in this mode, so a plate that
  was moved, changed or has warped since that mesh prints too high or
  into the bed: run a full `BED_MESH_CALIBRATE` now and then, and after
  changing the plate.

A file's `PRINT_START LEVEL=1` meshes for that print in any mode;
`LEVEL=0` runs the centre probe (`auto` in mode auto, `stock` in modes
mesh, stock and none). zMod files' `START_PRINT FORCE_KAMP=1` /
`FORCE_LEVELING=1` (zmod-compat) mesh the print area / the whole bed,
and zMod's `SAVE_ZMOD_DATA MESH_TEST=` / `PRINT_LEVELING=` set the mode
(3 and 4 `auto`, 1 and 2 `stock`, 0 `none`, `PRINT_LEVELING=1` `mesh`;
`docs/zmod-compat.md`, "Z before each print"). Every start prints one console line saying what ran, for example:

    Z before print: mesh of the print area
    Z before print: auto, centre +0.042 mm applied
    Z before print: auto, centre +0.410 mm is more than 0.30 mm off the saved mesh, meshing the print area instead
    Z before print: auto, no bed centre is saved with the default bed mesh, meshing the print area instead. A full BED_MESH_CALIBRATE (the whole bed) saves one
    Z before print: stock (LEVEL=0 from the file), centre +0.100 mm, not applied (as stock)
    Z before print: none, the saved default bed mesh and Z offset, nothing probed

and, after it, the Z offset the print uses: the saved one, plus the
centre drift when one is added (`_APPLY_Z_OFFSET`; also in the factory
start):

    Z offset for this print: 0.100 mm (saved 0.100)
    Z offset for this print: 0.142 mm (saved 0.100 + centre +0.042)

"No bed centre is saved with the default bed mesh" means a default mesh
exists but no centre was saved with it: a mesh made by another
`BED_MESH_CALIBRATE` (KAMP's), or `[save_variables]` pointed at another
file than `variables.cfg` (an add-on's, such as Happy Hare's
`mmu_vars.cfg`: Klipper start warns then, below). Without a default
mesh the line says no full bed mesh is saved yet. Mode `stock` stops
the start with the same two cases worded as errors.

Kiln's saved values (the Z offset, this bed centre, the Z mode, the IFS
state and the rest) live in the `[save_variables]` file, Kiln's
`variables.cfg` (`ifs.cfg`). A config that sets another `filename:`
there moves all of them to that file: at each Klipper start
`ad5x_config.py` warns (Fluidd's and Mainsail's Klipper warnings and the
console), names the file and the config that set it, and says what to
do: a full `BED_MESH_CALIBRATE` once and a check of the Z offset and
`KILN_Z_MODE`, or the filename set back (or the section removed).
`/home/klipper/printer_data` and `/data/ad5x/printer_data` are the same
folder (a link), so either name of `variables.cfg` is Kiln's.

With no mode saved, the settings from before still count:
`mesh_every_print` (`PRINT_START`, 1 = `mesh`, 0 = `stock`) and
`apply_drift` (`_CHECK_Z_APPLY`, 1 = the drift added between -0.5 and
2.0 mm, no mesh instead) as set in `local.cfg`. Once a mode is saved they
are not used: `KILN_Z_MODE MODE=mesh` is `mesh_every_print: 1`,
`MODE=stock` is `mesh_every_print: 0` with `apply_drift: 0`, and
`apply_drift: 1` is closest to `MODE=auto` (smaller window, a mesh
instead of printing with a large drift). The factory `PRINT_START`
(`ad5x.cfg`, used when `macros/print_start.cfg` is deleted) always runs
the stock steps 2 to 5 above, whatever the mode.

## Open stack

- `klipper/ad5x/extras/ad5x_weight.py`: `[ad5x_weight]` on `/dev/ttyS7`, with
  `WEIGHT_TARE` (stock's tare check: 10 tries, |reading| < 31, same error
  text), `WEIGHT_READ` and `WEIGHT_SEND CMD=...`. Tests:
  `tools/test_ad5x_weight.py`.
- `klipper/ad5x/ad5x.cfg`: `BED_MESH_CALIBRATE` tares first, then probes the
  bed centre and saves it (`ad5x_center_z`). `_CHECK_Z` (the factory
  start) does steps 2 to 5; Kiln's `macros/print_start.cfg` skips the
  front-edge probe and scrub and tares and probes the centre only (or
  meshes), `_PRINT_START_MESH`.
  Differences are in `docs/deviations-from-stock.md`.

## Idea: Z offset from the force reading

PB3 is only a yes/no at the board's trip point, and the Z offset is then
corrected with a fixed `z_offset` and the per-unit `zProbeOffset`. The
board also reports force in grams over ttyS7, so Kiln could find first
contact itself: step Z down slowly and take the point where the reading
starts to rise above its tared noise. That would probably give a more
repeatable Z offset than the trip point plus fixed offsets. Untried.

## To confirm on hardware

- ~~The board's real reply text~~: read on the developer's printer (USB test
  mode, 2026-10-15, `tools/probe_boards.py`): `H7` →
  `command H7 ok. 8596371 60 g \r\n`, three reads within 1 raw count
  of each other. Fields: raw ADC count, then grams; the fifth field (what
  stock and `ad5x_weight` read) is the grams. 60 g untared, nothing on the
  bed. Nothing was sent to the board unasked: no reply before `H7`.
- ~~That `H1` really tares and the probe pin triggers on contact after
  it~~: checked on an X2600E printer (2026-11-21, nothing heated or moved).
  After `WEIGHT_TARE`, `H7` reads about 0 g (raw about 8709000, moving
  by about 100 counts). Pressing the bed by hand gave 660-1800 g and
  `QUERY_PROBE` reported TRIGGERED; released, it read open and about
  0 g again. 34 of 105 samples were triggered, all during presses. The
  trip point is somewhere around 200-900 g (the probe and the weight are
  read a moment apart). Scale: about 56 raw counts per gram. Not yet
  checked with the nozzle touching the bed.
- ~~Reading rate, noise and drift~~ (2026-11-24, X2600E printer, nothing
  moved): about 11 `H7` readings a second through G-code (91 ms each);
  noise about 115 raw counts (2 g) standard deviation; the grams field
  stayed at 0 (20 g steps), so background reading uses the raw count.
  The bed heated to 60 °C drifts the reading by -190 g over 20 minutes
  (at most 0.6 g/s while heating), then holds. `WEIGHT_MONITOR`
  (`docs/nozzle-guard.md`) follows it with a 30 s baseline.
- What `H2 S500`, `H3 S100` and `H3 S200` calibrate (likely a known
  weight in grams); don't send them until known.
- Whether Y-3 is on the bed's edge or past it (where the scrub happens).
