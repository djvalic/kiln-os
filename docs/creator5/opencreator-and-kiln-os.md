# OpenCreator and Kiln OS

Both projects aim at an open Klipper setup for the Flashforge Creator 5 and Creator 5 Pro. They
take different routes:

- **OpenCreator builds on Kalico**, a Klipper fork, and runs its own firmware on all four boards
  today, the main board's motor control included.
- **Kiln OS keeps mainline Klipper** with a few patches, keeps Flashforge's main board firmware
  for now, and is writing its own motor control on an open library.

This page explains what that means in practice, and how much Kiln OS owes to OpenCreator. Kiln
OS on the Creator 5 is in bring-up: it doesn't print yet ([README.md](README.md)).

> Neither project is affiliated with or endorsed by Flashforge. Both change the printer's
> software and board firmware. Use either at your own risk. This page describes what each
> project does; it makes no promise about how either behaves on your printer.

**As of 2026-12-08.** Kiln OS side: this tree at `4ded930`. Read for this page: OpenCreator's Kalico fork,
[FlashForge-C5-Modding-Group/kalico](https://github.com/FlashForge-C5-Modding-Group/kalico),
branch `something` at `a369eaad` (2026-12-07, `git describe`: `v2026.12.00-214-ga369eaad`).
Paths below marked "OC" are in that tree, at that commit. The facts from OpenCreator's
documentation site are the ones [../borrowed.md](../borrowed.md) lists, with its dates. The
[OpenCreator repository](https://github.com/FlashForge-C5-Modding-Group/OpenCreator) itself (its
installer and system files) was not read for this page, so nothing here describes them beyond
what the Kalico tree says about them.

## What Kiln OS owes to OpenCreator

Kiln OS's Creator 5 port would be much further behind without OpenCreator, by the
FlashForge-C5-Modding-Group. Before Kiln OS looked at this printer, OpenCreator had already
shown that every board in it, the main board with its motor control included, can run firmware
built from Klipper's sources, and it had worked out and written down how the hardware is put
together. Much of what Kiln's Creator 5 docs say about the hardware starts from there.

What Kiln OS uses, each listed with its source in [../borrowed.md](../borrowed.md) "Facts":

- **Which chip is where.** The main board's GD32H737VGT6 (OC `src/stm32/Kconfig`,
  `MACH_GD32H737VGT6`), the N32G455 on the toolhead and heater boards, and the N32G430 on the level
  board, from OpenCreator's hardware page. Kiln's [hardware.md](hardware.md) names each chip
  after OpenCreator, except the main board chip: its marking on our unit reads GD32H757VMT6
  (LQFP100), and Kiln names it so ([hardware.md](hardware.md) §12).
- **How the main board is reset and flashed.** The ROM boot loader, BOOT0 on X2600 GPIO 50 and
  NRST on GPIO 49. Kiln's main board reset guard and its planned flasher are built on these
  numbers ([mainboard-firmware.md](mainboard-firmware.md), "Stage S").
- **How the motors are driven.** The main board drives the X, Y and Z windings itself from timer
  channels, with a 20 kHz loop and PI current control (OpenCreator's motor control page); the
  timers and pins (TIMER3 on PB6-PB9, TIMER7 on PC6-PC9, TIMER1 on PA0-PA3), the current sense
  inputs (PB1/PB0, PC5/PC4, PA7/PA6) and the 25 MHz crystal (OC `src/stm32/c5_mainboardgd.c`,
  `src/stm32/gd32h7.c`). This is the base of Kiln's motor control plan
  ([mainboard-firmware.md](mainboard-firmware.md) §2.2).
- **The stall flags.** The virtual pins PJ3, PJ7 and PJ11 (OC
  `src/stm32/c5_mainboardgd_gpio.c`). Kiln's `creator5_mclib` knows them from this
  ([klipper.md](klipper.md)).
- **The toolhead and heater boards.** Their 12 MHz crystal, USART1, flash sizes, the application
  at 0x08010000 and 128 KiB RAM (OC `src/stm32/Kconfig`, the board profiles in
  `scripts/build_c5_update.py`). Kiln's mainline builds for these boards use them
  ([board-firmware.md](board-firmware.md) §1).
- **The flashing tool.** That the Creator 5's `IAPCommand` is the same file as the AD5X's (its
  checksum in OC `scripts/build_c5_update.py`), so Kiln's AD5X flashing protocol applies
  ([board-firmware.md](board-firmware.md) §5.1).
- **Values known to work.** OpenCreator's GD32H7 port is Kiln's reference for the clock, cache
  and memory settings its own chip layer has to get right
  ([mainboard-firmware.md](mainboard-firmware.md) §4.2), and its tree showed how a C++ library's
  start-up code fits a Klipper build ([simplefoc.md](simplefoc.md) §4).

Kiln OS takes facts from OpenCreator, not code; each one is a row in
[../borrowed.md](../borrowed.md), with whether we have checked it on our own unit yet. Most of
them we haven't: until we do, OpenCreator's work is what they rest on.

## The core difference

| | OpenCreator | Kiln OS |
|---|---|---|
| Klipper | Kalico (a Klipper fork), with Creator 5 support in Klipper's core files and in its own modules (OC `README.md`, the files in the table below) | Mainline Klipper at a pinned commit (`buildroot/package/klipper/klipper.mk`) plus a few patches shared with the AD5X (`buildroot/patches/shared/klipper/`) and one of the Creator 5's (`buildroot/patches/creator5/klipper/`); Creator 5 code as separate modules in `klipper/creator5/extras/`, installed on the Creator 5 image only ([klipper.md](klipper.md)) |
| Main board firmware | Its own Kalico build on the GD32H7, with motor control that follows the stock motor library (`mclib`): OC `src/c5_mclib.c`, `klippy/extras/mclib.py`, tuning in `docs/Creator5_Motor_Tuning.md` | Flashforge's firmware for now, with a host-side reset guard ("stage S"). Its own firmware is planned: mainline Klipper with motor control written on SimpleFOC (MIT) from documented facts ([mainboard-firmware.md](mainboard-firmware.md), [simplefoc.md](simplefoc.md)) |
| Other boards | Kalico on the toolhead, heater and level boards (OC `docs/Creator5_Updates.md`) | Mainline Klipper for the toolhead, heater and level boards, built but not flashed ([board-firmware.md](board-firmware.md)) |
| Source tree | A Kalico fork for the firmware and Klipper; the OpenCreator repository for the rest | One tree for the AD5X and the Creator 5: shared code plus per-printer folders (`buildroot/patches/{shared,ad5x,creator5}/`, `klipper/creator5/`, `docs/creator5/`) |
| Install | Update packages in Flashforge's USB update format, one per model, with all four boards' firmware; installed by OpenCreator's installer or from USB as a stock update (OC `docs/Creator5_Updates.md`, `scripts/build_c5_update.py`) | A design, not installable yet: stock kept in slot A, Kiln OS in slot B, try-once starts, an installer that runs on stock ([install.md](install.md)). Today Kiln OS runs only from a USB stick for bring-up ([bring-up.md](bring-up.md)) |
| Prints today | Yes | No: Kiln's Klipper stays off on the Creator 5, and the main board's motors don't move under Kiln OS yet ([klipper.md](klipper.md)) |

## Where OpenCreator is the better fit

- **You want to print with an open firmware now.** OpenCreator runs the whole printer: motors,
  tool changes, probing, heaters. Kiln OS on the Creator 5 is in bring-up and can't print.
- **You want open firmware on the main board today.** OpenCreator replaces all four boards'
  firmware now. Kiln OS keeps Flashforge's main board firmware until its own motor control is
  done, which its plan puts at several months of work ([mainboard-firmware.md](mainboard-firmware.md) §7).
- **You want its features.** Among them: Anycubic ACE support with fallback and multiplexing
  (OC `docs/Creator5_ACE_Fallback.md`, `docs/Creator5_ACE_Multiplex.md`), power-loss recovery
  (OC `klippy/extras/power_loss_recovery.py`), skipped-step detection (OC
  `klippy/extras/c5_motion_guard.py`), motor tuning tools (feedforward, current bandwidth,
  ripple measurement: OC `docs/Creator5_Motor_Tuning.md`), and Kalico's own additions (OC
  `README.md`).
- **You want the motor control to behave like stock, then tune it.** OpenCreator's motor control
  starts from stock's behavior and parameters and adds tuning on top. Kiln's will be its own
  design, with its own commands and units, tested in stages.

## Where Kiln OS differs

"OC" paths are in OpenCreator's Kalico tree at `a369eaad`. Kiln's state is as its linked page
says; most of Kiln's Creator 5 work is a plan or a draft.

| Topic | OpenCreator | Kiln OS |
|---|---|---|
| Where printer code lives | Creator 5 changes in Klipper's core files, among them `src/sched.c`, `src/stepper.c`, `src/basecmd.c` (move pool of 4096 for every board), `klippy/gcode.py`, `klippy/toolhead.py`, `klippy/stepper.py`, `klippy/extras/gcode_move.py`, `klippy/extras/virtual_sdcard.py`, `klippy/extras/tmc.py`, `klippy/extras/homing.py` | Mainline's core unchanged apart from the shared patches and one Creator 5 host patch (`probe_eddy_current` takes its sensor from a module); Creator 5 code in its own modules and patch folders (`klipper/creator5/extras/`, `buildroot/patches/creator5/`, `klipper/mcu-patches/creator5/`), kept out of the AD5X image ([klipper.md](klipper.md) "Layout", [../../buildroot/patches/README.md](../../buildroot/patches/README.md)) |
| Main board motor control | Follows stock's motor library and its parameters (OC `src/c5_mclib.c`, `klippy/extras/mclib.py`); adds feedforward (off by default), a current bandwidth setting and ripple correction (OC `docs/Creator5_Motor_Tuning.md`, `klippy/extras/mclib_ripple.py`) | Stock firmware for now, set up by Kiln's own `creator5_mclib`. Planned: SimpleFOC as a pinned dependency, with Kiln's own power stage, supervisor and commands, in stages A to E; so far a host simulation and a Cortex-M7 build with an emulated cost, not run on the board ([mainboard-firmware.md](mainboard-firmware.md) §4-5, [simplefoc.md](simplefoc.md)) |
| A hung or faulted main board | Its firmware runs the GD32's watchdog (OC `src/stm32/gd32h7_watchdog.c`); its CPU fault handlers turn the motor PWM off and leave the board to the watchdog, and a stalled main loop is reported to the host (OC `src/stm32/c5_mainboardgd_fault.c`); a shutdown turns the motor PWM off (`c5_mainboardgd_shutdown` in OC `src/stm32/c5_mainboardgd.c`) | The stock firmware has no watchdog, per published analysis. Kiln's host pulses NRST when Klipper loses the main board (about 5 s), at most once per 30 s, and once at every start; `MAINBOARD_RESET` by hand. Implemented, not yet verified on hardware. No heater is configured on the main board meanwhile ([mainboard-firmware.md](mainboard-firmware.md) "Stage S", [klipper.md](klipper.md) "The main board limits") |
| Motor current limits | `run_current` and `MCLIB_SET_CURRENT` accept up to 4 A (`MAX_CURRENT` in OC `klippy/extras/mclib.py`) | `creator5_mclib` caps run current at 2.0 A for X and Y, 1.5 A for Z, at config and at run time; the planned firmware checks its own limit too ([klipper.md](klipper.md), [mainboard-firmware.md](mainboard-firmware.md) §4.4) |
| Late timers ("Timer too close") | A timer scheduled in the past runs 2 µs later instead of shutting the board down; the count is reported at most once a second (OC `src/sched.c`, `late_timer_task`). This is in the shared scheduler, so it applies to every board built from the tree | Mainline's behavior on the boards Kiln builds: "Timer too close" shuts the board down. The stock main board firmware moves a late output request 5 ms ahead ([klipper.md](klipper.md) "The main board limits", [board-firmware.md](board-firmware.md) §4) |
| Probing errors | `probing_move` gains two options (OC `klippy/extras/homing.py`): `safe_mode` returns a position of 9999 instead of raising a probing error (off by default), and `rase=False` turns off "Probe triggered prior to movement", reporting 9999 instead; `klippy/extras/e_stop.py` uses the second | Mainline's `probing_move`, unchanged: a probing error stops the command ([../../buildroot/patches/shared/klipper/](../../buildroot/patches/shared/klipper/) has no change to it) |
| Pause and resume | `PAUSE` parks at the purge spot; `RESUME` reheats, purges 20 mm there, runs the part fan a few seconds, leaves along X and puts the retract back before the print (OC `mainsail.cfg`) | The same steps: park at the purge spot, then on `RESUME` a 20 mm purge, 3 s of part fan, out along X, the retract put back over the print (`klipper/creator5/print.cfg`, `_KILN_RESUME_PURGE`) |
| Power-loss recovery | Resume by hand (`RECOVER_PRINT`). While a resume is pending, `keep_bed_hot` (default on) heats the bed to the print's target from Klipper's start and sets it again every 15 s, until the print is resumed or discarded (OC `klippy/extras/power_loss_recovery.py`) | None on the Creator 5 yet. On the AD5X, resume by hand (`RESUME_INTERRUPTED CONFIRM=1`); the bed is heated once the resume is confirmed, not while it waits (`klipper/common/extras/ad5x_resume.py`, [../deviations-from-stock.md](../deviations-from-stock.md) "Power-loss recovery") |
| Skipped steps and stalls | `c5_motion_guard` watches the main board's slip and stall reports; once configured it is on by default, with action `warn` (or `pause`), not during homing (OC `klippy/extras/c5_motion_guard.py`) | Nothing yet. Stall detection is off (`stallthrs` 0) and the stall pins are refused as endstops ([klipper.md](klipper.md)); stall detection is stage D of the firmware plan ([mainboard-firmware.md](mainboard-firmware.md)) |
| Tool changes | `creator5_toolchanger`, called from the core `gcode_move.py` (OC `klippy/extras/creator5_toolchanger.py`); AFC's tool changer support (OC `klippy/extras/AFC_Toolchanger.py`) | `creator5_toolchange` (`SELECT_TOOL`, `UNSELECT_TOOL`, `T0`-`T3`), off and a dry run by default: it logs the planned moves instead of making them. The dock positions come from each printer's stock calibration (`extruder.json`, imported into `unit.cfg`) and the moves follow stock's observed sequence; the grip motor's sequence is not checked yet; `toolchanger.cfg` is not included by `printer.cfg`. Untested on a printer. HelixScreen shows it as a tool changer (patch `0124`) ([klipper.md](klipper.md) "Tool change", [screen.md](screen.md)) |
| Bed probe | Eddy detection in the toolhead and level board firmware (OC `src/c5_eboard.c`, `src/c5_levelboard.c`) | Level board: Kiln's firmware counts the probe's oscillator (`klipper/mcu-patches/creator5/0009`) and `creator5_eddy` hands the counts to mainline's `probe_eddy_current`; which mode fits the probe is not verified. Toolhead probe: on Kiln's toolhead firmware, the board counts the pin's oscillator (MCU patch 0018) and the host module `creator5_pin_probe` arms mainline's `trigger_analog` at the rest frequency plus a fixed rise before each move; Z homes and probes on it (checked on the unit 2026-12-12). `probe-stock.cfg` while the toolhead runs stock firmware (`creator5_stock_probe`) ([board-firmware.md](board-firmware.md) §6, [klipper.md](klipper.md)) |
| Small boards' firmware | Kalico for the toolhead, heater and level boards (with an N32G430 port: OC `src/stm32/n32g430*`), built and packaged together (OC `scripts/build_c5_update.py`) | Mainline Klipper for the toolhead, heater and level boards (Kiln's own N32G430 support: `klipper/mcu-patches/creator5/`), built, not flashed ([board-firmware.md](board-firmware.md)) |
| Filament units | Anycubic ACE through AFC, with fallback when none is plugged in and several lanes per head (OC `klippy/extras/AFC_ACE*.py`, `docs/Creator5_ACE_*.md`) | None on the Creator 5 |
| Install and updates | Stock-format USB update packages, one per model, with all four boards' firmware; board images also flashed live from the running system (OC `docs/Creator5_Updates.md`) | Design only: A/B slots with stock kept in slot A, try-once starts, an installer on stock, whole-image updates later as on the AD5X ([install.md](install.md)). At first boot Kiln reads stock's calibration from userdata, numbers only: tool positions, Z offsets and hotend PID values into `unit.cfg`, the bed mesh and input shaper into `printer.cfg`'s `SAVE_CONFIG` block (`ad5x-unit-cfg --printer creator5`, run by `S05kiln-data`) ([start-scripts.md](start-scripts.md)) |
| Linux system and screen | Not covered by the tree read for this page | Kiln's own 6.6 kernel and Buildroot image, started by chainload from stock today; HelixScreen with Creator 5 patches ([bring-up.md](bring-up.md), [screen.md](screen.md)) |
| Printers | Creator 5 and Creator 5 Pro (one package each) | Creator 5 and 5 Pro in one image, the model found at start ([model-detection.md](model-detection.md)); the AD5X from the same tree |

## Which one to choose

Choose **OpenCreator** to print on a Creator 5 or 5 Pro with open firmware today, with open
firmware on every board now, and with its features (ACE support, power-loss recovery, motor
tuning).

**Kiln OS** is not a choice for printing on a Creator 5 yet. Follow it if you want the Creator 5
on mainline Klipper, in the same system as the AD5X, with its own motor control on SimpleFOC; or
help with the bring-up. Expect to be an early tester, at your own risk.

## Keeping this page current

Update this page, and its "As of" line, when:

- a Kiln OS change touches a topic in the tables above on the Creator 5 (the Klipper base, the
  main board firmware or motor control, the reset guard, current limits, power-loss recovery,
  skipped-step detection, tool changes, the probe, the small boards' firmware, filament units,
  the stock calibration import,
  install or updates), in the same commit;
- OpenCreator publishes a new release, or its Kalico tree changes a behavior listed here: read
  the OC paths cited again at the new commit, and update the commit at the top.

Keep it to what each project does, with a path or a link for every claim. Facts taken from
OpenCreator also get their row in [../borrowed.md](../borrowed.md).

## Links

- OpenCreator: <https://github.com/FlashForge-C5-Modding-Group/OpenCreator>, its Kalico fork
  <https://github.com/FlashForge-C5-Modding-Group/kalico>, docs <https://opencreatorcfw.github.io/>
- Kalico: <https://github.com/KalicoCrew/kalico>
- Kiln OS on the Creator 5: [README.md](README.md); what it takes from other projects:
  [../borrowed.md](../borrowed.md); the AD5X counterpart of this page:
  [../zmod-and-kiln-os.md](../zmod-and-kiln-os.md)
