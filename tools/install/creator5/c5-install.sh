#!/bin/sh
# c5-install.sh: install Kiln OS into slot B of a Creator 5 / 5 Pro running
# its stock firmware, phase 1 of docs/creator5/install.md (stock stays in
# slot A). Runs as root on stock (BusyBox 1.31, the 5.10 kernel), over
# stock's SSH first.
#
# usage: c5-install.sh [--check] [--yes] [--retry] [--dir DIR] [--root FILE]
#                      [--sums FILE] [--disk DISK] [--log FILE]
#        c5-install.sh --set-flag [--accept-risk] [--yes] ...
#        c5-install.sh --undo [--purge] [--yes] ...
#        c5-install.sh --stock [--yes] ...
#   (none)       the checks, then steps 1-4; step 5 (the test boot) is
#                printed, step 6 (the boot flag) is not done
#   --check      the checks only, and what each step would do; writes nothing
#   --set-flag   step 6: the boot flag to slot B ("ota:kernel2"), after the
#                slots are checked again. Refused without --accept-risk:
#                install.md section 5's rule (no known way to write the eMMC
#                from outside a Creator 5; the maintainer decides)
#   --undo       steps 6-3 undone: the flag on slot A, p4 and p3 as saved in
#                step 1 (header last), read back; --purge then also removes
#                the saved copies and the install state (steps 1-2)
#   --stock      back to stock: one write, "ota:kernel" into the flag, read
#                back. Also from Kiln OS in slot B; the next start is stock
#   --yes        don't ask before writing
#   --retry      install again although an earlier install set the flag and
#                the printer runs stock again (Kiln OS didn't finish starting)
#   --dir DIR    the bundle (default: this script's directory)
#   --root FILE  the Creator 5 image's root (default DIR/rootfs.squashfs)
#   --sums FILE  its SHA256SUMS (default DIR/SHA256SUMS; required)
#   --disk DISK  the eMMC (default /dev/mmcblk0); an image file of it only
#                with --check (no partition devices to write)
#   --log FILE   log here too (always: /usr/data/ad5x/install/install.log,
#                before step 2 and with --check in C5_TMP)
#
# The checks (all before any write; refused, exit 3, on anything else):
# root, not in zMod's chroot, device tree ingenic,x2600, stock's machine
# name Creator5Pro or Creator5, the running system stock (/etc/ota_bin)
# and not Kiln OS; the partitions in sysfs where the SPL expects them and
# on DISK; c5-emmc-inspect.sh --full: first_mib=ok, boot_loader=flashforge
# with the known SPL banner, spl_table=matches, gpt=ok, running=A,
# flag_agrees=yes, kernel_A stock with hcrc=ok dcrc=ok, root_A squashfs
# (and on a first install root_B too, to save it); p3 and p4 not mounted;
# the image: squashfs, at most 100 MiB, listed in SHA256SUMS with its
# sha256, VERSION_CODENAME="Creator5" with /etc/ad5x-release and /linuxrc
# (mounted read-only, loop; with no loop driver in the kernel, as stock's
# on a 5 Pro, on p4 right after step 4), not the recovery OS, and its boards
# (/etc/kiln/device.json "compatible") not refused by this
# printer's device tree (refused when the tree is another Kiln printer's;
# stock's says only ingenic,x2600: the codename decides); room on userdata.
#
# The steps (install.md section 2; every one undoable):
#   1. stock saved: /usr/data/ad5x/stock/ rootfs.squashfs (p2's used bytes),
#      kernel.img (p1), kernel2.img (p3 as it is), rootfs2.squashfs (p4's
#      used bytes, only when they differ from p2's), SHA256SUMS,
#      MANIFEST.txt; checked with sha256sum -c after a cache drop.
#      Undo: --undo --purge
#   2. /usr/data/ad5x/install/: state, install.log. Undo: --undo --purge
#   3. p1's kernel (its uImage) into p3: the first 4 KiB zeroed, the rest,
#      then the first 4 KiB (a cut write leaves no uImage magic); read back
#      (sha256), the inspector's kernel_B hcrc=ok dcrc=ok, same_kernel=yes.
#      Undo: kernel2.img back the same way
#   4. the image into p4, superblock last the same way; read back (sha256),
#      squashfs magic, mounted read-only: /etc/ad5x-release, /linuxrc,
#      VERSION_CODENAME. Undo: the saved root back the same way
#   5. printed only: the test boot of p4 from RAM (chainload-c5.sh)
#   6. --set-flag --accept-risk only
# The slots are written through their partition devices (DISK's p3, p4
# and the flag's p5, as stock's own updater does), so the kernel keeps
# every write inside its partition; sysfs, the GPT and the SPL's table
# are checked first to put those partitions at the sectors the SPL reads.
# dd conv=fsync; read back through the same devices after a cache drop.
# p1, p2 and the first MiB are only read, on DISK by sector.
# A second run checks finished steps instead of repeating them; a step cut
# short is done again. Exit status: 0 done (or check OK), 1 failed, 2
# usage, 3 refused.
#
# Test overrides: C5_SYS (sysfs; default /sys when DISK is a block device,
# else none: no sysfs check, --check only) C5_DEV (the partition devices:
# C5_DEV/<DISK's name>pN) C5_MOUNTS C5_CMDLINE C5_DT C5_PROC
# C5_USERDATA C5_ROOT C5_APP_STARTUP C5_TMP C5_TEST_STOP
# (tools/test_c5_install.py).
: "${C5_SYS:=}" "${C5_DEV:=/dev}" "${C5_MOUNTS:=/proc/mounts}"
: "${C5_CMDLINE:=/proc/cmdline}" "${C5_DT:=/proc/device-tree}" "${C5_PROC:=/proc}"
: "${C5_USERDATA:=/usr/data}" "${C5_ROOT:=}" "${C5_TMP:=/tmp/c5-install}"
: "${C5_APP_STARTUP:=/usr/prog/app_startup.sh}"

usage() { sed -n '2,80p' "$0"; }
mode=install check= yes= retry= accept= purge= DIR= IMG= SUMS= DISK= XLOG=
while [ $# -gt 0 ]; do
	case "$1" in
	--check) check=1 ;;
	--set-flag) mode=flag ;;
	--undo) mode=undo ;;
	--stock) mode=stock ;;
	--accept-risk) accept=1 ;;
	--purge) purge=1 ;;
	--yes) yes=1 ;;
	--retry) retry=1 ;;
	--dir|--root|--sums|--disk|--log)
		[ $# -ge 2 ] || { usage >&2; exit 2; }
		# shellcheck disable=SC2034 # XLOG: read by install-lib.sh's log
		case "$1" in
		--dir) DIR=$2 ;; --root) IMG=$2 ;; --sums) SUMS=$2 ;;
		--disk) DISK=$2 ;; --log) XLOG=$2 ;;
		esac
		shift ;;
	-h|--help) usage; exit 0 ;;
	*) usage >&2; exit 2 ;;
	esac
	shift
done
[ -n "$check" ] && [ $mode != install ] && { echo "c5-install: --check goes with the install only" >&2; exit 2; }
[ -n "$purge" ] && [ $mode != undo ] && { echo "c5-install: --purge goes with --undo" >&2; exit 2; }
[ -n "$accept" ] && [ $mode != flag ] && { echo "c5-install: --accept-risk goes with --set-flag" >&2; exit 2; }

HERE=$(cd "$(dirname "$0")" && pwd)
INSPECT=$HERE/c5-emmc-inspect.sh
# the helpers shared with the AD5X's installer: next to this script in the
# bundle, one folder up in the source tree
for _lib in "$HERE/install-lib.sh" "$HERE/../install-lib.sh" ''; do
	[ -f "$_lib" ] && break
done
[ -n "$_lib" ] || { echo "c5-install: install-lib.sh is missing (copy the whole folder)" >&2; exit 1; }
[ -f "$INSPECT" ] || { echo "c5-install: $INSPECT is missing (copy the whole folder)" >&2; exit 1; }
DISK=${DISK:-/dev/mmcblk0}
DNAME=${DISK##*/}
[ -n "$C5_SYS" ] || { [ -b "$DISK" ] && C5_SYS=/sys; }
# shellcheck disable=SC2034 # read by install-lib.sh
INST_SYS=$C5_SYS INST_DEV=$C5_DEV INST_MOUNTS=$C5_MOUNTS
# shellcheck source=../install-lib.sh
. "$_lib"

[ -n "$DIR" ] || DIR=$HERE
IMG=${IMG:-$DIR/rootfs.squashfs}
[ -n "$SUMS" ] || SUMS=$DIR/SHA256SUMS
U=$C5_USERDATA
I=$U/ad5x/install
STOCK=$U/ad5x/stock
T=$C5_TMP
mkdir -p "$T" || { echo "c5-install: can't make $T" >&2; exit 1; }
LOG=$T/install.log
[ -z "$check" ] && [ -d "$I" ] && LOG=$I/install.log

# The SPL's layout (c5-emmc-inspect.sh's LAYOUT): where it reads each slot
LAYOUT="kernel:2048:16384 rootfs:18432:204800 kernel2:223232:16384
rootfs2:239616:204800 ota:444416:2048 usershare:446464:2097152
userdata:2543616:11935744"
LBA_K1=2048 LBA_R1=18432 LBA_K2=223232 LBA_R2=239616
KBYTES=8388608 RBYTES=104857600
# the partitions written: their devices (check_disk ties them to the
# sectors above)
PDEV3=$C5_DEV/${DNAME}p3 PDEV4=$C5_DEV/${DNAME}p4 PDEV5=$C5_DEV/${DNAME}p5
# The SPL install.md's findings are for (first unit, 2026-12-08). Another
# build is refused until it has been looked at.
KNOWN_SPL="U-Boot SPL 2013.07-00437-g6b5883518-dirty (Nov 11 2025 - 18:29:19)"

# now and log: install-lib.sh's
fail() { log "FAILED: $*"; exit 1; }
refuse() { log "NOT DONE: $*"; exit 3; }
# a test's stand-in for a power cut: the process dies at once, no clean-up
stop_point() {
	[ "${C5_TEST_STOP:-}" = "$1" ] || return 0
	log "test: stopping at $1"
	kill -9 $$
}
ask() {	# QUESTION: go on only on "YES" (not with --yes)
	[ -n "$yes" ] && return 0
	printf '%s Type YES: ' "$1"
	read -r a || a=
	[ "$a" = YES ] || { log "cancelled"; exit 1; }
}

# ---- the disk, by sector (bs=512: a block device needs whole sectors):
# p1, p2 (read only; slot B too for --check on an image file)
dread() {	# LBA BYTES: the bytes to stdout
	dd if="$DISK" bs=512 skip="$1" count=$(( ($2 + 511) / 512 )) 2>/dev/null | head -c "$2"
}
dsha() { dread "$1" "$2" | sha256sum | cut -d' ' -f1; }
# ---- the partitions written (p3, p4, p5), through their devices
pread() {	# DEV BYTES: the first BYTES of the partition to stdout
	dd if="$1" bs=512 count=$(( ($2 + 511) / 512 )) 2>/dev/null | head -c "$2"
}
# slot B's reads: through the partition devices, or for an image file
# without sysfs (--check only: no devices) on DISK at the same sectors
sread() {	# 3|4 BYTES
	if [ -z "$C5_SYS" ]; then
		if [ "$1" = 3 ]; then dread $LBA_K2 "$2"; else dread $LBA_R2 "$2"; fi
	elif [ "$1" = 3 ]; then pread "$PDEV3" "$2"
	else pread "$PDEV4" "$2"
	fi
}
ssha() { sread "$1" "$2" | sha256sum | cut -d' ' -f1; }
# dwrite_last SRC DEV BYTES STOP: SRC into partition device DEV (of BYTES)
# from its start, its first 4 KiB last: they are zeroed first, then the
# rest is written and synced, then they are written. A write cut short
# leaves no uImage or squashfs magic, never a valid header over a broken
# body (the AD5X's order, ad5x-update). The device ends where the
# partition does: the kernel refuses (ENOSPC) any byte past it.
dwrite_last() {
	[ "$(fsize "$1")" -le "$3" ] || fail "internal: $1 is $(fsize "$1") bytes, $2 holds $3"
	dd if=/dev/zero of="$2" bs=4096 count=1 conv=notrunc,fsync 2>/dev/null ||
		fail "writing $2 (clearing the first 4 KiB)"
	stop_point "$4-zeroed"
	dd if="$1" of="$2" bs=4096 skip=1 seek=1 conv=notrunc,fsync 2>/dev/null ||
		fail "writing $2 (the body; no header there now)"
	sync
	stop_point "$4-body"
	dd if="$1" of="$2" bs=4096 count=1 conv=notrunc,fsync 2>/dev/null ||
		fail "writing $2 (the first 4 KiB)"
	sync
	# the whole disk's page cache is apart from the partition's: dropped,
	# so the inspector (on DISK) reads what was written
	drop_caches
}
# flag_write TEXT: TEXT and a newline over the start of the flag sector,
# the rest of the sector as it was, through p5 (as stock's
# "echo TEXT > /dev/mmcblk0p5"); one 512-byte write, read back
flag_write() {
	pread "$PDEV5" 512 > "$T/ota.old"
	[ "$(fsize "$T/ota.old")" = 512 ] || fail "can't read the flag sector ($PDEV5)"
	_n=$(( ${#1} + 1 ))
	{ printf '%s\n' "$1"; tail -c +$((_n + 1)) "$T/ota.old"; } > "$T/ota.new"
	[ "$(fsize "$T/ota.new")" = 512 ] || fail "internal: flag sector of $(fsize "$T/ota.new") bytes"
	dd if="$T/ota.new" of="$PDEV5" bs=512 count=1 conv=notrunc,fsync 2>/dev/null ||
		fail "writing the flag ($PDEV5)"
	sync
	drop_caches
	[ "$(pread "$PDEV5" $_n)" = "$1" ] && [ "$(pread "$PDEV5" $_n | sha256sum)" = "$(printf '%s\n' "$1" | sha256sum)" ] ||
		fail "the flag reads back '$(pread "$PDEV5" 16 | tr -c ' -~' '.')', not '$1'"
	rm -f "$T/ota.old" "$T/ota.new"
}

# ---- the inspector
inspect() {	# [--full]: KEY=value lines into $T/inspect
	sh "$INSPECT" "$@" --cmdline "$C5_CMDLINE" "$DISK" > "$T/inspect" 2>"$T/inspect.err" ||
		refuse "c5-emmc-inspect.sh can't read $DISK: $(cat "$T/inspect.err")"
}
k() { sed -n "s/^$1=//p" "$T/inspect" | head -n 1; }
field() {	# LINE NAME: NAME=value out of an inspector line
	echo "$1" | tr ' ' '\n' | sed -n "s/^$2=//p" | head -n 1
}

# ---- the state: KEY=value lines in $I/state (state= as the AD5X's)
st() { sed -n "s/^$1=//p" "$I/state" 2>/dev/null | head -n 1; }
st_set() {	# KEY=VALUE ...
	mkdir -p "$I"
	[ -f "$I/state" ] && cp "$I/state" "$I/state.new" || : > "$I/state.new"
	for _kv in "$@"; do
		grep -v "^${_kv%%=*}=" "$I/state.new" > "$I/state.tmp"
		echo "$_kv" >> "$I/state.tmp"
		mv "$I/state.tmp" "$I/state.new"
	done
	mv "$I/state.new" "$I/state" && sync
}

# ---- the checks
# the disk: sysfs and the inspector (common to every mode)
check_disk() {
	[ -b "$DISK" ] || [ -f "$DISK" ] || refuse "no disk $DISK"
	if [ -n "$C5_SYS" ]; then
		check_layout "$LAYOUT" "Creator 5's" docs/creator5/emmc-layout.md
		i=1
		for e in $LAYOUT; do
			d=$(sed -n 's/^DEVNAME=//p' "$(part_sys "${e%%:*}")/uevent")
			[ "$d" = "${DNAME}p$i" ] || refuse "partition ${e%%:*} is $d, not ${DNAME}p$i"
			i=$((i + 1))
		done
		for d in "$PDEV3" "$PDEV4" "$PDEV5"; do
			if [ -b "$DISK" ]; then
				[ -b "$d" ] || refuse "no partition device $d"
			else
				[ -e "$d" ] || refuse "no partition device $d"
			fi
		done
		log "partitions: as the SPL expects them, on $DISK (sysfs); written through $PDEV3, $PDEV4, $PDEV5"
	else
		[ $mode = install ] && [ -n "$check" ] ||
			refuse "$DISK is an image file without sysfs: no partition devices to write through (--check only)"
		log "partitions: $DISK is an image file; no sysfs to compare with (the GPT is), no partition devices: check only"
	fi
	inspect --full
	[ "$(k first_mib)" = ok ] || refuse "the first MiB isn't as expected: $(k first_mib)"
	[ "$(k boot_loader)" = flashforge ] ||
		refuse "the first MiB doesn't hold Flashforge's SPL ($(k boot_loader)): the flag rule may differ"
	[ "$(k spl_banner)" = "$KNOWN_SPL" ] ||
		refuse "unknown SPL '$(k spl_banner)' (known: '$KNOWN_SPL'); please report it"
	[ "$(k spl_table)" = matches ] || refuse "the SPL's partition table: $(k spl_table)"
	[ "$(k gpt)" = ok ] || refuse "the GPT differs from the SPL's table: $(grep '^gpt_.*DIFFERS' "$T/inspect" | tr '\n' ' ')"
	KA=$(k kernel_A)
	[ "$(k kernel_A_kind)" = stock ] && [ "$(field "$KA" hcrc)" = ok ] && [ "$(field "$KA" dcrc)" = ok ] ||
		refuse "slot A's kernel (p1) isn't a whole stock kernel: $KA"
	KLEN=$(( $(field "$KA" size) + 64 )) KSHA=$(field "$KA" sha256)
	RA=$(k root_A)
	case "$RA" in "squashfs used="*sha256=*) ;; *) refuse "slot A's root (p2) isn't a squashfs: $RA" ;; esac
	RUSED=$(field "$RA" used) RSHA=$(field "$RA" sha256)
	log "eMMC: Flashforge's SPL ($(k spl_banner)), GPT and SPL table agree; flag '$(k flag)' (slot $(k boots)), running $(k running)"
	log "slot A: kernel $(echo "$KA" | cut -d' ' -f2) $KLEN bytes, root $RUSED bytes"
}
# the printer and the running system (install, check, set-flag, undo)
check_printer() {
	[ "$(id -u)" = 0 ] || refuse "run as root"
	if [ -z "$C5_ROOT" ]; then
		not_chrooted "$C5_PROC" ||
			refuse "this shell is inside a chroot (zMod's SSH?); log in to stock's SSH (port 22, root) instead"
	fi
	compat=$(tr '\0' ' ' < "$C5_DT/compatible" 2>/dev/null)
	case "$compat" in *x2600*) ;; *) refuse "not a Creator 5: device tree '$compat' (expected ingenic,x2600)" ;; esac
	# the last MACHINE= line, quotes and CR taken off (as kiln-model)
	machine=$(sed -n 's/^MACHINE=//p' "$C5_APP_STARTUP" 2>/dev/null | tail -n 1 | tr -d '"\r'"'")
	case "$machine" in
	Creator5Pro|Creator5) ;;
	*) refuse "not a Creator 5: stock's machine name is '${machine:-unknown}'" ;;
	esac
	if [ -f "$C5_ROOT/etc/ad5x-release" ]; then
		refuse "this printer runs Kiln OS ($(cat "$C5_ROOT/etc/ad5x-release")); run this on stock"
	fi
	[ -d "$C5_ROOT/etc/ota_bin" ] ||
		refuse "the running system doesn't look like the stock firmware (no /etc/ota_bin)"
	log "printer: $machine, device tree '$compat', stock running"
	# BusyBox's dd without conv=fsync would fail half way through a step
	dd if=/dev/zero of="$T/fsync-probe" bs=512 count=1 conv=notrunc,fsync 2>/dev/null ||
		refuse "this dd has no conv=fsync"
	rm -f "$T/fsync-probe"
}
# the running slot (install, check, set-flag, undo; for the undo
# "pending-ok": the flag may already name slot B, the undo puts it back)
check_running() {
	case "$(k running)" in
	A) ;;
	B) refuse "stock runs from slot B ($(k running_root)): not in phase 1 (docs/creator5/install.md, 'Stock running from slot B')" ;;
	*) refuse "not running from slot A or B ('$(k running_root)'): run this on stock started from the eMMC" ;;
	esac
	[ "$(k flag_agrees)" = yes ] || [ "$1" = pending-ok ] ||
		refuse "the flag ('$(k flag)') names slot $(k boots), stock runs from slot A: a switch is pending (a Flashforge update?); restart first"
	for p in 3 4 5; do
		mounted "$C5_DEV/${DNAME}p$p" && refuse "$C5_DEV/${DNAME}p$p is mounted"
	done
	true
}
# the saved stock system: matches slot A of this printer
stock_ok() {
	[ -f "$STOCK/SHA256SUMS" ] && [ -f "$STOCK/MANIFEST.txt" ] || return 1
	( cd "$STOCK" && sha256sum -c SHA256SUMS >/dev/null 2>&1 ) || return 2
	grep -q "^$RSHA  rootfs.squashfs\$" "$STOCK/SHA256SUMS" || return 3
	[ "$(dsha $LBA_K1 $KBYTES)" = "$(sed -n 's/^\([0-9a-f]*\)  kernel.img$/\1/p' "$STOCK/SHA256SUMS")" ] || return 3
	P4FROM=$(sed -n 's/^p4_from=//p' "$STOCK/MANIFEST.txt")
	[ -f "$STOCK/$P4FROM" ] && [ -f "$STOCK/kernel2.img" ] || return 2
}
# p4 mounted read-only from its device (only where it was written: sysfs)
p4_mount() {	# DIR
	mkdir -p "$1"
	mount -t squashfs -o ro "$PDEV4" "$1" 2>/dev/null
}
p4_umount() { umount "$1" 2>/dev/null; }
# image compatibility: match, mismatch or unknown. LIST the image's
# boards, BOARD this printer's device tree: match where the tree names one
# of the image's boards, mismatch where it names another Kiln printer
# (a "flashforge," name), unknown otherwise (stock's 5.10 says only
# ingenic,x2600)
dt_verdict() {	# LIST BOARD
	for _s in $2; do
		case " $1 " in *" $_s "*) echo match; return 0 ;; esac
	done
	for _s in $2; do
		case $_s in flashforge,*) echo mismatch; return 1 ;; esac
	done
	echo unknown
	return 2
}
# the image's boards (device.json's "compatible", the SoC's left out)
# against this printer's device tree: _dtw says why not, or is empty.
# Refused only when the tree is another Kiln printer's board; stock's 5.10
# says only ingenic,x2600, which names none (the codename decides then)
dt_why_not() {	# DEVICE.JSON
	_dtw=
	[ -f "$1" ] || return 0
	_dtl=
	for _s in $(tr -d '\n' < "$1" |
		sed -n 's/.*"compatible": *\[\([^]]*\)\].*/\1/p' |
		sed 's/"[ ,]*"/ /g; s/"//g' | tr -cd 'A-Za-z0-9,._+ -'); do
		case $_s in ingenic,*) ;; *) _dtl="${_dtl:+$_dtl }$_s" ;; esac
	done
	[ -n "$_dtl" ] || return 0
	_dtb=$(tr '\0' ' ' 2>/dev/null < "$C5_DT/compatible" |
		tr -cd 'A-Za-z0-9,._+ -' | sed 's/^ *//; s/ *$//; s/  */ /g')
	[ "$(dt_verdict "$_dtl" "$_dtb")" = mismatch ] &&
		_dtw="an image for $_dtl; this printer's device tree is '$_dtb', another printer's"
	return 0
}
# a Creator 5 main OS root, mounted at DIR: prints why not, or nothing
root_why_not() {
	[ -f "$1/etc/ad5x-release" ] || { echo "no /etc/ad5x-release (not Kiln OS)"; return; }
	[ -e "$1/linuxrc" ] || [ -L "$1/linuxrc" ] || { echo "no /linuxrc"; return; }
	[ -f "$1/etc/ad5x-recovery" ] && { echo "the recovery OS, not the main OS"; return; }
	dt_why_not "$1/etc/kiln/device.json"
	[ -z "$_dtw" ] || { echo "$_dtw"; return; }
	_osr=$1/usr/lib/os-release
	[ -f "$_osr" ] || _osr=$1/etc/os-release
	_cn=$(sed -n 's/^VERSION_CODENAME=//p' "$_osr" 2>/dev/null | head -n 1 | tr -d '"\r'"'")
	[ "$_cn" = Creator5 ] || echo "VERSION_CODENAME '${_cn:-none}', not Creator5 (an image for another printer)"
}
# p3 and p4 hold what step 3 and 4 wrote (set-flag): prints why not
slots_why_not() {
	[ "$(ssha 3 "$KLEN")" = "$KSHA" ] || { echo "p3 doesn't hold p1's kernel"; return; }
	case "$(k kernel_B)" in *"hcrc=ok dcrc=ok"*) ;; *) echo "p3's kernel: $(k kernel_B)"; return ;; esac
	[ "$(k same_kernel)" = yes ] || { echo "the inspector says p1 and p3 differ"; return; }
	_rs=$(st root_size) _rh=$(st root_sha)
	[ -n "$_rs" ] && [ -n "$_rh" ] || { echo "no record of step 4 in $I/state"; return; }
	[ "$(ssha 4 "$_rs")" = "$_rh" ] || { echo "p4 doesn't read back as written in step 4"; return; }
	p4_mount "$T/p4" || { echo "p4 doesn't mount as squashfs"; return; }
	_w=$(root_why_not "$T/p4")
	p4_umount "$T/p4"
	[ -z "$_w" ] || echo "p4: $_w"
}

log "=== Kiln OS installer for the Creator 5 ($mode${check:+, check only}) $(cat "$DIR/VERSION" 2>/dev/null)"
log "disk: $DISK"

# ================================================================ --stock
if [ $mode = stock ]; then
	[ "$(id -u)" = 0 ] || refuse "run as root"
	check_disk
	if [ "$(k boots)" = A ]; then
		log "the flag ('$(k flag)') already starts slot A (stock): nothing written"
		exit 0
	fi
	ask "Point the boot flag at stock (slot A)? The next start is stock."
	flag_write ota:kernel
	inspect
	[ "$(k boots)" = A ] || fail "the inspector reads the flag as slot $(k boots)"
	[ -f "$I/state" ] && st_set state=stock
	log "DONE: flag 'ota:kernel' read back: the next start is stock (slot A). Kiln OS stays in slot B (c5-install.sh --set-flag starts it again)"
	exit 0
fi

check_printer
check_disk
if [ $mode = undo ]; then check_running pending-ok; else check_running; fi

# ================================================================ --set-flag
if [ $mode = flag ]; then
	[ -n "$accept" ] || refuse "the boot flag stays on slot A. docs/creator5/install.md section 5: it is not moved to slot B before a way to write the eMMC from outside has been found on this printer (E2, E3), or the maintainer has decided, with the user present and the backup on hand, to take the risk of a slot B whose stock kernel can't start Kiln OS (no way back then), with E4 and the test boot (step 5) passed. Then: --set-flag --accept-risk"
	case "$(st state)" in
	root-written|flag-set|stock|done) ;;
	*) refuse "steps 1-4 aren't done (state '$(st state)'): run the install first" ;;
	esac
	why=$(slots_why_not)
	[ -z "$why" ] || refuse "slot B isn't as installed: $why. Run the install again"
	log "slot B checked: p3 = p1's kernel, p4 = $(st root_image) ($(st root_size) bytes, read back, mounts)"
	ask "Point the boot flag at slot B (Kiln OS)? From then on every start runs it; see install.md section 5."
	log "== step 6/6: the boot flag"
	flag_write ota:kernel2
	inspect
	[ "$(k boots)" = B ] || fail "the inspector reads the flag as slot $(k boots)"
	st_set state=flag-set
	log "DONE: flag 'ota:kernel2' read back: the next start runs Kiln OS from slot B. Back to stock: c5-install.sh --stock (or from Kiln OS the same)"
	exit 0
fi

# ================================================================ --undo
if [ $mode = undo ]; then
	stock_ok; rc=$?
	case $rc in
	0) ;;
	1) refuse "no saved stock system in $STOCK (SHA256SUMS, MANIFEST.txt): nothing to undo from" ;;
	2) refuse "the saved stock system in $STOCK is damaged or incomplete" ;;
	*) refuse "the saved stock system in $STOCK isn't this printer's slot A" ;;
	esac
	ask "Put the flag, p4 and p3 back as saved in $STOCK?"
	# the flag first: slot B is rewritten below
	if [ "$(k boots)" = B ]; then
		flag_write ota:kernel; log "flag back on slot A"
	fi
	stop_point undo-flag
	src=$STOCK/$P4FROM n=$(fsize "$STOCK/$P4FROM")
	if [ "$(ssha 4 "$n")" = "$(sha "$src")" ]; then
		log "p4 already holds stock's root ($P4FROM)"
	else
		dwrite_last "$src" "$PDEV4" $RBYTES undo-p4
		[ "$(ssha 4 "$n")" = "$(sha "$src")" ] || fail "p4 reads back wrong after the undo"
		log "p4: $P4FROM written back, read back"
	fi
	if [ "$(ssha 3 $KBYTES)" = "$(sha "$STOCK/kernel2.img")" ]; then
		log "p3 already holds the saved kernel2.img"
	else
		dwrite_last "$STOCK/kernel2.img" "$PDEV3" $KBYTES undo-p3
		[ "$(ssha 3 $KBYTES)" = "$(sha "$STOCK/kernel2.img")" ] || fail "p3 reads back wrong after the undo"
		log "p3: kernel2.img written back, read back"
	fi
	inspect --full
	log "now: flag '$(k flag)' (slot $(k boots)); kernel_B $(k kernel_B); root_B $(k root_B)"
	if [ -n "$purge" ]; then
		# the log goes on in C5_TMP (and --log)
		[ "$LOG" = "$T/install.log" ] || cat "$LOG" >> "$T/install.log"
		LOG=$T/install.log
		rm -rf "$STOCK" "$I"
		log "removed $STOCK and $I"
	else
		st_set state=undone
	fi
	log "DONE: undone; the eMMC's slots are as saved in step 1"
	exit 0
fi

# ================================================================ install, --check
st0=$(st state)
case "$st0" in
flag-set)
	[ -n "$retry" ] || refuse "an earlier install set the flag to slot B (state '$st0', $I/install.log), and the printer runs stock again: Kiln OS didn't finish starting, or the flag was put back. To install again anyway: --retry" ;;
'') ;;
*) log "earlier install: state '$st0'; finished steps are checked, not repeated" ;;
esac

# the saved stock system, or what step 1 saves
RB=$(k root_B)
stock_ok; src=$?
case $src in
0) log "step 1: stock already saved in $STOCK (checked)" ;;
1)	case "$RB" in "squashfs used="*sha256=*) ;; *) refuse "slot B's root (p4) isn't a squashfs ($RB): not stock as expected, and it can't be saved for the undo" ;; esac
	RBUSED=$(field "$RB" used) RBSHA=$(field "$RB" sha256)
	if [ "$RBSHA" = "$RSHA" ]; then extra=0 P4FROM=rootfs.squashfs; else extra=$RBUSED P4FROM=rootfs2.squashfs; fi ;;
2) refuse "a saved stock system in $STOCK is damaged or incomplete; move it away (a copy elsewhere) and run again" ;;
*) refuse "the stock system saved in $STOCK isn't this printer's slot A (p1, p2 differ); move it away and run again" ;;
esac

# the image
[ -f "$IMG" ] || refuse "no image $IMG (the Creator 5 build's rootfs.squashfs; --root)"
[ "$(head -c 4 "$IMG")" = hsqs ] || refuse "$IMG is not a squashfs image"
ISIZE=$(fsize "$IMG")
[ "$ISIZE" -le $RBYTES ] || refuse "$IMG is $ISIZE bytes; slot B's root holds $RBYTES"
[ -f "$SUMS" ] || refuse "no $SUMS: the image is checked against it (--sums)"
w=$(grep " \*\{0,1\}\(.*/\)\{0,1\}${IMG##*/}\$" "$SUMS" | head -n 1 | cut -d' ' -f1)
[ -n "$w" ] || refuse "${IMG##*/} isn't listed in $SUMS"
ISHA=$(sha "$IMG")
[ "$ISHA" = "$w" ] || refuse "${IMG##*/} is damaged (sha256 differs from $SUMS)"
mkdir -p "$T/img"
# Its contents (root_why_not) are checked through a loop mount. Stock's
# kernel on a Creator 5 Pro has no loop driver (2026-12-13): then they are
# checked on p4 right after step 4 instead, before the state says
# root-written. A wrong image fails there with the flag still on stock,
# and --undo writes stock's root back; the sha256 above has already tied
# the image to its SHA256SUMS.
later=
if mount -t squashfs -o loop,ro "$IMG" "$T/img" 2>/dev/null; then
	why=$(root_why_not "$T/img")
	rel=$(cat "$T/img/etc/ad5x-release" 2>/dev/null)
	umount "$T/img" 2>/dev/null
	[ -z "$why" ] || refuse "$IMG: $why"
	log "image: $IMG, $ISIZE bytes, sha256 $ISHA (as $SUMS), $rel, Creator5"
elif ! grep -qw loop "$C5_PROC/devices" 2>/dev/null; then
	later=1
	log "image: $IMG, $ISIZE bytes, sha256 $ISHA (as $SUMS); no loop driver in this kernel: its contents are checked on p4 after step 4"
else
	refuse "can't mount $IMG read-only (loop) to check it"
fi

# room on userdata for step 1 (and a margin for the log and state)
need=4096
[ $src = 0 ] || need=$(( need + (RUSED + 2 * KBYTES + extra) / 1024 ))
have=$(free_kb "$U")
[ -n "$have" ] || refuse "can't read the free space of $U"
[ "$have" -ge "$need" ] || refuse "$U has $((have / 1024)) MiB free, needs $((need / 1024)) MiB"
log "space: $U has $((have / 1024)) MiB free, needs about $((need / 1024)) MiB"

if [ "$(ssha 3 "$KLEN")" = "$KSHA" ]; then p3="done"; else p3="write"; fi
if [ "$(ssha 4 "$ISIZE")" = "$ISHA" ]; then p4="done"; else p4="write"; fi

if [ -n "$check" ]; then
	if [ $src = 0 ]; then log "step 1: nothing (stock saved in $STOCK)"
	else
		log "step 1: would save to $STOCK: rootfs.squashfs ($RUSED bytes of p2), kernel.img (p1, $KBYTES bytes), kernel2.img (p3 as it is, $KBYTES bytes)$([ "$P4FROM" = rootfs2.squashfs ] && echo ", rootfs2.squashfs ($RBUSED bytes of p4, which differ from p2's)"), SHA256SUMS, MANIFEST.txt"
	fi
	log "step 2: $([ -d "$I" ] && echo "$I exists (state '${st0:-none}')" || echo "would make $I (state, install.log)")"
	if [ $p3 = "done" ]; then log "step 3: nothing (p3 already holds p1's kernel)"
	else log "step 3: would write p1's kernel ($KLEN bytes, sha256 $KSHA) into p3 ($PDEV3, sector $LBA_K2 of $DNAME), first 4 KiB last"
	fi
	if [ $p4 = "done" ]; then log "step 4: nothing (p4 already holds this image)"
	else log "step 4: would write the image ($ISIZE bytes) into p4 ($PDEV4, sector $LBA_R2 of $DNAME), first 4 KiB last"
	fi
	log "step 5: the test boot from RAM, by hand (printed after step 4)"
	log "step 6: not done by the install (--set-flag --accept-risk; install.md section 5)"
	log "CHECK OK"
	exit 0
fi

ask "Write Kiln OS into slot B (p3, p4)? Stock is saved first; the flag stays on stock."

# ---------------------------------------------------------------- 1. stock saved
log "== step 1/6: saving the stock system"
if [ $src != 0 ]; then
	rm -rf "$STOCK.new"
	mkdir -p "$STOCK.new"
	dread $LBA_R1 "$RUSED" > "$STOCK.new/rootfs.squashfs" || fail "copying p2"
	dread $LBA_K1 $KBYTES > "$STOCK.new/kernel.img" || fail "copying p1"
	sread 3 $KBYTES > "$STOCK.new/kernel2.img" || fail "copying p3"
	files="rootfs.squashfs kernel.img kernel2.img"
	if [ "$P4FROM" = rootfs2.squashfs ]; then
		sread 4 "$RBUSED" > "$STOCK.new/rootfs2.squashfs" || fail "copying p4"
		files="$files rootfs2.squashfs"
	fi
	stop_point s1-copied
	drop_caches
	# shellcheck disable=SC2086  # the names, split on purpose
	( cd "$STOCK.new" && sha256sum $files > SHA256SUMS ) || fail "summing the copies"
	[ "$(sha "$STOCK.new/rootfs.squashfs")" = "$RSHA" ] || fail "p2's copy differs from p2"
	[ "$(sha_n "$STOCK.new/kernel.img" "$KLEN")" = "$KSHA" ] || fail "p1's copy differs from p1"
	{ echo "stock system saved by c5-install.sh, $(now)"
	  echo "disk=$DISK"
	  echo "spl_banner=$(k spl_banner)"
	  echo "flag_hex=$(k flag_hex)"
	  echo "kernel_A=$(k kernel_A)"
	  echo "kernel_B=$(k kernel_B)"
	  echo "root_A=$(k root_A)"
	  echo "root_B=$RB"
	  echo "p4_from=$P4FROM"
	  cat "$C5_ROOT/etc/ota_info" 2>/dev/null; true; } > "$STOCK.new/MANIFEST.txt"
	sync; drop_caches
	( cd "$STOCK.new" && sha256sum -c SHA256SUMS >/dev/null 2>&1 ) || fail "the copies don't read back (sha256sum -c)"
	mv "$STOCK.new" "$STOCK" && sync || fail "renaming $STOCK.new"
	log "stock saved: $(tr '\n' ' ' < "$STOCK/SHA256SUMS")"
else
	log "stock already saved"
fi
stop_point s1-done

# ---------------------------------------------------------------- 2. state, log
log "== step 2/6: install state and log in $I"
if [ ! -d "$I" ]; then
	mkdir -p "$I" || fail "making $I"
	cat "$LOG" >> "$I/install.log" && rm -f "$LOG"
	LOG=$I/install.log
fi
st_set state=prepared
stop_point s2-done

# ---------------------------------------------------------------- 3. p3
log "== step 3/6: p1's kernel into p3"
if [ $p3 = "done" ]; then
	log "p3 already holds p1's kernel"
else
	head -c "$KLEN" "$STOCK/kernel.img" > "$T/kernel" || fail "reading the saved kernel"
	[ "$(sha "$T/kernel")" = "$KSHA" ] || fail "the saved kernel differs from p1"
	dwrite_last "$T/kernel" "$PDEV3" $KBYTES s3
	rm -f "$T/kernel"
	[ "$(ssha 3 "$KLEN")" = "$KSHA" ] || fail "p3 reads back wrong (the flag is on stock; run again, or --undo)"
fi
inspect --full
case "$(k kernel_B)" in *"hcrc=ok dcrc=ok"*) ;; *) fail "p3's kernel: $(k kernel_B)" ;; esac
[ "$(k same_kernel)" = yes ] || fail "the inspector says p1 and p3 differ"
st_set state=kernel2-written
log "p3: $(k kernel_B), same as p1"

# ---------------------------------------------------------------- 4. p4
log "== step 4/6: the image into p4"
if [ $p4 = "done" ]; then
	log "p4 already holds this image"
else
	dwrite_last "$IMG" "$PDEV4" $RBYTES s4
	got=$(ssha 4 "$ISIZE")
	[ "$got" = "$ISHA" ] || fail "p4 reads back $got, the image is $ISHA (the flag is on stock; run again, or --undo)"
fi
[ "$(sread 4 4)" = hsqs ] || fail "no squashfs magic in p4"
p4_mount "$T/p4" || fail "p4 doesn't mount as squashfs after writing"
why=$(root_why_not "$T/p4")
[ -n "$later" ] && rel=$(cat "$T/p4/etc/ad5x-release" 2>/dev/null)
p4_umount "$T/p4"
[ -z "$why" ] || fail "p4 after writing: $why (the flag is on stock; --undo writes stock's root back)"
st_set state=root-written root_size="$ISIZE" root_sha="$ISHA" root_image="${IMG##*/}"
log "p4: $ISIZE bytes, read back, mounts: $rel"

# ---------------------------------------------------------------- 5. test boot
log "== step 5/6: the test boot (by hand, writes nothing)"
cat <<EOF | tee -a "$LOG"
Start Kiln's 6.6 from RAM on the root just written, without the flag:
  sh /media/kiln-c5/chainload-c5.sh stage root=/dev/mmcblk0p4 ad5x.noslot
  sh /media/kiln-c5/chainload-c5.sh go
(the bring-up kit on a stick, docs/creator5/bring-up.md). Kiln OS should
come up from p4 as in bring-up run 8. A power cycle returns to stock.
EOF
log "== step 6/6: the boot flag: NOT moved (still '$(k flag)', stock)"
log "It is moved only under docs/creator5/install.md section 5's rule: c5-install.sh --set-flag --accept-risk"
log "DONE: steps 1-4. Undo: c5-install.sh --undo [--purge]"
exit 0
