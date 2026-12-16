################################################################################
#
# neptune4max-recovery
#
################################################################################

# The Neptune 4 Max's recovery userspace, from the owner's Neptune OS:
# common/rootfs (network, config parser, udhcpc hook; shared with Neptune
# OS's main system there), then the recovery's own rootfs/.
NEPTUNE4MAX_RECOVERY_VERSION = 1
NEPTUNE4MAX_RECOVERY_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/neptune4max-recovery
NEPTUNE4MAX_RECOVERY_SITE_METHOD = local
NEPTUNE4MAX_RECOVERY_LICENSE = GPL-3.0

define NEPTUNE4MAX_RECOVERY_INSTALL_TARGET_CMDS
	cp -a $(@D)/common/rootfs/. $(TARGET_DIR)/
	cp -a $(@D)/rootfs/. $(TARGET_DIR)/
	chmod 0755 $(TARGET_DIR)/usr/bin/neptune-flash \
		$(TARGET_DIR)/usr/bin/neptune-boot-main \
		$(TARGET_DIR)/etc/init.d/S* \
		$(TARGET_DIR)/usr/share/udhcpc/neptune.script \
		$(TARGET_DIR)/usr/lib/neptune/network \
		$(TARGET_DIR)/usr/lib/neptune/console-getty \
		$(TARGET_DIR)/usr/lib/neptune/banner
endef

$(eval $(generic-package))
