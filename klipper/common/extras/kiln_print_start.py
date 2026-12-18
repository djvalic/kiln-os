# Kiln's print start waits, shared by the printers' modules.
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
# The AD5X's ad5x_soak imports these two. Any other printer loads them as
# a config section, which gives the print start's waits under the names
# and parameters ad5x_soak has:
#
#   [kiln_print_start]
#
#   _PRINT_START_HEAT HEATER=<name> [MINIMUM=] [MAXIMUM=]   a heater wait:
#       TEMPERATURE_WAIT's MINIMUM/MAXIMUM, or without either until the
#       heater settles as M109; a cancel ends it.
#   _PRINT_START_SLEEP SECONDS=<s> [MSG=<text>]   a wait a cancel ends,
#       with "<MSG> m:ss" on the screen (a heat soak).
#   printer.kiln_print_start.cancel: a cancel arrived and waits for the
#       running command (the print start's macros check it between steps).
#   Other modules' waits (kiln_tools' WAIT=1) use wait() and check_cancel().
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


class KilnPrintStart:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.cancel_watch = CancelWatch(self.printer, "kiln_print_start")
        self.printer.register_event_handler("klippy:connect",
                                            self.cancel_watch.hook)
        for cmd in ("_PRINT_START_HEAT", "_PRINT_START_SLEEP"):
            self.gcode.register_command(
                cmd, getattr(self, "cmd_" + cmd),
                desc=getattr(self, "cmd_%s_help" % (cmd,)))

    @property
    def cancel(self):
        return self.cancel_watch.active

    def check_cancel(self, gcmd):
        self.cancel_watch.check(gcmd.error)

    def batch(self):
        """Klipper's batch mode (no printer): waits return at once, as
        heaters.py's"""
        return self.printer.get_start_args().get('debugoutput') is not None

    def wait(self, gcmd, heater, minimum=None, maximum=None):
        """As M109 (no minimum/maximum) or TEMPERATURE_WAIT; a cancel ends
        it"""
        if self.batch():
            return

        def check():
            self.check_cancel(gcmd)
        wait_heater(self.printer, heater, check, gcmd.error, minimum, maximum)

    cmd__PRINT_START_HEAT_help = ("PRINT_START: wait for a heater, a cancel"
                                  " ends it: HEATER= [MINIMUM=] [MAXIMUM=]")

    def cmd__PRINT_START_HEAT(self, gcmd):
        name = gcmd.get('HEATER')
        try:
            heater = self.printer.lookup_object('heaters').lookup_heater(name)
        except self.printer.config_error as e:
            raise gcmd.error(str(e))
        self.wait(gcmd, heater,
                  minimum=gcmd.get_float('MINIMUM', None),
                  maximum=gcmd.get_float('MAXIMUM', None))

    cmd__PRINT_START_SLEEP_help = ("PRINT_START: wait SECONDS=, a cancel ends"
                                   " it; MSG= shown with the time left")

    def cmd__PRINT_START_SLEEP(self, gcmd):
        seconds = gcmd.get_float('SECONDS', 0., minval=0.)
        msg = gcmd.get('MSG', '')
        if self.batch() or seconds <= 0.:
            return
        end = self.reactor.monotonic() + seconds
        while not self.printer.is_shutdown():
            self.check_cancel(gcmd)
            now = self.reactor.monotonic()
            left = end - now
            if left <= 0.:
                break
            if msg:
                s = int(left + 0.999)
                self.gcode.run_script_from_command(
                    "M117 %s %d:%02d" % (msg, s // 60, s % 60))
            self.reactor.pause(now + min(1., left))
        if msg:
            self.gcode.run_script_from_command("M117")

    def get_status(self, eventtime):
        return {'cancel': self.cancel}


def load_config(config):
    return KilnPrintStart(config)
