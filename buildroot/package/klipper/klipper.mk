################################################################################
#
# klipper
#
################################################################################

# Host Klipper. The boards' firmware may be older (klipper/mcu-dicts):
# tools/test_image.sh checks this host against their data dictionaries.
# tools/bump_upstream.py sets both lines (DESCRIBE: git describe of it).
KLIPPER_VERSION = 29d4ec2d6d840ee839333306003a400da186d41d
KLIPPER_DESCRIBE = v0.13.0-827-g29d4ec2d6
KLIPPER_SITE = $(call github,Klipper3d,klipper,$(KLIPPER_VERSION))
KLIPPER_LICENSE = GPL-3.0
KLIPPER_LICENSE_FILES = COPYING
KLIPPER_DEPENDENCIES = host-python3 python3 python-cffi python-greenlet \
	python-jinja2 python-markupsafe python-serial

# Kiln's Klipper files (docs/printers.md): klipper/shared for every
# printer, klipper/<printer> for one (BR2_KILN_PRINTER)
KLIPPER_KILN = $(BR2_EXTERNAL_AD5X_PATH)/../klipper
KLIPPER_PRINTER = $(call qstrip,$(BR2_KILN_PRINTER))
KLIPPER_CHELPER = $(@D)/klippy/chelper

# klippy builds chelper with gcc on first start; the printer has no
# compiler, so build it here with the same flags (minus the x86 SSE ones).
define KLIPPER_BUILD_CMDS
	cd $(KLIPPER_CHELPER) && $(TARGET_CC) $(TARGET_CFLAGS) \
		-Wall -O2 -shared -fPIC -flto -fwhole-program \
		-fno-use-linker-plugin -o c_helper.so \
		$$($(HOST_DIR)/bin/python3 -c 'import ast, sys; \
			t = ast.parse(open("__init__.py").read()); \
			print(" ".join(next(ast.literal_eval(n.value) for n in t.body \
				if isinstance(n, ast.Assign) and \
				getattr(n.targets[0], "id", "") == "SOURCE_FILES")))')
endef

define KLIPPER_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/usr/lib/klipper
	rm -rf $(TARGET_DIR)/usr/lib/klipper/klippy
	cp -a $(@D)/klippy $(TARGET_DIR)/usr/lib/klipper/
	echo "$(KLIPPER_DESCRIBE)-ad5x" \
		> $(TARGET_DIR)/usr/lib/klipper/klippy/.version
	$(INSTALL) -m 0644 -t $(TARGET_DIR)/usr/lib/klipper/klippy/extras \
		$(KLIPPER_KILN)/shared/extras/*.py
	# Moonraker serves these read-only (config_examples, docs roots) and
	# warns when they are missing. Docs without their images (~2 MB).
	rm -rf $(TARGET_DIR)/usr/lib/klipper/config $(TARGET_DIR)/usr/lib/klipper/docs
	cp -a $(@D)/config $(TARGET_DIR)/usr/lib/klipper/
	mkdir -p $(TARGET_DIR)/usr/lib/klipper/docs
	cp -a $(@D)/docs/*.md $(TARGET_DIR)/usr/lib/klipper/docs/
	# Plugins in their own repositories this release offers (INSTALL_PLUGIN)
	$(INSTALL) -D -m 0644 $(KLIPPER_KILN)/shared/plugin-catalog.json \
		$(TARGET_DIR)/usr/share/ad5x/plugin-catalog.json
	$(INSTALL) -D -m 0644 $(KLIPPER_KILN)/shared/catalog-key.json \
		$(TARGET_DIR)/usr/share/ad5x/catalog-key.json
endef

# The printer's own Klipper modules (klipper/<printer>/extras), next to the
# shared ones, on that printer's image only. Here, not in the board's
# post-build: board/common/post-build.sh compiles klippy to bytecode before
# the printer's post-build runs. The printer's config, macros and other
# files are installed by its board/<printer>/post-build.sh.
ifneq ($(wildcard $(KLIPPER_KILN)/$(KLIPPER_PRINTER)/extras/*.py),)
define KLIPPER_INSTALL_PRINTER_EXTRAS
	$(INSTALL) -m 0644 -t $(TARGET_DIR)/usr/lib/klipper/klippy/extras \
		$(KLIPPER_KILN)/$(KLIPPER_PRINTER)/extras/*.py
endef
KLIPPER_POST_INSTALL_TARGET_HOOKS += KLIPPER_INSTALL_PRINTER_EXTRAS
endif

$(eval $(generic-package))
