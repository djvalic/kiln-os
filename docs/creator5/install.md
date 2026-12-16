# Installing Kiln OS on the Creator 5's eMMC (design)

How Kiln OS is to be installed on a Creator 5 / 5 Pro running its stock firmware, how it starts
from the eMMC, how it goes back to stock, and what happens when an install stops half way. The
AD5X's installer and slot design ([../install.md](../install.md), [../boot-slots.md](../boot-slots.md),
[../recovery-os.md](../recovery-os.md)) are the model; this page says what carries over, what
doesn't, and what is still unknown.

**State: phase 1's installer written and tested on image files only; never run on a printer.**
Today the Creator 5 runs Kiln OS only from a USB stick, chainloaded from the stock kernel
([bring-up.md](bring-up.md)), and nothing has written its eMMC. The code: a read-only inspector of
the eMMC and the phase 1 installer (below, "The inspector" and "The installer"). The Creator 5
build still makes no install or update files, and `tools/make_swu.sh` still refuses a Creator 5
root; both stay so until the steps below have been done on a printer (E7).

## What is known (checked offline, 2026-12-08)

All of this was read from the eMMC backup of the first unit ([emmc-layout.md](emmc-layout.md),
"The backup") on a PC: no printer was touched.

| | Finding | How |
|---|---|---|
| Stock SPL | `U-Boot SPL 2013.07-00437-g6b5883518-dirty (Nov 11 2025 - 18:29:19)`: the same banner as the AD5X unit examined on 2026-11-14 ([../boot-slots.md](../boot-slots.md)). Its partition table is at 0x8C64 of the first MiB and `ota:kernel2` at 0x8B14, as in that AD5X's build. The table matches the Creator 5's GPT exactly, `userdata` included (0xB62000 sectors) | strings, table read at 0x8C64 |
| Slot choice | The SPL looks up `ota` in its table, reads one sector of it to 0x80100000 and compares the first 11 bytes with `ota:kernel2` (`strncmp`, called at 0x80004138). Equal: `kernel2` and the command line with `root=/dev/mmcblk0p4`. Anything else (including no `ota`): `kernel` and `root=/dev/mmcblk0p2` | disassembly of 0x80003FE8-0x800041C8 (SPL loaded at 0x80001000) |
| Kernel load | The uImage header parser (0x800033E8) checks only the magic 0x27051956. With it, the image is loaded to `ih_load - 64` with `ih_size + 64` bytes; without it, 512 KiB are loaded to 0x80100000 and started as U-Boot. A failed header read skips the load and jumps anyway | disassembly |
| Fallback | **None.** No boot counter, no CRC check, no second slot. A slot that doesn't start fails the same way at every power cycle while the flag names it. The same as the AD5X's SPL | disassembly |
| Slots now | `kernel` (p1): `Linux-5.10.186+`, 4,837,376 bytes, not compressed, load = entry = 0x80F00000; it is stock's kernel package 2.0.5 (the same MD5 as the copy stock keeps in `/usr/prog/PROGRAM/kernel/2.0.5`). `kernel2` (p3): another 5.10.186 build, 4,857,856 bytes (the one before the update). `rootfs` and `rootfs2`: the same stock root (squashfs, LZO, 17,554,973 bytes used). Flag: `ota:kernel` and two newlines | `c5-emmc-inspect.sh --full` on the backup |
| Stock's updater | The AD5X's scripts (`/etc/ota_bin/local_ota_update.sh`): it writes the kernel and root of the slot the flag doesn't name, then flips the flag. Stock's kernel package 2.0.5 runs it, so a Flashforge update with a kernel part writes slot B while stock runs from slot A | stock root and `usershare` read from the backup |
| Watchdog on stock | Stock loads `soc_watchdog.ko` with `wdt0_is_enable=0 wdt1_is_enable=0`, and its command line has no `panic=`, but `kernel.panic` is 10 at run time (read on the unit, E5), so a stock 5.10 kernel that panics restarts after 10 s. One that hangs without a panic (`panic_on_oops` 0, watchdog off) stays hung until a power cycle | stock root, the unit |
| USB hook | Stock's `/usr/prog/app_startup.sh` (software 1.9.7; the running one is the same plus zMod's three lines) mounts each FAT partition of `sda` in turn at `/mnt` (`sda1` to `sda4`, or `sda` itself). If `Creator5Pro-*.tgz` is there it installs the newest one as firmware and looks no further. Otherwise it runs `/mnt/runFirmwareExe.sh Creator5Pro 0029` as root, before Wi-Fi, touch and the app start. Exit 0: stock sleeps (`sleep 100000`, the printer waits); any other exit: stock goes on starting. There is no `flashforge_init.sh` hook as on the AD5X | stock `app_startup.sh` from `usershare` |

So the boot chain, the flag and the slot rules are the AD5X's. What differs: the AD5X's stock
hook is `flashforge_init.sh`, the Creator 5's is `runFirmwareExe.sh`; the Creator 5 has no known
way to write the eMMC from outside (the AD5X has J28 and its boot ROM's USB mode); and Kiln OS on
the Creator 5 never runs on the stock kernel's drivers (below).

## 1. The layout

### Phase 1: stock in slot A, Kiln OS in slot B

| Partition | Today | Phase 1 |
|---|---|---|
| first MiB (GPT, SPL) | Flashforge's | unchanged, never written |
| `kernel` p1 | stock 5.10 (2.0.5) | unchanged |
| `rootfs` p2 | stock root | unchanged |
| `kernel2` p3 | an older stock 5.10 | a copy of p1 (the kernel the bring-up chainloaded from) |
| `rootfs2` p4 | stock root | Kiln OS, the Creator 5 image |
| `ota` p5 | `ota:kernel` | `ota:kernel2`; Kiln's try-once moves it at every start (below) |
| `usershare` p6 | stock's programs, `/etc` | unchanged (read only, `noload`) |
| `userdata` p7 | stock's `/usr/data`, zMod | Kiln's files added in `/usr/data/ad5x` (`/data/ad5x`), stock's left alone |

Stock stays complete and startable in slot A. That is how the AD5X ran from its first install
(2026-10-16) until its recovery OS existed. It keeps the way back to stock one flag write, and it
keeps a failed Kiln OS start falling back to a working system (try-once).

The AD5X's "recovery OS in slot A, main OS in slot B" fits the Creator 5 as far as the eMMC and
the SPL go: same partitions, same flag, same rule. It doesn't fit yet because the recovery image
is the AD5X's hardware: an 800x480 landscape UI (the Creator 5's panel is 480x800 portrait), the
PC11 heartbeat in `S07ad5x-board` (on the Creator 5 PC11 is a regulator, [hardware.md](hardware.md)),
the AD5X's vendor modules on the stock kernel (`S06ad5x-modules`), the TSC2007 touch.

### Phase 2: recovery in slot A, as on the AD5X

Once there is a Creator 5 recovery image: recovery in slot A, main OS in slot B, stock saved in
`/data/ad5x/stock` (root, both kernels) and in `usershare`'s `kiln-stock-backup/`, as on the AD5X.
Phase 1 printers get there the AD5X way: the main OS writes the recovery OS into slot A once it
has started completely (`S99ad5x-install-recovery`), stock saved first.

### How the slot is chosen

The stock SPL decides, from the flag alone (above): `ota:kernel2` over the first 11 bytes starts
slot B, anything else slot A. Kiln OS writes `ota:kernel2` and `ota:kernel` followed by a newline,
as stock does (`lib/slot.sh`'s `set_flag`); the inspector reads it as the SPL does.

### The kernel: chainload at every start

With Flashforge's SPL every start begins on the stock 5.10 kernel in the slot's kernel partition
(p3 for slot B), which mounts Kiln OS's root, and Kiln's first start-up script hands over to
Kiln's 6.6 with `chainload.ko` (`S00ad5x-kernel`), as on the AD5X. Every bring-up run has made
this hand-over from p1's kernel ([bring-up.md](bring-up.md), runs 1-9), with the memory words
`S00ad5x-kernel` would pass too (`mem=252M@0x0`, no `rmem=`, `rtos_size=4M@0xfc00000`) and
`fbcon=rotate:3`. What the bring-up didn't do: start Kiln's root on the stock kernel first (it
used its own `/init` on 6.6); that part is E4 below.

Unlike the AD5X, Kiln OS on the Creator 5 never runs its userspace on the stock kernel: it has no
list of the Creator 5's vendor modules (touch `gt9xx_touch`, panel `lcd_kx070_u1`) and needs none,
because 6.6 has every driver built in. So when the chainload fails, the Creator 5 can't carry on
on 5.10 as the AD5X can; it has to go back to the other slot (try-once, below).

**Kiln's own boot loader later, not now.** The Creator 5's stock first MiB is byte for byte the
one printer 2 (an AD5X with the same X2600E, SoC info `0x18000`, 256 MiB) came with, and printer 2
has started from Kiln's SPL and U-Boot since 2026-11-17; `u-boot/tools/check_first_mib.py` takes
it (every DDR table of Kiln's SPL is in the 00437 build with the same values, the clocks too). A
first MiB that doesn't start can only be repaired from outside: on the AD5X through J28 and the
boot ROM's USB mode; on the Creator 5 the matching header, J29, is not fitted (a backup that
needs a header soldered on). So Kiln's SPL and U-Boot run on a Creator 5 first without
writing anything (the chainload-test SPL from Linux), and the first MiB is written only after
that and its own decision. The rescue once Kiln's boot loader runs: holding the touchscreen at
start picks the recovery OS (the Creator 5 has no Ethernet, so no network rescue in U-Boot).

### Try-once before the chainload

On the AD5X, `S01ad5x-tryboot` points the flag at the other slot after the chainload, in the 6.6
start, and `S00ad5x-kernel` falls back to running on 5.10 when a chainload never reached
userspace. On the Creator 5 the flag has to move first: `S00ad5x-kernel` (on 5.10, slot B) points
the flag at slot A, synced and read back, and only then chainloads (its `chain_only_pass`, for a
printer whose `device.toml` says `[boot.vendor_kernel] runs_main_os = false`). A hang in the chainload, in
6.6's early start or in Kiln's start-up then comes back to stock at the next power cycle; a hang
after 6.6 has armed the watchdog resets by itself. `S99ad5x-booted` points the flag back at slot B
once start-up has finished, as now. What this can't cover: the stock kernel failing in slot B
before Kiln's first script runs (section 5).

## 2. The install path from stock

### Three ways in

| | Stock's USB hook | SSH from zMod | Installer booted from the stick |
|---|---|---|---|
| Entry | `runFirmwareExe.sh` at the top of a FAT stick, run by stock's start-up as root | root shell on stock (zMod's), the same installer by hand | `chainload-c5.sh` over SSH starts Kiln's 6.6 and a root from the stick, which writes the slots |
| Needs | nothing but the stick | zMod (or another root login) | zMod, as for the bring-up |
| Who writes the eMMC | stock's 5.10 kernel and its eMMC driver | stock's 5.10 | Kiln's 6.6 eMMC driver, which has never written this eMMC (the bring-up mounted it read-only only) |
| Interactive | no: screens and a log on the stick | yes: `--check` first, watch every step, stop at any point | yes |
| Risk of its own | the hook runs in stock's start-up: stock's `reboot` waits there (the AD5X's experience, `restart()` in `ad5x-install.sh`); a `Creator5Pro-*.tgz` on the stick wins over it | zMod's chroot (refused, as the AD5X installer does) | a second, untested writer |

**Recommended: one installer that runs on stock 5.10**, first over SSH with the user present
(`--check`, then the install), and later from the stock USB hook for owners without zMod. The
writes are the same either way, made by the same kernel and eMMC driver as stock's own updater,
which has written these slots before (the 2.0.5 kernel package). The stick-booted 6.6 is used
only to test the written slot before the flag moves (step 5 below), never to write.

### The steps and every eMMC write

Checks first; nothing is written before all pass. They are the inspector's keys
(`c5-emmc-inspect.sh`) plus the AD5X installer's own:

- device tree `ingenic,x2600`; stock's machine name `Creator5Pro` (or the non-Pro's, open, below);
- the image's boards (its `/etc/kiln/device.json` `compatible`,
  [../devices.md](../devices.md), `[device] dt_compatible`) against the device tree: refused
  when the tree is another Kiln printer's board. Stock's 5.10 says only `ingenic,x2600`,
  which names none, so on stock the image's `VERSION_CODENAME` (`Creator5`) decides, as before;
- `first_mib=ok`, `boot_loader=flashforge`, `spl_table=matches`, `gpt=ok`;
- `running=A`, `flag_agrees=yes`, `kernel_A_kind=stock` with `hcrc=ok dcrc=ok`, `root_A=squashfs`;
  stock in slot B is refused in phase 1 (open, below);
- p3, p4 and p5 not mounted; not inside zMod's chroot; stock (`/etc/ota_bin` present), not Kiln OS;
- the image is a Creator 5 image (`VERSION_CODENAME="Creator5"` in its `os-release`), never the
  AD5X's, and fits 100 MiB; the bundle matches its `SHA256SUMS`;
- room on `userdata` for the saved copies (about 30 MB).

| # | Write | Where | Check after | Undo |
|---|---|---|---|---|
| 1 | Stock saved: `rootfs.squashfs` (p2's used bytes), `kernel.img` (p1), `kernel2.img` (p3 as it is now), `SHA256SUMS`, `MANIFEST.txt` | files in `/usr/data/ad5x/stock/` (`userdata`) | `sha256sum -c` after a cache drop | delete the folder |
| 2 | Install state and log | `/usr/data/ad5x/install/` (`state`, `install.log`) | | delete the folder |
| 3 | p1's kernel into `kernel2`: first 4 KiB zeroed, the rest written and synced, then the header (the AD5X's order: a cut write leaves no uImage magic, never a valid header over a broken body) | p3, 4,837,440 bytes | read back, SHA-256 equal to p1's; inspector `kernel_B` `hcrc=ok dcrc=ok`, `same_kernel=yes` | `kernel2.img` back the same way |
| 4 | Kiln OS root | p4, the image's size (at most 100 MiB) | read back, SHA-256 equal to the image's; superblock `hsqs`; mounted read-only (squashfs): `/etc/ad5x-release`, `/linuxrc`, `VERSION_CODENAME` | p2's root back into p4 (`rootfs.squashfs` from step 1; identical to what p4 holds today) |
| 5 | Nothing: **test boot** of the written slot from RAM. Over SSH, `chainload-c5.sh` with `root=/dev/mmcblk0p4 ad5x.noslot` (Kiln's 6.6 on the installed root, no flag write). Not part of the USB install until the experiments below have run | | Kiln OS comes up from p4, as in bring-up run 8 | a power cycle |
| 6 | The boot flag, last: `ota:kernel2` and a newline | p5, sector 0 (the first 12 bytes) | read back; inspector `boots=B` | `ota:kernel` |

After the flag, the next start is Kiln OS from slot B. From then on Kiln OS itself writes:

- `ota` sector 0, twice per start: `ota:kernel` before the chainload, `ota:kernel2` when start-up has
  finished (try-once);
- its boot trace in `ota` at 64 KiB (`ad5x-bootlog`; the SPL reads only sector 0, stock's scripts
  the first 256 bytes);
- files in `/data` (`userdata`).

Kept off on the Creator 5 in phase 1, as they are now (gated by `lib/printer.sh`): the writers of
slot A (`S99ad5x-install-recovery`, `S99ad5x-update-recovery`), of `usershare`
(`S99ad5x-stock-copy`), of the first MiB (none runs without Kiln's boot loader), and the board
flashing (`S60ad5x-eboard`). The MCUs keep stock's firmware, and Klipper stays off until
`/data/ad5x/klipper.enable` exists ([bring-up.md](bring-up.md): no heaters on the stock main-board
firmware).

### Stock running from slot B

A printer whose last Flashforge update left stock in slot B (`ota:kernel2`) has slot A idle. The
AD5X's installer writes the recovery OS into slot A then; the Creator 5 has none yet. Phase 1
refuses such a printer. Options, to be chosen when one is seen: copy stock from B into A (both
slots stock, flag to A, a restart into stock, then install); or install Kiln OS into slot A with
stock in B (the AD5X's "Main OS in slot A" case, [../recovery-os.md](../recovery-os.md)). The
first keeps one layout for every Creator 5.

## 3. Back to stock

**Phase 1: one write.** `ota:kernel` in p5 (from Kiln OS: a command, later a button; the same
`echo ota:kernel > /dev/mmcblk0p5; sync` as the AD5X's first installs), then a restart: stock
starts from slot A, which Kiln OS never wrote. A failed Kiln OS start ends there too (try-once).
The MCUs never had other firmware, so nothing else goes back.

To make the eMMC byte for byte as before, also: `kernel2.img` back into p3 (header last), p2's
root back into p4, `/usr/data/ad5x` removed; then `c5-emmc-inspect.sh --full` gives the hashes
of the backup:

| Key | Backup of 2026-12-08 |
|---|---|
| `kernel_A` | `sha256=474b116af398e055e8d3c1aec90751a4cc68778bb0d6daf8c84250bc7858254e` |
| `kernel_B` | `sha256=ea572250f0053a12a884b843c969a072a77334ded88ac8855dc49d7ff02a1d1a` |
| `root_A`, `root_B` | `sha256=28758eec613c43c3821671b6fbe6c57545fead8bb65806ab3641966f1f523fde` |
| `flag_hex` | `6f74613a6b65726e656c0a0a00000000` |

`userdata` and `usershare` are not part of that: both were mounted while the backup was made.
The same kernel and root hashes are in `buildroot/board/creator5/stock-files.txt`, which
`tools/extract-stock-files.sh` checks a unit or a backup against ([../stock-files.md](../stock-files.md)).

**Phase 2** follows the AD5X's Return to Flashforge firmware (`ad5x-return-stock`): stock's root
and kernel from `/data/ad5x/stock` (or `usershare`'s copy) into slot B, the flag last. Its
IFS and eboard steps are the AD5X's and don't apply; whether it can use Flashforge's own
`Creator5Pro-*.tgz` as a source (the AD5X's `ad5x-ff-decrypt`) is open.

While stock runs from slot A with Kiln OS in slot B, a Flashforge update with a kernel part
writes slot B and switches to it: that removes Kiln OS and leaves stock in both slots. Kiln OS
itself never reads such a stick (only stock's start-up does).

## 4. Updates (later)

Not before the install works. Until then `buildroot/board/creator5/post-image.sh` makes no update
file and `tools/make_swu.sh` keeps refusing a root whose `os-release` names another printer.

- **Phase 1:** slot B can't be rewritten while Kiln OS runs from it, and there is no recovery OS.
  The installer is the updater: flag to stock, restart into stock, run the installer again (its
  steps are checked, not repeated: the stock copy and `kernel2` are kept, p4 is rewritten), which
  ends with the flag on slot B. The AD5X's first updates went this way (2026-10-16,
  [../boot-slots.md](../boot-slots.md)).
- **Phase 2:** the AD5X's `.swu` through the recovery OS, with a printer check on both sides:
  `make_swu.sh` writes the printer into the update (from `VERSION_CODENAME`), and the recovery
  OS's `ad5x-slot-b.sh` refuses an update for another printer before writing. Without that, an
  AD5X update could be written into a Creator 5's slot B (same partition names, same sizes) and
  the other way round.

## 5. When an install stops half way

| Where it stops | Next start |
|---|---|
| Checks, steps 1-2 | stock (nothing on the slots written) |
| Step 3 or 4 (power cut, failed read-back) | stock: the flag still names slot A. Running the installer again redoes the step |
| Step 5 (test boot hangs) | the 6.6 watchdog resets the printer, or a power cycle: stock |
| Step 6 (power cut during the flag write) | the flag is one sector: the old or the new text, or something else, which the SPL takes for slot A. Stock, or Kiln OS as installed |
| Kiln OS fails after its first script | stock at the next power cycle (try-once, before the chainload on the Creator 5); a hang after 6.6 has armed the watchdog resets by itself |
| **The stock kernel in slot B fails before Kiln's first script** (p4 not mountable, no `/linuxrc`, a kernel panic) | **slot B again at every power cycle**: the SPL has no fallback, the stock kernel arms no watchdog and doesn't restart on panic (open, E5). Nothing on the printer can move the flag then |

The last row is the AD5X's too ([../boot-slots.md](../boot-slots.md), "Implemented: try once"),
where J28 and the boot ROM's USB mode are the way out. On the Creator 5 no such way is known
([hardware.md](hardware.md) section 11). What keeps that row from happening: the kernel in p3 is
a verified copy of the kernel stock starts from p1 every day; the root in p4 is read back,
mounted and started from RAM (step 5) before the flag moves; and the stock kernel's part
(mount the squashfs from p4, run `/linuxrc`, `S00ad5x-kernel`) is tried from a stick first (E4).

**Rule:** the flag is not moved to slot B on a Creator 5 before either a way to write the eMMC
from outside has been found on that printer (E2, E3), or the maintainer has decided, with the user
present and the backup on hand, to take that last row's risk with E4 and step 5 passed.

What a bad slot does at power-on is known from the disassembly: the SPL loads the slot the flag
names, every time, the same way. What is not known: whether the Creator 5's boot ROM can be put
into its USB mode, and over which connector. How to find out is below.

## 6. What becomes per-printer

What changes in Kiln OS's code before phase 1, by file. "Unchanged on the AD5X" is the rule for
each: the AD5X image, its scripts' behavior and its build output stay as they are (the AD5X takes
the default of every new setting).

| File | Change |
|---|---|
| `buildroot/package/flashforge-x2600/lib/slot.sh` | Partition names and flag format: none (the Creator 5's are the AD5X's). `kiln_kernel`: the uImage name `Linux-6.6-ad5x*` becomes the image's own (`Linux-6.6-creator5` on the Creator 5, from the build), default the AD5X's. `boot_loader`: none (the 00437 banner is found as on the AD5X) |
| `buildroot/package/kiln-system/lib/printer.sh` | A second gate next to `ad5x_only`: "installed slot scripts" that run on the AD5X and on an installed Creator 5 (`S00`, `S01`, `S99ad5x-booted`), off in the bring-up (no slot) |
| `init.d/S00ad5x-kernel` | A Creator 5 branch: the Creator 5's 6.6 (`/usr/lib/ad5x/kernel66/xImage` of the Creator 5 build), `kiln_mem` as now (the Creator 5's SPL gives the same `mem=236M@0x0 rmem=16M@0xec00000 rtos_size=4M@0xfc00000`), `fbcon=rotate:3`; the flag to the other slot before `go`; no run on 5.10 after a failed chainload (flag to the other slot and restart instead) |
| `init.d/S01ad5x-tryboot` | Runs on an installed Creator 5 (its check that the other slot can start works unchanged on stock's p1/p2) |
| `init.d/S99ad5x-booted` | Runs on an installed Creator 5: flag back, `/run/ad5x-booted`, the first MiB saved to `/data/ad5x/stock/boot.img` (reading only); the eboard record skipped |
| `init.d/S99ad5x-install-recovery` | Phase 1 on the Creator 5: only the install state `done`, no slot A write. Phase 2: as the AD5X's with the Creator 5's recovery image |
| `init.d/S68ad5x-update-agent` | The slot requests on the Creator 5: "start stock" (flag to slot A) only, and the install through its device mode's installer (`/usr/lib/kiln/device/os-update`, `docs/devices.md` "Root agent"); the rest as in [start-scripts.md](start-scripts.md) |
| `init.d/S05ad5x-data` | The AD5X's own steps as hooks in its `lib/printer-data.sh` (`ad5x-system`); the Creator 5's are the new `S05kiln-data` (`board/creator5/data-setup/`, [start-scripts.md](start-scripts.md)) |
| `tools/install/creator5/` (new) | `c5-install.sh`: the AD5X installer's structure (checks, stock saved, slot written and read back, flag last, state file, `--check`, `--retry`) with the Creator 5's checks (inspector keys), no vendor-file step, `kernel2.img` saved, the test boot over SSH; `runFirmwareExe.sh`: the USB entry (screens, log on the stick, exit 0 to hold stock on a refusal or failure) |
| `tools/make_install_stick.sh` | A printer option: the Creator 5's bundle with `runFirmwareExe.sh` in place of `flashforge_init.sh`, refusing any `Creator5*.tgz` on the stick, screens for the portrait panel (`tools/make_install_screens.py`); the AD5X's output as now |
| `tools/make_swu.sh` | Keeps refusing until phase 2; then the printer written into the update (section 4) |
| `buildroot/board/creator5/post-image.sh` | Makes the install bundle once the installer exists |
| `buildroot/board/creator5-recovery/`, `buildroot/package/flashforge-x2600-recovery/` | Phase 2: a Creator 5 recovery image (UI for 480x800 turned, no PC11, 6.6 by chainload instead of stock's modules), `ad5x-slot-b.sh`'s printer check, `ad5x-return-stock`'s Creator 5 steps |
| `moonraker/components/kiln_os.py`, HelixScreen's Return to Flashforge page | Slot actions and the way back per printer |
| `buildroot/board/creator5/device.toml` | `[boot]` and `[updates]` follow this page |

## 7. Open questions and safe experiments

All with the user present. E1, E2, E5 and E6 read only; E3 and E4 write no storage (a power
cycle undoes them); E7 is the first eMMC write and comes last.

| | Question | Experiment |
|---|---|---|
| E1 | Does the printer still hold what the backup holds? | `c5-emmc-inspect.sh --full` over SSH on stock, and again under the bring-up system (6.6): the keys and hashes of section 3, `running=A`, `flag_agrees=yes` on stock, `running=none` on the bring-up. **Bring-up half done 2026-12-08** (6.6 from the stick, `kiln-root-c5e`): flag `ota:kernel`, `boots=A`, GPT matches the SPL's table, SPL `00437` (Nov 11 2025), kernels A and B and both roots with the SHA-256s of section 3, data CRCs ok, `running=none`. **Stock half done 2026-12-09**: `running=A`, `flag_agrees=yes`, same hashes |
| E2 | Where does the X2600's OTG controller (USB0, `13500000`, stock's ADB gadget) reach a connector? | On stock: `cat /sys/class/udc/*/state` and `dmesg` while a PC is plugged into each USB port in turn (a port on the OTG controller shows a host); photos of the main board for a 5-pin header like the AD5X's J28 and for boot-select pads like its K4. **Done 2026-12-09, from outside:** the only reachable port is the USB-A host port with the stick (`13500000.otg` stayed "not attached"), so the OTG port is inside the case. Opening the case to find it is deferred by the owner; until then E3 and the boot-flag step (section 5) wait |
| E3 | Does the boot ROM's USB mode work there? | Only after E2 finds the port: the AD5X's way, a write of 0x42575302 to CPM_SLPC (0x100000cc) and a restart, with a PC running Ingenic's USBCloner or `u-boot/tools/ad5x_usbboot.py` in detect mode only. On the AD5X a power cycle boots normally again ([../boot-slots.md](../boot-slots.md), "Recovery options"); on the Creator 5 that is to be seen |
| E4 | Does the stock kernel start Kiln OS's root up to `S00ad5x-kernel`? | From RAM and the stick: `chainload.ko` starting p1's stock 5.10 (a copy from `/usr/data`) with the slot-B command line but `root=` a stick partition holding Kiln OS's squashfs, and `ad5x.noslot`. Unknown whether `chainload.ko` can start a 5.10 kernel at all (it has only started 6.6) |
| E5 | Does the stock kernel restart on panic? | `cat /proc/sys/kernel/panic` on stock (0: never). **Done 2026-12-09:** `kernel.panic` = 10 (restart 10 s after a panic), `panic_on_oops` = 0 |
| E6 | What is a Creator 5's (not Pro) stock machine name and update file? | `MACHINE=` in a non-Pro's `app_startup.sh`, from an owner or Flashforge's package; also needed by `kiln-model` ([model-detection.md](model-detection.md)) |
| E7 | The install itself, steps 1-5 | Over SSH, `--check` first; step 5's test boot from RAM. The flag (step 6) only under the rule in section 5 |
| E8 | Does every Flashforge update carry a kernel part (and so write slot B)? | Read a downloaded `Creator5Pro-*.tgz` on a PC (`kernel-*` in it, its `ota_update.in`) |
| | How many printers run stock from slot B? | The inspector's `running`/`boots` from owners willing to run it |
| | Is the SPL the same on every Creator 5 and on the 00437 AD5X units? | The inspector's `spl_banner`, `spl_table` from other units; a byte comparison with a 00437 AD5X dump |

## The inspector

`tools/install/creator5/c5-emmc-inspect.sh [--full] [--cmdline FILE|-] [DISK]` prints, read only,
what the eMMC holds for booting: the flag and the slot the SPL starts with it, the running slot
and whether the flag agrees, the GPT against the SPL's table, whose SPL is in the first MiB,
each slot's uImage header (name, size, load address, header CRC; with `--full` the data CRC and
SHA-256) and squashfs superblock (used bytes, compression; with `--full` SHA-256). `DISK` is
`/dev/mmcblk0` by default, or an image file such as the backup. Every read is `dd if=`, `head`
or `hexdump`; it mounts nothing and writes nothing but its output. It runs on stock's BusyBox
1.31 (no `od -t`), on the bring-up system and on a PC; it is not in any image yet.

Run on the backup (`--full`), it gave the "Slots now" row above, the same under stock's BusyBox
1.31.1 (run with qemu on a PC) as under a PC's shell.

`tools/test_c5_emmc_inspect.py [--shell SH]` builds eMMC images with the Creator 5's layout and
made-up contents (no Flashforge bytes) and checks every key: the flag rule (eleven bytes,
`ota:kernel2` only), the running slot, a moved or renamed partition, `userdata`'s size, another
SPL table, Kiln's SPL, kernel kinds and bad CRCs, roots, `--full`, the exit codes, that the
image is the same after every run, and that the script has no `of=`, no `mount` and no
redirection but to `/dev/null` and stderr.

## The installer

`tools/install/creator5/c5-install.sh` is phase 1 (section 2), for stock's SSH first. It runs on
stock's BusyBox 1.31 and needs the inspector and `tools/install/install-lib.sh` next to it (or,
in the source tree, one folder up). Status: tested on image files only (below); not yet run on a
printer, not in any image or bundle.

| Command | What it does |
|---|---|
| `c5-install.sh --check` | The checks of section 2 (as root, on stock); then, per step, what it would write, or that it is done. Writes nothing |
| `c5-install.sh` | The checks, then steps 1-4 (asks for `YES`, or `--yes`), step 5 printed as instructions; the flag stays on stock |
| `c5-install.sh --set-flag --accept-risk` | Step 6: p3 and p4 checked again against step 4's record, then `ota:kernel2` and a newline, read back. Without `--accept-risk` refused with section 5's rule |
| `c5-install.sh --undo [--purge]` | The flag back on slot A (when it names B), the saved root back into p4 and `kernel2.img` into p3 (first 4 KiB last), read back; `--purge` also removes `/usr/data/ad5x/stock` and `install` |
| `c5-install.sh --stock` | Back to stock: `ota:kernel` and a newline over the flag (the rest of the sector kept, so stock's `ota:kernel` and two newlines come back byte for byte), read back. Also from Kiln OS in slot B |

How it differs from the table in section 2, where the table left it open:

- The slots are written through their partition devices, `/dev/mmcblk0p3` and `/dev/mmcblk0p4`,
  and the flag through `/dev/mmcblk0p5`, as stock's own updater writes them (`echo ... >
  /dev/mmcblk0p5`): the kernel ends each device where its partition ends, so no write can reach
  p1, p2, the first MiB or another partition, whatever the installer computes. The SPL reads the
  slots by sector, not by partition, so before any write the GPT, sysfs (each partition's start,
  size and device name on that disk, and that its device node exists) and the SPL's table are
  still checked to agree: that agreement is what puts the partition devices at the sectors the
  SPL reads. Every write is `dd conv=fsync` (refused when `dd` lacks it); every read-back goes
  through the same partition device after a cache drop. The cache drop also matters for the
  inspector, which reads the whole disk (`/dev/mmcblk0`, by sector, as the SPL does): the whole
  disk's page cache is separate from each partition's. p1, p2 and the first MiB are only read,
  on the whole disk by sector (step 1's copies, the checks).
- `--disk` may name an image file (such as the backup) for `--check` only: without sysfs and
  partition devices there is nothing to tie the slots to, so every writing mode is refused. To
  rehearse on an image, attach it with `losetup -P` and give the loop device (`--disk
  /dev/loop0`; its partitions `loop0p3`... are then checked in sysfs as the eMMC's are).
- Each source is also checked against its partition's size (8 MiB for p3, 100 MiB for p4)
  before the header is zeroed, so an oversized one fails cleanly instead of being cut off at the
  device's end.
- The SPL must be the one examined (`U-Boot SPL 2013.07-00437-g6b5883518-dirty (Nov 11 2025 -
  18:29:19)`): another build is refused until someone has looked at it.
- Step 1 saves p1 and p3 whole (8 MiB each) and p4's root on its own only when it differs from
  p2's (`p4_from=` in `MANIFEST.txt`). A saved copy that doesn't verify, or isn't of this
  printer's slot A, is refused, never moved aside: its `kernel2.img` can't be saved again once
  p3 holds p1's kernel.
- Step 4 writes p4 first-4-KiB-last as step 3 does: a cut write leaves no squashfs magic.
- The image is checked before any write: listed in `SHA256SUMS`, and mounted read-only (loop)
  for `VERSION_CODENAME="Creator5"`, `/etc/ad5x-release` and `/linuxrc`.
- The undo restores the bytes the inspector hashes (p4's root up to its used bytes, p3 whole), not
  p4's slack after the stock root's end.
- State in `/usr/data/ad5x/install/state` (`state=` as the AD5X's: `prepared`,
  `kernel2-written`, `root-written`, `flag-set`, `stock`, `undone`; and `root_size`, `root_sha`,
  `root_image` for `--set-flag`). After `flag-set`, a printer back on stock is refused without
  `--retry`, as on the AD5X; after `--stock` the install runs again (the update path, section 4).

The step-5 command it prints (`chainload-c5.sh stage root=/dev/mmcblk0p4 ad5x.noslot`) follows
this page; the bring-up kit's `/init` takes its root from `c5.root=` on the stick, so how it
starts a root from p4 is still to be settled with E4.

`tools/test_c5_install.py [--shell SH] [--busybox ROOTFS]` builds made-up printers (an image
file of the eMMC's start with the Creator 5's layout and the known SPL banner, made-up kernels and
roots, a sysfs tree, stock's files; no Flashforge bytes) and runs the installer on them as a
normal user (`mount` is a stand-in that unpacks the made-up images). The partition devices are
small files in the test's `/dev` naming the disk image and the partition's sectors; a `dd`
stand-in reads and writes them as the kernel does its partition devices (inside the partition
only; a write past the end writes what fits and fails with `ENOSPC`), and `mount` mounts p4
through one; every other `dd` is the real one. It covers `--check`, every refusal (a missing
partition device, p5 mounted among them), each step's write and read-back, that the install,
`--set-flag` and the undo write only through the partition devices (p3 and p4; p5; all three)
and never the whole disk, a p4 device shorter than the image (the write stops at the device's
end, nothing after it changes, no squashfs magic is left), an image file without sysfs
(`--check` only), a second run, a stop (kill) at every point of steps 1-4 and of the undo
followed by the install or the undo, `--set-flag`, `--stock`, the update path, and in every run
that the first MiB, p1, p2 and everything after the flag sector are never written. With `--busybox` it runs
again under the Creator 5 image's BusyBox with qemu (Kiln's BusyBox, not stock's 1.31).
`tools/test_install_lib.py` runs the AD5X's installer, which now takes the shared helpers from
`install-lib.sh`, side by side with its copy from before, case by case.
