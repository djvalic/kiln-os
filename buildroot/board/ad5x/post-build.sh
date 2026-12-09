#!/bin/sh
# The AD5X's own steps, after board/common/post-build.sh ($1 = target dir;
# ad5x_defconfig names both, docs/printers.md).
# - Vendor files (bundle-stock.sh): none by default (the printer's own
#   copies in /data/ad5x/vendor are used); a private build
#   (BR2_AD5X_BUNDLE_VENDOR=y or AD5X_VENDOR_FREE=0) copies the stock driver
#   modules and board tools from the local firmware download.
# - Its Klipper files (klipper/ad5x; its modules are klipper.mk's):
#   the factory config included read-only by printer.cfg, the shipped
#   plugins, the speaker's sounds, the first-boot templates and macros.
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

K=$BR2_EXTERNAL_AD5X_PATH/../klipper/ad5x
S=$TARGET/usr/share/ad5x
# Defaults, included read-only by the printer's printer.cfg
for f in ad5x ifs generic-flashforge-ifs setup; do
	install -D -m 0644 "$K/$f.cfg" "$S/config/$f.cfg"
done
# Shipped plugins (docs/plugins.md), read-only; the printer's
# plugins.cfg says which are on
rm -rf "$S/plugins"
mkdir -p "$S/plugins"
cp -r "$K/plugins/." "$S/plugins/"
chmod -R u=rwX,go=rX "$S/plugins"
# The speaker's event sounds (ad5x_sound; tools/make_sounds.py)
rm -rf "$S/sounds"
mkdir -p "$S/sounds"
cp "$K"/sounds/*.mid "$S/sounds/"
# First-boot templates, copied to printer_data/config once
for f in printer unit local plugins; do
	install -D -m 0644 "$K/$f.cfg" "$S/defaults/$f.cfg"
done
# Templates of the printer's editable macros (macros/*.cfg in the
# config dir, docs/config-layout.md): ad5x-config-templates (S05)
# copies them and replaces them when they change
rm -rf "$S/defaults/macros"
mkdir -p "$S/defaults/macros"
install -m 0644 -t "$S/defaults/macros" "$K"/macros/*.cfg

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
