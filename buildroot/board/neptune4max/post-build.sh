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
set -e
TARGET=$1


install -D -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/device.toml" \
	"$TARGET/usr/share/kiln/device.toml"
mkdir -p "$TARGET/usr/lib/kiln/device"
: > "$TARGET/usr/lib/kiln/device/own-boot-layer"
: > "$TARGET/usr/lib/kiln/device/klipper-on"
: > "$TARGET/usr/lib/kiln/device/tjc-display"
PROBE=$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/probe-features
install -D -m 0755 "$PROBE/probe-features" \
	"$TARGET/usr/lib/kiln/device/probe-features"
install -D -m 0755 "$PROBE/S60neptune-features" \
	"$TARGET/etc/init.d/S60neptune-features"
install -D -m 0644 "$PROBE/63-kiln-camera-feature.rules" \
	"$TARGET/etc/udev/rules.d/63-kiln-camera-feature.rules"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/os-update" \
	"$TARGET/usr/lib/kiln/device/os-update"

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
