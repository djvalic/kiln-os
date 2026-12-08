# Kiln OS on the Flashforge Creator 5 Pro

**State: not usable yet.** The port has started: the hardware is being documented and the stock
system backed up. Nothing of Kiln OS runs on a Creator 5 Pro yet. Don't install anything from
this folder on a printer you rely on.

The Creator 5 Pro is built on the same Ingenic X2600 as the AD5X, so most of Kiln OS (kernel,
Buildroot image, Moonraker, HelixScreen, the plugin system, the update and recovery design)
carries over. The motion side doesn't: the printer is a four-tool changer, and its main board
MCU drives the motors with Flashforge's own motor control.

| Page | What it has |
|---|---|
| [hardware.md](hardware.md) | Boards, MCUs, serial ports, pins, USB, display, touch |
| [emmc-layout.md](emmc-layout.md) | Stock eMMC partitions, boot chain and update mechanism, the backup |
| [stock-klipper.md](stock-klipper.md) | Stock Klipper configuration and Flashforge's modules, and what each needs on mainline |

## What differs from the AD5X

| | AD5X | Creator 5 Pro |
|---|---|---|
| Main MCU | N32G455 (mainline Klipper) | GD32H757ZG (no mainline target), runs the motor control itself |
| Motor drivers | TMC2209 | None for X/Y/Z: field-oriented control in the GD32 |
| Toolhead | One nozzle; the IFS feeds four filaments into it | Four tools in docks, picked up by the carriage; one extruder motor on the carriage |
| Other MCUs | Toolhead board, IFS, weighing board | Toolhead board, heater board (four hotends), level board (all STM32F103) |
| Chamber | Not heated | Heater, four fans, light, doors |
| Probe | Bed weighing (load cells) | Eddy current (toolhead and level board) |
| Network | Wi-Fi and Ethernet | Wi-Fi only (RTL8821CU) |
| Display | LVDS panel, TSC2007 touch | 7-inch 800 x 480, Goodix GT9xx touch |
| eMMC layout | | A/B kernel and root partitions in stock (see [emmc-layout.md](emmc-layout.md)) |

## The plan

Decided with the maintainer on 2026-12-08:

- **Fully open motion.** Mainline Klipper on every board, including a new Klipper port to the
  GD32H757 with our own motor control in place of Flashforge's. No closed firmware stays on
  the printer.
- **Careful.** Every step is tested from RAM, a USB stick or the spare boot slot before anything
  permanent is written; the eMMC is backed up first; every MCU flash is a separate, confirmed
  step.

Order:

1. **Document and back up** (now): this folder; a full eMMC backup of the stock system.
2. **Kiln OS boots.** A device tree for Kiln's 6.6 kernel (serial ports, eMMC, USB, Wi-Fi,
   display, touch, sound), booted without writing to the eMMC first, then installed in the same
   A/B scheme as the AD5X's.
3. **The three STM32F103 boards on mainline Klipper.** Heaters, fans, sensors, docks, probe,
   accelerometer; a mainline configuration for the tool changer (one extruder motor, four
   heaters, tool pick-up and drop-off macros).
4. **The GD32H757 port.** Klipper's STM32H7 code adapted to the GD32H7, then our own motor
   control: current sensing, a current loop and microstepping for the X, Y and Z motors. The
   power stage has to be worked out from the board first (hardware.md, "Still open"). This is
   the long part, and the motors don't move under Kiln OS until it is done.
5. **Probe and calibration** on mainline: the eddy probe, bed mesh, input shaper, tool offsets.

Until step 4 is done, a Creator 5 Pro can't print under Kiln OS.
