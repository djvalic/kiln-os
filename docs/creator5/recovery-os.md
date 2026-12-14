# Recovery OS on the Creator 5 (slot A)

Goal: the AD5X's layout (`docs/recovery-os.md`) on the Creator 5. Kiln OS runs in
slot B, the recovery OS in slot A, and stock no longer starts. Since 2026-12-13 the
first unit has it: a start that fails lands in the recovery OS.

Status: **installed on the first unit (steps 1-3), by hand.** Step 4 (the main
image carries it and keeps slot A current, `.swu` updates through it) is next.

## What stays the same

- **The slots, the flag and the try-once.** The Creator 5's SPL reads the same table as
  the AD5X's, except for `userdata`, which is shorter (11935744 sectors, not 12238848).
  `RC_SPL_TABLE` follows the printer.
- **The recovery tools.** SWUpdate (port 8080), `ad5x-boot-main`, `ad5x-backup`,
  `ad5x-restore`, the USB update, the network scripts, the watchdog and SSH.
- **The kernel in p1.** It stays the printer's own stock 5.10. The SPL starts it, and
  the recovery OS then chainloads Kiln's 6.6 from its own image, as the main OS does.

## What differs

| Part | AD5X | Creator 5 |
|---|---|---|
| Kernel | stock 5.10 (Flashforge SPL) | chainload to 6.6 at once (`S00ad5x-recovery-kernel`, `lib/chainload.sh` shared with the main OS), with `root=/dev/mmcblk0p2` |
| 6.6 doesn't start | - | a marker on userdata (`/data/ad5x/recovery/kernel-pending`) finds it at the next start; whenever the start stays on 5.10 (no screen or network there), the flag goes to slot B and the printer restarts, if slot B holds a system. The AD5X's recovery never writes the flag at start-up |
| 6.6 in the image | no | yes (`/usr/lib/ad5x/kernel66`, about 6 MB) |
| Content ID | the whole tree | the tree, but the kernel's inputs stand in for `xImage` and `chainload.ko` (their build isn't reproducible) |
| Heartbeat | PC11 | none (no PC11 on the Creator 5) |
| Screen | 800x480 | 480x800 panel turned 90 degrees: the logo is drawn turned, the UI turns its display 90 degrees (LVGL), so the screens stay 800x480 |
| Touch | tsc2007, calibrated | Goodix, its own range 0-479 x 0-799 (`/usr/share/ad5x/recovery-ui-panel`, read by the UI: rotation, touch name and range) |
| `/etc/hwrevision` | `ad5x 1.0` | `creator5 1.0` |
| Return to Flashforge firmware, boot loader install, stock MCU restore | yes | refused (AD5X files and boards) |

## Steps

1. The recovery image: `creator5_recovery_defconfig` and `board/creator5-recovery`,
   gates on the printer in the recovery scripts, the chainload shared with the main
   OS's `S00ad5x-kernel`. Laptop tests.
2. A test start of the recovery root on the printer, without writing slot A.
3. Install into slot A, AD5X style (`S99ad5x-install-recovery`): stock's root and kernel
   are saved first (`/data/ad5x/stock`, done 2026-12-13). This replaces stock and needs
   the user's go-ahead.
4. The main image carries the recovery image; `S99ad5x-update-recovery` keeps slot A
   current. Updates through the recovery OS (`.swu` for the Creator 5).

## Files

| File | What |
|---|---|
| `board/creator5-recovery/defconfig.fragment` | the differences from `ad5x_recovery_defconfig` (`tools/make_defconfig.py creator5-recovery`) |
| `board/creator5-recovery/post-build.sh` | `/etc/hwrevision` `creator5 1.0`, os-release's codename; no `S06ad5x-modules`; the refusal (`ad5x-only`) for the AD5X-only tools; `lib/chainload.sh`; the SPL table's shorter userdata; the kernel's source ID, the content ID again |
| `board/creator5-recovery/rootfs-overlay` | its `S07ad5x-board`, the turned logo frame (`tools/make_logo.py --raw-turned`), the UI's panel file |
| `package/flashforge-x2600-recovery/kernel66/S00ad5x-recovery-kernel` | the chainload of the image's 6.6, the platform's, installed with the 6.6; the Creator 5's settings from `board/creator5/device.toml` (`chainload_cmdline = "fbcon=rotate:3"`, `runs_recovery_os = false`) in `/usr/lib/ad5x-recovery/kernel.conf` |
| `board/creator5-recovery/ad5x-only` | the refusal installed as `ad5x-return-stock`, `ad5x-restore-stock`, `ad5x-bootloader-install`; only the Creator 5's build has these files, so the AD5X's recovery image stays the same (`tools/test_ad5x_identity.py`) |
| `board/common/recovery/content-id.sh` | the content ID, shared; the Creator 5's leaves out `xImage` and `chainload.ko` and counts `kernel66/source-id` (every file in `kernel-ingenic66/` and the SDK pin) instead |

Tests: `tools/test_c5_recovery_kernel.py`.

## Test start without writing slot A (step 2)

The bring-up initramfs (`kernel-ingenic66/creator5/c5-init.c`) takes `c5.src=mmcblk0p7`:
the root image comes from userdata's `kiln-c5/` instead of a USB stick. A 6.6 built
with it (`INITRAMFS=`) is chainloaded from stock (slot A, as in the install rehearsal)
with slot A's command line plus
`rdinit=/init c5.src=mmcblk0p7 c5.root=recovery.squashfs c5.stick=/mnt c5.init=/mnt/kiln-c5/rtest-init.sh`.
`rtest-init.sh` sets `noauto` and starts the recovery OS's `/linuxrc`. Its scripts see
`root=/dev/mmcblk0p2` and act as in slot A; nothing writes a slot. `ad5x-boot-main`
then points the flag at slot B and restarts into Kiln.

Result (2026-12-13, image 67f9f52121c4f895): ready 8.5 s after the jump, every start
script rc=0; the logo and the UI upright, taps landing where pressed (the panel file:
rotate 90, Goodix 0..479 x 0..799); Wi-Fi, SSH, SWUpdate's page and the watchdog up;
`ad5x-boot-main` then put the flag on slot B and Kiln r17 started from it. Only in this
test, `ad5x-status` showed no slot: `rc_root` takes the last `root=` word, which here is
the initramfs's `c5.root=`; a start from slot A has none. Not tested yet: an `.swu`
install (its preinst needs slot A), the start from p1's 5.10, the 6.6 fall-back.

## Install on the first unit (2026-12-13)

From Kiln in slot B, flag on B throughout:
`ad5x-update --install-recovery --replace-stock /data/kiln-c5/recovery.squashfs SHA256`.
It saved stock again to `/data/ad5x/stock` (the same files), wrote p2 superblock last,
read it back and mounted it; p1 and p3 were already the same stock 5.10, so no kernel was
written. Its stock save rewrites `SHA256SUMS` without `kernel2.img`, which
`c5-install.sh --undo` uses: the file was copied aside first and put back.
Then the flag to A and a restart: Flashforge's SPL, p1's 5.10, `S00ad5x-recovery-kernel`'s
chainload, the recovery OS on 6.6 ready at 7.6 s (`slot=A`), the menu on the screen;
`ad5x-boot-main` back to Kiln. Back to stock: `c5-install.sh --undo`.
Not tested yet: the 6.6 fall-back to slot B.

## Updates (step 4)

The main image carries the Creator 5's recovery OS: build `creator5_recovery_defconfig`
first, then the main image with `AD5X_RECOVERY_IMAGE=.../output-creator5-recovery/images/
rootfs.squashfs`. The recovery build writes `rootfs.hwrevision` next to its image
(`board/flashforge-x2600-recovery/post-image.sh`) and the main build refuses a recovery image made
for another printer (`board/common/post-build.sh`). `S99ad5x-update-recovery` runs on an
installed Creator 5 (a `flashforge-x2600` script): slot A gets the carried recovery OS when
its content ID differs; its kernel comes from slot B's stock 5.10 (Flashforge's SPL), and
kernel2 stays the AD5X's, and the boot loader notice needs `os.own_bootloader` in the
printer's description (the AD5X's only). Updates: `tools/make_swu.sh -r
buildroot/output-creator5/images/rootfs.squashfs` (device `creator5`, no kernel), then
`ad5x-update --reboot FILE.swu` on the printer, or the recovery's own upload page.

Result (2026-12-14, first unit): `c5-step4.swu` (v1.3.0-rc3+252.gdddf8b6, 96 MB) staged
from Kiln, the recovery OS took it (hardware `creator5 1.0` verified, kernel2 kept,
slot B written and verified, flag `ota:kernel2`) and restarted into Kiln from slot B
(`last-ok` 1.93 s slot B 6.6.18-rt23-c5, Klipper ready). Slot A's ID `67f9f52121c4f895`
equals the carried one: `S99ad5x-update-recovery` left it alone (no update log, no tries).
