# Flashforge Adventurer 5X

Generated from `buildroot/board/ad5x/device.toml` by `buildroot/board/common/kiln_device.py page`; edit that file, not this one.

| | |
|---|---|
| Device id | `ad5x` |
| Codename | `AD5X` (os-release `VERSION_CODENAME`) |
| Status | official |
| Maintainers | djvalic |
| Klipper host by default | `kiln-host` (`docs/kiln-host.md`) |
| Platform | `x2600` (`buildroot/platform/`, `docs/devices.md`) |

## Features

| Feature | | Notes |
|---|---|---|
| `filament.lanes` | yes | the IFS's 4 slots, lane1..lane4 in lane_data (kiln_lanes) |
| `filament.ifs` | yes | 4-slot filament unit on /dev/ttyS4 (klipper/ad5x/extras/ifs.py, docs/ad5x/ifs-protocol.md) |
| `filament.runout` | yes | toolhead filament and cutter sensors (ADC, klipper/ad5x/ad5x.cfg) |
| `tool.multi` | no |  |
| `home.z` | yes | a switch at Z max; Z homes first, then X and Y |
| `probe.bed` | yes | the bed weighing board: the nozzle touching the bed is read as force (contact) |
| `probe.load_cell` | yes | bed weighing board on /dev/ttyS7 (docs/ad5x/bed-weighing-board.md) |
| `probe.eddy` | no |  |
| `probe.tare` | yes | LOAD_CELL_TARE (WEIGHT_TARE) |
| `probe.z_reference` | no |  |
| `probe.tool_offset` | no |  |
| `bed.mesh` | yes | 5x5 |
| `z.multi` | no |  |
| `nozzle.clean` | yes | a brush at the purge box, and the bed edge |
| `purge.location` | yes | the purge box |
| `safety.nozzle_force` | yes | from the load cell: the nozzle-guard plugin (docs/nozzle-guard.md) |
| `bed.plate_detect` | no |  |
| `motion.drivers` | yes | TMC2209 drivers (Z current, StallGuard; klipper/ad5x/ad5x.cfg) |
| `motion.current_control` | yes | TMC2209 run current (Z current setting) |
| `motion.stall_detect` | yes | TMC2209 StallGuard |
| `motion.accelerometer` | yes | LIS2DW on the toolhead |
| `motion.belt_measure` | yes | with the accelerometer (HelixScreen's Belt Tension) |
| `motion.belt_adjust` | no |  |
| `fan.part` | yes | [fan_generic fanM106] (the part fan) |
| `fan.aux` | no | the PB7 header: the aux-fan plugin (docs/plugins.md) |
| `fan.exhaust` | no |  |
| `fan.circulation` | no |  |
| `fan.board` | yes | mainboard fan |
| `light.chamber` | yes | chamber LED |
| `chamber.sensor` | no |  |
| `chamber.heater` | no |  |
| `chamber.filter` | no |  |
| `chamber.door` | no |  |
| `air.quality` | no |  |
| `sound.buzzer` | yes | piezo speaker on PC12 (docs/sound.md) |
| `power.relay` | yes | none on the board: a plugin drives one from a GPIO with early boot hooks and the recovery OS's pins (#98, docs/plugin-root-hooks.md) |
| `power.button` | yes | the power key |
| `print.power_loss_resume` | yes | ad5x_resume; Z holds its position without power |
| `net.ethernet` | yes | on the main board (S41ad5x-eth, NetworkManager, docs/network.md) |
| `net.wifi` | yes | RTL8821CU on USB (rtw88) |
| `camera` | yes | USB UVC, at most two (ustreamer, S64ad5x-camera) |
| `os.return_stock` | yes | Return to Flashforge firmware from the recovery OS (ad5x-return-stock) |
| `os.boot_recovery` | yes | the recovery OS in slot A (docs/recovery-os.md) |
| `os.extended_memory` | yes | 512 MiB boards only: kiln_os lists memory_mode there (docs/memory.md) |
| `os.own_bootloader` | yes | Kiln's own SPL and U-Boot, installed only on request (docs/own-boot-loader.md) |
| `display.touch` | yes | 800x480 LVDS panel, TSC2007 touch |

## Port stages

| Stage | |
|---|---|
| survey | done |
| kernel | done |
| klipper | done |
| screen | done |
| updates | done |
| plugins | done |
