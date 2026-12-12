# Printers: ideas for many printers

Kiln OS builds one image per printer from one tree: the Flashforge AD5X and the Creator 5 /
5 Pro today, more later. What a printer is and has is its `buildroot/board/<printer>/device.toml`,
which the build turns into `/etc/kiln/device.json` ([devices.md](devices.md): the folders, the
feature names, updates per printer). [creator5/shared-with-ad5x.md](creator5/shared-with-ad5x.md)
maps what the Creator 5 shares with the AD5X, layer by layer.

This page keeps the ideas for many printers that are not built yet.
`python3 tools/check_printers.py` checks what the repository's own tools expect of each printer
(`tools/tests.list`, the stock-files manifests); `tools/test_printer.sh PRINTER` runs every test
for one printer.

## Backlog

Ordered by value for many printers against cost. None of it is built.

| Item | Value | Cost |
|---|---|---|
| Split `ad5x-system` into shared and AD5X parts (MCU firmware, `ad5x-mcu`, flash tools, `slot.sh`, `uboot.sh`, `bootloader.sh`) | The AD5X's tools and firmware stop reaching other images | Medium: the recovery OS installs some of them; same proof as the start scripts |
| Per-printer update channels and image names (`make_swu.sh`, the release server, `kiln_os` update check by `KILN_PRINTER`) | Releases for more than one printer | Medium: the update protocol and server layout change; AD5X compatibility |
| Per-printer CI matrix (loop `tools/test_printer.sh` and the image builds over `check_printers.py --list`, the folders with a `device.toml`) | Every change tested on every printer | Builder time: one image build per printer |
| MCU firmware matrix (`build_mcu.sh` boards and versions per printer from `device.toml`'s `[[mcus]]`) | Board firmware for N printers without per-printer code in the tool | Medium; the AD5X's version strings must not move |
| HelixScreen per-printer assets and presets from `device.json` (pictures, presets, the define) | No per-printer `ifeq` in `helixscreen.mk` | Medium: patches read the define today |
| Rename packages and `BR2_EXTERNAL_AD5X_PATH` to `kiln-*` | Names that match | One wide commit, no image change; best with 2.0 |
| Kiln OS 2.0 paths (`/usr/lib/kiln`, `/data/kiln`) with compatibility links | Printer-neutral interface | Large: plugins, clients and users' data; migration on update |
| Fleet management (remote status, staged rollouts) | Hundreds of printers in one place | Large: a server side and an agent protocol |
| A multi-printer docs site (per-printer sections generated from `docs/<printer>/`) | Users find their printer's pages | Small with the VitePress site |
| The AD5X's stock-file hashes (`board/ad5x/stock-files.txt`, [stock-files.md](stock-files.md)): one extraction from a stock unit and from a Flashforge `AD5X-*.tgz` fills them in | Its way back checked like the Creator 5's | Small; needs a unit on stock |
| Hardware-in-the-loop lab (KernelCI/LAVA): boot each image on each printer from a stick through the HA plugs and ESP32 serial bridges, check the serial log and the API, power-cycle on a hang | Every image tested on real hardware without hand work; scales with printers | Medium; the plugs and bridges exist (printer 2, the Creator 5) |
| Optional hardware as overlays (Raspberry Pi `dtoverlay=`, BeagleBone capes): add-ons such as the Creator 5 Pro's enclosure and chamber heater on a Creator 5 as `runtime` features plus a device-tree overlay, chosen by `kiln-model` | Upgraded printers supported without a new printer entry | Small now that features can be found at run time; DT overlays need the kernel's overlay support checked |
| Build fingerprint (Android's `ro.build.fingerprint`): one string naming printer, variant, image version and build | Bug reports and fleet status say exactly what runs | Small |

## Build system: Yocto, later

Directionally the plan is to move from Buildroot to Yocto (OpenEmbedded) as the number of
printers grows: `MACHINE` configurations with `MACHINE_FEATURES` are the same idea as
`device.toml` and its features, layers keep vendor, family and printer pieces apart, and
per-machine package feeds and SDKs come with it. Tabled for now: the move is large (every
package, the image layout, the update path and the recovery OS) and Buildroot serves two
printers well. `device.toml`, its features and the per-printer folders are laid out so they map
onto Yocto machines and layers when the time comes.
