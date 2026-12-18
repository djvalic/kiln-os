# The purge spot (purge box, trash bin): a factory position from the printer's
# config plus an offset the user sets, saved in variables.cfg
#
# [purge_box]
# x: 274                  # factory spot, toolhead coordinates (mm)
# y: 250
# #offset_x: -10, 10      # the offset's range (mm)
# #offset_y: -10, 10
# #variable: trash_offset # save_variables key: {'x': dx, 'y': dy}
# #clear_x:               # carriage at X <= clear_x before any Y move (in
# #                       # front of a tool dock); unset: X and Y together
# #z:                     # Z for MOVE=1 when Z is homed; unset: Z untouched
# #homed_axes: xy         # axes MOVE=1 needs homed
# #speed: 100             # mm/s
# #prepare_gcode:         # the wizard's purge spot check: run first (a tool
# #                       # on the carriage, homed); unset: G28 if needed
# #done_gcode:            # and after the check (out of the spot)
#
# TRASH_OFFSET [X=<dx>] [Y=<dy>] [DX=<step>] [DY=<step>] [RESET=1] [MOVE=1]
# [SAVE=0] sets the offset (X/Y absolute, DX/DY added to it; RESET=1 back
# to the factory spot) and saves it (SAVE=0: this session only); MOVE=1
# then moves the nozzle there.
#
# With the setup wizard ([kiln_setup]) it adds the step purge_spot (after
# the bed mesh): the nozzle to the spot, arrows that move the spot within
# its range, saved when the owner says the nozzle is over the box; Abort
# keeps the spot as it was. After it, Abort and errors included, the
# nozzle leaves the spot with done_gcode (X and Y homed). The AD5X's
# macro of the same name (klipper/ad5x/ad5x.cfg) takes the same parameters,
# so HelixScreen drives both. Creator 5 only for now: the AD5X keeps its
# macros (_PURGE_BOX_POS, which its IFS and setup wizard read) until it
# moves to this module with a test on an AD5X; then it goes to
# klipper/shared. Status: x, y (the spot), dx, dy, factory_x,
# factory_y, offset_x, offset_y (ranges).
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import logging


class PurgeBox:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.factory_x = config.getfloat('x')
        self.factory_y = config.getfloat('y')
        self.range_x = self._range(config, 'offset_x')
        self.range_y = self._range(config, 'offset_y')
        self.variable = config.get('variable', 'trash_offset')
        self.clear_x = config.getfloat('clear_x', None)
        self.z = config.getfloat('z', None)
        self.homed_axes = config.get('homed_axes', 'xy').lower()
        if set(self.homed_axes) - set('xyz'):
            raise config.error("purge_box: homed_axes: x, y and z only")
        self.speed = config.getfloat('speed', 100., above=0.)
        self.prepare_gcode = config.get('prepare_gcode', '')
        self.done_gcode = config.get('done_gcode', '')
        self.setup = None
        self.dx = self.dy = 0.
        self.printer.load_object(config, 'save_variables')
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('TRASH_OFFSET', self.cmd_TRASH_OFFSET,
                               desc=self.cmd_TRASH_OFFSET_help)

    @staticmethod
    def _range(config, name):
        lo, hi = config.getfloatlist(name, (-10., 10.), count=2)
        if lo > 0. or hi < 0.:
            raise config.error("purge_box: %s must include 0" % (name,))
        return lo, hi

    def _saved(self):
        sv = self.printer.lookup_object('save_variables')
        v = sv.get_status(None).get('variables', {}).get(self.variable)
        if not isinstance(v, dict):
            return 0., 0.
        try:
            return float(v.get('x', 0.)), float(v.get('y', 0.))
        except (TypeError, ValueError):
            return 0., 0.

    def _handle_connect(self):
        dx, dy = self._saved()
        # An offset saved outside the range (an edited file, a changed
        # range) is not used: the factory spot instead.
        if self._in_range(dx, dy):
            self.dx, self.dy = dx, dy
        setup = self.printer.lookup_object('kiln_setup', None)
        if setup is not None and hasattr(setup, 'register_step') and \
                setup.register_step("purge_spot", "Purge spot check",
                                    self._step, after="mesh", kiln=True):
            self.setup = setup

    def _in_range(self, dx, dy):
        return (self.range_x[0] <= dx <= self.range_x[1]
                and self.range_y[0] <= dy <= self.range_y[1])

    def position(self):
        return self.factory_x + self.dx, self.factory_y + self.dy

    cmd_TRASH_OFFSET_help = ("Purge box: X= Y= offset, DX= DY= steps,"
                             " RESET=1 factory spot, MOVE=1 go there")

    def cmd_TRASH_OFFSET(self, gcmd):
        if gcmd.get_int('RESET', 0):
            dx = dy = 0.
        else:
            dx = gcmd.get_float('X', self.dx) + gcmd.get_float('DX', 0.)
            dy = gcmd.get_float('Y', self.dy) + gcmd.get_float('DY', 0.)
        if not self._in_range(dx, dy):
            raise gcmd.error(
                "TRASH_OFFSET: X must be %g to %g and Y %g to %g mm (the"
                " factory spot is X %g Y %g)" % (
                    self.range_x + self.range_y
                    + (self.factory_x, self.factory_y)))
        dx, dy = round(dx, 3), round(dy, 3)
        move = gcmd.get_int('MOVE', 0)
        if move:
            self._check_homed(gcmd)
        if gcmd.get_int('SAVE', 1) and (dx, dy) != self._saved():
            value = "{}" if (dx, dy) == (0., 0.) else (
                "{'x': %r, 'y': %r}" % (dx, dy))
            self.printer.lookup_object('gcode').run_script_from_command(
                'SAVE_VARIABLE VARIABLE=%s VALUE="%s"' % (self.variable,
                                                          value))
        self.dx, self.dy = dx, dy
        x, y = self.position()
        gcmd.respond_info(
            "Purge box at X%.2f Y%.2f (offset %.2f, %.2f; RESET=1 for the"
            " factory spot)" % (x, y, dx, dy))
        if move:
            self._move(x, y)

    def _check_homed(self, gcmd):
        toolhead = self.printer.lookup_object('toolhead')
        now = self.printer.get_reactor().monotonic()
        homed = toolhead.get_status(now).get('homed_axes', '')
        missing = [a for a in self.homed_axes if a not in homed]
        if missing:
            raise gcmd.error("TRASH_OFFSET MOVE=1: home %s first"
                             % (' and '.join(a.upper() for a in missing),))

    def _move(self, x, y):
        toolhead = self.printer.lookup_object('toolhead')
        now = self.printer.get_reactor().monotonic()
        homed = toolhead.get_status(now).get('homed_axes', '')
        if self.z is not None and 'z' in homed:
            toolhead.manual_move([None, None, self.z], self.speed)
        if self.clear_x is not None:
            cur_x, cur_y = toolhead.get_position()[:2]
            if abs(cur_x - x) < .01 and abs(cur_y - y) < .01:
                pass
            elif abs(cur_y - y) < .01:
                # Level with the spot already: along X only (no Y move)
                toolhead.manual_move([x, None, None], self.speed)
            elif cur_x > self.clear_x:
                toolhead.manual_move([self.clear_x, None, None], self.speed)
                toolhead.manual_move([None, y, None], self.speed)
                toolhead.manual_move([x, None, None], self.speed)
            else:
                # At or inside clear_x: one diagonal to (clear_x, y),
                # never past clear_x while Y moves, then in along X
                toolhead.manual_move([min(x, self.clear_x), y, None],
                                     self.speed)
                toolhead.manual_move([x, None, None], self.speed)
        else:
            toolhead.manual_move([x, y, None], self.speed)
        toolhead.wait_moves()

    # The setup wizard's step
    JOG = {'xm': (-1, 0), 'xp': (1, 0), 'ym': (0, -1), 'yp': (0, 1)}

    def _step(self, params):
        s = self.setup
        if self.prepare_gcode:
            s.status("Getting ready")
            s.run_gcode(self.prepare_gcode)
        else:
            s.home()
        start = (self.dx, self.dy)
        saved = moved = False
        step = 1.
        try:
            s.status("To the purge spot")
            # Set first: an Abort pressed during the move raises once the
            # move is done, with the head already at the spot
            moved = True
            s.run_gcode("TRASH_OFFSET MOVE=1 SAVE=0")
            note = ""
            while True:
                x, y = self.position()
                key = s.ask("Purge spot", [
                    "Is the nozzle over the purge box, where purged"
                    " filament drops in? If not, move it with the arrows"
                    " (%g mm a press)." % (step,),
                    "Spot X%.1f Y%.1f, %+.1f / %+.1f mm from the factory"
                    " spot%s" % (x, y, self.dx, self.dy, note)],
                    [("X-", "xm"), ("X+", "xp"), ("Y-", "ym"), ("Y+", "yp"),
                     ("%g mm steps" % (.2 if step == 1. else 1.,), "step"),
                     ("Factory spot", "reset"),
                     ("It's over the box", "ok", "primary")])
                note = ""
                if key == 'ok':
                    break
                if key == 'step':
                    step = .2 if step == 1. else 1.
                    continue
                if key == 'reset':
                    s.run_gcode("TRASH_OFFSET RESET=1 MOVE=1 SAVE=0")
                    continue
                ux, uy = self.JOG[key]
                dx = round(self.dx + ux * step, 3)
                dy = round(self.dy + uy * step, 3)
                if not self._in_range(dx, dy):
                    note = (". That's as far as it goes: X %+g to %+g, Y %+g"
                            " to %+g mm" % (self.range_x + self.range_y))
                    continue
                s.run_gcode("TRASH_OFFSET X=%.3f Y=%.3f MOVE=1 SAVE=0"
                            % (dx, dy))
            s.run_gcode("TRASH_OFFSET X=%.3f Y=%.3f" % (self.dx, self.dy))
            saved = True
        except Exception:
            # Abort or an error: the spot as it was (nothing was saved),
            # and out of the spot as after Accept
            self.dx, self.dy = start
            if moved:
                self._leave()
            raise
        if self.done_gcode:
            s.run_gcode(self.done_gcode)
        x, y = self.position()
        s.result("purge spot X%.1f Y%.1f (offset %+.1f, %+.1f)"
                 % (x, y, self.dx, self.dy))
        s.step_done("Purge spot saved")

    def _leave(self):
        # done_gcode after Abort or an error, when X and Y are homed and
        # Klipper runs. The wizard's run_gcode stops on Abort, so this goes
        # the way the wizard's own cleanup does. A failure here is logged:
        # the step's own error is the one reported.
        if not self.done_gcode or self.printer.is_shutdown():
            return
        toolhead = self.printer.lookup_object('toolhead')
        now = self.printer.get_reactor().monotonic()
        homed = toolhead.get_status(now).get('homed_axes', '')
        if 'x' not in homed or 'y' not in homed:
            return
        try:
            self.setup._gcode_raw(self.done_gcode)
        except Exception:
            logging.exception("purge_box: done_gcode after abort")

    def get_status(self, eventtime):
        x, y = self.position()
        return {'x': x, 'y': y, 'dx': self.dx, 'dy': self.dy,
                'factory_x': self.factory_x, 'factory_y': self.factory_y,
                'offset_x': list(self.range_x),
                'offset_y': list(self.range_y)}


def load_config(config):
    return PurgeBox(config)
