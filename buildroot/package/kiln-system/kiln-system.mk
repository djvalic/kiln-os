################################################################################
#
# kiln-system
#
################################################################################

# Kiln OS's start-up and services on every printer: the data partition,
# the watchdog feeder, the network, the web interface, Klipper, Moonraker,
# nginx, the camera, the screen stream, the update agent, the plugins,
# HelixScreen and the buzzer. What only some printers have comes from
# other packages: flashforge-x2600 (Flashforge's X2600 boot platform),
# ad5x-system (the AD5X's own), creator5-system, neptune4max-system.
# docs/layers.md says which file is where.
KILN_SYSTEM_VERSION = 1
KILN_SYSTEM_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-system
KILN_SYSTEM_SITE_METHOD = local
KILN_SYSTEM_LICENSE = GPL-3.0
KILN_SYSTEM_DEPENDENCIES = jpeg
KILN_SYSTEM_PKGDIR = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-system

# The touch screen in the browser (S65ad5x-screen, nginx /screen/)
define KILN_SYSTEM_BUILD_CMDS
	$(TARGET_CC) $(TARGET_CFLAGS) -Wall -O2 -o $(@D)/ad5x-fbstream \
		$(@D)/src/ad5x-fbstream.c $(TARGET_LDFLAGS) -ljpeg -lpthread
endef

define KILN_SYSTEM_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-fb-show $(TARGET_DIR)/usr/bin/ad5x-fb-show
	$(INSTALL) -D -m 0644 $(@D)/lib/network.sh \
		$(TARGET_DIR)/usr/lib/ad5x/network.sh
	# NetworkManager's connections from network.conf and
	# wpa_supplicant.conf, and back (S40ad5x-network, docs/network.md);
	# main image only, kiln-recovery.mk, flashforge-x2600-recovery.mk doesn't install them
	$(INSTALL) -D -m 0644 $(@D)/lib/ad5x_network.py \
		$(TARGET_DIR)/usr/lib/ad5x/ad5x_network.py
	$(INSTALL) -D -m 0755 $(@D)/lib/network-event \
		$(TARGET_DIR)/usr/lib/ad5x/network-event
	# Which printer (os-release VERSION_CODENAME): the AD5X's own start-up
	# scripts do nothing on another (docs/creator5/start-scripts.md); the
	# recovery OS installs it too (its own os-release)
	$(INSTALL) -D -m 0644 $(@D)/lib/printer.sh \
		$(TARGET_DIR)/usr/lib/ad5x/printer.sh
	# What the printer is, from its device.json (S35ad5x-sound's PWM
	# channel; main image only)
	$(INSTALL) -D -m 0644 $(@D)/lib/device.sh \
		$(TARGET_DIR)/usr/lib/ad5x/device.sh
	# Which printer an update package is for (ad5x-update; the recovery
	# OS installs it too: docs/devices.md)
	$(INSTALL) -D -m 0644 $(@D)/lib/kiln-package.sh \
		$(TARGET_DIR)/usr/lib/ad5x/kiln-package.sh
	$(INSTALL) -D -m 0644 $(@D)/lib/apps.sh \
		$(TARGET_DIR)/usr/lib/ad5x/apps.sh
	# The watchdog feeder's settings (S05ad5x-watchdog); in rootfs2 it also
	# tells Kiln's U-Boot that this system feeds the watchdog
	$(INSTALL) -D -m 0644 $(@D)/lib/watchdog.conf \
		$(TARGET_DIR)/usr/lib/ad5x/watchdog.conf
	# The plugins' root scripts (S68ad5x-update-agent, S69ad5x-plugin-boot);
	# main image only, kiln-recovery.mk, flashforge-x2600-recovery.mk doesn't install it
	$(INSTALL) -D -m 0644 $(@D)/lib/plugin-root.sh \
		$(TARGET_DIR)/usr/lib/ad5x/plugin-root.sh
	$(INSTALL) -D -m 0644 $(@D)/lib/logs.sh \
		$(TARGET_DIR)/usr/lib/ad5x/logs.sh
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-moonraker-migrate \
		$(TARGET_DIR)/usr/bin/ad5x-moonraker-migrate
	# The web interface on port 80, Fluidd or Mainsail (S61ad5x-web;
	# ad5x-webui is root's, S68ad5x-update-agent; docs/web-interface.md)
	$(INSTALL) -D -m 0644 $(@D)/lib/webui.sh \
		$(TARGET_DIR)/usr/lib/ad5x/webui.sh
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-webui \
		$(TARGET_DIR)/usr/sbin/ad5x-webui
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-sound \
		$(TARGET_DIR)/usr/bin/ad5x-sound
	$(INSTALL) -D -m 0755 $(@D)/ad5x-fbstream \
		$(TARGET_DIR)/usr/bin/ad5x-fbstream
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-umask \
		$(TARGET_DIR)/usr/bin/ad5x-umask
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-bootlog \
		$(TARGET_DIR)/usr/bin/ad5x-bootlog
	# Boot confirmation by the printer stack, for the printers whose
	# health.conf asks for it (the AD5X's S99ad5x-booted, the Neptune 4
	# Max's S98printer-health; docs/boot-slots.md "Boot confirmation");
	# main image only, kiln-recovery.mk, flashforge-x2600-recovery.mk doesn't install it
	$(INSTALL) -D -m 0755 $(@D)/lib/printer-health \
		$(TARGET_DIR)/usr/libexec/kiln/printer-health
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-config-templates \
		$(TARGET_DIR)/usr/bin/ad5x-config-templates
	$(KILN_SYSTEM_INSTALL_CLOCK)
	$(KILN_SYSTEM_INSTALL_ROOT_PASSWORD)
	for f in $(@D)/init.d/S*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/etc/init.d/$$(basename $$f) \
			|| exit 1; \
	done
endef

# The last known time (ad5x-clock; the printer has no battery-backed
# clock). Shared with the recovery image (kiln-recovery.mk, flashforge-x2600-recovery.mk).
define KILN_SYSTEM_INSTALL_CLOCK
	$(INSTALL) -D -m 0755 $(KILN_SYSTEM_PKGDIR)/bin/ad5x-clock \
		$(TARGET_DIR)/usr/bin/ad5x-clock
endef

# Root's password kept on /data (lib/rootpw.sh, read by S05ad5x-data;
# ad5x-passwd; passwd runs ad5x-passwd, as BusyBox's can't write the
# read-only /etc). Shared with the recovery image (kiln-recovery.mk, flashforge-x2600-recovery.mk).
# BusyBox's own passwd link wins over the file installed here: with
# per-package directories the final target is merged from every package's
# own, whatever the install order (rc3's test and staged builds). So
# KILN_SYSTEM_PASSWD_LAST puts the wrapper back as a target-finalize hook,
# on the merged target, in both images.
define KILN_SYSTEM_INSTALL_ROOT_PASSWORD
	$(INSTALL) -D -m 0644 $(KILN_SYSTEM_PKGDIR)/lib/rootpw.sh \
		$(TARGET_DIR)/usr/lib/ad5x/rootpw.sh
	$(INSTALL) -D -m 0755 $(KILN_SYSTEM_PKGDIR)/bin/ad5x-passwd \
		$(TARGET_DIR)/usr/bin/ad5x-passwd
	rm -f $(TARGET_DIR)/usr/bin/passwd
	$(INSTALL) -D -m 0755 $(KILN_SYSTEM_PKGDIR)/bin/passwd \
		$(TARGET_DIR)/usr/bin/passwd
endef
define KILN_SYSTEM_PASSWD_LAST
	rm -f $(TARGET_DIR)/usr/bin/passwd
	$(INSTALL) -D -m 0755 $(KILN_SYSTEM_PKGDIR)/bin/passwd \
		$(TARGET_DIR)/usr/bin/passwd
endef
ifneq ($(BR2_PACKAGE_KILN_SYSTEM)$(BR2_PACKAGE_KILN_RECOVERY),)
TARGET_FINALIZE_HOOKS += KILN_SYSTEM_PASSWD_LAST
endif

$(eval $(generic-package))
