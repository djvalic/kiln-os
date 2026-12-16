# Boot slots (A/B) on the AD5X

How the AD5X boot loader picks between the two kernel/rootfs slots, how
stock's updater switches them, and how to put our OS in the spare slot
and get back. Worked out on the laptop (2026-10-16) from the developer's eMMC
backup (see `docs/ad5x/emmc-backup.md`)
and the stock 3.1.0 updater scripts; since then run on the printer (the
install log below).

## Summary

- **U-Boot proper never runs.** The **U-Boot SPL** (2013.07, board
  `x2600_base`) loads the Linux kernel itself and starts it.
- The SPL reads the first sector of `ota`. If its first 11 bytes are
  `ota:kernel2`, it boots `kernel2` with `root=/dev/mmcblk0p4`.
  Anything else (`ota:kernel`, zeros, garbage) boots `kernel` with
  `root=/dev/mmcblk0p2`.
- The SPL doesn't read the GPT. Partition positions are **compiled
  into the SPL**.
- **There is no fallback**: no boot counter, no CRC check, no other slot
  after a failure, no console prompt, no key or GPIO check, and no
  USB or SD boot in the SPL.
- So a slot-B system that fails before it can switch the flag back
  stays stuck. The way out is the SoC's USB boot ROM, on the bench:
  a USB cable to **J28** (the mainboard's OTG port, a 5-pin connector)
  and Ingenic's USBCloner to reprogram the eMMC ("J28", below).

## Layout of the first MiB (user area of `mmcblk0`)

| Offset | Size | What |
|---|---|---|
| 0x0 | 0x80 used | Ingenic boot ROM parameter block, magic `INGE`, inside the protective-MBR sector (MBR signature at 0x1FE) |
| 0x200 | | GPT header (`EFI PART`) |
| 0x400 | 7 × 128 B | GPT entries (p1–p7) |
| 0x4400 | 0x4600 | SPL image: header `LPSM` (`MSPL` reversed) with the number of 512-byte blocks the boot ROM loads at 0x4404, then at 0x4500 a second copy of the `INGE` block, then code from 0x4C00. Loaded at 0x80001000 (code at 0x80001800). In the Sep 2024 build its code and data end at 0x88F7, the boot ROM loads up to 0x8A00 (0x23 blocks), then `0xFF` fill up to 0xA400; in the Nov 2025 build its code and data run to about 0x8F40, then `0xFF` fill. The header fields are decoded in `u-boot/README.md` |
| 0xA400 | 0x2AE40 | U-Boot 2013.07 proper, the same build as the SPL, linked at 0x80100000. In the Nov 2025 build its relocation table runs from 0x34A00 to 0x35240. Not started by the SPL in normal boot |
| 0x35240 to 0x100000 | | zero; U-Boot's `env_mmc` would keep its environment at 0x8A400 (0x8000 bytes, CRC32 + data), never written so far |

The eMMC boot areas (`mmcblk0boot0/1`) are all zero.

**The boot loader differs between units.** The first unit examined had
`2013.07` built `Sep 26 2024 - 23:34:47`; the one examined on 2026-11-14
has `2013.07-00437-g6b5883518-dirty (Nov 11 2025 - 18:29:19)`, SPL and
U-Boot proper alike. The fixed positions are the same in both (`INGE` at
0x0, GPT at 0x200/0x400, `LPSM` at 0x4400, the `INGE` copy at 0x4500, code
at 0x4C00, U-Boot proper at 0xA400), but everything inside the SPL moved:
its end, its strings and its partition table (below), and the `userdata`
size. Offsets inside the SPL taken from one dump don't hold for another
printer: find strings and tables by searching. Reading the first MiB is
safe (`dd if=/dev/mmcblk0 bs=1M count=1`).

### U-Boot proper (unused)

Its default environment (file offset 0x2C100) is `bootargs=` (empty),
`bootcmd=` (empty), `bootdelay=1`, `baudrate=115200`, `loads_echo=1`. It has
no bootcount, `bootlimit` or `altbootcmd`. No saved environment block
exists in the first MiB: `env_mmc` keeps one block of 0x8000 bytes
(CRC32 + data) at eMMC byte offset 0x8A400 (`mmc_get_env_addr()`, Nov
2025 build), all zero so far. With a bad CRC it uses the default. It
has a prompt (`x2600_base# `), `Hit any key to stop autoboot`, `mmc`,
`fatload`/`ext4load`, `tftpboot`, `bootm`, a custom `boota` (Android)
command and `softburn` ("Ingenic usb soft burn"). Because the SPL never
loads it, none of this is reachable on a stock unit. A way to reach it
is described under "Recovery options".

It has no console strap of its own: it prints with PC6 low (there is no
`serial pio` code outside the SPL).

**Chainload test, 2026-11-14 (Nov 2025 build, no eMMC writes):** U-Boot
proper (0xA400-0x35240, 175,680 bytes) run from the stock kernel with
`kernel-ingenic66/chainload`, its trampoline's `LOAD_ADDR` changed from
0x80F00000 to 0x80100000, and PE9/PE10 set to UART0 first (stock sets
PE11/PE12 only).

1. It prints its banner and `Board: x2600_base`, then hangs at `DRAM:`. Its
   SoC check reads the eFuse (0x13480000) and polls the ready bit with no
   timeout, and stock Linux has the eFuse clock off (`CLKGR` 0x10000020
   bit 0 set, 0xA2742F8B).
2. With that bit cleared first, it finds `SOC: X2600H`, `512 MiB`,
   relocates (U-Boot at 0x8FFA0000, `malloc()` from 0x8EF78000) and prints
   `Now running in RAM - U-Boot at: 8ffa0000`, then nothing more, before
   `MMC:`, and no answer to keys. Unproven guess: it takes the RAM as one
   512 MiB block from 0 and lands in the RISC-V co-processor's region
   (`rtos_size=4M@0xfc00000`; its `malloc()` area also covers
   `rmem=16M@0xec00000`), and the co-processor, which the SPL started,
   keeps running through a chainload. If so, the same may happen when the
   SPL starts it from a kernel slot.


## What the SPL does (from disassembly)

1. Prints its banner (`U-Boot SPL 2013.07-00190-g82c76c87e-dirty`) and
   `test uboot` on ttyS0 (PE9-PE12, 115200), but only when GPIO 70 (PC6)
   reads high at start; production boards hold it low (R232/R233), so it
   prints nothing. Sets up clocks and DDR (W634GU6QG).
2. Starts MSC0 (0xB3450000, the eMMC) and probes the card as SD, then
   as MMC. It doesn't look at any other boot device.
3. Looks up `ota` in its **built-in partition table**: 8 entries of
   {name, start LBA, sectors}, compared by exact name:

   | Name | Start LBA | Sectors | GPT agrees |
   |---|---|---|---|
   | xboot | 0x0 | 0x800 | (no GPT entry) |
   | kernel | 0x800 | 0x4000 | p1 |
   | rootfs | 0x4800 | 0x32000 | p2 |
   | kernel2 | 0x36800 | 0x4000 | p3 |
   | rootfs2 | 0x3A800 | 0x32000 | p4 |
   | ota | 0x6C800 | 0x800 | p5 |
   | usershare | 0x6D000 | 0x200000 | p6 |
   | userdata | 0x26D000 | 0xBAC000 | p7 |

   That is the Sep 2024 build. In the Nov 2025 build the table is at
   eMMC offset 0x8C64 ({name pointer, start LBA, sectors}, 12 bytes each),
   p1–p6 the same, and `userdata` **0xB62000** sectors. On each unit
   examined the GPT matches its own SPL, so `/data`'s size differs between
   units. The SPL never reads its `userdata` entry.

   **Changing the GPT does not move what the SPL boots.** Never move
   p1–p5.
4. Reads 1 sector of `ota` (LBA 0x6C800) and compares it with
   `ota:kernel2` over 11 bytes (`strncmp`). If it matches, it uses partition
   `kernel2` and the bootargs string with `root=/dev/mmcblk0p4`.
   Otherwise it uses `kernel` and the string with `root=/dev/mmcblk0p2`.
   Both strings are fixed in the SPL (file offsets 0x81F8 and 0x8474 in
   the Sep 2024 build; in the Nov 2025 build `ota:kernel2` is at 0x8B14
   and the bootargs follow from about 0x8BBF):
   `console=ttyS0,115200n8 loglevel=8 [mem-start…mem-end] init=/linuxrc
   root=/dev/mmcblk0pN rootwait rootfstype=squashfs ro lpj=11935744`. The
   placeholder is replaced with `mem=`/`rmem=`/`rtos_size=` values.
   Only the root device differs between the two slots.
5. Reads the first sector of the chosen kernel partition and parses a
   legacy uImage header. It checks **only the magic 0x27051956**. It
   checks neither the header CRC nor the data CRC. With the magic
   present, it reads `ih_size + 64` bytes to `ih_load - 64` and, if
   `ih_os` is Linux, jumps to `ih_ep` with the bootargs. Without the
   magic, it treats the partition as raw U-Boot: it reads 512 KiB to
   0x80100000 and jumps there without arguments.
6. If the header read fails, it skips loading and goes on to the jump
   with whatever image info it has. The result is undefined, but it never
   tries the other slot. The "kernel not found" path can't happen because the
   table is built in.

**Its inputs, all of them:** the `ota` flag, the first 4 bytes of the
chosen kernel partition, and GPIO 70 (PC6) for its console only. That is
the only GPIO it reads (it also sets up the eMMC pins on port D and the
UART pins on port E), and its serial input routine is never called. There
is no key, strap or other boot device that sends it into U-Boot proper.

Stock kernel (`xImage-stock`): uImage, Linux 5.10.186, not compressed,
4,837,376 bytes, load = entry = 0x80F00000. The `kernel` partition is
8 MiB.

## Stock updater: how it writes a slot and flips the flag

Path: a USB stick with `AD5X-*.tgz`, then `flashforge_init.sh`
`update_kernel`. That extracts `kernel-2.0.1.tar.xz` to
`/usr/prog/PROGRAM/kernel/<ver>`, checks `md5sum -c md5sum.list` and runs
`run.sh`. `run.sh` checks `uname -m` = mips and runs
`local_ota_update.sh ota_kernel/`. The SD-NAND variant
(`ota_kernel_sd/`) is used only when `/sys/block/mmcblk0/device/type` is
`SD` and the cmdline has `dev_type=SDNAND`. Helpers are in
`/etc/ota_bin/` (stock rootfs; identical copy in
`/usr/prog/etc/ota_bin/`). The online update runs them too: the stock
UI's `UpdateManager` (`common/UpdateManager.cpp` in `firmwareExe`'s
strings) downloads the same parts (`kernel-`, `control-`, `library-`,
`software-*.tar.xz`), unpacks each with `tar -xvf` and runs its `run.sh`
(seen in the strings, not traced).

Sequence (`local_ota_update.sh`):

1. Version gate: `ota_config.in current_version=1` against
   `/etc/ota_info ota_version=0`. Because 0 < 1, every stock package
   with a kernel part re-flashes.
2. It requires `ota_v1/ota_v1.ok` and parses `ota_v1/ota_update.in`
   (`img_type` / `img_name` / `img_size` / `img_md5` for `kernel` and
   `rootfs`).
3. **Target slot = the one NOT named in `ota`** (`local_get_*_dev_path`).
   `ota` is read with `dd bs=1 count=256`, and the scripts grep for
   `ota:kernel2`: present means target `kernel`/`rootfs` (p1/p2),
   absent means target `kernel2`/`rootfs2` (p3/p4). Device nodes come
   from `fdisk -l` partition names. The target is chosen from the flag,
   not from the running root.
4. Size check: the image must fit the partition (`mmc_check_size`).
5. It writes kernel, then rootfs. Each image arrives in chunks
   (`<name>.NNNN.<md5>`), and each chunk's md5 is checked against
   `ota_md5_<name>.<md5>`. The chunks are piped by
   `ota_img_data_provider.sh` through `ota_update_{kernel,rootfs_squashfs}.sh`
   as a plain `cat … > /dev/mmcblk0pN`. Nothing is erased first, nothing
   is read back, and the whole image is not verified after writing.
6. Only if everything succeeded: `local_set_next_boot_device` writes
   `echo ota:kernel2 > /dev/mmcblk0pN` (or `ota:kernel`, the opposite of
   what was there), then `touch /tmp/ota_boot_set`. Nothing reads that
   file. The new slot is used at the next reboot.

Stock 3.1.0 package content: `xImage` 4,837,440 bytes (md5
`0eae9e9b…`), `rootfs.squashfs` 13,107,200 bytes (md5 `1d0a22a7…`).

Consequences for us:
- **A stock firmware update run from slot A (flag `ota:kernel`) overwrites
  slot B (our OS) and switches to it.** Users must not apply Flashforge
  packages with a kernel part while stock runs from slot A and our OS lives
  in slot B. (Our OS never reads such a stick; after `ad5x-restore-stock`,
  stock runs from slot B and its update writes slot A, the recovery OS: the
  way back to stock in both slots, docs/install.md.)
- Our installer must decide the target from `/proc/cmdline` `root=`,
  never from the flag alone. If the flag and the running root disagree,
  stock's logic would write the mounted root.

## Recovery options

| Option | Status |
|---|---|
| SPL fallback to the other slot | **None.** No counter, no CRC, no retry. |
| Boot loader console on ttyS0 | SPL output only, no input handling. U-Boot proper (`bootdelay=1`) is never started. Silent as shipped: the SPL sets PE9-PE12 (the DEBUG header) to UART0, then reads GPIO 70 (PC6) with its pull-up off and prints nothing when it's low. Production boards hold PC6 low with a divider (R233 to 3.3 V, R232 to GND, about 0.63 V). Held at 1.8 V at power-on, the SPL and the stock kernel print on the header ([serial-console.md](ad5x/serial-console.md)). |
| SD/USB boot from the loader | None in the SPL (eMMC only). |
| Raw U-Boot in a kernel slot | Possible in principle: a kernel partition without uImage magic is loaded as U-Boot at 0x80100000 (512 KiB), the address the shipped U-Boot proper is linked at. Writing bytes 0xA400–0x35240 of the first MiB into `kernel2` might give a U-Boot prompt (bootdelay 1) on ttyS0 when slot B is selected. Not tried from a slot; the chainload test above stops after relocation. `saveenv` writes at 0x8A400. Needs a serial line. |
| Ingenic USB boot ROM ("cloner"/usbboot) | **Works, through J28.** Every Ingenic SoC has one in mask ROM; the ROM falls back to it when it finds no valid boot loader. On the AD5X it is on the OTG controller (`13500000`), whose port is **J28**, a 5-pin connector on the mainboard (`GND GND P N 5V`, labelled `USB`). Through it, alexshev86 reprogrammed a printer's eMMC with Ingenic's USBCloner after its boot path was gone (2026-11-14, PR #66). The outside USB-C port is a different controller (downstream port 2 of the internal hub on `13540000`, a host port) and can't be used. A zeroed SPL header (sector 34) is enough for that: the ROM then goes to USB mode by itself, no K4 (alexshev86's test, 2026-11-16, #68; restore steps in `docs/own-boot-loader.md`, "If nothing starts"). With a valid SPL on the eMMC, USB boot is forced by closing **K4** at power-on, or from a running Linux by writing `0x42575302` to CPM_SLPC (`0x100000cc`) and rebooting (both alexshev86, #68; `u-boot/USB-BOOT.md`). |
| Stock (slot A) selected again without our OS running | Only by writing `ota` from outside: USB boot ROM, or a U-Boot prompt as above. Nothing on the printer does it by itself. |

Because of this, the safety has to come from our own install procedure
and early-boot logic, described next.

## Recommended install + rollback procedure

Prerequisites: whole-eMMC backup on the laptop (done, `docs/ad5x/emmc-backup.md`);
our rootfs has already booted from the USB test stick (same kernel, same
userspace); root SSH from stock.

Image requirements:
- Kernel: legacy uImage, `ih_os` = Linux, size + 64 ≤ 8 MiB. The
  printer's own stock kernel, copied from the slot stock runs in (releases
  carry no kernel; see "Kernel partitions" below), until we have our own.
- Rootfs: squashfs (LZO, as stock) ≤ 100 MiB (ours is ~83 MB with the recovery OS inside, v0.0.6; git adds ~4 MB). It
  must provide `/linuxrc` (`init=/linuxrc` is fixed; Buildroot's links to
  busybox) and must work with `root=/dev/mmcblk0p4 ro`.

Install, run from stock in slot A:
1. Check `/proc/cmdline` has `root=/dev/mmcblk0p2` and `head -c 11
   /dev/mmcblk0p5` is not `ota:kernel2`. Stop otherwise.
2. Check that p3/p4 are not mounted. Check the GPT names p3=`kernel2`,
   p4=`rootfs2`, p5=`ota` and their start sectors (0x36800, 0x3A800,
   0x6C800), which must match the SPL table above.
3. On the printer, check the uImage magic and size and the squashfs
   magic `hsqs` of the files to be written. Then `dd` them to
   `/dev/mmcblk0p3` and `/dev/mmcblk0p4` (`conv=fsync`).
4. Read back exactly the written lengths and compare sha256 with the
   source files. Drop caches first (`echo 3 > /proc/sys/vm/drop_caches`)
   so the device is really read. On any mismatch, stop without touching
   `ota`.
5. Flip as stock does: `echo ota:kernel2 > /dev/mmcblk0p5; sync`. Read
   back the first 11 bytes.
6. Reboot.

Our OS, early boot ("try once"). This is the only automatic fallback
available, so it belongs in the first init script:
- As soon as `/` is mounted and init runs, write `ota:kernel` (stock)
  to p5 and sync. A crash, hang or power cut after this point then
  returns to stock on the next power cycle.
- Once the system is healthy (network, SSH, Klipper up), write
  `ota:kernel2` back.
- Failures *before* init (bad kernel, unreadable squashfs, missing
  `/linuxrc`) can't be caught this way. Steps 3–4 and the earlier USB
  stick test are the protection against those. If one happens anyway,
  only the USB boot ROM through J28 (or a serial U-Boot) can recover.

Rollback from our OS: `echo ota:kernel > /dev/mmcblk0p5; sync; reboot`.
Stock in slot A is untouched and boots as before. Offer this as a
command and a UI button.

Updating our OS later: from our OS (slot B running), only p4/p3 are ours
and p4 is mounted. Either switch to stock first and rewrite slot B from
there, or write a new image only after `ota` points at stock (with the
same read-back check), then flip back.

Never: move or resize p1–p5, write the first MiB, or apply a Flashforge
package with a kernel part while our OS lives in slot B.

## J28: the OTG port

**J28** on the mainboard (`FFP0302_Main_Board_V3.0.1`) is a white 5-pin
connector labelled `USB`, pins `GND`, `GND`, `P`, `N`, `5V` (P and N are
D+ and D-), fitted but unused as shipped. According to alexshev86 (PR #66)
it is the X2600's OTG controller (`13500000`). Next to it is an empty USB-C
footprint labelled `USB2`, with test pads `B5`, `RX`, `TX`, `B8` below it;
what that one connects to isn't known.

The connector pinout of the FFP0303 board is in [ad5x/pinout.md](ad5x/pinout.md).

J28 serves two purposes:

- **Recovery:** the boot ROM's USB boot mode is on this controller. With
  Ingenic's USBCloner, the eMMC can be reprogrammed after the boot path is
  gone (done by alexshev86, PR #66). It is the only known way back from a
  bad SPL, a kernel slot that hangs before Linux, or a U-Boot that hangs.
- **A second USB host port** in normal use, separate from the internal
  hub that the camera, the Wi-Fi and the outside USB-C port share. An EBB42
  toolhead board (`1d50:614e`, CDC-ACM) works on it as `/dev/ttyACM0` under
  Klipper: on 5.10 the controller is `dwc2 13500000.otg` and the board
  `usb 2-1` (full speed); on 7.3.3 it is `dwc2 13500000.usb` and `1-1`.

### Recovery with USBCloner (alexshev86, PR #66)

What worked, restoring a whole eMMC image to a printer whose SPL no
longer started:

- **Tool:** Ingenic USBCloner **v2.5.36.1** (`cloner-2.5.36.1-windows_alpha`).
- **Board config:** `configs/x2600/x2600_mmc0_ddr3_linux.cfg` (platform
  `X2600`, eMMC on MSC0, DDR3).
- **Config → POLICY:** exactly one entry enabled, all others disabled:
  type `FILE`, ops `MMC0`, offset `0x0`, attribute the raw image of the
  whole eMMC main area (on that unit 7,837,587,456 bytes, 15,307,776
  sectors).
- **MMC tab:** `Force erase = None` (the image holds everything).
  **DEBUG tab:** `Readback` and `CRC/Transfer check` on.
- **Result:** the boot phase ran to 100%, then the policy write, 15-40
  minutes in all. Power and USB untouched until it finished; the printer
  booted normally afterwards.

Notes:

- **One whole-disk image, not per partition.** The boot loader and the
  GPT are in the same range (sectors 0-2047, before p1), so there is no
  separate SPL or U-Boot step.
- **`boot0`/`boot1` aren't used on this board** (the loader is in the main
  area) and the policy leaves them alone. **RPMB isn't covered** either;
  the printer doesn't appear to use it.
- **The target eMMC must be at least as large as the image,** or the write
  fails partway.
- **A whole-disk clone carries the donor's GPT.** Cloning between boards
  with different eMMC sizes transplants the partition table too: that is
  how one unit got a 32 GB `alternate_lba` on an 8 GB part (issue #29).
  Stock 5.10 tolerated it; mainline's `efi.c` didn't. Fix the GPT after
  such a clone.
- **No jumper was needed:** with the SPL gone, USBCloner found the X2600
  as soon as the cable was on J28. Closing the pad pair **K4** made no
  visible difference on that unit, most likely because its ROM went to
  USB anyway.
  K4 does force USB boot with a valid SPL on the eMMC (alexshev86, #68):
  it changes the boot-select straps `boot_sel[2:0]` (R370-R374 next to
  K4) from `101` (eMMC) to `111` (USB). Without opening anything but J28,
  a running Linux gets there with `devmem 0x100000cc 32 0x42575302` and a
  reboot (CPM_SLPC, Ingenic's `softburn` request; a power cycle boots
  normally again). `u-boot/USB-BOOT.md` has both and the bench procedure.

To check which port a connector is: plug any USB device into it and see
whether it appears on the `13500000` controller's bus. Before connecting a
PC to J28, measure `5V`: if the printer powers it, don't connect a second
supply.

## Open questions

- The quoted running cmdline (developer's printer) has no `lpj=11935744`, but the SPL's
  string ends with it. Re-read `/proc/cmdline` on the printer to confirm
  the SPL is the cmdline source (or find what strips `lpj`).
- Does the stock kernel reboot on panic? There's no `panic=` in the
  cmdline, and `CONFIG_PANIC_TIMEOUT` is unknown (the kernel payload's
  strings aren't readable as plain text). Does anything enable a hardware
  watchdog before init? If neither, a slot-B root mount failure hangs
  with no reboot.
- X2600 boot ROM: which SoC pins carry the three `boot_sel` straps, and
  the order of boot media for each value (#68 measured `101` normal, `111`
  with K4 closed = USB). An open X2600 USB loader exists now
  (`u-boot/tools/ad5x_usbboot.py`, stage 1 only; untested on hardware).
- Why does U-Boot proper stop after relocating under chainload (see
  "Chainload test")? The co-processor's memory, or a device Linux left
  running? Would it also stop when the SPL starts it from a kernel slot?
- The `INGE` block at 0x0 holds the SPL length and the clock settings the
  boot ROM applies before loading it (Ingenic's `spl_params_fixer`); no
  checksum. Decoded in `u-boot/README.md` ("The boot ROM header"). Which of
  the length fields the ROM uses is still to be seen on hardware.
- The 2026-11-14 unit's eMMC (SanDisk `DA2016`, 30,777,344 sectors,
  14.7 GiB) is about 7.8 GiB bigger than its last partition: both layouts
  look sized for an 8 GB part. `userdata` is last, so it could grow
  without touching what the SPL reads.
- How the `rtos` image (RISC-V co-processor, `rtos_size=4M@0xfc00000`)
  is loaded: the SPL table has no `rtos` partition, and the stock scripts'
  `local_get_rtos_dev_path` would find none.

## Implemented: try once

`S01ad5x-tryboot` (first init script) writes `ota:kernel` when the kernel
command line has `root=/dev/mmcblk0p4`; `S99ad5x-booted` (last) writes
`ota:kernel2` again once the start is confirmed (below, "Boot
confirmation"). A system that fails after its init has started comes back
up on the other slot at the next boot. Both do nothing in USB test mode or
when booted from slot A.

The slot is also read from `root=PARTLABEL=rootfs` /
`root=PARTLABEL=rootfs2` (as a boot loader of our own would pass it; main
OS `slot.sh` and recovery `rc_slot` alike), and `S01ad5x-tryboot` leaves
the flag alone unless the other slot holds both a squashfs root and a
kernel partition starting with a uImage whose header CRC is right. The
flag rule itself is unchanged: after `S99ad5x-booted` it is on this slot,
which the "start-up finished" check of `S99ad5x-update-recovery` relies
on. The update agent, `ad5x-update` and `ad5x-boot-recovery` also need
`/run/ad5x-booted`, which `S99ad5x-booted` makes after the flag
(`start_done` in `lib/slot.sh`): when `S01ad5x-tryboot` left the flag on
this slot because the other can't start, the flag alone would say
start-up had finished from the first second.

## Boot confirmation

When a start counts as working is the printer's `[boot] confirm`
(`device.toml`, `docs/devices.md` "Boot confirmation"), written at build
time into `/etc/kiln/health.conf`. Before, the AD5X confirmed a
start as soon as dropbear ran. On 2026-12-16 a broken image could not
look up any user: dropbear refused every login, nginx, Klipper and
Moonraker failed, and the start was confirmed all the same, so nothing
fell back by itself.

`"ssh"` (the Creator 5, and an image without `health.conf`): as before,
`S99ad5x-booted` confirms when dropbear runs.

`"printer-stack"` (the AD5X) has two layers.

**The floor**, at every start, in `S99ad5x-booted start` (shell only, no
waiting):

1. `/data` is the data partition (ext4), not `S05ad5x-data`'s tmpfs;
2. `id -u root` is 0, `id klipper` and `id www-data` succeed (the same
   user lookup dropbear does);
3. root's login shell from `/etc/passwd` runs, and `/etc/shadow` has a
   line for root;
4. something listens on port 22 (`/proc/net/tcp`, `tcp6`), asked once a
   second for up to 10 s (dropbear may still be binding).

A floor that fails: not confirmed, logged (console and `ad5x-bootlog`,
which survives the reset until the next start writes its own), kept on
/data (below), `sync`, `reboot`. On the chain from the stock
kernel the flag is still on slot A, so the printer comes up in the
recovery OS; under Kiln's U-Boot the start counts as unconfirmed and
U-Boot falls back (7.3 -> 6.6 -> the recovery OS).

**The printer stack**, only at the first start of a new release, in the
background: a new release is one whose release key isn't
`/data/ad5x/health/confirmed-release` (written at every confirmed start).
The key is two lines: `/etc/ad5x-release` and `content ID`, the ID from
`/etc/kiln-content-id` (`board/common/content_id.py`, the last step of
`board/common/post-build.sh`: sha256 over every file's path, mode and
content and every link, without `/etc/ad5x-release`; on every printer,
Buildroot and Yocto alike), else `/etc/kiln-version`'s `COMMIT`, else
`-`. So two builds with the same release line (a test build of the same
version and day) are told apart. A record in the older format (the
release line alone) never matches: the printer stack is checked once,
then the record is rewritten. A printer's own post-build script and the
image's packing run after the ID and aren't in it.
`S99ad5x-booted` doesn't confirm then; it starts
`/usr/libexec/kiln/printer-health try` (the Neptune 4 Max's helper, now
shared) and is done. The helper confirms with `S99ad5x-booted confirm`
when, within 300 s of its start and no later than 720 s after boot:

- Moonraker answers `/server/info` (not needed while
  `printer_data/config/moonraker.conf` is missing: `S62moonraker` doesn't
  start Moonraker then);
- klippy (Python klippy or kiln-host) answers `info` on
  `comms/klippy.sock`. "ready" is needed only when klippy was ready before
  with the same config files (`/data/ad5x/health/klippy-ready`: the
  sha256 of klippy's `.cfg` files, without `plugins.cfg` and
  `plugins-active.cfg`, which Kiln OS writes); an MCU protocol error is
  accepted (the boards get this release's firmware), a shutdown never is.
  With Klipper switched off (no `/data/ad5x/klipper.enable`) klippy isn't
  needed. While `ad5x-mcu` reports a board update that failed or waits
  for a power-cycle (`/run/ad5x/mcu-state`), any klippy state but shutdown
  is accepted. When kiln-host stops and Python klippy takes over, the
  socket is gone for a while: the helper keeps asking until its limit.

A check that fails: logged (`ad5x-bootlog`, console, syslog), `sync`,
`reboot`, and `reboot -f` if that hasn't happened 60 s later; but never
while klippy says a print runs or is paused (it waits for the print to
end). An error of the helper itself counts as a failed check.
`HEALTH_REQUIRE_READY=yes` or `no` in `/data/ad5x/health.conf` always or
never requires "ready" (default `auto`, as above).

`S99ad5x-booted confirm` confirms the start (the flag, Kiln's kernel's
start record, U-Boot's state, `/run/ad5x-booted`, the release record) and
then runs `S99ad5x-install-recovery` and `S99ad5x-update-recovery` again:
at boot they found the start unconfirmed and left slot A for later. Not
one that already got past that check this boot (the confirm came before
it ran; `/run/ad5x/install-recovery.checked`, `update-recovery.checked`).
The two writers also take turns on slot A (`flock` on
`/run/ad5x/slot-a.lock`, from the check of slot A to the end of the
write): a run that finds the lock taken starts again in the background,
waits for it and checks slot A again, so a recovery OS the first run
wrote isn't written twice. On 2026-12-16 two `S99ad5x-update-recovery`
runs 14 s apart (the boot's and the confirm's) overlapped: the first
wrote and verified slot A, the second still read the old ID and then
failed on the first's mounted partition.

The floor alone confirms, and the printer stack's result is only logged
(`printer-health log`):

- while a first install from stock isn't finished
  (`/data/ad5x/install/recovery.squashfs` there, or the install state
  `flag-set`): a false failure there would send the printer back to stock
  and block a new install;
- with `/data/ad5x/health.off` (the way out of a check that keeps failing
  for a reason of your own: create it from the recovery OS's SSH, or
  during the check; the helper confirms when it appears);
- `S99ad5x-booted early`: `ad5x-mcu` runs it before it asks for the
  eboard's power-cycle, so the power-cycle doesn't count as a failed
  start. `S99ad5x-booted start` later only watches.

On a start of a known release the floor confirms at once and the helper
only records whether klippy gets ready (`printer-health watch`).

The watchdog's start-up limit (`S05ad5x-watchdog`, Kiln's U-Boot only) is
900 s: the helper's 720 s and its 60 s to `reboot -f` end before the
feeder stops (900 s less its 120 s timeout). On the chain from the stock
kernel there is no such guard: the helper reboots by itself.

Known limits:

- a start that fails only in userspace on 7.3 is recorded by U-Boot as
  `failed-mainline`, as a 7.3 that didn't start (`ad5x-kernel retry`
  clears it);
- a start in extended memory (`docs/memory.md`) cut short by a power
  cycle or a hang is still blamed on the memory: Kiln's U-Boot records
  `failed-mem` (copied into `/data/ad5x/kernel/extended-memory-failed` at
  the next start), on the chain `S00ad5x-kernel` finds the start's
  `extended-memory-pending`. The printer then stays in standard memory,
  also after a good fallback, until `ad5x-memory extended on`; what needs
  extended memory (Tailscale, for one) doesn't start. Only a start that
  failed the floor or the printer stack check, and said so before its
  reboot, is not blamed ("Failures kept on /data" below). On 2026-12-16
  the broken image's two floor failures, before this record existed, left
  `extended-memory-failed` behind (U-Boot's `failed-mem`, copied by the
  next start's `S00ad5x-kernel`);
- a `moonraker.conf` or printer config broken by its owner, plus an
  update, sends the printer to the recovery OS; `health.off` lets it
  start;
- the slot A writes (`S99ad5x-install-recovery`, `S99ad5x-update-recovery`)
  happen later in such a start, after the confirm;
- plugin root boot scripts (`S69ad5x-plugin-boot`) wait for the confirm
  for 5 minutes at most;
- without a working `python3` the helper can't run: under Kiln's U-Boot
  the watchdog's limit resets the printer; on the chain from the stock
  kernel it stays unconfirmed until the next power cycle, which starts the
  recovery OS.

### Failures kept on /data

A floor that fails, and a printer stack check that fails
(`printer-health` runs `S99ad5x-booted failed MESSAGE`, its `FAIL_CMD`,
before it reboots; that time counts inside its 60 s to `reboot -f`), are
kept before the reboot, synced:

- `/data/ad5x/health/log`: time, which check, why, the release, the
  kernel and the memory mode; the newest 100 lines are kept. The boot
  trace in `ota` only keeps the last start's lines, so this is where the
  reason of a start before that one is found;
- `/data/ad5x/kernel/userspace-failed`: one line per failed start,
  `UBOOT|PENDING|CHECK|WHY|WHEN`. UBOOT is Kiln's U-Boot's state of that
  start (`6.6 RELEASE ext|std TRIES`, `-` without Kiln's U-Boot), PENDING
  the chain's `extended-memory-pending` line (`-` when not extended on
  the chain). Removed at the next confirmed start, and by the recovery
  OS's `rc_uboot_fresh` once it has zeroed U-Boot's sectors.

The next start reads it before it blames the memory: U-Boot's
`failed-mem` ("6.6 RELEASE did not finish starting with extended
memory") is not copied into `extended-memory-failed` when a line's UBOOT
is that kernel and release in extended memory (`uboot_mem_mirror`, from
`S00ad5x-kernel` and `S99ad5x-booted`; the recovery OS's
`rc_uboot_fresh` too); on the chain `S00ad5x-kernel` only drops
`extended-memory-pending` when a line's PENDING is the same line, and the
start counts for the kernel as any unfinished one. Each says so on the
console, in the boot trace or history, and in the health log. Extended
memory stays on. `failed-mainline` (a 7.3 start that failed) is not
cleared this way. A power cycle or a hang writes nothing: blamed as
before. The recovery OS's `rc_uboot_fresh` also names the main OS's last
failed check in its "U-Boot's last fallback was" history line. That is
a change to the recovery OS's `lib/recovery.sh` (shared by the recovery
image): it needs a test boot of the recovery OS.

### The Neptune 4 Max

The Neptune 4 Max uses the same helper with its own settings
(`neptune4max-system/health.conf`: U-Boot's tried slot, `neptune-bootstate
confirm`, `/data/neptune/boot.log`, 180 s), as its Neptune OS helper did
(`docs/neptune4max/updates.md`).

## Install log (developer's printer)

| Date | Step | Result |
|---|---|---|
| 2026-10-16 | Slot B kernel (p3) | sha256 `3144440205c5f17e…` = stock kernel in the eMMC backup; left as is |
| 2026-10-16 | Write rootfs2 (p4) from slot A (root p2, flag `ota:kernel`, p4 unmounted) | `rootfs.squashfs` 64,217,088 bytes; read-back sha256 `c93e6f28a9639ffb…` = image |
| 2026-10-16 | Smoke test under the real kernel | p4 mounted read-only as squashfs; `/linuxrc` present; in a chroot: Python 3.14.5, klippy + chelper, Moonraker, HelixScreen, nginx, Dropbear, BusyBox all run |
| 2026-10-16 | First flag flip to slot B | Booted slot B; S01 reset the flag; the board reset during S06 (stock drivers): came back up on stock. No logs |
| 2026-10-16 | Second try, with the boot trace | Trace: all steps fine up to `start S06ad5x-modules`, then reset |
| 2026-10-16 | Third try: drivers in stock's order (utils, gpio_backlight first), PC11 heartbeat and display via stock's cmd_gpio/cmd_fb from slot A | **Booted on slot B**: rcS done at 13.1 s, S99 set `ota:kernel2`; Klipper ready, IFS connected, Moonraker, Fluidd, HelixScreen, SSH (root password from stock). Touch needed `tsc2007_touch` (loaded by stock's app_startup.sh), added to S06 |

## Updating the installed system

The running root (slot B) can't be rewritten while booted from it. Until
there are two open slots: `echo ota:kernel > /dev/mmcblk0p5`, power-cycle
(stock), write p4 and verify, `echo ota:kernel2 > /dev/mmcblk0p5`,
power-cycle.
| 2026-10-16 | First update through stock (flag to stock, power-cycle, write p4, verify, flag back, power-cycle) | `13f2587d…` installed; slot B boot 14.3 s; touch (`tsc2007_touch`) and Wi-Fi driver (`8821cu`, `wlan0` present) load at boot |

## Both slots ours: `ad5x-update`

Since 2026-10-16 the image runs without stock in slot A: `S07ad5x-board` runs
the PC11 heartbeat, display and logo with stock's board tools (`cmd_gpio`,
`cmd_fb`, `cmd_jpeg_display` and their Ingenic libraries). They were bundled
in the image at first; since 2026-10-17 images are vendor-free and use the
printer's own copies in `/data/ad5x/vendor` (`docs/install.md`). Try once works for either slot (`/usr/lib/ad5x/slot.sh`):
`S01ad5x-tryboot` points the flag at the other slot, `S99ad5x-booted` back at
this one.

`ad5x-update [--reboot] [--replace-stock] IMAGE|- [SHA256]` (on the printer):
writes the idle slot, read-back and mount check (`/etc/ad5x-release`,
`/linuxrc`), copies this slot's kernel if the other differs, flips the flag.
Never touches the running slot. From the laptop:

```
ssh root@PRINTER ad5x-update - $(sha256sum < rootfs.squashfs | cut -d' ' -f1) < rootfs.squashfs
```

`--replace-stock`: when the idle slot holds stock, its root (squashfs
`bytes_used`) and kernel are first saved to `/data/ad5x/stock/` with sha256s.
Restore stock into a slot from our system: write `rootfs.squashfs` to that
slot's rootfs partition and `kernel.img` to its kernel partition, then set the
flag to that slot.

## With the recovery OS in slot A (docs/recovery-os.md)

The main OS's `ad5x-update` no longer writes the idle slot (that would be
recovery). `ad5x-update [--reboot] FILE.swu|-` stages a signed `.swu` in
`/data/ad5x/update`, points the flag at recovery and reboots; recovery
installs and verifies slot B and boots it. `ad5x-update --install-recovery
[--replace-stock] IMAGE|- [SHA256]` writes the recovery image into slot A
(only from slot B, only an image with `/etc/ad5x-recovery`, saving stock to
`/data/ad5x/stock` first when slot A still holds it). Try once on the main
OS now falls back to recovery.

## First install from stock: the installer (docs/install.md)

`tools/install/ad5x-install.sh` (USB stick through stock's
`flashforge_init.sh` hook, or SSH) does the procedure above on any AD5X running
stock, whichever slot stock runs from:

| Stock runs from | Written now (from stock) | Boot flag | First start |
|---|---|---|---|
| slot A (`root=/dev/mmcblk0p2`, flag not `ota:kernel2`): the usual case | main OS → `rootfs2` (p4); stock kernel p1 → p3 | `ota:kernel2` | main OS with try-once (a failure returns to stock in A); once up, `S99ad5x-install-recovery` writes the recovery OS into slot A (`ad5x-update --install-recovery --replace-stock`) |
| slot B (`root=/dev/mmcblk0p4`, flag `ota:kernel2`): after a stock update | recovery OS → `rootfs` (p2); stock kernel p3 → p1 | `ota:kernel` | recovery installs the main OS from `/data/ad5x/update` into slot B, flag → B |

The target slot is chosen from `/proc/cmdline` `root=` and must agree with the
flag. Before anything is written: the SPL table checked against the GPT, stock
root and kernel saved to `/data/ad5x/stock`, the vendor files copied to
`/data/ad5x/vendor`. Each slot write is read back (sha256) and mounted; the flag
is the last write and is read back.

## Kernel partitions

Kiln OS releases contain no Flashforge kernel. With Flashforge's boot
loader both kernel partitions hold the printer's own stock kernel (with
Kiln's SPL they hold Kiln's 6.6, below):

- the installer copies the running slot's kernel to the other kernel
  partition (skipped when equal) and saves it in `/data/ad5x/stock/kernel.img`;
- main-OS updates are rootfs-only: recovery keeps `kernel2` after checking its
  uImage header; an empty `kernel2` gets recovery's own kernel (p1); no
  kernel anywhere refuses the update before writing (`ad5x-slot-b.sh`);
- `ad5x-update --install-recovery` copies the main OS's kernel (p3) to p1 when
  they differ;
- `ad5x-restore-stock` writes the saved `kernel.img` back with stock's root.

On the developer's printer both kernel partitions already hold the stock kernel
(install log above), so nothing changes there.

Writing a kernel partition (`ad5x-update`'s copy into p1, `ad5x-slot-b.sh`'s
copy into an empty `kernel2`): the first 4 KiB are zeroed first, then the
rest is written and synced, then the first 4 KiB (the uImage header), then
it is read back and compared. A copy cut short leaves no uImage header,
never a valid header over a broken body, and `S01ad5x-tryboot` keeps the
flag off that slot. `ad5x-boot-recovery` checks slot A's kernel whole
(header and data CRC) before it points the flag there. A kernel inside a
private `.swu` (`make_swu.sh -k`) is written by SWUpdate's raw handler,
which this order does not cover.

## Saved first MiB

The main OS saves the first MiB of the eMMC once, read only, to
`/data/ad5x/stock/boot.img` with `boot.img.sha256` and `boot.img.info`
(which SPL: its `U-Boot SPL 2013.07 ...` banner) (`S99ad5x-booted`, slot B).
Only Flashforge's: `INGE` at 0, a GPT at 0x200, `LPSM` at 0x4400 and the
SPL 2013.07 banner in the SPL; anything else (Kiln's own SPL) is logged and
not saved. A short read is reported apart from a missing GPT. It counts as
saved only when `boot.img` is exactly 1048576 bytes and `sha256sum -c
boot.img.sha256` passes; otherwise (a power cut while saving) it is saved
again. Each file goes under a temporary name first, synced, `boot.img`
renamed last. It is this printer's own boot block, GPT and
SPL as they were before any boot loader of ours is written. The recovery OS
writes it back with `ad5x-restore --i-know /data/ad5x/stock boot` (checks
the size, exactly 1 MiB, the sha256 file, and the content even with
`--i-know`: `INGE` at 0, `EFI PART` at 512, the SPL table's partitions in
its GPT as on this disk; reads it back). Copy it off the printer
too: a boot loader that no longer starts can only be repaired through J28.

A second copy goes to usershare's `kiln-stock-backup/` with the other stock
files (`S99ad5x-stock-copy`). That copy keeps its `boot.img` when a newer
copy has none (after a wipe of `/data` it can't be saved again once Kiln's
SPL is in). Return to Flashforge firmware and `ad5x-bootloader-install`
look for `boot.img` in `/data/ad5x/stock`, then usershare's
`kiln-stock-backup/`, then a USB stick's `kiln-stock-backup/`.

## Kiln's U-Boot: confirmed starts

Kiln's own U-Boot (`u-boot/`; installed only when the owner asks, with
`ad5x-bootloader-install`, [own-boot-loader.md](own-boot-loader.md))
counts each start of the main OS in the `ota` partition before it starts
it (state, `ota` 0x90000) and takes the next kernel down when starts stay
unconfirmed: 7.3 after one, 6.6 after two, then the recovery OS; it never
starts Flashforge's 5.10 for the main OS (`u-boot/README.md`, "Boot
rules"). It adds `ad5x.uboot=1` to
the command line. With that, `S99ad5x-booted` confirms the start at the
point it marks start-up finished (the start confirmed, "Boot
confirmation" above, and the flag read back on this slot): it zeroes the state sector, synced, reads it back, and logs which
start it confirmed in its output and the boot trace. U-Boot's records
(`ota` 0x90200: which kernel failed, how many fallbacks, why the last one;
U-Boot never writes it past its 512 bytes: a line that doesn't fit is left
out, the sector still parses) are logged too and kept until `ad5x-kernel retry`, which zeroes them along
with S00's `failed` files; `ad5x-kernel` shows them. A start without
`ad5x.uboot=1` (Flashforge's SPL, or Kiln's SPL alone) never reads or
writes those sectors.

With `ad5x.uboot=1` the rest of the start follows U-Boot too:

- `S01ad5x-tryboot` leaves the flag on slot B: U-Boot's count covers the
  whole start, kernel and userspace. A start-up that hangs is reset by the
  watchdog: the kernel feeds it for 300 s at most until `S05ad5x-watchdog`
  starts the feeder, and that script stops the feeder (no magic close)
  when start-up hasn't finished 900 s after boot (`START_LIMIT` in
  `/usr/lib/ad5x/watchdog.conf`; not while Klipper prints). The reset
  comes 120 s later and U-Boot counts the start as unconfirmed.
- `S00ad5x-kernel` never chainloads (U-Boot chose the kernel).
- No Flashforge kernel is left in a slot once Kiln's SPL is in the first
  MiB (whoever started the boot): `S99ad5x-update-recovery` puts the main
  OS's own 6.6 (`/usr/lib/ad5x/kernel66/xImage`, the one running, or on
  7.3 one not recorded as failed) into p1 (`ad5x-update
  --install-recovery`) and p3 (`ad5x-update --kernel2`), header last, read
  back; nothing ever puts kernel2's 5.10 back while Kiln's SPL is there.
  U-Boot starts the recovery OS only from Kiln's 6.6 in p1 (patch 0027),
  and Kiln's SPL alone (U-Boot proper missing or failing) starts 6.6
  directly from the flagged slot with the stock command line: no
  `ad5x.uboot=1`, so `S01ad5x-tryboot`'s try-once guards that start, as on
  the chain. With Flashforge's SPL p1 gets kernel2's kernel as before,
  never Kiln's 6.6 or Kiln's U-Boot. In the recovery OS an update that
  brings a kernel, and `ad5x-restore` of any kernel but Kiln's 6.6 into a
  slot, are refused under Kiln's SPL; Flashforge's first MiB goes back
  only over Flashforge's 5.10 in both slots (`ad5x-restore ... kernel=
  kernel2= boot`, or `tools/bench/ad5x-spl-flash --restore`, which puts
  the saved `/data/ad5x/stock/kernel.img` back first).
- The recovery OS's "Boot main OS" and a finished install zero U-Boot's
  state and records and drop S00's `failed` files (`rc_uboot_fresh`), so
  the main OS gets fresh tries: U-Boot has no other kernel to fall back
  to, and the kernel release string is the same in every build.
- Going back to stock is the recovery OS's Return to Flashforge firmware
  (`ad5x-return-stock`, `docs/recovery-os.md`): Kiln's U-Boot out of
  0xA400 first, then stock's root and 5.10 into slot B, the flag last.
  Flashforge's own SPL goes back too whenever this printer's saved
  `boot.img` is found and matches (the default; `--keep-kiln-spl` keeps
  Kiln's SPL). Without one, Kiln's SPL stays and starts stock from slot B
  like Flashforge's SPL.
  `ad5x-restore-stock` (both systems) leads there.

## Stock on Kiln's SPL (a return that kept it, or found no boot.img)

Kiln's SPL in the first MiB, no U-Boot at 0xA400 (zeros, or Flashforge's
unused U-Boot bytes from `boot.img`), U-Boot's `ota` sectors zeroed, slot B
Flashforge's 5.10 and stock root, slot A Kiln's recovery OS on Kiln's 6.6.
Kiln's SPL boots the flagged slot with the stock command line, as
Flashforge's SPL does: stock from slot B (`ota:kernel2`); with the flag on
slot A the recovery OS. Unlike Flashforge's SPL it checks the kernel's CRCs
and tries the other slot when the flagged one doesn't start
(`u-boot/README.md`, "Tries"). Flashforge's 5.10 in a slot is fine here:
the rule "no Flashforge kernel in a slot under Kiln's boot loader" holds
only while Kiln's U-Boot is installed. Stock's own updater writes the slot
the flag doesn't name (slot A) and flips the flag; Kiln's SPL starts its
5.10 there as well. The Kiln OS install stick works again (the install
state is `returned`); it installs Kiln OS as on any stock printer, with
Kiln's SPL left in place (no U-Boot until a loader install adds it).
