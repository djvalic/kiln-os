# Neptune 4 Max: setup wizard and print macros (experimental)

Kiln OS gives the Neptune 4 Max the same setup wizard as the AD5X
(`klipper/common/extras/ad5x_setup.py`, here as `[kiln_setup]`) and its own print
macros (`klipper/neptune4max/print.cfg`) under the standard names Klipper,
Fluidd, Mainsail and the slicers use. None of this has run on the printer
yet: the laptop tests (`tools/test_kiln_setup.py`) are all it has.

Files, installed read-only under `/usr/share/kiln/klipper/neptune4max/`:

| File | What |
|---|---|
| `setup.cfg` | `[kiln_setup]` with the Neptune's options, the `SETUP_WIZARD` macro, the include of `kiln-tuning.cfg` |
| `print.cfg` | `PRINT_START`, `PRINT_END`, `CANCEL_PRINT`, `PAUSE`, `RESUME`, `KILN_Z_MODE` |

Kiln's default `printer.cfg` includes both. A `printer.cfg` kept from
Neptune OS gets the wizard with one line after its probe include:

```
[include /usr/share/kiln/klipper/neptune4max/setup.cfg]
```

It keeps its own print macros; adding `print.cfg` there too is allowed (its
own `PRINT_START` and the rest come later in the file and win), but not
needed.

## The wizard

The Neptune's touch screen can't show the wizard. `SETUP_WIZARD` (a macro
button in Fluidd or Mainsail) opens it as a prompt with one button per step;
the prompt comes back after each step, and its Close button stops that.
Every step also runs from the console:

```
SETUP_WIZARD_STEP STEP=<step> [options]
SETUP_WIZARD_STEP ACTION=abort
```

Each step's progress is written to the console. Nothing moves or heats until
a step is started, and Abort (or `ACTION=abort`) turns the heaters off and
stops after the current move.

The steps are picked from the config's hardware at Klipper's start
(`printer.kiln_setup.steps`):

| Step | When | What it does |
|---|---|---|
| `selfcheck` | always | MCUs, the runout switch (not required), the part fan (M106 S255 for a few seconds), homing, nozzle and bed heaters. While a probe plugin says Z can't home (the kiln-eddy plugin: an Eddy not calibrated yet) it homes X and Y only. |
| `nozzle` | always (one extruder) | The nozzle size: a button per size, the fitted one marked. A new size is saved in `nozzle.cfg` (it then wins over `printer.cfg`'s `nozzle_diameter`) and Klipper restarts; open the wizard again for the next step. Console: `SET_NOZZLE_SIZE SIZE=0.6`. Slice with a profile for the same nozzle. |
| `probe` | a probe | The probe's own calibration, below (a probe plugin may bring its own). |
| `pid` | always | `PID_CALIBRATE` of the nozzle (220 C, part fan on) and the bed (60 C). |
| `mesh` | a probe and `[bed_mesh]` | Bed at 60 C, then the probe's mesh hook as a print does it (`KILN_PROBE_HOME_AND_MESH BED_MESH=full`; the kiln-eddy plugin: home, tap at 150 C, rapid_scan mesh at 100 mm/s), kept as the `default` profile at Save. |
| `shaper` | an accelerometer and `[resonance_tester]` | `SHAPER_CALIBRATE` (the Neptune has no accelerometer by default). |
| `zoffset` | a probe and `PRINT_START` | `PRINT_START BED=.. EXTRUDER=.. BED_MESH=none` for the material, a 30 mm patch at the bed centre, then +/- buttons (`ACTION=adjust DELTA=`) and Keep (`ACTION=accept`), `Z_OFFSET_APPLY_PROBE`, `PRINT_END`, and a reminder to clear the bed. Abort puts the offset back as it was. |
| `summary`, `finish` | always | The results; `finish` saves (`SAVE_CONFIG`, Klipper restarts). |

Steps that need Z homed (mesh, shaper, Z offset) refuse to start while a
probe plugin says Z can't home (an Eddy not calibrated): run the probe
step first.

### The probe step on the stock probe

`G28`, then `PROBE_CALIBRATE` with paper test buttons (`ACTION=adjust
DELTA=`, then `ACTION=accept`). The new `z_offset` is saved at Save, and
Klipper uses it only after that restart: run Save before the Z offset
step, which refuses to start until then (its patch would print at the old
height, and keeping its offset would replace the calibrated value). A
fresh install has `z_offset: 0.0`: until the probe step is done and saved,
Z 0 is where the probe triggers, a few mm above the bed, and a print
starts in the air.

### The probe: Kiln's stock probe or a plugin

The printer's probe comes from one generated file (plugin API 1.23,
`docs/plugin-api.md` "Probe plugins"), which Kiln's `printer.cfg`
includes where the probe goes:

```
[include /home/klipper/printer_data/config/probe-active.cfg]
```

Kiln's plugin manager writes it at every Klipper start and when plugins
change. With no probe plugin on, it includes `probe-stock.cfg` (Elegoo's
inductive probe). With a probe plugin on (the kiln-eddy plugin for a BTT
Eddy or Eddy Duo on USB), it leaves the stock probe out and the plugin is
the probe: its Klipper sections, its print start hooks
(`KILN_PROBE_PRINT_START`, `KILN_PROBE_HOME_AND_MESH`) and its own wizard
probe step. A probe plugin that can't run (no Eddy found on USB at start,
for one) stops Klipper with a message naming it, rather than starting
with the wrong probe: `DISABLE_PLUGIN NAME=<name>` goes back to the stock
probe. Only one plugin can provide the probe.

The kiln-eddy plugin's probe step does the Eddy's three calibrations
(drive current, height with the paper test, tap), each saved with a
Klipper restart; the wizard then offers to go on (prompt `resume`). Its
README has the details.

The hooks' old names, `_PROBE_PRINT_START_BEGIN` and
`_PROBE_HOME_AND_MESH`, still work (aliases), so a `PRINT_START` of your
own that calls them needs no change.

### Where results go

`SAVE_CONFIG` writes PID, the mesh and a probe plugin's calibration (the
Eddy's) into `printer.cfg`'s SAVE_CONFIG block as usual. The stock
probe's `z_offset` can't go there: `probe-stock.cfg` (read-only) sets it,
and Klipper refuses an option an include sets. The wizard's
`SAVE_CONFIG` moves the sections named in `tuning_sections` (here
`probe`) to `/home/klipper/printer_data/config/kiln-tuning.cfg`, which
`setup.cfg` includes. Switching to a probe plugin later needs nothing by
hand: `ENABLE_PLUGIN` keeps that file's `[probe]` section aside in
`.kiln-saved/probe-tuning.cfg` (Klipper would stop on it), and
`DISABLE_PLUGIN` or `REMOVE_PLUGIN` puts it back.

With the stock probe the wizard shows `nvm_offset` from `variables.cfg`
(`zoffset_variable`). The kiln-eddy plugin keeps the first-layer offset
as the tap's own (`Z_OFFSET_APPLY_PROBE METHOD=tap`, `tap_z_offset`,
written at Save).

### From Neptune OS's eddy.cfg to the kiln-eddy plugin

A `printer.cfg` kept from Neptune OS includes its own copy of `eddy.cfg`.
With Kiln OS the Eddy is the kiln-eddy plugin instead. On an idle
printer, after `cp printer.cfg printer.cfg.before-probe-slot`:

1. In `printer.cfg`, replace the two probe lines

   ```
   #[include probe-stock.cfg]           ; Elegoo's inductive probe (as shipped)
   [include eddy.cfg]                 ; BTT Eddy / Eddy Duo (USB) as probe AND Z endstop
   ```

   with

   ```
   [include /home/klipper/printer_data/config/probe-active.cfg]  ; the probe: stock, or a probe plugin's
   ```

   `printer.cfg` also needs the lines from bring-up.md: `[include
   /usr/share/kiln/klipper/kiln.cfg]` (plugins) and, for the wizard,
   `[include /usr/share/kiln/klipper/neptune4max/setup.cfg]`.
2. Make `kiln-eddy.cfg` in the config folder with your own values from
   your `eddy.cfg` (the plugin reads it only while it is on):

   ```
   [mcu eddy]
   serial: /dev/serial/by-id/usb-Klipper_rp2040_<yours>-if00

   [probe_eddy_current btt_eddy]
   x_offset: <yours>
   y_offset: <yours>

   [bed_mesh]
   mesh_min: <yours>
   mesh_max: <yours>
   ```

3. Install and enable the plugin (`ENABLE_PLUGIN NAME=kiln-eddy`), then
   `FIRMWARE_RESTART`. If `kiln-tuning.cfg` has a `[probe]` section (the
   wizard's stock probe calibration), Kiln keeps it aside in
   `.kiln-saved/probe-tuning.cfg` and says so.

What carries over:

- The calibration in the SAVE_CONFIG block (`#*# [probe_eddy_current
  btt_eddy]`: `reg_drive_current`, `calibrate`, `tap_threshold`;
  `#*# [temperature_probe btt_eddy]`: `calibration_temp`) stays as it is:
  the plugin keeps the section names. The wizard's probe step then says
  it is already calibrated.
- PID and the saved meshes stay too.
- `nvm_offset` in `variables.cfg` is no longer applied. If it isn't 0,
  move it once to the tap's offset: `SET_GCODE_OFFSET Z=<nvm_offset>`,
  `Z_OFFSET_APPLY_PROBE METHOD=tap`, `SAVE_CONFIG`.
- `eddy.cfg` stays in the folder, unused. Its `SCREWS_LIVE` macros are not
  in the plugin; copy them into `user-macros.cfg` to keep them.

Back to the stock probe: `DISABLE_PLUGIN NAME=kiln-eddy`. The stock
probe's saved `z_offset` goes back into `kiln-tuning.cfg` (when it was
never calibrated, `z_offset` is 0.0 and prints start in the air: run the
wizard's probe step and Save). Kiln moves the
Eddy's calibration (`#*# [probe_eddy_current btt_eddy]` and `#*#
[temperature_probe btt_eddy]`) out of the SAVE_CONFIG block by itself,
into `.kiln-saved/kiln-eddy.cfg` in the config folder (Klipper would stop
on sections nothing reads), and keeps a copy of `printer.cfg` as it was
the first time. `ENABLE_PLUGIN NAME=kiln-eddy` puts the calibration back;
if the Eddy was calibrated again meanwhile, that newer one is kept. With
SAVE_CONFIG changes not saved yet (a new mesh, a PID result), Kiln asks
for `SAVE_CONFIG` or a restart first (`docs/plugin-api.md` "Probe
plugins").

### Options

In `printer.cfg` after the include, or a `user-*.cfg` file:

```
[kiln_setup]
pid_nozzle_temp: 240
```

`setup.cfg` lists them with their defaults: `pid_nozzle_temp`,
`pid_bed_temp`, `check_fans`, `filament_sensor`, `mesh_bed_temp`,
`mesh_gcode`, `place_height`, `patch_center`,
`patch_park_y`, `start_gcode`, `zoffset_save_gcode`, `end_gcode`,
`zoffset_variable`, `tuning_sections`, `tuning_file`. Without
`mesh_gcode` the mesh step runs `BED_MESH_CALIBRATE PROFILE=default`.
`tap_nozzle_temp` and `mesh_scan_speed` (the Eddy's, before plugin API
1.23) are read and ignored, so an older `printer.cfg` still loads; the
kiln-eddy plugin has its own (`[kiln_eddy]`).

## Print macros

Slicer start G-code (OrcaSlicer, PrusaSlicer, SuperSlicer):

```
PRINT_START BED_TEMP=[bed_temperature_initial_layer_single] EXTRUDER_TEMP=[nozzle_temperature_initial_layer]
```

End G-code: `PRINT_END`.

| Macro | What |
|---|---|
| `PRINT_START` | Takes `BED_TEMP`/`BED`/`BED_TEMPERATURE` and `EXTRUDER_TEMP`/`EXTRUDER`/`HOTEND`/`NOZZLE`/`EXTRUDER_TEMPERATURE`; without them the targets set before (M190/M109), else 60/200. Heats the bed (no wait when its target is 0), optional `BED_HEAT_SOAK_MINUTES=`, then the probe's `KILN_PROBE_HOME_AND_MESH` (the stock probe: home, or Z again when already homed, so Z is taken with the bed hot, then the mesh; the kiln-eddy plugin: home, tap, rapid_scan mesh), park, nozzle heat, purge. The saved Z offset applies as the probe sets it. |
| `PRINT_END` | Retract, lift, present the print at the front, heaters, fans and motors off. No moves when not homed; no retract with a cold nozzle. |
| `CANCEL_PRINT` | As `PRINT_END`, then Klipper's cancel. |
| `PAUSE` / `RESUME` | Park at the back left, 30 mm up (`Z=`), nozzle kept at 175 C; resume heats back, primes and returns. A pause before homing doesn't move, and resume then doesn't prime. |
| `KILN_Z_MODE MODE=mesh\|none` | `mesh` (default): an adaptive mesh of the print area every print. `none`: the saved `default` mesh, no scan (no mesh if none is saved). `BED_MESH=` on `PRINT_START` wins over it. `auto` is the AD5X's only and is refused. |

Lights, the runout switch and the tune macros are used only when the config
has them.

To change a macro, put your own `[gcode_macro PRINT_START]` in
`printer.cfg` after the include, or in a `user-*.cfg` file.

## To test on the printer

Everything above. With the stock probe nothing has run on a printer (the
owner's has the Eddy): homing and the probe step's paper test, the saved
`z_offset` in `kiln-tuning.cfg` after Save, an 11 x 11 mesh and an
adaptive one (how long they take), the Z offset patch, a first print. In
particular: the probe slot with the stock probe and
with the kiln-eddy plugin (and the switch from Neptune OS's `eddy.cfg`
above), the plugin's probe step (the hand-placed first calibration, the
paper test, the tap calibration at 150 C, the resume after each Save),
the mesh step through `KILN_PROBE_HOME_AND_MESH`, the Z offset patch
position on the 420 mm bed, and a first real print with the new
`PRINT_START`.
