#!/bin/sh
# Runs after board/common/post-build.sh in the Creator 5 build ($1 = target
# dir; creator5_defconfig names both).
# - The device profile (device.toml, kiln-port-kit's format) goes into the
#   image as /usr/share/kiln/device.toml, where the kit's board skeleton
#   puts it: what the printer is and which hardware is optional (the
#   Creator 5 Pro's extras), for run-time checks and kiln-checks.
# - HelixScreen's first settings (S70helixscreen copies them on a fresh
#   install): the overlay has the AD5X's, replaced by the Creator 5's
#   (helixscreen-settings.json: creator5 preset and picture, the panel
#   turned 90 degrees, no AD5X touch range).
# - Model detection (kiln-model/, docs/creator5/model-detection.md):
#   S05kiln-model finds at every start whether this is the Creator 5 or
#   the 5 Pro and which extras it has, from files only; probe-features
#   turns the extras into the device's "runtime" features for kiln_os
#   (/run/kiln/device-features.json, docs/devices.md).
# - The main board's reset (mainboard-reset/, docs/creator5/
#   mainboard-firmware.md "Stage S"): kiln-mainboard-reset pulses the
#   GD32's NRST with BOOT0 low; S59kiln-mainboard-reset does it once at
#   every start, before Klipper. The stock main-board firmware has no
#   watchdog.
# - The small boards' waker (kiln-boards-wake/, docs/creator5/klipper.md):
#   S60kiln-boards-wake starts the heater, toolhead and level boards from
#   Flashforge's boot stage before S61klipper, when Klipper is on.
# The Creator 5 build's alone: the AD5X build never runs this script.
set -e
install -D -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/device.toml" \
	"$1/usr/share/kiln/device.toml"
install -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/helixscreen-settings.json" \
	"$1/usr/share/ad5x/helixscreen-settings.json"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/kiln-model/kiln-model" \
	"$1/usr/bin/kiln-model"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/kiln-model/S05kiln-model" \
	"$1/etc/init.d/S05kiln-model"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/probe-features/probe-features" \
	"$1/usr/lib/kiln/device/probe-features"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/mainboard-reset/kiln-mainboard-reset" \
	"$1/usr/bin/kiln-mainboard-reset"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/mainboard-reset/S59kiln-mainboard-reset" \
	"$1/etc/init.d/S59kiln-mainboard-reset"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/kiln-boards-wake/kiln-boards-wake" \
	"$1/usr/bin/kiln-boards-wake"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/kiln-boards-wake/S60kiln-boards-wake" \
	"$1/etc/init.d/S60kiln-boards-wake"
