# Neptune 4 Max: root agent, plugin root scripts and Kiln OS updates

Status: **built, tested on a computer only, off by default for updates.**
No printer test yet (end of this page). The update builder publishes this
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

One loop, as root, every 3 s. It answers three requests, the same files
in `/data/ad5x/kiln-update` the AD5X's agent reads, with the same checks
(each request moved into root's own folder before it is read, refused
while a print runs or Moonraker doesn't answer):

| Request | From | What root does |
|---|---|---|
| `plugin-request` | Klipper's plugin manager (`ENABLE_PLUGIN ... ROOT=1`, `UPDATE_PLUGIN`, `DISABLE_PLUGIN`) | runs the plugin's `root/install.sh`, `update.sh` or `uninstall.sh` ([plugin-root-hooks.md](../plugin-root-hooks.md)) |
| `restart-moonraker` | Klipper's plugin manager, when a plugin's Moonraker part changes | restarts Moonraker (not while printing) |
| `install` | Moonraker's `Kiln OS` update entry | hands the downloaded update to `os-update` (below), then reboots |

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

`kiln-os-<version>-neptune4max-update.squashfs`, an asset of the same
GitHub release as the AD5X's `kiln-os-<version>-update.zip`, listed in the
same `SHA256SUMS`. It is `build.sh`'s `neptune4max-system.squashfs`
renamed: the system image for one slot (zstd squashfs with `/boot/Image`
and the device tree). Not signed, the same rule as the AD5X's update zip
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

## Tests

On a computer:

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
   Update button: written, rebooted, confirmed (`neptune-bootstate show`,
   `grep health /data/neptune/boot.log`); and once with a broken image to
   see the fallback.
