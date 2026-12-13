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
	cp -a $(@D)/. $(TARGET_DIR)/
	chmod 0755 $(TARGET_DIR)/sbin/neptune-preinit \
		$(TARGET_DIR)/usr/bin/neptune-bootstate \
		$(TARGET_DIR)/usr/bin/neptune-update \
		$(TARGET_DIR)/usr/bin/neptune-cpu-tune \
		$(TARGET_DIR)/usr/bin/supervisorctl \
		$(TARGET_DIR)/usr/sbin/neptune-service \
		$(TARGET_DIR)/usr/lib/neptune/console-getty \
		$(TARGET_DIR)/usr/libexec/neptune/printer-health
	for s in S01neptune S20neptune-spidev S45neptune-ssh S55klipper-mcu \
			S71neptune-display S98printer-health S99neptune-boot-ok; do \
		chmod 0755 $(TARGET_DIR)/etc/init.d/$$s || exit 1; \
	done
	chmod 0440 $(TARGET_DIR)/etc/sudoers.d/neptune-printer
	# S98printer-health confirms the boot (S99neptune-boot-ok skips)
	touch $(TARGET_DIR)/etc/neptune/confirm-by-printer-stack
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
