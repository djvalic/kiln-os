# Creator 5: the bed's Z floor while a tool is on the carriage
#
# Z 0 is where the bed meets the toolhead's probe pin (Z homes on it; +Z
# lowers the bed). A tool's nozzle sits below the pin, so with a tool on
# the carriage the nozzle meets the bed at a positive Z: that tool's drop.
# While a grip switch shows a tool on the carriage and Z is homed, no move
# may end below that tool's drop; a move that would is refused with
# Klipper's "Move out of range" error, before anything moves. With the
# carriage empty the axis limits stay as configured (the pin itself is the
# lowest point then).
#
#   [creator5_nozzle_floor]
#   #nozzle_drop:        # four values (mm), T0-T3; default: from unit.cfg
#   #unit_macro: _KILN_UNIT
#   #default_drop: 5.0   # a tool whose drop is missing or out of range
#   #min_drop: 0.5
#   #max_drop: 5.0
#
# A tool's drop, first found of:
# - Kiln's tool alignment (creator5_tool_align's TOOL_ALIGN_SAVE in
#   [save_variables]): tool_align_probe's third value is T0's drop (T0's
#   bowl floor Z minus the pin's), tool_align_t<n>'s third value the
#   other tools' Z from T0;
# - stock's tool calibration on the bowl, from unit.cfg: variable_t<n>_z
#   (the nozzle's Z at the bowl) minus variable_station_z (the pin's).
#   Stock's calibration on the tested unit gives 2.84 to 3.05 mm;
# - default_drop (also for a drop outside min_drop..max_drop).
# A paper test with T3 on our unit (2026-12-12) dragged at Z 3.05 against
# a bowl drop of 2.995: the bowl's drop is where the nozzle meets the bed,
# the pin's trigger travel too small to count.
#
# tool_offset(n): the G-code offset for tool n (X, Y from tool alignment,
# 0 for T0 or without it; Z its drop), or None without a measured drop
# (default_drop is a floor only, never a nozzle height). The tool change
# applies it after a pick-up.
#
# The bowl: tool alignment (creator5_tool_align) touches a nozzle and the
# pin to the bowl, which sits in a cutout of the bed below its surface. For
# one measurement it opens bowl_zone(): moves that start and end within the
# zone's radius of the bowl's center skip the floor and may go down to its
# min_z; every other move keeps the floor and the configured Z minimum.
#
# Klipper has no hook for an extra move check; this wraps the kinematics'
# check_move (one more comparison per move).
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import contextlib, logging, math

TOOLS = 4


class Creator5NozzleFloor:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.unit_macro = config.get('unit_macro', '_KILN_UNIT')
        self.min_drop = config.getfloat('min_drop', 0.5, minval=0.)
        self.max_drop = config.getfloat('max_drop', 5.0,
                                        above=self.min_drop)
        self.default_drop = config.getfloat('default_drop', self.max_drop,
                                            minval=self.min_drop,
                                            maxval=self.max_drop)
        self.override = None
        raw = config.get('nozzle_drop', None)
        if raw is not None:
            try:
                vals = [float(v) for v in raw.split(',')]
            except ValueError:
                raise config.error("creator5_nozzle_floor: nozzle_drop:"
                                   " numbers")
            if len(vals) != TOOLS:
                raise config.error("creator5_nozzle_floor: nozzle_drop needs"
                                   " %d values" % (TOOLS,))
            for v in vals:
                if not self.min_drop <= v <= self.max_drop:
                    raise config.error(
                        "creator5_nozzle_floor: nozzle_drop %.3f outside"
                        " %.1f..%.1f" % (v, self.min_drop, self.max_drop))
            self.override = vals
        self.grips = None
        self.zone = None
        self.kin = None
        self._orig_check_move = None
        self.drops = [self.default_drop] * TOOLS
        self.sources = ['default'] * TOOLS
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('NOZZLE_FLOOR', self.cmd_NOZZLE_FLOOR,
                               desc=self.cmd_NOZZLE_FLOOR_help)

    def _handle_connect(self):
        self.grips = []
        for n in range(TOOLS):
            obj = self.printer.lookup_object('gcode_button grip_t%d' % (n,),
                                             None)
            if obj is None:
                raise self.printer.config_error(
                    "creator5_nozzle_floor: no [gcode_button grip_t%d]" % (n,))
            self.grips.append(obj)
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        if not hasattr(kin, 'limits'):
            raise self.printer.config_error(
                "creator5_nozzle_floor: kinematics without axis limits")
        self.kin = kin
        self._orig_check_move = kin.check_move
        kin.check_move = self._check_move

    def _handle_ready(self):
        self.load_drops()

    # Each tool's drop below the pin
    def _saved(self):
        """[save_variables]' variables, or {}"""
        sv = self.printer.lookup_object('save_variables', None)
        if sv is None:
            return {}
        return sv.get_status(None).get('variables', {}) or {}

    @staticmethod
    def _numbers(value, count):
        """A list of `count` numbers (or more), or None"""
        try:
            v = [float(x) for x in value]
        except (TypeError, ValueError):
            return None
        return v if len(v) >= count else None

    def _align(self):
        """Tool alignment's [x, y, z] from T0 per tool (T0: 0, 0, 0) and
        T0's drop, or (None, None) per part that isn't saved"""
        saved = self._saved()
        probe = self._numbers(saved.get('tool_align_probe'), 3)
        t0_drop = probe[2] if probe is not None else None
        rel = [[0., 0., 0.]] + [self._numbers(saved.get('tool_align_t%d'
                                                         % (n,)), 3)
                                for n in range(1, TOOLS)]
        return rel, t0_drop

    def load_drops(self):
        if self.override is not None:
            self.drops = list(self.override)
            self.sources = ['config'] * TOOLS
            return
        macro = self.printer.lookup_object('gcode_macro ' + self.unit_macro,
                                           None)
        var = {}
        if macro is not None:
            var = macro.get_status(None)
        rel, t0_drop = self._align()
        drops, sources = [], []
        for n in range(TOOLS):
            found = []
            if t0_drop is not None and rel[n] is not None:
                found.append((t0_drop + rel[n][2], 'tool_align'))
            try:
                found.append((float(var['t%d_z' % (n,)])
                              - float(var['station_z']), 'unit'))
            except (KeyError, TypeError, ValueError):
                pass
            for drop, source in found:
                if self.min_drop <= drop <= self.max_drop:
                    drops.append(drop)
                    sources.append(source)
                    break
                logging.info("creator5_nozzle_floor: T%d drop %.3f from"
                             " %s outside %.1f..%.1f", n, drop, source,
                             self.min_drop, self.max_drop)
            else:
                drops.append(self.default_drop)
                sources.append('default')
        self.drops, self.sources = drops, sources

    def tool_offset(self, number):
        """(x, y, z) G-code offset for tool `number`, or None without a
        measured drop"""
        self.load_drops()
        if self.sources[number] == 'default':
            return None
        rel, _ = self._align()
        x, y = (rel[number][0], rel[number][1]) if rel[number] else (0., 0.)
        return x, y, self.drops[number]

    # The floor now
    def tools_on(self):
        if self.grips is None:
            return []
        return [n for n in range(TOOLS)
                if self.grips[n].get_status().get('state') == 'PRESSED']

    def floor_for(self, number):
        return self.drops[number]

    def floor(self):
        """The lowest Z a move may end at now, or None (carriage empty)."""
        on = self.tools_on()
        if not on:
            return None
        return max(self.drops[n] for n in on)

    def z_homed(self):
        low, high = self.kin.limits[2]
        return low <= high

    # The bowl's zone, for tool alignment
    @contextlib.contextmanager
    def bowl_zone(self, cx, cy, radius, min_z):
        if not self.z_homed():
            raise self.printer.command_error(
                "creator5_nozzle_floor: the bowl's zone needs Z homed")
        if self.zone is not None:
            raise self.printer.command_error(
                "creator5_nozzle_floor: the bowl's zone is already open")
        low, high = self.kin.limits[2]
        self.zone = (cx, cy, radius, low)
        self.kin.limits[2] = (min(min_z, low), high)
        try:
            yield
        finally:
            self.zone = None
            # Still homed (a shutdown or motors off clears it): the
            # configured minimum back
            if self.z_homed():
                self.kin.limits[2] = (low, self.kin.limits[2][1])

    def _in_zone(self, pos):
        cx, cy, radius, low = self.zone
        return math.hypot(pos[0] - cx, pos[1] - cy) <= radius

    def _check_move(self, move):
        if self.z_homed():
            inside = False
            if self.zone is not None:
                inside = (self._in_zone(move.start_pos)
                          and self._in_zone(move.end_pos))
                low = self.zone[3]
                if not inside and move.end_pos[2] < low - 0.000001:
                    raise move.move_error(
                        "Move out of range: Z %.3f is below Z %.3f away from"
                        " the bowl" % (move.end_pos[2], low))
            floor = None if inside else self.floor()
            if floor is not None and move.end_pos[2] < floor - 0.000001:
                raise move.move_error(
                    "Move out of range: Z %.3f is below the floor %.3f with a"
                    " tool on the carriage (its nozzle sits that far below"
                    " the probe pin)" % (move.end_pos[2], floor))
        self._orig_check_move(move)

    def get_status(self, eventtime=None):
        floor = self.floor()
        return {'floor': floor if floor is not None else 0.,
                'active': floor is not None,
                'drops': list(self.drops),
                'bowl_zone': self.zone is not None,
                'sources': list(self.sources)}

    cmd_NOZZLE_FLOOR_help = ("Report each tool's drop below the probe pin and"
                             " the Z floor now")

    def cmd_NOZZLE_FLOOR(self, gcmd):
        self.load_drops()
        lines = ["T%d: drop %.3f mm (%s)" % (n, self.drops[n],
                                             self.sources[n])
                 for n in range(TOOLS)]
        floor = self.floor()
        if floor is None:
            lines.append("carriage empty: no floor (Z limits as configured)")
        else:
            lines.append("floor now: Z %.3f (%s on the carriage)"
                         % (floor, ", ".join("T%d" % n
                                             for n in self.tools_on())))
        gcmd.respond_info("\n".join(lines))


def load_config(config):
    return Creator5NozzleFloor(config)
