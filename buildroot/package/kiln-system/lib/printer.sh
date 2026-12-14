# Kiln OS: which printer this image is for (sourced).
# The build writes it into os-release as VERSION_CODENAME (board/ad5x/
# post-build.sh, from BR2_KILN_PRINTER): "AD5X", or "Creator5" for the
# Creator 5 / 5 Pro ("Creator5Pro" where S05kiln-model found a 5 Pro and
# bound its own os-release over the image's). None counts as the AD5X, as
# in Moonraker's kiln_os (read_codename, is_ad5x): every image before the
# Creator 5's.
# Sets, once, when sourced:
#   KILN_PRINTER   the printer family:
#     ad5x      VERSION_CODENAME AD5X, or none (no file, no line, empty)
#     creator5  VERSION_CODENAME Creator5 or Creator5Pro
#     other     another codename, as os-release spells it
#   KILN_CODENAME  the codename itself, quotes taken off ("" for none):
#                  the model, for kiln-model (board/creator5/kiln-model)
# kiln_printer prints KILN_PRINTER; kiln_ad5x is true on the AD5X,
# kiln_creator5 on the Creator 5 and the 5 Pro.
# ad5x_only NAME ACTION: for the start-up scripts that are the AD5X's
# alone (its boot slots and flag, the chainload, its boards and pins;
# docs/creator5/start-scripts.md): true on the AD5X; on another printer
# false, with one line for "start" (none for stop and the rest), so the
# script ends with "ad5x_only NAME "$1" || exit 0" before it does anything.
# slot_scripts NAME ACTION: for the boot slot scripts (S00ad5x-kernel,
# S01ad5x-tryboot, S99ad5x-booted): the AD5X's, and an installed Creator
# 5's (docs/creator5/install.md: the same slots, flag and chainload). True
# on both, as ad5x_only elsewhere. Each script still does nothing without a
# slot (a USB stick start, ad5x.noslot).
# Shell builtins only: nothing runs, nothing is written.
# Main image only: the recovery OS is the AD5X's and doesn't install it.
# KILN_OS_RELEASE overrides /usr/lib/os-release (tools/test_printer_gate.py).

KILN_PRINTER=ad5x
KILN_CODENAME=
if [ -r "${KILN_OS_RELEASE:-/usr/lib/os-release}" ]; then
	while IFS= read -r kiln_l || [ -n "$kiln_l" ]; do
		case $kiln_l in
		VERSION_CODENAME=*)
			kiln_l=${kiln_l#VERSION_CODENAME=}
			kiln_l=${kiln_l#[\"\']}
			kiln_l=${kiln_l%[\"\']}
			# shellcheck disable=SC2034 # read by the scripts that source this
			KILN_CODENAME=$kiln_l
			case $kiln_l in
			''|AD5X) KILN_PRINTER=ad5x ;;
			Creator5|Creator5Pro) KILN_PRINTER=creator5 ;;
			*) KILN_PRINTER=$kiln_l ;;
			esac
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
slot_scripts() {
	kiln_creator5 && return 0
	ad5x_only "$@"
}
