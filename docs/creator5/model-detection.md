# Creator 5 model detection

Kiln OS builds one image for the Creator 5 and the Creator 5 Pro. The Pro is a Creator 5 with
extras: an enclosure (front and top door switches, chamber light), a chamber heater and chamber
fans. The image finds at every start which model it runs on and which extras are there, and
leaves the others out of the configs. A printer that gets an enclosure or a heater later needs
a setting, not a new install.

`kiln-model` does this (source: `buildroot/board/creator5/kiln-model/`), run by `S05kiln-model`
at every start. Both are installed by `buildroot/board/creator5/post-build.sh`, on the Creator 5
image only.

## Rule: files only

The detection reads files. It never talks to a board, so it cannot move a motor or switch a
heater on, and it never configures an input that could hang a board:

- The chamber's PTC thermistor input (PC0 on the main board) reads open on units without it. On
  the stock main-board firmware an out-of-range analog input hangs the board instead of shutting
  it down ([bring-up.md](bring-up.md), "The main board hang"). Probing PC0 through Klipper is
  therefore not done. The same holds for the chamber thermistor (PC1) on a printer that might
  not have one.
- The door switches are Klipper `gcode_button` inputs. They can only be read while Klipper runs
  with the boards configured, which is after the configs have been chosen, and how a printer
  without the enclosure reads them is not known yet.

A wrong answer changes configs only: an extra switched off that is there, or one switched on
that isn't (its Klipper sections then fail or, for the chamber thermistor, may hang the stock
main board until a power cycle). Nothing found means the Creator 5 with no extras.

## Signals

| Signal | Where | Kept by a Kiln install | What it says | Used |
|---|---|---|---|---|
| Stock's machine name, `MACHINE=` in `app_startup.sh` | `usershare` partition (p6), stock's `/usr/prog` | Yes: Kiln installs write the kernel and root slots and the `ota` flag; `usershare` is only read (and Kiln's own `kiln-stock-backup/` written there, as on the AD5X: [../data-layout.md](../data-layout.md)) | `Creator5Pro` (with `PID=0029`) on the tested Pro. **Not seen on a Creator 5 yet**: stock's update file for the Pro is `Creator5Pro-*.tgz`, so whether a Creator 5's stock says `Creator5` or also `Creator5Pro` is open | Layer 2 |
| Stock's Klipper config | `userdata` (p7): stock's `/usr/data/config`, Kiln's `/data/config` | Yes: Kiln leaves stock's files in `/data` alone | The Pro's `printer.base.cfg` has `[gcode_button frontDoor]`, `[gcode_button topDoor]`, `[heater_generic chamber_heater]` and the chamber fans. It is the firmware's config, not a check of the hardware, and zMod or the owner may have edited it | Layer 3, door buttons only, as evidence for the Pro |
| The owner's choice | `/data/ad5x/model.conf` | Yes | Whatever the owner sets: the only way to say an extra was added or removed | Layer 1 |
| Door switches through Klipper | Main board PE0, heater board PC2 | | Present or not, once it is known how a missing enclosure reads | Later (below) |
| Chamber PTC (PC0) and thermistor (PC1) through Klipper | Main board | | Heater fitted or not | Not on stock main-board firmware (hang); later, on Kiln's own firmware |
| eFuse, chip ID, device tree | X2600 | | The same SoC, kernel and device tree on both | No |

## Layers

The model, first answer wins:

1. **override**: `MODEL=Creator5` or `MODEL=Creator5Pro` in `/data/ad5x/model.conf`.
2. **stock**: `MACHINE=` in stock's `app_startup.sh` (the last such line, quotes and CR
   stripped). `usershare` is mounted read-only with `noload` (no journal replay, nothing
   written) and unmounted again; in USB test mode the stick's bind at `/tmp/usershare` is read
   instead. A name other than `Creator5` or `Creator5Pro` is logged and ignored.
3. **stock-config**: a `[gcode_button frontDoor]` or `[gcode_button topDoor]` section in stock's
   `/data/config/printer.base.cfg` or `printer.cfg` means the Pro. A config without them says
   nothing (positive evidence only).
4. **cache**: the last answer of 2 or 3, kept in `/data/ad5x/model.last`, for a start where
   stock's files can't be read (for example once a later install no longer keeps `usershare`).
5. **default**: `Creator5`, so no extra is ever assumed.

Each extra (`enclosure`, `chamber_heater`, `chamber_fans`) follows the model, yes on the Pro and
no on the Creator 5, unless `model.conf` sets it with `ENCLOSURE=`, `CHAMBER_HEATER=` or
`CHAMBER_FANS=` and `yes` or `no`. A value that isn't one of those is logged and ignored.

How far each layer can be trusted:

| Layer | Reliability |
|---|---|
| override | What the owner says; wins over everything, also when wrong |
| stock | Right on the tested Pro. On a Creator 5 it depends on what its stock firmware calls it (open, above); a Creator 5 whose stock says `Creator5Pro` would get the Pro's extras until its owner sets `MODEL=Creator5` |
| stock-config | Says what the stock firmware configured, not what is fitted; only consulted without a machine name |
| cache | As good as the answer it keeps |
| default | Assumes no extras: a Pro without readable stock files runs as a Creator 5 until the owner sets the model |

`model.conf` and `app_startup.sh` are read as text (`KEY=value`), never run as shell.

## Setting it by hand

```
kiln-model                         # what this start found
kiln-model set model Creator5Pro   # or Creator5, or auto (back to detection)
kiln-model set enclosure yes       # an enclosure added to a Creator 5
kiln-model set chamber_heater no   # a Pro without its heater; auto: follow the model
```

`set` writes `/data/ad5x/model.conf` and applies at the next start (or
`/etc/init.d/S05kiln-model restart`, then restart Klipper, Moonraker and HelixScreen).

## What it writes

| Path | What |
|---|---|
| `/run/kiln/model` | `Creator5` or `Creator5Pro` |
| `/run/kiln/model.env` | `KILN_PRINTER=creator5`, `KILN_MODEL=`, `KILN_MODEL_SOURCE=override\|stock\|stock-config\|cache\|default`, per extra `KILN_ENCLOSURE=yes\|no` and `KILN_ENCLOSURE_SOURCE=override\|model` (likewise `KILN_CHAMBER_HEATER`, `KILN_CHAMBER_FANS`) |
| `/run/kiln/model.json` | The same for Moonraker: `{"printer": "creator5", "model": "Creator5Pro", "source": "stock", "extras": {"enclosure": {"present": true, "source": "model"}, ...}}` |
| `/run/kiln/os-release` | Only when the model isn't the image's codename (the Pro): the image's `os-release` with `VERSION_CODENAME="Creator5Pro"` and `KILN_IMAGE_CODENAME="Creator5"` added. `S05kiln-model` binds it over `/usr/lib/os-release` |
| `/run/kiln/printer.conf` | This unit's printer description ([../printers.md](../printers.md), "Variants"): the model's variant (`/usr/share/kiln/variants/creator5-pro.conf`, the build's merged `creator5-pro.conf` over the Creator 5's, chosen by its `KILN_CODENAME`) or, for the image's own model, the image's `/usr/share/kiln/printer.conf`; then `KILN_HAS_ENCLOSURE`, `KILN_HAS_CHAMBER_HEATER` and `KILN_HAS_CHAMBER_FANS` set to the extras as found (overrides included). Written only when it differs from the image's (a Pro, or a Creator 5 with an extra set); none on an image without a description. `S05kiln-model` binds it over `/usr/share/kiln/printer.conf` |
| `/run/kiln/klipper/enclosure.cfg` | With the enclosure, and only when the image has the file: `[include /usr/share/kiln/klipper/creator5/creator5-pro.cfg]` |
| `/data/ad5x/model.conf` | The owner's settings (`MODEL=`, `ENCLOSURE=`, `CHAMBER_HEATER=`, `CHAMBER_FANS=`); written by `kiln-model set` |
| `/data/ad5x/model.last` | The cache (`MODEL=`, `SOURCE=`), rewritten when a stock answer changes |

One boot-log line: `kiln-model: Creator5Pro (stock), enclosure yes, chamber_heater yes,
chamber_fans yes`. `S05kiln-model` adds one more, the image's device tree check
(`lib/printer.sh` `kiln_dt_check`, [../printers.md](../printers.md), "Image compatibility"):
`kiln-model: device tree: 'flashforge,creator5 ingenic,x2600' is this image's
(flashforge,creator5)`, or a `MISMATCH` line. It is logged only.

## Who reads it

**HelixScreen** tells the Creator 5 from the 5 Pro by `VERSION_CODENAME` in `/etc/os-release`
(`machine_from_name`: `AD5X`, `Creator5`, `Creator5Pro`), or by stock's `/usr/prog/app_startup.sh`,
which Kiln's root doesn't have. The image's `os-release` is in the read-only root and says
`Creator5`. On a Pro, `S05kiln-model` binds `/run/kiln/os-release` over `/usr/lib/os-release`
(`/etc/os-release` is a link to it). HelixScreen's board identity takes the panel and touch
defaults from it, but not the printer type, which its first settings name (the Creator 5); a
small Creator 5 patch (0122, [screen.md](screen.md)) makes a saved Creator 5 type follow the
board identity, so a Pro shows the 5 Pro's name and picture and gets its preset. Chosen over a
HelixScreen patch that reads `/run/kiln/model` because the board identity is upstream's and
works for any other program that reads `os-release` the same way; on a Creator 5 nothing is
bound at all. The cost: `VERSION_CODENAME`
then names the model, not the image. Today's readers only compare it with `AD5X` (Moonraker's
`kiln_os`, `ad5x-touch-units`) or read the image file itself (`tools/make_swu.sh`), so none
changes behavior. A reader that wants the image's printer takes `KILN_IMAGE_CODENAME` when
present, or matches the prefix `Creator5`; a shell script sources `lib/printer.sh`, which
gives `KILN_PRINTER=creator5` for both.

**Klipper**: `klipper/creator5/printer.cfg` has `[include /run/kiln/klipper/*.cfg]`. Klipper
accepts a pattern that matches nothing, so on a Creator 5 it includes nothing and on a Pro
`enclosure.cfg`, which includes `creator5-pro.cfg`. The Creator 5 image installs its Klipper
config in `/usr/share/kiln/klipper/creator5/` (`board/creator5/post-build.sh`; the path
`kiln-model` names, `KILN_C5_KLIPPER_DIR` in its tests), so on a Pro the include is written;
Kiln's Klipper itself stays off on a Creator 5. The chamber heater has no Klipper
file yet: it stays off on the stock main board ([klipper.md](klipper.md)).

**`kiln_has` and Moonraker's capability features**: `lib/printer.sh`'s `kiln_has` and `kiln_os`'s
`has_feature` read `/usr/share/kiln/printer.conf` at each call. With `/run/kiln/printer.conf`
bound over it, `kiln_has ENCLOSURE`, `CHAMBER_HEATER` and `CHAMBER_FANS` answer for this unit
(a Pro without its heater says no to `CHAMBER_HEATER`; a Creator 5 with an enclosure set in
`model.conf` says yes to `ENCLOSURE`), and the rest of the description is the variant's (its
`KILN_NAME` and `KILN_CODENAME`). On a Creator 5 with no extras nothing is bound. The image's
own file stays in the read-only root; a restart of `S05kiln-model` takes the bind off before it
looks again. Nothing reads these three capabilities yet; new code asks `kiln_has` rather than
`/run/kiln/model.env`, so it works the same on a printer whose description says yes at build
time.

**Moonraker's `kiln_os`** (to be added): a `model` field in `machine.kiln_os.info`, the contents
of `/run/kiln/model.json` (`printer`, `model`, `source`, `extras`), null where the file is
missing (the AD5X, or a start before `S05kiln-model`). Clients show the Pro's chamber controls
from `extras`, not from the model name.

## Later: confirmation through Klipper

Once the main board runs Kiln's own firmware, which shuts down on a bad reading instead of
hanging, Klipper can check what files can't:

- the door switches, once it is known how a printer without the enclosure reads PE0 and the
  heater board's PC2;
- the chamber thermistor (PC1) and PTC input (PC0): in range means fitted.

That check would run with heaters off and no motion, write its answer (for example
`/run/kiln/model.klipper`), and report a mismatch with the files rather than change the configs
on its own.

## The AD5X image

Nothing of this is in the AD5X image. `kiln-model` and `S05kiln-model` are installed only by
`board/creator5/post-build.sh`, which only `creator5_defconfig` runs
(`BR2_ROOTFS_POST_BUILD_SCRIPT`; `ad5x_defconfig` names `board/common/post-build.sh` and `board/ad5x/post-build.sh`). Run on
an image whose `VERSION_CODENAME` isn't `Creator5` or `Creator5Pro` anyway (read by
`lib/printer.sh`, as the AD5X's start-up scripts read it), `kiln-model detect` writes nothing.

## Tests

`tools/test_kiln_model.sh` runs `kiln-model` on fixture roots (`KILN_MODEL_ROOT`; a folder for
`usershare`, `KILN_MODEL_USERSHARE`, so nothing is mounted): every layer, the extras and their
overrides, the files in `/run/kiln`, the `os-release` copy, the Klipper include, `set`, a
`model.conf` with shell in it, USB test mode, the AD5X image, the unit's printer description (`kiln_has` on it per
case, from the tree's real descriptions; none written on a Creator 5 without extras or on an
image without a description), and the image's printer as
`lib/printer.sh` reads it (no codename, another one, the first line, `Creator5Pro`). It runs with any POSIX shell,
also with the image's BusyBox.
