# [kiln_sound]: the speaker under Kiln's name
# (docs/devices.md, "Kiln names"). The same module as [ad5x_sound]
# (ad5x_sound.py); a printer's config has one of the two sections. The
# AD5X keeps [ad5x_sound], which is also printer.kiln_sound; another printer
# has [kiln_sound] and only printer.kiln_sound.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from .ad5x_sound import load_config  # noqa: F401
