#!/bin/sh
# Runs after board/ad5x/post-build.sh in the Creator 5 build ($1 = target
# dir; creator5_defconfig names both).
# - The device profile (device.toml, kiln-port-kit's format) goes into the
#   image as /usr/share/kiln/device.toml, where the kit's board skeleton
#   puts it: what the printer is and which hardware is optional (the
#   Creator 5 Pro's extras), for run-time checks and kiln-checks.
set -e
install -D -m 0644 "$BR2_EXTERNAL_AD5X_PATH/board/creator5/device.toml" \
	"$1/usr/share/kiln/device.toml"
