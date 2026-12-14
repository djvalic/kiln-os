# Creator 5 / 5 Pro image: work in progress

`configs/creator5_defconfig` builds Kiln OS for the Flashforge Creator 5
and Creator 5 Pro. What is the Creator 5's own so far:

| Part | Where |
|---|---|
| Defconfig | `defconfig.fragment`: only what differs from `ad5x_defconfig`. `tools/make_defconfig.py` writes `configs/creator5_defconfig` from the two (see below) |
| Device profile | `device.toml`, in kiln-port-kit's format (`docs/creator5/port-kit.md`); `post-build.sh` installs it as `/usr/share/kiln/device.toml` |
| Images | `post-image.sh`: the root images only (`rootfs.squashfs`, `.ext4`, `.tar`), no update, install or USB test stick files |
| Printer choice | `BR2_KILN_PRINTER_CREATOR5`: HelixScreen with `HELIX_KILN_CREATOR5`, the Creator 5's pictures |
| Patches | `patches/shared`, then `patches/creator5` (HelixScreen: the setup wizard, the recovery rows, presets, model, home layout; `docs/creator5/screen.md`) |
| HelixScreen's first settings | `helixscreen-settings.json` here, put in place of the AD5X's `/usr/share/ad5x/helixscreen-settings.json` by `board/creator5/post-build.sh`: HelixScreen's `creator5` preset, the type FlashForge Creator 5 (its picture and name), the panel turned 90 degrees, no touch range. On a 5 Pro the type follows `kiln-model` at the first start (patch 0122), and its picture, name and preset with it |
| 6.6 kernel | `kernel-ingenic66` `BOARD=creator5`: `creator5.dts`, `creator5.config`, the 480x800 KX070 panel |
| Model detection | `kiln-model/`: `kiln-model` and `S05kiln-model`, installed by `post-build.sh`; the Creator 5 or the 5 Pro and its extras at every start (`docs/creator5/model-detection.md`) |
| Main board reset | `mainboard-reset/`: `kiln-mainboard-reset` and `S59kiln-mainboard-reset`, installed by `post-build.sh`; NRST pulsed with BOOT0 low at every start, by Klipper's guard and by hand (`docs/creator5/mainboard-firmware.md`, "Stage S"; not yet verified on hardware) |
| Small boards' waker | `kiln-boards-wake/`: `kiln-boards-wake` and `S60kiln-boards-wake`, installed by `post-build.sh`; the heater, toolhead and level boards started from Flashforge's boot stage before Klipper (`docs/creator5/klipper.md`) |
| Small boards' flasher | `boards-flash/`: `kiln-boards-flash`, installed by `post-build.sh`, by hand only; detects the boot stage, writes Kiln's or stock's images with `ad5x-flash-iap --printer creator5` and checks them with `kiln-boards-wake` (`docs/creator5/board-firmware.md` section 5; tested on fake boards only) |
| Bring-up | `kernel-ingenic66/creator5/`, `docs/creator5/bring-up.md` |

Not done yet for a Creator 5 with Kiln OS installed:

- the root overlay and users are the AD5X's, and so are the shared start scripts
  (`ad5x-system`); the AD5X-only ones (boot slots, MCU start and flashing, IFS,
  eboard) are skipped on the Creator 5 by `lib/printer.sh`
  (`docs/creator5/start-scripts.md`). The bring-up stick still stubs a few for older
  images (`kernel-ingenic66/creator5/kiln-pre-init.sh`);
- Kiln's Klipper is off until the owner turns it on (`klipper.enable`): the config in
  `klipper/creator5/` (`docs/creator5/klipper.md`) is installed read-only in
  `/usr/share/kiln/klipper/creator5/` with its modules in Klipper's `extras`, but the
  main board runs the stock firmware, so no heater is configured on it and no motor
  moves until Kiln's own firmware (`docs/creator5/mainboard-firmware.md`);
- the device tree's MCU and RS-485 ports are on only in the `MCU=1` kernel build
  (`kernel-ingenic66/creator5-mcu.dtsi`);
- installing: the Creator 5 starts Kiln's kernel from its stock one with chainload, from a
  USB stick; the eMMC install is a design (`docs/creator5/install.md`), and Kiln's U-Boot
  is the AD5X's only (`u-boot/patches`).

## The defconfig

`configs/creator5_defconfig` is generated: `configs/ad5x_defconfig` with
`defconfig.fragment` on top, as plain text (the AD5X's order and comments
stay, so a diff of the two defconfigs shows exactly the fragment). It has
the AD5X's platform, `x2600` (`device.toml` `[soc] platform`,
`docs/devices.md` "Platforms"). `ad5x_defconfig` is itself generated (the
X2600 platform, the common base and `board/ad5x/defconfig.fragment`); a
change to any of those reaches the Creator 5 when the files are generated
again:

```
tools/make_defconfig.py            # writes configs/creator5_defconfig
tools/make_defconfig.py --check    # exit 1 when it is stale
```

`post-image.sh` runs the check, so a Creator 5 build from a stale
defconfig fails. Buildroot needs the file itself in `configs/` for
`make creator5_defconfig`; merging at build time (`merge_config.sh` after
`make ad5x_defconfig`) would work too, but every build command, the
builder and the docs would need the extra step.

## Images

`post-image.sh` replaces the AD5X's (`board/ad5x/post-image.sh`, which the
AD5X build keeps, unchanged). It makes no `usb-test.img` (the AD5X's
stock firmware runs its `flashforge_init.sh`) and no stock kernel (the
AD5X's). The first install is `c5-install.sh` into slot B
(`docs/creator5/install.md`); after that `tools/make_swu.sh` makes
updates from `rootfs.squashfs` (device `creator5` from
`/etc/kiln/device.json`), which the Creator 5's recovery OS in slot A
installs (`docs/creator5/recovery-os.md`). Built with
`AD5X_RECOVERY_IMAGE` pointing at the Creator 5's recovery
(`output-creator5-recovery/images/rootfs.squashfs`), the image carries
it and `S99ad5x-update-recovery` keeps slot A current; the build
refuses another printer's recovery image.
