# Creator 5 Klipper config (draft)

A first mainline Klipper configuration for the Creator 5 / 5 Pro, and the one module it needs
for the main board's motor control. **Draft, untested on a printer.** Nothing here is
installed by the image: Kiln's Klipper stays off on a Creator 5, and `klipper.mk` doesn't
copy `klipper/creator5/`.

Clean-room note: pins and values come from the stock configuration of the tested unit
([stock-klipper.md](stock-klipper.md)), command names and parameters from the main board
firmware's data dictionary. No Flashforge or OpenCreator code is in these files.

## Files

| File | What |
|---|---|
| [`klipper/creator5/creator5.cfg`](../../klipper/creator5/creator5.cfg) | Hardware every Creator 5 has: MCUs, CoreXY X/Y, Z, the motor control setup, the extruder and four hotends, fans, docks, filament sensors, accelerometer. Bed heater present but commented out |
| [`klipper/creator5/creator5-pro.cfg`](../../klipper/creator5/creator5-pro.cfg) | Creator 5 Pro only: doors, chamber light and fans, chamber thermistor. Chamber heater present but commented out |
| [`klipper/creator5/toolchanger.cfg`](../../klipper/creator5/toolchanger.cfg) | The tool grip motor; not included anywhere (see open questions) |
| [`klipper/creator5/printer.cfg`](../../klipper/creator5/printer.cfg) | Includes the two above, for a test by hand |
| [`klipper/creator5/extras/creator5_mclib.py`](../../klipper/creator5/extras/creator5_mclib.py) | Our module for the main board's motor setup |
| [`tools/test_creator5_mclib.py`](../../tools/test_creator5_mclib.py) | Its test (Python 3 only, stand-in printer) |

### Layout

The AD5X's config sits at the top of `klipper/` and `klipper.mk` installs every
`klipper/extras/*.py` into every image. The Creator 5's files live in `klipper/creator5/`
so that nothing of them reaches the AD5X image. Proposed for later (not done here): move the
AD5X's files to `klipper/ad5x/`, the printer-independent ones (generic extras, plugins,
the shared macros) to `klipper/shared/`, and have `klipper.mk` install `shared/` plus the
folder of `BR2_KILN_PRINTER`. Installed paths (`/usr/share/ad5x/...`) stay as they are.

## The main board limits

The bring-up found that the stock GD32 firmware **hangs** (stops answering until a power
cycle) when an analog input reads out of range, instead of reporting Klipper's shutdown
([bring-up.md](bring-up.md), 2026-12-08). `M112` and `FIRMWARE_RESTART` work. While the
main board runs stock firmware the config therefore keeps to:

- **No heater on the main board.** The bed (PD2/PC3) and chamber (PE13/PC1) heaters are in
  the files but commented out, with the reason next to them. With a hung board, nothing
  turns them off and what the outputs do is not known.
- **Only analog inputs that read in range in normal use.** The bed thermistor (read 25-28 C
  on the tested unit) is a plain `temperature_sensor` in `creator5.cfg`. The chamber
  thermistor (PC1) is in `creator5-pro.cfg`: a printer without one would hang the board.
  Stock's `ptcTemp` (PC0) is left out: it reads open on the tested unit and hung the board.
- Stock's raw ADC readings dressed as thermistors (`extruder_servo_value`,
  `adc_current_value`, `motor_value`) are left out on every board: they are not
  temperatures and would shut Klipper down out of range.

These limits go away only with main board firmware that shuts down on a bad reading
(Kiln's own GD32 build, [README.md](README.md) step 4), tested on the hardware.

## What is mapped from stock, and how

| Stock | Kiln draft | Change |
|---|---|---|
| `[mcu]`, `[mcu eboard]` (460800 baud), `[mcu eheaterboard]` | Same | None |
| `[mcu levelboard]` | Left out | Its boot loader's behavior after a reset is unknown; nothing in the draft needs it |
| `[board_pins mc_board]` | Left out | Pins written out instead |
| `[printer]` corexy, 600 mm/s, 30000 mm/s² | 300 mm/s, 5000 mm/s² | Low until the motion tests pass |
| `[stepper_x]` PJ4-6, `[stepper_y]` PJ0-2, endstops PA15 and `!eboard:PA15` | Same pins, same switches | `homing_speed` 40 (stock 80) |
| `[stepper_z]` PJ8-10, 8 mm, 2.4:1 | Same | Homing refused (below) |
| `[mclib stepper_*]` (Flashforge module) | `[creator5_mclib stepper_*]` (ours) | See next section |
| `[safe_z_home] pin: PJ11` (Flashforge's own option: Z homes on the stall flag) | `[homing_override]` that refuses Z | The probe isn't mapped yet; `G28` without axes or with Z stops with an error, `G28 X Y` works |
| `[probe] pin: ^!eboard:PG0` + `[ff_eddy eboard]` | `[probe]` kept, `ff_eddy` left out | Z can't be homed, so nothing probes. PG0 is a pin the toolhead firmware provides |
| `[extruder]`…`[extruder3]`: one motor defined four times on the same pins, with `[duplicate_pin_override]` | The motor in `[extruder]`; `extruder1`-`3` heaters only | Tool change to use `ACTIVATE_EXTRUDER` and `SYNC_EXTRUDER_MOTION` (not written yet). No pin override needed |
| Hotends: `min_temp: -200`, `min_extrude_temp: -200`, `max_temp: 350`, PID commented out | `min_temp: 0`, `min_extrude_temp: 170`, `max_temp: 310`, PID from the unit's SAVE_CONFIG | -200 hides an open thermistor and allows cold extrusion; the hotends are rated 300 C |
| `[verify_heater extruder]` max_error 400, check_gain_time 4000 (others unset) | Klipper's defaults, written out for all four | Stock's values disable runaway detection in practice |
| `[output_pin DC24V_CTL]` value 1 | `[output_pin hotend_power]` value 1, `shutdown_value: 0` | Stock keeps the hotends' 24 V on after a shutdown |
| `[heater_bed]`, `[heater_generic chamber_heater]` | Commented out | Main board limits |
| `[temperature_sensor ptcTemp]` (PC0) | Left out | Main board limits |
| `[heater_fan heat_fan*]`, `[controller_fan pcb_fan]`, `[controller_fan heat_ctl_fan]` | Same pins, clearer names | None |
| `[fan_generic fanM106]` + stock `M106`/`M107` macros | `[fan]` on eboard:PB5 | Klipper's own `M106`. Chamber fans are `fan_generic` in the Pro file; stock's `M106 P2/P3` mapping is not carried over yet |
| `[output_pin enable_pin_tmc_x/y]` PH2/PH3 low | Same, `shutdown_value: 0` | Function unknown; kept as stock drives them |
| `[led chamber_led]` PB5 | `[output_pin chamber_light]` (Pro file) | Off at start |
| Doors, docks (`gcode_button`) | Same pins; doors in the Pro file | Names `dock1-4`, `grip1-4`, `door_front`, `door_top` |
| `[filament_switch_sensor fd_exN]`, `[filament_motion_sensor fm_exN]` | Same pins, all following `extruder` | Names `filament_tN`, `motion_tN`; no pause on runout yet (as stock) |
| `[lis2dw]`, `[resonance_tester]` | Same chip, bus and axes map | None |
| `[manual_stepper gear_stepper]`, `[output_pin A4988_REF]` (0.25) | `toolchanger.cfg`, not included; reference starts at 0 | Grip behavior unknown |
| `[hd_home]`, `[e_stop]`, `[pa_adjust]`, `[temp_ctrl]`, `[stepper_resonance_tester]` | Left out | See below |
| `[gcode_arcs]`, `[exclude_object]`, `[pause_resume]`, `[idle_timeout]` | Same | None |

The batch check below shows mainline Klipper's host configuring all three boards' stock
firmware with this config (stock dictionaries, no hardware).

## New code vs config

Only one module is new: `creator5_mclib`. Everything else is mainline Klipper config.

### `creator5_mclib`

One section per main board motor. It sends the stock firmware's setup commands
(`config_mclib`, `mclib_config_microstep`, `mclib_set_current`, `mclib_config_stalldetect`,
`mclib_set_resonance_damp`) during Klipper's MCU configuration, after the steppers' own
`config_stepper`, in the order stock sends them. The batch check produced:

```
config_mclib oid=22 stepper=stepper_x rs=1700 ls=2600 km=172900
mclib_config_microstep oid=22 interpolate=1 mstep=4
mclib_set_current oid=22 run_current=1800 hold_current=1500
mclib_config_stalldetect oid=22 stallthrs=24000000
mclib_set_resonance_damp oid=22 tdx=1 amp=0 phase1=0 phase2=0    (also tdx=2, 4)
```

| Option | Unit in the config | Sent as | Limits |
|---|---|---|---|
| `phase_resistance` | ohm | mΩ | 0.1-20 |
| `phase_inductance` | henry | µH | 0.0001-0.1 |
| `torque_constant` | N·m/A | ×10⁶ | 0.01-2 |
| `bus_voltage` | volt (default 24) | mV | 20-28 |
| `run_current` | amp | mA | above 0, at most 2.0 A (X, Y) or 1.5 A (Z) |
| `hold_current` | amp (default: run) | mA | above 0, at most `run_current` |
| `interpolate` | bool (default True) | 0/1 | |
| `stall_threshold` | volt (default: off) | mV | above 0, at most `bus_voltage` |
| `motor` | firmware name (default: the section's) | enumeration | `stepper_x`, `stepper_y`, `stepper_z` |
| microsteps | from the stepper section | code 0-8 | 1-256 |

Values are rounded to the firmware's units, not cut (0.0029 H is 2899.99… µH in floating
point).

Where it differs from stock's host module, and why:

- **Current caps.** Stock's host allows up to 4 A (OpenCreator's too); whether the stock
  firmware limits the current itself is not known. Ours caps run current at 2.0 A (X/Y) and 1.5 A (Z): stock runs 1.8 and 1.3 A and its
  config notes give 1.5-2 A. `MCLIB_SET_CURRENT STEPPER=… CURRENT=… HOLDCURRENT=…` applies
  the same caps, in amps, waits for the moves to finish, and reports the values; without
  parameters it only reports. Lowering `CURRENT` below the hold current lowers the hold current
  with it. Stock's runtime hold check compares amps with milliamps, so it never limits (OpenCreator's
  copy has the same check); ours checks in amps.
- **Hold current above zero.** Z sits on a geared lead screw; a zero hold current could let it
  drop. Stock allows 0 in the config.
- **Stall threshold scaled once.** Stock's default is the bus voltage already in mV, scaled by
  1000 again (24 V becomes 24 000 000), so X and Y run with a threshold that never trips. Ours
  sends a set threshold in mV (0.6 V as 600). Unset, it sends stock's 24 000 000 on purpose,
  as the "off" value the firmware is known to run with.
- **Stall detection off on Z.** Stock sets 0.6 V on Z and homes Z on the stall flag (PJ11).
  The draft doesn't use stall detection anywhere.
- **No homing on a stall flag.** A stepper whose `endstop_pin` is one of the firmware's stall
  flags (main board PJ3, PJ7, PJ11) is a config error. X and Y home on their switches.
- **Firmware check.** If the MCU's dictionary lacks one of the commands or the motor name,
  Klipper stops with a config error before sending anything: a board running other firmware
  is never sent these commands.
- **Resonance damping off.** Stock sets damping from a factory calibration
  (`stepper_resonance_tester`, `MCLIB_SET_RESONANCE_DAMP`). We send zero (as stock does
  without a calibration) and offer no command: tuning belongs with our own motor control.
- **No extruder.** The firmware knows an `extruder` motor, but the Creator 5's extruder is on
  the toolhead board.

The module is temporary: it configures Flashforge's closed motor control. When Kiln's own
GD32 firmware replaces it ([README.md](README.md) step 4), its setup commands will be our
own and this module will follow them.

## Deliberately not copied

- **Flashforge's proprietary or unlicensed host modules**: `stepper_resonance_tester`,
  `e_stop`, `hd_home`, `tmc_home*` (no license header). Read for behavior only.
- **Stock's `mclib.py`** (GigaDevice, GPLv3): license-compatible, but we wrote our own for
  the differences above. It was read for the units of each parameter.
- **OpenCreator's Kalico**: per the review, not its motor control (`c5_mclib.c`, a likely
  decompile), not `creator5_toolchanger.py`, `stepper_resonance_tester.py`, `e_stop.py`,
  and none of its core changes (the removed "Timer too close" shutdown, the probe-error
  swallowing `safe_mode`, the tool changer wired into `gcode_move`).
- **Stock's widened limits**: `min_temp: -200`, `min_extrude_temp: -200`, the runaway checks
  at 4000 s, the hotends' 24 V left on after a shutdown.
- **Stall-only Z homing** (`safe_z_home pin: PJ11`).
- **`ff_eddy`**: a GPL module, but it drives Flashforge's own probe commands on the boards'
  stock firmware; the probe gets mapped on mainline instead (open questions).

## Open questions

- **Tool changer.** How stock picks up and drops a tool: the moves to the dock, the grip
  motor's moves and driver current (0.25 gripping, 0.35 releasing, 0.05 resting), what holds
  a tool while the motor is unpowered, and the checks on the dock and grip switches. To be
  watched on stock (positions, switch states), then written as our own macros or module.
- **Eddy probe.** The toolhead's and the level board's probes. How the stock toolhead
  firmware turns the eddy reading into PG0, what its threshold means, whether mainline's
  `probe_eddy_current` can drive the sensor once the board runs our firmware. Until then Z
  can't home.
- **Level board.** Its boot loader after a reset (the bring-up left the board out), and its
  PD0 switch that stock uses to check X/Y/Z positions.
- **RS-485 bus** (X2600 UART3, enable PC3): no stock config names it.
- **Motor control.** Which physical motor each firmware motor name drives. Stock configures
  `stepper_x` (enumeration 0) alongside the Klipper stepper on the PJ4 group, and
  OpenCreator's firmware maps PJ4-PJ7 to motor 0 and PJ0-PJ3 to motor 1 (`pj_axis()` in
  `c5_mainboardgd_gpio.c`), which agrees; not checked on the stock firmware. X and Y have the
  same values, so it doesn't matter yet. When the firmware applies the hold current,
  what the stall flag does besides the virtual pin, and what the outputs do when the board
  hangs.
- **Heater, toolhead board firmware.** Whether their stock firmware reports an out-of-range
  reading as a shutdown (assumed above, not yet tested).
- **Creator 5 vs 5 Pro.** Which parts the Creator 5 lacks (doors, light, chamber fans and
  thermistor are assumed Pro-only) and how the image tells them apart at run time.
- **PH2/PH3.** Named for TMC driver enables, held low by stock.

## Testing on the hardware

Offline, done: `python3 -m py_compile`, `tools/test_creator5_mclib.py`, and Klipper's batch
mode (mainline at `klipper.mk`'s commit, the module copied into `klippy/extras`) with the
stock dictionaries:

```
klippy.py printer.cfg -i in.gcode -o out.serial \
    -d mainBoardGD.dict.json -d eboard=eBoard.dict.json -d eheaterboard=heaterBoard.dict.json
```

It configures all three MCUs; `G28 X Y` runs, `G28` and `G28 Z` stop with the homing error,
`MCLIB_SET_CURRENT CURRENT=1.0 HOLDCURRENT=0.8` sends 1000/800, `CURRENT=3` is refused, and
an `endstop_pin: ^PJ3` stops the config. `toolchanger.cfg` included on top also loads.

On the printer, in this order (lowest risk first), from the bring-up system with Klipper run
by hand:

1. **The two small boards only** (no `[mcu]`): sensors, docks, filament switches, the
   accelerometer, `hotend_power`, fans off. Then force an out-of-range reading with no heater
   attached (a hotend thermistor as a `temperature_sensor` with `max_temp` below room
   temperature) and check that each board reports a shutdown instead of hanging.
2. **The main board's motor setup without motion**: `c5-step2.cfg` (setup only, 0.5/0.3 A),
   then this config with `run_current`/`hold_current` lowered, steppers configured but not
   moved. The board must keep answering for several minutes; `M112` and `FIRMWARE_RESTART`
   must still work. `MCLIB_SET_CURRENT` within and over the cap.
3. **Fans and the chamber light** one by one (`SET_FAN_SPEED`, `SET_PIN`).
4. **Hotends**, one tool at a time: to 50 C, then `PID_CALIBRATE` at 200 C, watching the
   temperature and the runaway checks.
5. **X/Y motion** at low current and speed, a hand on the power switch: `STEPPER_BUZZ`, then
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
`klipper/creator5/` would need it to accept another root than `klipper/printer.cfg`.
