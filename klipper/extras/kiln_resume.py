# [kiln_resume]: power-loss resume under Kiln's name
# (docs/devices.md, "Kiln names"). The same module as [ad5x_resume]
# (ad5x_resume.py); a printer's config has one of the two sections. The
# AD5X keeps [ad5x_resume], which is also printer.kiln_resume; another printer
# has [kiln_resume] and only printer.kiln_resume.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from .ad5x_resume import load_config  # noqa: F401
