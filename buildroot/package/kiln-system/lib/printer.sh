# Kiln OS: which printer this image is for (sourced).
# Sets, once, when sourced:
#   KILN_PRINTER   the printer: the image's description's id
#                  (/etc/kiln/device.json, from board/<printer>/device.toml:
#                  ad5x, creator5 for the Creator 5 and the 5 Pro,
#                  neptune4max); ad5x without device.json (every image
#                  before it was the AD5X's)
#   KILN_CODENAME  os-release's VERSION_CODENAME, quotes taken off ("" for
#                  none): the model, for kiln-model (board/creator5/
#                  kiln-model; "Creator5Pro" where S05kiln-model found a
#                  5 Pro and bound its own os-release over the image's)
# kiln_printer prints KILN_PRINTER; kiln_ad5x is true on the AD5X,
# kiln_creator5 on the Creator 5 and the 5 Pro.
# ad5x_only NAME ACTION: for the start-up scripts of a shared package that
# are the AD5X's alone for now (docs/creator5/start-scripts.md): true on
# the AD5X; on another printer false, with one line for "start" (none for
# stop and the rest), so the script ends with "ad5x_only NAME "$1" ||
# exit 0" before it does anything.
# Shell builtins only: nothing runs, nothing is written.
# Main image only: the recovery OS doesn't install it.
# KILN_DEVICE_JSON overrides /etc/kiln/device.json, KILN_OS_RELEASE
# /usr/lib/os-release (tests, kiln-model).

KILN_PRINTER=ad5x
KILN_CODENAME=
# device.json is the build's own JSON, two spaces per level, one key per
# line (json.dumps(indent=2)): the top level's id is the one line that
# starts with exactly two spaces and "id"
if [ -r "${KILN_DEVICE_JSON:-/etc/kiln/device.json}" ]; then
	while IFS= read -r kiln_l || [ -n "$kiln_l" ]; do
		case $kiln_l in
		'  "id": "'*)
			kiln_l=${kiln_l#'  "id": "'}
			kiln_l=${kiln_l%%\"*}
			[ -n "$kiln_l" ] && KILN_PRINTER=$kiln_l
			break ;;
		esac
	done < "${KILN_DEVICE_JSON:-/etc/kiln/device.json}"
	unset kiln_l
fi
if [ -r "${KILN_OS_RELEASE:-/usr/lib/os-release}" ]; then
	while IFS= read -r kiln_l || [ -n "$kiln_l" ]; do
		case $kiln_l in
		VERSION_CODENAME=*)
			kiln_l=${kiln_l#VERSION_CODENAME=}
			kiln_l=${kiln_l#[\"\']}
			kiln_l=${kiln_l%[\"\']}
			# shellcheck disable=SC2034 # read by the scripts that source this
			KILN_CODENAME=$kiln_l
			break ;;	# the first one, as kiln_os
		esac
	done < "${KILN_OS_RELEASE:-/usr/lib/os-release}"
	unset kiln_l
fi

kiln_printer() { echo "$KILN_PRINTER"; }
kiln_ad5x() { [ "$KILN_PRINTER" = ad5x ]; }
kiln_creator5() { [ "$KILN_PRINTER" = creator5 ]; }
ad5x_only() {
	kiln_ad5x && return 0
	[ "$2" = start ] && echo "$1: the AD5X's only, nothing to do on this printer ($KILN_PRINTER)"
	return 1
}
# kiln_root_agent NAME ACTION: the gate of the root update agent
# (S68ad5x-update-agent; docs/devices.md, "Root agent"): true on the AD5X,
# whose agent runs in full; true on another printer whose image has the
# device mode's marker (/usr/lib/kiln/device/root-agent, made by the build
# from device.toml [kiln] root_agent = true), with KILN_AGENT_DEVICE=1 (the
# agent then answers only its device mode's requests); elsewhere as
# ad5x_only. KILN_AGENT_DEVICE is cleared first, so nothing inherited
# switches the AD5X's agent into the device mode. KILN_DEVICE_DIR
# overrides /usr/lib/kiln/device (tests).
# shellcheck disable=SC2034 # read by the agent that sources this
kiln_root_agent() {
	KILN_AGENT_DEVICE=
	kiln_ad5x && return 0
	if [ -e "${KILN_DEVICE_DIR:-/usr/lib/kiln/device}/root-agent" ]; then
		KILN_AGENT_DEVICE=1
		return 0
	fi
	ad5x_only "$1" "$2"
}
