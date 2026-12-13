#!/bin/sh
# Kiln OS, Neptune 4 Max recovery (from the owner's Neptune OS,
# board/neptune-recovery/post-image.sh, without the old boot-recovery.scr:
# board/neptune4max/boot.cmd boots the recovery itself).
# Neptune recovery post-image: collect the recovery bundle into
# images/neptune-recovery/: kernel, DTBs, uInitrd, boot script. The same
# files go into the eMMC image's recovery partition (p2) and, for a network
# rescue, into a TFTP directory.
#   $1 = BINARIES_DIR
set -eu
IMG=$1
OUT=$IMG/neptune-recovery
MKIMAGE=$HOST_DIR/bin/mkimage
rm -rf "$OUT"
mkdir -p "$OUT/dtb"

cp "$IMG/rootfs.cpio.uboot" "$OUT/uInitrd"
cp "$IMG/rootfs.cpio.zst" "$OUT/initramfs.cpio.zst"
cp "$IMG/Image" "$OUT/Image"
cp "$IMG"/*.dtb "$OUT/dtb/"
# board.dtb: the default board (Plus/Max V2.0), for scripts that load one file
cp "$OUT/dtb/n4plus-n4max-v1.1-2.0.dtb" "$OUT/board.dtb"
cp "$TARGET_DIR/etc/neptune-release" "$OUT/neptune-release"
"$MKIMAGE" -l "$OUT/uInitrd"
(cd "$OUT" && find . -type f ! -name SHA256SUMS | sort | xargs sha256sum > SHA256SUMS)
echo "post-image: bundle in $OUT"
ls -lR "$OUT"
