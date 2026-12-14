#!/bin/sh
# Print the sw-description for an AD5X main-OS update (shared by
# tools/make_swu.sh on the laptop and ad5x-zip-to-swu on the recovery OS).
#
# usage: [KILN_DEVICE=ID] [KILN_HW_REVISION=REV] mk-sw-description.sh VERSION ROOTFS SCRIPT [KERNEL]
#   ROOTFS  rootfs.squashfs, SCRIPT ad5x-slot-b.sh, KERNEL kernel.uimage
# Every artifact gets its sha256; the script's data carries the sizes and
# sha256s it verifies after writing (docs/recovery-os.md).
# The device it is for (docs/devices.md, "Updates go only to the right
# printer"), default ad5x, revision 1.0: everything SWUpdate installs is in
# a section named for the board, which SWUpdate matches against the first
# word of /etc/hwrevision ("ad5x 1.0" in the AD5X's recovery OS, since the
# first one), so another board's recovery finds no hardware-compatibility
# and refuses it; kiln_device names it for Kiln's own check
# (lib/kiln-package.sh). The recovery OS runs this too (ad5x-zip-to-swu):
# a change needs a test boot of the recovery OS.
set -e
VERSION=$1 ROOTFS=$2 SCRIPT=$3 KERNEL=$4
DEVICE=${KILN_DEVICE:-ad5x} HWREV=${KILN_HW_REVISION:-1.0}
case $DEVICE in
'' | [!a-z]* | *[!a-z0-9]*) echo "mk-sw-description: bad device id '$DEVICE'" >&2; exit 1 ;;
esac
case $HWREV in
'' | *[!0-9.]*) echo "mk-sw-description: bad hardware revision '$HWREV'" >&2; exit 1 ;;
esac
# A missing or unreadable file is refused: the pipelines below would give
# an empty size and sha256 with exit status 0
for f in "$ROOTFS" "$SCRIPT" ${KERNEL:+"$KERNEL"}; do
	[ -f "$f" ] && [ -r "$f" ] || { echo "mk-sw-description: no file '$f'" >&2; exit 1; }
done
sha() { sha256sum "$1" | cut -d' ' -f1; }
size() { wc -c < "$1" | tr -d ' '; }
RSIZE=$(size "$ROOTFS") RSHA=$(sha "$ROOTFS") SSHA=$(sha "$SCRIPT")
DATA="rootfs_size=$RSIZE rootfs_sha256=$RSHA"
KIMG=
if [ -n "$KERNEL" ]; then
	KSIZE=$(size "$KERNEL") KSHA=$(sha "$KERNEL")
	DATA="$DATA kernel_size=$KSIZE kernel_sha256=$KSHA"
	KIMG="			{
				filename = \"kernel.uimage\";
				device = \"/dev/disk/by-partlabel/kernel2\";
				type = \"raw\";
				sha256 = \"$KSHA\";
			},"
fi
cat <<DESC
software =
{
	version = "$VERSION";
	description = "Kiln OS (main system) for slot B";
	kiln_device = "$DEVICE";

	$DEVICE = {
		hardware-compatibility: [ "$HWREV" ];

		images: (
$KIMG
			{
				filename = "rootfs.squashfs";
				device = "/dev/disk/by-partlabel/rootfs2";
				type = "raw";
				sha256 = "$RSHA";
			}
		);

		scripts: (
			{
				filename = "ad5x-slot-b.sh";
				type = "shellscript";
				data = "$DATA";
				sha256 = "$SSHA";
			}
		);
	};
}
DESC
