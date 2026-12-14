# Layers: what is Kiln's, what is the X2600 platform's, what is a printer's

Kiln OS runs on more than one printer. Code that several printers share
lives in a shared layer, and each printer pulls in the layers it is built
on. A printer's own folder holds only what is that printer's. Printers
don't refer to each other: the Creator 5 has no `ad5x` folder in its
build, and the AD5X has no Creator 5 code.

| Layer | Who pulls it in | Where |
|---|---|---|
| Kiln | every printer | `buildroot/package/kiln-system/`, `buildroot/board/common/` |
| Flashforge X2600 | the AD5X, the Creator 5 | `buildroot/package/flashforge-x2600/`, `buildroot/platform/x2600/` (the CPU's Buildroot options), U-Boot's `board/flashforge/common/` (`u-boot/patches/0061`) |
| A printer | that printer | `buildroot/board/<printer>/`, `buildroot/package/<printer>-system/`, `klipper/<printer>/`, U-Boot's `board/flashforge/<printer>/` |

A printer's defconfig fragment (`buildroot/board/<printer>/defconfig.fragment`)
names its platform (`# platform: x2600`), starts from `# base: common`,
and turns on its layers' packages: `BR2_PACKAGE_KILN_SYSTEM` comes with
the common base, `BR2_PACKAGE_FLASHFORGE_X2600` with each Flashforge X2600
printer's fragment, and each printer's own package with that printer's.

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
| Programs | `ad5x-bootlog`, `ad5x-clock`, `ad5x-config-templates`, `ad5x-fb-show`, `ad5x-fbstream`, `ad5x-moonraker-migrate`, `ad5x-passwd`, `passwd`, `ad5x-sound`, `ad5x-umask`, `ad5x-webui` |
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
| Libraries (`/usr/lib/ad5x`) | `bootloader.sh`, `chainload.sh`, `kernel.sh`, `memory.sh`, `slot.sh`, `stock-ifs.sh`, `uboot.sh`, `vendor-tool`, `mainboard_isp.py` (`tools/mainboard_isp.py`) |

## ad5x-system (the AD5X)

| Kind | Files |
|---|---|
| Start scripts | `S60ad5x-eboard`, `S99ad5x-stock-copy` |
| Programs | `ad5x-mcu`, `ad5x-mcu-version`, `boot_eboard`, `ad5x-flash-n32`, `ad5x-flash-ifs` and `ad5x-flash-eboard` (links to `ad5x-flash-iap`), `ad5x-restore-stock`, `ad5x-stock-copy`, `ad5x-touch-units` (the TSC2007), `ad5x-fb-progress` |
| Data | the boards' Klipper firmware and its screens (`/usr/share/ad5x/mcu`, `/usr/share/ad5x/screens`) |

## Still to do

- Shared scripts still decide some things by printer (`kiln_ad5x`,
  `kiln_creator5`, `ifeq ($(BR2_KILN_PRINTER_CREATOR5),y)`). Each of these
  becomes a setting in the printer's `device.toml`, or a file in the
  printer's own package. Examples: `S00ad5x-kernel`'s Creator 5 pass on the
  stock kernel, the AD5X steps in `S05ad5x-data`, `S07ad5x-board`'s PC11
  heartbeat, and the printer cases in `tools/ad5x_unit_cfg.py`.
- `board/ad5x/rootfs-overlay` holds files every printer needs (nginx,
  NetworkManager, udev, `rcS`). The Creator 5 uses the whole overlay, and
  the Neptune 4 Max copies parts of it by name. The shared files move to a
  common overlay.
- The Creator 5's own files, which `board/creator5/post-build.sh` installs
  today, move into a `creator5-system` package.
- `ad5x-recovery` (the recovery OS) is the Flashforge X2600 platform's,
  with the Creator 5's changes in `ad5x-recovery/creator5/`. Those move to
  the Creator 5's own folders.
- The Neptune 4 Max port is work in progress. It now gets only
  `kiln-system` (it used to get every file of the old `ad5x-system`), and
  its start-up still has to be checked against that.
