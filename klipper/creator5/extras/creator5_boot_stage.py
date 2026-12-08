# Creator 5: wake MCUs from Flashforge's boot stage after FIRMWARE_RESTART
# (docs/creator5/klipper.md, "The small boards' boot stage")
#
# The level board's Klipper `reset` writes no skip flag, so after a
# FIRMWARE_RESTART it waits in Flashforge's boot stage and the next klippy
# can't identify it. Mainline Klipper has no restart_method that leaves an
# MCU alone. This module runs kiln-boards-wake (the Creator 5 image's
# waker) for the named MCUs once klippy has reset and closed them, before
# the new klippy connects:
#
#   [creator5_boot_stage]
#   mcus: levelboard     # default; each needs its [mcu NAME] section
#
# When: klippy sends "klippy:firmware_restart" (FIRMWARE_RESTART, and
# Kiln's automatic restart of an MCU found in shutdown at start) and then
# "klippy:disconnect", after its reactor has stopped. The MCUs reset in
# the first; every MCU's port is closed in the second, by handlers
# registered before this module's (klippy creates the [mcu] objects before
# any other section). So this module notes the first and runs the waker in
# the second, when no port is held, and only after a firmware restart: a
# plain RESTART or an exit runs nothing. The waker sends "A" only after the
# boot stage's banner and otherwise only Klipper's identify; a board that
# came back by itself is found running and left alone.
#
# The waker blocks klippy's exit for up to TIMEOUT seconds (it listens 24
# s for a banner). Its result goes to klippy.log; a failure is logged, never
# raised: the new klippy then reports the MCU it can't reach.
#
# Untested on a printer.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging, subprocess

WAKER = '/usr/bin/kiln-boards-wake'
BOARDS = ('eheaterboard', 'eboard', 'levelboard')
TIMEOUT = 120.


class Creator5BootStage:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.mcus = config.getlist('mcus', ('levelboard',))
        if not self.mcus:
            raise config.error("[%s] mcus: name at least one MCU"
                               % (config.get_name(),))
        for name in self.mcus:
            if name not in BOARDS:
                raise config.error(
                    "[%s] mcus: '%s' is not a Creator 5 board with a boot "
                    "stage (%s)" % (config.get_name(), name, ', '.join(BOARDS)))
            if not config.has_section('mcu ' + name):
                raise config.error("[%s] mcus: no [mcu %s] section"
                                   % (config.get_name(), name))
        self.restarting = False
        self.printer.register_event_handler("klippy:firmware_restart",
                                            self._firmware_restart)
        self.printer.register_event_handler("klippy:disconnect",
                                            self._disconnect)

    def _firmware_restart(self):
        self.restarting = True

    def _disconnect(self):
        if not self.restarting:
            return
        self.restarting = False
        cmd = [WAKER]
        for name in self.mcus:
            cmd += ['--board', name]
        logging.info("creator5_boot_stage: running %s", ' '.join(cmd))
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=TIMEOUT,
                                  universal_newlines=True, check=False)
        except (OSError, subprocess.SubprocessError) as e:
            logging.error("creator5_boot_stage: %s failed: %s", WAKER, e)
            return
        for line in proc.stdout.splitlines():
            logging.info("creator5_boot_stage: %s", line)
        if proc.returncode:
            logging.warning("creator5_boot_stage: %s exited %d",
                            WAKER, proc.returncode)


def load_config(config):
    return Creator5BootStage(config)
