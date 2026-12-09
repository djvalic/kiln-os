# Printers: how Kiln OS keeps board differences in one place

Kiln OS builds one image per printer from one tree: the Flashforge AD5X and the Creator 5 /
5 Pro today, more later. This page is the design for that: where a printer's differences
live, how code asks about them, how to add a printer, and what is done, what is next and what
is only an idea. The design target is **adding printer N+1 touches one obvious place per
layer, and no shared file**.

[creator5/shared-with-ad5x.md](creator5/shared-with-ad5x.md) maps what the Creator 5 shares
with the AD5X today, layer by layer; this page is the plan that map is moving towards.

## Rules

1. **A printer's own files live in its folder**, one per layer (the table below). Shared code
   doesn't name a printer: it asks the printer description.
2. **Code asks for a capability, not a printer.** "Has an IFS", "has boot slots", "has a main
   board reset", not "is an AD5X". A capability is declared once, in the description.
3. **The AD5X's image doesn't change when the tree is reorganized.** Repository paths may move;
   paths inside the image, file contents, version strings and dates don't. Every change that
   touches the AD5X is checked side by side against the commit before it
   (`tools/test_ad5x_identity.py` and the side-by-side tests below). A change that alters an
   AD5X file on purpose says so in its commit message and in the test's allowed list, with
   the test that proves the behavior is the same.
4. **On-printer paths and names are an interface.** `/usr/lib/ad5x`, `/usr/share/ad5x`,
   `/data/ad5x`, the `ad5x-*` commands, the `S*ad5x-*` start scripts, Klipper's `ad5x_*`
   sections and `AD5X_PLUGIN_API` are read by plugins, clients, users' configs and update
   scripts. They keep their names on every printer until Kiln OS 2.0 (below, "Names").

## The printer description

One hierarchy of small files, read from the root down; a later file overrides an earlier one
key by key, like a `.dts` over the `.dtsi` it includes:

```
buildroot/board/common/printer.conf            every key, with its default (the vocabulary)
  buildroot/board/flashforge-x2600/printer.conf   the family: Flashforge's X2600 printers
    buildroot/board/ad5x/printer.conf               a printer (BR2_KILN_PRINTER=ad5x)
    buildroot/board/creator5/printer.conf           a printer (BR2_KILN_PRINTER=creator5)
      buildroot/board/creator5/variants/creator5-pro.conf   a variant, found at run time
```

Each file is plain shell assignments (`KEY=value`, no commands) and names its parent with
`KILN_PARENT` (`common` has none). `buildroot/board/common/printer-desc.sh` follows the chain
and merges it; `tools/check_printers.py` checks it.

| Key | Meaning |
|---|---|
| `KILN_PARENT` | the parent description (a folder under `buildroot/board/`) |
| `KILN_PRINTER` | the printer's id: `BR2_KILN_PRINTER`, its folder names, `KILN_PRINTER` in `lib/printer.sh` |
| `KILN_NAME` | the printer's name for people |
| `KILN_CODENAME` | os-release `VERSION_CODENAME` the build writes (a variant's: what `kiln-model` binds) |
| `KILN_DT_COMPATIBLE` | the first `compatible` string of its 6.6 device tree |
| `KILN_HAS_<CAP>` | `yes` or `no`: a capability (below) |
| `KILN_VARIANTS` | the variants found at run time |

Capabilities declared now (`common` says `no` for each; the printer or family says `yes`):

| Capability | AD5X | Creator 5 | What it means | API feature names (`kiln_os`) |
|---|---|---|---|---|
| `CHAINLOAD` | yes | yes | Kiln's 6.6 kernel is started from Flashforge's 5.10 (family) | |
| `IFS` | yes | | the Flashforge IFS filament changer | `ifs`, `lane_data` |
| `IFS_FIRMWARE` | yes | | Kiln flashes the IFS board | `ifs_firmware` |
| `LOAD_CELL_PROBE` | yes | | the bed weighing board's probe: heat soak, Z estimate | `soak` |
| `SETUP_WIZARD` | yes | | the AD5X's first-boot wizard (`ad5x_setup`) | `setup_wizard` |
| `BOOT_SLOTS` | yes | | Kiln's A/B slots, boot flag, fallback kernel | `kernel_retry` |
| `RECOVERY_OS` | yes | | the recovery OS in slot A | `boot_recovery` |
| `RETURN_STOCK` | yes | | return to Flashforge's firmware | `return_stock` |
| `UPDATES` | yes | | Kiln OS releases for this printer | `updates` |
| `MEMORY_MODE` | yes | | Extended memory on 512 MiB boards | `memory_mode` |
| `TOOLCHANGER` | | yes | docked tools (`creator5_toolchange`) | |
| `MAINBOARD_RESET` | | yes | the host resets the main board (`kiln-mainboard-reset`) | |
| `MODEL_DETECTION` | | yes | `kiln-model` finds the variant at each start | |
| `ENCLOSURE`, `CHAMBER_HEATER`, `CHAMBER_FANS` | | Pro variant | the Pro's extras, found at run time | |

`KILN_FEATURES_ALL` in `common` lists the feature names every printer offers (`plugins`,
`3mf_upload`, `print_error`, `webui`, `kiln_host`).

### Who reads it

| Reader | When | What |
|---|---|---|
| `board/common/post-build.sh` | build | `KILN_CODENAME` into os-release; the merged description into the image (`/usr/share/kiln/printer.conf`), its variants' (`/usr/share/kiln/variants/`) |
| `lib/printer.sh` | run time | `kiln_has CAP` from `/usr/share/kiln/printer.conf` (no caller in the AD5X image yet; new code uses it instead of a printer name) |
| `kiln-model` (Creator 5) | each start | its variants' copies (`/usr/share/kiln/variants/`): the unit's description, bound over `printer.conf` |
| `kiln_os.py` | run time | `has_feature`: a feature tied to a capability (`FEATURE_CAPABILITIES`) is listed and answers only when the description says `yes`; an image without the description keeps the codename rule |
| `tools/check_printers.py` | test | every declared printer has its pieces, and the description agrees with `Config.in`, the defconfigs, `printer.sh`, `kiln_os.py`, `kiln-model`, `device.toml` and the device trees |
| `helixscreen.mk`, `klipper.mk`, `ad5x-kernel66.mk` | build | `BR2_KILN_PRINTER` (= `KILN_PRINTER`) only: they switch on the folder name, which the description names |

### Decisions

- **Shell assignments, not TOML or a device tree.** The start scripts must read it with shell
  builtins (no Python before Moonraker, nothing in the recovery OS); Python and make read
  shell assignments easily. `device.toml` stays: it is djvalic's kiln-port-kit profile
  (one printer, no hierarchy, TOML), a view for the kit's own checks. `check_printers.py`
  checks that its `[device] id` and `dt_compatible` match the description; generating it
  from the description is in the backlog.
- **The kernel's device tree is a check, not the source.** `/proc/device-tree/compatible`
  (`flashforge,ad5x`, `flashforge,creator5`) says what the kernel was built for, and is
  worth comparing with the image (an AD5X image on a Creator 5 kernel should stop), but it
  can't be the source: the AD5X runs scripts under Flashforge's 5.10 kernel too (the
  chainload, `S06ad5x-modules`), whose tree is Flashforge's; the Creator 5 and the 5 Pro
  share one tree (the variant is found from files, `kiln-model`); the recovery OS and
  older images must keep working. The image's description decides what the image does;
  the device tree is checked against `KILN_DT_COMPATIBLE` (`check_printers.py` now; at run
  time, backlog).
- **The variant level is run time only.** The build makes one image per printer; a variant
  (the 5 Pro) is what `kiln-model` finds, and its file says what such a variant can have
  (`kiln-model` still checks each extra). The build writes each variant's merged copy into
  the image (`/usr/share/kiln/variants/<variant>.conf`); see "Variants" below.
- **The kernel's device tree has the same shape.** A separate change splits
  `kernel-ingenic66` into a shared `flashforge-x2600.dtsi` with thin per-printer `.dts` files;
  the description's family level (`flashforge-x2600`) is its userland counterpart, and
  `KILN_DT_COMPATIBLE` ties the two.
- **The AD5X's `ad5x_only` gate stays a name test.** It guards scripts that write the boot
  flag and the eMMC. Its behavior is proven by `test_printer_gate.py`; its scripts no longer
  reach other images at all (below), so the gate is belt and braces.

### Variants

A printer with `MODEL_DETECTION` (the Creator 5) finds its variant at each start
(`kiln-model`, [creator5/model-detection.md](creator5/model-detection.md)). It then writes
this unit's description, `/run/kiln/printer.conf`: the variant's merged copy whose
`KILN_CODENAME` is the model found (or the image's own description for the image's own
model), with each extra kiln-model checks (`ENCLOSURE`, `CHAMBER_HEATER`, `CHAMBER_FANS`) set
to what it found, owner's overrides included. `S05kiln-model` binds it over
`/usr/share/kiln/printer.conf`, as it binds `os-release`, before anything that asks reads
it; it writes and binds nothing when the unit's description is the image's (a Creator 5
without extras). So `kiln_has ENCLOSURE` and `kiln_os`'s capability features answer per unit,
from the same file and with the same code as on a printer whose description says yes at
build time. The variant file says what a variant can have; the bound copy says what this unit
has. The AD5X has no variants: its image has no `variants/` folder and nothing binds.

### Image compatibility

Each printer's description lists its boards' device tree `compatible` strings
(`KILN_DT_COMPATIBLE`: `flashforge,ad5x` for the AD5X, `flashforge,creator5` for the Creator
5), and the build records every Kiln printer's strings as `KILN_DT_KNOWN` in the image's
`printer.conf`. A writer compares the image's list with the running board's
`/proc/device-tree/compatible`:

- **match**: one of the board's strings is in the image's list;
- **mismatch**: none is, but one belongs to another Kiln printer: refused;
- **unknown**: the tree names no Kiln printer (stock's 5.10 says only `ingenic,x2600`, USB
  test mode, no tree): the codename decides, as before.

Today the Creator 5 installer (`tools/install/creator5/c5-install.sh`) applies this before it
writes. At run time `lib/printer.sh`'s `kiln_dt_check` only logs a mismatch (the Creator 5's
`S05kiln-model`); it refuses nothing, so a hand-made setup is never stranded. The same check in
the AD5X's update path (the recovery OS's `ad5x-slot-b.sh`, `make_swu.sh` writing the lists
into the package) is kept on a separate branch: it changes the recovery OS, which every AD5X
then rewrites once, so it goes in its own pull request.

## The per-printer folders

| Layer | Shared | Per printer |
|---|---|---|
| Description | `buildroot/board/common/printer.conf`, family `buildroot/board/<family>/printer.conf` | `buildroot/board/<printer>/printer.conf`, `variants/<variant>.conf` |
| Buildroot config | `buildroot/configs/ad5x_defconfig` (the base) | `buildroot/board/<printer>/defconfig.fragment` -> `buildroot/configs/<printer>_defconfig` (`tools/make_defconfig.py`) |
| Board files | `buildroot/board/common/`: post-build, root overlay, users, BusyBox fragment, web trim, network, root password | `buildroot/board/<printer>/`: `post-build.sh` (after common's), `post-image.sh`, `init.d/` (its own start scripts), its HelixScreen settings, its tools |
| Packages | `buildroot/package/*` | none: a package switches on `BR2_KILN_PRINTER` only to pick a folder |
| Package patches | `buildroot/patches/shared/<pkg>` | `buildroot/patches/<printer>/<pkg>` |
| Start scripts | `buildroot/package/ad5x-system/init.d/` | `buildroot/board/<printer>/init.d/` (the Creator 5's sit next to their tools for now) |
| Klipper host | `klipper/shared/` (modules, plugin catalog) | `klipper/<printer>/`: config, modules (`extras/`), macros, plugins, sounds |
| MCU firmware | `klipper/mcu-patches/shared/`, `tools/build_mcu.sh` | `klipper/mcu-patches/<printer>/`, `klipper/mcu-configs/<printer>-*.config` |
| Kernel | `kernel-ingenic66/patches/shared`, the X2600 base (a shared `.dtsi` for the family) | `kernel-ingenic66/<printer>.dts`, `<printer>.config`; `kernel-mainline/patches/<printer>` |
| Installer | `tools/install/install-lib.sh` (disk helpers both installers source) | `tools/install/ad5x-install.sh`, `tools/install/<printer>/` |
| Tests | `tools/test_*` | `tools/test_printer.sh <printer>` runs the ones for that printer |
| Stock files | `tools/extract-stock-files.sh` | `buildroot/board/<printer>/stock-files.txt`: every Flashforge file Kiln reads, restores or depends on, with its place, size and hash; never the files ([stock-files.md](stock-files.md)) |
| Docs | `docs/*.md` | `docs/<printer>/` |

## Adding a printer

1. `buildroot/board/<printer>/printer.conf`: parent (a family or `common`), id, name,
   codename, device tree compatible, capabilities. A new family when the printer shares a
   board design with others.
2. `buildroot/Config.in`: a `BR2_KILN_PRINTER_<PRINTER>` choice.
3. `buildroot/board/<printer>/defconfig.fragment` (header `# base: ad5x_defconfig`), then
   `tools/make_defconfig.py <printer>`; its post-build list is
   `board/common/post-build.sh board/<printer>/post-build.sh`.
4. `buildroot/board/<printer>/post-build.sh` and `post-image.sh`; its own start scripts in
   `init.d/`.
5. `buildroot/board/<printer>/stock-files.txt`: the stock files Kiln OS reads or restores
   on it ([stock-files.md](stock-files.md)); `tools/extract-stock-files.sh` copies them from
   a stock unit for the port work.
6. `buildroot/patches/<printer>/` (may be empty), `klipper/<printer>/` (config, `extras/`),
   `klipper/mcu-patches/<printer>/` and `klipper/mcu-configs/<printer>-*.config` when Kiln
   builds its boards' firmware.
7. Kernel: its device tree (outside this page's scope: `kernel-ingenic66/`).
8. `docs/<printer>/`; its tests in `tools/tests.list` (`tools/test_printer.sh <printer>` runs
   them); an installer in `tools/install/<printer>/` when it can be installed.
9. `python3 tools/check_printers.py` lists anything missing.

## Names

| Name | Decision |
|---|---|
| On-printer paths (`/usr/lib/ad5x`, `/usr/share/ad5x`, `/data/ad5x`) | Kept. Clients, plugins and users' configs read them; `/data/ad5x` holds every user's data. New shared files go under `/usr/share/kiln` (the description) |
| `ad5x-*` commands, `S*ad5x-*` start scripts, Klipper `ad5x_*` modules, `AD5X_PLUGIN_API` | Kept: an interface (plugins call the commands, configs name the sections) |
| Package names (`ad5x-system`, `ad5x-kernel66`, `ad5x-recovery`) and `BR2_EXTERNAL_AD5X_PATH` | Kept for now: renaming changes every defconfig and the external tree's name without changing any file in an image; worth it once, with 2.0 |
| Repository folders | Moved now where they were printer-specific or shared under a printer's name (the path map below) |
| The AD5X's recovery OS (`ad5x_recovery_defconfig`, `board/ad5x-recovery/`) | Stays the AD5X's |

## Path map

Repository paths that moved (file contents unchanged). Tests outside this tree that open
these files need the same change.

| Before | After |
|---|---|
| `buildroot/board/ad5x/post-build.sh` (shared part) | `buildroot/board/common/post-build.sh` |
| `buildroot/board/ad5x/{rootfs-overlay,users.table,busybox.fragment,web-trim.py,network-nm.sh,root-default.sh}` | `buildroot/board/common/` |
| `buildroot/board/ad5x/rootfs-overlay/usr/share/ad5x/helixscreen-settings.json` | `buildroot/board/ad5x/helixscreen-settings.json` |
| `buildroot/package/ad5x-system/init.d/{S00ad5x-kernel,S01ad5x-tryboot,S06ad5x-modules,S35ad5x-sound,S60ad5x-eboard,S68ad5x-update-agent,S99ad5x-booted,S99ad5x-install-recovery,S99ad5x-stock-copy,S99ad5x-update-recovery}` | `buildroot/board/ad5x/init.d/` |
| `klipper/extras/{ad5x_config,ad5x_log,ad5x_mlock,ad5x_nozzle,ad5x_plugins,ad5x_resume,pcb_fan_watch}.py` | `klipper/shared/extras/` |
| `klipper/{plugin-catalog.json,catalog-key.json}` | `klipper/shared/` |
| `klipper/extras/{ad5x_setup,ad5x_soak,ad5x_sound,ad5x_weight,ad5x_zestimate,adc_filament_sensor,ifs}.py` | `klipper/ad5x/extras/` |
| `klipper/{ad5x,ifs,generic-flashforge-ifs,setup,printer,unit,local,plugins}.cfg`, `klipper/{macros,plugins,sounds}/` | `klipper/ad5x/` |

## Status

| Step | Status |
|---|---|
| Side-by-side image check (`tools/test_ad5x_identity.py`) | done |
| The description hierarchy, `check_printers.py` | done |
| `board/common/` and the post-build split | done |
| The AD5X's own start scripts in `board/ad5x/init.d/` (no longer in other images) | done |
| `klipper/shared/` and `klipper/ad5x/` (the AD5X's modules and config no longer in other images) | done |
| `tools/test_printer.sh <printer>`, `tools/tests.list` | done |
| The description in the image; `kiln_has`; `kiln_os` features from it | done: the AD5X image gains `/usr/share/kiln/printer.conf` and `printer.sh`, `kiln_os.py` change; behavior the same (`test_kiln_os_features.py`, `test_printer_sh.py`) |
| The dead `Creator5Pro` arms in `S05ad5x-data` | done: text change in the AD5X image, behavior the same (`test_data_setup.py`); `check_printers.py` keeps them out |
| Stock-files manifests (LineageOS's `proprietary-files.txt` and `extract-files.sh`; from the backlog): `board/<printer>/stock-files.txt`, `tools/extract-stock-files.sh` (a printer over SSH, a backup, an eMMC image or an update package), checked by `check_printers.py` | done ([stock-files.md](stock-files.md)): the Creator 5's hashed from its backup (12 of 20), the AD5X's mostly still to hash (1 of 31); no image changes |
| Variants at run time: `kiln-model` binds the unit's description (the variant's, extras as found) over `/usr/share/kiln/printer.conf` | done: Creator 5 image only (`test_kiln_model.sh`); the AD5X image unchanged (no variants) |
| The Creator 5's start scripts into `board/creator5/init.d/`, its Klipper config install next to them | after the parallel Creator 5 branches merge (they edit those folders) |

## Backlog

Ordered by value for many printers against cost. None of it is built (done items move to
"Status").

| Item | Value | Cost |
|---|---|---|
| HelixScreen capability defines (`HELIX_KILN_HAS_IFS`, ...) from the description in `helixscreen.mk`, in place of `#ifdef HELIX_KILN_AD5X` in shared patches | Shared patches stop naming the AD5X | Large: 13 shared and 6 AD5X patches; the AD5X binary must stay the same (a define rename only) |
| Replace the remaining `is_ad5x()` uses in `kiln_os` (Extended memory, IFS image, kernel notice, model), `case $KILN_PRINTER` in `S05ad5x-data` and `ad5x_only` in the AD5X's own scripts with capabilities | The last printer names in shared run-time code | Each changes an AD5X file: one side-by-side test per site; `test_kiln_os.py` is not in this tree |
| Run-time device-tree check in `lib/printer.sh` (`KILN_DT_COMPATIBLE` against `/proc/device-tree/compatible`, Kiln's kernel only) | Stops an image on the wrong printer before it touches the eMMC | Small; must skip under 5.10 and in USB test mode |
| Split `ad5x-system` into shared and AD5X parts (MCU firmware, `ad5x-mcu`, flash tools, `slot.sh`, `uboot.sh`, `bootloader.sh`) | The AD5X's tools and firmware stop reaching other images | Medium: the recovery OS installs some of them; same proof as the start scripts |
| Generate `device.toml` from the description | One source for the port kit too | Small once the kit's fields are mapped; needs djvalic's agreement on the format |
| Per-printer update channels and image names (`make_swu.sh`, the release server, `kiln_os` update check by `KILN_PRINTER`) | Releases for more than one printer | Medium: the update protocol and server layout change; AD5X compatibility |
| Per-printer CI matrix (loop `tools/test_printer.sh` and the image builds over `check_printers.py --list`) | Every change tested on every printer | Builder time: one image build per printer |
| MCU firmware matrix (`build_mcu.sh` boards and versions per printer from the description) | Board firmware for N printers without per-printer code in the tool | Medium; the AD5X's version strings must not move |
| Plugin API keyed by capability (`plugin.json` `requires: ["ifs"]`) | Plugins install only where they work | Small in the plugin manager; plugin authors must adopt it |
| HelixScreen per-printer assets and presets from the description (pictures, presets, the define) | No per-printer `ifeq` in `helixscreen.mk` | Medium: patches read the define today |
| Rename packages and `BR2_EXTERNAL_AD5X_PATH` to `kiln-*` | Names that match | One wide commit, no image change; best with 2.0 |
| Kiln OS 2.0 paths (`/usr/lib/kiln`, `/data/kiln`) with compatibility links | Printer-neutral interface | Large: plugins, clients and users' data; migration on update |
| Fleet management (remote status, staged rollouts) | Hundreds of printers in one place | Large: a server side and an agent protocol |
| A multi-printer docs site (per-printer sections generated from `docs/<printer>/`) | Users find their printer's pages | Small with the VitePress site |
| Image compatibility strings (OpenWrt's `sysupgrade` metadata): every image and update package declares the description's `KILN_DT_COMPATIBLE` list; the updater and installers refuse an image whose list doesn't match the running board | A wrong image on a printer becomes impossible, not just unlikely; generalizes `make_swu.sh`'s codename check | Small, with the run-time device-tree check above |
| The AD5X's stock-file hashes (`board/ad5x/stock-files.txt`, [stock-files.md](stock-files.md)): one extraction from a stock unit and from a Flashforge `AD5X-*.tgz` fills them in | Its way back checked like the Creator 5's | Small; needs a unit on stock |
| `MAINTAINERS`/`CODEOWNERS` by printer folder and support tiers (LineageOS's charter): official, experimental, community, each with a written checklist of what must work and a named maintainer | Printers can be added without one person owning all of them; clear what "supported" means | Almost none in code; a policy for djvalic to decide |
| Hardware-in-the-loop lab (KernelCI/LAVA): boot each image on each printer from a stick through the HA plugs and ESP32 serial bridges, check the serial log and the API, power-cycle on a hang | Every image tested on real hardware without hand work; scales with printers | Medium; the plugs and bridges exist (printer 2, the Creator 5) |
| Supported-printers page and per-printer feature lists generated from the descriptions' capabilities (LineageOS's device wiki from YAML) | Docs can't drift from the code | Small |
| Optional hardware as overlays (Raspberry Pi `dtoverlay=`, BeagleBone capes): add-ons such as the Creator 5 Pro's enclosure and chamber heater on a Creator 5 as a description variant plus a device-tree overlay, chosen by `kiln-model` | Upgraded printers supported without a new printer entry | Small now that variants exist; DT overlays need the kernel's overlay support checked |
| Build fingerprint (Android's `ro.build.fingerprint`): one string naming printer, variant, image version and build | Bug reports and fleet status say exactly what runs | Small |

## Build system: Yocto, later

Directionally the plan is to move from Buildroot to Yocto (OpenEmbedded) as the number of
printers grows: `MACHINE` configurations with `MACHINE_FEATURES` are the same idea as the
printer description and its capabilities, layers keep vendor, family and printer pieces
apart, and per-machine package feeds and SDKs come with it. Tabled for now: the move is large
(every package, the image layout, the update path and the recovery OS) and Buildroot serves
two printers well. The printer description, the capabilities and the per-printer folders are
laid out so they map onto Yocto machines and layers when the time comes.
