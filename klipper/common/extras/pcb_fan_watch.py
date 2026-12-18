# Keep the board fan (fan_generic pcb_fan, PA5, cools the TMC2209 drivers) on
# while the printer is busy, from a reactor timer (issue #17)
#
# This was a delayed_gcode. Those run through Klipper's G-code mutex, so a
# long macro such as bed leveling kept the fan from being switched on. A
# reactor timer runs whatever the G-code queue is doing.
#
# Copyright (C) 2026  ad5x-open contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.

class PCBFanWatch:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.fan_name = config.get('fan', 'pcb_fan')
        self.heater_names = config.getlist('heater',
                                           ('extruder', 'heater_bed'))
        self.idle_limit = config.getfloat('idle_timeout', 30., minval=0.)
        self.poll = config.getfloat('poll', 1., above=0.)
        self.hot_names = config.getlist('hot_heater', ())
        self.hot_temp = config.getfloat('hot_temp', 50., minval=0.)
        self.sensor_name = config.get('sensor', None)
        self.sensor_temp = config.getfloat('sensor_temp', 60., minval=0.)
        # Degrees C a hot_heater or the sensor must fall below its threshold
        # before it stops counting as busy, so a reading that hovers at the
        # threshold does not switch the fan on and off (0: no hysteresis)
        self.hysteresis = config.getfloat('hysteresis', 0., minval=0.)
        self.printer.load_object(config, 'stepper_enable')
        self.printer.load_object(config, 'heaters')
        self.printer.register_event_handler("klippy:connect",
                                            self.handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self.handle_ready)
        self.fan = self.stepper_enable = self.print_stats = None
        self.heaters = []
        self.hot_heaters = []
        self.sensor = None
        self.idle_start = None
        self.hot_on = self.warm_on = False
    def handle_connect(self):
        # fan_generic wraps the real fan (fan.Fan) in .fan; set_speed and
        # get_status live on that inner object.
        self.fan = self.printer.lookup_object('fan_generic ' + self.fan_name).fan
        self.stepper_enable = self.printer.lookup_object('stepper_enable')
        self.print_stats = self.printer.lookup_object('print_stats', None)
        pheaters = self.printer.lookup_object('heaters')
        self.heaters = [pheaters.lookup_heater(n) for n in self.heater_names]
        self.hot_heaters = [pheaters.lookup_heater(n) for n in self.hot_names]
        if self.sensor_name:
            self.sensor = self.printer.lookup_object(self.sensor_name)
    def handle_ready(self):
        self.reactor.register_timer(self.callback,
                                    self.reactor.monotonic() + self.poll)
    def is_busy(self, eventtime):
        se = self.stepper_enable
        motors = any(se.lookup_enable(n).is_motor_enabled()
                     for n in se.get_steppers())
        heat = any(h.get_temp(eventtime)[1] > 0 for h in self.heaters)
        # A print job running. Not idle_timeout's "Printing": that is set by
        # any G-code command, a bare G4 included (issue #105); real work
        # outside a print has the motors on or a heater target anyway.
        printing = (self.print_stats is not None and
                    self.print_stats.get_status(eventtime)['state']
                    == "printing")
        # A hotend still cooling down after its target went to 0, and a
        # warm host CPU (both off unless configured). Once on, each stays on
        # until it is hysteresis degrees below its threshold.
        hot_limit = self.hot_temp - (self.hysteresis if self.hot_on else 0.)
        self.hot_on = hot = any(h.get_temp(eventtime)[0] > hot_limit
                                for h in self.hot_heaters)
        warm_limit = self.sensor_temp - (self.hysteresis if self.warm_on
                                         else 0.)
        self.warm_on = warm = (
            self.sensor is not None and
            self.sensor.get_temp(eventtime)[0] >= warm_limit)
        return motors or heat or printing or hot or warm
    def callback(self, eventtime):
        if self.printer.is_shutdown():
            return self.reactor.NEVER
        speed = self.fan.get_status(eventtime)['speed']
        if self.is_busy(eventtime):
            self.idle_start = None
            if speed < 1.0:
                self.fan.set_speed(1.0)
        elif speed > 0.:
            if self.idle_start is None:
                self.idle_start = eventtime
            elif eventtime - self.idle_start >= self.idle_limit:
                self.idle_start = None
                self.fan.set_speed(0.)
        else:
            self.idle_start = None
        return eventtime + self.poll

def load_config(config):
    return PCBFanWatch(config)
