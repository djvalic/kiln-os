#!/bin/sh
# Runs after the root filesystem image is made ($BINARIES_DIR), in the
# Neptune 4 Max build (neptune4max_defconfig).
#
# Experimental: no update or install files for a printer are published
# (docs/devices.md, "Status"). This makes boot.scr from boot.cmd and a
# README; the eMMC image and the slot image come from
# board/neptune4max/build.sh once U-Boot and the recovery are built too
# (image/assemble.sh). Never give these files to an AD5X.
set -e
REPO=$(cd "$BR2_EXTERNAL_AD5X_PATH/.." && pwd)
BOARD=$BR2_EXTERNAL_AD5X_PATH/board/neptune4max

# configs/neptune4max_defconfig is generated: refuse a stale one
python3 "$REPO/tools/make_defconfig.py" --check neptune4max

"$HOST_DIR/bin/mkimage" -C none -A arm64 -T script -n "Kiln OS boot" \
	-d "$BOARD/boot.cmd" "$BINARIES_DIR/boot.scr" >/dev/null

cat > "$BINARIES_DIR/IMAGES.txt" <<'TXT'
Kiln OS for the Elegoo Neptune 4 Max: EXPERIMENTAL. Never give these
files to an AD5X or a Creator 5.

rootfs.squashfs   the system (zstd squashfs with /boot/Image and the
                  device tree), for slot A or B (p3/p4); the same file as
                  neptune4max-system.squashfs from build.sh
rootfs.tar        the same tree, for inspection
Image, *.dtb      the kernel and device tree (also inside the root)
boot.scr          U-Boot's A/B boot script (from boot.cmd), for p1
mcu-firmware/     the Klipper MCU firmware this image is built with
The eMMC image, U-Boot and the recovery: buildroot/board/neptune4max/build.sh.
See docs/neptune4max/.
TXT
