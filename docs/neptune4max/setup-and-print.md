# Neptune 4 Max: setup wizard and print macros (experimental)

Kiln OS gives the Neptune 4 Max the same setup wizard as the AD5X
(`klipper/extras/ad5x_setup.py`, here as `[kiln_setup]`) and its own print
macros (`klipper/neptune4max/print.cfg`) under the standard names Klipper,
Fluidd, Mainsail and the slicers use. None of this has run on the printer
yet: the laptop tests (`tools/test_kiln_setup.py`) are all it has.

Files, installed read-only under `/usr/share/kiln/klipper/neptune4max/`:

| File | What |
|---|---|
| `setup.cfg` | `[kiln_setup]` with the Neptune's options, the `SETUP_WIZARD` macro, the include of `kiln-tuning.cfg` |
| `print.cfg` | `PRINT_START`, `PRINT_END`, `CANCEL_PRINT`, `PAUSE`, `RESUME`, `KILN_Z_MODE` |

Kiln's default `printer.cfg` includes both. A `printer.cfg` kept from
Neptune OS gets the wizard with one line after its probe include
(`eddy.cfg` or `probe-stock.cfg`):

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
| `selfcheck` | always | MCUs, the runout switch (not required), the part fan (M106 S255 for a few seconds), homing, nozzle and bed heaters. With an Eddy not calibrated yet it homes X and Y only. |
| `nozzle` | always (one extruder) | The nozzle size: a button per size, the fitted one marked. A new size is saved in `nozzle.cfg` (it then wins over `printer.cfg`'s `nozzle_diameter`) and Klipper restarts; open the wizard again for the next step. Console: `SET_NOZZLE_SIZE SIZE=0.6`. Slice with a profile for the same nozzle. |
| `probe` | a probe | The probe's own calibration, below. |
| `pid` | always | `PID_CALIBRATE` of the nozzle (220 C, part fan on) and the bed (60 C). |
| `mesh` | a probe and `[bed_mesh]` | Bed at 60 C, then the probe file's mesh hook as a print does it (`_PROBE_HOME_AND_MESH BED_MESH=full`; the Eddy: home, tap at 150 C, rapid_scan mesh at 100 mm/s), kept as the `default` profile at Save. |
| `shaper` | an accelerometer and `[resonance_tester]` | `SHAPER_CALIBRATE` (the Neptune has no accelerometer by default). |
| `zoffset` | a probe and `PRINT_START` | `PRINT_START BED=.. EXTRUDER=.. BED_MESH=none` for the material, a 30 mm patch at the bed centre, then +/- buttons (`ACTION=adjust DELTA=`) and Keep (`ACTION=accept`), `Z_OFFSET_APPLY_PROBE`, `PRINT_END`, and a reminder to clear the bed. Abort puts the offset back as it was. |
| `summary`, `finish` | always | The results; `finish` saves (`SAVE_CONFIG`, Klipper restarts). |

Steps that need Z homed (mesh, shaper, Z offset) refuse to start while an
Eddy isn't calibrated: run the probe step first.

### The probe step on a BTT Eddy

As Klipper's `docs/Eddy_Probe.md` describes, in three parts. Each part's
result must be saved (Save, or `SAVE_CONFIG`, which restarts Klipper) before
the next; the step then picks up where it stopped. `PART=current|height|tap`
runs one part again.

1. **Drive current** (`LDC_CALIBRATE_DRIVE_CURRENT CHIP=btt_eddy`). Z can't
   home yet, so the motors go off and the wizard asks you to move the
   nozzle by hand to about 20 mm above the bed centre (`place_height`),
   then press Continue. It homes X and Y, moves to the centre and takes
   that height as Z (`SET_KINEMATIC_POSITION`). If the measured current is
   the one already running (15 by default), it goes straight on to the
   height; otherwise it stops for Save.
2. **Height** (`PROBE_EDDY_CURRENT_CALIBRATE CHIP=btt_eddy`): the paper
   test. Lower the nozzle with the buttons (`ACTION=adjust DELTA=`, at most
   5 mm at a time; Klipper's `TESTZ`) until a sheet of paper drags, then
   Continue (`ACCEPT`); the probe then measures its heights by itself.
   Abort sends `ABORT`.
3. **Tap** (`PROBE_EDDY_CURRENT_TAP_CALIBRATE`): Z homes on the Eddy now.
   The nozzle heats to 150 C (`tap_nozzle_temp`, as the print start's tap)
   and the bed to 60 C, then `TAP=guess`, `TAP=refine` and `TAP=verify`,
   each from Z5. The threshold waits for Save.

Run again when everything is calibrated, the step says so and does
nothing. Temperature drift calibration (`TEMPERATURE_PROBE_CALIBRATE`) is
not in the wizard: the tap sets Z=0 at the nozzle's real contact point on
every print.

### The probe step on the stock probe

`G28`, then `PROBE_CALIBRATE` with the same paper test buttons. The new
`z_offset` is saved at Save.

### Where results go

`SAVE_CONFIG` writes PID, the mesh and the Eddy's calibration into
`printer.cfg`'s SAVE_CONFIG block as usual. The stock probe's `z_offset`
can't go there: `probe-stock.cfg` (read-only) sets it, and Klipper refuses
an option an include sets. The wizard's `SAVE_CONFIG` moves the sections
named in `tuning_sections` (here `probe`) to
`/home/klipper/printer_data/config/kiln-tuning.cfg`, which `setup.cfg`
includes. Switching to an Eddy later: delete `[probe]` from that file.

The Eddy's Z offset is `nvm_offset` in `variables.cfg` (eddy.cfg's
`Z_OFFSET_APPLY_PROBE`), and the wizard shows that value
(`zoffset_variable`).

### Options

In `printer.cfg` after the include, or a `user-*.cfg` file:

```
[kiln_setup]
pid_nozzle_temp: 240
```

`setup.cfg` lists them with their defaults: `pid_nozzle_temp`,
`pid_bed_temp`, `check_fans`, `filament_sensor`, `mesh_bed_temp`,
`mesh_gcode`, `tap_nozzle_temp`, `place_height`, `patch_center`,
`patch_park_y`, `start_gcode`, `zoffset_save_gcode`, `end_gcode`,
`zoffset_variable`, `tuning_sections`, `tuning_file`. Without
`mesh_gcode` the mesh step runs `BED_MESH_CALIBRATE PROFILE=default`
(with an Eddy: `METHOD=rapid_scan SCAN_SPEED=<mesh_scan_speed>`, 100).

## Print macros

Slicer start G-code (OrcaSlicer, PrusaSlicer, SuperSlicer):

```
PRINT_START BED_TEMP=[bed_temperature_initial_layer_single] EXTRUDER_TEMP=[nozzle_temperature_initial_layer]
```

End G-code: `PRINT_END`.

| Macro | What |
|---|---|
| `PRINT_START` | Takes `BED_TEMP`/`BED`/`BED_TEMPERATURE` and `EXTRUDER_TEMP`/`EXTRUDER`/`HOTEND`/`NOZZLE`/`EXTRUDER_TEMPERATURE`; without them the targets set before (M190/M109), else 60/200. Heats the bed (no wait when its target is 0), optional `BED_HEAT_SOAK_MINUTES=`, then the probe file's `_PROBE_HOME_AND_MESH` (the Eddy: home, tap, rapid_scan mesh), park, nozzle heat, purge. The saved Z offset applies as the probe file sets it. |
| `PRINT_END` | Retract, lift, present the print at the front, heaters, fans and motors off. No moves when not homed. |
| `CANCEL_PRINT` | As `PRINT_END`, then Klipper's cancel. |
| `PAUSE` / `RESUME` | Park at the back left, 30 mm up (`Z=`), nozzle kept at 175 C; resume heats back, primes and returns. A pause before homing doesn't move, and resume then doesn't prime. |
| `KILN_Z_MODE MODE=mesh\|none` | `mesh` (default): an adaptive mesh of the print area every print. `none`: the saved `default` mesh, no scan (no mesh if none is saved). `BED_MESH=` on `PRINT_START` wins over it. `auto` is the AD5X's only and is refused. |

Lights, the runout switch and the tune macros are used only when the config
has them.

To change a macro, put your own `[gcode_macro PRINT_START]` in
`printer.cfg` after the include, or in a `user-*.cfg` file.

## To test on the printer

Everything above. In particular: the hand-placed first Eddy calibration
(height, then the paper test), the tap calibration at 150 C, the mesh step
through `_PROBE_HOME_AND_MESH`, the Z offset patch position on the 420 mm
bed, and a first real print with the new `PRINT_START`.
