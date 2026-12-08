# Creator 5 Pro eMMC layout and boot chain

The stock partitions, how stock boots, and how it takes updates. The AD5X's equivalent is
[../boot-slots.md](../boot-slots.md); the two are built the same way.

## The eMMC

58.2 GiB (`A31M8C`, 122 142 720 sectors of 512 bytes), HS200. The two 4 MiB eMMC boot
partitions (`mmcblk0boot0`, `mmcblk0boot1`) are empty: nothing boots from them.

GPT partitions of the user area (sectors of 512 bytes):

| Partition | Name | Start | Size | Contents |
|---|---|---|---|---|
| (before p1) | | 0 | 2048 (1 MiB) | GPT, and the boot loader (U-Boot SPL) |
| mmcblk0p1 | `kernel` | 2048 | 16 384 (8 MiB) | Kernel, slot A |
| mmcblk0p2 | `rootfs` | 18 432 | 204 800 (100 MiB) | Root file system (squashfs, read-only), slot A |
| mmcblk0p3 | `kernel2` | 223 232 | 16 384 (8 MiB) | Kernel, slot B |
| mmcblk0p4 | `rootfs2` | 239 616 | 204 800 (100 MiB) | Root file system, slot B |
| mmcblk0p5 | `ota` | 444 416 | 2048 (1 MiB) | Boot slot flag |
| mmcblk0p6 | `usershare` | 446 464 | 2 097 152 (1 GiB) | ext4, `/usr/prog` (Klipper, Moonraker, the stock app, libraries) and `/etc` |
| mmcblk0p7 | `userdata` | 2 543 616 | 11 935 744 (5.7 GiB) | ext4, `/usr/data` (configs, G-code, logs, zMod) |

The partitions end at 7070 MiB; the remaining 51 GiB of the eMMC are not partitioned.

## How stock boots

1. The X2600's boot ROM loads the U-Boot SPL from the first MiB of the eMMC (Ingenic U-Boot
   2013.07, built 2025-11-11, with DDR detection for the X2600 E/M/H/N variants).
2. The SPL reads the `ota` partition. It holds a text flag: `ota:kernel` boots `kernel` with
   `root=/dev/mmcblk0p2`, `ota:kernel2` boots `kernel2` with `root=/dev/mmcblk0p4`. This unit
   has `ota:kernel`.
3. The SPL starts the kernel itself (there is no full U-Boot stage) with this command line:

   ```
   console=ttyS0,115200n8 loglevel=8 mem=236M@0x0 rmem=16M@0xec00000 rtos_size=4M@0xfc00000
   init=/linuxrc root=/dev/mmcblk0p2 rootwait rootfstype=squashfs ro lpj=11476992
   ```

   The memory part is filled in by the SPL (`mem-start ... mem-end` in its template): this unit
   gets 236 MiB for Linux, 16 MiB reserved and 4 MiB for the RISC-V core, so 256 MiB of RAM in
   total.
4. The kernel is Ingenic's 5.10.186. `/usr/prog/app_startup.sh` loads the board's modules (MCU
   helper, Wi-Fi, touch, display), mounts `/usr/prog/etc` over `/etc`, checks a USB stick for an
   update, flashes MCUs that have an update flag, and starts the stock app.

This is the same scheme as the AD5X's stock system, and Kiln OS's A/B design and recovery
([../boot-slots.md](../boot-slots.md), [../recovery-os.md](../recovery-os.md)) are built on it.

## How stock takes updates

At every start, `app_startup.sh` mounts a USB stick (the first FAT partition that mounts) and
looks for `Creator5Pro-*.tgz`. It unpacks the newest one to `/usr/data/update` and runs its
`runFirmwareExe.sh` with the machine name `Creator5Pro` and product ID `0029`. A
`runFirmwareExe.sh` at the top of the stick is run directly. This is how Kiln OS installs from
stock on the AD5X ([../install.md](../install.md)), so the same route is open here.

## The backup

The stock system of the first unit was backed up on 2026-12-08 over SSH (zMod's root login),
while it was running:

| File | What |
|---|---|
| `mmcblk0-first7070M.img.gz` | Sectors 0 to the end of `userdata`: GPT, SPL, all seven partitions |
| `mmcblk0boot0.bin`, `mmcblk0boot1.bin` | The eMMC boot partitions (empty) |
| `mmcblk0-gpt-backup-last33.bin` | The last 33 sectors: the backup GPT |

`usershare` and `userdata` were mounted read-write during the copy, so their file systems in
the image are as after a power cut: `fsck` may have something to fix. The SPL, the kernels, the
root file systems and the `ota` flag were not being written and are exact. The checksums of the
image against the printer are in `remote-md5.txt` next to the files (kept by the maintainer,
not in this repository).
