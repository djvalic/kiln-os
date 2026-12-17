# Kiln OS on the Elegoo Neptune 4 Max (experimental)

Device id `neptune4max`, platform `rk3328` (aarch64, Cortex-A53), status
**experimental**: images build, and the system runs on one printer (the
owner's, with a BTT Eddy): it boots, Klipper is ready, it homes and meshes
with the Eddy. Nothing has been printed yet. Each Kiln OS release carries its update file, which a Neptune installs only after its owner turns updates on ([updates.md](updates.md)). The files of a first install (the eMMC image and the install kit) are in a release only when the owner switched them on for it (`buildroot/board/neptune4max/release.conf`, off by default); the install from Elegoo's firmware has not been done on a stock printer. Never give these files to an AD5X or a Creator 5.

- [install.md](install.md): **the user guide**: who it is for (only the
  ribbon-cable Max, ZNP-K1 V2.0), what to buy, the backup, writing the
  eMMC module, the mainboard firmware from a microSD card, the first
  start, the wizard, updates and recovery, each step with what was tested
- [return-to-stock.md](return-to-stock.md): going back to Elegoo's
  firmware with the backup

- [device.md](device.md): the device profile (generated from
  `buildroot/board/neptune4max/device.toml`)
- [hardware.md](hardware.md): the board, its MCUs and pins, and where each
  fact comes from
- [setup-and-print.md](setup-and-print.md): the setup wizard's steps
  (probe, PID, mesh, Z offset), the probe slot (Kiln's stock probe or a
  probe plugin such as kiln-eddy, and the switch from Neptune OS's
  `eddy.cfg`) and the print macros (PRINT_START and the rest,
  KILN_Z_MODE)
- [wifi.md](wifi.md): joining a Wi-Fi network (a file on the boot
  partition, or SSH)
- [bring-up.md](bring-up.md): how to build, the flash plan, the real-time
  kernel and what is still to be done and measured
- [updates.md](updates.md): the root agent's device mode, plugin root
  scripts and Kiln OS updates through Moonraker (off by default)

## Where it comes from

The board work is the owner's own **Neptune OS** (commit
f40395c), which has run on the owner's printer since 2026-11-14. The owner
decided on 2026-12-12 that Neptune OS merges into Kiln OS: its board layer
becomes Kiln's Neptune 4 Max device, and Neptune OS isn't developed on its
own any more. Copied, with a line in each file that names its origin:

| Kiln OS | From Neptune OS |
|---|---|
| `buildroot/board/neptune4max/uboot/` (build.sh, config, env, patches) | `uboot/` |
| `buildroot/board/neptune4max/PINS` (U-Boot, rkbin) | `buildroot/PINS` |
| `buildroot/board/neptune4max/linux/` (neptune.config, tuning.config, check-config.sh) | `board/neptune/linux/` |
| `buildroot/board/neptune4max/dts/rockchip/` (only n4plus-n4max-v1.1-2.0) | `board/neptune/dts/rockchip/` |
| `buildroot/board/neptune4max/boot.cmd` | `board/neptune/boot.cmd` |
| `buildroot/board/neptune4max/image/assemble.sh`, `image/bootfs/` | `image/assemble.sh`, `image/bootfs/` |
| `buildroot/board/neptune4max/rootfs-overlay/etc/{fstab,inittab}` | `board/neptune/rootfs-overlay/` |
| `buildroot/package/neptune4max-system/` (preinit, watchdog, bootstate, neptune-update (Kiln added `--recovery`), Kiln's `neptune-recovery-update`, `fat-swap` and `S99neptune-recovery-update`, CPU and IRQ placement, S98printer-health, S55klipper-mcu, supervisorctl shim) | `system/rootfs/`, `printer-stack` |
| `buildroot/package/neptune4max-mcu-firmware/`, `buildroot/patches/neptune4max/neptune4max-mcu-firmware/` | `package/neptune-mcu-firmware` |
| `buildroot/package/neptune4max-recovery/`, `buildroot/board/neptune4max-recovery/` | `recovery/`, `common/rootfs/`, `board/neptune-recovery/` |
| `buildroot/board/neptune4max/test/` (QEMU tests) | `recovery/test/qemu-test.sh`, `tools/qemu-image-test.sh` |
| `klipper/neptune4max/` (printer.cfg, macros, probe-stock.cfg) | the printer stack's default configs (from OpenNept4une's n4max); its `eddy.cfg` became the kiln-eddy plugin (plugin API 1.23) |

What changed on the way in:

- **Kernel**: Linux 7.3.4 with **PREEMPT_RT** (Neptune OS: 6.18 with
  PREEMPT). 6.18.63 LTS stays selectable (`KERNEL=6.18`), RT on too.
  [bring-up.md](bring-up.md#real-time-kernel).
- **No /etc overlay**: Kiln's /etc is the read-only image's; what it keeps
  across boots is on /data through Kiln's own bind mounts.
- **printer_data** stays at `/data/printer_data` (Neptune OS's place), and
  `/data/ad5x/printer_data`, the path Kiln's scripts use, links to it. The
  owner's config is kept as it is.
- **Klipper's user is uid/gid 1000** on this device (Neptune OS's, not the
  AD5X's 101/103), so printer_data keeps its owner whichever OS is in the
  other slot.
- **Network**: Kiln's NetworkManager (`S40ad5x-network`), not Neptune OS's
  udhcpc; `NET_*` in `neptune/neptune.conf` now applies to the recovery
  only. Wi-Fi (the board's AP6212 module, which Neptune OS left off) is
  in the main image: [wifi.md](wifi.md), [hardware.md](hardware.md#wi-fi).
- **Services**: Kiln's start scripts (S61klipper, S62moonraker, S63nginx,
  the web UIs, the plugins), and Neptune OS's touch screen service
  (below). No kiln-host (klippy runs), no IFS, none of the AD5X's boot
  slots, boards or recovery OS.

## Touch screen

The TJC serial screen (TJC4827X243_011, 4.3 in, 480x272, Nextion
compatible, on `/dev/ttyS1` at 115200) runs its own UI firmware; the host
only sends it text, values and page changes and reads its touches. Kiln
runs the same service as Neptune OS for it: OpenNeptune3D's
**display_connector**, with the screen's stock Elegoo firmware
(`display_type = elegoo`). The screen firmware is not touched.

| | |
|---|---|
| Package | `buildroot/package/display-connector`: upstream commit `beff19fb` (main of 2026-11-19, github OpenNeptune3D/display_connector, sha256 in its `.hash`; Neptune OS runs `a9c7a63f` of 2026-06-09), Kiln's two patches in `buildroot/patches/neptune4max/display-connector` (unchanged screen fields not rewritten, ~7% of a core less at idle, from Neptune OS; the screen's Wi-Fi page says where Wi-Fi is set, "Wi-Fi on the screen" below). Installed in `/usr/lib/display_connector`, bytecode compiled in the image |
| Python libraries | `python-nextion` 2.0.0 and `python-serial-asyncio-fast` 0.14 (packages from Neptune OS, PyPI sha256); pyserial, pillow, numpy, watchdog, aiohttp from Buildroot |
| Licences | display_connector GPL-3.0; nextion LGPL-3.0; pyserial-asyncio-fast BSD-3-Clause |
| Start | `/etc/init.d/S71neptune-display` (package `neptune4max-system`, from Neptune OS's `S70display`): only with `/usr/lib/kiln/device/tjc-display` (made by `board/neptune4max/post-build.sh`, so no other printer starts it); as user `klipper` (in group `dialout`, which udev's `61-kiln-serial.rules` gives `ttyS1`; the script sets it too), `HOME=/home/klipper`, nice 19, off klippy's CPU, OOM score 300, restarted when it exits |
| Moonraker | its Unix socket `~/printer_data/comms/moonraker.sock` (`/data/printer_data/comms`, Kiln's S62moonraker with `-d` printer_data); it waits for the socket itself |
| Settings | `printer_data/config/display_connector.cfg`. A printer without one gets the image's default (`/usr/share/neptune/defaults/display_connector.cfg`: `printer_model = N4Max`, `display_type = elegoo`); an existing file (one from Neptune OS) is kept as it is. The service writes the file itself when the screen's temperature presets are saved |
| Off | `DISPLAY=no` in `/data/neptune/printer.conf` (as on Neptune OS) |
| Logs | `printer_data/logs/display_connector.log` (errors; made at the first one), `display-stdout.log` (output, tracebacks, restarts) |
| Screen firmware | `printer_data/logs/screen-firmware.txt`: the model and UI version the screen reported, and whether Kiln was tested with it ("Screen firmware versions" below) |
| In the browser | `SCREEN_MIRROR=yes` in `/data/neptune/printer.conf`: a view-only copy of the screen as Fluidd's "screen" tile ("Screen in the browser" below); off by default |
| Service buttons | `neptune-service` and the supervisorctl shim know `display`, so Fluidd's restart button for it works with a Neptune OS `moonraker.conf` |

It doesn't clash with the AD5X's screen scripts: `S65ad5x-screen` needs
`/dev/fb0` and `S70helixscreen` needs HelixScreen's binary, neither of
which this image has, and neither opens `ttyS1`. The AD5X's and the
Creator 5's images don't have the package or the marker (their defconfigs
are unchanged).

A Kiln-styled screen (own HMI) is planned: [screen-plan.md](screen-plan.md).

### Screen firmware versions

The screen's UI is its own firmware, and display_connector's page tables
fit certain versions of it. Kiln was tested on one screen only:
**Elegoo's UI 1.2.12** (`display_type = elegoo`). display_connector's own
list at Kiln's pinned commit is 1.2.11, 1.2.12, 1.2.13, 1.2.14, 1.2.14.1,
1.2.16, 1.2.17, 1.2.18 and 1.2.22 for Elegoo's UI, and 0.1.5 for OpenNeptune's
display_firmware (`display_type = openneptune`, not tested with Kiln).

At each start the display service reads the screen's model (its answer to
`connect`) and its UI version (the About page's `information.lversion`)
and writes `printer_data/logs/screen-firmware.txt` (Fluidd and Mainsail
list it with the logs). Nothing is blocked; the file's `state` line says:

| state | Means | Also |
|---|---|---|
| `tested` | a version Kiln was tested with | |
| `untested` | not tested with Kiln, but on display_connector's list: the screen should work | a `WARNING` line starting `Kiln: screen` in `display-stdout.log` |
| `unsupported` | on neither list: pages can be missing or wrong, buttons can do nothing. When the version belongs to the other `display_type`, the file says which to set | an `ERROR` line in `display_connector.log`; display_connector itself draws "WARNING: Unsupported Display Firmware Version" on the screen |
| `not read` | the screen gave no UI version (a firmware without that field, or no answer); display_connector then keeps reconnecting and the screen can stay on its start picture | the error in the file and in `display_connector.log` |

The printer is not affected by any of these: Fluidd and Mainsail work
without the screen. When reporting a screen problem, attach
`screen-firmware.txt`. The tested list is `TESTED` in
`buildroot/package/display-connector/kiln_screen/firmware.py`, the only
place; S71neptune-display runs display_connector through that module
(`python3 -m kiln_screen.firmware`), which doesn't change it.

### Wi-Fi on the screen

Settings > WLAN opens display_connector's Wi-Fi page (upstream since
2026-11): the networks around, with signal and lock icons. On Kiln OS it
only shows them, as NetworkManager last saw them (the page's refresh can't
start a new scan). Only root may change the network (NetworkManager runs
with `auth-polkit=root-only`, there is no polkit in the image), and the
service runs as `klipper`; so the page's status line says "Read only", and
tapping a network says "Set Wi-Fi in neptune.conf / or over SSH (Kiln OS
docs)" instead of asking for its password ([wifi.md](wifi.md)). Upstream's
own text there ("Restart the printer to use WiFi settings") is for its
polkit rule, which Kiln doesn't have, so a restart would not help; Kiln's
patch 0002 changes it.

### Screen in the browser

The screen can't be read back (no framebuffer, its UI runs in its own
firmware), so Kiln draws its own view of it: `kiln_screen` (Kiln's,
GPL-3.0, standard library only, in
`buildroot/package/display-connector/kiln_screen`, installed as
`/usr/lib/display_connector/kiln_screen`) keeps a model of each page from
the instructions display_connector sends (`page`, `X.txt=`, `X.val=`,
`vis`, `fill`, `xstr`, `cls`, ...) and shows it in a web page in Kiln's
colours: the page's title, the values display_connector wrote, the
buttons and touch areas from display_connector's own tables
(`src/response_actions.py`), and the shapes and text it draws. It is not
a picture of the screen: Elegoo's pictures, labels and layout are in the
screen's firmware and are never copied. Page names and ids are those of
display_connector's Elegoo mapping (`display_type = elegoo`).

**Emulator (development, no screen needed).** A stand-in screen on a
pseudo-terminal, which answers display_connector as the screen does
(`comok`, `01` after `bkcmd=3`, `get` and `sendme` answers) and sends a
click in the page back as the screen's touch event (`65` touch, `72`
number typed in, `67` touch position after `sendxy=1`). On a laptop:

```
cd buildroot/package/display-connector
python3 -m kiln_screen.emulator --dc <display_connector source> --link /tmp/ttyTJC
# pty: /tmp/ttyTJC
# web: http://127.0.0.1:8092/
```

then point display_connector at it (`[general] serial_port = /tmp/ttyTJC`
in its `display_connector.cfg`). display_connector also needs Moonraker's
Unix socket (`~/printer_data/comms/moonraker.sock`);
`tools/test_tjc_screen.py` runs it against the emulator with a fake one.

**Mirror (the real screen).** `SCREEN_MIRROR=yes` in
`/data/neptune/printer.conf`, then `/etc/init.d/S71neptune-display
restart`: display_connector runs as `python3 -m kiln_screen.mirror`,
which starts display.py exactly as `python3 -m display` does, with two
hooks on its serial protocol class (`src.tjc.TJCProtocol.write` and
`data_received`) copying each instruction and each byte from the screen
into the model. display_connector's files are not changed (no patch);
an error in the model is logged once and never reaches it. The page is
served on `127.0.0.1:8092` (nginx's `/screen/`, the port the AD5X's
screen stream uses; nothing listens there on the Neptune), and Fluidd
gets a **screen** camera tile (a Moonraker webcam: `service: iframe`,
`stream_url: /screen/`, aspect ratio 9:16; Fluidd's and Mainsail's
"HTTP page" camera), enabled while the page answers, disabled when the
service stops. `SCREEN_MIRROR=no` (the default) or `DISPLAY=no` removes
Kiln's tile entry; a `screen` webcam of your own in `moonraker.conf` is
left alone.

The mirror is **view only**: the page refuses touches (HTTP 403). A
touch from the browser would be made for the page the model shows, which
can be behind the screen, so it could move an axis or heat on a page the
person at the printer doesn't see; and it would bypass what the screen's
firmware does on that button by itself.

What the mirror can't show:

- the screen's own pictures, labels, icons and layout (only the values
  display_connector writes into them);
- page changes and keyboards the screen handles by itself without telling
  the host: the model learns the page again from the next `page`
  instruction or from the page id in the screen's next touch event;
- pressed buttons, animations, the screen's sleep timer (only its sleep
  and wake events), and thumbnails (their bytes are counted, not drawn);
- anything while display_connector is not running.

The screen draws in portrait, 272 x 480 (display_connector's drawing
coordinates), though the panel is sold as 480x272.

Tested on a laptop only (`tools/test_tjc_screen.py`: the emulator with
the pinned display_connector, a fake Moonraker, web clicks reaching it as
touches, the mirror's copy against the emulator's, S71's switch and the
tile against a fake Moonraker). Not yet run on the printer.

## The Kiln OS changes it needed

Every shared file this device touches, and why. The AD5X's and the
Creator 5's builds are unchanged (their defconfigs resolve the same,
`tools/test_make_defconfig.py`, `tools/test_kiln_device.py`).

| File | Change | Why |
|---|---|---|
| `buildroot/Config.in` | `BR2_KILN_PRINTER_NEPTUNE4MAX` (aarch64 only), the three neptune4max packages, `display-connector` and its two Python libraries | the device; its touch screen |
| `S04ad5x-memory` | does nothing with `/usr/lib/kiln/device/own-boot-layer` | its /tmp 24M, zram and X2600 RAM detection are the 256/512 MiB boards' |
| `S05ad5x-watchdog` | does nothing with `own-boot-layer` | neptune-preinit already feeds the watchdog; a second feeder would find it busy and stop the guard logic from making sense |
| `S05ad5x-data` | follows a linked `/data/ad5x/printer_data` | its `chown -R` must reach the folder, not the link |
| `S61klipper` | starts without `klipper.enable` with `/usr/lib/kiln/device/klipper-on`; pins klippy's threads to `/run/kiln/klippy-cpu` when that file exists | the Neptune's boards run Klipper from the factory; CPU 3 is kept for klippy |
| `S65ad5x-screen` | needs `/dev/fb0` | the Neptune has no framebuffer |
| `S70helixscreen` | needs its binary | HelixScreen isn't in this image |
| `S68ad5x-update-agent`, `lib/printer.sh` | gate `kiln_root_agent`: with `/usr/lib/kiln/device/root-agent` (made by `board/common/post-build.sh` from `device.toml` `[kiln] root_agent`) the agent runs its device mode: plugin root scripts, Moonraker's restart for plugins, Kiln OS updates through `/usr/lib/kiln/device/os-update` ([updates.md](updates.md)) | the root-hook plugin path and Moonraker updates; the AD5X's agent is the same with or without the marker (`tools/test_printer_gate.py`) |
| `moonraker/components/kiln_os.py` | a `Kiln OS` entry where `device.json` has `updates.package`, the installer is there and the owner made `/data/ad5x/os-updates.enable`; the file `kiln-os-<version>-elegoo-neptune4max-update.squashfs` (or the old name `kiln-os-<version>-neptune4max-update.squashfs`) | Fluidd's Update button; the AD5X's entry is unchanged |
| `buildroot/board/common/kiln_device.py`, `post-build.sh` | `[kiln] root_agent`, `[updates] package` (device.json's `updates.package` only when set) | the marker and Moonraker's file name come from `device.toml`; the AD5X's `device.json` stays the same bytes |
| `tools/check_patch_order.py` | allows `<package>.hash` in a patch folder | the kernel's download hashes (`patches/neptune4max/linux/linux.hash`) |
| `tools/test_kiln_device.py` | knows the third device and the second platform | |

The marker files are installed only by `board/neptune4max/post-build.sh`;
the AD5X's recovery OS and the Creator 5 have none, so they run as before.
