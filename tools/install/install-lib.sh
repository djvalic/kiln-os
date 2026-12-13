# Kiln OS: helpers the first installers share (sourced): the AD5X's
# ad5x-install.sh and the Creator 5's creator5/c5-install.sh. Both run on
# the printer's stock system (BusyBox 1.31 on the 5.10 kernel): no od -t,
# so hexdump; nothing here writes anything but the page cache drop.
#
# The caller sets, before sourcing:
#   INST_SYS     sysfs (/sys)
#   INST_DEV     device nodes (/dev)
#   INST_MOUNTS  the mount table (/proc/mounts)
# and defines refuse (check_layout calls it and log). log writes to the
# screen, to $LOG and, when set, to $XLOG (both read at each call).
#
# The AD5X's installer behaves as before it used this file:
# tools/test_install_lib.py runs it side by side with its copy from before
# (tools/test_install_lib/ad5x-install.sh.7a4babf).

now() { date '+%Y-%m-%d %H:%M:%S'; }
log() {	# a line on the screen and in the logs
	echo "$*"
	echo "$(now) $*" >> "$LOG"
	[ -n "$XLOG" ] && echo "$(now) $*" >> "$XLOG"
	true
}

part() {	# GPT name -> device
	for u in "$INST_SYS"/class/block/*/uevent; do
		grep -qx "PARTNAME=$1" "$u" 2>/dev/null || continue
		echo "$INST_DEV/$(sed -n 's/^DEVNAME=//p' "$u")"; return 0
	done
	return 1
}
part_sys() {
	for u in "$INST_SYS"/class/block/*/uevent; do
		grep -qx "PARTNAME=$1" "$u" 2>/dev/null && { echo "${u%/uevent}"; return 0; }
	done
	return 1
}
part_bytes() { s=$(part_sys "$1") && echo $(( $(cat "$s/size") * 512 )); }
sha() { sha256sum "$1" | cut -d' ' -f1; }
sha_n() { head -c "$2" "$1" | sha256sum | cut -d' ' -f1; }
fsize() { wc -c < "$1" | tr -d ' '; }
mounted() { grep -q "^$1 " "$INST_MOUNTS"; }
drop_caches() { sync; { echo 3 > /proc/sys/vm/drop_caches; } 2>/dev/null; true; }
# hex of COUNT bytes at OFFSET (stock's BusyBox od has no -t/-A: hexdump)
hexat() { hexdump -v -s "$2" -n "$3" -e '1/1 "%02x"' "$1" 2>/dev/null; }
uimage_len() {
	[ "$(hexat "$1" 0 4)" = 27051956 ] || return 1
	echo $(( 0x$(hexat "$1" 12 4) + 64 ))
}
squashfs_used() {	# superblock bytes_used, 64-bit little endian at 40 (< 4 GiB here)
	h=$(hexat "$1" 40 8)
	[ ${#h} = 16 ] && [ "${h#????????}" = 00000000 ] || { echo 0; return 1; }
	echo $(( 0x$(echo "$h" | cut -c7-8)$(echo "$h" | cut -c5-6)$(echo "$h" | cut -c3-4)$(echo "$h" | cut -c1-2) ))
}
free_kb() { df -Pk "$1" 2>/dev/null | awk 'NR == 2 { print $4 }'; }

# not_chrooted PROC: this shell's / is the one of init (PROC/1/root), so
# not inside a chroot such as zMod's own SSH; true when PROC/1/root isn't
# there to compare with
not_chrooted() {
	[ -d "$1/1/root" ] || return 0
	[ "$(ls -id / | awk '{print $1}')" = "$(ls -id "$1/1/root/" | awk '{print $1}')" ]
}

# check_layout LAYOUT PRINTER DOC: every partition of LAYOUT
# (NAME:START:SECTORS ...) is in sysfs where the boot loader expects it,
# else refuse. userdata is the last partition and is found through the
# GPT, not the boot loader: a different size (stock 3.1.6 AD5X printers)
# is only logged. Its start, and every other partition, must match exactly.
check_layout() {
	for e in $1; do
		n=${e%%:*} r=${e#*:}
		s=$(part_sys "$n") || refuse "no eMMC partition '$n' (layout differs from the $2)"
		if [ "$(cat "$s/start"):$(cat "$s/size")" != "$r" ]; then
			if [ "$n" = userdata ] && [ "$(cat "$s/start")" = "${r%%:*}" ]; then
				log "note: userdata is $(cat "$s/start"):$(cat "$s/size") (expected $r); the boot loader does not read it, so continuing"
			else
				refuse "partition $n at $(cat "$s/start"):$(cat "$s/size"), the boot loader expects $r ($3)"
			fi
		fi
	done
}
