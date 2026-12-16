#!/bin/sh
# Creator 5 bring-up: start Kiln OS's own root (from the USB stick) safely.
#
# Run by the bring-up initramfs (c5-init.c) as PID 1 inside Kiln OS's root:
#   c5.root=kiln-root.squashfs c5.stick=/media c5.init=/media/kiln-c5/kiln-pre-init.sh
# The root is Kiln OS's AD5X image, unchanged and read-only. Before its init
# runs, this makes it safe on a Creator 5 whose eMMC still holds stock:
#
#  - /data is kiln-c5/data.img on the stick (ext4, loop), not stock's userdata;
#  - the scripts that write the eMMC or drive the AD5X's MCU pins are replaced
#    by "exit 0" (a bind mount over each): the boot slot and flag, the recovery
#    installers, the update agent, the MCU start and flashing. A Creator 5
#    image with lib/printer.sh (VERSION_CODENAME Creator5) skips all eight
#    itself (docs/creator5/start-scripts.md), and also S07ad5x-board's PC11
#    heartbeat: there the stubs are belt and braces. They stay for older
#    images and the AD5X's image (VERSION_CODENAME AD5X), which run
#    everything. S35ad5x-sound (the buzzer, on both printers) is not
#    stubbed on a Creator 5 image that runs it. The update agent is the
#    exception in an image with its device mode
#    (/usr/lib/kiln/device/root-agent, from device.toml [kiln] root_agent =
#    true; never in the AD5X's image): there it runs, as plugins need it
#    (root scripts, Moonraker's restarts), and answers nothing of the
#    AD5X's (docs/devices.md "Root agent"); in every other image it is
#    stubbed;
#  - every start-up script that mounts stock's partitions read-only gets
#    noload there (no journal replay can write): patched copies, bound over;
#  - Wi-Fi: stock's networks into /data/ad5x/wpa_supplicant.conf, with the
#    disabled=1 that stock clears at run time removed;
#  - the hardware watchdog the initramfs armed is petted: by Kiln's own
#    S05ad5x-watchdog (Kiln OS 1.x), else by a busybox watchdog started here.
#
# The MCU serial ports are off in the bring-up device tree in any case.
STICK=/media
DIR=$STICK/kiln-c5
W=/mnt			# tmpfs for the stubs and patched copies (outside /run, /tmp)

mount -o remount,rw $STICK 2>/dev/null
mkdir -p $DIR/log
LOG=$DIR/log/kiln-pre-$(date +%s).txt
exec >>$LOG 2>&1
echo "kiln-pre-init: $(cat /etc/ad5x-release 2>/dev/null), kernel $(uname -r)"

# Kiln OS 1.x feeds the watchdog itself (S05ad5x-watchdog, a few seconds
# into rcS, well within the initramfs's 60 s); older images don't
if [ ! -e /etc/init.d/S05ad5x-watchdog ]; then
	watchdog -T 60 -t 10 /dev/watchdog && echo "watchdog petted"
fi

mount -t tmpfs -o mode=0755 tmpfs $W
printf '#!/bin/sh\nexit 0\n' > $W/stub
chmod 755 $W/stub

# The scripts lib/printer.sh's ad5x_only skips (or, for S07, partly skips)
# off the AD5X, in images that have it; stubbed here for those that don't.
# S07ad5x-board toggles PC11 every second (the AD5X's heartbeat): on the
# Creator 5 PC11 is a GPIO regulator stock holds low; lib/printer.sh skips
# it on a Creator5 image, stubbed here for images without that check.
# S35ad5x-sound: the buzzer on PC12, PWM 13, the same on both printers;
# Creator 5 images from 2026-12-13 mux the pin and run it. Older images
# (and the AD5X's) get the stub.
# S68ad5x-update-agent: not in an image with the agent's device mode
# marker (lib/printer.sh kiln_root_agent): there it answers only the
# plugins' root scripts, Moonraker's restart and an install, which the
# image has no installer for. Every other image gets the stub.
KILN_PRINTER=
[ -f /usr/lib/ad5x/printer.sh ] && . /usr/lib/ad5x/printer.sh
for s in S00ad5x-kernel S01ad5x-tryboot S07ad5x-board S35ad5x-sound \
	 S60ad5x-eboard S68ad5x-update-agent \
	 S99ad5x-booted S99ad5x-install-recovery S99ad5x-update-recovery \
	 S99ad5x-stock-copy; do
	if [ $s = S68ad5x-update-agent ] && [ -e /usr/lib/kiln/device/root-agent ] &&
	   grep -q '^kiln_root_agent()' /usr/lib/ad5x/printer.sh 2>/dev/null; then
		echo "not stubbed: $s (the image has its device mode)"
		continue
	fi
	# A Creator 5 image whose S35ad5x-sound has no printer gate (the buzzer)
	if [ $s = S35ad5x-sound ] && [ "$KILN_PRINTER" = creator5 ] &&
	   ! grep -q ad5x_only /etc/init.d/$s 2>/dev/null; then
		echo "not stubbed: $s (Creator 5 image: the buzzer)"
		continue
	fi
	[ -e /etc/init.d/$s ] && mount --bind $W/stub /etc/init.d/$s && echo "stubbed $s"
done

for f in /etc/init.d/S*; do
	grep -q 'mount -t ext4 -o ro ' $f || continue
	s=${f##*/}
	sed 's/mount -t ext4 -o ro /mount -t ext4 -o ro,noload /g' $f > $W/$s
	chmod 755 $W/$s
	mount --bind $W/$s $f && echo "noload: $s"
done

# /data from the stick
loop=$(losetup -f)
losetup $loop $DIR/data.img && mount -t ext4 -o noatime $loop /data \
	&& echo "/data: $loop ($DIR/data.img)" || echo "no /data image: S05 would use tmpfs"
grep -q ' /data ' /proc/mounts || mount -t tmpfs tmpfs /data
mkdir -p /data/ad5x/ssh
chown -R 0:0 /data/ad5x/ssh && chmod 700 /data/ad5x/ssh
touch /data/ad5x/mcu.disable

# Wi-Fi: stock's networks, every one enabled
conf=/data/ad5x/wpa_supplicant.conf
if [ ! -f $conf ]; then
	for u in /sys/class/block/*/uevent; do
		grep -qx "PARTNAME=usershare" $u || continue
		mkdir -p $W/us
		mount -t ext4 -o ro,noload "/dev/$(sed -n 's/^DEVNAME=//p' $u)" $W/us || continue
		{
			echo "ctrl_interface=/var/run/wpa_supplicant"
			echo "update_config=1"
			sed -n '/^[[:space:]]*network[[:space:]]*=/,$p' $W/us/wifi/wpa_supplicant.conf |
				sed '/^[[:space:]]*disabled=1/d'
		} > $conf
		chmod 600 $conf
		umount $W/us
		echo "wifi: stock's networks to $conf"
	done
fi

echo "kiln-pre-init: starting Kiln OS's init"
sync
exec </dev/console >/dev/console 2>&1
exec /sbin/init
