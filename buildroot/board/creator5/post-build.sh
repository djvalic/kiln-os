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
# - The Creator 5's own /data steps (data-setup/S05kiln-data, after the
#   shared S05ad5x-data): its first-boot config and stock's calibration.
# - The main board's reset (mainboard-reset/, docs/creator5/
#   mainboard-firmware.md "Stage S"): kiln-mainboard-reset pulses the
#   GD32's NRST with BOOT0 low; S59kiln-mainboard-reset does it once at
#   every start, before Klipper. The stock main-board firmware has no
#   watchdog.
# - The main board's flasher (tools/flash_gd32.py, docs/creator5/
#   mainboard-firmware.md "The flasher"): kiln-flash-gd32, by hand only,
#   through the GD32's ROM boot loader; the one tool that drives BOOT0
#   high, under the main board's lock. Its shared part, mainboard_isp.py,
#   comes with the ad5x-system package (/usr/lib/ad5x).
# - The small boards' waker (kiln-boards-wake/, docs/creator5/klipper.md):
#   S60kiln-boards-wake starts the heater, toolhead and level boards from
#   Flashforge's boot stage before S61klipper, when Klipper is on.
# - The small boards' flasher (boards-flash/, docs/creator5/
#   board-firmware.md section 5): kiln-boards-flash, by hand only, with
#   ad5x-flash-iap (the ad5x-system package's). Its firmware bundle,
#   /usr/share/kiln/mcu/creator5, once klipper/mcu-dicts/FLASHED_CREATOR5
#   names a build in klipper/mcu-firmware/creator5/ (none yet: the boards'
#   firmware isn't flashed on a printer so far); checked against its
#   SHA256SUMS here.
# - The Creator 5's Klipper config (klipper/creator5/*.cfg, a draft):
#   read-only in /usr/share/kiln/klipper/creator5, where printer.cfg,
#   kiln-model's enclosure include and S60kiln-boards-wake's probe include
#   find it. Its modules (extras/*.py) go into klippy/extras with
#   klipper.mk's per-printer step, not here.
# - First-boot files for the Creator 5's printer_data/config
#   (S05kiln-data copies each one that is missing, never replaces it):
#   /usr/share/kiln/defaults/creator5, its printer.cfg, unit.cfg (the
#   default without stock's calibration) and the image's moonraker.conf.
#   Kiln's Klipper stays off all the same (no klipper.enable). The AD5X's /usr/share/ad5x/defaults stay in the image
#   untouched; S05ad5x-data's AD5X steps are gated off on the Creator 5.
# - The speaker (sound/, docs/sound.md): S35kiln-sound lets Klipper's
#   kiln_sound play on the codec (ALSA=default in /run/ad5x-sound.conf);
#   /etc/asound.conf makes "default" a 48 kHz mixer (dmix) on card 0, so
#   Klipper's chimes and HelixScreen's taps (aplay) sound together.
#   alsa-lib and aplay/amixer come from defconfig.fragment.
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
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/data-setup/S05kiln-data" \
	"$1/etc/init.d/S05kiln-data"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/mainboard-reset/kiln-mainboard-reset" \
	"$1/usr/bin/kiln-mainboard-reset"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/mainboard-reset/S59kiln-mainboard-reset" \
	"$1/etc/init.d/S59kiln-mainboard-reset"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/../tools/flash_gd32.py" \
	"$1/usr/bin/kiln-flash-gd32"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/kiln-boards-wake/kiln-boards-wake" \
	"$1/usr/bin/kiln-boards-wake"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/kiln-boards-wake/S60kiln-boards-wake" \
	"$1/etc/init.d/S60kiln-boards-wake"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/boards-flash/kiln-boards-flash" \
	"$1/usr/bin/kiln-boards-flash"
install -D -m 0755 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/sound/S35kiln-sound" \
	"$1/etc/init.d/S35kiln-sound"
install -D -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/sound/asound.conf" \
	"$1/etc/asound.conf"
KL="$BR2_EXTERNAL_AD5X_PATH/../klipper"
rm -rf "$1/usr/share/kiln/mcu/creator5"
if [ -f "$KL/mcu-dicts/FLASHED_CREATOR5" ]; then
	v=$(cat "$KL/mcu-dicts/FLASHED_CREATOR5")
	fw="$KL/mcu-firmware/creator5/$v"
	(cd "$fw" && sha256sum -c --quiet SHA256SUMS)
	install -d -m 0755 "$1/usr/share/kiln/mcu/creator5"
	install -m 0644 "$fw/heaterboard.hex" "$fw/eboard.hex" \
		"$fw/levelboard.hex" "$fw/SHA256SUMS" "$1/usr/share/kiln/mcu/creator5/"
	echo "$v" > "$1/usr/share/kiln/mcu/creator5/VERSION"
fi
K5="$BR2_EXTERNAL_AD5X_PATH/../klipper/creator5"
rm -rf "$1/usr/share/kiln/klipper/creator5" "$1/usr/share/kiln/defaults/creator5"
install -d -m 0755 "$1/usr/share/kiln/klipper/creator5" \
	"$1/usr/share/kiln/defaults/creator5"
install -m 0644 "$K5"/*.cfg "$1/usr/share/kiln/klipper/creator5/"
install -m 0644 "$K5/printer.cfg" "$1/usr/share/kiln/defaults/creator5/printer.cfg"
install -m 0644 "$K5/unit.cfg" "$1/usr/share/kiln/defaults/creator5/unit.cfg"
install -m 0644 "$1/usr/share/ad5x/defaults/moonraker.conf" \
	"$1/usr/share/kiln/defaults/creator5/moonraker.conf"
