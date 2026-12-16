# Stock's IFS step in its board update (issue #124), shared by the three
# places that arm stock's board update (Update and UpdateM in its control
# folder on usershare): ad5x-mcu (main OS), ad5x-restore-stock and
# ad5x-return-stock (recovery OS). BusyBox sh.
#
# Stock's run.sh writes the eboard, the mainboard and then the IFS
# (ifsF37, then IFSCommand ifs.hex), the IFS step only when IFSCommand is
# in the control folder.
# - The IFS on Flashforge's firmware (Kiln OS writes the IFS only when the
#   Klipper IFS is switched on: Settings > Devices > IFS firmware,
#   ifs-klipper.enable): the step isn't needed and only risks the IFS:
#   IFSCommand sends a frame again after a late reply, and a frame written
#   twice left an IFS with a broken application that still passed its
#   bootloader's check (docs/ad5x/mcu-flashing.md, "A lost frame ACK").
#   Arming renames IFSCommand in the control folder to IFSCommand.kiln-skip,
#   so run.sh skips the IFS.
# - The IFS set to Kiln's Klipper firmware: the step is how stock puts its
#   own IFS firmware back (Kiln's IFS build takes ifsF37's F37, MCU patch
#   0007), so IFSCommand stays, or is put back. The ways back to stock from
#   the main OS ask for Settings > Devices > IFS firmware: Stock first
#   (Kiln's own flasher, which resends a frame only after a NAK).
# Stock's own IFS update (Machine Info) uses the copies in the control
# folder's parent, which stay, and a stock firmware update from a USB stick
# writes a whole new control folder. md5sum.list is checked only on a freshly
# unpacked update (flashforge_init.sh), never on the installed folder.

STOCK_IFS_SKIP=IFSCommand.kiln-skip

# stock_ifs_klipper_on DATA: 0 when the IFS is set to run Kiln's Klipper
# firmware (DATA/ad5x/ifs-klipper.enable; ad5x-mcu removes it once
# Flashforge's firmware is back on the IFS)
stock_ifs_klipper_on() {
	[ -f "$1/ad5x/ifs-klipper.enable" ]
}

# stock_ifs_skip DIR DATA: stock's IFS step in control folder DIR off, or on
# while the IFS is set to Kiln's Klipper firmware (DATA as for
# stock_ifs_klipper_on; none: taken as off). Prints what it did (nothing
# when DIR has no IFS tool at all); 0 when the step is as wanted, 1 when it
# couldn't be changed
stock_ifs_skip() {
	if [ -n "${2:-}" ] && stock_ifs_klipper_on "$2"; then
		if [ ! -f "$1/IFSCommand" ] && [ -f "$1/$STOCK_IFS_SKIP" ]; then
			mv -f "$1/$STOCK_IFS_SKIP" "$1/IFSCommand" || {
				echo "couldn't put stock's IFS step back (${1##*/}/$STOCK_IFS_SKIP): stock leaves Kiln's Klipper firmware on the IFS"
				return 1
			}
		fi
		[ -f "$1/IFSCommand" ] &&
			echo "stock's IFS step left on (${1##*/}): the IFS is set to Kiln's Klipper firmware, stock's update writes its own back"
		return 0
	fi
	if [ -f "$1/IFSCommand" ]; then
		if mv -f "$1/IFSCommand" "$1/$STOCK_IFS_SKIP"; then
			echo "stock's IFS step off (${1##*/}/IFSCommand -> $STOCK_IFS_SKIP): stock leaves the IFS firmware as it is"
			return 0
		fi
		echo "couldn't switch stock's IFS step off (${1##*/}/IFSCommand): stock writes the IFS again at its board update"
		return 1
	fi
	[ -f "$1/$STOCK_IFS_SKIP" ] && echo "stock's IFS step already off (${1##*/})"
	return 0
}

# The main OS's refusal (ad5x-restore-stock; ad5x-boot-recovery has the same
# text literally, for Moonraker's reason "ifs_klipper") and the recovery
# OS's note
# shellcheck disable=SC2034 # used by the scripts that source this file
STOCK_IFS_KLIPPER_MSG="the IFS is set to Kiln's Klipper firmware: switch it to Stock first (Settings > Devices > IFS firmware)"
# shellcheck disable=SC2034
STOCK_IFS_KLIPPER_NOTE="the IFS is set to Kiln's Klipper firmware: stock's board update writes Flashforge's IFS firmware back at its first start (the safer way: in Kiln OS, Settings > Devices > IFS firmware: Stock, before the return)"
