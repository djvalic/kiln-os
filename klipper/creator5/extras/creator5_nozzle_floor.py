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
#   #nozzle_drop:        # four heights (mm), T0-T3: replace the saved ones
#   #unit_macro: _KILN_UNIT
#   #default_drop: 5.0   # the floor for a tool with no height known
#   #min_drop: 2.0       # a tool's height (mm), any source; the nozzle
#                        # hangs about 3 mm below the pin
#   #max_drop: 5.0
#   #paper_margin: 0.5   # a paper test may go this far below the height
#   #xy_offset_max: 3.0  # a tool's X/Y offset from T0 (+-mm)
#
# One offset per tool: [x, y, z] in [save_variables] as tool_offset_t<n>.
# z is the tool's nozzle height, the Z where its nozzle meets the bed (its
# drop below the pin: the floor); x, y its offset from T0. Whatever measured
# it last set it, whole, with nothing kept on top:
# - the bowl (creator5_tool_align's TOOL_ALIGN_SAVE): X, Y and Z of every
#   tool measured;
# - the paper test (KILN_Z_OFFSET_CALIBRATE, below): that tool's Z;
# - the printed cylinders (KILN_ALIGN_RESULT APPLY=1): X/Y, the offset
#   plus the error measured;
# - KILN_Z_OFFSET and KILN_XY_OFFSET from the console (below).
# set_tool_offset() saves it for all of them, checks the ranges, and moves
# the live G-code offset by the change when that tool is on the carriage.
# Before a tool's value is saved (an older Kiln), it is read from the older
# layout: the bowl's values (tool_align_t<n>, tool_align_probe's T0 drop)
# or stock's unit.cfg (variable_t<n>_z minus variable_station_z, 2.84 to
# 3.05 mm on the tested unit), plus the paper test's Z correction
# (tool_z_offset_t<n>) and the cylinders' X/Y correction
# (tool_xy_offset_t<n>) on top; the next save writes it whole. A paper
# test with T3 on our unit (2026-12-12) dragged at Z 3.05 against a bowl
# drop of 2.995: the pin's trigger travel too small to count.
#
# tool_offset(n): the G-code offset for tool n, or None with no height known
# (default_drop is a floor only, never a nozzle height). The tool change
# applies it after a pick-up.
#
#   KILN_Z_OFFSET                      each tool's height and its source
#   KILN_Z_OFFSET [T=n] SET=<mm>       tool n's height (default: the tool on
#   KILN_Z_OFFSET [T=n] ADJUST=<mm>    the carriage): + raises the nozzle off
#                                      the bed; on the carriage the live
#                                      G-code offset follows (MOVE=0)
#   KILN_Z_OFFSET SAVE=1               the tool on the carriage's live Z
#                                      offset (its height plus a babystep,
#                                      the screen's Z adjust) saved as its
#                                      height
#   KILN_XY_OFFSET                     each tool's X/Y offset
#   KILN_XY_OFFSET [T=n] [X=|Y=]       set or adjust tool n's (+ moves its
#   KILN_XY_OFFSET [T=n] [ADJUST_X=|ADJUST_Y=]   printed lines toward +X/+Y)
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
#     each measured tool's error against REF and the offset that cancels
#     it (the saved one plus the error); APPLY=1 saves them
#     (KILN_XY_OFFSET ADJUST_X= ADJUST_Y=). Refused when two cylinders'
#     widths differ by more than WIDTH_MATCH (one moved or misprinted).
#
# KILN_Z_OFFSET_CALIBRATE [T=n]: the paper test for tool n (default: the
# tool on the carriage). Docks any other tool, homes Z with the carriage
# empty (a fresh zero), clears the bed mesh, picks tool n up, puts its
# nozzle over the spot where Z homed (the pin's: Z 0 is the bed there, no
# mesh needed) and lowers it to its saved height (the last mm slowly): the
# paper's feel there checks it. Then Klipper's manual probe: TESTZ
# (Z=+0.05 off the bed, Z=-0.025 closer) until the paper drags lightly,
# ACCEPT (or ABORT). ACCEPT saves the nozzle's Z as the tool's height,
# replacing what the bowl or an earlier test set, applies it and lowers the
# bed 5 mm. While it runs the floor for that tool lets the nozzle down to
# paper_margin below its height, no further. A tool with no height yet
# starts at default_drop + 1 (Z 6, about 3 mm over the bed: the nozzle
# hangs about 3 mm below the pin) and may come down to min_drop. Nothing
# is heated.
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
        # The nozzle hangs about 3 mm below the pin (stock's calibration
        # 2.84-3.05 mm, the bowl's 3.0): no height lower than 2 mm
        self.min_drop = config.getfloat('min_drop', 2.0, minval=0.)
        self.max_drop = config.getfloat('max_drop', 5.0,
                                        above=self.min_drop)
        self.default_drop = config.getfloat('default_drop', self.max_drop,
                                            minval=self.min_drop,
                                            maxval=self.max_drop)
        # How far below its saved height a paper test may take a nozzle
        self.paper_margin = config.getfloat('paper_margin', 0.5, above=0.)
        self.xy_offset_max = config.getfloat('xy_offset_max', 3.0, above=0.)
        self.offsets = [[0., 0., None] for n in range(TOOLS)]
        # KILN_ALIGN_MEASURE: each tool's cylinder, (dx, dy) of its center
        # from where it was printed, until the next restart
        self.measured = [None] * TOOLS
        # Where the last measured cylinder sat off its print spot (saved:
        # the pin's offset from the print, the same every run): where the
        # next one's touches start
        self.align_hint = None
        self.paper = None
        # The paper test's lowest Z for its tool (saved height minus
        # paper_margin, or min_drop with none)
        self.paper_low = None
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
        self.load_offsets()
        hint = self._numbers(self._saved().get('kiln_align_hint'), 2)
        if hint and all(abs(v) < 5. for v in hint):
            self.align_hint = tuple(hint)

    # Each tool's offset: one saved value per tool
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
        if len(v) < count or any(math.isnan(x) for x in v[:count]):
            return None
        return v

    @staticmethod
    def offset_name(number):
        return 'tool_offset_t%d' % (number,)

    def drop_ok(self, z):
        return self.min_drop - 1e-9 <= z <= self.max_drop + 1e-9

    def xy_offset_ok(self, x, y):
        lim = self.xy_offset_max + 1e-9
        return abs(x) <= lim and abs(y) <= lim

    def _legacy(self, saved, var):
        """Before one value per tool (Kiln until 2026-12-17): the bowl's
        values (tool_align_t<n>, tool_align_probe's T0 drop) or stock's
        unit.cfg, plus the paper test's Z correction (tool_z_offset_t<n>)
        and the printed cylinders' X/Y correction (tool_xy_offset_t<n>) on
        top. Per tool ([x, y, z or None], source)"""
        probe = self._numbers(saved.get('tool_align_probe'), 3)
        t0_drop = probe[2] if probe is not None else None
        out = []
        for n in range(TOOLS):
            rel = [0., 0., 0.] if n == 0 else self._numbers(
                saved.get('tool_align_t%d' % (n,)), 3)
            x, y, z, source = 0., 0., None, 'default'
            if rel is not None:
                x, y = rel[0], rel[1]
            found = []
            if t0_drop is not None and rel is not None:
                found.append((t0_drop + rel[2], 'tool_align'))
            try:
                found.append((float(var['t%d_z' % (n,)])
                              - float(var['station_z']), 'unit'))
            except (KeyError, TypeError, ValueError):
                pass
            for drop, src in found:
                if self.drop_ok(drop):
                    z, source = drop, src
                    break
                logging.info("creator5_nozzle_floor: T%d drop %.3f from"
                             " %s outside %.1f..%.1f", n, drop, src,
                             self.min_drop, self.max_drop)
            try:
                zc = float(saved.get('tool_z_offset_t%d' % (n,), 0.))
            except (TypeError, ValueError):
                zc = 0.
            if z is not None and not math.isnan(zc) and -.5 <= zc <= 1.:
                z += zc
            xyc = self._numbers(saved.get('tool_xy_offset_t%d' % (n,)), 2)
            if xyc is not None:
                x, y = x + xyc[0], y + xyc[1]
            out.append(([x, y, z], source))
        return out

    def load_offsets(self):
        """Each tool's [x, y, z] (z None: no height known) and its source:
        'saved' (tool_offset_t<n>), 'config' (nozzle_drop), the older
        values' 'tool_align' or 'unit', or 'default'"""
        saved = self._saved()
        macro = self.printer.lookup_object('gcode_macro ' + self.unit_macro,
                                           None)
        var = macro.get_status(None) if macro is not None else {}
        legacy = None
        offsets, sources = [], []
        for n in range(TOOLS):
            v = self._numbers(saved.get(self.offset_name(n)), 3)
            if v is not None and not (self.drop_ok(v[2])
                                      and self.xy_offset_ok(v[0], v[1])):
                logging.info("creator5_nozzle_floor: T%d saved offset %r"
                             " out of range, not used", n,
                             saved.get(self.offset_name(n)))
                v = None
            if v is not None:
                off, source = list(v[:3]), 'saved'
            else:
                if legacy is None:
                    legacy = self._legacy(saved, var)
                off, source = legacy[n]
                if off[2] is not None and not self.xy_offset_ok(off[0],
                                                                off[1]):
                    off[0], off[1] = 0., 0.
            if self.override is not None:
                off[2], source = self.override[n], 'config'
            offsets.append(off)
            sources.append(source)
        self.offsets, self.sources = offsets, sources
        self.drops = [o[2] if o[2] is not None else self.default_drop
                      for o in offsets]

    def tool_offset(self, number):
        """(x, y, z) G-code offset for tool `number`, or None without a
        known height (default_drop is a floor only, never a nozzle
        height)"""
        self.load_offsets()
        off = self.offsets[number]
        if off[2] is None:
            return None
        return tuple(off)

    def set_tool_offset(self, number, x=None, y=None, z=None, what=None):
        """Save tool `number`'s offset with the parts given (the others as
        they are), the one value every calibration writes; the live G-code
        offset follows when that tool is on the carriage. Returns the old
        and new [x, y, z]."""
        what = what or "creator5_nozzle_floor"
        if self.printer.lookup_object('save_variables', None) is None:
            raise self.printer.command_error("%s: needs [save_variables]"
                                             % (what,))
        self.load_offsets()
        old = list(self.offsets[number])
        new = [old[0] if x is None else x, old[1] if y is None else y,
               old[2] if z is None else z]
        if new[2] is None:
            raise self.printer.command_error(
                "%s: T%d has no nozzle height yet (the bowl or a paper test"
                " first)" % (what, number))
        if not self.drop_ok(new[2]):
            raise self.printer.command_error(
                "%s: T%d height Z %.3f outside %.1f..%.1f mm, not saved"
                % (what, number, new[2], self.min_drop, self.max_drop))
        if not self.xy_offset_ok(new[0], new[1]):
            raise self.printer.command_error(
                "%s: T%d X %+.3f Y %+.3f outside +-%.1f mm, not saved"
                % (what, number, new[0], new[1], self.xy_offset_max))
        gcode = self.printer.lookup_object('gcode')
        gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=%s VALUE=[%.4f,%.4f,%.4f]"
            % ((self.offset_name(number),) + tuple(new)))
        self.load_offsets()
        if self.tools_on() == [number] and old[2] is not None:
            d = [b - a for a, b in zip(old, new)]
            if any(abs(v) > 1e-9 for v in d):
                gcode.run_script_from_command(
                    "SET_GCODE_OFFSET X_ADJUST=%.4f Y_ADJUST=%.4f"
                    " Z_ADJUST=%.4f MOVE=0" % tuple(d))
        return old, new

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
        return max(self.paper_low if n == paper else self.drops[n]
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
                # Each tool's height (where its nozzle meets the bed), the
                # floor's (default_drop where none is known)
                'drops': list(self.drops),
                # One value per tool now: nothing on top of the height. The
                # screen's paper-test page (HelixScreen patch 0132) still
                # reads drops + z_offsets as the height
                'z_offsets': [0.] * TOOLS,
                'xy_offsets': [o[:2] for o in self.offsets],
                'offsets': [list(o) for o in self.offsets],
                'bowl_zone': self.zone is not None,
                'sources': list(self.sources)}

    cmd_NOZZLE_FLOOR_help = ("Report each tool's drop below the probe pin and"
                             " the Z floor now")

    def cmd_NOZZLE_FLOOR(self, gcmd):
        self.load_offsets()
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

    cmd_KILN_Z_OFFSET_help = ("Report, set, adjust or save each tool's"
                              " nozzle height (its Z offset)")

    def _mounted(self, gcmd, name):
        on = self.tools_on()
        if len(on) != 1:
            raise gcmd.error("%s: %s on the carriage: name the tool with T="
                             % (name, "no tool" if not on else
                                " and ".join("T%d" % n for n in on)))
        return on[0]

    def _tool(self, gcmd, name):
        if gcmd.get('T', None) is None:
            return self._mounted(gcmd, name)
        return gcmd.get_int('T', minval=0, maxval=TOOLS - 1)

    def cmd_KILN_Z_OFFSET(self, gcmd):
        name = "KILN_Z_OFFSET"
        self.load_offsets()
        set_v = gcmd.get_float('SET', None)
        adjust = gcmd.get_float('ADJUST', None)
        save = gcmd.get_int('SAVE', 0, minval=0, maxval=1)
        if (set_v is not None) + (adjust is not None) + save > 1:
            raise gcmd.error("%s: one of SET=, ADJUST= or SAVE=1" % (name,))
        if set_v is None and adjust is None and not save:
            if gcmd.get('T', None) is not None:
                raise gcmd.error("%s: T= with SET=, ADJUST= or SAVE=1"
                                 % (name,))
            on = self.tools_on()
            lines = []
            for n in range(TOOLS):
                z = self.offsets[n][2]
                lines.append("T%d: %s%s" % (
                    n, "no nozzle height yet" if z is None else
                    "nozzle height Z %.3f (%s)" % (z, self.sources[n]),
                    " (on the carriage)" if n in on else ""))
            lines.append("heights allowed: %.1f..%.1f mm"
                         % (self.min_drop, self.max_drop))
            gcmd.respond_info("\n".join(lines))
            return
        if save:
            if gcmd.get('T', None) is not None:
                raise gcmd.error("%s: SAVE=1 saves the tool on the carriage;"
                                 " no T=" % (name,))
            number = self._mounted(gcmd, name)
            if self.offsets[number][2] is None:
                raise gcmd.error("%s: T%d has no nozzle height yet"
                                 % (name, number))
            live = self.printer.lookup_object('gcode_move').get_status()[
                'homing_origin'][2]
            # The live offset is the saved height applied at the pick-up
            # plus any babystep since: saved as the height, nothing to apply
            self.set_tool_offset(number, z=live, what=name)
            gcmd.respond_info("%s: T%d nozzle height Z %.3f saved (the live"
                              " Z offset)" % (name, number, live))
            return
        number = self._tool(gcmd, name)
        old = self.offsets[number][2]
        if set_v is None and old is None:
            raise gcmd.error("%s: T%d has no nozzle height yet: SET= it"
                             % (name, number))
        value = set_v if set_v is not None else old + adjust
        self.set_tool_offset(number, z=value, what=name)
        gcmd.respond_info("%s: T%d nozzle height Z %.3f saved%s" % (
            name, number, value, " (was %.3f)" % (old,)
            if old is not None else ""))

    cmd_KILN_XY_OFFSET_help = ("Report, set or adjust each tool's X/Y offset"
                               " from T0")

    def cmd_KILN_XY_OFFSET(self, gcmd):
        name = "KILN_XY_OFFSET"
        self.load_offsets()
        vals = {k: gcmd.get_float(k, None)
                for k in ('X', 'Y', 'ADJUST_X', 'ADJUST_Y')}
        if (vals['X'] is not None and vals['ADJUST_X'] is not None) or (
                vals['Y'] is not None and vals['ADJUST_Y'] is not None):
            raise gcmd.error("%s: X= or ADJUST_X= (Y= or ADJUST_Y=), not"
                             " both" % (name,))
        if all(v is None for v in vals.values()):
            if gcmd.get('T', None) is not None:
                raise gcmd.error("%s: T= with X=, Y=, ADJUST_X= or ADJUST_Y="
                                 % (name,))
            on = self.tools_on()
            lines = ["T%d: X %+.3f Y %+.3f (%s)%s" % (
                n, self.offsets[n][0], self.offsets[n][1], self.sources[n],
                " (on the carriage)" if n in on else "")
                for n in range(TOOLS)]
            lines.append("offsets allowed: +-%.1f mm" % (self.xy_offset_max,))
            gcmd.respond_info("\n".join(lines))
            return
        number = self._tool(gcmd, name)
        ox, oy = self.offsets[number][:2]
        nx = vals['X'] if vals['X'] is not None else ox + (
            vals['ADJUST_X'] or 0.)
        ny = vals['Y'] if vals['Y'] is not None else oy + (
            vals['ADJUST_Y'] or 0.)
        self.set_tool_offset(number, x=nx, y=ny, what=name)
        gcmd.respond_info("%s: T%d offset X %+.3f Y %+.3f mm saved"
                          % (name, number, nx, ny))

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
        self.load_offsets()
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
        height = self.offsets[number][2]
        # No height known: start well clear. The nozzle hangs about 3 mm
        # below the pin, so default_drop + 1 (Z 6) is about 3 mm over the
        # bed, and the test may come down to min_drop, no lower
        start = height if height is not None else self.default_drop + 1.
        self.paper_low = (height - self.paper_margin if height is not None
                          else self.min_drop)
        bed_down(start + 10.)
        run("G90")
        run("G1 X%.3f Y%.3f F6000" % spot)
        origin = self.printer.lookup_object('gcode_move').get_status(
            None)['homing_origin'][2]
        run("G1 Z%.3f F600" % (start + 1. - origin,))
        run("G1 Z%.3f F120" % (start - origin,))
        toolhead.wait_moves()
        if height is None:
            gcmd.respond_info(
                "%s: T%d has no saved nozzle height: its nozzle is over X%.1f"
                " Y%.1f at Z %.3f, about 3 mm above the bed (it hangs about"
                " 3 mm below the probe pin). Bring it down with TESTZ Z=-0.5"
                " while it is clear of the paper, then Z=-0.1 and Z=-0.025"
                " until the paper drags lightly, then ACCEPT (ABORT to"
                " leave). It stops at Z %.1f." % (name, number, spot[0],
                                                 spot[1], start,
                                                 self.min_drop))
        else:
            gcmd.respond_info(
                "%s: T%d over X%.1f Y%.1f at its saved nozzle height Z %.3f."
                " A light drag on the paper here confirms it: ACCEPT keeps"
                " it. Else TESTZ Z=+0.05 (off the bed) or Z=-0.025 (closer),"
                " then ACCEPT (ABORT to leave). ACCEPT saves where the paper"
                " drags as T%d's height, whatever set it before"
                % (name, number, spot[0], spot[1], start, number))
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
        name = "KILN_Z_OFFSET_CALIBRATE"
        gcode = self.printer.lookup_object('gcode')
        toolhead = self.printer.lookup_object('toolhead')
        try:
            if kin_pos is None:
                gcode.respond_info("%s: T%d left, height unchanged"
                                   % (name, number))
                return
            old = self.offsets[number][2]
            try:
                self.set_tool_offset(number, z=kin_pos[2], what=name)
            except self.printer.command_error as e:
                gcode.respond_info("%s (check the nozzle and the plate)"
                                   % (e,))
                return
            gcode.respond_info(
                "%s: T%d paper at Z %.3f: saved as its nozzle height%s"
                % (name, number, kin_pos[2], " (was %.3f)" % (old,)
                   if old is not None else ""))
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
            cx, cy = self.offsets[n][:2]
            lines.append("T%d: off T%d by X %+.3f Y %+.3f: offset"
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
