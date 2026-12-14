# The AD5X's own steps in S07ad5x-board (flashforge-x2600), sourced by it
# when this file is in the image (ad5x-system: the AD5X's only). Without it
# a printer gets no heartbeat and, on Flashforge's kernel, nothing at all,
# as stock's board tools are the AD5X's (docs/layers.md,
# docs/creator5/start-scripts.md). Uses S07ad5x-board's SYS.

# sysfs GPIO number of PC11: base of the chip labelled GPC + 11
pc11_sysfs() {
	for c in $SYS/class/gpio/gpiochip*; do
		# GPC on 6.6, GPIOC on mainline
		case "$(cat $c/label 2>/dev/null)" in
		GPC|GPIOC) echo $(( $(cat $c/base) + 11 )); return 0 ;;
		esac
	done
	return 1
}

# Our kernel, before the logo: the board heartbeat, PC11 toggled every
# second (stock sys_start.sh), through sysfs GPIO.
kiln_board_heartbeat() {
	if n=$(pc11_sysfs); then
		[ -d $SYS/class/gpio/gpio$n ] || echo $n > $SYS/class/gpio/export
		echo out > $SYS/class/gpio/gpio$n/direction
		( while true; do
			echo 0 > $SYS/class/gpio/gpio$n/value; sleep 1
			echo 1 > $SYS/class/gpio/gpio$n/value; sleep 1
		done ) &
		ad5x-bootlog "  heartbeat started (gpio$n)"
	else
		echo "board: no GPC gpiochip: no heartbeat"
	fi
}

# Flashforge's kernel: stock's tools (from this printer's firmware,
# /data/ad5x/vendor; see ad5x-vendor and S06ad5x-modules; /usr/bin/cmd_*
# are wrappers): the heartbeat, then the display: framebuffer enabled, the
# boot logo shown (/data/ad5x/logo.jpg if it exists, else
# /usr/share/ad5x/logo.jpg, 800x480 JPEG), backlight on (stock
# S10jpeg_display_shell).
kiln_board_stock() {
	ad5x-vendor dir tools >/dev/null || {
		echo "board: no stock board tools (ad5x-vendor status): no heartbeat, no logo"
		ad5x-bootlog "  no board tools"; return 0; }
	( while true; do
		cmd_gpio set_func pc11 output0 >/dev/null 2>&1
		sleep 1
		cmd_gpio set_func pc11 output1 >/dev/null 2>&1
		sleep 1
	done ) &
	ad5x-bootlog "  heartbeat started"
	if [ -e /dev/fb0 ]; then
		cmd_fb enable /dev/fb0 >/dev/null 2>&1 &
		logo=/usr/share/ad5x/logo.jpg
		[ -f /data/ad5x/logo.jpg ] && logo=/data/ad5x/logo.jpg
		cmd_jpeg_display $logo >/dev/null 2>&1
		sleep 0.5
		echo 1 > /sys/class/backlight/backlight_gpio0/brightness 2>/dev/null
		ad5x-bootlog "  display enabled, logo $logo"
	fi
}
