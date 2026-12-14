################################################################################
#
# ad5x-system
#
################################################################################

# The Flashforge AD5X's own start-up on top of kiln-system and
# flashforge-x2600: the eboard, the IFS, the boards' Klipper firmware and
# its flashing, the stock files' copy and restore, the TSC2007's touch
# units (docs/layers.md).
AD5X_SYSTEM_VERSION = 1
AD5X_SYSTEM_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/ad5x-system
AD5X_SYSTEM_SITE_METHOD = local
AD5X_SYSTEM_LICENSE = GPL-3.0
AD5X_SYSTEM_TOOLS = $(BR2_EXTERNAL_AD5X_PATH)/../tools

define AD5X_SYSTEM_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(AD5X_SYSTEM_TOOLS)/boot_eboard.py \
		$(TARGET_DIR)/usr/bin/boot_eboard
	$(INSTALL) -D -m 0755 $(AD5X_SYSTEM_TOOLS)/mcu_version.py \
		$(TARGET_DIR)/usr/bin/ad5x-mcu-version
	ln -sf ad5x-flash-iap $(TARGET_DIR)/usr/bin/ad5x-flash-ifs
	ln -sf ad5x-flash-iap $(TARGET_DIR)/usr/bin/ad5x-flash-eboard
	$(INSTALL) -D -m 0755 $(AD5X_SYSTEM_TOOLS)/flash_n32.py \
		$(TARGET_DIR)/usr/bin/ad5x-flash-n32
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-mcu $(TARGET_DIR)/usr/bin/ad5x-mcu
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-fb-progress $(TARGET_DIR)/usr/bin/ad5x-fb-progress
	$(AD5X_SYSTEM_INSTALL_MCU_FIRMWARE)
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-touch-units \
		$(TARGET_DIR)/usr/bin/ad5x-touch-units
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-restore-stock \
		$(TARGET_DIR)/usr/bin/ad5x-restore-stock
	# the stock files' copy on usershare (S99ad5x-stock-copy); the recovery
	# image installs it too (Save files to USB)
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-stock-copy \
		$(TARGET_DIR)/usr/bin/ad5x-stock-copy
	# The AD5X's own steps in /data's setup (S05ad5x-data's hooks)
	$(INSTALL) -D -m 0644 $(@D)/lib/printer-data.sh \
		$(TARGET_DIR)/usr/lib/ad5x/printer-data.sh
	# and in S07ad5x-board's (the heartbeat, stock's board tools)
	$(INSTALL) -D -m 0644 $(@D)/lib/board.sh $(TARGET_DIR)/usr/lib/ad5x/board.sh
	for f in $(@D)/init.d/S*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/etc/init.d/$$(basename $$f) \
			|| exit 1; \
	done
endef

# The boards' Klipper firmware this image is tested against
# (klipper/mcu-dicts/FLASHED, built by tools/build_mcu.sh); ad5x-mcu flashes
# it when a board runs anything else. Plus its screens (and progress/, the
# pieces ad5x-fb-progress draws over mcu-updating.jpg). The IFS (filament
# unit) has its own version (klipper/mcu-dicts/FLASHED_IFS), so a new IFS
# build does not reflash the mainboard or eboard.
AD5X_SYSTEM_MCU_VERSION = $(strip $(shell cat $(BR2_EXTERNAL_AD5X_PATH)/../klipper/mcu-dicts/FLASHED))
AD5X_SYSTEM_MCU_DIR = $(BR2_EXTERNAL_AD5X_PATH)/../klipper/mcu-firmware/$(AD5X_SYSTEM_MCU_VERSION)
AD5X_SYSTEM_IFS_VERSION = $(strip $(shell cat $(BR2_EXTERNAL_AD5X_PATH)/../klipper/mcu-dicts/FLASHED_IFS))
AD5X_SYSTEM_IFS_DIR = $(BR2_EXTERNAL_AD5X_PATH)/../klipper/mcu-firmware/$(AD5X_SYSTEM_IFS_VERSION)
define AD5X_SYSTEM_INSTALL_MCU_FIRMWARE
	cd $(AD5X_SYSTEM_MCU_DIR) && sha256sum -c --quiet SHA256SUMS
	cd $(AD5X_SYSTEM_IFS_DIR) && sha256sum -c --quiet SHA256SUMS
	mkdir -p $(TARGET_DIR)/usr/share/ad5x/mcu
	cp $(AD5X_SYSTEM_MCU_DIR)/mainboard.bin $(AD5X_SYSTEM_MCU_DIR)/eboard.hex \
		$(AD5X_SYSTEM_MCU_DIR)/SHA256SUMS $(TARGET_DIR)/usr/share/ad5x/mcu/
	cp $(AD5X_SYSTEM_IFS_DIR)/ifs.hex $(TARGET_DIR)/usr/share/ad5x/mcu/
	cp $(AD5X_SYSTEM_IFS_DIR)/SHA256SUMS $(TARGET_DIR)/usr/share/ad5x/mcu/SHA256SUMS.ifs
	echo $(AD5X_SYSTEM_MCU_VERSION) > $(TARGET_DIR)/usr/share/ad5x/mcu/VERSION
	echo $(AD5X_SYSTEM_IFS_VERSION) > $(TARGET_DIR)/usr/share/ad5x/mcu/IFS_VERSION
	python3 $(AD5X_SYSTEM_TOOLS)/make_install_screens.py --boards \
		$(TARGET_DIR)/usr/share/ad5x/screens >/dev/null
endef

$(eval $(generic-package))
