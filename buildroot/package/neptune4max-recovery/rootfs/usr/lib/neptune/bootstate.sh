# The boot state from the recovery (sourced, after common.sh): neptune/
# bootstate.txt on the FAT boot partition (p1), the file U-Boot's boot
# script and the main system's neptune-bootstate share (SLOT, TRY,
# BOOTCOUNT; board/neptune4max/boot.cmd). The recovery keeps the eMMC
# read-only (S01neptune); a write here unlocks p1 for that one file and
# locks it again, as S45neptune-ssh does for the host key.

# neptune_bootstate_read: NB_SLOT, NB_TRY and NB_BOOTCOUNT as p1 has them
# now (read-only mount); false without a boot partition
neptune_bootstate_read() {
	NB_SLOT= NB_TRY= NB_BOOTCOUNT=
	_p1=$(cat "$NEPTUNE_RUN/bootpart" 2>/dev/null)
	[ -n "$_p1" ] && [ -b "$_p1" ] || return 1
	_m=$NEPTUNE_RUN/bootfs
	neptune_mount_ro "$_p1" "$_m" || return 1
	SLOT= TRY= BOOTCOUNT=
	neptune_conf "$_m/neptune/bootstate.txt"
	umount "$_m"
	# shellcheck disable=SC2034 # read by the scripts that source this
	NB_SLOT=${SLOT:-a} NB_TRY=$TRY NB_BOOTCOUNT=${BOOTCOUNT:-0}
	[ "$NB_SLOT" = b ] || NB_SLOT=a
	unset SLOT TRY BOOTCOUNT
}

# neptune_bootstate_write COUNT SLOT [TRY]: write the file (new file, then
# renamed over the old one); false when p1 can't be written
neptune_bootstate_write() {
	_p1=$(cat "$NEPTUNE_RUN/bootpart" 2>/dev/null)
	_disk=$(cat "$NEPTUNE_RUN/emmc" 2>/dev/null)
	[ -n "$_p1" ] && [ -b "$_p1" ] && [ -n "$_disk" ] || return 1
	_m=$NEPTUNE_RUN/bootfs-rw
	mkdir -p "$_m"
	_rod=$(blockdev --getro "$_disk") _rop=$(blockdev --getro "$_p1")
	blockdev --setrw "$_disk"; blockdev --setrw "$_p1"
	_rc=1
	if mount -t vfat -o rw,iocharset=cp437,flush "$_p1" "$_m"; then
		mkdir -p "$_m/neptune"
		{
			echo "BOOTCOUNT=$1"
			echo "SLOT=$2"
			if [ -n "${3:-}" ]; then echo "TRY=$3"; fi
		} > "$_m/neptune/bootstate.txt.new" &&
			mv "$_m/neptune/bootstate.txt.new" "$_m/neptune/bootstate.txt" && _rc=0
		sync
		umount "$_m" || _rc=1
	fi
	[ "$_rop" = 1 ] && blockdev --setro "$_p1"
	[ "$_rod" = 1 ] && blockdev --setro "$_disk"
	return $_rc
}

# Why this recovery runs ($NEPTUNE_RUN/boot-reason, from S01neptune):
#   request    asked for from the main system (neptune-boot-recovery): the
#              next boot is the main system again
#   fallback   the main system did not confirm BOOTLIMIT boots: every boot
#              is the recovery until neptune-boot-main
#   netboot    U-Boot's network rescue (run neptune_net)
#   unknown    started some other way (a test, an older boot script)
neptune_boot_reason() { cat "$NEPTUNE_RUN/boot-reason" 2>/dev/null || echo unknown; }
