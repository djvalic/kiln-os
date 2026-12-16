# Elegoo Neptune 4 Max

Generated from `buildroot/board/neptune4max/device.toml` by `buildroot/board/common/kiln_device.py page`; edit that file, not this one.

**Experimental.** Kiln OS is in bring-up on this printer: no install files are published for it; each release carries its update file, installed only where the printer's owner turned updates on, and nothing here is for a printer you rely on (`docs/devices.md`, "Status").

| | |
|---|---|
| Device id | `neptune4max` |
| Codename | `Neptune4Max` (os-release `VERSION_CODENAME`) |
| Status | experimental |
| Maintainers | djvalic |
| Klipper host by default | `klippy` (`docs/kiln-host.md`) |
| Platform | `rk3328` (`buildroot/platform/`, `docs/devices.md`) |

## Features

| Feature | | Notes |
|---|---|---|
| `filament.lanes` | no |  |
| `filament.ifs` | no |  |
| `filament.runout` | yes | switch on PA12 (off at start, as stock) |
| `tool.multi` | no |  |
| `home.z` | yes | Z homes on the stock inductive probe (^PA11), or on an Eddy when added |
| `probe.bed` | yes | Elegoo's inductive probe on PA11, x_offset -24.25, y_offset 20.45 |
| `probe.load_cell` | no |  |
| `probe.eddy` | found at start | a BTT Eddy / Eddy Duo over USB, with the kiln-eddy plugin (it provides the probe). Found at start as any Klipper RP2040 board on USB (1d50:614e, product rp2040): Kiln can't tell an Eddy from another such board; its owner sets the serial (kiln-eddy.cfg) and calibrates |
| `probe.tare` | no |  |
| `probe.z_reference` | no |  |
| `probe.tool_offset` | no |  |
| `bed.mesh` | yes | Klipper bed_mesh with the stock probe |
| `z.multi` | no |  |
| `nozzle.clean` | no |  |
| `purge.location` | no |  |
| `safety.nozzle_force` | no |  |
| `bed.plate_detect` | no |  |
| `motion.drivers` | yes | TMC2209 over UART (X PB9, Y PD2, Z PC5, E PC4) |
| `motion.current_control` | yes | TMC2209 run current |
| `motion.stall_detect` | yes | sensorless X and Y homing (diag PC0, PB8) |
| `motion.accelerometer` | no | none on the board; two ADXL345 headers on the RK3328's SPI (adxl345-spi.cfg in Neptune OS, not shipped yet) |
| `motion.belt_measure` | no |  |
| `motion.belt_adjust` | no |  |
| `fan.part` | yes | PB7 |
| `fan.aux` | no |  |
| `fan.exhaust` | no |  |
| `fan.circulation` | no |  |
| `fan.board` | yes | heatbreak and mainboard fan on PC7 (pcb_fan_watch) |
| `light.chamber` | no |  |
| `chamber.sensor` | no |  |
| `chamber.heater` | no |  |
| `chamber.filter` | no |  |
| `chamber.door` | no |  |
| `air.quality` | no |  |
| `sound.buzzer` | yes | beeper on PA2 (PWM) |
| `power.relay` | no |  |
| `power.button` | no |  |
| `print.power_loss_resume` | no |  |
| `net.ethernet` | yes | gmac2phy, the RK3328's own 100 Mbit PHY |
| `net.wifi` | yes | AP6212 module on SDIO (BCM43430A1, SDIO id 02d0:a9a6 read on the printer; brcmfmac, 2.4 GHz). Found and scanning on the owner's printer; joining a network not tested yet. A network is given in neptune.conf on the boot partition (WIFI_SSID, WIFI_PSK, WIFI_COUNTRY) or with nmcli |
| `camera` | found at start | an add-on USB UVC camera (none stock), at most two (ustreamer, S64ad5x-camera); found at start and when plugged in or out (probe-features) |
| `os.return_stock` | no |  |
| `os.boot_recovery` | yes | the recovery on p2 (SSH, neptune-flash): on request, once (neptune-boot-recovery, Moonraker's boot_recovery), after BOOTLIMIT failed boots, or the network rescue; back with neptune-boot-main |
| `os.extended_memory` | no |  |
| `os.own_bootloader` | no |  |
| `display.touch` | yes | TJC 4.3 in 480x272 serial screen on ttyS1 with its own UI firmware (Elegoo's stock); display_connector feeds it Moonraker's data |

## Port stages

| Stage | |
|---|---|
| survey | done |
| kernel | in-progress |
| klipper | in-progress |
| screen | in-progress |
| updates | in-progress |
| plugins | in-progress |
