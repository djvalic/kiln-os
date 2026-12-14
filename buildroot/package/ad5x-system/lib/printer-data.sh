# The AD5X's own steps in /data's setup (S05ad5x-data, kiln-system),
# sourced by it when this file is in the image (ad5x-system: the AD5X's
# only). S05ad5x-data calls each hook at its place in the setup; $1 is the
# printer_data folder. Without this file the hooks do nothing and stock's
# usershare mounts with ro,noload (docs/layers.md).

# Stock's usershare: journal replay allowed (the AD5X's own partition)
# shellcheck disable=SC2034 # read by S05ad5x-data, which sources this
KILN_DATA_USERSHARE_OPTS=ro

# usershare mounted at /tmp/usershare: per-printer calibration from the
# stock settings file, once; stock defaults without it.
kiln_data_from_stock() {
	if [ ! -e $1/config/unit.cfg ] && [ -f /tmp/usershare/config/Adventurer5M.json ]; then
		ad5x-unit-cfg /tmp/usershare/config/Adventurer5M.json \
			-o $1/config/unit.cfg
	fi
}

# Before the first-boot copies of the image's defaults.
kiln_data_before_defaults() {
	# An old full printer.cfg (before the defaults moved into the image):
	# keep it and the old ifs.cfg as a backup, carry the SAVE_CONFIG block
	# (bed mesh etc.) over to the new short printer.cfg. Another printer's
	# printer.cfg never includes ad5x.cfg, and it is the owner's own, kept
	# as it is (docs/devices.md, "Klipper config").
	cfg=$1/config/printer.cfg
	if [ -f $cfg ] && ! grep -q '/usr/share/ad5x/config/ad5x.cfg' $cfg; then
		# Numbered: the clock isn't set yet this early in boot.
		n=1
		while [ -e $1/config/backup-full-config-$n ]; do n=$((n + 1)); done
		bk=$1/config/backup-full-config-$n
		mkdir -p $bk
		mv $cfg $bk/printer.cfg
		[ -f $1/config/ifs.cfg ] && mv $1/config/ifs.cfg $bk/ifs.cfg
		cp /usr/share/ad5x/defaults/printer.cfg $cfg
		sed -n '/^#\*# <-* SAVE_CONFIG/,$p' $bk/printer.cfg >> $cfg
		echo "ad5x-data: printer.cfg converted (old copy in ${bk##*/})"
	fi
	# Plugins (docs/plugins.md): which are on lives in the printer's own
	# plugins.cfg, written once and never changed by the system after
	# that. It starts from the image's default (zmod-compat, nopoop). A
	# printer coming from zMod also gets the counterparts of zMod plugins
	# it used, read from zMod's files on this partition: bambufy (enabled,
	# or installed once: bambufy_* save variables) -> bambufy-compat.
	# zMod's recommend is not carried over: it changes the probe speed,
	# which moves the calibrated Z offset (ENABLE_PLUGIN NAME=recommend,
	# then re-run the Z offset step).
	pl=$1/config/plugins.cfg
	if [ ! -e $pl ] && [ -f /usr/share/ad5x/defaults/plugins.cfg ]; then
		zm=/data/config/mod_data
		cp /usr/share/ad5x/defaults/plugins.cfg $pl
		if grep -qs 'plugins/bambufy/' $zm/plugins.cfg \
				|| grep -qs '^bambufy_' $zm/variables.cfg; then
			echo '[include /usr/share/ad5x/plugins/bambufy-compat/plugi[n].cfg]' >> $pl
		fi
		echo "ad5x-data: plugins.cfg created"
	fi
}

# After the first-boot copies: the editable macros (macros/*.cfg,
# docs/config-layout.md): copied when missing; an update with a changed
# template replaces them, keeping an edited copy as <name>.cfg.bak-<date>
# (config-updates.txt, CONFIG_BACKUPS in Klipper).
kiln_data_after_defaults() {
	ad5x-config-templates /usr/share/ad5x/defaults $1/config
}
