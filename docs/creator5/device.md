# Flashforge Creator 5 / Creator 5 Pro

Generated from `buildroot/board/creator5/device.toml` by `buildroot/board/common/kiln_device.py page`; edit that file, not this one.

**Experimental.** Kiln OS is in bring-up on this printer: no install or update files are published for it, and nothing here is for a printer you rely on (`docs/devices.md`, "Status").

| | |
|---|---|
| Device id | `creator5` |
| Codename | `Creator5` (os-release `VERSION_CODENAME`) |
| Status | experimental |
| Maintainers | jolting |
| Klipper host by default | `klippy` (`docs/kiln-host.md`) |
| Platform | `x2600` (`buildroot/platform/`, `docs/devices.md`) |

## Features

| Feature | | Notes |
|---|---|---|
| `filament.lanes` | yes | one spool per tool: T0..T3 as lane1..lane4 in lane_data (kiln_lanes, from [kiln_materials]) |
| `filament.ifs` | no |  |
| `filament.runout` | yes | per tool: filament present and filament motion (heater board) |
| `tool.multi` | yes | 4 tools in docks: dock switches 'present' and 'gripped' per tool, a grip motor on the carriage |
| `home.z` | yes |  |
| `probe.bed` | yes | a contact pin on the toolhead, 13 mm left of and 4 mm in front of the nozzle, read by an LC sensor; virtual endstop eboard:PG0 |
| `probe.load_cell` | no |  |
| `probe.eddy` | no |  |
| `probe.tare` | yes | stock REMOVE_PEEL_* |
| `probe.z_reference` | no |  |
| `probe.tool_offset` | no |  |
| `bed.mesh` | yes | 10x10 |
| `z.multi` | no |  |
| `nozzle.clean` | no |  |
| `purge.location` | no |  |
| `safety.nozzle_force` | no |  |
| `bed.plate_detect` | no |  |
| `motion.drivers` | yes | integrated (FOC) on the main MCU |
| `motion.current_control` | yes | MCLIB_SET_CURRENT on stock's main-board firmware, MOTOR_SET_CURRENT on Kiln's (creator5_motor) |
| `motion.stall_detect` | no | none: stock's stall flags refused, Kiln's main-board firmware has none yet |
| `motion.accelerometer` | yes | LIS2DW on the toolhead board (SPI1) |
| `motion.belt_measure` | no |  |
| `motion.belt_adjust` | no |  |
| `fan.part` | yes |  |
| `fan.aux` | no |  |
| `fan.exhaust` | found at start | optional (Pro), found at run time with the chamber heater: main board PE11, PD12, PB10, PE5 (circulation, heater, loop, cooling) |
| `fan.circulation` | found at start | optional (Pro), found at run time with the chamber heater (the fans above) |
| `fan.board` | yes |  |
| `light.chamber` | found at start | optional (Pro), found at run time with the enclosure: main board PB5, Klipper [led chamber_led] (creator5-pro.cfg) |
| `chamber.sensor` | no |  |
| `chamber.heater` | found at start | optional (Pro), found at run time: main board PE13 heater, PC1 chamber thermistor; its PTC thermistor input PC0 reads open when no heater is fitted (so on the tested Pro). Careful: the stock main-board firmware hangs on Klipper's ADC range check for an open input, so PC0 must not be configured as a Klipper thermistor there (docs/creator5/bring-up.md) |
| `chamber.filter` | no |  |
| `chamber.door` | found at start | optional (Pro), found at run time: front door switch PE0 (main board), top door switch PC2 (heater board); TODO(port): how a missing enclosure reads |
| `air.quality` | no |  |
| `sound.buzzer` | yes | the main board's buzzer on PC12, PWM 13 (as the AD5X's piezo): [kiln_sound] (M300, chimes, MIDI) and HelixScreen's sounds (docs/sound.md) |
| `power.relay` | no |  |
| `power.button` | yes | X2600 PB11 (KEY_POWER2) |
| `print.power_loss_resume` | no |  |
| `net.ethernet` | no |  |
| `net.wifi` | yes | RTL8821CU on USB (rtw88), power PB7 |
| `camera` | yes | USB UVC 05a3:9230 on the internal hub, MJPEG (ustreamer) |
| `os.return_stock` | no |  |
| `os.boot_recovery` | no |  |
| `os.extended_memory` | no |  |
| `os.own_bootloader` | no |  |
| `display.touch` | yes |  |

## Port stages

| Stage | |
|---|---|
| survey | in-progress |
| kernel | in-progress |
| klipper | in-progress |
| screen | in-progress |
| updates | todo |
| plugins | in-progress |
