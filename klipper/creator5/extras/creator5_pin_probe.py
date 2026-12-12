# Creator 5: the toolhead's probe pin as Klipper's probe, with Kiln's
# toolhead firmware (docs/creator5/board-firmware.md section 5.2)
#
# The pin on the toolhead sits on an LC oscillator; pressing the pin
# raises its frequency (on the tested unit: rest about 1.582 MHz, noise
# about 3 Hz, up to +28 kHz under a firm push, analog with the force). The
# toolhead board counts it with Kiln's frequency counter (TIM1, PA12;
# creator5_eddy's FreqCountSensor) and mainline's trigger_analog stops the
# Z move on the MCU when the frequency passes a threshold.
#
# The rest frequency drifts (temperature, a little creep after a push), so
# the threshold is not fixed: before every probing move the module takes
# the median over rest_time with Z standing still and arms at that plus
# trigger_delta. Within one session (G28 Z's two touches, a PROBE's
# samples) a rest value more than half trigger_delta over the first stops
# the command: the pin would still be held. No calibration, no height curve: this is a touch probe,
# Z 0 where it triggers (z_offset as for any [probe]).
#
#   [creator5_pin_probe]
#   freqcount_mcu: eboard
#   freqcount_mode: frequency   # required: the value rises on a push
#   trigger_delta: 2000         # Hz over rest
#   rest_time: 0.3              # s of samples for the rest value
#   x_offset, y_offset, z_offset, speed, lift_speed, samples, ...: as [probe]
#
# Gives the standard `probe` object and probe:z_virtual_endstop, so G28 Z,
# PROBE, PROBE_ACCURACY, bed_mesh and the rest work as with any probe.
#
# A tool's nozzle sits below the pin: every probing move (G28 Z too) is
# refused unless the toolchanger reads the carriage empty (tool_number -1).
# The config's macros check the same before anything moves; this is the
# check at the move itself.
#
# Bench (2026-12-11): trigger at rest + 2000 Hz, 5 probes at 2 mm/s within
# 0.0031 mm; no trigger with the pin untouched (3 s armed, twice).
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from . import probe, trigger_analog
from .creator5_eddy import FreqCountSensor, FLAG_FREQ, MAX_RAW

# Out-of-range check around the rest value: a stopped or detached
# oscillator reads far off it (the MCU stops the move with an error); a
# full push is under 2 %
RANGE_FRACTION = 0.10


class PinProbe:
    """The mcu_probe: trigger_analog's endstop interface, armed at the
    rest value plus trigger_delta before each probing move."""
    def __init__(self, config, probe_offsets, param_helper):
        self.printer = config.get_printer()
        self.sensor = FreqCountSensor(config)
        if self.sensor.mode != FLAG_FREQ:
            raise config.error("[%s]: freqcount_mode must be frequency (a"
                               " push raises the value)" % config.get_name())
        self.delta = config.getfloat('trigger_delta', 2000., minval=200.)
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
        self.descend = probe.DescendToEndstopHelper(
            config, self, probe_offsets, param_helper)
        self.listen = None
        self.last_rest = self.last_armed = None
        self.session_rest = None

    # The sensor streams only while a client listens, and trigger_analog
    # stops the move with an error after a few sample periods without one:
    # a client stays on from the start of the session to its end
    def _listener(self):
        state = {'vals': [], 'done': False}

        def cb(msg):
            if state['done']:
                return False
            state['vals'].extend(row[1] for row in msg.get('data', ()))
            return True
        self.sensor.add_client(cb)
        return state

    def _stop_listening(self):
        if self.listen is not None:
            self.listen['done'] = True
            self.listen = None

    def check_carriage_empty(self, what):
        tc = self.printer.lookup_object('toolchanger', None)
        if tc is None:
            raise self.printer.command_error(
                "%s: no toolchanger to show the carriage empty" % (what,))
        eventtime = self.printer.get_reactor().monotonic()
        tool = tc.get_status(eventtime).get('tool_number')
        if tool != -1:
            raise self.printer.command_error(
                "%s: the carriage isn't empty (tool_number %s); a tool's"
                " nozzle sits below the probe pin" % (what, tool))

    def rest_value(self):
        """Median over rest_time with Z standing still (Hz)"""
        toolhead = self.printer.lookup_object('toolhead')
        toolhead.wait_moves()
        reactor = self.printer.get_reactor()
        self.listen['vals'] = []
        reactor.pause(reactor.monotonic() + self.rest_time + 0.1)
        vals = sorted(self.listen['vals'])
        if len(vals) < 5:
            raise self.printer.command_error(
                "probe pin: no samples from the toolhead's counter")
        return vals[len(vals) // 2]

    def arm(self, rest):
        to_raw = self.sensor.convert_frequency_to_raw
        sos = self.trig.get_sos_filter()
        sos.set_filter_design(None)
        sos.set_offset_scale(0, 1.)
        lo = max(0, to_raw(rest * (1. - RANGE_FRACTION)))
        hi = min(MAX_RAW, to_raw(rest * (1. + RANGE_FRACTION)))
        self.trig.set_raw_range(lo, hi)
        self.trig.set_trigger('gt', to_raw(rest + self.delta))
        self.last_rest, self.last_armed = rest, rest + self.delta

    def query_endstop(self, print_time):
        # Whether the pin reads pushed now, against the last rest value
        if self.last_rest is None:
            return False
        state = self._listener()
        try:
            reactor = self.printer.get_reactor()
            reactor.pause(reactor.monotonic() + 0.2)
            vals = state['vals']
        finally:
            state['done'] = True
        return bool(vals) and max(vals) > self.last_armed

    # Probe session interface
    def start_probe_session(self, gcmd):
        self.check_carriage_empty(gcmd.get_command() or "PROBE")
        self.descend.clear_trigger_positions()
        self._stop_listening()
        self.listen = self._listener()
        self.session_rest = None
        return self

    def run_probe(self, gcmd):
        what = gcmd.get_command() or "PROBE"
        self.check_carriage_empty(what)
        rest = self.rest_value()
        # Between the samples of one session the bed only lifts off the
        # pin: a rest value well over the first means the pin is still
        # held (arming over a push would run the bed further into it)
        if self.session_rest is None:
            self.session_rest = rest
        elif rest > self.session_rest + self.delta / 2.:
            raise self.printer.command_error(
                "%s: the probe pin still reads pushed (%.0f Hz, %.0f over"
                " this session's first rest value)"
                % (what, rest, rest - self.session_rest))
        self.arm(rest)
        self.descend.descend_until_trigger(gcmd)

    def pull_probed_results(self):
        return self.descend.pull_trigger_positions()

    def end_probe_session(self):
        self.descend.clear_trigger_positions()
        self._stop_listening()

    def get_status(self):
        return {'rest_hz': self.last_rest, 'trigger_hz': self.last_armed}


class Creator5PinProbe:
    """The `probe` object (as bltouch's PrinterBLTouch)"""
    def __init__(self, config):
        self.printer = config.get_printer()
        self.probe_offsets = probe.ProbeOffsetsHelper(config)
        self.param_helper = probe.ProbeParameterHelper(config)
        self.mcu_probe = PinProbe(config, self.probe_offsets,
                                  self.param_helper)
        self.probe_session = probe.SampleAveragingHelper(
            config, self.param_helper, self.mcu_probe.start_probe_session)
        query = self.mcu_probe.query_endstop
        self.cmd_helper = probe.ProbeCommandHelper(config, self, query)
        probe.HomingViaProbeHelper(config, self.probe_offsets.get_offsets()[2],
                                   query)

    def get_probe_params(self, gcmd=None):
        return self.param_helper.get_probe_params(gcmd)

    def get_offsets(self, gcmd=None):
        return self.probe_offsets.get_offsets(gcmd)

    def get_status(self, eventtime):
        status = dict(self.cmd_helper.get_status(eventtime))
        status.update(self.mcu_probe.get_status())
        return status

    def start_probe_session(self, gcmd):
        return self.probe_session.start_probe_session(gcmd)


def load_config(config):
    obj = Creator5PinProbe(config)
    config.get_printer().add_object('probe', obj)
    return obj
