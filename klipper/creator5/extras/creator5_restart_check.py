# Creator 5: shut down when a board restarts while Klipper is ready
# (docs/creator5/mainboard-firmware.md, "Stage A status")
#
# Klipper checks a board's configuration only while connecting. When a
# board restarts and answers again at once (an NRST pulse, a watchdog
# reset, a brown-out), Klipper may not notice: on our 5 Pro it took the
# restarted clock for drift ("Resetting prediction variance") and stayed
# ready with the board's sensors frozen. Every few seconds this asks each
# listed board for its configuration (Klipper's get_config) and shuts
# down when one answers that it is not configured:
#
#   [creator5_restart_check]
#   #mcus: mcu            # the [mcu] names to check, comma separated
#   #interval: 2.0        # seconds between checks, 0.5 to 30
#
# Only while Klipper is ready. A board that doesn't answer is not this
# module's case: Klipper's own timeout ("Lost communication with MCU")
# handles it, and creator5_mainboard_guard resets the main board then.
# FIRMWARE_RESTART brings the boards back as after any shutdown.
#
# Status (printer.creator5_restart_check): mcus, interval, checks (the
# answers seen since Klipper became ready), last_restart (the name of the
# board that restarted, or empty).
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging

GET_CONFIG = "get_config"
CONFIG_RESP = "config is_config=%c crc=%u is_shutdown=%c move_count=%hu"
RESTART_MSG = "MCU '%s' restarted: no longer configured"


class Creator5RestartCheck:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        names = config.get('mcus', 'mcu')
        self.mcu_names = [n.strip() for n in names.split(',') if n.strip()]
        if not self.mcu_names:
            raise config.error("creator5_restart_check: mcus is empty")
        self.interval = config.getfloat('interval', 2., minval=.5,
                                        maxval=30.)
        self.mcus = []
        self.boards = []
        self.timer = None
        self.checks = 0
        self.last_restart = ''
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        self.printer.register_event_handler("klippy:shutdown",
                                            self._handle_shutdown)

    def _lookup_mcu(self, name):
        obj = 'mcu' if name == 'mcu' else 'mcu ' + name
        try:
            return self.printer.lookup_object(obj)
        except self.printer.config_error:
            raise self.printer.config_error(
                "creator5_restart_check: no [%s] section" % (obj,))

    def _handle_connect(self):
        self.mcus = [(name, self._lookup_mcu(name)) for name in self.mcu_names]

    def _handle_ready(self):
        # After Klipper's own get_config at connect, which uses the same
        # response name and removes its handler when done
        self.boards = []
        for name, mcu in self.mcus:
            cmd = mcu.lookup_command(GET_CONFIG)
            resp = mcu.register_serial_response(
                (lambda params, name=name: self._on_config(name, params)),
                CONFIG_RESP)
            self.boards.append((name, cmd, resp))
        self.timer = self.reactor.register_timer(self._check,
                                                 self.reactor.NOW)

    def _handle_shutdown(self):
        self._stop()

    def _stop(self):
        if self.timer is not None:
            self.reactor.unregister_timer(self.timer)
            self.timer = None
        for _name, _cmd, resp in self.boards:
            resp.unregister()
        self.boards = []

    def _check(self, eventtime):
        if self.printer.is_shutdown():
            return self.reactor.NEVER
        for _name, cmd, _resp in self.boards:
            cmd.send()
        return eventtime + self.interval

    def _on_config(self, name, params):
        # Klipper's serial thread: decide in the reactor
        self.reactor.register_async_callback(
            (lambda e: self._handle_config(name, params)))

    def _handle_config(self, name, params):
        if self.timer is None or self.printer.is_shutdown():
            return
        self.checks += 1
        if params['is_config']:
            return
        self.last_restart = name
        msg = RESTART_MSG % (name,)
        logging.info("creator5_restart_check: %s", msg)
        self._stop()
        self.printer.invoke_shutdown(msg)

    def get_status(self, eventtime=None):
        return {'mcus': list(self.mcu_names), 'interval': self.interval,
                'checks': self.checks, 'last_restart': self.last_restart}


def load_config(config):
    return Creator5RestartCheck(config)
