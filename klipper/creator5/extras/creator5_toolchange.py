# Creator 5 tool change (docs/creator5/klipper.md, "Tool change"). DRAFT:
# run on a bench (all four tools, cold, X/Y homed), not yet in a print.
#
# The Creator 5 has four tools in four docks and one carriage with a small
# grip motor (docs/creator5/stock-klipper.md "The tool changer"). This
# module:
#
# - publishes what the dock and grip switches say, as `toolchanger` and
#   `tool T0`..`tool T3` objects shaped like klipper-toolchanger's (the
#   fields HelixScreen, Mainsail and Fluidd read: an interface fact, logged
#   in docs/borrowed.md), plus its own `creator5_toolchange` object;
# - provides SELECT_TOOL T=<n> and UNSELECT_TOOL (the T0-T3 macros in
#   toolchanger.cfg call SELECT_TOOL), and TOOLCHANGE_INFO (read only);
# - provides TOOLS_PID_CALIBRATE [TARGET=220] [TOOLS=0,1,2,3]: per tool,
#   pick it up, check it is on the carriage, PID_CALIBRATE it, heater off,
#   put it back hot; heaters off on any failure. Refused with dry_run
#   (it tunes each hotend on the carriage, so it needs real changes), in a
#   print, or
#   with TARGET above max_temp - 10. SAVE_CONFIG keeps the values.
# - provides TOOL_RECOVER: a tool left on the carriage with Z unhomed (a
#   restart; Z can't home with a tool on): the bed down (from the Z saved
#   at the last clean stop, else recover_lift blind: down is the safe way,
#   the nozzle moves away from the plate; always recover_min_lift at least
#   with Z unhomed), X/Y homed without safe_z_home's
#   hop, the tool put back, Z homed on the pin at safe_z_home's spot. It
#   runs with tool changes off or a dry run (recover: True, the default:
#   creator5.cfg loads this module on every Creator 5 for it). The saved Z:
#   last_z_file (default creator5_last_z.json next to the printer's
#   config): the bed's Z while homed, noted once a second, written at a
#   stop, read and removed at the next start.
# - answers Kiln's tool changer interface on `toolchanger` (mounted(),
#   explain()): which tool kiln_tools' KILN_TOOL_TEMP and
#   KILN_REQUIRE_TOOL mean (klipper/common/extras/kiln_tools.py);
# - provides TOOL_RECOVER_PROMPT [CLOSE=1]: with a tool on the carriage and
#   Z unhomed, outside a print, a dialog on the screen (Klipper's
#   action:prompt) that offers TOOL_RECOVER; the carriage moves only when
#   someone presses its button. Shown once the switches have reported
#   after a start, and by the G28 guard (probe-common.cfg) when it refuses.
#
#   [creator5_toolchange]
#   #enable: False        # no change runs at all until True
#   #dry_run: True        # log the planned moves instead of making them
#   #recover: True        # TOOL_RECOVER, also with changes off or dry run
#   #dock_x: x0, x1, x2, x3  # carriage X at each tool in its dock (mm)
#   #dock_y: y0, y1, y2, y3  # carriage Y at each dock (mm)
#   #unit_macro: _KILN_UNIT  # where unset: unit.cfg's imported docks
#   #approach_x: 250      # X in front of the docks, free travel
#   #z_hop: 0             # lift before travelling (mm), capped below Z max
#   #travel_speed: 100    # mm/s
#   #dock_speed: 20       # mm/s, into and out of a dock
#   #homed_axes: xyz      # axes that must be homed
#   (sensor, heater and grip motor names and the grip values: below)
#
# Every SELECT_TOOL and UNSELECT_TOOL refuses, before anything moves,
# unless: enable is True; the axes in homed_axes are homed; the dock and
# grip switches agree; the tool to pick is in its dock; the dock positions
# are set; the grip motor and its current reference exist
# (toolchanger.cfg). Hotends may be hot, docked or on the carriage; a change
# that fails once it has started turns every heater off.
# dry_run (the default) then logs the planned steps (console and
# klippy.log, and creator5_toolchange.last_plan) instead of running them.
# The tests never run a real change: tools/test_creator5_toolchange.py.
#
# The docks are per printer: stock calibrates them and keeps them in its
# extruder.json (x_check_pos..x_check_pos3, y_check_pos..y_check_pos3);
# ad5x-unit-cfg imports them into unit.cfg as the dock_x_t<n> and
# dock_y_t<n> variables of [gcode_macro _KILN_UNIT] (unit_macro), which
# this module reads where dock_x and dock_y aren't set here. Neither set: a
# change refuses (dock positions not set). The docks sit side by side along
# Y at the far end of X (about X 297, Y 56/105/155/205 on the first unit
# measured); the carriage comes and goes along X from approach_x, as stock
# does (docs/creator5/stock-klipper.md "Tool docks"). The grip motor's
# values are stock's (printer.motor.cfg, docs/creator5/stock-klipper.md):
# grip at current reference 0.25 with a 0.07 mm move at 0.25 mm/s (accel
# 1.5); release at 0.35 with a -0.1 mm move at 0.5 mm/s (accel 1.5) that
# stops on the endstop at the open end, then 0.05 (stock: after 1 s; ours
# after rest_delay, 0.2 s: the endstop has already said open, and the
# switch check after going out catches a tool still held). The order of
# the moves and what the switches say along the way are stock's, observed:
# pick up = X to approach_x, Y to the dock, in along X to the dock, grip
# (dock and grip switch both closed; the grip switch closes on arrival, before
# the grip moves), out along X to approach_x (the dock
# switch opens); put back = the same way in (the dock switch closes),
# release, out (the grip switch opens). Opening the grip before going in
# to pick up is our own, unobserved (the switches don't show it).
#
# The G-code offset follows the tool: every change ends with
# SET_GCODE_OFFSET (MOVE=0) to the tool's X/Y from tool alignment and its
# nozzle's height as Z (creator5_nozzle_floor.tool_offset), or to 0 with
# no tool or no measured height (the floor then refuses a first layer).
#
# Filament motion sensors (motion_sensors, one per tool): each counts its
# tool's filament against the one extruder motor, which turns for whichever
# tool is on the carriage. So only that tool's sensor is enabled: a pick-up
# ends by enabling it, a put-back starts by disabling it, and at start the
# sensors follow the carriage once its switches have reported. A docked
# tool's sensor would otherwise see the motor turn with no filament moving
# and report a runout. The filament switches (filament_t<n>) watch each
# tool's own filament, docked or not, and stay as they are.
#
# Our own code; no klipper-toolchanger, Reforge, OpenCreator or Flashforge
# code.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import json
import logging
import os

TOOLS = 4
STATE_NAME = "creator5_toolchange"
# What a tool's two switches say (dock: tool in its dock; grip: tool seated
# against the carriage, which closes before the grip motor moves)
DOCKED, CARRIAGE, AWAY, CONFLICT = "docked", "carriage", "away", "conflict"
# Both switches closed: normal only with the carriage at that tool's dock
# (gripped, not yet out; or back in, not yet released). A check step's
# name for it.
IN_DOCK = "in dock, gripped"


class ToolView:
    """`tool T<n>`: one tool, klipper-toolchanger's field names."""
    def __init__(self, owner, number):
        self.owner, self.number = owner, number
        self.name = "T%d" % (number,)

    def get_status(self, eventtime):
        state = self.owner.tool_state(self.number)
        mounted = state == CARRIAGE
        return {'name': self.name, 'tool_number': self.number,
                'extruder': self.owner.extruders[self.number],
                'fan': self.owner.fans[self.number],
                'active': mounted, 'mounted': mounted,
                'detect_state': 'present' if mounted else 'absent',
                'dock_state': state}


class ToolchangerView:
    """`toolchanger`: the changer as klipper-toolchanger names it, plus
    Kiln's tool changer interface (mounted(), explain(): kiln_tools)."""
    def __init__(self, owner):
        self.owner = owner

    def mounted(self):
        return self.owner.mounted()

    def explain(self):
        return self.owner.explain()

    def get_status(self, eventtime):
        o = self.owner
        return {'status': o.status, 'tool_number': o.tool_number(),
                'tool_numbers': list(range(TOOLS)),
                'tool_names': ["T%d" % (n,) for n in range(TOOLS)]}


class Creator5Toolchange:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.enable = config.getboolean('enable', False)
        self.dry_run = config.getboolean('dry_run', True)
        self.recover = config.getboolean('recover', True)
        self.dock_x = self._floats(config, 'dock_x', TOOLS)
        self.dock_y = self._floats(config, 'dock_y', TOOLS)
        if (self.dock_x is None) != (self.dock_y is None):
            raise config.error("creator5_toolchange: dock_x and dock_y go"
                               " together")
        self.unit_macro = config.get('unit_macro', '_KILN_UNIT')
        self.approach_x = config.getfloat('approach_x', 250., minval=0.,
                                          maxval=300.)
        self.z_hop = config.getfloat('z_hop', 0., minval=0., maxval=20.)
        # mm: with Z homed, the bed goes down at least to this (the pin's
        # frame) before any X/Y travel, never up
        self.travel_z = config.getfloat('travel_z', 10., minval=0.)
        self.travel_speed = config.getfloat('travel_speed', 100., above=0.,
                                            maxval=600.)
        self.dock_speed = config.getfloat('dock_speed', 20., above=0.,
                                          maxval=100.)
        self.return_speed = config.getfloat('return_z_speed', 10., above=0.)
        self.homed_axes = config.get('homed_axes', 'xyz').lower()
        if not self.homed_axes or set(self.homed_axes) - set('xyz'):
            raise config.error("creator5_toolchange: homed_axes: x, y and z"
                               " only")
        self.check_delay = config.getfloat('check_delay', 0.2, minval=0.,
                                           maxval=5.)
        # s the switches may take after check_delay to read as expected
        self.check_timeout = config.getfloat('check_timeout', 1., minval=0.,
                                             maxval=5.)
        # Names of the config's own objects
        self.dock_buttons = self._names(config, 'dock_buttons',
                                        "dock_t0, dock_t1, dock_t2, dock_t3")
        self.grip_buttons = self._names(config, 'grip_buttons',
                                        "grip_t0, grip_t1, grip_t2, grip_t3")
        self.extruders = self._names(
            config, 'extruders', "extruder, extruder1, extruder2, extruder3")
        self.fans = self._names(config, 'fans', "fan, fan, fan, fan")
        self.extruder_motor = config.get('extruder_motor', 'extruder')
        self.motion_sensors = self._names(
            config, 'motion_sensors',
            "motion_t0, motion_t1, motion_t2, motion_t3")
        self.sensor_delay = config.getfloat('sensor_delay', 3., minval=0.,
                                            maxval=30.)
        self.grip_stepper = config.get('grip_stepper', 'gear_stepper')
        self.grip_vref_pin = config.get('grip_vref_pin', 'grip_motor_vref')
        # Grip motor, stock's printer.motor.cfg values (header)
        self.grip_vref = config.getfloat('grip_vref', 0.25, minval=0.,
                                         maxval=0.5)
        self.release_vref = config.getfloat('release_vref', 0.35, minval=0.,
                                            maxval=0.5)
        self.rest_vref = config.getfloat('rest_vref', 0.05, minval=0.,
                                         maxval=0.5)
        self.grip_move = config.getfloat('grip_move', 0.07, above=0.,
                                         maxval=0.2)
        self.grip_speed = config.getfloat('grip_speed', 0.25, above=0.)
        self.grip_accel = config.getfloat('grip_accel', 1.5, above=0.)
        self.release_move = config.getfloat('release_move', 0.1, above=0.,
                                            maxval=0.2)
        self.release_speed = config.getfloat('release_speed', 0.5, above=0.)
        self.release_accel = config.getfloat('release_accel', 1.5, above=0.)
        self.rest_delay = config.getfloat('rest_delay', .2, minval=0.,
                                          maxval=10.)
        self.buttons = None
        self.status = 'ready'
        self.phase = ''
        self.target_tool = -1
        self.last_error = ''
        self.last_plan = []
        self.printer.add_object('toolchanger', ToolchangerView(self))
        for n in range(TOOLS):
            self.printer.add_object('tool T%d' % (n,), ToolView(self, n))
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        # TOOL_RECOVER: the bed's Z at the last clean stop, kept in a file
        # from one Klipper start to the next
        self.recover_lift = config.getfloat('recover_lift', 10., above=0.,
                                            maxval=30.)
        self.recover_min_lift = config.getfloat('recover_min_lift', 2.,
                                                above=0.)
        self.recover_margin = config.getfloat('recover_margin', 1.,
                                              minval=0., maxval=10.)
        self.last_z_file = config.get('last_z_file', None)
        self.saved_z = None
        # The bed's Z while homed, noted once a second (in memory): the
        # value written at a stop, since RESTART turns the motors off (Z
        # unhomed) before Klipper stops
        self.homed_z = None
        self.z_timer = None
        # The screen's TOOL_RECOVER dialog: shown by this module
        self.prompt_shown = False
        for event, handler in (("klippy:ready", self._handle_ready),
                               ("klippy:disconnect", self._save_z),
                               ("klippy:shutdown", self._save_z)):
            self.printer.register_event_handler(event, handler)
        self.pid_results = {}
        for cmd in ("SELECT_TOOL", "UNSELECT_TOOL", "TOOLCHANGE_INFO",
                    "TOOLS_PID_CALIBRATE", "TOOL_RECOVER",
                    "TOOL_RECOVER_PROMPT"):
            self.gcode.register_command(cmd, getattr(self, "cmd_" + cmd),
                                        desc=getattr(self, "cmd_%s_help"
                                                     % (cmd,)))

    @staticmethod
    def _names(config, option, default):
        names = [n.strip() for n in config.get(option, default).split(',')]
        if len(names) != TOOLS or not all(names):
            raise config.error("creator5_toolchange: %s needs %d names"
                               % (option, TOOLS))
        return names

    @staticmethod
    def _floats(config, option, count):
        text = config.get(option, None)
        if text is None:
            return None
        try:
            values = [float(v) for v in text.split(',')]
        except ValueError:
            raise config.error("creator5_toolchange: %s: numbers" % (option,))
        if len(values) != count:
            raise config.error("creator5_toolchange: %s needs %d values"
                               % (option, count))
        return values

    def _handle_connect(self):
        self.buttons = []
        for name in self.dock_buttons + self.grip_buttons:
            obj = self.printer.lookup_object('gcode_button ' + name, None)
            if obj is None:
                raise self.printer.config_error(
                    "creator5_toolchange: no [gcode_button %s]" % (name,))
            self.buttons.append(obj)
        for name in self.extruders:
            if self.printer.lookup_object(name, None) is None:
                raise self.printer.config_error(
                    "creator5_toolchange: no [%s]" % (name,))
        for name in self.motion_sensors:
            if self._motion_sensor(name) is None:
                raise self.printer.config_error(
                    "creator5_toolchange: no [filament_motion_sensor %s]"
                    % (name,))

    def _motion_sensor(self, name):
        return self.printer.lookup_object('filament_motion_sensor ' + name,
                                          None)

    def _sensor_step(self, n, enable):
        return ('gcode', "SET_FILAMENT_SENSOR SENSOR=%s ENABLE=%d"
                % (self.motion_sensors[n], 1 if enable else 0))

    def follow_carriage(self, eventtime=None):
        """Each motion sensor on only while its tool is on the carriage
        (none when the switches disagree)"""
        tool = self.tool_number()
        for n, name in enumerate(self.motion_sensors):
            sensor = self._motion_sensor(name)
            if sensor is not None:
                sensor.runout_helper.sensor_enabled = (n == tool)
        return self.reactor.NEVER

    # What the switches say
    def _pressed(self, index):
        st = self.buttons[index].get_status(self.reactor.monotonic())
        return st.get('state') == 'PRESSED'

    def tool_state(self, number):
        if self.buttons is None:
            return AWAY
        dock = self._pressed(number)
        grip = self._pressed(TOOLS + number)
        if dock and grip:
            return CONFLICT
        if grip:
            return CARRIAGE
        return DOCKED if dock else AWAY

    def tool_number(self):
        """0-3 on the carriage, -1 nothing, -2 the switches disagree (a
        tool both docked and gripped, or two tools on the carriage)."""
        if self.buttons is None:
            return -1
        states = [self.tool_state(n) for n in range(TOOLS)]
        if CONFLICT in states:
            return -2
        mounted = [n for n, s in enumerate(states) if s == CARRIAGE]
        if len(mounted) > 1:
            return -2
        return mounted[0] if mounted else -1

    def mounted(self):
        """Kiln's tool changer interface (kiln_tools): 0-3 that tool on the
        carriage and the other three docked; -1 the carriage empty, all
        four docked; -2 anything else (a tool away or both its switches
        pressed, two on the carriage, before the switches have reported)"""
        if self.buttons is None:
            return -2
        states = [self.tool_state(n) for n in range(TOOLS)]
        on = [n for n, st in enumerate(states) if st == CARRIAGE]
        docked = states.count(DOCKED)
        if not on and docked == TOOLS:
            return -1
        if len(on) == 1 and docked == TOOLS - 1:
            return on[0]
        return -2

    def explain(self):
        """What each tool's switches say, for an error"""
        words = {DOCKED: "docked", CARRIAGE: "on the carriage",
                 AWAY: "away", CONFLICT: "both switches"}
        return ", ".join("T%d %s" % (n, words[self.tool_state(n)])
                         for n in range(TOOLS))

    def get_status(self, eventtime):
        return {'enabled': self.enable, 'dry_run': self.dry_run,
                'status': self.status, 'phase': self.phase,
                'tool_number': self.tool_number(),
                'target_tool': self.target_tool,
                'docks': [self.tool_state(n) for n in range(TOOLS)],
                'last_error': self.last_error,
                'last_plan': list(self.last_plan),
                'pid_results': dict(self.pid_results)}

    # Gates: every one before anything moves
    def _gate(self, axes=None, recovering=False):
        """None when a change may run, else why not. `axes`: the axes that
        must be homed (homed_axes when None). `recovering`: TOOL_RECOVER's
        park, which runs with changes off (recover: True)."""
        if recovering:
            if not self.recover:
                return ("tool recovery is off ([creator5_toolchange]"
                        " recover: False)")
        elif not self.enable:
            return ("tool change is off ([creator5_toolchange] enable:"
                    " False)")
        if self.printer.lookup_object('creator5_nozzle_floor', None) is None:
            return ("no [creator5_nozzle_floor] (creator5.cfg has it): a"
                    " tool's Z floor can't be kept")
        now = self.reactor.monotonic()
        toolhead = self.printer.lookup_object('toolhead')
        homed = toolhead.get_status(now).get('homed_axes', '')
        if axes is None:
            axes = self.homed_axes
        missing = [a for a in axes if a not in homed]
        if missing:
            return "home the printer first (%s not homed)" % (
                "".join(missing),)
        if self.tool_number() == -2:
            return ("the dock and grip switches disagree (%s)"
                    % (", ".join("T%d %s" % (n, s) for n, s in enumerate(
                        [self.tool_state(n) for n in range(TOOLS)])),))
        docks = self.docks()
        if docks is None:
            return ("dock positions not set (dock_x and dock_y here, or"
                    " dock_x_t0..dock_y_t3 in [gcode_macro %s] from"
                    " ad5x-unit-cfg)" % (self.unit_macro,))
        if self.approach_x > min(docks[0]) - 10.:
            return ("approach_x %.1f is not at least 10 mm in front of the"
                    " docks (X %.1f)" % (self.approach_x, min(docks[0])))
        for name in ('manual_stepper ' + self.grip_stepper,
                     'output_pin ' + self.grip_vref_pin):
            if self.printer.lookup_object(name, None) is None:
                return "no [%s] (creator5.cfg has it)" % (name,)
        return None

    def docks(self):
        """([x0..x3], [y0..y3]): this section's, else the unit macro's
        imported ones; None when neither has all four."""
        if self.dock_x is not None:
            return self.dock_x, self.dock_y
        macro = self.printer.lookup_object('gcode_macro ' + self.unit_macro,
                                           None)
        if macro is None:
            return None
        var = macro.get_status(self.reactor.monotonic())
        try:
            xs = [float(var['dock_x_t%d' % (n,)]) for n in range(TOOLS)]
            ys = [float(var['dock_y_t%d' % (n,)]) for n in range(TOOLS)]
        except (KeyError, TypeError, ValueError):
            return None
        return xs, ys

    # The plan: a list of steps, the same for a dry run and a real one
    def _pin(self, value):
        return ('gcode', "SET_PIN PIN=%s VALUE=%.2f"
                % (self.grip_vref_pin, value))

    def _release_steps(self):
        return [self._pin(self.release_vref),
                ('gcode', "MANUAL_STEPPER STEPPER=%s ENABLE=1 SET_POSITION=0"
                 " MOVE=%.3f SPEED=%.3f ACCEL=%.3f STOP_ON_ENDSTOP=home"
                 % (self.grip_stepper, -self.release_move,
                    self.release_speed, self.release_accel)),
                ('gcode', "G4 P%d" % (round(self.rest_delay * 1000.),)),
                self._pin(self.rest_vref)]

    def _grip_steps(self):
        return [self._pin(self.grip_vref),
                ('gcode', "MANUAL_STEPPER STEPPER=%s ENABLE=1 SET_POSITION=0"
                 " MOVE=%.3f SPEED=%.3f ACCEL=%.3f"
                 % (self.grip_stepper, self.grip_move, self.grip_speed,
                    self.grip_accel))]

    def _to_dock(self, docks, n, lane=False):
        """In front of dock n: X first (out of the docks' way), then Y,
        then in along X. lane: the head is at X <= approach_x already, so
        one move (a diagonal, never past approach_x) reaches the lane"""
        ax, x, y = self.approach_x, docks[0][n], docks[1][n]
        steps = [] if lane else [('move', ax, None, None, self.travel_speed)]
        return steps + [('move', ax, y, None, self.travel_speed),
                        ('move', x, y, None, self.dock_speed)]

    def _out(self, docks, n):
        return ('move', self.approach_x, docks[1][n], None, self.dock_speed)

    def _drop_steps(self, docks, n, lane=False):
        return ([('phase', 'dropping', n), self._sensor_step(n, False)]
                + self._to_dock(docks, n, lane)
                + [('check', n, IN_DOCK)]
                + self._release_steps()
                + [self._out(docks, n), ('check', n, DOCKED)])

    def _pick_steps(self, docks, n, released=False, lane=False):
        """released: the same plan's drop just opened the grip (its
        release stops on the open endstop), so it isn't opened again"""
        motor = self.extruder_motor
        to_dock = self._to_dock(docks, n, lane)
        return ([('phase', 'picking', n)] + to_dock[:-1]
                + ([] if released else self._release_steps())
                + to_dock[-1:]
                + self._grip_steps()
                + [('check', n, IN_DOCK), self._out(docks, n),
                   ('check', n, CARRIAGE),
                   ('gcode', "ACTIVATE_EXTRUDER EXTRUDER=%s"
                    % (self.extruders[n],)),
                   ('gcode', "SYNC_EXTRUDER_MOTION EXTRUDER=%s MOTION_QUEUE=%s"
                    % (motor, self.extruders[n])),
                   self._sensor_step(n, True), ('sensor_reset', n)])

    def plan(self, current, target, back=True):
        """Steps from `current` (-1: none) to `target` (-1: none).
        back: return to where the head was (False: stay in the docks'
        lane, at approach_x, for a caller whose next move takes its own
        safe way)."""
        toolhead = self.printer.lookup_object('toolhead')
        now = self.reactor.monotonic()
        status = toolhead.get_status(now)
        pos = toolhead.get_position()
        docks = self.docks()
        z_homed = 'z' in status.get('homed_axes', '')
        # The tool picked up must not end below its floor (its nozzle's
        # drop below the probe pin): the bed goes down to it first, and
        # stays there
        floor_obj = self.printer.lookup_object('creator5_nozzle_floor', None)
        ret_z = pos[2]
        if z_homed and target >= 0 and floor_obj is not None:
            ret_z = max(ret_z, floor_obj.floor_for(target))
        steps = [('gcode', "SAVE_GCODE_STATE NAME=%s" % (STATE_NAME,))]
        if z_homed:
            # Down to travel_z before any X/Y travel (never up), so the
            # nozzle doesn't cross the plate or a part at print height
            z = max(ret_z, min(self.travel_z,
                               status['axis_maximum'][2] - 0.001))
            if self.z_hop > 0.:
                # As the IFS swap's lift on the AD5X: at most to just below
                # the top of Z
                zmax = status['axis_maximum'][2]
                z = max(z, min(pos[2] + self.z_hop, zmax - 0.001))
            if z > pos[2]:
                steps.append(('move', None, None, z, self.dock_speed))
        if current >= 0:
            steps += self._drop_steps(docks, current,
                                      pos[0] <= self.approach_x)
        if target >= 0:
            steps += self._pick_steps(docks, target, released=current >= 0,
                                      lane=current >= 0
                                      or pos[0] <= self.approach_x)
        # Back as the IFS swap returns on the AD5X: Y, then X, then Z (and
        # the G-code state) with the restore. Z stays where it is when it
        # isn't homed, and at the new tool's floor when that is lower
        steps.append(('phase', '', -1))
        if not back:
            steps.append(('gcode', "RESTORE_GCODE_STATE NAME=%s MOVE=0"
                          % (STATE_NAME,)))
            return steps + [self._offset_step(floor_obj, target)]
        # Never back past approach_x (in front of the docks: a jog, a
        # failed change): there, the return stops at approach_x
        back_x = min(pos[0], self.approach_x)
        steps += [('move', None, pos[1], None, self.travel_speed),
                  ('move', back_x, None, None, self.travel_speed)]
        if z_homed and ret_z == pos[2] and back_x == pos[0]:
            steps.append(('gcode', "RESTORE_GCODE_STATE NAME=%s MOVE=1"
                          " MOVE_SPEED=%.3f" % (STATE_NAME,
                                                self.return_speed)))
        else:
            if z_homed:
                steps.append(('move', None, None, ret_z, self.return_speed))
            steps.append(('gcode', "RESTORE_GCODE_STATE NAME=%s MOVE=0"
                          % (STATE_NAME,)))
        # The tool's G-code offset, after the restore (which brings back
        # the old one): X/Y from tool alignment, Z its nozzle's height
        # (creator5_nozzle_floor.tool_offset). None without a measured
        # height: 0, so a print's first layer is refused by the floor
        # instead of printed at a guessed height. MOVE=0: nothing moves,
        # the next move goes where the G-code means.
        steps.append(self._offset_step(floor_obj, target))
        return steps

    @staticmethod
    def _offset_step(floor_obj, target):
        off = None
        if target >= 0 and floor_obj is not None:
            off = floor_obj.tool_offset(target)
        return ('gcode', "SET_GCODE_OFFSET X=%.4f Y=%.4f Z=%.4f MOVE=0"
                % (off or (0., 0., 0.)))

    @staticmethod
    def describe(step):
        kind = step[0]
        if kind == 'gcode':
            return step[1]
        if kind == 'move':
            axes = " ".join("%s=%.3f" % (a, v)
                            for a, v in zip("XYZ", step[1:4]) if v is not None)
            return "MOVE %s SPEED=%.1f" % (axes, step[4])
        if kind == 'check':
            return "CHECK T%d %s" % (step[1], step[2])
        if kind == 'sensor_reset':
            return "RESET SENSOR T%d" % (step[1],)
        return "PHASE %s" % (step[1] or "done",)

    # Running a plan
    def _reset_sensor(self, n):
        """The picked-up tool's motion sensor starts fresh: filament
        present, its runout distance counted from here (enabling it alone
        keeps a stale runout from when it was off, and a runout then is
        never seen)"""
        if n >= len(self.motion_sensors):
            return
        sensor = self._motion_sensor(self.motion_sensors[n])
        if sensor is None:
            return
        update = getattr(sensor, '_update_filament_runout_pos', None)
        if update is not None:
            update()
        sensor.runout_helper.filament_present = True

    def _check(self, number, want):
        """The switches must read `want` within check_timeout s (polled,
        after check_delay: a switch can bounce as the tool settles)"""
        toolhead = self.printer.lookup_object('toolhead')
        toolhead.wait_moves()
        now = self.reactor.monotonic()
        self.reactor.pause(now + self.check_delay)
        end = now + self.check_delay + self.check_timeout
        while True:
            got = self.tool_state(number)
            if got == CONFLICT:
                got = IN_DOCK
            if got == want:
                return
            now = self.reactor.monotonic()
            if now >= end:
                break
            self.reactor.pause(min(now + .05, end))
        if got != want:
            raise self.gcode.error("T%d is %s, expected %s"
                                   % (number, got, want))

    def _run(self, steps):
        toolhead = self.printer.lookup_object('toolhead')
        gcode_move = self.printer.lookup_object('gcode_move')
        for step in steps:
            kind = step[0]
            if kind == 'phase':
                self.phase = step[1]
            elif kind == 'move':
                toolhead.manual_move(list(step[1:4]), step[4])
                gcode_move.reset_last_position()
            elif kind == 'check':
                self._check(step[1], step[2])
            elif kind == 'sensor_reset':
                self._reset_sensor(step[1])
            else:
                self.gcode.run_script_from_command(step[1])

    def _change(self, gcmd, what, target, recovering=False, back=True):
        """recovering: TOOL_RECOVER's park (target -1), which runs for real
        with changes off or a dry run"""
        self.last_error = ''
        # The tool already on the carriage: nothing moves, so no gate (a
        # print's own T<n> line comes with its hotend heated, which the
        # gate refuses for a change)
        if target >= 0 and self.tool_number() == target:
            gcmd.respond_info("%s: T%d already mounted" % (what, target))
            return
        # Putting a tool back needs X and Y only (the recovery after a
        # restart: Z can't home with a tool on the carriage); picking one
        # up needs homed_axes
        axes = self.homed_axes
        if target < 0:
            axes = "".join(a for a in self.homed_axes if a in 'xy')
        why = self._gate(axes, recovering=recovering)
        current = self.tool_number()
        if why is None and target >= 0 and current != target:
            if self.tool_state(target) != DOCKED:
                why = "T%d is not in its dock (%s)" % (
                    target, self.tool_state(target))
        if why is not None:
            self.last_error = "%s refused: %s" % (what, why)
            raise gcmd.error(self.last_error)
        if current == target:
            gcmd.respond_info("%s: %s" % (what, "T%d already mounted"
                                          % (target,) if target >= 0
                                          else "no tool mounted"))
            return
        steps = self.plan(current, target, back=back)
        self.last_plan = [self.describe(s) for s in steps]
        self.target_tool = target
        if self.dry_run and not recovering:
            text = "\n".join(self.last_plan)
            logging.info("creator5_toolchange: %s dry run:\n%s", what, text)
            gcmd.respond_info("%s (dry run, nothing moved):\n%s"
                              % (what, text))
            return
        logging.info("creator5_toolchange: %s from %d to %d", what, current,
                     target)
        self.status = 'changing'
        try:
            self._run(steps)
        except Exception as e:
            self.status, self.phase = 'error', ''
            self.last_error = "%s failed: %s" % (what, e)
            logging.exception("creator5_toolchange: %s", self.last_error)
            # Put back the G-code modes, without a move (as the IFS swap's
            # abort on the AD5X): nothing else moves after a failure
            try:
                self.printer.lookup_object('gcode_move').reset_last_position()
                self.gcode.run_script_from_command(
                    "RESTORE_GCODE_STATE NAME=%s MOVE=0" % (STATE_NAME,))
            except Exception:
                logging.exception("creator5_toolchange: restore failed")
            # Every heater off: a tool may be hot, docked, on the carriage
            # or in between (in a print, virtual_sdcard's on_error_gcode
            # does the same)
            try:
                self.gcode.run_script_from_command("TURN_OFF_HEATERS")
            except Exception:
                logging.exception("creator5_toolchange: heaters off failed")
            raise gcmd.error(self.last_error)
        self.status, self.phase = 'ready', ''

    @staticmethod
    def _tool_param(gcmd):
        raw = gcmd.get('T', None)
        if raw is None:
            raw = gcmd.get('TOOL', None)
        if raw is None:
            raise gcmd.error("SELECT_TOOL: T=<0-3> missing")
        text = raw.strip().strip('"').strip()
        if text.lower().startswith('tool '):
            text = text[5:].strip()
        if text[:1] in ('T', 't'):
            text = text[1:]
        try:
            n = int(text)
        except ValueError:
            raise gcmd.error("SELECT_TOOL: no tool %r" % (raw,))
        if not 0 <= n < TOOLS:
            raise gcmd.error("SELECT_TOOL: no tool %r (0-%d)"
                             % (raw, TOOLS - 1))
        return n

    cmd_SELECT_TOOL_help = ("Change to tool T=<0-3> (refused unless"
                            " [creator5_toolchange] enable: True)")

    def cmd_SELECT_TOOL(self, gcmd):
        target = self._tool_param(gcmd)
        self._change(gcmd, "SELECT_TOOL T=%d" % (target,), target,
                     back=bool(gcmd.get_int('RETURN', 1)))

    cmd_UNSELECT_TOOL_help = ("Put the mounted tool back in its dock"
                              " (refused unless [creator5_toolchange]"
                              " enable: True)")

    def cmd_UNSELECT_TOOL(self, gcmd):
        self._change(gcmd, "UNSELECT_TOOL", -1,
                     back=bool(gcmd.get_int('RETURN', 1)))

    cmd_TOOLCHANGE_INFO_help = "Show the tool changer's switches and gates"

    def cmd_TOOLCHANGE_INFO(self, gcmd):
        why = self._gate()
        lines = ["tool on the carriage: %d" % (self.tool_number(),)]
        lines += ["T%d: %s" % (n, self.tool_state(n)) for n in range(TOOLS)]
        lines.append("enable: %s, dry_run: %s, status: %s"
                     % (self.enable, self.dry_run, self.status))
        lines.append("a change now: " + ("allowed" if why is None
                                         else "refused: " + why))
        if self.last_error:
            lines.append("last error: " + self.last_error)
        gcmd.respond_info("\n".join(lines))


    # PID calibration of every hotend, each on the carriage
    cmd_TOOLS_PID_CALIBRATE_help = ("PID-tune each hotend on the carriage:"
                                    " TARGET=<C> (220) TOOLS=0,1,2,3")

    def _pid_tools(self, gcmd):
        text = gcmd.get('TOOLS', "0,1,2,3")
        try:
            tools = [int(t) for t in str(text).replace(' ', '').split(',')
                     if t != '']
        except ValueError:
            raise gcmd.error("TOOLS_PID_CALIBRATE: TOOLS=%r: tool numbers"
                             % (text,))
        if (not tools or len(set(tools)) != len(tools)
                or any(not 0 <= t < TOOLS for t in tools)):
            raise gcmd.error("TOOLS_PID_CALIBRATE: TOOLS=%r: each of 0-%d"
                             " at most once" % (text, TOOLS - 1))
        return tools

    def _pid_result(self, name):
        configfile = self.printer.lookup_object('configfile', None)
        if configfile is None:
            return None
        # PID_CALIBRATE sets pid_Kp, pid_Ki and pid_Kd (capital K)
        pending = {k.lower(): v for k, v in (configfile.get_status(
            self.reactor.monotonic()).get('save_config_pending_items', {})
            .get(name) or {}).items()}
        if 'pid_kp' not in pending:
            return None
        return {k: float(pending[k]) for k in ('pid_kp', 'pid_ki', 'pid_kd')}

    def cmd_TOOLS_PID_CALIBRATE(self, gcmd):
        what = "TOOLS_PID_CALIBRATE"
        target = gcmd.get_float('TARGET', 220.)
        tools = self._pid_tools(gcmd)
        # Each hotend is tuned on the carriage: real tool changes only
        if not self.enable or self.dry_run:
            raise gcmd.error("%s refused: needs [creator5_toolchange]"
                             " enable: True and dry_run: False (each hotend"
                             " is heated only on the carriage)" % (what,))
        stats = self.printer.lookup_object('print_stats', None)
        if stats is not None and stats.get_status(
                self.reactor.monotonic()).get('state') in ('printing',
                                                           'paused'):
            raise gcmd.error("%s refused: a print is running" % (what,))
        for n in tools:
            heater = self.printer.lookup_object(
                self.extruders[n]).get_heater()
            max_temp = getattr(heater, 'max_temp', None)
            if target < 100. or (max_temp is not None
                                 and target > max_temp - 10.):
                raise gcmd.error(
                    "%s refused: TARGET %.0f: 100 to %s C for %s" % (
                        what, target, "%.0f" % (max_temp - 10.,)
                        if max_temp is not None else "max_temp - 10",
                        self.extruders[n]))
        why = self._gate()
        if why is not None:
            raise gcmd.error("%s refused: %s" % (what, why))
        self.pid_results = {}
        try:
            for n in tools:
                name = self.extruders[n]
                self._change(gcmd, "SELECT_TOOL T=%d" % (n,), n)
                if self.tool_number() != n:
                    raise gcmd.error("T%d is not on the carriage (%d is)"
                                     % (n, self.tool_number()))
                self.phase = 'pid T%d' % (n,)
                gcmd.respond_info("%s: T%d (%s) to %.0f C"
                                  % (what, n, name, target))
                self.gcode.run_script_from_command(
                    "PID_CALIBRATE HEATER=%s TARGET=%.0f" % (name, target))
                self.gcode.run_script_from_command(
                    "SET_HEATER_TEMPERATURE HEATER=%s TARGET=0" % (name,))
                self.pid_results['T%d' % (n,)] = self._pid_result(name)
                self.phase = ''
                self._change(gcmd, "UNSELECT_TOOL", -1)
        except Exception:
            self.phase = ''
            try:
                self.gcode.run_script_from_command("TURN_OFF_HEATERS")
            except Exception:
                logging.exception("creator5_toolchange: heaters off failed")
            raise
        lines = ["%s done (SAVE_CONFIG keeps the values):" % (what,)]
        for n in tools:
            r = self.pid_results.get('T%d' % (n,))
            lines.append("T%d %s: %s" % (n, self.extruders[n], (
                "pid_Kp=%.3f pid_Ki=%.3f pid_Kd=%.3f" % (
                    r['pid_kp'], r['pid_ki'], r['pid_kd'])) if r
                else "no result"))
        gcmd.respond_info("\n".join(lines))


    # TOOL_RECOVER: a tool on the carriage with Z unhomed (a restart):
    # the bed down, X/Y homed, the tool put back, Z homed on the pin
    def _z_file(self):
        if self.last_z_file is not None:
            return self.last_z_file
        start_args = getattr(self.printer, 'get_start_args', dict)()
        cfg = start_args.get('config_file')
        if not cfg:
            return None
        return os.path.join(os.path.dirname(cfg), 'creator5_last_z.json')

    def _note_z(self, eventtime):
        # Kept when Z goes unhomed (RESTART turns the motors off before
        # Klipper stops): unhomed, the bed only goes down (safe_z_home's
        # hop) until Z homes again, so the kept value can only shorten
        # TOOL_RECOVER's first move against a blind one
        toolhead = self.printer.lookup_object('toolhead')
        if 'z' in toolhead.get_status(eventtime).get('homed_axes', ''):
            self.homed_z = toolhead.get_position()[2]
        return eventtime + 1.

    def _handle_ready(self):
        # The heater board reports its switches shortly after the start
        # (until then every one reads released): follow the carriage then
        self.reactor.register_timer(
            self.follow_carriage,
            self.reactor.monotonic() + self.sensor_delay)
        if self.z_timer is None:
            self.z_timer = self.reactor.register_timer(self._note_z,
                                                       self.reactor.NOW)
        # A tool left on the carriage: offer TOOL_RECOVER on the screen once
        # the switches have reported (as follow_carriage, a second later)
        self.reactor.register_timer(
            self._startup_prompt,
            self.reactor.monotonic() + self.sensor_delay + 1.)
        # Read once and remove: the file only stands for the stop just
        # before this start (a power cut writes none)
        path = self._z_file()
        self.saved_z = None
        if path is None:
            return
        try:
            with open(path) as f:
                z = float(json.load(f)['z'])
            self.saved_z = z
        except (OSError, ValueError, TypeError, KeyError):
            pass
        try:
            os.remove(path)
        except OSError:
            pass

    def _save_z(self):
        path = self._z_file()
        if path is None or self.homed_z is None:
            return
        try:
            with open(path, 'w') as f:
                json.dump({'z': self.homed_z}, f)
        except Exception:
            logging.exception("creator5_toolchange: saving Z failed")

    def recover_plan(self, zmax):
        """(z_from, z_to) for the bed's first move down, Z unhomed: from the
        saved Z when there is one (stopping recover_margin short of Z max,
        but always recover_min_lift at least: the saved Z may be stale,
        and the bed resting at the bottom only makes the motor skip),
        else recover_lift blind from wherever it is"""
        if self.saved_z is None:
            return 0., self.recover_lift
        z_to = min(self.saved_z + self.recover_lift,
                   zmax - self.recover_margin)
        return self.saved_z, max(z_to, self.saved_z + self.recover_min_lift)

    # The screen's dialog for TOOL_RECOVER (Klipper's action:prompt, which
    # HelixScreen, Mainsail and Fluidd show). Nothing moves until someone
    # presses "Put it back".
    def _prompt_line(self, text):
        self.gcode.respond_raw("// action:%s" % (text,))

    def _prompt_end(self):
        if self.prompt_shown:
            self.prompt_shown = False
            self._prompt_line("prompt_end")

    def recover_prompt_reason(self, eventtime):
        """None when the dialog applies (a tool on the carriage, Z
        unhomed, no print, recovery on), else why not"""
        if not self.recover:
            return "tool recovery is off (recover: False)"
        if self.tool_number() < 0:
            return "no tool on the carriage"
        toolhead = self.printer.lookup_object('toolhead')
        if 'z' in toolhead.get_status(eventtime).get('homed_axes', ''):
            return "Z is homed"
        stats = self.printer.lookup_object('print_stats', None)
        if stats is not None and stats.get_status(eventtime).get(
                'state') in ('printing', 'paused'):
            return "a print is running"
        return None

    def show_recover_prompt(self, eventtime=None):
        """The dialog, when it applies; True when shown"""
        if eventtime is None:
            eventtime = self.reactor.monotonic()
        if self.recover_prompt_reason(eventtime) is not None:
            return False
        n = self.tool_number()
        for line in (
                "prompt_begin T%d is on the carriage" % (n,),
                "prompt_text Z can't home with a tool on the carriage: its"
                " nozzle sits below the probe pin.",
                "prompt_text Put it back: the bed goes down, X and Y home,"
                " T%d goes into its dock, then Z homes. Stay at the printer"
                " while it moves." % (n,),
                "prompt_footer_button Not now|TOOL_RECOVER_PROMPT CLOSE=1"
                "|secondary",
                "prompt_footer_button Put T%d back|TOOL_RECOVER|primary"
                % (n,),
                "prompt_show"):
            self._prompt_line(line)
        self.prompt_shown = True
        return True

    def _startup_prompt(self, eventtime):
        self.show_recover_prompt(eventtime)
        return self.reactor.NEVER

    cmd_TOOL_RECOVER_PROMPT_help = ("Offer TOOL_RECOVER on the screen when a"
                                    " tool is on the carriage with Z"
                                    " unhomed [CLOSE=1] [QUIET=1]")

    def cmd_TOOL_RECOVER_PROMPT(self, gcmd):
        if gcmd.get_int('CLOSE', 0):
            self.prompt_shown = False
            self._prompt_line("prompt_end")
            return
        why = self.recover_prompt_reason(self.reactor.monotonic())
        if why is not None:
            if not gcmd.get_int('QUIET', 0):
                gcmd.respond_info("TOOL_RECOVER_PROMPT: nothing to offer"
                                  " (%s)" % (why,))
            return
        self.show_recover_prompt()

    cmd_TOOL_RECOVER_help = ("Put back a tool left on the carriage with Z"
                             " unhomed: bed down, home X/Y, park, home Z")

    def cmd_TOOL_RECOVER(self, gcmd):
        what = "TOOL_RECOVER"
        toolhead = self.printer.lookup_object('toolhead')
        status = toolhead.get_status(self.reactor.monotonic())
        tool = self.tool_number()
        if tool == -1:
            gcmd.respond_info("%s: the carriage is empty; G28 homes as"
                              " usual" % (what,))
            return
        if not self.recover:
            raise gcmd.error("%s refused: [creator5_toolchange] recover:"
                             " False" % (what,))
        # The screen's dialog, when it was shown, is answered
        self._prompt_end()
        stats = self.printer.lookup_object('print_stats', None)
        if stats is not None and stats.get_status(
                self.reactor.monotonic()).get('state') in ('printing',
                                                           'paused'):
            raise gcmd.error("%s refused: a print is running" % (what,))
        # The same gate as UNSELECT_TOOL, before anything moves (homed
        # axes aside: this homes them)
        why = self._gate('', recovering=True)
        if why is not None:
            raise gcmd.error("%s refused: %s" % (what, why))
        szh = self.printer.lookup_object('safe_z_home', None)
        home = getattr(szh, 'prev_G28', None)
        if szh is None or home is None:
            raise gcmd.error("%s refused: needs [safe_z_home]"
                             " (probe-stock.cfg)" % (what,))
        kin = toolhead.get_kinematics()
        # 1. The bed down, always (down moves the plate away from the
        #    nozzle): Z unhomed as safe_z_home's hop, from the saved Z when
        #    there is one; Z homed from where it is
        if 'z' not in status.get('homed_axes', ''):
            z_from, z_to = self.recover_plan(status['axis_maximum'][2])
            gcmd.respond_info("%s: bed down %.1f mm (%s)" % (
                what, z_to - z_from, "from the saved Z %.2f" % (z_from,)
                if self.saved_z is not None else "blind: no saved Z"))
            pos = toolhead.get_position()
            pos[2] = z_from
            # Past position_max when the saved Z is near the bottom
            # (recover_min_lift): the limits are lifted for this move
            toolhead.set_position(pos, homing_axes="z")
            limits = kin.limits[2] if hasattr(kin, 'limits') else None
            try:
                if limits is not None:
                    kin.limits[2] = (min(limits[0], z_from),
                                     max(limits[1], z_to))
                toolhead.manual_move([None, None, z_to], szh.z_hop_speed)
                toolhead.wait_moves()
            finally:
                if limits is not None:
                    kin.limits[2] = limits
                kin.clear_homing_state("z")
        else:
            # Z homed (a print stopped with its tool on): the bed down
            # recover_lift too, so X/Y homing doesn't drag the nozzle over
            # the plate or the part; recover_margin short of Z max
            z_now = toolhead.get_position()[2]
            z_to = min(z_now + self.recover_lift,
                       status['axis_maximum'][2] - self.recover_margin)
            if z_to > z_now:
                gcmd.respond_info("%s: bed down %.1f mm" % (what,
                                                            z_to - z_now))
                toolhead.manual_move([None, None, z_to], szh.z_hop_speed)
                toolhead.wait_moves()
        # 2. X and Y, without safe_z_home's own blind hop
        home(self.gcode.create_gcode_command("G28", "G28 X Y",
                                             {'X': '0', 'Y': '0'}))
        # 3. The tool back in its dock (X and Y homed are enough), no way
        #    back to the X/Y home corner: step 4 goes from the docks' lane
        #    to safe_z_home's spot (the carriage empty, X <= approach_x)
        self._change(gcmd, "UNSELECT_TOOL", -1, recovering=True, back=False)
        if self.tool_number() != -1:
            raise gcmd.error("%s: the carriage is not empty after the"
                             " park" % (what,))
        # 4. Z on the pin, with the carriage check and safe_z_home's spot
        #    and lift
        self.gcode.run_script_from_command(
            "_KILN_CARRIAGE_EMPTY CMD=%s" % (what,))
        toolhead.manual_move([szh.home_x_pos, szh.home_y_pos], szh.speed)
        home(self.gcode.create_gcode_command("G28", "G28 Z", {'Z': '0'}))
        if szh.z_hop:
            toolhead.manual_move([None, None, szh.z_hop], szh.z_hop_speed)
        toolhead.wait_moves()
        gcmd.respond_info("%s: T%d parked, X/Y/Z homed" % (what, tool))


def load_config(config):
    return Creator5Toolchange(config)
