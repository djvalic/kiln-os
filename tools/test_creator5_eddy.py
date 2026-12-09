#!/usr/bin/env python3
"""creator5_eddy (klipper/creator5/extras/creator5_eddy.py), the host side
of the Creator 5 level board's frequency counter, with a stand-in printer
and MCU: its config and MCU commands, the value scale it picks for each
mode, decoding of sensor_bulk_data (sample clocks, errors, lost messages),
conversion with the MCU clock rate Klipper measures, and the raw value
conversions probe_eddy_current and trigger_analog use.

usage: python3 tools/test_creator5_eddy.py [KLIPPER/klippy]
With a klippy directory, Klipper's own bulk_sensor.py is used; without,
a stand-in with the same interface.
"""
import os
import shutil
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRA = os.path.join(ROOT, "klipper", "creator5", "extras", "creator5_eddy.py")

STUB_BULK = '''
import threading
class BatchBulkHelper:
    def __init__(self, printer, batch_cb, start_cb=None, stop_cb=None,
                 batch_interval=0.5):
        self.batch_cb, self.start_cb, self.stop_cb = batch_cb, start_cb, stop_cb
        self.clients = []
    def add_client(self, cb):
        self.clients.append(cb)
        self.start_cb()
    def add_mux_endpoint(self, path, key, value, resp):
        self.endpoint = (path, key, value, resp)
class BulkDataQueue:
    def __init__(self, mcu, msg_fmt=None, oid=None):
        self.raw_samples = []
        mcu.register_serial_response(self._handle_data, msg_fmt, oid)
    def _handle_data(self, params):
        self.raw_samples.append(params)
    def pull_queue(self):
        r, self.raw_samples = self.raw_samples, []
        return r
    def clear_queue(self):
        self.pull_queue()
'''

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def load_module(klippy):
    pkg = tempfile.mkdtemp()
    ext = os.path.join(pkg, "kextras")
    os.mkdir(ext)
    open(os.path.join(ext, "__init__.py"), "w").close()
    if klippy:
        shutil.copy(os.path.join(klippy, "extras", "bulk_sensor.py"), ext)
    else:
        with open(os.path.join(ext, "bulk_sensor.py"), "w") as f:
            f.write(STUB_BULK)
    shutil.copy(EXTRA, ext)
    sys.path.insert(0, pkg)
    import kextras.creator5_eddy as mod
    return mod


class ConfigError(Exception):
    pass


class Command:
    def __init__(self, log):
        self.log = log

    def send(self, args, **kw):
        self.log.append(("send", list(args)))

    def send_wait_ack(self, args, **kw):
        self.log.append(("send_wait_ack", list(args)))


class MCU:
    CLOCK = 128000000

    def __init__(self, drift=0.):
        self.cmds, self.sent = [], []
        self.oids = 0
        self.config_cbs = []
        self.responses = []
        # actual rate = CLOCK * (1 + drift); Klipper's estimate follows it
        self.actual = self.CLOCK * (1. + drift)

    def create_oid(self):
        self.oids += 1
        return self.oids - 1

    def add_config_cmd(self, cmd, is_init=False, on_restart=False):
        self.cmds.append((cmd, is_init, on_restart))

    def register_config_callback(self, cb):
        self.config_cbs.append(cb)

    def register_serial_response(self, cb, fmt, oid):
        self.responses.append((cb, fmt, oid))

    def lookup_command(self, fmt, cq=None):
        self.cmd_fmt = fmt
        return Command(self.sent)

    def get_enumerations(self):
        return {"freqcount_error:": {"OVERRUN": 0, "RATE_TOO_HIGH": 1}}

    def seconds_to_clock(self, t):
        return int(t * self.CLOCK)

    def estimated_print_time(self, eventtime):
        return eventtime

    def print_time_to_clock(self, pt):
        return int(pt * self.actual)

    def clock_to_print_time(self, clock):
        return clock / self.actual

    def clock32_to_clock64(self, c32):
        return c32 + (5 << 32)


class Reactor:
    NEVER = 9999999999.

    def monotonic(self):
        return 10.

    def register_timer(self, cb, waketime):
        return (cb, waketime)

    def unregister_timer(self, timer):
        pass


class Webhooks:
    def register_mux_endpoint(self, path, key, value, cb):
        self.endpoint = (path, key, value)


class Printer:
    def __init__(self, mcu):
        self.mcu = mcu
        self.webhooks = Webhooks()

    def lookup_object(self, name):
        if name == "mcu levelboard":
            return self.mcu
        if name == "webhooks":
            return self.webhooks
        raise ConfigError("no object %s" % name)

    def get_reactor(self):
        return Reactor()


class Config:
    error = ConfigError

    def __init__(self, printer, options):
        self.printer, self.options = printer, options

    def get_printer(self):
        return self.printer

    def get_name(self):
        return "probe_eddy_current levelboard"

    def get(self, option, default=None):
        return self.options.get(option, default)

    def getfloat(self, option, default=None, minval=None, maxval=None,
                 above=None):
        v = float(self.options.get(option, default))
        if (minval is not None and v < minval
                or maxval is not None and v > maxval
                or above is not None and v <= above):
            raise ConfigError("bad %s" % option)
        return v

    def getint(self, option, default=None, minval=None, maxval=None):
        v = int(self.options.get(option, default))
        if (minval is not None and v < minval
                or maxval is not None and v > maxval):
            raise ConfigError("bad %s" % option)
        return v

    def getchoice(self, option, choices, default=None):
        c = self.options.get(option, default)
        if c not in choices:
            raise ConfigError("bad choice %s" % option)
        return choices[c]


class Calibration:
    def apply_calibration(self, samples):
        for i, (t, f, _z) in enumerate(samples):
            samples[i] = (t, f, 1.5)


def make(mod, options=None, drift=0., cal=None):
    mcu = MCU(drift)
    printer = Printer(mcu)
    s = mod.Creator5Eddy().create_eddy_sensor(
        Config(printer, options or {}), cal)
    for cb in mcu.config_cbs:
        cb()
    return s, mcu


def bulk(seq, samples):
    data = b"".join(struct.pack("<II", c, v) for c, v in samples)
    return {"oid": 0, "sequence": seq, "data": data}


def main():
    klippy = sys.argv[1] if len(sys.argv) > 1 else None
    mod = load_module(klippy)
    print("bulk_sensor: %s" % ("Klipper's" if klippy else "stand-in"))

    # Config commands and defaults
    s, mcu = make(mod)
    check("config_freqcount sent", ("config_freqcount oid=0", False, False)
          in mcu.cmds)
    check("stop on restart",
          any(c.startswith("query_freqcount oid=0 rest_ticks=0") and r
              for c, i, r in mcu.cmds))
    check("default mode is period", s.mode == 0)
    check("rate 400", s.get_samples_per_second() == 400.)
    check("mcu is levelboard", s.get_mcu() is mcu)
    s.setup_trigger_analog(7)
    check("trigger_analog attached at init",
          ("freqcount_attach_trigger_analog oid=0 trigger_analog_oid=7",
           True, False) in mcu.cmds)
    check("error names from the MCU", s.lookup_sensor_error(1)
          == "RATE_TOO_HIGH" and "Unknown" in s.lookup_sensor_error(9))

    # Shift: values at the range ends stay under probe_eddy_current's limit
    check("period shift 15 (100 kHz at 128 MHz)", s.shift == 15)
    top = (128000000 / 100000.) * (1 << s.shift)
    check("period raw at min_sensor_hz in range", top <= mod.MAX_RAW)
    check("period shift is the largest", top * 2 > mod.MAX_RAW)
    sf, _ = make(mod, {"freqcount_mode": "frequency"})
    check("frequency shift 30 (5 MHz at 128 MHz)", sf.shift == 30)
    sp, _ = make(mod, {"freqcount_mode": "frequency",
                       "freqcount_prescaler": "4"})
    check("prescaler allows a larger shift", sp.shift == 32 - 1)

    # Bad options
    for opts in ({"freqcount_mode": "phase"}, {"freqcount_rate": "5"},
                 {"freqcount_filter": "16"}, {"freqcount_prescaler": "3"},
                 {"min_sensor_hz": "6000000"}):
        try:
            make(mod, opts)
            check("refuses %s" % opts, False)
        except ConfigError:
            check("refuses %s" % opts, True)

    # Start and stop
    cb_msgs = []
    s.add_client(lambda m: cb_msgs.append(m) or True)
    check("start: query with period, shift, rest_ticks",
          mcu.sent[-1] == ("send", [0, 320000, 0, 15, 0, 0]))
    s._finish_measurements()
    check("stop: rest_ticks 0, acked",
          mcu.sent[-1] == ("send_wait_ack", [0, 0, 0, 0, 0, 0]))
    sf2, mcu2 = make(mod, {"freqcount_mode": "frequency", "freqcount_rate":
                           "250", "freqcount_filter": "3",
                           "freqcount_prescaler": "2"})
    sf2._start_measurements()
    check("start: frequency mode flags, filter, prescaler code",
          mcu2.sent[-1] == ("send", [0, 512000, 1, sf2.shift, 3, 1]))

    # Conversions: period mode, 1 MHz oscillator, nominal clock
    raw = int(round(128000000 / 1e6 * (1 << 15)))  # ticks/count << 15
    check("period: raw -> 1000 ns", abs(s.convert_raw_to_frequency(raw)
                                        - 1000.) < 1e-6)
    check("period: 1000 ns -> raw", s.convert_frequency_to_raw(1000.) == raw)
    rawf = int(round(1e6 / 128000000 * (1 << 30)))
    check("frequency: raw -> 1 MHz",
          abs(sf.convert_raw_to_frequency(rawf) - 1e6) < 0.2)
    check("frequency: round trip",
          sf.convert_frequency_to_raw(sf.convert_raw_to_frequency(rawf))
          == rawf)

    # The MCU clock runs 1% fast (internal RC): its ticks are shorter,
    # so the same raw value is a shorter period / higher frequency
    sd, mcud = make(mod, {"freqcount_mode": "frequency"}, drift=0.01)
    check("frequency follows the measured clock rate",
          abs(sd.convert_raw_to_frequency(rawf) - 1.01e6) < 0.5)
    sdp, _ = make(mod, {}, drift=0.01)
    check("period follows the measured clock rate",
          abs(sdp.convert_raw_to_frequency(raw) - 1000. / 1.01) < 1e-3)

    # Decoding: two messages (one lost in between), an error sample
    s2, mcu3 = make(mod, cal=Calibration())
    s2._start_measurements()
    s2.bulk_queue._handle_data(bulk(0, [(1000, raw), (2000, raw + 64)]))
    s2.bulk_queue._handle_data(bulk(2, [(3000, 0xffff0000),
                                        (4000, raw * 2)]))
    msg = s2._process_batch(0.)
    data = msg["data"]
    check("three samples, error dropped", len(data) == 3)
    check("sample time from its own clock",
          abs(data[0][0] - round(((5 << 32) + 1000) / 128e6, 6)) < 1e-9)
    check("value converted", abs(data[0][1] - 1000.) < 1e-3
          and abs(data[2][1] - 2000.) < 1e-3)
    check("calibration applied", all(z == 1.5 for t, f, z in data))
    check("error counted", msg["errors"] == 1)
    check("lost message counted", msg["overflows"] == 1)
    check("empty batch", s2._process_batch(0.) == {})

    if fails:
        print("%d check(s) failed" % fails)
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    main()
