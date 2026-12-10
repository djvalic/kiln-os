# [kiln_plugins]: the plugin manager under Kiln's name
# (docs/devices.md, "Kiln names"). The same module as [ad5x_plugins]
# (ad5x_plugins.py); a printer's config has one of the two sections. The
# AD5X keeps [ad5x_plugins], which is also printer.kiln_plugins; another printer
# has [kiln_plugins] and only printer.kiln_plugins.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from .ad5x_plugins import load_config  # noqa: F401
