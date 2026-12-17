################################################################################
#
# display-connector
#
################################################################################

# OpenNeptune3D's touch screen service for the Neptune 4's TJC screen:
# upstream main of 2026-11-19 (merge of PR #85). Neptune OS runs a9c7a63
# (2026-06-09); Kiln's patches are in patches/neptune4max/display-connector.
DISPLAY_CONNECTOR_VERSION = beff19fb73f12292e53a964d923c51749e636e38
DISPLAY_CONNECTOR_SITE = $(call github,OpenNeptune3D,display_connector,$(DISPLAY_CONNECTOR_VERSION))
DISPLAY_CONNECTOR_LICENSE = GPL-3.0
DISPLAY_CONNECTOR_LICENSE_FILES = LICENSE
DISPLAY_CONNECTOR_DEPENDENCIES = host-python3 python3 python-nextion \
	python-serial python-pillow python-numpy python-watchdog python-aiohttp

# Kiln's screen emulator and mirror (kiln_screen/, Kiln's own, GPL-3.0,
# standard library only): installed beside display.py, so
# "python3 -m kiln_screen.mirror" from that directory runs display.py
# with its hooks (S71neptune-display, SCREEN_MIRROR=yes). Upstream's
# files are not changed for it.
DISPLAY_CONNECTOR_KILN = $(BR2_EXTERNAL_AD5X_PATH)/package/display-connector/kiln_screen

# Run from its directory (display.py imports src.*), as upstream does.
# Bytecode next to the sources, unchecked-hash (valid whatever the file
# times), so "python3 -m display" doesn't compile at every start.
define DISPLAY_CONNECTOR_INSTALL_TARGET_CMDS
	rm -rf $(TARGET_DIR)/usr/lib/display_connector
	mkdir -p $(TARGET_DIR)/usr/lib/display_connector
	cp -a $(@D)/display.py $(@D)/src $(TARGET_DIR)/usr/lib/display_connector/
	$(INSTALL) -D -m 0644 -t $(TARGET_DIR)/usr/lib/display_connector/kiln_screen \
		$(DISPLAY_CONNECTOR_KILN)/*.py
	$(INSTALL) -D -m 0644 -t $(TARGET_DIR)/usr/lib/display_connector/kiln_screen/static \
		$(DISPLAY_CONNECTOR_KILN)/static/*
	$(HOST_DIR)/bin/python3 -m compileall -q -j0 \
		--invalidation-mode unchecked-hash \
		-s $(TARGET_DIR) -p / \
		$(TARGET_DIR)/usr/lib/display_connector
endef

$(eval $(generic-package))
