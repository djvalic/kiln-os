# Creator 5 Klipper config (draft)

A first mainline Klipper configuration for the Creator 5 / 5 Pro, the modules it needs for the
main board, and how the small boards are woken from their boot stage. **Draft:** its parts
ran on the printer's bench ([Main board firmware](#main-board-firmware)), not yet as a printer
that prints. The Creator 5 image is ready to run it once the owner turns Kiln's Klipper on:

- the `.cfg` files read-only in `/usr/share/kiln/klipper/creator5/`, `printer.cfg` and
  `unit.cfg` as first-boot files in `/usr/share/kiln/defaults/creator5/` (`klipper.mk`'s
  per-device step; `S05ad5x-data` and `S05kiln-data`: [start-scripts.md](start-scripts.md));
- the modules in `extras/` in Klipper's `klippy/extras` (the same step,
  [below](#how-the-image-installs-the-modules));
- stock's calibration in the first-boot config ([below](#stock-calibration));
- the toolhead probe only on the toolhead's stock firmware
  ([below](#the-probe-and-the-toolhead-firmware));
- the boards' waker ([below](#how-kiln-wakes-them-kiln-boards-wake)).

Kiln's Klipper stays off on a Creator 5 all the same: nothing writes
`/data/ad5x/klipper.enable`, and the image has no `/usr/lib/kiln/device/klipper-on` marker
(the Neptune 4 Max's); the owner creates `klipper.enable`. The AD5X's image gets none of this.

Clean-room note: pins and values come from the stock configuration of the tested unit
([stock-klipper.md](stock-klipper.md)), command names and parameters from the main board
firmware's data dictionary, and how the firmware treats them from published analyses of the
stock images (facts only, each in [../borrowed.md](../borrowed.md) "Facts", none checked on
our unit yet). No Flashforge, OpenCreator or other project's code is in these files.

## Files

| File | What |
|---|---|
| [`klipper/creator5/creator5.cfg`](../../klipper/creator5/creator5.cfg) | Hardware every Creator 5 has: MCUs, CoreXY X/Y, Z, the motor control setup, the extruder and four hotends, fans, docks, filament sensors, accelerometer. Bed heater present but commented out |
| [`klipper/creator5/creator5-pro.cfg`](../../klipper/creator5/creator5-pro.cfg) | Creator 5 Pro only: doors, chamber light and fans, chamber thermistor. Chamber heater present but commented out |
| [`klipper/creator5/toolchanger.cfg`](../../klipper/creator5/toolchanger.cfg) | `T0`-`T3` and `[creator5_tool_align]`; not included anywhere ([Tool change](#tool-change)). The grip motor and `[creator5_toolchange]` (changes off, recovery on) are in `creator5.cfg` |
| [`klipper/creator5/printer.cfg`](../../klipper/creator5/printer.cfg) | The first-boot `printer.cfg`: includes `/usr/share/kiln/klipper/creator5/creator5.cfg`; `/run/kiln/klipper/*.cfg`, that is `creator5-pro.cfg` where kiln-model found the enclosure ([model-detection.md](model-detection.md)) and the toolhead's probe file (`probe-kiln.cfg` on Kiln's toolhead firmware, `probe-stock.cfg` on stock's, `z-no-probe.cfg` without either); Kiln's core `/usr/share/kiln/klipper/kiln.cfg` (`klipper/common/kiln.cfg`, the plugin manager: `ENABLE_PLUGIN`, `LIST_PLUGINS`, `printer.kiln_plugins`); then `unit.cfg` |
| [`klipper/creator5/probe-kiln.cfg`](../../klipper/creator5/probe-kiln.cfg) | The probe pin on Kiln's toolhead firmware: `[creator5_pin_probe]`, Z's endstop on it ([below](#the-probe-and-the-toolhead-firmware)) |
| [`klipper/creator5/probe-stock.cfg`](../../klipper/creator5/probe-stock.cfg) | The toolhead's probe as the stock toolhead firmware offers it (`pin: ^!eboard:PG0`), with `[creator5_stock_probe]` ([below](#the-probe-and-the-toolhead-firmware)) |
| [`klipper/creator5/probe-common.cfg`](../../klipper/creator5/probe-common.cfg) | What both probe files include: `[safe_z_home]` on the pin and the carriage-empty wrappers on `G28`, `PROBE` and the rest |
| [`klipper/creator5/unit.cfg`](../../klipper/creator5/unit.cfg) | The first-boot `unit.cfg` without stock's calibration (`ad5x-unit-cfg --printer creator5`'s default: zeros, no PID) |
| [`klipper/creator5/extras/creator5_mclib.py`](../../klipper/creator5/extras/creator5_mclib.py) | Our module for the main board's motor setup |
| `tools/test_creator5_mclib.py` | Its test (Python 3 only, stand-in printer); the tests are not in the public copy yet ([CONTRIBUTING.md](../../CONTRIBUTING.md)) |
| [`klipper/creator5/extras/creator5_mainboard_guard.py`](../../klipper/creator5/extras/creator5_mainboard_guard.py) | Resets the main board (NRST, BOOT0 low) when Klipper loses it, and `MAINBOARD_RESET` ([mainboard-firmware.md](mainboard-firmware.md), "Stage S") |
| `tools/test_creator5_mainboard_guard.py` | Its test (Python 3 only, stand-in printer and reset command) |
| [`klipper/creator5/extras/creator5_restart_check.py`](../../klipper/creator5/extras/creator5_restart_check.py) | Shuts Klipper down when a board answers that it is no longer configured: asks each board `get_config` every 2 s while ready. Klipper checks only at connect, and missed a main board NRST reset once ([mainboard-firmware.md](mainboard-firmware.md), "Stage A status") |
| `tools/test_creator5_restart_check.py` | Its test (stand-in printer, reactor and boards) |
| [`klipper/creator5/extras/creator5_temp_guard.py`](../../klipper/creator5/extras/creator5_temp_guard.py) | The host checks min_temp..max_temp for the heaters and sensors on the heater board, whose stock firmware doesn't, and shuts down after four readings in a row outside it ([Heater, toolhead board firmware](#open-questions)) |
| `tools/test_creator5_temp_guard.py` | Its test (stand-in printer, heaters, sensors and boards) |
| [`klipper/creator5/extras/purge_box.py`](../../klipper/creator5/extras/purge_box.py) | The purge spot: a factory position plus an offset saved in `variables.cfg`, `TRASH_OFFSET` as on the AD5X ([Purge location](#purge-location)) |
| `tools/test_purge_box.py` | Its test (stand-in printer, save_variables and toolhead) |
| [`tools/klippy_soak_report.py`](../../tools/klippy_soak_report.py) | Sums up a long idle run from `klippy.log`: lost communication, Timer too close, restarts, retransmits, task time, clock drift, temperatures; exit 0 only when clean (test: `tools/test_klippy_soak_report.py`) |
| [`klipper/creator5/extras/creator5_boot_stage.py`](../../klipper/creator5/extras/creator5_boot_stage.py) | Our module that wakes the level board after a firmware restart ([below](#the-small-boards-boot-stage)) |
| `tools/test_creator5_boot_stage.py` | Its test (Python 3 only, stand-in printer and waker) |
| [`klipper/creator5/extras/creator5_stock_probe.py`](../../klipper/creator5/extras/creator5_stock_probe.py) | Stops Klipper before anything is sent when `probe-stock.cfg` meets a toolhead without the stock firmware |
| `tools/test_creator5_stock_probe.py` | Its test (Python 3 only, stand-in printer), and that only `probe-stock.cfg` has stock's probe |
| [`klipper/creator5/extras/creator5_rise_trigger.py`](../../klipper/creator5/extras/creator5_rise_trigger.py) | The touch trigger shared by the pin probe and the bowl: an LC sensor on Kiln's frequency counter, `trigger_analog` armed at the rest frequency plus `trigger_delta` (or either way: plus or minus) before each touch, a held sensor refused ([below](#the-probe-and-the-toolhead-firmware)) |
| [`klipper/creator5/extras/creator5_pin_probe.py`](../../klipper/creator5/extras/creator5_pin_probe.py) | The probe pin on Kiln's toolhead firmware as Klipper's `probe` on `creator5_rise_trigger`; refuses every probing move unless the carriage reads empty ([below](#the-probe-and-the-toolhead-firmware)) |
| `tools/test_creator5_pin_probe.py` | Its test (Python 3 only, stand-ins for Klipper's probe helpers, trigger_analog and the counter) |
| [`klipper/creator5/extras/creator5_toolchange.py`](../../klipper/creator5/extras/creator5_toolchange.py) | Our tool change: the `toolchanger` objects, `SELECT_TOOL`, `UNSELECT_TOOL` ([Tool change](#tool-change)) |
| [`klipper/creator5/extras/creator5_tool_align.py`](../../klipper/creator5/extras/creator5_tool_align.py) | Tool alignment on the bowl: `TOOL_ALIGN_MEASURE`, `_RESULTS`, `_SAVE`, `_QUERY`, `_CLEAR` ([Tool alignment](#tool-alignment)) |
| `tools/test_creator5_toolchange.py` | Its test (Python 3 only, stand-in printer; nothing moves) |
| [`klipper/creator5/extras/creator5_nozzle_floor.py`](../../klipper/creator5/extras/creator5_nozzle_floor.py) | The Z floor with a tool on the carriage, `NOZZLE_FLOOR` ([Main board firmware](#main-board-firmware), "The floor with a tool on") |
| `tools/test_creator5_nozzle_floor.py` | Its test (Python 3 only, stand-in printer) |
| [`klipper/creator5/print.cfg`](../../klipper/creator5/print.cfg) | Included by `creator5.cfg`: `PRINT_START`, `PRINT_END`, `CANCEL_PRINT`, pause park, `M600`, runout and clog pause, `LOAD_FILAMENT`/`UNLOAD_FILAMENT`/`PURGE_FILAMENT` and the filament-inserted dialog; `M104`/`M109`/`SET_HEATER_TEMPERATURE` over `KILN_TOOL_TEMP` ([Print start and end](#print-start-and-end)) |
| [`klipper/common/extras/kiln_tools.py`](../../klipper/common/extras/kiln_tools.py), [`klipper/common/kiln-tools.cfg`](../../klipper/common/kiln-tools.cfg) | Shared with any multi-tool printer: `KILN_TOOL_TEMP`, `KILN_REQUIRE_TOOL`, idle temperatures, the heat-up limit, `M104`/`M109`/`SET_HEATER_TEMPERATURE` ([Hotend temperatures](#hotend-temperatures-kiln_tools)) |
| [`klipper/common/extras/kiln_print_start.py`](../../klipper/common/extras/kiln_print_start.py) | `[kiln_print_start]`: the print start's cancellable waits, as the AD5X's `ad5x_soak` has them |
| `tools/test_kiln_tools.py`, `tools/test_creator5_print_macros.py` | Their tests: the modules on a stand-in printer and tool changer; the macros rendered and run on a simulated printer that checks the printer's rules on every command |
| [`klipper/creator5/extras/creator5_eddy.py`](../../klipper/creator5/extras/creator5_eddy.py) | The level board's oscillator counter as a `probe_eddy_current` sensor (with host patch `buildroot/patches/creator5/klipper/0011`); not used by the draft yet. Written as a bed probe; the level board turned out to read the alignment bowl ([hardware.md](hardware.md) section 10) ([board-firmware.md](board-firmware.md) section 6) |
| `tools/test_creator5_eddy.py` | Its test (Python 3 only, stand-in printer and MCU; optionally Klipper's `bulk_sensor`) |

### Layout

Each printer has its own folder: `klipper/ad5x/`, `klipper/creator5/`,
`klipper/neptune4max/`, with its config and its own modules in `extras/`.
`klipper/common/extras/` holds the modules every printer gets (plugin manager, setup wizard,
sound, nozzle, resume, print start, PCB fan). `klipper.mk` installs `common/extras` plus the
printer's own folder, so nothing of the Creator 5 reaches the AD5X image and nothing
AD5X-only reaches the Creator 5's. Plugins, sounds and the MCU files stay at the top of
`klipper/`. Installed paths (`/usr/share/ad5x/...`) stay as they are.

## The main board limits

This section is about **Flashforge's** main board firmware. Since 2026-12-11 `creator5.cfg` is
written for Kiln's own main board firmware ([Main board firmware](#main-board-firmware)), and
Flashforge's doesn't take it. It stays here for the stock firmware's behavior, which the guard
and the bring-up were built around.

> **A hung main board stays hung, with its outputs as they were.** Published analysis of the
> stock GD32 firmware ([../borrowed.md](../borrowed.md), "Facts") says it never starts its
> watchdog (the functions are built in but never called), its fault handlers loop forever, and
> it has no shutdown handler for the motor control. So when it hangs:
>
> - every motor that is enabled stays energized (the current loops keep running);
> - the bed (PD2) and chamber (PE13) heater outputs, software PWM driven by timer interrupts,
>   stay at their last level;
> - until NRST (X2600 GPIO 49) or a power cycle. Nothing Klipper or this module sends can
>   recover it; the host can only pulse NRST or cut the power.
>
> A motor gets current only while Klipper holds its enable pin at 0, and then at run current
> (at a fixed 45 degree electrical angle: expect a small snap at enable); writing 1 zeroes its
> current and turns its PWM off. A normal Klipper shutdown does that, because Klipper sets the
> enable pins' shutdown value to 1.

**The guard (stage S, implemented, not yet verified on hardware).** `[creator5_mainboard_guard]`
in `creator5.cfg` (on by default; `auto_reset: False` turns the automatic reset off) runs
`kiln-mainboard-reset --auto` when Klipper shuts down with "Lost communication with MCU 'mcu'",
its own timeout after about 5 s without an answer: NRST low for 200 ms with BOOT0 low, so the
board restarts its application. The board's own shutdown, the other boards and M112 are no
trigger; at most one automatic reset per 30 s; none while the main board's flashing lock is held.
`MAINBOARD_RESET` does the same by hand (refused while a print runs or is paused), and the Creator
5 image pulses once at every start, before Klipper (`S59kiln-mainboard-reset`). Klipper stays in
shutdown afterwards: `FIRMWARE_RESTART`. It bounds a hang to about 5 s plus the reset, which is
still 5 s of energized motors and heater outputs at their last level: the limits below stay.
Design, pin handling and the hardware checklist: [mainboard-firmware.md](mainboard-firmware.md),
"Stage S". The guard needs `kiln-mainboard-reset`, which only the Creator 5 image has.

The bring-up found that the stock firmware stops answering (until a power cycle) after an
analog input reads out of range ([bring-up.md](bring-up.md), 2026-12-08, with the open
question of whether that is a hang or a shutdown). `M112` and `FIRMWARE_RESTART` work after
an ordinary shutdown. While the main board runs stock firmware the config therefore keeps to:

- **No heater on the main board.** The bed (PD2/PC3) and chamber (PE13/PC1) heaters are in
  the files but commented out, with the reason next to them: a hung board would leave them
  at their last level.
- **Motors off when idle.** `[idle_timeout]` (10 minutes) runs Klipper's default idle action,
  which turns the heaters off and disables the motors, so an idle printer has no main board
  motor energized. During a job the motors are on; the only remedy for a hang then is the
  power switch.
- **Only analog inputs that read in range in normal use.** The bed thermistor (read 25-28 C
  on the tested unit) is a plain `temperature_sensor` in `creator5.cfg`. The chamber
  thermistor (PC1) is in `creator5-pro.cfg`: a printer without one would hang the board.
  Stock's `ptcTemp` (PC0) is left out: it reads open on the tested unit and hung the board.
- Stock's raw ADC readings dressed as thermistors (`extruder_servo_value`,
  `adc_current_value`, `motor_value`) are left out on every board: they are not
  temperatures and would shut Klipper down out of range.
- **No MCU die temperatures yet.** The stock toolhead firmware's `ADC_TEMPERATURE` reads full
  scale and the stock heater board firmware rejects the pin (bench, 2026-12-10), so neither
  can report one. The main board's GD32H7 sensor works with host patch 0012
  (`temperature_mcu`, factory calibration words; it read 39 C idle with the board fan on on
  Kiln's main board firmware). Its range check is the out-of-range case that hangs the stock
  main board, so it goes in with Kiln's own main board firmware, not here.

These limits go away only with main board firmware that shuts down on a bad reading, runs a
watchdog and switches the motor drive off on shutdown and on a fault (Kiln's own GD32 build,
[README.md](README.md) step 4), tested on the hardware.

Two more facts about the stock main board firmware, for anyone adding to the config:

- Its `queue_digital_out` moves a request that is already late to 5 ms from now instead of
  failing with "Scheduled digital out event will exceed max_duration"/"Timer too close" as
  upstream does. Nothing in the draft depends on exact timing of a main board output (fans,
  light, the PH2/PH3 pins); a heater there would be affected.
- Some inputs it doesn't guard: a motor index above 3 in `config_mclib`, a zero inductance,
  an out-of-range microstep exponent, and `get_basic_param` (a level and toolhead board
  command that crashes it). `creator5_mclib` range-checks the first three; nothing in Kiln
  sends the last.

## What is mapped from stock, and how

| Stock | Kiln draft | Change |
|---|---|---|
| `[mcu]`, `[mcu eboard]` (460800 baud), `[mcu eheaterboard]` | Same | None |
| `[mcu levelboard]` | Commented out, with `[creator5_boot_stage]` | Its reset leaves it waiting in its boot stage; `creator5_boot_stage` wakes it after a firmware restart (below), untested; nothing in the draft needs the board |
| `[board_pins mc_board]` | Left out | Pins written out instead |
| `[printer]` corexy, 600 mm/s, 30000 mm/s² | 600 mm/s, 20000 mm/s²; Z 20 mm/s, 300 mm/s² (stock's Z) | X and Y in closed loop ran 600 mm/s at 20,000 and 30,000 mm/s² on the bench (X moves); 20,000 until Y and diagonal moves are benched. `creator5_motor` refuses a `max_velocity` over the speed cap (X at 1.8 A: 604 mm/s) |
| `[stepper_x]` PJ4-6, `[stepper_y]` PJ0-2, endstops PA15 and `!eboard:PA15` | Kiln's firmware's virtual pins `motor0_*`, `motor1_*`; same switches | `homing_speed` 40 (stock 80) |
| `[stepper_z]` PJ8-10, 8 mm, 2.4:1, `position_min` -10, `position_max` 270 | `motor2_*`, the same screw; -2 to 250 | Homes on the probe pin ([below](#main-board-firmware)) |
| `[mclib stepper_*]` (Flashforge module) | `[creator5_motor stepper_*]` (ours, for Kiln's firmware): X/Y closed loop (`mode: hybrid`) at 1.8/1.0 A with this printer's bench motor values, Z open loop at 1.0/1.0 A | `creator5_mclib` (next section) set up stock's firmware; no config uses it now |
| `[safe_z_home] pin: PJ11` (Flashforge's own option: Z homes on the stall flag) | `[safe_z_home]` at stock's X130 Y130 on the probe pin, in `probe-stock.cfg`; wrappers there refuse Z homing and probing with a tool on the carriage (its nozzle sits below the pin). Without a probe, `z-no-probe.cfg`'s `[homing_override]` refuses Z | No stall homing ([Deliberately not copied](#deliberately-not-copied)) |
| `[probe] pin: ^!eboard:PG0` + `[ff_eddy eboard]` | `[probe]` in `probe-stock.cfg`, on the stock toolhead firmware only; `ff_eddy` left out | Z's endstop and `PROBE`. PG0 is a pin only the stock toolhead firmware provides ([below](#the-probe-and-the-toolhead-firmware)) |
| `[bed_mesh]` (`printer.mesh.cfg`), stock's mesh in `SAVE_CONFIG` | `[bed_mesh]` with stock's layout; stock's mesh as the `default` profile | Holds the mesh only: nothing can measure one yet ([below](#stock-calibration)) |
| `[input_shaper]` values in `SAVE_CONFIG` | Kept as data only in `unit.cfg`, commented out: not active | Measured under stock's motor control; [below](#stock-calibration) |
| `[extruder]`…`[extruder3]`: one motor defined four times on the same pins, with `[duplicate_pin_override]` | The motor in `[extruder]`; `extruder1`-`3` heaters only | Tool change to use `ACTIVATE_EXTRUDER` and `SYNC_EXTRUDER_MOTION` (not written yet). No pin override needed |
| Hotends: `min_temp: -200`, `min_extrude_temp: -200`, `max_temp: 350`, PID commented out | `min_temp: 0`, `min_extrude_temp: 170`, `max_temp: 330`, PID from the unit's SAVE_CONFIG | -200 hides an open thermistor and allows cold extrusion; the printer's maximum nozzle temperature is 320 C |
| `[verify_heater extruder]` max_error 400, check_gain_time 4000 (others unset) | Klipper's defaults, written out for all four | Stock's values disable runaway detection in practice |
| `[output_pin DC24V_CTL]` value 1 (the hotends' 24 V supply switch) | `[output_pin hotend_power]` value 1, `shutdown_value: 0` | Stock keeps the hotends' 24 V on after a shutdown |
| `[heater_bed]` | Same pin, sensor and PID; `max_temp` 120 (stock 130); `[verify_heater heater_bed]` 120 / 60 s (stock's 200 / 4000 s turn the checks off in practice) | Tested on Kiln's main board firmware ([Bed heater](#bed-heater)); the heater board's fan follows it too |
| `[heater_generic chamber_heater]` | Commented out | Not yet tested on Kiln's main board firmware (its ADC range check works) |
| `[temperature_sensor ptcTemp]` (PC0) | Left out | Main board limits |
| `[heater_fan heat_fan*]`, `[controller_fan pcb_fan]`, `[controller_fan heat_ctl_fan]` | Same pins, clearer names | None |
| `[fan_generic fanM106]` + stock `M106`/`M107` macros | `[fan]` on eboard:PB5 | `M106`/`M107` in `print.cfg`: no `P`, `P0` or `P1` is the part fan; on the Pro `P2` is the chamber loop and cool fans and `P3` the circulation fan (stock's numbering), and a fan the printer lacks is left alone |
| `[output_pin enable_pin_tmc_x/y]` PH2/PH3 low | `[output_pin step_inhibit_1/2]`, 0, `shutdown_value: 0` | Writing them sets the motor control's step-inhibit flags; 0 lets steps through, as stock |
| (none: stock leaves the extruder's TMC2209 on its defaults) | `[tmc2209 extruder]` commented out | Its UART (PB11/PB10, address 0) is known, its current isn't |
| `[led chamber_led]` PB5 | `[led chamber_led]` (Pro file), the same name as stock and the AD5X | Off at start, as the AD5X's (HelixScreen's "LED on at start" turns it on), off on a shutdown |
| Doors, docks (`gcode_button`) | Same pins; doors in the Pro file | Names `dock_t0`-`dock_t3`, `grip_t0`-`grip_t3` (the tool's 0-based index), `door_front`, `door_top`; `creator5_toolchange` reads the docks. The doors call `_KILN_DOOR` (`klipper/common/kiln-macros.cfg`): during a print an opened door shows a notice on the screen and beeps once; which switch state is open is still to be checked on the printer |
| `[filament_switch_sensor fd_exN]`, `[filament_motion_sensor fm_exN]` | Same pins, all following `extruder` | Names `filament_tN`, `motion_tN`; `runout_gcode` pauses on the mounted tool's runout or clog ([Print start and end](#print-start-and-end)), untested on the printer |
| `[lis2dw]`, `[resonance_tester]` | Same chip, bus and axes map | None |
| `[manual_stepper gear_stepper]`, `[output_pin A4988_REF]` (0.25) | `creator5.cfg` (`grip_motor_vref`); reference starts at 0 | Driven by `creator5_toolchange` with stock's values; the sequence is unchecked |
| (stock app: the tool change itself) | `[creator5_toolchange]` in `creator5.cfg`, changes off | Ours ([Tool change](#tool-change)) |
| `[hd_home]`, `[e_stop]`, `[pa_adjust]`, `[temp_ctrl]`, `[stepper_resonance_tester]` | Left out | See below |
| `[gcode_arcs]`, `[exclude_object]`, `[pause_resume]`, `[idle_timeout]` | Same | `PAUSE`/`RESUME` park at the purge spot (`print.cfg`) |
| (stock app: print files) | `[virtual_sdcard]` in `creator5.cfg` (with it `print_stats`), `/home/klipper/printer_data/gcodes` as the AD5X | None |
| (stock app: cancel) | `[gcode_macro CANCEL_PRINT]` over Klipper's (now in `print.cfg`): heaters and fans off, the file stopped, the bed down `PRINT_END`'s `lift` (10 mm) if Z is homed, the tool docked and the empty carriage to the back-left corner. `[display_status]` for progress and M117 | As the AD5X's, with the tool docked |
| (stock app: print start and end) | `PRINT_START`, `PRINT_END` in `print.cfg` | Kiln's own steps ([Print start and end](#print-start-and-end)); untested on the printer |

The batch check below shows mainline Klipper's host configuring all three boards' stock
firmware with this config (stock dictionaries, no hardware).

## New code vs config

Ten modules are new: `creator5_mclib`, below; `creator5_mainboard_guard`, `creator5_restart_check` and
`creator5_temp_guard` (above); `purge_box` ([Purge location](#purge-location));
`creator5_boot_stage`, which runs the boards' waker after a firmware restart
([The small boards' boot stage](#the-small-boards-boot-stage)); `creator5_stock_probe`,
`creator5_pin_probe` and `creator5_rise_trigger` ([The probe and the toolhead firmware](#the-probe-and-the-toolhead-firmware)); and
`creator5_toolchange` ([Tool change](#tool-change)). Everything else
is mainline Klipper config. Another, `creator5_motor`, sets up the motors on Kiln's own main
board firmware instead of `creator5_mclib` ([stepglue.md](stepglue.md) section 11); the draft
doesn't use it yet (it runs on the stock firmware), and it refuses the stock firmware.

### How the image installs the modules

`klipper.mk` installs `klipper/common/extras/*.py` into every image, and on the Creator 5's
image also `klipper/creator5/extras/*.py` into the same `klippy/extras`, with its `.cfg` files
(`KLIPPER_INSTALL_DEVICE_CONFIG`, the per-device step every printer but the AD5X gets,
docs/devices.md "Klipper config"). The Creator 5's modules are not in the AD5X image.
`tools/test_klipper_mk.py` and `tools/test_klipper_install.py` check the step for each
printer; `tools/test_ad5x_identity.py` that the AD5X image has the same files as a base
commit's.

### `creator5_mclib`

One section per main board motor. It sends the stock firmware's setup commands
(`config_mclib`, `mclib_config_microstep`, `mclib_set_current`, `mclib_config_stalldetect`,
`mclib_set_resonance_damp`) during Klipper's MCU configuration, after the steppers' own
`config_stepper`, in the order stock sends them. The batch check produced:

```
config_mclib oid=22 stepper=stepper_x rs=1700 ls=2600 km=172900
mclib_config_microstep oid=22 interpolate=1 mstep=4
mclib_set_current oid=22 run_current=1800 hold_current=1500
mclib_config_stalldetect oid=22 stallthrs=0
mclib_set_resonance_damp oid=22 tdx=1 amp=0 phase1=0 phase2=0    (also tdx=2, 4)
```

The firmware motor is picked by the stepper's pins, not by its section name. Port J has one
group of four virtual pins per motor (step, direction, enable, stall flag):

| Pins | Firmware motor | Klipper stepper (stock and draft) |
|---|---|---|
| PJ0-PJ3 | `stepper_y` (1) | `stepper_y` |
| PJ4-PJ7 | `stepper_x` (0) | `stepper_x` |
| PJ8-PJ11 | `stepper_z` (2) | `stepper_z` |
| PJ12-PJ14 | `extruder` (3), no stall flag | none (the extruder is on the toolhead board) |

So stock's naming lines up, but the module doesn't rely on it: the step pin must start a group
(PJ0, PJ4, PJ8 on the main board), dir and enable must be the same group's, and enable must be
inverted (`!PJ6`: the motor is on while the pin is 0).

| Option | Unit in the config | Sent as | Firmware uses | Limits |
|---|---|---|---|---|
| `phase_resistance` | ohm | mΩ | /1000 | 0.1-20 |
| `phase_inductance` | henry | µH | /10⁶; current-loop gains from it | 0.0001-0.1 (0 would divide by zero) |
| `torque_constant` | stock's figure | ×10⁶ | /10⁶/50; the unit is not established | 0.01-2 |
| `bus_voltage` | volt (default 24) | not sent | range check only | 20-28 |
| `run_current` | amp | mA | /1000, **not clamped** | above 0, at most 2.0 A (X, Y) or 1.5 A (Z) |
| `hold_current` | amp (default: run) | mA | /1000, clamped to run | above 0, at most `run_current` |
| `interpolate` | bool (default True) | 0/1 | time-based angle interpolation between steps | |
| `stall_threshold` | amp (default: off) | mA | /1000, compared with a filtered motor current | above 0, at most the run current cap |
| microsteps | from the stepper section | exponent 0-8 | not range-checked | 1-256 |

The firmware ramps the active current from run to hold after the motor idles and back to run
at the next step. `mclib_set_current` only changes the targets; the current itself is applied
when the motor is enabled.

Values are rounded to the firmware's units, not cut (0.0029 H is 2899.99… µH in floating
point).

Where it differs from stock's host module, and why:

- **Speed cap.** Stock has none (its control is closed loop); ours refuses a velocity limit
  above the open-loop cap ([above](#speed-cap-until-closed-loop)).
- **Current caps.** Stock's host allows up to 4 A (OpenCreator's too), and the firmware clamps
  only the hold current, to the run current: the run current is taken as sent. Ours caps run current at 2.0 A (X/Y) and 1.5 A (Z): stock runs 1.8 and 1.3 A and its
  config notes give 1.5-2 A. `MCLIB_SET_CURRENT STEPPER=… CURRENT=… HOLDCURRENT=…` applies
  the same caps, in amps, waits for the moves to finish, and reports the values; without
  parameters it only reports. Lowering `CURRENT` below the hold current lowers the hold current
  with it. Stock's runtime hold check compares amps with milliamps, so it never limits (OpenCreator's
  copy has the same check); ours checks in amps.
- **Hold current above zero.** Z sits on a geared lead screw (2.4:1). Checked on our unit
  (2026-12-10): unpowered, the bed doesn't move easily by hand; the screw holds it. So Z doesn't
  drop with the motor off (power-loss resume can count on Z staying put), but a Z move into an
  obstacle pushes hard instead of slipping: a Z crash check from the motor control comes
  before Z moves in a print. The floor above zero stays (stock allows 0 in the config).
- **Stall detection off is 0.** The firmware flags a stall while a low-pass filtered motor
  current is *below* stallthrs/1000 (amps), so 0 never flags. Stock's default is the bus
  voltage already in mV scaled by 1000 again (24 V becomes 24 000 000, i.e. 24 000 A), so on
  stock X and Y the raw stall flag is always set; nothing reads it there, since X and Y home on
  switches. Our first draft sent stock's 24 000 000 as "off"; it now sends 0, which is off
  rather than always on. A set threshold is scaled once (0.6 A as 600). The published stall
  bit also waits for a gate counter, which doesn't change any of this.
- **Stall detection off on Z.** Stock sets 0.6 A on Z and homes Z on the stall flag (PJ11).
  The draft doesn't use stall detection anywhere.
- **No homing on a stall flag.** A stepper whose `endstop_pin` is one of the firmware's stall
  flags (main board PJ3, PJ7, PJ11) is a config error. X and Y home on their switches.
- **Firmware check.** If the MCU's dictionary lacks one of the commands or the motor name,
  Klipper stops with a config error before sending anything: a board running other firmware
  is never sent these commands.
- **Resonance damping off.** Stock sets damping from a factory calibration
  (`stepper_resonance_tester`, `MCLIB_SET_RESONANCE_DAMP`). We send zero (as stock does
  without a calibration) and offer no command: tuning belongs with our own motor control. For
  the record: `tdx` 1, 2, 4 select the 1st, 2nd and 4th harmonic (the firmware uses
  `tdx >> 1`), amplitude and phases are sent ×1000 (phases in radians), the amplitude is
  injected into the d-axis current, and only X and Y apply it, at low step rates.
- **No extruder.** The firmware knows an `extruder` motor (PJ12-14), but the Creator 5's
  extruder is on the toolhead board.
- **No identify, no PID.** `mclib_identify_motor` is an empty stub in the stock firmware, and
  `mclib_set_pid_params` overwrites the current-loop gains derived from the motor constants;
  neither is sent.

#### Speed cap until closed loop

Kiln's own motor control drives the motors open loop in stage B, and open loop runs out of the
24 V bus early: the back-EMF and the inductive drop add up on one axis
([stepglue.md](stepglue.md), section 4). The motor's top speed at run current *i*, as belt
travel:

    v_top = sqrt(V_bus² − (R·i)²) / (k_e + p·L·i) · travel per motor turn / 2π

with *p* = 50 pole pairs (`full_steps_per_rotation` / 4), *k_e* = `torque_constant`, *R*, *L*
and *V_bus* from the section, and the travel per turn `rotation_distance` / `gear_ratio`. The
toolhead's limit is 90 % of that (a 10 % margin), over √2 for X and Y on CoreXY (a 45° move
runs one motor √2 times faster than the toolhead):

| Run current (X/Y) | Motor top speed | Cap for `max_velocity` |
|---|---|---|
| 1.2 A | 466 mm/s | 296.9 mm/s |
| 1.5 A | 416 mm/s | 264.9 mm/s |
| **1.8 A (stock's, the draft's)** | **375 mm/s** | **238.9 mm/s** (Y, 40.484 mm: 239.9) |
| 2.0 A (the cap) | 352 mm/s | 224.1 mm/s |

Z (8 mm lead, 2.4:1) at 1.3 A: 37 mm/s, so `max_z_velocity` up to 33.4 mm/s (the draft: 20).

That table is for 24 V, as `creator5_mclib` checks it on the stock firmware. Kiln's own firmware
makes at most 21.6 V across a winding: each period gives two 2.5 µs windows to the current sense
([stepglue.md](stepglue.md), section 11, "The drive"). So `creator5_motor` computes the cap on
21.6 V (`DRIVE_SHARE` 0.9):

| Run current (X/Y) | Motor top speed | Cap for `max_velocity` |
|---|---|---|
| 1.2 A | 420 mm/s | 267.0 mm/s |
| 1.5 A | 374 mm/s | 238.1 mm/s |
| **1.8 A** | **337 mm/s** | **214.6 mm/s** |
| 2.0 A | 316 mm/s | 201.2 mm/s |

Z at 1.3 A: 33.3 mm/s, `max_z_velocity` up to 30.0 mm/s. A config for Kiln's firmware at 1.8 A
therefore needs `max_velocity` at 214 mm/s or less, not the draft's 230.

The draft's `max_velocity` is 230 mm/s. `creator5_mclib` checks it at config time: a
`max_velocity` (Z: `max_z_velocity`) above the cap for the configured `run_current` stops
Klipper with an error that names the cap, and `MCLIB_SET_CURRENT` refuses a current whose cap
is below the toolhead's velocity limit at that moment (so after `SET_VELOCITY_LIMIT
VELOCITY=200`, 2.0 A is taken). `SET_VELOCITY_LIMIT` itself is not checked: raising the
velocity at run time is the user's call. The status has `speed_cap` (mm/s, at the current run
current). Tests: `tools/test_creator5_mclib.py`.

With the stock firmware's own field-oriented control (what this module configures today) the cap
is conservative. It rises when stage C (closed loop, [mainboard-firmware.md](mainboard-firmware.md))
lands. On Kiln's own firmware the check is `creator5_motor`'s (the same formula and margin, at
config time and for `MOTOR_SET_CURRENT`; [stepglue.md](stepglue.md) section 11), where open loop
is the motor's real limit; `creator5_mclib` keeps its copy for the stock firmware. With
`mode: hybrid` (stage C's closed loop), `creator5_motor` checks a higher cap that counts the
firmware's field weakening: 685 mm/s at 1.8 A with k_e 0.22 and `phase_inductance` 2.6 mH
([stagec.md](stagec.md), section 5). It depends on L: with 3.0 mH, what this printer's X
needs at speed, it is 599 mm/s.

The module is temporary: it configures Flashforge's closed motor control. When Kiln's own
GD32 firmware replaces it ([README.md](README.md) step 4), its setup commands will be our
own and this module will follow them.

## The probe and the toolhead firmware

Stock's `[probe]` reads `^!eboard:PG0`, a pin the **stock** toolhead firmware fakes for its eddy
probe (its dictionary lists PG0; the N32G455 is believed to have no port G). Kiln's mainline
firmware for the same board ([board-firmware.md](board-firmware.md)) has port G in its pin list
too, so Klipper would accept the line and configure PG0 as a real GPIO: what that does is not
known. So the config is safe for both firmwares this way:

- **`creator5.cfg` has no probe and no Z endstop.** A later section can't take
  `position_endstop` away again, so each probe file sets Z's endstop and its homing:
  `probe-kiln.cfg` and `probe-stock.cfg` the probe's virtual endstop and, through
  `probe-common.cfg`, `[safe_z_home]` and the carriage-empty wrappers; `z-no-probe.cfg` the X
  switch as a placeholder and a `[homing_override]` that refuses Z (never remove it: `G28 Z`
  on the placeholder would drive Z to the end of its travel).
- **`probe-stock.cfg` has `[probe]`, included only on stock firmware.** At every start, when
  Klipper is on, `S60kiln-boards-wake` runs the waker with `--state /run/kiln/boards`: for each
  board that answers Klipper's identify it records whether the board's dictionary has the
  stock firmware's probe commands (`set_trigger_threshold`, `endstop_recover_state`; mainline
  has neither). Only with `firmware=flashforge` for the toolhead does it write
  `/run/kiln/klipper/probe.cfg`, which includes `probe-stock.cfg` and which `printer.cfg`'s
  `/run/kiln/klipper/*.cfg` picks up. Mainline firmware, no answer, Klipper off, a run without
  the waker (Klipper started by hand): no file, no probe. `S05kiln-model restart` rebuilds the
  folder without it, which also means no probe until the next start.
- **`probe-kiln.cfg`, on Kiln's toolhead firmware.** The waker records `firmware=kiln` when the
  toolhead's dictionary has Kiln's frequency counter (`query_freqcount` and
  `freqcount_attach_trigger_analog`), and `probe.cfg` then includes `probe-kiln.cfg`:
  `[creator5_pin_probe]` reads the pin's oscillator through the counter (TIM1, PA12) and stops
  Z with mainline's `trigger_analog` on the toolhead board. A push raises the frequency, so
  before every probing move it takes the median over 0.3 s with Z standing still and arms at
  that plus `trigger_delta` (2000 Hz; rest noise about 3 Hz, a light touch +11 kHz). Within one
  session (`G28 Z`'s two touches, `PROBE`'s samples) a rest value more than half
  `trigger_delta` over the one before it stops the command (the pin still held by the last
  touch; against the one before, not the first, because the rest value drifts slowly as the
  toolhead warms or cools: -211 Hz over one 40 s measurement started right after a print,
  more than half the alignment's 400 Hz trigger), and values more than
  10 % off rest stop the move on the board (a stopped oscillator). It refuses every probing
  move unless `toolchanger` reads the carriage empty (`tool_number` -1), on top of
  `probe-common.cfg`'s wrappers. Checked on the unit (2026-12-12): `G28` homed X, Y and Z on
  the pin (48 s from unhomed); `PROBE_ACCURACY SAMPLES=5` at 2 mm/s, range 0.0083 mm, standard
  deviation 0.0029 mm.
- **`[creator5_stock_probe]` in `probe-stock.cfg` checks again inside Klipper.** At identify,
  before any config is sent to a board, it stops Klipper with a config error unless the
  toolhead's dictionary has both commands. That covers a stale include (a toolhead reflashed
  without a restart of the host) and the file included by hand.

Why the dictionary and not a flag file: the dictionary is what the board answers at this
start, so it can't go stale when the board is reflashed, and nothing has to be set by hand or
kept in step by a flasher. A flag file would still be a fine extra signal for a future flasher;
the in-Klipper check stays either way.

Checked in Klipper's batch mode (mainline at `klipper.mk`'s commit, the four modules in
`klippy/extras`): without `probe-stock.cfg` the config loads with the stock dictionaries and
with our mainline toolhead and heater dictionaries alike, and no `config_endstop` names PG0;
with it, the stock dictionaries configure PG0 (`pull_up=1`), and our mainline toolhead
dictionary stops at identify with the module's error and nothing written to any board.

## Stock calibration

Stock keeps each unit's calibration on `userdata` (stock's `/usr/data`, Kiln's `/data`):

| Stock | What | Kiln |
|---|---|---|
| `config/printer.cfg`, `SAVE_CONFIG` `[extruder]`…`[extruder3]` | Hotend PID | `unit.cfg`: `[extruder]`… `pid_Kp/Ki/Kd`, over `creator5.cfg`'s |
| same, `[input_shaper]` | Shaper type and frequency, X and Y | `unit.cfg`: `[input_shaper]` **commented out** (data only, not active) |
| same, `[heater_bed]` | Bed heater PID | `unit.cfg`: `[heater_bed]` `pid_Kp/Ki/Kd`, over `creator5.cfg`'s |
| same, `[bed_mesh MESH_DATA]` (or `default`) | 10 x 10 mesh | `printer.cfg`'s `SAVE_CONFIG` `[bed_mesh default]`, with `[bed_mesh]` in `creator5.cfg` |
| same, `[probe] z_offset` | Probe Z offset, where stock saved one | `unit.cfg`: `variable_probe_z_offset` |
| `firmwareRes/config/extruder.json`, `tN_offset_x/y/z`, `x/y/z_station_pos` | Each tool's nozzle position from stock's tool calibration, and its reference position | `unit.cfg`: `variable_t0_x` … `variable_t3_z`, `variable_station_x/y/z` |
| same, `x_check_pos`…`x_check_pos3`, `y_check_pos`…`y_check_pos3` | Each tool's dock position (tool 0's keys have no number; [stock-klipper.md](stock-klipper.md), "Tool docks") | `unit.cfg`: `variable_dock_x_t0` … `variable_dock_y_t3`, read by `creator5_toolchange` |
| `firmwareRes/config/zoffset.json`, `z_offset_t1`…`t4` | Per-tool Z offset set on the screen (stock counts 1-4) | `unit.cfg`: `variable_z_offset_t0` … `t3` |
| `firmwareRes/config/general.json`, `zAxisOffset` | Z offset set on the screen | `unit.cfg`: `variable_z_offset` |

`unit.cfg` holds `[gcode_macro _KILN_UNIT]` (the variables, for the tool change and print
start macros still to be written), the hotends' and the bed's PID sections and, commented out,
stock's input shaper. It is the AD5X's `unit.cfg` mechanism
(`ad5x-unit-cfg`, `[gcode_macro _AD5X_UNIT]` from `Adventurer5M.json`) with the Creator 5's
sources: the same tool, the same form, the same rule (written once when missing, the image's
default otherwise, never replaced). Not carried over: stock's widened limits, `levelData` (the same mesh in another row
order), and the camera calibration values in `extruder.json` (`focal_offset`,
`pixel_distance`).

Why two places: Klipper's `SAVE_CONFIG` refuses options that an included file sets, and the
hotends' PID is in `creator5.cfg`, so the PID goes into `unit.cfg` (after `PID_CALIBRATE`, copy
the values there). The mesh is set nowhere else, so it goes into `printer.cfg`'s own
`SAVE_CONFIG` block as the `default` profile, where `BED_MESH_PROFILE SAVE` can replace it
later. Nothing loads it on its own: `BED_MESH_PROFILE LOAD=default` does.

**Data only, not active:** stock's input shaper. Klipper applies an
`[input_shaper]` from anywhere in its config, `SAVE_CONFIG` included, and stock's was measured
under stock's motor control, which Kiln's own (stage B's open loop) replaces. So it goes
into `unit.cfg` as a commented-out section, after a comment saying it is not active and how
to turn it on: remove the `#` in front of the section's lines (it applies from the next
start). A `unit.cfg` written before the bed heater was enabled has the bed PID commented out
the same way; `creator5.cfg`'s values (this unit's stock ones) apply until the `#` are
removed. Until then `creator5.cfg`'s own shaper applies (MZV at 55 Hz on X and Y, read off the
motors on the bench printer: without a shaper the closed loop fell back after most corners at
20,000 mm/s², with it after none at 20,000 or 30,000). Klipper's `SAVE_CONFIG` refuses a
shaper that an included file sets, so after `SHAPER_CALIBRATE` the measured values go into
`unit.cfg` by hand (it is included after `creator5.cfg`, so its values win).

Rules (`S05kiln-data`, `ad5x-unit-cfg --printer creator5`, [start-scripts.md](start-scripts.md)):

- Only numbers move, each checked for range (PID above 0, hotends and bed, mesh points
  within ±10 mm and the counts matching, positions within ±1000 mm, shaper frequency 1-300 Hz, the shaper
  type and mesh algorithm from Klipper's lists). The docks only as a set of four: X within
  285-310 and at most 5 mm apart, Y within 20-250 and rising 40-60 mm from one dock to the
  next; otherwise none of them (a change then refuses). Anything else is left out with a line on
  stderr. Stock's files are read, never copied, never written.
- `unit.cfg` only when it doesn't exist. The `SAVE_CONFIG` block only into a `printer.cfg`
  that is byte for byte the image's first-boot copy; it then differs from it, so the step runs
  once. A `printer.cfg` the owner changed is left alone.
- Where `/data` is the stick's (bring-up), `userdata` is mounted read-only with `noload` at
  `/tmp/userdata` for this and unmounted again.

The values are the unit's stock calibration, made with stock's probe and motion control.
Under Kiln they are a start, not a calibration of Kiln's own: Z homes on the probe pin now
([Main board firmware](#main-board-firmware)), but no mesh is measured and nothing uses the Z
offsets yet; recalibrate once the probe and the tool offsets are checked.

## The small boards' boot stage

The toolhead, heater and level boards start in a Flashforge boot stage after every reset and
power-on. It runs at 115200 baud, 8N1, sends the banner `Ready`, and starts the application
(Klipper) when the host sends `A`, answering with one byte: 0x06 on the heater board, **0x01
on the level board** (stock's own tool ignores the value). The application may start talking
at once: on the printer the level board's ack came as `01 ef dc` in one read (2026-12-08), the
ack and then the application's output at the boot stage's speed. The banner repeats at intervals
longer than 5 s, so a waker must listen for longer than that (one published tool waits up
to 24 s). `A` must not be sent unless the banner was seen: a running application would read it
as garbage. A port nobody has open loses the banners. Closing the port with HUPCL set drops
DTR, which is reported to reset the board, so a waker clears HUPCL.

- **Toolhead and heater boards**: their `reset` sets the boot stage's skip flag (BKP 0x1234,
  seen in our bring-up), so `FIRMWARE_RESTART` brings them straight back. After power-on they
  need the handshake.
- **Level board**: its `reset` writes no skip flag (seen in our bring-up too), so after
  `FIRMWARE_RESTART`, or Kiln's own automatic reset of an MCU found in shutdown at start, it
  waits in its boot stage and Klipper can't reconnect. Mainline Klipper has no
  `restart_method` that leaves an MCU alone: `command` sends `reset`, `arduino` and `cheetah`
  toggle DTR and RTS (which may reset it as well). `creator5_boot_stage` (below) wakes it
  again after each firmware restart; until that is tested on the printer the draft leaves
  `[mcu levelboard]` commented out.

### How Kiln wakes them: `kiln-boards-wake`

`buildroot/board/creator5/kiln-boards-wake/kiln-boards-wake` (Python 3, installed as
`/usr/bin/kiln-boards-wake` by `board/creator5/post-build.sh`, the Creator 5 image only). Our
own code, from Kiln's AD5X waker `tools/boot_eboard.py` and the facts above. For each board,
all three at once:

1. Opens its port (all three first: a port nobody has open loses the banners) at 115200 8N1,
   raw, **HUPCL cleared** (Linux's serial core keeps a port's settings after the last close,
   so Klipper's later close doesn't drop DTR either; pyserial doesn't touch HUPCL), and takes the same
   `flock` as pyserial's exclusive open: a port Klipper holds is reported `busy` and left alone.
2. Listens up to 24 s (`--listen`) for `Ready`.
3. Only after a banner, once the line has been quiet 50 ms, sends `A`, and takes any single byte
   as the ack, logging its value (0x06, 0x01). A longer answer is the ack when its first byte is
   the board's own (0x06 heater and toolhead, 0x01 level board): the rest is the started
   application's output, logged. Any other longer answer is not an ack: it waits for the next
   banner. The answer is judged once the line is quiet 50 ms, or 2 s after `A` if it keeps
   talking. Without an ack after a banner, `A` is sent again after the
   next banner, at most three times.
4. Checks that the application answers Klipper's identify at its own speed (230400, the
   toolhead board 460800), with klippy's `serialhdl` as
   `kernel-ingenic66/creator5/mcu-identify.py` does. A board that sent no banner is checked
   the same way (it may already run its application; Klipper would send identify to it
   anyway). A board whose last word was a banner is not: identify bytes at the wrong speed
   never go to a waiting boot stage.

Nothing else is ever written. One line per board on stdout (`NAME PORT STATUS (details)`), the
status one of `started`, `running` (no banner, the application answers), `no-ack`, `no-app`
(acked, no identify), `silent`, `busy`, `error`. The exit status is 0 when every board asked for
is started or running, else the sum of the failed boards' bits: 1 heater, 2 toolhead, 4 level
board (8: usage error). `--board NAME` (`eheaterboard`/`heater`, `eboard`/`toolhead`,
`levelboard`/`level`, repeatable) or `--port PATH` wakes one; `-v` logs every byte heard.

Where it runs:

- **At start**: `S60kiln-boards-wake` (Creator 5 image only, before `S61klipper`), when
  Klipper is on, by `S61klipper`'s own test (`/data/ad5x/klipper.enable`, or the image's
  `/usr/lib/kiln/device/klipper-on` marker, which the Creator 5's image doesn't have). It takes up to 24 s plus the
  identify checks, also when the boards already run their application (a restart of the host
  without a power cycle: no banner comes). Log: `/run/kiln/boards-wake.log`. It always exits 0;
  Klipper then reports a board it can't reach.
- **After `FIRMWARE_RESTART`**: `klipper/creator5/extras/creator5_boot_stage.py`, a module of
  ours for mainline Klipper:

  ```
  [creator5_boot_stage]
  mcus: levelboard
  ```

  Klipper sends `klippy:firmware_restart` (each MCU resets) and then `klippy:disconnect`
  (each MCU's port closes) after its reactor has stopped, before the new klippy starts
  (`klippy.py` `Printer.run`). The [mcu] objects are made before any other section
  (`_read_config`), so their handlers run first. The module notes the first event and runs
  `kiln-boards-wake --board levelboard` in the second, when no port is held; a plain
  `RESTART` or an exit runs nothing. It blocks for up to 24 s plus identify (a 120 s limit),
  logs the result in `klippy.log` and never raises. The heater and toolhead boards don't need
  it (their reset sets the skip flag); naming them would only cost the 24 s.

Flashing the boards (`kiln-boards-flash`, `ad5x-flash-iap --printer creator5`,
[board-firmware.md](board-firmware.md) section 5) takes the same port `flock`, so while a board
is written the waker finds its port `busy` and leaves it alone; the flasher uses the waker to
check each board after the write.

Until both are tested on the printer, `[mcu levelboard]` and `[creator5_boot_stage]` stay
commented out in `creator5.cfg` (the module is installed, unused).

The AD5X is unaffected: the waker and its start script are installed only by
`board/creator5/post-build.sh`, which only `creator5_defconfig` runs (`ad5x_defconfig` names
`board/common/post-build.sh` alone), and `klipper.mk` installs `klipper/creator5/extras/` on the
Creator 5's image only.

Tests: `tools/test_kiln_boards_wake.py` (fake boards on ptys; with a `klippy/` as the argument
also the real identify against a fake Klipper application) and
`tools/test_creator5_boot_stage.py`.

## Tool change

`klipper/creator5/extras/creator5_toolchange.py`, our own module, loaded by `creator5.cfg` on
every Creator 5 with the grip motor, for `TOOL_RECOVER` (below). **Tool changes off, and a dry
run once enabled** (`enable: True`, `dry_run: False` in `printer.cfg`; `toolchanger.cfg`, not
included anywhere yet, adds `T0`-`T3`). It has
changed all four tools on a bench, cold (Bench runs, below); not yet with Z homed, a hot tool or
a print.

What it publishes (field names as HelixScreen, Mainsail and Fluidd read klipper-toolchanger's;
an interface fact in [../borrowed.md](../borrowed.md)):

| Object | Fields |
|---|---|
| `toolchanger` | `status` (`ready`, `changing` while a change runs, `error` after a failed one until the next command), `tool_number` (0-3, -1 none, -2 the switches disagree), `tool_numbers` [0..3], `tool_names` [`T0`..`T3`] |
| `tool T0`..`tool T3` | `active`, `mounted` (on the carriage), `detect_state` (`present`, `absent`), `extruder` (`extruder`, `extruder1`-`3`), `fan` (`fan`, the one part fan), `dock_state` |
| `creator5_toolchange` | `enabled`, `dry_run`, `status`, `phase` (`picking`, `dropping`), `tool_number`, `target_tool`, `docks`, `last_error`, `last_plan` |

No per-tool offsets yet (no `gcode_*_offset` fields).

The tool on the carriage comes from the switches, never from the last command: per tool, dock
pressed and grip released is docked, grip pressed and dock released is on the carriage, both
released is away (taken out, or in transit), both pressed is a disagreement. The grip switch
says the tool is seated against the carriage, not that the grip is closed: it closes as the
carriage reaches the tool in its dock, before the grip motor moves (2026-12-10). Both pressed
is therefore also the carriage at a dock with the grip open or closed; the checks expect it
only there.

Commands: `SELECT_TOOL T=<n>` (also `T=T1`, `TOOL=1`, `TOOL="tool T1"`), `UNSELECT_TOOL`,
`TOOLCHANGE_INFO` (switches and whether a change would be allowed now; read only). `T0`-`T3`
in `toolchanger.cfg` call `SELECT_TOOL`. Selecting the mounted tool does nothing.

`UNSELECT_TOOL` from the screen or the console then moves the empty carriage out of the way, to
the front center (`print.cfg`'s `UNSELECT_TOOL` macro: `away_x` 155, `away_y` 30), so the docks
and the tools can be reached: the bed goes down to `away_z` (30) first if it is higher, never
up, and the carriage leaves the purge spot along X before it moves in Y. Kiln's own docks (print
start and end, the alignment tests, the Z paper test) pass `AWAY=0` and stay where they are.

**Gates.** Before anything moves, a change is refused unless all of these hold:

1. `enable: True` (default False).
2. The axes in `homed_axes` (default `xyz`) are homed for a pick-up; `UNSELECT_TOOL` needs
   only X and Y of them (putting a tool back after a restart: Z can't home with a tool on).
   Z homes with the carriage empty only (a nozzle sits below the probe pin;
   [Main board firmware](#main-board-firmware)): `G28` before the first pick-up. With Z
   homed, a pick-up first lowers the bed to the new tool's floor when it is above it, and
   leaves it there; with Z unhomed nothing moves Z.
3. Hotends: no check. A tool may go in or come out hot, its heater on or off, as on
   OpenCreator and zMod (the owner's decision, 2026-12-17; the 2026-12-10 rule that every
   target be 0 is gone, and so are `allow_hot` and `cold_temp`: a config that still sets them
   stops at start-up). A change that fails once it has started turns every heater off.
4. The switches agree (`tool_number` is not -2), and the tool to pick is in its dock.
5. The dock positions are known: `dock_x` and `dock_y` (four values each) in the section,
   else `unit.cfg`'s `dock_x_t0`…`dock_y_t3` in `[gcode_macro _KILN_UNIT]` (`unit_macro`),
   which `ad5x-unit-cfg` imports from stock's `extruder.json`. `approach_x` (default 250,
   stock's lane in front of the docks) is at least 10 mm in front of every dock. The docks
   stay out of a `[creator5_toolchange]` section in `unit.cfg` on purpose: `unit.cfg` is the
   same file on every printer, and the section belongs to `creator5.cfg`.
6. `[manual_stepper gear_stepper]` and `[output_pin grip_motor_vref]` exist (`creator5.cfg`).
7. `[creator5_nozzle_floor]` exists (`creator5.cfg` has it).

Then `dry_run: True` (the default) writes the plan to the console, `klippy.log` and
`creator5_toolchange.last_plan`, and moves nothing. With `dry_run: False` the same plan runs.

**The plan** (from the toolhead position at the start):

1. `SAVE_GCODE_STATE`; a lift of `z_hop` (default 0) capped just below Z max, as the AD5X's IFS
   swap lifts.
2. Drop the mounted tool: its filament motion sensor off (`SET_FILAMENT_SENSOR ENABLE=0`), X
   to `approach_x`, Y to the dock's, in along X to the dock at `dock_speed`, check dock and
   grip switch both pressed, release, out to `approach_x`, check it reads docked.
3. Pick the new tool: X to `approach_x`, Y to the dock's, release (open), in along X to the
   dock, grip, check both switches pressed, out to `approach_x`, check it reads on the
   carriage; `ACTIVATE_EXTRUDER EXTRUDER=extruderN` and
   `SYNC_EXTRUDER_MOTION EXTRUDER=extruder MOTION_QUEUE=extruderN` (the one motor follows the
   tool's heater); its filament motion sensor on (`SET_FILAMENT_SENSOR ENABLE=1`).
4. Back from the docks' lane in one diagonal (never past `approach_x`), then `RESTORE_GCODE_STATE MOVE=1`
   (Z and the G-code state), then `SET_GCODE_OFFSET X Y Z MOVE=0` with the new tool's offset
   from the bowl ([Tool alignment](#tool-alignment)): zeros with the carriage empty or for a
   tool the bowl hasn't measured.

Grip and release use stock's values ([stock-klipper.md](stock-klipper.md), "The tool changer"):
grip at reference 0.25 with +0.07 mm at 0.25 mm/s; release at 0.35 with -0.1 mm at 0.5 mm/s
stopping on the endstop, then 0.05 after 1 s (here a `G4` in the sequence). The moves and
the switch states along the way are stock's, observed ([stock-klipper.md](stock-klipper.md),
"Tool docks"); opening the grip before going in to pick up is ours (the switches can't show
it). The checks sit where the switches settle: both pressed only at the dock, so the docked
or on-the-carriage check comes after the move out. A failed check or step stops the change: status `error`, the G-code
state restored without a move, nothing else moves.

**Shared with the AD5X.** Nothing as code. What a tool change could share with the AD5X's IFS
swap: the homed and printing checks (four lines each in `ifs.py`), the lift and the way back
(the IFS swap's `before_gcode`/`after_gcode` templates, with their state in `_IFS_STATE`),
park and purge (`_PURGE_BOX`, the brush), and heating around a change. The lift cap and the
Y, X, Z return order follow the IFS swap. The rest doesn't fit yet: the purge box and brush
are AD5X positions and the Creator 5 needs no purge between its four hotends; the swap
templates keep state other templates and plugins read; temperatures around a change aren't
handled yet; moving the checks out of `ifs.py` would change the AD5X's module without its
tests (`test_ifs.py` is not in this tree) and add a file to its image. They are the first
candidate for `klipper/common/extras/` (Layout, above).

**Bench pick-up** (2026-12-10, Creator 5 Pro, Kiln's main board firmware, X/Y open loop, the
bed about 32 mm below the head, cold): the module's pick-up steps run by hand as G-code. X/Y
homed, X 250, Y 55.666 (stock's dock 0), grip open (already at its endstop), in along X to 297
at 10 mm/s: dock and grip switch both pressed, grip endstop still triggered. Grip (stock's
values): the endstop opens, both switches pressed. Out to X 250: dock released, grip pressed,
T0 on the carriage. With the grip motor off (disabled, reference 0) the grip still holds the
tool: in to the dock, motor off, out again, the tool stayed on the carriage. So a Klipper
restart or a toolhead board reset doesn't drop a tool. Empty carriage: grip then release
moves off and back onto the endstop. Put back (the module's drop steps by hand): in along X to
297, both pressed; release, the grip endstop triggers, both still pressed; out to X 250: dock
pressed, grip released, T0 docked.

**Module run** (2026-12-10, same bench; the four extruders defined, hotend supply off, Kiln's
heater board firmware; `enable: True`, `homed_axes: xy`, `travel_speed: 50`, `dock_speed: 10`,
the docks from stock's `extruder.json`). Refused while X/Y weren't homed. The dry run of
`SELECT_TOOL T=0` from X 150, Y 130 listed the by-hand sequence above with stock's dock X
(297.394). Then for real, each from and back to X 150, Y 130, every check passing:
`SELECT_TOOL T=0` 17 s, `T=1` 30 s (T0 put back, T1 picked up), `T=2` 29 s, `T=3` 30 s,
`UNSELECT_TOOL` 18 s, all four docked at the end.

**Extruder motor** (same bench, no tool on the carriage, the toolhead board on stock's firmware,
its TMC2209 on the driver's own defaults as under stock): `FORCE_MOVE STEPPER=extruder` +5 mm
and -5 mm at 5 mm/s turned it both ways; the toolhead accelerometer's sample-to-sample RMS rose
from 39-48 mm/s^2 at rest to 282-1046 during the moves.

**Extrusion** (T3, the only tool with filament; picked up with `SELECT_TOOL T=3`, the four hotend
fans as `creator5.cfg`'s, the hotend supply on): `M109 S230`, then 10 mm at 2 mm/s, 10 mm at 3
mm/s and 1 mm back. T3's filament switch (PA2) stayed pressed; its motion sensor (PB12) changed
state once per 10 mm pushed (two edges for 20 mm). Plastic came out of T3's nozzle (seen by
the user): the direction (`dir_pin: eboard:PB15`) is right. The amount: `rotation_distance`
18.2 (with stock's `gear_ratio: 6.5:1`), measured on T3 at 230 C and 2 mm/s
(2026-12-10), a mark on the filament against a fixed point, `SET_EXTRUDER_ROTATION_DISTANCE`
between runs: stock's 19.15 pushed about 75 mm of 80; 17.95 about 83 of 80; 18.3 about 179 of
180 (mark at 200 mm, read to a millimeter). On 2026-12-14 the same 18.2 pushed about 96 mm for
50 (T3 at 245 C, 2 mm/s), after test prints whose layers 2 and up plowed: now 34.94. Likely the
extruder's TMC2209, not set up over UART, at its power-up 8 microsteps, where stock's firmware
may have left it at 16 until a power cycle (not confirmed: the driver's registers are unread).
One extruder motor drives every tool, so the value holds for all four. T3 cooled from 221 C to 47 C in 334 s with its hotend fan, then `UNSELECT_TOOL` put
it back.

**Filament sensors.** Each tool has a filament switch (`filament_t<n>`, filament present) and a
motion sensor (`motion_t<n>`, a wheel the filament turns). The motion sensors follow
`[extruder]`: Klipper compares a sensor's pulses with that extruder's stepper position, and the
one motor turns for whichever tool is on the carriage. So a docked tool's motion sensor sees the
motor turn with no filament moving and reads a runout: only the carriage's tool's sensor is
enabled (the plan's steps above; at start `creator5_toolchange` sets them once the heater board
has reported its switches, `sensor_delay` 3 s after ready). The switches watch each tool's own
filament and stay enabled. `pause_on_runout` stays False; each sensor's `runout_gcode` pauses a
print on the mounted tool's runout ([Print start and end](#print-start-and-end), untested on the printer).

Checked on our unit (2026-12-12, T3 the only tool with filament, the main board on Kiln's
firmware): at start every motion sensor off; `SELECT_TOOL T=3` turned `motion_t3` on only;
`M109 S230`, then 60 mm at 3 mm/s (past the 50 mm `detection_length`): `filament_t3` and
`motion_t3` read filament throughout, while T0-T2's sensors (off) read no filament from 50 mm on,
the runouts this avoids; 1 mm back, heater off, docked at 118 C; then every motion sensor off.

**Hotend PID, all four tools: `TOOLS_PID_CALIBRATE [TARGET=220] [TOOLS=0,1,2,3]`.** Per tool:
pick it up, check it is on the carriage, `PID_CALIBRATE`, heater off, put it back at once,
hot (the first version waited below 50 C, about 5.3 min a tool); on any failure every heater off and nothing more moves. Refused with `dry_run`
(a hotend is heated only on the carriage, never in its dock), during a print, with a target
above `max_temp` - 10, or when the change itself would be refused. The values go to Klipper's
pending `SAVE_CONFIG` items (and `creator5_toolchange.pid_results`); `SAVE_CONFIG` writes them
after `unit.cfg`'s stock values, so they win.

Bench, 2026-12-10, `extrude.cfg` on Kiln's heater board firmware, 220 C, X/Y homed: a script
(`/data/c5test/pidall.sh`) did the same steps by hand, then the command ran all four in 28 min
(about 1.3 min tuning and 5.3 min cooling per tool), each hotend heated with its own tool on
the carriage, all docked at the end:

| Tool | `TOOLS_PID_CALIBRATE` Kp / Ki / Kd | Script, an hour earlier | Stock's `unit.cfg` |
|---|---|---|---|
| T0 | 24.942 / 5.939 / 26.188 | 22.485 / 5.169 / 24.453 | 24.142 / 4.299 / 33.895 |
| T1 | 26.928 / 6.411 / 28.274 | 23.240 / 5.343 / 25.273 | 23.831 / 4.243 / 33.459 |
| T2 | 20.523 / 3.508 / 30.015 | 22.969 / 4.030 / 32.731 | 24.705 / 3.990 / 38.243 |
| T3 | 24.133 / 5.363 / 27.150 | 22.208 / 4.627 / 26.649 | 26.038 / 6.235 / 27.183 |

Run to run 5-15 %, as Klipper's relay tune goes; T2 the slowest each time. The first run's
results showed "no result": `PID_CALIBRATE` sets `pid_Kp` with a capital K and the lookup was
lowercase (fixed; the test's stand-in now sets them as Klipper does).

The script's first attempt stopped before any heating: "Motor steps too close" on the main
board during `G1 X150 Y130 F3000` right after `G28 X`/`G28 Y`, X about 37 mm, Y 32 mm
(`/data/c5test/klippy-steps-too-close-2.log`). The second time this fault was seen (the first:
open loop at 120 mm/s, X about 31 mm, `klippy-ol.log`); the glue refuses two steps under 4 us
apart ([stepglue.md](stepglue.md) section 2) where a 50 mm/s move steps about every 180 us, so
a step time is wrong, not the move. Open, with the stage C early timer
([mainboard-firmware.md](mainboard-firmware.md)).

**Before `enable: True` in a printer's config:** Z homed and the module's `z_hop` and
`homed_axes: xyz` tried; hot changes in a print ([Tool changes in a
print](#tool-changes-in-a-print), not yet run on the printer); the speeds raised toward stock's.

## Purge location

Stock stores no purge position: nothing in `extruder.json`, `general.json`, `print.json` or
`filament.json` names one, and its app loads and purges at about X 273-275, Y 246-255
([stock-klipper.md](stock-klipper.md)), behind the last dock. `[purge_box]`
(`klipper/creator5/extras/purge_box.py`) holds that spot, X 274 Y 250, plus an offset of up
to 10 mm each way:

- `TRASH_OFFSET X= Y=` (offset), `DX= DY=` (a step), `RESET=1` (the factory spot) saves
  the offset in `variables.cfg` (`trash_offset`, the AD5X's key and parameters); `MOVE=1`
  then moves the nozzle there. MOVE needs X and Y homed, goes out to X 250 (`clear_x`, in
  front of the docks) before any Y move, and leaves Z alone (no `z` set).
- `SAVE=0` keeps the offset for the session only (until a restart): the setup wizard's
  purge spot check jogs with it and saves once at the end.
- The Y range is 0 to 5 and X stays put (`offset_y`, `offset_x` in `creator5.cfg`): at
  the factory spot the head is already a few mm from T3 in its dock, so the spot only
  moves away from it; other X spots are not measured.
- Its status (`printer.purge_box`: `x`, `y`, `dx`, `dy`, the factory spot and the ranges)
  is for the screen and, later, the purge in a tool change. Nothing purges there yet: the
  tool change runs cold.
- HelixScreen: Settings > Printing > Purge Location (patch `creator5/helixscreen/0128`),
  on a printer with `purge_box`: the spot, the X and Y offsets (a keypad), 1 mm steps and
  Move There with X and Y homed, and Factory.

The AD5X keeps its own macros (`_PURGE_BOX_POS`, `TRASH_OFFSET`, `_TRASH_CHECK` in
`ad5x.cfg`), which its IFS swap, quick actions and setup wizard read; the module stays in
`klipper/creator5/` until the AD5X moves to it with a test on an AD5X (a file in
`klipper/common/extras/` would be in the AD5X's image unused, which `test_ad5x_identity.py`
refuses).

**Bench (2026-12-10, `purge.cfg`: `toolchange.cfg` with `[save_variables]` and
`[purge_box]`, carriage empty, bed well below the head):** `TRASH_OFFSET DX=2 DY=-3` saved
`{'x': 2.0, 'y': -3.0}`; X=11 refused; MOVE=1 refused before homing; after a Klipper
restart the offset was read back; after `G28 X Y` (home at X 0 Y 0) MOVE=1 went to
X 276 Y 247 in 6 s, `DX=-1 MOVE=1` to X 275, `RESET=1 MOVE=1` to X 274 Y 250 and saved
`{}`.

## Tool alignment

Stock's routine, its factory data and our unit's runs in full: [tool-alignment.md](tool-alignment.md).

The Creator 5 and the Pro have a bowl under the build plate whose rim trips the level board's PD0
when touched: stock's level board firmware reports PD0 as a virtual pin, its detector on the
bowl's LC sensor ([hardware.md](hardware.md), section 10). Kiln's level board firmware has no
PD0: it counts the same oscillator (TIM8, PA0), and with `freqcount_mcu: levelboard` the module
uses `creator5_rise_trigger` as the pin probe does, but either way: a touch from above raises
the frequency and a sideways push on the rim can lower it (−2.9 kHz with the pin's push, down
to −8 kHz by hand, 2026-12-12), so before every touch it takes the rest value with the motion
stopped and arms `trigger_analog` on the level board to stop when the value moves
`trigger_delta` (2000 Hz) from it either way (`trigger_direction: either`, the bowl's default:
the board subtracts the rest value and compares the absolute value). At rest the bowl reads
about 1 391 450 to 1 392 500 Hz, noise about 80 Hz. Without `freqcount_mcu` it uses `pin` (PD0, stock's
firmware). `creator5_tool_align` measures the bowl's center as the probe pin and each
nozzle see it, with Klipper's probing moves and that trigger as the endstop (every kinematic
stepper attached); the differences are the tool offsets and the probe's X/Y offset.

**Calibrating** (the level board in the config and woken, `enable: True`):

1. Clean every nozzle: heat it out of its dock (in hand, or on the carriage), wipe the filament
   off the tip, let it cool. Filament on a tip touches the floor first and reads the rim wider:
   on our unit T0 with ooze read 7.42 mm against the pin's 7.08, T2 with a thin film 7.19.
2. Take the build plate off (it covers the bowl) and home with the carriage empty: Z homes on
   the bare bed.
3. `TOOL_ALIGN_MEASURE TARGET=PROBE` with the carriage empty, then `SELECT_TOOL T=n` and
   `TOOL_ALIGN_MEASURE TARGET=Tn` for each tool, cold.
4. `TOOL_ALIGN_RESULTS`: each nozzle's X/Y/Z offset from T0 (positive X: that nozzle sees the
   bowl further in X), and the pin's `x_offset`/`y_offset` (T0's center minus the pin's).
   `TOOL_ALIGN_SAVE` saves each measured tool's one offset, X, Y and Z ([Main board
   firmware](#main-board-firmware), "One offset per tool"), replacing what any earlier calibration set: T0 at X/Y 0 with its height from the
   pin's measurement, the others against it. A paper test afterward replaces a tool's height,
   printed cylinders its X/Y. The pin's own offset is kept as `tool_align_probe`.
5. Put the plate back on and home Z again before printing (the results say so too).

`KILN_ALIGN_BOWL [TOOLS=0,1,2,3]` (print.cfg) runs steps 2 to 4 in one go. It docks a tool on
the carriage, homes Z on the bare bed, then measures the pin, then T0 (always: the offsets are
T0's) and each tool in `TOOLS=`, then runs `TOOL_ALIGN_RESULTS` and `TOOL_ALIGN_SAVE`. It refuses
while a nozzle heats, and waits for every nozzle to cool below 50 °C (`variable_max_temp`). The
setup wizard's tool offsets step runs it as its bed sensor way ([setup-wizard.md](../setup-wizard.md)),
with an offer to heat each nozzle for cleaning first (`_KILN_NOZZLE_CLEAN_HEAT`) and
`_KILN_BOWL_DONE` after (plate back on, Z homed again on it).

**The build plate check.** Before the pin's bowl measurement, the pin itself (Klipper's probe)
probes straight down over the bowl's center from `safe_z` to `plate_check_z` (−0.6). Z homes
on whatever is on the bed. With the plate off, the bed's cutout is open there and the pin meets
nothing; with it on, the pin triggers on the plate at about Z 0, and the measurement stops
("is the build plate still on?") with the pin pressed only by its trigger travel. A nozzle
(`TARGET=Tn`) is measured only after the pin has passed the check since the last restart or
`TOOL_ALIGN_CLEAR`: with the plate on, a nozzle would meet it about 3 mm above where its search
stops.

**One measurement:** the toolhead travels at its height (raised to `safe_z` first if lower),
lowers to `safe_z` over the nominal center, and opens the floor's bowl zone (below). There: a Z
touch down; at `wall_z` above it the rim touched at `points` angles, each backing off by `retract`;
a least-squares circle; `passes` circles, each from the last center; a final Z touch at the
center; back up to `safe_z`. `TOOL_ALIGN_QUERY` reads the contact (on the rise trigger: the
frequency now, and open or closed against the last armed thresholds).

**Checks.** Refused before anything moves unless `enable: True`; X, Y and Z homed; the carriage
holding what is measured (`PROBE`: all four tools docked; `Tn`: Tn on the carriage, the others
docked); `creator5_nozzle_floor` loaded; the contact open. Before every touch the contact must
read open (on the rise trigger: a rest value within half `trigger_delta` of the one before
it, either way, else "still reads pressed"), and a touch must travel 0.01 mm before it closes (Klipper's own "triggered prior to
movement" check is off: it needs every attached stepper to move, and a touch moves Z or X/Y). A
circle off by more than `max_residual` (0.1 mm) after one dropped contact, a radius off
`rim_radius` by more than `rim_tolerance`, or a nozzle's radius off the pin's of the same session
by more than `nozzle_tolerance` (0.1 mm: "clean the nozzle tip") stops the measurement, and the
toolhead lifts back to `safe_z` before the zone closes.

**Keeping the bowl safe.** It is a flexure on an LC sensor, and a contact that never closed would
let a touch push it as far as the search goes. The searches are short: a Z touch stops at
`bowl_min_z` (pin) or `nozzle_z_min` (nozzles: they hang about 3 mm below the pin, so a miss
would otherwise reach the bed); a rim touch after the first pass, from the fitted center, goes
only 0.6 mm past `rim_radius`. With the start points set to the measured centers (the bench's
`bowl_x`/`bowl_y`/`probe_bowl_x`/`probe_bowl_y`, `search_radius` 8, `bowl_min_z` -2.5,
`nozzle_z_min` 0.8) a contact that never closes pushes the bowl less than 1 mm.

**The bowl zone** (`creator5_nozzle_floor.bowl_zone()`): the bowl sits in a cutout below the
bed's surface, under the nozzle floor and `position_min`. While a measurement runs, moves that
start and end within `search_radius` + 1 mm of the nominal center skip the floor and may go to
`bowl_min_z`; everywhere else the floor and `position_min` stay.

**Checked on our unit** (2026-12-11, plate off, cold, 8 contacts, 2 passes): the pin's center
repeated within 0.015 mm over 6 runs, T1's within 0.016 mm over three pickups (Kiln's pickup
seats a tool the same way each time, not where stock's did: the offsets differ from stock's
factory ones); results in [tool-alignment.md](tool-alignment.md). The saved offsets are
applied after every tool change (`SET_GCODE_OFFSET`, step 4 of the tool change): X and Y
from the tool's center against T0's, Z as the tool's drop below the pin, so G-code Z 0 is
where that nozzle meets the plate. `TOOL_ALIGN_SAVE` stores T0's drop as the third value of
`tool_align_probe`. **Paper check** (2026-12-12, T3 cold, plate on, bed center): the paper
dragged at Z 3.05 against T3's bowl drop of 2.995, so the pin's trigger travel is within a
paper's thickness.

## Print start and end

`klipper/creator5/print.cfg` (included by `creator5.cfg`), with the shared modules
`kiln_tools` and `kiln_print_start`: print start and end, cancel, pause park, `M600`, runout
and clog pause, load and unload. **Draft, mostly untested on the printer:** run against
stand-in printers (`tools/test_kiln_tools.py`, `tools/test_creator5_print_macros.py`); a
four-color print with tool changes ran on the bench printer (below).

**Needs the tool change on.** `PRINT_START`, `PRINT_END`'s dock and `LOAD_FILAMENT` /
`UNLOAD_FILAMENT` use `SELECT_TOOL` / `UNSELECT_TOOL`. `toolchanger.cfg` is still not included
and `[creator5_toolchange]` is still `enable: False`, `dry_run: True`: this branch leaves them
as they were. Until the owner includes it and sets `enable: True`, `dry_run: False`,
`PRINT_START` stops at once with a message naming the option, before anything heats or moves.

### Hotend temperatures: `kiln_tools`

The multi-tool temperatures are Kiln's shared `[kiln_tools]`
(`klipper/common/extras/kiln_tools.py`, [layers.md](../layers.md#capabilities)), which any
printer with more than one hotend can load. The Creator 5's `print.cfg` names its four hotends;
which tool is on the carriage comes from `creator5_toolchange`'s `toolchanger` object (the
dock and grip switches), and two properties come from the device description
(`device.toml`, `"tool.multi"`):

- `idle_heating = true`: a docked tool may heat, as on OpenCreator and zMod (the owner's
  decision, 2026-12-17; before that a docked nozzle was never heated). A printer without it
  keeps a tool's temperature for its pick-up but heats only the tool in use.
- `max_heating = 2`: at most two hotends heating up at once (below).

`M104`, `M109` and `SET_HEATER_TEMPERATURE` (hotends only; the bed and chamber go straight
through) are the shared `kiln-tools.cfg`'s macros over `KILN_TOOL_TEMP`, which keeps each
tool's temperature for a tool change in a print:

- `KILN_TOOL_TEMP [T=n|HEATER=extruderN] S= [WAIT=1] [STORE=1] [RESET=1] [IDLE=1]`. Without
  T, the tool on the carriage; with the carriage empty, Klipper's active extruder, as stock
  Klipper's `M104` (T0 after a start, else the last tool picked up; `S=0` turns only it off). Sets the target and keeps `S` as the tool's temperature (`tool_temps`).
  OrcaSlicer's `M104 T<n>` for a docked tool heats it in its dock. `WAIT=1` waits as `M109`
  does; it ends on a cancel. `STORE=1` keeps the temperature only; `IDLE=1` sets the tool's
  idle temperature (below).
- `KILN_REQUIRE_TOOL T=n|-1`: fails, naming what each switch reads (the changer's
  `explain()`), unless that tool is on the carriage and the others docked (or all docked).
  Used after each pick-up and drop.
- The status `printer.kiln_tools`: `count`, `hotends`, `mounted` (0-3, -1 all docked, -2 the
  switches disagree: the changer's `mounted()`), `tool_temps`, `idle_temps`, `idle_heating`,
  `max_heating`, `heat_queue` (`[[tool, target], ...]`, below).
- `[kiln_print_start]`: `_PRINT_START_HEAT` and `_PRINT_START_SLEEP` (the AD5X's names), a
  cancellable heater wait and a cancellable sleep with an M117 countdown, and
  `printer.kiln_print_start.cancel` (a cancel arrived while a command waited).

**At most two hotends heating up at once.** The four hotends share the 24 V supply (150 W; the
bed is on mains), and OpenCreator, which heats at most two at once, found that more heating up
at full power browns it out and resets the printer. A hotend counts as heating up while its
target is set and it is more than `heat_margin` (10 C) below it. A target raised while
`max_heating` (2; 0 = no limit) hotends are heating up waits in `heat_queue`, with a console
line, and is set, in order, once one of them gets within `heat_margin` (checked every second).
A tool asked again for the same temperature keeps its place. Lowering or clearing a target
applies at once, and drops the tool from the queue. `WAIT=1` waits for the tool's turn, then
for its temperature. `TURN_OFF_HEATERS` (wrapped: cancel, `PRINT_END`, errors, the idle
timeout), `S=0` with the carriage empty and `RESET=1` empty the queue. Klipper's own
`SET_HEATER_TEMPERATURE` for a hotend goes through `KILN_TOOL_TEMP`, so through the queue.
`[kiln_tools]` options `max_heating`, `idle_heating` and `heat_margin` override the device
description.

Klipper's `[idle_timeout]` (600 s) turns every heater off when the printer sits idle, docked
tools included.

#### Pressure advance per tool

The four tools share the carriage's one extruder motor, but each nozzle and filament wants its own
pressure advance. `[kiln_tools]` keeps one per tool (and its smooth time): `SET_PRESSURE_ADVANCE`
and `M900 K<value>` set the tool in use's, or `T=<n>` / `EXTRUDER=extruder<n>`'s (kept for its
pick-up); every pick-up (`ACTIVATE_EXTRUDER`) puts the new tool's on the motor. Starting values:
`pressure_advance` / `pressure_advance_smooth_time` in `[kiln_tools]` (`print.cfg`), one value or
one per tool, else `[extruder]`'s. `printer.kiln_tools.pressure_advance` lists them.

### OrcaSlicer

Machine start G-code (one line):

```
PRINT_START BED=[bed_temperature_initial_layer_single] TOOL=[initial_tool] EXTRUDER=[nozzle_temperature_initial_layer] T0_TEMP={is_extruder_used[0] ? nozzle_temperature_initial_layer[0] : 0} T1_TEMP={is_extruder_used[1] ? nozzle_temperature_initial_layer[1] : 0} T2_TEMP={is_extruder_used[2] ? nozzle_temperature_initial_layer[2] : 0} T3_TEMP={is_extruder_used[3] ? nozzle_temperature_initial_layer[3] : 0} CHAMBER=[chamber_temperature]
```

Machine end G-code: `PRINT_END`. Leave the slicer's own `M104`/`M109`/`M190` before
`PRINT_START` out ("Machine start G-code" handles temperatures: Orca's option to emit them
off). The `is_extruder_used` and `chamber_temperature` placeholders are to be checked against
the Orca version in use; a file without them still prints with `TOOL` and `EXTRUDER`.

Parameters: `BED` (default 60), `TOOL` 0-3 (default the tool on the carriage, else 0),
`EXTRUDER` (default its `T<n>_TEMP`, else 220; within `min_extrude_temp` .. `max_temp` - 10),
`T0_TEMP`..`T3_TEMP` (0 = unused; kept for the tool's pick-up), `CHAMBER`
(heated only when the config has `[heater_generic chamber_heater]`; none yet, so a console line),
`CHAMBER_WAIT=1`, `LEVEL=1|0` (new mesh / the saved `default`), `ADAPTIVE=1|0`, `SOAK=<s>`,
`BRIM=<mm>`, `PURGE=<mm>` (0-100). The macro's variables hold the defaults (`mesh_every_print`,
`adaptive_mesh`, `soak_per_degree` 3 s/C up to `soak_max` 600 s, `travel_z` 10, `purge` 0).

No purge by default: each tool keeps its own filament, so there is no color to flush, and the
prime line primes the nozzle. `PURGE=<mm>` purges at the purge spot first, for old plastic after a
long idle. Bench, 2026-12-14 (T3, PETG, 245 C): a purge strand at the spot doesn't reliably
break off before the move to the prime line, whatever the purge, pumping, cooling or shaking
tried; the spot has no wiper yet, and purging by default waits for one.

### `PRINT_START`, step by step

Checked before anything heats or moves (each an error that names the fix): the parameters;
the tool change loaded, enabled and not a dry run; dock and grip switches agree; a tool on the
carriage with Z unhomed (`TOOL_RECOVER` first); the first tool has a measured nozzle height
(`creator5_nozzle_floor`); its filament switch reads filament; `LEVEL=0` has a saved mesh.
Temperatures for other tools are kept for their changes ([Tool changes in a print](#tool-changes-in-a-print)).

1. Reset: pause cleared, motion limits, absolute, fan off, mesh cleared, G-code offset 0;
   every hotend off; the per-tool temperatures stored.
2. The bed heater on (no wait yet); the chamber heater if there is one.
3. A tool left on the carriage: bed down to `travel_z`, `G28 X Y` if needed, `UNSELECT_TOOL`,
   check the carriage is empty.
4. `G28 X Y` with the carriage empty, only when X or Y isn't homed (a printer still homed from
   before keeps its X/Y). Z homes once, in step 6.
5. Wait for the bed; heat soak.
6. `G28 Z` on the hot bed (on the pin, `safe_z_home` ends 10 mm under it), then `BED_MESH_CALIBRATE` (adaptive) or the saved mesh; the bed
   down to `travel_z`.
7. `SELECT_TOOL T=<tool>` cold (every target 0); check it is on the carriage. The pick-up sets
   the tool's G-code offset.
8. Over the plate, 3 mm (`_PRIME_LINE`'s `park_z`) above where the prime line will start
   (`_PRIME_LINE PARK=1`), heat the tool there and wait; the bed (and chamber with
   `CHAMBER_WAIT=1`) again. What oozes while it heats drops on the plate, and the prime line
   runs over it. With `PURGE=<mm>`, when the prime line is off, or when the objects leave it no
   room: at the purge spot (`TRASH_OFFSET MOVE=1`), off the plate, instead.
9. With `PURGE=<mm>`, purge that much at 2.5 mm/s, then the part fan at full for 4 s
   (`purge_cool`) so what was purged firms up and breaks off at the spot, fan off. Retract
   2 mm (the prime line puts it back). From the purge spot, out to X 250 (`clear_x`) before any
   Y move and on to the prime line at 200 mm/s (`leave_speed`, `_PRIME_LINE`'s
   `travel_speed`): a fast move snaps a thin strand instead of pulling it along.
10. The prime line (the AD5X's `_PRIME_LINE`, inside the 250 x 250 plate, clear of the objects
    and the brim), then `_PRINT_START_END` (the AD5X's). Unlike the AD5X's, it goes on the side
    of the objects nearest the purge spot, starting at the end nearest it, so the nozzle coming
    from the purge doesn't trail filament (PETG strings) across the plate. A side needs room for
    half the line's length. Without object labels it runs along the plate's edge nearest the
    purge spot (the back edge, from the right corner).

A cancel during the start (Mainsail/Fluidd/screen) ends the current wait and the next step
check stops the start. Head travel is 600 mm/s (`limited_corexy` caps diagonals per motor), Z 10
mm/s, within `[printer]`'s caps; into and out of a dock at the tool change's `dock_speed`.

### `PRINT_END`, `CANCEL_PRINT`

`PRINT_END`: heaters and fan off, 2 mm retract, the bed down `lift` mm (10, as stock Klipper's
`END_PRINT` example; capped at Z's travel, so 250 drops it to the bottom),
`UNSELECT_TOOL` (the tool goes back hot with its heater off), check the carriage is empty,
the empty carriage to the back-left corner, away from the door and the docks (`park`, at `park_x`/`park_y`, 10/250), motors off, idle timeout restored.
`CANCEL_PRINT` (moved here from `creator5.cfg`): heaters and fan off, Klipper's cancel, the bed
down `PRINT_END`'s `lift`, then as `PRINT_END` the tool docked and the carriage to the back-left corner. With Z not
homed or the switches disagreeing, the tool stays (`TOOL_RECOVER`).

### Pause, resume, `M600`

`PAUSE` / `RESUME` keep the AD5X's names (`_KILN_PAUSE`, `_KILN_RESUME`,
`_KILN_PAUSE_PARK`). On a pause in a print with a tool on and the axes homed: retract 1 mm,
the bed down 5 mm, the head to the purge spot (needed to load filament there); otherwise as
Klipper's pause: the tool stays hot and Klipper's idle timeout (the config's 600 s) applies,
after which heaters and motors go off and the print can't resume (`idle_timeout` raises it).
`standby_temp` (0 = keep the temperature) after `standby_wait` minutes sets the tool's standby
temperature. `RESUME`: the saved tool must be on the carriage (no filament check, as Klipper, zMod and
OpenCreator);
that tool only is reheated (the higher of its current and paused target) and waited for, the
tool purges at the purge spot as OpenCreator's resume does: the retract put back plus `purge` mm (20, at
`purge_speed`), the `retract` pulled back, the part fan at full for `purge_cool` s (3) so the strand breaks
off there, then the print's fan speed and the nozzle wiper if one is set up and not lower than the print (`purge: 0`: no purge). Then out
along X to X 250 at the park height, over the print, the retract put back there, and Klipper's resume lowers
Z onto it. `M600` is `PAUSE` with a console line (`variable_unload: True` unloads too).

### Runout and clog

Each `filament_t<n>` and `motion_t<n>` has `runout_gcode: _KILN_RUNOUT TOOL=<n> SENSOR=<name>`
(still `pause_on_runout: False`: Klipper runs it only while printing). A runout on the mounted
tool's switch doesn't pause: the filament can't be pulled back past the toolhead, so the print goes
on with what is left in the tube (`use_tail`; False pauses at the switch). The mounted tool's wheel
stopping pauses (`clog_pause`): "ran out" when its switch is empty (the end went through), a clog
or tangle otherwise; not during a tool change. A docked tool's sensors give a console line only.
At each pick-up the new tool's motion sensor starts fresh (filament present, its runout distance
counted from there), so a tool picked up with an empty switch prints its tail and pauses when it
stops moving. `PRINT_START` checks the switch of every tool the file uses.

### Load, unload and purge

`LOAD_FILAMENT T=0,2 [TEMP=]`, `UNLOAD_FILAMENT T=1 [TEMP=]`, `PURGE_FILAMENT T=1 [TEMP=]
[MM=]`. Refused during a print; during a
pause only for the paused tool, which stays on. Idle: the tool is picked up (cold, bed down,
homing as needed), moved to the purge spot, heated, then 60 mm in at 5 mm/s and 20 mm purged,
or 5 mm pushed and 60 mm out at 10 mm/s, or `MM` (default 20, 1-100) purged and 2 mm back;
heater off after. With several tools named, the next one heats in its dock alongside the one
being loaded (at most two hotends heating up at once, `[kiln_tools]`'s queue), so it is hot
when its turn comes. The lengths are guesses to measure on the printer (`_KILN_FILAMENT`
variables). After an unload the filament is only out of the tool's drive gears (the carriage's
extruder motor is the only filament motor): a console line and a screen dialog tell the owner to
pull it out of the tube by hand. Without a wiper set up (`NOZZLE_WIPER_SETUP`), a purged strand
is pulled off by hand.

**Materials.** `[kiln_materials]` (print.cfg, `klipper/common/extras/kiln_materials.py`) keeps
each tool's material as the AD5X keeps its IFS slots', with the same helpers: `KILN_SET_MATERIAL
T=<n> TYPE= COLOR= TEMP= SPOOL_ID= VENDOR= NAME= FILAMENT_ID= BED_TEMP=` (absent keeps, empty
clears, a new type clears the spool's details; `BED_TEMP` up to the bed's `max_temp`, 120),
`KILN_MATERIALS`, `printer.kiln_materials`, saved as `kiln_materials` in variables.cfg. Load,
unload and purge heat a tool to the print's temperature, else its material's (`TEMP=`, else
the type's: PLA 220, PETG 250, ...; `temp_<type>` options change them), else 220. The wizard's
filament step sets the types. A plugin that manages the filament turns it off (`enable: False`
in its plugin.cfg) and replaces the load macros (`docs/plugin-api.md`, "A plugin that manages
the filament").

**Filament inserted.** Each `filament_t<n>` also has `insert_gcode: _KILN_FILAMENT_INSERTED
TOOL=<n>` (Klipper runs it only when no print is running). It shows a dialog on the screen
(Klipper's `action:prompt`, as `TOOL_RECOVER`'s): *Load and purge* (`LOAD_FILAMENT`), *Purge
only* (`PURGE_FILAMENT`, for filament already in the nozzle) or *Not now*. Nothing moves or
heats until a button is pressed. During a pause only for the paused print's tool; another
tool's insert is a console line.

### Tool changes in a print

`T0`-`T3` (`toolchanger.cfg`) run `_KILN_TOOL_CHANGE T=<n>` (`print.cfg`). With every hotend
off (a cold test, outside a print) that is `SELECT_TOOL` alone, as before; the tool already on
does nothing. With a hotend heated, as in a print:

1. The G-code state saved; the part fan's speed noted (after an `M400`, so a file's `M106`
   just before the `T<n>` counts) and the fan off; the bed down to `travel_z` (10, the pin's frame;
   never up); the head out along X to the docks' lane (`purge_box`'s `clear_x`).
2. The leaving tool's hotend down to its idle temperature (below), or off without one; its
   print temperature stays kept (`KILN_TOOL_TEMP`'s), so a later change back heats it again.
   The docked tools keep their targets (a preheat, the slicer's standby temperatures).
3. `SELECT_TOOL T=<n>` (dropped, picked up, the new tool's G-code offset set), then
   `KILN_REQUIRE_TOOL`. Steps 4-6 are `_KILN_TOOL_CHANGE_HEAT`, which reads the new tool's
   temperature after the pick-up: preheated in its dock (below) to within `hot_margin` (10 C)
   of its temperature, the rest is heated where it is and the head goes straight back (step
   7), without the purge spot or the retract.
4. At the purge spot (`TRASH_OFFSET MOVE=1`), the new tool heated, from its idle temperature
   or from cold, to its kept temperature
   (`PRINT_START`'s `T<n>_TEMP`, or the file's `M104 T<n>`), else the leaving tool's, and
   waited for; a cancel ends the wait.
5. `retract` mm (2) back and the part fan at full for `purge_cool` s (4), so what oozed while
   heating breaks off at the spot. No purge by default (`purge` 0, as `PRINT_START`): each
   tool keeps its own filament, so there is no color to flush, and no prime tower is needed
   (the test cylinder below printed clean colors without one being needed); `purge` mm at
   `purge_speed` (150 mm/min) pushes out that much first.
6. Out along X to `clear_x`.
7. Back to where the print was in G-code coordinates (the new
   tool's offset applies): X/Y at the lowered bed, then Z, the retract pushed back. Then the
   G-code state as it was (absolute or relative, speed) with the new tool's offset, and the
   part fan's speed.

**Idle temperatures.** Right after homing, `PRINT_START` heats every tool the file uses to an
idle temperature in its dock (`KILN_TOOL_TEMP T=<n> S=<C> IDLE=1`), so they heat while the bed
heats and the mesh runs, at most two at once (above); the first tool goes from there to its
print temperature at the purge spot, and back to it at its drop. The idle temperature: `IDLE=` (all tools) or `T<n>_IDLE=` in the
file, else `PRINT_START`'s `idle_temp` (170 C), never closer than `idle_below` (40 C) to the
tool's print temperature; `IDLE=0` for none (docked tools stay cold unless the file heats
them). There is no upper limit (the 180 C `idle_max` is gone). `PRINT_END` and
`CANCEL_PRINT` turn them off with every other heater and forget them (`KILN_TOOL_TEMP
RESET=1`). On the bench printer without idle temperatures each change took 60-69 s, about 40 s
of it heating the new tool from cold to 240 C.

**Preheat in the dock.** A docked tool given a temperature (the file's `M104 T<n> S<C>` before
its change, OrcaSlicer's preheat, or the screen) heats to it in its dock, whose nozzle holder
stops the ooze, so the change finds it hot and skips the purge spot. Kiln doesn't time it out
or turn it back down; the slicer's `M104` does (`S0`, or its standby temperature). Not yet tried
on the printer.

**Heat for cleaning.** Take a tool out of its dock and set its temperature on the screen (tap
the nozzle temperature, pick the tool in the temperature graph's tool row, then a preset or a
temperature): it heats in your hand. Nothing turns it off when it goes back in its dock; set
it to 0 when done. (Before 2026-12-17 this was `KILN_TOOL_TEMP CLEAN=1`, at most 260 C for
10 min and off when docked; `CLEAN=` and `STRICT=` are now ignored.)
The variables are `_KILN_TOOL_CHANGE`'s (`purge`, `purge_speed`, `retract`, `purge_cool`,
`travel_z`, `leave_speed`). Checked against the stand-in printer
(`tools/test_creator5_print_macros.py`: the order, the targets,
the way back, relative G-code, the leaving tool's temperature as the fallback, a cancel, the
idle temperatures). On the bench printer (2026-12-15, by hand, cold bed): T0
to T1 and back, T0 and T1 at 240 C, without idle temperatures: 69 s and 60 s, the head back at
the same G-code position with the new tool's offset, the part fan back at its speed. Then a
print with idle temperatures (170 C) and the bed at 85/75 C: a hollow cylinder, PETG in all four
tools at 240 C, the tool changed every 5 layers, 7 changes over 40 layers. Each change took
17-19 s for the drop and pick-up and about 45 s in all, the docked tools held at 170 C, no
motor fallback; the colors lined up and the owner judged the prime tower the file also had
unnecessary.

### Testing on the printer

Each step on its own, watching the console; power switch at hand. Order: nothing heats, then
the bed only, then one tool.

1. **No tool change (as shipped):** start Klipper, check no heater has a target. `PRINT_START
   BED=0 TOOL=0` must stop with "the tool change is off" and nothing moving.
2. **Heater rule, nothing heats:** with every tool docked, `M104 S200` (no tool named) must
   fail ("no tool in use"). `printer.kiln_tools` must show the four hotends, `idle_heating`
   true and `max_heating` 2 (from `device.json`). Check every target is still 0.
3. **Checks:** include `toolchanger.cfg`, `enable: True`, `dry_run: False`. Then `PRINT_START
   BED=0 TOOL=2` with no filament in T2 must stop on the filament switch; with a tool on and Z
   unhomed it must name `TOOL_RECOVER`; `TOOL=5` and `EXTRUDER=400` must fail. Nothing moves.
4. **Dry start, no heat:** a test file with `PRINT_START BED=0 TOOL=<n> EXTRUDER=170 LEVEL=0`
   then `PRINT_END`, with a `default` mesh saved. Cancel as soon as the status reads "Heating to
   print temperature" (the hotend's target goes on there). Watch: the bed goes down before any
   X/Y move, `G28` with the carriage empty, the pick-up, the move to the purge spot out along X
   first; after the cancel every target is 0 and the tool stays on the carriage.
5. **Bed and mesh:** same with `BED=60 LEVEL=1` and the cancel at the purge spot: bed heat,
   soak countdown, `G28 Z` and the mesh with the carriage empty.
6. **One tool hot:** a small single-tool print, standing by: the heater comes on only after the
   pick-up, at the purge spot; purge, prime line, first layer height, `PRINT_END` docks hot with
   the heater off.
7. **Pause/resume/`M600`:** pause mid-print, check the park, resume; then pull the filament on
   the printing tool (runout pause) and on a docked one (console line only).
8. **Load/unload:** `UNLOAD_FILAMENT T=<n>` then `LOAD_FILAMENT T=<n>` from idle; measure the
   lengths and set the `_KILN_FILAMENT` variables.

## Deliberately not copied

- **Flashforge's proprietary or unlicensed host modules**: `stepper_resonance_tester`,
  `e_stop`, `hd_home`, `tmc_home*` (no license header). Read for behavior only.
- **Stock's `mclib.py`** (GigaDevice, GPLv3): license-compatible, but we wrote our own for
  the differences above. It was read for the units of each parameter.
- **OpenCreator's Kalico**: not its motor control (`c5_mclib.c`), not
  `creator5_toolchanger.py`, `stepper_resonance_tester.py`, `e_stop.py`, and none of its core
  changes (the removed "Timer too close" shutdown; `e_stop.py`'s `rase=False`, which returns
  9999 instead of raising "Probe triggered prior to movement"; the tool changer wired into
  `gcode_move`). Its repository has no license, so Kiln takes facts from it, not code
  ([opencreator-and-kiln-os.md](opencreator-and-kiln-os.md)).
- **Stock's widened limits**: `min_temp: -200`, `min_extrude_temp: -200`, the runaway checks
  at 4000 s, the hotends' 24 V left on after a shutdown.
- **Stall-only Z homing** (`safe_z_home pin: PJ11`).
- **`ff_eddy`**: a GPL module, but it drives Flashforge's own probe commands on the boards'
  stock firmware; the probe gets mapped on mainline instead (open questions).

## Main board firmware

`creator5.cfg` is written for Kiln's main board firmware (`mainboard-stageb.bin`,
[stepglue.md](stepglue.md)), decided on 2026-12-11. X, Y and Z are `creator5_motor` channels
0-2, open loop at the currents the bench ran. Flashforge's main board firmware doesn't take this
config; there is no config for it any more (`creator5_mclib` stays in `extras/`, unused).

**Z.** Z homes on the toolhead's probe pin, Z 0 where it triggers (stock's probe `z_offset` is
0 too). `[safe_z_home]` in `probe-common.cfg` lowers the bed 10 mm, homes X and Y if needed, puts
the pin over the bed at stock's spot (nozzle X130 Y130, pin X117 Y126), raises the bed until the
pin triggers (5 mm/s, then 1 mm/s), and lowers it 10 mm.

**Only with the carriage empty.** A tool's nozzle always sits below the probe pin (the owner,
2026-12-11), so with a tool on the carriage the nozzle would strike the plate before the pin
triggers. Wrappers in `probe-common.cfg` stop `G28 Z` (and `G28`), `PROBE`, `PROBE_ACCURACY`,
`PROBE_CALIBRATE` and `BED_MESH_CALIBRATE` before anything moves while a grip switch shows a
tool on the carriage. The four tools are fixed, so each must read either in its dock or on the
carriage: a tool reading neither or both stops them too. That covers the first second after a
restart, when Klipper shows every switch released until the heater board's first switch report.
Checked on the unit (2026-12-11): `G28` at Ready refused, 2 s later it homed; with T0 picked up,
all six commands refused with the bed still at Z 60 (and, with the rule above, `G28` sent at
Ready refused: "T0 reads neither in its dock nor on the carriage").

**The floor with a tool on.** A tool's nozzle meets the plate at a positive Z of the pin's frame:
its drop below the pin. `[creator5_nozzle_floor]` (in `creator5.cfg`) refuses, before anything
moves, any move ending below that drop while a grip switch shows the tool on the carriage and
Z is homed ("Move out of range", the floor in the message). The drop is the Z of the tool's one
saved offset (below); with none saved, the older values (Kiln's bowl alignment or stock's
`unit.cfg`, nozzle Z at the bowl minus the pin's, 2.84 to 3.05 mm on the tested unit); or
5 mm for a tool without one. Every height must lie between 2 and
5 mm. `nozzle_drop` sets them in the config; `NOZZLE_FLOOR`
reports them. A tool change that picks a tool up with the bed above its floor lowers the bed
to the floor first and leaves it there. With the carriage empty Z keeps its limits, -2 to
262: the pin is the lowest point then. Checked on the unit (2026-12-11, cold, every drop 5 mm
by default): with T0 on, `G1 Z4` refused before moving and Z 6 allowed; T1 picked up with the
bed at Z 3 lowered it to Z 5 first. The same drops set each tool's Z offset after a
tool change ([Tool alignment](#tool-alignment)).

**One offset per tool.** Each tool has one saved offset, `[x, y, z]` in the save variable
`tool_offset_t<n>`: Z is its nozzle height, the Z where its nozzle meets the plate (its drop
below the pin, the floor above); X and Y are its offset from T0 (+X moves that tool's printed
lines toward +X). Every pick-up sets the G-code offset to it, so it holds across prints and
restarts (`PRINT_START` clears the offset, the pick-up brings it back). Whatever measured it
last set it, whole; nothing is kept on top:

- the bowl (`TOOL_ALIGN_SAVE`, `KILN_ALIGN_BOWL`): X, Y and Z of every tool measured;
- the paper test (`KILN_Z_OFFSET_CALIBRATE`, below): that tool's Z;
- the printed cylinders (`KILN_ALIGN_RESULT APPLY=1`): X/Y, the offset plus the error measured;
- `KILN_Z_OFFSET` and `KILN_XY_OFFSET` from the console.

The ranges: Z 2 to 5 mm (`min_drop`, `max_drop` in `[creator5_nozzle_floor]`: the nozzle hangs
about 3 mm below the pin), X/Y within 3 mm of T0 (`xy_offset_max`). A value out of range is
refused and nothing saved. Before a tool's value is saved (an older Kiln), it is read from the
older layout, the bowl's values plus the paper test's Z correction (`tool_z_offset_t<n>`) and
the cylinders' X/Y correction (`tool_xy_offset_t<n>`) on top; the next save writes it whole.

| Command | Does |
|---|---|
| `KILN_Z_OFFSET` | Each tool's nozzle height and where it came from |
| `KILN_Z_OFFSET [T=<n>] SET=<mm>` | Saves tool n's height (default: the tool on the carriage); for the tool on the carriage the live offset follows (`SET_GCODE_OFFSET Z_ADJUST=`, `MOVE=0`: from the next move) |
| `KILN_Z_OFFSET [T=<n>] ADJUST=<mm>` | The same, by a step (+ raises the nozzle off the plate) |
| `KILN_Z_OFFSET SAVE=1` | Saves the tool on the carriage's live Z offset (its height plus a babystep made during a print, the screen's Z adjust) as its height, on request only. A Z adjust belongs to its print: `PRINT_END`'s dock drops it, nothing saves it by itself |
| `KILN_Z_OFFSET_CALIBRATE [T=<n>]` | The paper test (below) |
| `KILN_XY_OFFSET` | Each tool's X/Y offset |
| `KILN_XY_OFFSET [T=<n>] X=<mm> Y=<mm>` | Saves tool n's X/Y (either axis alone keeps the other) |
| `KILN_XY_OFFSET [T=<n>] ADJUST_X=<mm> ADJUST_Y=<mm>` | The same, by a step |

`printer.creator5_nozzle_floor` has `offsets` (each tool's `[x, y, z]`) and `drops` (each Z);
`z_offsets` stays, all 0, for the screen's paper-test page (patch 0132), which reads
`drops` + `z_offsets` as the height.

**The paper test.** `KILN_Z_OFFSET_CALIBRATE T=<n>` (default: the tool on the carriage) docks
the tool on the carriage, homes Z with the carriage empty (a fresh zero, at the bed's
temperature then), clears the bed mesh, picks tool n up and puts its nozzle over the spot where
the pin homed (X117 Y126: Z 0 is the plate there, no mesh needed), at its saved height (the
last mm slowly): the paper's feel there checks it, and `ACCEPT` without a step keeps it. A tool
with no height yet starts at Z 6 instead, about 3 mm over the plate (the nozzle hangs about
3 mm below the pin), and the message says to come down in bigger steps first. Then Klipper's
manual probe: `TESTZ Z=+0.05` (off the plate) or `Z=-0.025` (closer) until the paper drags
lightly, `ACCEPT`. The nozzle's Z is saved as the tool's height, replacing what the bowl or an
earlier test set, and applied; the bed goes 5 mm down. `ABORT` leaves the height as it was.
While the test runs the floor lets that nozzle down to `paper_margin` (0.5 mm) below its saved
height, or to 2 mm with none, and no further. Nothing is heated: a cold test with a clean nozzle
tip, or heat the bed (and the nozzle on the carriage) first.

**The printed alignment test.**
The test is a session outside a print that stacks one-layer outlines of the 30 mm test square
(two loops, 0.2 mm layers, centered at X155 Y130), one layer per call with the tool you name:

1. `KILN_ALIGN_LAYER T=0 NEW=1 [BED=75] [EXTRUDER=245]`: every heater off, a tool on the
   carriage back in its dock, the bed heated, home, a 5x5 bed mesh of the square's area,
   then T0 picked up, heated at the purge spot and layer 1 printed (with its own short prime
   line to the left). The tool waits hot at the purge spot.
2. `KILN_ALIGN_LAYER T=1`: T0's heater off, T1 picked up and heated, layer 2 on top.
3. Where layer 2's wall steps off layer 1, `KILN_XY_OFFSET T=1 ADJUST_X= ADJUST_Y=`, then
   `KILN_ALIGN_LAYER T=1` prints layer 3 with the correction. Repeat until the walls line up,
   then the same for T2 and T3 (against T0 or any aligned tool).
4. `KILN_ALIGN_DONE`: heaters and fan off, the tool in its dock.

`SPEED=` sets the outline's speed (mm/s, default 30); `PURGE=` the filament pushed out at the
purge spot before each layer (mm, default 0: a purged strand trails across the plate on the way
out, so each layer's prime line on the plate primes instead). The session keeps the idle timeout at
30 min so the motors stay homed while you look; if it lost its homing or mesh anyway (a
restart), `KILN_ALIGN_LAYER` says so and `NEW=1` starts over. It refuses during a print, for a
tool without a measured nozzle height or with an empty filament switch. Each layer also shows
the tools' Z: a layer that squishes or floats against the one below means that tool's Z offset.

**Printed cylinders measured with the pin: the alternative to the bowl for X/Y.** The bowl
measures the outside of each nozzle against its rim; the cylinders measure where each tool's
plastic lands, which is what a print with tool changes needs. On our unit the bowl left T3
0.33 mm off T0 in X; one correction from the cylinders brought it within the test's scatter.
The bowl still gives each tool's drop (Z) and a first X/Y, so the tools print close enough
for the cylinders to find.

`KILN_ALIGN_CYLINDERS [TOOLS=0,3] [BED=75] [EXTRUDER=245] [PURGE=0] [APPLY=0]` (24 min for
four tools on our unit):

1. As `KILN_ALIGN_LAYER NEW=1`: heaters off, the carriage emptied, home, the bed heated, a
   mesh over the cylinders' row.
2. Each tool in `TOOLS` picked up and heated at the purge spot, a 30 mm prime line 20 mm in
   front of its cylinder, then a cylinder 12 mm across and 2 mm tall (10 layers: two walls
   and straight fill, along X and Y on alternate layers) at X = 105 + 25 x n, Y = 90 (n the
   tool number). The fill ends each layer at the edge, not in the middle: rings all the way
   in piled filament up on the center.
3. Every hotend off and the tool docked; the bed stays hot (PETG lets go of a cooling plate).
4. `KILN_ALIGN_MEASURE` for each cylinder, then `KILN_ALIGN_RESULT REF=<first tool>`: each
   tool's error against the first and the offset that cancels it (the saved one plus the
   error). `APPLY=1` saves them (`KILN_XY_OFFSET ADJUST_X= ADJUST_Y=`); without it they are only reported, and
   `KILN_ALIGN_RESULT REF=0 APPLY=1` saves them later (the measurements stay until a restart).

`KILN_ALIGN_MEASURE T= X= Y= [R=6] [H=2]` (also on its own, the carriage empty, X/Y/Z homed)
finds one cylinder's center sideways: the plate beside it and its top with the pin (the top
half a radius off the center when a center is already known), then touches on the wall
1 mm above the plate. For a touch the X and Y steppers join the probe's trigger, the
trigger is light (`TRIGGER=400` Hz over rest, either way), the pin goes down armed to 1 mm
over the plate, 1 mm outside where it expects the wall (further out on the first cylinder),
and moves in at 2 mm/s (`SIDE_SPEED=`). A first pass through the center (+X, -X, +Y, -Y),
then `POINTS=6` touches around from the first pass's center; a circle fitted, one contact
dropped at most. About 47 s and 12 probes and touches per cylinder. Every move toward a
surface runs armed, so a cylinder that isn't where it is expected, one knocked off, or a blob
in the way stops the move and the measurement gives up with a message, the bed left hot for
another try (inside `KILN_ALIGN_CYLINDERS` the hotends go off). The offset of the last center
from its print spot is saved (`kiln_align_hint`): the next measurement starts near it.
`METHOD=top` is the older way, edges found by bisection on the height (46 probes, slower).

`KILN_ALIGN_RESULT` refuses when two cylinders' contact circles differ by more than 0.5 mm
(one moved or misprinted). Tools extrude a little differently: on our unit T3's came out
0.1-0.36 mm wider and 0.2 mm taller than T0's, which doesn't move the center.

On our unit (2026-12-14, PETG, textured PEI at 75 C):

- The pin reads every center about 3.7 mm off its print spot in Y (and 0.4-0.5 mm in X with
  the sideways touches): its offset in `probe-kiln.cfg` is off by that much. It cancels
  between tools.
- The same cylinder measured twice (a restart between): within 0.015 mm.
- The same tools printed again: their difference moved by up to 0.15 mm in X and 0.06 mm
  in Y between prints. That is the floor one run resolves; average two runs before chasing a
  correction under about 0.1 mm.
- Saved from these runs: T1 X -0.091 Y +0.106, T3 X -0.327 Y +0.069; T2 within 0.04 mm of T0
  on the bowl alone.

**The pin as a guard: dropped (2026-12-12).** Kiln had `[creator5_pin_guard]`, which kept the
probe's endstop armed outside homing and probing so a trigger stopped Z. During ripple calibration
it tripped twice with the bed at Z 120, nothing near the pin, both times with the Y motor running at
60 mm/s (1× at 74 Hz, in the frame's 55-80 Hz resonance) and its 1× correction off or far from
right: the toolhead's shaking makes the pin's switch chatter. A guard that trips on vibration can't
be told from a real contact, so it was removed. With a tool on, the nozzle floor
(`creator5_nozzle_floor`) still keeps the nozzle off the bed. Creator5 patch `0013` (a trsync
timeout extension sent at once, not 100 ms before the new expiry) came with the guard, which
armed the pin for hours with a 250 ms expiry; it stays, a fix of Klipper's host for any link
longer than 100 ms.

**A tool left on the carriage after a restart.** Z can't home with a tool on, and the bed's
height is unknown. `TOOL_RECOVER` (in `creator5_toolchange`; it runs with tool changes off or a
dry run, `recover: False` turns it off): heaters' targets off and the switches agreeing, it
always lowers the bed first, down being the way that moves the plate away from the nozzle: with
Z unhomed from the Z saved at the last clean stop by `recover_lift` (10 mm), at most to
`recover_margin` (1 mm) short of Z max but always by `recover_min_lift` (2 mm), past Z max if
need be (the saved Z may be stale; at the bottom stop open loop only skips, below); 10 mm blind
when none was saved, as `safe_z_home`'s hop; with Z homed (a print stopped with its tool on)
10 mm from where it is, to 1 mm short of Z max. It then homes X and Y without
`safe_z_home`'s own hop, puts the tool back (`UNSELECT_TOOL` needs only X and Y homed), checks the
carriage is empty, and homes Z on the pin at `safe_z_home`'s spot with its lift. The bed's Z is
noted once a second while Z is homed (kept when a `RESTART` turns the motors off first), written
when Klipper stops or shuts down (`creator5_last_z.json` next to the printer's config, or
`last_z_file`), and read and removed at the next start: a power cut leaves none. On the bench,
with T0 on the carriage at Z 60: after `RESTART`, `G28` refused, and `TOOL_RECOVER` lowered the
bed 10 mm from the saved 60, docked T0 and homed X, Y and Z; with Klipper killed (nothing saved)
it lowered 10 mm blind and did the same.

The screen offers it: with a tool on the carriage and Z unhomed, a dialog (Klipper's
`action:prompt`, which HelixScreen, Mainsail and Fluidd show) a few seconds after Klipper is
ready, and again when `G28` is about to refuse Z ("Put T<n> back" runs `TOOL_RECOVER`, "Not
now" closes it). `TOOL_RECOVER_PROMPT` shows it by hand (`QUIET=1`: nothing said when it
doesn't apply; `CLOSE=1` closes it).

**Running into the bottom.** No StallGuard here: the motors are driven by our own motor
control, not TMC drivers. Its stall detection (`mode: hybrid`, [stagec.md](stagec.md) section 7)
reads the load angle from the back-EMF, which is too small to see below about 1 motor rev/s
(3.3 mm/s of Z: 8 mm lead, 2.4:1), and Z runs open loop. At the bottom stop open loop skips
(about 0.07 mm a skip at 3 mm/s, below); the recovery's homing on the pin then corrects Z.


`position_min` is -2 (stock -10). `position_max` is 262: on the tested unit the bed reaches its
bottom stop at about Z 266.9 (a move to 267 at 3 mm/s skipped twice in open loop, about 0.07 mm
each), about 5 mm below the limit. Stock's 270 counts from its own Z 0 (it homes on the stall
flag) and would hit the bottom here. `[safe_z_home]`'s first move with Z unhomed lowers the bed
10 mm blind, as stock's does: from within 10 mm of the bottom (the bed holds wherever it was
when the power or the main board went) it runs into the bottom stop until the hop ends; homing
then corrects Z. Seen once from Z 260; left as is for now.

Bench runs on the printer (2026-12-11, open loop, Z 1.0 A, carriage empty):

| Run | Result |
|---|---|
| `G28 Z` on the pin, then `PROBE` | contact at z = -0.001 mm (one step is 1.04 µm) |
| Z 5 → 245 → 5 at 10 mm/s, `PROBE` | 48 s; z = -0.001 mm, the same step; peak 1.0 A |
| The same at 20 mm/s (stock's `max_z_velocity`) | 25 s; z = -0.001 mm |
| The repo's config as the image includes it (`creator5.cfg`, `probe-stock.cfg`, `creator5-pro.cfg`, `unit.cfg`): `G28` | X, Y, then Z on the pin; ends at X130 Y130 Z10 |
| Then `PROBE` from Z 5 | z = 0.003 mm (three samples, averaged) |
| `G1 Z-3` | refused: "Move out of range" |

**"Motor steps too close", fixed (MCU patch 0021, 2026-12-12).** The first long move after a
main board reset faulted: 5 of 5 resets on the plain build (X/Y at 50 and 120 mm/s, and Z at
10 mm/s). Klipper's `stepper_event_full` (this build has no edge-optimized stepping) schedules
the next step 100 ns after a step event that ran about one step interval late (≈178 µs at
50 mm/s), and the glue faults on two steps under 4 µs apart. Whether it happened depended on
where the link put the code: a build with a small timing probe never faulted in 12 resets, and
with stage C's field weakening (one control interrupt 532 bytes longer) it faulted on 6 of 6
starts, in open loop at 60 mm/s, where stage C doesn't run. The same source as a build that ran
clean, with 536 bytes of never-executed padding in the control interrupt, faulted on 2 of 2.
The step path (SysTick, the timer dispatch, `stepper_event`, the step and direction pin writes)
ran from flash and the motor control from the AXI SRAM, both through the instruction cache.
Patch 0021 runs both from ITCM (no wait states, no cache), copied there at reset. With it, the
stage C build, the padded build and a third layout (stage C not inlined into the interrupt) ran
2 of 2 open-loop sweeps each, X 30-180 at 60-200 mm/s after a main board reset, with no fault.

**"Motor steps too close" at 600 mm/s, fixed (MCU patch 0023, 2026-12-12).** With both motors
closed loop, X 30-230 at 600 mm/s faulted on every run from 3,500 mm/s² up at 16 microsteps
(2,000 mm/s² passed: the moves barely reach 600). Not layout this time: the control interrupt
(about 22 µs, above the step timer) held off any step that fell due as it started, and the next
step ran right behind the late one, 1.7-4 µs apart (a debug build counted about 7,000 such pairs
per motor in one run). `stepper_event()` now records each step's scheduled time and the glue
stamps the step with it, and the path waits 10 µs for a late step before taking it for a stop
(stepglue.md, section 2).

**ADC2 stall, fixed (MCU patch 0017, 2026-12-12).** The first test print (T3, bed at 60 C)
stopped after about 6 minutes with "Missed scheduling of next digital out event": the bed
heater's PD2 output ran out of schedule because the host sends its updates only on new
thermistor readings, and both of the main board's ADC2 readings had stopped 1.7 s before.
The same moves without any heat stalled again after about 5 minutes; ADC2's registers read
during the stall showed a software start latched with nothing converting (CTL1 0x40000001,
STAT 0). The driver used ADC2's start flag as its busy signal, which comes on only once the
ADC (on its own clock) takes the start up, so two channels' samples could overlap their
requests. It now tracks the conversion in flight in software, and a conversion not finished
5 ms after its start shuts down with "ADC2 conversion did not finish". With the fix, 21
minutes of the same moves: no stall.

## Open questions

- **Tool changer.** `creator5_toolchange` is written ([Tool change](#tool-change)) but off.
  Known now: the dock positions and stock's moves and switch states during a change
  ([stock-klipper.md](stock-klipper.md), "Tool docks"). Open: the grip motor steps stock
  uses, what holds a tool while the motor is unpowered, the extruder's handover (`SYNC_EXTRUDER_MOTION`), standby temperatures and
  per-tool offsets. To be watched on stock first.
- **Print start.** Untested on the printer ([the procedure](#testing-on-the-printer)). Open:
  the load/unload and purge lengths; whether OrcaSlicer's `is_extruder_used` and
  `chamber_temperature` placeholders expand as written; `creator5_nozzle_floor` checks Z
  without the mesh, so a mesh point more than the first layer's height below the homing spot
  could get a first-layer move refused; the HelixScreen `creator5` print start profile
  ([screen.md](screen.md) "Still open"); the 1800 s idle timeout while paused (heaters stay on
  that long unless `standby_temp` is set); whether the grip switches ever bounce for 3 s with a
  tool on (the docked-heater check would turn its heater off).
- **Probe pin.** The toolhead's pin is the bed probe (stock's `[probe]`, virtual `eboard:PG0`;
  pushing it moves the toolhead board's sensor reading, checked 2026-12-10). How the stock toolhead
  firmware turns the eddy reading into PG0, what its threshold means (Kiln sends none: what
  PG0 reads in `probe-stock.cfg` is not known), whether mainline's `probe_eddy_current` can
  drive the sensor once the board runs our firmware. On the stock toolhead firmware the pin
  works as Z's endstop as it is ([Main board firmware](#main-board-firmware)). On Kiln's
  toolhead firmware it homes Z and probes through `creator5_pin_probe`
  ([The probe and the toolhead firmware](#the-probe-and-the-toolhead-firmware)): an LC
  oscillator (about 1.58 MHz) that the toolhead's TIM1 counts on PA12 (MCU patch 0018,
  [board-firmware.md](board-firmware.md) section 5.2). Open: whether `trigger_delta` holds
  over temperature and on other units; the bowl offsets measured again on it.
- **Stock calibration's meaning.** The tool positions in `extruder.json` are taken as each
  nozzle's position against stock's reference (`*_station_pos`), and `zoffset.json`'s
  `z_offset_t1`-`t4` as tools 0-3; both are our reading of one unit's files, to be checked
  against stock's behavior before a tool change uses them.
- **Level board.** `kiln-boards-wake` woke it on the printer (2026-12-10); `creator5_boot_stage`
  not yet. Its sensor is the tool alignment bowl's: a timer-counted LC oscillator whose
  detector stock reports as the virtual endstop PD0, the pin stock's `e_stop` uses; a touch on
  the bowl's rim trips it (checked 2026-12-10, [Tool alignment](#tool-alignment)). Kiln's level
  board firmware (on the unit since 2026-12-12) counts it; a touch moves the frequency up
  (from above) or down (a sideways push), and `creator5_tool_align` triggers on a change either
  way. A first run with a rise-only trigger missed the first sideways rim touch: the pin
  pushed the rim about 1 mm, and the reading stayed 2.9 kHz low for about 30 s before it
  sprang back. Open: a measurement on the either-way trigger (the bowl offsets again).
- **The small boards' waker** on the printer: the ack values, how long the banner's period
  really is, and whether closing a port with HUPCL set does reset a board.
- **Main board: hang or shutdown?** The open question in [bring-up.md](bring-up.md), and
  whether a host-configured analog input can disturb the motor control's own current sampling
  (a hypothesis in the published analysis, not established).
- **Motor control.** The units of `km`, the timing of the run-to-hold ramp, and the facts
  above, none checked on our unit yet.
- **Extruder TMC2209.** The current stock leaves it at; whether the driver is on the carriage
  or in each tool.
- **Heater, toolhead board firmware.** The stock heater board firmware **does not check the
  hotend thermistors' range** (2026-12-10: a hotend thermistor as a `temperature_sensor` with
  `max_temp: 5` read 26 C for minutes, no shutdown; the same on the main board's bed thermistor,
  Kiln's firmware: "ADC out of range" at once). Why, from its image (binary-derived,
  [../borrowed.md](../borrowed.md) "Facts"): Flashforge replaced Klipper's ADC driver with DMA
  sampling of five channels (each read the mean of the last 10), and Klipper's range check is
  skipped for exactly the four hotend thermistor pins (PC0, PA4, PA5, PA7; any other ADC pin is
  still checked). In its place a 100 ms timer shuts the board down ("ADC out of range") when a
  hotend reads at most 50 of 4095 for about 1.1 s, about 408 C on the Generic 3950 curve with
  the 4.7 kOhm pull-up (320 C is about 116); with a flag in RAM set (likely the shut-down
  state) it drives PA3, the hotends' 24 V supply, low. Only that end is checked: an open thermistor (reads near 4095) never trips it,
  and stock's host config sets the hotends' `min_temp` to -200 as well. So stock tolerates a
  hotend that reads open or far below room temperature, and catches a short or a hotend past
  roughly 400 C. Why Flashforge wanted an open hotend tolerated is not known. Not an unplugged
  tool: the tools stay wired in their docks, so their thermistors are always connected. It **does enforce an output's `max_duration`**: a
  `pwm_tool` on a hotend fan pin with `maximum_mcu_duration: 2`, the host killed, left the board
  in shutdown; without it the board stayed up. So with stock heater board firmware a hotend's
  temperature limits are not checked on the board; Klipper's heater outputs still turn off when
  the host stops refreshing them (`max_duration` 3 s). The toolhead board is not tested yet.
  T0 on the carriage, heater on PC6 (thermistor PC0) with Klipper's `heater_generic` and
  stock's PID (2026-12-10): 26 to 49 C in 5 s at full power, 51.7 C peak, then 49.8-50.5 C at
  under 8 % power; T1-T3 stayed at room temperature. `PID_CALIBRATE` at 220 C: 30 to 220 C in
  about 30 s, 224.5 C peak, Kp 21.720 Ki 4.827 Kd 24.434 (stock's SAVE_CONFIG on this unit: 24.142,
  4.299, 33.895). With no range check on the board, the host is the only over-temperature check
  on stock heater board firmware: `creator5_temp_guard` makes Klipper's range check on the host
  for the heater board's heaters and sensors (four readings in a row outside min_temp..max_temp,
  then a shutdown). On the printer (2026-12-10): tool1 with `max_temp: 5` shut Klipper down
  on its first readings ("tool1: 28.1 C outside 0.0..5.0 C"), the heater board went to shutdown with
  it; with the real limits T0 held 50 C with no trip.
- **Creator 5 vs 5 Pro.** Which parts the Creator 5 lacks (doors, light, chamber fans and
  thermistor are assumed Pro-only) and how the image tells them apart at run time.
- **Drying box.** It sits on the RS-485 bus (X2600 UART3) with its own protocol, which is not
  documented yet.

## Bed heater

`[heater_bed]` in `creator5.cfg`, on the main board (PD2, the AC board's triac; PC3 the
thermistor), enabled 2026-12-12 after these checks on our unit with Kiln's main board
firmware, the bed at Z 120, the tools docked and cold:

- 35 to 60 °C in 42 s at full power (about 0.6 °C/s), 2 °C over, then 60.0 ± 0.2 °C at about
  10 % power. The heater board's fan (PE14) runs while the bed heats.
- `M112` at full power: the temperature peaked 3 s later (the thermistor's lag) and fell from
  then on.
- The host killed (`kill -9` on klippy) at full power: the main board turned the heater off by
  itself (Klipper's `max_duration`, 3 s; at the next start "MCU still in shutdown"). 81 s
  later the bed was 1.6 °C cooler than at the kill.

The bed heater draws mains power at full power: the first try tripped the UPS the printer was
on (an overcurrent alarm, then the UPS cut it). Not yet tested: an unplugged thermistor with the
heater on (the range check itself is: "ADC out of range" at once), the watchdog with the heater
on, long holds, temperatures above 62 °C.

## Testing on the hardware

Offline, done: `python3 -m py_compile`, `tools/test_creator5_mclib.py`, and Klipper's batch
mode (mainline at `klipper.mk`'s commit, the module copied into `klippy/extras`) with the
stock dictionaries:

```
klippy.py printer.cfg -i in.gcode -o out.serial \
    -d mainBoardGD.dict.json -d eboard=eBoard.dict.json -d eheaterboard=heaterBoard.dict.json
```

(That batch run was on Flashforge's main board firmware, before the config moved to Kiln's;
the run on Kiln's is in [Main board firmware](#main-board-firmware).) It configured all three
MCUs; `G28 X Y` ran, `G28` and `G28 Z` stopped with the homing error,
`MCLIB_SET_CURRENT CURRENT=1.0 HOLDCURRENT=0.8` sends 1000/800, `CURRENT=3` is refused, and
an `endstop_pin: ^PJ3` stops the config. The main board's setup ends
`mclib_config_stalldetect … stallthrs=0` for all three motors. `toolchanger.cfg` included on top also loads.

With stock's calibration of the tested unit imported (`unit.cfg` and the `SAVE_CONFIG`
block, made in a scratch folder, not committed) the config loads too: the hotends' PID come
from `unit.cfg`, `BED_MESH_PROFILE LOAD=default` loads the mesh, and `BED_MESH_PROFILE SAVE`
then `SAVE_CONFIG` writes the file without an include conflict. The probe cases are in
[The probe and the toolhead firmware](#the-probe-and-the-toolhead-firmware).

`creator5_toolchange`: `tools/test_creator5_toolchange.py` (stand-in printer: status fields,
every refusal with nothing moved, the dry-run plans, a run against stand-ins, `T0`-`T3`, the
draft config, the docks from `unit.cfg`), and in batch mode with `toolchanger.cfg` included,
`enable: True`, dock positions set and `homed_axes: xy`: `TOOLCHANGE_INFO` and `SELECT_TOOL T=1` refuse before
`G28 X Y` (not homed) and after it (in batch every switch reads released, so T1 is not in its
dock); `UNSELECT_TOOL` finds no tool mounted.

`creator5_mainboard_guard`: `tools/test_creator5_mainboard_guard.py`, and in batch mode
(a minimal config, `command:` a stand-in script) `MAINBOARD_RESET REASON=batch` shuts Klipper
down ("Main board reset by MAINBOARD_RESET") and runs the command with `--reason batch`. Batch
mode never times out an MCU, so the automatic trigger is covered by the test only.

On the printer, in this order (lowest risk first), from the bring-up system with Klipper run
by hand:

1. **The two small boards only** (no `[mcu]`): sensors, docks, filament switches, the
   accelerometer, `hotend_power`, fans off. Then force an out-of-range reading with no heater
   attached (a hotend thermistor as a `temperature_sensor` with `max_temp` below room
   temperature) and check that each board reports a shutdown instead of hanging.
2. **The main board's motor setup without motion**: `c5-step2.cfg` (setup only, 0.5/0.3 A),
   then this config with `run_current`/`hold_current` lowered, steppers configured but not
   moved or enabled (no current flows until a motor is enabled). The board must keep
   answering for several minutes; `M112` and `FIRMWARE_RESTART` must still work.
   `MCLIB_SET_CURRENT` within and over the cap. Klipper's log at debug level, to decode any
   `GDMainboard`/`shutdown` message (`c5-step2.cfg` still sends stock's 24 000 000 stall
   value; this config sends 0).
3. **Fans and the chamber light** one by one (`SET_FAN_SPEED`, `SET_PIN`).
4. **Hotends**, one tool at a time: to 50 C, then `PID_CALIBRATE` at 200 C, watching the
   temperature and the runaway checks.
5. **X/Y motion** at low current and speed, a hand on the power switch (a hang now leaves
   the motors energized; expect a small snap when a motor is enabled): `STEPPER_BUZZ`, then
   small `FORCE_MOVE`s, the switches' states with `QUERY_ENDSTOPS`, then `G28 X Y`. Raise
   currents, speeds and accelerations only after that.
6. **Extruder** (hot tool), then the grip motor and the tool changer, then Z and the probe:
   each needs the open questions above answered first.

## kiln-cfgdiff

djvalic's port kit (`kiln-port-kit/cfgdiff`, 0.1.0) compares the stock config with Kiln's
AD5X config. Run on the tested unit's stock `printer.cfg` (zMod's includes missing) against
this branch:

| | Count | What |
|---|---|---|
| Reuse as is | 77 | Kiln sections and macros with no AD5X hardware in them |
| Take from stock | 68 | Hardware and machine sections: the port's values come from here |
| Needs new values | 28 | Kiln sections/macros whose AD5X values must change |
| Needs new code | 14 | Modules or commands nobody has for this printer yet |

Needs new code: seven AD5X modules (`ifs`, `ad5x_weight`, `ad5x_zestimate`,
`pcb_fan_watch`, `ad5x_sound`, `ad5x_soak`, `ad5x_setup`), five Flashforge modules
(`mclib`, `ff_eddy`, `hd_home`, `e_stop`, `pa_adjust`) and two stock commands
(`MCLIB_SET_RESONANCE_DAMP`, `STEPPER_RESONANCE_SEARCH_CALIBRATE`). The draft answers
`mclib` with `creator5_mclib`, `hd_home` with plain endstops and `pa_adjust` with
mainline pressure advance; `ff_eddy`, `e_stop` and the resonance commands stay open or
dropped as above. It also lists 50 stock hardware sections with no Kiln counterpart (the
four tools, docks, doors, chamber, grip motor), all mapped or explained in the table above,
and 19 of 24 shared pin options as different (the boards differ).

The tool reads the AD5X's config as "Kiln's"; for a second printer, comparing against
`klipper/creator5/` would need it to accept another root than `klipper/ad5x/printer.cfg`.
