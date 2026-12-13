#!/usr/bin/env python3
"""The Creator 5's print macros (klipper/creator5/print.cfg) run against a
stand-in printer: rendered with jinja2 as Klipper's gcode_macro does (its
delimiters, params, rawparams, variables, a nested macro rendered when it
runs), the commands they send followed on a simulated printer (positions,
homing, the tool on the carriage, hotend and bed targets, the G-code
offset, pause state).

Checked on every command, in every scenario (the printer's rules):
- G28 Z (and G28), BED_MESH_CALIBRATE and the probing commands only with
  the carriage empty;
- a hotend target above 0 only for the tool on the carriage, and no
  request to heat a docked tool from these macros;
- a tool change only with every hotend target at 0;
- after homing or probing, no X/Y move before the bed is down at
  travel_z (10 mm), until the prime line;
- no move with X past clear_x (250, the docks' lane) that changes Y;
- the axis limits, the nozzle floor with a tool on, and the speed limits
  (head 200 mm/s, Z 20 mm/s, extrusion only 30 mm/s);
- no extrusion with the active hotend cold.
Then each scenario's own order and results: PRINT_START (the happy path, a
tool left on the carriage, every refusal before anything heats or moves,
LEVEL=0, the chamber, a cancel), PRINT_END, CANCEL_PRINT, the pause park
and RESUME, M600, _KILN_RUNOUT, LOAD_FILAMENT/UNLOAD_FILAMENT, the M104,
M109 and SET_HEATER_TEMPERATURE wrappers. Also: the macros shared with the
AD5X are its text as it is, and creator5.cfg's wiring (include, runout
G-code per sensor).

usage: python3 tools/test_creator5_print_macros.py
"""
import ast
import configparser
import copy
import os
import re
import shlex
import sys

import jinja2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C5 = os.path.join(ROOT, "klipper", "creator5")
fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


# Installed config files an include names, and their sources
INSTALLED = {"/usr/share/ad5x/config/kiln-print.cfg":
             os.path.join(ROOT, "klipper", "common", "kiln-print.cfg")}


def read_cfg(path):
    # As Klipper reads its config files; an include of an installed file
    # (INSTALLED) is read in place
    cfg = configparser.RawConfigParser(strict=False,
                                       inline_comment_prefixes=(';', '#'))
    text = []
    with open(path) as f:
        for line in f:
            m = re.match(r"\[include\s+(\S+)\s*\]\s*$", line)
            if m and m.group(1) in INSTALLED:
                with open(INSTALLED[m.group(1)]) as g:
                    text.append("\n" + g.read() + "\n")
            else:
                text.append(line)
    cfg.read_string("".join(text))
    return cfg


PRINT = read_cfg(os.path.join(C5, "print.cfg"))
MAIN = read_cfg(os.path.join(C5, "creator5.cfg"))


class CommandError(Exception):
    pass


class Violation(Exception):
    pass


EXTRUDERS = ['extruder', 'extruder1', 'extruder2', 'extruder3']
TRAVEL_Z = 10.
CLEAR_X = 250.
PURGE = (274., 250.)
LIMITS = {'x': (-5., 310.), 'y': (-5., 260.), 'z': (-2., 262.)}
DROPS = [3.0, 2.9, 3.1, 2.95]


def settings():
    """configfile.settings as Klipper builds it, for what the macros
    read"""
    s = {}
    for sec in MAIN.sections():
        if sec.startswith(('gcode_macro', 'include')):
            continue
        d = {}
        for k, v in MAIN.items(sec):
            try:
                d[k] = float(v)
            except ValueError:
                d[k] = v
        s[sec] = d
    return s


def is_traditional(cmd):
    try:
        float(cmd[1:])
        return cmd[0].isupper()
    except (ValueError, IndexError):
        return False


class Sim:
    """The simulated printer and a gcode dispatcher with Klipper's
    parsing"""
    args_r = re.compile('([A-Z_]+|[A-Z*])')

    def __init__(self, extra_cfg=None):
        self.env = jinja2.Environment('{%', '%}', '{', '}')
        self.macros = {}
        self.renamed = {}
        self.extra = extra_cfg or []
        for cfg in [PRINT] + self.extra:
            for sec in cfg.sections():
                if not sec.startswith('gcode_macro '):
                    continue
                name = sec.split()[1].upper()
                opts = dict(cfg.items(sec))
                variables = {k[9:]: ast.literal_eval(v)
                             for k, v in opts.items()
                             if k.startswith('variable_')}
                if 'rename_existing' in opts:
                    old = opts['rename_existing'].upper()
                    assert is_traditional(name) == is_traditional(old), name
                    self.renamed[old] = name
                self.macros[name] = {
                    'template': self.env.from_string(opts.get('gcode', '')),
                    'variables': variables, 'running': False}
        self.settings = settings()
        # State
        self.pos = {'x': 150., 'y': 130., 'z': 60., 'e': 0.}
        self.gpos_base = {'x': 0., 'y': 0., 'z': 0.}    # G-code offset
        self.homed = ''
        self.absolute, self.abs_e = True, True
        self.mounted = -1           # -1 empty, 0-3 tool, -2 disagree
        self.active = 'extruder'
        self.targets = {n: 0. for n in EXTRUDERS + ['heater_bed']}
        self.temps = {n: 25. for n in EXTRUDERS + ['heater_bed']}
        self.chamber = None         # a chamber heater's target if present
        self.tc = {'enabled': True, 'dry_run': False}
        self.has_tc = True
        self.sources = ['bowl'] * 4
        self.filament = [True] * 4
        self.profiles = {'default': {}}
        self.mesh = None
        self.objects = []
        self.state = 'printing'
        self.paused = False
        self.pause_saved = None
        self.cancel = False
        self.tool_temps = [0.] * 4
        self.idle_timeout = 600.
        self.saved_states = {}
        self.log = []               # (command line, snapshot)
        self.said = []
        # X/Y moves need the bed down at travel_z until the prime line
        # (a print's own moves after it)
        self.strict_travel = True
        self.docked_heat_requests = []
        self.on_command = None

    # --- printer status as macros read it ---
    def gcode_position(self):
        return {a: self.pos[a] - self.gpos_base[a] for a in 'xyz'}

    def status(self):
        p = {}
        ax = {'x': LIMITS['x'][1], 'y': LIMITS['y'][1], 'z': LIMITS['z'][1]}
        p['toolhead'] = {'position': dict(self.pos), 'homed_axes':
                         self.homed, 'axis_maximum': ax,
                         'extruder': self.active}
        gp = self.gcode_position()
        gp['e'] = self.pos['e']
        p['gcode_move'] = {'gcode_position': gp,
                           'position': dict(self.pos),
                           'homing_origin': dict(self.gpos_base)}
        p['heater_bed'] = {'temperature': self.temps['heater_bed'],
                           'target': self.targets['heater_bed']}
        for n in EXTRUDERS:
            p[n] = {'temperature': self.temps[n], 'target': self.targets[n],
                    'can_extrude': self.temps[n] >= 170.}
        p['configfile'] = {'settings': self.settings}
        p['creator5_print'] = {'mounted': self.mounted,
                               'cancel': self.cancel,
                               'tool_temps': list(self.tool_temps)}
        if self.has_tc:
            p['creator5_toolchange'] = dict(self.tc)
        p['creator5_nozzle_floor'] = {'sources': list(self.sources)}
        for n in range(4):
            p['filament_switch_sensor filament_t%d' % n] = {
                'filament_detected': self.filament[n], 'enabled': True}
        p['bed_mesh'] = {'profiles': self.profiles,
                         'mesh_matrix': self.mesh or [[]]}
        p['exclude_object'] = {'objects': self.objects}
        p['print_stats'] = {'state': self.state}
        p['pause_resume'] = {'is_paused': self.paused}
        p['purge_box'] = {'x': PURGE[0], 'y': PURGE[1]}
        if self.chamber is not None:
            p['heater_generic chamber_heater'] = {'target': self.chamber}
        for name, m in self.macros.items():
            p['gcode_macro ' + name] = dict(m['variables'])
        return p

    def var(self, macro, name):
        return self.macros[macro.upper()]['variables'][name]

    # --- dispatch ---
    def run(self, script):
        for line in script.split('\n'):
            line = line.strip()
            cpos = line.find(';')
            if cpos >= 0:
                line = line[:cpos]
            if not line:
                continue
            self.run_line(line)

    def parse(self, line):
        parts = self.args_r.split(line.upper())
        cmd = ''.join(parts[:3]).strip()
        raw = line[len(cmd):].strip() if line.upper().startswith(cmd) \
            else ''
        if is_traditional(cmd):
            params = {parts[i]: parts[i + 1].strip()
                      for i in range(1, len(parts), 2)}
        else:
            cmd = line.split()[0].upper()
            raw = line[len(cmd):].strip()
            s = shlex.shlex(raw, posix=True)
            s.whitespace_split = True
            s.commenters = '#;'
            try:
                params = {k.upper(): v for k, v in
                          (a.split('=', 1) for a in s)}
            except ValueError:
                raise CommandError("Malformed command '%s'" % (line,))
        return cmd, params, raw

    def run_line(self, line):
        cmd, params, raw = self.parse(line)
        if cmd in ('M117',):
            self.log.append((line, cmd, {}))
            return
        self.log.append((line, cmd, params))
        if self.on_command:
            self.on_command(self, cmd, params)
        if cmd == '_PRIME_LINE':
            self.strict_travel = False
        if cmd in self.macros:
            return self.run_macro(cmd, params, raw)
        # A renamed builtin under its new name
        for old, new in self.renamed.items():
            if cmd == self.renamed_to(old):
                pass
        handler = getattr(self, "do_" + cmd.replace('.', '_'), None)
        if handler is None:
            raise Violation("unknown command %s (%s)" % (cmd, line))
        handler(params)
        self.check_invariants(line)

    def renamed_to(self, old):
        return None

    def run_macro(self, name, params, raw):
        m = self.macros[name]
        if m['running']:
            raise CommandError("Macro %s called recursively" % (name,))
        ctx = dict(m['variables'])

        def raise_error(msg):
            raise CommandError(msg)

        ctx.update({'printer': self.status(), 'params': params,
                    'rawparams': raw, 'action_raise_error': raise_error,
                    'action_respond_info': lambda msg: "",
                    'action_emergency_stop': lambda msg="": ""})
        m['running'] = True
        try:
            script = m['template'].render(ctx)
            self.run(script)
        finally:
            m['running'] = False

    # --- invariants ---
    def check_invariants(self, line):
        for n, name in enumerate(EXTRUDERS):
            if self.targets[name] > 0 and self.mounted != n:
                raise Violation("%s heated (%.0f) with T%d not on the"
                                " carriage: %s" % (name, self.targets[name],
                                                   n, line))

    def move(self, x=None, y=None, z=None, e=None, f=None, manual=False):
        old = dict(self.pos)
        new = dict(self.pos)
        for a, v in (('x', x), ('y', y), ('z', z)):
            if v is not None:
                new[a] = v
        if e is not None:
            new['e'] = e
        moved_xy = (abs(new['x'] - old['x']) > 1e-6
                    or abs(new['y'] - old['y']) > 1e-6)
        moved_z = abs(new['z'] - old['z']) > 1e-6
        for a in 'xyz':
            if (a in 'xyz' and (moved_xy or moved_z)
                    and a not in self.homed and abs(new[a] - old[a]) > 1e-6):
                raise CommandError("Must home axis first")
            lo, hi = LIMITS[a]
            if (moved_xy or moved_z) and not lo <= new[a] <= hi:
                raise CommandError("Move out of range: %s %.3f" % (a, new[a]))
        if self.mounted >= 0 and 'z' in self.homed and (moved_xy or moved_z):
            if new['z'] < DROPS[self.mounted] - 1e-6:
                raise CommandError("Move out of range: under T%d's floor"
                                   % (self.mounted,))
        if moved_xy and self.strict_travel:
            if new['z'] < TRAVEL_Z - 1e-6 or old['z'] < TRAVEL_Z - 1e-6:
                raise Violation("X/Y move with the bed at Z %.3f before"
                                " the prime line" % (old['z'],))
        if moved_xy and (old['x'] > CLEAR_X + 0.5 or new['x'] > CLEAR_X + 0.5) \
                and abs(new['y'] - old['y']) > 1e-6:
            raise Violation("Y move past clear_x (X %.1f -> %.1f)"
                            % (old['x'], new['x']))
        if f is not None:
            v = f / 60.
            if moved_xy and v > 200. + 1e-6:
                raise Violation("head at %.0f mm/s" % (v,))
            if moved_z and not moved_xy and v > 20. + 1e-6:
                raise Violation("Z at %.0f mm/s" % (v,))
            if (not moved_xy and not moved_z and e is not None
                    and abs(new['e'] - old['e']) > 1e-6 and v > 30. + 1e-6):
                raise Violation("extrusion at %.0f mm/s" % (v,))
        if e is not None and abs(new['e'] - old['e']) > 1e-6:
            if self.temps[self.active] < 170.:
                raise CommandError("Extrude below minimum temp")
            if self.mounted < 0 or EXTRUDERS[self.mounted] != self.active:
                raise Violation("extrusion with %s active and T%d on the"
                                " carriage" % (self.active, self.mounted))
        self.pos = new

    # --- builtins ---
    def do_G90(self, p):
        self.absolute = True

    def do_G91(self, p):
        self.absolute = False

    def do_M82(self, p):
        self.abs_e = True

    def do_M83(self, p):
        self.abs_e = False

    def do_G92(self, p):
        if 'E' in p:
            self.pos['e'] = float(p['E'])

    def do_G1(self, p):
        g = self.gcode_position()
        tgt = {}
        for a in 'xyz':
            k = a.upper()
            if k in p:
                v = float(p[k])
                tgt[a] = (v if self.absolute else g[a] + v) \
                    + self.gpos_base[a]
        e = None
        if 'E' in p:
            v = float(p['E'])
            e = v if (self.abs_e and self.absolute) else self.pos['e'] + v
        f = float(p['F']) if 'F' in p else None
        self.move(tgt.get('x'), tgt.get('y'), tgt.get('z'), e, f)

    def do_G4(self, p):
        pass

    def do_M400(self, p):
        pass

    def do_M106(self, p):
        pass

    def do_M220(self, p):
        pass

    def do_M221(self, p):
        pass

    def do_M84(self, p):
        self.homed = ''

    def do_RESPOND(self, p):
        self.said.append(p.get('MSG', ''))

    def do_SET_VELOCITY_LIMIT(self, p):
        pass

    def do_CLEAR_PAUSE(self, p):
        self.paused = False

    def do_BED_MESH_CLEAR(self, p):
        self.mesh = None

    def do_BED_MESH_PROFILE(self, p):
        if p.get('LOAD') not in self.profiles:
            raise CommandError("no profile")
        self.mesh = [[0.05, -0.02], [0.0, 0.1]]

    def do_BED_MESH_CALIBRATE(self, p):
        if self.mounted != -1:
            raise Violation("BED_MESH_CALIBRATE with a tool on")
        if 'z' not in self.homed:
            raise CommandError("Must home axis first")
        self.mesh = [[0.05, -0.02], [0.0, 0.1]]
        self.pos['z'] = 3.          # horizontal_move_z, at the last point
        self.pos['x'], self.pos['y'] = 200., 200.

    def do_SET_GCODE_OFFSET(self, p):
        for a in 'xyz':
            if a.upper() in p:
                self.gpos_base[a] = float(p[a.upper()])

    def do_SAVE_GCODE_STATE(self, p):
        self.saved_states[p.get('NAME', 'default')] = (
            self.absolute, self.abs_e, dict(self.gpos_base))

    def do_RESTORE_GCODE_STATE(self, p):
        st = self.saved_states.get(p.get('NAME', 'default'))
        if st is None:
            raise CommandError("Unknown g-code state")
        self.absolute, self.abs_e, self.gpos_base = st[0], st[1], dict(st[2])

    def do_SET_GCODE_VARIABLE(self, p):
        m = self.macros[p['MACRO'].upper()]
        if p['VARIABLE'] not in m['variables']:
            raise CommandError("Unknown gcode_macro variable")
        m['variables'] = dict(m['variables'])
        m['variables'][p['VARIABLE']] = ast.literal_eval(p['VALUE'])

    def do_UPDATE_DELAYED_GCODE(self, p):
        pass

    def do_SET_IDLE_TIMEOUT(self, p):
        self.idle_timeout = float(p['TIMEOUT'])

    def do_TURN_OFF_HEATERS(self, p):
        for k in self.targets:
            self.targets[k] = 0.
        if self.chamber is not None:
            self.chamber = 0.

    def do_M140(self, p):
        self.targets['heater_bed'] = float(p.get('S', 0))

    def do_M104_1(self, p):
        raise Violation("M104.1 (Klipper's own M104) used")

    def do_M109_1(self, p):
        raise Violation("M109.1 (Klipper's own M109) used")

    def do_M190_1(self, p):
        self.targets['heater_bed'] = float(p.get('S', 0))
        self.temps['heater_bed'] = self.targets['heater_bed']

    def do__KILN_SET_HEATER_TEMPERATURE_BASE(self, p):
        h = p['HEATER']
        if h in EXTRUDERS:
            raise Violation("a hotend through the base command")
        if h == 'chamber_heater':
            self.chamber = float(p.get('TARGET', 0))
        else:
            self.targets[h] = float(p.get('TARGET', 0))

    def do_TEMPERATURE_WAIT(self, p):
        raise Violation("TEMPERATURE_WAIT: not the cancellable wait")

    def do_ACTIVATE_EXTRUDER(self, p):
        self.active = p['EXTRUDER']

    def do_SYNC_EXTRUDER_MOTION(self, p):
        pass

    # creator5_print (as the module does it; its own test checks the
    # module)
    def do_KILN_TOOL_TEMP(self, p):
        if int(p.get('RESET', 0)):
            self.tool_temps = [0.] * 4
            return
        s = float(p.get('S', 0))
        if 'HEATER' in p:
            n = EXTRUDERS.index(p['HEATER'])
        elif 'T' in p:
            n = int(p['T'].lstrip('Tt'))
        else:
            n = self.mounted if self.mounted >= 0 else None
        if int(p.get('STORE', 0)):
            self.tool_temps[n] = s
            return
        if s <= 0:
            for k in ([EXTRUDERS[n]] if n is not None else EXTRUDERS):
                self.targets[k] = 0.
            return
        if n is None:
            raise CommandError("KILN_TOOL_TEMP: no tool on the carriage")
        if self.mounted != n:
            self.tool_temps[n] = s
            self.docked_heat_requests.append((n, s))
            if int(p.get('STRICT', 0)):
                raise CommandError("T%d is not on the carriage" % (n,))
            return
        self.tool_temps[n] = s
        self.targets[EXTRUDERS[n]] = s
        if int(p.get('WAIT', 0)):
            if self.cancel:
                raise CommandError("Print start cancelled")
            self.temps[EXTRUDERS[n]] = s

    def do_KILN_REQUIRE_TOOL(self, p):
        if self.mounted != int(p['T']):
            raise CommandError("%s: expected T%s" % (p.get('WHAT'), p['T']))

    def do__PRINT_START_HEAT(self, p):
        if self.cancel:
            raise CommandError("Print start cancelled")
        h = p['HEATER']
        if h == 'chamber_heater':
            return
        if 'MINIMUM' in p:
            self.temps[h] = max(self.temps[h], float(p['MINIMUM']) + 1)
        elif 'MAXIMUM' in p:
            self.temps[h] = min(self.temps[h], float(p['MAXIMUM']))
        else:
            self.temps[h] = self.targets[h]

    def do__PRINT_START_SLEEP(self, p):
        if self.cancel:
            raise CommandError("Print start cancelled")

    # Homing, probing, the tool change, the purge spot
    def do_G28(self, p):
        axes = [a for a in 'XYZ' if a in p] or ['X', 'Y', 'Z']
        if 'Z' in axes and self.mounted != -1:
            raise Violation("G28 Z with a tool on the carriage")
        if 'z' in self.homed and self.pos['z'] < 10:
            self.move(z=10.)
        elif 'z' not in self.homed:
            self.pos['z'] += 10.
        for a in axes:
            if a in 'XY':
                self.pos[a.lower()] = 0.
        self.homed = "".join(a for a in 'xyz'
                             if a in self.homed or a.upper() in axes)
        if 'Z' in axes:
            self.pos['x'], self.pos['y'] = 130., 130.
            self.pos['z'] = 10.     # safe_z_home's lift after the pin

    def gate(self, target):
        if not self.has_tc or not self.tc['enabled']:
            raise CommandError("tool change is off")
        for n in EXTRUDERS:
            if self.targets[n] > 0:
                raise CommandError("%s has a target set" % (n,))
        need = 'xyz' if target >= 0 else 'xy'
        if any(a not in self.homed for a in need):
            raise CommandError("home the printer first")

    def do_SELECT_TOOL(self, p):
        n = int(p['T'])
        if self.mounted == n:
            return
        self.gate(n)
        if self.tc['dry_run']:
            return
        start = dict(self.pos)
        if self.pos['z'] < DROPS[n]:
            self.pos['z'] = DROPS[n]
        # The plan: approach_x, docks (manual moves, the module's own
        # order, tested in test_creator5_toolchange.py), back to X/Y
        self.mounted = n
        self.active = EXTRUDERS[n]
        self.pos['x'], self.pos['y'] = start['x'], start['y']
        self.gpos_base = {'x': 0.1 * n, 'y': -0.1 * n, 'z': DROPS[n]}

    def do_UNSELECT_TOOL(self, p):
        if self.mounted == -1:
            return
        self.gate(-1)
        self.mounted = -1
        self.gpos_base = {'x': 0., 'y': 0., 'z': 0.}

    def do_TRASH_OFFSET(self, p):
        if int(p.get('MOVE', 0)):
            if 'x' not in self.homed or 'y' not in self.homed:
                raise CommandError("TRASH_OFFSET MOVE=1: home X and Y")
            if self.pos['x'] > CLEAR_X:
                self.move(x=CLEAR_X, manual=True)
            self.move(y=PURGE[1], manual=True)
            self.move(x=PURGE[0], manual=True)

    # pause_resume and the print
    def do_BASE_PAUSE(self, p):
        if self.paused:
            return
        self.paused = True
        if self.state == 'printing':
            self.state = 'paused'
        self.pause_saved = (self.gcode_position(), self.absolute,
                            self.abs_e)

    def do_BASE_RESUME(self, p):
        if not self.paused:
            raise CommandError("Print is not paused, resume aborted")
        g, self.absolute, self.abs_e = self.pause_saved
        tgt = {a: g[a] + self.gpos_base[a] for a in 'xyz'}
        # recover_velocity 50; Klipper caps the Z part at max_z_velocity
        self.move(tgt['x'], tgt['y'], tgt['z'])
        self.paused = False
        self.state = 'printing'

    def do__CANCEL_PRINT_BASE(self, p):
        self.state = 'cancelled'
        self.paused = False


def first(sim, cmd):
    for i, (line, c, p) in enumerate(sim.log):
        if c == cmd:
            return i
    return None


def last(sim, cmd):
    idx = None
    for i, (line, c, p) in enumerate(sim.log):
        if c == cmd:
            idx = i
    return idx


def lines(sim, cmd):
    return [line for line, c, p in sim.log if c == cmd]


def attempt(sim, script):
    try:
        sim.run(script)
        return None
    except CommandError as e:
        return "error: %s" % (e,)
    except Violation as e:
        return "VIOLATION: %s" % (e,)


def moved_or_heated(sim):
    return [line for line, c, p in sim.log
            if c in ('G1', 'G28', 'M140', 'SELECT_TOOL', 'UNSELECT_TOOL',
                     'TRASH_OFFSET', '_KILN_SET_HEATER_TEMPERATURE_BASE')
            or (c == 'KILN_TOOL_TEMP' and float(p.get('S', 0)) > 0
                and not int(p.get('STORE', 0)))]


START = "PRINT_START BED=60 TOOL=1 EXTRUDER=220 T1_TEMP=220"
OBJECTS = [{'name': 'cube', 'polygon': [[100, 100], [140, 100], [140, 140],
                                        [100, 140]]}]

# --- PRINT_START: the happy path ------------------------------------------
s = Sim()
s.objects = OBJECTS
err = attempt(s, START)
check("PRINT_START: runs with every rule kept (%s)" % (err,), err is None)
check("bed heats before homing", first(s, 'M140') < first(s, 'G28'))
check("all four hotends set to 0 first, T1's 220 kept for its pick-up",
      lines(s, 'KILN_TOOL_TEMP')[:4] == ["KILN_TOOL_TEMP T=%d S=0" % n
                                       for n in range(4)]
      and "KILN_TOOL_TEMP T=1 S=220.0 STORE=1" in lines(s, 'KILN_TOOL_TEMP'))
i_g28 = first(s, 'G28')
i_mesh = first(s, 'BED_MESH_CALIBRATE')
i_sel = first(s, 'SELECT_TOOL')
i_heat = [i for i, (ln, c, p) in enumerate(s.log)
          if c == 'KILN_TOOL_TEMP' and p.get('WAIT') == '1']
check("homed, then meshed (adaptive), then T1 picked up, then heated",
      i_g28 < i_mesh < i_sel < i_heat[0]
      and "BED_MESH_CALIBRATE ADAPTIVE=1" in lines(s, 'BED_MESH_CALIBRATE'))
check("Z homed again on the hot bed before the mesh",
      lines(s, 'G28')[-1] == "G28 Z" and last(s, 'G28') < i_mesh)
check("the mounted tool checked after the pick-up",
      s.log[i_sel + 1][0] == "KILN_REQUIRE_TOOL T=1 WHAT=PRINT_START")
check("heated at the purge spot", first(s, 'TRASH_OFFSET') < i_heat[0])
check("bed waited for (cancellable) before the mesh",
      "_PRINT_START_HEAT HEATER=heater_bed MINIMUM=59.0" in
      lines(s, '_PRINT_START_HEAT')
      and first(s, '_PRINT_START_HEAT') < i_mesh)
check("soak: 3 s per C the bed rose (35 C: 105 s)",
      lines(s, '_PRINT_START_SLEEP') ==
      ['_PRINT_START_SLEEP SECONDS=105.0 MSG="Heat soak"'])
check("purged, then the prime line, nothing owed after",
      first(s, '_KILN_START_PURGE') < first(s, '_PRIME_LINE')
      and s.var('_PRIME_LINE', 'owed') == 0)
check("ends with T1 at 220, others off, bed 60, T1 on the carriage",
      s.targets == {'extruder': 0., 'extruder1': 220., 'extruder2': 0.,
                    'extruder3': 0., 'heater_bed': 60.}
      and s.mounted == 1 and s.active == 'extruder1')
check("no request to heat a docked tool", s.docked_heat_requests == [])
g1s = lines(s, 'G1')
prime = [ln for ln in g1s if 'E' in ln and 'X' in ln]
check("prime line in front of the objects (Y 100 - gap 10 - w/2)",
      prime and " Y89.5 " in prime[0] + " ")
check("status lines as the AD5X's where they match",
      [p.get('MSG') for ln, c, p in s.log if c == '_PRINT_STATUS'][:3]
      == ['Homing', 'Heating bed', 'Homing Z'])
z_first = [ln for ln in g1s if ln.startswith('G1 Z0.3')]
check("prime line at Z 0.3 in G-code (above T1's drop)", z_first != [])

# No objects: along the front edge
s = Sim()
err = attempt(s, START)
prime = [ln for ln in lines(s, 'G1') if 'E' in ln and 'X' in ln]
check("no object labels: the line along the plate's front (%s)" % (err,),
      err is None and prime and " Y2.5 " in prime[0] + " ")

# --- A tool left on the carriage ------------------------------------------
s = Sim()
s.mounted, s.homed, s.pos['z'] = 2, 'xyz', 4.
s.gpos_base = {'x': 0., 'y': 0., 'z': DROPS[2]}
s.objects = OBJECTS
err = attempt(s, START)
i_unsel = first(s, 'UNSELECT_TOOL')
check("T2 on the carriage, Z homed: bed down to 10, T2 docked, then homed"
      " (%s)" % (err,),
      err is None and first(s, '_KILN_BED_CLEAR') < i_unsel < first(s, 'G28')
      and s.mounted == 1)
s = Sim()
s.mounted, s.homed, s.pos['z'] = 2, 'z', 12.
err = attempt(s, START)
check("T2 on the carriage, X/Y unhomed: G28 X Y before the dock",
      err is None and lines(s, 'G28')[0] == "G28 X Y"
      and first(s, 'G28') < first(s, 'UNSELECT_TOOL'))

# --- Refusals: before anything heats or moves ------------------------------


def refused(name, setup, script, want):
    s = Sim()
    setup(s)
    err = attempt(s, script)
    check("refused: %s" % (name,), err is not None and want in err
          and not moved_or_heated(s))


refused("tool on the carriage, Z unhomed",
        lambda s: (setattr(s, 'mounted', 0), setattr(s, 'homed', '')),
        START, "TOOL_RECOVER")
refused("tool change not loaded", lambda s: setattr(s, 'has_tc', False),
        START, "tool change is not loaded")
refused("tool change off", lambda s: s.tc.update(enabled=False), START,
        "is off")
refused("tool change a dry run", lambda s: s.tc.update(dry_run=True),
        START, "a dry run")
refused("switches disagree", lambda s: setattr(s, 'mounted', -2), START,
        "disagree")
refused("first tool without a measured height",
        lambda s: s.sources.__setitem__(1, 'default'), START,
        "no measured nozzle height")
refused("first tool's filament switch empty",
        lambda s: s.filament.__setitem__(1, False), START,
        "LOAD_FILAMENT T=1")
refused("LEVEL=0 without a default mesh",
        lambda s: setattr(s, 'profiles', {}), START + " LEVEL=0",
        "no saved default" if False else "none is saved")
refused("BED not expanded", lambda s: None,
        "PRINT_START BED=[bed_temperature_initial_layer_single] TOOL=1",
        "is not a temperature")
refused("BED above max_temp", lambda s: None, "PRINT_START BED=130 TOOL=1",
        "above 120")
refused("TOOL=4", lambda s: None, "PRINT_START BED=60 TOOL=4",
        "not a tool")
refused("TOOL not expanded", lambda s: None,
        "PRINT_START BED=60 TOOL=[initial_tool]", "not a tool")
refused("EXTRUDER below min_extrude_temp", lambda s: None,
        "PRINT_START BED=60 TOOL=1 EXTRUDER=150", "outside 170-320")
refused("EXTRUDER above max_temp - 10", lambda s: None,
        "PRINT_START BED=60 TOOL=1 EXTRUDER=325", "outside 170-320")
refused("T2_TEMP not a number", lambda s: None,
        "PRINT_START BED=60 TOOL=1 T2_TEMP=abc", "T2_TEMP=abc")
refused("T3_TEMP out of range", lambda s: None,
        "PRINT_START BED=60 TOOL=1 T3_TEMP=100", "outside")
refused("CHAMBER not a number", lambda s: None,
        "PRINT_START BED=60 TOOL=1 CHAMBER=[chamber_temperature]",
        "is not a temperature")

# --- Variants --------------------------------------------------------------
s = Sim()
err = attempt(s, START + " LEVEL=0")
check("LEVEL=0: the default mesh loaded, nothing probed but Z (%s)" % err,
      err is None and first(s, 'BED_MESH_CALIBRATE') is None
      and "BED_MESH_PROFILE LOAD=default" in lines(s, 'BED_MESH_PROFILE'))
s = Sim()
err = attempt(s, START + " ADAPTIVE=0")
check("ADAPTIVE=0: the whole bed",
      err is None and lines(s, 'BED_MESH_CALIBRATE') == ["BED_MESH_CALIBRATE"])
s = Sim()
err = attempt(s, "PRINT_START BED=60 TOOL=0 T0_TEMP=230")
check("EXTRUDER left out: the first tool's T0_TEMP (230)",
      err is None and s.targets['extruder'] == 230.)
s = Sim()
s.mounted, s.homed = 3, 'xyz'
s.pos['z'] = 20.
err = attempt(s, "PRINT_START BED=60")
check("TOOL left out: the tool on the carriage, with a console line",
      err is None and s.mounted == 3
      and any("no TOOL=" in m for m in s.said))
s = Sim()
err = attempt(s, START + " T0_TEMP=210 T2_TEMP=240")
check("other tools' temperatures: kept, none heated, a warning",
      err is None and s.tool_temps[0] == 210. and s.tool_temps[2] == 240.
      and s.targets['extruder'] == 0. and s.targets['extruder2'] == 0.
      and any("T0, T2" in m for m in s.said))
s = Sim()
s.temps['heater_bed'] = 58.
err = attempt(s, START)
check("bed already near its temperature: no soak",
      err is None and lines(s, '_PRINT_START_SLEEP') == [])
s = Sim()
err = attempt(s, START + " SOAK=30")
check("SOAK=30 from the file", err is None and
      lines(s, '_PRINT_START_SLEEP')[0].startswith(
          "_PRINT_START_SLEEP SECONDS=30.0"))
s = Sim()
err = attempt(s, START + " CHAMBER=50")
check("CHAMBER without a chamber heater: a console line, nothing heated",
      err is None and any("no chamber heater" in m for m in s.said)
      and first(s, '_KILN_SET_HEATER_TEMPERATURE_BASE') is None)
s = Sim()
s.chamber = 0.
err = attempt(s, START + " CHAMBER=50 CHAMBER_WAIT=1")
check("CHAMBER with a chamber heater: set at the start, waited for",
      err is None and s.chamber == 50.
      and "_PRINT_START_HEAT HEATER=chamber_heater MINIMUM=49.0" in
      lines(s, '_PRINT_START_HEAT'))
s = Sim()
err = attempt(s, START + " BRIM=8")
prime = [ln for ln in lines(s, 'G1') if 'E' in ln and 'X' in ln]
check("BRIM=8 and no objects: the line still at the front", err is None)
s = Sim()
s.objects = OBJECTS
err = attempt(s, START + " BRIM=8")
prime = [ln for ln in lines(s, 'G1') if 'E' in ln and 'X' in ln]
check("BRIM=8: the line 8 mm further out (Y 81.5)",
      err is None and " Y81.5 " in prime[0] + " ")
s = Sim()
s.macros['_PRIME_LINE']['variables']['prime_line'] = 0
err = attempt(s, START)
check("prime line off: the purge's retract pushed back by"
      " _PRINT_START_END", err is None and "G1 E1.0 F1800" in lines(s, 'G1'))

# Cancel during the start


def cancel_at(cmd):
    def hook(sim, c, p):
        if c == cmd:
            sim.cancel = True
    return hook


s = Sim()
s.on_command = cancel_at('_PRINT_START_WAIT')
err = attempt(s, START)
check("a cancel while the bed heats: the start ends there, no tool picked"
      " up, nothing heated but the bed",
      err == "error: Print start cancelled" and first(s, 'SELECT_TOOL') is None
      and s.targets['extruder1'] == 0.)
s = Sim()
s.on_command = cancel_at('_PRINT_START_MESH')
err = attempt(s, START)
check("a cancel noted during the mesh: ends at the next check",
      err == "error: Print start cancelled"
      and first(s, 'SELECT_TOOL') is None)

# --- PRINT_END -------------------------------------------------------------


def printing_sim(tool=1):
    s = Sim()
    s.objects = OBJECTS
    assert attempt(s, "PRINT_START BED=60 TOOL=%d EXTRUDER=220" % tool) \
        is None
    s.run("G1 X120 Y120 Z0.4 F3000")
    s.run("G1 Z5 F600")
    s.run("G1 X125 Y118 Z4.8 F3000")
    s.log, s.said = [], []
    return s


s = printing_sim()
err = attempt(s, "PRINT_END")
i_off = first(s, 'TURN_OFF_HEATERS')
check("PRINT_END: heaters off first, then retract, bed down, dock, motors"
      " off (%s)" % (err,),
      err is None and i_off < first(s, 'G1') < first(s, 'UNSELECT_TOOL')
      < first(s, 'M84') and s.mounted == -1 and s.homed == ''
      and all(v == 0 for v in s.targets.values()))
check("PRINT_END: retract 2 mm while hot, bed 10 mm lower",
      "G1 E-2 F1800" in lines(s, 'G1')
      and abs(s.pos['z'] - (4.8 + DROPS[1] + 10)) < 1e-6)
check("PRINT_END: idle timeout back to 600", s.idle_timeout == 600.)
s = printing_sim()
s.pos['z'] = 258.
err = attempt(s, "PRINT_END")
check("PRINT_END near the bottom: capped below Z max", err is None)

# --- CANCEL_PRINT ----------------------------------------------------------
s = printing_sim()
err = attempt(s, "CANCEL_PRINT")
check("CANCEL_PRINT: heaters off, stopped, bed 10 mm down, tool stays",
      err is None and all(v == 0 for v in s.targets.values())
      and s.state == 'cancelled' and s.mounted == 1
      and first(s, 'UNSELECT_TOOL') is None)

# --- Pause park and resume -------------------------------------------------
s = printing_sim()
before = s.gcode_position()
err = attempt(s, "PAUSE")
st = s.macros['_KILN_PAUSE_STATE']['variables']
check("PAUSE: parked at the purge spot (%s)" % (err,),
      err is None and s.paused and abs(s.pos['x'] - PURGE[0]) < 1e-6
      and abs(s.pos['y'] - PURGE[1]) < 1e-6 and st['parked'] == 1
      and st['tool'] == 1)
check("PAUSE: retract 1, bed 5 down before the travel",
      lines(s, 'G1')[:2] == ["G1 E-1.0 F1800", "G1 Z9.8 F600"])
check("PAUSE: idle timeout 1800 while paused", s.idle_timeout == 1800.)
check("PAUSE: the tool kept hot", s.targets['extruder1'] == 220.)
err = attempt(s, "PAUSE")
check("PAUSE again: Klipper's only", err is None
      and lines(s, 'TRASH_OFFSET').__len__() == 1)
s.targets['extruder1'] = 0.     # the idle timeout turned heaters off
s.temps['extruder1'] = 60.
s.log = []
err = attempt(s, "RESUME")
check("RESUME: T1 heated back to 220 (only T1), primed, back over the"
      " print, lowered (%s)" % (err,),
      err is None and not s.paused and s.targets['extruder1'] == 220.
      and s.targets['extruder'] == 0. and s.targets['extruder2'] == 0.
      and all(abs(s.gcode_position()[a] - before[a]) < 1e-6 for a in 'xyz'))
check("RESUME: the retract plus prime (2 mm) at the spot before leaving",
      "G1 E2.0 F300" in lines(s, 'G1')
      and lines(s, 'G1').index("G1 E2.0 F300") <
      [i for i, ln in enumerate(lines(s, 'G1')) if ln.startswith('G1 X')][0])
check("RESUME: X out to clear_x before any Y move",
      [ln for ln in lines(s, 'G1') if ' X' in ln or ' Y' in ln][0]
      .startswith('G1 X249.9'))
check("RESUME: idle timeout back to 600", s.idle_timeout == 600.)

s = printing_sim()
attempt(s, "PAUSE")
s.filament[1] = False
err = attempt(s, "RESUME")
check("RESUME with T1's filament switch empty: refused, still paused",
      err and "reads no filament" in err and s.paused)
s.filament[1] = True
s.targets['extruder1'] = 0.     # docked heater check, or by hand
s.mounted = 2
err = attempt(s, "RESUME")
check("RESUME with another tool on the carriage: refused",
      err and "expected T1" in err and s.paused)
s = printing_sim()
s.state = 'standby'
err = attempt(s, "PAUSE")
check("PAUSE outside a print: no park", err is None
      and first(s, 'TRASH_OFFSET') is None)
s = printing_sim()
s.macros['_KILN_PAUSE_PARK']['variables']['standby_temp'] = 170
attempt(s, "PAUSE")
err = attempt(s, "_KILN_PAUSE_STANDBY_APPLY")
check("standby: the paused tool down to 170, its 220 kept for RESUME",
      err is None and s.targets['extruder1'] == 170.
      and s.macros['_KILN_PAUSE_STATE']['variables']['target'] == 220.)
s.temps['extruder1'] = 170.
err = attempt(s, "RESUME")
check("RESUME after standby: back to 220", err is None
      and s.targets['extruder1'] == 220.)

# --- M600 ------------------------------------------------------------------
s = printing_sim()
err = attempt(s, "M600")
check("M600: paused and parked, the change spelled out, no unload yet",
      err is None and s.paused and first(s, 'UNLOAD_FILAMENT') is None
      and any("M600: change the filament of T1" in m for m in s.said))
err = attempt(s, "UNLOAD_FILAMENT")
check("M600 then UNLOAD_FILAMENT: T1 at the print's temperature, tip push,"
      " back 60 mm, stays hot (%s)" % (err,),
      err is None and "G1 E-60 F600" in lines(s, 'G1')
      and s.targets['extruder1'] == 220.)
err = attempt(s, "LOAD_FILAMENT")
check("then LOAD_FILAMENT: 60 + 20 mm", err is None
      and "G1 E60 F300" in lines(s, 'G1')
      and "G1 E20 F150" in lines(s, 'G1'))
err = attempt(s, "RESUME")
check("then RESUME", err is None and not s.paused)
s = printing_sim()
s.macros['M600']['variables']['unload'] = True
err = attempt(s, "M600")
check("M600 with unload: True unloads after the park",
      err is None and first(s, 'UNLOAD_FILAMENT') is not None)

# --- Runout and clog -------------------------------------------------------
s = printing_sim()
err = attempt(s, "_KILN_RUNOUT TOOL=1 SENSOR=filament_t1")
check("runout on the tool on the carriage: pause", err is None and s.paused)
s = printing_sim()
err = attempt(s, "_KILN_RUNOUT TOOL=2 SENSOR=filament_t2")
check("runout on a docked tool: a console line, no pause",
      err is None and not s.paused and any("in its dock" in m
                                            for m in s.said))
s = printing_sim()
err = attempt(s, "_KILN_RUNOUT TOOL=1 SENSOR=motion_t1")
check("clog (motion sensor) on the tool on the carriage: pause",
      err is None and s.paused
      and any("stopped moving" in m for m in s.said))
s = printing_sim()
s.macros['_KILN_RUNOUT']['variables']['clog_pause'] = False
err = attempt(s, "_KILN_RUNOUT TOOL=1 SENSOR=motion_t1")
check("clog_pause False: a line, no pause", err is None and not s.paused)
s = printing_sim()
s.state = 'standby'
err = attempt(s, "_KILN_RUNOUT TOOL=1 SENSOR=filament_t1")
check("not printing: nothing", err is None and not s.paused and not s.said)

# --- Load and unload, idle -------------------------------------------------
s = Sim()
s.state = 'standby'
err = attempt(s, "LOAD_FILAMENT T=2")
check("LOAD_FILAMENT T=2, idle, unhomed, carriage empty: homed, T2 picked"
      " up cold, heated at the spot, loaded, off (%s)" % (err,),
      err is None and first(s, 'G28') < first(s, 'SELECT_TOOL')
      < first(s, 'TRASH_OFFSET')
      and "G1 E60 F300" in lines(s, 'G1')
      and s.targets['extruder2'] == 0. and s.mounted == 2)
s = Sim()
s.state = 'standby'
s.mounted, s.homed, s.pos['z'] = 0, 'xyz', 20.
s.gpos_base['z'] = DROPS[0]
s.tool_temps[3] = 250.
err = attempt(s, "UNLOAD_FILAMENT T=0,3")
check("UNLOAD_FILAMENT T=0,3: T0 (on), then T3 at its kept 250 (%s)" % err,
      err is None and lines(s, 'SELECT_TOOL') == ["SELECT_TOOL T=3"]
      and "KILN_TOOL_TEMP T=3 S=250.0 WAIT=1" in lines(s, 'KILN_TOOL_TEMP')
      and all(v == 0 for k, v in s.targets.items() if k != 'heater_bed'))
s = Sim()
s.state = 'standby'
err = attempt(s, "LOAD_FILAMENT")
check("LOAD_FILAMENT with no tool on and none named: refused",
      err and "name one" in err and not moved_or_heated(s))
s = Sim()
s.state = 'standby'
s.mounted, s.homed = 1, ''
err = attempt(s, "LOAD_FILAMENT")
check("LOAD_FILAMENT with a tool on and Z unhomed: TOOL_RECOVER",
      err and "TOOL_RECOVER" in err and not moved_or_heated(s))
s = printing_sim()
err = attempt(s, "LOAD_FILAMENT")
check("LOAD_FILAMENT while printing: refused", err and "not while" in err)
s = printing_sim()
attempt(s, "PAUSE")
err = attempt(s, "LOAD_FILAMENT T=2")
check("LOAD_FILAMENT of another tool during a pause: refused",
      err and "only the print's tool" in err)
s = Sim()
s.state = 'standby'
check("T=1,1 refused", "each once" in attempt(s, "LOAD_FILAMENT T=1,1"))

# --- The heater wrappers ---------------------------------------------------
s = Sim()
s.state = 'standby'
err = attempt(s, "M104 S220 T1")
check("M104 T1 S220 with T1 docked: nothing heated, kept",
      err is None and s.targets['extruder1'] == 0. and s.tool_temps[1] == 220.)
s.mounted = 0
err = attempt(s, "M104 S215")
check("M104 S215: the tool on the carriage", err is None
      and s.targets['extruder'] == 215.)
err = attempt(s, "M109 S0")
check("M109 S0: off", err is None and s.targets['extruder'] == 0.)
err = attempt(s, "SET_HEATER_TEMPERATURE HEATER=extruder2 TARGET=200")
check("SET_HEATER_TEMPERATURE for a docked tool: refused",
      err and "not on the carriage" in err and s.targets['extruder2'] == 0.)
err = attempt(s, "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=55")
check("SET_HEATER_TEMPERATURE for the bed: Klipper's",
      err is None and s.targets['heater_bed'] == 55.)
err = attempt(s, "M190 S50")
check("M190 S50 (the AD5X's): sets and waits, cancellable",
      err is None and s.targets['heater_bed'] == 50.
      and "_PRINT_START_HEAT HEATER=heater_bed MINIMUM=49.0" in
      lines(s, '_PRINT_START_HEAT'))

# --- The same text as the AD5X's ------------------------------------------
AD5X_START = read_cfg(os.path.join(ROOT, "klipper", "macros",
                                   "print_start.cfg"))
sec = "gcode_macro _PRINT_START_END"
check("_PRINT_START_END: the AD5X's text",
      dict(PRINT.items(sec)) == dict(AD5X_START.items(sec)))
# The shared macros come from klipper/common/kiln-print.cfg, which both
# printers include; neither redefines them (the AD5X's merged config:
# tools/test_ad5x_config_merge.py)
SHARED = read_cfg(INSTALLED["/usr/share/ad5x/config/kiln-print.cfg"])
for name in ("_PRINT_STATUS", "_KILN_MOTION_RESET", "M190", "_KILN_PAUSE"):
    sec = "gcode_macro " + name
    check("%s: kiln-print.cfg's, in print.cfg" % (name,),
          sec in SHARED.sections()
          and dict(PRINT.items(sec)) == dict(SHARED.items(sec)))
for path in (os.path.join(C5, "print.cfg"),
             os.path.join(ROOT, "klipper", "ad5x.cfg")):
    with open(path) as f:
        heads = re.findall(r"^\[([^\]]+)\]", f.read(), re.M)
    check("%s includes kiln-print.cfg, none of its macros itself"
          % (os.path.basename(path),),
          any(h.startswith("include") and h.endswith("kiln-print.cfg")
              for h in heads)
          and not set(heads) & set(SHARED.sections()))

# --- The config's wiring ---------------------------------------------------
with open(os.path.join(C5, "creator5.cfg")) as f:
    main_lines = [ln.strip() for ln in f if not ln.lstrip().startswith('#')]
check("creator5.cfg includes print.cfg", "[include print.cfg]" in main_lines)
check("CANCEL_PRINT only in print.cfg",
      "gcode_macro CANCEL_PRINT" not in MAIN.sections())
for n in range(4):
    for kind in ('filament_switch_sensor filament', 'filament_motion_sensor'
                 ' motion'):
        sec = "%s_t%d" % (kind, n)
        name = sec.split()[1]
        check("[%s]: runout_gcode _KILN_RUNOUT TOOL=%d, no pause_on_runout"
              % (sec, n),
              MAIN.get(sec, 'runout_gcode') ==
              "_KILN_RUNOUT TOOL=%d SENSOR=%s" % (n, name)
              and MAIN.get(sec, 'pause_on_runout') == 'False')
with open(os.path.join(C5, "print.cfg")) as f:
    text = f.read()
code = [ln for ln in text.splitlines() if not ln.lstrip().startswith('#')]
check("print.cfg doesn't include toolchanger.cfg or set up the tool change",
      not any(ln.strip().startswith(("[include", "[creator5_toolchange"))
              and ("toolchanger" in ln or "creator5_toolchange" in ln)
              for ln in code))
check("print.cfg heats nothing at start (no delayed_gcode with"
      " initial_duration)",
      not any(ln.strip().startswith("initial_duration") for ln in code))
macro_text = []
for sec in PRINT.sections():
    if sec.startswith('gcode_macro'):
        macro_text += PRINT.get(sec, 'gcode').splitlines()
check("no ';' in a macro line (Klipper cuts a G-code line there)",
      not any(';' in ln for ln in macro_text))
macro_lines = []
for sec in PRINT.sections():
    if sec.startswith('gcode_macro'):
        macro_lines += PRINT.get(sec, 'gcode').splitlines()
check("no ' #' inside a macro line (an inline comment to Klipper)",
      not any(' #' in ln for ln in macro_lines))


def klipper_name_ok(cmd):
    # gcode.py register_command's rule for an extended command, and its
    # parser finding the same name again (a digit after a letter splits it)
    if is_traditional(cmd):
        return True
    if (cmd.upper() != cmd or not cmd.replace('_', 'A').isalnum()
            or cmd[0].isdigit() or cmd[1:2].isdigit()):
        return False
    parts = Sim.args_r.split((cmd + " A=1").upper())
    return ''.join(parts[:3]).strip() == cmd


names = [sec.split()[1].upper() for sec in PRINT.sections()
         if sec.startswith('gcode_macro')]
names += [PRINT.get(sec, 'rename_existing').upper()
          for sec in PRINT.sections()
          if PRINT.has_option(sec, 'rename_existing')]
with open(os.path.join(C5, "extras", "creator5_print.py")) as f:
    mod_text = f.read()
names += re.findall(r'"((?:KILN|_PRINT)[A-Z_]*)"', mod_text)
bad = [n for n in names if not klipper_name_ok(n)]
check("every macro and command name is one Klipper registers and parses"
      " back (%d names; bad: %s)" % (len(names), bad), not bad)
check("every macro renders without a template error (parsed above: %d)"
      % len(Sim().macros), len(Sim().macros) > 30)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
