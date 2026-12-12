# Shared helpers for the Neptune OS scripts, recovery and main system
# (sourced, POSIX sh/ash).

NEPTUNE_RUN=/run/neptune
NEPTUNE_BOOTCFG=$NEPTUNE_RUN/boot      # copies of files read from the FAT partition

# Value of NAME=... on the kernel command line.
neptune_cmdline() {
	for a in $(cat /proc/cmdline); do
		case "$a" in "$1="*) echo "${a#*=}"; return 0 ;; esac
	done
	return 1
}

# The printer's eMMC: $NEPTUNE_EMMC, neptune.emmc= on the kernel command line
# (QEMU tests use /dev/vda), /etc/neptune/emmc, else the first mmcblk whose
# card type is MMC (an SD card in the hidden slot is type SD and is skipped).
neptune_emmc() {
	if [ -n "${NEPTUNE_EMMC:-}" ]; then echo "$NEPTUNE_EMMC"; return 0; fi
	neptune_cmdline neptune.emmc && return 0
	if [ -r /etc/neptune/emmc ]; then cat /etc/neptune/emmc; return 0; fi
	for d in /sys/block/mmcblk*; do
		[ -e "$d/device/type" ] || continue
		[ "$(cat "$d/device/type")" = MMC ] || continue
		echo "/dev/${d##*/}"
		return 0
	done
	return 1
}

# Partition N of disk DEV: mmcblk1 -> mmcblk1p2, vda -> vda2.
neptune_part() {
	case "$1" in
	*[0-9]) echo "${1}p$2" ;;
	*) echo "$1$2" ;;
	esac
}

# The partitions of DEV, one /dev path per line, in order.
neptune_parts() {
	b=${1#/dev/}
	for p in /sys/block/"$b"/"$b"*; do
		[ -e "$p/partition" ] || continue
		echo "/dev/${p##*/}"
	done
}

# Mount a printer partition read-only without any chance of a write: the
# block device is set read-only first (ext4 then neither replays its journal
# nor runs orphan cleanup, which it otherwise does even for "ro" mounts).
# neptune_mount_ro DEV DIR -> 0 when mounted
neptune_mount_ro() {
	blockdev --setro "$1" 2>/dev/null
	mkdir -p "$2"
	t=$(blkid -s TYPE -o value "$1" 2>/dev/null)
	case "$t" in
	vfat) mount -t vfat -o ro,iocharset=cp437 "$1" "$2" 2>/dev/null ;;
	ext4|ext3|ext2) mount -t "$t" -o ro,noload "$1" "$2" 2>/dev/null ;;
	"") return 1 ;;
	*) mount -t "$t" -o ro "$1" "$2" 2>/dev/null ;;
	esac
}

neptune_release() {
	sed -n 's/^VERSION=//p' /etc/neptune-release 2>/dev/null
}

# Addresses on IFACE, space separated (a.b.c.d/nn ...).
neptune_addrs() {
	ip -4 -o addr show dev "$1" 2>/dev/null | awk '{printf "%s%s", s, $4; s=" "}'
}

# neptune_conf FILE...: read neptune/neptune.conf style files (KEY=VALUE per
# line, # comments, optional quotes around the value, CRLF tolerated) and set
# the shell variables. The file is never executed: only names made of A-Z,
# 0-9 and _ are accepted and values are assigned literally.
neptune_conf() {
	for _f in "$@"; do
		[ -r "$_f" ] || continue
		while IFS= read -r _l || [ -n "$_l" ]; do
			_l=${_l%"$(printf '\r')"}
			case "$_l" in ''|'#'*) continue ;; esac
			_k=${_l%%=*}
			[ "$_k" = "$_l" ] && continue
			_v=${_l#*=}
			case "$_k" in ''|[0-9]*|*[!A-Z0-9_]*) continue ;; esac
			case "$_v" in
			\"*\") _v=${_v#\"}; _v=${_v%\"} ;;
			\'*\') _v=${_v#\'}; _v=${_v%\'} ;;
			esac
			eval "$_k=\$_v"
		done < "$_f"
	done
}

# Network settings: defaults, then neptune/neptune.conf, then the old
# neptune/recovery.conf names (MODE, ADDRESS, ...) for compatibility.
neptune_net_conf() {
	neptune_conf /etc/neptune/network.conf "$NEPTUNE_BOOTCFG/neptune.conf"
	if [ -r "$NEPTUNE_BOOTCFG/recovery.conf" ]; then
		MODE= ADDRESS= GATEWAY= FALLBACK_ADDRESS= FALLBACK_GATEWAY= DHCP_TIMEOUT= DNS=
		neptune_conf "$NEPTUNE_BOOTCFG/recovery.conf"
		NET_MODE=${MODE:-$NET_MODE} NET_ADDRESS=${ADDRESS:-$NET_ADDRESS}
		NET_GATEWAY=${GATEWAY:-$NET_GATEWAY} NET_DNS=${DNS:-$NET_DNS}
		NET_FALLBACK_ADDRESS=${FALLBACK_ADDRESS:-$NET_FALLBACK_ADDRESS}
		NET_FALLBACK_GATEWAY=${FALLBACK_GATEWAY:-$NET_FALLBACK_GATEWAY}
		NET_DHCP_TIMEOUT=${DHCP_TIMEOUT:-$NET_DHCP_TIMEOUT}
	fi
	: "${IFACE:=eth0}" "${NET_MODE:=dhcp}" "${NET_DHCP_TIMEOUT:=12}"
}

# Why the SoC last reset: RK3328 CRU_GLB_RST_ST (0xff440094, write 1 to
# clear): power-on, reboot, watchdog or other-0xNN. Call it once per boot
# (it clears the register). Prints nothing and fails on other SoCs (QEMU).
neptune_reset_cause() {
	grep -qa 'rockchip,rk3328' /proc/device-tree/compatible 2>/dev/null || return 1
	_v=$(devmem 0xff440094 32 2>/dev/null) || return 1
	# The bits are sticky until written back as 1 (measured): clear them, so
	# the next boot reports only its own reset
	devmem 0xff440094 32 "$_v" 2>/dev/null
	_v=$((_v & 0x3f))
	# RK3328, measured: a dw_wdt reset sets bit 2, a reboot (PSCI global
	# soft reset, also the panic reboot) bit 0. U-Boot's generic table
	# (bit 2 thermal, bit 4 watchdog) is wrong for this SoC. Other bits
	# are reported raw until measured.
	if [ $_v -eq 0 ]; then echo power-on
	elif [ $((_v & 0x4)) -ne 0 ]; then echo watchdog
	elif [ $((_v & ~0x3)) -eq 0 ]; then echo reboot
	else printf 'other-0x%02x\n' $_v
	fi
}

# Start the hardware watchdog (dw_wdt) daemon: BusyBox watchdog on
# /dev/watchdog0, kicked every 5 s, the SoC resets after N s without a kick.
# N: neptune.watchdog=N on the kernel command line (EXTRA_BOOTARGS in
# neptune.conf; 0 = off), else $1. The dw_wdt counts at most 28.6 s
# (2^31 / 75 MHz pclk); the kernel's watchdog core kicks it in between, so
# N can be longer. SCHED_FIFO 1: ordinary CPU load can't starve it, only a
# dead kernel or a runaway realtime task can. OOM-exempt: a SIGKILL means a
# reset. On SIGTERM (shutdown) it does the magic close; the dw_wdt here has
# no reset line and can't be stopped, so the kernel keeps kicking it until
# the reboot. docs/decisions/0008-hardware-watchdog.md
neptune_watchdog_start() {
	_t=$(neptune_cmdline neptune.watchdog) || _t=$1
	case "$_t" in ''|*[!0-9]*) _t=$1 ;; esac
	if [ "$_t" -eq 0 ]; then echo "hardware watchdog off (neptune.watchdog=0)"; return 0; fi
	[ "$_t" -ge 15 ] || _t=15
	[ -c /dev/watchdog0 ] || { echo "no /dev/watchdog0, hardware watchdog off"; return 0; }
	pidof watchdog >/dev/null && return 0
	if ( echo -1000 > /proc/self/oom_score_adj
	     exec chrt -f 1 watchdog -T "$_t" -t 5 /dev/watchdog0 ); then
		echo "hardware watchdog on: reset after $_t s without a kick"
	else
		echo "WARNING hardware watchdog did not start"
	fi
}
