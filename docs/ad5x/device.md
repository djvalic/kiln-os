# Flashforge Adventurer 5X

Generated from `buildroot/board/ad5x/device.toml` by `buildroot/board/common/kiln_device.py page`; edit that file, not this one.

| | |
|---|---|
| Device id | `ad5x` |
| Codename | `AD5X` (os-release `VERSION_CODENAME`) |
| Status | official |
| Maintainers | djvalic |
| Klipper host by default | `kiln-host` (`docs/kiln-host.md`) |

## Features

| Feature | | Notes |
|---|---|---|
| `filament.ifs` | yes | 4-slot filament unit on /dev/ttyS4 (klipper/extras/ifs.py, docs/ad5x/ifs-protocol.md) |
| `filament.lanes` | yes | the IFS's 4 slots, lane1..lane4 in lane_data (kiln_lanes) |
| `tool.multi` | no |  |
| `probe.bed` | yes | the bed weighing board: the nozzle touching the bed is read as force (contact) |
| `probe.load_cell` | yes | bed weighing board on /dev/ttyS7 (docs/ad5x/bed-weighing-board.md) |
| `probe.eddy` | no |  |
| `probe.tare` | yes | LOAD_CELL_TARE (WEIGHT_TARE) |
| `safety.nozzle_force` | yes | from the load cell: the nozzle-guard plugin (docs/nozzle-guard.md) |
| `motion.drivers` | yes | TMC2209 drivers (Z current, StallGuard; klipper/ad5x.cfg) |
| `motion.current_control` | yes | TMC2209 run current (Z current setting) |
| `motion.stall_detect` | yes | TMC2209 StallGuard |
| `chamber.heater` | no |  |
| `chamber.door` | no |  |
| `fan.exhaust` | no |  |
| `fan.circulation` | no |  |
| `power.relay` | yes | none on the board: a plugin drives one from a GPIO with early boot hooks and the recovery OS's pins (#98, docs/plugin-root-hooks.md) |
| `net.ethernet` | yes | on the main board (S41ad5x-eth, NetworkManager, docs/network.md) |
| `camera` | yes | USB UVC, at most two (ustreamer, S64ad5x-camera) |
| `os.return_stock` | yes | Return to Flashforge firmware from the recovery OS (ad5x-return-stock) |
| `os.boot_recovery` | yes | the recovery OS in slot A (docs/recovery-os.md) |
| `os.extended_memory` | yes | 512 MiB boards only: kiln_os lists memory_mode there (docs/memory.md) |

## Port stages

| Stage | |
|---|---|
| survey | done |
| kernel | done |
| klipper | done |
| screen | done |
| updates | done |
| plugins | done |
