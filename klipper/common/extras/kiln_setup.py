# [kiln_setup]: the setup wizard under Kiln's name
# (docs/devices.md, "Kiln names"). The same module as [ad5x_setup]
# (ad5x_setup.py); a printer's config has one of the two sections. The
# AD5X keeps [ad5x_setup], which is also printer.kiln_setup; another printer
# has [kiln_setup] and only printer.kiln_setup.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from .ad5x_setup import load_config  # noqa: F401
