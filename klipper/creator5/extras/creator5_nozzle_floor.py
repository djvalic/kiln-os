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
#   #z_offset_min: -0.5   # the saved per-tool Z offset's range (mm)
#   #z_offset_max: 1.0
#   #xy_offset_max: 3.0   # the saved per-tool X/Y correction's range (+-mm)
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
# 0 for T0 or without it; Z its drop plus its saved Z offset), or None
# without a measured drop (default_drop is a floor only, never a nozzle
# height). The tool change applies it after a pick-up.
#
# Each tool's saved Z offset: a small correction on top of its drop (+
# raises the nozzle off the bed, - brings it closer), in [save_variables]
# as tool_z_offset_t<n>; 0 when missing or outside z_offset_min..max.
# KILN_Z_OFFSET reports, sets, adjusts or saves it:
#   KILN_Z_OFFSET                      each tool's drop, offset and total
#   KILN_Z_OFFSET [T=n] SET=<mm>       the offset of tool n (default: the
#   KILN_Z_OFFSET [T=n] ADJUST=<mm>    tool on the carriage); on the carriage
#                                      the live G-code offset follows
#                                      (Z_ADJUST, MOVE=0: the next move)
#   KILN_Z_OFFSET SAVE=1               the tool on the carriage's live Z
#                                      offset (a babystep, the screen's Z
#                                      adjust) minus its drop, saved
# The floor stays the drop: a negative offset never lowers it, so a move
# below the measured nozzle height is still refused.
#
# Each tool's saved X/Y correction: on top of tool alignment's X/Y (the
# bowl's), found by printing (KILN_ALIGN_LAYER, print.cfg): + moves that
# tool's printed lines toward +X / +Y. In [save_variables] as
# tool_xy_offset_t<n> ([x, y]); 0, 0 when missing or outside
# +-xy_offset_max. KILN_XY_OFFSET reports, sets or adjusts it:
#   KILN_XY_OFFSET                     each tool's alignment, correction, total
#   KILN_XY_OFFSET [T=n] [X=|Y=]       the correction of tool n (default: the
#   KILN_XY_OFFSET [T=n] [ADJUST_X=|ADJUST_Y=]   tool on the carriage); on
#                                      the carriage the live offset follows
#                                      (X_ADJUST/Y_ADJUST, MOVE=0)
#
# The printed alternative to the bowl for X/Y (KILN_ALIGN_CYLINDERS,
# print.cfg, prints one small cylinder per tool):
#   KILN_ALIGN_MEASURE T= X= Y= [R=6] [H=2] [METHOD=side|top]
#     the pin finds tool T's cylinder printed at X/Y, the carriage empty.
#     side (default): the plate beside it and the top (2 probes), then
#     touches on the wall from the sides 1 mm over the plate (X/Y steppers
#     on the probe's trigger, TRIGGER= Hz light, SIDE_SPEED= mm/s), a
#     first pass through the center and POINTS= touches around, a circle
#     fitted. Every move toward a surface runs armed: anything in the way
#     stops it and the measurement gives up. top: edges by bisection on
#     the height (slower, 46 probes). The last center's offset from its
#     print spot is saved (kiln_align_hint): the next starts near it.
#     NOZZLES_OFF_ON_ERROR=1: hotends off when it gives up; the bed stays.
#   KILN_ALIGN_RESULT [REF=0] [APPLY=0]
#     each measured tool's error against REF and the correction that
#     cancels it (on top of the saved one); APPLY=1 saves them
#     (KILN_XY_OFFSET). Refused when two cylinders' widths differ by more
#     than WIDTH_MATCH (one moved or misprinted).
#
# KILN_Z_OFFSET_CALIBRATE [T=n]: the paper test for tool n (default: the
# tool on the carriage). Docks any other tool, homes Z with the carriage
# empty (a fresh zero), clears the bed mesh, picks tool n up, puts its
# nozzle over the spot where Z homed (the pin's: Z 0 is the bed there, no
# mesh needed) and lowers it to where its saved offset says the bed is
# (the last mm slowly): the paper's feel there checks the saved setting.
# Then Klipper's manual probe: TESTZ (Z=+0.05 off the bed, Z=-0.025
# closer) until the paper drags lightly, ACCEPT (or ABORT). ACCEPT saves
# the nozzle's Z minus the drop as the
# tool's offset, applies it and lowers the bed 5 mm. While it runs the
# floor for that tool lets the nozzle down to z_offset_min below its drop,
# no further. Nothing is heated.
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




# Widest gap between two tools' cylinders KILN_ALIGN_RESULT accepts (mm)
WIDTH_MATCH = 0.5
def _here(toolhead, z):
    """The toolhead's whole position with Z replaced: a straight-down
    probing move (homing_move needs every coordinate, no None)"""
    pos = list(toolhead.get_position())
    pos[2] = z
    return pos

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
        self.z_offset_min = config.getfloat('z_offset_min', -0.5, maxval=0.)
        self.z_offset_max = config.getfloat('z_offset_max', 1.0, minval=0.)
        self.z_offsets = [0.] * TOOLS
        self.xy_offset_max = config.getfloat('xy_offset_max', 3.0, above=0.)
        self.xy_offsets = [(0., 0.)] * TOOLS
        # KILN_ALIGN_MEASURE: each tool's cylinder, (dx, dy) of its center
        # from where it was printed, until the next restart
        self.measured = [None] * TOOLS
        # Where the last measured cylinder sat off its print spot (saved:
        # the pin's offset from the print, the same every run): where the
        # next one's touches start
        self.align_hint = None
        self.paper = None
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
        gcode.register_command('KILN_Z_OFFSET', self.cmd_KILN_Z_OFFSET,
                               desc=self.cmd_KILN_Z_OFFSET_help)
        gcode.register_command('KILN_XY_OFFSET', self.cmd_KILN_XY_OFFSET,
                               desc=self.cmd_KILN_XY_OFFSET_help)
        gcode.register_command('KILN_Z_OFFSET_CALIBRATE',
                               self.cmd_KILN_Z_OFFSET_CALIBRATE,
                               desc=self.cmd_KILN_Z_OFFSET_CALIBRATE_help)
        gcode.register_command('KILN_ALIGN_MEASURE',
                               self.cmd_KILN_ALIGN_MEASURE,
                               desc=self.cmd_KILN_ALIGN_MEASURE_help)
        gcode.register_command('KILN_ALIGN_RESULT',
                               self.cmd_KILN_ALIGN_RESULT,
                               desc=self.cmd_KILN_ALIGN_RESULT_help)
        self.printer.register_event_handler("stepper_enable:motor_off",
                                            self._paper_off)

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
        self.load_z_offsets()
        self.load_xy_offsets()
        hint = self._numbers(self._saved().get('kiln_align_hint'), 2)
        if hint and all(abs(v) < 5. for v in hint):
            self.align_hint = tuple(hint)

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

    # Each tool's saved Z offset on top of its drop
    @staticmethod
    def z_offset_name(number):
        return 'tool_z_offset_t%d' % (number,)

    def z_offset_ok(self, value):
        return self.z_offset_min - 1e-9 <= value <= self.z_offset_max + 1e-9

    def load_z_offsets(self):
        saved = self._saved()
        vals = []
        for n in range(TOOLS):
            raw = saved.get(self.z_offset_name(n))
            if raw is None:
                vals.append(0.)
                continue
            try:
                v = float(raw)
            except (TypeError, ValueError):
                v = None
            if v is None or math.isnan(v) or not self.z_offset_ok(v):
                logging.info("creator5_nozzle_floor: T%d saved Z offset %r"
                             " outside %.2f..%.2f, 0 used", n, raw,
                             self.z_offset_min, self.z_offset_max)
                v = 0.
            vals.append(v)
        self.z_offsets = vals

    # Each tool's saved X/Y correction on top of tool alignment's
    @staticmethod
    def xy_offset_name(number):
        return 'tool_xy_offset_t%d' % (number,)

    def xy_offset_ok(self, x, y):
        lim = self.xy_offset_max + 1e-9
        return abs(x) <= lim and abs(y) <= lim

    def load_xy_offsets(self):
        saved = self._saved()
        vals = []
        for n in range(TOOLS):
            raw = saved.get(self.xy_offset_name(n))
            if raw is None:
                vals.append((0., 0.))
                continue
            v = self._numbers(raw, 2)
            if (v is None or any(math.isnan(c) for c in v[:2])
                    or not self.xy_offset_ok(v[0], v[1])):
                logging.info("creator5_nozzle_floor: T%d saved X/Y correction"
                             " %r not used", n, raw)
                v = (0., 0.)
            vals.append((v[0], v[1]))
        self.xy_offsets = vals

    def tool_offset(self, number):
        """(x, y, z) G-code offset for tool `number`, or None without a
        measured drop"""
        self.load_drops()
        self.load_z_offsets()
        self.load_xy_offsets()
        if self.sources[number] == 'default':
            return None
        rel, _ = self._align()
        x, y = (rel[number][0], rel[number][1]) if rel[number] else (0., 0.)
        cx, cy = self.xy_offsets[number]
        return x + cx, y + cy, self.drops[number] + self.z_offsets[number]

    # The floor now
    def tools_on(self):
        if self.grips is None:
            return []
        return [n for n in range(TOOLS)
                if self.grips[n].get_status().get('state') == 'PRESSED']

    def floor_for(self, number):
        return self.drops[number]

    def _paper_tool(self):
        """The tool in a paper test now, or None"""
        if self.paper is None:
            return None
        mp = self.printer.lookup_object('manual_probe', None)
        if mp is None or not mp.get_status(None).get('is_active'):
            return None
        return self.paper

    def _paper_off(self, *args):
        self.paper = None

    def floor(self):
        """The lowest Z a move may end at now, or None (carriage empty)."""
        on = self.tools_on()
        if not on:
            return None
        paper = self._paper_tool()
        return max(self.drops[n] + (self.z_offset_min if n == paper else 0.)
                   for n in on)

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
                'z_offsets': list(self.z_offsets),
                'xy_offsets': [list(v) for v in self.xy_offsets],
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

    cmd_KILN_Z_OFFSET_help = ("Report, set, adjust or save each tool's Z"
                              " offset on top of its drop")

    def _mounted(self, gcmd):
        on = self.tools_on()
        if len(on) != 1:
            raise gcmd.error("KILN_Z_OFFSET: %s on the carriage: name the"
                             " tool with T=" % ("no tool" if not on else
                                                " and ".join("T%d" % n
                                                             for n in on)))
        return on[0]

    def _store(self, gcmd, number, value):
        if self.printer.lookup_object('save_variables', None) is None:
            raise gcmd.error("KILN_Z_OFFSET: needs [save_variables]")
        gcode = self.printer.lookup_object('gcode')
        gcode.run_script_from_command("SAVE_VARIABLE VARIABLE=%s VALUE=%.4f"
                                      % (self.z_offset_name(number), value))
        self.z_offsets[number] = value

    def _check_range(self, gcmd, number, value):
        if not self.z_offset_ok(value):
            raise gcmd.error("KILN_Z_OFFSET: T%d offset %.3f mm outside"
                             " %.2f..%.2f mm, not saved"
                             % (number, value, self.z_offset_min,
                                self.z_offset_max))

    def cmd_KILN_Z_OFFSET(self, gcmd):
        self.load_drops()
        self.load_z_offsets()
        set_v = gcmd.get_float('SET', None)
        adjust = gcmd.get_float('ADJUST', None)
        save = gcmd.get_int('SAVE', 0, minval=0, maxval=1)
        if (set_v is not None) + (adjust is not None) + save > 1:
            raise gcmd.error("KILN_Z_OFFSET: one of SET=, ADJUST= or SAVE=1")
        if set_v is None and adjust is None and not save:
            if gcmd.get('T', None) is not None:
                raise gcmd.error("KILN_Z_OFFSET: T= with SET=, ADJUST= or"
                                 " SAVE=1")
            on = self.tools_on()
            lines = []
            for n in range(TOOLS):
                if self.sources[n] == 'default':
                    lines.append("T%d: no measured drop (offset %+.3f mm)"
                                 % (n, self.z_offsets[n]))
                    continue
                lines.append("T%d: drop %.3f %+.3f offset = Z %.3f%s"
                             % (n, self.drops[n], self.z_offsets[n],
                                self.drops[n] + self.z_offsets[n],
                                " (on the carriage)" if n in on else ""))
            lines.append("offsets allowed: %.2f..%.2f mm"
                         % (self.z_offset_min, self.z_offset_max))
            gcmd.respond_info("\n".join(lines))
            return
        gcode_move = self.printer.lookup_object('gcode_move')
        if save:
            if gcmd.get('T', None) is not None:
                raise gcmd.error("KILN_Z_OFFSET: SAVE=1 saves the tool on the"
                                 " carriage; no T=")
            number = self._mounted(gcmd)
            if self.sources[number] == 'default':
                raise gcmd.error("KILN_Z_OFFSET: T%d has no measured drop"
                                 % (number,))
            live = gcode_move.get_status()['homing_origin'][2]
            value = live - self.drops[number]
            self._check_range(gcmd, number, value)
            self._store(gcmd, number, value)
            gcmd.respond_info("KILN_Z_OFFSET: T%d offset %+.3f mm saved (live"
                              " Z offset %.3f, drop %.3f)"
                              % (number, value, live, self.drops[number]))
            return
        raw_t = gcmd.get('T', None)
        if raw_t is None:
            number = self._mounted(gcmd)
        else:
            number = gcmd.get_int('T', minval=0, maxval=TOOLS - 1)
        old = self.z_offsets[number]
        value = set_v if set_v is not None else old + adjust
        self._check_range(gcmd, number, value)
        self._store(gcmd, number, value)
        applied = ""
        if self.tools_on() == [number] and self.sources[number] != 'default':
            delta = value - old
            if abs(delta) > 1e-9:
                gcode = self.printer.lookup_object('gcode')
                gcode.run_script_from_command(
                    "SET_GCODE_OFFSET Z_ADJUST=%.4f MOVE=0" % (delta,))
            applied = ", applied (on the carriage)"
        gcmd.respond_info("KILN_Z_OFFSET: T%d offset %+.3f mm saved%s"
                          % (number, value, applied))

    cmd_KILN_XY_OFFSET_help = ("Report, set or adjust each tool's X/Y"
                               " correction on top of tool alignment")

    def cmd_KILN_XY_OFFSET(self, gcmd):
        self.load_drops()
        self.load_xy_offsets()
        vals = {k: gcmd.get_float(k, None)
                for k in ('X', 'Y', 'ADJUST_X', 'ADJUST_Y')}
        if (vals['X'] is not None and vals['ADJUST_X'] is not None) or (
                vals['Y'] is not None and vals['ADJUST_Y'] is not None):
            raise gcmd.error("KILN_XY_OFFSET: X= or ADJUST_X= (Y= or"
                             " ADJUST_Y=), not both")
        if all(v is None for v in vals.values()):
            if gcmd.get('T', None) is not None:
                raise gcmd.error("KILN_XY_OFFSET: T= with X=, Y=, ADJUST_X="
                                 " or ADJUST_Y=")
            rel, _ = self._align()
            on = self.tools_on()
            lines = []
            for n in range(TOOLS):
                ax, ay = (rel[n][0], rel[n][1]) if rel[n] else (0., 0.)
                cx, cy = self.xy_offsets[n]
                lines.append(
                    "T%d: alignment X %+.3f Y %+.3f, correction X %+.3f"
                    " Y %+.3f = X %+.3f Y %+.3f%s"
                    % (n, ax, ay, cx, cy, ax + cx, ay + cy,
                       " (on the carriage)" if n in on else ""))
            lines.append("corrections allowed: +-%.1f mm"
                         % (self.xy_offset_max,))
            gcmd.respond_info("\n".join(lines))
            return
        if gcmd.get('T', None) is None:
            number = self._mounted(gcmd)
        else:
            number = gcmd.get_int('T', minval=0, maxval=TOOLS - 1)
        ox, oy = self.xy_offsets[number]
        nx = vals['X'] if vals['X'] is not None else ox + (
            vals['ADJUST_X'] or 0.)
        ny = vals['Y'] if vals['Y'] is not None else oy + (
            vals['ADJUST_Y'] or 0.)
        if not self.xy_offset_ok(nx, ny):
            raise gcmd.error("KILN_XY_OFFSET: T%d correction X %+.3f Y %+.3f"
                             " outside +-%.1f mm, not saved"
                             % (number, nx, ny, self.xy_offset_max))
        if self.printer.lookup_object('save_variables', None) is None:
            raise gcmd.error("KILN_XY_OFFSET: needs [save_variables]")
        gcode = self.printer.lookup_object('gcode')
        gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=%s VALUE=[%.4f,%.4f]"
            % (self.xy_offset_name(number), nx, ny))
        self.xy_offsets[number] = (nx, ny)
        applied = ""
        if self.tools_on() == [number] and self.sources[number] != 'default':
            dx, dy = nx - ox, ny - oy
            if abs(dx) > 1e-9 or abs(dy) > 1e-9:
                gcode.run_script_from_command(
                    "SET_GCODE_OFFSET X_ADJUST=%.4f Y_ADJUST=%.4f MOVE=0"
                    % (dx, dy))
            applied = ", applied (on the carriage)"
        gcmd.respond_info("KILN_XY_OFFSET: T%d correction X %+.3f Y %+.3f mm"
                          " saved%s" % (number, nx, ny, applied))

    cmd_KILN_Z_OFFSET_CALIBRATE_help = ("Paper test for a tool's Z offset:"
                                        " TESTZ, then ACCEPT saves it")

    def cmd_KILN_Z_OFFSET_CALIBRATE(self, gcmd):
        name = "KILN_Z_OFFSET_CALIBRATE"
        stats = self.printer.lookup_object('print_stats', None)
        if stats is not None and stats.get_status(None).get('state') in (
                'printing', 'paused'):
            raise gcmd.error("%s: not during a print" % (name,))
        if self.printer.lookup_object('save_variables', None) is None:
            raise gcmd.error("%s: needs [save_variables]" % (name,))
        if self.printer.lookup_object('creator5_toolchange', None) is None:
            raise gcmd.error("%s: needs [creator5_toolchange]" % (name,))
        mp = self.printer.lookup_object('manual_probe', None)
        if mp is not None and mp.get_status(None).get('is_active'):
            raise gcmd.error("%s: a manual probe is already running: ACCEPT"
                             " or ABORT it" % (name,))
        on = self.tools_on()
        if len(on) > 1:
            raise gcmd.error("%s: %s on the carriage" % (
                name, " and ".join("T%d" % n for n in on)))
        if gcmd.get('T', None) is None:
            if not on:
                raise gcmd.error("%s: no tool on the carriage: name the tool"
                                 " with T=" % (name,))
            number = on[0]
        else:
            number = gcmd.get_int('T', minval=0, maxval=TOOLS - 1)
        self.load_drops()
        self.load_z_offsets()
        if self.sources[number] == 'default':
            raise gcmd.error("%s: T%d has no measured drop (tool alignment"
                             " first)" % (name, number))
        settings = self.printer.lookup_object('configfile').get_status(
            None)['settings']
        probe = self.printer.lookup_object('probe', None)
        try:
            hx, hy = [float(v) for v in
                      settings['safe_z_home']['home_xy_position']]
            px, py = [float(v) for v in probe.get_offsets()[:2]]
        except (AttributeError, KeyError, TypeError, ValueError):
            raise gcmd.error("%s: needs [safe_z_home] home_xy_position and"
                             " a probe" % (name,))
        spot = (hx + px, hy + py)
        gcode = self.printer.lookup_object('gcode')
        toolhead = self.printer.lookup_object('toolhead')
        run = gcode.run_script_from_command

        def bed_down(z):
            # bed down (+Z) to toolhead Z `z` before any X/Y move
            if self.z_homed():
                pos = toolhead.get_position()
                if pos[2] < z:
                    toolhead.manual_move([None, None, z], 10.)
        def homed():
            return toolhead.get_status(
                self.printer.get_reactor().monotonic())['homed_axes']
        # The tool on the carriage docked (even tool n: Z homes again with
        # the carriage empty, a fresh zero)
        if on:
            gcmd.respond_info("%s: docking T%d" % (name, on[0]))
            bed_down(self.drops[on[0]] + 10.)
            if not ('x' in homed() and 'y' in homed()):
                run("G28 X Y")
            run("UNSELECT_TOOL AWAY=0")
            if self.tools_on():
                raise gcmd.error("%s: the carriage isn't empty after the"
                                 " dock" % (name,))
        run("G28" if not ('x' in homed() and 'y' in homed()) else "G28 Z")
        run("BED_MESH_CLEAR")
        run("SELECT_TOOL T=%d" % (number,))
        if self.tools_on() != [number]:
            raise gcmd.error("%s: T%d isn't on the carriage after the pick-up"
                             % (name, number))
        drop = self.drops[number]
        bed_down(drop + 10.)
        run("G90")
        run("G1 X%.3f Y%.3f F6000" % spot)
        origin = self.printer.lookup_object('gcode_move').get_status(
            None)['homing_origin'][2]
        start = drop + self.z_offsets[number]
        run("G1 Z%.3f F600" % (start + 1. - origin,))
        run("G1 Z%.3f F120" % (start - origin,))
        toolhead.wait_moves()
        gcmd.respond_info(
            "%s: T%d over X%.1f Y%.1f at its saved offset %+.3f mm (Z %.3f,"
            " drop %.3f). A light drag on the paper here confirms it: ACCEPT"
            " keeps it. Else TESTZ Z=+0.05 (off the bed) or Z=-0.025"
            " (closer), then ACCEPT (ABORT to leave)"
            % (name, number, spot[0], spot[1], self.z_offsets[number],
               start, drop))
        self.paper = number
        try:
            from . import manual_probe
        except ImportError:
            import manual_probe
        manual_probe.ManualProbeHelper(
            self.printer, gcmd,
            lambda pos: self._paper_done(number, pos))

    def _paper_done(self, number, kin_pos):
        self.paper = None
        gcode = self.printer.lookup_object('gcode')
        toolhead = self.printer.lookup_object('toolhead')
        try:
            if kin_pos is None:
                gcode.respond_info("KILN_Z_OFFSET_CALIBRATE: T%d left, offset"
                                   " unchanged" % (number,))
                return
            drop = self.drops[number]
            value = kin_pos[2] - drop
            if not self.z_offset_ok(value):
                gcode.respond_info(
                    "KILN_Z_OFFSET_CALIBRATE: T%d at Z %.3f gives an offset"
                    " of %+.3f mm, outside %.2f..%.2f: not saved (check the"
                    " nozzle and the plate)" % (number, kin_pos[2], value,
                                               self.z_offset_min,
                                               self.z_offset_max))
                return
            old = self.z_offsets[number]
            gcode.run_script_from_command(
                "SAVE_VARIABLE VARIABLE=%s VALUE=%.4f"
                % (self.z_offset_name(number), value))
            self.z_offsets[number] = value
            if self.tools_on() == [number]:
                gcode.run_script_from_command(
                    "SET_GCODE_OFFSET Z_ADJUST=%.4f MOVE=0" % (value - old,))
            gcode.respond_info(
                "KILN_Z_OFFSET_CALIBRATE: T%d paper at Z %.3f: offset %+.3f"
                " mm saved (was %+.3f; drop %.3f)"
                % (number, kin_pos[2], value, old, drop))
        finally:
            # the bed 5 mm down off the nozzle
            if self.z_homed():
                pos = toolhead.get_position()
                toolhead.manual_move([None, None, pos[2] + 5.], 5.)

    # The printed cylinders, measured with the pin
    cmd_KILN_ALIGN_MEASURE_help = ("Find a printed cylinder's center with the"
                                   " probe pin: T= X= Y= [R=6] [H=2]"
                                   " [TRIGGER=400] [SPEED=1]"
                                   " [METHOD=side|top] [POINTS=6]"
                                   " [SIDE_SPEED=2]")

    def cmd_KILN_ALIGN_MEASURE(self, gcmd):
        name = "KILN_ALIGN_MEASURE"
        number = gcmd.get_int('T', minval=0, maxval=TOOLS - 1)
        cx = gcmd.get_float('X')
        cy = gcmd.get_float('Y')
        radius = gcmd.get_float('R', 6., minval=2., maxval=20.)
        height = gcmd.get_float('H', 2., minval=0.6, maxval=10.)
        tol = gcmd.get_float('TOLERANCE', 0.02, minval=0.005, maxval=0.5)
        # A light touch: on the rim the pin's cone turns part of its push
        # sideways, and 2000 Hz (homing's) pushed a 12 mm PETG cylinder off
        # the plate. Hz over rest (noise about 3 Hz) and mm/s
        delta = gcmd.get_float('TRIGGER', 400., minval=100., maxval=2000.)
        speed = gcmd.get_float('SPEED', 1., minval=0.2, maxval=5.)
        method = gcmd.get('METHOD', 'side').lower()
        if method not in ('side', 'top'):
            raise gcmd.error("%s: METHOD=side or top" % (name,))
        if self.tools_on():
            raise gcmd.error("%s: the pin probes with the carriage empty"
                             % (name,))
        toolhead = self.printer.lookup_object('toolhead')
        homed = toolhead.get_status(
            self.printer.get_reactor().monotonic())['homed_axes']
        if homed != 'xyz':
            raise gcmd.error("%s: home first" % (name,))
        probe = self.printer.lookup_object('probe', None)
        if probe is None:
            raise gcmd.error("%s: no probe" % (name,))
        try:
            from . import probe as probe_mod
        except ImportError:
            import probe as probe_mod
        ox, oy = [float(v) for v in probe.get_offsets()[:2]]
        gcode = self.printer.lookup_object('gcode')
        pcmd = gcode.create_gcode_command(
            "PROBE", "PROBE", {'SAMPLES': '1', 'PROBE_SPEED': '%.3f' % speed})
        rise = getattr(getattr(probe, 'mcu_probe', None), 'rise', None)
        if rise is None:
            raise gcmd.error("%s: needs the probe pin ([creator5_pin_probe])"
                             % (name,))
        clear = height + 2.
        # The pin is shaped like a nozzle (a flat face, then a cone): it
        # stays on the rim until well past the edge. Plate readings from
        # this far out
        outer = radius + 2. * height + 3.
        count = [0]
        phoming = self.printer.lookup_object('homing')
        # Slow only where the pin can touch: it moves fast, armed, to just
        # short of where it expects a surface, then touches slowly
        fast = 8.

        def guarded_down(z_to, what):
            """Down to z_to fast with the pin armed: anything in the way
            stops it and the measurement gives up"""
            if toolhead.get_position()[2] <= z_to:
                return
            rise.start_session()
            try:
                rise.arm(what)
                try:
                    phoming.probing_move(probe.mcu_probe,
                                         _here(toolhead, z_to),
                                         fast, check_movement=False)
                except self.printer.command_error as e:
                    if "No trigger" not in str(e):
                        raise
                else:
                    raise gcmd.error(
                        "%s: T%d: %s: something under the pin higher than"
                        " expected; giving up" % (name, number, what))
            finally:
                rise.end_session()

        def at(x, y, expect):
            """The pin's Z where it meets whatever is at X/Y (the pin's
            frame): fast to 0.6 mm over `expect`, then the slow probe"""
            pos = toolhead.get_position()
            if pos[2] < clear:
                toolhead.manual_move([None, None, clear], 10.)
            toolhead.manual_move([x - ox, y - oy, None], 50.)
            guarded_down(expect + 0.6, "down to X%.1f Y%.1f" % (x, y))
            res = probe_mod.run_single_probe(probe, pcmd)
            toolhead.manual_move([None, None, clear], 10.)
            count[0] += 1
            return res.bed_z

        # NOZZLES_OFF_ON_ERROR=1 (KILN_ALIGN_CYLINDERS): a measurement that
        # gives up ends the macro, so it turns every hotend off itself. The
        # bed stays hot (PETG lets go of a cooling plate: the parts stay put
        # for another try); the idle timeout turns it off later
        nozzles_off = gcmd.get_int('NOZZLES_OFF_ON_ERROR', 0, minval=0,
                                   maxval=1)
        old_delta = rise.delta
        rise.delta = delta
        try:
            # Where the last cylinder measured sat off its print spot (the
            # same pin offset): this one most likely sits there too
            hx, hy = self.align_hint if self.align_hint else (0., 0.)
            if method == 'side':
                base = at(cx + hx + outer, cy + hy, 0.)
                # The top half a radius off the center: the last ring ends
                # near it and can leave a blob or string standing up there
                # (no hint: the print spot, already that far off the
                # center on this pin)
                top_dx = radius / 2. if self.align_hint else 0.
                top = at(cx + hx + top_dx, cy + hy, height)
            else:
                base = sum(at(cx + sx * outer, cy, 0.)
                           for sx in (-1., 1.)) / 2.
                tops = sorted(at(cx + dx, cy + dy, height) for dx, dy in
                              ((radius / 2., 0.), (-radius / 2., 0.),
                               (0., radius / 2.)))
                top = tops[1]
            if top - base < 0.5 * height:
                raise gcmd.error(
                    "%s: T%d: no cylinder at X%.1f Y%.1f (top %.3f, plate %.3f)"
                    % (name, number, cx, cy, top, base))
            thr = (top + base) / 2.
            if method == 'side':
                dx, dy, r_fit, worst = self._side_touch(
                    gcmd, name, number, cx, cy, radius, base, top, rise,
                    probe, ox, oy, clear, count, (hx, hy) if self.align_hint
                    else None)
                self.measured[number] = (dx, dy, 2. * r_fit, 2. * r_fit)
                if abs(dx) < 5. and abs(dy) < 5.:
                    self.align_hint = (dx, dy)
                    if self.printer.lookup_object('save_variables',
                                                  None) is not None:
                        gcode.run_script_from_command(
                            "SAVE_VARIABLE VARIABLE=kiln_align_hint"
                            " VALUE=[%.3f,%.3f]" % (dx, dy))
                gcmd.respond_info(
                    "%s: T%d's cylinder (printed at X%.2f Y%.2f): center"
                    " X%.3f Y%.3f, off by X %+.3f Y %+.3f; contact circle"
                    " %.3f mm across (worst %.3f off it), height %.3f; %d"
                    " probes and touches at %.0f Hz"
                    % (name, number, cx, cy, cx + dx, cy + dy, dx, dy,
                       2. * r_fit, worst, top - base, count[0], delta))
                return

            def edge(dx, dy):
                inside, outside = 0., outer
                while outside - inside > tol:
                    mid = (inside + outside) / 2.
                    if at(cx + dx * mid, cy + dy * mid, top) > thr:
                        inside = mid
                    else:
                        outside = mid
                return (inside + outside) / 2.

            # Give up at once when an axis's width can't be this cylinder
            # (gone, pushed along, or not round)
            lo, hi = 2. * radius - 1.5, 2. * radius + 2. * height + 4.

            def width_ok(axis, w):
                if not lo <= w <= hi:
                    raise gcmd.error(
                        "%s: T%d's cylinder: %s width %.3f mm, not %.1f-%.1f:"
                        " moved, gone or misprinted; nothing measured"
                        % (name, number, axis, w, lo, hi))

            xp, xm = edge(1., 0.), edge(-1., 0.)
            width_ok('X', xp + xm)
            yp, ym = edge(0., 1.), edge(0., -1.)
            width_ok('Y', yp + ym)
            # X and Y widths needn't agree: on our unit the pin bends away
            # on the -X side and reads that edge 0.4 mm in, the same every
            # time (11.337 mm at 2000 and at 400 Hz). It cancels between
            # tools; KILN_ALIGN_RESULT checks the tools' widths agree
            # Moved? The first edge again: a part pushed along shows there
            again = at(cx + xp, cy, top)
            # (the edge reads within about 0.015 mm of the threshold; a
            # 60 degree cone drops 0.58 mm per mm off the rim)
            if abs(again - thr) > max(0.1, (top - base) / 16.):
                raise gcmd.error(
                    "%s: T%d's cylinder moved while it was measured (its +X"
                    " edge reads %.3f, was %.3f): print it again (lighter:"
                    " TRIGGER=)"
                    % (name, number, again, thr))
            if toolhead.get_position()[2] < clear + 5.:
                toolhead.manual_move([None, None, clear + 5.], 5.)
        except Exception:
            if nozzles_off:
                gcode.run_script_from_command(
                    "\n".join("KILN_TOOL_TEMP T=%d S=0" % (n,)
                              for n in range(TOOLS)))
            raise
        finally:
            rise.delta = old_delta
        dx, dy = (xp - xm) / 2., (yp - ym) / 2.
        self.measured[number] = (dx, dy, xp + xm, yp + ym)
        gcmd.respond_info(
            "%s: T%d's cylinder (printed at X%.2f Y%.2f): center X%.3f"
            " Y%.3f, off by X %+.3f Y %+.3f; width X %.3f Y %.3f, height"
            " %.3f; %d probes at %.0f Hz"
            % (name, number, cx, cy, cx + dx, cy + dy, dx, dy, xp + xm,
               yp + ym, top - base, count[0], delta))

    def _side_touch(self, gcmd, name, number, cx, cy, radius, base, top,
                    rise, probe, ox, oy, clear, count, hint=None):
        """The cylinder's center from sideways touches: the pin's tip held
        above the plate (never on it), moved in toward the center from
        `points` directions until the trigger fires, a circle through the
        contacts. Returns (dx, dy, radius, worst)."""
        try:
            from . import creator5_tool_align as ta
        except ImportError:
            import creator5_tool_align as ta
        toolhead = self.printer.lookup_object('toolhead')
        phoming = self.printer.lookup_object('homing')
        points = gcmd.get_int('POINTS', 6, minval=5, maxval=16)
        side_speed = gcmd.get_float('SIDE_SPEED', 2., minval=0.5, maxval=5.)
        # The tip 1 mm over the plate (half the height for a lower one)
        z_touch = base + min(1., (top - base) / 2.)
        if z_touch - base < 0.3:
            raise gcmd.error("%s: T%d's cylinder is too low to touch from the"
                             " side" % (name, number))
        # How far out the pin meets the rim: its flat face plus the cone up
        # to the rim (60 degrees at most)
        reach = 0.5 + (top - z_touch) * 1.8
        start_r = radius + reach + 1.5
        stop_r = radius - 1.
        # X and Y stop on the pin's trigger while this runs (Z always does)
        kin = toolhead.get_kinematics()
        trig = rise.trig
        dispatch = trig.get_dispatch()
        z_rail = [s for s in kin.get_steppers() if s.is_active_axis('z')]
        xy = [s for s in kin.get_steppers()
              if (s.is_active_axis('x') or s.is_active_axis('y'))
              and s not in dispatch.get_steppers()]
        trsync = None
        for ts in dispatch._trsyncs:
            if any(s in ts.get_steppers() for s in z_rail):
                trsync = ts
        if trsync is None or any(s.get_mcu() is not trsync.get_mcu()
                                 for s in xy):
            raise gcmd.error("%s: the X/Y motors aren't on the Z motor's"
                             " board: no sideways touch" % (name,))
        old_dir = rise.direction
        contacts = []
        for s in xy:
            dispatch.add_stepper(s)
        rise.direction = 'either'
        rise.start_session()

        def touch(ox_c, oy_c, a, label, stop=stop_r, start=start_r):
            """One touch toward (ox_c, oy_c) from direction a; the
            contact (pin frame)"""
            ca, sa = math.cos(a), math.sin(a)
            if True:
                pos = toolhead.get_position()
                if pos[2] < clear:
                    toolhead.manual_move([None, None, clear], 10.)
                toolhead.manual_move([ox_c + start * ca - ox,
                                      oy_c + start * sa - oy, None], 50.)
                # Down to the touch height armed: anything under the pin
                # (the cylinder off where it was expected) stops it
                rise.arm("%s: touch %s, down" % (name, label))
                try:
                    phoming.probing_move(probe.mcu_probe,
                                         _here(toolhead, z_touch),
                                         8., check_movement=False)
                except self.printer.command_error as e:
                    if "No trigger" not in str(e):
                        raise
                else:
                    raise gcmd.error(
                        "%s: T%d: touch %s: something under the pin %.1f mm"
                        " from where the cylinder was printed; giving up"
                        % (name, number, label, start))
                rise.arm("%s: touch %s" % (name, label))
                target = [ox_c + stop * ca - ox, oy_c + stop * sa - oy,
                          z_touch]
                try:
                    epos = phoming.probing_move(probe.mcu_probe, target,
                                                side_speed,
                                                check_movement=False)
                except self.printer.command_error as e:
                    raise gcmd.error(
                        "%s: T%d: touch %s found nothing before %.1f mm from"
                        " the center (%s): the pin may have pushed the"
                        " cylinder; giving up" % (name, number, label,
                                                  stop, e))
                count[0] += 1
                px, py = epos[0] + ox, epos[1] + oy
                r = math.hypot(px - ox_c, py - oy_c)
                if r > start - 0.05:
                    raise gcmd.error("%s: T%d: touch %s fired as it started"
                                     % (name, number, label))
                # back off along the line, then up
                toolhead.manual_move([ox_c + (r + 1.) * ca - ox,
                                      oy_c + (r + 1.) * sa - oy, None], 5.)
                toolhead.manual_move([None, None, clear], 10.)
                return px, py

        try:
            # First pass: along X and Y through where it was printed; each
            # pair's midpoint is the center on that axis (a chord's middle)
            # (they may run past the center: the cylinder may sit off it,
            # and a touch meets its wall wherever it is on the line). Y
            # through the X center found
            # From where the last cylinder sat off, starting close; else
            # from 5 mm further out (up to 5 mm off is found)
            far = -stop_r

            def first_pass(gx, gy, wide):
                xp = touch(gx, gy, 0., "+X", far, wide)
                xm = touch(gx, gy, math.pi, "-X", far, wide)
                c0x = (xp[0] + xm[0]) / 2.
                yp = touch(c0x, gy, math.pi / 2., "+Y", far, wide)
                ym = touch(c0x, gy, -math.pi / 2., "-Y", far, wide)
                return xp, xm, yp, ym, c0x, (yp[1] + ym[1]) / 2.

            # 1 mm outside the expected contact (radius + reach)
            near = radius + reach + 1.
            if hint is not None:
                try:
                    xp, xm, yp, ym, c0x, c0y = first_pass(
                        cx + hint[0], cy + hint[1], near)
                except self.printer.command_error as e:
                    if "something under the pin" not in str(e):
                        raise
                    gcmd.respond_info("%s: T%d not where the last one sat:"
                                      " starting further out" % (name, number))
                    hint = None
            if hint is None:
                xp, xm, yp, ym, c0x, c0y = first_pass(cx, cy, near + 5.)
            # The contact circle's radius from those four, then `points`
            # touches around it, each from 1 mm outside it, fitted
            r0 = sum(math.hypot(px - c0x, py - c0y)
                     for px, py in (xp, xm, yp, ym)) / 4.
            for i in range(points):
                a = 2. * math.pi * (i + 0.5) / points
                contacts.append(touch(c0x, c0y, a, "%d" % (i + 1,),
                                      r0 - 1., r0 + 1.))
        finally:
            rise.end_session()
            rise.direction = old_dir
            steppers = trsync._steppers
            for s in xy:
                if s in steppers:
                    steppers.remove(s)
        try:
            fx, fy, fr, worst, dropped = ta.fit_circle_robust(
                contacts, 0.1, max_drop=1, min_points=points - 1)
        except ta.FitError as e:
            raise gcmd.error("%s: T%d: %s; giving up" % (name, number, e))
        if not radius - 1. <= fr <= radius + 4.:
            raise gcmd.error("%s: T%d: the contacts make a %.3f mm circle,"
                             " not this cylinder's; giving up"
                             % (name, number, 2. * fr))
        return fx - cx, fy - cy, fr, worst

    cmd_KILN_ALIGN_RESULT_help = ("The measured cylinders against REF= (a"
                                  " tool): each tool's X/Y correction"
                                  " (APPLY=1 saves them)")

    def cmd_KILN_ALIGN_RESULT(self, gcmd):
        name = "KILN_ALIGN_RESULT"
        ref = gcmd.get_int('REF', 0, minval=0, maxval=TOOLS - 1)
        apply = gcmd.get_int('APPLY', 0, minval=0, maxval=1)
        if self.measured[ref] is None:
            raise gcmd.error("%s: T%d not measured (KILN_ALIGN_MEASURE)"
                             % (name, ref))
        rx, ry, rwx, rwy = self.measured[ref]
        lines = []
        changes = []
        for n in range(TOOLS):
            if n == ref or self.measured[n] is None:
                continue
            wx, wy = self.measured[n][2:]
            # Tools extrude a little differently (T3 0.36 mm wider than T0
            # on our unit, same center either way): only a bigger gap
            # means a part moved or misprinted
            if abs(wx - rwx) > WIDTH_MATCH or abs(wy - rwy) > WIDTH_MATCH:
                raise gcmd.error(
                    "%s: T%d's cylinder measured X %.3f Y %.3f wide, T%d's"
                    " X %.3f Y %.3f: not alike (one moved or misprinted),"
                    " nothing saved" % (name, n, wx, wy, ref, rwx, rwy))
            ax = -(self.measured[n][0] - rx)
            ay = -(self.measured[n][1] - ry)
            cx, cy = self.xy_offsets[n]
            lines.append("T%d: off T%d by X %+.3f Y %+.3f: correction"
                         " X %+.3f Y %+.3f -> X %+.3f Y %+.3f"
                         % (n, ref, -ax, -ay, cx, cy, cx + ax, cy + ay))
            if not self.xy_offset_ok(cx + ax, cy + ay):
                raise gcmd.error("%s: %s: past %.1f mm, nothing saved"
                                 % (name, lines[-1], self.xy_offset_max))
            changes.append((n, ax, ay))
        if not changes:
            raise gcmd.error("%s: no other tool measured" % (name,))
        if apply:
            gcode = self.printer.lookup_object('gcode')
            for n, ax, ay in changes:
                gcode.run_script_from_command(
                    "KILN_XY_OFFSET T=%d ADJUST_X=%.4f ADJUST_Y=%.4f"
                    % (n, ax, ay))
                self.measured[n] = None
            lines.append("saved")
        else:
            lines.append("APPLY=1 saves these")
        gcmd.respond_info("%s (reference T%d):\n%s"
                          % (name, ref, "\n".join(lines)))


def load_config(config):
    return Creator5NozzleFloor(config)
