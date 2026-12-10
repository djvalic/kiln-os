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

## Features

| Feature | | Notes |
|---|---|---|
| `filament.ifs` | no |  |
| `filament.lanes` | yes | 4, one per tool's spool |
| `tool.multi` | yes | 4 tools in docks: dock switches 'present' and 'gripped' per tool, a grip motor on the carriage |
| `probe.bed` | yes | a contact pin on the toolhead, 13 mm left of and 4 mm in front of the nozzle, read by an LC sensor; virtual endstop eboard:PG0 |
| `probe.load_cell` | no |  |
| `probe.eddy` | no |  |
| `probe.tare` | yes | stock REMOVE_PEEL_* |
| `safety.nozzle_force` | no |  |
| `motion.drivers` | yes | integrated (FOC) on the main MCU |
| `motion.current_control` | yes | MCLIB_SET_CURRENT on stock's main-board firmware, MOTOR_SET_CURRENT on Kiln's (creator5_motor) |
| `motion.stall_detect` | no | none: stock's stall flags refused, Kiln's main-board firmware has none yet |
| `chamber.heater` | found at start | optional (Pro), found at run time: main board PE13 heater, PC1 chamber thermistor; its PTC thermistor input PC0 reads open when no heater is fitted (so on the tested Pro). Careful: the stock main-board firmware hangs on Klipper's ADC range check for an open input, so PC0 must not be configured as a Klipper thermistor there (docs/creator5/bring-up.md) |
| `chamber.door` | found at start | optional (Pro), found at run time: front door switch PE0 (main board), top door switch PC2 (heater board); TODO(port): how a missing enclosure reads |
| `fan.exhaust` | found at start | optional (Pro), found at run time with the chamber heater: main board PE11, PD12, PB10, PE5 (circulation, heater, loop, cooling) |
| `fan.circulation` | found at start | optional (Pro), found at run time with the chamber heater (the fans above) |
| `power.relay` | no |  |
| `net.ethernet` | no |  |
| `camera` | yes | USB UVC 05a3:9230 on the internal hub, MJPEG (ustreamer) |
| `os.return_stock` | no |  |
| `os.boot_recovery` | no |  |
| `os.extended_memory` | no |  |

## Port stages

| Stage | |
|---|---|
| survey | in-progress |
| kernel | in-progress |
| klipper | in-progress |
| screen | in-progress |
| updates | todo |
| plugins | todo |
