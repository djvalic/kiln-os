################################################################################
#
# ad5x-kernel66: our 6.6 kernel + chainload.ko (kernel-ingenic66/)
#
################################################################################

AD5X_KERNEL66_VERSION = 1
AD5X_KERNEL66_SITE = $(BR2_EXTERNAL_AD5X_PATH)/../kernel-ingenic66
AD5X_KERNEL66_SITE_METHOD = local
AD5X_KERNEL66_LICENSE = GPL-2.0
AD5X_KERNEL66_DEPENDENCIES = host-python3 wireless-regdb

AD5X_KERNEL66_SDK = $(call qstrip,$(BR2_PACKAGE_AD5X_KERNEL66_SDK))
AD5X_KERNEL66_KDIR510 = $(call qstrip,$(BR2_PACKAGE_AD5X_KERNEL66_KDIR510))
AD5X_KERNEL66_OUT = $(@D)/out
# build.sh's BOARD for the printer (BR2_KILN_PRINTER): its device tree,
# config fragment and patches/<printer> folder
ifeq ($(call qstrip,$(BR2_KILN_PRINTER)),creator5)
AD5X_KERNEL66_BOARD = creator5
# The image's kernel runs Kiln OS from the eMMC (S00ad5x-kernel, an installed
# Creator 5, docs/creator5/install.md): Klipper talks to the boards through
# it, so its device tree has their serial ports (creator5-mcu.dts). The
# bring-up tree without them stays for the stick's test kernels.
AD5X_KERNEL66_MCU = 1
else
AD5X_KERNEL66_BOARD = ad5x
AD5X_KERNEL66_MCU = 0
endif

# The kernel builds in the SDK's own tree (build.sh copies our files in) into
# $(@D)/out; chainload.ko against the prepared 5.10 tree.
define AD5X_KERNEL66_BUILD_CMDS
	test -d $(AD5X_KERNEL66_SDK)/kernel/kernel-6.6 || \
		{ echo "ad5x-kernel66: no SDK at $(AD5X_KERNEL66_SDK)"; exit 1; }
	test -d $(AD5X_KERNEL66_KDIR510) || \
		{ echo "ad5x-kernel66: no 5.10 tree, run kernel-ingenic66/chainload/setup.sh"; exit 1; }
	cd $(@D) && SDK=$(AD5X_KERNEL66_SDK) OUT=$(AD5X_KERNEL66_OUT) \
		TOOLBIN=$(HOST_DIR)/bin REPO=$(BR2_EXTERNAL_AD5X_PATH)/.. \
		REGDB_DIR=$(BUILD_DIR)/wireless-regdb-$(WIRELESS_REGDB_VERSION) \
		BOARD=$(AD5X_KERNEL66_BOARD) MCU=$(AD5X_KERNEL66_MCU) bash ./build.sh
	$(MAKE) -C $(@D)/chainload KDIR=$(AD5X_KERNEL66_KDIR510) \
		CROSS_COMPILE=$(HOST_DIR)/bin/mipsel-linux-
	$(MAKE) -C $(@D)/chainload uboot KDIR=$(AD5X_KERNEL66_KDIR510) \
		CROSS_COMPILE=$(HOST_DIR)/bin/mipsel-linux-
	cat $(AD5X_KERNEL66_OUT)/include/config/kernel.release > $(@D)/release
endef

define AD5X_KERNEL66_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0644 $(AD5X_KERNEL66_OUT)/xImage-$(AD5X_KERNEL66_BOARD)-6.6 \
		$(TARGET_DIR)/usr/lib/ad5x/kernel66/xImage
	$(INSTALL) -D -m 0644 $(@D)/chainload/chainload.ko \
		$(TARGET_DIR)/usr/lib/ad5x/kernel66/chainload.ko
	$(INSTALL) -D -m 0644 $(@D)/release \
		$(TARGET_DIR)/usr/lib/ad5x/kernel66/release
endef

# The bench variant of chainload.ko (U-Boot proper's load address, for
# tools/bench/ad5x-uboot-chainload): next to the images, never in the
# rootfs; tools/autobuild.sh copies images/bench into the run's logs.
AD5X_KERNEL66_INSTALL_IMAGES = YES
define AD5X_KERNEL66_INSTALL_IMAGES_CMDS
	$(INSTALL) -D -m 0644 $(@D)/chainload/build-uboot/chainload_uboot.ko \
		$(BINARIES_DIR)/bench/chainload_uboot.ko
	cd $(BINARIES_DIR)/bench && sha256sum chainload_uboot.ko > SHA256SUMS
endef

$(eval $(generic-package))
