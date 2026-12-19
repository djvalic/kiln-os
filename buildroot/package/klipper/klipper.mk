################################################################################
#
# klipper
#
################################################################################

# Host Klipper. The boards' firmware may be older (klipper/mcu-dicts):
# tools/test_image.sh checks this host against their data dictionaries.
# tools/bump_upstream.py sets both lines (DESCRIBE: git describe of it).
KLIPPER_VERSION = 9ef7a5b018ce7e5c35ea1a5f25ffe332d9bf9247
KLIPPER_DESCRIBE = v0.14.0-17-g9ef7a5b01
KLIPPER_SITE = $(call github,Klipper3d,klipper,$(KLIPPER_VERSION))
KLIPPER_LICENSE = GPL-3.0
KLIPPER_LICENSE_FILES = COPYING
KLIPPER_DEPENDENCIES = host-python3 python3 python-cffi python-greenlet \
	python-jinja2 python-markupsafe python-serial

KLIPPER_AD5X = $(BR2_EXTERNAL_AD5X_PATH)/../klipper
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

# The printer's Klipper config is keyed on the device (BR2_KILN_PRINTER,
# docs/devices.md "Klipper config"), each from its folder klipper/<device>/.
# The devices in KLIPPER_AD5X_CONFIG get the AD5X's, installed where the
# AD5X has always had it (klipper/ad5x/: ad5x.cfg and its parts read-only
# in /usr/share/ad5x/config, the first-boot printer.cfg, unit.cfg,
# local.cfg, plugins.cfg and macros in /usr/share/ad5x/defaults, its
# extras). Every other device gets its own folder when there is one
# (KLIPPER_INSTALL_DEVICE_CONFIG: the Creator 5's, the Neptune 4 Max's).
# Klipper itself, Kiln's extras (klipper/common/extras), the plugins,
# sounds and plugin list go into every image.
KLIPPER_DEVICE = $(or $(call qstrip,$(BR2_KILN_PRINTER)),ad5x)
KLIPPER_AD5X_CONFIG = ad5x
KLIPPER_DEVICE_DIR = $(KLIPPER_AD5X)/$(KLIPPER_DEVICE)

define KLIPPER_INSTALL_KLIPPY
	mkdir -p $(TARGET_DIR)/usr/lib/klipper
	rm -rf $(TARGET_DIR)/usr/lib/klipper/klippy
	cp -a $(@D)/klippy $(TARGET_DIR)/usr/lib/klipper/
	echo "$(KLIPPER_DESCRIBE)-ad5x" \
		> $(TARGET_DIR)/usr/lib/klipper/klippy/.version
	$(INSTALL) -m 0644 -t $(TARGET_DIR)/usr/lib/klipper/klippy/extras \
		$(KLIPPER_AD5X)/common/extras/*.py
	# Moonraker serves these read-only (config_examples, docs roots) and
	# warns when they are missing. Docs without their images (~2 MB).
	rm -rf $(TARGET_DIR)/usr/lib/klipper/config $(TARGET_DIR)/usr/lib/klipper/docs
	cp -a $(@D)/config $(TARGET_DIR)/usr/lib/klipper/
	mkdir -p $(TARGET_DIR)/usr/lib/klipper/docs
	cp -a $(@D)/docs/*.md $(TARGET_DIR)/usr/lib/klipper/docs/
endef

define KLIPPER_INSTALL_AD5X_CONFIG
	# Defaults, included read-only by the printer's printer.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/ad5x.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/ad5x.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/ifs.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/ifs.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/generic-flashforge-ifs.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/generic-flashforge-ifs.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/setup.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/setup.cfg
	# Macros every Kiln printer has (pause at a layer), which ad5x.cfg
	# includes; other printers: next to kiln.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/common/kiln-macros.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/kiln-macros.cfg
	# Its own Klipper modules (the IFS, the bed's load cells, ...)
	$(INSTALL) -m 0644 -t $(TARGET_DIR)/usr/lib/klipper/klippy/extras \
		$(KLIPPER_DEVICE_DIR)/extras/*.py
endef

define KLIPPER_INSTALL_KILN
	# Print macros the AD5X and the Creator 5 share (ad5x.cfg and the
	# Creator 5's print.cfg include it)
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/common/kiln-print.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/kiln-print.cfg
	# Hotend temperatures for printers with more than one hotend
	# ([kiln_tools]; the Creator 5's print.cfg includes it)
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/common/kiln-tools.cfg \
		$(TARGET_DIR)/usr/share/ad5x/config/kiln-tools.cfg
	# Shipped plugins (docs/plugins.md), read-only; the printer's
	# plugins.cfg says which are on
	rm -rf $(TARGET_DIR)/usr/share/ad5x/plugins
	mkdir -p $(TARGET_DIR)/usr/share/ad5x/plugins
	cp -r $(KLIPPER_AD5X)/plugins/. $(TARGET_DIR)/usr/share/ad5x/plugins/
	chmod -R u=rwX,go=rX $(TARGET_DIR)/usr/share/ad5x/plugins
	# The speaker's event sounds (ad5x_sound; tools/make_sounds.py)
	rm -rf $(TARGET_DIR)/usr/share/ad5x/sounds
	mkdir -p $(TARGET_DIR)/usr/share/ad5x/sounds
	cp $(KLIPPER_AD5X)/sounds/*.mid $(TARGET_DIR)/usr/share/ad5x/sounds/
	# Plugins in their own repositories this release offers (INSTALL_PLUGIN)
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/plugin-catalog.json \
		$(TARGET_DIR)/usr/share/ad5x/plugin-catalog.json
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/catalog-key.json \
		$(TARGET_DIR)/usr/share/ad5x/catalog-key.json
endef

define KLIPPER_INSTALL_AD5X_DEFAULTS
	# First-boot templates, copied to printer_data/config once
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/printer.cfg \
		$(TARGET_DIR)/usr/share/ad5x/defaults/printer.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/unit.cfg \
		$(TARGET_DIR)/usr/share/ad5x/defaults/unit.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/local.cfg \
		$(TARGET_DIR)/usr/share/ad5x/defaults/local.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_DEVICE_DIR)/plugins.cfg \
		$(TARGET_DIR)/usr/share/ad5x/defaults/plugins.cfg
	# Templates of the printer's editable macros (macros/*.cfg in the
	# config dir, docs/config-layout.md): ad5x-config-templates (S05)
	# copies them and replaces them when they change
	rm -rf $(TARGET_DIR)/usr/share/ad5x/defaults/macros
	mkdir -p $(TARGET_DIR)/usr/share/ad5x/defaults/macros
	$(INSTALL) -m 0644 -t $(TARGET_DIR)/usr/share/ad5x/defaults/macros \
		$(KLIPPER_DEVICE_DIR)/macros/*.cfg
endef

# Kiln's core for a config that isn't the AD5X's (klipper/common/kiln.cfg:
# the plugin manager), read-only in /usr/share/kiln/klipper/kiln.cfg, which
# the device's printer.cfg includes (an owner's own printer.cfg: one line,
# docs/plugin-api.md "What every printer config provides"). Every device
# but the AD5X, whose ad5x.cfg has it ([ad5x_plugins]).
ifeq ($(KLIPPER_DEVICE),ad5x)
KLIPPER_INSTALL_KILN_CORE =
else
define KLIPPER_INSTALL_KILN_CORE
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/common/kiln.cfg \
		$(TARGET_DIR)/usr/share/kiln/klipper/kiln.cfg
	$(INSTALL) -D -m 0644 $(KLIPPER_AD5X)/common/kiln-macros.cfg \
		$(TARGET_DIR)/usr/share/kiln/klipper/kiln-macros.cfg
endef
endif

# Another device's own folder, klipper/<device>/: its printer.cfg and
# unit.cfg are first-boot templates in /usr/share/kiln/defaults/<device>/
# (copied once to printer_data/config by S05ad5x-data, never replaced);
# its other *.cfg are read-only in /usr/share/kiln/klipper/<device>/, for
# printer.cfg to include by full path; extras/*.py (the printer's own
# Klipper modules) go to Klipper's extras. Without the folder nothing is
# installed.
define KLIPPER_INSTALL_DEVICE_CONFIG
	rm -rf $(TARGET_DIR)/usr/share/kiln/klipper/$(KLIPPER_DEVICE) \
		$(TARGET_DIR)/usr/share/kiln/defaults/$(KLIPPER_DEVICE)
	d=$(KLIPPER_DEVICE_DIR); [ -d $$d ] || exit 0; \
	for f in $$d/*.cfg; do \
		[ -f $$f ] || continue; \
		case $${f##*/} in \
		printer.cfg|unit.cfg) $(INSTALL) -D -m 0644 $$f \
			$(TARGET_DIR)/usr/share/kiln/defaults/$(KLIPPER_DEVICE)/$${f##*/} \
			|| exit 1 ;; \
		*) $(INSTALL) -D -m 0644 $$f \
			$(TARGET_DIR)/usr/share/kiln/klipper/$(KLIPPER_DEVICE)/$${f##*/} \
			|| exit 1 ;; \
		esac; \
	done; \
	for f in $$d/extras/*.py; do \
		[ -f $$f ] || continue; \
		$(INSTALL) -m 0644 $$f $(TARGET_DIR)/usr/lib/klipper/klippy/extras/ \
			|| exit 1; \
	done
endef

ifneq ($(filter $(KLIPPER_DEVICE),$(KLIPPER_AD5X_CONFIG)),)
define KLIPPER_INSTALL_TARGET_CMDS
	$(KLIPPER_INSTALL_KLIPPY)
	$(KLIPPER_INSTALL_AD5X_CONFIG)
	$(KLIPPER_INSTALL_KILN)
	$(KLIPPER_INSTALL_AD5X_DEFAULTS)
	$(KLIPPER_INSTALL_KILN_CORE)
endef
else
define KLIPPER_INSTALL_TARGET_CMDS
	$(KLIPPER_INSTALL_KLIPPY)
	$(KLIPPER_INSTALL_KILN)
	$(KLIPPER_INSTALL_DEVICE_CONFIG)
	$(KLIPPER_INSTALL_KILN_CORE)
endef
endif

$(eval $(generic-package))
