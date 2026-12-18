# Creator 5: the print's hotend temperatures and waits
# (docs/creator5/klipper.md, "Print start and end"). DRAFT: idle
# temperatures run on the bench printer.
#
# A Creator 5 has four hotends and one carriage. A hotend heats whether its
# tool is on the carriage or in its dock, as on OpenCreator and zMod: the
# slicer, the screen and the web UIs set any tool's temperature. This module
# keeps each tool's print temperature for its pick-up, holds a print's
# docked tools at an idle temperature, and gives the print start waits a
# cancel ends:
#
#   KILN_TOOL_TEMP [T=<n> | HEATER=<extruder name>] S=<C> [WAIT=0|1]
#       (printer.cfg's M104 and M109 wrappers call it, print.cfg). Sets
#       that hotend's target and keeps S as the tool's temperature
#       (tool_temps, for a tool change in a print). No T or HEATER: the tool
#       on the carriage; S above 0 with the carriage empty is refused (no
#       tool named), S=0 then turns every hotend off. WAIT=1 waits as M109
#       does; a cancel during the print start ends the wait.
#   KILN_TOOL_TEMP T=<n> S=<C> STORE=1   keeps S as tool n's temperature
#       only (PRINT_START's per-tool temperatures); RESET=1 forgets them
#       and the idle temperatures.
#   KILN_TOOL_TEMP T=<n> S=<C> IDLE=1   tool n's idle temperature, for a
#       print's tool changes: its hotend held at S in its dock (or on the
#       carriage) so a change heats it from there, not from cold. S=0 drops
#       it and turns the hotend off.
#
# At most max_heating hotends heat up at once (2): the four share the 24 V
# supply (150 W; the bed is on mains), and more heating up at full power
# would brown it out and reset the printer (OpenCreator's finding, which
# heats at most two at once). A hotend is heating up while it is more than
# heat_margin (10 C) under its target; holding a temperature doesn't count.
# A KILN_TOOL_TEMP that would start a third waits in a queue (heat_queue in
# the status, a console line) and is set once one of the others is within
# heat_margin; WAIT=1 waits for that too. Lowering a target or turning a
# hotend off applies at once and drops it from the queue, and so does
# TURN_OFF_HEATERS (wrapped here: a cancel, PRINT_END, an error, the idle
# timeout) for every hotend. Targets set around this module (PID_CALIBRATE,
# M104.1) are counted but not held back.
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
#   [creator5_print]
#   #dock_buttons: dock_t0, dock_t1, dock_t2, dock_t3
#   #grip_buttons: grip_t0, grip_t1, grip_t2, grip_t3
#   #extruders: extruder, extruder1, extruder2, extruder3
#   #max_heating: 2      # hotends heating up at once (0: no limit)
#   #heat_margin: 10     # C under its target that counts as heating up
#
# The cancel wrapper and the heating wait are kiln_print_start.py's
# (klipper/common/extras/), shared with the AD5X's ad5x_soak. Our own code.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.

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
        self.max_heating = config.getint('max_heating', 2, minval=0,
                                         maxval=TOOLS)
        self.heat_margin = config.getfloat('heat_margin', 10., minval=1.,
                                           maxval=50.)
        # Queued heat-ups: [tool, target] in the order they came
        self.heat_queue = []
        self.heat_timer = None
        self.buttons = None
        self.cancel_watch = CancelWatch(self.printer, "creator5_print")
        self.tool_temps = [0.] * TOOLS
        self.idle_temps = [0.] * TOOLS
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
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
        # TURN_OFF_HEATERS empties the queue first, so nothing queued heats
        # after a cancel, an error or the idle timeout
        orig = self.gcode.register_command("TURN_OFF_HEATERS", None)
        if orig is not None:
            def turn_off_heaters(gcmd):
                self.heat_queue = []
                orig(gcmd)
            self.gcode.register_command(
                "TURN_OFF_HEATERS", turn_off_heaters,
                desc="Turn off all heaters (and empty creator5_print's"
                     " heat-up queue)")
        self.heat_timer = self.reactor.register_timer(self._heat_next,
                                                      self.reactor.NEVER)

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

    def _heater(self, n):
        return self.printer.lookup_object(self.extruders[n]).get_heater()

    # The heat-up limit
    def _heating_up(self, eventtime, skip=None):
        count = 0
        for k in range(TOOLS):
            if k == skip:
                continue
            temp, target = self._heater(k).get_temp(eventtime)
            if target > 0. and temp < target - self.heat_margin:
                count += 1
        return count

    def _queued(self, n):
        return any(q[0] == n for q in self.heat_queue)

    def _set_target(self, gcmd, n, temp):
        """Tool n's target to temp now, or queued when that would make
        more than max_heating hotends heat up at once"""
        if [n, temp] in self.heat_queue:
            return      # asked again: keeps its place
        self.heat_queue = [q for q in self.heat_queue if q[0] != n]
        heater = self._heater(n)
        now = self.reactor.monotonic()
        cur_temp, cur_target = heater.get_temp(now)
        rises = temp > 0. and temp > cur_target and (
            cur_temp < temp - self.heat_margin)
        if (rises and self.max_heating
                and self._heating_up(now, skip=n) >= self.max_heating):
            self.heat_queue.append([n, temp])
            if self.heat_timer is not None:
                self.reactor.update_timer(self.heat_timer, now + 1.)
            gcmd.respond_info(
                "T%d to %.0f C once fewer than %d hotends are heating up"
                " (the 24 V supply)" % (n, temp, self.max_heating))
            return
        self.printer.lookup_object('heaters').set_temperature(
            heater, temp, False)

    def _heat_next(self, eventtime):
        while self.heat_queue and (
                self._heating_up(eventtime) < self.max_heating):
            n, temp = self.heat_queue.pop(0)
            try:
                self.printer.lookup_object('heaters').set_temperature(
                    self._heater(n), temp, False)
            except Exception:
                # A shutdown: nothing more to heat
                self.heat_queue = []
                return self.reactor.NEVER
        if not self.heat_queue:
            return self.reactor.NEVER
        return eventtime + 1.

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

    cmd_KILN_TOOL_TEMP_help = ("Set a hotend's target and keep it as its"
                               " tool's temperature: [T=|HEATER=] S="
                               " [WAIT=1]")

    def cmd_KILN_TOOL_TEMP(self, gcmd):
        if gcmd.get_int('RESET', 0):
            self.tool_temps = [0.] * TOOLS
            self.idle_temps = [0.] * TOOLS
            self.heat_queue = []
            return
        temp = gcmd.get_float('S', 0., minval=0.)
        n = self._tool_of(gcmd)
        if gcmd.get_int('STORE', 0):
            if n is None:
                raise gcmd.error("KILN_TOOL_TEMP STORE=1: T= missing")
            self.tool_temps[n] = temp
            return
        pheaters = self.printer.lookup_object('heaters')
        if gcmd.get_int('IDLE', 0):
            if n is None:
                raise gcmd.error("KILN_TOOL_TEMP IDLE=1: T= missing")
            self.idle_temps[n] = temp
            self._set_target(gcmd, n, temp)
            return
        if n is None:
            if temp > 0.:
                raise gcmd.error("KILN_TOOL_TEMP: no tool on the carriage"
                                 " and none named (T=): nothing heated")
            # M104 S0 with the carriage empty: every hotend off
            self.heat_queue = []
            for k in range(TOOLS):
                pheaters.set_temperature(self._heater(k), 0., False)
            return
        if temp > 0.:
            self.tool_temps[n] = temp
        self._set_target(gcmd, n, temp)
        if gcmd.get_int('WAIT', 0) and temp > 0.:
            self._wait_queue(gcmd, n)
            self._wait(gcmd, self._heater(n))

    def _wait_queue(self, gcmd, n):
        """Until tool n's heat-up has left the queue; a cancel ends it"""
        if self._batch():
            return
        while self._queued(n) and not self.printer.is_shutdown():
            self._check_cancel(gcmd)
            self.reactor.pause(self.reactor.monotonic() + 1.)

    def _wait(self, gcmd, heater, minimum=None, maximum=None):
        """As M109 (no minimum/maximum) or TEMPERATURE_WAIT; a cancel ends
        it"""
        if self._batch():
            return

        def check():
            self._check_cancel(gcmd)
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
        self._wait(gcmd, heater,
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
                'max_heating': self.max_heating,
                'heat_queue': [list(q) for q in self.heat_queue]}


def load_config(config):
    return Creator5Print(config)
