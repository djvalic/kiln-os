# Creator 5: the probe pin as a guard, armed outside homing and probing
#
# Nothing should reach the toolhead's probe pin except during Z homing and
# probing: with the carriage empty the pin is the lowest point (the bed
# meets it first), and with a tool on, the nozzle prints below it. This
# module keeps the probe's endstop armed the rest of the time, with the Z
# motors attached as in a probing move: when the pin triggers, the boards
# stop Z at once and Klipper shuts down ("the probe pin triggered outside
# homing or probing"). Klipper's own homing and probing moves take the pin
# over: the guard steps aside at each homing move's start (after the
# queued moves finish) and comes back holdoff seconds after the last one
# ended.
#
# Stock's toolhead firmware triggers the pin on a change from where it was
# armed, either way (seen on the unit, 2026-12-11: armed with the bed
# against the pin, the bed moving away tripped it), and reads it as clear
# outside homing. So the guard arms only with Z homed and the bed at least
# arm_min_z below the pin's trigger point (the live position while moves
# run): with Z unhomed (after a restart) it stays off, and when Z goes
# unhomed while armed (M84, the idle timeout, RESTART) it lets go.
#
#   [creator5_pin_guard]
#   #holdoff: 2.0       # s after a homing/probing move before re-arming
#   #arm_min_z: 2.0     # mm: the bed at least this far from the pin
#   #rest_time: 0.0002  # s between the pin's checks on the toolhead board
#
# Armed, a dropped link between the boards stops Z too (Klipper's homing
# timeout): that also shuts down, with its own message. Klipper lets a
# two-board homing link go 50 ms without word from the host; the guard is
# armed for hours, and a host stall that long happened on the unit
# (2026-12-11, the accelerometer streaming from the toolhead board), so it
# arms with LINK_TIMEOUT instead: that only sets how long Z keeps moving
# when the link is really gone. PIN_GUARD reports the state.
#
# It uses Klipper's endstop API (home_start / home_wait) as homing does,
# on [probe]'s endstop; it needs probe-stock.cfg's probe. Our own code.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging

import mcu as klipper_mcu

SAMPLE_TIME = 0.000015
SAMPLE_COUNT = 4
CHECK_TIME = 0.5
ARM_DELAY = 0.050
LINK_TIMEOUT = 0.250   # Klipper's own for a one-board homing link


class Creator5PinGuard:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.holdoff = config.getfloat('holdoff', 2., minval=0.5,
                                       maxval=30.)
        self.rest_time = config.getfloat('rest_time', 0.0002,
                                         minval=0.00005, maxval=0.01)
        self.arm_min_z = config.getfloat('arm_min_z', 2., minval=0.5,
                                         maxval=20.)
        self.mcu_endstop = None
        self.armed = False
        self.completion = None
        self.disarming = False
        self.homing = 0
        self.last_homing = 0.
        self.state = 'starting'
        self.trips = 0
        self.timer = None
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        self.printer.register_event_handler("klippy:shutdown",
                                            self._handle_shutdown)
        self.printer.register_event_handler("homing:homing_move_begin",
                                            self._handle_homing_begin)
        self.printer.register_event_handler("homing:homing_move_end",
                                            self._handle_homing_end)
        self.printer.register_event_handler("stepper_enable:motor_off",
                                            self._disarm)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('PIN_GUARD', self.cmd_PIN_GUARD,
                               desc=self.cmd_PIN_GUARD_help)

    def _handle_connect(self):
        probe = self.printer.lookup_object('probe', None)
        mcu_probe = getattr(probe, 'mcu_probe', None)
        endstop = getattr(mcu_probe, 'mcu_endstop', None)
        if endstop is None or not hasattr(endstop, 'home_start'):
            raise self.printer.config_error(
                "creator5_pin_guard: needs [probe] with an endstop pin"
                " (probe-stock.cfg)")
        self.mcu_endstop = endstop

    def _handle_ready(self):
        self.last_homing = self.reactor.monotonic()
        self.state = 'waiting'
        self.timer = self.reactor.register_timer(self._check,
                                                 self.reactor.NOW)

    def _handle_shutdown(self):
        self.armed = False
        self.completion = None
        self.state = 'shutdown'

    # Arming
    def _check(self, eventtime):
        if self.printer.is_shutdown():
            return self.reactor.NEVER
        if self.armed and not self.disarming and not self._z_homed(eventtime):
            # Z unhomed some way other than motor_off: let go of the pin
            # (in a callback: disarming waits for queued moves)
            self.reactor.register_callback(lambda et: self._disarm())
            return eventtime + CHECK_TIME
        if (self.armed or self.homing
                or eventtime < self.last_homing + self.holdoff):
            return eventtime + CHECK_TIME
        why = self._not_clear(eventtime)
        if why is not None:
            self.state = why
            return eventtime + CHECK_TIME
        mcu = self.mcu_endstop.get_mcu()
        try:
            print_time = mcu.estimated_print_time(eventtime)
            if self.mcu_endstop.query_endstop(print_time):
                if self.state != 'pin pressed':
                    logging.info("creator5_pin_guard: the pin reads"
                                 " triggered; not armed")
                self.state = 'pin pressed'
                return eventtime + CHECK_TIME
            # The pin may have been taken over while the query waited
            if self.armed or self.homing or self.printer.is_shutdown():
                return eventtime + CHECK_TIME
            print_time = mcu.estimated_print_time(
                self.reactor.monotonic()) + ARM_DELAY
            completion = self._home_start(print_time)
        except self.printer.command_error as e:
            logging.info("creator5_pin_guard: not armed: %s", e)
            self.state = 'error'
            return eventtime + CHECK_TIME
        self.completion = completion
        self.armed = True
        self.state = 'armed'
        self.reactor.register_callback(
            lambda et, c=completion: self._wait_trigger(c))
        return eventtime + CHECK_TIME

    def _home_start(self, print_time):
        # Klipper reads its link expiry from a module constant; nothing
        # else runs while home_start does (it never waits)
        saved = klipper_mcu.TRSYNC_TIMEOUT
        klipper_mcu.TRSYNC_TIMEOUT = LINK_TIMEOUT
        try:
            return self.mcu_endstop.home_start(
                print_time, SAMPLE_TIME, SAMPLE_COUNT, self.rest_time,
                triggered=True)
        finally:
            klipper_mcu.TRSYNC_TIMEOUT = saved

    def _bed_z(self, eventtime):
        """Where the bed is now: the live position while moves run, else
        (idle) the commanded one"""
        toolhead = self.printer.lookup_object('toolhead')
        report = self.printer.lookup_object('motion_report', None)
        dtrapq = getattr(report, 'dtrapqs', {}).get('toolhead')
        if dtrapq is not None:
            print_time = self.mcu_endstop.get_mcu().estimated_print_time(
                eventtime)
            pos, velocity = dtrapq.get_trapq_position(print_time)
            if pos is not None:
                return pos[2]
        return toolhead.get_position()[2]

    def _z_homed(self, eventtime):
        toolhead = self.printer.lookup_object('toolhead')
        return 'z' in toolhead.get_status(eventtime).get('homed_axes', '')

    def _not_clear(self, eventtime):
        """None when the bed is known to be clear of the pin, else why not:
        stock's pin triggers on a change from where it was armed, so it is
        armed only with nothing near it"""
        if not self._z_homed(eventtime):
            return 'waiting: Z not homed'
        if self._bed_z(eventtime) < self.arm_min_z:
            return ('waiting: the bed within %.1f mm of the pin'
                    % (self.arm_min_z,))
        return None

    def _wait_trigger(self, completion):
        failed = completion.wait()
        if completion is not self.completion or self.disarming:
            return
        if self.printer.is_shutdown():
            return
        self.trips += 1
        self.armed = False
        self.completion = None
        if failed:
            msg = ("Pin guard: the link to the toolhead board dropped while"
                   " the probe pin was armed (Z stopped)")
        else:
            msg = ("Pin guard: the probe pin triggered outside homing or"
                   " probing: something reached the pin (Z stopped)")
        self.state = 'tripped'
        logging.error("creator5_pin_guard: %s", msg)
        self.printer.invoke_shutdown(msg)

    # Homing and probing take the pin
    def _handle_homing_begin(self, hmove):
        self.homing += 1
        self._disarm()

    def _handle_homing_end(self, hmove):
        self.homing = max(0, self.homing - 1)
        self.last_homing = self.reactor.monotonic()

    def _disarm(self):
        if not self.armed or self.disarming:
            return
        self.disarming = True
        try:
            # Disarming stops the Z motors (as the end of a homing move
            # does): only with nothing queued
            self.printer.lookup_object('toolhead').wait_moves()
            mcu = self.mcu_endstop.get_mcu()
            print_time = mcu.estimated_print_time(self.reactor.monotonic())
            self.mcu_endstop.home_wait(print_time)
        finally:
            self.armed = False
            self.completion = None
            self.disarming = False
            if self.state == 'armed':
                self.state = 'waiting'

    def get_status(self, eventtime=None):
        return {'state': self.state, 'armed': self.armed,
                'trips': self.trips}

    cmd_PIN_GUARD_help = "Report the probe pin guard's state"

    def cmd_PIN_GUARD(self, gcmd):
        gcmd.respond_info("pin guard: %s (holdoff %.1f s)"
                          % (self.state, self.holdoff))


def load_config(config):
    return Creator5PinGuard(config)
