# Printing G-code made for zMod

G-code sliced with zMod's (and Bambufy's) AD5X slicer profiles calls macros
zMod defines. The plugins `zmod-compat`, `nopoop` and `bambufy-compat`
(`docs/plugins.md`) give those names to this system's own macros, so such
files print unchanged. Commands and behaviour follow zMod (ghzserg/zmod,
z_ad5x macro configs), ninjamida's nopoop and QuickSwap plugins and
Bambufy's documented slicer G-code; the macros were written for this
project, nothing was copied.

Checked against the developer's G-code files (about 140, two profile families):
"AD5X Nopoop .4/.6" (59 files: `SAVE_VARIABLE use_trash_on_print`,
`START_PRINT`, `T<n>`, `_GOTO_TRASH`, `_SBROS_TRASH`, `_DISABLE_SENSOR` /
`_ENABLE_SENSOR`, `END_PRINT`) and "Flashforge AD5X 0.4/0.6 nozzle - Home"
(81 files, Bambufy-based: firmware retraction, arcs, `_NOPOOP`). Klipper
batch runs of their tool-change blocks against the fake IFS: every command
exists and does what is described below.

## The Creator 5

zmod-compat 1.7.0 also runs on the Creator 5 (off by default:
`ENABLE_PLUGIN NAME=zmod-compat`). Its macros are in two parts
(`plugin.json` `parts`), and each printer loads only its own: `ad5x.cfg`
(the printer has Flashforge's IFS, `filament.ifs`) holds everything in
this page, unchanged; `creator5.cfg` (several tools, `tool.multi`) holds
the two commands of zMod's Creator 5 and 5 Pro profiles (ghzserg/
zmod_preprocess `profiles/Creator_5`): `START_PRINT EXTRUDER_TEMP=
BED_TEMP= MESH=<bed temperature>` runs the Creator 5's `PRINT_START`
(`FORCE_LEVELING=`, `FORCE_KAMP=`, `TOOL=`, `SOAK=` and `BRIM=` as on the
AD5X; `MESH=`, `Z_OFFSET=`, `INTERNAL=` and `EXTERNAL=` are left out), and
`END_PRINT` runs `PRINT_END`. The profiles' `M190`, `M104 T<n>`,
`SET_PRINT_STATS_INFO` and the slicer's own `T<n>` need nothing from the
plugin. Not checked against real zMod files for the Creator 5 yet.

## Command mapping

| zMod / slicer | Count in the files | Here | Plugin |
|---|---|---|---|
| `START_PRINT EXTRUDER_TEMP= BED_TEMP=` | 140 | `PRINT_START EXTRUDER= BED=`, which draws the prime line (zMod's line purge); `LINE_PURGE` after it only when that line is off (`[gcode_macro _PRIME_LINE] variable_prime_line: 0`), so the line is drawn once either way; without `EXTRUDER_TEMP=`/`BED_TEMP=` the temperatures the file already set (its own `M104`/`M140`), else zMod's 245 / 80. A temperature that is not a number or is out of range stops the start (see the rule below) | zmod-compat |
| `START_PRINT` without `FORCE_*` | | `PRINT_START` decides: the printer's `macros/print_start.cfg` does what the saved `KILN_Z_MODE` says, by default a mesh of the print area every print (zMod's `print_leveling: 1` + `use_kamp: 1`; `SAVE_ZMOD_DATA MESH_TEST=` / `PRINT_LEVELING=` set the mode, "Z before each print" below); the factory one does the stock Z check. The bed heat soak applies too; `SOAK=<s>` and `BRIM=<mm>` (the prime line keeps clear of the brim) are passed on (ours, not zMod's). Since v1.2 the bed heats while the printer homes, the nozzle waits at 140 C (`standby_temp`) for the homing, soak and mesh, parked over the purge box, and heats to the file's temperature in the box at the end; the front-edge probe and scrub is gone (`docs/print-start.md`) | zmod-compat |
| `START_PRINT FORCE_LEVELING=1` / `FORCE_KAMP=1` | | `PRINT_START LEVEL=1 ADAPTIVE=0` / `ADAPTIVE=1` | zmod-compat |
| `START_PRINT TOOL=n` (Bambufy) | | `PRINT_START TOOL=n`: since v1.2 the slot `START_PRINT`'s tool map gives tool n (`IFS_MAP_MODE MODE=loaded ZMOD=1`, zMod's mapping of the file's tools to the loaded slots; with `AUTO_ASSIGN_COLORS=0` the printer's own map) is changed at the purge box right after homing, while the bed heats, and only when it isn't already in the nozzle; already in: no swap and no purge at the box, the prime line flushes the nozzle. TOOL must be a whole number or -1 (see the rule below) | zmod-compat |
| `START_PRINT SKIP_LEVELING= MESH= INTERNAL= EXTERNAL=` | | accepted, not needed | zmod-compat |
| `START_PRINT MESH_TEST= PRINT_LEVELING=` | | not `START_PRINT` parameters on zMod either (its `START_PRINT` doesn't read them): a line each, the saved `KILN_Z_MODE` runs, nothing saved | zmod-compat |
| `START_PRINT Z_OFFSET=` | | ignored, saved Z offset used (zMod with `load_zoffset: 1`, the developer's setting) | zmod-compat |
| `END_PRINT` | 140 | `PRINT_END`; `unload_filament: 1` unloads the IFS lane first (zMod `remove_filament`), with the bed already off (zMod keeps it on until its end); a failed unload stops `END_PRINT` before `PRINT_END`, and a guard then switches the heaters and the part fan off ("END_PRINT: the IFS unload failed" in the console; the head stays where it is) | zmod-compat |
| `T0`-`T3` | 5,665 | `IFS_SWAP` through the tool map (`ifs.cfg`); purge decided by the mode below | core / nopoop |
| `SAVE_VARIABLE VARIABLE=use_trash_on_print VALUE=0|2` | 50 | purge mode for the print's tool changes | nopoop |
| `SAVE_ZMOD_DATA USE_TRASH_ON_PRINT=0|1|2` | | the same save variable (zMod's documented way); another value is refused, not saved. `REMOVE_FILAMENT`, `DISABLE_PRIMING`, `USE_KAMP`: not saved, a line names the `local.cfg` setting here (table below). `ZCONTROL_Z`: not saved, a line ("Nozzle control" below). Other keys: one line, ignored | zmod-compat |
| `SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=0-30` | | saved as `auto_assign_colors` (zMod's name), read by `START_PRINT`: 1 or not set (the default) maps the file's tools to the loaded slots for the print (`IFS_MAP_MODE MODE=loaded ZMOD=1`); 0 keeps the printer's map mode and tool map, with one line at the start. Another value is refused, nothing saved ("Tool map at the print start" below) | zmod-compat |
| `SAVE_ZMOD_DATA MESH_TEST=0-4`, `PRINT_LEVELING=0|1` | | `KILN_Z_MODE MODE=` (saved as `kiln_z_mode`): `MESH_TEST` 3, 4 `auto`; 1, 2 `stock`; 0 `none` (since 1.5.2; before, `stock`); `PRINT_LEVELING=1` `mesh`, `=0` `stock` from mode mesh (auto, stock and none stay). One line says what it became and how it differs from zMod; another value is refused with a line, nothing saved ("Z before each print" below) | zmod-compat |
| `_GOTO_TRASH [SPEED=]` | 337 | into the purge box: X 52.5, Y 229 plus this printer's offset (`TRASH_OFFSET`, else `unit.cfg`; as `_PURGE_BOX_POS` holds it); X first, leaving the box towards Y 220 if inside it; nothing if already there. Since 1.5.1 this and `_SBROS_TRASH` move within the OS's purge box limits (`_KILN_BOX_MOTION`: acceleration 5000 mm/s² at most) and put the print's back after. Since 1.6.1, with a part printed earlier more than 1 mm taller than the nozzle (a print by object; `_KILN_PRINT_TOP`, `ad5x.cfg`), the bed first goes 10 mm (`clearance`) below that part, capped at the bottom switch (a console line when that is less than 2 mm below it), and `_SBROS_TRASH` brings the head back down over the print (Discord report #15) | zmod-compat |
| `_SBROS_TRASH` | 337 | out of the box to Y 220, back in, out again (knocks the purge off); into the box first when X or Y is off it (since 1.6.1; before, only X). Since 1.6.1, after a `_GOTO_TRASH` that lifted over a taller part: back over the print position still lifted (X at Y 220, then Y), then down to the print's Z there, where the slicer left the head (zMod's profile goes there next anyway, `x/y/z_after_toolchange`); a flush in several rounds makes that trip each round | zmod-compat |
| `_DISABLE_SENSOR` / `_ENABLE_SENSOR` | 81 / 81 | toolhead runout sensor (`toolhead`) off / back on, only if it was on | zmod-compat |
| `_NOPOOP` | 1,962 | next tool change: prime only (the prime tower purges) | bambufy-compat |
| `_M106 FAN_MAX_SPEED=` | | part fan at the percentage x 0.5 | bambufy-compat |
| `TIMELAPSE_TAKE_FRAME` | 9,469 | nothing; the `timelapse` plugin ([kiln-timelapse](https://github.com/djvalic/kiln-timelapse)) replaces it | zmod-compat |
| `SET_ACTIVE_SPOOL ID=` / `CLEAR_ACTIVE_SPOOL` | 9 | Spoolman through Moonraker once `variable_spoolman: 1` (otherwise a message; without Moonraker's `[spoolman]` Klipper would stop the print) | zmod-compat |
| `SET_PRINT_STATS_INFO` | 138 | Klipper's, plus pause at a layer | Kiln OS itself (every printer; in zmod-compat up to 1.5.2) |
| `SET_PAUSE_NEXT_LAYER`, `SET_PAUSE_AT_LAYER` | | pause when the layer starts (`MACRO=` default `PAUSE`); Mainsail's and Fluidd's names, not zMod's own | Kiln OS itself (every printer; in zmod-compat up to 1.5.2) |
| `M600` | | filament change: `PAUSE`, Z +50 mm (the bed lowers; zMod's park lift, at most to 5 mm under the top of Z; `variable_lift` in `local.cfg`), then `_GOTO_TRASH` into the purge box. `RESUME` goes back like the IFS swap: still lifted, Y first (out of the box), then X, then Z down over the print position, ending in the same G-code state (modes, speed, E) as before; a filament purged by hand at the box no longer gets dragged onto the bed or the print. `T=`/`TRASH=` do nothing on the AD5X, as in zMod. Not homed: pauses only. The plugin's `PAUSE`/`RESUME` call `ad5x.cfg`'s (`_KILN_PAUSE`/`_KILN_RESUME`): since 1.5.0 every pause parks in the purge box (`M600` then lifts to its 50 mm there, only up: a park already lower near the bottom switch stays) and `RESUME` heats, primes and brushes at the box and goes back lifted, Y then X, then Z, at `M600`'s height after an `M600`. A print that stopped inside the box column (past Y 220, a slicer purge at the box) goes back X first at Y 220, then along Y. With the pause park off (`[gcode_macro _KILN_PAUSE_PARK]` `variable_enable: False`) `M600` returns its own way as above and a pause without `M600` resumes with Klipper's single move. Since 1.6.1 the travel height is also at least 10 mm (`_KILN_PRINT_TOP` `clearance`) above a part printed earlier that is taller (a print by object, Discord report #15), within the same cap | zmod-compat |
| `LINE_PURGE` | | `_PRIME_LINE FORCE=1` (line in front of the labelled objects; the printer's `macros/prime_line.cfg`, a message without it). During a print, skipped with a console line once `PRINT_START` has drawn its prime line; `LINE_PURGE FORCE=1` draws anyway ("KAMP" below) | zmod-compat |
| `LED_ON`, `LED_OFF`, `LED S=0-100` | | chamber light | zmod-compat |
| `NOZZLE_CONTROL WEIGHT=<g>` | | the nozzle-guard plugin's limit, saved, and the guard on: `NOZZLE_GUARD ENABLE=1 THRESHOLD=<g>` (no `WEIGHT=`: only the report, `NOZZLE_GUARD`; zMod would set its default 1500 g); `WEIGHT=0`: `NOZZLE_GUARD ENABLE=0`. No restart (zMod restarts Klipper or the printer). zMod's usual 800-1500 g are far less sensitive than the guard's 300 g; the value is used as given. Not a number or under 20 g: a line, nothing changed ("Nozzle control" below) | zmod-compat + nozzle-guard |
| `ZCONTROL_ON`, `ZCONTROL_PAUSE`, `ZCONTROL_AUTO` / `ZCONTROL_OFF` | | `NOZZLE_GUARD ARM=1` / `ARM=0`: watch / stop watching for the rest of the print (arming works during a print only) | zmod-compat + nozzle-guard |
| `ZCONTROL_ABORT` | | `NOZZLE_GUARD ARM=1` and a line: a hit pauses here, Klipper is not stopped | zmod-compat + nozzle-guard |
| `ZCONTROL_STATUS` | | `NOZZLE_GUARD` (state, limit, largest push of the print) | zmod-compat + nozzle-guard |
| `ZCONTROL_Z Z=`, `SAVE_ZMOD_DATA ZCONTROL_Z=` | | accepted, a line, no effect (a hit pauses at any height) | zmod-compat |
| `M300`, `PLAY_MIDI FILE=` | | the speaker (`ad5x_sound`, system): beep, MIDI files from the config folder's `midi/` or the image's sounds | system |
| `G10`, `G11`, `SET_RETRACTION` | 128,759 / 128,704 / 2 | Klipper `[firmware_retraction]`: 0.7 mm at 35 mm/s (zMod's values; the Home profile says 1.4 mm, which zMod didn't apply) | core (`ad5x.cfg`) |
| `G17` (and `G2`/`G3`) | 3,527 | Klipper `[gcode_arcs]` | core |
| `SET_VELOCITY_LIMIT`, `M204`, `M220`, `M106`, `SET_FAN_SPEED FAN=fanM106`, `G92`, `M104`/`M109`/`M190`, `M400`, `G4`, `M73`, `RESPOND`, `SAVE_VARIABLE`, `EXCLUDE_OBJECT_*`, `SET_PRESSURE_ADVANCE` | | Klipper's own, or `ad5x.cfg` (M106 P2 is ignored: no chamber fan) | core |
| `ENABLE_PLUGIN NAME=`, `DISABLE_PLUGIN NAME=` | | plugin manager (`docs/plugins.md`), plus `LIST_PLUGINS` | core |
| `CLEAR_NOZZLE`, `LOAD_FILAMENT`, `UNLOAD_FILAMENT`, `AUTO_FULL_BED_LEVEL`, `BED_LEVEL_SCREWS_TUNE` | | the printer's `macros/quick_actions.cfg` (screen quick actions, `docs/config-layout.md`) | core |
| `LOAD_CELL_TARE` | | `ad5x.cfg` (strain-gauge tare) | core |

`TOOL=` rule (issue #12, same check as `PRINT_START`): a whole number
loads that slicer tool; `-1` or no `TOOL=` loads none. Anything else loads
no tool and the console shows an error. That covers an unexpanded
placeholder such as `TOOL=[initial_tool]` (before this check it became tool
0) and an empty `TOOL=`, which used to load tool 0 and now loads none. Use
the slicer's expanded value.

Temperature rule (same check in `START_PRINT` and both `PRINT_START`s): an
`EXTRUDER_TEMP=`/`BED_TEMP=` (`EXTRUDER=`/`BED=`) that is not a number, such
as an unexpanded `[nozzle_temperature_initial_layer]` or
`{first_layer_temperature[0]}`, or an empty value, stops the print before
anything heats, with an error naming the parameter and the value received.
So does a nozzle below `min_extrude_temp` (170 here; never below 150) or
above `max_temp` (350), and a bed above its `max_temp` (130). Bed 0 is
accepted: the bed stays off, which some PLA profiles choose. zMod itself
turns such text into 0 with `|float` and then skips heating that heater
(`_WAIT_TEMP` heats only a non-zero target), so the print starts with a
cold nozzle or bed; before this check START_PRINT here passed the 0 on and
`PRINT_START` heated to 0. A missing parameter is not an error: the file's
own `M104`/`M140`, else the default (above).

Not provided (no file calls them; zMod-only machinery): zMod's other
`SAVE_ZMOD_DATA` settings (see the table), `REBOOT` / `SHUTDOWN` (shell
access from Klipper), `PID_TUNE_BED` / `PID_TUNE_EXTRUDER` (use
`SETUP_WIZARD_STEP STEP=pid`: its results are kept in `ad5x-tuning.cfg`,
which `SAVE_CONFIG` can't), `COLDPULL`, zMod's
camera, MIDI, Telegram and display macros, Bambufy's colour dialogs,
`POOP` and port sensors, QuickSwap's calibration macros (`IFS_TUNE` does
that here).

## Tool map at the print start (AUTO_ASSIGN_COLORS)

zMod matches the file's tools to the spools in the IFS by material and
colour when a print starts (`AUTO_ASSIGN_COLORS`, on by default); with
`AUTO_ASSIGN_COLORS=0` it uses the slots set before. zmod-compat's
`START_PRINT` does the same with the saved `auto_assign_colors`:

| `auto_assign_colors` | `START_PRINT` | Tool map for the print |
|---|---|---|
| not set (the default), 1 | `IFS_MAP_MODE MODE=loaded ZMOD=1` before `PRINT_START` | the file's tools to the loaded slots by material and colour (`klipper/ad5x/extras/ifs.py`); the map mode from before comes back when the print ends, in any state |
| 0 | no `IFS_MAP_MODE`, one console line | as the printer has it: fixed mode keeps T0-T3 -> slots 1-4 and any `IFS_MAP_TOOL` (console or screen) set before the print; loaded mode stays loaded |
| 2-30 | as 1 | as 1; zMod's checks that stop a silent print on a poor match are not done (a line says so when it is saved) |

Set it from the console, kept in `variables.cfg` over restarts:

```
SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=0
SAVE_ZMOD_DATA: auto_assign_colors = 0, START_PRINT keeps the printer's tool map (IFS map mode and IFS_MAP_TOOL / screen choices), no matching to the loaded slots
```

and at each zMod-profile print start:

```
START_PRINT: tool map kept (IFS map mode fixed), the file's tools are not matched to the loaded slots. SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=1 turns the matching back on
```

`SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=1` turns the matching back on. Any value
other than a whole number 0-30 is refused with an error line and nothing is
saved. The map itself is ifs.py's (and the tool map still resets when the
print ends, as for every print); this setting only decides whether
`START_PRINT` asks for the loaded-slot matching. zMod's colour dialog
(`SILENT`, `SCAN_FILE_COLORS`) has no counterpart here.

## Z before each print (MESH_TEST, PRINT_LEVELING)

zMod decides with two settings what happens to Z before each print:
`print_leveling` (1: a mesh before every print) and, when that is 0,
`mesh_test` (0 to 4, its default 1). Kiln has one saved setting,
`KILN_Z_MODE MODE=mesh|auto|stock|none` (`docs/ad5x/bed-weighing-board.md`,
issue #111). zmod-compat's `SAVE_ZMOD_DATA` sets it by calling
`KILN_Z_MODE`, so `printer['gcode_macro KILN_Z_MODE']` (what screens
read) follows:

| zMod | What zMod does | `KILN_Z_MODE` | Difference here |
|---|---|---|---|
| `MESH_TEST=0` | no test, prints on the saved mesh | `none` | the same: the saved `default` mesh and Z offset, nothing probed. No `default` mesh saved: the start stops before anything moves (zMod prints on whatever mesh is loaded). Until zmod-compat 1.5.2 (no mode `none` yet) this was `stock` |
| `MESH_TEST=1` | probe once, stop the print when it is outside the mesh's lowest point - 0.21 mm to highest point + 0.21 mm | `stock` | Kiln's stock centre check against the centre saved with the full mesh, not zMod's min/max test; it stops only for a centre more than 0.5 mm above the saved one |
| `MESH_TEST=2` | as 1, KAMP instead of the stop | `stock` | as 1; stock never meshes (`MODE=auto` meshes the print area when the centre is off) |
| `MESH_TEST=3` | AutoZOffset: probe the mesh centre, add the difference to the Z offset when it is under 0.31 mm, else stop with an error | `auto` | further off than `auto_max` (0.30 mm) Kiln meshes the print area instead of stopping |
| `MESH_TEST=4` | as 3, KAMP instead of the error | `auto` | the same |
| `PRINT_LEVELING=1` | a mesh before every print (native screen or KAMP), `MESH_TEST` not used | `mesh` | the print area (`adaptive_mesh: 1`, zMod's `USE_KAMP=1`) or the whole bed (`adaptive_mesh: 0`); with `MESH_TEST=` in the same command the mesh wins, as on zMod |
| `PRINT_LEVELING=0` | no mesh before every print, `MESH_TEST` decides | `stock` from mode `mesh`; `auto`, `stock` and `none` stay (nothing saved) | with `MESH_TEST=` in the same command `MESH_TEST` picks the mode; Kiln doesn't remember a `MESH_TEST` sent while the mode was `mesh` |

Any other value (`MESH_TEST=5`, `PRINT_LEVELING=yes`, an empty value) is
refused with an error line and nothing is saved; the file goes on. One
line says what the mode became and how it differs, then `KILN_Z_MODE`
reports as usual:

```
SAVE_ZMOD_DATA: MESH_TEST=3 is KILN_Z_MODE MODE=auto: zMod's AutoZOffset: the bed centre probed, the difference from the saved mesh added to the Z offset within 0.30 mm. Further off, Kiln meshes the print area, where zMod's 3 stops the print with an error (its 4 meshes too)
Z before each print: auto (saved with KILN_Z_MODE)
SAVE_ZMOD_DATA: MESH_TEST=7 is not 0, 1, 2, 3 or 4, not saved
SAVE_ZMOD_DATA: PRINT_LEVELING=0, Z mode stays auto (it does not mesh before every print already), nothing saved
```

Other differences from zMod's AutoZOffset: Kiln probes at its standby
temperature (140 C) after brushing the nozzle at the purge box; zMod
wipes on the bed and cools to `TEMP_TEST_MIN` / `TEMP_TEST_MAX` (121 /
151 C, not used here). Kiln compares against the centre saved with the
last full `BED_MESH_CALIBRATE` (`ad5x_center_z`), zMod against the mesh
point at the centre; with no saved centre or `default` mesh mode auto
meshes the print area. `START_PRINT FORCE_KAMP=1` / `FORCE_LEVELING=1`
mesh for that print in any mode, as on zMod.

`MESH_TEST=` / `PRINT_LEVELING=` on a `START_PRINT` line are not zMod
parameters (zMod's `START_PRINT` doesn't read them): a line each, the
saved mode runs, nothing is saved.

## Nozzle control (nozzle-guard plugin)

zMod's `NOZZLE_CONTROL` and its `ZCONTROL_*` switches drive the
`nozzle-guard` plugin here (`docs/nozzle-guard.md`), which is off by
default. With it off, each of these commands shows one line ("the
nozzle-guard plugin is off, ignored", and how to turn it on: Settings >
Safety & Alerts, or `ENABLE_PLUGIN NAME=nozzle-guard`) and the file goes
on printing; none of them raises an error.

Differences from zMod:

- A hit always pauses the print and the bed stays hot. zMod's abort mode
  (a Klipper shutdown, which turns the bed off) is not copied:
  `ZCONTROL_ABORT` and `ZCONTROL_AUTO` arm the guard the same way as
  `ZCONTROL_PAUSE`, and `ZCONTROL_Z` (zMod's height between abort and
  pause) does nothing.
- `PRINT_START` (also through `START_PRINT`) arms the guard at the end of
  the start, after homing, Z check, mesh, purge and the first colour. zMod
  arms early in its `START_PRINT`; a `ZCONTROL_ON` or `ZCONTROL_PAUSE` in
  the file during the start arms it earlier here too, and `PRINT_START`
  arms it again (new baseline) at its end.
- zMod's own `PAUSE` / `RESUME` switch its control off and on. Here the
  guard doesn't watch while paused and watches again on resume by itself;
  after a `ZCONTROL_OFF` it stays off until a `ZCONTROL_ON` or the next
  print, a resume included.
- `NOZZLE_CONTROL WEIGHT=` takes effect at once; zMod restarts Klipper (or
  the printer with its native screen). The guard needs several readings in
  a row over the limit (3 by default), zMod one.
- zMod's control is off until `NOZZLE_CONTROL` is first called; the
  guard is on (300 g) once its plugin is enabled.

## Purge modes (nopoop plugin)

zMod's save variable `use_trash_on_print`, which the Nopoop profiles set
at the start of each file (the Home profile files don't set it;
`SAVE_ZMOD_DATA USE_TRASH_ON_PRINT=` sets it too):

| Value | zMod name | Tool change in a print here |
|---|---|---|
| 0 | nopoop | layer 1 (or no layer info): cut, unload, load, then only **prime**: IFS and extruder feed `prime_length` (12 mm) past the head sensor at the purge box, wipe on the box edge (`prime_gcode`), back to the print. From layer 2 on (`prime_at_print`, as zMod): cut, back to where the print stopped (the prime tower, at print Z), unload, load and prime there, flatten the bead (`prime_at_print_gcode`), go on. The slicer's prime tower takes the purge |
| 2 | slicer-controlled purge | the layer-1 way (prime at the box) on every layer; the slicer then flushes at the box itself (`_GOTO_TRASH`, `G1 E...`, `_SBROS_TRASH`) |
| 1, unset, anything else | (default) | full purge at the box as stock: rounds of 90 mm push + flush |

With 0 or 2, `PRINT_START` doesn't purge at the box either: a first
colour it has to change (v1.2: at the box while the bed heats) only
primes there, and one already in the nozzle isn't touched. The prime line
flushes the nozzle, as zMod's line purge (`docs/print-start.md`, "Purge
modes").

- Outside a print (console, screen, `IFS_LOAD`) every swap purges, as on
  zMod.
- `_NOPOOP` (bambufy-compat) makes the next tool change prime only,
  whatever the variable says; a Bambufy file's tool changes without it
  keep the variable's mode (default: purge at the box, on top of the
  slicer's flush in Bambufy's "poop" mode).
- `IFS_SWAP PURGE=0|1` decides it for one swap, in a print or not.
- The value stays in `variables.cfg` until a file sets another one, as on
  zMod: a later file that doesn't set it (or a file from another profile)
  uses the last value. zMod's profile notes warn about the same.

Differences from zMod:

- Mode 0 from layer 2 on primes at the print, as zMod, only when it is
  safe: the layer must be known (`SET_PRINT_STATS_INFO`, which zMod
  profiles send), the file must label its objects, and the print position
  must be at least 5 mm outside every object's outline and not inside an
  object. Otherwise (and with `prime_at_print: False` in `local.cfg`'s
  `[ifs]`) the change primes at the box, which costs a few seconds and
  keeps the bead off the part. zMod primes wherever the head is, so a
  file in mode 0 without a prime tower gets the bead on the part there.
- The flatten move here is a 3 mm square around the bead without
  extrusion (`prime_at_print_gcode`), not zMod's pattern.
- The first tool after `START_PRINT` in a mode-0/2 file only primes, as
  on zMod. Neither purges at the box at the start: zMod's line purge (with
  KAMP) and the prime line here flush the nozzle. When `PRINT_START` loads
  the first colour itself (`TOOL=`), the prime line runs after that load,
  so it flushes the new colour.
- The prime length: zMod inserts 12 mm (plus its
  `filament_unload_before_cutting`, 0 by default); QuickSwap's
  `insert_base_distance` was 8 mm on the developer's printer, plus its own
  pre-cut retract. This system doesn't retract before the cut by
  default, so 12 mm is the starting point. Thin first prime-tower lines:
  raise `prime_length` in `local.cfg` (`[ifs]`); blobs on the tower:
  lower it.
- Pre-cut retract (experimental, off by default; PR #99): zMod's
  `filament_unload_before_cutting` here is `[ifs] pre_cut_retract_length`
  (mm, 0 = off, at most 20) with `pre_cut_retract_speed` (mm/min, at most
  600, default 600). Only in a print in mode 2 (the slicer's flush at the
  box), PLA to PLA, with the slot loaded by Kiln itself, the toolhead
  sensor seeing filament, the nozzle hot and flow and speed at 100 %: the
  lane is released and the extruder pulls the old strand back that far
  before the cut, and the prime then feeds `prime_length` plus that much,
  so the nozzle ends up as full as without it. Less of the old colour
  stays below the cutter, so a smaller flush in the slicer may do (not
  guaranteed: check the colour). Any other swap (mode 0 and 1, outside a
  print, an auto-refill, PETG) runs as before; `klippy.log` says why
  (`pre-cut retract skipped: ...`). If the toolhead sensor clears during
  the retract the swap stops before the cut with an error, as any failed
  swap does. Start with 5 to 10 mm and watch the filament path:
  retracting soft PLA far up the hotend can jam it.

  ```
  [ifs]
  pre_cut_retract_length: 10
  pre_cut_retract_speed: 600
  ```
- After every tool change the head goes back to the print position
  (`after_gcode`); in mode 2 the slicer's `_GOTO_TRASH` then goes to the
  box again. zMod stayed at the box in mode 2.

## The developer's zMod settings and their counterparts

| zMod (variables.cfg / user.cfg) | Here |
|---|---|
| plugins recommend, nopoop, quickswap | `recommend`, `nopoop` plugins (migration enables them); QuickSwap: `IFS_TUNE` |
| `use_trash_on_print = 0` (global) | set by each Nopoop file; Home files leave the last value |
| `clear = 'LINE_PURGE'`, `disable_priming = 0` | `START_PRINT` `variable_line_purge: 1`; the line itself: `macros/prime_line.cfg` (`_PRIME_LINE`) |
| `remove_filament = 1` | `END_PRINT` `variable_unload_filament` (0 by default; set 1 in `local.cfg` to unload at the end; the bed goes off before the unload, and a failed unload still ends with the heaters and part fan off) |
| `load_zoffset = 1` | always: the saved Z offset (`zoffset`) |
| `use_kamp = 1`, `print_leveling = 1` | the default: `PRINT_START` meshes the print area every print (`KILN_Z_MODE` mesh, `variable_adaptive_mesh: 1` in `macros/print_start.cfg`; `KILN_Z_MODE MODE=stock` for the stock Z check, `MODE=auto` for zMod's AutoZOffset, `MODE=none` for its `mesh_test = 0`, no probing); no KAMP include needed ("KAMP" below) |
| `auto_assign_colors` | the same save variable (`SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=`; "Tool map at the print start" above) |
| `mesh_test` | `KILN_Z_MODE` ("Z before each print" below; `SAVE_ZMOD_DATA MESH_TEST=` sets it) |
| `[extruder] pressure_advance: 0.035` (0.6 nozzle) | the files set it with `SET_PRESSURE_ADVANCE`; for others put it in `local.cfg` |
| `[quickswap] insert_base_distance: 8.0` | `[ifs] prime_length` (see above) |
| `filament_unload_before_cutting` | `[ifs] pre_cut_retract_length` (experimental, mode 2 PLA only; see above) |
| `[zmod_ifs]` | none needed (`klipper/ad5x/extras/ifs.py`) |

Example `local.cfg` lines:

```
[gcode_macro END_PRINT]
variable_unload_filament: 1

[ifs]
prime_length: 14

[firmware_retraction]
retract_length: 0.8
```

## KAMP

zMod ships its own modified copy of KAMP (the `KAMP/` folder next to its
macro configs), not upstream KAMP:

- The mesh macro is renamed `_KAMP_BED_MESH_CALIBRATE`. zMod's own
  `BED_MESH_CALIBRATE` calls it only when `use_kamp` is 1 (otherwise
  Klipper's full mesh), and zMod's `KAMP` macro calls it for
  `START_PRINT FORCE_KAMP=1`.
- Its `LINE_PURGE` is the line behind zMod's `clear` default
  (`LINE_PURGE`); `_SMART_PARK` parks next to the print area;
  `_KAMP_Settings` holds the print area zMod reads from the file
  (`fast_*` variables).
- It depends on zMod-only macros and settings: `_TEST_MIN_MAX`,
  `_CLEAR2`, `_CLIENT_VARIABLE`, the `[zmod]` section's language, and
  `_DISABLE_SENSOR` / `_ENABLE_SENSOR` (zmod-compat has these two). Copying
  zMod's `KAMP/` folder to this printer therefore fails at print time with
  unknown commands. Don't copy it.

Here `PRINT_START` does both jobs itself (`macros/print_start.cfg`: a mesh
of the print area every print; `macros/prime_line.cfg`: the prime line in
front of the objects), so no KAMP files are needed (neither zMod's copy
nor upstream KAMP) and slicer profiles don't need `BED_MESH_CALIBRATE` or
`LINE_PURGE` in their start G-code; zMod-made files call only
`START_PRINT`.

`use_kamp` differs: on zMod it changes every `BED_MESH_CALIBRATE`, the
one typed in the console included. Here `variable_adaptive_mesh`
changes only the mesh `PRINT_START` makes; `BED_MESH_CALIBRATE` from the
console stays Klipper's mesh (whole bed unless `ADAPTIVE=1`).

Since issue #73, during a print a `BED_MESH_CALIBRATE`, `LINE_PURGE` or
`VORON_PURGE` (upstream KAMP's `Voron_Purge.cfg`) after `PRINT_START` is
skipped with a console line, as `PRINT_START` has already meshed and drawn
its prime line (`FORCE=1` runs it anyway; a `BED_MESH_CALIBRATE` with
`PROFILE=` or `ADAPTIVE=0` always runs). `SMART_PARK` (upstream
`Smart_Park.cfg`) is harmless and not skipped. This check is Kiln's own:
zMod has none, as its profiles put only `START_PRINT` in the start
G-code.

Klipper start shows a warning (Fluidd and Mainsail list it with Klipper's
warnings; also in the console) when a config replaces the `gcode:` of
these commands, not for an include as such:

- `BED_MESH_CALIBRATE`: upstream KAMP's `Adaptive_Meshing.cfg` does this
  (zMod's copy doesn't: its macro has another name). Kiln's mesh then runs
  without the strain gauge tare, and no full mesh saves the bed centre
  (`ad5x_center_z`) any more.
- `LINE_PURGE` (upstream KAMP's `Line_Purge.cfg`, or another config): only
  while Kiln's prime line is on.

With upstream KAMP's `BED_MESH_CALIBRATE` in place, don't turn Kiln's mesh
off (`KILN_Z_MODE MODE=stock`, or `mesh_every_print: 0` with no mode
saved): the stock Z check then needs a saved bed centre, which only Kiln's
full mesh writes, so without one each print stops at the start with "no
bed centre is saved with the default bed mesh" (mode auto meshes the print
area instead each time).
Remove the KAMP include instead.

`docs/print-start.md`, "One mesh and one prime line per print", has the
details and the settings to let the slicer's mesh or line run instead.

## First tool load of a print

With the slicer's prime tower on (`use_trash_on_print` 0 or 2), the first tool
change after a print starts only primes (the nozzle is filled), and the bed
prime tower purges it. On 2026-10-17 a nopoop print started with the previous
colour in its first layer, which is why the box purge existed; in trash mode
(`use_trash_on_print` 1) that box purge still runs. Later changes follow
`use_trash_on_print`. A resume from pause is not
a new print. A first tool that is already in the nozzle is not purged
in any mode (v1.2: `PRINT_START` no longer purges at the box first; the
prime line flushes the nozzle). One `PRINT_START` has to change is
changed at the box while the bed heats: in trash mode with the full
purge, in mode 0 or 2 only primed.
