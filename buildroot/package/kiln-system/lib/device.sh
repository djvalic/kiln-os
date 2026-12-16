# What this printer is, from its description (/etc/kiln/device.json, made
# by buildroot/board/common/kiln_device.py from the device's device.toml;
# docs/devices.md). Sourced by the start scripts of parts every printer
# shares, so each takes its printer's values from the description instead
# of from code (S35ad5x-sound: the buzzer's PWM channel, if the description names one;
# S99ad5x-update-recovery: whether Kiln's own boot loader exists for it), and finds the
# printer's partitions by their GPT names.
#
#   kiln_feature FEATURE
#       true when device.json "features" has FEATURE true (e.g.
#       os.own_bootloader); false for false, "runtime", not listed, or no
#       device.json.
#
#   kiln_feature_param FEATURE PARAM [DEFAULT]
#       prints the parameter's value from device.json "feature_params"
#       (e.g. sound.buzzer pwm_channel), else DEFAULT; numbers, true/false
#       and strings without quotes or commas. Status 1 when it printed
#       the default.
#
# device.json is the build's own JSON, two spaces per level, one key per
# line (json.dumps(indent=2)); this reads that layout only. KILN_DEVICE_JSON
# names another file (tests).
#
#   kiln_part NAME
#       prints the device name (mmcblk0p7) of the partition whose GPT name
#       is NAME (userdata, usershare), from /sys/class/block; status 1 when
#       there is none. KILN_SYS names another sysfs root (tests). Used by
#       S05ad5x-data, the Creator 5's S05kiln-data and kiln-model.

kiln_feature() {
	sed -n '/^  "features": {/,/^  }/p' "${KILN_DEVICE_JSON:-/etc/kiln/device.json}" \
		2>/dev/null | grep -qxF -e "    \"$1\": true" -e "    \"$1\": true,"
}

kiln_feature_param() {
	kiln_fp=$(sed -n "/^  \"feature_params\": {/,/^  }/{
		/^    \"$1\": {/,/^    }/{
			s/^      \"$2\": \"\{0,1\}\([^\",]*\)\"\{0,1\},\{0,1\}\$/\1/p
		}
	}" "${KILN_DEVICE_JSON:-/etc/kiln/device.json}" 2>/dev/null | head -n 1)
	if [ -n "$kiln_fp" ]; then
		echo "$kiln_fp"
		return 0
	fi
	echo "$3"
	return 1
}

kiln_part() {
	for kiln_u in "${KILN_SYS:-/sys}"/class/block/*/uevent; do
		grep -qx "PARTNAME=$1" "$kiln_u" 2>/dev/null || continue
		sed -n 's/^DEVNAME=//p' "$kiln_u"
		return 0
	done
	return 1
}
