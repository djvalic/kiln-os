# [kiln_nozzle]: the nozzle size under Kiln's name
# (docs/devices.md, "Kiln names"). The same module as [ad5x_nozzle]
# (ad5x_nozzle.py); a printer's config has one of the two sections. The
# AD5X keeps [ad5x_nozzle], which is also printer.kiln_nozzle; another
# printer has [kiln_nozzle] (Kiln's core kiln.cfg) and only
# printer.kiln_nozzle.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from .ad5x_nozzle import load_config  # noqa: F401
