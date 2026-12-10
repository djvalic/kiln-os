# Creator 5 stock Klipper

The stock Klipper configuration, the modules Flashforge adds to Klipper, and what each needs on
mainline Klipper. Pins are in [hardware.md](hardware.md). The AD5X's version of this page is
[../ad5x/klipper-fork-diff.md](../ad5x/klipper-fork-diff.md).

Clean-room note: this describes behaviour in our own words. The stock files were read on a
local copy; they are not in this repository.

## Where it runs

Flashforge's Klipper fork is in `/usr/prog/klipper` (Python 3.8.2), its configuration in
`/usr/data/config`:

| File | Holds |
|---|---|
| `printer.cfg` | The four extruders (`extruder` … `extruder3`), the bed, input shaper, saved values |
| `printer.base.cfg` | MCUs, X/Y/Z, motor library settings, chamber, fans, doors, docks, homing checks |
| `printer.motor.cfg` | The tool grip motor and its macros |
| `printer.probe.cfg`, `printer.mesh.cfg` | Probe and bed mesh (10 x 10 over 0–250 mm) |
| `printer.vibration.cfg` | LIS2DW accelerometer, input shaper and motor resonance calibration |
| `printer.filament.cfg` | Each tool's filament present and filament motion sensors |
| `printer.macro.cfg` | Macros |
| `printer.override.cfg` | Pins that two sections may share |

The printer is CoreXY, 310 x 260 x 270 mm (X from -5, Y from -5, Z from -10), 600 mm/s and
30 000 mm/s² at most.

## The tool changer

Four tools share one extruder motor on the carriage. Each tool's hotend heater, thermistor and
fan are on the heater board, so a tool stays wired while it sits in its dock. The carriage
picks a tool up with a small grip motor of its own (`manual_stepper gear_stepper`, with
macros to grip, release and lock it). Each dock has two switches: tool present and tool
gripped. Each tool has a filament present and a filament motion sensor.

All four `[extruderN]` sections name the same step, direction and enable pins: stock defines
four extruders on one motor and switches between them.

What `printer.motor.cfg` sets for the grip motor (the values Kiln's `creator5_toolchange` takes
as its defaults):

| What | Stock |
|---|---|
| Driver current reference (PWM on PB0) | 0.25 at start and for gripping, 0.35 for releasing, 0.05 one second after a release |
| Grip (`STEPPER_LOCK`, `MOTOR_GRAB`) | reference 0.25, then a 0.07 mm move from position 0 at 0.25 mm/s, accel 1.5 |
| Release (`STEPPER_UNLOCK`, `MOTOR_RELEASE`) | reference 0.35, then a -0.1 mm move at 0.5 mm/s, accel 1.5, stopping on the endstop (PC15, at the open end), not waiting for it; reference 0.05 a second later |
| Motor | `manual_stepper gear_stepper`, 16 microsteps, 20 full steps a turn, `rotation_distance` 0.00215841 |
| Other | `MOTOR_GRAB_MOVE` moves to X 295 at 40 mm/s (what for is not known); `MOTOR_GRAB2` is a slower grip (0.03 mm at 0.02 mm/s); the enable macros are empty |

The config has no dock positions and no pick or drop sequence: the stock app (not Klipper's
config) drives a tool change. The dock and grip switches are plain `gcode_button`s
(`extruder_pos1-4`, `extruder_grab1-4`).

### Tool docks

Measured on the unit (a Creator 5 Pro) with stock 1.9.7 driving, 2026-12-09; matches
`extruder.json`. Moonraker sampled the toolhead position and the dock and grip switches during
stock's tool changes; the carriage stopped at the positions stock keeps per printer in
`extruder.json` (userdata: `config/rw/extruder.json`, also `firmwareRes/config/extruder.json`)
to within 0.1 mm.

| Tool | `extruder.json` keys | X | Y |
|---|---|---|---|
| 0 | `x_check_pos`, `y_check_pos` | 297.394 | 55.666 |
| 1 | `x_check_pos1`, `y_check_pos1` | 296.971 | 105.360 |
| 2 | `x_check_pos2`, `y_check_pos2` | 296.908 | 155.457 |
| 3 | `x_check_pos3`, `y_check_pos3` | 297.325 | 205.149 |

The docks are side by side along Y, about 50 mm apart, at the far end of X; the values are
calibrated per printer (OpenCreator's nominal ones are 1-2 mm off on this unit:
[../borrowed.md](../borrowed.md), "Facts"). The same file holds `x/y/z_station_pos` (28.067,
213.872, -1.808 on this unit) and the tools' `t0`-`t3_offset_x/y/z`.

**How stock calibrates the docks** (its Klipper log of the factory calibration on our unit,
`/usr/data/logs/printer.log.2` on the eMMC's `userdata` partition, read read-only; stock's
`hd_home.py`; the app's strings). The dock places the carriage mechanically, and stock measures
from there back to the X and Y home switches. Per tool, in order T0-T3:

1. Z homes (three samples on Z's stall flag, PJ11).
2. The grip motor runs to its endstop twice (`manual_stepper gear_stepper: endstop
   triggered`): the carriage takes hold of the tool in its dock. How it got there (the moves,
   and whether X and Y are held or free meanwhile) is not in the log.
3. `SET_KINEMATIC_POSITION X=295 Y=<n>` declares a round position, Y 80, 130, 180, 230 for
   T0-T3: any value from which the next moves meet the switches.
4. `HDHOME AXES=X TARGET=-5`: a probing move toward X −5 at 2 mm/s until the X home switch
   (main board PA15, `[hd_home X]`) trips; `HDHOME AXES=Y TARGET=0` the same toward the Y switch
   (toolhead board PA15, `[hd_home Y]`). Each reports where its switch tripped in the declared
   frame.
5. The switches are the axes' zero, so the dock is the declared position minus the readings:
   `x_check_pos = 295 − X`, `y_check_pos = Y declared − Y`.
6. The grip motor runs again (the tool is let go).

| Tool | Declared | X switch at | Y switch at | Dock X | Dock Y |
|---|---|---|---|---|---|
| 0 | 295, 80 | −2.394 | 24.334 | 297.394 | 55.666 |
| 1 | 295, 130 | −1.971 | 24.640 | 296.971 | 105.360 |
| 2 | 295, 180 | −1.908 | 24.543 | 296.908 | 155.457 |
| 3 | 295, 230 | −2.325 | 24.851 | 297.325 | 205.149 |

The results are `extruder.json`'s values to the last digit. The bowl's position as the probe
pin saw it (`x/y/z_station_pos`, [tool-alignment.md](tool-alignment.md)) is saved in the same file.

Not known: the moves before step 2; what `HDHOME AXES=Y TARGET=260`, `TMCHOME_X_CY` and
`TMCHOME_Y_CY` (the app's strings, near "x-distance", "y-distance" and "Save X Pos … Y Pos";
`TMCHOME_*_CY` stops on a Flashforge `probing_move_xy`, most likely the motor stall flags) are
for; none of them is in the log.

Stock's sequence, from the switches (`extruder_posN` pressed = tool N in its dock,
`extruder_grabN` pressed = tool N gripped):

- **Pick up:** from X 250 at the dock's Y, in along X to the dock's X; the grip switch closes
  (dock and grip switch both pressed); out along -X to X 250. The dock switch opens about
  20 mm out (X about 277).
- **Put back:** the same way in; the dock switch closes (both pressed); out to X 250; the
  grip switch opens on the way out.
- Z during a change 8.1-10. Loading and purge at about X 273-275, Y 246-255.

`ad5x-unit-cfg` imports the four docks into `unit.cfg` for Kiln's `creator5_toolchange`
([klipper.md](klipper.md), "Stock calibration" and "Tool change").

## Modules Flashforge adds

Classification as in the AD5X page:
- **drop**: not needed on the open stack.
- **re-implement**: needed, as a mainline extra, macro or config value, not a fork patch.
- **rebuild**: a printer feature to build on mainline.

| Module | What it does | Class |
|---|---|---|
| `mclib` | Configures the main MCU's motor control per motor: motor constants, bus voltage, run and hold current, interpolation, stall threshold, resonance damping. Sends its own MCU commands. | **rebuild**, together with the GD32 firmware: our own motor control, configured by our own module |
| `stepper_resonance_tester` | Measures each motor's resonance and sets `mclib`'s damping (a factory calibration). | **rebuild** with the motor control, or drop if our control doesn't need damping |
| `ff_eddy` | An LC sensor read as a trigger, with a threshold and a tare (`REMOVE_PEEL`): on the toolhead board the probe pin (virtual `PG0`, stock's `[probe]`), on the level board the tool alignment bowl (virtual `PD0`, `e_stop`) ([hardware.md](hardware.md) section 10). | **rebuild** on mainline's `probe_eddy_current` if the sensor is one mainline supports (to be checked), else a new module |
| `hd_home` | Homes X and Y against a switch with an offset and a slow speed. | **re-implement** with mainline homing (endstop, `homing_speed`, `position_endstop`) |
| `e_stop` | Moves to a switch on the level board along X, Y and Z and checks the position against a tolerance. | **rebuild** (a position check), or drop |
| `tmc_home`, `tmc_home_cy` | Homing for a board with TMC drivers. The printer's config doesn't use them. | **drop** unless a TMC variant of the board turns up |
| `pa_adjust` | Pressure advance adjustment. | **re-implement** with mainline `pressure_advance` (per tool) |
| `temp_ctrl` | Temperature control helper (chamber). | **re-implement** with mainline heaters and macros |
| `ens160` | ENS160 air quality sensor. | **re-implement** as a plugin if the sensor is fitted |

Mainline already covers the rest of the configuration: CoreXY, heaters, `heater_fan`,
`controller_fan`, `fan_generic`, `gcode_button` (doors, docks), filament switch and motion
sensors, `lis2dw`, `input_shaper`, `bed_mesh`, `safe_z_home`, `exclude_object`.

## MCU firmware

| Board | Chip | Stock firmware | On mainline |
|---|---|---|---|
| `mcu` | GD32H7 | Klipper with Flashforge's motor library compiled in, 69 commands | Mainline has no GD32H7 target and no motor control of this kind; OpenCreator's Kalico has both (GPL-3.0) |
| `eboard` | N32G455 | Klipper, 109 commands, built 2026-06-26 | Mainline's STM32F103 target (as on the AD5X's N32G455); the eddy probe and the 460800 baud link to check |
| `eheaterboard` | N32G455 | Klipper, 110 commands, built 2026-06-02 | Mainline's STM32F103 target (as on the AD5X's N32G455) |
| `levelboard` | N32G430 | Klipper, 80 commands, built 2026-06-09, 128 MHz clock | No mainline target for the N32G430 (OpenCreator's Kalico has one); the eddy probe to check |

Stock flashes the boards from the X2600 over their serial links. The update logs show the GD32
reset into its ROM bootloader ("Reboot board to isp", then erase and write from 0x08000000)
and a serial bootloader answering on the three small boards. OpenCreator describes it as
Flashforge's boot stage, which the boards sit in after every reset until released. Kiln's firmware for the heater and toolhead boards, and how
it is to be flashed (the AD5X's way, [../ad5x/mcu-flashing.md](../ad5x/mcu-flashing.md)), is in
[board-firmware.md](board-firmware.md).
