# Kiln OS's start-up scripts on the Creator 5

The Creator 5 image (`creator5_defconfig`) has the same start-up scripts as the AD5X
(`init.d/` of `buildroot/package/kiln-system/`, `flashforge-x2600/` and `ad5x-system/`; [../layers.md](../layers.md)). Many of them were written for the AD5X alone: its
boot slots and boot flag, the chainload from Flashforge's 5.10 kernel, the recovery OS
installers, the update agent, its boards and pins. This page says, script by script, which ones
run on the Creator 5, which do nothing there, and what each still needs for an installed
Creator 5.

## How a script knows the printer

Mostly it doesn't need to: each printer's image has only its own packages
([../layers.md](../layers.md)). `ad5x-system`'s scripts (`S60ad5x-eboard`, `S99ad5x-stock-copy`)
are only in the AD5X's image; `flashforge-x2600`'s slot scripts (`S00ad5x-kernel`,
`S01ad5x-tryboot`, `S99ad5x-booted`, `S99ad5x-update-recovery`) run on every Flashforge X2600
printer and take what differs from the printer's description (`device.toml`: `chainload.conf`,
`os.own_bootloader`) or from hooks the printer's package installs (`lib/printer-data.sh`,
`lib/board.sh`).

Where a shared script still has to ask, `lib/printer.sh` (installed as
`/usr/lib/ad5x/printer.sh`, main image only) answers once, when a script sources it:
`KILN_PRINTER` is the id in the image's description (`/etc/kiln/device.json`: `ad5x`,
`creator5` for the Creator 5 and the 5 Pro, `neptune4max`; `ad5x` without one, as every image
before it was the AD5X's). `KILN_CODENAME` keeps os-release's `VERSION_CODENAME` (`Creator5Pro`
where `S05kiln-model` bound its own os-release on a 5 Pro). The helper uses shell builtins only.
`kiln_creator5` is true on the Creator 5 and the 5 Pro: the Creator 5's own scripts
(`kiln-model`, `kiln-mainboard-reset`, `S59kiln-mainboard-reset`) read the printer through the
same helper as the AD5X's, not with a parser of their own.

A shared script that is the AD5X's alone for now (`S99ad5x-install-recovery`) starts with

```sh
. ${AD5X_LIB:-/usr/lib/ad5x}/printer.sh
ad5x_only S99ad5x-install-recovery "$1" || exit 0
```

before anything but `umask` and plain assignments. On the AD5X `ad5x_only` returns at once and
prints nothing, so the script runs exactly as before. On another printer it prints one line for
`start` (`S99ad5x-install-recovery: the AD5X's only, nothing to do on this printer (creator5)`),
none for `stop`, and the script ends.

The recovery OS is the AD5X's and installs four of the main OS's scripts (`S05ad5x-watchdog`,
`S06ad5x-modules`, `S41ad5x-eth`, `S42ad5x-wifi`). None of them is changed and `printer.sh` is not
installed there: the recovery image stays byte for byte the same, so its content ID
(`/etc/ad5x-recovery-id`) doesn't change and an AD5X doesn't rewrite slot A at its next update
because of this.

## The table

AD5X-only: does nothing on the Creator 5. Partly: the AD5X's part is gated inside a script that
otherwise runs. Per printer: steps that follow the printer, the AD5X's as before. Shared: runs on
both, unchanged. "Installed Creator 5" is what a Creator 5 that
runs Kiln OS from its own eMMC (not from the bring-up stick) would need.

| Script | Decision | What is the AD5X's | Installed Creator 5 |
|---|---|---|---|
| `S00ad5x-kernel` | **AD5X-only** | Chainload of Kiln's kernel from Flashforge's 5.10 (`chainload.ko`, the AD5X's memory map, `mem=252M`); start records written on `userdata` (the eMMC), also on Kiln's own kernel | Its own kernel start: Kiln's U-Boot on the Creator 5, or a chainload with the Creator 5's memory map (the same 236M/16M/4M split as the AD5X's, to be checked) |
| `S01ad5x-tryboot` | **AD5X-only** | **Writes the boot flag** in `ota` (try once) | A slot backend for the Creator 5's `ota` (same `ota:kernel`/`ota:kernel2` text as the AD5X's: emmc-layout.md), once its SPL's fallback is known |
| `S02ad5x-logo` | Shared | The frame for the framebuffer's stride from the printer's overlay: the Creator 5's `logo-32-1920.raw.gz` (its logo turned for the 480x800 panel, `tools/make_logo.py --raw-turned`) | Seen on the panel |
| `S04ad5x-memory` | Shared | X2600 RAM thresholds: the Creator 5 is an X2600 with 256 MiB too | Nothing |
| `S05ad5x-data` | Shared, **AD5X steps as hooks** | Mount of `userdata` at `/data` (in bring-up `kiln-pre-init.sh` has mounted the stick's `data.img` first, and this keeps it), root password, SSH host keys, `moonraker.conf` migration: shared. The AD5X's, in its `lib/printer-data.sh` (`ad5x-system`, hooks this script calls): `unit.cfg` from `Adventurer5M.json`, the "old printer.cfg" conversion, `plugins.cfg` with zMod's counterparts, its first-boot files and `macros/`. `usershare` is mounted `ro,noload` on another printer | Done: the Creator 5's own steps are `S05kiln-data`, see below |
| `S05ad5x-watchdog` | Shared | None (Kiln's kernel's watchdog); also in the recovery OS | Nothing |
| `S06ad5x-early-hooks` | Shared | None; no hooks run without an installed slot | Nothing |
| `S06ad5x-modules` | AD5X-only, **not gated** | Flashforge's AD5X modules and touch parameters, on 5.10 only | Not gated because the recovery OS installs it (above). It does nothing on Kiln's kernel; a Creator 5 never runs Kiln OS on 5.10 as long as it has no install path (S00) |
| `S07ad5x-board` | **Partly** | **PC11 heartbeat** (on the Creator 5 PC11 is an active-low GPIO regulator stock leaves off, PC11 high; hardware.md): AD5X only. Stock's `cmd_*` tools on 5.10: AD5X only. Both are hooks in the AD5X's `lib/board.sh` (`ad5x-system`); without it no heartbeat, and nothing on 5.10. Logo and backlight: shared | The logo for 480x800 (`ad5x-fb-show` refuses a stride under 800 pixels, so nothing is drawn now; the backlight still comes on) |
| `S35ad5x-sound` | Shared | The buzzer on PC12, PWM channel 13: the AD5X's piezo, the Creator 5's main-board buzzer | Nothing ([../sound.md](../sound.md), "The Creator 5") |
| `S40ad5x-network` | Shared | MAC and saved Wi-Fi from `usershare` (same names on the Creator 5) | Check `usershare`'s `/MAC` and `wifi/` on the Creator 5 |
| `S41ad5x-eth` | Shared | `eth0` (the Creator 5 has none: nothing happens); also in the recovery OS | Nothing |
| `S42ad5x-wifi` | Shared | Stock's Wi-Fi from `usershare`; also in the recovery OS | Nothing |
| `S46ad5x-wifi-log` | Shared | None | Nothing |
| `S51ad5x-clock` | Shared | No RTC on the AD5X | Check for an RTC |
| `S60ad5x-eboard` | **AD5X-only** | **Flashes the AD5X's boards** (`ad5x-mcu`: mainboard BOOT0/NRST host GPIOs, eboard and IFS over their serial ports) and starts the eboard | The Creator 5's own MCU start and flashing (GD32H7, toolhead, heater and level boards), a separate, confirmed step (README, "The plan") |
| `S61ad5x-web` | Shared | None | Nothing |
| `S61klipper` | Shared | The IFS probe on `/dev/ttyS4`, only with `/data/ad5x/ifs-klipper.enable` (on the Creator 5 `ttyS4` is the heater board); Klipper itself is off until `/data/ad5x/klipper.enable` | The IFS probe gated to the AD5X, or tied to the printer's config |
| `S62moonraker` | Shared | None | Nothing |
| `S63nginx` | Shared | None | Nothing |
| `S64ad5x-camera` | Shared | None (USB UVC, as on the Creator 5) | Nothing |
| `S65ad5x-screen` | Shared | `/dev/fb0` | Nothing |
| `S66ad5x-fluidd-defaults` | Shared | Fluidd's IFS macro group (harmless without the macros) | The Creator 5's tool changer macros |
| `S68ad5x-update-agent` | **AD5X-only**, device mode on the Creator 5 | On the AD5X: Kiln OS updates into the slots (**eMMC writes**), boot flag (boot recovery, return to stock), kernel retry, Extended memory, **IFS firmware flashing**. On the Creator 5 (`device.toml` `[kiln] root_agent = true`, gate `kiln_root_agent`): its device mode only, a plugin's root scripts and Moonraker's restart for plugins; an install is refused (no `/usr/lib/kiln/device/os-update`), none of the AD5X's requests run ([../devices.md](../devices.md), "Root agent") | Kiln OS updates when the Creator 5 has an installer; the other requests (services, reboot and shutdown, web UI, kiln-host, the screen's) still go unanswered (503 after Moonraker's wait) |
| `S69ad5x-plugin-boot` | Shared | Waits for `S99ad5x-booted` only on an installed slot | With `S99ad5x-booted` gated, an installed Creator 5 on slot B with the flag elsewhere waits 5 minutes: follows the slot backend |
| `S70helixscreen` | Shared | Waits for `/dev/fb0` | Nothing (touch fit off by `VERSION_CODENAME`) |
| `S99ad5x-booted` | **AD5X-only** | **Writes the boot flag**, clears Kiln's U-Boot's state in `ota`, saves the first MiB (Flashforge's SPL), start records on `userdata` | With the slot backend: the flag back to this slot, `/run/ad5x-booted` |
| `S99ad5x-install-recovery` | **AD5X-only** | **Writes the recovery OS into slot A** (first install from stock) | A Creator 5 recovery OS and installer |
| `S99ad5x-stock-copy` | **AD5X-only** | **Writes a copy of the stock files to `usershare`** | Return to stock for the Creator 5 |
| `S99ad5x-update-recovery` | **AD5X-only** | **Writes slot A** (recovery OS) and `kernel2` | A Creator 5 recovery OS |

Counts: 30 scripts. 7 AD5X-only and gated, 1 AD5X-only with a device mode on the Creator 5
(`S68ad5x-update-agent`), 1 gated in part (`S07ad5x-board`), 1 AD5X-only but not gated
(`S06ad5x-modules`, for the recovery image), 1 shared with the AD5X's steps gated
(`S05ad5x-data`), 19 shared. The Creator 5's own scripts (`S05kiln-data` and the rest) are below.

The dangerous ones on a Creator 5, all gated: the eMMC writers `S01ad5x-tryboot`,
`S99ad5x-booted` (boot flag, U-Boot state), `S99ad5x-install-recovery`,
`S99ad5x-update-recovery` (slot A, `kernel2`), `S99ad5x-stock-copy` (`usershare`),
`S00ad5x-kernel` (records on `userdata`, the chainload) and `S68ad5x-update-agent` (updates, flag;
its device mode runs none of them);
the pin and board drivers `S60ad5x-eboard` (flashing, BOOT0/NRST) and `S07ad5x-board`'s heartbeat
(PC11, a regulator on the Creator 5). `S35ad5x-sound` (PWM 13) is not among them: PC12 is the
buzzer on both printers, so it runs on the Creator 5 too.

Most of these also check the slot first (`lib/slot.sh`): in bring-up the root is a squashfs on
the stick, so there is no slot and they did nothing even before the gate. On an installed
Creator 5 the partitions have the AD5X's names (emmc-layout.md), so `lib/slot.sh` would find a
slot and they would act: that is what the gate is for.

## `/data` on an installed Creator 5

In bring-up `/data` is `kiln-c5/data.img` on the stick, mounted by `kiln-pre-init.sh` before
`S05ad5x-data` runs, which then keeps it. An installed Creator 5 mounts stock's `userdata`
(5.7 GiB, stock's `/usr/data` with zMod's files), as on the AD5X, where stock's files are left
alone. `S05ad5x-data` does the shared steps and calls the printer's hooks
(`/usr/lib/ad5x/printer-data.sh`, the AD5X's only; without it: no printer steps). The Creator 5's own steps are a script of its own,
`S05kiln-data` (`buildroot/board/creator5/data-setup/`, installed by
`board/creator5/post-build.sh` only), which runs right after it. Step by step:

| Step | Decision | On the Creator 5 |
|---|---|---|
| Mount `userdata` (or keep the stick's, or tmpfs), `ad5x-clock restore`, pstore, `printer_data/` folders | Shared | As on the AD5X |
| Mount `usershare` read-only | Per printer | `-o ro,noload` (no journal replay, as `kiln-model`); the AD5X keeps `-o ro` |
| Root password (`lib/rootpw.sh`: Kiln's, else stock's `/etc/shadow` on `usershare`) | Shared | As on the AD5X |
| Stock's files on `userdata` | Per printer | The Creator 5 only: `/data` itself when this script mounted `userdata` there; in USB test mode (`/data` is the stick's) `userdata` read-only with `-o ro,noload` at `/tmp/userdata`, unmounted at the end. Used when it has `config/printer.cfg` or `firmwareRes/config/` |
| `unit.cfg` from stock's calibration, when missing | Per printer, shared tool | `ad5x-unit-cfg` for both (`tools/ad5x_unit_cfg.py`). The AD5X: `Adventurer5M.json`, as before. The Creator 5 (in `S05kiln-data`, after the first-boot files): when `unit.cfg` is missing or still the image's default byte for byte, `ad5x-unit-cfg --printer creator5 STOCK` in its place (tool positions, the four docks, Z offsets, the hotends' and the bed's PID; stock's input shaper as data only, commented out: [klipper.md](klipper.md), "Stock calibration") |
| SSH host keys on `/data` | Shared | As on the AD5X |
| Old full `printer.cfg` to a backup | Per printer | Current means "includes `creator5.cfg`": the image's `/usr/share/kiln/klipper/creator5/creator5.cfg`, or a hand copy's `creator5.cfg` next to it. Anything else (the AD5X's default on a bring-up `data.img`) is moved into `backup-full-config-N` with `ifs.cfg`, and the default written **without** its `SAVE_CONFIG` block: it is another printer's calibration |
| `plugins.cfg` (zmod-compat, nopoop; bambufy-compat from zMod's files) | AD5X-only | None: those plugins are the AD5X's. The Creator 5's `printer.cfg` includes Kiln's core `kiln.cfg` (the plugin manager, as on every printer but the AD5X); `S61klipper` and `S62moonraker` take a missing `plugins.cfg` as no plugins |
| `/data/ad5x/plugins` | Shared | As on the AD5X |
| First-boot files (copied when missing, never replaced) | Shared, per-printer files | `S05ad5x-data` on every printer: `/usr/share/ad5x/defaults/*` (on the Creator 5 only the image's `moonraker.conf`; the AD5X's Klipper config is not in its image), then `/usr/share/kiln/defaults/<device>/*` (the device id from `/etc/kiln/device.json`): `printer.cfg` (`klipper/creator5/printer.cfg`) and `unit.cfg` (the default without stock's calibration), installed by `klipper.mk` (docs/devices.md, "Klipper config") |
| `macros/` templates (`ad5x-config-templates`) | AD5X-only | None: the Creator 5 has no `macros/` yet |
| Stock's mesh into `printer.cfg`'s `SAVE_CONFIG` (the `default` profile; not the input shaper, which Klipper would apply from there) | Creator 5 only | Once, and only while `printer.cfg` is byte for byte the image's first-boot copy (`cmp`): `ad5x-unit-cfg --printer creator5 --save-config STOCK` appended. A changed `printer.cfg` is left alone |
| `moonraker.conf` migration, `chown`, log trimming | Shared | As on the AD5X |

A printer neither script knows (another codename) gets the shared steps only, its first-boot
files included (the Neptune 4 Max's `printer.cfg`), no `printer.cfg` test. The Creator 5 Pro's codename (`Creator5Pro`, which `S05kiln-model`
binds over os-release after this script) counts as the Creator 5.

`klipper.mk` (its per-device step, as for every printer but the AD5X) also installs the other
`klipper/creator5/*.cfg` read-only in `/usr/share/kiln/klipper/creator5/`, where `printer.cfg`
and `kiln-model`'s enclosure include (`creator5-pro.cfg`) find them. Kiln's Klipper stays off on the Creator 5: it starts only with
`/data/ad5x/klipper.enable`, which on the AD5X `ad5x-mcu` writes (`S60ad5x-eboard`, AD5X-only)
and nothing writes on the Creator 5. Stock's files on `userdata` (`/data/config`) and
`usershare` are only read.

Still open for an installed Creator 5:

- Stock's calibration under Kiln (done: [klipper.md](klipper.md), "Stock calibration") is
  only a start: recalibrate once Z can home.
- The Creator 5's own macros, then `macros/` for it. Plugins: [plugins.md](plugins.md) (no
  default plugin list; none of the shipped plugins is for the Creator 5).
- `userdata`'s own mount: read-write as on the AD5X; check stock's journal and free space
  first.

## Bring-up's stubs

`kernel-ingenic66/creator5/kiln-pre-init.sh` still binds `exit 0` over `S00ad5x-kernel`,
`S01ad5x-tryboot`, `S07ad5x-board`, `S35ad5x-sound`, `S60ad5x-eboard`, `S99ad5x-booted`,
`S99ad5x-install-recovery`, `S99ad5x-update-recovery` and `S99ad5x-stock-copy`. On a Creator 5
image they are belt and braces: the AD5X's own are not in it, the rest are gated, follow the
printer's description or do nothing without a slot. They stay:
the bring-up also runs older images and the AD5X's image (`VERSION_CODENAME` AD5X), where the
gate lets everything through. `S35ad5x-sound` is not stubbed on a Creator 5 image whose copy has
no printer gate (images from 2026-12-13 on: the buzzer). `S68ad5x-update-agent` is stubbed too,
except in an image with the agent's device mode (`/usr/lib/kiln/device/root-agent` and
`kiln_root_agent` in `lib/printer.sh`, never the AD5X's image): there it runs plugins' root
scripts and Moonraker's restarts.

## The tests

`tools/test_printer_gate.py` (Python 3 and a POSIX shell; not as root):

- `printer.sh` on each kind of os-release (quoted, bare, empty, none, no file, another name);
- static: each AD5X-only script sources it and calls `ad5x_only` before anything else; the
  recovery OS installs none of the gated scripts nor `printer.sh`;
- runs with every program a stub that logs its arguments: under os-release AD5X, without a
  codename and without the file, each script and the same script with its gate lines taken out
  run the same programs with the same arguments, print the same, end the same and trace the same
  (`sh -x`, but for `printer.sh`'s own lines), through slot none/A/B, kernel own/stock and stub
  exit status 0/1, for `start` and `stop`. Under Creator5 each AD5X-only script runs no program
  and prints its one line; `S07ad5x-board` never touches PC11 or stock's tools.
  `S68ad5x-update-agent`'s gate, `kiln_root_agent`, is checked there too: the AD5X always, another
  printer only with the device mode's marker.

`tools/test_plugin_root.sh --device` runs the agent's device mode with a plugin's root scripts
and Moonraker's restart ([../devices.md](../devices.md), "Root agent").

`tools/test_printer_sh.py` (Python 3 and a POSIX shell; not as root) checks `printer.sh`
against its copy from before `KILN_CODENAME` and `kiln_creator5`
(`tools/test_printer_gate/printer.sh.ca24253`): sourced on 22 kinds of os-release, everything
it sets and prints is the same, but for the two new names and `Creator5Pro`, now the `creator5`
family; every AD5X-only script runs, prints and traces the same with either copy; no AD5X file
uses the new names.

`tools/test_data_setup.py` (Python 3 and a POSIX shell; not as root) runs `S05ad5x-data`, then
`S05kiln-data`, and the libraries it sources on fixture roots (`mount`, `umount`, `chown` stubbed; the image's
first-boot files from the repository, as `klipper.mk` and `moonraker.mk` install them):

- the AD5X: under os-release AD5X, without a codename, without the file and without
  `printer.sh`, on ten fixtures (fresh, current config, old full config, a Creator 5 config,
  zMod's bambufy, no partitions, USB test mode, ...), it ends, prints, calls and leaves the
  same files as the script before the per-printer steps (`tools/test_data_setup/`, v1.2.1's,
  unchanged since v1.0.1-rc3);
- the Creator 5 (and `Creator5Pro`): the first-boot files, `ro,noload`, no `klipper.enable`, no
  AD5X files, stock's files unchanged, the old-config test both ways and a second boot that
  changes nothing; another printer: its own first-boot files, nothing of the AD5X's;
- stock's calibration (made-up stock files in stock's format, on `/data` and in USB test
  mode at `/tmp/userdata`): the values in `unit.cfg` under Kiln's names, unusable ones left
  out, the shaper commented out in `unit.cfg` (data only), the bed PID active, the `SAVE_CONFIG`
  block with the mesh only, nothing at a second boot,
  nothing into a `printer.cfg` the owner changed, the owner's `unit.cfg` kept, and the AD5X
  side-by-side check on the same fixtures (the AD5X ignores them).

`tools/test_unit_cfg.py` tests `ad5x-unit-cfg` itself: the AD5X's output, errors and exit
status as recorded from the tool before the Creator 5's part (the same checks pass on that
tool), and the Creator 5's parsing and checks (the docks only as a plausible set of four). `tools/test_kiln_boards_wake.py` covers
`S60kiln-boards-wake`'s probe include.
