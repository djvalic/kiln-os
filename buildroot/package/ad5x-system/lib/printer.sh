# Kiln OS: which printer this image is for (sourced).
# The build writes it into os-release as VERSION_CODENAME (board/ad5x/
# post-build.sh, from BR2_KILN_PRINTER): "AD5X", or "Creator5" for the
# Creator 5 / 5 Pro. None counts as the AD5X, as in Moonraker's kiln_os
# (read_codename, is_ad5x): every image before the Creator 5's.
# Sets KILN_PRINTER once, when sourced:
#   ad5x      VERSION_CODENAME AD5X, or none (no file, no line, empty)
#   creator5  VERSION_CODENAME Creator5
#   other     another codename, as os-release spells it
# kiln_printer prints it, kiln_ad5x is true on the AD5X.
# ad5x_only NAME ACTION: for the start-up scripts that are the AD5X's
# alone (its boot slots and flag, the chainload, its boards and pins;
# docs/creator5/start-scripts.md): true on the AD5X; on another printer
# false, with one line for "start" (none for stop and the rest), so the
# script ends with "ad5x_only NAME "$1" || exit 0" before it does anything.
# Shell builtins only: nothing runs, nothing is written.
# Main image only: the recovery OS is the AD5X's and doesn't install it.
# KILN_OS_RELEASE overrides /usr/lib/os-release (tools/test_printer_gate.py).

KILN_PRINTER=ad5x
if [ -r "${KILN_OS_RELEASE:-/usr/lib/os-release}" ]; then
	while IFS= read -r kiln_l || [ -n "$kiln_l" ]; do
		case $kiln_l in
		VERSION_CODENAME=*)
			kiln_l=${kiln_l#VERSION_CODENAME=}
			kiln_l=${kiln_l#[\"\']}
			kiln_l=${kiln_l%[\"\']}
			case $kiln_l in
			''|AD5X) KILN_PRINTER=ad5x ;;
			Creator5) KILN_PRINTER=creator5 ;;
			*) KILN_PRINTER=$kiln_l ;;
			esac
			break ;;	# the first one, as kiln_os
		esac
	done < "${KILN_OS_RELEASE:-/usr/lib/os-release}"
	unset kiln_l
fi

kiln_printer() { echo "$KILN_PRINTER"; }
kiln_ad5x() { [ "$KILN_PRINTER" = ad5x ]; }
ad5x_only() {
	kiln_ad5x && return 0
	[ "$2" = start ] && echo "$1: the AD5X's only, nothing to do on this printer ($KILN_PRINTER)"
	return 1
}
