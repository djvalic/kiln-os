# Creator 5 / 5 Pro image: work in progress

`configs/creator5_defconfig` builds Kiln OS for the Flashforge Creator 5
and Creator 5 Pro. What is the Creator 5's own so far:

| Part | Where |
|---|---|
| Printer choice | `BR2_KILN_PRINTER_CREATOR5`: HelixScreen with `HELIX_KILN_CREATOR5`, the Creator 5's pictures |
| Patches | `patches/shared`, then `patches/creator5` (empty: the port starts from the shared patches) |
| 6.6 kernel | `kernel-ingenic66` `BOARD=creator5pro`: `creator5pro.dts`, `creator5pro.config`, the 480x800 KX070 panel |
| Bring-up | `kernel-ingenic66/creator5pro/`, `docs/creator5pro/bring-up.md` |

Still the AD5X's, to be replaced before an image is installed on a
Creator 5:

- the root overlay, users and start scripts (`board/ad5x/`, the
  `ad5x-system` package): the AD5X's boot slots, MCU start and flashing,
  IFS, eboard. The bring-up stubs the ones that would write the eMMC or
  drive the AD5X's MCU pins (`kernel-ingenic66/creator5pro/kiln-pre-init.sh`);
- the Klipper config (`klipper/*.cfg`): the Creator 5's boards need the
  OpenCreator / Kalico firmware patches first (`docs/borrowed.md`);
- the device tree's MCU and RS-485 ports, off for the bring-up
  (`kernel-ingenic66/creator5pro.dts`);
- the boot loader: the Creator 5 starts Kiln's kernel from its stock one
  with chainload, as the AD5X first did; Kiln's U-Boot is the AD5X's only
  (`u-boot/patches/ad5x`).
