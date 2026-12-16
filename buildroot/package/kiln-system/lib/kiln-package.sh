# Kiln OS: which printer an update package is for (sourced; docs/devices.md,
# "Updates go only to the right printer"). The main OS (ad5x-update) and
# the recovery OS (ad5x-swu-apply) both install it: a change here needs a
# test boot of the recovery OS.
#
# A package names its device:
#   .swu  sw-description (the archive's first file): kiln_device = "ID";
#         and the images under a section named for the board (ID = { ... })
#   .zip  device.txt: the id
# A package without one (every AD5X package before this) is the AD5X's.
#
#   kiln_package_device FILE   print the id FILE names, nothing for none (an
#                              unreadable or damaged file names none: the
#                              install's own checks refuse it later)
#   kiln_this_device           this printer's id: /etc/kiln/device.json (the
#                              main OS), else /etc/hwrevision's board (the
#                              recovery OS), else ad5x
#   kiln_package_check FILE    true when FILE is for this printer; else one
#                              line "this update is for X, this printer is
#                              Y: not installed" on stdout, false
# KILN_DEVICE_JSON and KILN_HWREVISION override the two files (tests).
# Shell builtins and dd, od, cut, sed, unzip (BusyBox's do).

KILN_DEFAULT_DEVICE=ad5x

# kiln_device_id TEXT: TEXT when it is a device id (lower case letters
# and digits), else nothing
kiln_device_id() {
	case $1 in
	'' | [!a-z]* | *[!a-z0-9]*) ;;
	*) echo "$1" ;;
	esac
}

# kiln_swu_description FILE: the first file of a newc/crc cpio archive
# when it is sw-description (at most 1 MiB)
kiln_swu_description() {
	kiln_h=$(dd if="$1" bs=110 count=1 2>/dev/null) || return 1
	case $kiln_h in 07070[12]*) ;; *) return 1 ;; esac
	kiln_fs=$(printf '%s' "$kiln_h" | cut -c55-62)
	kiln_ns=$(printf '%s' "$kiln_h" | cut -c95-102)
	case $kiln_fs$kiln_ns in *[!0-9A-Fa-f]* | '') return 1 ;; esac
	kiln_fs=$((0x$kiln_fs)) kiln_ns=$((0x$kiln_ns))
	[ "$kiln_ns" = 15 ] && [ "$kiln_fs" -le 1048576 ] || return 1
	[ "$(dd if="$1" bs=1 skip=110 count=14 2>/dev/null)" = sw-description ] ||
		return 1
	# the data starts at the next 4-byte boundary after the name
	dd if="$1" bs=1 skip=$(( (110 + kiln_ns + 3) / 4 * 4 )) count="$kiln_fs" \
		2>/dev/null
}

kiln_package_device() {
	kiln_m=$(od -An -c -N 4 "$1" 2>/dev/null | tr -d ' \n')
	case $kiln_m in
	PK*)
		kiln_device_id "$(unzip -p "$1" device.txt 2>/dev/null |
			sed -n '1{s/[[:space:]]*$//;p;}')" ;;
	0707)
		kiln_d=$(kiln_swu_description "$1") || return 0
		kiln_id=$(printf '%s\n' "$kiln_d" |
			sed -n 's/^[[:space:]]*kiln_device[[:space:]]*=[[:space:]]*"\([^"]*\)"[[:space:]]*;.*$/\1/p' |
			head -n 1)
		if [ -z "$kiln_id" ]; then
			# no kiln_device line: the board section's name, if any
			kiln_id=$(printf '%s\n' "$kiln_d" |
				sed -n 's/^[[:space:]]*\([a-z][a-z0-9]*\)[[:space:]]*[=:][[:space:]]*{.*$/\1/p' |
				grep -v '^software$' | head -n 1)
		fi
		kiln_device_id "$kiln_id" ;;
	esac
	return 0
}

kiln_this_device() {
	kiln_j=${KILN_DEVICE_JSON:-/etc/kiln/device.json}
	kiln_w=${KILN_HWREVISION:-/etc/hwrevision}
	kiln_id=
	if [ -r "$kiln_j" ]; then
		kiln_id=$(sed -n 's/^[[:space:]]*"id":[[:space:]]*"\([^"]*\)".*$/\1/p' "$kiln_j" |
			head -n 1)
	elif [ -r "$kiln_w" ]; then
		read -r kiln_id _ < "$kiln_w" || :
	fi
	kiln_id=$(kiln_device_id "$kiln_id")
	echo "${kiln_id:-$KILN_DEFAULT_DEVICE}"
}

kiln_package_check() {
	kiln_for=$(kiln_package_device "$1")
	kiln_here=$(kiln_this_device)
	[ "${kiln_for:-$KILN_DEFAULT_DEVICE}" = "$kiln_here" ] && return 0
	if [ -z "$kiln_for" ]; then
		echo "this update is for $KILN_DEFAULT_DEVICE (it names no printer), this printer is $kiln_here: not installed"
	else
		echo "this update is for $kiln_for, this printer is $kiln_here: not installed"
	fi
	return 1
}
