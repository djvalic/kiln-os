# Neptune 4 Max: root agent, plugin root scripts, Kiln OS updates and the recovery

Status: **built, off by default for updates.** Tested on a computer and,
for an update through Moonraker, on one printer (end of this page). The
update builder publishes this
printer's update file with every Kiln OS release (below, "The update
file"); nothing else is published for it (status experimental,
[docs/devices.md](../devices.md) "Status").

The Neptune 4 Max uses the AD5X's root update agent, `S68ad5x-update-agent`,
in its **device mode** ([docs/devices.md](../devices.md), "Root agent"). Its
`device.toml` says so:

```toml
[updates]
package = "squashfs"     # the update file's format

[kiln]
root_agent = true        # the image runs the agent's device mode
```

From these the build makes `/usr/lib/kiln/device/root-agent` (the agent's
gate looks for it) and `/etc/kiln/device.json`'s `updates.package`; the
Neptune's own `post-build.sh` installs its installer,
`/usr/lib/kiln/device/os-update` (`buildroot/board/neptune4max/os-update`).

## What the device mode does

One loop, as root, every 3 s. It answers four requests, the same files
in `/data/ad5x/kiln-update` the AD5X's agent reads, with the same checks
(each request moved into root's own folder before it is read, refused
while a print runs or Moonraker doesn't answer):

| Request | From | What root does |
|---|---|---|
| `plugin-request` | Klipper's plugin manager (`ENABLE_PLUGIN ... ROOT=1`, `UPDATE_PLUGIN`, `DISABLE_PLUGIN`) | runs the plugin's `root/install.sh`, `update.sh` or `uninstall.sh` ([plugin-root-hooks.md](../plugin-root-hooks.md)) |
| `restart-moonraker` | Klipper's plugin manager, when a plugin's Moonraker part changes | restarts Moonraker (not while printing) |
| `install` | Moonraker's `Kiln OS` update entry | hands the downloaded update to `os-update` (below), then reboots |
| `boot-recovery` | Moonraker's `POST /machine/kiln_os/boot_recovery` | runs `/usr/lib/kiln/device/boot-recovery --no-reboot` ("Into the recovery and back", below), then reboots |

Nothing of the AD5X's runs here: no boot flag, kernel, recovery OS, IFS,
touch screen, memory, web interface or kiln-host request, no Rust agent.
Those files are left where they are. The plugins' boot scripts
(`S06ad5x-early-hooks`, `S69ad5x-plugin-boot`) already ran on every
printer.

## Plugin root scripts

With the agent running, `ENABLE_PLUGIN NAME=<name> ROOT=1` works as on the
AD5X: the owner reads the plugin's `root/` scripts, then turns it on with
`ROOT=1`. Plugins that name only the AD5X still need `FORCE=1` first
([bring-up.md](bring-up.md), "Plugins"). A plugin whose root scripts use
AD5X paths or tools (`S64ad5x-camera`, the IFS) may not work here; that
is the plugin's matter, as for any other printer.

## Kiln OS updates

**Off by default.** Moonraker offers a `Kiln OS` update entry on this
printer only when the owner creates the switch, as root over SSH:

    touch /data/ad5x/os-updates.enable
    /etc/init.d/S62moonraker restart

(`/data/ad5x` is root's folder: Moonraker, Klipper and plugins can't make
the file.) The agent checks the switch again before it installs. Remove
the file and restart Moonraker to turn updates off.

### The update file

`kiln-os-<version>-elegoo-neptune4max-update.squashfs`, an asset of the
same GitHub release as the AD5X's
`kiln-os-<version>-flashforge-ad5x-update.zip`, listed in the same
`SHA256SUMS`. Up to v1.3.0-rc5 it was
`kiln-os-<version>-neptune4max-update.squashfs`; releases carry that name
too for a while, the same file, and the printer looks for the new name
first, then the old one (docs/releasing.md, "File names"). It is
`build.sh`'s `neptune4max-system.squashfs` renamed: the system image for
one slot (zstd squashfs with `/boot/Image` and the device tree). Not signed, the same rule as the AD5X's update zip
([update-signing.md](../update-signing.md)): the sha256 in the release's
`SHA256SUMS` is the check.

The update builder ([builder.md](../builder.md)) builds this printer's
images in every run, from the same tree and with the same upstream
updates as the AD5X's, checks the system image vendor-free and boots the
whole eMMC image in QEMU (`test/qemu-image-test.sh`); a failure there
fails the run. A release (`tools/release.sh --neptune4max`) then attaches
the file to the Gitea and GitHub release and lists it in `SHA256SUMS`, with
a line in the release notes. A printer without the switch above never
sees it. The eMMC image (`neptune4max-emmc.img.zst`) and the boot loader
are not published.

### What happens on Update

1. Moonraker (`kiln_os`) downloads the file into `/data/ad5x/kiln-update`
   and checks it against `SHA256SUMS`.
2. It writes `install` (file name, sha256). The agent moves both into its
   own folder and refuses while a print runs.
3. The agent runs `os-update install FILE SHA256`, which refuses (nothing
   written) when:
   - this start isn't confirmed (`neptune-bootstate`: `TRY` set or
     `BOOTCOUNT` not 0): a slot tried after an update is never the one
     written over, since the other slot is the one that works;
   - an update is already written and waits for its reboot;
   - the recovery is being written ("The recovery", below): the reboot
     after the install would cut that write short;
   - the file's sha256 isn't the one given;
   - the file isn't a squashfs the kernel reads, or has no
     `etc/kiln/device.json`, `etc/kiln-version`, `boot/Image` or device
     tree, or its `device.json` names another printer ("this update is for
     ad5x, this printer is neptune4max: not installed"). It is read through
     a read-only loop mount: the image's `unsquashfs` has no zstd.
4. Then `neptune-update FILE SHA256` writes it into the slot that isn't
   running, reads it back, and sets `TRY`. The agent answers `rebooting`
   and reboots.
5. U-Boot boots the tried slot once. `S98printer-health` confirms it when
   Moonraker and Klipper come up healthy (it becomes `SLOT`); otherwise
   the printer reboots and U-Boot starts the previous slot again.

Moonraker waits up to 900 s for the agent's answer (the installer reads
the file twice and writes and reads back a whole slot). Refusals reach
Fluidd with their reason ([api.md](../api.md), "Reasons": `not_enabled`,
`starting_up`, `update_pending`, `wrong_device`, `bad_update`).

## The recovery travels with Kiln OS

The recovery (p2, FAT: `Image`, `uInitrd`, `dtb/`, `neptune-release`) is
what is left when neither slot starts, so it must not stay the one from
the day the printer was installed. Each system image carries the recovery
it was built with, in `/usr/share/kiln/recovery` (the four names and their
`SHA256SUMS`; about 19 MB, 10 MB of the squashfs). After a Kiln OS update
the new system finds another recovery on p2 and writes its own:

1. `S99neptune-recovery-update` starts `neptune-recovery-update auto` in
   the background at every start. It compares p2's files with the carried
   `SHA256SUMS` (read-only). The same: nothing more happens.
2. Otherwise it waits (up to 15 min, then until the next start) until
   - this start is confirmed (`neptune-bootstate`: no `TRY`, `BOOTCOUNT`
     0). After an update that is when `S98printer-health` found Moonraker
     and Klipper healthy; a slot that fails that check reboots before
     anything is written, and the old slot keeps the old recovery;
   - Moonraker answers and no print runs or is paused.
3. The new files are written next to the old ones (`KILNNEW.IMG`,
   `KILNNEW.RD`, `KILNNEW.REL`, `KILNNEW.DTB/`), p2 is unmounted, the
   caches dropped, and every new file read back from the eMMC and compared
   with its sha256. A difference: the new files are removed, the old
   recovery stays.
4. The change-over is **one 512-byte write**. FAT can't replace several
   files at once, and a rename that replaces one file is several writes a
   power cut can separate. `/usr/libexec/neptune/fat-swap` instead leaves
   every directory entry where it is and swaps, between each name and its
   `KILNNEW` twin, where the content starts, its size and its dates; the
   eight entries lie in one sector of p2's directory, which is written
   once. Before that write `Image`, `uInitrd`, `dtb` and `neptune-release`
   are the old recovery, after it the new one; there is no state with a
   new kernel and an old initramfs.
5. p2 is read once more under its real names. A difference: the same
   write puts the old recovery back.
6. Only then the old files (now under the `KILNNEW` names) are deleted.

What can go wrong:

| When the power fails | p2 afterwards | Next start |
|---|---|---|
| while the new files are written or read back (seconds) | the old recovery, whole, and `KILNNEW` files | they are removed and the write starts again |
| during the one write of the change-over (milliseconds) | the old or the new recovery, if the eMMC completes or drops a 512-byte write, as eMMCs are specified to; a torn sector would leave p2's directory unreadable | Kiln OS starts (the write only runs from a confirmed, healthy start, and the slots are not touched); it finds p2 different and writes again. A p2 it can't mount is left alone and logged: write it whole with `neptune-update --recovery` |
| after it, before the old files are deleted | the new recovery, whole, and the old one under `KILNNEW` names | they are removed |

So the recovery is missing only if the eMMC tears that one sector **and**
both slots fail before the next healthy start; U-Boot's network rescue
(`run neptune_net`) is then what is left.

Not written, and logged instead (`/data/neptune/recovery-update.log`):
a p2 the kernel doesn't mount as FAT (it is never formatted here), no
room for the new files next to the old ones, or a p2 whose directory has
the names in more than one sector (one made by hand with many other
files). After 3 failed tries for one recovery it stops until the next
Kiln OS. `neptune-update --recovery FILE [SHA256]` still writes p2 whole
from `neptune4max-recovery.vfat` (not safe against a power cut; from the
running system only).

By hand: `neptune-recovery-update status` (what the image carries, what p2
holds, the last log line), `check`, `write`. Off:
`touch /data/ad5x/recovery-update.disable` (the AD5X's switch for the same
thing).

The boot script (`boot.scr` on p1) and U-Boot are **not** updated by a
Kiln OS update: p1 is written by the eMMC image only. Everything here
works with the boot script of v1.3.0-rc4 too.

## Into the recovery and back

| From | Command | What happens |
|---|---|---|
| Kiln OS, as root | `neptune-boot-recovery` | the recovery at the next boot, **once**; reboots (`--no-reboot`: only sets it; `neptune-bootstate confirm` takes it back) |
| Kiln OS, any client | `POST /machine/kiln_os/boot_recovery` | the same, through the root agent ([api.md](../api.md)) |
| the recovery, started on request | `reboot` | Kiln OS again |
| the recovery, after `BOOTLIMIT` failed boots | `neptune-boot-main` | resets the boot count and reboots into Kiln OS (`neptune-boot-main a` or `b`: the other slot from now on; `--no-reboot`) |

The recovery is reached over SSH (`ssh root@neptune-recovery.local`, keys
from `neptune/authorized_keys` on p1) or the USB-C serial console. Its
banner, at every login, says why it runs and names the way back.

**On request** means once. `neptune-boot-recovery` sets `BOOTCOUNT=99` in
`neptune/bootstate.txt`, a count no failed boot reaches. U-Boot's boot
script starts the recovery for it and saves the count as 0 *before* it
loads the recovery, so the boot after it is Kiln OS whatever the recovery
does: no network, a hang (its watchdog resets after 120 s), a power cut.
Nobody has to reach the recovery to leave it. A boot script from before
this (v1.3.0-rc4 and older, on p1 until the eMMC image is written again)
starts the recovery for 99 as well ("above the limit") but leaves the
count; the recovery then resets it itself in its first start script
(`S01neptune`, before the network), which covers everything but a recovery
that doesn't get that far.

It is refused (nothing written) when this start isn't confirmed, an update
waits for its reboot (the next boot is that update's try), the recovery is
being written, p2 holds no whole recovery for this board (a kernel, an
initramfs, the device tree), or a print runs.

**After failed boots** nothing changes: `BOOTLIMIT` (default 3) boots that
Kiln OS doesn't confirm end in the recovery, and every boot is the
recovery until `neptune-boot-main` resets the count. That is on purpose: a
Kiln OS that doesn't start must not be tried again by a power cycle alone.
`neptune-boot-main` refuses a slot that holds no system image (`--force`).

## Tests

On a computer:

- `tools/test_neptune_recovery.sh`: `fat-swap` on real FAT16 and FAT32
  file systems (one sector changes, `fsck.fat` clean, swapping back gives
  the same bytes); `neptune-recovery-update` on a FAT image with the real
  `fat-swap` (every refusal, a read-back that differs before and after the
  change-over, a cut before and after it, no room, not FAT, the three
  tries); `neptune-boot-recovery`; the agent's `boot-recovery` request; the
  recovery's `S01neptune`, `neptune-boot-main` and banner.
  `AD5X_TEST_BB_ROOT=buildroot/output-neptune4max/target` runs the
  printer's scripts under the image's BusyBox ash.
- `tools/test_neptune_bootscript.sh`: `boot.cmd` in U-Boot's QEMU build
  (needs `uboot/build.sh`'s `u-boot-qemu.bin`): a normal boot, the
  fallback that stays, the recovery on request once, a `TRY` kept, and
  v1.3.0-rc4's script with `BOOTCOUNT=99`.

- `tools/test_neptune_os_update.sh`: the agent's device mode and the real
  `os-update` with fake `neptune-bootstate`, `neptune-update`, mount and
  Moonraker; every refusal above, the install and the reboot.
  `AD5X_TEST_BB_ROOT=buildroot/output-neptune4max/target` runs it under the
  image's own BusyBox ash (qemu-aarch64-static).
- `tools/test_plugin_root.sh --device`: every plugin root script case
  through the device mode.
- `tools/test_printer_gate.py`: the gate (`lib/printer.sh`
  `kiln_root_agent`); the AD5X's agent is the same with or without the
  marker; the device mode's start runs only its own programs.
- `tools/test_kiln_device.py`, `tools/test_kiln_os.py`: the `device.toml`
  keys, the marker, Moonraker's entry, file name and hand-over.

Still to do on the printer (owner's go):

1. Boot an image with the agent: `ps` shows `S68ad5x-update-agent run`,
   `/data/ad5x/kiln-update` is klipper's.
2. A plugin with a harmless `root/install.sh`: `ENABLE_PLUGIN ... ROOT=1`,
   then `DISABLE_PLUGIN`; `/data/ad5x/kiln-log/plugins-root.log`.
3. With the switch: an update from a test release through Fluidd's
   Update button. **Done 2026-12-14** on the owner's printer (through
   Moonraker's refresh and upgrade calls, the ones Fluidd's button makes):
   v1.3.0-rc4's file downloaded and checked, slot b written and verified,
   rebooted, tried once and confirmed by `S98printer-health`; the
   download removed. An AD5X system image given to `os-update` by hand
   was refused, nothing written.
4. Once with a broken image to see the fallback.
5. The recovery after that update: `cat /data/neptune/recovery-update.log`
   (one `OK: recovery <version>` line a minute or two after the start),
   `neptune-recovery-update status` (`partition: the same`).
6. Into the recovery and back, on an idle printer: `neptune-boot-recovery`,
   then `ssh root@neptune-recovery.local` (the banner says "Started on
   request"), `reboot`, and Kiln OS is back (`neptune-bootstate show`:
   `BOOTCOUNT=0`). Once more with a power cycle instead of the `reboot`.
