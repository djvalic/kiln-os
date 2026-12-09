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
# kiln_has CAP: true when the image's printer description says
# KILN_HAS_CAP=yes (/usr/share/kiln/printer.conf, written by the build:
# board/common/post-build.sh, docs/printers.md); read at each call. No
# description: false. KILN_PRINTER_DESC overrides the file (tests).
# kiln_dt_verdict LIST KNOWN BOARD: whether an image for LIST (its
# KILN_DT_COMPATIBLE) suits the board whose compatible strings are BOARD,
# KNOWN being every Kiln printer's strings (KILN_DT_KNOWN); all three
# space-separated. Prints and returns: match 0 (a BOARD string is in LIST),
# mismatch 1 (none is, but one is in KNOWN: another Kiln printer's board),
# unknown 2 (the board names no Kiln printer: Flashforge's 5.10 says only
# ingenic,x2600, or nothing could be read). The writers (tools/make_swu.sh's
# update script ad5x-slot-b.sh, tools/install/creator5/c5-install.sh)
# carry the same rule; tools/test_image_compat.py runs all of them.
# kiln_dt_board: the running board's compatible strings, space-separated
# (KILN_DT overrides /proc/device-tree); nothing when unreadable.
# kiln_dt_check: the image's description against the running board, one
# line; status 1 on a mismatch only. Skipped (status 0) under Flashforge's
# 5.10 (AD5X_KERNEL=stock|own overrides uname) and in USB test mode
# (AD5X_USB): their trees are stock's. It refuses nothing itself
# (docs/printers.md, "Image compatibility").
# Sourcing runs nothing and writes nothing; kiln_dt_board and
# kiln_dt_check run tr and uname when called.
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
kiln_has() {
	[ -r "${KILN_PRINTER_DESC:-/usr/share/kiln/printer.conf}" ] || return 1
	while IFS= read -r kiln_l || [ -n "$kiln_l" ]; do
		case $kiln_l in
		"KILN_HAS_$1="*)
			kiln_l=${kiln_l#*=}
			kiln_l=${kiln_l#[\"\']}
			kiln_l=${kiln_l%[\"\']}
			[ "$kiln_l" = yes ] && { unset kiln_l; return 0; }
			break ;;
		esac
	done < "${KILN_PRINTER_DESC:-/usr/share/kiln/printer.conf}"
	unset kiln_l
	return 1
}
ad5x_only() {
	kiln_ad5x && return 0
	[ "$2" = start ] && echo "$1: the AD5X's only, nothing to do on this printer ($KILN_PRINTER)"
	return 1
}
kiln_desc_value() {	# KEY: its value in the description, quotes off
	[ -r "${KILN_PRINTER_DESC:-/usr/share/kiln/printer.conf}" ] || return 1
	while IFS= read -r kiln_l || [ -n "$kiln_l" ]; do
		case $kiln_l in
		"$1="*)
			kiln_l=${kiln_l#*=}
			kiln_l=${kiln_l#[\"\']}
			echo "${kiln_l%[\"\']}"
			unset kiln_l
			return 0 ;;
		esac
	done < "${KILN_PRINTER_DESC:-/usr/share/kiln/printer.conf}"
	unset kiln_l
	return 1
}
kiln_dt_verdict() {
	for kiln_l in $3; do
		case " $1 " in *" $kiln_l "*) unset kiln_l; echo match; return 0 ;; esac
	done
	for kiln_l in $3; do
		case " $2 " in *" $kiln_l "*) unset kiln_l; echo mismatch; return 1 ;; esac
	done
	unset kiln_l
	echo unknown
	return 2
}
kiln_dt_board() {
	[ -r "${KILN_DT:-/proc/device-tree}/compatible" ] || return 0
	tr '\000' ' ' < "${KILN_DT:-/proc/device-tree}/compatible" |
		tr -cd 'A-Za-z0-9,._+ -' | sed 's/^ *//; s/ *$//; s/  */ /g'
}
kiln_dt_check() {
	case "${AD5X_KERNEL:-$(uname -r)}" in
	stock|5.10.*) echo "device tree: not checked (Flashforge's 5.10 kernel)"; return 0 ;;
	esac
	if [ -n "${AD5X_USB:-}" ]; then
		echo "device tree: not checked (USB test mode)"
		return 0
	fi
	kiln_dl=$(kiln_desc_value KILN_DT_COMPATIBLE)
	if [ -z "$kiln_dl" ]; then
		unset kiln_dl
		echo "device tree: not checked (no KILN_DT_COMPATIBLE in the description)"
		return 0
	fi
	kiln_db=$(kiln_dt_board)
	case $(kiln_dt_verdict "$kiln_dl" "$(kiln_desc_value KILN_DT_KNOWN)" "$kiln_db") in
	match) echo "device tree: '$kiln_db' is this image's ($kiln_dl)"; kiln_l=0 ;;
	mismatch) echo "device tree: MISMATCH: '$kiln_db' is another printer's board; this image is for $kiln_dl"; kiln_l=1 ;;
	*) echo "device tree: '${kiln_db:-unreadable}' names no Kiln printer; not checked"; kiln_l=0 ;;
	esac
	unset kiln_dl kiln_db
	set -- "$kiln_l"
	unset kiln_l
	return "$1"
}
