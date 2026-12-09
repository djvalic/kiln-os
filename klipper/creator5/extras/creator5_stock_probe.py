# Creator 5: allow the toolhead probe's stock pin only on stock firmware
# (docs/creator5/klipper.md, "The probe and the toolhead firmware")
#
# The stock toolhead firmware fakes a pin, PG0, for its eddy probe
# (klipper/creator5/probe-stock.cfg: [probe] pin: ^!eboard:PG0). Kiln's
# mainline firmware for the same board has port G in its pin list, so
# Klipper would configure PG0 there as a real GPIO, on a chip believed to
# have no port G. This module stops Klipper with a config error, after the
# MCUs' identify and before any config is sent to them, unless the MCU's
# data dictionary has Flashforge's probe commands:
#
#   [creator5_stock_probe]
#   #mcu: eboard      # the toolhead board's [mcu NAME]
#
# probe-stock.cfg is only included when the toolhead answered identify
# with those commands at this start (S60kiln-boards-wake); this is the
# check for a stale include (a reflash without a restart of the host) or
# the file included by hand.
#
# Our own code, from the stock and mainline dictionaries' command lists.
# Untested on a printer.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.

# Commands of the stock toolhead firmware's eddy probe (its data
# dictionary); mainline Klipper has neither
STOCK_PROBE_CMDS = ("set_trigger_threshold threshold=%i",
                    "endstop_recover_state oid=%c")


class Creator5StockProbe:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.mcu_name = config.get('mcu', 'eboard')
        self.found = None
        self.printer.register_event_handler("klippy:mcu_identify",
                                            self._handle_mcu_identify)

    def _handle_mcu_identify(self):
        error = self.printer.config_error
        obj = 'mcu' if self.mcu_name == 'mcu' else 'mcu ' + self.mcu_name
        mcu = self.printer.lookup_object(obj, None)
        if mcu is None:
            raise error("[creator5_stock_probe]: no [%s] section" % (obj,))
        missing = [c.split()[0] for c in STOCK_PROBE_CMDS
                   if mcu.try_lookup_command(c) is None]
        self.found = not missing
        if missing:
            raise error(
                "[creator5_stock_probe]: MCU '%s' has no %s: not the stock"
                " toolhead firmware, so its PG0 would be a real pin. Leave"
                " probe-stock.cfg out (docs/creator5/klipper.md)"
                % (self.mcu_name, ", ".join(missing)))

    def get_status(self, eventtime=None):
        return {'mcu': self.mcu_name, 'stock_firmware': self.found}


def load_config(config):
    return Creator5StockProbe(config)
