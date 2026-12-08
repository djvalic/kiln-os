# What the Creator 5 Pro port takes from others

Kiln OS's Creator 5 Pro support builds on other open projects, OpenCreator above all. This page
lists every piece we take: code, configuration and facts we rely on without having checked
them ourselves. Each entry says where it came from (repository, path and commit, or page),
under which license, where it went in Kiln OS, and what we changed.

Add an entry in the same change that brings something in. When a borrowed fact has been
checked on our own unit, say so in its entry; when borrowed code has been rewritten to the
point where nothing of it is left, move its entry to the end ("No longer used").

## Sources

| Short name | What | License |
|---|---|---|
| OpenCreator | Custom firmware for the Creator 5 / 5 Pro: [github.com/FlashForge-C5-Modding-Group/OpenCreator](https://github.com/FlashForge-C5-Modding-Group/OpenCreator), docs at [opencreatorcfw.github.io](https://opencreatorcfw.github.io/) | per repository |
| OpenCreator Kalico | Its Kalico (Klipper fork) with the GD32H7 port, the board layers and the motor control: [github.com/FlashForge-C5-Modding-Group/kalico](https://github.com/FlashForge-C5-Modding-Group/kalico) | GPL-3.0 |

## Code and configuration

Nothing yet.

| Kiln OS file | From (repository, path, commit) | License | Changes |
|---|---|---|---|

## Facts

Hardware facts in these pages that come from another project and are not yet checked on our
unit.

| Fact | Used in | From | Checked on our unit |
|---|---|---|---|
| Main MCU is a GD32H737VGT6 (stock firmware calls itself `gd32h757zg`) | [hardware.md](hardware.md) §1, §7 | [OpenCreator hardware page](https://opencreatorcfw.github.io/reference/architecture/hardware/), read 2026-12-08 | No |
| Toolhead and heater boards are N32G455, the level board an N32G430 | [hardware.md](hardware.md) §1, [stock-klipper.md](stock-klipper.md) | same | No |
| The three small boards keep Flashforge's boot stage after every reset until released | [stock-klipper.md](stock-klipper.md) | same | No |
| The main board's bootloader is the chip's ROM, entered with BOOT0 on SoC GPIO 50 and reset on GPIO 49 | (not yet used) | same | No |
| The main board drives the X/Y/Z windings directly from timer channels, 20 kHz loop, PI current control | [hardware.md](hardware.md) §7 | [OpenCreator motor control page](https://opencreatorcfw.github.io/reference/architecture/motor-control/), read 2026-12-08 | No |

## No longer used

Nothing yet.
