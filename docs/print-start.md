# Print start

`PRINT_START` follows the order the stock app uses before every print,
recorded in the sandbox (`tools/qemu/run_firmwareexe.sh`, runs with and
without "level before print"). Values only, no vendor code. Two versions
(`docs/config-layout.md`): the factory one in `klipper/ad5x.cfg` (read-only
image) does exactly the stock steps; the printer's editable
`macros/print_start.cfg` (template `klipper/macros/print_start.cfg`),
read after it, replaces it with this system's start: a mesh of the print
area every print, a status line per step, a quick purge instead of a
reload when the first tool is already in, a prime line otherwise.

## Slicer start G-code

```
IFS_SET_COLOR CHANNEL=1 COLOR="{filament_colour[0]}"   ; one per used slot, optional
; or IFS_SET_MATERIAL SLOT=1 TYPE=PLA COLOR=FF0000 (bare hex)
PRINT_START BED=[bed_temperature_initial_layer_single] EXTRUDER=[nozzle_temperature_initial_layer] TOOL=[initial_tool]
```

| Parameter | Default | Meaning |
|---|---|---|
| `BED` | 60 | Bed temperature |
| `EXTRUDER` | 220 | Nozzle temperature |
| `TOOL` | -1 | First slicer tool; loads IFS channel `tool_map[TOOL]` (`TOOL+1` unless `IFS_MAP_TOOL` changed it). -1 or no IFS: skipped |
| `LEVEL` | `mesh_every_print` (1; factory: 0) | 1 = new bed mesh instead of the centre Z check, 0 = the stock check |
| `SOAK` | the calibrated settle time of the nearest calibrated bed temperature, scaled by how far the bed rose (a hotter target never gets less than the calibration), else `soak_per_degree` 3 s per °C it rose; at most `soak_max` 600 s; 0 when the bed was within 5 °C of `BED` already | Bed heat soak in seconds before the Z check / mesh, counted from when the bed reached `BED` (the purge and brushing count). Set it when the slicer heats the bed (`M190`) before `PRINT_START` |
| `ADAPTIVE` | `adaptive_mesh` (1; factory: 0) | 1 = the mesh covers only the print area (slicer object labels; whole bed without them). Not saved as a profile: the full `default` mesh stays |

## Steps (stock order)

1. Heaters and part fan off, absolute positioning and extrusion, mesh and
   Z offset cleared (`_SET_GCODE_OFFSET Z=0`: not saved). Home Z, X, Y.
2. To the purge box (X52.5, Y220 then Y229). Bed to `BED`, `Z5`, nozzle to
   `EXTRUDER`, wait for both.
3. Purge 90 mm at F300 with the fan off, fan S125 for 3 s, retract 3 mm,
   wipe (Y220/Y229 twice, end at Y220).
4. Nozzle to 180 and wait until it is there (Kiln, both starts: stock
   brushes while it is still cooling from the print temperature), brush
   twice across the box (X65 to X78 at Y229).
   Part fan off (stock leaves the purge's S125 on until the bed-edge
   scrub; `macros/` only, the factory start keeps stock's).
   Then the rest of the bed heat soak, if any ("Heat soak m:ss"): the
   plate's surface keeps warming and growing after the sensor reads the
   target, which would shift the Z check (e.g. a cold start to 80 °C:
   180 s from reaching it, about 2 minutes of which the purge and
   brushing already took).
5. `_CHECK_Z` (see `docs/bed-weighing-board.md`): tare and probe the front
   edge, scrub the nozzle there while it cools to 140 (screen: "Cleaning
   nozzle on the bed edge"; it runs just above the edge, it isn't
   printing), up to Z5 and wait there with the part fan on until the
   nozzle is at 140 (Kiln, both starts: stock probes on while it is
   still hotter and can ooze onto the bed), fan off, then either run
   `BED_MESH_CALIBRATE ADAPTIVE=1` ("Bed mesh: print area"; with
   `ADAPTIVE=0` a full `BED_MESH_CALIBRATE`, "Bed mesh: whole bed";
   `LEVEL=1`, the `macros/` default) or tare, probe the
   centre and set the Z offset from the drift ("Checking Z", `LEVEL=0`,
   the stock default). Loads the mesh. The Z offset is then
   the saved one (`zoffset` in `variables.cfg`, written by every
   `SET_GCODE_OFFSET Z=`/`Z_ADJUST=` at idle and by every `Z_ADJUST=`
   (baby-step) during a print, which moves the saved value by the step,
   each save with the console line "Z offset
   saved: <z> mm"; a `Z=` during a print, e.g. from the slicer's G-code, is
   applied for that print only and not saved (issue #111); made the live
   offset at each Klipper start while idle and Z not homed, so an idle
   baby-step moves it too; seeded at first
   start from `unit.cfg` `z_offset` = stock `zProbeOffset`), as stock sends its tuned offset at
   print start; the measured drift is reported, not applied. A centre
   more than 0.5 mm above the saved one (`_CHECK_Z_APPLY` `max_rise`;
   the saved mesh is too low, e.g. saved after a Z slip) stops the start
   with "bed centre is N mm above the saved mesh": re-run the bed mesh.
   Normal drift is about 0.1 mm.
6. `Z50`, back to print temperatures, wait ("Heating to print temperature").
7. With `TOOL` ("Loading first colour"): load the first tool's channel
   (through the tool map) with `IFS_SWAP` (from an empty toolhead that is
   one purge round, as stock). The factory start always loads it fresh
   (`FORCE=1`, as stock); `macros/print_start.cfg` purges 90 mm once at the
   box instead when that channel is already loaded.

When the slicer purges (`nopoop` plugin, `use_trash_on_print` 0 or 2 when
`PRINT_START` runs) `macros/print_start.cfg` skips step 3, as zMod does
with its line purge: the console says "Slicer purges
(use_trash_on_print 0): no purge at the box", the nozzle is still brushed,
and the prime line (below) flushes it in front of the objects. A first
colour that has to be loaded only primes at the box (12 mm, the swap's
`prime_length`); the prime line then runs after it, so the change from
the old colour goes into the line, not into the first layer. Nothing is
retracted in that start, so the prime line puts nothing back first. Set
the variable before `PRINT_START` in the start G-code: a later line only
counts from the next print. The factory start keeps the stock purge.

Without a tool load `macros/print_start.cfg` draws the prime line
(`_PRIME_LINE`, `macros/prime_line.cfg`, "Prime line"): back to the
plate's front, put the 3 mm retract back, prime 8 mm in place (a small
puddle that anchors the line), a 60 mm line 5 mm in front of the objects
at Z 0.3, 2.5 x the nozzle wide (1.5 mm on a 0.6 nozzle, about 11 mm of
filament at 10 mm/s), then a 10 mm wipe, 0.5 mm retract and lift. Beside
the objects when they reach the plate's front edge; skipped with a
message when there is no room. The old line (3 mm before, 6 mm over
60 mm at 20 mm/s) only undid the retract and didn't stick. The factory
start has no prime line (stock).

## One mesh and one prime line per print (KAMP, issue #73)

A slicer start G-code written for KAMP (or Klipper's own adaptive mesh)
calls `BED_MESH_CALIBRATE` and `LINE_PURGE` (or `VORON_PURGE`) after
`PRINT_START`, which has already meshed the print area and drawn the
prime line. While a print runs, such a second call is skipped, with one
console line saying why ("BED_MESH_CALIBRATE skipped: PRINT_START already
meshed the bed for this print ..."). `klipper/extras/ad5x_config.py`
wraps these commands at Klipper start, whoever defines them (Kiln,
zmod-compat, KAMP), and reads what the print already did from
`_KILN_START_DONE` (`klipper/ad5x.cfg`): the print's time when
`_CHECK_Z_SCRUB` meshed / `_PRIME_LINE` drew, or when one of these
commands ran during the print (a `LINE_PURGE` from zmod-compat's
`START_PRINT` that is KAMP's, for example, so the file's own one after it
is skipped). `_CHECK_Z` (every start), `PRINT_END` and `CANCEL_PRINT`
forget the marks, and so does loading a file to print (Klipper's
`virtual_sdcard:reset_file`), so a print that ended with an error leaves
none for the next one; a mark later than the print's time is ignored as
a second check.

Not skipped: anything outside a print (console, screen, setup wizard);
`BED_MESH_CALIBRATE FORCE=1`, `PROFILE=<name>` or `ADAPTIVE=0`;
`LINE_PURGE FORCE=1`, `VORON_PURGE FORCE=1`; a `BED_MESH_CALIBRATE` /
`LINE_PURGE` before `PRINT_START` (that mesh is cleared by
`PRINT_START`'s `BED_MESH_CLEAR`: take it out of the start G-code). To
let the slicer's mesh run instead of Kiln's, `mesh_every_print: 0` in
`local.cfg` (or `LEVEL=0`): `PRINT_START` then does the stock centre Z
check, and the later mesh runs. Not with KAMP's `Adaptive_Meshing.cfg`
included: with its `BED_MESH_CALIBRATE` no full mesh saves the centre Z
(`ad5x_center_z`), so that check compares against an old one or stops
the start with "no saved centre Z" (`_CHECK_Z_APPLY`); remove the include
instead (the skip message says so too). For the slicer's purge line
instead of Kiln's, `[gcode_macro _PRIME_LINE]` `variable_prime_line: 0`.

KAMP's own files are not needed: `PRINT_START` already meshes only the
print area (`adaptive_mesh`) and draws its line in front of the objects.
Including KAMP's `Adaptive_Meshing.cfg` in `local.cfg` replaces Kiln's
`BED_MESH_CALIBRATE` (same section, read later: its `gcode:` and
`rename_existing:` win), so that mesh, the one in `PRINT_START` included,
runs without the strain gauge tare and a full mesh no longer saves the
centre Z. Klipper start then shows a warning (Fluidd and Mainsail list it
with Klipper's warnings; also in the console) naming the file; a
`LINE_PURGE` from another config gets one too while Kiln's prime line is
on (it says the later `LINE_PURGE` draws a second line when an edited
`macros/prime_line.cfg` from before this change doesn't note its line).

Screen status line (`M117`, also in the console) for each step: Homing,
Heating bed and nozzle, Purging at the box, Heat soak m:ss, Checking Z,
Cleaning nozzle on the bed edge, Bed mesh: print area / Bed mesh: whole bed /
Checking Z, Heating to print temperature, Loading first colour or Prime line;
cleared at the end. The touch screen's print start steps (HelixScreen's AD5X
profile, patch 0067) match these texts, so keep them in step when one changes.

The print file follows. Slicer end G-code: `PRINT_END` (retract 2 mm, lift 10 mm, park at X107.5 Y215, heaters, fans and X/Y/E motors off). `CANCEL_PRINT` does the same after stopping the file. Stock's swap at the first `T<n>` and the end of the
print are not part of this macro.

## Nozzle size

The factory config is for the 0.4 mm nozzle most AD5X have. After
fitting a different nozzle, the whole setup is not needed: the hotend
PID (`SETUP_WIZARD_STEP STEP=pid HEATERS=extruder`) and the first-layer
Z offset test are worth redoing (the touch screen offers both after a
change in Settings); the bed PID, mesh, input shaper and IFS tuning stay
valid. Another size
is set with `SET_NOZZLE_SIZE SIZE=0.6` (0.2, 0.25, 0.4, 0.6, 0.8, 1.0),
the setup wizard's Nozzle Size step or Settings > Nozzle Size on the touch
screen: it writes the printer's `nozzle.cfg` and restarts Klipper. The
prime line width (2.5 x the nozzle), the IFS purge lengths (nozzle / 0.4),
the setup wizard's first-layer test and Klipper's extrusion limits follow
it. A bigger nozzle can also flush faster at colour changes:
`[ifs] flush_speed` in `local.cfg` (stock 300 mm/min).

## Cancel during the print start

Klipper runs a cancel only after the G-code command that is running, and
while a print starts that is the whole `PRINT_START`. `ad5x_soak` wraps
Klipper's `pause_resume/cancel` endpoint (Moonraker `printer.print.cancel`:
the touch screen, Fluidd, Mainsail) and notes the cancel when it arrives
(`printer.ad5x_soak.cancel`). The heating waits (`_PRINT_START_HEAT`, as
`TEMPERATURE_WAIT MINIMUM=` or M109; also the cooling waits to 180 and
140) and the bed heat soak then end within
a second, and `_PRINT_START_CHECK` ends the start between steps (after the
homing and the box purge, before the edge scrub, before the mesh, after
the Z check, before the first colour), always with the toolhead still. A
probe, the mesh or an IFS swap that is running finishes first. The
`CANCEL_PRINT` that was waiting then runs as on any cancel: heaters off,
park, the print shows as cancelled. The console shows "Print start
cancelled" once per macro level.

## Bed heat soak (`klipper/extras/ad5x_soak.py`)

The bed sensor reaches its target minutes before the plate's surface
stops warming and growing; a Z check made at once is off by what is still
to come. `BED_SOAK_CALIBRATE BED=80` measures it on this printer: from a
cold bed (below 40 °C), nozzle at 140 °C and held there 5 minutes
first (`NOZZLE_SOAK=`: the hotend keeps growing after its sensor reads
the target, which would count as bed movement), it probes the centre and
four points 30 mm in from the corners every 60 s, prints each round, and
stops when every point's 3-round average has stayed within 0.02 mm for 4
minutes (at most 25 minutes). The load cells scatter about 0.03 mm between
touches, hence the averaging and the 0.02 mm band. It saves per
temperature the centre's settle time (`PRINT_START` checks Z there), the
slowest corner's, the centre's total change and the shape change (corners
against the centre) in the save variable `ad5x_bed_soak`
(`printer.ad5x_soak.calibration`). Run it once per bed temperature you use
(60, 80, 100). `PRINT_START` then soaks the centre's settle time after the
bed is hot, minus the purge and brushing time.

Measured (2026-10-20, 60 °C from 17 °C): the centre moved 0.16 mm and was
within 0.02 mm of its final level after 5 minutes; the corners moved
0.06-0.12 mm, the front-right one crept about 0.03 mm more until 13
minutes. Saved soak: 300 s. At 80 °C (from 21 °C) the centre moved only
0.03-0.07 mm, within the probe's scatter (saved 540 s, capped to 300 s).
The difference was mostly the hotend: the 60 °C bed reached its
temperature 2 minutes after the nozzle, the 80 °C one 4; hence
`NOZZLE_SOAK`. Re-run at 60 °C with the nozzle held 5 minutes first (bed
from 34 °C): the centre moved 0.09 mm (0.07 mm in the first 7 minutes,
then about 0.005 mm a minute, the frame warming), the corners up to
0.04 mm less; settled within 0.02 mm after 420 s. Saved: 420 s for 60 and
80 °C.

A running calibration is stopped through the API (it holds the G-code
queue, so a G-code can't): `POST /printer/ad5x_soak/abort` (Moonraker
JSON-RPC `printer.ad5x_soak.abort`; the touch screen's Stop): heaters
off, nothing saved. On the touch screen: Settings > Bed Heat Soak (on/off,
the calibrated times, Calibrate with progress).

On or off for every print: `BED_SOAK_ENABLE ENABLE=0` / `ENABLE=1`
(saved; a calibration stays saved either way; `BED_SOAK_ENABLE` alone
says which it is). `PRINT_START SOAK=` in a file still sets that print's
soak.

`soak_mode: "probe"` in `macros/print_start.cfg` instead probes until two
readings 60 s apart agree within 0.005 mm (`soak_points` 1 or 5), at most
the soak time. With the load cells' 0.03 mm scatter two readings rarely
agree that closely, so in practice it waits the whole soak time with extra
probing: the calibrated time (the default) is the better choice.

## Not in the macro

- Stock reads the temperatures from the print file's own `M104`/`M109`
  lines; here the slicer passes them.
- Stock sets `SET_IDLE_TIMEOUT TIMEOUT=864000` during the start and
  switches the board fan on (`SET_FAN_SPEED FAN=pcb_fan SPEED=1`); here
  `[pcb_fan_watch]` (a reactor timer, so a long macro can't hold it off;
  issue #17) and the configured idle timeout handle both.
- Stock pre-feeds every newly inserted spool at power-on (`F24`, `F10 L600`
  stopped by `F112`, `F23`, `F39`; `F11 L100` back off when the strand
  reached the toolhead). Here the IFS module does it on its own
  (`prefeed_on_insert` in `ifs.cfg`), not this macro.

## Tested

Klipper's test mode with the simulated IFS and weighing board on ptys:
default path (offset applied from the saved centre, mesh loaded, channel 2
loaded with the same IFS commands stock sends), `LEVEL=1` with the tool
already loaded (three tares, centre saved, no reload), and no `TOOL`.
In test mode the probe triggers at the bottom of travel and the toolhead
sensor reads 0, so the sensor was off for these runs. Also (2026-10-15):
saved Z offset applied on both paths (seeded 0.025 from `unit.cfg`, then
the value from `SET_GCODE_OFFSET Z=` / `Z_ADJUST=`), and `TOOL=1` loading
channel 3 after `IFS_MAP_TOOL TOOL=1 SLOT=3`. Not run on hardware.

Issue #73 (one mesh and one prime line per print): `tools/test_print_start.py`
runs `PRINT_START`, zmod-compat's `START_PRINT` and the slicer's
`BED_MESH_CALIBRATE` / `LINE_PURGE` lines through `ad5x_config.py`'s guard
and the macros (Kiln's, zmod-compat's, KAMP-style ones from a config merged
as Klipper does), and the start warning; the guard was also run against
Klipper's own G-code dispatcher. Not run on the printer yet.
