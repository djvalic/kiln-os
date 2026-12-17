# Neptune 4 Max bring-up

Status: **experimental**. The images build and the system runs on one
printer (results below); nothing has been printed yet. Every step on the printer needs the owner's go, on an idle printer.

## Build

On a build machine (not the printer), from the repository root, with
Buildroot checked out in `buildroot/src` (`buildroot/README.md`):

    buildroot/board/neptune4max/build.sh                  # recovery, system, uboot, image
    buildroot/board/neptune4max/build.sh system           # only the main image (the recovery built before: the image carries it)
    KERNEL=6.18 buildroot/board/neptune4max/build.sh      # the 6.18 LTS fallback

| Stage | Output |
|---|---|
| recovery | `buildroot/output-neptune4max-recovery/images/neptune-recovery/` (Image, uInitrd, dtb) |
| system | `buildroot/output-neptune4max/images/rootfs.squashfs` (with `/boot/Image`, the device tree and the recovery in `/usr/share/kiln/recovery`), `boot.scr` |
| uboot | `buildroot/output-neptune4max-image/out/bootloader/` (idbloader.img, uboot.img, trust.img); downloads U-Boot and the pinned rkbin files (`board/neptune4max/PINS`) |
| image | `buildroot/output-neptune4max-image/out/`: `neptune4max-emmc.img.zst` (the whole eMMC), `neptune4max-system.squashfs` (one slot), `SHA256SUMS` |

Build machine: what Kiln OS's builds need, plus for U-Boot (Neptune OS
built it in an Ubuntu 24.04 container): Python with Pillow and setuptools,
pyelftools, the Noto fonts (the install screens of `ad5x-system`), mtools
and dosfstools, and **SWIG 4.2 or older** first on PATH (SWIG 4.3 and newer
emit Python 2 calls U-Boot 2026.04's pylibfdt can't build:
`pip install swig==4.2.1`). U-Boot's host tools link the main build's
host OpenSSL 3 (OpenSSL 4 dropped the ENGINE API they use);
`uboot/build.sh` sets that up itself.

The kernel's options are checked after every configure
(`board/neptune4max/linux/check-config.sh`, run from
`package/neptune4max-system`): a missing option fails the build.

Tests (QEMU `virt` with a Cortex-A53, on the build machine; the kernel
carries virtio and PL011 for them):

- `board/neptune4max/test/qemu-recovery-test.sh`: the recovery (DHCP,
  static config, fallback address, SSH with keys from the boot partition,
  `neptune-flash` backup, restore and write-part, persistent host key).
- `board/neptune4max/test/qemu-image-test.sh`: the whole eMMC image with
  U-Boot's QEMU build: slot A first boot (data grown, Kiln's start
  scripts, printer_data link and owner, one watchdog feeder, klippy pinned
  to CPU 3, PREEMPT_RT, the touch screen service as klipper with the
  default `display_connector.cfg`), an update-style switch to slot B
  confirmed by `S98printer-health` (the screen config kept),
  `neptune-update --recovery` (refuses a short file and a wrong sha256,
  writes and verifies p2, boot state unchanged), the recovery the image
  carries written by `neptune-recovery-update` when p2 holds another one, a
  try that fails the health check and falls back (no recovery write and no
  recovery on request from it), the recovery after BOOTLIMIT unconfirmed
  boots, which stays over a reboot until `neptune-boot-main`, and the
  recovery on request through Moonraker, once.

The install from Elegoo's firmware ([install.md](install.md)) has its own
tests, without a printer:

- `tools/test_neptune_emmc.sh`: `board/neptune4max/tools/kiln-emmc` on
  plain files and, with root, on loop devices the size of a module
  (7.28 GiB, `--big`: 29.72 GiB too; `--out DIR`: with the real image):
  backup read twice, write and read-back, restore byte for byte, every
  refusal.
- `tools/test_neptune_board_notes.py`: which boot note comes from which
  start (`/usr/libexec/neptune/board-notes`); `tools/test_kiln_os.py` has
  Moonraker's side, and `qemu-image-test.sh` the way from a note's file to
  an announcement, the mainboard firmware on p1 and the GPT after the
  data partition grew.
- `tools/test_stage_publish.py`: the release's install files and their
  switch (`release.conf`).

`board/neptune4max/tools/neptune-flash` is the host side of the
recovery's `neptune-flash` (back up, restore or rewrite the eMMC over SSH
from a laptop).

## Flash plan (owner's printer, coming from Neptune OS 0.3)

The printer has Neptune OS's layout already: same partitions, same U-Boot,
same `boot.scr` (Kiln's `boot.cmd` is Neptune OS's, unchanged). So the
first Kiln start needs no eMMC rewrite, only one slot:

1. Back up `/data/printer_data/config` (it stays where it is, but keep a
   copy off the printer).
2. Copy `neptune4max-system.squashfs` and its sha256 to the printer and run
   `neptune-update FILE SHA256` (Neptune OS's tool, in both systems): it
   writes the slot that isn't running, verifies it and sets it to be tried
   once.
3. Reboot. U-Boot boots the Kiln slot once. Kiln's `S98printer-health`
   confirms it only when /data is the real data partition, Moonraker
   answers and klippy answers on its socket (and is ready again if it was
   ready before with the same config; an MCU version mismatch is
   accepted), within 180 s; otherwise it reboots and U-Boot goes back to
   the Neptune OS slot. The watchdog covers a hang.
4. Check: Fluidd and Mainsail on port 80, `klippy.log` (MCU connected,
   no `Timer too close`), `cat /run/kiln/klippy-cpu` (3),
   `taskset -p $(cat /var/run/klipper.pid)` (CPU 3).
5. If anything goes wrong: power off and on during the try (the slot is
   unconfirmed, so U-Boot goes back), or the recovery (p2, after
   BOOTLIMIT failed starts; SSH with `neptune/authorized_keys`). From the
   recovery back to Kiln: `neptune-boot-main` ([updates.md](updates.md),
   "Into the recovery and back").

## Updating Kiln on the printer (system, then recovery)

Kiln in one slot, the other slot gets the new system; the previous Kiln
stays as the fallback. Then Kiln's own recovery replaces whatever is on p2
(a printer coming from Neptune OS still has Neptune OS's recovery there).
From the release after v1.3.0-rc4 the new system does that last part
itself a minute or two after its first confirmed start
([updates.md](updates.md), "The recovery travels with Kiln OS"); step 5 is
then only needed for a p2 it reports it can't write.
On an idle printer, from a laptop (`<printer-ip>`; the files and their
sha256 from `buildroot/output-neptune4max-image/out/SHA256SUMS`):

1. Copy the system image to the data partition (not /tmp, it is RAM):
   `ssh root@<printer-ip> 'cat > /data/neptune4max-system.squashfs' < neptune4max-system.squashfs`
2. `ssh root@<printer-ip> neptune-update /data/neptune4max-system.squashfs <sha256>`:
   writes the slot that isn't running, reads it back, sets it to be tried
   once.
3. `ssh root@<printer-ip> reboot`. The new slot boots once; S98printer-health
   confirms it when Moonraker and klippy are healthy, else the next boot is
   the previous slot.
4. Check it is confirmed: `neptune-bootstate show` (`SLOT=` the new slot,
   `TRY=` empty, `BOOTCOUNT=0`) and `grep health /data/neptune/boot.log`.
5. The recovery, only after that:
   `ssh root@<printer-ip> 'cat > /data/neptune4max-recovery.vfat' < neptune4max-recovery.vfat`, then
   `ssh root@<printer-ip> neptune-update --recovery /data/neptune4max-recovery.vfat <sha256>`.
   It checks the file (exactly 128 MiB, FAT, with `Image`, `uInitrd` and
   `dtb/n4plus-n4max-v1.1-2.0.dtb`) and the target (p2, PARTUUID
   `...-000000000002`, 128 MiB, not mounted, not the running system),
   writes it, reads it back and compares the sha256. The boot state is left
   as it is; the recovery is only used after BOOTLIMIT unconfirmed boots
   (or the network rescue).
6. Remove the copies: `rm /data/neptune4max-system.squashfs /data/neptune4max-recovery.vfat`.

If step 5 is cut short, the system slots still boot; run it again before
the recovery is needed (a broken p2 only matters after BOOTLIMIT failed
boots).

The boot chain stays the printer's: this plan writes no U-Boot. Kiln's
build makes the same `idbloader.img` and `trust.img` as the ones on the
printer (pinned sha256); its `uboot.img` is built from the same sources
and patches but its bytes differ from Neptune OS's (another toolchain and
build date), so it is only for a blank eMMC.

The whole-eMMC image (`neptune4max-emmc.img.zst`) is for a new or blank
eMMC module in a USB adapter only; it would replace the data partition.

What changes for the owner's data on the first Kiln start:

- `/data/printer_data` stays; `/data/ad5x/` is made (Kiln's state:
  SSH host keys, plugins, switches) with `/data/ad5x/printer_data` a link.
- printer_data is owned by `klipper` (uid 1000, as on Neptune OS):
  `S05ad5x-data` runs `chown -R klipper:klipper` on it at every start.
- Kiln's own SSH host keys (new fingerprints).
- The console password is Kiln's (`lib/rootpw.sh`); SSH stays keys only
  (`/etc/default/dropbear`: `-s -g`), keys from `neptune/authorized_keys`
  on the boot partition, as on Neptune OS.
- The owner's `moonraker.conf` (`provider: supervisord_cli`) keeps working
  through the supervisorctl shim (`/usr/bin/supervisorctl` ->
  `neptune-service`); its `[update_manager]` entries for Neptune OS's
  release feed have nothing to update from on Kiln (open, below).

## Real-time kernel

The owner chose Linux 7.3.4 with `CONFIG_PREEMPT_RT` (2026-12-12), to match
the AD5X's RT kernel. RT is mainline since 6.12; no out-of-tree patch is
needed on arm64. `check-config.sh` requires `PREEMPT_RT=y`, on 7.3 and on
the 6.18 fallback.

Neptune OS decision 0009 chose plain `PREEMPT`, not RT: its timing budget
(Klipper's 25 ms TRSYNC timeout over the Eddy's USB, published A53
latencies of 0.1-0.6 ms on PREEMPT, about 0.1 ms on RT) said RT buys
nothing measurable, and it would revisit RT only if cyclictest on CPU 3
went above about 2 ms. On the owner's printer (idle, 7.3.4 RT, 60 s
cyclictest on CPU 3): 13 us average, 130 us worst; CPUs 0-2 over 30 s: 146 us
worst. Under load and during a print: not measured yet.
Under RT every interrupt handler is a thread (SCHED_FIFO 50); the IRQ
placement (`neptune-cpu-tune`: the MCU UART's interrupt on CPU 2, klippy
alone on CPU 3 with `isolcpus=3 nohz_full=3 rcu_nocbs=3`) moves the
threads with the interrupts.

Kept from Neptune OS as they are: HZ 1000, `NO_HZ_FULL`, the performance
cpufreq governor from the first instant (no governor switching under
klippy), no DDR devfreq, the `menu` cpuidle governor with CPUs 2 and 3
kept out of the deep idle state, the watchdog, PIO UARTs. From the AD5X's
6.6 RT config only the RT choice itself carries over (its HZ 100, no
cpufreq and no cpuidle are the X2600's).

To measure on the printer before RT is called good (`cyclictest` is in the
image, from rt-tests):

1. `cyclictest -m -a 3 -t 1 -p 80 -i 1000 -D 10m -q` on CPU 3, idle and
   then under load (a print, or `stress` on CPUs 0-2): max latency, against
   Neptune OS's PREEMPT figures and the 2 ms line from decision 0009.
2. The MCU link during a print: `bytes_retransmit` and `bytes_invalid` in
   klippy's `Stats` lines stay at or near 0; no `Timer too close` and no
   `Lost communication with MCU`.
3. A full print (a long one with fast moves and input shaping), compared
   with the same print on Neptune OS.

If RT is worse on any of these, `KERNEL=6.18` (also RT) or a PREEMPT build
are the fallbacks; the decision is the owner's.

## Kernel versions

- **7.3.4** is the default (`BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE`). 7.3
  is **not an LTS kernel**: its stable branch ends a few weeks after 7.4 is
  out. 7.4 was at -rc6 on 2026-12-06, so 7.3's end of life is expected
  around January 2027 (kernel.org's releases page has the date once it is
  announced). Newer 7.3 stables exist (7.3.8 on 2026-12-06); 7.3.4 is the
  version Neptune OS tested.
- **6.18.63** LTS is the fallback (`KERNEL=6.18`,
  `board/neptune4max/linux/kernel-6.18.fragment`), with the same config
  files (less `linux/kernel-7.3.config`, the one option whose type changed:
  `BOOTPARAM_SOFTLOCKUP_PANIC` is y/n on 6.18 and a count on 7.3, where
  Neptune OS's `=y` turned into 0, panic off; `check-config.sh` caught it)
  and the same device tree; 6.18 is supported into 2027 and later
  (longterm).

## Plugins: one line in your own printer.cfg

Kiln's plugin manager (`ENABLE_PLUGIN`, `DISABLE_PLUGIN`, `LIST_PLUGINS`,
`INSTALL_PLUGIN`, `printer.kiln_plugins`) is in Kiln's core Klipper file,
`/usr/share/kiln/klipper/kiln.cfg` (read-only in the image, from
`klipper/common/kiln.cfg`). Kiln's default `printer.cfg` for the Neptune
includes it. A printer coming from Neptune OS keeps its own `printer.cfg`,
which Kiln never rewrites, so without this line every plugin command is
`Unknown command` and no plugin can be turned on. Add this one line to
`/data/printer_data/config/printer.cfg`:

    [include /usr/share/kiln/klipper/kiln.cfg]

Put it after the printer's own sections and before the last
`[include user-macros.cfg]` (so your own overrides still win) and above
the `#*# <---- SAVE_CONFIG ---->` block. It adds `[kiln_plugins]`, the
include of `plugins-active.cfg` and Kiln's pause at a layer
(`SET_PAUSE_NEXT_LAYER`, `SET_PAUSE_AT_LAYER`, `SET_PRINT_STATS_INFO`;
needs the `[virtual_sdcard]` a Neptune config has). A `printer.cfg` that
has these three already (it includes `mainsail.cfg`) keeps working:
Klipper merges the sections and the later file's are used, Kiln's with
the line placed as said here. Then, on an idle printer:

1. Keep a copy first: `cp printer.cfg printer.cfg.before-kiln-plugins`.
2. Add the line, then `FIRMWARE_RESTART`.
3. `LIST_PLUGINS` answers with the plugins found. A plugin not made for
   this printer (most plugins name only the AD5X, or nothing) is turned on
   with `ENABLE_PLUGIN NAME=<name> FORCE=1` after reading its warning.

A plugin's root scripts (`root/install.sh`, `ENABLE_PLUGIN ... ROOT=1`)
and Moonraker's restart for a plugin's Moonraker part run through the root
agent's device mode from the image that has it ([updates.md](updates.md));
an older image refuses `ROOT=1` at once (no root update agent there).

## Setup wizard: one more line

The setup wizard (`SETUP_WIZARD`: probe, PID, mesh, Z offset)
is in `/usr/share/kiln/klipper/neptune4max/setup.cfg`. Kiln's default
`printer.cfg` includes it; your own adds this line after its probe
include, with the same copy-first and `FIRMWARE_RESTART` as above:

    [include /usr/share/kiln/klipper/neptune4max/setup.cfg]

Your own print macros stay. Steps and macros:
[setup-and-print.md](setup-and-print.md).

## The probe: one generated include

From plugin API 1.23 the probe is Kiln's generated
`probe-active.cfg`: the stock probe, or the probe a plugin provides (the
kiln-eddy plugin for the Eddy). A `printer.cfg` from Neptune OS replaces
its probe include (`[include eddy.cfg]`) with

    [include /home/klipper/printer_data/config/probe-active.cfg]

puts its Eddy's serial, offsets and mesh area in `kiln-eddy.cfg`, and
enables kiln-eddy; the saved Eddy calibration stays. The exact steps:
[setup-and-print.md](setup-and-print.md), "From Neptune OS's eddy.cfg to
the kiln-eddy plugin".

## Left to do

- On the printer (owner's go): the first slot install above, then the RT
  measurements, then a full print with the owner's Eddy config, then the
  setup wizard's steps and Kiln's print macros (setup-and-print.md, "To
  test on the printer").
- Screen: display_connector drives the stock Elegoo screen firmware
  (README.md, "Touch screen"); not yet run on the printer under Kiln. A
  Kiln-styled screen: [screen-plan.md](screen-plan.md).
- Updates: Moonraker's `Kiln OS` entry and the agent's install are built
  but off by default and not tried on the printer ([updates.md](updates.md)).
  The update builder builds and QEMU-tests this printer in every run and
  each release carries `kiln-os-<version>-elegoo-neptune4max-update.squashfs`;
  until the first update through Fluidd is tried on the printer,
  `neptune-update` by hand is the tested way. Release signing is not set
  up (unsigned, as the AD5X's update zip).
- kiln-host (the Rust klippy) on aarch64: off; klippy runs.
- The recovery is Neptune OS's (its banner and `neptune-flash`), not the
  AD5X's recovery OS.
- The V2.3 "USB-C" Max and the other Neptune 4 models.

## First start on a printer (2026-12-12, the owner's printer)

From Neptune OS 0.3 with the flash plan above, system image 3abbc0b0:

- First try (an earlier build): Klipper's host MCU (`[mcu rpi]`, the lights
  on gpiochip2) stopped with "Unable to open out GPIO chip line": 7.3 no
  longer sets `GPIO_CDEV_V1` by default. The update check confirmed that
  slot anyway, because Kiln's `plugins-active.cfg` made the config look
  changed. Both fixed: the option is set and required by `check-config.sh`;
  the check never confirms a Klipper shutdown and leaves Kiln's file out of
  its config record. Back on Neptune OS, its Klipper needed a
  `FIRMWARE_RESTART` (the MCU was still shut down from the Kiln start).
- Second try: confirmed by the check, Klipper ready, MCUs `mcu`, `eddy` and
  `rpi` configured, klippy on CPU 3, no "Timer too close", Moonraker
  without warnings, the web UI on port 80.
- `G28`: Z by Eddy tap at the bed centre less the probe offsets; no errors.
- Mesh: `BED_MESH_CALIBRATE METHOD=rapid_scan SCAN_SPEED=100` (the owner's
  start macro's way; a plain `BED_MESH_CALIBRATE` with this Eddy config
  tries to tap each point and stops with "Probe triggered prior to
  movement"): 31 x 31, spread 0.34 mm, against 0.41 mm under Neptune OS.
- Still to do: a print, RT figures under load.
