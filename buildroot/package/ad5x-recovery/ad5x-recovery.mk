################################################################################
#
# ad5x-recovery
#
################################################################################

AD5X_RECOVERY_VERSION = 1
AD5X_RECOVERY_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/ad5x-recovery
AD5X_RECOVERY_SITE_METHOD = local
AD5X_RECOVERY_LICENSE = GPL-3.0
# Shared with the main OS, installed from its sources unchanged: the stock
# driver loader, the vendor files helper (ad5x-vendor, /usr/bin/cmd_*), Ethernet (stock MAC; DHCP or static from
# /data/ad5x/network.conf), Wi-Fi, the watchdog feeder (on Kiln's 6.6 only),
# the slot/network helpers, the update package's device check
# (lib/kiln-package.sh), and root's password kept on /data (ad5x-passwd,
# lib/rootpw.sh).
# The main OS's packages it takes files from (docs/layers.md)
AD5X_RECOVERY_KILN = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-system
AD5X_RECOVERY_FF = $(BR2_EXTERNAL_AD5X_PATH)/package/flashforge-x2600
AD5X_RECOVERY_AD5X = $(BR2_EXTERNAL_AD5X_PATH)/package/ad5x-system
# ad5x-ff-decrypt (Return to Flashforge firmware: a Flashforge AD5X-*.tgz
# from a USB stick) uses mbedTLS's MD5 and DES, which SWUpdate brings
AD5X_RECOVERY_DEPENDENCIES = mbedtls

define AD5X_RECOVERY_BUILD_CMDS
	$(TARGET_CC) $(TARGET_CFLAGS) -Wall -O2 -o $(@D)/ad5x-ff-decrypt \
		$(@D)/src/ad5x-ff-decrypt.c $(TARGET_LDFLAGS) -lmbedcrypto
endef

define AD5X_RECOVERY_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/ad5x-ff-decrypt $(TARGET_DIR)/usr/bin/ad5x-ff-decrypt
	$(INSTALL) -D -m 0644 $(@D)/lib/recovery.sh \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/recovery.sh
	$(INSTALL) -D -m 0755 $(@D)/lib/swu-postupdate \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/swu-postupdate
	$(INSTALL) -D -m 0755 $(@D)/swupdate/mk-sw-description.sh \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/mk-sw-description.sh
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
	$(INSTALL) -D -m 0755 $(AD5X_RECOVERY_AD5X)/bin/ad5x-stock-copy \
		$(TARGET_DIR)/usr/bin/ad5x-stock-copy
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_FF)/lib/slot.sh \
		$(TARGET_DIR)/usr/lib/ad5x/slot.sh
	# Stock's IFS step off when its board update is armed (issue #124);
	# the AD5X's ad5x-return-stock and ad5x-restore-stock read it
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_FF)/lib/stock-ifs.sh \
		$(TARGET_DIR)/usr/lib/ad5x/stock-ifs.sh
	# Which printer an update is for (ad5x-swu-apply, docs/devices.md)
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_KILN)/lib/kiln-package.sh \
		$(TARGET_DIR)/usr/lib/ad5x/kiln-package.sh
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_KILN)/lib/network.sh \
		$(TARGET_DIR)/usr/lib/ad5x/network.sh
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_FF)/lib/kernel.sh \
		$(TARGET_DIR)/usr/lib/ad5x/kernel.sh
	# Kiln's own boot loader (ad5x-bootloader-install, ad5x-return-stock);
	# memory.sh: the board's RAM for its bl_variant (ad5x.ram=)
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_FF)/lib/bootloader.sh \
		$(TARGET_DIR)/usr/lib/ad5x/bootloader.sh
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_FF)/lib/memory.sh \
		$(TARGET_DIR)/usr/lib/ad5x/memory.sh
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_KILN)/lib/watchdog.conf \
		$(TARGET_DIR)/usr/lib/ad5x/watchdog.conf
	$(FLASHFORGE_X2600_INSTALL_VENDOR_SUPPORT)
	$(KILN_SYSTEM_INSTALL_CLOCK)
	$(KILN_SYSTEM_INSTALL_ROOT_PASSWORD)
	for s in S05ad5x-watchdog S41ad5x-eth S42ad5x-wifi; do \
		$(INSTALL) -D -m 0755 $(AD5X_RECOVERY_KILN)/init.d/$$s \
			$(TARGET_DIR)/etc/init.d/$$s || exit 1; \
	done
	$(INSTALL) -D -m 0755 $(AD5X_RECOVERY_FF)/init.d/S06ad5x-modules \
		$(TARGET_DIR)/etc/init.d/S06ad5x-modules
	$(AD5X_RECOVERY_INSTALL_PRINTER)
endef

# The Creator 5's recovery OS (creator5_recovery_defconfig,
# docs/creator5/recovery-os.md): the AD5X's, with
# - S00ad5x-recovery-kernel: chainload the image's 6.6 from the stock
#   5.10 (the main OS's lib/chainload.sh)
# - its own S07ad5x-board (no PC11 heartbeat, the turned logo) and no
#   S06ad5x-modules (6.6 has every driver built in; the AD5X's stock
#   drivers and pins are not the Creator 5's)
# - ad5x-return-stock, ad5x-restore-stock, ad5x-bootloader-install: a
#   refusal (creator5/ad5x-only): AD5X stock files, boards, boot loader
# - the SPL's table with the Creator 5's shorter userdata
# The AD5X's recovery OS stays as it is (tools/test_ad5x_identity.py).
ifeq ($(BR2_KILN_PRINTER_CREATOR5),y)
define AD5X_RECOVERY_INSTALL_PRINTER
	$(INSTALL) -D -m 0755 $(@D)/creator5/S00ad5x-recovery-kernel \
		$(TARGET_DIR)/etc/init.d/S00ad5x-recovery-kernel
	$(INSTALL) -D -m 0755 $(@D)/creator5/S07ad5x-board \
		$(TARGET_DIR)/etc/init.d/S07ad5x-board
	rm -f $(TARGET_DIR)/etc/init.d/S06ad5x-modules
	for f in ad5x-return-stock ad5x-restore-stock ad5x-bootloader-install; do \
		$(INSTALL) -D -m 0755 $(@D)/creator5/ad5x-only \
			$(TARGET_DIR)/usr/bin/$$f || exit 1; \
	done
	$(INSTALL) -D -m 0644 $(AD5X_RECOVERY_FF)/lib/chainload.sh \
		$(TARGET_DIR)/usr/lib/ad5x/chainload.sh
	grep -q 'userdata:2543616:12238848"$$' $(TARGET_DIR)/usr/lib/ad5x-recovery/recovery.sh
	sed -i 's/userdata:2543616:12238848"$$/userdata:2543616:11935744"/' \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/recovery.sh
endef
endif

$(eval $(generic-package))
