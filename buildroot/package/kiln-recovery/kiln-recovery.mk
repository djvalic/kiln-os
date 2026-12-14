################################################################################
#
# kiln-recovery
#
################################################################################

# The recovery OS every Kiln printer shares (docs/recovery-os.md,
# docs/layers.md): installing updates (SWUpdate, ad5x-swu-apply, .zip to
# .swu), the start-up's automatic install, backup to a USB stick, status,
# the USB rescue hook, /data, and the touch UI's start. The platform's
# recovery package (flashforge-x2600-recovery) brings the shell helpers
# these tools use (/usr/lib/ad5x-recovery/recovery.sh: partitions, slots,
# the boot flag) and the platform's own tools; the printer's
# board/PRINTER-recovery folder brings what is the printer's own.
KILN_RECOVERY_VERSION = 1
KILN_RECOVERY_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-recovery
KILN_RECOVERY_SITE_METHOD = local
KILN_RECOVERY_LICENSE = GPL-3.0
# board/common/recovery/post-build.sh reads the printer's device.toml
# (kiln_device.py: /etc/hwrevision)
KILN_RECOVERY_DEPENDENCIES = host-python3
# Shared with the main OS, installed from its sources unchanged: Ethernet
# (stock MAC; DHCP or static from /data/ad5x/network.conf), Wi-Fi, the
# watchdog feeder (on Kiln's 6.6 only), the network helpers, the update
# package's device check (lib/kiln-package.sh), the clock and root's
# password kept on /data (ad5x-passwd, lib/rootpw.sh)
KILN_RECOVERY_KILN = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-system

define KILN_RECOVERY_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/lib/swu-postupdate \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/swu-postupdate
	$(INSTALL) -D -m 0755 $(@D)/swupdate/mk-sw-description.sh \
		$(TARGET_DIR)/usr/lib/ad5x-recovery/mk-sw-description.sh
	for f in $(@D)/bin/*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/usr/bin/$$(basename $$f) \
			|| exit 1; \
	done
	for f in $(@D)/init.d/S*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/etc/init.d/$$(basename $$f) \
			|| exit 1; \
	done
	# Which printer an update is for (ad5x-swu-apply, docs/devices.md)
	$(INSTALL) -D -m 0644 $(KILN_RECOVERY_KILN)/lib/kiln-package.sh \
		$(TARGET_DIR)/usr/lib/ad5x/kiln-package.sh
	$(INSTALL) -D -m 0644 $(KILN_RECOVERY_KILN)/lib/network.sh \
		$(TARGET_DIR)/usr/lib/ad5x/network.sh
	$(INSTALL) -D -m 0644 $(KILN_RECOVERY_KILN)/lib/watchdog.conf \
		$(TARGET_DIR)/usr/lib/ad5x/watchdog.conf
	$(KILN_SYSTEM_INSTALL_CLOCK)
	$(KILN_SYSTEM_INSTALL_ROOT_PASSWORD)
	for s in S05ad5x-watchdog S41ad5x-eth S42ad5x-wifi; do \
		$(INSTALL) -D -m 0755 $(KILN_RECOVERY_KILN)/init.d/$$s \
			$(TARGET_DIR)/etc/init.d/$$s || exit 1; \
	done
endef

$(eval $(generic-package))
