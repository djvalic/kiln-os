# What this printer is, from its description (/etc/kiln/device.json, made
# by buildroot/board/common/kiln_device.py from the device's device.toml;
# docs/devices.md). Sourced by the start scripts of parts every printer
# shares, so each takes its printer's values from the description instead
# of from code (S35ad5x-sound: the buzzer's PWM channel).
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
