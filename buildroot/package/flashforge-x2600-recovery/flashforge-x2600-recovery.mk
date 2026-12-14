################################################################################
#
# flashforge-x2600-recovery
#
################################################################################

# The recovery OS on Flashforge's X2600 printers (docs/recovery-os.md,
# docs/layers.md), on top of kiln-recovery: the shell helpers for the
# X2600's partitions, slots and boot flag (lib/recovery.sh, which
# kiln-recovery's tools use too), the slot B install script, booting the
# main OS, the eMMC restore, Kiln's boot loader's installer, the pins held
# in recovery, and Flashforge's update format. What is the printer's own
# is in its board/PRINTER-recovery folder (the AD5X's S07ad5x-board and
# Return to Flashforge firmware; the Creator 5's kernel chainload).
FLASHFORGE_X2600_RECOVERY_VERSION = 1
FLASHFORGE_X2600_RECOVERY_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/flashforge-x2600-recovery
FLASHFORGE_X2600_RECOVERY_SITE_METHOD = local
FLASHFORGE_X2600_RECOVERY_LICENSE = GPL-3.0
# Shared with the main OS, installed from its sources unchanged: the stock
# driver loader, the vendor files helper (ad5x-vendor, /usr/bin/cmd_*),
# the slot, kernel, boot loader and memory helpers (docs/layers.md)
FLASHFORGE_X2600_RECOVERY_FF = $(BR2_EXTERNAL_AD5X_PATH)/package/flashforge-x2600
FLASHFORGE_X2600_RECOVERY_AD5X = $(BR2_EXTERNAL_AD5X_PATH)/package/ad5x-system
# ad5x-ff-decrypt (Return to Flashforge firmware: a Flashforge AD5X-*.tgz
# from a USB stick) uses mbedTLS's MD5 and DES, which SWUpdate brings
FLASHFORGE_X2600_RECOVERY_DEPENDENCIES = mbedtls

define FLASHFORGE_X2600_RECOVERY_BUILD_CMDS
	$(TARGET_CC) $(TARGET_CFLAGS) -Wall -O2 -o $(@D)/ad5x-ff-decrypt \
		$(@D)/src/ad5x-ff-decrypt.c $(TARGET_LDFLAGS) -lmbedcrypto
endef

define FLASHFORGE_X2600_RECOVERY_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/ad5x-ff-decrypt $(TARGET_DIR)/usr/bin/ad5x-ff-decrypt
	$(INSTALL) -D -m 0644 $(@D)/lib/recovery.sh \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/recovery.sh
	$(INSTALL) -D -m 0755 $(@D)/swupdate/ad5x-slot-b.sh \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/ad5x-slot-b.sh
	for f in $(@D)/bin/*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/usr/bin/$$(basename $$f) \
			|| exit 1; \
	done
	for f in $(@D)/init.d/S*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/etc/init.d/$$(basename $$f) \
			|| exit 1; \
	done
	# A copy of the stock files on a USB stick (Return to Flashforge
	# firmware's Save files to USB)
	$(INSTALL) -D -m 0755 $(FLASHFORGE_X2600_RECOVERY_AD5X)/bin/ad5x-stock-copy \
		$(TARGET_DIR)/usr/bin/ad5x-stock-copy
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_RECOVERY_FF)/lib/slot.sh \
		$(TARGET_DIR)/usr/lib/ad5x/slot.sh
	# Stock's IFS step off when its board update is armed (issue #124);
	# the AD5X's ad5x-return-stock and ad5x-restore-stock read it
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_RECOVERY_FF)/lib/stock-ifs.sh \
		$(TARGET_DIR)/usr/lib/ad5x/stock-ifs.sh
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_RECOVERY_FF)/lib/kernel.sh \
		$(TARGET_DIR)/usr/lib/ad5x/kernel.sh
	# Kiln's own boot loader (ad5x-bootloader-install, ad5x-return-stock);
	# memory.sh: the board's RAM for its bl_variant (ad5x.ram=)
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_RECOVERY_FF)/lib/bootloader.sh \
		$(TARGET_DIR)/usr/lib/ad5x/bootloader.sh
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_RECOVERY_FF)/lib/memory.sh \
		$(TARGET_DIR)/usr/lib/ad5x/memory.sh
	$(FLASHFORGE_X2600_INSTALL_VENDOR_SUPPORT)
	$(INSTALL) -D -m 0755 $(FLASHFORGE_X2600_RECOVERY_FF)/init.d/S06ad5x-modules \
		$(TARGET_DIR)/etc/init.d/S06ad5x-modules
endef

$(eval $(generic-package))
