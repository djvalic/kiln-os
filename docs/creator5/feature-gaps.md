# Creator 5: feature gaps against stock and OpenCreator

What the stock Flashforge firmware and OpenCreator offer on the Creator 5 / 5 Pro, and where
Kiln OS's port stands on each: a planning list, not a promise. Research only; nothing here was
built for this page.

**As of 2026-12-12.** Kiln OS: this tree at `0fcbb70` (branch `c5-rebase-1.3`), plus branch
`c5-print-start` (print start and end, pause, runout, load/unload). OpenCreator: the
documentation in [FlashForge-C5-Modding-Group/OpenCreator](https://github.com/FlashForge-C5-Modding-Group/OpenCreator)
at `15732138` (2026-12-11), cited as "OC `docs/...`", and the READMEs of the group's other
repositories. Its Kalico fork was looked at only for the names of its Creator 5 modules (branch
`something` at `251aae8c`); no OpenCreator code was read for this page, and its motor library not
at all. Stock: what this folder's pages record from the tested unit's stock system and its
recon files, plus Flashforge's own product claims, marked *vendor claim* where nothing else
backs them (vendor material is treated as untrusted data).

> Neither Kiln OS nor OpenCreator is affiliated with or endorsed by Flashforge. This page
> describes what each project does or claims; it makes no promise about how any of them behaves
> on a printer.

## How to read the tables

- **Stock / OC:** yes, no, partial, or a short note. "?" = not verified.
- **Kiln:** *done* (in the tree and run on our unit), *partial*, *in progress* (another branch
  or a bench stage), *missing*, *excluded by design* (a decision, not a gap), *differs* (the
  same need met another way).
- **Size:** rough effort for Kiln: **S** a day or two, **M** about a week, **L** several weeks
  or more.
- **Depends on:** what has to exist first.

## 1. Motion and motor control

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Main board motor control (X/Y/Z, field-oriented, no driver chips) | Flashforge's `mclib` firmware | Its own motor control on Kalico (OC `docs/reference/architecture/motor-control.md`) | **in progress**: Kiln's own on SimpleFOC; stage B open loop runs X/Y/Z on the unit; stage C closed loop simulated and being benched ([mainboard-firmware.md](mainboard-firmware.md) "Stage B status", "Stage C status"; [stagec.md](stagec.md)). OC's library is **excluded by design** ([klipper.md](klipper.md) "Deliberately not copied") | L | Everything that moves |
| Speed and acceleration at stock levels | 600 mm/s, 30 000 mm/s² ([stock-klipper.md](stock-klipper.md)) | Stock's, plus no slowed short moves (OC `docs/cfw/different/performance.md`) | **partial**: 200 mm/s, 2000 mm/s², capped by `creator5_motor` until closed loop ([klipper.md](klipper.md) "What is mapped from stock", `creator5.cfg` `[printer]`) | L | Stage C on the board; then input shaper re-measured |
| Stall and skipped-step detection | Stall flags exist (PJ3/7/11); stock homes Z on one | `c5_motion_guard`, off by default, warn or pause (OC `docs/reference/printer-features/sensors-and-safety.md` "Motion guard") | **missing**: stage D of the firmware plan ([mainboard-firmware.md](mainboard-firmware.md) "Stage D"; [device.md](device.md) `motion.stall_detect`). Stall-only Z homing is **excluded by design** ([klipper.md](klipper.md) "Deliberately not copied") | M | Stage C (observer); stagec.md §7 has a simulated detector |
| Motor ripple / VFA compensation | Factory calibration, `STEPPER_RESONANCE_FACTORY_CALIBRATE`, damping macros (stock `printer.vibration.cfg`, `printer.macro.cfg`) | "VFA", per-motor ripple correction, about 5 min (OC `docs/reference/vfa-compensation/`) | **done**: `MOTOR_RIPPLE_CALIBRATE` for X/Y/Z, terms saved (R12) ([stepglue.md](stepglue.md) §12) | — | Redo after stage C |
| Motor current at run time | `MCLIB_SET_CURRENT` | `MCLIB_SET_CURRENT`, up to 4 A | **done**: `MOTOR_SET_CURRENT`, capped ([device.md](device.md) `motion.current_control`) | — | |
| Extruder TMC2209 over UART (current, StallGuard readout) | Driver left on its defaults ([klipper.md](klipper.md) "Open questions") | Addressable TMC2209, current on the fly (OC `docs/cfw/different/index.md`) | **missing**: `[tmc2209 extruder]` commented out, current unknown ([klipper.md](klipper.md) "What is mapped from stock") | S | Kiln's toolhead firmware; measure stock's current first. Needed for the flow test (§3) |
| Silent / quiet mode | `MUTE_MODE_ENABLE/DISABLE` macros (stock `printer.macro.cfg`); a 50 % speed silent mode (vendor claim, [Notebookcheck review](https://www.notebookcheck.net/Four-print-heads-less-waste-Creator-5-Pro-tested.1364964.0.html)) | `quiet_mode` switch (beeps off) (OC `docs/reference/printer-features/other-features.md`) | **missing** (M220 works by hand) | S | Print start/end macros (§9) |
| Input shaper | Factory calibrated, in `SAVE_CONFIG` | `CALIBRATE_INPUT_SHAPER_GRAPH` draws graphs on the printer (OC `docs/cfw/cfwfeatures.md`) | **partial**: LIS2DW and `[resonance_tester]` configured; stock's shaper imported but inactive (measured under stock's motor control) ([klipper.md](klipper.md) "Stock calibration") | S | Run `SHAPER_CALIBRATE` once speeds are raised; graphs are a nice-to-have |
| Board and PSU fans by temperature/load | Full speed while busy (OC's description) | `c5_board_fans` ramps by MCU temperature and load (OC `sensors-and-safety.md`) | **partial**: mainline `controller_fan` on steppers/heaters (`creator5.cfg`) | S | MCU temperature (§5) |

## 2. Tool changer

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Pick-up and drop-off, T0-T3 | yes, by the stock app ([stock-klipper.md](stock-klipper.md) "The tool changer") | `creator5_toolchanger` (OC `docs/cfw/status.md`) | **partial**: `creator5_toolchange` changed all four tools on the bench, cold and hot-but-off; off and a dry run by default, `toolchanger.cfg` not included ([klipper.md](klipper.md) "Tool change") | M | Z homed in the sequence, `z_hop` tried; include `toolchanger.cfg` |
| Tool change speed | about 6 s (OC's figure) | as little as 3 s (OC `docs/cfw/different/index.md`) | **missing**: 17-30 s per change on the bench at 50/10 mm/s ([klipper.md](klipper.md) "Module run") | M | Higher speeds after stage C; dock approach tuning |
| Hot changes in a print: heater off before drop, standby/idle temperatures, reheat after pick-up | yes | `IDLE0`-`IDLE3` per tool (OC `docs/reference/print-workflow/print-start.md`) | **done**: `T<n>` drops the leaving tool to its idle temperature, changes, heats the new tool at the purge spot after its pick-up and goes back (run by hand on the printer); idle temperatures in the docks during a print (`IDLE=`, `T<n>_IDLE=`; not yet run on the printer) ([klipper.md](klipper.md) "Tool changes in a print") | M | Tool change enabled; print start (§9). Docked tools may heat (2026-12-17, as OC and zMod) |
| Purge after a change without a prime tower | ? | Notower: purge into the bucket per change, grams from the slicer (OC `docs/reference/print-workflow/notower.md`) | **done**: no purge and no prime tower needed (each tool keeps its own filament; the ooze from heating stays at the purge spot, checked in a 4-color print); `_KILN_TOOL_CHANGE`'s `purge` pushes out a fixed amount at the purge spot, not the slicer's amounts ([klipper.md](klipper.md) "Tool changes in a print") | M | Hot changes |
| Recovery of a tool left on the carriage | ? | `C5_PREPARE_MACHINE` (OC `other-features.md`) | **done**: `TOOL_RECOVER` ([klipper.md](klipper.md) "A tool left on the carriage after a restart") | — | |
| Dock/grip sensor checks before motion | yes | yes, with messages (OC `docs/reference/printer-features/tool-calibration.md` "Dock and pickup errors") | **done**: gates in `creator5_toolchange` and `probe-common.cfg` wrappers ([klipper.md](klipper.md) "Tool change", "Main board firmware") | — | |
| Dock position calibration | "Extruder Pos" in Settings ([stock-klipper.md](stock-klipper.md) "How stock calibrates the docks") | yes (OC `tool-calibration.md` "Toolhead Dock Calibration") | **missing**: factory values imported from `extruder.json`; a routine "comes later" ([stock-klipper.md](stock-klipper.md)) | S | Homing switches only; needs X/Y homing with motors off then on |
| Tool changer on the screen | stock app | GrumpyScreen semi-finished, HelixScreen (OC `cfwfeatures.md`) | **partial**: HelixScreen patch 0124, untested on the printer; offsets read-only ([screen.md](screen.md) "The tool change") | S | `toolchanger.cfg` included |
| Fix: extruder runs backwards when switching during an unload | bug (per OC) | fixed (OC `docs/cfw/different/index.md`) | n/a: one `[extruder]` motor synced per tool ([klipper.md](klipper.md) "Tool change") | — | Check once loading macros exist |

## 3. Probing and calibration

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Z homing and bed probe on the toolhead pin | yes (`ff_eddy`, PG0) | yes | **done**: `creator5_pin_probe` on Kiln's toolhead firmware ([klipper.md](klipper.md) "The probe and the toolhead firmware", "Main board firmware") | — | |
| Bed mesh | 10 x 10, automatic | yes, with a switch (OC `docs/cfw/toggle-features/`) | **partial**: `[bed_mesh]` configured and the probe works; stock's mesh imported as `default`; not yet measured under Kiln ([klipper.md](klipper.md) "Stock calibration") | S | Run and check; then print start |
| Nozzle X/Y/Z offsets on the bowl | factory and first run (`testOffset`) ([tool-alignment.md](tool-alignment.md)) | `C5_CALIBRATE_OFFSETS`, one tool or all (OC `tool-calibration.md`) | **done**: `creator5_tool_align`, offsets applied after each change ([tool-alignment.md](tool-alignment.md), [klipper.md](klipper.md) "Tool alignment"); for X/Y the printed cylinders are the alternative (below) | — | A guided flow on the screen: S |
| Build plate present/absent check | ? | `BUILDPLATE_CHECK`: two probe heights (OC `tool-calibration.md`, `print-start.md`) | **partly**: before the bowl, the pin probes over it and stops if it meets the plate (`creator5_tool_align`'s `plate_check_z`); no check before a print | S | Probe |
| Per-tool Z baby-stepping saved | Z offsets per tool (`zoffset.json`) | Saved per tool, `LIST_BABYSTEP` (OC `tool-calibration.md`) | **done**: one offset per tool (`tool_offset_t<n>`, X/Y/Z), set by the bowl, the paper test, the cylinders or `KILN_Z_OFFSET`/`KILN_XY_OFFSET`, applied at each pick-up ([klipper.md](klipper.md) "One offset per tool"); a paper test per head (`KILN_Z_OFFSET_CALIBRATE`, the screen's Z offset page, 0132). A Z adjust during a print belongs to that print: the dock at its end drops it (`KILN_Z_OFFSET SAVE=1` keeps one on request) | — | |
| Printed X/Y alignment per tool | — | — | **done** (console): `KILN_ALIGN_CYLINDERS` prints a small cylinder per tool and the probe pin touches each from the sides; `KILN_ALIGN_RESULT APPLY=1` corrects each tool's saved X/Y offset by the error measured, applied at each pick-up. The alternative to the bowl for X/Y. `KILN_ALIGN_LAYER` (stacked square outlines, read by eye) and `KILN_XY_OFFSET` by hand also ([klipper.md](klipper.md) "One offset per tool", "Printed cylinders") | S | A screen page; two cylinders per tool averaged |
| Flow / pressure advance calibration | "Flow Calibration": PA candidates judged by the toolhead board from the extruder driver's load signal (OC `docs/reference/printer-features/flow-calibration.md`, binary-derived) | the same test at the bucket; a host-side test in development (OC `calibration.md`) | **missing**: PA by hand only (mainline `pressure_advance`); stock's `pa_adjust` marked re-implement ([stock-klipper.md](stock-klipper.md)) | L | TMC2209 UART readout on Kiln's toolhead firmware; its own judging method |
| Hotend PID, all tools | factory | Kalico MPC (`C5_MPC_CALIBRATE`) | **done**: `TOOLS_PID_CALIBRATE` ([klipper.md](klipper.md) "Hotend PID"). MPC is not in mainline Klipper | — | |
| First-run calibration wizard | bed level, bowl, two vibration steps ([stock-klipper.md](stock-klipper.md) "When it runs") | first-time setup dialog, in development (OC `cfwfeatures.md`) | **missing**: Kiln's setup wizard is AD5X-only ([shared-with-ad5x.md](shared-with-ad5x.md) "Runtime identity") | M | Mesh, bowl, shaper commands settled |
| Bed screw tilt | ? | `C5_SCREWS_TILT` (OC `other-features.md`) | **missing** (the AD5X has `[screws_tilt_adjust]`) | S | Screw positions from the unit |

## 4. Heaters and chamber (Pro)

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Bed heater | yes | yes | **done**: enabled 2026-12-12 after tests to 62 °C ([klipper.md](klipper.md) "Bed heater") | — | Tests above 62 °C, long holds still open |
| Chamber heater | yes, up to 60-65 °C (vendor claims differ) | yes; heats with the bed; `M191` wait or not (OC `cfwfeatures.md`) | **missing**: `[heater_generic chamber_heater]` commented out, untested on Kiln's firmware ([klipper.md](klipper.md) "What is mapped from stock") | M | Kiln's main board firmware; PC0 PTC input reads open on our unit ([device.md](device.md) `chamber.heater`) |
| Chamber fan automation | automatic | fans follow the heater, cooling fan held off while heating (OC `cfwfeatures.md`) | **missing**: four `fan_generic` fans by hand (`creator5-pro.cfg`) | S | Chamber heater |
| Door open notice | door sensors (vendor claim) | pop-up and beep, optional phone notice (OC `cfwfeatures.md`) | **done, untested on hardware**: `_KILN_DOOR` (shared, `kiln-macros.cfg`): a screen notice, a console line and a beep when a door opens during a print (`notify: 'always'` also when idle); no pause, no phone notice | — | Which switch state is open: check on the printer |
| Air quality sensor (ENS160) | stock module `ens160` (whether fitted: unknown) | ? | **missing**: "re-implement as a plugin if fitted" ([stock-klipper.md](stock-klipper.md)) | S | Find out whether the Pro has one |
| Chamber light | yes | yes | **done** ([klipper.md](klipper.md), `creator5-pro.cfg`) | — | |
| Heater over-temperature checks on the heater board | the board checks one end only ([klipper.md](klipper.md) "Open questions") | ? | **done** differently: Kiln's heater board firmware, and `creator5_temp_guard` for stock's | — | |

## 5. Filament, sensors and the drying box (RS-485)

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Runout per tool | yes | yes, AFC runout (OC `cfwfeatures.md`) | **done, untested on hardware**: the mounted tool's runout pauses and parks; a docked tool's is a console line ([klipper.md](klipper.md) "Print start and end") | — | Test on the printer |
| Tangle / clog detection | tangle detection (vendor claim) | clog detection switch (OC `sensors-and-safety.md`) | **done, untested on hardware**: the mounted tool's motion sensor pauses as a clog ([klipper.md](klipper.md) "Print start and end") | — | Test on the printer |
| Load/unload filament per tool, several at once | yes | yes (OC `cfwfeatures.md`) | **done, untested on hardware**: `LOAD_FILAMENT`/`UNLOAD_FILAMENT T=0,2`, one tool after another at the purge spot; lengths are guesses ([klipper.md](klipper.md) "Print start and end") | S | Tool change enabled; measure the lengths |
| Infinite spool (backup tool on runout) | ? | AFC, untested (OC `cfwfeatures.md`) | **missing** | M | Runout pause, hot changes |
| Anycubic ACE Pro, multiplexing | no | yes / testing (OC `docs/cfw/ace/`) | **missing** | L | Tool change; a filament-unit layer |
| Filament material/color sync to OrcaSlicer | stock app | yes, needs a current Orca build (OC `cfwfeatures.md`) | **missing** on the Creator 5 (the AD5X's `kiln_lanes` serves the IFS: [shared-with-ad5x.md](shared-with-ad5x.md)) | M | Per-tool filament data |
| VDS drying box on RS-485 | yes (stock ships `VDS_V1.0.1`; [hardware.md](hardware.md) §2, §13) | `creator5_dryer`: start/stop/pause, presets, chambers as sensors, ttyS3 at 115200 (OC `other-features.md`; "untested, nobody owns one" in `cfwfeatures.md`) | **missing**: protocol not documented in Kiln ([klipper.md](klipper.md) "Open questions") | M | A dryer to test with, or a protocol description we can cite as facts |
| Nozzle hours per tool | ? | `NOZZLE_HOURS` (OC `other-features.md`) | **missing** | S | |

## 6. Camera

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Live stream | yes, 1280 x 720 (vendor claim) | mjpg_streamer, ustreamer optional; color settings at boot (OC `docs/reference/printer-features/camera-and-timelapse.md`) | **done** on paper: UVC `05a3:9230` with ustreamer ([device.md](device.md) `camera`); not checked on the unit for this page | S | Verify; color settings |
| Timelapse | ? | Moonraker Timelapse (OC `camera-and-timelapse.md`) | **done, untested on hardware**: the `timelapse` plugin fits the Creator 5 (camera) now that plugins are wired up ([plugins.md](plugins.md)); it follows prints only once `[virtual_sdcard]` and the print start are in the config | S | Print start; test on the printer |
| Print failure detection (AI) | spaghetti and foreign object detection (vendor claim, Flashforge FAQ) | `printer-buddy-lite` on the X2600's RISC-V core ([repo](https://github.com/FlashForge-C5-Modding-Group/printer-buddy-lite)) | **done, untested on hardware** through the `obico` plugin (any printer, [plugins.md](plugins.md)), with an Obico server; no local detector | M | Print start; test on the printer; a local detector |
| Camera firmware updater | stock carries a UVC firmware tool (firmware archive `software/camera/`) | ? | not needed | — | |

## 7. Screen and UI

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Touch screen | stock app | GrumpyScreen or HelixScreen, switchable (OC `docs/cfw/touchscreen.md`) | **partial**: HelixScreen with four Creator 5 patches, untested on the printer ([screen.md](screen.md)) | M | Klipper on by default |
| Print start profile on the screen | stock app | — | **missing**: the `creator5` profile parses zMod's text ([screen.md](screen.md) "Still open") | S | Kiln's print start |
| Per-tool offset editing on the screen | yes | yes | **missing**: read-only row ([screen.md](screen.md)) | S | Publish `gcode_*_offset` |
| Web UI | no (stock app, cloud) | Fluidd or Mainsail, theme (OC `cfwfeatures.md`) | **done** as on the AD5X ([../web-interface.md](../web-interface.md)); not checked on the Creator 5 for this page | — | |
| Screen timeout | ? | 5 min, configurable (OC `other-features.md`) | **missing**: no screensaver levels in the seed ([shared-with-ad5x.md](shared-with-ad5x.md) "HelixScreen") | S | |

## 8. Network, cloud and slicer integration

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Wi-Fi | yes | yes | **done** (RTL8821CU, [device.md](device.md)) | — | |
| Wired Ethernet over a USB adapter | no | yes, falls back to Wi-Fi (OC `docs/reference/printer-features/network.md`) | **missing**: no USB network drivers seen in `kernel-ingenic66/creator5.config` | S | Kernel config; the AD5X's network scripts |
| Flashforge cloud, phone app, FlashPrint Studio / Flashforge LAN protocol | yes (vendor claim) | removed, Moonraker only (OC `cfwfeatures.md`) | **differs**: Moonraker for OrcaSlicer and web UIs ([../orcaslicer.md](../orcaslicer.md)); no Flashforge protocol | — | Not planned |
| OrcaSlicer profiles and send options | Flashforge's Orca fork | OpenCreator Send plugin: lanes, per-tool temperatures, per-print switches ([repo](https://github.com/FlashForge-C5-Modding-Group/opencreator-send)) | **missing** for the Creator 5 (Kiln's Orca profiles are the AD5X's) | M | Print start parameters |
| `.gcode.3mf` uploads | ? | yes | **done** (shared Moonraker patch, [../orcaslicer.md](../orcaslicer.md)) | — | |
| Remote access by outside parties | cloud | a tunnel to an SBC on the same desk, not remote access | **excluded by design** (no outside access to our printers) | — | |
| Klipper host on a Raspberry Pi over USB gadget | no | testing (OC `docs/cfw/rpi-klipper/`, [opencreator-tunnel](https://github.com/FlashForge-C5-Modding-Group/opencreator-tunnel)) | **missing** | L | USB0 OTG connector location unknown ([hardware.md](hardware.md) §4) |

## 9. Print workflow

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Print start: heat, home, mesh, prime, first tool, used tools prepared | stock app | `C5_PRINT_START` and a dispatcher that reads Orca's comments (OC `docs/reference/print-workflow/print-start.md`) | **done, untested on hardware**: `PRINT_START` with per-tool temperatures, first tool, bed and chamber; dock, home, soak, mesh, pick-up, heat at the purge spot, purge, prime line ([klipper.md](klipper.md) "Print start and end"). Other tools' temperatures kept for their changes | M | Tool change enabled (off by default) |
| Print end: park, heaters off, bed down, tool docked | stock app | `C5_PRINT_STOP`, lower bed, park carriage (OC `cfwfeatures.md`) | **done, untested on hardware**: `PRINT_END` heaters off, bed down, tool docked hot with the heater off ([klipper.md](klipper.md) "Print start and end") | — | Tool change enabled |
| Pause/resume park, `M600` | yes | yes | **done, untested on hardware**: park at the purge spot, resume reheats the active tool only, `M600` ([klipper.md](klipper.md) "Print start and end") | — | Test on the printer |
| Cancel during print start | ? | yes (OC `cfwfeatures.md`) | **done, untested on hardware**: a cancel ends the current wait and stops the start ([klipper.md](klipper.md) "Print start and end") | — | Test on the printer |
| Bed heat soak before the mesh | ? | yes (OC `cfwfeatures.md`) | **done, untested on hardware**: `SOAK=` or 3 s per C the bed rose, at most 600 s ([klipper.md](klipper.md) "Print start and end") | — | Test on the printer |
| Purge line, bucket purge, wipe pad | purge at X 273-275 ([klipper.md](klipper.md) "Purge location") | switches; wipe pad for a printed mod (OC `docs/cfw/toggle-features/purge-wipe-and-doors.md`) | **partial**: purge spot and offset with a screen page; nothing purges yet | S | Hot tool on the carriage |
| Feature switches kept across restarts | — | Fluidd "Fans & Outputs" switches (OC `docs/cfw/toggle-features/`) | **missing** for the Creator 5 | S | Print start |

## 10. Power-loss resume

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Resume after a power cut | ? (not confirmed in vendor material read) | `RECOVER_PRINT`, by hand (OC `docs/cfw/different/index.md`) | **missing** ([device.md](device.md) `print.power_loss_resume`); the AD5X's `RESUME_INTERRUPTED` is the model ([opencreator-and-kiln-os.md](opencreator-and-kiln-os.md) "Where Kiln OS differs") | M | Print start; which tool was mounted and its offset; Z after a cut (Kiln saves Z only at a clean stop, [klipper.md](klipper.md)) |
| Keep the bed hot while a resume waits | — | `keep_bed_hot`, on by default | **excluded by design** ([opencreator-and-kiln-os.md](opencreator-and-kiln-os.md)) | — | |

## 11. Updates, install and recovery

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Install on the eMMC | — | touchscreen installer, any stock 1.7.8-2.0.0 ([touchscreen-installer](https://github.com/FlashForge-C5-Modding-Group/touchscreen-installer), OC `cfwfeatures.md`) | **in progress**: phase 1 installer tested on image files only; runs from a USB stick today ([install.md](install.md)) | L | Steps E1-E7 in install.md on the printer |
| System updates | USB `.tgz` and OTA ([emmc-layout.md](emmc-layout.md) "How stock takes updates") | updater with a three-way config merge, Kalico and MCU firmware together (OC `docs/cfw/configs-guide/updates.md`) | **missing**: `updates` is AD5X-only; no `.swu` for the Creator 5 ([shared-with-ad5x.md](shared-with-ad5x.md), [install.md](install.md) §4) | M | Installed A/B layout |
| Board firmware flashing | stock's update flag | flashed live when idle (OC `docs/cfw/configs-guide/updates.md`) | **partial**: `kiln-boards-flash` and the GD32 flasher exist; the boards were flashed by hand ([board-firmware.md](board-firmware.md) §5, [mainboard-firmware.md](mainboard-firmware.md) "The flasher") | M | Bundled with system updates |
| Return to stock | — | going-back-to-stock guide (OC `docs/getting-started/installation-and-safety/going-back-to-stock.md`) | **missing** (designed: [install.md](install.md) §3) | M | Installer |
| Boot recovery (USB stick, recovery OS) | — | early boot and `runRecovery.sh` stick (OC `docs/reference/early-boot.md`) | **missing**: the recovery OS is AD5X-only ([shared-with-ad5x.md](shared-with-ad5x.md)) | L | Install phase 2 ([install.md](install.md) §1) |
| Plugins | — | `oc-plugin`, catalog (OC `docs/reference/plugins/`) | **done, untested on hardware**: `[kiln_plugins]` from Kiln's core `kiln.cfg`, the root agent's device mode runs there (root scripts, Moonraker restarts); the catalog sorts plugins by `device.json`; port stage "plugins: in-progress" ([plugins.md](plugins.md), [device.md](device.md)) | M | The on-printer steps in [plugins.md](plugins.md) |
| Support bundle | — | `support.zip` (OC `docs/cfw/support.md`) | not checked for this page | S | |
| Larger eMMC | — | `emmc-expand` plugin ([repo](https://github.com/FlashForge-C5-Modding-Group/emmc-expand)) | not needed yet: Kiln's layout is its own ([install.md](install.md)) | — | |

## 12. Sound

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| Beeps, sounds, MIDI | the main board's buzzer on PC12; also loads the X2600 codec with a speaker enable ([hardware.md](hardware.md) §5) | `BEEP`, `PLAY_MIDI` (OC `other-features.md`) | **done**: the buzzer on PC12, PWM 13, shared with the AD5X: `M300`, `PLAY_MIDI`, chimes on print events and HelixScreen's sounds ([sound.md](../sound.md)) | — | The X2600 codec's speaker output gave no sound on the bench Pro, likely no speaker fitted ([hardware.md](hardware.md) §5) |

## 13. Other

| Feature | Stock | OC | Kiln | Size | Depends on / notes |
|---|---|---|---|---|---|
| MCU temperatures | ? | main board and toolhead (OC `sensors-and-safety.md`) | **partial**: the main board's works with host patch 0012 on Kiln's firmware but is not in `creator5.cfg`; the toolhead's reads full scale on stock ([klipper.md](klipper.md) "The main board limits") | S | Add the section; toolhead on Kiln firmware |
| Main board watchdog and fault shutdown | none, per published analysis ([klipper.md](klipper.md) "The main board limits") | yes (per [opencreator-and-kiln-os.md](opencreator-and-kiln-os.md)) | **partial**: Kiln's own main board firmware; host reset guard for stock's ([mainboard-firmware.md](mainboard-firmware.md) "Stage S", §6) | M | Bench the fault paths on the unit |
| Core Klipper changes (late timers, `probing_move` 9999) | — | yes | **excluded by design** ([klipper.md](klipper.md) "Deliberately not copied") | — | |
| Games (DOOM, Sonic) | — | extras (OC `docs/extras/games.md`) | not planned | — | |

## Top 10 to tackle

In order, each with the reason:

1. **Stage C closed loop on the board, then raise speed and acceleration** (L): every print is
   capped at 200 mm/s and 2000 mm/s² until it lands, and input shaper, VFA and tool change
   speed all wait on it.
2. **Enable the tool change in the config, Z homed, with hot changes and standby
   temperatures** (M): multi-tool printing is the printer's purpose; the module ran on the bench
   and only the in-print heat handling is unwritten.
3. **Creator 5 print start and end** (M): without it no slicer file prints unattended; it unlocks
   mesh, purge, runout pause, the screen's print profile and power-loss resume. Share pieces with
   the AD5X's macros. *Done, untested on hardware* ([klipper.md](klipper.md) "Print start and end").
4. **Runout and clog pause, load/unload, pause park and `M600`** (S): the sensors already read
   right per tool; this is macros on top of the print start. *Done, untested on hardware.*
5. **Install on the eMMC and system updates** (L): Kiln runs only from a USB stick; an
   installable image with A/B updates is what makes it usable for anyone else.
6. **Plugins on the Creator 5** (M): timelapse, Obico (failure detection) and notify come
   for free once the plugin system is wired up, closing three gaps at once. *Wired up, untested
   on hardware* ([plugins.md](plugins.md)); they follow prints once item 3 brings
   `[virtual_sdcard]` and the print start.
7. **Chamber heater and its fan automation on the Pro** (M): a stock Pro feature in daily use
   for ABS/ASA; blocked only by testing on Kiln's main board firmware.
8. **Stall and skipped-step detection (stage D)** (M): it lets a print with a lost step stop
   instead of going on; the simulated detector from stage C is the start.
9. **Notower purge after each change, then OrcaSlicer integration** (M): stock's selling point
   is low purge waste; per-tool temperatures and filament sync to Orca follow from the print
   start parameters.
10. **Flow / pressure advance calibration** (L): stock runs it before prints; Kiln needs the
    extruder TMC2209 on UART first (S on its own), then a method of its own.

Smaller items worth batching: USB Ethernet drivers, MCU temperature section, dock calibration
routine, build plate check, per-tool baby-step saving, screws tilt, screen timeout.

## Not verified

- Stock features known only from Flashforge's product pages and FAQ (AI detection, chamber
  maximum of 60 or 65 °C, cloud and app): *vendor claims*, not checked on our unit.
- Whether stock has power-loss resume: not found in the material read.
- Whether the Pro has an ENS160 air quality sensor fitted.
- The camera stream and the web UI on the Creator 5 under Kiln: not checked on the unit for this
  page.
- OpenCreator's statuses are its own (`docs/cfw/cfwfeatures.md`); several are "Testing" or
  "Untested" there.

## Keeping this page current

Update the "As of" line and the Kiln column when a Creator 5 feature lands (the linked page says
the detail); re-read OC `docs/cfw/cfwfeatures.md` when OpenCreator releases. Facts taken from
OpenCreator get a row in [../borrowed.md](../borrowed.md) only when Kiln uses them.
