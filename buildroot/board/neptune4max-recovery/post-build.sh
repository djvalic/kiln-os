#!/bin/sh
# Kiln OS, Neptune 4 Max recovery (from the owner's Neptune OS,
# board/neptune-recovery/post-build.sh).
# Neptune recovery post-build: the release file. No SSH key is built in:
# keys come from neptune/authorized_keys on the FAT boot partition.
#   $1 = TARGET_DIR
# The version is Kiln OS's (git describe, as board/common/post-build.sh)
set -eu
TARGET=$1
REPO=$(cd "$BR2_EXTERNAL_AD5X_PATH/.." && pwd)

install -d -m 0700 "$TARGET/root/.ssh"
rm -f "$TARGET/root/.ssh/authorized_keys"

ver=${AD5X_VERSION:-}
if [ -z "$ver" ]; then
	ver=$(git -C "$REPO" describe --tags --long --match 'v[0-9]*' 2>/dev/null ||
		echo "v0.0.0-0-g$(git -C "$REPO" rev-parse --short=7 HEAD 2>/dev/null || echo unknown)")
	ver=$(echo "$ver" | sed 's/^\(.*\)-\([0-9]*\)-g\([0-9a-f]*\)$/\1+\2.g\3/')
fi
# Date of the source commit (reproducible; not the wall-clock build time)
date=$(git -C "$REPO" log -1 --format=%cI 2>/dev/null || echo unknown)
br=$(sed -n 's/^BUILDROOT_VERSION=//p' "$REPO/buildroot/PINS")
kver=$(sed -n 's/^BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="\(.*\)"/\1/p' "$BR2_CONFIG")
cat > "$TARGET/etc/neptune-release" <<EOF
NAME=Kiln OS recovery (Neptune 4 Max)
VERSION=$ver
SOURCE_DATE=$date
BUILDROOT=$br
KERNEL=$kver
EOF
echo "post-build: recovery $ver, kernel $kver"

# Buildroot's network script would only bring up lo (BR2_SYSTEM_DHCP empty);
# S41neptune-net does the rest. Make sure no getty line survived for ttyS0.
sed -i '/GENERIC_SERIAL/d' "$TARGET/etc/inittab"

# No modules in this initramfs; an empty dir keeps mdev's modprobe quiet.
mkdir -p "$TARGET/lib/modules"
