#!/bin/sh
# The AD5X's own steps, after board/common/post-build.sh ($1 = target dir;
# ad5x_defconfig names both, docs/printers.md).
# - Vendor files (bundle-stock.sh): none by default (the printer's own
#   copies in /data/ad5x/vendor are used); a private build
#   (BR2_AD5X_BUNDLE_VENDOR=y or AD5X_VENDOR_FREE=0) copies the stock driver
#   modules and board tools from the local firmware download.
# - HelixScreen's first settings (S70helixscreen copies them on a fresh
#   install): helixscreen-settings.json.
# - Its own start scripts (init.d/: its boot slots and flag, the
#   chainload, its boards, pins and recovery OS; docs/creator5/
#   start-scripts.md), next to the shared ones ad5x-system installs.
# - The recovery OS image this release goes with, when the build has one.
# The AD5X build's alone: no other printer's build runs this script.
set -e
TARGET=$1

# Vendor files: none, or bundled in a private build (shared with the recovery image)
. "$BR2_EXTERNAL_AD5X_PATH/board/ad5x/bundle-stock.sh"
bundle_stock "$TARGET"

for f in "$BR2_EXTERNAL_AD5X_PATH"/board/ad5x/init.d/S*; do
	install -D -m 0755 "$f" "$TARGET/etc/init.d/${f##*/}"
done

install -D -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/ad5x/helixscreen-settings.json" \
	"$TARGET/usr/share/ad5x/helixscreen-settings.json"

# The recovery OS this release goes with (docs/recovery-os.md, "Updates"):
# S99ad5x-update-recovery writes it into slot A when slot A holds another
# one. AD5X_RECOVERY_IMAGE (tools/autobuild.sh, tools/release.sh: the
# recovery image built just before this one); without it the image carries
# none and the printer keeps the recovery OS it has.
R=$TARGET/usr/share/ad5x/recovery
rm -rf "$R"
if [ -n "${AD5X_RECOVERY_IMAGE:-}" ]; then
	[ "$(head -c 4 "$AD5X_RECOVERY_IMAGE")" = hsqs ] ||
		{ echo "post-build: $AD5X_RECOVERY_IMAGE is not a squashfs image" >&2; exit 1; }
	mkdir -p "$R"
	cp "$AD5X_RECOVERY_IMAGE" "$R/rootfs.squashfs"
	sha256sum < "$R/rootfs.squashfs" | cut -d' ' -f1 > "$R/rootfs.sha256"
	# its content ID (board/ad5x-recovery/post-build.sh): what slot A is compared by
	cp "${AD5X_RECOVERY_IMAGE%/*}/rootfs.id" "$R/rootfs.id" ||
		{ echo "post-build: no rootfs.id next to $AD5X_RECOVERY_IMAGE" >&2; exit 1; }
	echo "post-build: recovery OS image included ($(wc -c < "$R/rootfs.squashfs") bytes)"
fi
