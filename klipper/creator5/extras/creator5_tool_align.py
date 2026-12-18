# Creator 5 tool alignment with the bowl (docs/creator5/klipper.md,
# "Tool alignment"; our unit's runs in docs/creator5/tool-alignment.md).
#
# Under the build plate of the Creator 5 (and the Pro) sits a bowl on an LC
# sensor that the level board reads: a touch on its rim raises the
# sensor's frequency (docs/creator5/tool-alignment.md). On Kiln's level
# board firmware the touch is creator5_rise_trigger's (the frequency
# counter and trigger_analog, armed before every touch at the rest value
# plus trigger_delta); on stock's firmware it is PD0, a virtual pin whose
# detector stock's firmware runs. Stock aligns its four nozzles
# and the probe pin on it: each one goes into the bowl and touches the rim
# from several directions, a circle through the contacts gives the bowl's
# center as the toolhead sees it, and the centers' differences are the
# offsets. This
# module does the same with Klipper's probing moves:
#
#   [creator5_tool_align]
#   #enable: False          # no measurement moves anything until True
#   #freqcount_mcu: levelboard  # Kiln's level board firmware: the rise
#   #freqcount_mode: frequency  # trigger (creator5_rise_trigger's options:
#   #trigger_delta: 2000        # trigger_delta, rest_time, ...)
#   #trigger_direction: either  # a sideways push lowers the frequency
#   #pin: ^!levelboard:PD0  # without freqcount_mcu: the contact pin
#                           # (stock's e_stop pin, stock's firmware only)
#   #bowl_x: 15.1           # nominal bowl center, a nozzle (mm)
#   #bowl_y: 213.6
#   #probe_bowl_x: 28.1     # nominal bowl center, the probe pin (mm)
#   #probe_bowl_y: 214.0
#   #safe_z: 6              # Z to lower to above the bowl (mm)
#   #z_search: 9            # how far below safe_z a Z touch may go (mm);
#                           # stock's log: nozzles touch at Z ~1.1, the pin
#                           # at ~-1.8, so the default reaches -3
#   #bowl_min_z: -3.5       # lowest Z over the bowl (below position_min)
#   #nozzle_z_min: 0.0      # a nozzle's Z touch searches no lower (mm):
#                           # stock's nozzles met the floor at Z 1.03-1.24,
#                           # and a nozzle hangs ~2.9 mm below the pin
#   #wall_z: 0.6            # above the Z touch, where the rim is touched (mm)
#   #search_radius: 9       # how far out a first-pass rim touch may go (mm);
#                           # later passes, from the fitted center, go to
#                           # rim_radius + 0.6
#   #rim_radius: 7.05       # where the rim meets a nozzle or the pin (mm)
#   #rim_tolerance: 0.3     # a fitted radius off by more is refused (mm)
#   #nozzle_tolerance: 0.1  # a nozzle's radius off the pin's (measured this
#                           # session) by more is refused: clean the tip (mm)
#   #points: 8              # rim touches per circle, evenly around it
#   #passes: 2              # circles; each pass starts at the last center
#   #max_residual: 0.1      # worst contact's distance off the circle (mm)
#   #speed: 5               # touching speed (mm/s)
#   #travel_speed: 50       # moves between touches (mm/s)
#   #retract: 1.0           # back off after a touch (mm)
#   #plate_check_z: -0.6    # the build plate check: how far below Z 0 the
#                           # probe pin probes over the bowl (mm)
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
# pin's X/Y relative to T0 as a probe offset (x_offset = T0 - pin) with
# T0's drop below the pin (T0's floor Z minus the pin's): where T0's
# nozzle meets the bed with Z homed on the pin (a paper test with T3 on
# our unit dragged at Z 3.05 against its bowl drop of 2.995).
# TOOL_ALIGN_SAVE saves them as each measured tool's one offset
# (creator5_nozzle_floor's tool_offset_t<n>: [x, y, z], z the nozzle's
# height, T0's from the pin's measurement): X, Y and Z, whole, replacing
# what any earlier calibration set. A paper test afterward
# (KILN_Z_OFFSET_CALIBRATE) replaces that tool's height, printed cylinders
# afterward its X/Y. The pin's own offset from T0 and T0's drop are kept as
# tool_align_probe.
# TOOL_ALIGN_CLEAR forgets this session's measurements. TOOL_ALIGN_QUERY
# reports the contact (open or closed).
#
# The build plate check: the plate covers the bowl, and Z homes on whatever
# is on the bed. Before the pin's bowl measurement, the pin itself (the
# printer's probe) probes straight down over the bowl's center, from safe_z
# to plate_check_z. The plate off, the bed's cutout is open there and the
# pin meets nothing that high; the plate on, its surface sits at about
# Z 0 and the pin triggers on it, which stops the measurement ("is the
# build plate still on?") with the pin pressed only by its trigger travel.
# A nozzle is measured only after the pin has passed the check since the
# last restart or TOOL_ALIGN_CLEAR: with the plate on, a nozzle would meet
# it about 3 mm above where its search stops.
#
# The bowl sits in a cutout of the bed, below its surface. The toolhead
# travels at its height (raised to safe_z first if lower), lowers to safe_z
# over the bowl, and only then opens creator5_nozzle_floor's bowl zone:
# inside search_radius + 1 mm of the nominal center, moves skip the nozzle
# floor and may go down to bowl_min_z; everywhere else the floor and
# position_min stay. The zone closes when the measurement ends or fails.
#
# Refused before anything moves unless: enable is True; X, Y and Z are
# homed; the carriage holds what is measured (PROBE: every tool in its
# dock; Tn: Tn on the carriage, the others in their docks, by the dock and
# grip switches); creator5_nozzle_floor is loaded; the contact reads open.
# A touch that finds nothing within its distance, a contact already
# closed before a touch moves, or a circle that stays off by more than
# max_residual is an error, and the measurement
# stops. Choosing a tool is the tool change's job (SELECT_TOOL); this module
# doesn't change tools, and applying the offsets after a change is the
# tool change's too (next).
#
# On our unit (2026-12-11, the pin, 3 runs) the rim contacts are off a
# circle in a fixed pattern, up to +/-0.055 mm: the two diagonals where only
# one CoreXY motor moves read 0.09 mm apart in diameter (one motor stopping
# later, or a slightly oval cup; stock's log has Y wider than X). Evenly
# spaced contacts still give the true center when all are kept, so
# max_residual (0.1) is above that pattern and drops only a bad touch.
# The centers repeated within 0.009 mm.
#
# The pin's nominal center is stock's measured one (stock's [probe] y_offset
# of -4 puts it 3.6 mm off, too far for search_radius). The defaults are
# stock's, from its Klipper log of the factory calibration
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
LATER_REACH = 0.6   # mm past rim_radius a later pass's rim touch may go
MIN_TRAVEL = 0.01   # mm a touch must travel before the contact closes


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
        x, y, z = centers["PROBE"]
        out["PROBE"] = (x0 - x, y0 - y, z0 - z)
    return out


def _make_rise(config):
    # Imported here: only Kiln's level board firmware needs it
    from .creator5_rise_trigger import RiseTrigger
    return RiseTrigger(config, "bowl", direction='either')


class Creator5ToolAlign:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.gcode = self.printer.lookup_object('gcode')
        self.enable = config.getboolean('enable', False)
        self.bowl = (config.getfloat('bowl_x', 15.1),
                     config.getfloat('bowl_y', 213.6))
        self.probe_bowl = (config.getfloat('probe_bowl_x', 28.1),
                           config.getfloat('probe_bowl_y', 214.0))
        self.bowl_min_z = config.getfloat('bowl_min_z', -3.5)
        self.nozzle_z_min = config.getfloat('nozzle_z_min', 0.)
        self.safe_z = config.getfloat('safe_z', 6., above=0.)
        self.z_search = config.getfloat('z_search', 9., above=0.)
        self.wall_z = config.getfloat('wall_z', 0.6, above=0.)
        self.search_radius = config.getfloat('search_radius', 9., above=0.)
        self.rim_radius = config.getfloat('rim_radius', 7.05, above=0.)
        self.rim_tolerance = config.getfloat('rim_tolerance', 0.3, above=0.)
        self.nozzle_tolerance = config.getfloat('nozzle_tolerance', 0.1,
                                                above=0.)
        self.points = config.getint('points', 8, minval=5)
        self.passes = config.getint('passes', 2, minval=1)
        self.max_residual = config.getfloat('max_residual', 0.1, above=0.)
        self.speed = config.getfloat('speed', 5., above=0.)
        self.travel_speed = config.getfloat('travel_speed', 50., above=0.)
        self.retract = config.getfloat('retract', 1., above=0.)
        self.plate_check_z = config.getfloat('plate_check_z', -0.6,
                                             maxval=-0.1)
        self.plate_off = False
        self.centers = {}
        self.radii = {}
        self.last = {}
        self.endstop = None
        self.rise = None
        if self.enable:
            if config.get('freqcount_mcu', None) is not None:
                self.rise = self.endstop = _make_rise(config)
            else:
                ppins = self.printer.lookup_object('pins')
                self.endstop = ppins.setup_pin(
                    'endstop', config.get('pin', '^!levelboard:PD0'))
            self.printer.register_event_handler('klippy:mcu_identify',
                                                self._handle_mcu_identify)
        for cmd in ("TOOL_ALIGN_MEASURE", "TOOL_ALIGN_RESULTS",
                    "TOOL_ALIGN_SAVE", "TOOL_ALIGN_CLEAR", "TOOL_ALIGN_QUERY"):
            self.gcode.register_command(cmd, getattr(self, "cmd_" + cmd),
                                        desc=getattr(self, "help_" + cmd))

    def _handle_mcu_identify(self):
        # A rim touch moves X and Y, a Z touch Z: every kinematic stepper
        # stops on the contact
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        for stepper in kin.get_steppers():
            self.endstop.add_stepper(stepper)

    def _switch(self, kind, n):
        obj = self.printer.lookup_object('gcode_button %s_t%d' % (kind, n),
                                         None)
        if obj is None:
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE: no [gcode_button %s_t%d]" % (kind, n))
        return obj.get_status().get('state') == 'PRESSED'

    def _check_carriage(self, target):
        """PROBE: every tool docked; Tn: Tn on the carriage, the rest
        docked"""
        want = None if target == "PROBE" else int(target[1])
        for n in range(4):
            dock, grip = self._switch('dock', n), self._switch('grip', n)
            if n == want:
                if not grip or dock:
                    raise self.gcode.error(
                        "TOOL_ALIGN_MEASURE %s: T%d isn't on the carriage"
                        " (SELECT_TOOL T=%d first)" % (target, n, n))
            elif grip or not dock:
                raise self.gcode.error(
                    "TOOL_ALIGN_MEASURE %s: T%d must be in its dock%s"
                    % (target, n, " (the pin is measured with the carriage"
                       " empty)" if want is None else ""))

    def _check(self, toolhead, target):
        if not self.enable:
            raise self.gcode.error(
                "creator5_tool_align: enable is False; nothing moves")
        homed = toolhead.get_status(
            self.printer.get_reactor().monotonic())['homed_axes']
        if any(a not in homed for a in "xyz"):
            raise self.gcode.error("TOOL_ALIGN_MEASURE: home X, Y and Z first")
        self._check_carriage(target)
        if target == "PROBE" and getattr(self.printer.lookup_object(
                'probe', None), 'mcu_probe', None) is None:
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE PROBE: no probe pin to check that the"
                " build plate is off")
        if target != "PROBE" and not self.plate_off:
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE %s: measure TARGET=PROBE first: it"
                " checks that the build plate is off" % (target,))
        if self.printer.lookup_object('creator5_nozzle_floor', None) is None:
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE: needs [creator5_nozzle_floor]")
        # The rise trigger checks before every touch (arm)
        if self.rise is None and self._contact_closed(toolhead):
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE: the bowl's contact is closed before"
                " anything moved (something touching the rim?)")

    def _contact_closed(self, toolhead):
        return bool(self.endstop.query_endstop(toolhead.get_last_move_time()))

    def _touch(self, toolhead, target, what):
        # Klipper's own "triggered prior to movement" check needs every
        # attached stepper to move, and a touch moves Z or X/Y, never all:
        # the contact must read open before the touch, and the touch must
        # travel before it closes
        if self.rise is not None:
            # Rest measured with the toolhead still; refused while the
            # rim still reads pressed
            self.rise.arm("TOOL_ALIGN_MEASURE: %s" % (what,))
        elif self._contact_closed(toolhead):
            raise self.gcode.error("TOOL_ALIGN_MEASURE: %s: the contact is"
                                   " closed before the touch" % (what,))
        start = toolhead.get_position()[:3]
        phoming = self.printer.lookup_object('homing')
        try:
            epos = phoming.probing_move(self.endstop, target, self.speed,
                                        check_movement=False)
        except self.printer.command_error as e:
            raise self.gcode.error("TOOL_ALIGN_MEASURE: %s: %s" % (what, e))
        travel = math.sqrt(sum((epos[i] - start[i]) ** 2 for i in range(3)))
        if travel < MIN_TRAVEL:
            raise self.gcode.error("TOOL_ALIGN_MEASURE: %s: the contact closed"
                                   " as the touch started" % (what,))
        return epos

    def _move(self, toolhead, xyz, speed):
        toolhead.manual_move(list(xyz), speed)

    def measure(self, gcmd, target):
        toolhead = self.printer.lookup_object('toolhead')
        self._check(toolhead, target)
        cx, cy = self.probe_bowl if target == "PROBE" else self.bowl
        # Travel at the bed's height (at least safe_z), then lower over the
        # bowl
        if toolhead.get_position()[2] < self.safe_z:
            self._move(toolhead, [None, None, self.safe_z], self.travel_speed)
        self._move(toolhead, [cx, cy, None], self.travel_speed)
        self._move(toolhead, [None, None, self.safe_z], self.travel_speed)
        floor = self.printer.lookup_object('creator5_nozzle_floor')
        with floor.bowl_zone(cx, cy, self.search_radius + 1., self.bowl_min_z):
            if target == "PROBE":
                self._plate_check(gcmd, toolhead, cx, cy)
            if self.rise is not None:
                self.rise.start_session()
            try:
                cx, cy, cz, circle = self._measure_in_bowl(
                    gcmd, toolhead, target, cx, cy)
            except self.printer.command_error:
                # Out of the bowl before the zone closes (a nozzle down in
                # it sits below the floor); straight up is always clear
                if not self.printer.is_shutdown():
                    try:
                        self._move(toolhead, [None, None, self.safe_z],
                                   self.travel_speed)
                    except self.printer.command_error as e:
                        logging.info("creator5_tool_align: no lift after"
                                     " the error: %s", e)
                raise
            finally:
                if self.rise is not None:
                    self.rise.end_session()
        self.centers[target] = (cx, cy, cz)
        self.radii[target] = circle[0]
        self.last = {"target": target, "radius": circle[0],
                     "worst": circle[1], "dropped": circle[2]}
        gcmd.respond_info("%s: bowl center %.3f, %.3f, Z %.3f"
                          % (target, cx, cy, cz))
        logging.info("creator5_tool_align: %s center %.4f %.4f %.4f",
                     target, cx, cy, cz)

    def _plate_check(self, gcmd, toolhead, cx, cy):
        """The pin probes down over the bowl to plate_check_z: a trigger
        means something covers the bowl (the build plate)"""
        self.plate_off = False
        probe = self.printer.lookup_object('probe', None)
        mcu_probe = getattr(probe, 'mcu_probe', None)
        if mcu_probe is None:
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE PROBE: no probe pin to check that the"
                " build plate is off")
        speed = probe.get_probe_params()['probe_speed']
        rise = getattr(mcu_probe, 'rise', None)
        if rise is not None:
            rise.start_session()
        triggered = None
        try:
            if rise is not None:
                rise.arm("TOOL_ALIGN_MEASURE PROBE: build plate check")
            phoming = self.printer.lookup_object('homing')
            try:
                triggered = phoming.probing_move(
                    mcu_probe, [cx, cy, self.plate_check_z], speed,
                    check_movement=False)[2]
            except self.printer.command_error as e:
                if "No trigger" not in str(e):
                    raise
        finally:
            if rise is not None:
                rise.end_session()
        self._move(toolhead, [None, None, self.safe_z], self.travel_speed)
        if triggered is not None:
            raise self.gcode.error(
                "TOOL_ALIGN_MEASURE PROBE: the probe pin met something at"
                " Z %.2f over the bowl, where the bed should be open: is the"
                " build plate still on? Take it off (and anything else on"
                " the bed), then start again" % (triggered,))
        self.plate_off = True
        gcmd.respond_info("Build plate check: the bowl is open (the pin met"
                          " nothing down to Z %.1f)" % (self.plate_check_z,))

    def _check_radius(self, target, r):
        """The rim's radius as this target met it: near rim_radius, and a
        nozzle's near the pin's from this session. Filament on a nozzle's
        tip touches the floor first and puts the rim touches higher up the
        wall: wider (seen on our unit, 2026-12-11: T0 with ooze 7.42, clean
        nozzles and the pin 7.07-7.09)."""
        nozzle = target != "PROBE"
        if nozzle and "PROBE" in self.radii:
            ref, tol, what = (self.radii["PROBE"], self.nozzle_tolerance,
                              "the pin's")
        else:
            ref, tol, what = self.rim_radius, self.rim_tolerance, "expected"
        if abs(r - ref) <= tol:
            return
        hint = ("clean the nozzle tip (heat it, wipe the filament off, let it"
                " cool) and measure again" if nozzle else "not the bowl?")
        raise self.gcode.error(
            "TOOL_ALIGN_MEASURE %s: the rim was met %.3f mm from the center,"
            " %s %.3f +/- %.2f: %s" % (target, r, what, ref, tol, hint))

    def _measure_in_bowl(self, gcmd, toolhead, target, cx, cy):
        z_low = max(self.safe_z - self.z_search, self.bowl_min_z)
        if target != "PROBE":
            z_low = max(z_low, self.nozzle_z_min)
        circle = None
        for n in range(self.passes):
            ztouch = self._touch(toolhead, [cx, cy, z_low],
                                 "Z touch at %.2f, %.2f" % (cx, cy))[2]
            logging.info("creator5_tool_align: %s pass %d Z touch at %.4f,"
                         " %.4f: %.4f", target, n + 1, cx, cy, ztouch)
            wz = ztouch + self.wall_z
            self._move(toolhead, [None, None, wz], self.travel_speed)
            contacts = []
            # After the first pass the start is the fitted center: search
            # only a little past the rim, so a contact that never closes
            # pushes the bowl little
            reach = (self.search_radius if n == 0 else
                     min(self.search_radius, self.rim_radius + LATER_REACH))
            for i, (tx, ty) in enumerate(rim_targets(
                    cx, cy, reach, self.points)):
                self._move(toolhead, [cx, cy, wz], self.travel_speed)
                epos = self._touch(toolhead, [tx, ty, wz],
                                   "rim touch %d" % (i + 1,))
                contacts.append((epos[0], epos[1]))
                logging.info("creator5_tool_align: %s pass %d rim %d toward"
                             " %.1f deg: %.4f, %.4f", target, n + 1, i + 1,
                             360. * i / self.points, epos[0], epos[1])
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
            self._check_radius(target, r)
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
        return cx, cy, cz, circle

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
            lines.append("probe pin: x_offset %.3f y_offset %.3f; T0's"
                         " nozzle %.3f below it" % off["PROBE"])
        if "T0" not in self.centers:
            lines.append("(offsets need T0 measured)")
        lines.append("The bowl is measured with the build plate off: home Z"
                     " again once the plate is back on")
        gcmd.respond_info("\n".join(lines))

    help_TOOL_ALIGN_SAVE = "Save the offsets to [save_variables]"

    def cmd_TOOL_ALIGN_SAVE(self, gcmd):
        name = "TOOL_ALIGN_SAVE"
        off = offsets(self.centers)
        if not off:
            raise gcmd.error("%s: measure T0 and at least one other target"
                             " first" % (name,))
        if self.printer.lookup_object('save_variables', None) is None:
            raise gcmd.error("%s: needs [save_variables]" % (name,))
        floor = self.printer.lookup_object('creator5_nozzle_floor', None)
        if floor is None or not hasattr(floor, 'set_tool_offset'):
            raise gcmd.error("%s: needs [creator5_nozzle_floor]" % (name,))
        # One offset per tool (creator5_nozzle_floor): the bowl sets X, Y
        # and Z of each tool measured, whole. T0 is the reference (X/Y 0);
        # its height comes from the pin's measurement (else T0's saved
        # one), the other tools' from T0's plus their Z from T0
        if "PROBE" in off:
            t0_z = off["PROBE"][2]
        else:
            t0 = floor.tool_offset(0)
            t0_z = t0[2] if t0 is not None else None
        new = {0: (0., 0., t0_z)}
        for n in (1, 2, 3):
            t = "T%d" % (n,)
            if t in off:
                x, y, z = off[t]
                new[n] = (x, y, None if t0_z is None else t0_z + z)
        # Every value in range before anything is saved
        for n, (x, y, z) in sorted(new.items()):
            if z is not None and not floor.drop_ok(z):
                raise gcmd.error("%s: T%d height Z %.3f outside %.1f..%.1f"
                                 " mm (not the bowl?), nothing saved"
                                 % (name, n, z, floor.min_drop,
                                    floor.max_drop))
            if not floor.xy_offset_ok(x, y):
                raise gcmd.error("%s: T%d X %+.3f Y %+.3f outside +-%.1f mm,"
                                 " nothing saved" % (name, n, x, y,
                                                     floor.xy_offset_max))
        if "PROBE" in off:
            # The pin's own offset from T0 and T0's drop below it: a record
            # of the measurement (the probe's x_offset/y_offset)
            self.gcode.run_script_from_command(
                "SAVE_VARIABLE VARIABLE=tool_align_probe VALUE=[%s]"
                % ",".join("%.4f" % v for v in off["PROBE"]))
        lines = []
        for n, (x, y, z) in sorted(new.items()):
            floor.set_tool_offset(n, x=x, y=y, z=z, what=name)
            lines.append("T%d X %+.3f Y %+.3f%s" % (
                n, x, y, "" if z is None else " Z %.3f" % (z,)))
        gcmd.respond_info(
            "%s: saved as each tool's offset, replacing what any earlier"
            " calibration set: %s%s" % (
                name, "; ".join(lines), "" if t0_z is not None else
                " (no heights: measure the pin, TARGET=PROBE, for them)"))

    help_TOOL_ALIGN_QUERY = "Report the bowl's contact (open or closed)"

    def cmd_TOOL_ALIGN_QUERY(self, gcmd):
        if self.endstop is None:
            raise gcmd.error("creator5_tool_align: enable is False")
        if self.rise is not None:
            self.rise.start_session()
            try:
                now = self.rise.rest_value()
            finally:
                self.rise.end_session()
            trig = self.rise.describe_trigger()
            gcmd.respond_info("bowl: %.0f Hz now%s" % (
                now, "" if trig is None else ", %s (trigger %s)"
                % ("closed" if self.rise.is_pressed(now) else "open", trig)))
            return
        toolhead = self.printer.lookup_object('toolhead')
        gcmd.respond_info("bowl contact: %s" % (
            "closed" if self._contact_closed(toolhead) else "open"))

    help_TOOL_ALIGN_CLEAR = "Forget this session's measurements"

    def cmd_TOOL_ALIGN_CLEAR(self, gcmd):
        self.plate_off = False
        self.centers = {}
        self.radii = {}
        self.last = {}
        gcmd.respond_info("TOOL_ALIGN_CLEAR: done")

    def get_status(self, eventtime):
        off = offsets(self.centers)
        status = {"enabled": self.enable,
                  "centers": {t: list(v) for t, v in self.centers.items()},
                  "offsets": {t: list(v) for t, v in off.items()},
                  "last": dict(self.last)}
        if self.rise is not None:
            status.update(self.rise.get_status())
        return status


def load_config(config):
    return Creator5ToolAlign(config)
