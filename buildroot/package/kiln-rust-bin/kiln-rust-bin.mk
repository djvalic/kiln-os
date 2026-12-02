################################################################################
#
# kiln-rust-bin
#
################################################################################

# Prebuilt, stripped MIPS binaries of Kiln's Rust programs, copied as they
# are. Their sha256 is checked before install; the public source, the
# commits and how they were built are in README.md.
KILN_RUST_BIN_VERSION = 1
KILN_RUST_BIN_SITE = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-rust-bin/files
KILN_RUST_BIN_SITE_METHOD = local
KILN_RUST_BIN_LICENSE = GPL-3.0
KILN_RUST_BIN_DEPENDENCIES = zlib jpeg

define KILN_RUST_BIN_BUILD_CMDS
	cd $(@D) && sha256sum -c SHA256SUMS
endef

define KILN_RUST_BIN_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/kiln-host $(TARGET_DIR)/usr/bin/kiln-host
	$(INSTALL) -D -m 0755 $(@D)/kiln-metadata $(TARGET_DIR)/usr/bin/kiln-metadata
	$(INSTALL) -D -m 0755 $(@D)/kiln-agent $(TARGET_DIR)/usr/bin/kiln-agent
endef

$(eval $(generic-package))
