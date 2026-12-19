# Layers: what is Kiln's, what is the X2600 platform's, what is a printer's

Kiln OS runs on more than one printer. Code that several printers share
lives in a shared layer, and each printer pulls in the layers it is built
on. A printer's own folder holds only what is that printer's. Printers
don't refer to each other: the Creator 5 has no `ad5x` folder in its
build, and the AD5X has no Creator 5 code.

| Layer | Who pulls it in | Where |
|---|---|---|
| Kiln | every printer | `buildroot/package/kiln-system/`, `buildroot/board/common/` (`rootfs-overlay/`: nginx, NetworkManager, chrony, udev, `rcS`, dropbear, sudo), `klipper/common/` (`kiln.cfg`, the macros every printer has in `kiln-macros.cfg`, and the Klipper modules every printer gets: plugin manager, setup wizard, sound, nozzle, resume, print start, PCB fan) |
| Flashforge X2600 | the AD5X, the Creator 5 | `buildroot/package/flashforge-x2600/`, `buildroot/board/flashforge-x2600/rootfs-overlay/` (the `/data/ad5x` links), `buildroot/platform/x2600/` (the CPU's Buildroot options), U-Boot's `board/flashforge/common/` (`u-boot/patches/0061`) |
| A printer | that printer | `buildroot/board/<printer>/` (its `rootfs-overlay/`: the boot logo `logo.jpg` and its framebuffer frames, Fluidd's macro groups `fluidd-macros.json`, HelixScreen's settings), `buildroot/package/<printer>-system/`, `klipper/<printer>/`, U-Boot's `board/flashforge/<printer>/` |

The recovery OS has the same three layers (section "The recovery OS").

A printer's defconfig fragment (`buildroot/board/<printer>/defconfig.fragment`)
names its platform (`# platform: x2600`), starts from `# base: common`,
and turns on its layers' packages: `BR2_PACKAGE_KILN_SYSTEM` comes with
the common base, `BR2_PACKAGE_FLASHFORGE_X2600` with each Flashforge X2600
printer's fragment, and each printer's own package with that printer's.
Its `BR2_ROOTFS_OVERLAY` lists the layers' overlays in order, Kiln's
first and its own last, so a printer's file replaces a shared one.

## Names on the printer

Moving a file between layers changes where it lives in this repository,
never where it is installed. Names on the printer are what installed
printers, plugins and Kiln's own scripts use: `/data/ad5x`,
`/usr/lib/ad5x`, `/usr/share/ad5x`, the `ad5x-*` commands, the
`S##ad5x-*` start scripts, the `ad5x.*` kernel arguments, Klipper's
`[ad5x_*]` sections. They stay as they are in Kiln 1.x. Renaming them
needs a migration on installed printers and waits for 2.0.

## kiln-system (every printer)

| Kind | Files |
|---|---|
| Start scripts | `S02ad5x-logo`, `S05ad5x-data`, `S05ad5x-watchdog`, `S06ad5x-early-hooks`, `S35ad5x-sound`, `S40ad5x-network`, `S41ad5x-eth`, `S42ad5x-wifi`, `S46ad5x-wifi-log`, `S51ad5x-clock`, `S61ad5x-web`, `S61klipper`, `S62moonraker`, `S63nginx`, `S64ad5x-camera`, `S65ad5x-screen`, `S66ad5x-fluidd-defaults`, `S68ad5x-update-agent`, `S69ad5x-plugin-boot`, `S70helixscreen` |
| Programs | `ad5x-bootlog`, `ad5x-clock`, `ad5x-config-templates`, `ad5x-fb-show`, `ad5x-fbstream`, `ad5x-moonraker-migrate`, `ad5x-passwd`, `passwd`, `ad5x-sound`, `ad5x-umask`, `ad5x-webui`, `/usr/libexec/kiln/printer-health` (`lib/printer-health`: boot confirmation by the printer stack, settings in `/etc/kiln/health.conf`; `docs/boot-slots.md` "Boot confirmation") |
| Libraries (`/usr/lib/ad5x`) | `ad5x_network.py`, `apps.sh`, `device.sh`, `kiln-package.sh`, `logs.sh`, `network-event`, `network.sh`, `plugin-root.sh`, `printer.sh`, `rootpw.sh`, `webui.sh`, `watchdog.conf` |

## flashforge-x2600 (Flashforge's Ingenic X2600 printers)

Flashforge's stock boot layout on the X2600: the stock SPL and partition
table, slots A and B with the `ota` boot flag, the stock 5.10 kernel that
Kiln's 6.6 is chainloaded from, the recovery OS in slot A, the stock
kernel's vendor drivers, stock's calibration files, and the boards'
Flashforge boot loaders.

| Kind | Files |
|---|---|
| Start scripts | `S00ad5x-kernel`, `S01ad5x-tryboot`, `S04ad5x-memory`, `S06ad5x-modules`, `S07ad5x-board`, `S99ad5x-booted`, `S99ad5x-install-recovery`, `S99ad5x-update-recovery` |
| Programs | `ad5x-kernel`, `ad5x-memory`, `ad5x-boot-recovery`, `ad5x-bootloader-notice`, `ad5x-update`, `ad5x-vendor` and `cmd_gpio`, `cmd_fb`, `cmd_jpeg_display`, `ad5x-unit-cfg` (`tools/ad5x_unit_cfg.py`), `ad5x-flash-iap` (`tools/flash_iap.py`) |
| Libraries (`/usr/lib/ad5x`) | `bootloader.sh`, `chainload.sh`, `chainload.conf` (from the printer's `device.toml`: `[boot.kernel] chainload_cmdline`, `[boot.vendor_kernel] runs_main_os`; `S00ad5x-kernel`), `kernel.sh`, `memory.sh`, `slot.sh`, `stock-ifs.sh`, `uboot.sh`, `vendor-tool`, `mainboard_isp.py` (`tools/mainboard_isp.py`) |
| Settings | `/etc/kiln/health.conf` (`lib/health.conf` after `CONFIRM` from the printer's `device.toml` `[boot] confirm`; `S99ad5x-booted`, `printer-health`) |

## ad5x-system (the AD5X)

| Kind | Files |
|---|---|
| Start scripts | `S60ad5x-eboard`, `S99ad5x-stock-copy` |
| Programs | `ad5x-mcu`, `ad5x-mcu-version`, `boot_eboard`, `ad5x-flash-n32`, `ad5x-flash-ifs` and `ad5x-flash-eboard` (links to `ad5x-flash-iap`), `ad5x-restore-stock`, `ad5x-stock-copy`, `ad5x-touch-units` (the TSC2007), `ad5x-fb-progress` |
| Libraries (`/usr/lib/ad5x`) | `printer-data.sh`: the AD5X's steps in `/data`'s setup (`S05ad5x-data` calls its hooks: stock's `Adventurer5M.json`, the old `printer.cfg` conversion, `plugins.cfg`, the editable macros); `board.sh`: its steps in `S07ad5x-board` (the PC11 heartbeat, stock's board tools on Flashforge's kernel) |
| Data | the boards' Klipper firmware and its screens (`/usr/share/ad5x/mcu`, `/usr/share/ad5x/screens`) |

## The recovery OS

The recovery OS should look and work the same on every Kiln printer: the
same touch screen and status, the same signed `.swu` updates checked
against the printer they are for, backup to a USB stick, the USB rescue,
SSH, and the same way for the main OS to tell whether slot A's recovery
OS is current. How the boot loader gets there, the partitions, the boot
flag and the kernel are the platform's; a few tools are the printer's.

| Layer | Package | Board files |
|---|---|---|
| Kiln | `kiln-recovery`, `kiln-recovery-ui` (`recovery-ui/`) | `board/common/recovery/`: post-build (release marks, SWUpdate key, content ID), `content-id.sh`, BusyBox options, the mbedTLS pin, the overlay (logo, udev rule) |
| Flashforge X2600 | `flashforge-x2600-recovery` | `board/flashforge-x2600-recovery/post-image.sh` (the 100 MiB slot, the stock kernel of a private build) |
| A printer | none | `board/<printer>-recovery/`: its defconfig fragment, its overlay, its post-build |

| Layer | Files |
|---|---|
| Kiln | `S05ad5x-data`, `S70swupdate`, `S80ad5x-recovery-ui`, `S85ad5x-auto`, `S99ad5x-recovery-ready`; `ad5x-backup`, `ad5x-bootlog`, `ad5x-recovery-auto`, `ad5x-status`, `ad5x-swu-apply`, `ad5x-usb`, `ad5x-usb-rescue`, `ad5x-zip-to-swu`; `swu-postupdate`, `mk-sw-description.sh`, SWUpdate's configs; from the main OS's `kiln-system`: `S05ad5x-watchdog`, `S41ad5x-eth`, `S42ad5x-wifi`, the clock, root's password, `kiln-package.sh`, `network.sh` |
| Flashforge X2600 | `lib/recovery.sh`, `S01ad5x-recovery`; vendor files in a private build (`board/flashforge-x2600/bundle-stock.sh`, also the main image's); with Kiln's 6.6 in the image: `S00ad5x-recovery-kernel`, `chainload.sh`, `kernel.conf` (from the printer's `device.toml`: `[boot.kernel] chainload_cmdline`, `[boot.vendor_kernel] runs_recovery_os`); `ad5x-boot-main`, `ad5x-bootloader-install`, `ad5x-restore`, `ad5x-ff-decrypt`; `ad5x-slot-b.sh`; from the main OS's `flashforge-x2600`: `S06ad5x-modules`, the vendor tools, `slot.sh`, `kernel.sh`, `bootloader.sh`, `memory.sh`; `ad5x-stock-copy` (from `ad5x-system`) |
| AD5X | `S07ad5x-board` (the PC11 heartbeat), `S06ad5x-early-pins` (J19's pins), `ad5x-return-stock`, `ad5x-restore-stock` |
| Creator 5 | its 6.6 in the image (so the platform's chainload), its `S07ad5x-board`; no `S06ad5x-modules`, no `ad5x-stock-copy` (only `ad5x-bootloader-install` uses it); `ad5x-only` in place of the AD5X's three stock and boot loader tools; its SPL table's userdata |

`creator5_recovery_defconfig` starts from `ad5x_recovery_defconfig`
(`tools/make_defconfig.py` takes another printer's defconfig as a base,
not a platform's), and replaces its overlay list and post-build scripts.

## Capabilities

The layers above say who owns a file. Behavior that depends on what a
printer has (several hotends, a tool changer, filament lanes, a bed probe)
goes by capability instead: one shared module for the capability, which
every printer that has it loads, never a copy per printer. What differs
between printers is given, not coded:

- **Properties** in the printer's `device.toml` `[features]`
  (`klipper/common/features.toml` lists every name and its parameters;
  `device.json` `feature_params` carries them to the printer). Klipper
  modules read them from `/etc/kiln/device.json`, and a config option of
  the same name overrides them (a test, an owner's own hardware).
- **Interfaces** a printer's own hardware module implements, so a shared
  module asks "which tool is in use" without knowing about switches,
  docks or motors.
- **Klipper config** in the printer's folder, for wiring only: object
  names, pins, positions.

| Capability | Shared module | Properties (`device.toml`) | Interface the printer provides | Printers |
|---|---|---|---|---|
| Several hotends (`tool.multi`) | `klipper/common/extras/kiln_tools.py` (`[kiln_tools]`: `KILN_TOOL_TEMP`, idle temperatures, the heat-up limit, `KILN_REQUIRE_TOOL`, pressure advance per tool on a shared extruder motor), `klipper/common/kiln-tools.cfg` (`M104`, `M109`, `SET_HEATER_TEMPERATURE`) | `idle_heating` (a tool not in use may heat), `max_heating` (hotends heating up at once, for the supply's current), `count`, `kind` | a `toolchanger` object: `mounted()` (the tool in use, the others parked; -1 none, -2 the sensors disagree) and `explain()`, or klipper-toolchanger's status `tool_number`; without one, the active extruder | Creator 5 (`creator5_toolchange` provides `toolchanger`) |
| Nozzle wiper (`nozzle.clean`) | `klipper/common/extras/kiln_nozzle_wipe.py` (`[kiln_nozzle_wipe]`: the setup step, `KILN_NOZZLE_WIPE`) | none: the wiper is the owner's, saved by the setup | config: `prepare_gcode`, `travel_gcode` (a safe way to X/Y), `keep_out` areas | Creator 5 |
| Print start waits | `klipper/common/extras/kiln_print_start.py` (`[kiln_print_start]`: `_PRINT_START_HEAT`, `_PRINT_START_SLEEP`, the cancel) | none | none | Creator 5; the AD5X's `ad5x_soak` imports its helpers (its section names stay the AD5X's in 1.x) |
| Filament lanes (`filament.lanes`) | Moonraker's `kiln_lanes.py` | `count`, `primary`, `eject`, ... | lane data (`lane_data`) | AD5X (IFS) |

Not done yet, in the order a second printer with the capability would
need them:

- **Docked tool changer** (`tool.multi` `kind = "docked_head"`): the change
  sequence in `creator5_toolchange.py` (dock positions, approach path,
  switch checks, the plan, `TOOL_RECOVER`) is generic; the grip motor is
  the Creator 5's. A shared changer module with the grip and release as
  printer hooks, and the tool-change and print-start macros in
  `klipper/creator5/print.cfg` (`_KILN_TOOL_CHANGE`, the idle and pick-up
  steps of `PRINT_START`) as shared macros over it. Its purge spot and
  prime line are printer positions.
- **One spool per tool as filament lanes**: the Creator 5 lists no
  `filament.lanes` yet; its per-tool filament switches and motion sensors
  could publish lane data as the IFS does, so lane plugins and screens work
  on both.
- **An MMU as filament lanes**: the IFS macros and Happy Hare support
  (plugin) are the AD5X's; a second MMU would get a shared lane-change
  interface (load, unload, select lane) that `PRINT_START`, `M600` and
  runout call, with the IFS as one implementation.
- **The AD5X's own sections** (`ad5x_soak`) move onto the shared ones in
  2.0, when Klipper section names may change.

## Still to do

- Shared scripts still decide some things by printer (`kiln_ad5x`,
  `kiln_creator5`, `ifeq ($(BR2_KILN_PRINTER_CREATOR5),y)`). Each of these
  becomes a setting in the printer's `device.toml`, or a file in the
  printer's own package. Example: the printer cases in
  `tools/ad5x_unit_cfg.py`. A printer's own steps in a shared script can be
  hooks it defines, as `S05ad5x-data`'s and `S07ad5x-board`'s are
  (`lib/printer-data.sh`, `lib/board.sh`).
- The Creator 5's own files, which `board/creator5/post-build.sh` installs
  today, move into a `creator5-system` package.
- Recovery OS: `lib/recovery.sh` is the X2600's (the SPL table, the `ota`
  boot flag, U-Boot's records), but `kiln-recovery`'s tools use it too
  (partitions by GPT name, the boot flag in backup and status, USB sticks,
  SWUpdate's temp folder). It splits into Kiln's helpers and a platform
  file with the slot and boot flag functions. Then the Neptune 4 Max's
  own recovery (`neptune4max-recovery`: `neptune-flash`, SSH) can move to
  `kiln-recovery` with an RK3328 platform file.
- The Neptune 4 Max port is work in progress. It gets only `kiln-system`
  (it used to get every file of the old `ad5x-system`). `kiln-system`'s
  scripts read the platform layer's libraries (`slot.sh`, `kernel.sh`,
  `uboot.sh`) only where the image has them; without them the printer has
  no slot and runs Kiln's own kernel, as the Neptune did before the split
  (`tools/test_kiln_system_alone.py`). Its start-up on the printer still
  has to be checked against the new layout.
