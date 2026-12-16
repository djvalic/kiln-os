################################################################################
#
# flashforge-x2600
#
################################################################################

# Flashforge's Ingenic X2600 printers (the AD5X, the Creator 5): what their
# start-up shares on top of kiln-system. Kiln's 6.6 started from the stock
# 5.10 (the chainload), the A/B slots and the try-once, Kiln's U-Boot's
# state, the RAM and memory mode, the stock kernel's vendor drivers, the
# recovery OS in slot A and updates through it, the stock calibration
# import, the small boards' IAP flasher and the main boards' ISP code.
# docs/layers.md says which file is where.
FLASHFORGE_X2600_VERSION = 1
FLASHFORGE_X2600_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/flashforge-x2600
FLASHFORGE_X2600_SITE_METHOD = local
FLASHFORGE_X2600_LICENSE = GPL-3.0
FLASHFORGE_X2600_TOOLS = $(BR2_EXTERNAL_AD5X_PATH)/../tools
FLASHFORGE_X2600_PKGDIR = $(BR2_EXTERNAL_AD5X_PATH)/package/flashforge-x2600

define FLASHFORGE_X2600_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(FLASHFORGE_X2600_TOOLS)/ad5x_unit_cfg.py \
		$(TARGET_DIR)/usr/bin/ad5x-unit-cfg
	$(INSTALL) -D -m 0755 $(FLASHFORGE_X2600_TOOLS)/flash_iap.py \
		$(TARGET_DIR)/usr/bin/ad5x-flash-iap
	# The main boards' BOOT0/NRST, ROM entry and serial code: ad5x-flash-n32
	# and the Creator 5's kiln-flash-gd32 import it
	$(INSTALL) -D -m 0644 $(FLASHFORGE_X2600_TOOLS)/mainboard_isp.py \
		$(TARGET_DIR)/usr/lib/ad5x/mainboard_isp.py
	$(INSTALL) -D -m 0644 $(@D)/lib/slot.sh \
		$(TARGET_DIR)/usr/lib/ad5x/slot.sh
	# Stock's IFS step off when its board update is armed (issue #124);
	# ad5x-boot-recovery reads it on both printers
	$(INSTALL) -D -m 0644 $(@D)/lib/stock-ifs.sh \
		$(TARGET_DIR)/usr/lib/ad5x/stock-ifs.sh
	$(INSTALL) -D -m 0644 $(@D)/lib/kernel.sh \
		$(TARGET_DIR)/usr/lib/ad5x/kernel.sh
	# Our kernel's start from the stock 5.10 (S00ad5x-kernel; the Creator
	# 5's recovery OS installs it too)
	$(INSTALL) -D -m 0644 $(@D)/lib/chainload.sh \
		$(TARGET_DIR)/usr/lib/ad5x/chainload.sh
	$(FLASHFORGE_X2600_INSTALL_CHAINLOAD_CONF)
	$(FLASHFORGE_X2600_INSTALL_HEALTH_CONF)
	# The board's RAM and the memory mode (S00ad5x-kernel, S04ad5x-memory,
	# ad5x-memory; bootloader.sh's bl_variant): also in the recovery OS
	$(INSTALL) -D -m 0644 $(@D)/lib/memory.sh \
		$(TARGET_DIR)/usr/lib/ad5x/memory.sh
	# Kiln's U-Boot's state and records in ota (S99ad5x-booted,
	# ad5x-kernel); main image only, kiln-recovery.mk, flashforge-x2600-recovery.mk doesn't install it
	$(INSTALL) -D -m 0644 $(@D)/lib/uboot.sh \
		$(TARGET_DIR)/usr/lib/ad5x/uboot.sh
	# Kiln's own boot loader in the first MiB: layout, fingerprint, writes,
	# its install record (S99ad5x-booted notes a start by it); also in
	# the recovery OS (ad5x-bootloader-install, ad5x-return-stock)
	$(INSTALL) -D -m 0644 $(@D)/lib/bootloader.sh \
		$(TARGET_DIR)/usr/lib/ad5x/bootloader.sh
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-kernel \
		$(TARGET_DIR)/usr/bin/ad5x-kernel
	# Extended memory on 512 MiB boards (root's; S68ad5x-update-agent)
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-memory \
		$(TARGET_DIR)/usr/sbin/ad5x-memory
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-update \
		$(TARGET_DIR)/usr/bin/ad5x-update
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-boot-recovery \
		$(TARGET_DIR)/usr/bin/ad5x-boot-recovery
	# the touch screen's boot loader notice (S99ad5x-update-recovery,
	# HelixScreen patch 0094); main image only
	$(INSTALL) -D -m 0755 $(@D)/bin/ad5x-bootloader-notice \
		$(TARGET_DIR)/usr/bin/ad5x-bootloader-notice
	$(FLASHFORGE_X2600_INSTALL_VENDOR_SUPPORT)
	for f in $(@D)/init.d/S*; do \
		$(INSTALL) -D -m 0755 $$f $(TARGET_DIR)/etc/init.d/$$(basename $$f) \
			|| exit 1; \
	done
endef

# S00ad5x-kernel's settings from the printer's device.toml (kiln_device.py
# get): chainload_cmdline ([boot.kernel]) and vendor_kernel_runs_main
# ([boot.vendor_kernel] runs_main_os)
FLASHFORGE_X2600_DEPENDENCIES += host-python3
FLASHFORGE_X2600_GET = $(HOST_DIR)/bin/python3 \
	$(BR2_EXTERNAL_AD5X_PATH)/board/common/kiln_device.py get \
	$(BR2_EXTERNAL_AD5X_PATH)/board/$(call qstrip,$(BR2_KILN_PRINTER))/device.toml
define FLASHFORGE_X2600_INSTALL_CHAINLOAD_CONF
	c=$$($(FLASHFORGE_X2600_GET) chainload_cmdline) && \
	r=$$($(FLASHFORGE_X2600_GET) vendor_kernel_runs_main) && \
	case "$$c" in *\'*) echo "chainload_cmdline: no ' in it" >&2; exit 1 ;; esac && \
	printf "# %s's (board/%s/device.toml; S00ad5x-kernel)\nCHAINLOAD_CMDLINE='%s'\nSTOCK_RUNS_MAIN=%s\n" \
		$(call qstrip,$(BR2_KILN_PRINTER)) $(call qstrip,$(BR2_KILN_PRINTER)) "$$c" "$$r" \
		> $(TARGET_DIR)/usr/lib/ad5x/chainload.conf
endef

# When a start counts as working (S99ad5x-booted, printer-health;
# docs/boot-slots.md "Boot confirmation"): CONFIRM from the printer's
# device.toml ([boot] confirm), then the platform's settings (lib/health.conf);
# main image only, kiln-recovery.mk, flashforge-x2600-recovery.mk doesn't install it
define FLASHFORGE_X2600_INSTALL_HEALTH_CONF
	c=$$($(FLASHFORGE_X2600_GET) confirm) && \
	mkdir -p $(TARGET_DIR)/etc/kiln && \
	{ printf "# %s's (board/%s/device.toml [boot] confirm)\nCONFIRM=%s\n" \
		$(call qstrip,$(BR2_KILN_PRINTER)) $(call qstrip,$(BR2_KILN_PRINTER)) "$$c" && \
	  cat $(@D)/lib/health.conf; } > $(TARGET_DIR)/etc/kiln/health.conf
endef

# Vendor files (Flashforge/Ingenic drivers and board tools) come from the
# printer itself, /data/ad5x/vendor (ad5x-vendor); /usr/bin/cmd_* are our
# wrappers. Shared with the recovery image (kiln-recovery.mk, flashforge-x2600-recovery.mk).
define FLASHFORGE_X2600_INSTALL_VENDOR_SUPPORT
	$(INSTALL) -D -m 0755 $(FLASHFORGE_X2600_PKGDIR)/bin/ad5x-vendor \
		$(TARGET_DIR)/usr/bin/ad5x-vendor
	$(INSTALL) -D -m 0755 $(FLASHFORGE_X2600_PKGDIR)/lib/vendor-tool \
		$(TARGET_DIR)/usr/lib/ad5x/vendor-tool
	for t in cmd_gpio cmd_fb cmd_jpeg_display; do \
		ln -sf ../lib/ad5x/vendor-tool $(TARGET_DIR)/usr/bin/$$t || exit 1; \
	done
endef

$(eval $(generic-package))
