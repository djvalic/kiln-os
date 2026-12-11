# Creator 5: the host checks the temperature range of sensors on boards that
# don't (docs/creator5/klipper.md, "Heater, toolhead board firmware")
#
# Klipper checks a thermistor's range on the board: the host sends the ADC
# limits for min_temp and max_temp and the board shuts down after four
# readings outside them ("ADC out of range"). The stock heater board firmware
# ignores those limits (2026-12-10: a hotend thermistor with max_temp 5 read
# 26 C for minutes, no shutdown), so a hotend past max_temp or an open or
# shorted thermistor goes unnoticed. This module makes the same check on the
# host, for every heater and temperature_sensor read through an ADC on the
# listed boards, and shuts down after `count` readings in a row outside
# min_temp..max_temp:
#
#   [creator5_temp_guard]
#   #mcus: eheaterboard   # the [mcu] names to guard, comma separated
#   #count: 4             # readings in a row outside the range, 1 to 10
#
# A board whose firmware does check (Kiln's) needs no entry; guarding it as
# well does no harm. Readings come every 0.3 s, as on the board.
#
# Status (printer.creator5_temp_guard): mcus, count, guarded (the heater
# and sensor names checked), last_trip (the message of the last shutdown,
# or empty).
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging

TRIP_MSG = ("%s: %.1f C outside %.1f..%.1f C (%d readings, host range check"
            " for board '%s')")


class Guarded:
    """One heater or temperature_sensor: wraps its sensor's callback."""
    def __init__(self, guard, name, obj, mcu_name):
        self.guard, self.name, self.obj = guard, name, obj
        self.mcu_name = mcu_name
        self.outside = 0
        self.tripped = False
        sensor = obj.sensor
        self.callback = sensor.temperature_callback
        sensor.setup_callback(self.temperature_callback)

    def temperature_callback(self, read_time, temp):
        # Klipper calls this from its serial thread: no reactor calls here
        # except invoke_async_shutdown
        self.callback(read_time, temp)
        lo, hi = self.obj.min_temp, self.obj.max_temp
        if lo <= temp <= hi:
            self.outside = 0
            return
        self.outside += 1
        if self.outside >= self.guard.count and not self.tripped:
            self.tripped = True
            self.guard.trip(TRIP_MSG % (self.name, temp, lo, hi,
                                        self.outside, self.mcu_name))


class Creator5TempGuard:
    def __init__(self, config):
        self.printer = config.get_printer()
        names = config.get('mcus', 'eheaterboard')
        self.mcu_names = [n.strip() for n in names.split(',') if n.strip()]
        if not self.mcu_names:
            raise config.error("creator5_temp_guard: mcus is empty")
        self.count = config.getint('count', 4, minval=1, maxval=10)
        self.guarded = []
        self.last_trip = ''
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)

    @staticmethod
    def _adc_mcu(obj):
        """The board name of an ADC sensor, None for any other sensor"""
        sensor = getattr(obj, 'sensor', None)
        mcu_adc = getattr(sensor, 'mcu_adc', None)
        if mcu_adc is None or not hasattr(sensor, 'temperature_callback'):
            return None
        return mcu_adc.get_mcu().get_name()

    def _candidates(self):
        pheaters = self.printer.lookup_object('heaters')
        for name, heater in sorted(pheaters.heaters.items()):
            yield name, heater
        for full, obj in self.printer.lookup_objects('temperature_sensor'):
            if full != 'temperature_sensor':
                yield full.split()[-1], obj

    def _handle_connect(self):
        for mcu_name in self.mcu_names:
            obj = 'mcu' if mcu_name == 'mcu' else 'mcu ' + mcu_name
            if self.printer.lookup_object(obj, None) is None:
                raise self.printer.config_error(
                    "creator5_temp_guard: no [%s]" % (obj,))
        for name, obj in self._candidates():
            mcu_name = self._adc_mcu(obj)
            if mcu_name in self.mcu_names:
                self.guarded.append(Guarded(self, name, obj, mcu_name))
        logging.info("creator5_temp_guard: checking %s",
                     ", ".join(g.name for g in self.guarded) or "nothing")

    def trip(self, msg):
        self.last_trip = msg
        self.printer.invoke_async_shutdown(msg)

    def get_status(self, eventtime):
        return {'mcus': list(self.mcu_names), 'count': self.count,
                'guarded': [g.name for g in self.guarded],
                'last_trip': self.last_trip}


def load_config(config):
    return Creator5TempGuard(config)
