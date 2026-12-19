# Kiln OS on the Flashforge Creator 5 / 5 Pro

One printer for Kiln OS: the Creator 5 Pro is a Creator 5 with extras (enclosure, chamber heater
and fans), which the image is to find at run time and switch off when they aren't fitted. One
image, one name (`creator5`) for folders, board and kernel. The unit tested here is a Creator 5 Pro.

**State: experimental, not usable yet.** The port has started: the hardware is being documented and the stock
system backed up. Nothing of Kiln OS runs on a Creator 5 yet. Don't install anything from
this folder on a printer you rely on.

The Creator 5 is built on the same Ingenic X2600 as the AD5X, so most of Kiln OS (kernel,
Buildroot image, Moonraker, HelixScreen, the plugin system, the update and recovery design)
carries over. The motion side doesn't: the printer is a four-tool changer, and its main board
MCU drives the motors with Flashforge's own motor control.

| Page | What it has |
|---|---|
| [hardware.md](hardware.md) | Boards, MCUs, serial ports, pins, USB, display, touch |
| [tool-alignment.md](tool-alignment.md) | The Pro's alignment bowl: the sensor, stock's calibration routine and its factory runs on our unit, Kiln's `creator5_tool_align` |
| [emmc-layout.md](emmc-layout.md) | Stock eMMC partitions, boot chain and update mechanism, the backup |
| [stock-klipper.md](stock-klipper.md) | Stock Klipper configuration and Flashforge's modules, and what each needs on mainline |
| [port-kit.md](port-kit.md) | The device profile (`buildroot/board/creator5/device.toml`) in djvalic's kiln-port-kit format; what of the kit fits this tree |
| [bring-up.md](bring-up.md) | Testing Kiln's kernel from RAM: the safety design (no motors, no heaters, no eMMC writes, watchdog back to stock), the pieces, how to run it, the log |
| [screen.md](screen.md) | HelixScreen on the Creator 5: what upstream already knows, what the draft config showed, Kiln's patches (presets, model, home layout), the tool changer UI still to do, test steps |
| [model-detection.md](model-detection.md) | How the image tells the Creator 5 from the 5 Pro and finds the extras at every start (`kiln-model`): the signals, their order, the files, who reads them |
| [install.md](install.md) | Design for installing Kiln OS on the eMMC: the slot layout, the install path from stock and every eMMC write, the way back, updates, a half-finished install, what becomes per-printer, the open questions and experiments; the read-only eMMC inspector |
| [start-scripts.md](start-scripts.md) | Kiln OS's start-up scripts: which are the AD5X's alone (skipped on the Creator 5 by `lib/printer.sh`), which run on both, what an installed Creator 5 still needs |
| [plugins.md](plugins.md) | Plugins on the Creator 5: the plugin manager from Kiln's core `kiln.cfg`, the root agent's device mode, which catalog plugins fit and how the AD5X's are kept off, the on-printer test steps |
| [klipper.md](klipper.md) | The draft Klipper config (`klipper/creator5/`) and `creator5_mclib`, the main board's motor setup: what came from stock, what is left out, open questions, test order |
| [board-firmware.md](board-firmware.md) | Kiln's mainline Klipper firmware for the heater, toolhead and level boards: configs, the build, what Klipper gains and loses, the flashing plan and order, recovery; the level board's N32G430 support and its probe counter, as a `probe_eddy_current` sensor |
| [mainboard-firmware.md](mainboard-firmware.md) | Plan for Kiln's own GD32H7 firmware and open motor control, and stage A's status (chip layer built, not flashed): what is known and unknown about the main board, safe ways to find the rest, stages with exit criteria, safety design, effort |
| [mainboard-dump.md](mainboard-dump.md) | `mainboard-dump.py`: the read-only register dump of the main board's GD32H7 through stock's `debug_read` (method M2): what it reads, what it never reads and why, how to run it, how the results answer the plan's unknowns |
| [simplefoc.md](simplefoc.md) | SimpleFOC as the motor control dependency: pinned versions, the shim that builds it without Arduino, the host simulation of a hybrid stepper, the observer gap, the MIT patches |
| [stagec.md](stagec.md) | Stage C in simulation: the sensorless closed loop as a hybrid with stage B's open loop, identification and online estimation, stall detection, speed limits on 24 V, robustness, the bench comparison plan against stock |
| [acceleration-30k.md](acceleration-30k.md) | Why 30,000 mm/s² at 600 mm/s is past the drive's voltage on diagonals, what the bench showed with and without a tool, the options, and what Kiln ships: a limit per motor (Kalico's `limited_corexy`) at 30,000 mm/s² with an input shaper |
| [ripple-calibration.md](ripple-calibration.md) | Motor ripple calibration for owners: what the correction does, the terms Kiln ships, which accelerometer for which motor (toolhead for X/Y, one on the bed for Z), measuring, calibrating, saving and going back to the defaults |
| [foc-tuning-guide.md](foc-tuning-guide.md) | Tuning software FOC on another printer: the bring-up order, what to measure, the lessons from this port (drive voltage, sense settle and offset, code in ITCM, belt and gains, the R and dead-time fit, field weakening), the bench procedure, a checklist |
| [shared-with-ad5x.md](shared-with-ad5x.md) | What the port shares with the AD5X, layer by layer (build, patches, kernels, start-up, identity, API, screen, Klipper, MCUs, tests, docs): shared, per printer or separate, with paths and patch counts; the next sharing candidates |
| [opencreator-and-kiln-os.md](opencreator-and-kiln-os.md) | OpenCreator and Kiln OS on the Creator 5: what Kiln owes it, the difference in approach, where each fits, how they differ topic by topic |
| [feature-gaps.md](feature-gaps.md) | What stock and OpenCreator offer that the port doesn't yet, area by area: Kiln's state, size and dependencies per feature, the top 10 to tackle |
| [../borrowed.md](../borrowed.md) | Everything Kiln OS takes from other projects (zMod, Kalico, OpenCreator): code, configuration, facts |

## What differs from the AD5X

| | AD5X | Creator 5 |
|---|---|---|
| Main MCU | N32G455 (mainline Klipper) | GD32H7 (no mainline target), runs the motor control itself |
| Motor drivers | TMC2209 | None for X/Y/Z: field-oriented control in the GD32 |
| Toolhead | One nozzle; the IFS feeds four filaments into it | Four tools in docks, picked up by the carriage; one extruder motor on the carriage |
| Other MCUs | Toolhead board, IFS, weighing board | Toolhead board, heater board (four hotends), level board (N32G455, N32G455, N32G430) |
| Chamber | Not heated | Heater, four fans, light, doors |
| Probe | Bed weighing (load cells) | A pin on the toolhead read by an LC sensor (stock's `[probe]`, virtual `eboard:PG0`); on the Pro, a tool alignment bowl under the plate (level board) |
| Network | Wi-Fi and Ethernet | Wi-Fi only (RTL8821CU) |
| Display | LVDS panel, TSC2007 touch | 7-inch 800 x 480, Goodix GT9xx touch |

## The plan

Decided with the maintainer on 2026-12-08:

- **Fully open motion.** Klipper firmware built from open source on every board, with open
  motor control in place of Flashforge's. No closed firmware stays on the printer.
- **Careful.** Every step is tested from RAM, a USB stick or the spare boot slot before anything
  permanent is written; the eMMC is backed up first; every MCU flash is a separate, confirmed
  step.

Order:

1. **Document and back up** (now): this folder; a full eMMC backup of the stock system.
2. **Kiln OS boots.** A device tree for Kiln's 6.6 kernel (serial ports, eMMC, USB, Wi-Fi,
   display, touch, sound), booted without writing to the eMMC first, then installed in the same
   A/B scheme as the AD5X's.
3. **The three small boards on open Klipper firmware.** Heaters, fans, sensors, docks, probe,
   accelerometer; a mainline configuration for the tool changer (one extruder motor, four
   heaters, tool pick-up and drop-off macros).
4. **The GD32H7.** Kiln writes its own main board firmware as patches on mainline Klipper:
   the chip layer from GigaDevice's manuals (stage A), then motor control on SimpleFOC (MIT)
   from facts about the board (stage B), with a host-side reset guard for the stock firmware
   meanwhile (stage S): [mainboard-firmware.md](mainboard-firmware.md),
   [simplefoc.md](simplefoc.md). OpenCreator's Kalico fork
   ([FlashForge-C5-Modding-Group/kalico](https://github.com/FlashForge-C5-Modding-Group/kalico))
   has its own GD32H7 port and motor control; Kiln takes facts from it, not code
   ([../borrowed.md](../borrowed.md), [opencreator-and-kiln-os.md](opencreator-and-kiln-os.md)).
   The motors don't move under Kiln OS until stage B is done.
   Since the review of OpenCreator's code, the plan is narrower: its motor control looks derived
   from Flashforge's binary and is not used, and the chip layer is our own too, with OpenCreator's
   board facts checked on our unit ([mainboard-firmware.md](mainboard-firmware.md)).
   Stage A's chip layer (MCU patches 0010 and 0011: clocks, serial, ADC, watchdog, motor
   outputs held off) is written and builds; nothing is flashed yet.
5. **Probe and calibration** on mainline: the eddy probe, bed mesh, input shaper, tool offsets.
   The level board has a firmware and host side, built and tested offline only
   ([board-firmware.md](board-firmware.md) section 6); its sensor turned out to be the tool
   alignment bowl's, not a bed probe ([hardware.md](hardware.md) section 10).

Until step 4 is done, a Creator 5 can't print under Kiln OS.
