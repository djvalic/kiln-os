# Kiln's print start waits, shared by the printers' modules: ad5x_soak on
# the AD5X, creator5_print on the Creator 5. Not a config section; the
# modules import it.
#
# CancelWatch: a cancel (Moonraker printer.print.cancel, Klipper's
#   pause_resume/cancel endpoint: Fluidd, Mainsail, HelixScreen) queues
#   CANCEL_PRINT behind the running G-code command, which during the print
#   start is all of PRINT_START (minutes). hook() (at klippy:connect) wraps
#   the endpoint so the cancel is noted when it arrives: `active` from its
#   arrival until CANCEL_PRINT has run. check() raises "Print start
#   cancelled" then; a wait calling it each second ends within a second.
#   Webhooks has no public way to wrap an endpoint: its _endpoints.
# wait_heater(): M109's wait (the heater settled at its target) or
#   TEMPERATURE_WAIT's (MINIMUM/MAXIMUM), calling check() each second.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging


class CancelWatch:
    def __init__(self, printer, owner):
        self.printer = printer
        self.owner = owner      # the module's name, for the log line
        self.active = False

    def hook(self):
        webhooks = self.printer.lookup_object('webhooks', None)
        endpoints = getattr(webhooks, '_endpoints', None)
        orig = (endpoints or {}).get("pause_resume/cancel")
        if orig is None:
            logging.info("%s: no pause_resume/cancel endpoint; a cancel"
                         " waits for the print start to end", self.owner)
            return

        def cancel(web_request):
            self.active = True
            try:
                orig(web_request)
            finally:
                self.active = False
        endpoints["pause_resume/cancel"] = cancel

    def check(self, error):
        """Raise error("Print start cancelled") when a cancel is waiting"""
        if self.active:
            raise error("Print start cancelled")


def wait_heater(printer, heater, check, error, minimum=None, maximum=None):
    """Until the heater is within MINIMUM/MAXIMUM, or without either has
    settled at its target (or has none); check() each second may raise to
    end it. A shutdown ends it with error("Shutdown while heating")."""
    reactor = printer.get_reactor()
    toolhead = printer.lookup_object('toolhead')
    eventtime = reactor.monotonic()
    while not printer.is_shutdown():
        check()
        temp, target = heater.get_temp(eventtime)
        if minimum is not None or maximum is not None:
            if ((minimum is None or temp >= minimum)
                    and (maximum is None or temp <= maximum)):
                return
        elif target <= 0. or not heater.check_busy(eventtime):
            return
        toolhead.get_last_move_time()
        reactor.pause(eventtime + 1.)
        eventtime = reactor.monotonic()
    raise error("Shutdown while heating")
