# The Creator 5 and kiln-port-kit

[kiln-port-kit](https://github.com/djvalic/kiln-port-kit) (0.1.0) is djvalic's kit for porting
Kiln OS to another printer: a survey of the stock printer, an unpacker for vendor updates, a
config diff, a device profile format with a Buildroot board skeleton generator, bring-up checks
and a porting guide. This page says what of it the Creator 5 port uses, what doesn't fit the
way this tree is built, and what could change in the kit. The kit is not copied into this
repository: it is referenced, and run from its own checkout.

## What is used

**The device profile.** [../../buildroot/board/creator5/device.toml](../../buildroot/board/creator5/device.toml)
describes the Creator 5 in the kit's format (`profile_version = 1`), filled from
[hardware.md](hardware.md), [emmc-layout.md](emmc-layout.md), [stock-klipper.md](stock-klipper.md),
[bring-up.md](bring-up.md) and `kernel-ingenic66/creator5.dts`. Check it with the kit:

```
kiln-port-kit/profile/kiln-profile validate buildroot/board/creator5/device.toml
kiln-port-kit/profile/kiln-profile show buildroot/board/creator5/device.toml
```

It validates, with warnings for the extra `[features]` keys (below) and 11 `TODO(port)` values:
what isn't known yet (the level board's Klipper target, how the boards are flashed, what is on
the RS-485 bus, the stock SPL's fallback, Kiln's Klipper config).

Why `buildroot/board/creator5/device.toml`: it is where the kit's skeleton puts the profile
(`board/<id>/device.toml`), next to the board files that use it, and the board layer the porting
guide plans reads one profile per board. One name (`creator5`) for the Creator 5 and the 5 Pro,
as everywhere else.

**The profile in the image.** As in the kit's skeleton, `board/creator5/post-build.sh` installs
it as `/usr/share/kiln/device.toml`. creator5_defconfig runs it after the AD5X's
`post-build.sh`; the AD5X build doesn't run it, so the AD5X image is unchanged.

**Optional hardware.** The Creator 5 Pro's extras are in `[features]`, each marked "optional
(Pro), found at run time": the chamber heater (its PTC thermistor input, PC0 on the main board,
reads open when none is fitted), the chamber fans and the enclosure's door switches. The image
must never assume them.

## What doesn't fit

The skeleton generator (`kiln-profile board`) was run on the profile into a scratch folder and
its output compared with this tree. Nothing of it was taken over as is:

| Skeleton part | Why not |
|---|---|
| A separate BR2_EXTERNAL tree per printer (`external.desc` `KILN_CREATOR5`, built with `BR2_EXTERNAL=kiln-os/buildroot:this-tree`) | Kiln builds every printer from one external tree: the printer choice `BR2_KILN_PRINTER` picks the patch folders and what the packages build. A second tree splits what the packages need to know about the printer |
| `configs/creator5_defconfig`, a stand-alone option list | A second list drifts from the AD5X's, and this one already lacks much of `ad5x_defconfig` (Kiln's Rust programs, the kernels, the system package, BusyBox and NetworkManager settings). Here `board/creator5/defconfig.fragment` holds only the differences and `tools/make_defconfig.py` writes the defconfig from `ad5x_defconfig` with it |
| `BR2_GLOBAL_PATCH_DIR` = `board/creator5/patches` | Kiln's patches are per printer under `buildroot/patches/` (`shared`, then the printer's), the same folders as the kernel, U-Boot and MCU series ([../../buildroot/patches/README.md](../../buildroot/patches/README.md)) |
| Kernel through Buildroot's `linux` package, `board/creator5/linux/creator5.{config,dts}` placeholders | Kiln's 6.6 is built by `ad5x-kernel66` with `build.sh BOARD=creator5` (the SDK tree, `chainload.ko`); the device tree and fragment are real files in `kernel-ingenic66/` |
| `genimage.cfg`, a whole-disk image of the profile's partitions | Kiln never writes a whole disk: the first MiB holds the stock SPL, `usershare` holds the unit's own data (Wi-Fi, calibration), and updates write one slot. A whole-disk image is a risk without a use here |
| `post-image.sh` that makes that disk image | The Creator 5 makes no install file yet ([../../buildroot/board/creator5/README.md](../../buildroot/board/creator5/README.md)) |
| `rootfs-overlay/etc/kiln-device` | The image already says which printer it is: `VERSION_CODENAME` in `/etc/os-release` (from `BR2_KILN_PRINTER`), which HelixScreen reads |

## Suggestions for the kit

- **Optional hardware.** A way to mark a feature or an MCU as optional and say how it is found
  at run time, e.g. `[features.chamber_heater] optional = true, variants = ["pro"], detect =
  "..."`. Today it can only go in a free-text string, and every key outside the kit's list is a
  warning.
- **Model variants.** `[device]` has one `model`; a `variants` list (Creator 5, Creator 5 Pro)
  would say that one profile covers both.
- **Tool changers.** `mmu` has no value for a tool changer (four tools in docks); the profile
  uses a `toolchanger` key.
- **Rotation.** Say which way `display.rotation` counts: LVGL's (HelixScreen `display.rotate`)
  and fbcon's (`fbcon=rotate:N`) turn opposite ways; the Creator 5 needs 90 in HelixScreen and
  `rotate:3` on the console. A touch range (`0-479 x 0-799`) field would help too.
- **Stock and planned roles.** A partition's `role` mixes what stock does with what Kiln plans;
  a `stock_role` (or a status) would keep the two apart while a port is in progress.
- **A disk with unpartitioned space.** `size = "rest"` assumes the last partition fills the
  disk; on the Creator 5 51 GiB are left unpartitioned, so the profile gives the size.
- **The skeleton for a printer on the same SoC.** For an X2600 printer the useful skeleton is a
  defconfig fragment on top of `ad5x_defconfig` and a `BR2_KILN_PRINTER` entry, not a new tree.
  The generator could offer that mode.
- **The AD5X's own profile in kiln-os.** `profile/devices/ad5x.toml` could live as
  `buildroot/board/ad5x/device.toml` next to this one (not installed in the AD5X image until a
  release that changes it anyway, so that build stays the same).
