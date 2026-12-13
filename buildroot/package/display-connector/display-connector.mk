################################################################################
#
# display-connector
#
################################################################################

# OpenNeptune3D's touch screen service for the Neptune 4's TJC screen, the
# commit the owner's Neptune OS runs (
# package/printer/display-connector).
DISPLAY_CONNECTOR_VERSION = a9c7a63fabb47b13135d07da984e0c45a30d67dc
DISPLAY_CONNECTOR_SITE = $(call github,OpenNeptune3D,display_connector,$(DISPLAY_CONNECTOR_VERSION))
DISPLAY_CONNECTOR_LICENSE = GPL-3.0
DISPLAY_CONNECTOR_LICENSE_FILES = LICENSE
DISPLAY_CONNECTOR_DEPENDENCIES = host-python3 python3 python-nextion \
	python-serial python-pillow python-numpy python-watchdog python-aiohttp

# Run from its directory (display.py imports src.*), as upstream does.
# Bytecode next to the sources, unchecked-hash (valid whatever the file
# times), so "python3 -m display" doesn't compile at every start.
define DISPLAY_CONNECTOR_INSTALL_TARGET_CMDS
	rm -rf $(TARGET_DIR)/usr/lib/display_connector
	mkdir -p $(TARGET_DIR)/usr/lib/display_connector
	cp -a $(@D)/display.py $(@D)/src $(TARGET_DIR)/usr/lib/display_connector/
	$(HOST_DIR)/bin/python3 -m compileall -q -j0 \
		--invalidation-mode unchecked-hash \
		-s $(TARGET_DIR) -p / \
		$(TARGET_DIR)/usr/lib/display_connector
endef

$(eval $(generic-package))
