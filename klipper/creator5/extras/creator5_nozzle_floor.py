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
# KILN_Z_OFFSET_CALIBRATE [T=n]: the paper test for tool n (default: the
# tool on the carriage). Docks any other tool, homes Z with the carriage
# empty (a fresh zero), clears the bed mesh, picks tool n up, puts its
# nozzle over the spot where Z homed (the pin's: Z 0 is the bed there, no
# mesh needed) and lowers it to where its saved offset says the bed is
# (the last mm slowly): the paper's feel there checks the saved setting.
# Then Klipper's manual probe: TESTZ (Z=+0.05 off the bed, Z=-0.025
# closer) until the paper drags lightly, ACCEPT (or ABORT). ACCEPT saves the nozzle's Z minus the drop as the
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
        gcode.register_command('KILN_Z_OFFSET_CALIBRATE',
                               self.cmd_KILN_Z_OFFSET_CALIBRATE,
                               desc=self.cmd_KILN_Z_OFFSET_CALIBRATE_help)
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

    def tool_offset(self, number):
        """(x, y, z) G-code offset for tool `number`, or None without a
        measured drop"""
        self.load_drops()
        self.load_z_offsets()
        if self.sources[number] == 'default':
            return None
        rel, _ = self._align()
        x, y = (rel[number][0], rel[number][1]) if rel[number] else (0., 0.)
        return x, y, self.drops[number] + self.z_offsets[number]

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
            run("UNSELECT_TOOL")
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


def load_config(config):
    return Creator5NozzleFloor(config)
