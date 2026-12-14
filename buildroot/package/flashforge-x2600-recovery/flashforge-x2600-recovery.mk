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
	$(FLASHFORGE_X2600_RECOVERY_INSTALL_KERNEL66)
endef

# An image that carries Kiln's 6.6 (BR2_PACKAGE_AD5X_KERNEL66; the Creator
# 5's) starts it from the stock 5.10 first thing: S00ad5x-recovery-kernel,
# the main OS's lib/chainload.sh, and kernel.conf with the printer's
# settings from its device.toml (kiln_device.py get): chainload_cmdline
# ([boot.kernel]) and vendor_kernel_runs_recovery ([boot.vendor_kernel]
# runs_recovery_os). Without the 6.6 (the AD5X's) none of these.
ifeq ($(BR2_PACKAGE_AD5X_KERNEL66),y)
FLASHFORGE_X2600_RECOVERY_DEPENDENCIES += host-python3
FLASHFORGE_X2600_RECOVERY_DEVICE = \
	$(BR2_EXTERNAL_AD5X_PATH)/board/$(call qstrip,$(BR2_KILN_PRINTER))/device.toml
FLASHFORGE_X2600_RECOVERY_GET = $(HOST_DIR)/bin/python3 \
	$(BR2_EXTERNAL_AD5X_PATH)/board/common/kiln_device.py get \
	$(FLASHFORGE_X2600_RECOVERY_DEVICE)
define FLASHFORGE_X2600_RECOVERY_INSTALL_KERNEL66
	$(INSTALL) -D -m 0755 $(@D)/kernel66/S00ad5x-recovery-kernel \
		$(TARGET_DIR)/etc/init.d/S00ad5x-recovery-kernel
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_RECOVERY_FF)/lib/chainload.sh \
		$(TARGET_DIR)/usr/lib/ad5x/chainload.sh
	c=$$($(FLASHFORGE_X2600_RECOVERY_GET) chainload_cmdline) && \
	r=$$($(FLASHFORGE_X2600_RECOVERY_GET) vendor_kernel_runs_recovery) && \
	case "$$c" in *\'*) echo "chainload_cmdline: no ' in it" >&2; exit 1 ;; esac && \
	printf "# %s's (board/%s/device.toml; S00ad5x-recovery-kernel)\nCHAINLOAD_CMDLINE='%s'\nSTOCK_RUNS_RECOVERY=%s\n" \
		$(call qstrip,$(BR2_KILN_PRINTER)) $(call qstrip,$(BR2_KILN_PRINTER)) "$$c" "$$r" \
		> $(TARGET_DIR)/usr/lib/ad5x-recovery/kernel.conf
endef
endif

$(eval $(generic-package))
