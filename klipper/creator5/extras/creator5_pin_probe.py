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
# The trigger is creator5_rise_trigger's, shared with the tool alignment
# bowl: armed before every probing move at the rest value plus
# trigger_delta, the rest measured with Z standing still. No calibration,
# no height curve: this is a touch probe, Z 0 where it triggers (z_offset
# as for any [probe]).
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
from . import probe
from .creator5_rise_trigger import RiseTrigger


class PinProbe:
    """The mcu_probe: the rise trigger's endstop, armed before each
    probing move, and the carriage check"""
    def __init__(self, config, probe_offsets, param_helper):
        self.printer = config.get_printer()
        self.rise = RiseTrigger(config, "probe pin")
        # MCU endstop interface
        self.get_mcu = self.rise.get_mcu
        self.add_stepper = self.rise.add_stepper
        self.get_steppers = self.rise.get_steppers
        self.home_start = self.rise.home_start
        self.home_wait = self.rise.home_wait
        self.query_endstop = self.rise.query_endstop
        self.descend = probe.DescendToEndstopHelper(
            config, self, probe_offsets, param_helper)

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

    # Probe session interface
    def start_probe_session(self, gcmd):
        self.check_carriage_empty(gcmd.get_command() or "PROBE")
        self.descend.clear_trigger_positions()
        self.rise.start_session()
        return self

    def run_probe(self, gcmd):
        what = gcmd.get_command() or "PROBE"
        self.check_carriage_empty(what)
        self.rise.arm(what)
        self.descend.descend_until_trigger(gcmd)

    def pull_probed_results(self):
        return self.descend.pull_trigger_positions()

    def end_probe_session(self):
        self.descend.clear_trigger_positions()
        self.rise.end_session()

    def get_status(self):
        return self.rise.get_status()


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
