# Nozzle-hit guard: pause the print when the bed feels a push
#
# Watches the bed weighing board through ad5x_weight's background reading
# (plugin API 1.10): when the force above the slowly drifting baseline is
# over the limit for several readings in a row while a print runs, the
# print pauses (as a filament runout does) and the reason is shown. Armed
# by PRINT_START once its homing, Z check, mesh and purge are done
# (NOZZLE_GUARD ARM=1); not watching during homing or probing, an IFS
# colour change, or a pause. Armed while the print is paused (zMod's
# ZCONTROL_ON in a pause, a pause sent during PRINT_START), it starts
# watching when the print resumes. NOZZLE_GUARD PRINT_THRESHOLD=<g> (plugin
# API 1.19) sets a limit for the print running now only, not saved:
# forgotten when the print ends or the next file is loaded. The largest
# push is per print: from the file load, kept over ARM=0 and ARM=1.
# NOZZLE_GUARD TIME=<s> (plugin 1.2.0, API 1.25) sets the trip time, saved
# as a number of readings: samples = TIME x rate, rounded half up, 1 to
# 20. Idea from zMod's NOZZLE_CONTROL; written from its behaviour, no zMod
# code.
#
# Copyright (C) 2026  ad5x-open contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import collections
import logging
import math

SENSITIVITY = {'low': 600., 'medium': 300., 'high': 150.}
VAR_ENABLED = "nozzle_guard_enabled"
VAR_THRESHOLD = "nozzle_guard_threshold"
VAR_SAMPLES = "nozzle_guard_samples"
# NOZZLE_GUARD TIME= limits (s) and the readings in a row it may give
TIME_MIN, TIME_MAX = 0.2, 4.0
SAMPLES_MIN, SAMPLES_MAX = 1, 20


def round_half_up(x):
    # Not round(): Python rounds halves to even (2.5 -> 2). The 1e-9 keeps
    # a product like 0.7 x 5 (3.4999...) on the half it means
    return int(math.floor(x + 0.5 + 1e-9))


def samples_for_time(seconds, rate):
    return max(SAMPLES_MIN, min(SAMPLES_MAX,
                                round_half_up(seconds * rate)))


def readings(n):
    return "%d reading%s" % (n, "" if n == 1 else "s")


def trip_time(samples, rate):
    # samples / rate to 0.1 s, halves up (the status's `time`)
    return round_half_up(samples * 10. / rate) / 10.


class NozzleGuard:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.default_threshold = config.getfloat('threshold', 300., above=20.)
        self.default_samples = config.getint('samples', 3,
                                             minval=SAMPLES_MIN,
                                             maxval=SAMPLES_MAX)
        self.samples = self.default_samples
        self.rate = config.getfloat('rate', 5., minval=1., maxval=10.)
        # Readings ignored after homing, an IFS change or a resume while the
        # baseline settles again
        self.settle_time = config.getfloat('settle_time', 2., minval=0.)
        self.default_enabled = config.getboolean('enabled', True)
        self.weight = self.pause_resume = self.print_stats = None
        self.ifs = self.save_vars = self.vsd = None
        self.enabled = self.default_enabled
        self.threshold = self.default_threshold
        # This print's own limit (PRINT_THRESHOLD=), None: the saved one
        self.print_threshold = None
        self.armed = False
        self.homing = 0
        self.suspended = None
        self.settle_until = 0.
        self.count = 0
        self.print_peak = 0.
        self.trips = 0
        self.last_trip = None
        self.pausing = False    # a trip's PAUSE not run yet
        self.history = collections.deque(maxlen=30)
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("ad5x_weight:sample",
                                            self._handle_sample)
        for ev in ("homing:homing_move_begin", "homing:home_rails_begin"):
            self.printer.register_event_handler(ev, self._homing_begin)
        for ev in ("homing:homing_move_end", "homing:home_rails_end"):
            self.printer.register_event_handler(ev, self._homing_end)
        # A file loaded for printing: the last print's own limit and its
        # largest push go
        self.printer.register_event_handler("virtual_sdcard:reset_file",
                                            self._new_print)
        self.gcode.register_command("NOZZLE_GUARD", self.cmd_NOZZLE_GUARD,
                                    desc=self.cmd_NOZZLE_GUARD_help)
    def _handle_connect(self):
        self.weight = self.printer.lookup_object('ad5x_weight', None)
        if self.weight is None or not hasattr(self.weight, 'monitor_start'):
            raise self.printer.config_error(
                "nozzle-guard needs [ad5x_weight] with background reading "
                "(Kiln OS plugin API 1.10)")
        self.pause_resume = self.printer.lookup_object('pause_resume', None)
        self.print_stats = self.printer.lookup_object('print_stats', None)
        self.ifs = self.printer.lookup_object('ifs', None)
        self.vsd = self.printer.lookup_object('virtual_sdcard', None)
        self.save_vars = self.printer.lookup_object('save_variables', None)
        if self.save_vars is not None:
            v = self.save_vars.allVariables
            self.enabled = bool(v.get(VAR_ENABLED, self.default_enabled))
            try:
                self.threshold = max(20., float(
                    v.get(VAR_THRESHOLD, self.default_threshold)))
            except (TypeError, ValueError):
                self.threshold = self.default_threshold
            self.samples = self._saved_samples(v)
    def _saved_samples(self, v):
        # NOZZLE_GUARD TIME='s readings in a row; a whole number 1 to 20,
        # else the config's samples
        if VAR_SAMPLES not in v:
            return self.default_samples
        val = v[VAR_SAMPLES]
        if (isinstance(val, (int, float)) and not isinstance(val, bool)
                and math.isfinite(val) and val == int(val)
                and SAMPLES_MIN <= val <= SAMPLES_MAX):
            logging.info("nozzle-guard: trips after %d readings (saved)",
                         int(val))
            return int(val)
        logging.warning("nozzle-guard: saved %s %r is not a whole number "
                        "from %d to %d, using samples %d from the config",
                        VAR_SAMPLES, val, SAMPLES_MIN, SAMPLES_MAX,
                        self.default_samples)
        return self.default_samples
    # Homing and probing press on the bed on purpose
    def _homing_begin(self, *args):
        self.homing += 1
    def _homing_end(self, *args):
        self.homing = max(0, self.homing - 1)
        self.settle_until = self.reactor.monotonic() + self.settle_time
    def _forget_print_threshold(self, *args):
        if self.print_threshold is not None:
            logging.info("nozzle-guard: this print's limit %.0f g forgotten",
                         self.print_threshold)
        self.print_threshold = None
    def _new_print(self, *args):
        self._forget_print_threshold()
        self.print_peak = 0.
    def _limit(self):
        if self.print_threshold is not None:
            return self.print_threshold
        return self.threshold
    # State
    def _print_state(self):
        if self.print_stats is None:
            return "standby"
        return self.print_stats.get_status(
            self.reactor.monotonic())['state']
    def _running(self, state):
        # Or the SD reader started: print_stats says "printing" once the
        # reader takes the file's first line, after the command that
        # started it (the power-loss resume's M24, then NOZZLE_GUARD ARM=1)
        return state in ("printing", "paused") or (
            self.vsd is not None and self.vsd.is_active())
    def _paused(self, state):
        return state == "paused" or (self.pause_resume is not None
                                     and self.pause_resume.is_paused)
    def _suspend_reason(self, now, state):
        if self.homing:
            return "homing"
        if self._paused(state):
            return "paused"
        if self.pausing:
            # The trip's PAUSE waits for the G-code lock behind the print's
            # queued moves (seconds): the push still on the bed is the same
            # hit, not another one
            return "pausing"
        if self.ifs is not None and getattr(self.ifs, 'busy', False):
            return "colour change"
        if now < self.settle_until:
            return "settling"
        return None
    def _arm(self, state):
        self.armed = True
        self.pausing = False
        self.count = 0
        # Paused: watching starts once the print resumes (the baseline is
        # taken again then)
        self.suspended = "paused" if self._paused(state) else None
        self.settle_until = self.reactor.monotonic() + self.settle_time
        self.weight.monitor_start(self.rate)
        self.weight.monitor_rebase()
        logging.info("nozzle-guard: armed, limit %.0f g, %d readings%s",
                     self._limit(), self.samples,
                     ", watching after the resume" if self.suspended else "")
    def _disarm(self, why):
        if self.armed:
            logging.info("nozzle-guard: off (%s), largest push this print "
                         "%.0f g", why, self.print_peak)
        self.armed = False
        self.count = 0
        self.suspended = None
        if self.weight is not None:
            self.weight.monitor_stop()
    # Readings
    def _handle_sample(self, eventtime, raw, force):
        if not self.armed:
            return
        state = self._print_state()
        if not self._running(state):
            self._disarm("print " + state)
            self._forget_print_threshold()
            return
        now = self.reactor.monotonic()
        reason = self._suspend_reason(now, state)
        if reason is not None:
            if reason != "settling" and self.suspended != reason:
                # The bed may have been touched or the plate changed: start
                # the baseline again once watching resumes
                self.weight.monitor_rebase()
            if reason != "settling":
                self.settle_until = now + self.settle_time
            self.suspended = reason
            self.count = 0
            return
        if self.suspended is not None:
            # Watching again: take the baseline from the next reading. The
            # one taken when the pause started can hold the push that
            # tripped it (the head was still on the part), and the baseline
            # only follows slow drift, so it would stay that far off
            self.suspended = None
            self.weight.monitor_rebase()
            self.count = 0
            return
        self.history.append((round(now, 2), raw, round(force, 1)))
        self.print_peak = max(self.print_peak, abs(force))
        if abs(force) < self._limit():
            self.count = 0
            return
        self.count += 1
        if self.count >= self.samples and self.enabled:
            self._trip(now, force)
    def _trip(self, now, force):
        self.count = 0
        self.trips += 1
        z = None
        limit = self._limit()
        try:
            z = self.printer.lookup_object('toolhead').get_position()[2]
        except Exception:
            # Z is only for the message: the pause matters, not the Z
            pass
        self.last_trip = {'time': now, 'force': round(force, 1),
                          'threshold': limit,
                          'z': None if z is None else round(z, 2)}
        logging.warning("nozzle-guard: push of %.0f g (limit %.0f g) at Z=%s;"
                        " last readings (time, raw, g): %s", force,
                        limit, self.last_trip['z'],
                        list(self.history))
        self.pausing = True
        msg = ("Nozzle hit detected: the bed felt %.0f g (limit %.0f g)%s. "
               "Print paused: check the print and the nozzle, then resume "
               "or cancel." % (abs(force), limit,
                               "" if z is None else " at Z %.2f" % z))
        self.reactor.register_callback(lambda e: self._pause(msg))
    def _pause(self, msg):
        try:
            self.gcode.respond_raw("!! " + msg)
            if (self.pause_resume is not None
                    and not self.pause_resume.is_paused):
                self.pause_resume.send_pause_command()
                try:
                    self.gcode.run_script("PAUSE")
                except Exception:
                    logging.exception("nozzle-guard: PAUSE failed")
        finally:
            self.pausing = False
    def get_status(self, eventtime):
        return {'enabled': self.enabled, 'armed': self.armed,
                'watching': self.armed and self.suspended is None,
                'suspended': self.suspended or "",
                'threshold': self.threshold, 'samples': self.samples,
                'rate': float(self.rate),
                'time': trip_time(self.samples, self.rate),
                'print_threshold': self.print_threshold,
                'sensitivity': next((k for k, v in SENSITIVITY.items()
                                     if v == self.threshold), "custom"),
                'print_peak': round(self.print_peak, 1),
                'trips': self.trips, 'last_trip': self.last_trip}
    # G-code
    def _save(self, name, value):
        if self.save_vars is None:
            return
        self.gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=%s VALUE=%r" % (name, value))
    cmd_NOZZLE_GUARD_help = ("Nozzle-hit guard: ENABLE=0|1, SENSITIVITY="
                             "low|medium|high or THRESHOLD=g (saved), "
                             "PRINT_THRESHOLD=g (this print, 0 clears), "
                             "TIME=s (trip time 0.2-4, saved), "
                             "ARM=1|0 (PRINT_START), no option: report")
    def cmd_NOZZLE_GUARD(self, gcmd):
        enable = gcmd.get_int('ENABLE', None, minval=0, maxval=1)
        if enable is not None:
            self.enabled = bool(enable)
            self._save(VAR_ENABLED, int(enable))
        sens = gcmd.get('SENSITIVITY', None)
        thr = gcmd.get_float('THRESHOLD', None, minval=20.)
        if sens is not None:
            if sens.lower() not in SENSITIVITY:
                raise gcmd.error("NOZZLE_GUARD: SENSITIVITY is low, medium "
                                 "or high")
            thr = SENSITIVITY[sens.lower()]
        if thr is not None:
            self.threshold = thr
            self._save(VAR_THRESHOLD, thr)
        tval = gcmd.get('TIME', None)
        if tval is not None:
            try:
                secs = float(tval)
            except ValueError:
                secs = float('nan')
            # Not "secs < TIME_MIN or ...": nan and inf go through that
            if not (math.isfinite(secs) and TIME_MIN <= secs <= TIME_MAX):
                raise gcmd.error("NOZZLE_GUARD: TIME is the trip time in "
                                 "seconds, %.1f to %.1f (got %s)"
                                 % (TIME_MIN, TIME_MAX, tval))
            self.samples = samples_for_time(secs, self.rate)
            self._save(VAR_SAMPLES, self.samples)
            gcmd.respond_info("NOZZLE_GUARD: trip time %.1f s (%s at %g/s)"
                              % (trip_time(self.samples, self.rate),
                                 readings(self.samples), self.rate))
        pthr = gcmd.get_float('PRINT_THRESHOLD', None, minval=0.)
        if pthr is not None:
            if not pthr:
                self.print_threshold = None
            elif pthr < 20.:
                raise gcmd.error("NOZZLE_GUARD: PRINT_THRESHOLD is 20 g or "
                                 "more, or 0 for the saved limit")
            elif not self._running(self._print_state()):
                raise gcmd.error("NOZZLE_GUARD: PRINT_THRESHOLD is for the "
                                 "print running now (none is); THRESHOLD= "
                                 "saves a limit for every print")
            else:
                self.print_threshold = pthr
        arm = gcmd.get_int('ARM', None, minval=0, maxval=1)
        if arm:
            state = self._print_state()
            if not self.enabled:
                gcmd.respond_info("Nozzle-hit guard is off "
                                  "(NOZZLE_GUARD ENABLE=1)")
                return
            if not self._running(state):
                gcmd.respond_info("NOZZLE_GUARD: not armed: no print running")
                return
            self._arm(state)
        elif arm is not None:
            self._disarm("ARM=0")
        st = self.get_status(self.reactor.monotonic())
        if st['print_threshold'] is not None:
            limit = "%.0f g for this print (saved %.0f g, %s)" % (
                st['print_threshold'], st['threshold'], st['sensitivity'])
        else:
            limit = "%.0f g (%s)" % (st['threshold'], st['sensitivity'])
        gcmd.respond_info(
            "Nozzle-hit guard %s, trips after %.1f s over %s, %s at %g/s; "
            "%s; largest push this print %.0f g, %d hits" % (
                "on" if st['enabled'] else "off", st['time'], limit,
                readings(st['samples']), st['rate'],
                ("watching" if st['watching'] else "armed, not watching: "
                 + st['suspended']) if st['armed'] else "not armed",
                st['print_peak'], st['trips']))


def load_config(config):
    return NozzleGuard(config)
