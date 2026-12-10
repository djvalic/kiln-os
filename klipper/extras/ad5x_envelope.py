# Manual-move safe area: jogs and console moves stay off the frame and the
# bed (SAFE_AREA)
#
# The config limits ([stepper_x/y/z] position_min/max) are the machine's
# whole range: the purge box at Y 229-232, the cutter lever at about X -2
# Y -8, and Z down to -10 so that probing can reach the bed on every unit.
# A jog or console move sent by hand reached all of it, so the head hit
# the frame and the bed was driven into the nozzle (Discord report #6).
#
# This module limits only the moves a person sends by hand: a G0, G1, G2,
# G3 or TESTZ line sent by itself in a "gcode/script" request (Moonraker's
# printer.gcode.script: HelixScreen, Fluidd, Mainsail, the console). Moves
# made inside a macro, a Python extra or a print file, homing and probing
# keep the config limits, so the cut, the purge box, the Z check, the
# setup wizard and Z_OFFSET_ESTIMATE work as before. Such a move must:
#   - end inside the box x_min..x_max, y_min..y_max (0..220), or, when it
#     starts outside it, come closer to the box without going further out
#     on any axis (from the purge box Y- is allowed, an X sweep is not);
#   - not go down to below the Z floor: the lowest Z where the probe has
#     fired on this printer (the bed centre saved with the default mesh,
#     the default mesh's points, the last PROBE since Klipper started)
#     minus z_floor_margin. A move down that ends below the floor is
#     refused only when it also ends lower than where the line started,
#     so up is always allowed, also TESTZ's way up (0.5 mm above the
#     target, then down to it). With nothing known yet (a fresh install)
#     the floor is [stepper_z] position_min. The mesh's points are left
#     out when [bed_mesh] sets zero_reference_position (then they are
#     relative to that point, not where the probe fired).
# Every limit is intersected with the config range, so a narrower
# position_min/max in local.cfg still counts.
# A refused move gets Klipper's "Move out of range" error, with the safe
# area named.
#
# toolhead.axis_minimum/axis_maximum report the safe area (Z maximum
# unchanged), so HelixScreen's jog stops at its edge;
# printer.ad5x_envelope has the safe area and the machine range.
# SAFE_AREA shows it; SAFE_AREA ENABLE=0 turns it off until Klipper
# restarts, ENABLE=1 back on.
#
# Not limited: lines that come in over Klipper's serial pseudo-terminal
# (/tmp/printer). A host that prints over it (OctoPrint) sends the whole
# print file there, and a file's moves are not limited.
#
# [ad5x_envelope]
# x_min: 0
# x_max: 220
# y_min: 0
# y_max: 220
# z_floor_margin: 0.5   # mm below the lowest probe trigger
# enable: True          # False: no hooks at all, the stock behaviour
#
# The hooks: the kinematics' check_move and get_status, and webhooks'
# "gcode/script" endpoint are replaced at klippy:connect by wrappers that
# call the originals. When one is missing (a Klipper update changed it)
# the module stays off and Klipper shows a warning; it never stops Klipper.
#
# Copyright (C) 2026  ad5x-open contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging
import math
import re

try:
    from greenlet import getcurrent
except ImportError:
    # Klipper's reactor needs greenlet, so the printer always has it; the
    # tests may run without it (one request at a time)
    def getcurrent():
        return None

# The commands whose moves are limited when sent by hand
CONFINED = ('G0', 'G1', 'G2', 'G3', 'TESTZ')
# Klipper's G-code word split (gcode.py GCodeDispatch.args_r)
ARGS_R = re.compile('([A-Z_]+|[A-Z*])')
EPS = 1e-6


def command_name(line, args_r=ARGS_R):
    """The command of one G-code line, as Klipper's dispatch finds it
    (comment cut, upper case, a leading N line number skipped)."""
    line = line.strip()
    cpos = line.find(';')
    if cpos >= 0:
        line = line[:cpos]
    parts = args_r.split(line.upper())
    if ''.join(parts[:2]) == 'N':
        return ''.join(parts[3:5]).strip()
    return ''.join(parts[:3]).strip()


def out_of(v, lo, hi):
    """How far v is outside lo..hi (0 inside)."""
    if v < lo:
        return lo - v
    if v > hi:
        return v - hi
    return 0.


def xy_allowed(start, end, box):
    """A hand move from start to end (x, y) against box ((x_lo, x_hi),
    (y_lo, y_hi)): inside, or no axis further out and one axis closer."""
    before = [out_of(start[i], box[i][0], box[i][1]) for i in (0, 1)]
    after = [out_of(end[i], box[i][0], box[i][1]) for i in (0, 1)]
    if max(after) <= EPS:
        return True
    grows = any(a > b + EPS for a, b in zip(after, before))
    shrinks = any(a < b - EPS for a, b in zip(after, before))
    return shrinks and not grows


def usable_z(v, zmin, zmax):
    """v as a float when it is a finite Z inside the config range."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v < zmin or v > zmax:
        return None
    return v


class AD5XEnvelope:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.want = [config.getfloat('x_min', 0.),
                     config.getfloat('x_max', 220.),
                     config.getfloat('y_min', 0.),
                     config.getfloat('y_max', 220.)]
        if self.want[0] >= self.want[1] or self.want[2] >= self.want[3]:
            raise config.error("ad5x_envelope: x_min/y_min must be below "
                               "x_max/y_max")
        self.margin = config.getfloat('z_floor_margin', .5, minval=0.)
        self.configured = config.getboolean('enable', True)
        self.enabled = False
        # Why the hooks aren't in ("" when they are)
        self.problem = ""
        # Machine range from the kinematics (the config limits)
        self.machine_min = self.machine_max = None
        self.box = None
        self.kin = self.orig_check_move = self.orig_kin_status = None
        self.orig_script = None
        self.toolhead = None
        # greenlet -> (command name, toolhead Z when the line started),
        # while a hand-sent line runs
        self.hand_lines = {}
        # The probe's last_probe_position at start: a PROBE replaces it
        self.probe_start_pos = None
        # [bed_mesh] zero_reference_position set: the mesh's points don't
        # count
        self.mesh_relative = False
        self.gcode.register_command('SAFE_AREA', self.cmd_SAFE_AREA,
                                    desc=self.cmd_SAFE_AREA_help)
        self.printer.register_event_handler("klippy:connect",
                                            self._handle_connect)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
    # Start
    def _handle_connect(self):
        if not self.configured:
            self.problem = "turned off ([ad5x_envelope] enable: False)"
            return
        try:
            self._install()
        except Exception as e:
            # Never stop Klipper over this: log, stay off, warn at ready
            logging.exception("ad5x_envelope: hooks")
            self._uninstall()
            self.problem = "can't hook into Klipper (%s)" % (e,)
            return
        self.enabled = True
        self._note_probe_start()
        logging.info("ad5x_envelope: safe area X %.3f..%.3f Y %.3f..%.3f, "
                     "machine %s..%s", self.box[0][0], self.box[0][1],
                     self.box[1][0], self.box[1][1],
                     self.machine_min, self.machine_max)
    def _install(self):
        toolhead = self.printer.lookup_object('toolhead')
        kin = toolhead.get_kinematics()
        check_move = getattr(kin, 'check_move', None)
        kin_status = getattr(kin, 'get_status', None)
        if not callable(check_move) or not callable(kin_status):
            raise RuntimeError("kinematics have no check_move/get_status")
        st = kin_status(self.reactor.monotonic())
        lo = [float(v) for v in list(st['axis_minimum'])[:3]]
        hi = [float(v) for v in list(st['axis_maximum'])[:3]]
        if len(lo) != 3 or len(hi) != 3:
            raise RuntimeError("kinematics report no X/Y/Z range")
        webhooks = self.printer.lookup_object('webhooks')
        endpoints = getattr(webhooks, '_endpoints', None)
        if not isinstance(endpoints, dict) or not callable(
                endpoints.get('gcode/script')):
            raise RuntimeError("webhooks has no gcode/script endpoint")
        for name in ('get_mutex', 'run_script_from_command'):
            if not callable(getattr(self.gcode, name, None)):
                raise RuntimeError("gcode has no %s" % (name,))
        self.machine_min, self.machine_max = lo, hi
        self.box = ((max(self.want[0], lo[0]), min(self.want[1], hi[0])),
                    (max(self.want[2], lo[1]), min(self.want[3], hi[1])))
        if self.box[0][0] >= self.box[0][1] or \
                self.box[1][0] >= self.box[1][1]:
            raise RuntimeError("the safe area is outside the config range")
        pconfig = self.printer.lookup_object('configfile', None)
        settings = {}
        if pconfig is not None:
            settings = pconfig.get_status(
                self.reactor.monotonic()).get('settings') or {}
        self.mesh_relative = (settings.get('bed_mesh') or {}).get(
            'zero_reference_position') is not None
        self.toolhead = toolhead
        self.kin = kin
        self.orig_check_move, self.orig_kin_status = check_move, kin_status
        kin.check_move = self._check_move
        kin.get_status = self._kin_status
        self.orig_script = endpoints['gcode/script']
        endpoints['gcode/script'] = self._handle_script
    def _uninstall(self):
        kin = self.kin
        if kin is not None:
            if kin.__dict__.get('check_move') == self._check_move:
                del kin.check_move
            if kin.__dict__.get('get_status') == self._kin_status:
                del kin.get_status
        self.kin = self.box = self.machine_min = self.machine_max = None
        self.enabled = False
    def _note_probe_start(self):
        probe = self.printer.lookup_object('probe', None)
        if probe is None:
            return
        try:
            st = probe.get_status(self.reactor.monotonic())
            self.probe_start_pos = st.get('last_probe_position')
        except Exception:
            logging.exception("ad5x_envelope: probe status")
    def _handle_ready(self):
        if not self.configured or not self.problem:
            return
        msg = ("Manual-move safe area is off: %s. Jogs and console moves "
               "can reach the whole config range (the frame, the bed)."
               % (self.problem,))
        logging.warning("ad5x_envelope: %s", msg)
        pconfig = self.printer.lookup_object('configfile', None)
        if pconfig is not None and hasattr(pconfig, 'runtime_warning'):
            pconfig.runtime_warning(msg)
        self.reactor.register_callback(
            lambda et: self.gcode.respond_raw("!! " + msg))
    # The Z floor
    def _z_offset(self, probe):
        try:
            return float(probe.get_offsets()[2])
        except Exception:
            logging.exception("ad5x_envelope: probe offsets")
            return None
    def triggers(self, eventtime):
        """[(toolhead Z where the probe fired, source)] known now."""
        zmin, zmax = self.machine_min[2], self.machine_max[2]
        out = []
        sv = self.printer.lookup_object('save_variables', None)
        if sv is not None:
            saved = sv.get_status(eventtime).get('variables') or {}
            v = usable_z(saved.get('ad5x_center_z'), zmin, zmax)
            if v is not None:
                out.append((v, 'saved_center'))
        probe = self.printer.lookup_object('probe', None)
        zoff = self._z_offset(probe) if probe is not None else None
        if zoff is None:
            return out
        mesh = self.printer.lookup_object('bed_mesh', None)
        if mesh is not None and not self.mesh_relative:
            profiles = mesh.get_status(eventtime).get('profiles') or {}
            points = (profiles.get('default') or {}).get('points') or []
            for row in points:
                for p in row:
                    try:
                        v = usable_z(float(p) + zoff, zmin, zmax)
                    except (TypeError, ValueError):
                        v = None
                    if v is not None:
                        out.append((v, 'bed_mesh'))
        pos = probe.get_status(eventtime).get('last_probe_position')
        if pos is not None and pos is not self.probe_start_pos:
            try:
                v = usable_z(float(pos[2]) + zoff, zmin, zmax)
            except (TypeError, ValueError, IndexError):
                v = None
            if v is not None:
                out.append((v, 'probe'))
        return out
    def floor(self, eventtime):
        """(Z floor, source) for hand moves."""
        zmin = self.machine_min[2]
        try:
            found = self.triggers(eventtime)
        except Exception:
            logging.exception("ad5x_envelope: Z floor")
            found = []
        if not found:
            return zmin, 'position_min'
        low, source = min(found, key=lambda t: t[0])
        return max(zmin, low - self.margin), source
    # Hooks
    def _handle_script(self, web_request):
        if not self.enabled:
            return self.orig_script(web_request)
        script = web_request.get_str('script')
        args_r = getattr(self.gcode, 'args_r', ARGS_R)
        key = getcurrent()
        # As gcode.run_script(): the lock for the whole script, stop at
        # the first error; each line run on its own
        with self.gcode.get_mutex():
            for line in script.split('\n'):
                name = command_name(line, args_r)
                if name in CONFINED:
                    self.hand_lines[key] = (
                        name, self.toolhead.get_position()[2])
                try:
                    self.gcode.run_script_from_command(line)
                finally:
                    self.hand_lines.pop(key, None)
    def _check_move(self, move):
        self.orig_check_move(move)
        if not self.enabled or not self.hand_lines \
                or getcurrent() not in self.hand_lines:
            return
        self.check_hand_move(move, self.hand_lines[getcurrent()][1])
    def check_hand_move(self, move, start_z=None):
        """start_z: the toolhead Z when the hand-sent line started (a
        line can make more than one move: TESTZ, G2/G3); the move's start
        when not given."""
        sp, ep, d = move.start_pos, move.end_pos, move.axes_d
        if start_z is None:
            start_z = sp[2]
        z_floor = None
        if d[2] < 0.:
            z_floor = self.floor(self.reactor.monotonic())[0]
        xy_ok = (not d[0] and not d[1]) or xy_allowed(sp, ep, self.box)
        z_ok = (z_floor is None or ep[2] >= z_floor - EPS
                or ep[2] >= start_z - EPS)
        if xy_ok and z_ok:
            return
        if z_floor is None:
            z_floor = self.floor(self.reactor.monotonic())[0]
        raise move.move_error(
            "Move out of range (safe area X%s-%s Y%s-%s Z>=%.2f; SAFE_AREA)"
            % (self._num(self.box[0][0]), self._num(self.box[0][1]),
               self._num(self.box[1][0]), self._num(self.box[1][1]),
               z_floor))
    def _num(self, v):
        return ('%.3f' % (v,)).rstrip('0').rstrip('.')
    def _kin_status(self, eventtime):
        st = self.orig_kin_status(eventtime)
        if not self.enabled:
            return st
        st = dict(st)
        coord = getattr(self.gcode, 'Coord', tuple)
        z_floor = self.floor(eventtime)[0]
        st['axis_minimum'] = coord((self.box[0][0], self.box[1][0],
                                    z_floor))
        st['axis_maximum'] = coord((self.box[0][1], self.box[1][1],
                                    self.machine_max[2]))
        return st
    # Command and status
    cmd_SAFE_AREA_help = ("Show the safe area for jogs and console moves; "
                          "ENABLE=0 off until restart, ENABLE=1 on")
    def cmd_SAFE_AREA(self, gcmd):
        enable = gcmd.get_int('ENABLE', None, minval=0, maxval=1)
        if enable is not None:
            if enable and self.kin is None:
                raise gcmd.error("SAFE_AREA: not available: %s"
                                 % (self.problem,))
            self.enabled = bool(enable) and self.kin is not None
        gcmd.respond_info(self.describe())
    def describe(self):
        if self.kin is None:
            return "SAFE_AREA: off, %s" % (self.problem,)
        lo, hi = self.machine_min, self.machine_max
        machine = ("X %s to %s, Y %s to %s, Z %s to %s" % tuple(
            self._num(v) for v in (lo[0], hi[0], lo[1], hi[1], lo[2],
                                   hi[2])))
        if not self.enabled:
            return ("SAFE_AREA: off until Klipper restarts (SAFE_AREA "
                    "ENABLE=1 turns it on). Jogs and console moves can "
                    "reach the whole machine range: %s." % (machine,))
        z_floor, source = self.floor(self.reactor.monotonic())
        why = {
            'saved_center': "the bed centre saved with the default mesh",
            'bed_mesh': "the default bed mesh",
            'probe': "the last PROBE",
            'position_min': None}[source]
        if why is None:
            zline = ("Z down to %.2f ([stepper_z] position_min: no probe "
                     "result known yet)" % (z_floor,))
        else:
            zline = ("Z down to %.2f (the lowest probe trigger, from %s, "
                     "minus %.2f mm)" % (z_floor, why, self.margin))
        return ("SAFE_AREA: on. Jogs and console moves (G0-G3, TESTZ) stay "
                "in X %s to %s, Y %s to %s, %s. Macros, print files, homing "
                "and probing use the machine range: %s. SAFE_AREA ENABLE=0 "
                "turns it off until Klipper restarts."
                % (self._num(self.box[0][0]), self._num(self.box[0][1]),
                   self._num(self.box[1][0]), self._num(self.box[1][1]),
                   zline, machine))
    def get_status(self, eventtime):
        box = ((None, None), (None, None))
        z_floor = source = None
        if self.kin is not None:
            box = self.box
            z_floor, source = self.floor(eventtime)
        return {
            'enabled': self.enabled,
            'x_min': box[0][0],
            'x_max': box[0][1],
            'y_min': box[1][0],
            'y_max': box[1][1],
            'z_floor': z_floor,
            'z_floor_source': source,
            'machine_minimum': self.machine_min,
            'machine_maximum': self.machine_max,
        }

def load_config(config):
    return AD5XEnvelope(config)
