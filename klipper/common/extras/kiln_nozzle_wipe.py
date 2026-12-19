# Kiln's nozzle wipe: an owner's wiper of any kind and place (a silicone
# or rubber strip, a brush, the bed's edge), set up with a guided step and
# used by the printer's macros after a purge (docs/layers.md,
# "Capabilities": nozzle.clean). DRAFT: not yet run on a printer.
#
# Wipers are owner add-ons: where one sits and what it is differs from one
# printer to the next. The owner sets it up with the setup wizard's "Nozzle
# wiper" step, which the menu item NOZZLE_WIPER_SETUP (the printer's macro:
# SETUP_WIZARD_STEP STEP=wiper) also runs on its own, never by editing a
# file:
#
#   1. the kind: silicone (a strip), brush, bed edge, or no wiper (removes
#      one set up before);
#   2. jog the nozzle (buttons: X, Y, the step size) over where the stroke
#      starts, at travel_z, and confirm; then over where it ends;
#   3. at the start, lower it (buttons: down, up, the step size) until the
#      tip just touches, and confirm: the wipe height is that, less the
#      kind's press (silicone 0.3 mm, brush 1 mm, bed edge 0);
#   4. a test wipe as often as wanted, then Save (variables.cfg, variable)
#      or Start over.
#
# Every move the step makes is checked first: inside the axis limits,
# outside every keep_out area, never below z_min; a refused move is said
# and nothing moves. Positions are the nozzle's (G-code coordinates with
# the tool's offsets), so on a tool changer every tool's nozzle meets the
# wiper at the same place.
#
# The printer's config gives only what the printer knows:
#
#   [kiln_nozzle_wipe]
#   #prepare_gcode:       # before the setup: home, put a tool on (the
#   #                     # printer's way); default G28 when not homed
#   #travel_gcode:        # the printer's safe way to another X/Y ({x},
#   #                     # {y}, {speed} in mm/min); default one straight G1
#   #keep_out:            # areas the toolhead must not enter, one per line:
#   #                     # x0, y0, x1, y1 (toolhead coordinates, mm)
#   #travel_z: 10        # the height it travels and jogs at (mm)
#   #z_min: 0             # the setup never goes lower (mm)
#   #travel_speed: 100    # mm/s
#   #jog_speed:           # mm/s for the setup step's X/Y jog buttons;
#   #                     # default travel_speed
#   #speed: 50            # mm/s along the strokes
#   #z_speed: 5           # mm/s up and down
#   #after_purge: True    # the printer's macros wipe after each purge
#   #                     # (default; KILN_NOZZLE_WIPER AUTO= overrides it)
#   #variable: nozzle_wiper   # the save_variables key (AUTO=: <variable>_auto)
#
#   KILN_NOZZLE_WIPE [PLAN=1]   with a wiper set up: lifts to travel_z
#       (never lowers on the way there), travels to the start
#       (travel_gcode), goes down to the wipe height at z_speed, makes the
#       strokes, lifts back; the G-code state as it was. Refused unless X,
#       Y and Z are homed, every point is inside the axis limits and
#       outside keep_out, and (with [kiln_tools]) a tool is in use. PLAN=1
#       lists the moves and makes none. No wiper: a console line, nothing
#       moves.
#
#   KILN_NOZZLE_WIPER [KIND=silicone|brush|bed_edge|none] [X=] [Y=] [Z=]
#       [DIRECTION=x|-x|y|-y] [LENGTH=] [STROKES=] [STEP=] [AUTO=0|1]
#       the wiper's settings without the guided step (a screen setting, the
#       console). No parameters: shows them. Fields change the saved
#       wiper (a new one needs KIND, X, Y, Z, DIRECTION and LENGTH; STROKES
#       and STEP default to the kind's). Until every field is given they
#       are kept (not saved, lost at a restart) and the reply lists what is
#       still missing; then every stroke point is checked against the axis
#       limits and keep_out (with the tool's offset in use now) and Z
#       against z_min, and saved. Nothing moves but FIND=. KIND=none
#       removes it. AUTO=0/1: the wipe after each purge off/on, saved.
#       HERE=START|END|TOUCH takes a field from where the nozzle is now
#       (jogged there from the screen or console; X, Y, Z homed, a tool
#       on): START its X/Y, END the direction and length from the start,
#       TOUCH the wipe height (the tip touching, less the kind's press).
#       One HERE= per command: jog, HERE=START, jog, HERE=END, lower,
#       HERE=TOUCH.
#       FIND=START|END: with the motors off (M84) and the head pushed by
#       hand until the nozzle is over the stroke's start or end, homes X and
#       Y and takes the nozzle's X/Y from the steps each motor made to its
#       endstop (a tool on, X and Y not homed). X homes first, then Y. The
#       height still needs Z= or HERE=TOUCH (with Z homed).
#
# Status printer.kiln_nozzle_wipe: ready (a wiper is set up), after_purge
# (the wipe after each purge is on), wiper (kind, x, y, z, direction,
# length, strokes, step) or None, wiper_error (why the wiper saved in
# variables.cfg was not used at start, until one is set up or removed) or
# None.
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import ast
import logging

# kind: (strokes, step between strokes, press below the touch height)
KINDS = {'silicone': (2, 0., .3), 'brush': (6, 1., 1.),
         'bed_edge': (2, 0., 0.)}
KIND_LABELS = (("Silicone or rubber strip", "silicone"),
               ("Brush", "brush"), ("Bed edge", "bed_edge"))
DIRECTIONS = {'x': (1., 0.), '-x': (-1., 0.), 'y': (0., 1.),
              '-y': (0., -1.)}
MIN_LENGTH, MAX_LENGTH = 2., 50.
XY_STEPS = (10., 1., .1)
Z_STEPS = (2., .5, .1)
# the setup's jog: answer key -> (axis, sign)
JOG_XY = {'xm': ('x', -1.), 'xp': ('x', 1.), 'ym': ('y', -1.),
          'yp': ('y', 1.)}
JOG_Z = {'zm': ('z', -1.), 'zp': ('z', 1.)}


def wiper_points(w):
    """The wipe's path from its start: [(x, y), ...]. A brush's strokes
    are rows side by side (step apart, to the left of the direction)."""
    dx, dy = DIRECTIONS[w['direction']]
    sx, sy = -dy, dx
    pts = [(w['x'], w['y'])]
    for i in range(w['strokes']):
        if w['step'] and i:
            px, py = pts[-1]
            pts.append((px + sx * w['step'], py + sy * w['step']))
        along = w['length'] if i % 2 == 0 else 0.
        side = w['step'] * i
        pts.append((w['x'] + dx * along + sx * side,
                    w['y'] + dy * along + sy * side))
    return pts


def wiper_fields(w):
    """(a saved wiper's fields, None), or (None, why it isn't one)"""
    if not isinstance(w, dict):
        return None, "not a wiper's fields"
    missing = [k for k in ('kind', 'x', 'y', 'z', 'direction', 'length',
                           'strokes', 'step') if k not in w]
    if missing:
        return None, "%s missing" % (", ".join(missing),)
    if w['kind'] not in KINDS:
        return None, "unknown kind '%s' (%s)" % (w['kind'],
                                                 ", ".join(sorted(KINDS)))
    if w['direction'] not in DIRECTIONS:
        return None, "unknown direction '%s' (%s)" % (
            w['direction'], ", ".join(sorted(DIRECTIONS)))
    out = {'kind': w['kind'], 'direction': w['direction']}
    try:
        for key in ('x', 'y', 'z', 'length', 'step'):
            out[key] = float(w[key])
        key = 'strokes'
        out['strokes'] = int(w['strokes'])
    except (TypeError, ValueError):
        return None, "%s is not a number" % (key,)
    if not MIN_LENGTH <= out['length'] <= MAX_LENGTH:
        return None, "stroke length %g mm is outside %g-%g mm" % (
            out['length'], MIN_LENGTH, MAX_LENGTH)
    if not 1 <= out['strokes'] <= 20:
        return None, "%d strokes is outside 1-20" % (out['strokes'],)
    if not 0. <= out['step'] <= 5.:
        return None, "step %g mm is outside 0-5 mm" % (out['step'],)
    return out, None


def check_wiper(w):
    """A saved wiper's fields, or None when it isn't one"""
    return wiper_fields(w)[0]


class KilnNozzleWipe:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.prepare_gcode = config.get('prepare_gcode', '')
        self.travel_gcode = config.get('travel_gcode', '')
        self.keep_out = []
        for line in config.get('keep_out', '').splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                x0, y0, x1, y1 = [float(v) for v in line.split(',')]
            except ValueError:
                raise config.error("kiln_nozzle_wipe: keep_out '%s' is not"
                                   " x0, y0, x1, y1" % (line,))
            self.keep_out.append((min(x0, x1), min(y0, y1),
                                  max(x0, x1), max(y0, y1)))
        self.travel_z = config.getfloat('travel_z', 10.)
        self.z_min = config.getfloat('z_min', 0.)
        if self.z_min > self.travel_z - 2.:
            raise config.error("kiln_nozzle_wipe: z_min must be at least"
                               " 2 mm under travel_z")
        self.travel_speed = config.getfloat('travel_speed', 100., above=0.)
        self.jog_speed = config.getfloat('jog_speed', self.travel_speed,
                                         above=0.)
        self.speed = config.getfloat('speed', 50., above=0., maxval=300.)
        self.z_speed = config.getfloat('z_speed', 5., above=0., maxval=20.)
        self.after_purge = config.getboolean('after_purge', True)
        self.variable = config.get('variable', 'nozzle_wiper')
        self.wiper = None
        # why the wiper saved in variables.cfg was not used, or None
        self.wiper_error = None
        self.draft = None
        self._finding = None
        self.setup = None
        self.printer.register_event_handler("homing:home_rails_begin",
                                            self._homing_begin)
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.gcode.register_command('KILN_NOZZLE_WIPE', self.cmd_WIPE,
                                    desc=self.cmd_WIPE_help)
        self.gcode.register_command('KILN_NOZZLE_WIPER', self.cmd_WIPER,
                                    desc=self.cmd_WIPER_help)

    def _handle_connect(self):
        sv = self.printer.lookup_object('save_variables', None)
        saved = None
        if sv is not None:
            saved = getattr(sv, 'allVariables', {}).get(self.variable)
        why = None
        if isinstance(saved, str):
            try:
                saved = ast.literal_eval(saved)
            except (ValueError, SyntaxError):
                why = "unreadable text"
        if why is None and saved is not None:
            self.wiper, why = wiper_fields(saved)
        if why is not None:
            self.wiper = None
            self.wiper_error = why
            logging.info("kiln_nozzle_wipe: %s in variables.cfg is not a"
                         " wiper (%s); none used", self.variable, why)
        auto = None
        if sv is not None:
            auto = getattr(sv, 'allVariables', {}).get(
                self.variable + '_auto')
        if auto in (0, 1):
            self.after_purge = bool(auto)
        setup = self.printer.lookup_object('kiln_setup', None)
        if setup is not None and hasattr(setup, 'register_step') and \
                setup.register_step("wiper", "Nozzle wiper", self._step,
                                    kiln=True):
            self.setup = setup

    # Positions and checks
    def _status(self):
        now = self.reactor.monotonic()
        th = self.printer.lookup_object('toolhead').get_status(now)
        gm = self.printer.lookup_object('gcode_move').get_status(now)
        return th, gm

    def _ready_to_move(self, error):
        th, gm = self._status()
        if any(a not in th['homed_axes'] for a in 'xyz'):
            raise error("home X, Y and Z first")
        tools = self.printer.lookup_object('kiln_tools', None)
        if tools is not None and tools.mounted() < 0:
            raise error("no tool in use: put one on first")
        return th, gm

    def _why_not(self, th, gm, a, b):
        """None when the straight move a -> b (nozzle x, y, z) is allowed,
        else why not"""
        o = gm['homing_origin']
        lo, hi = th['axis_minimum'], th['axis_maximum']
        for (x, y, z) in (a, b):
            for name, v, mn, mx in (('X', x + o.x, lo.x, hi.x),
                                    ('Y', y + o.y, lo.y, hi.y),
                                    ('Z', z + o.z, lo.z, hi.z)):
                if not mn <= v <= mx:
                    return "%s %.2f is outside %.1f-%.1f" % (name, v, mn, mx)
        length = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
        n = max(1, int(length / .5))
        for i in range(n + 1):
            x = a[0] + (b[0] - a[0]) * i / n + o.x
            y = a[1] + (b[1] - a[1]) * i / n + o.y
            for (x0, y0, x1, y1) in self.keep_out:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    return ("X %.1f Y %.1f is in a keep-out area (%g, %g -"
                            " %g, %g)" % (x, y, x0, y0, x1, y1))
        return None

    # The wipe
    def plan(self, w, current_z):
        """The wipe's moves as G-code lines"""
        lift = max(current_z, self.travel_z)
        travel = self.travel_speed * 60.
        lines = ["G90", "G1 Z%.3f F%.0f" % (lift, self.z_speed * 60.)]
        if self.travel_gcode:
            lines.append(self.travel_gcode.format(x=w['x'], y=w['y'],
                                                  speed=travel))
        else:
            lines.append("G1 X%.3f Y%.3f F%.0f" % (w['x'], w['y'], travel))
        lines.append("G1 Z%.3f F%.0f" % (w['z'], self.z_speed * 60.))
        for px, py in wiper_points(w)[1:]:
            lines.append("G1 X%.3f Y%.3f F%.0f" % (px, py, self.speed * 60.))
        lines.append("G1 Z%.3f F%.0f" % (lift, self.z_speed * 60.))
        return lines

    def _wipe_lines(self, w, error):
        th, gm = self._ready_to_move(error)
        pts = wiper_points(w)
        z = gm['gcode_position'].z
        lift = max(z, self.travel_z)
        why = self._why_not(th, gm, (pts[0][0], pts[0][1], lift),
                            (pts[0][0], pts[0][1], w['z']))
        for a, b in zip(pts, pts[1:]):
            why = why or self._why_not(th, gm, (a[0], a[1], w['z']),
                                       (b[0], b[1], w['z']))
        if why:
            raise error("the wipe can't run: %s" % (why,))
        return self.plan(w, z)

    def _run_wipe(self, w, error):
        lines = self._wipe_lines(w, error)
        self.gcode.run_script_from_command(
            "SAVE_GCODE_STATE NAME=_kiln_nozzle_wipe\n%s\n"
            "RESTORE_GCODE_STATE NAME=_kiln_nozzle_wipe MOVE=0"
            % ("\n".join(lines),))

    def _no_wiper(self):
        """Why no wiper is used, for a console reply"""
        if self.wiper_error is None:
            return ("no wiper set up (the setup wizard's Nozzle wiper step,"
                    " NOZZLE_WIPER_SETUP)")
        return ("the wiper saved in variables.cfg (%s) was not used: %s."
                " Set it up again with NOZZLE_WIPER_SETUP or"
                " KILN_NOZZLE_WIPER" % (self.variable, self.wiper_error))

    cmd_WIPE_help = ("Wipe the nozzle on the wiper set up with"
                     " NOZZLE_WIPER_SETUP; PLAN=1 lists the moves only")

    def cmd_WIPE(self, gcmd):
        if self.wiper is None:
            gcmd.respond_info("KILN_NOZZLE_WIPE: " + self._no_wiper())
            return

        def error(msg):
            return gcmd.error("KILN_NOZZLE_WIPE: " + msg)
        if gcmd.get_int('PLAN', 0):
            lines = self._wipe_lines(self.wiper, error)
            gcmd.respond_info("KILN_NOZZLE_WIPE (%s) would run:\n%s"
                              % (self.wiper['kind'], "\n".join(lines)))
            return
        self._run_wipe(self.wiper, error)

    # The setup step (the wizard's, and NOZZLE_WIPER_SETUP's)
    def _error(self, msg):
        return self.printer.command_error("Nozzle wiper: " + msg)

    def _pos(self):
        p = self._status()[1]['gcode_position']
        return p.x, p.y, p.z

    def _move(self, s, target, speed):
        """One checked straight move to target (x, y, z); False (said on
        the screen) when refused"""
        th, gm = self._ready_to_move(self._error)
        why = self._why_not(th, gm, self._pos(), target)
        if why:
            s.status("Not moved: %s" % (why,))
            return False
        s.run_gcode("G90\nG1 X%.3f Y%.3f Z%.3f F%.0f" % (
            target[0], target[1], target[2], speed * 60.))
        return True

    def _lift(self, s):
        x, y, z = self._pos()
        if z < self.travel_z:
            self._move(s, (x, y, self.travel_z), self.z_speed)

    def _jog(self, s, title, text, axes):
        steps = XY_STEPS if axes == 'xy' else Z_STEPS
        size = steps[0] if axes == 'xy' else steps[1]
        jog = JOG_XY if axes == 'xy' else JOG_Z
        while True:
            x, y, z = self._pos()
            if axes == 'xy':
                buttons = [("X -", "xm"), ("X +", "xp"), ("Y -", "ym"),
                           ("Y +", "yp")]
            else:
                buttons = [("Down", "zm"), ("Up", "zp")]
            buttons += [("Step %g mm" % (size,), "size"),
                        ("Here", "here", "primary")]
            ans = s.ask(title, list(text) + [
                "Nozzle at X %.1f Y %.1f Z %.2f, step %g mm"
                % (x, y, z, size)], buttons, prompt="wiper_jog")
            if ans == 'here':
                return x, y, z
            if ans == 'size':
                size = steps[(steps.index(size) + 1) % len(steps)]
                continue
            axis, sign = jog[ans]
            target = [x, y, z]
            i = 'xyz'.index(axis)
            target[i] += sign * size
            if axis == 'z' and target[2] < self.z_min:
                s.status("Not moved: Z %.2f is under z_min %.2f"
                         % (target[2], self.z_min))
                continue
            self._move(s, tuple(target),
                       self.z_speed if axis == 'z' else self.jog_speed)

    def _step(self, params):
        s = self.setup
        th, gm = self._status()
        if self.prepare_gcode:
            s.status("Getting ready")
            s.run_gcode(self.prepare_gcode)
        elif any(a not in th['homed_axes'] for a in 'xyz'):
            s.home()
        self._ready_to_move(self._error)
        kind = s.ask("Nozzle wiper", [
            "What does this printer have to wipe the nozzle on? The nozzle"
            " then goes where you tell it, step by step."],
            [(label, key) for label, key in KIND_LABELS]
            + [("No wiper", "none", "secondary")])
        if kind == 'none':
            self._save(s, None)
            s.result("no wiper")
            s.step_done("No wiper: purges end without a wipe")
            return
        strokes, step, press = KINDS[kind]
        x, y, _ = self._pos()
        if not self._move(s, (x, y, self.travel_z), self.z_speed):
            raise self._error("can't go to Z %g here" % (self.travel_z,))
        if self.wiper is not None:
            # From the wiper set up before
            s.run_gcode(self.plan(dict(self.wiper, z=self.travel_z),
                                  self._pos()[2])[2])
        x0, y0, _ = self._jog(s, "Start of the wipe", [
            "Move the nozzle over where the wipe starts (it stays %g mm"
            " up)." % (self.travel_z,)], 'xy')
        x1, y1, _ = self._jog(s, "End of the wipe", [
            "Now over where one stroke ends: straight along X or Y."], 'xy')
        dx, dy = x1 - x0, y1 - y0
        if abs(dx) >= abs(dy):
            direction, length = ('x' if dx > 0 else '-x'), abs(dx)
        else:
            direction, length = ('y' if dy > 0 else '-y'), abs(dy)
        if not MIN_LENGTH <= length <= MAX_LENGTH:
            raise self._error("the stroke is %.1f mm; %g to %g mm"
                              % (length, MIN_LENGTH, MAX_LENGTH))
        self._lift(s)
        if not self._move(s, (x0, y0, self._pos()[2]), self.travel_speed):
            raise self._error("can't go back to the start")
        _, _, touch = self._jog(s, "Wipe height", [
            "Lower the nozzle slowly until its tip just touches the wiper."
            " The wipe runs %g mm lower." % (press,)], 'z')
        self._lift(s)
        w = {'kind': kind, 'x': x0, 'y': y0,
             'z': max(touch - press, self.z_min), 'direction': direction,
             'length': round(length, 2), 'strokes': strokes, 'step': step}
        while True:
            ans = s.ask("Test the wipe", [
                "%s: %g mm along %s from X %.1f Y %.1f at Z %.2f, %d"
                " strokes." % (dict((k, l) for l, k in KIND_LABELS)[kind],
                               w['length'], w['direction'], w['x'], w['y'],
                               w['z'], w['strokes'])],
                [("Test wipe", "test"), ("Save", "save", "primary"),
                 ("Start over", "again")])
            if ans == 'again':
                return self._step(params)
            if ans == 'save':
                break
            s.status("Test wipe")
            self._run_wipe(w, self._error)
        self._save(s, w)
        s.result("%s at X %.1f Y %.1f Z %.2f" % (kind, w['x'], w['y'],
                                                 w['z']))
        s.step_done("Wiper saved: purges end with a wipe")

    def _save(self, s, w):
        self.wiper, self.wiper_error, self.draft = w, None, None
        s.run_gcode("SAVE_VARIABLE VARIABLE=%s VALUE=\"%r\""
                    % (self.variable, w))

    # Settings without the guided step
    def _describe(self):
        w = self.wiper
        if w is None:
            text = self._no_wiper()
        else:
            text = ("%s at X %.2f Y %.2f Z %.2f, %s %.1f mm, %d stroke%s%s"
                    % (w['kind'], w['x'], w['y'], w['z'], w['direction'],
                       w['length'], w['strokes'],
                       "" if w['strokes'] == 1 else "s",
                       (", %.1f mm apart" % w['step']) if w['step'] else ""))
        return "%s; wipe after each purge %s" % (
            text, "on" if self.after_purge else "off")

    def _why_not_wiper(self, w):
        """None when every point of w's wipe is allowed (axis limits,
        keep_out, z_min), else why not. Positions are the nozzle's: the
        offset of the tool in use now counts"""
        th, gm = self._status()
        if w['z'] < self.z_min:
            return "Z %.2f is below z_min %.2f" % (w['z'], self.z_min)
        pts = wiper_points(w)
        why = self._why_not(th, gm, (pts[0][0], pts[0][1], self.travel_z),
                            (pts[0][0], pts[0][1], w['z']))
        for a, b in zip(pts, pts[1:]):
            why = why or self._why_not(th, gm, (a[0], a[1], w['z']),
                                       (b[0], b[1], w['z']))
        return why

    def _here(self, here, base, refuse):
        """HERE=START: the nozzle's X/Y now is the stroke's start;
        HERE=END: the stroke runs from the start to the nozzle's X/Y now
        (along X or Y, whichever it moved more); HERE=TOUCH: the nozzle's
        Z now is where its tip touches, the wipe height that less the
        kind's press"""
        th, gm = self._status()
        if any(a not in th['homed_axes'] for a in 'xyz'):
            raise refuse("HERE=: home X, Y and Z first and jog the nozzle"
                         " there (a head moved by hand: FIND=)")
        self._need_tool(refuse, "HERE=")
        pos = gm['gcode_position']
        self._take(here, base, pos.x, pos.y, pos.z, refuse)

    def _need_tool(self, refuse, what):
        tools = self.printer.lookup_object('kiln_tools', None)
        if tools is not None and tools.mounted() < 0:
            raise refuse("%s no tool in use: the nozzle's position needs a"
                         " tool on" % (what,))

    def _take(self, here, base, x, y, z, refuse):
        if here == 'start':
            base['x'], base['y'] = x, y
        elif here == 'end':
            if 'x' not in base or 'y' not in base:
                raise refuse("END: set the start first")
            dx, dy = x - base['x'], y - base['y']
            if abs(dx) >= abs(dy):
                base['direction'] = 'x' if dx >= 0 else '-x'
                base['length'] = abs(dx)
            else:
                base['direction'] = 'y' if dy >= 0 else '-y'
                base['length'] = abs(dy)
        elif here == 'touch' and z is not None:
            if base.get('kind') not in KINDS:
                raise refuse("TOUCH: give KIND= first (the press depends"
                             " on it)")
            base['z'] = z - KINDS[base['kind']][2]
        else:
            raise refuse("%s: START, END%s" % (
                here.upper(), " or TOUCH" if z is not None else ""))

    # FIND=: where a head moved by hand was, from the homing that follows
    def _homing_begin(self, homing_state, rails):
        if self._finding is not None and not self._finding:
            for s in self.printer.lookup_object(
                    'toolhead').get_kinematics().get_steppers():
                self._finding[s.get_name()] = s.get_mcu_position()

    def _find(self, gcmd, where, base, refuse):
        """With the motors off and the head moved by hand: home X and Y
        and count each motor's steps from where it was to the endstops;
        that gives the toolhead's X/Y before the homing, the nozzle's with
        the tool's offset"""
        if where not in ('start', 'end'):
            raise refuse("FIND=%s: START or END" % (where.upper(),))
        th, gm = self._status()
        if 'x' in th['homed_axes'] or 'y' in th['homed_axes']:
            raise refuse("FIND=: X and Y are homed. Turn the motors off"
                         " (M84), move the head by hand so the nozzle is"
                         " over the wipe's %s, then FIND=%s again"
                         % (where, where.upper()))
        self._need_tool(refuse, "FIND=")
        kin = self.printer.lookup_object('toolhead').get_kinematics()
        self._finding = {}
        try:
            self.gcode.run_script_from_command("G28 X Y")
            begin = dict(self._finding)
        finally:
            self._finding = None
        start = {}
        for s in kin.get_steppers():
            name = s.get_name()
            if name not in begin:
                continue
            moved = (s.get_mcu_position() - begin[name]) * s.get_step_dist()
            start[name] = s.get_commanded_position() - moved
        pos = kin.calc_position(start)
        if pos[0] is None or pos[1] is None or not begin:
            raise refuse("FIND=: the homing didn't report the motors' steps")
        o = self._status()[1]['homing_origin']
        x, y = pos[0] - o.x, pos[1] - o.y
        gcmd.respond_info("Nozzle wiper: the nozzle was at X %.2f Y %.2f"
                          % (x, y))
        self._take(where, base, x, y, None, refuse)

    cmd_WIPER_help = ("The nozzle wiper's settings: KIND= X= Y= Z="
                      " DIRECTION= LENGTH= STROKES= STEP=; HERE=START|END|"
                      "TOUCH from the nozzle's position now; FIND=START|END"
                      " from a head moved by hand (homes X and Y);"
                      " KIND=none removes it; AUTO=0|1 the wipe after each"
                      " purge; no parameters shows them")

    def cmd_WIPER(self, gcmd):
        params = gcmd.get_command_parameters()
        fields = ('KIND', 'X', 'Y', 'Z', 'DIRECTION', 'LENGTH', 'STROKES',
                  'STEP', 'HERE', 'FIND')

        def refuse(msg):
            return gcmd.error("KILN_NOZZLE_WIPER: " + msg)
        auto = None
        if 'AUTO' in params:
            auto = gcmd.get_int('AUTO', minval=0, maxval=1)
        kind = params.get('KIND', '').strip().lower() or None
        here = params.get('HERE', '').strip().lower()
        find = params.get('FIND', '').strip().lower()
        if here and find:
            raise refuse("HERE= or FIND=, not both")
        w = None
        if kind == 'none':
            if any(k in params for k in fields if k != 'KIND'):
                raise refuse("KIND=none takes no other fields")
        elif any(k in params for k in fields):
            if kind is not None and kind not in KINDS:
                raise refuse("KIND=%s: one of %s, none"
                             % (kind, ", ".join(sorted(KINDS))))
            # A wiper being set up a field at a time stays a draft (not
            # saved, not used) until it has every field
            base = dict(self.draft or self.wiper or {})
            if kind is not None and kind != base.get('kind'):
                strokes, step, _press = KINDS[kind]
                base.update(kind=kind, strokes=strokes, step=step)
            for key in ('x', 'y', 'z', 'length', 'step'):
                if key.upper() in params:
                    base[key] = gcmd.get_float(key.upper())
            if 'STROKES' in params:
                base['strokes'] = gcmd.get_int('STROKES')
            if 'DIRECTION' in params:
                base['direction'] = params['DIRECTION'].strip().lower()
            if here:
                self._here(here, base, refuse)
            if find:
                self._find(gcmd, find, base, refuse)
            missing = [k for k in ('kind', 'x', 'y', 'z', 'direction',
                                   'length') if k not in base]
            if missing:
                self.draft = base
                gcmd.respond_info(
                    "Nozzle wiper: kept, not saved yet; still to give: %s"
                    % (", ".join(m.upper() for m in missing),))
                return
            w = check_wiper(base)
            if w is None:
                raise refuse(
                    "not a wiper: DIRECTION one of %s, LENGTH %g-%g mm,"
                    " STROKES 1-20, STEP 0-5 mm"
                    % (", ".join(sorted(DIRECTIONS)), MIN_LENGTH,
                       MAX_LENGTH))
            why = self._why_not_wiper(w)
            if why:
                raise refuse("not saved: %s" % (why,))
        script = []
        if kind == 'none':
            self.wiper = self.draft = self.wiper_error = None
            script.append("SAVE_VARIABLE VARIABLE=%s VALUE=None"
                          % (self.variable,))
        elif w is not None:
            self.wiper, self.draft, self.wiper_error = w, None, None
            script.append("SAVE_VARIABLE VARIABLE=%s VALUE=\"%r\""
                          % (self.variable, w))
        if auto is not None:
            self.after_purge = bool(auto)
            script.append("SAVE_VARIABLE VARIABLE=%s_auto VALUE=%d"
                          % (self.variable, auto))
        if script:
            self.gcode.run_script_from_command("\n".join(script))
        gcmd.respond_info("Nozzle wiper: " + self._describe())

    def get_status(self, eventtime):
        return {'ready': self.wiper is not None,
                'after_purge': self.after_purge,
                'wiper': dict(self.wiper) if self.wiper else None,
                'wiper_error': self.wiper_error}


def load_config(config):
    return KilnNozzleWipe(config)
