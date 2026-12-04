################################################################################
#
# kiln-klipper-estimator
#
################################################################################

# klipper_estimator (https://github.com/Annex-Engineering/klipper_estimator,
# MIT): Moonraker's [analysis] component runs it to work out a print's time
# from its G-code (docs/analysis.md). The MIPS binary is built out of tree
# and committed in files/, as the board firmware is (klipper/mcu-firmware/):
# cross-building Rust for the X2600 needs a nightly toolchain with rust-src
# and a custom target, which the image build does not carry.
# README.md has the recipe. The package only installs the pieces;
# S61ad5x-estimator copies them to /data, where the component looks for them.
KILN_KLIPPER_ESTIMATOR_VERSION = 1
KILN_KLIPPER_ESTIMATOR_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-klipper-estimator/files
KILN_KLIPPER_ESTIMATOR_SITE_METHOD = local
KILN_KLIPPER_ESTIMATOR_LICENSE = MIT

define KILN_KLIPPER_ESTIMATOR_BUILD_CMDS
	cd $(@D) && sha256sum -c SHA256SUMS
endef

define KILN_KLIPPER_ESTIMATOR_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/klipper_estimator_linux \
		$(TARGET_DIR)/usr/share/ad5x/estimator/klipper_estimator_linux
	$(INSTALL) -D -m 0644 $(@D)/release_info.json \
		$(TARGET_DIR)/usr/share/ad5x/estimator/release_info.json
	$(INSTALL) -D -m 0755 $(@D)/init.d/S61ad5x-estimator \
		$(TARGET_DIR)/etc/init.d/S61ad5x-estimator
endef

$(eval $(generic-package))
