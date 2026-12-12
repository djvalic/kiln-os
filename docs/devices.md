# Devices: one tree, more than one printer

Kiln OS builds an image per printer model (a *device*) from one source
tree, the way LineageOS keeps a device tree per phone. Today there are two:
the Flashforge AD5X (`ad5x`, official) and the Flashforge Creator 5 / 5 Pro
(`creator5`, experimental, in bring-up: `docs/creator5/`).

| Word | Meaning |
|---|---|
| device | One printer model Kiln builds an image for. Id in lower case: `ad5x`, `creator5`. A variant (Creator 5 vs 5 Pro) is the same device with optional features found at start |
| feature | A named ability, dotted, the area first (`filament.ifs`, `probe.load_cell`, `motion.drivers`). Plugins and screens ask for features, never for device names. Names are matched exactly, as plain strings |
| role | A feature that says what a part does (`filament.lanes`, `probe.bed`) |
| implementation | A feature that says which hardware does it (`filament.ifs`, `probe.load_cell`). Having one implies its role |
| platform | A CPU family shared by devices. There is one, the Ingenic X2600, so no `platform/` folder until a second exists |

## Where things go

A file goes in the most shared place where it is still true. A file that
names a pin, a serial port, a board or an MCU is device material.

```
buildroot/
  board/common/            build parts every device uses: post-build.sh,
                           kiln_device.py, root's default password, the
                           web and NetworkManager trims, users, BusyBox
  board/<device>/          device.toml, vendor-files.txt, the device's
                           post-build.sh / post-image.sh, defconfig.fragment,
                           its root overlay and extras
  configs/<device>_defconfig   ad5x_defconfig, or generated from it and
                           board/<device>/defconfig.fragment
                           (tools/make_defconfig.py)
  patches/shared/          patches every device gets
  patches/<device>/        patches for one device (patches/README.md)
kernel-ingenic66/          the X2600 kernel: one <device>.dts per device;
                           patches/shared, patches/<device>
kernel-mainline/           the AD5X's opt-in 7.3: patches/shared, patches/ad5x
klipper/
  <device>/                a device's own Klipper files (klipper/creator5/)
  (top level)              Kiln's macros and extras together with the
                           AD5X's config, not sorted yet: moving them
                           would change the AD5X's installed files, so it
                           waits for the start/end sequences to call
                           device hooks
docs/
  <topic>.md               printer-neutral docs
  <device>/                device docs: hardware, pinout, bring-up, and
                           device.md (generated from device.toml)
```

Patch numbers are unique across a series' folders and record when a patch
was written; the folders decide what applies. Buildroot applies
`patches/shared` and then the device's folder (`BR2_GLOBAL_PATCH_DIR`);
`klipper/mcu-patches` is applied in number order across `shared/` and
`ad5x/`, so the MCU firmware version stays what the flat folder gave
(`tools/build_mcu.sh`). `tools/check_patch_order.py` checks both.

Inside the AD5X's image, existing `ad5x_*` names stay (Klipper modules,
`/usr/share/ad5x`, `/data/ad5x`, the `ad5x-*` scripts): renaming them would
change every installed printer for nothing. New code that every device
shares uses `kiln_` names.

### Kiln names

Four of the AD5X's Klipper objects that every device will have also
answer to a `kiln_` name: `ad5x_setup` (the setup wizard) is also
`kiln_setup`, `ad5x_resume` (power-loss resume) `kiln_resume`,
`ad5x_plugins` (the plugin manager) `kiln_plugins` and `ad5x_sound` (the
speaker) `kiln_sound`. On the AD5X its config keeps the `[ad5x_*]`
sections, and each object is in Klipper twice, under both names
(`printer.ad5x_plugins` and `printer.kiln_plugins` are one object), for
good. Another printer's config has `[kiln_setup]` and so on
(`klipper/extras/kiln_*.py` load the same modules) and only the `kiln_`
names. A config never has both sections of one pair. Moonraker's kiln_os
reads the plugin manager under either name; new readers ask for the
`kiln_` name and fall back to the `ad5x_` one for releases before
v1.3.0. `tools/test_kiln_names.py` checks them.

## device.toml: what a device is

`buildroot/board/<device>/device.toml` is the one source for what the
printer is. The format is kiln-port-kit's device profile
(`profile/devices/template.toml`) at `profile_version = 2`:

- `[device]` adds `codename` (os-release `VERSION_CODENAME`: `AD5X`,
  `Creator5`), `status` (below) and `maintainers`;
- `[features]` has the feature names below, quoted because they are
  dotted (`"filament.ifs" = true`; TOML reads an unquoted `filament.ifs`
  as a table, and the check says so), each `true` (always there),
  `false` (never) or `"runtime"` (optional, found at start), or an
  inline table with that value as `present` and the feature's parameters
  from the registry (`"filament.lanes" = { present = true, count = 4 }`);
  a name not listed is `false`;
- `[device] dt_compatible` (the device tree's `compatible` list, the
  printer's own `"vendor,model"` first) is what plugins' `devices` match
  (`docs/plugin-api.md`);
- version 1's descriptions of the hardware are in `[feature_notes]`;
- `[updates]` adds `board` (the device id: the update package's SWUpdate
  board section) and `hw_revision` (`/etc/hwrevision`'s revision);
- `[klipper] host` is the Klipper host the printer starts by default
  (below, "Klipper host").

`buildroot/board/common/kiln_device.py check board/<device>/device.toml`
checks the Kiln parts (the rest is kiln-port-kit's `kiln-profile`). The
build makes, from it alone (`board/common/post-build.sh`):

- `/etc/kiln/device.json`: id, codename, name, status, maintainers,
  features, `klipper_host`, update board and revision; from plugin API
  1.22 also `compatible` (from `dt_compatible`) and `feature_params`
  (feature -> the parameters `device.toml` gives it, today only
  `filament.lanes` `count`). Its `schema` stays 1: fields are only added;
- `/usr/share/kiln/features.json`: the feature registry (below), the
  same on every printer (`kiln_device.py features`);
- os-release's `VERSION_CODENAME` (HelixScreen and `lib/printer.sh` read
  it, PR #118);
- the device id the update packages carry (`tools/make_swu.sh` reads it
  from the root's `device.json`);
- `docs/<device>/device.md` (`kiln_device.py page`; the test checks it is
  current).

`tools/test_kiln_device.py` checks all of it.

## Feature names

The names are a registry, `klipper/common/features.toml` (plugin API
1.22): each name with what it means, its parameters and their types,
whether it is an implementation of another name, the plugin API version
that added it, and whether an owner can add it to a printer that doesn't
have it ("addable"). The build installs it on the printer as
`/usr/share/kiln/features.json`, where the plugin manager reads
"addable" (a plugin that needs a feature the printer lacks but could
have is shown under "Needs extra hardware", `docs/plugin-api.md`). A name
without `addable` counts as not addable.

| Feature | Meaning | AD5X | Creator 5 | Addable | Since | Used by |
|---|---|---|---|---|---|---|
| `filament.lanes` | filament lanes the printer feeds from (an IFS, an MMU, one spool per tool) | yes | yes | yes | 1.20 | lane plugins, `lane_data` readers |
| `filament.ifs` | Flashforge's IFS filament unit | yes | no | no | 1.20 | IFS screens and macros, kiln-happy-hare, slot plugins; kiln_os `ifs`, `ifs_firmware`, `lane_data` |
| `filament.runout` | filament runout or motion sensors | yes | yes | yes | 1.22 | |
| `tool.multi` | more than one tool | no | yes | no | 1.20 | tool macros (to come) |
| `home.z` | Z homes on its own (how: kind) | yes | yes | no | 1.22 | |
| `probe.bed` | a bed probe (any kind) | yes | yes | yes | 1.20 | probe and mesh macros |
| `probe.load_cell` | a load cell probe | yes | no | no | 1.20 | Z from force, weighing board calibration |
| `probe.eddy` | an eddy current probe | no | no | yes | 1.20 | probe macros (to come) |
| `probe.tare` | the probe can be zeroed before probing | yes | yes | no | 1.20 | tare before probing |
| `probe.z_reference` | a fixed Z reference point (vendor) | no | no | no | 1.22 | |
| `probe.tool_offset` | tool offsets can be measured | no | no | no | 1.22 | |
| `bed.mesh` | a bed mesh | yes | yes | no | 1.22 | |
| `z.multi` | more than one Z motor levelled by Klipper | no | no | no | 1.22 | |
| `nozzle.clean` | a place to clean the nozzle | yes | no | yes | 1.22 | |
| `purge.location` | a place to purge filament | yes | no | yes | 1.22 | |
| `safety.nozzle_force` | a push on the nozzle can be felt during a print | yes | no | no | 1.20 | nozzle-hit guard |
| `bed.plate_detect` | the printer knows whether the build plate is on | no | no | no | 1.22 | |
| `motion.drivers` | stepper drivers Kiln can set | yes | yes | no | 1.20 | driver settings |
| `motion.current_control` | motor currents can be set | yes | yes | no | 1.20 | Z current setting |
| `motion.stall_detect` | the drivers report a stall | yes | no | no | 1.20 | StallGuard features |
| `motion.accelerometer` | an accelerometer (input shaping) | yes | yes | yes | 1.22 | |
| `motion.belt_measure` | belt tension can be measured | yes | no | yes | 1.22 | |
| `motion.belt_adjust` | belt tension can be adjusted by the printer | no | no | no | 1.22 | |
| `fan.part` | a part cooling fan | yes | yes | no | 1.22 | |
| `fan.aux` | an auxiliary part cooling fan | no | no | yes | 1.22 | |
| `fan.exhaust` | an exhaust fan | no | found at start | yes | 1.20 | chamber fan screens and macros |
| `fan.circulation` | a chamber circulation fan | no | found at start | yes | 1.20 | chamber fan screens and macros |
| `fan.board` | a fan cooling the electronics | yes | yes | no | 1.22 | |
| `light.chamber` | a chamber light | yes | yes | yes | 1.22 | |
| `chamber.sensor` | a chamber temperature sensor | no | no | yes | 1.22 | |
| `chamber.heater` | a chamber heater | no | found at start | no | 1.20 | chamber screens and macros, door policy |
| `chamber.filter` | a chamber air filter | no | no | no | 1.22 | |
| `chamber.door` | door switches on the enclosure | no | found at start | no | 1.20 | chamber screens and macros, door policy |
| `air.quality` | an air quality sensor | no | no | no | 1.22 | |
| `sound.buzzer` | a speaker or buzzer | yes | yes | no | 1.22 | |
| `power.relay` | a relay that switches the printer's power | yes | no | yes | 1.20 | early hooks (#98) |
| `power.button` | a power button the OS reads | yes | yes | no | 1.22 | |
| `print.power_loss_resume` | a print can resume after a power loss | yes | no | no | 1.22 | |
| `net.ethernet` | wired network | yes | no | no | 1.20 | network screens |
| `net.wifi` | Wi-Fi | yes | yes | no | 1.22 | |
| `camera` | a camera | yes | yes | yes | 1.20 | timelapse, webcam |
| `os.return_stock` | Kiln OS can put the vendor's firmware back | yes | no | no | 1.20 | Return to Flashforge (kiln_os `return_stock`; the Creator 5's HelixScreen 0120) |
| `os.boot_recovery` | a recovery OS to boot into | yes | no | no | 1.20 | Boot into recovery (kiln_os `boot_recovery`; the Creator 5's HelixScreen 0120) |
| `os.extended_memory` | Extended memory mode (512 MiB boards) | yes | no | no | 1.20 | Extended memory (kiln_os `memory_mode`, 512 MiB boards) |
| `os.own_bootloader` | Kiln's own boot loader can be installed | yes | no | no | 1.22 | |
| `display.touch` | a touch screen | yes | yes | no | 1.22 | |

"no" for a Creator 5 feature also means "not checked yet": the device
support spec's unknown cells (`probe.z_reference`, `probe.tool_offset`,
`nozzle.clean`, `purge.location`, `bed.plate_detect`,
`motion.belt_measure`, `chamber.sensor`, `chamber.filter`,
`air.quality`, `print.power_loss_resume`) are left out of its
`device.toml` until its maintainer has checked them. The AD5X's aux fan
header (`fan.aux`) is a fan only with the aux-fan plugin.

An implementation implies its role: `filament.ifs` gives `filament.lanes`,
`probe.load_cell` and `probe.eddy` give `probe.bed` (the registry's
`implements`; the build adds the role to `device.json`; a `device.toml`
that sets the role `false` under its implementation is refused). The
details (driver chip, probe type, lane count) are in each `device.toml`'s
`[feature_notes]` for now.

A new name is added to the registry and here first, then to the
`device.toml` files that have it, so devices, plugins and screens use the
same word. Names are only added within 1.x, never removed or redefined.
The first draft's short names (`ifs`, `tool_changer`,
`load_cell`, ...) were never published: the check refuses them and names
the dotted name to use. Kiln OS's own feature list in
`/machine/kiln_os/info` (`ifs`, `boot_recovery`, `return_stock`, ...)
is a different list, of what the OS offers clients, and keeps its names.

### What Moonraker reports

`GET /machine/kiln_os/info` has a `device` object: `id`, `codename`,
`name`, `status` and `features` (each dotted name `true` or `false`),
from `device.json` (`docs/api.md`); plugin API 1.22 adds `compatible`,
`pending` and `feature_params` (each feature's parameters, such as
`filament.lanes` `count`). Its `features` list (Kiln OS's own
feature names) follows the device: `ifs`, `ifs_firmware` and `lane_data`
need `filament.ifs`, `boot_recovery` and `return_stock`
`os.boot_recovery` and `os.return_stock`, `memory_mode`
`os.extended_memory`; `soak`, `setup_wizard`, `kernel_retry`
and `updates` stay the AD5X's. On the AD5X the list is the same as before
`device.json`. An image without `device.json` (older than it, running a
newer Moonraker package) is told by its codename, as before.

### Features found at start

A `"runtime"` feature is false until the device's
`/usr/lib/kiln/device/probe-features` says otherwise: it writes
`/run/kiln/device-features.json` (`{"chamber.heater": true, ...}`) at
start, and kiln_os takes from it only the features `device.json` marks
`"runtime"`. The Creator 5's (`board/creator5/probe-features`, run by
S05kiln-model) turns kiln-model's answer about the Pro's extras into
`chamber.door`, `chamber.heater`, `fan.exhaust` and `fan.circulation`. The AD5X has no runtime features and
no probe.

## Klipper host

`[klipper] host` in `device.toml` says which Klipper host the printer
starts when its owner never set the kiln-host switch (`docs/kiln-host.md`):
`"klippy"` (Python Klipper; also when the line isn't there) or
`"kiln-host"` (Kiln's Rust host; the check refuses it without `[kiln]
kiln_host = true`). It goes into `device.json` as `klipper_host`;
`S61klipper`, `ad5x_plugins.py` and Moonraker's kiln_os read it from
there. The owner's on or off always beats it, and Python klippy still runs
whenever kiln-host can't run the printer's setup.

A device's maintainer sets `"kiln-host"` only after their own kiln-host
tests on that printer (prints, its plugins, a Klipper restart and an
update); for an official device the owner approves it. Today: `kiln-host`
on the AD5X (owner 2026-12-10, from v1.3.0), `klippy` on the Creator 5.

## Updates go only to the right printer

An update package names its device in two places, and each printer refuses
another device's package before anything is staged or written:

- `.swu`: `sw-description` has the image, script and
  `hardware-compatibility` under a section named for the board
  (`ad5x = { ... }`) and a top-level `kiln_device = "ad5x";`. SWUpdate
  matches the board section against the first word of `/etc/hwrevision`
  (`ad5x 1.0` in the AD5X's recovery OS): another board finds no
  `hardware-compatibility` and SWUpdate refuses the package.
- `.zip`: a `device.txt` with the id (listed in `SHA256SUMS`).

`ad5x-update` (main OS, `.swu` and `.zip`) and `ad5x-swu-apply` (recovery
OS: its automatic install, USB sticks and the screen all go through it)
read the id with `lib/kiln-package.sh` and stop with "this update is for
creator5, this printer is ad5x: not installed" when they differ, before
anything is staged or written (`ad5x-update` exits 4; Moonraker answers
409 `wrong_device`). This printer is `/etc/kiln/device.json`'s id in the
main OS and `/etc/hwrevision`'s board in the recovery OS. A package without an id (every AD5X package before this) counts
as the AD5X's: accepted on the AD5X, refused elsewhere.

Old and new together:

| | Old package (no id) | New AD5X package | Another device's package |
|---|---|---|---|
| Old AD5X OS and recovery | installs | installs: an old recovery's SWUpdate finds the `ad5x` section by its board name (`ad5x 1.0` since the first recovery OS); an old recovery's zip conversion ignores `device.txt` | not stopped by the old scripts; none is published (the Creator 5 build makes no update files, `make_swu.sh` refuses its root) |
| New AD5X OS and recovery | installs (no id = AD5X) | installs | refused by `ad5x-update`, `ad5x-swu-apply` and SWUpdate |

File names stay `kiln-os-<version>-update.swu|zip` for the AD5X until a
second device ships updates; the other devices' will be
`kiln-os-<version>-<device>-update.swu|zip`.

## Status

| Status | Means | Updates |
|---|---|---|
| official | passes the checklist; the owner releases it | stable and test channel |
| community | passes the checklist; its maintainer builds its test-channel updates | test channel |
| experimental | in bring-up: no install or update files are published, not for a printer you rely on | none |

The checklist: kiln-port-kit's `kiln-checks` stages all pass, plus install
from stock, update A/B and recovery, return to stock, Wi-Fi, camera, a full
print, and the wrong device's update refused.

## Vendor files

A device that needs a file from its stock system lists it in
`board/<device>/vendor-files.txt` (path on the stock system, sha256, why).
Kiln's install copies those from the printer itself into
`/data/kiln/vendor/` and checks the hash; nothing on the list is ever put
in a repository, an image or a download. Both lists are empty today: the
AD5X's vendor files are still copied by `ad5x-vendor` into
`/data/ad5x/vendor`, as before the list.

## The AD5X must not change

A change to a shared part is checked by building the AD5X image before and
after and comparing it file by file: the only differences allowed are the
ones the change is meant to make, and every version string and build date
must match.
