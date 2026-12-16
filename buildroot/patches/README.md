# Patches, by printer

Kiln OS builds one image per printer from the same tree. Every patch series
is split into folders:

| Folder | What | Applied |
|---|---|---|
| `shared/` | Changes every printer gets: Kiln's own features, X2600 support, fixes | first, in every build |
| `ad5x/` | Changes only the Flashforge AD5X has: its IFS, its setup wizard, its boot loader, its device tree | after `shared/`, in the AD5X build |
| `creator5/` | Changes only the Flashforge Creator 5 and 5 Pro have | after `shared/`, in the Creator 5 build |

Here (`buildroot/patches/<folder>/<package>/`) for the Buildroot packages:
the defconfig's `BR2_GLOBAL_PATCH_DIR` lists `shared` and the printer's
folder, and Buildroot applies each folder's `<package>/` patches in name order.
The other series use the same folders: `kernel-ingenic66/patches/`,
`kernel-mainline/patches/` (their build scripts take `BOARD=`, default
`ad5x`) and `klipper/mcu-patches/` (`tools/build_mcu.sh` applies `shared/`
and the printer's folder together in number order, so the AD5X's firmware
version is the one the flat folder gave; `--printer creator5` builds the
Creator 5's boards). U-Boot isn't split yet (below).

## Rules

- **Shared means it builds and works without any printer's folder.** A
  shared patch never needs code from `ad5x/` or `creator5/`. The shared
  folder alone is built for a check: for HelixScreen the builder's
  `helixscreen-shared` step (`tools/test_helixscreen.sh --shared-only`)
  applies `shared/` alone to the pinned source, builds it and runs its unit
  tests.
- **A change that is part shared, part one printer's is two patches** with the
  same number: `NNNN-name.patch` in `shared/` and `NNNN-name-ad5x-part.patch`
  in `ad5x/` (the part that needs the AD5X's code). Each says where the other
  half is.
- **Strings are shared.** HelixScreen's translation files are one catalog for
  every printer (as upstream's): a printer patch's strings are
  `NNNN-name-strings.patch` in `shared/`, at the patch's own number. A string
  another printer doesn't use costs nothing. The exception is a translation
  that is right on one printer only and changes an upstream text every
  printer shows: 0030's AD5X part names upstream's generic AMS texts "IFS"
  in Russian. Kiln OS ships English and Russian, so the patches change
  `en.yml` and `ru.yml` only; the other catalogs stay upstream's.
- **Numbers record when a patch was written; folders decide how it is
  applied.** A new patch takes the next free number of its series whatever
  its folder, so a series read in number order is the order it was written
  in. Builds apply `shared/` first, then the printer's folder. For most
  series both orders give the same tree; HelixScreen's AD5X patches were
  rebased onto the whole shared series when it was split, so they apply in
  folder order only. `klipper/mcu-patches` is applied in number order on
  purpose (`tools/build_mcu.sh`): the commit chain gives the firmware its
  version, which must stay what the flat folder gave.
  `tools/check_patch_order.py` checks the numbering of every series, and
  that no patch sits directly in a split folder (`kernel-ingenic66/patches/`,
  `kernel-mainline/patches/`, `klipper/mcu-patches/`, `buildroot/patches/`
  and its `shared/` and printer folders), where no build would apply it: a
  patch from a branch made before the split goes into `shared/` or the
  printer's folder. `--apply SERIES SOURCE` applies one in both orders
  (folder order only for HelixScreen) and compares the trees. The builder
  runs the check (`patch-order`).

## Not split yet

- `u-boot/patches/` stays flat, not in folders, until it is split: the
  boot loader's build date comes from the last commit that touched
  `u-boot/`, so moving its files would offer every AD5X a boot loader
  update with nothing changed. The X2600 SPL carries the AD5X's start-up
  and slot logic (`x2600/spl.c`), so its shared part needs a code change
  first (board hooks), not a move. The Creator 5 boots its stock boot
  loader until then.
- The recovery image (`ad5x_recovery_defconfig`) keeps its own
  `board/common/recovery/patches/`.
