#!/bin/sh
# Kiln's recovery image, every printer's, after the target tree is
# assembled ($1 = target dir; docs/layers.md). A printer's own post-build
# may follow (board/creator5-recovery/post-build.sh).
# - Vendor files as the main image (board/flashforge-x2600/bundle-stock.sh): none by
#   default, bundled only in a private build.
# - rcS (boot trace), S10udevd, its network-name rule, its v4l rule (no
#   v4l_id on the H.264 decoder) and its serial-port rule (group dialout,
#   as the main OS) from Kiln's main overlay (board/common/rootfs-overlay).
# - Release marks: /etc/ad5x-release ("Kiln OS recovery <version> (<date>)"),
#   /etc/ad5x-recovery
#   (tells it from the main OS), /etc/hwrevision for SWUpdate's hardware
#   check ("<board> <hw_revision>" from the printer's device.toml,
#   [updates]: "ad5x 1.0" on the AD5X).
# - SWUpdate's public key /etc/swupdate/public.pem (docs/recovery-os.md):
#   AD5X_SWU_PUBKEY (a PEM public key), else ~/.config/ad5x/swupdate-public.pem,
#   else derived from the private key AD5X_SWU_KEY or
#   ~/.config/ad5x/swupdate-private.pem. Without one the image has no key and
#   SWUpdate doesn't start. Private keys never go into the image or the repo.
# - Buildroot's S80swupdate and its progress client (which would reboot on
#   its own) are replaced by S70swupdate.
set -e
TARGET=$1

# Root's password in the image: the default "root" instead of an empty one
# (lib/rootpw.sh, docs/install.md "SSH login and the root password")
. "$BR2_EXTERNAL_AD5X_PATH/board/common/root-default.sh"
root_default_shadow "$TARGET"
EXT=$BR2_EXTERNAL_AD5X_PATH

. "$EXT/board/flashforge-x2600/bundle-stock.sh"
bundle_stock "$TARGET"

MAIN=$EXT/board/common/rootfs-overlay
install -D -m 0755 "$MAIN/etc/init.d/rcS" "$TARGET/etc/init.d/rcS"
install -D -m 0755 "$MAIN/etc/init.d/S10udevd" "$TARGET/etc/init.d/S10udevd"
install -D -m 0644 "$MAIN/etc/udev/rules.d/80-net-name-slot.rules" \
	"$TARGET/etc/udev/rules.d/80-net-name-slot.rules"
install -D -m 0644 "$MAIN/etc/udev/rules.d/60-persistent-v4l.rules" \
	"$TARGET/etc/udev/rules.d/60-persistent-v4l.rules"
install -D -m 0644 "$MAIN/etc/udev/rules.d/61-kiln-serial.rules" \
	"$TARGET/etc/udev/rules.d/61-kiln-serial.rules"
install -D -m 0644 "$MAIN/etc/network/interfaces" "$TARGET/etc/network/interfaces"

# The release it was built for (AD5X_VERSION, else git as the main image's
# post-build.sh) and the real build date: BR2_REPRODUCIBLE's date wrapper
# returns SOURCE_DATE_EPOCH (Buildroot's own date) unless that is empty.
# Neither counts in the content ID below.
RVER=${AD5X_VERSION:-$(git -C "$EXT/.." describe --tags --match 'v[0-9]*' 2>/dev/null || echo dev)}
echo "Kiln OS recovery $RVER ($(SOURCE_DATE_EPOCH= date -u +%Y-%m-%d))" > "$TARGET/etc/ad5x-release"
echo "Kiln OS recovery (slot A); see docs/recovery-os.md" > "$TARGET/etc/ad5x-recovery"
KILN_PRINTER=$(sed -n 's/^BR2_KILN_PRINTER="\(.*\)"$/\1/p' "${BR2_CONFIG:?}")
DEVICE_TOML=$EXT/board/${KILN_PRINTER:?no BR2_KILN_PRINTER}/device.toml
dget() { "$HOST_DIR/bin/python3" "$EXT/board/common/kiln_device.py" get "$DEVICE_TOML" "$1"; }
echo "$(dget board) $(dget hw_revision)" > "$TARGET/etc/hwrevision"

mkdir -p "$TARGET/etc/swupdate"
rm -f "$TARGET/etc/swupdate/public.pem"
if [ "${AD5X_SWU_SIGNED:-}" = 1 ]; then
	pub=${AD5X_SWU_PUBKEY:-$HOME/.config/ad5x/swupdate-public.pem}
	priv=${AD5X_SWU_KEY:-$HOME/.config/ad5x/swupdate-private.pem}
	if [ -f "$pub" ]; then
		install -m 0644 "$pub" "$TARGET/etc/swupdate/public.pem"
		echo "post-build: SWUpdate public key from $pub"
	elif [ -f "$priv" ]; then
		openssl rsa -in "$priv" -pubout -out "$TARGET/etc/swupdate/public.pem" 2>/dev/null
		echo "post-build: SWUpdate public key derived from $priv"
	else
		echo "post-build: WARNING no SWUpdate key (AD5X_SWU_PUBKEY), image can't take updates"
	fi
else
	echo "post-build: open update mode (no SWUpdate key; unsigned .swu with sha256 checks)"
fi
if [ -f "$TARGET/etc/swupdate/public.pem" ]; then
	grep -q 'PRIVATE KEY' "$TARGET/etc/swupdate/public.pem" &&
		{ echo "post-build: ERROR $pub is a private key"; exit 1; }
	openssl pkey -pubin -in "$TARGET/etc/swupdate/public.pem" -noout ||
		{ echo "post-build: ERROR not a PEM public key"; exit 1; }
fi

rm -f "$TARGET/etc/init.d/S80swupdate" \
	"$TARGET/usr/lib/swupdate/conf.d/90-start-progress"

# Content ID (docs/recovery-os.md, "Updates"): sha256 over every path, mode
# and content in the tree, except the marks that carry the build date. The
# main OS rewrites slot A only when its recovery OS has another ID, not at
# every update (BR2_REPRODUCIBLE keeps unchanged binaries byte-identical).
# content-id.sh: the Creator 5's post-build computes it again.
. "$EXT/board/common/recovery/content-id.sh"
recovery_content_id "$TARGET"
