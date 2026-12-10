# Creator 5 Pro tool alignment with the bowl (docs/creator5/klipper.md,
# "Tool alignment"). DRAFT, UNTESTED ON A PRINTER.
#
# Under the build plate of the Creator 5 Pro sits a bowl whose rim trips
# the level board's PD0 when something touches it: stock's level board
# firmware reports PD0 as a virtual pin, its detector on the bowl's LC
# sensor (docs/creator5/tool-alignment.md). Stock aligns its four nozzles
# and the probe pin on it: each one goes into the bowl and touches the rim
# from several directions, a circle through the contacts gives the bowl's
# center as the toolhead sees it, and the centers' differences are the
# offsets. This
# module does the same with Klipper's probing moves, PD0 as the endstop:
#
#   [creator5_tool_align]
#   #enable: False          # no measurement moves anything until True
#   #pin: ^!levelboard:PD0  # the bowl's contact (stock's e_stop pin)
#   #bowl_x: 15.1           # nominal bowl center, T0's nozzle (mm)
#   #bowl_y: 213.6
#   #safe_z: 6              # Z to travel at above the bowl (mm)
#   #z_search: 9            # how far below safe_z a Z touch may go (mm);
#                           # stock's log: nozzles touch at Z ~1.1, the pin
#                           # at ~-1.8, so the default reaches -3
#   #wall_z: 0.6            # above the Z touch, where the rim is touched (mm)
#   #search_radius: 9       # how far out a rim touch may go (mm)
#   #rim_radius: 7.05       # where the rim meets a nozzle or the pin (mm)
#   #rim_tolerance: 0.3     # a fitted radius off by more is refused (mm)
#   #points: 8              # rim touches per circle, evenly around it
#   #passes: 2              # circles; each pass starts at the last center
#   #max_residual: 0.05     # worst contact's distance off the circle (mm)
#   #speed: 5               # touching speed (mm/s)
#   #travel_speed: 50       # moves between touches (mm/s)
#   #retract: 1.0           # back off after a touch (mm)
#   #probe_offset: -13, -4  # nominal pin offset when [probe] has none
#
# TOOL_ALIGN_MEASURE TARGET=T0|T1|T2|T3|PROBE measures the bowl's center for
# the nozzle on the carriage (or the probe pin), with the carriage already
# holding that tool: Z touch at the nominal center, the rim at `points`
# angles at wall_z above it, a least-squares circle (one contact at most
# dropped, the worst, when the circle is off by more than max_residual:
# one bad touch, not a bad circle), a final Z touch at the center.
# TOOL_ALIGN_RESULTS reports the centers and the offsets: each
# nozzle's X/Y/Z relative to T0's (a positive X means that nozzle sees the
# bowl further in X, so its G-code X offset is that much more), and the
# pin's X/Y relative to T0 as a probe offset (x_offset = T0 - pin). No Z
# for the pin: it and a nozzle touch a bowl at different heights by their
# shapes alone. TOOL_ALIGN_SAVE writes them to [save_variables]
# (tool_align_t<n>: [x, y, z], tool_align_probe: [x, y]).
# TOOL_ALIGN_CLEAR forgets this session's measurements.
#
# Refused before anything moves unless: enable is True; X, Y and Z are
# homed; the contact reads open. A touch that finds nothing within its
# distance, a contact already closed before a touch moves, or a circle that
# stays off by more than max_residual is an error, and the measurement
# stops. Choosing a tool is the tool change's job (SELECT_TOOL); this module
# doesn't change tools, and applying the offsets after a change is the
# tool change's too (next).
#
# The defaults are stock's, from its Klipper log of the factory calibration
# on our unit (docs/creator5/tool-alignment.md): the rim touched 0.6 mm
# above the floor touch, the contacts 7.0-7.1 mm from the center for every
# nozzle and the pin, the centers at X 14.9-15.3, Y 213.3-213.9 (the pin at
# X 28.1), floor touches at Z 1.03-1.24 (the pin at -1.82). Stock touches
# +X, +Y, -X, -Y three times each and averages the opposite sides; the
# second pass corrects the chords a first, off-center pass measures short.
# Here the rim is touched at `points` angles and fitted as a circle, whose
# radius is checked against rim_radius. Stock's steps are from its app's
# strings and that log, not from its code. Our own
# code; no Flashforge, klipper-toolchanger or OpenCreator code.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging
import math

TARGETS = ("T0", "T1", "T2", "T3", "PROBE")


class FitError(Exception):
    pass


def fit_circle(points):
    """Least-squares circle through (x, y) points (Kasa's algebraic fit:
    x^2 + y^2 + D x + E y + F = 0). Returns (cx, cy, r, worst), worst the
    largest distance of a point off the circle."""
    n = len(points)
    if n < 3:
        raise FitError("a circle needs at least 3 contacts, got %d" % n)
    sx = sy = sxx = syy = sxy = sz = sxz = syz = 0.
    for x, y in points:
        z = x * x + y * y
        sx += x
        sy += y
        sxx += x * x
        syy += y * y
        sxy += x * y
        sz += z
        sxz += x * z
        syz += y * z
    # Normal equations for D, E, F
    a = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, float(n)]]
    b = [-sxz, -syz, -sz]
    d, e, f = _solve3(a, b)
    cx, cy = -d / 2., -e / 2.
    r2 = cx * cx + cy * cy - f
    if r2 <= 0.:
        raise FitError("the contacts don't lie on a circle")
    r = math.sqrt(r2)
    worst = max(abs(math.hypot(x - cx, y - cy) - r) for x, y in points)
    return cx, cy, r, worst


def _solve3(a, b):
    m = [row[:] + [v] for row, v in zip(a, b)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda i: abs(m[i][col]))
        if abs(m[piv][col]) < 1e-12:
            raise FitError("the contacts are on a line, not a circle")
        m[col], m[piv] = m[piv], m[col]
        for i in range(3):
            if i != col:
                k = m[i][col] / m[col][col]
                for j in range(col, 4):
                    m[i][j] -= k * m[col][j]
    return [m[i][3] / m[i][i] for i in range(3)]


def fit_circle_robust(points, max_residual, max_drop=1, min_points=5):
    """fit_circle, dropping the worst contact while the circle is off by
    more than max_residual, at most max_drop of them and never below
    min_points. Returns (cx, cy, r, worst, dropped)."""
    pts = list(points)
    dropped = []
    while True:
        cx, cy, r, worst = fit_circle(pts)
        if worst <= max_residual:
            return cx, cy, r, worst, dropped
        if len(dropped) >= max_drop or len(pts) <= min_points:
            raise FitError("the contacts are off the circle by %.3f mm"
                           " (at most %.3f)" % (worst, max_residual))
        i = max(range(len(pts)), key=lambda k: abs(
            math.hypot(pts[k][0] - cx, pts[k][1] - cy) - r))
        dropped.append(pts.pop(i))


def rim_targets(cx, cy, radius, points):
    """Where each rim touch heads: `points` directions evenly around."""
    return [(cx + radius * math.cos(2. * math.pi * i / points),
             cy + radius * math.sin(2. * math.pi * i / points))
            for i in range(points)]


def offsets(centers):
    """Offsets from measured bowl centers ({target: (x, y, z)}): each
    nozzle's relative to T0, the pin's as a probe offset (T0 - pin)."""
    if "T0" not in centers:
        return {}
    x0, y0, z0 = centers["T0"]
    out = {}
    for t in ("T1", "T2", "T3"):
        if t in centers:
            x, y, z = centers[t]
            out[t] = (x - x0, y - y0, z - z0)
    if "PROBE" in centers:
        x, y, _ = centers["PROBE"]
        out["PROBE"] = (x0 - x, y0 - y)
    return out


class Creator5ToolAlign:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.gcode = self.printer.lookup_object('gcode')
        self.enable = config.getboolean('enable', False)
        self.bowl = (config.getfloat('bowl_x', 15.1),
                     config.getfloat('bowl_y', 213.6))
        self.safe_z = config.getfloat('safe_z', 6., above=0.)
        self.z_search = config.getfloat('z_search', 9., above=0.)
        self.wall_z = config.getfloat('wall_z', 0.6, above=0.)
        self.search_radius = config.getfloat('search_radius', 9., above=0.)
        self.rim_radius = config.getfloat('rim_radius', 7.05, above=0.)
        self.rim_tolerance = config.getfloat('rim_tolerance', 0.3, above=0.)
        self.points = config.getint('points', 8, minval=5)
        self.passes = config.getint('passes', 2, minval=1)
        self.max_residual = config.getfloat('max_residual', 0.05, above=0.)
        self.speed = config.getfloat('speed', 5., above=0.)
        self.travel_speed = config.getfloat('travel_speed', 50., above=0.)
        self.retract = config.getfloat('retract', 1., above=0.)
        po = config.get('probe_offset', '-13, -4').split(',')
        if len(po) != 2:
            raise config.error("probe_offset: X, Y")
        self.probe_offset_default = (float(po[0]), float(po[1]))
        self.centers = {}
        self.last = {}
        self.endstop = None
        if self.enable:
            ppins = self.printer.lookup_object('pins')
            self.endstop = ppins.setup_pin(
                'endstop', config.get('pin', '^!levelboard:PD0'))
            self.printer.register_event_handler('klippy:mcu_identify',
                                                self._handle_mcu_identify)
        for cmd in ("TOOL_ALIGN_MEASURE", "TOOL_ALIGN_RESULTS",
                    "TOOL_ALIGN_SAVE", "TOOL_ALIGN_CLEAR"):
            self.gcode.register_command(cmd, getattr(self, "cmd_" + cmd),
                                        desc=getattr(self, "help_" + cmd))

    def _handle_mcu_identify(self):
        # A rim touch moves X and Y, a Z touch Z: every kinematic stepper
        # stops on the contact
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        for stepper in kin.get_steppers():
            self.endstop.add_stepper(stepper)

    def _probe_offset(self):
        probe = self.printer.lookup_object('probe', None)
        if probe is not None and hasattr(probe, 'get_offsets'):
            off = probe.get_offsets()
            return (off[0], off[1])
        return self.probe_offset_default

    def _check(self, toolhead):
        if not self.enable:
            raise self.gcode.error(
                "creator5_tool_align: enable is False; nothing moves")
        homed = toolhead.get_status(
            self.printer.get_reactor().monotonic())['homed_axes']
        if any(a not in homed for a in "xyz"):
            raise self.gcode.error("TOOL_ALIGN_MEASURE: home X, Y and Z first")
        if self._contact_closed(toolhead):
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE: the bowl's contact is closed before"
                " anything moved (something touching the rim?)")

    def _contact_closed(self, toolhead):
        return bool(self.endstop.query_endstop(toolhead.get_last_move_time()))

    def _touch(self, toolhead, target, what):
        phoming = self.printer.lookup_object('homing')
        try:
            epos = phoming.probing_move(self.endstop, target, self.speed)
        except self.printer.command_error as e:
            raise self.gcode.error("TOOL_ALIGN_MEASURE: %s: %s" % (what, e))
        return epos

    def _move(self, toolhead, xyz, speed):
        toolhead.manual_move(list(xyz), speed)

    def measure(self, gcmd, target):
        toolhead = self.printer.lookup_object('toolhead')
        self._check(toolhead)
        nominal = list(self.bowl)
        if target == "PROBE":
            # put the pin over the bowl: the toolhead minus the pin's offset
            px, py = self._probe_offset()
            nominal = [nominal[0] - px, nominal[1] - py]
        cx, cy = nominal
        self._move(toolhead, [None, None, self.safe_z], self.travel_speed)
        self._move(toolhead, [cx, cy, None], self.travel_speed)
        z_low = self.safe_z - self.z_search
        circle = None
        for n in range(self.passes):
            ztouch = self._touch(toolhead, [cx, cy, z_low],
                                 "Z touch at %.2f, %.2f" % (cx, cy))[2]
            wz = ztouch + self.wall_z
            self._move(toolhead, [None, None, wz], self.travel_speed)
            contacts = []
            for i, (tx, ty) in enumerate(rim_targets(
                    cx, cy, self.search_radius, self.points)):
                self._move(toolhead, [cx, cy, wz], self.travel_speed)
                epos = self._touch(toolhead, [tx, ty, wz],
                                   "rim touch %d" % (i + 1,))
                contacts.append((epos[0], epos[1]))
                # back off toward the center before the next one
                dx, dy = cx - epos[0], cy - epos[1]
                d = math.hypot(dx, dy) or 1.
                self._move(toolhead, [epos[0] + dx / d * self.retract,
                                      epos[1] + dy / d * self.retract, wz],
                           self.speed)
            try:
                cx, cy, r, worst, dropped = fit_circle_robust(
                    contacts, self.max_residual)
            except FitError as e:
                raise self.gcode.error(
                    "TOOL_ALIGN_MEASURE %s: %s" % (target, e))
            if abs(r - self.rim_radius) > self.rim_tolerance:
                raise self.gcode.error(
                    "TOOL_ALIGN_MEASURE %s: the rim was met %.3f mm from the"
                    " center, expected %.2f +/- %.2f (not the bowl?)"
                    % (target, r, self.rim_radius, self.rim_tolerance))
            circle = (r, worst, len(dropped))
            gcmd.respond_info(
                "%s pass %d: center %.3f, %.3f, radius %.3f, worst contact"
                " %.3f mm off%s" % (target, n + 1, cx, cy, r, worst,
                                    (", %d dropped" % len(dropped))
                                    if dropped else ""))
            self._move(toolhead, [cx, cy, wz], self.travel_speed)
        cz = self._touch(toolhead, [cx, cy, z_low],
                         "final Z touch at %.2f, %.2f" % (cx, cy))[2]
        self._move(toolhead, [None, None, self.safe_z], self.travel_speed)
        self.centers[target] = (cx, cy, cz)
        self.last = {"target": target, "radius": circle[0],
                     "worst": circle[1], "dropped": circle[2]}
        gcmd.respond_info("%s: bowl center %.3f, %.3f, Z %.3f"
                          % (target, cx, cy, cz))
        logging.info("creator5_tool_align: %s center %.4f %.4f %.4f",
                     target, cx, cy, cz)

    help_TOOL_ALIGN_MEASURE = ("Measure the bowl's center for the nozzle on"
                               " the carriage (TARGET=T0..T3) or the probe pin"
                               " (TARGET=PROBE)")

    def cmd_TOOL_ALIGN_MEASURE(self, gcmd):
        target = gcmd.get('TARGET').upper()
        if target not in TARGETS:
            raise gcmd.error("TOOL_ALIGN_MEASURE: TARGET is one of %s"
                             % ", ".join(TARGETS))
        self.measure(gcmd, target)

    help_TOOL_ALIGN_RESULTS = "The measured bowl centers and the offsets"

    def cmd_TOOL_ALIGN_RESULTS(self, gcmd):
        if not self.centers:
            gcmd.respond_info("TOOL_ALIGN_RESULTS: nothing measured yet")
            return
        lines = ["%s: center %.3f, %.3f, Z %.3f" % ((t,) + self.centers[t])
                 for t in TARGETS if t in self.centers]
        off = offsets(self.centers)
        for t in ("T1", "T2", "T3"):
            if t in off:
                lines.append("%s offset from T0: X %+.3f Y %+.3f Z %+.3f"
                             % ((t,) + off[t]))
        if "PROBE" in off:
            lines.append("probe pin: x_offset %.3f y_offset %.3f"
                         % off["PROBE"])
        if "T0" not in self.centers:
            lines.append("(offsets need T0 measured)")
        gcmd.respond_info("\n".join(lines))

    help_TOOL_ALIGN_SAVE = "Save the offsets to [save_variables]"

    def cmd_TOOL_ALIGN_SAVE(self, gcmd):
        off = offsets(self.centers)
        if not off:
            raise gcmd.error("TOOL_ALIGN_SAVE: measure T0 and at least one"
                             " other target first")
        if self.printer.lookup_object('save_variables', None) is None:
            raise gcmd.error("TOOL_ALIGN_SAVE: needs [save_variables]")
        for t, v in sorted(off.items()):
            name = "tool_align_%s" % t.lower()
            # no spaces: G-code parameters can't hold them
            value = "[%s]" % ",".join("%.4f" % x for x in v)
            self.gcode.run_script_from_command(
                "SAVE_VARIABLE VARIABLE=%s VALUE=%s" % (name, value))
        gcmd.respond_info("TOOL_ALIGN_SAVE: saved %s" % ", ".join(sorted(off)))

    help_TOOL_ALIGN_CLEAR = "Forget this session's measurements"

    def cmd_TOOL_ALIGN_CLEAR(self, gcmd):
        self.centers = {}
        self.last = {}
        gcmd.respond_info("TOOL_ALIGN_CLEAR: done")

    def get_status(self, eventtime):
        off = offsets(self.centers)
        return {"enabled": self.enable,
                "centers": {t: list(v) for t, v in self.centers.items()},
                "offsets": {t: list(v) for t, v in off.items()},
                "last": dict(self.last)}


def load_config(config):
    return Creator5ToolAlign(config)
