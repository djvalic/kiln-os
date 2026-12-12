# Kiln OS on the Elegoo Neptune 4 Max (experimental)

Device id `neptune4max`, platform `rk3328` (aarch64, Cortex-A53), status
**experimental**: images build, and the system runs on one printer (the
owner's, with a BTT Eddy): it boots, Klipper is ready, it homes and meshes
with the Eddy. Nothing has been printed yet, and no images are published. Never give these files to an AD5X or a Creator 5.

- [device.md](device.md): the device profile (generated from
  `buildroot/board/neptune4max/device.toml`)
- [hardware.md](hardware.md): the board, its MCUs and pins, and where each
  fact comes from
- [bring-up.md](bring-up.md): how to build, the flash plan, the real-time
  kernel and what is still to be done and measured

## Where it comes from

The board work is the owner's own **Neptune OS** (neptune-os, commit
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
| `buildroot/package/neptune4max-system/` (preinit, watchdog, bootstate, neptune-update, CPU and IRQ placement, S98printer-health, S55klipper-mcu, supervisorctl shim) | `system/rootfs/`, `printer-stack` |
| `buildroot/package/neptune4max-mcu-firmware/`, `buildroot/patches/neptune4max/neptune4max-mcu-firmware/` | `package/neptune-mcu-firmware` |
| `buildroot/package/neptune4max-recovery/`, `buildroot/board/neptune4max-recovery/` | `recovery/`, `common/rootfs/`, `board/neptune-recovery/` |
| `buildroot/board/neptune4max/test/` (QEMU tests) | `recovery/test/qemu-test.sh`, `tools/qemu-image-test.sh` |
| `klipper/neptune4max/` (printer.cfg, macros, probe-stock.cfg, eddy.cfg) | the printer stack's default configs (from OpenNept4une's n4max) |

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
  only.
- **Services**: Kiln's start scripts (S61klipper, S62moonraker, S63nginx,
  the web UIs, the plugins). No screen service, no kiln-host (klippy runs),
  no IFS, none of the AD5X's boot slots, boards or recovery OS.

## The Kiln OS changes it needed

Every shared file this device touches, and why. The AD5X's and the
Creator 5's builds are unchanged (their defconfigs resolve the same,
`tools/test_make_defconfig.py`, `tools/test_kiln_device.py`).

| File | Change | Why |
|---|---|---|
| `buildroot/Config.in` | `BR2_KILN_PRINTER_NEPTUNE4MAX` (aarch64 only), the three neptune4max packages | the device |
| `S04ad5x-memory` | does nothing with `/usr/lib/kiln/device/own-boot-layer` | its /tmp 24M, zram and X2600 RAM detection are the 256/512 MiB boards' |
| `S05ad5x-watchdog` | does nothing with `own-boot-layer` | neptune-preinit already feeds the watchdog; a second feeder would find it busy and stop the guard logic from making sense |
| `S05ad5x-data` | follows a linked `/data/ad5x/printer_data` | its `chown -R` must reach the folder, not the link |
| `S61klipper` | starts without `klipper.enable` with `/usr/lib/kiln/device/klipper-on`; pins klippy's threads to `/run/kiln/klippy-cpu` when that file exists | the Neptune's boards run Klipper from the factory; CPU 3 is kept for klippy |
| `S65ad5x-screen` | needs `/dev/fb0` | the Neptune has no framebuffer |
| `S70helixscreen` | needs its binary | HelixScreen isn't in this image |
| `tools/check_patch_order.py` | allows `<package>.hash` in a patch folder | the kernel's download hashes (`patches/neptune4max/linux/linux.hash`) |
| `tools/test_kiln_device.py` | knows the third device and the second platform | |

The marker files are installed only by `board/neptune4max/post-build.sh`;
the AD5X's recovery OS and the Creator 5 have none, so they run as before.
