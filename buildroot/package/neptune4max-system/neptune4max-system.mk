################################################################################
#
# neptune4max-system
#
################################################################################

# The Neptune 4 Max's boot layer (Config.in): files in rootfs/, from the
# owner's Neptune OS, installed as they are.
NEPTUNE4MAX_SYSTEM_VERSION = 1
NEPTUNE4MAX_SYSTEM_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/neptune4max-system/rootfs
NEPTUNE4MAX_SYSTEM_SITE_METHOD = local
NEPTUNE4MAX_SYSTEM_LICENSE = GPL-3.0

define NEPTUNE4MAX_SYSTEM_INSTALL_TARGET_CMDS
	# read-only (0440) from an earlier install: cp can't write over it
	rm -f $(TARGET_DIR)/etc/sudoers.d/neptune-printer
	# Only rootfs/'s own entries: $(@D) also holds Buildroot's .stamp_* and
	# .files-list* files, which a copy of "$(@D)/." put into the image's /
	for f in $(@D)/*; do cp -a "$$f" $(TARGET_DIR)/ || exit 1; done
	chmod 0755 $(TARGET_DIR)/sbin/neptune-preinit \
		$(TARGET_DIR)/usr/bin/neptune-bootstate \
		$(TARGET_DIR)/usr/bin/neptune-update \
		$(TARGET_DIR)/usr/bin/neptune-recovery-update \
		$(TARGET_DIR)/usr/bin/neptune-cpu-tune \
		$(TARGET_DIR)/usr/bin/supervisorctl \
		$(TARGET_DIR)/usr/sbin/neptune-service \
		$(TARGET_DIR)/usr/lib/neptune/console-getty \
		$(TARGET_DIR)/usr/libexec/neptune/fat-swap \
		$(TARGET_DIR)/usr/libexec/neptune/board-notes
	for s in S01neptune S20neptune-spidev S39neptune-wifi S45neptune-ssh S55klipper-mcu \
			S71neptune-display S98printer-health S99neptune-boot-ok \
			S99neptune-recovery-update; do \
		chmod 0755 $(TARGET_DIR)/etc/init.d/$$s || exit 1; \
	done
	chmod 0440 $(TARGET_DIR)/etc/sudoers.d/neptune-printer
	$(NEPTUNE4MAX_SYSTEM_INSTALL_HEALTH_CONF)
endef

# When a start counts as working (docs/boot-slots.md "Boot confirmation"):
# CONFIRM from board/neptune4max/device.toml ([boot] confirm), then this
# package's settings (health.conf) into /etc/kiln/health.conf, read by
# kiln-system's /usr/libexec/kiln/printer-health. With "printer-stack"
# S98printer-health confirms the boot (S99neptune-boot-ok skips); with
# "ssh" S99neptune-boot-ok confirms it as soon as start-up gets there.
NEPTUNE4MAX_SYSTEM_DEPENDENCIES += host-python3
NEPTUNE4MAX_SYSTEM_PKGDIR = $(BR2_EXTERNAL_AD5X_PATH)/package/neptune4max-system
define NEPTUNE4MAX_SYSTEM_INSTALL_HEALTH_CONF
	c=$$($(HOST_DIR)/bin/python3 $(BR2_EXTERNAL_AD5X_PATH)/board/common/kiln_device.py \
		get $(BR2_EXTERNAL_AD5X_PATH)/board/neptune4max/device.toml confirm) && \
	mkdir -p $(TARGET_DIR)/etc/kiln && \
	{ printf "# neptune4max's (board/neptune4max/device.toml [boot] confirm)\nCONFIRM=%s\n" "$$c" && \
	  cat $(NEPTUNE4MAX_SYSTEM_PKGDIR)/health.conf; } > $(TARGET_DIR)/etc/kiln/health.conf && \
	rm -f $(TARGET_DIR)/etc/neptune/confirm-by-printer-stack && \
	if [ "$$c" = printer-stack ]; then \
		touch $(TARGET_DIR)/etc/neptune/confirm-by-printer-stack; \
	fi
endef

ifeq ($(BR2_PACKAGE_NEPTUNE4MAX_SYSTEM),y)
# Every kernel build checks that the options this board needs survived
# (board/neptune4max/linux/check-config.sh): a renamed symbol fails the
# build (from Neptune OS's external.mk)
define NEPTUNE4MAX_SYSTEM_LINUX_CHECK_CONFIG
	$(BR2_EXTERNAL_AD5X_PATH)/board/neptune4max/linux/check-config.sh $(LINUX_DIR)/.config
endef
LINUX_POST_CONFIGURE_HOOKS += NEPTUNE4MAX_SYSTEM_LINUX_CHECK_CONFIG

# host-zstd (the zstd squashfs) links the build machine's liblz4 when it
# finds one; lz4 1.11 dropped the enum names zstd 1.5.7 uses (Neptune OS's
# external.mk). The host tool needs no lz4/lzma/zlib support.
HOST_ZSTD_OPTS += HAVE_LZ4=0 HAVE_LZMA=0 HAVE_ZLIB=0
endif

$(eval $(generic-package))
