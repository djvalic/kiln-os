#!/bin/sh
# Boot the Creator 5 Pro bring-up kernel from RAM, from the running stock 5.10
# kernel, without writing the eMMC or the boot flag. Run on the printer as root.
#
#   chainload-c5.sh stage     load chainload.ko and stage $DIR/xImage (harmless)
#   chainload-c5.sh go        stop stock and jump (no return; SSH drops)
#   chainload-c5.sh unstage   rmmod chainload
#   chainload-c5.sh cmdline   print the command line it passes
#
# IMAGE=FILE stages another kernel (default $DIR/xImage; xImage-mcu: the
# build with the MCU boards' serial ports, MCU=1).
#
# Files on the USB stick, $DIR (default /media/kiln-c5): chainload.ko (the
# AD5X's module: same stock kernel ABI, see docs/creator5pro/bring-up.md),
# xImage (BOARD=creator5pro build.sh), root.squashfs (mkroot.sh).
#
# The bring-up kernel's device tree has the MCU serial ports off: no motor or
# heater can be reached from it. Its root is root.squashfs on the stick,
# read-only. Its /init arms the hardware watchdog: if the new system doesn't
# come up, the board resets into stock within about a minute. A clean way back
# is "reboot" over SSH, or a power cycle.
DIR=${DIR:-/media/kiln-c5}
# This unit: 256 MiB. Stock gives Linux 236 MiB and keeps 16 MiB at
# 0x0ec00000 for its media drivers; the bring-up kernel takes them (252 MiB),
# as Kiln's AD5X kernels do. rtos_size stays for the RISC-V core's 4 MiB.
CMDLINE_BASE="console=ttyS0,115200n8 console=tty0 fbcon=rotate:3 loglevel=8 mem=252M@0x0 rtos_size=4M@0xfc00000 lpj=11476992 rdinit=/init"

die() { echo "chainload-c5: $*" >&2; exit 1; }

stage() {
	img=${IMAGE:-$DIR/xImage}
	[ "$(uname -r)" = "5.10.186+" ] || die "expects the stock 5.10.186+ kernel, not $(uname -r)"
	[ -f "$DIR/chainload.ko" ] || die "no $DIR/chainload.ko"
	[ -f "$img" ] || die "no image $img"
	[ -f "$DIR/root.squashfs" ] || die "no $DIR/root.squashfs (the new kernel needs it)"
	grep -q '^chainload ' /proc/modules && die "already staged (unstage first)"
	krp=$(sed -n 's/^\([0-9a-f]*\) T kernel_restart_prepare$/\1/p' /proc/kallsyms)
	[ -n "$krp" ] || die "kernel_restart_prepare not in /proc/kallsyms"
	# One argument, no quotes of our own: stock's busybox 1.31 insmod quotes a
	# value with spaces itself, and mangles quotes passed to it (the AD5X's
	# chainload.sh passes them for Kiln's busybox)
	insmod "$DIR/chainload.ko" image="$img" krp=0x$krp \
		"cmdline=$CMDLINE_BASE $*" || die "insmod failed (dmesg | tail)"
	dmesg | grep 'chainload:' | tail -40
	echo "staged. Next: chainload-c5.sh go"
}

go_now() {
	exec >/dev/console 2>&1 </dev/null
	echo "chainload-c5: stopping stock"
	# The stock app and Klipper first: with the host gone the MCUs shut
	# their outputs (heaters, motors) off
	killall firmwareExe sys_start.sh wpa_cli 2>/dev/null
	pkill -f klippy.py 2>/dev/null || killall python3 2>/dev/null
	killall mjpg_streamer ffmpeg 2>/dev/null
	sleep 2
	# USB and Wi-Fi do DMA into RAM: the network first (8821cu sits on USB
	# and crashes from a stale timer if its host goes away under it)
	# The stick goes away with USB: read-only first (only read from it)
	sync
	mount -o remount,ro /media 2>/dev/null
	killall wpa_supplicant 2>/dev/null
	for i in wlan0 wlan1; do ip link set $i down 2>/dev/null; done
	rmmod 8821cu 2>/dev/null
	for d in 13500000.otg 13540000.usb; do
		[ -e /sys/bus/platform/drivers/dwc2/$d ] &&
			echo $d > /sys/bus/platform/drivers/dwc2/unbind
	done
	for c in /sys/devices/system/cpu/cpu[1-9]*/online; do
		[ -f "$c" ] && echo 0 > "$c"
	done
	sync
	for m in /usr/data /usr/prog /etc; do mount -o remount,ro $m 2>/dev/null; done
	sync
	echo "chainload-c5: jumping"
	echo 1 > /sys/module/chainload/parameters/go
	echo "chainload-c5: jump refused; reboot to recover"
}

case "$1" in
stage) shift; stage "$@" ;;
go)
	grep -q '^chainload ' /proc/modules || die "not staged"
	echo "chainload-c5: going; SSH drops. The bring-up system answers on SSH (key login) when up."
	setsid sh "$0" go-now >/dev/null 2>&1 </dev/null &
	;;
go-now) go_now ;;
unstage) rmmod chainload ;;
cmdline) echo "$CMDLINE_BASE" ;;
*) sed -n '2,19p' "$0"; exit 2 ;;
esac
