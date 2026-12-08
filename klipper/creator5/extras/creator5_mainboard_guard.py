# Creator 5 main board: reset it from the host when it stops answering
# (docs/creator5/mainboard-firmware.md, "Stage S")
#
# The stock main-board firmware has no watchdog: when it hangs, enabled
# motors stay energized and the bed and chamber heater outputs stay at
# their last level until NRST or a power cycle (docs/creator5/klipper.md).
# The X2600 drives the board's NRST and BOOT0, so the host can bound that
# hang: when Klipper loses the main board, this runs kiln-mainboard-reset,
# which holds NRST low for 200 ms with BOOT0 low (the board restarts its
# application, never the ROM boot loader).
#
#   [creator5_mainboard_guard]
#   #auto_reset: True     # reset on "Lost communication with MCU 'mcu'"
#   #mcu: mcu             # the main board's [mcu] name
#   #command: /usr/bin/kiln-mainboard-reset
#
# The trigger is Klipper's own timeout for the MCU: mcu.py's check_timeout
# calls printer.invoke_shutdown("Lost communication with MCU 'mcu'") when
# the board hasn't answered its clock queries for about 5 s, and every
# "klippy:analyze_shutdown" handler gets that message. A shutdown the
# board reports itself ("MCU shutdown", "spontaneous restart") is no
# trigger: the board answers, and its own shutdown turns the motor
# enables off. Nor is a lost toolhead or heater board. Klipper goes into
# shutdown once: when it already is (another cause first), a later loss of
# the main board raises no event; MAINBOARD_RESET is the way then.
#
# The command runs in the background (the shutdown handlers may not
# pause); its exit status is the result. It refuses an automatic reset
# when the last reset was under 30 s ago, and any reset while the main
# board's flashing lock is held.
#
# After the reset Klipper stays in shutdown and the board comes back
# unconfigured: FIRMWARE_RESTART brings it back.
#
# MAINBOARD_RESET [REASON=...]: the same reset by hand. Refused while a
# print runs or is paused (unless Klipper is in shutdown, where nothing
# prints any more); when Klipper is ready, it is shut down first, so the
# board gets its emergency stop and Klipper doesn't count the reset as a
# lost board.
#
# Status (printer.creator5_mainboard_guard): auto_reset, last_reset (wall
# time of the last reset started here, or None), last_reason, last_result
# (running, done, rate_limited, lock_held, failed, or empty), resets (the
# completed ones since Klipper started).
#
# Untested on a printer.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging
import subprocess
import time

DEFAULT_COMMAND = '/usr/bin/kiln-mainboard-reset'
LOST_MSG = "Lost communication with MCU '%s'"
# kiln-mainboard-reset's exit status -> result
RESULTS = {0: 'done', 3: 'lock_held', 4: 'rate_limited'}
POLL_TIME = 0.1
# The command takes about 0.3 s; it is stopped after this (SIGTERM), and
# killed KILL_DELAY s later if it is still there
COMMAND_TIMEOUT = 10.
KILL_DELAY = 2.


class Creator5MainboardGuard:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.auto_reset = config.getboolean('auto_reset', True)
        self.mcu_name = config.get('mcu', 'mcu')
        self.command = config.get('command', DEFAULT_COMMAND)
        self.lost_msg = LOST_MSG % (self.mcu_name,)
        self.proc = None
        self.proc_started = 0.
        self.proc_terminated = False
        self.poll_timer = None
        self.last_reset = None
        self.last_reason = ''
        self.last_result = ''
        self.resets = 0
        self.printer.register_event_handler("klippy:analyze_shutdown",
                                            self._handle_analyze_shutdown)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command("MAINBOARD_RESET", self.cmd_MAINBOARD_RESET,
                               when_not_ready=True,
                               desc=self.cmd_MAINBOARD_RESET_help)

    def _handle_analyze_shutdown(self, msg, details):
        if not self.auto_reset or msg != self.lost_msg:
            return
        # In the shutdown handlers nothing may pause: start it afterwards
        self.reactor.register_callback(
            lambda e: self._start(True, msg))

    def _start(self, auto, reason):
        """Run the command in the background; False if one is running or it
        can't start."""
        if self.proc is not None:
            self._respond("main board reset (%s) not started: one is still"
                          " running" % (reason,))
            return False
        args = [self.command, '--reason', reason]
        if auto:
            args.insert(1, '--auto')
        self.last_reset = time.time()
        self.last_reason = reason
        try:
            self.proc = subprocess.Popen(
                args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, close_fds=True)
        except (OSError, ValueError) as e:
            self.proc = None
            self.last_result = 'failed'
            self._respond("main board reset (%s) failed: can't run %s: %s"
                          % (reason, self.command, e))
            return False
        self.last_result = 'running'
        self.proc_started = self.reactor.monotonic()
        self.proc_terminated = False
        logging.info("creator5_mainboard_guard: resetting the main board"
                     " (%s)", reason)
        if self.poll_timer is None:
            self.poll_timer = self.reactor.register_timer(
                self._poll, self.reactor.NOW)
        else:
            self.reactor.update_timer(self.poll_timer, self.reactor.NOW)
        return True

    def _poll(self, eventtime):
        proc = self.proc
        if proc is None:
            return self.reactor.NEVER
        rc = proc.poll()
        if rc is None:
            elapsed = eventtime - self.proc_started
            if elapsed < COMMAND_TIMEOUT:
                return eventtime + POLL_TIME
            # SIGTERM first: the command then lets NRST go before it ends;
            # SIGKILL only when that doesn't end it
            if not self.proc_terminated:
                self.proc_terminated = True
                proc.terminate()
                return eventtime + POLL_TIME
            if elapsed < COMMAND_TIMEOUT + KILL_DELAY:
                return eventtime + POLL_TIME
            proc.kill()
            proc.wait()
        if self.proc_terminated:
            out = ''
            result = 'failed'
            note = 'no answer in %.0f s, stopped' % (COMMAND_TIMEOUT,)
        else:
            out = proc.stdout.read().decode('utf-8', 'replace').strip()
            result = RESULTS.get(rc, 'failed')
            note = 'exit status %d' % (rc,)
        proc.stdout.close()
        self.proc = None
        self.last_result = result
        if result == 'done':
            self.resets += 1
            msg = ("main board reset (%s). FIRMWARE_RESTART connects to it"
                   " again" % (self.last_reason,))
        else:
            msg = ("main board NOT reset (%s): %s, %s"
                   % (self.last_reason, result, note))
        if out:
            msg += "\n" + out
        self._respond(msg)
        return self.reactor.NEVER

    def _respond(self, msg):
        logging.info("creator5_mainboard_guard: %s", msg)
        try:
            self.printer.lookup_object('gcode').respond_info(msg, log=False)
        except Exception:
            logging.exception("creator5_mainboard_guard: respond")

    def _printing(self):
        print_stats = self.printer.lookup_object('print_stats', None)
        if print_stats is None:
            return False
        state = print_stats.get_status(
            self.reactor.monotonic()).get('state')
        return state in ('printing', 'paused')

    cmd_MAINBOARD_RESET_help = ("Reset the main board (NRST, BOOT0 low);"
                                " FIRMWARE_RESTART afterwards")

    def cmd_MAINBOARD_RESET(self, gcmd):
        reason = gcmd.get('REASON', 'MAINBOARD_RESET')
        if self.proc is not None:
            raise gcmd.error("MAINBOARD_RESET: a reset is still running")
        if not self.printer.is_shutdown():
            if self._printing():
                raise gcmd.error("MAINBOARD_RESET: refused while a print"
                                 " runs or is paused")
            # The board's emergency stop first, and Klipper knows the board
            # goes away
            self.printer.invoke_shutdown("Main board reset by"
                                         " MAINBOARD_RESET")
        if not self._start(False, reason):
            raise gcmd.error("MAINBOARD_RESET: %s" % (self.last_result,))

    def get_status(self, eventtime=None):
        return {'auto_reset': self.auto_reset,
                'last_reset': self.last_reset,
                'last_reason': self.last_reason,
                'last_result': self.last_result,
                'resets': self.resets}


def load_config(config):
    return Creator5MainboardGuard(config)
