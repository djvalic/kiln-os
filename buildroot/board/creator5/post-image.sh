#!/bin/sh
# Runs after the root filesystem images are made ($BINARIES_DIR), in the
# Creator 5 build (creator5_defconfig).
#
# Work in progress. The build makes no USB test stick (usb-test.img and
# its flashforge_init.sh are the AD5X's: stock AD5X firmware runs them)
# and no stock kernel (the AD5X's). Updates for a Creator 5 with Kiln's
# recovery OS in slot A are made from rootfs.squashfs by tools/make_swu.sh
# (docs/creator5/recovery-os.md); the first install is
# docs/creator5/install.md.
# The AD5X build keeps board/ad5x/post-image.sh, unchanged.
set -e
REPO=$(cd "$BR2_EXTERNAL_AD5X_PATH/.." && pwd)

# configs/creator5_defconfig is generated: refuse a stale one
python3 "$REPO/tools/make_defconfig.py" --check creator5

# Left by an AD5X build in the same output directory, or by an older
# Creator 5 build that ran the AD5X's script
for f in usb-test.img usbboot.vfat flashforge_init.sh README.txt \
	xImage-stock xImage-stock-sdnand; do
	rm -f "$BINARIES_DIR/$f"
done

cat > "$BINARIES_DIR/IMAGES.txt" <<'TXT'
Kiln OS for the Flashforge Creator 5 / 5 Pro: WORK IN PROGRESS.
No update, install or USB test stick file in this build, on purpose.
Never give these files to an AD5X.

rootfs.squashfs        our root filesystem (LZO squashfs); tools/make_swu.sh
                       makes a Creator 5 update from it (a printer with
                       Kiln's recovery OS: docs/creator5/recovery-os.md)
rootfs.ext4            the same, ext4
rootfs.tar             the same tree, for inspection or qemu tests
bench/                 chainload_uboot.ko, a bench tool (ad5x-kernel66)
See buildroot/board/creator5/README.md.
TXT
