#!/bin/sh
# Creator 5 recovery image, after board/ad5x-recovery/post-build.sh
# ($1 = target dir; creator5_recovery_defconfig names both):
# - /etc/hwrevision "creator5 1.0": SWUpdate's hardware check and the
#   update packages' device check (lib/kiln-package.sh) take the Creator
#   5's packages only
# - os-release's VERSION_CODENAME, as the main image's (lib/printer.sh)
# - the 6.6 kernel's build isn't reproducible, so the content ID leaves
#   out xImage and chainload.ko and counts what they are built from
#   instead: /usr/lib/ad5x/kernel66/source-id, a sha256 over every file
#   in kernel-ingenic66/ and the SDK pin (buildroot/PINS)
# - then the content ID again (board/ad5x-recovery/content-id.sh)
set -e
TARGET=$1
EXT=$BR2_EXTERNAL_AD5X_PATH
REPO=$(cd "$EXT/.." && pwd)

echo "creator5 1.0" > "$TARGET/etc/hwrevision"
sed -i '/^VERSION_CODENAME=/d' "$TARGET/usr/lib/os-release"
echo 'VERSION_CODENAME="Creator5"' >> "$TARGET/usr/lib/os-release"

K=$TARGET/usr/lib/ad5x/kernel66
[ -f "$K/xImage" ] && [ -f "$K/chainload.ko" ] ||
	{ echo "post-build: no 6.6 kernel in $K (BR2_PACKAGE_AD5X_KERNEL66)" >&2; exit 1; }
(
	sed -n 's/^INGENIC_SDK_COMMIT=/sdk /p' "$REPO/buildroot/PINS"
	cd "$REPO" && find kernel-ingenic66 -type f | LC_ALL=C sort | while IFS= read -r f; do
		printf '%s %s\n' "$f" "$(sha256sum < "$f" | cut -d' ' -f1)"
	done
) | sha256sum | cut -c1-16 > "$K/source-id"
echo "post-build: 6.6 kernel source ID $(cat "$K/source-id")"

. "$EXT/board/ad5x-recovery/content-id.sh"
recovery_content_id "$TARGET" ./usr/lib/ad5x/kernel66/xImage ./usr/lib/ad5x/kernel66/chainload.ko
