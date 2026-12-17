# Creator 5: the print's heater rules and waits (docs/creator5/klipper.md,
# "Print start and end"). DRAFT: idle temperatures and cleaning heat run on
# the bench printer; the dock preheat is tested offline only.
#
# A Creator 5 has four hotends and one carriage. A hotend may heat only
# while its tool is on the carriage (its grip switch pressed, its dock
# switch released): a docked nozzle is never heated. Slicers send hotend
# temperatures for every tool a file uses (OrcaSlicer's M104 T<n> lines for
# a multi-tool file), the screen and the web UIs send them for any tool,
# so every way of setting a hotend's target goes through this module:
#
#   KILN_TOOL_TEMP [T=<n> | HEATER=<extruder name>] S=<C> [WAIT=0|1]
#       (printer.cfg's M104, M109 and SET_HEATER_TEMPERATURE wrappers call
#       it, print.cfg). S=0 turns a hotend off, always. S above 0 for the
#       tool on the carriage sets its target (WAIT=1: waits as M109 does,
#       a cancel during the print start ends the wait, and the tool
#       leaving the carriage stops it with the heater off). S above 0 for
#       a tool that is not on the carriage heats nothing: the value is kept
#       as that tool's temperature (tool_temps, for its pick-up) with a
#       console line, or, from SET_HEATER_TEMPERATURE (STRICT=1), refused
#       with an error. No T or HEATER: the tool on the carriage; S above 0
#       with the carriage empty is refused.
#   KILN_TOOL_TEMP T=<n> S=<C> STORE=1   keeps S as tool n's temperature
#       only (PRINT_START's per-tool temperatures); RESET=1 forgets them
#       and the idle temperatures.
#   KILN_TOOL_TEMP T=<n> S=<C> IDLE=1   tool n's idle temperature, for a
#       print's tool changes: its hotend held at S in its dock (or on the
#       carriage) so a change heats it from there, not from cold. S at most
#       idle_max (180 C); S=0 drops it and turns the hotend off.
#   Preheat: a tool with an idle temperature (in a print) that is docked
#       and gets S above 0 without IDLE (the file's M104 T<n> S<temp>,
#       OrcaSlicer's preheat before a change) heats to S in its dock, whose
#       nozzle holder stops the ooze, so the change finds it hot. Not
#       picked up within preheat_max s (180), it goes back to its idle
#       temperature, with a console line. A docked tool without an idle
#       temperature (outside a print) still heats nothing.
#   KILN_TOOL_TEMP T=<n> S=<C> CLEAN=1   heats tool n for cleaning its
#       nozzle: only with the tool out of its dock (both its switches
#       released: in your hand) or on the carriage, S at most clean_temp_max
#       (260 C), for at most clean_max s (600), then off with a console
#       line. The tool going back in its dock turns it off at once. S=0 or
#       any other KILN_TOOL_TEMP for that tool ends it. A tool on the
#       carriage: a plain target as without CLEAN (no time limit). The
#       screen's and web UIs' SET_HEATER_TEMPERATURE use this (print.cfg),
#       so each tool's temperature on the screen heats it out of its dock.
#   These are the only exceptions to the docked rule below.
#   KILN_REQUIRE_TOOL T=<n>   stops with an error unless tool n is on the
#       carriage and the other three in their docks (T=-1: the carriage
#       empty, all four docked). Rendered macros see the switches as they
#       were when the macro started; this reads them when it runs.
#   _PRINT_START_HEAT HEATER=<name> [MINIMUM=] [MAXIMUM=]   the print
#       start's heating waits, as ad5x_soak's on the AD5X (the same name and
#       parameters): TEMPERATURE_WAIT's MINIMUM/MAXIMUM, or without either
#       until the heater settles as M109; a cancel ends it.
#   _PRINT_START_SLEEP SECONDS=<s> [MSG=<text>]   a wait a cancel ends,
#       with "<MSG> m:ss" on the screen (the bed heat soak).
#
# Cancel during the print start: a cancel (Moonraker printer.print.cancel,
# Klipper's pause_resume/cancel endpoint) waits for the running G-code
# command, which during the print start is all of PRINT_START. The endpoint
# is wrapped, as ad5x_soak does on the AD5X, so the cancel is noted when it
# arrives (printer.creator5_print.cancel); the waits above end within a
# second and print.cfg's _PRINT_START_CHECK stops the start between steps.
#
# Docked heater check: once a second, a hotend with a target whose tool has
# read off the carriage for docked_delay seconds in a row (3 s) gets its
# target set to 0, with a console line, unless the target is the tool's
# idle temperature (IDLE=1 above, at most idle_max) or its preheat within
# preheat_max (after which it goes back to the idle temperature). A tool
# change runs with every other target at 0, the idle temperature or a
# preheat (creator5_toolchange refuses otherwise), so this only acts
# when something set a target without this module (PID_CALIBRATE by hand
# on a docked tool, say) or a tool left the carriage hot.
#
#   [creator5_print]
#   #dock_buttons: dock_t0, dock_t1, dock_t2, dock_t3
#   #grip_buttons: grip_t0, grip_t1, grip_t2, grip_t3
#   #extruders: extruder, extruder1, extruder2, extruder3
#   #docked_delay: 3.0
#   #idle_max: 180
#   #preheat_max: 180
#   #clean_temp_max: 260
#   #clean_max: 600
#
# The cancel wrapper and the heating wait are kiln_print_start.py's
# (klipper/common/extras/), shared with the AD5X's ad5x_soak. Our own code.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging

from .kiln_print_start import CancelWatch, wait_heater

TOOLS = 4


class Creator5Print:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.dock_names = self._names(config, 'dock_buttons',
                                      "dock_t0, dock_t1, dock_t2, dock_t3")
        self.grip_names = self._names(config, 'grip_buttons',
                                      "grip_t0, grip_t1, grip_t2, grip_t3")
        self.extruders = self._names(
            config, 'extruders', "extruder, extruder1, extruder2, extruder3")
        self.docked_delay = config.getfloat('docked_delay', 3., minval=1.,
                                            maxval=30.)
        # The highest idle temperature a docked hotend may be held at
        # (0: no idle temperatures)
        self.idle_max = config.getfloat('idle_max', 180., minval=0.,
                                        maxval=230.)
        # s a docked tool may wait at its print temperature (a preheat)
        # before it goes back to its idle temperature (0: no preheat)
        self.preheat_max = config.getfloat('preheat_max', 180., minval=0.,
                                           maxval=900.)
        # Cleaning heat (CLEAN=1): the highest target, and s before it's off
        self.clean_temp_max = config.getfloat('clean_temp_max', 260.,
                                              minval=0., maxval=300.)
        self.clean_max = config.getfloat('clean_max', 600., minval=0.,
                                         maxval=3600.)
        self.buttons = None
        self.cancel_watch = CancelWatch(self.printer, "creator5_print")
        self.tool_temps = [0.] * TOOLS
        self.idle_temps = [0.] * TOOLS
        self.preheat_since = [None] * TOOLS
        self.clean_since = [None] * TOOLS
        self.off_since = [None] * TOOLS
        self.last_off = ''
        self.timer = None
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        for cmd in ("KILN_TOOL_TEMP", "KILN_REQUIRE_TOOL",
                    "_PRINT_START_HEAT", "_PRINT_START_SLEEP"):
            self.gcode.register_command(
                cmd, getattr(self, "cmd_" + cmd),
                desc=getattr(self, "cmd_%s_help" % (cmd,)))

    @staticmethod
    def _names(config, option, default):
        names = [n.strip() for n in config.get(option, default).split(',')]
        if len(names) != TOOLS or not all(names):
            raise config.error("creator5_print: %s needs %d names"
                               % (option, TOOLS))
        return names

    def _handle_connect(self):
        self.buttons = []
        for name in self.dock_names + self.grip_names:
            obj = self.printer.lookup_object('gcode_button ' + name, None)
            if obj is None:
                raise self.printer.config_error(
                    "creator5_print: no [gcode_button %s]" % (name,))
            self.buttons.append(obj)
        for name in self.extruders:
            if self.printer.lookup_object(name, None) is None:
                raise self.printer.config_error(
                    "creator5_print: no [%s]" % (name,))
        self.cancel_watch.hook()

    def _handle_ready(self):
        self.timer = self.reactor.register_timer(self._check_docked,
                                                 self.reactor.NOW)

    # What the switches say, read now
    def _pressed(self, index):
        st = self.buttons[index].get_status(self.reactor.monotonic())
        return st.get('state') == 'PRESSED'

    def on_carriage(self, n):
        """Tool n's grip switch pressed and its dock switch released"""
        if self.buttons is None:
            return False
        return self._pressed(TOOLS + n) and not self._pressed(n)

    def mounted(self):
        """0-3: that tool on the carriage, the others docked; -1 the
        carriage empty, all four docked; -2 anything else (a tool away or
        both switches pressed, two on the carriage, the first second after
        a restart)"""
        if self.buttons is None:
            return -2
        on, docked = [], 0
        for n in range(TOOLS):
            dock, grip = self._pressed(n), self._pressed(TOOLS + n)
            if grip and not dock:
                on.append(n)
            elif dock and not grip:
                docked += 1
        if not on and docked == TOOLS:
            return -1
        if len(on) == 1 and docked == TOOLS - 1:
            return on[0]
        return -2

    def idle_ok(self, n, target):
        """Target `target` is tool n's idle temperature, which its hotend
        may hold in its dock"""
        idle = self.idle_temps[n]
        return 0. < idle <= self.idle_max and 0. < target <= idle + 0.01

    def preheat_ok(self, n, target):
        """Target `target` is tool n's preheat in its dock, still within
        preheat_max"""
        return (self.preheat_since[n] is not None and self.idle_temps[n] > 0.
                and 0. < target <= self.tool_temps[n] + 0.01)

    def docked_ok(self, n, target):
        """Tool n's hotend may hold `target` in its dock: its idle
        temperature or its preheat"""
        return self.idle_ok(n, target) or self.preheat_ok(n, target)

    def _heater(self, n):
        return self.printer.lookup_object(self.extruders[n]).get_heater()

    # Cancel during the print start (kiln_print_start.py)
    @property
    def cancel(self):
        return self.cancel_watch.active

    def _check_cancel(self, gcmd):
        self.cancel_watch.check(gcmd.error)

    def _batch(self):
        # Klipper's batch mode (no printer): waits return at once, as
        # heaters.py's
        return self.printer.get_start_args().get('debugoutput') is not None

    # The docked heater check
    def _check_docked(self, eventtime):
        if self.buttons is None:
            return eventtime + 1.
        for n in range(TOOLS):
            try:
                heater = self._heater(n)
            except Exception:  # noqa: S112 - a tool without a heater here
                continue
            target = heater.get_temp(eventtime)[1]
            if self.clean_since[n] is not None:
                why = None
                if target <= 0.:
                    self.clean_since[n] = None
                elif self.buttons is not None and self._pressed(n):
                    why = "back in its dock"
                elif eventtime - self.clean_since[n] >= self.clean_max - 0.01:
                    why = "%.0f s of cleaning heat" % (self.clean_max,)
                if why is not None:
                    heater.set_temp(0.)
                    self.clean_since[n] = None
                    self.last_off = "T%d off: %s" % (n, why)
                    logging.info("creator5_print: %s", self.last_off)
                    self.gcode.respond_info(self.last_off)
                self.off_since[n] = None
                continue
            if self.on_carriage(n):
                self.preheat_since[n] = None
            elif self.preheat_ok(n, target) and not self.idle_ok(n, target):
                if (eventtime - self.preheat_since[n]
                        >= self.preheat_max - 0.01):
                    idle = self.idle_temps[n]
                    heater.set_temp(idle)
                    self.preheat_since[n] = None
                    self.last_off = ("T%d back to its idle %.0f C: preheated"
                                     " in its dock for %.0f s without a"
                                     " pick-up" % (n, idle, self.preheat_max))
                    logging.info("creator5_print: %s", self.last_off)
                    self.gcode.respond_info(self.last_off)
                self.off_since[n] = None
                continue
            if target <= 0. or self.on_carriage(n) or self.idle_ok(n, target):
                self.off_since[n] = None
                continue
            if self.off_since[n] is None:
                self.off_since[n] = eventtime
            elif eventtime - self.off_since[n] >= self.docked_delay - 0.01:
                heater.set_temp(0.)
                self.off_since[n] = None
                self.last_off = ("T%d off: its hotend had a target of %.0f C"
                                 " with the tool off the carriage"
                                 % (n, target))
                logging.warning("creator5_print: %s", self.last_off)
                self.gcode.respond_info("!! " + self.last_off)
        return eventtime + 1.

    # KILN_TOOL_TEMP
    def _tool_of(self, gcmd):
        """The tool a command means: T=, HEATER=, else the one on the
        carriage (None when none is)"""
        heater = gcmd.get('HEATER', None)
        if heater is not None:
            if heater not in self.extruders:
                raise gcmd.error("KILN_TOOL_TEMP: %s is not a hotend (%s)"
                                 % (heater, ", ".join(self.extruders)))
            return self.extruders.index(heater)
        t = gcmd.get('T', None)
        if t is not None:
            try:
                n = int(str(t).strip().lstrip('Tt'))
            except ValueError:
                raise gcmd.error("KILN_TOOL_TEMP: T=%s is not a tool" % (t,))
            if not 0 <= n < TOOLS:
                raise gcmd.error("KILN_TOOL_TEMP: no tool T%d (0-%d)"
                                 % (n, TOOLS - 1))
            return n
        m = self.mounted()
        return m if m >= 0 else None

    cmd_KILN_TOOL_TEMP_help = ("Set a hotend's target, only with its tool on"
                             " the carriage: [T=|HEATER=] S= [WAIT=1]")

    def cmd_KILN_TOOL_TEMP(self, gcmd):
        if gcmd.get_int('RESET', 0):
            self.tool_temps = [0.] * TOOLS
            self.idle_temps = [0.] * TOOLS
            self.preheat_since = [None] * TOOLS
            return
        temp = gcmd.get_float('S', 0., minval=0.)
        wait = gcmd.get_int('WAIT', 0)
        n = self._tool_of(gcmd)
        for k in (range(TOOLS) if n is None else [n]):
            self.clean_since[k] = None
        if (gcmd.get_int('CLEAN', 0) and temp > 0.
                and (n is None or not self.on_carriage(n))):
            self._clean(gcmd, n, temp)
            return
        if gcmd.get_int('STORE', 0):
            if n is None:
                raise gcmd.error("KILN_TOOL_TEMP STORE=1: T= missing")
            self.tool_temps[n] = temp
            return
        pheaters = self.printer.lookup_object('heaters')
        if gcmd.get_int('IDLE', 0):
            if n is None:
                raise gcmd.error("KILN_TOOL_TEMP IDLE=1: T= missing")
            if temp > self.idle_max:
                raise gcmd.error(
                    "KILN_TOOL_TEMP: T%d's idle %.0f C is above idle_max"
                    " (%.0f C, [creator5_print]): a docked nozzle is held at"
                    " most there" % (n, temp, self.idle_max))
            self.idle_temps[n] = temp
            self.preheat_since[n] = None
            pheaters.set_temperature(self._heater(n), temp, False)
            return
        if temp <= 0.:
            # Off is always allowed; no tool named and none on the
            # carriage: every hotend off (M104 S0 means "nozzle off")
            names = ([self.extruders[n]] if n is not None
                     else list(self.extruders))
            for name in names:
                heater = self.printer.lookup_object(name).get_heater()
                pheaters.set_temperature(heater, 0., False)
                self.preheat_since[self.extruders.index(name)] = None
            return
        if n is None:
            raise gcmd.error("KILN_TOOL_TEMP: no tool on the carriage, nothing"
                             " heated (a docked nozzle is never heated):"
                             " pick a tool up first")
        heater = self._heater(n)
        if (not self.on_carriage(n) and not gcmd.get_int('STRICT', 0)
                and self.idle_temps[n] > 0. and self.preheat_max > 0.
                and self._pressed(n) and not self._pressed(TOOLS + n)):
            # A print's tool in its dock: preheated there (the holder stops
            # the ooze), back to idle after preheat_max without a pick-up
            self.tool_temps[n] = temp
            self.preheat_since[n] = self.reactor.monotonic()
            self.off_since[n] = None
            pheaters.set_temperature(heater, temp, False)
            gcmd.respond_info(
                "T%d preheating to %.0f C in its dock" % (n, temp))
            return
        if not self.on_carriage(n):
            self.tool_temps[n] = temp
            msg = ("T%d is not on the carriage: its %.0f C kept for its"
                   " pick-up, nothing heated (a docked nozzle is never"
                   " heated)" % (n, temp))
            if gcmd.get_int('STRICT', 0):
                raise gcmd.error(msg)
            gcmd.respond_info(msg)
            return
        self.tool_temps[n] = temp
        pheaters.set_temperature(heater, temp, False)
        if wait:
            self._wait(gcmd, heater, tool=n)

    def _clean(self, gcmd, n, temp):
        if n is None:
            raise gcmd.error("KILN_TOOL_TEMP CLEAN=1: T= missing")
        if temp > self.clean_temp_max:
            raise gcmd.error("KILN_TOOL_TEMP: %.0f C is above clean_temp_max"
                             " (%.0f C, [creator5_print])"
                             % (temp, self.clean_temp_max))
        if self.buttons is None or self._pressed(n):
            raise gcmd.error("T%d is in its dock: take it out (or pick it"
                             " up) to heat it for cleaning (a docked nozzle"
                             " is never heated)" % (n,))
        self.preheat_since[n] = None
        self.off_since[n] = None
        self.clean_since[n] = self.reactor.monotonic()
        self.printer.lookup_object('heaters').set_temperature(
            self._heater(n), temp, False)
        gcmd.respond_info("T%d heating to %.0f C for cleaning: off after"
                          " %.0f s or when it goes back in its dock"
                          % (n, temp, self.clean_max))

    def _wait(self, gcmd, heater, tool=None, minimum=None, maximum=None):
        """As M109 (no minimum/maximum) or TEMPERATURE_WAIT; a cancel ends
        it; with `tool`, that tool leaving the carriage ends it with its
        heater off"""
        if self._batch():
            return

        def check():
            self._check_cancel(gcmd)
            if tool is not None and not self.on_carriage(tool):
                heater.set_temp(0.)
                raise gcmd.error("T%d left the carriage while heating: its"
                                 " heater is off" % (tool,))
        wait_heater(self.printer, heater, check, gcmd.error, minimum, maximum)

    cmd_KILN_REQUIRE_TOOL_help = ("Stop unless tool T= is on the carriage"
                                   " and the others docked (T=-1: all"
                                   " docked)")

    def cmd_KILN_REQUIRE_TOOL(self, gcmd):
        want = gcmd.get_int('T', minval=-1, maxval=TOOLS - 1)
        got = self.mounted()
        if got == want:
            return
        what = gcmd.get('WHAT', 'KILN_REQUIRE_TOOL')
        if got == -2:
            states = []
            for n in range(TOOLS):
                dock, grip = self._pressed(n), self._pressed(TOOLS + n)
                states.append("T%d %s" % (n, "both switches" if dock and grip
                                          else "on the carriage" if grip
                                          else "docked" if dock else "away"))
            have = "the dock and grip switches disagree (%s)" % (
                ", ".join(states),)
        elif got == -1:
            have = "the carriage is empty"
        else:
            have = "T%d is on the carriage" % (got,)
        need = ("every tool docked" if want == -1
                else "T%d on the carriage" % (want,))
        raise gcmd.error("%s: expected %s, but %s" % (what, need, have))

    cmd__PRINT_START_HEAT_help = ("PRINT_START: wait for a heater, a cancel"
                                  " ends it: HEATER= [MINIMUM=] [MAXIMUM=]")

    def cmd__PRINT_START_HEAT(self, gcmd):
        name = gcmd.get('HEATER')
        try:
            heater = self.printer.lookup_object('heaters').lookup_heater(name)
        except self.printer.config_error as e:
            raise gcmd.error(str(e))
        tool = self.extruders.index(name) if name in self.extruders else None
        if tool is not None and heater.get_temp(
                self.reactor.monotonic())[1] <= 0.:
            tool = None     # a cooling wait with the heater off
        self._wait(gcmd, heater, tool=tool,
                   minimum=gcmd.get_float('MINIMUM', None),
                   maximum=gcmd.get_float('MAXIMUM', None))

    cmd__PRINT_START_SLEEP_help = ("PRINT_START: wait SECONDS=, a cancel ends"
                                   " it; MSG= shown with the time left")

    def cmd__PRINT_START_SLEEP(self, gcmd):
        seconds = gcmd.get_float('SECONDS', 0., minval=0.)
        msg = gcmd.get('MSG', '')
        if self._batch() or seconds <= 0.:
            return
        end = self.reactor.monotonic() + seconds
        while not self.printer.is_shutdown():
            self._check_cancel(gcmd)
            now = self.reactor.monotonic()
            left = end - now
            if left <= 0.:
                break
            if msg:
                s = int(left + 0.999)
                self.gcode.run_script_from_command(
                    "M117 %s %d:%02d" % (msg, s // 60, s % 60))
            self.reactor.pause(now + min(1., left))
        if msg:
            self.gcode.run_script_from_command("M117")

    def get_status(self, eventtime):
        return {'mounted': self.mounted(), 'cancel': self.cancel,
                'tool_temps': list(self.tool_temps),
                'idle_temps': list(self.idle_temps),
                'idle_max': self.idle_max,
                'preheating': [s is not None for s in self.preheat_since],
                'cleaning': [s is not None for s in self.clean_since],
                'last_off': self.last_off}


def load_config(config):
    return Creator5Print(config)
