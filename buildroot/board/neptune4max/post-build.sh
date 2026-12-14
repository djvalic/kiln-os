#!/bin/sh
# Runs after board/common/post-build.sh in the Neptune 4 Max build ($1 =
# target dir; neptune4max_defconfig names both).
# - The parts of the AD5X's root overlay every Kiln printer's shared start
#   scripts need (nginx's site for S61ad5x-web/S63nginx/S64ad5x-camera,
#   NetworkManager's settings for S40ad5x-network, the udev rules that give
#   klipper the serial ports, rcS, dropbear, chrony, sudo's defaults are
#   this board's own), copied from board/ad5x/rootfs-overlay by name, so
#   the two can't drift. The rest of that overlay is the AD5X's (its logo,
#   touch screen and macro groups, root's .ssh link) and stays out. This
#   board's own overlay (board/neptune4max/rootfs-overlay) is applied
#   before this script and wins: nothing below overwrites its files.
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
AD5X=$BR2_EXTERNAL_AD5X_PATH/board/ad5x/rootfs-overlay
OWN=$BR2_EXTERNAL_AD5X_PATH/board/neptune4max/rootfs-overlay

for f in \
	etc/NetworkManager/NetworkManager.conf \
	etc/default/NetworkManager \
	etc/default/chronyd \
	etc/chrony.conf \
	etc/init.d/rcS \
	etc/init.d/S10udevd \
	etc/init.d/S50dropbear \
	etc/network/interfaces \
	etc/nginx/nginx.conf \
	etc/nginx/moonraker_proxy.conf \
	etc/nginx/webcam_proxy.conf \
	etc/sysctl.d/10-kiln.conf \
	etc/udev/rules.d/60-persistent-v4l.rules \
	etc/udev/rules.d/61-kiln-serial.rules \
	etc/udev/rules.d/62-kiln-smartcard.rules \
	etc/udev/rules.d/80-net-name-slot.rules \
	usr/share/ad5x/webui-reset/sw.js; do
	[ -e "$OWN/$f" ] && continue
	mode=0644
	[ -x "$AD5X/$f" ] && mode=0755
	install -D -m $mode "$AD5X/$f" "$TARGET/$f"
done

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
