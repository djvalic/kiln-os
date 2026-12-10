# Creator 5: the level board's eddy probe as a probe_eddy_current sensor
# (docs/creator5/board-firmware.md section 6)
#
# Correction, 2026-12-10: on the printer the level board's sensor reads the
# tool alignment bowl under the plate (a touch on its rim moves it and trips
# stock's PD0), not the bed; the bed probe is the toolhead's pin
# (docs/creator5/hardware.md section 10). Kept: the same counter is what
# the bowl needs once the level board runs Kiln's firmware.
#
# The level board (N32G430) reads its bed probe, an LC oscillator on PA0,
# with Kiln's frequency counter (klipper/mcu-patches/creator5/0009:
# TIM8 counts the oscillator, TIM2 times each block of counts). This
# module is that counter's host side, in the shape mainline's
# probe_eddy_current expects of a sensor (the interface of its ldc1612
# helper), so probing, PROBE_EDDY_CURRENT_CALIBRATE, bed_mesh and
# everything else that uses Klipper's probe work as with any eddy probe:
#
#   [probe_eddy_current levelboard]
#   sensor_type: creator5_eddy       # Kiln host patch 0011 loads this module
#   freqcount_mcu: levelboard        # default
#   freqcount_mode: period           # or frequency (see below)
#   z_offset / descend_z, x_offset, y_offset: as for any eddy probe
#
# Modes: probe_eddy_current triggers when the value rises past its
# calibrated threshold, so the value has to grow as the bed comes near.
# "frequency" reports the oscillator's frequency (Hz); "period" reports
# its period (ns), which grows as the frequency drops. Which one the
# level board needs is not verified: one recovery of the stock firmware
# says the frequency drops near the bed (period, the default). Check
# with the dump (freqcount/dump_freqcount) before calibrating.
#
# Each sample carries its own MCU clock, and values are converted with
# the MCU clock rate Klipper measures (the board runs from its internal
# RC oscillator, which drifts with temperature).
#
# Untested on a printer.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging, math, struct
from . import bulk_sensor

BATCH_UPDATES = 0.100
MAX_RAW = 0x03ffffff  # probe_eddy_current's MAX_VALID_RAW_VALUE
ERROR_MASK = 0xffff0000
MODES = {'period': 0, 'frequency': 1}
FLAG_FREQ = 1
PRESCALERS = {1: 0, 2: 1, 4: 2, 8: 3}
MCU_TICKS_MAX_SHIFT = 31


class FreqCountSensor:
    def __init__(self, config, calibration=None):
        self.printer = config.get_printer()
        self.name = config.get_name().split()[-1]
        self.calibration = calibration
        mcu_name = config.get('freqcount_mcu', 'levelboard')
        self.mcu = self.printer.lookup_object(
            'mcu' if mcu_name == 'mcu' else 'mcu ' + mcu_name)
        self.mode = config.getchoice('freqcount_mode', MODES, 'period')
        # 400 samples/s as the ldc1612: probe_eddy_current's tap filter
        # is pre-generated for that rate (others need SciPy)
        self.rate = config.getfloat('freqcount_rate', 400., minval=20.,
                                    maxval=1000.)
        self.filter = config.getint('freqcount_filter', 0, minval=0,
                                    maxval=15)
        self.prescaler = config.getchoice(
            'freqcount_prescaler', {str(p): p for p in PRESCALERS}, '1')
        self.min_hz = config.getfloat('min_sensor_hz', 100000., above=0.)
        self.max_hz = config.getfloat('max_sensor_hz', 5000000.,
                                      above=self.min_hz)
        self.oid = self.mcu.create_oid()
        self.query_cmd = None
        self.shift = 0
        self._errors = {}
        self.last_error_count = 0
        self.lost = 0
        self.last_sequence = 0
        self.mcu.add_config_cmd("config_freqcount oid=%d" % (self.oid,))
        self.mcu.add_config_cmd(
            "query_freqcount oid=%d rest_ticks=0 flags=0 shift=0 filter=0"
            " prescale=0" % (self.oid,), on_restart=True)
        self.mcu.register_config_callback(self._build_config)
        self.bulk_queue = bulk_sensor.BulkDataQueue(self.mcu, oid=self.oid)
        self.batch_bulk = bulk_sensor.BatchBulkHelper(
            self.printer, self._process_batch, self._start_measurements,
            self._finish_measurements, BATCH_UPDATES)
        hdr = ('time', 'frequency' if self.mode else 'period_ns', 'z')
        self.batch_bulk.add_mux_endpoint("freqcount/dump_freqcount",
                                         "sensor", self.name, {'header': hdr})

    # Interface used by probe_eddy_current and trigger_analog
    def setup_trigger_analog(self, trigger_analog_oid):
        self.mcu.add_config_cmd(
            "freqcount_attach_trigger_analog oid=%d trigger_analog_oid=%d"
            % (self.oid, trigger_analog_oid), is_init=True)

    def get_mcu(self):
        return self.mcu

    def get_samples_per_second(self):
        return self.rate

    def add_client(self, cb):
        self.batch_bulk.add_client(cb)

    def lookup_sensor_error(self, error):
        return self._errors.get(error, "Unknown freqcount error %d" % error)

    def convert_raw_to_frequency(self, raw):
        return raw * self._raw_scale()

    def convert_frequency_to_raw(self, value):
        return int(value / self._raw_scale() + .5)

    # Conversion: raw = (counts << shift) / ticks (frequency mode) or
    # (ticks << shift) / counts (period mode); one count is "prescaler"
    # oscillator edges, ticks are MCU clock ticks
    def _mcu_freq(self):
        try:
            clock = self.mcu.print_time_to_clock(
                self.mcu.estimated_print_time(
                    self.printer.get_reactor().monotonic()))
            span = (self.mcu.clock_to_print_time(clock + 1000000)
                    - self.mcu.clock_to_print_time(clock))
            if span > 0.:
                return 1000000. / span
        except Exception:
            logging.exception("freqcount: no clock estimate")
        return float(self.mcu.seconds_to_clock(1.))

    def _raw_scale(self, mcu_freq=None):
        if mcu_freq is None:
            mcu_freq = self._mcu_freq()
        if self.mode == FLAG_FREQ:
            return mcu_freq * self.prescaler / float(1 << self.shift)
        return 1e9 / (mcu_freq * self.prescaler * float(1 << self.shift))

    def _choose_shift(self, mcu_freq):
        # The largest shift that keeps every value in the sensor's range
        # under MAX_RAW (probe_eddy_current's valid raw range)
        if self.mode == FLAG_FREQ:
            top = self.max_hz / self.prescaler / mcu_freq
        else:
            top = mcu_freq * self.prescaler / self.min_hz
        shift = int(math.floor(math.log(MAX_RAW / top, 2)))
        return max(0, min(MCU_TICKS_MAX_SHIFT, shift))

    def _build_config(self):
        self.query_cmd = self.mcu.lookup_command(
            "query_freqcount oid=%c rest_ticks=%u flags=%c shift=%c"
            " filter=%c prescale=%c")
        errors = self.mcu.get_enumerations().get("freqcount_error:", {})
        self._errors = {v: k for k, v in errors.items()}
        self.shift = self._choose_shift(float(self.mcu.seconds_to_clock(1.)))

    # Start, stop, and process message batches
    def _start_measurements(self):
        self.bulk_queue.clear_queue()
        self.last_sequence = 0
        self.last_error_count = self.lost = 0
        rest_ticks = self.mcu.seconds_to_clock(1. / self.rate)
        self.query_cmd.send([self.oid, rest_ticks, self.mode, self.shift,
                             self.filter, PRESCALERS[self.prescaler]])
        logging.info("freqcount starting '%s' measurements", self.name)

    def _finish_measurements(self):
        self.query_cmd.send_wait_ack([self.oid, 0, 0, 0, 0, 0])
        self.bulk_queue.clear_queue()
        logging.info("freqcount finished '%s' measurements", self.name)

    def _decode(self, raw_msgs):
        # (clock32, raw value) pairs, and the number of lost messages
        samples = []
        for params in raw_msgs:
            seq_diff = (params['sequence'] - self.last_sequence) & 0xffff
            self.lost += seq_diff
            self.last_sequence = (params['sequence'] + 1) & 0xffff
            data = bytearray(params['data'])
            for i in range(0, len(data) - 7, 8):
                samples.append(struct.unpack_from('<II', data, i))
        return samples

    def _process_batch(self, eventtime):
        samples = self._decode(self.bulk_queue.pull_queue())
        if not samples:
            return {}
        scale = self._raw_scale(self._mcu_freq())
        out = []
        errors = {}
        for clock32, raw in samples:
            if raw & ERROR_MASK == ERROR_MASK:
                self.last_error_count += 1
                msg = self.lookup_sensor_error(raw & 0xff)
                errors[msg] = errors.get(msg, 0) + 1
                continue
            clock = self.mcu.clock32_to_clock64(clock32)
            ptime = self.mcu.clock_to_print_time(clock)
            out.append((round(ptime, 6), round(raw * scale, 3), 999.9))
        for msg, count in errors.items():
            logging.error("%s: %s (%d)", self.name, msg, count)
        if not out:
            return {}
        if self.calibration is not None:
            self.calibration.apply_calibration(out)
        return {'data': out, 'errors': self.last_error_count,
                'overflows': self.lost}


class Creator5Eddy:
    # The printer object probe_eddy_current loads for
    # "sensor_type: creator5_eddy"
    def create_eddy_sensor(self, config, calibration):
        return FreqCountSensor(config, calibration)


def load_config(config):
    return Creator5Eddy()
