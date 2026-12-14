![Kiln OS](docs/brand/logo/kiln-lockup-single-dark.svg)

# Kiln OS

*An open operating system for 3D printers: mainline Klipper, Fluidd and a touch screen, with a recovery system. It started on the Flashforge Adventurer 5X, and more printers are being added.*

[![Sponsor](https://img.shields.io/badge/Sponsor-Kiln%20OS-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/djvalic) (optional, a thank-you: [what sponsoring means](docs/sponsoring.md))

[![Discord](https://img.shields.io/badge/Discord-Kiln%20OS-5865F2?logo=discord&logoColor=white)](https://discord.gg/nyAj7VY9Eh)

An open operating system for 3D printers. It replaces the stock firmware
with a Buildroot Linux system running mainline Klipper on the host and on
the printer's boards, Moonraker, Fluidd, the HelixScreen touch interface,
and a small recovery OS for updates and rescue.

It started on the **Flashforge Adventurer 5X (AD5X)**, which is the printer
it is released for today, with a Klipper driver for the AD5X's 4-colour
IFS. Other printers are being ported by people who own them
([Printers](#printers)).

> Not affiliated with or endorsed by Flashforge, Elegoo or any other
> printer maker. Their names and their printers' names are their
> trademarks. Use at your own risk: this replaces the printer's firmware.

## Printers

| Printer | Status | Maintainer | What that means today |
|---|---|---|---|
| Flashforge Adventurer 5X (AD5X) | official | djvalic | Stable releases, install from stock, updates, recovery and return to stock. The rest of this page describes it. |
| Flashforge Creator 5 / Creator 5 Pro | experimental | jolting | In bring-up. No install files are published: [docs/creator5/](https://github.com/kilnos-labs/kiln-os/blob/development/docs/creator5/README.md). |
| Elegoo Neptune 4 Max | experimental | djvalic | Runs on one printer. Test releases carry its update file; no install files are published yet: [docs/neptune4max/](https://github.com/kilnos-labs/kiln-os/blob/development/docs/neptune4max/README.md). |

Experimental means what it says: not for a printer you rely on. A printer
becomes official or community-maintained when it passes the checklist in
[docs/devices.md](https://github.com/kilnos-labs/kiln-os/blob/development/docs/devices.md) ("Status"): install from stock, updates
and recovery, return to stock, Wi-Fi, camera and a full print.

A printer is added when someone who owns it maintains it: they build and
test it, and they review changes to its files. How a printer is described
to Kiln OS, and what a port needs, is in [docs/devices.md](https://github.com/kilnos-labs/kiln-os/blob/development/docs/devices.md).
The experimental printers' code and documents are on the
[development branch](https://github.com/kilnos-labs/kiln-os/tree/development),
not in the stable release. More ports are being worked on by their owners; they are listed here once
their code is in this repository.

## Status

v1.0.0 is the first stable release: from it on, every 1.x release keeps
the interfaces listed in [docs/stability.md](docs/stability.md) (plugins,
the web API, your config files and data, updates and recovery).

Runs daily on one AD5X (0.6 mm nozzle). It was installed on that printer
from the stock firmware (with zMod) over SSH, and every release since has
been installed from Fluidd, through the recovery OS. Installing from a USB
stick was done on that printer too (2026-11-18: back to the stock firmware,
Kiln OS's data removed, then a fresh install from the stick); the
restart at its end, fixed after that run, has been tested under emulation
so far ([docs/install.md](docs/install.md)). It is still a young project
run by a few people in their free time, so read
[docs/deviations-from-stock.md](docs/deviations-from-stock.md) before
installing: it lists every behaviour that differs from stock, what to look
for if it goes wrong, and how to go back.

## Compared with the stock firmware

- **Mainline Klipper everywhere.** Host and both boards (mainboard and
  toolhead "eboard") run mainline Klipper v0.13 instead of Flashforge's
  2024 fork. Kiln OS writes the tested board firmware itself and puts
  Flashforge's back when you return to stock
  ([docs/mcu-flashing.md](docs/mcu-flashing.md)). Mainline's
  safety checks stay on: TMC driver fault checks (off in stock's fork) and
  the default hotend heating check.
- **Open web and touch interfaces.** Fluidd on port 80 with Moonraker, and
  HelixScreen on the panel. The touch screen can also be used from the
  browser. Up to two USB cameras stream to Fluidd (one `ustreamer` per camera).
- **Recovery OS and A/B slots.** Kiln OS uses the printer's own two eMMC
  slots: the main system in one, a recovery OS in the other. A main system
  that fails to finish starting lands in recovery at the next power cycle.
  Recovery installs updates, makes and restores backups, and can boot from
  USB ([docs/boot-slots.md](docs/boot-slots.md),
  [docs/recovery-os.md](docs/recovery-os.md),
  [docs/emmc-backup.md](docs/emmc-backup.md)).
- **Updates from Fluidd.** A **Kiln OS** entry in Fluidd's update manager
  installs new releases through the recovery OS (3-6 minutes). Between
  releases, Klipper and Moonraker can be updated on their own entries as
  tested packages. Every release is built and tested against the boards'
  flashed firmware first ([docs/updates.md](docs/updates.md)).
- **Print start.** Every print probes a mesh of the print area, then draws
  a prime line in front of the objects (a first colour that has to be
  loaded is purged at the box instead). Both can be turned off per printer.
  From a cold bed it first waits for the plate to stop moving: the time
  measured on your printer with the load cells (`BED_SOAK_CALIBRATE`), or
  a default per degree the bed rose until then
  ([docs/print-start.md](docs/print-start.md)).
- **Setup wizard** on the touch screen at first boot: touch calibration,
  time zone, nozzle size, self-check, PID, bed mesh, input shaper, the
  filament in each IFS slot, IFS tuning, the purge box, a first-layer Z
  offset test and an optional bed soak calibration
  ([docs/setup-wizard.md](docs/setup-wizard.md)).
- **Plugins.** Optional bundles of config and Klipper extras, switched on
  the touch screen (Settings > Plugins) or with `ENABLE_PLUGIN` /
  `DISABLE_PLUGIN`, with a documented API for your own. The screen also
  installs the tested ones from their own repositories: notifications
  with a camera photo ([kiln-notify](https://github.com/djvalic/kiln-notify)),
  timelapse ([kiln-timelapse](https://github.com/djvalic/kiln-timelapse)),
  Spoolman ([kiln-spoolman](https://github.com/djvalic/kiln-spoolman)),
  and Happy Hare for the IFS
  ([kiln-happy-hare](https://github.com/KilnOS-Plugins/kiln-happy-hare), by
  its author) ([docs/plugins.md](docs/plugins.md),
  [docs/plugin-api.md](docs/plugin-api.md)). What stays the same in 1.x:
  [docs/stability.md](docs/stability.md); the web API:
  [docs/api.md](docs/api.md).
- **Sound.** The speaker plays chimes on print events, `M300` and your own
  MIDI files (zMod's `PLAY_MIDI`), set on the screen
  ([docs/sound.md](docs/sound.md)).
- **Editable config.** The image holds the hardware and stock behaviour.
  This system's choices live in editable files on the printer, and your
  own changes go in `local.cfg`. Updates refresh the editable files and
  back up the ones you changed ([docs/config-layout.md](docs/config-layout.md)).
- **IFS.** Swap tuning (`IFS_TUNE`, like QuickSwap), a measured
  colour-change flush (`IFS_PURGE_TEST`), an optional sensor-checked purge
  that uses much less filament, early heating for swaps while idle, and
  new-spool pre-feed. The stock sequence stays the default (see
  [IFS](#ifs) below).
- **No Flashforge files in the images.** The drivers, board tools and
  stock kernel the system needs are copied from your own printer by the
  installer ([docs/install.md](docs/install.md)).

## Compared with zMod

[zMod](https://github.com/ghzserg/zmod) adds Klipper extras, macros and a
web interface to the stock firmware: it runs in a chroot hooked into stock's
start-up, next to Flashforge's system. Kiln OS replaces that system:

- **The whole OS is open.** No Flashforge user space runs, and the boards
  run mainline Klipper firmware built from source.
- **Recovery and rollback built in.** It has a recovery OS in the other
  slot, try-once boots into the main system, backups and USB rescue, and
  the way back to stock ([docs/install.md](docs/install.md)).
- **Updates are images.** Each update replaces the whole system, is tested
  before release, and installs from Fluidd.
- **Your zMod G-code keeps working.** G-code sliced with zMod's and
  Bambufy's AD5X profiles prints unchanged: `START_PRINT`, `END_PRINT`,
  `_GOTO_TRASH`, the nopoop purge modes and Bambufy's `_NOPOOP` map to
  this system's macros ([docs/zmod-compat.md](docs/zmod-compat.md)).
  In prime-only mode the prime happens over the print from layer 2, as on
  zMod, when the head is clear of the labelled objects; otherwise (and on
  layer 1) it happens at the purge box, so the part gets no bead.
- **Moving over keeps your settings.** On a printer that ran zMod, the
  first boot reads zMod's plugin settings and enables the matching plugins
  ([docs/plugins.md](docs/plugins.md)). zMod's files stay where they are.

## The kernel

Kiln OS runs **its own Linux 6.6**, built from Ingenic's X2600 SDK kernel
with AD5X patches ([kernel-ingenic66/](kernel-ingenic66/)). Its drivers are
built in from source instead of Flashforge's out-of-tree modules:

- the display: an LVDS panel driver for the KX070 and fixes to Ingenic's
  display driver, so the kernel starts the screen itself;
- the speaker on its PWM pin ([docs/sound.md](docs/sound.md));
- RS-485 transmit enable for the IFS port;
- Wi-Fi through mainline `rtw88`, and the touch screen through mainline
  `tsc2007`.

The image also carries an **opt-in mainline Linux 7.3** kernel: Hunter
Laux's AD5X port of mainline Linux, written to mainline's standards (both
CPU cores, the display through DRM, eMMC, USB, Ethernet, Wi-Fi, the IFS
over RS-485, the speaker, the watchdog), plus a few Kiln patches
([kernel-mainline/](kernel-mainline/)). 6.6 stays the default.
`ad5x-kernel mainline on` (over SSH, as root) starts 7.3 from the next
boot, `ad5x-kernel mainline off` goes back to 6.6. A start of 7.3 that
fails falls back to 6.6 in the same boot, and 6.6 is used until
`ad5x-kernel retry`.

On Flashforge's boot loader (the default), the printer's stock 5.10
kernel stays in its boot slot, and every boot still begins with it: the
first boot script (`S00ad5x-kernel`) loads Kiln's kernel (6.6, or 7.3 when
it is on) from the release image and starts it from RAM (`chainload.ko`;
the stock kernel has no kexec). Nothing is written to the boot slots or
the boot flag.

**Kiln's own boot loader** (opt-in): Kiln's SPL and mainline
U-Boot start Kiln's kernel directly, with no Flashforge code in the start,
and fall back by themselves (7.3, then 6.6, then the recovery OS). It is
installed only when you ask for it on the recovery screen
([docs/own-boot-loader.md](docs/own-boot-loader.md)).

On Flashforge's boot loader the stock kernel is the safety net: if a start of Kiln's doesn't
complete (a hang, then a power cycle; or a panic, which reboots by itself),
the printer comes up on the stock kernel instead, with Flashforge's drivers
(Klipper, the screen and the network still run; no speaker), and stays on
it until Kiln's kernel is tried again by hand (an update doesn't clear it:
the kernel's release string is the same in every build). A start that
reached Kiln's kernel but was cut off later in start-up (a power cut while
the splash shows) ends in the recovery OS; after "Boot main OS" Kiln's kernel
is tried again, and only a second such start in a row falls back. `ad5x-kernel` shows the running kernel and any failure
(stage and time); `ad5x-kernel retry` tries Kiln's again from the next boot.
While the printer stays on the stock kernel for this reason, Fluidd shows
a warning, and `POST /machine/kiln_os/kernel_retry` tries Kiln's again and
reboots ([docs/updates.md](docs/updates.md)). Details:
[docs/deviations-from-stock.md](docs/deviations-from-stock.md) (last
section).

## IFS

The IFS (the AD5X's 4-colour filament system) is driven by a Klipper module,
`klipper/extras/ifs.py`. It handles tool changes, cut, unload and load,
purge modes, swap tuning and new-spool pre-feed. HelixScreen shows an IFS
panel. The serial protocol, as far as it is known, is documented in
[docs/ifs-protocol.md](docs/ifs-protocol.md). Each IFS behaviour that
differs from stock is listed in
[docs/deviations-from-stock.md](docs/deviations-from-stock.md).
If the IFS drops off, it retries every 10 seconds on its own; if it does not
come back in line, see [docs/ifs-troubleshooting.md](docs/ifs-troubleshooting.md).

## Install, update, recover, go back

> **Before installing:** your stock or zMod settings and configs are not
> used by Kiln OS (only the Z offset, cutter and purge-box positions and
> zMod's plugin choices carry over, and saved Wi-Fi networks). Back up your `config` folder and your
> calibration first. At its first start Kiln OS writes mainline Klipper
> firmware to both boards by itself; going back to stock writes Flashforge's
> back ([docs/mcu-flashing.md](docs/mcu-flashing.md)). Details:
> [docs/install.md](docs/install.md).

- **Install** from the stock firmware (zMod optional) with a FAT32 USB
  stick, or over SSH. The installer saves the stock system first:
  [docs/install.md](docs/install.md).
- **Update** from Fluidd (Settings → Software Updates → Kiln OS), or with a
  release `.zip` and an empty `ad5x-autoupdate` file on a USB stick, which
  the recovery OS installs when the printer starts it (a normal restart
  doesn't read the stick): [docs/updates.md](docs/updates.md), "From a USB
  stick".
- **Recover**: [docs/recovery-os.md](docs/recovery-os.md). A failed start
  lands in the recovery OS, which has SSH, an update page on port 8080,
  backup and restore, and USB rescue.
- **Serial console**: the mainboard's DEBUG header gives a root shell
  without a network, once Kiln's kernel runs (measure the pins' voltage
  first)
  ([docs/serial-console.md](docs/serial-console.md)).
- **Back to stock**: Settings > System > Return to Flashforge firmware on
  the touch screen (turn on Settings > Advanced settings first; or the
  recovery screen's Restore stock tile, a stick
  with `kiln-return-to-stock`, or `ad5x-restore-stock` over SSH) restarts
  into the recovery OS. There, Return to Flashforge puts Flashforge's
  firmware back, and its boot loader too when the printer's saved copy is
  found ([docs/install.md](docs/install.md), "Going back to stock").

## Getting help

- **Bugs and feature requests:** please open an
  [issue here on GitHub](https://github.com/kilnos-labs/kiln-os/issues), with
  the Kiln OS version (`cat /etc/ad5x-release`) and the logs if you have
  them. Issues are where fixes are tracked.
- **Questions, prints and mods:** the
  [Kiln OS Discord](https://discord.gg/nyAj7VY9Eh) has #help, #showcase
  and #releases. A bug found there still gets a GitHub issue.

## Building

See [buildroot/README.md](buildroot/README.md). Two Buildroot
configurations, `ad5x_defconfig` (main OS) and `ad5x_recovery_defconfig`
(recovery OS), build with the project's own toolchain. The MCU firmware is
built by `tools/build_mcu.sh`, the update and install files by
`tools/make_swu.sh` and `tools/make_install_stick.sh`.
`tools/check_vendor_free.sh` checks that an image contains no Flashforge
files.

**Documentation:** every page is listed in [docs/README.md](docs/README.md); to work on the code, start with [CONTRIBUTING.md](CONTRIBUTING.md).

**Pull requests:** fixes for the test line (release candidates) target the `development` branch, fixes for the stable line target `main`.

## Sponsoring

[![Sponsor](https://img.shields.io/badge/Sponsor-Kiln%20OS-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/djvalic)

Kiln OS is a hobby project: a small group of people build it in their free
time, for fun. Sponsoring is a thank-you and always optional: it doesn't
make issues or requests go any faster, and nothing is held back for
sponsors. The link goes to djvalic, who started Kiln OS and builds its
releases. More in
[docs/sponsoring.md](docs/sponsoring.md).

## Credits

This builds on the work of many projects:

- [Klipper](https://www.klipper3d.org/) (GPL-3.0) and
  [Moonraker](https://github.com/Arksine/moonraker) (GPL-3.0)
- [Fluidd](https://github.com/fluidd-core/fluidd) (GPL-3.0)
- [HelixScreen](https://github.com/prestonbrown/helixscreen) (GPL-3.0); Kiln's
  patches are in `buildroot/package/helixscreen/`
- [zMod](https://github.com/ghzserg/zmod) by ghzserg (Apache-2.0; its Klipper
  fork zmod_klipper is GPL-3.0): macro names
  and behaviour, for compatibility
- [xblax's AD5M Klipper mod](https://github.com/xblax/flashforge_ad5m_klipper_mod):
  the MCU bootloader patches in `klipper/mcu-patches/` (GPL-3.0)
- [QuickSwap](https://github.com/ninjamida/quickswap-5x) and NoPoop by
  ninjamida, and Bambufy: ideas and G-code interfaces (no code copied)
- Hunter Laux ([@jolting](https://github.com/jolting)): the mainline
  Linux 7.3 port for the AD5X (PR #46), the native Klipper firmware for
  the IFS board (opt-in, from PR #16), and pull requests #24 (print start
  reads the job file once), #32 (Kiln OS's own board flashing tools), #39
  (toolhead board updates without a power-cycle), #41 (the Klipper IFS
  found more reliably), #50 (the public source builds again) and #52
  (plugins can't steer the update agent); and for 1.0 the port of
  mainline U-Boot and an SPL to the AD5X that is Kiln's own boot loader
  (issue #68, PRs #74, #75, #77-#81), NetworkManager (PR #53), the
  10-second touch calibration hold (PR #91), Happy Hare in the catalog
  (PR #62) and PRs #56, #64, #65, #84, #85, #86 and #93
- alexshev86: PR #49, the main board pinout (PR #92) and the boot loader
  tests on their printer (issue #68)
- DIEHARDave: Moonraker no longer freezing with big plugins installed (PR
  #70), and plugins that bring another project's Klipper modules (PR #71)
- [U-Boot](https://u-boot.org/) (GPL-2.0), the base of Kiln's own boot loader
- Ingenic's Linux 6.6 SDK kernel for the X2000/X2600 (GPL-2.0)
- [Buildroot](https://buildroot.org/), BusyBox, [SWUpdate](https://sbabic.github.io/swupdate/),
  [LVGL](https://lvgl.io/) (MIT), Noto fonts (OFL-1.1)

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). Third-party components keep their
own licences: Klipper, Moonraker, Fluidd and HelixScreen are GPL-3.0, and the
Linux kernel and U-Boot are GPL-2.0. The images contain no Flashforge files. The parts
that only Flashforge can provide (drivers, board tools, the stock kernel)
come from your own printer at install time and are never in this
repository or its releases.

Source code: each release's own code is this repository at its tag. The
source of every third-party package in the images (with its patches) is in
the [sources](../../releases/tag/sources) release, including the 6.6 kernel
tree and the Klipper commit the board firmware is built from. Each release's
`kiln-os-<version>-licenses.tar.gz` lists every package with its licence,
version and source archive, and holds the licence texts.
