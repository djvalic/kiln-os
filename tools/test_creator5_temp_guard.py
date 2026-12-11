#!/usr/bin/env python3
"""creator5_temp_guard (klipper/creator5/extras/creator5_temp_guard.py), the
host's range check for sensors on boards that don't check, with a stand-in
printer, heaters, sensors and boards: the options; that only ADC sensors on
the listed boards are guarded; that readings still reach the heater; a
shutdown after `count` readings in a row above max_temp or below min_temp,
once, naming the sensor; a reading back in range resetting the count; and
the draft config that enables it.

usage: python3 tools/test_creator5_temp_guard.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "klipper", "creator5", "extras"))
import creator5_temp_guard as tg  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class ConfigError(Exception):
    pass


sentinel = object()


class Section:
    def __init__(self, printer, options):
        self.printer, self.options = printer, options
        self.error = ConfigError

    def get_printer(self):
        return self.printer

    def get(self, option, default=sentinel):
        if option in self.options:
            return self.options[option]
        if default is sentinel:
            raise ConfigError(option)
        return default

    def getint(self, option, default=sentinel, minval=None, maxval=None):
        v = int(self.get(option, default))
        if (minval is not None and v < minval) or (
                maxval is not None and v > maxval):
            raise ConfigError("%s out of range" % (option,))
        return v


class Mcu:
    def __init__(self, name):
        self.name = name

    def get_name(self):
        return self.name


class McuAdc:
    def __init__(self, mcu):
        self.mcu = mcu

    def get_mcu(self):
        return self.mcu


class AdcSensor:
    """adc_temperature.PrinterADCtoTemperature's callback interface"""
    def __init__(self, mcu):
        self.mcu_adc = McuAdc(mcu)
        self.temperature_callback = None

    def setup_callback(self, cb):
        self.temperature_callback = cb

    def read(self, temp):
        self.temperature_callback(1., temp)


class OtherSensor:
    """A sensor not read through an ADC (no mcu_adc)"""
    def setup_callback(self, cb):
        self.temperature_callback = cb


class Heated:
    """A heater or temperature_sensor: min/max and the readings it got"""
    def __init__(self, sensor, lo, hi):
        self.sensor, self.min_temp, self.max_temp = sensor, lo, hi
        self.got = []
        sensor.setup_callback(lambda t, temp: self.got.append(temp))


class Heaters:
    def __init__(self, heaters):
        self.heaters = heaters


class Printer:
    def __init__(self, objects):
        self.objects = objects
        self.handlers = {}
        self.shutdowns = []

    def lookup_object(self, name, default=sentinel):
        if name in self.objects:
            return self.objects[name]
        if default is sentinel:
            raise ConfigError(name)
        return default

    def lookup_objects(self, module):
        return [(n, o) for n, o in sorted(self.objects.items())
                if n == module or n.startswith(module + " ")]

    def register_event_handler(self, event, cb):
        self.handlers[event] = cb

    def send_event(self, event):
        self.handlers[event]()

    def config_error(self, msg):
        return ConfigError(msg)

    def invoke_async_shutdown(self, msg):
        self.shutdowns.append(msg)


def setup(options):
    main, heat = Mcu('mcu'), Mcu('eheaterboard')
    t0 = Heated(AdcSensor(heat), 0., 250.)
    bed = Heated(AdcSensor(main), -10., 130.)
    tool1 = Heated(AdcSensor(heat), 0., 310.)
    chamber = Heated(AdcSensor(main), -10., 100.)
    other = Heated(OtherSensor(), 0., 100.)
    objs = {'heaters': Heaters({'t0_heater': t0, 'heater_bed': bed}),
            'mcu': object(), 'mcu eheaterboard': object(),
            'temperature_sensor tool1': tool1,
            'temperature_sensor chamber': chamber,
            'temperature_sensor other': other}
    p = Printer(objs)
    g = tg.Creator5TempGuard(Section(p, options))
    return p, g, {'t0': t0, 'bed': bed, 'tool1': tool1, 'chamber': chamber,
                  'other': other}


def raises(fn):
    try:
        fn()
    except ConfigError:
        return True
    return False


# 1. Options
p, g, s = setup({})
check("default mcus: eheaterboard", g.mcu_names == ['eheaterboard'])
check("default count: 4", g.count == 4)
check("empty mcus refused", raises(lambda: setup({'mcus': ' , '})))
check("count 0 refused", raises(lambda: setup({'count': '0'})))
check("count 11 refused", raises(lambda: setup({'count': '11'})))
p, g, s = setup({'mcus': 'levelboard'})
check("a board not in the config refused at connect",
      raises(lambda: p.send_event("klippy:connect")))

# 2. What is guarded
p, g, s = setup({})
p.send_event("klippy:connect")
check("the heater board's heater and sensor, nothing else",
      sorted(x.name for x in g.guarded) == ['t0_heater', 'tool1'])
p2, g2, s2 = setup({'mcus': 'mcu, eheaterboard'})
p2.send_event("klippy:connect")
check("with mcu listed too: the bed and chamber as well",
      sorted(x.name for x in g2.guarded)
      == ['chamber', 'heater_bed', 't0_heater', 'tool1'])
check("a sensor without an ADC is left alone",
      'other' not in [x.name for x in g2.guarded])

# 3. Readings in range pass through, no shutdown
for t in (25., 220., 250., 0.):
    s['t0'].sensor.read(t)
check("readings reach the heater", s['t0'].got == [25., 220., 250., 0.])
check("in range (limits included): no shutdown", not p.shutdowns)

# 4. Above max_temp: shutdown after four in a row, once
for t in (251., 252., 253.):
    s['t0'].sensor.read(t)
check("three above max_temp: not yet", not p.shutdowns)
s['t0'].sensor.read(254.)
check("the fourth: shutdown", len(p.shutdowns) == 1)
check("the message names the heater, reading, range and board",
      p.shutdowns and p.shutdowns[0].startswith("t0_heater: 254.0 C outside"
                                                " 0.0..250.0 C")
      and "'eheaterboard'" in p.shutdowns[0])
check("last_trip in the status",
      g.get_status(0.)['last_trip'] == p.shutdowns[0])
for t in (255., 256.):
    s['t0'].sensor.read(t)
check("once only", len(p.shutdowns) == 1)
check("readings still reach the heater after the trip",
      s['t0'].got[-2:] == [255., 256.])

# 5. A reading back in range resets the count
p, g, s = setup({})
p.send_event("klippy:connect")
for t in (400., 400., 400., 300., 400., 400., 400.):
    s['tool1'].sensor.read(t)
check("three, one in range, three: no shutdown", not p.shutdowns)
s['tool1'].sensor.read(400.)
check("then a fourth in a row: shutdown", len(p.shutdowns) == 1
      and p.shutdowns[0].startswith("tool1: "))

# 6. Below min_temp (an open thermistor reads far below)
p, g, s = setup({'count': '2'})
p.send_event("klippy:connect")
s['t0'].sensor.read(-150.)
check("count 2: one below min_temp, not yet", not p.shutdowns)
s['t0'].sensor.read(-150.)
check("count 2: the second, shutdown", len(p.shutdowns) == 1)

# 7. The status
st = g.get_status(0.)
check("status fields", st['mcus'] == ['eheaterboard'] and st['count'] == 2
      and sorted(st['guarded']) == ['t0_heater', 'tool1'])

# 8. The draft config enables it for the heater board
with open(os.path.join(ROOT, "klipper", "creator5", "creator5.cfg")) as f:
    cfg = f.read()
sec = cfg.split("[creator5_temp_guard]", 1)
check("creator5.cfg has [creator5_temp_guard]", len(sec) == 2)
check("for the heater board", len(sec) == 2 and
      "mcus: eheaterboard\n" in sec[1].split("\n[")[0])

print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
