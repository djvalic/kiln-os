#!/usr/bin/env python3
"""creator5_pin_probe (klipper/creator5/extras/creator5_pin_probe.py), the
Creator 5 probe pin on Kiln's toolhead firmware, with stand-ins for
Klipper's probe and trigger_analog modules and for the counter: its
config, the trigger armed at the rest median plus trigger_delta before
every probing move (and the out-of-range window around it), the sensor
kept streaming through a session, and every probing move refused unless
the carriage reads empty.

usage: python3 tools/test_creator5_pin_probe.py
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRAS = os.path.join(ROOT, "klipper", "creator5", "extras")

STUB_BULK = '''
class BatchBulkHelper:
    def __init__(self, *a, **kw):
        pass
class BulkDataQueue:
    def __init__(self, *a, **kw):
        pass
'''

STUB_PROBE = '''
LOG = []
class ProbeOffsetsHelper:
    def __init__(self, config):
        self.z = config.getfloat('z_offset')
    def get_offsets(self, gcmd=None):
        return (-13., -4., self.z)
class ProbeParameterHelper:
    def __init__(self, config):
        pass
    def get_probe_params(self, gcmd=None):
        return {}
class SampleAveragingHelper:
    def __init__(self, config, param_helper, start_session_cb):
        self.start_session_cb = start_session_cb
    def start_probe_session(self, gcmd):
        return self.start_session_cb(gcmd)
class ProbeCommandHelper:
    def __init__(self, config, probe, query_endstop=None):
        self.query_endstop = query_endstop
    def get_status(self, eventtime):
        return {'last_z_result': 0.}
class HomingViaProbeHelper:
    def __init__(self, config, position_endstop, query_endstop_cb=None):
        LOG.append(('virtual_endstop', position_endstop))
class DescendToEndstopHelper:
    def __init__(self, config, mcu_probe, offsets, params):
        self.mcu_probe = mcu_probe
        self.results = []
        LOG.append(('descend_helper', mcu_probe))
    def descend_until_trigger(self, gcmd):
        LOG.append(('descend', self.mcu_probe.rise.trig.trigger))
        self.results.append('pos')
    def pull_trigger_positions(self):
        r, self.results = self.results, []
        return r
    def clear_trigger_positions(self):
        self.results = []
'''

STUB_TRIGGER = '''
class Sos:
    def set_filter_design(self, d):
        self.design = d
    def set_offset_scale(self, o, s):
        self.offset_scale = (o, s)
class Dispatch:
    def add_stepper(self, s):
        pass
class MCU_trigger_analog:
    def __init__(self, sensor):
        self.sensor = sensor
        self.sos = Sos()
        self.trigger = self.range = None
    def get_dispatch(self):
        return Dispatch()
    def get_sos_filter(self):
        return self.sos
    def get_mcu(self):
        return 'mcu'
    def get_steppers(self):
        return []
    def home_start(self, *a):
        pass
    def home_wait(self, t):
        pass
    def set_trigger(self, kind, value):
        self.trigger = (kind, value)
    def set_raw_range(self, lo, hi):
        self.range = (lo, hi)
'''

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def load():
    pkg = tempfile.mkdtemp()
    ext = os.path.join(pkg, "kextras")
    os.mkdir(ext)
    for name, text in (("__init__", ""), ("bulk_sensor", STUB_BULK),
                       ("probe", STUB_PROBE),
                       ("trigger_analog", STUB_TRIGGER)):
        with open(os.path.join(ext, name + ".py"), "w") as f:
            f.write(text)
    for name in ("creator5_eddy.py", "creator5_rise_trigger.py",
                 "creator5_pin_probe.py"):
        shutil.copy(os.path.join(EXTRAS, name), ext)
    sys.path.insert(0, pkg)
    import kextras.creator5_pin_probe as mod
    import kextras.creator5_rise_trigger as rise
    import kextras.probe as probe
    return pkg, mod, rise, probe


class CommandError(Exception):
    pass


class ConfigError(Exception):
    pass


class FakeSensor:
    """The counter: what probing reads of FreqCountSensor"""
    HZ_PER_RAW = 0.5

    def __init__(self, config):
        self.mode = {'frequency': 1, 'period': 0}[
            config.options.get('freqcount_mode', 'period')]
        self.clients = []
        self.samples = []      # what the next pause delivers

    def add_client(self, cb):
        self.clients.append(cb)

    def convert_frequency_to_raw(self, hz):
        return int(hz / self.HZ_PER_RAW + .5)

    def deliver(self):
        msg = {'data': [(0., v, 999.9) for v in self.samples]}
        self.clients = [cb for cb in self.clients if cb(msg)]


class Reactor:
    def __init__(self, printer):
        self.printer = printer

    def monotonic(self):
        return 10.

    def pause(self, waketime):
        self.printer.pauses += 1
        self.printer.sensor().deliver()


class Toolchanger:
    def __init__(self, tool):
        self.tool = tool

    def get_status(self, eventtime):
        return {'tool_number': self.tool}


class Toolhead:
    def __init__(self):
        self.waits = 0

    def wait_moves(self):
        self.waits += 1


class Printer:
    command_error = CommandError

    def __init__(self, tool=-1):
        self.objects = {'toolhead': Toolhead()}
        if tool is not None:
            self.objects['toolchanger'] = Toolchanger(tool)
        self.reactor = Reactor(self)
        self.pauses = 0
        self.probe_obj = None

    def lookup_object(self, name, default=KeyError):
        if name in self.objects:
            return self.objects[name]
        if default is KeyError:
            raise ConfigError("no object %s" % name)
        return default

    def add_object(self, name, obj):
        self.objects[name] = obj

    def get_reactor(self):
        return self.reactor

    def sensor(self):
        return self.objects['probe'].mcu_probe.rise.sensor


class Config:
    error = ConfigError

    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def get_name(self):
        return "creator5_pin_probe"

    def getfloat(self, option, default=None, minval=None, maxval=None,
                 above=None):
        v = float(self.options.get(option, default))
        if (minval is not None and v < minval
                or maxval is not None and v > maxval
                or above is not None and v <= above):
            raise ConfigError("bad %s" % option)
        return v

    def getchoice(self, option, choices, default=None):
        v = self.options.get(option, default)
        if v not in choices:
            raise ConfigError("bad %s" % option)
        return choices[v]


class Gcmd:
    def __init__(self, cmd="PROBE"):
        self.cmd = cmd

    def get_command(self):
        return self.cmd


OPTS = {'freqcount_mcu': 'eboard', 'freqcount_mode': 'frequency',
        'z_offset': 0.}


def make(mod, tool=-1, **opts):
    printer = Printer(tool)
    options = dict(OPTS)
    options.update(opts)
    obj = mod.load_config(Config(printer, options))
    return printer, obj


def raises(fn, text):
    try:
        fn()
    except (CommandError, ConfigError) as e:
        return text in str(e) or print("   got: %s" % e)
    return False


def main():
    pkg, mod, rise, probe = load()
    rise.FreqCountSensor = FakeSensor
    try:
        # Config
        printer, obj = make(mod)
        check("load_config: the probe object", printer.objects['probe'] is obj)
        mp = obj.mcu_probe
        check("trigger_delta 2000 Hz, rest_time 0.3 s by default",
              mp.rise.delta == 2000. and mp.rise.rest_time == .3)
        check("probe:z_virtual_endstop at z_offset",
              ('virtual_endstop', 0.) in probe.LOG)
        check("the descend helper probes with this mcu_probe",
              ('descend_helper', mp) in probe.LOG)
        check("period mode refused (a push must raise the value)",
              raises(lambda: make(mod, freqcount_mode='period'),
                     "must be frequency"))
        check("trigger_direction rise by default",
              mp.rise.direction == 'rise')
        check("trigger_direction other than rise/either refused",
              raises(lambda: make(mod, trigger_direction='fall'),
                     "trigger_direction"))
        check("trigger_delta under 200 Hz refused",
              raises(lambda: make(mod, trigger_delta=100.), "trigger_delta"))

        # A session: rest median + delta, raw range +-10 %
        printer, obj = make(mod)
        mp, sensor = obj.mcu_probe, printer.sensor()
        sensor.samples = [1581800., 1581850., 1581900., 1581870., 1581860.,
                          1590000.]
        del probe.LOG[:]
        session = obj.start_probe_session(Gcmd())
        check("start: one client streaming", len(sensor.clients) == 1)
        session.run_probe(Gcmd())
        rest = 1581870.
        check("rest = median after the moves stop (toolhead.wait_moves)",
              mp.rise.last_rest == rest and printer.objects['toolhead'].waits == 1)
        check("armed 'gt' at rest + 2000 Hz, in raw",
              mp.rise.trig.trigger == ('gt', sensor.convert_frequency_to_raw(
                  rest + 2000.)))
        check("descended with that trigger",
              probe.LOG == [('descend', mp.rise.trig.trigger)])
        check("no filter, unit scale",
              mp.rise.trig.sos.design is None
              and mp.rise.trig.sos.offset_scale == (0, 1.))
        lo, hi = mp.rise.trig.range
        check("raw range +-10 %% of rest (%d..%d)" % (lo, hi),
              lo == sensor.convert_frequency_to_raw(rest * .9)
              and hi == sensor.convert_frequency_to_raw(rest * 1.1))
        check("result pulled", session.pull_probed_results() == ['pos'])
        sensor.samples = [1582500.] * 9
        session.run_probe(Gcmd())
        check("second sample: rest measured again (+630 Hz drift allowed)",
              mp.rise.last_rest == 1582500.
              and mp.rise.trig.trigger[1] == sensor.convert_frequency_to_raw(
                  1584500.))
        sensor.samples = [rest + 1001.] * 9
        del probe.LOG[:]
        check("rest over the first by more than delta/2: the pin is held,"
              " refused, nothing descends",
              raises(lambda: session.run_probe(Gcmd()), "still reads pressed")
              and probe.LOG == [])
        sensor.samples = [rest - 5000.] * 9
        session.run_probe(Gcmd())
        check("rise: a rest value under the first is not 'held'",
              mp.rise.last_rest == rest - 5000.)
        sensor.samples = [1582500.] * 9
        check("still one client through the session", len(sensor.clients) == 1)
        session.end_probe_session()
        s2 = obj.start_probe_session(Gcmd())
        sensor.samples = [rest + 5000.] * 9
        s2.run_probe(Gcmd())
        check("a new session starts its own first rest value",
              mp.rise.last_rest == rest + 5000.)
        s2.end_probe_session()
        sensor.samples = [1582500.] * 9
        sensor.deliver()
        check("end: the client leaves (the stream can stop)",
              sensor.clients == [])
        check("status: rest and trigger Hz",
              obj.get_status(0.)['rest_hz'] == rest + 5000.
              and obj.get_status(0.)['trigger_hz'] == rest + 7000.)

        # trigger_direction: either (the bowl's default)
        printer, obj = make(mod, trigger_direction='either')
        mp, sensor = obj.mcu_probe, printer.sensor()
        sensor.samples = [1391400., 1391450., 1391500., 1391480., 1391420.]
        session = obj.start_probe_session(Gcmd())
        session.run_probe(Gcmd())
        rest = 1391450.
        to_raw = sensor.convert_frequency_to_raw
        check("either: the board subtracts rest (offset -raw rest, scale 1)",
              mp.rise.trig.sos.offset_scale == (-to_raw(rest), 1.))
        check("either: 'abs_ge' at delta in raw",
              mp.rise.trig.trigger == ('abs_ge', to_raw(rest + 2000.)
                                       - to_raw(rest)))
        lo, hi = mp.rise.trig.range
        check("either: raw range still +-10 % of rest",
              lo == to_raw(rest * .9) and hi == to_raw(rest * 1.1))
        sensor.samples = [rest - 1001.] * 9
        del probe.LOG[:]
        check("either: rest under the first by more than delta/2: held,"
              " refused, nothing descends",
              raises(lambda: session.run_probe(Gcmd()), "still reads pressed")
              and probe.LOG == [])
        sensor.samples = [rest + 1001.] * 9
        check("either: over by more than delta/2: held too",
              raises(lambda: session.run_probe(Gcmd()), "still reads pressed"))
        sensor.samples = [rest - 900.] * 9
        session.run_probe(Gcmd())
        check("either: within delta/2 armed again",
              mp.rise.last_rest == rest - 900.)
        session.end_probe_session()
        st = obj.get_status(0.)
        check("either: status has both thresholds",
              st['trigger_direction'] == 'either'
              and st['trigger_hz'] == rest - 900. + 2000.
              and st['trigger_low_hz'] == rest - 900. - 2000.)
        r = mp.rise
        check("either: is_pressed below and above, not inside",
              r.is_pressed(r.last_rest - 2000.) and r.is_pressed(
                  r.last_rest + 2000.) and not r.is_pressed(r.last_rest - 1999.)
              and not r.is_pressed(r.last_rest + 1999.))
        sensor.samples = [rest - 900.] * 4 + [rest - 4000.]
        check("either: query pushed down: triggered",
              mp.query_endstop(0.) is True)
        sensor.samples = [rest - 900.] * 9
        check("either: query at rest: not triggered",
              mp.query_endstop(0.) is False)
        check("either: describe_trigger",
              r.describe_trigger() == "below %.0f or above %.0f Hz" % (
                  r.last_rest - 2000., r.last_rest + 2000.))

        # No samples: refused before the move
        printer, obj = make(mod)
        printer.sensor().samples = [1581800.] * 3
        session = obj.start_probe_session(Gcmd())
        del probe.LOG[:]
        check("fewer than 5 samples: refused, nothing descends",
              raises(lambda: session.run_probe(Gcmd()), "no samples")
              and probe.LOG == [])
        session.end_probe_session()

        # Carriage
        for tool, what in ((0, "T0 on the carriage"),
                           (-2, "switches disagree"),
                           (None, "no toolchanger")):
            printer, obj = make(mod, tool=tool)
            printer.sensor().samples = [1581800.] * 9
            del probe.LOG[:]
            check("%s: the session refused" % (what,),
                  raises(lambda: obj.start_probe_session(Gcmd("G28")),
                         "G28:"))
            check("%s: nothing descends, no client" % (what,),
                  probe.LOG == [] and printer.sensor().clients == [])
        printer, obj = make(mod)
        printer.sensor().samples = [1581800.] * 9
        session = obj.start_probe_session(Gcmd())
        printer.objects['toolchanger'].tool = 2
        del probe.LOG[:]
        check("a tool on the carriage mid-session: the next sample refused",
              raises(lambda: session.run_probe(Gcmd()), "isn't empty")
              and probe.LOG == [])

        # QUERY_PROBE
        printer, obj = make(mod)
        mp, sensor = obj.mcu_probe, printer.sensor()
        check("query before any probe: not triggered",
              mp.query_endstop(0.) is False)
        sensor.samples = [1581800.] * 9
        s = obj.start_probe_session(Gcmd())
        s.run_probe(Gcmd())
        s.end_probe_session()
        check("query at rest: not triggered", mp.query_endstop(0.) is False)
        sensor.samples = [1581800., 1595000.]
        check("query pushed: triggered", mp.query_endstop(0.) is True)
        sensor.deliver()
        check("query leaves no client", sensor.clients == [])
    finally:
        shutil.rmtree(pkg)
    print("all passed" if not fails else "%d FAILED" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
