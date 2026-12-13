################################################################################
#
# neptune4max-mcu-firmware
#
################################################################################

# The Neptune 4 Max's Klipper MCUs (from the owner's Neptune OS,
# package/printer/neptune-mcu-firmware), from the same Klipper source as the
# host (klipper.mk): same tarball, same download directory.
NEPTUNE4MAX_MCU_FIRMWARE_VERSION = $(KLIPPER_VERSION)
NEPTUNE4MAX_MCU_FIRMWARE_SITE = $(KLIPPER_SITE)
NEPTUNE4MAX_MCU_FIRMWARE_SOURCE = klipper-$(KLIPPER_VERSION).tar.gz
NEPTUNE4MAX_MCU_FIRMWARE_DL_SUBDIR = klipper
NEPTUNE4MAX_MCU_FIRMWARE_LICENSE = GPL-3.0
NEPTUNE4MAX_MCU_FIRMWARE_LICENSE_FILES = COPYING
NEPTUNE4MAX_MCU_FIRMWARE_DEPENDENCIES = host-arm-gnu-toolchain host-python3 \
	libusb host-pkgconf

NEPTUNE4MAX_MCU_FIRMWARE_FW = $(@D)/neptune-firmware
NEPTUNE4MAX_MCU_FIRMWARE_ARM_CROSS = $(HOST_DIR)/bin/arm-none-eabi-

# One Klipper build per MCU, each in its own OUT directory with its own
# Kconfig file (the source tree is shared, nothing is written into it
# except klippy/.version).
#   $(1): name, $(2): config file, $(3): cross prefix
define NEPTUNE4MAX_MCU_FIRMWARE_BUILD_ONE
	rm -rf $(@D)/out-$(1)
	mkdir -p $(@D)/out-$(1)
	cp $(NEPTUNE4MAX_MCU_FIRMWARE_PKGDIR)/$(2) $(@D)/out-$(1)/config
	$(TARGET_MAKE_ENV) $(MAKE1) -C $(@D) PYTHON=$(HOST_DIR)/bin/python3 \
		KCONFIG_CONFIG=$(@D)/out-$(1)/config OUT=$(@D)/out-$(1)/ \
		CROSS_PREFIX=$(3) olddefconfig
	$(TARGET_MAKE_ENV) $(MAKE) -C $(@D) PYTHON=$(HOST_DIR)/bin/python3 \
		KCONFIG_CONFIG=$(@D)/out-$(1)/config OUT=$(@D)/out-$(1)/ \
		CROSS_PREFIX=$(3)
endef

define NEPTUNE4MAX_MCU_FIRMWARE_BUILD_CMDS
	echo "$(KLIPPER_DESCRIBE)-kiln" > $(@D)/klippy/.version
	$(call NEPTUNE4MAX_MCU_FIRMWARE_BUILD_ONE,stm32f401,stm32f401.config,$(NEPTUNE4MAX_MCU_FIRMWARE_ARM_CROSS))
	$(call NEPTUNE4MAX_MCU_FIRMWARE_BUILD_ONE,eddy-rp2040,eddy-rp2040.config,$(NEPTUNE4MAX_MCU_FIRMWARE_ARM_CROSS))
	$(call NEPTUNE4MAX_MCU_FIRMWARE_BUILD_ONE,host-mcu,host-mcu.config,$(TARGET_CROSS))
	# The mainboard image must be linked after the Elegoo bootloader and
	# carry the serial-bootloader patch, or flashing it loses the
	# SD-free update path (see 0001-*.patch)
	grep -qx 'CONFIG_FLASH_APPLICATION_ADDRESS=0x8008000' $(@D)/out-stm32f401/config
	grep -qx 'CONFIG_STM32_DFU_ROM_ADDRESS=0x1fff0000' $(@D)/out-stm32f401/config
	# picoboot flasher for the Eddy, for the target (needs libusb)
	$(TARGET_MAKE_ENV) $(MAKE) -C $(@D)/lib/rp2040_flash \
		CC="$(TARGET_CC)" LDFLAGS="$(TARGET_LDFLAGS)" \
		LIBS="`$(PKG_CONFIG_HOST_BINARY) libusb-1.0 --libs`" \
		INCLUDE_DIRS="-I../pico-sdk/ `$(PKG_CONFIG_HOST_BINARY) libusb-1.0 --cflags`"
	# What goes to /usr/share/neptune/firmware
	rm -rf $(NEPTUNE4MAX_MCU_FIRMWARE_FW)
	mkdir -p $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/stm32f401 $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/eddy-rp2040 \
		$(NEPTUNE4MAX_MCU_FIRMWARE_FW)/host-mcu
	cp $(@D)/out-stm32f401/klipper.bin $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/stm32f401/klipper.bin
	# The names the Elegoo SD bootloader looks for (the SD-card fallback)
	cp $(@D)/out-stm32f401/klipper.bin $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/stm32f401/elegoo_k1.bin
	cp $(@D)/out-stm32f401/klipper.bin $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/stm32f401/X_4.bin
	cp $(@D)/out-eddy-rp2040/klipper.uf2 $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/eddy-rp2040/klipper.uf2
	# Data dictionaries (also for checking a config offline:
	# klippy.py printer.cfg -o /dev/null -d mcu=stm32f401/klipper.dict ...)
	for m in stm32f401 eddy-rp2040 host-mcu; do \
		cp $(@D)/out-$$m/klipper.dict $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/$$m/klipper.dict; \
		cp $(@D)/out-$$m/config $(NEPTUNE4MAX_MCU_FIRMWARE_FW)/$$m/config; \
	done
	cd $(NEPTUNE4MAX_MCU_FIRMWARE_FW) && \
		$(HOST_DIR)/bin/python3 -c 'import json, sys; \
			print(json.load(open("stm32f401/klipper.dict"))["version"])' \
			> VERSION && \
		find . -type f ! -name SHA256SUMS | sort | xargs sha256sum > SHA256SUMS
endef

define NEPTUNE4MAX_MCU_FIRMWARE_INSTALL_TARGET_CMDS
	rm -rf $(TARGET_DIR)/usr/share/neptune/firmware
	mkdir -p $(TARGET_DIR)/usr/share/neptune
	cp -a $(NEPTUNE4MAX_MCU_FIRMWARE_FW) $(TARGET_DIR)/usr/share/neptune/firmware
	$(INSTALL) -D -m 0755 $(@D)/out-host-mcu/klipper.elf \
		$(TARGET_DIR)/usr/bin/klipper_mcu
	$(INSTALL) -D -m 0755 $(@D)/lib/rp2040_flash/rp2040_flash \
		$(TARGET_DIR)/usr/libexec/neptune/rp2040_flash
	$(INSTALL) -D -m 0755 $(NEPTUNE4MAX_MCU_FIRMWARE_PKGDIR)/neptune-flash-mcu \
		$(TARGET_DIR)/usr/sbin/neptune-flash-mcu
endef

# Also next to the images, for flashing from another machine (SD card)
define NEPTUNE4MAX_MCU_FIRMWARE_INSTALL_IMAGES_CMDS
	rm -rf $(BINARIES_DIR)/mcu-firmware
	cp -a $(NEPTUNE4MAX_MCU_FIRMWARE_FW) $(BINARIES_DIR)/mcu-firmware
endef
NEPTUNE4MAX_MCU_FIRMWARE_INSTALL_IMAGES = YES

$(eval $(generic-package))
