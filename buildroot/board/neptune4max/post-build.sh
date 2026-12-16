#!/bin/sh
# Runs after board/common/post-build.sh in the Neptune 4 Max build ($1 =
# target dir; neptune4max_defconfig names both).
# - Kiln's overlay (board/common/rootfs-overlay: nginx's site, NetworkManager,
#   the udev rules, rcS, dropbear, chrony, sudo's defaults) comes before this
#   board's own in BR2_ROOTFS_OVERLAY, so this board's files (its sudoers,
#   etc/default) win.
# - The device profile as /usr/share/kiln/device.toml (as the Creator 5's).
# - /usr/lib/kiln/device/own-boot-layer: this printer's preinit
#   (neptune4max-system) mounts /data and runs the hardware watchdog, so
#   the X2600's memory and watchdog start scripts (S04ad5x-memory,
#   S05ad5x-watchdog) leave both alone (docs/devices.md, "Boot layer").
# - /usr/lib/kiln/device/klipper-on: Klipper starts without
#   /data/ad5x/klipper.enable (the boards run Klipper firmware from the
#   factory; S61klipper).
# - /usr/lib/kiln/device/tjc-display: the TJC serial touch screen on ttyS1
#   runs display_connector (S71neptune-display, package display-connector).
# - /usr/lib/kiln/device/board-notes: Moonraker's kiln_os shows what this
#   printer's boot check found (/usr/libexec/neptune/board-notes: another
#   mainboard firmware than Kiln's, a toolhead board the image isn't for)
#   as announcements (docs/neptune4max/install.md).
# - The "runtime" features (device.toml: camera, a USB camera is an add-on
#   here): /usr/lib/kiln/device/probe-features writes
#   /run/kiln/device-features.json, run by S60neptune-features at every
#   start and by udev when a camera comes or goes (docs/devices.md,
#   "Features found at start").
# - /usr/lib/kiln/device/os-update: this printer's installer for Kiln OS
#   updates, which the root agent's device mode runs (device.toml [kiln]
#   root_agent and [updates] package; docs/devices.md "Root agent",
#   docs/neptune4max/updates.md). Its marker root-agent comes from
#   board/common/post-build.sh.
# - Wi-Fi firmware: of what linux-firmware's Broadcom option installs, only
#   the three files of the board's AP6212 module (BCM43430A1) stay, with
#   the licence text of the two binary ones next to them
#   (docs/neptune4max/hardware.md, "Wi-Fi firmware"). The kernel has the
#   same files in its image (linux/wifi.config) and reads them from
#   target/lib/firmware when it is built, so they must stay there.
# - /usr/lib/kiln/device/boot-recovery: this printer's "boot the recovery
#   once", which the device mode runs for Moonraker's boot_recovery; the
#   same as /usr/bin/neptune-boot-recovery for root.
# - /usr/share/kiln/recovery: the recovery this image was built with
#   (Image, uInitrd, neptune-release, dtb/ and their SHA256SUMS), which
#   S99neptune-recovery-update puts on the recovery partition when that
#   holds another one, so a Kiln OS update brings its recovery along
#   (docs/neptune4max/updates.md, "The recovery"). From the recovery
#   build's bundle, $N4M_RECOVERY/images/neptune-recovery
#   (board/neptune4max/build.sh builds the recovery first and sets
#   N4M_RECOVERY). With N4M_RECOVERY set and no bundle there the build
#   stops; without N4M_RECOVERY (Buildroot's make run by hand) the image
#   gets none, says so, and its recovery partition is never written.
set -e
TARGET=$1


install -D -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/device.toml" \
	"$TARGET/usr/share/kiln/device.toml"
mkdir -p "$TARGET/usr/lib/kiln/device"
: > "$TARGET/usr/lib/kiln/device/own-boot-layer"
: > "$TARGET/usr/lib/kiln/device/klipper-on"
: > "$TARGET/usr/lib/kiln/device/tjc-display"
: > "$TARGET/usr/lib/kiln/device/board-notes"
PROBE=$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/probe-features
install -D -m 0755 "$PROBE/probe-features" \
	"$TARGET/usr/lib/kiln/device/probe-features"
install -D -m 0755 "$PROBE/S60neptune-features" \
	"$TARGET/etc/init.d/S60neptune-features"
install -D -m 0644 "$PROBE/63-kiln-camera-feature.rules" \
	"$TARGET/etc/udev/rules.d/63-kiln-camera-feature.rules"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/os-update" \
	"$TARGET/usr/lib/kiln/device/os-update"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/boot-recovery" \
	"$TARGET/usr/lib/kiln/device/boot-recovery"
ln -sf ../lib/kiln/device/boot-recovery "$TARGET/usr/bin/neptune-boot-recovery"

# The recovery this image carries
CARRY=$TARGET/usr/share/kiln/recovery
rm -rf "$CARRY"
if [ -n "${N4M_RECOVERY:-}" ]; then
	REC=$N4M_RECOVERY/images/neptune-recovery
	for f in Image uInitrd neptune-release dtb/n4plus-n4max-v1.1-2.0.dtb; do
		[ -s "$REC/$f" ] ||
			{ echo "post-build: no $REC/$f (build the recovery first: build.sh recovery system)" >&2; exit 1; }
	done
	mkdir -p "$CARRY/dtb"
	install -m 0644 "$REC/Image" "$REC/uInitrd" "$REC/neptune-release" "$CARRY/"
	install -m 0644 "$REC"/dtb/*.dtb "$CARRY/dtb/"
	(cd "$CARRY" && sha256sum Image uInitrd neptune-release dtb/*.dtb > SHA256SUMS)
	echo "post-build: carries the recovery $(sed -n 's/^VERSION=//p' "$CARRY/neptune-release") ($(du -sk "$CARRY" | cut -f1) KiB)"
else
	echo "post-build: N4M_RECOVERY not set: this image carries no recovery (board/neptune4max/build.sh sets it)"
fi

# Wi-Fi firmware: the AP6212's three files only, and Cypress's licence
FW=$TARGET/lib/firmware
for f in brcm/brcmfmac43430-sdio.bin brcm/brcmfmac43430-sdio.AP6212.txt \
	brcm/brcmfmac43430-sdio.clm_blob; do
	[ -s "$FW/$f" ] || { echo "post-build: no /lib/firmware/$f" >&2; exit 1; }
done
find "$FW/brcm" "$FW/cypress" \( -type f -o -type l \) \
	! -name brcmfmac43430-sdio.bin ! -name brcmfmac43430-sdio.clm_blob \
	! -name brcmfmac43430-sdio.AP6212.txt ! -name 'cyfmac43430-sdio.*' \
	! -name LICENCE.cypress -delete
LF=$(ls -d "$BUILD_DIR"/linux-firmware-* | head -n 1)
install -m 0644 "$LF/LICENCE.cypress" "$FW/cypress/LICENCE.cypress"

# Mount points of the read-only root (the preinit mounts /data and binds
# /data/root on /root); no modules in this kernel, an empty folder keeps
# udev's and mdev's modprobe quiet (from Neptune OS's post-build.sh)
mkdir -p "$TARGET/data" "$TARGET/run" "$TARGET/lib/modules"
[ -L "$TARGET/root" ] && rm -f "$TARGET/root"
mkdir -p "$TARGET/root"

# The kernel and the device tree are in /boot of this squashfs: U-Boot loads
# them from the slot (board/neptune4max/boot.cmd)
for f in Image n4plus-n4max-v1.1-2.0.dtb; do
	[ -f "$TARGET/boot/$f" ] ||
		{ echo "post-build: no /boot/$f in the root" >&2; exit 1; }
done
