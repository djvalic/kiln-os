# Kiln's multi-tool temperatures: any printer with more than one hotend (a
# tool changer, several nozzles on one carriage, IDEX), whatever moves the
# tools (docs/layers.md, "Capabilities"). DRAFT: run on the Creator 5 bench
# printer.
#
# Every hotend heats whether its tool is in use or not: the slicer, the
# screen and the web UIs set any tool's temperature. This module keeps each
# tool's print temperature for a tool change, holds a print's other tools at
# an idle temperature, and keeps the hotends that heat up at once within
# what the printer's supply gives:
#
#   KILN_TOOL_TEMP [T=<n> | HEATER=<extruder name>] S=<C> [WAIT=0|1]
#       (kiln-tools.cfg's M104, M109 and SET_HEATER_TEMPERATURE call it).
#       Sets that hotend's target and keeps S as the tool's temperature
#       (tool_temps, for a tool change in a print). No T or HEATER: the tool
#       in use (`mounted`, below), else Klipper's active extruder, as stock
#       Klipper's M104 (T0 after a start). S outside the hotend's min_temp
#       to max_temp is refused at once, as Klipper refuses it, never queued.
#       WAIT=1 waits as M109 does; a cancel during the print start ends the
#       wait.
#   KILN_TOOL_TEMP T=<n> S=<C> STORE=1   keeps S as tool n's temperature
#       only (PRINT_START's per-tool temperatures); RESET=1 forgets them,
#       the idle temperatures and the heat-up queue.
#   KILN_TOOL_TEMP T=<n> S=<C> IDLE=1   tool n's idle temperature, for a
#       print's tool changes: its hotend held at S while the tool waits, so
#       a change heats it from there, not from cold. S=0 drops it and turns
#       the hotend off.
#   KILN_REQUIRE_TOOL T=<n> [WHAT=<name>]   stops with an error unless tool
#       n is in use and every other tool parked (T=-1: none in use, all
#       parked). Rendered macros see the tools as they were when the macro
#       started; this asks the tool changer when it runs.
#
# Two properties of the printer, from its device description (device.toml
# "tool.multi", /etc/kiln/device.json feature_params; the config's options
# below override them):
#
# idle_heating: whether a tool not in use may heat where it waits (a dock
# whose nozzle holder stops the ooze: the Creator 5's). Without it (the
# default when the description doesn't say) a temperature for a tool not
# in use is kept for its pick-up but not heated, with a console line, and
# idle temperatures are refused.
#
# max_heating: at most that many hotends heat up at once (0, the default:
# no limit), for the supply's current: a hotend draws its full power while
# it heats up, far less once it holds (the Creator 5: 2). A hotend is
# heating up while it is more than heat_margin (10 C) under its target;
# holding a temperature doesn't count. A
# KILN_TOOL_TEMP that would start one more waits in a queue (heat_queue in
# the status, a console line) and is set once one of the others is within
# heat_margin; WAIT=1 waits for that too. Lowering a target or turning a
# hotend off applies at once and drops it from the queue, and so does
# TURN_OFF_HEATERS (wrapped here: a cancel, PRINT_END, an error, the idle
# timeout) for every hotend; a shutdown empties it too. A queued heat-up
# that fails when it is set (the hotend's own error) is dropped alone, with
# a console line; the rest of the queue waits on. Targets set around this
# module (PID_CALIBRATE, M104.1) are counted but not held back.
#
# Which tool is in use: the tool changer's object (`toolchanger`, the name
# klipper-toolchanger and Kiln's changers publish). A Kiln changer gives
# mounted() (0..n-1: that tool in use and every other parked; -1 none in
# use, all parked; -2 anything else) and may give explain() (what its
# sensors say, for KILN_REQUIRE_TOOL's error). One without mounted() is
# read through its status' tool_number. No changer: the toolhead's active
# extruder.
#
#   [kiln_tools]
#   hotends: extruder, extruder1, extruder2, extruder3   # tool n's hotend
#   #idle_heating:       # default: the device description's, else False
#   #max_heating:        # default: the device description's, else 0
#   #device_file: /etc/kiln/device.json
#   #heat_margin: 10     # C under its target that counts as heating up
#   #toolchanger: toolchanger   # the object that says which tool is in use
#
# The waits and the cancel are [kiln_print_start]'s when the config has it.
# Our own code.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import json
import logging

DEVICE_FILE = "/etc/kiln/device.json"


def device_params(path):
    """The device description's "tool.multi" parameters ({} without one)"""
    try:
        with open(path) as f:
            params = json.load(f).get('feature_params', {}).get(
                'tool.multi', {})
        return params if isinstance(params, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


class KilnTools:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.hotends = [n.strip() for n in config.get('hotends').split(',')]
        if len(self.hotends) < 2 or not all(self.hotends) or (
                len(set(self.hotends)) != len(self.hotends)):
            raise config.error("kiln_tools: hotends needs two or more"
                               " different names")
        self.count = len(self.hotends)
        dev = device_params(config.get('device_file', DEVICE_FILE))
        idle = dev.get('idle_heating')
        self.idle_heating = config.getboolean(
            'idle_heating', idle if isinstance(idle, bool) else False)
        most = dev.get('max_heating')
        most = most if isinstance(most, int) and not isinstance(
            most, bool) and 0 <= most <= self.count else 0
        self.max_heating = config.getint('max_heating', most, minval=0,
                                         maxval=self.count)
        logging.info("kiln_tools: %d hotends, idle_heating %s, max_heating"
                     " %d", self.count, self.idle_heating, self.max_heating)
        self.heat_margin = config.getfloat('heat_margin', 10., minval=1.,
                                           maxval=50.)
        self.changer_name = config.get('toolchanger', 'toolchanger')
        self.changer = None
        self.print_start = None
        # Queued heat-ups: [tool, target] in the order they came
        self.heat_queue = []
        self.heat_timer = None
        self.tool_temps = [0.] * self.count
        self.idle_temps = [0.] * self.count
        # Pressure advance per tool, when the tools share an extruder motor
        # (each nozzle and filament wants its own): None = the motor's own
        # setting at start
        self.pa = self._per_tool(config, 'pressure_advance', 0., 1.)
        self.pa_smooth = self._per_tool(
            config, 'pressure_advance_smooth_time', 0., .2)
        self.motor = None
        self.orig_pa = None
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        self.printer.register_event_handler("klippy:shutdown",
                                            self.clear_queue)
        for cmd in ("KILN_TOOL_TEMP", "KILN_REQUIRE_TOOL"):
            self.gcode.register_command(
                cmd, getattr(self, "cmd_" + cmd),
                desc=getattr(self, "cmd_%s_help" % (cmd,)))

    def _per_tool(self, config, option, lo, hi):
        raw = config.get(option, None)
        if raw is None:
            return [None] * self.count
        vals = [v.strip() for v in raw.split(',')]
        if len(vals) == 1:
            vals = vals * self.count
        if len(vals) != self.count:
            raise config.error("kiln_tools: %s needs one value, or one per"
                               " hotend (%d)" % (option, self.count))
        try:
            out = [float(v) for v in vals]
        except ValueError:
            raise config.error("kiln_tools: %s: '%s' is not a number"
                               % (option, raw))
        if any(not lo <= v <= hi for v in out):
            raise config.error("kiln_tools: %s: %g to %g" % (option, lo, hi))
        return out

    def _handle_connect(self):
        for name in self.hotends:
            if self.printer.lookup_object(name, None) is None:
                raise self.printer.config_error(
                    "kiln_tools: no [%s]" % (name,))
        # One extruder motor for the tools: pressure advance follows the
        # tool (SET_PRESSURE_ADVANCE and ACTIVATE_EXTRUDER wrapped). A
        # motor per hotend: Klipper's own, per extruder
        motors = [n for n in self.hotends if getattr(
            self.printer.lookup_object(n), 'extruder_stepper', None)
            is not None]
        if len(motors) == 1:
            self.motor = motors[0]
            st = self.printer.lookup_object(self.motor).extruder_stepper
            # The motor's configured values (its own connect handler may
            # not have applied them yet)
            base_pa = getattr(st, 'config_pa',
                              getattr(st, 'pressure_advance', 0.))
            base_st = getattr(st, 'config_smooth_time', getattr(
                st, 'pressure_advance_smooth_time', .04))
            for k in range(self.count):
                if self.pa[k] is None:
                    self.pa[k] = float(base_pa)
                if self.pa_smooth[k] is None:
                    self.pa_smooth[k] = float(base_st)
            self.orig_pa = self.gcode.register_command(
                "SET_PRESSURE_ADVANCE", None)
            self.gcode.register_command(
                "SET_PRESSURE_ADVANCE", self.cmd_SET_PRESSURE_ADVANCE,
                desc=self.cmd_SET_PRESSURE_ADVANCE_help)
            orig_act = self.gcode.register_command("ACTIVATE_EXTRUDER", None)
            if orig_act is not None:
                def activate(gcmd):
                    orig_act(gcmd)
                    name = gcmd.get('EXTRUDER', '')
                    if name in self.hotends:
                        self._apply_pa(self.hotends.index(name))
                self.gcode.register_command(
                    "ACTIVATE_EXTRUDER", activate,
                    desc="Change the active extruder (and the shared"
                         " motor's pressure advance to its tool's)")
        self.changer = self.printer.lookup_object(self.changer_name, None)
        self.print_start = self.printer.lookup_object('kiln_print_start',
                                                      None)
        # TURN_OFF_HEATERS empties the queue first, so nothing queued heats
        # after a cancel, an error or the idle timeout
        orig = self.gcode.register_command("TURN_OFF_HEATERS", None)
        if orig is not None:
            def turn_off_heaters(gcmd):
                self.clear_queue()
                orig(gcmd)
            self.gcode.register_command(
                "TURN_OFF_HEATERS", turn_off_heaters,
                desc="Turn off all heaters (and empty kiln_tools'"
                     " heat-up queue)")
        self.heat_timer = self.reactor.register_timer(self._heat_next,
                                                      self.reactor.NEVER)

    def _handle_ready(self):
        if self.motor is not None and self.mounted() >= 0:
            self._apply_pa(self.mounted())

    # Pressure advance per tool on a shared motor
    def _apply_pa(self, n):
        if self.motor is None or self.orig_pa is None:
            return
        params = {'EXTRUDER': self.motor, 'ADVANCE': "%.6f" % self.pa[n],
                  'SMOOTH_TIME': "%.6f" % self.pa_smooth[n]}
        line = "SET_PRESSURE_ADVANCE " + " ".join(
            "%s=%s" % kv for kv in params.items())
        self.orig_pa(self.gcode.create_gcode_command(
            "SET_PRESSURE_ADVANCE", line, params))

    cmd_SET_PRESSURE_ADVANCE_help = (
        "Set a tool's pressure advance: [EXTRUDER=<hotend>|T=<n>]"
        " [ADVANCE=] [SMOOTH_TIME=] (default the tool in use, else the"
        " active extruder's); kept per"
        " tool, applied to the shared extruder motor while it is in use")

    def cmd_SET_PRESSURE_ADVANCE(self, gcmd):
        name = gcmd.get('EXTRUDER', None)
        if gcmd.get('T', None) is not None:
            n = gcmd.get_int('T', minval=0, maxval=self.count - 1)
        elif name is not None and name in self.hotends:
            n = self.hotends.index(name)
        elif name is not None and name != self.motor:
            raise gcmd.error("SET_PRESSURE_ADVANCE: no extruder '%s'"
                             % (name,))
        else:
            n = self.mounted()
            if n < 0:
                # No tool in use: Klipper's active extruder (as M104), so a
                # file's M900 before its PRINT_START doesn't stop the print
                n = self._active()
            if n is None or n < 0:
                raise gcmd.error("SET_PRESSURE_ADVANCE: no tool in use;"
                                 " name one (T= or EXTRUDER=)")
        pa = gcmd.get_float('ADVANCE', self.pa[n], minval=0.)
        st = gcmd.get_float('SMOOTH_TIME', self.pa_smooth[n], minval=0.,
                            maxval=.2)
        changed = 'ADVANCE' in gcmd.get_command_parameters() or \
            'SMOOTH_TIME' in gcmd.get_command_parameters()
        self.pa[n], self.pa_smooth[n] = pa, st
        if n == self.mounted():
            self._apply_pa(n)
        if not changed or n != self.mounted():
            gcmd.respond_info("T%d: pressure_advance %.6f smooth_time %.6f%s"
                              % (n, pa, st, "" if n == self.mounted()
                                 else " (kept for its pick-up)"))

    # Which tool is in use
    def mounted(self):
        """0..count-1: that tool in use, the others parked; -1 none in use,
        all parked; -2 anything else"""
        changer = self.changer
        if changer is not None:
            if hasattr(changer, 'mounted'):
                return changer.mounted()
            n = changer.get_status(self.reactor.monotonic()).get(
                'tool_number', -1)
            return n if -2 <= n < self.count else -2
        toolhead = self.printer.lookup_object('toolhead', None)
        if toolhead is None:
            return -1
        name = toolhead.get_extruder().get_name()
        return self.hotends.index(name) if name in self.hotends else -1

    def _heater(self, n):
        return self.printer.lookup_object(self.hotends[n]).get_heater()

    # The heat-up limit
    def heating_up(self, eventtime, skip=()):
        """How many hotends are heating up (more than heat_margin under
        their target), the tools in skip not counted"""
        count = 0
        for k in range(self.count):
            if k in skip:
                continue
            temp, target = self._heater(k).get_temp(eventtime)
            if target > 0. and temp < target - self.heat_margin:
                count += 1
        return count

    def _may_heat(self, n):
        return self.idle_heating or self.mounted() == n

    def _queued(self, n):
        return any(q[0] == n for q in self.heat_queue)

    def clear_queue(self):
        """Forget every queued heat-up (before turning the heaters off, a
        shutdown)"""
        self.heat_queue = []

    def _check_range(self, gcmd, n, temp):
        """Klipper's own range check, before the target is kept or queued:
        a queued one must not fail when it is set later"""
        heater = self._heater(n)
        lo = getattr(heater, 'min_temp', None)
        hi = getattr(heater, 'max_temp', None)
        if temp and lo is not None and hi is not None and not (
                lo <= temp <= hi):
            raise gcmd.error("T%d: requested temperature (%.1f) out of range"
                             " (%.1f:%.1f)" % (n, temp, lo, hi))

    def _set_target(self, gcmd, n, temp):
        """Tool n's target to temp now, or queued when that would make
        more than max_heating hotends heat up at once"""
        self._check_range(gcmd, n, temp)
        if [n, temp] in self.heat_queue:
            return      # asked again: keeps its place
        if temp > 0. and not self._may_heat(n):
            self.heat_queue = [q for q in self.heat_queue if q[0] != n]
            gcmd.respond_info(
                "T%d is not in use: %.0f C kept for its pick-up, not heated"
                " (this printer heats only the tool in use)" % (n, temp))
            return
        self.heat_queue = [q for q in self.heat_queue if q[0] != n]
        heater = self._heater(n)
        now = self.reactor.monotonic()
        cur_temp, cur_target = heater.get_temp(now)
        rises = temp > 0. and temp > cur_target and (
            cur_temp < temp - self.heat_margin)
        if (rises and self.max_heating
                and self.heating_up(now, skip=(n,)) >= self.max_heating):
            self.heat_queue.append([n, temp])
            if self.heat_timer is not None:
                self.reactor.update_timer(self.heat_timer, now + 1.)
            gcmd.respond_info(
                "T%d to %.0f C once fewer than %d hotends are heating up"
                " (the printer's supply)" % (n, temp, self.max_heating))
            return
        self.printer.lookup_object('heaters').set_temperature(
            heater, temp, False)

    def _heat_next(self, eventtime):
        while self.heat_queue and (
                self.heating_up(eventtime) < self.max_heating):
            n, temp = self.heat_queue.pop(0)
            if not self._may_heat(n):
                continue        # put away while it waited
            try:
                self.printer.lookup_object('heaters').set_temperature(
                    self._heater(n), temp, False)
            except Exception as e:
                if self.printer.is_shutdown():
                    self.clear_queue()
                    return self.reactor.NEVER
                # This heat-up alone: the others still wait their turn
                logging.exception("kiln_tools: queued T%d to %.1f", n, temp)
                self.gcode.respond_info("T%d: the queued %.0f C was not set"
                                        " (%s)" % (n, temp, e))
        if not self.heat_queue:
            return self.reactor.NEVER
        return eventtime + 1.

    # Waits: [kiln_print_start]'s (a cancel ends them) when there is one
    def _batch(self):
        return self.printer.get_start_args().get('debugoutput') is not None

    def _check_cancel(self, gcmd):
        if self.print_start is not None:
            self.print_start.check_cancel(gcmd)

    def _wait_queue(self, gcmd, n):
        """Until tool n's heat-up has left the queue; a cancel ends it"""
        if self._batch():
            return
        while self._queued(n) and not self.printer.is_shutdown():
            self._check_cancel(gcmd)
            self.reactor.pause(self.reactor.monotonic() + 1.)

    def _wait(self, gcmd, heater):
        if self.print_start is not None:
            self.print_start.wait(gcmd, heater)
            return
        if self._batch():
            return
        from .kiln_print_start import wait_heater
        wait_heater(self.printer, heater, lambda: None, gcmd.error)

    # KILN_TOOL_TEMP
    def _tool_of(self, gcmd):
        """The tool a command means: T=, HEATER=, else the one in use
        (None when none is)"""
        heater = gcmd.get('HEATER', None)
        if heater is not None:
            if heater not in self.hotends:
                raise gcmd.error("KILN_TOOL_TEMP: %s is not a hotend (%s)"
                                 % (heater, ", ".join(self.hotends)))
            return self.hotends.index(heater)
        t = gcmd.get('T', None)
        if t is not None:
            try:
                n = int(str(t).strip().lstrip('Tt'))
            except ValueError:
                raise gcmd.error("KILN_TOOL_TEMP: T=%s is not a tool" % (t,))
            if not 0 <= n < self.count:
                raise gcmd.error("KILN_TOOL_TEMP: no tool T%d (0-%d)"
                                 % (n, self.count - 1))
            return n
        m = self.mounted()
        return m if m >= 0 else None

    def _active(self):
        """Klipper's active extruder as a tool (T0 after a start, else the
        last one activated); None when it isn't one of the hotends"""
        toolhead = self.printer.lookup_object('toolhead', None)
        if toolhead is None:
            return None
        name = toolhead.get_extruder().get_name()
        return self.hotends.index(name) if name in self.hotends else None

    cmd_KILN_TOOL_TEMP_help = ("Set a hotend's target and keep it as its"
                               " tool's temperature: [T=|HEATER=] S="
                               " [WAIT=1]")

    def cmd_KILN_TOOL_TEMP(self, gcmd):
        if gcmd.get_int('RESET', 0):
            self.tool_temps = [0.] * self.count
            self.idle_temps = [0.] * self.count
            self.clear_queue()
            return
        temp = gcmd.get_float('S', 0., minval=0.)
        n = self._tool_of(gcmd)
        if gcmd.get_int('STORE', 0):
            if n is None:
                raise gcmd.error("KILN_TOOL_TEMP STORE=1: T= missing")
            self._check_range(gcmd, n, temp)
            self.tool_temps[n] = temp
            return
        if gcmd.get_int('IDLE', 0):
            if n is None:
                raise gcmd.error("KILN_TOOL_TEMP IDLE=1: T= missing")
            if temp > 0. and not self.idle_heating:
                raise gcmd.error("KILN_TOOL_TEMP IDLE=1: this printer heats"
                                 " only the tool in use (idle_heating)")
            self._check_range(gcmd, n, temp)
            self.idle_temps[n] = temp
            self._set_target(gcmd, n, temp)
            return
        if n is None:
            # No T= and no tool in use: Klipper's active extruder, as stock
            # Klipper's M104/M109 (T0 after a start: a file's M104 before
            # its PRINT_START heats the tool PRINT_START picks up)
            n = self._active()
        if n is None:
            raise gcmd.error("KILN_TOOL_TEMP: no tool in use and none"
                             " named (T=)")
        self._check_range(gcmd, n, temp)
        # The tool's print temperature, kept for its pick-up: set for the
        # tool in use, by a wait, or a tool's first one. A later M104 to a
        # parked tool (a slicer's standby temperature, ooze prevention)
        # heats it now and keeps the print temperature as it was
        if temp > 0. and (n == self.mounted() or gcmd.get_int('WAIT', 0)
                          or not self.tool_temps[n]
                          or not self.idle_heating):
            self.tool_temps[n] = temp
        self._set_target(gcmd, n, temp)
        if gcmd.get_int('WAIT', 0) and temp > 0. and self._may_heat(n):
            self._wait_queue(gcmd, n)
            heater = self._heater(n)
            if not self._batch() and heater.get_temp(
                    self.reactor.monotonic())[1] <= 0.:
                # Dropped while it waited: turned off, or its heat-up failed
                raise gcmd.error("T%d: not heating (its queued heat-up to"
                                 " %.0f C was dropped)" % (n, temp))
            self._wait(gcmd, heater)

    cmd_KILN_REQUIRE_TOOL_help = ("Stop unless tool T= is in use and the"
                                   " others parked (T=-1: all parked)")

    def cmd_KILN_REQUIRE_TOOL(self, gcmd):
        want = gcmd.get_int('T', minval=-1, maxval=self.count - 1)
        got = self.mounted()
        if got == want:
            return
        what = gcmd.get('WHAT', 'KILN_REQUIRE_TOOL')
        if got == -2:
            explain = getattr(self.changer, 'explain', None)
            have = "the tool sensors disagree"
            if explain is not None:
                have += " (%s)" % (explain(),)
        elif got == -1:
            have = "no tool is in use"
        else:
            have = "T%d is in use" % (got,)
        need = ("every tool parked" if want == -1
                else "T%d in use" % (want,))
        raise gcmd.error("%s: expected %s, but %s" % (what, need, have))

    def get_status(self, eventtime):
        return {'count': self.count, 'hotends': list(self.hotends),
                'mounted': self.mounted(),
                'tool_temps': list(self.tool_temps),
                'idle_temps': list(self.idle_temps),
                'idle_heating': self.idle_heating,
                'max_heating': self.max_heating,
                'heat_queue': [list(q) for q in self.heat_queue],
                'pressure_advance': list(self.pa),
                'pressure_advance_smooth_time': list(self.pa_smooth)}


def load_config(config):
    return KilnTools(config)
