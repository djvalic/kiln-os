# Creator 5: a touch trigger on an LC sensor counted by Kiln's frequency
# counter: the toolhead's probe pin (creator5_pin_probe) and the level
# board's tool alignment bowl (creator5_tool_align).
#
# Both sensors' frequency rises when something presses them (the pin: rest
# about 1.582 MHz, noise about 3 Hz, a light touch +11 kHz; the bowl: rest
# about 1.391 MHz, noise about 80 Hz, a touch on the rim +2.4 to +24 kHz;
# measured 2026-12-11/12). The bowl's also falls when its rim is pushed
# sideways (by up to 8 kHz, by hand and by the pin, 2026-12-12), so the
# bowl triggers on a change either way (trigger_direction: either: the
# board subtracts the rest value and fires on its absolute value). The
# rest value drifts (temperature, a little
# creep after a push), so the threshold is not fixed: before every touch
# the median over rest_time is taken with the motion stopped and
# mainline's trigger_analog is armed at that plus trigger_delta (or,
# either way, at that plus or minus trigger_delta), on the board that
# counts the sensor. Values more than 10 % off rest stop the
# move on the board (a stopped or detached oscillator; a full push is
# under 2 %). Within one session (a G28 Z, a PROBE's samples, one bowl
# measurement) a rest value more than half trigger_delta over the one
# before it (either way: off it) stops the command: the sensor is still
# being pressed by the last touch. Against the one before, not the first:
# the rest value drifts slowly (-211 Hz over one sideways cylinder
# measurement started right after a print, the toolhead cooling), more
# than half a light trigger over a long session.
#
# Config options, in the section of the module that uses it:
#   freqcount_mcu, freqcount_rate, ...: as creator5_eddy's counter
#   freqcount_mode: frequency   # required: the value rises on a touch
#   trigger_delta: 2000         # Hz over rest
#   trigger_direction: rise     # rise, or either (the module that uses it
#                               # sets the default: the bowl's is either)
#   rest_time: 0.3              # s of samples for the rest value
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from . import trigger_analog
from .creator5_eddy import FreqCountSensor, FLAG_FREQ, MAX_RAW

RANGE_FRACTION = 0.10
MIN_SAMPLES = 5
DIRECTIONS = {'rise': 'rise', 'either': 'either'}


class RiseTrigger:
    def __init__(self, config, name="sensor", direction='rise'):
        self.printer = config.get_printer()
        self.name = name
        self.sensor = FreqCountSensor(config)
        if self.sensor.mode != FLAG_FREQ:
            raise config.error("[%s]: freqcount_mode must be frequency (a"
                               " touch raises the value)" % config.get_name())
        self.delta = config.getfloat('trigger_delta', 2000., minval=200.)
        self.direction = config.getchoice('trigger_direction', DIRECTIONS,
                                          direction)
        self.rest_time = config.getfloat('rest_time', 0.3, minval=0.05,
                                         maxval=2.)
        self.trig = trigger_analog.MCU_trigger_analog(self.sensor)
        dispatch = self.trig.get_dispatch()
        # MCU endstop interface
        self.get_mcu = self.trig.get_mcu
        self.add_stepper = dispatch.add_stepper
        self.get_steppers = self.trig.get_steppers
        self.home_start = self.trig.home_start
        self.home_wait = self.trig.home_wait
        self.listen = None
        self.session_rest = None
        self.last_rest = self.last_armed = None

    # The sensor streams only while a client listens, and trigger_analog
    # stops the move with an error after a few sample periods without one:
    # a client stays on from the start of a session to its end
    def _listener(self):
        state = {'vals': [], 'done': False}

        def cb(msg):
            if state['done']:
                return False
            state['vals'].extend(row[1] for row in msg.get('data', ()))
            return True
        self.sensor.add_client(cb)
        return state

    def start_session(self):
        self.end_session()
        self.listen = self._listener()
        self.session_rest = None

    def end_session(self):
        if self.listen is not None:
            self.listen['done'] = True
            self.listen = None

    def rest_value(self):
        """Median over rest_time with the motion stopped (Hz)"""
        if self.listen is None:
            raise self.printer.command_error(
                "%s: internal error: no session" % (self.name,))
        self.printer.lookup_object('toolhead').wait_moves()
        reactor = self.printer.get_reactor()
        self.listen['vals'] = []
        reactor.pause(reactor.monotonic() + self.rest_time + 0.1)
        vals = sorted(self.listen['vals'])
        if len(vals) < MIN_SAMPLES:
            raise self.printer.command_error(
                "%s: no samples from the sensor's counter" % (self.name,))
        return vals[len(vals) // 2]

    def arm(self, what):
        """Measure rest and arm the trigger for the next move"""
        rest = self.rest_value()
        if self.session_rest is None:
            self.session_rest = rest
        else:
            off = rest - self.session_rest
            if self.direction == 'either':
                held = abs(off) > self.delta / 2.
            else:
                held = off > self.delta / 2.
            if held:
                raise self.printer.command_error(
                    "%s: the %s still reads pressed (%.0f Hz, %+.0f against"
                    " the rest value before the last touch)"
                    % (what, self.name, rest, off))
            self.session_rest = rest
        to_raw = self.sensor.convert_frequency_to_raw
        sos = self.trig.get_sos_filter()
        sos.set_filter_design(None)
        lo = max(0, to_raw(rest * (1. - RANGE_FRACTION)))
        hi = min(MAX_RAW, to_raw(rest * (1. + RANGE_FRACTION)))
        self.trig.set_raw_range(lo, hi)
        if self.direction == 'either':
            # The board subtracts rest and fires on |value| >= delta
            raw_rest = to_raw(rest)
            sos.set_offset_scale(-raw_rest, 1.)
            self.trig.set_trigger('abs_ge',
                                  to_raw(rest + self.delta) - raw_rest)
        else:
            sos.set_offset_scale(0, 1.)
            self.trig.set_trigger('gt', to_raw(rest + self.delta))
        self.last_rest, self.last_armed = rest, rest + self.delta
        return rest

    def is_pressed(self, value):
        """Whether a value (Hz) is past the last armed trigger"""
        if self.last_rest is None:
            return False
        if self.direction == 'either':
            return abs(value - self.last_rest) >= self.delta
        return value > self.last_armed

    def describe_trigger(self):
        if self.last_rest is None:
            return None
        if self.direction == 'either':
            return "below %.0f or above %.0f Hz" % (
                self.last_rest - self.delta, self.last_rest + self.delta)
        return "above %.0f Hz" % (self.last_armed,)

    def query_endstop(self, print_time=None):
        """Whether the sensor reads pressed now, against the last rest
        value (False before anything was armed)"""
        if self.last_rest is None:
            return False
        state = self._listener()
        try:
            reactor = self.printer.get_reactor()
            reactor.pause(reactor.monotonic() + 0.2)
            vals = state['vals']
        finally:
            state['done'] = True
        return any(self.is_pressed(v) for v in vals)

    def get_status(self):
        low = None
        if self.direction == 'either' and self.last_rest is not None:
            low = self.last_rest - self.delta
        return {'rest_hz': self.last_rest, 'trigger_hz': self.last_armed,
                'trigger_low_hz': low, 'trigger_direction': self.direction}
