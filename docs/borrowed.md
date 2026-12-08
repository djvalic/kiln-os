# What Kiln OS takes from other projects

Kiln OS runs mainline Klipper and builds its own version from the best of three projects: zMod,
Kalico and OpenCreator (OpenCreator's Klipper fork is built on Kalico). We don't switch to any of
them; we cherry-pick what we need on top of mainline, adapt it, and record it here. Kiln OS's
general debt to zMod is described in [zmod-and-kiln-os.md](zmod-and-kiln-os.md).

This page lists every piece taken: code, configuration, and facts we rely on without having
checked them ourselves. Each entry says where it came from (repository, path and commit, or
page), its license, where it went in Kiln OS, and what we changed.

Rules:

- Add the entry in the same change that brings something in.
- A Klipper patch taken from another project keeps its origin in its header
  (`Origin: <repository> <commit>`), in `buildroot/patches/<folder>/klipper/` (`shared/` or
  the printer's folder) like Kiln's own patches, and gets a row here.
- Code only from a repository with a license that allows it (table below). A repository
  without a license gives us facts and ideas, never code.
- Check each piece's own origin, not just the repository's license: zMod is Apache-2.0, but
  parts of it come from GPL projects (its `THIRD_PARTY_LICENSES.txt` lists Klipper, Moonraker,
  GuppyScreen, Fluidd, Mainsail and the AD5M Klipper mod under GPLv3, BusyBox and Buildroot
  under GPLv2). The row names the license of the piece itself.

## Licenses

Kiln OS is GPLv3. What may go where:

| Piece's license | Into Kiln OS's GPLv3 code (Klipper, Moonraker, tools, scripts) | Into the kernel (GPLv2 only) and U-Boot patches |
|---|---|---|
| GPLv3, GPLv3+ | Yes | No |
| GPLv2+ | Yes, as GPLv3 | Yes |
| GPLv2 only | No | Yes |
| Apache-2.0 (zMod's own code) | Yes, keeping the Apache notice | **No**: Apache-2.0 and GPLv2 don't mix |
| MIT, BSD | Yes, keeping the notice | Yes, keeping the notice |
| No license | No (facts and ideas only) | No |

Apache-2.0 code taken into a GPLv3 file keeps its copyright line and a note of the Apache-2.0
license at the top of the file, and says that the file was changed (Apache-2.0 section 4). The
whole file is then distributed under GPLv3. zMod has no NOTICE file to carry along; if a later
version adds one, its text goes with the code.
- When a borrowed fact has been checked on our own unit, say so in its row. When borrowed code
  has been rewritten until nothing of it is left, move its row to "No longer used".

## Sources

| Short name | What | License |
|---|---|---|
| zMod | Mod for the Adventurer 5M, AD5X and Creator 5 Pro: [github.com/ghzserg/zmod](https://github.com/ghzserg/zmod) | Apache-2.0 for its own code; parts from other projects keep theirs |
| Kalico | Klipper fork: [github.com/KalicoCrew/kalico](https://github.com/KalicoCrew/kalico) | GPL-3.0 |
| OpenCreator Kalico | OpenCreator's Kalico, with the GD32H7 port, the Creator 5 board layers and its motor control: [github.com/FlashForge-C5-Modding-Group/kalico](https://github.com/FlashForge-C5-Modding-Group/kalico) | GPL-3.0 |
| OpenCreator | Creator 5 / 5 Pro custom firmware: [github.com/FlashForge-C5-Modding-Group/OpenCreator](https://github.com/FlashForge-C5-Modding-Group/OpenCreator), docs at [opencreatorcfw.github.io](https://opencreatorcfw.github.io/) | No license: facts only |

## Code and configuration

Nothing yet.

| Kiln OS file | Printer | From (repository, path, commit) | License | Changes |
|---|---|---|---|---|

## Facts

Hardware facts in the docs that come from another project and are not yet checked on our
own units.

| Fact | Printer | Used in | From | Checked on our unit |
|---|---|---|---|---|
| Main MCU is a GD32H737VGT6 (stock firmware calls itself `gd32h757zg`) | Creator 5 | [hardware.md](creator5/hardware.md) §1, §7 | [OpenCreator hardware page](https://opencreatorcfw.github.io/reference/architecture/hardware/), read 2026-12-08 | No |
| Toolhead and heater boards are N32G455, the level board an N32G430 | Creator 5 | [hardware.md](creator5/hardware.md) §1, [stock-klipper.md](creator5/stock-klipper.md) | same | No |
| The three small boards keep Flashforge's boot stage after every reset until released | Creator 5 | [stock-klipper.md](creator5/stock-klipper.md) | same | No |
| The main board's bootloader is the chip's ROM, entered with BOOT0 on SoC GPIO 50 and reset on GPIO 49 | Creator 5 | (not yet used) | same | No |
| The main board drives the X/Y/Z windings directly from timer channels, 20 kHz loop, PI current control | Creator 5 | [hardware.md](creator5/hardware.md) §7 | [OpenCreator motor control page](https://opencreatorcfw.github.io/reference/architecture/motor-control/), read 2026-12-08 | No |
| The main board firmware's stall flags are the virtual pins PJ3, PJ7 and PJ11 (stock's pin aliases name them the X, Y and Z endstops) | Creator 5 | [klipper.md](creator5/klipper.md), `klipper/creator5/extras/creator5_mclib.py` (refuses them as endstops) | OpenCreator Kalico, `src/stm32/c5_mainboardgd_gpio.c` at efc2583b | No |

## No longer used

Nothing yet.
