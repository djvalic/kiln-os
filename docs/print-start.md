# Print start

`PRINT_START` follows the order the stock app uses before every print,
recorded in the sandbox (`tools/qemu/run_firmwareexe.sh`, runs with and
without "level before print"). Values only, no vendor code. Two versions
(`docs/config-layout.md`): the factory one in `klipper/ad5x/ad5x.cfg` (read-only
image) does exactly the stock steps; the printer's editable
`macros/print_start.cfg` (template `klipper/ad5x/macros/print_start.cfg`),
read after it, replaces it with this system's start (v1.2, "Steps (Kiln
OS start)" below): the bed heating from the first line, the first colour
changed only when it isn't in the nozzle and then while the bed heats,
soak and mesh of the print area with the nozzle at 140 parked in the
purge box, a prime line every print, a status line per step.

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
| `TOOL` | -1 | First slicer tool; IFS channel `tool_map[TOOL]` (`TOOL+1` unless `IFS_MAP_TOOL` changed it). Kiln OS start: loaded while the bed heats, only when it isn't in the nozzle; factory start: always loaded fresh at the end. -1 or no IFS: skipped |
| `LEVEL` | the saved `KILN_Z_MODE` (mesh: 1, auto and stock: 0, none: no probing); no mode saved: `mesh_every_print` (1); factory: 0 | 1 = new bed mesh instead of the centre probe, 0 = the centre probe (`auto` in mode auto, else the stock check; in mode none too) |
| `SOAK` | the calibrated settle time of the nearest calibrated bed temperature, scaled by how far the bed rose (a hotter target never gets less than the calibration), else `soak_per_degree` 3 s per °C it rose; at most `soak_max` 600 s; 0 when the bed was within 5 °C of `BED` already | Bed heat soak in seconds before the Z check / mesh, counted from when the bed reached `BED` (the purge and brushing count). Set it when the slicer heats the bed (`M190`) before `PRINT_START` |
| `ADAPTIVE` | `adaptive_mesh` (1; factory: 0) | 1 = the mesh covers only the print area (slicer object labels; whole bed without them). Not saved as a profile: the full `default` mesh stays |

## Steps (stock order: the factory start)

The factory `PRINT_START` in `ad5x.cfg`:

1. Heaters and part fan off, absolute positioning and extrusion, mesh and
   Z offset cleared (`_SET_GCODE_OFFSET Z=0`: not saved). Home Z, X, Y.
2. To the purge box (X52.5, Y220 then Y229). Bed to `BED`, `Z5`, nozzle to
   `EXTRUDER`, wait for both.
3. Purge 90 mm at F300 with the fan off, fan S125 for 3 s, retract 3 mm,
   wipe (Y220/Y229 twice, end at Y220).
4. Nozzle to 180 and wait until it is there (Kiln: stock brushes while it
   is still cooling from the print temperature), brush twice across the
   box (X65 to X78 at Y229).
5. `_CHECK_Z` (see `docs/ad5x/bed-weighing-board.md`): tare and probe the front
   edge, scrub the nozzle there while it cools to 140 (screen: "Cleaning
   nozzle on the bed edge"; it runs just above the edge, it isn't
   printing), up to Z5 and wait there with the part fan on until the
   nozzle is at 140 (Kiln: stock probes on while it is still hotter and
   can ooze onto the bed), fan off, then either run
   `BED_MESH_CALIBRATE ADAPTIVE=1` ("Bed mesh: print area"; with
   `ADAPTIVE=0` a full `BED_MESH_CALIBRATE`, "Bed mesh: whole bed";
   `LEVEL=1`) or tare, probe the centre and set the Z offset from the
   drift ("Checking Z", `LEVEL=0`, the stock default).
6. `Z50`, back to print temperatures, wait ("Heating to print temperature").
7. With `TOOL` ("Loading first colour"): load the first tool's channel
   (through the tool map) with `IFS_SWAP ... FORCE=1`, always fresh, as
   stock (from an empty toolhead that is one purge round).

## Steps (Kiln OS start, `macros/print_start.cfg`)

Since v1.2. Temperatures for `PRINT_START BED=55 EXTRUDER=220 TOOL=0`.

1. Part fan off, absolute positioning and extrusion, mesh and Z offset
   cleared, the start's marks forgotten (issue #73). "Homing": bed to
   `BED` (55) at once and nozzle to `standby_temp` (140, too cold to
   ooze). Z homes on its own switch with the bed at the bottom, not on
   the load cells, so the heating bed doesn't disturb it.
2. `QUERY_ENDSTOPS`; when the bed rests on the bottom Z switch (after
   every print: `PRINT_END` and a cancel park it there) `_PRINT_START_LIFT`
   lifts it `z_lift` (5 mm) at `z_speed` (15 mm/s, F900) first. Then `G28`
   (`homing_override`: Z, raise to Z215, X, Y).
3. "Heating bed and nozzle": one move, head to the front of the purge
   box (X52.5 Y220) while the bed rises to `box_z` (Z5), its feed rate
   set so the bed moves at `z_speed` (about 14 s for the 210 mm). Into the
   box (Y229).
4. The first colour. Needed when `TOOL`'s slot (through the tool map)
   isn't the slot Kiln knows is loaded: nothing known (after a restart
   that lost it, or never loaded), another slot, or a slot only guessed
   at startup (`loaded_source` "adopted"). No `TOOL` (or -1), or Kiln's
   IFS module off: not needed, the file's own `T<n>` loads.
   - 4a. Needed: nozzle to `EXTRUDER` (220) in the box, "Purging at the
     box", `_PRINT_START_TOOL` (`IFS_SWAP CHANNEL=n`, the print's first
     swap: cut, unload, load, purge rounds at the box; only a prime when
     the slicer purges, below). "Heating bed and nozzle" again: nozzle to
     140 with the part fan on, brushed once (`_NOZZLE_BRUSH`) when it is
     at `brush_temp` (180) or below (PR #100: not straight from the print
     temperature), fan off.
   - 4b. Not needed: no purge at the box at all, the nozzle stays at 140;
     brushed once when it is there (old strings off the tip). A nozzle
     still hot from the last print cools to 140 with the part fan.
   The console says which ("First colour: T0 is slot 1, already in the
   nozzle: no purge at the box" / "... nothing known in the nozzle:
   changing at the box while the bed heats").
5. Parked in the purge box (X52.5 Y229, Z5) at 140: wait for the bed
   (at least `BED` - 1, never for it to cool), then the bed heat soak
   ("Heat soak m:ss"; `BED_SOAK_START`/`BED_SOAK_WAIT`, its length from
   the calibration at that bed temperature, at most `soak_max`, `SOAK=`
   in the file wins, `BED_SOAK_ENABLE` switches it). With `soak_mode:
   "probe"` the nozzle settles at 140 first (fan on after a colour
   change), since that soak probes the bed; in `KILN_Z_MODE` none it
   soaks by time instead (one console line), as nothing probes there.
6. The nozzle settled at 140 (after a colour change with the fan on until
   then), brushed tip: `_PRINT_START_MESH`, as `KILN_Z_MODE` says
   (`docs/ad5x/bed-weighing-board.md`, issue #111). `LEVEL=1` (mode mesh, the
   default): `BED_MESH_CALIBRATE ADAPTIVE=1` ("Bed mesh: print area";
   `ADAPTIVE=0`: "Bed mesh: whole bed"), the saved Z offset on top.
   `LEVEL=0` (modes auto and stock): one tare and probe at the bed centre
   ("Checking Z"), then `_CHECK_Z_APPLY`: in mode auto the drift from the
   saved mesh added to the Z offset within 0.30 mm, else a mesh of the
   print area ("Bed mesh: print area"); in mode stock the stock check
   with its bed-centre guard (`max_rise`, below). Mode none (no `LEVEL=`
   in the file): no wait for 140, no tare, probe or mesh; the saved
   `default` mesh is loaded (`BED_MESH_PROFILE LOAD=default`) and the
   saved Z offset set ("Z before print: none, the saved default bed mesh
   and Z offset, nothing probed"). Without a saved `default` mesh,
   `PRINT_START` stops before it heats or moves anything, asking for a
   full `BED_MESH_CALIBRATE` or another mode. Nothing checks the bed in
   this mode: a full `BED_MESH_CALIBRATE` now and then (and after the
   plate is changed or moved) keeps the saved mesh right. One console
   line says which ran: "Z before print: ...", and one after it the Z
   offset the print uses (`_APPLY_Z_OFFSET`, every path, the factory
   start's too):
   "Z offset for this print: 0.142 mm (saved 0.100 + centre +0.042)",
   or "(saved 0.100)" when no drift is added. No front-edge probe and scrub on any path: it
   only set the scrub height, and the nozzle was brushed at the box. The
   first touch after a tare reads high (0.35 mm at the front edge in the
   2026-11-30 log); the probe's `samples_tolerance` retries drop it on
   every path.
7. "Heating to print temperature": back to the box (X52.5 Y220, Y229),
   bed and nozzle to `BED` / `EXTRUDER`, wait for both there (the ooze
   drops in the box), then out over the box edge once (Y220): the wipe.
8. "Prime line" (`_PRIME_LINE`, below): what the start owes (a full
   first-colour purge's 3 mm retract, `variable_retract`; nothing else),
   an 8 mm puddle, the 60 mm line, a 10 mm wipe, 0.5 mm retract for the
   lift, lift, and the 0.5 mm pushed back: the file starts from a full
   nozzle (it started 0.5 mm short before). Also after a first-colour
   change. With the line off or no room, `_PRINT_START_END` pushes the
   owed mm back.
9. Status line cleared, nozzle-hit guard armed (nozzle-guard plugin),
   the file continues.

The nozzle goes 140 (homing, soak, mesh) then 220 (the print) when the
first colour is in; 140, 220 (the change), 140, 220 when it is changed.
It never cools to 180 to brush. Nothing is purged at the box when the
colour is already in.

Purge modes (nopoop plugin, `use_trash_on_print` when `PRINT_START`
runs; bambufy-compat's `_NOPOOP` only marks later tool changes):

| Mode | First colour needed | First colour in the nozzle |
|---|---|---|
| 1, not set, no plugin | 4a with the full purge rounds at the box; 3 mm put back in the prime line | 4b: no purge, prime line |
| 0 ("nopoop") or 2 ("slicer-controlled purge") | 4a, but the swap only primes at the box (12 mm, `prime_length`; ifs.py's rule for a print's first swap in those modes), nothing owed; the prime line and the prime tower flush the old colour. Console: "Slicer purges (use_trash_on_print 0): the first colour change only primes at the box" | 4b, as mode 1. Console: "... no purge at the box" |

zmod-compat's `START_PRINT` (zMod and Bambufy files) runs this same
`PRINT_START` (after `IFS_MAP_MODE MODE=loaded ZMOD=1`), so it takes the
same steps; Bambufy's `TOOL=` is passed on.

Settings (`[gcode_macro PRINT_START]` in `local.cfg`): `standby_temp`
(140), `brush_temp` (180), `z_speed` (15 mm/s; until the Z current change
is proven on the printer), `z_lift` (5), `box_z` (5), `retract` (3), and
as before `mesh_every_print` (only while no `KILN_Z_MODE` is saved), `adaptive_mesh`, `soak_per_degree`,
`soak_max`, `soak_mode`, `soak_points`. `_PRINT_START_TOOL` can be
replaced in `local.cfg` to load the first colour another way (e.g.
`IFS_SWAP CHANNEL={params.CHANNEL} FORCE=1`, always fresh as stock).
It also gets `FLUSH=<mm>` when a plugin's start sets the flush (plugin
API 1.13, the kiln-sequences plugin); Kiln's passes it on to `IFS_SWAP`,
a version of yours may pass it on or ignore it.

The saved Z offset (`zoffset` in `variables.cfg`, written by every
`SET_GCODE_OFFSET Z=`/`Z_ADJUST=` at idle and by every `Z_ADJUST=`
(baby-step) during a print, which moves the saved value by the step, each save with the console line "Z offset
saved: <z> mm"; a `Z=` during a print, e.g. from the slicer's G-code, is
applied for that print only and not saved (issue #111); made the live
offset at each Klipper start while idle and Z not homed, so an idle
baby-step moves it too; seeded at first
start from `unit.cfg` `z_offset` = stock `zProbeOffset`) is applied on
both starts, as stock
sends its tuned offset at print start; the measured centre drift is
reported, not applied (added in `KILN_Z_MODE` auto). A centre more than
0.5 mm above the saved one
(`_CHECK_Z_APPLY` `max_rise`; the saved mesh is too low, e.g. saved after
a Z slip) stops the start with "bed centre is N mm above the saved mesh":
re-run the bed mesh (in mode auto it meshes the print area instead).
Normal drift is about 0.1 mm.

The prime line (`_PRIME_LINE`, `macros/prime_line.cfg`, "Prime line"):
back to the plate's front, put back what the start owes, prime 8 mm in
place (a small puddle that anchors the line), a 60 mm line 10 mm
(`gap`, KAMP's `purge_margin`; 5 mm up to v1.2.2-rc3) in front of the
objects at Z 0.3, 2.5 x the nozzle wide (1.5 mm on a 0.6 nozzle, about
11 mm of filament at 10 mm/s), then a 10 mm wipe, 0.5 mm retract, lift
and the 0.5 mm back. Beside the objects when they reach the plate's front
edge; skipped with a message when there is no room. The old line (3 mm
before, 6 mm over 60 mm at 20 mm/s) only undid the retract and didn't
stick. The factory start has no prime line (stock).

The slicer's object labels are the objects without their brim, so a wide
brim reached the line at 5 mm (Discord report, v1.2.2-rc3). With
`BRIM=<mm>` on the `PRINT_START` line the line keeps the brim width
further away (`gap` + brim). In OrcaSlicer's machine start G-code:

    PRINT_START BED=[bed_temperature_initial_layer_single] EXTRUDER=[nozzle_temperature_initial_layer] TOOL=[initial_tool] BRIM={if brim_type=="no_brim" or brim_type=="inner_only"}0{else}[brim_width]{endif}

OrcaSlicer fills in the print profile's brim type and width (an object's
own brim setting is not seen there). With brim type Auto it works out the
width for each object (none, or about 5-18 mm) and `brim_width` is not
that width: a wide auto brim can still reach the line. The Kiln Orca
profiles keep brim type Auto and don't pass `BRIM=`: the 10 mm gap clears
their default 5 mm brim. For a wider brim, add `BRIM=` as above or raise
`gap`.

`BRIM=` is 0-50 mm (more is taken as 50); a value that is not a number,
such as a placeholder the slicer left as text, is ignored with a console
line and the print starts as without it. The width is for that print's
line only: it is cleared after the line (and when no line draws). zMod's
`START_PRINT` (zmod-compat) passes `BRIM=` on. A different gap for every
print goes in `local.cfg`:

    [gcode_macro _PRIME_LINE]
    variable_gap: 15

## One mesh and one prime line per print (KAMP, issue #73)

A slicer start G-code written for KAMP (or Klipper's own adaptive mesh)
calls `BED_MESH_CALIBRATE` and `LINE_PURGE` (or `VORON_PURGE`) after
`PRINT_START`, which has already meshed the print area and drawn the
prime line. While a print runs, such a second call is skipped, with one
console line saying why ("BED_MESH_CALIBRATE skipped: PRINT_START already
meshed the bed for this print ..."). `klipper/ad5x/extras/ad5x_config.py`
wraps these commands at Klipper start, whoever defines them (Kiln,
zmod-compat, KAMP), and reads what the print already did from
`_KILN_START_DONE` (`klipper/ad5x/ad5x.cfg`): the print's time when
`_PRINT_START_MESH` (factory start: `_CHECK_Z_SCRUB`) meshed /
`_PRIME_LINE` drew, or when one of these
commands ran during the print (a `LINE_PURGE` from zmod-compat's
`START_PRINT` that is KAMP's, for example, so the file's own one after it
is skipped). `PRINT_START` (factory start: `_CHECK_Z`), `PRINT_END` and `CANCEL_PRINT`
forget the marks, and so does loading a file to print (Klipper's
`virtual_sdcard:reset_file`), so a print that ended with an error leaves
none for the next one; a mark later than the print's time is ignored as
a second check.

Not skipped: anything outside a print (console, screen, setup wizard);
`BED_MESH_CALIBRATE FORCE=1`, `PROFILE=<name>` or `ADAPTIVE=0`;
`LINE_PURGE FORCE=1`, `VORON_PURGE FORCE=1`; a `BED_MESH_CALIBRATE` /
`LINE_PURGE` before `PRINT_START` (that mesh is cleared by
`PRINT_START`'s `BED_MESH_CLEAR`: take it out of the start G-code). To
let the slicer's mesh run instead of Kiln's, `KILN_Z_MODE MODE=stock`
(or `LEVEL=0` in the file): `PRINT_START` then does the stock centre Z
check, and the later mesh runs (also in mode auto, unless auto meshed
itself because the centre was too far off, and in mode none: for no
mesh at all in mode none, take `BED_MESH_CALIBRATE` out of the slicer's
start G-code). Not with KAMP's `Adaptive_Meshing.cfg`
included: with its `BED_MESH_CALIBRATE` no full mesh saves the centre Z
(`ad5x_center_z`), so that check compares against an old one or stops
the start with "no bed centre is saved with the default bed mesh"
(`_CHECK_Z_APPLY`); remove the include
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

Screen status line (`M117`, also in the console) for each step. Kiln OS
start: Homing, Heating bed and nozzle, (a first-colour change: Purging at
the box, Heating bed and nozzle), Heat soak m:ss, Bed mesh: print area /
Bed mesh: whole bed / Checking Z, Heating to print temperature, Prime
line. Factory start: Homing, Heating bed and nozzle, Purging at the box,
Checking Z, Cleaning nozzle on the bed edge, Bed mesh: ... / Checking Z,
Heating to print temperature, Loading first colour. Cleared at the end.
The touch screen's print start steps (HelixScreen's AD5X profile, patch
0067) match these texts, so keep them in step when one changes: the
colour change is shown as part of its Heating step (it runs while the bed
heats); the Cleaning step leaves the list when the start meshes (no
"Checking Z").

The print file follows. Slicer end G-code: `PRINT_END` (heaters and part fan off first, so a park that fails can't leave them on; then retract 2 mm, bed 10 mm lower in G-code Z but never past the bottom switch, counting the G-code offset and the bed mesh's highest point, 0.1 mm margin, and never up; park at X107.5 Y215, X/Y/E motors off). `CANCEL_PRINT` does the same after stopping the file. Stock's swap at the first `T<n>` and the end of the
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
`TEMPERATURE_WAIT MINIMUM=` / `MAXIMUM=` or M109; also the cooling waits
to 180 and 140) and the bed heat soak then end within a second, and
`_PRINT_START_CHECK` ends the start between steps (Kiln OS start: after
the homing, before and after the first-colour change, before the brush,
after the soak, after the mesh, before the prime line; factory start:
after the homing and the box purge, before the edge scrub, before the
mesh, after the Z check), always with the toolhead still. A
probe, the mesh or an IFS swap that is running finishes first. The
`CANCEL_PRINT` that was waiting then runs as on any cancel: heaters off,
park, the print shows as cancelled. The console shows "Print start
cancelled" once per macro level.

## Bed heat soak (`klipper/ad5x/extras/ad5x_soak.py`)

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
bed is hot, minus the time since it got there (a first-colour change,
the brushing).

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
Before it probes, the nozzle settles at `standby_temp` (140), as for the
mesh: after a first-colour change it is still cooling from `brush_temp`.

## Pieces for a start or end of your own (plugin API 1.19)

For a print start or end you write yourself (the Kiln Sequences plugin's
blocks, a `PRINT_START` or `PRINT_END` in `local.cfg`); the macros and
their checks are in `docs/plugin-api.md`.

- **Bed-edge scrub** (stock's checkZ, step 5 of the factory start, on its
  own): `KILN_EDGE_PROBE` tares and probes the front edge (X60 Y-3), then
  `KILN_EDGE_SCRUB` drags the nozzle along it just above that height with
  the part fan on, cools it to 140 and waits at Z5. Run the probe right
  before the scrub in the same print: the scrub stops the start with a
  message otherwise (no edge probe in this print, or a centre probe or
  mesh in between, which would give it the wrong height). With the
  nozzle-hit guard armed, it is off during the scrub and armed again
  after. Heat to the print temperature afterwards. The factory start's
  `_CHECK_Z` runs the same moves as before.
- **Power off when cool**: `KILN_POWER_OFF_WHEN_COOL [TEMP=50]
  [TIMEOUT=3600]` after `PRINT_END` (the slicer's end G-code, or the end
  sequence). Once the print has completed and the nozzle heater is off and
  below `TEMP`, Moonraker shuts the system down. Never while paused; a
  cancel (`CANCEL_PRINT` cancels it at once), an error or a new print forgets it (a Moonraker job queue that
  starts the next print counts as a new print); `CANCEL=1` forgets it by
  hand. `TEMP` can't be below the hotend fan's switch-on temperature
  (50 °C), so the fan keeps cooling the hotend until then. Not cool within
  `TIMEOUT` seconds of the end: the printer stays on, with a console
  error. Without the power-relay plugin (a mains relay that opens after
  Kiln OS powers off) only the system halts: the power supply and its
  fans stay on until the switch.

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

v1.2 start (`tools/test_print_start.py`, class `NewStart`, rendered with
jinja2 with the toolhead, extruder and heater targets followed): bed
and standby before `G28`; the lift only with the Z switch pressed; one
move to the box at `z_speed`; colour change needed (nothing known,
another slot, adopted) / not needed (Kiln's or the user's slot); soak on,
off, capped, `SOAK=`; `mesh_every_print` 1 and 0 (no front-edge probe,
one centre probe); purge modes 0, 1, 2 (and text); zmod-compat's
`START_PRINT` takes the same steps; heat in the box and one wipe; no
retraction left after the prime line; no `M104 S180`. Each of these
failed on the v1.1 macros. `tools/test_ad5x_soak_cancel.py`: the
`MAXIMUM=` cooling wait and its cancel. Not run on the printer yet.

`KILN_Z_MODE` (issue #111; `tools/test_print_start.py`, classes `ZMode`,
`ZModeCommand`, `ZModeDrift`): mesh, auto, stock and none (no tare,
probe, mesh or standby wait, the `default` mesh loaded, the saved
offset, the start refused before anything moves without a `default`
mesh, soak by time, `SHOW` with its warning); auto's limit at
+0.300, -0.300, +0.301, +0.31, -0.31 and `auto_max` from `local.cfg`; no
saved centre or `default` mesh; the rc5 rise of 1.45 mm (auto meshes,
stock stops); `LEVEL=1`/`LEVEL=0` against each mode and zmod-compat's
`FORCE_KAMP`/`FORCE_LEVELING`; the old `mesh_every_print`/`apply_drift`
with no mode saved and ignored with one; one "Z before print:" line on
every path, and one "Z offset for this print:" line after it (class
`ZOffsetLine`, the factory start too); the saved value read back as
`save_variables` does; the
drift left out of a saved Z offset and cleared by
`_ZOFFSET_CAL_PREPARE` and the next start. Not run on the printer yet.

Plugin API 1.19 (`tools/test_print_blocks.py`): `_CHECK_Z`'s lines
compared with v1.2.2-rc1's on the stock and both mesh paths (the same,
plus the scrub's macro call and the probe mark's reset);
`KILN_EDGE_SCRUB`'s refusals (not printing, paused, no edge probe, an
earlier print's mark, the last probe elsewhere), its height from the
probe and the guard off around it; `KILN_POWER_OFF_WHEN_COOL` through a
completed, paused, cancelled, errored, cleared and replaced print, a hot
nozzle, a heater on, Klipper busy, the timeout and the bad values. Not run
on the printer yet.

Issue #73 (one mesh and one prime line per print): `tools/test_print_start.py`
runs `PRINT_START`, zmod-compat's `START_PRINT` and the slicer's
`BED_MESH_CALIBRATE` / `LINE_PURGE` lines through `ad5x_config.py`'s guard
and the macros (Kiln's, zmod-compat's, KAMP-style ones from a config merged
as Klipper does), and the start warning; the guard was also run against
Klipper's own G-code dispatcher. Not run on the printer yet.
