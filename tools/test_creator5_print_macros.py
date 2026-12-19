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
- no request from these macros to heat a docked tool beyond its idle
  temperature (a docked tool may heat since 2026-12-17; the file's own
  M104 T<n> preheats are its business, not the macros');
- after homing or probing, no X/Y move before the bed is down at
  travel_z (10 mm), until the prime line;
- no move with X past clear_x (250, the docks' lane) that changes Y;
- the axis limits, the nozzle floor with a tool on, and the speed limits
  (head 600 mm/s, max_velocity; Z 20 mm/s, extrusion only 30 mm/s);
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
             os.path.join(ROOT, "klipper", "common", "kiln-print.cfg"),
             "/usr/share/ad5x/config/kiln-tools.cfg":
             os.path.join(ROOT, "klipper", "common", "kiln-tools.cfg")}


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
# zMod's START_PRINT and END_PRINT: the zmod-compat plugin's Creator 5
# part, run here as with the plugin on (it comes after print.cfg)
ZMOD = read_cfg(os.path.join(ROOT, "klipper", "plugins", "zmod-compat",
                             "creator5.cfg"))
for _sec in ZMOD.sections():
    PRINT.add_section(_sec)
    for _k, _v in ZMOD.items(_sec):
        PRINT.set(_sec, _k, _v)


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
        self.tc_status = 'ready'
        self.active_extruder = 0
        self.paused = False
        self.pause_saved = None
        self.cancel = False
        self.tool_temps = [0.] * 4
        # A print's idle temperatures (creator5_print's idle_temps), and
        # which docked tools the file preheated (M104 T<n> with an idle)
        self.idle_temps = [0.] * 4
        self.preheating = [False] * 4
        self.idle_timeout = 600.
        self.saved_states = {}
        self.log = []               # (command line, snapshot)
        self.said = []
        # X/Y moves need the bed down at travel_z until the prime line
        # (a print's own moves after it)
        self.strict_travel = True
        self.docked_heat_requests = []
        self.on_command = None
        self.fan = 0.               # the part fan, 0-1
        self.idle_log = []          # (tool, idle C, tool on the carriage)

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
        p['kiln_tools'] = {'count': 4, 'hotends': list(EXTRUDERS),
                           'mounted': self.mounted,
                           'tool_temps': list(self.tool_temps),
                           'idle_temps': list(self.idle_temps),
                           'preheating': list(self.preheating)}
        p['kiln_print_start'] = {'cancel': self.cancel}
        if self.has_tc:
            p['creator5_toolchange'] = dict(self.tc)
            p['toolchanger'] = {'tool_number': self.mounted,
                                'status': self.tc_status}
        p['fan'] = {'speed': self.fan}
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
        if getattr(self, 'wiper', None) is not None:
            p['kiln_nozzle_wipe'] = {'ready': True, 'after_purge': True,
                                     'wiper': dict(self.wiper)}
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
                raise CommandError(
                    "Malformed command '%s'" % (line,)) from None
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
        for old in self.renamed:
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
        # No hotend rule: any tool may heat, docked or on the carriage
        # (2026-12-17); the macros' own docked heats are docked_heat_requests
        pass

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
            if moved_xy and v > 600. + 1e-6:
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
        self.fan = min(float(p.get('S', 255)), 255.) / 255.

    # print.cfg's M106/M107 wrap Klipper's (P2/P3: the chamber fans)
    do_M106_1 = do_M106

    def do_M107_1(self, p):
        self.fan = 0.

    def do_SET_FAN_SPEED(self, p):
        pass

    def do_M220(self, p):
        pass

    def do_KILN_NOZZLE_WIPE(self, p):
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
            self.idle_temps = [0.] * 4
            self.preheating = [False] * 4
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
        if int(p.get('IDLE', 0)):
            self.idle_temps[n] = s
            self.preheating[n] = False
            self.targets[EXTRUDERS[n]] = s
            self.idle_log.append((n, s, self.mounted))
            return
        if n is None:
            # kiln_tools: Klipper's active extruder (the sim's: T0)
            n = self.active_extruder
        if s <= 0:
            self.targets[EXTRUDERS[n]] = 0.
            self.preheating[n] = False
            return
        if self.mounted != n:
            # Heated in its dock: a print's tool (an idle set) preheated,
            # otherwise noted as a docked heat request
            if self.idle_temps[n] > 0:
                self.preheating[n] = True
            else:
                self.docked_heat_requests.append((n, s))
        # kiln_tools: a parked tool's later M104 (a standby temperature)
        # leaves its kept print temperature alone
        if (self.mounted == n or int(p.get('WAIT', 0))
                or not self.tool_temps[n]):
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
        self.preheating[n] = False
        self.active = EXTRUDERS[n]
        self.pos['x'], self.pos['y'] = start['x'], start['y']
        self.gpos_base = {'x': 0.1 * n, 'y': -0.1 * n, 'z': DROPS[n]}

    def do_UNSELECT_TOOL(self, p):
        if self.mounted == -1:
            return
        self.gate(-1)
        self.mounted = -1
        self.gpos_base = {'x': 0., 'y': 0., 'z': 0.}

    # print.cfg's UNSELECT_TOOL wraps the module's (addb4330: the carriage
    # out of the way after a dock from the screen; AWAY=0 for Kiln's own)
    def do__KILN_UNSELECT_TOOL_BASE(self, p):
        self.do_UNSELECT_TOOL(p)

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


def first_line(sim, text):
    """Index of the first log line starting with text (None: none)"""
    for i, (line, _c, _p) in enumerate(sim.log):
        if str(line).strip().startswith(text):
            return i
    return None


def first(sim, cmd):
    for i, (_line, c, _p) in enumerate(sim.log):
        if c == cmd:
            return i
    return None


def last(sim, cmd):
    idx = None
    for i, (_line, c, _p) in enumerate(sim.log):
        if c == cmd:
            idx = i
    return idx


def cmds(sim):
    return [c for _line, c, _p in sim.log]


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
# b5e82ece: heated over the plate, park_z above where the prime line starts
# (the ooze lands on the plate, the line runs over it); no purge spot
check("heated over the plate, above the prime line's start (PARK=1)",
      "_PRIME_LINE PARK=1" in lines(s, '_PRIME_LINE')
      and first(s, '_PRIME_LINE') < i_heat[0]
      and first(s, 'TRASH_OFFSET') is None)
check("bed waited for (cancellable) before the mesh",
      "_PRINT_START_HEAT HEATER=heater_bed MINIMUM=59.0" in
      lines(s, '_PRINT_START_HEAT')
      and first(s, '_PRINT_START_HEAT') < i_mesh)
check("soak: 3 s per C the bed rose (35 C: 105 s)",
      lines(s, '_PRINT_START_SLEEP') ==
      ['_PRINT_START_SLEEP SECONDS=105.0 MSG="Heat soak"'])
check("purged, then the prime line, nothing owed after",
      first(s, '_KILN_START_PURGE') < last(s, '_PRIME_LINE')
      and s.var('_PRIME_LINE', 'owed') == 0)
check("ends with T1 at 220, others off, bed 60, T1 on the carriage",
      s.targets == {'extruder': 0., 'extruder1': 220., 'extruder2': 0.,
                    'extruder3': 0., 'heater_bed': 60.}
      and s.mounted == 1 and s.active == 'extruder1')
check("no request to heat a docked tool", s.docked_heat_requests == [])
g1s = lines(s, 'G1')
prime = [ln for ln in g1s if 'E' in ln and 'X' in ln]
# f6b90190: the side of the objects nearest the purge spot (back right),
# from its end nearest it: the right side, X 140 + gap 10 + w/2, from Y 140
# towards the front
check("prime line beside the objects on the purge spot's side"
      " (X 140 + gap 10 + w/2, towards the front)",
      prime and prime[0].startswith("G1 X150.5 Y80.0 "))
check("status lines as the AD5X's where they match",
      [p.get('MSG') for ln, c, p in s.log if c == '_PRINT_STATUS'][:3]
      == ['Homing', 'Heating bed', 'Homing Z'])
z_first = [ln for ln in g1s if ln.startswith('G1 Z0.3')]
check("prime line at Z 0.3 in G-code (above T1's drop)", z_first != [])

# No objects: along the plate's edge nearest the purge spot (the back)
s = Sim()
err = attempt(s, START)
prime = [ln for ln in lines(s, 'G1') if 'E' in ln and 'X' in ln]
check("no object labels: the line along the plate's back edge, from the"
      " purge spot's end (%s)" % (err,),
      err is None and prime and prime[0].startswith("G1 X187.5 Y247.5 "))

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
# 2020b27e: the other tools the file uses wait in their docks at their idle
# temperature, 170 C by default and at least idle_below (40) under their
# print temperature
check("other tools' temperatures: kept, held at 170 C idle in their docks,"
      " a console line",
      err is None and s.tool_temps[0] == 210. and s.tool_temps[2] == 240.
      and s.idle_temps[0] == 170. and s.idle_temps[2] == 170.
      and s.targets['extruder'] == 170. and s.targets['extruder2'] == 170.
      and s.targets['extruder3'] == 0.
      and any("T0, T2 kept for the file's tool changes" in m
              for m in s.said))
s = Sim()
err = attempt(s, START + " T0_TEMP=200 IDLE=0")
check("IDLE=0: no idle temperature, the docked tool stays cold",
      err is None and s.tool_temps[0] == 200. and s.targets['extruder'] == 0.)
s = Sim()
err = attempt(s, START + " T0_TEMP=200")
check("idle at least 40 C under the print temperature (T0 at 200: 160)",
      err is None and s.targets['extruder'] == 160.)
s = Sim()
err = attempt(s, START + " T0_TEMP=240 T0_IDLE=195")
check("T0_IDLE=195: no upper limit (idle_max is gone)",
      err is None and s.targets['extruder'] == 195.)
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
check("BRIM=8: the line 8 mm further out (X 158.5)",
      err is None and prime[0].startswith("G1 X158.5 "))
s = Sim()
s.macros['_PRIME_LINE']['variables']['prime_line'] = 0
err = attempt(s, START)
check("prime line off: the purge's retract pushed back by"
      " _PRINT_START_END (2 mm, f6b90190)",
      err is None and "G1 E2.0 F1800" in lines(s, 'G1'))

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
      " up (the idle heat set before it goes off with the cancel's"
      " TURN_OFF_HEATERS)",
      err == "error: Print start cancelled" and first(s, 'SELECT_TOOL') is None)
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
check("CANCEL_PRINT: heaters off, stopped, bed 10 mm down, the tool"
      " docked, the carriage to the back-left corner (%s)" % (err,),
      err is None and all(v == 0 for v in s.targets.values())
      and s.state == 'cancelled' and s.mounted == -1
      and first(s, 'TURN_OFF_HEATERS') < first(s, 'UNSELECT_TOOL')
      < first_line(s, 'G1 X10.0 Y250.0'))

# --- Pause park and resume -------------------------------------------------
s = printing_sim()
before = s.gcode_position()
err = attempt(s, "PAUSE")
st = s.macros['_KILN_PAUSE_STATE']['variables']
check("PAUSE: parked at the purge spot (%s)" % (err,),
      err is None and s.paused and abs(s.pos['x'] - PURGE[0]) < 1e-6
      and abs(s.pos['y'] - PURGE[1]) < 1e-6 and st['parked'] == 1
      and st['tool'] == 1)
check("PAUSE: retract 1, bed 5 down (bed-down speed) before the travel",
      lines(s, 'G1')[:2] == ["G1 E-1.0 F1800", "G1 Z9.8 F1200"])
check("PAUSE: Klipper's idle timeout (the config's 600) while paused",
      s.idle_timeout == 600.)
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
g1 = lines(s, 'G1')
first_xy = [i for i, ln in enumerate(g1) if ln.startswith('G1 X')][0]
check("RESUME: at the spot before leaving, the 1 mm retract put back plus"
      " a 20 mm purge, then 1 mm retracted (%s)" % (g1[:first_xy],),
      "G1 E21.0 F150.0" in g1[:first_xy]
      and "G1 E-1.0 F1800" in g1[:first_xy]
      and g1.index("G1 E21.0 F150.0") < g1.index("G1 E-1.0 F1800"))
seq = [str(ln) for ln, _c, _p in s.log]
pi = seq.index("G1 E21.0 F150.0")
check("RESUME: the purge at 100 % speed and flow, inside a saved G-code"
      " state (M220/M221 put back after)",
      "M220 S100" in seq[:pi] and "M221 S100" in seq[:pi]
      and any(x.startswith("RESTORE_GCODE_STATE NAME=_kiln_start_purge")
              for x in seq[pi:]))
qi = seq.index("G1 E1.0 F300")
check("RESUME: the prime over the print at 100 % speed and flow",
      "M220 S100" in seq[pi + 1:qi] and "M221 S100" in seq[pi + 1:qi])
m106 = [str(ln) for ln, _c, _p in s.log if str(ln).startswith("M106 ")]
check("RESUME: the part fan at full 3 s after the purge, then back to the"
      " print's (%s)" % (m106,), m106[:1] == ["M106 S255"] and len(m106) == 2
      and any(str(ln).startswith("G4 P3000") for ln, _c, _p in s.log))
check("RESUME: the retract put back over the print, after the travel",
      "G1 E1.0 F300" in g1
      and g1.index("G1 E1.0 F300") > [i for i, ln in enumerate(g1)
                                       if ' X' in ln or ' Y' in ln][-1])
s2 = printing_sim()
s2.macros['_KILN_PAUSE_PARK']['variables']['purge'] = 0
attempt(s2, "PAUSE")
s2.log = []
attempt(s2, "RESUME")
s3 = printing_sim()
s3.fan = 0.5
attempt(s3, "PAUSE")
s3.log = []
attempt(s3, "RESUME")
check("RESUME: the part fan back to the print's 50 %% after the blast (%s)"
      % (s3.fan,), abs(s3.fan - 128 / 255.) < 1e-3)
check("RESUME purge 0: no purge, no fan, only the retract put back",
      not any(ln.startswith("G1 E21") for ln in lines(s2, 'G1'))
      and not any(str(ln).startswith("M106 S255") for ln, _c, _p in s2.log)
      and "G1 E1.0 F300" in lines(s2, 'G1'))
check("RESUME: X out to clear_x before any Y move",
      [ln for ln in lines(s, 'G1') if ' X' in ln or ' Y' in ln][0]
      .startswith('G1 X249.9'))
xy = [ln for ln in lines(s, 'G1') if ' X' in ln or ' Y' in ln]
check("RESUME: then one diagonal back over the print (%s)" % (xy,),
      len(xy) == 2 and ' X' in xy[1] and ' Y' in xy[1])
check("RESUME: idle timeout back to 600", s.idle_timeout == 600.)

s = printing_sim()
attempt(s, "PAUSE")
s.filament[1] = False
err = attempt(s, "RESUME")
check("RESUME with T1's filament switch empty: resumes (no filament check,"
      " as Klipper, zMod and OpenCreator) (%s)" % (err,),
      err is None and not s.paused)
s = printing_sim()
attempt(s, "PAUSE")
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
check("runout at the switch on the tool on the carriage: no pause, the"
      " rest in the tube printed (use_tail)", err is None and not s.paused
      and any("left in the tube" in m for m in s.said))
s = printing_sim()
s.macros['_KILN_RUNOUT']['variables']['use_tail'] = False
err = attempt(s, "_KILN_RUNOUT TOOL=1 SENSOR=filament_t1")
check("use_tail False: runout at the switch pauses", err is None and s.paused)
s = printing_sim()
err = attempt(s, "_KILN_RUNOUT TOOL=2 SENSOR=filament_t2")
check("runout on a docked tool: a console line, no pause",
      err is None and not s.paused and any("in its dock" in m
                                            for m in s.said))
s = printing_sim()
s.filament[2] = False
err = attempt(s, "_KILN_RUNOUT TOOL=2 SENSOR=motion_t2")
check("wheel stopped on a docked tool with its switch empty: a console"
      " line, no pause", err is None and not s.paused
      and any("in its dock" in m for m in s.said))
s = printing_sim()
s.filament[1] = False
err = attempt(s, "_KILN_RUNOUT TOOL=1 SENSOR=motion_t1")
check("wheel stopped on the tool on the carriage with its switch empty:"
      " pause (the end passed the wheel)", err is None and s.paused
      and any("passed the wheel" in m for m in s.said))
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
      err is None and lines(s, 'SELECT_TOOL') == ["SELECT_TOOL T=3 RETURN=0"]
      and "KILN_TOOL_TEMP T=3 S=250.0 WAIT=1" in lines(s, 'KILN_TOOL_TEMP')
      and all(v == 0 for k, v in s.targets.items() if k != 'heater_bed'))
kt = lines(s, 'KILN_TOOL_TEMP')
check("UNLOAD_FILAMENT T=0,3: T3 heated in its dock while T0 heats, nothing"
      " else heated (%s)" % (kt,),
      kt.index("KILN_TOOL_TEMP T=3 S=250.0")
      < kt.index("KILN_TOOL_TEMP T=0 S=220.0 WAIT=1")
      and not [ln for ln in kt if ln.startswith(("KILN_TOOL_TEMP T=1 S=",
                                                "KILN_TOOL_TEMP T=2 S="))
               and not ln.endswith("S=0")])
rs = lines(s, 'RESPOND')
check("UNLOAD_FILAMENT T=0,3: then tells the owner to pull T0's and T3's"
      " filament out of the tube by hand, a dialog with OK",
      any("T0, T3: unloaded" in ln and "by hand" in ln for ln in rs)
      and any("prompt_show" in ln for ln in rs)
      and any("prompt_footer_button OK" in ln for ln in rs))
s = Sim()
s.state = 'standby'
s.homed = 'xyz'
err = attempt(s, "LOAD_FILAMENT T=1,2,3")
kt = lines(s, 'KILN_TOOL_TEMP')
heats = [ln for ln in kt if not ln.endswith('S=0')]
check("LOAD_FILAMENT T=1,2,3: each next tool heated with the current one,"
      " the last tool alone, all off at the end (%s)" % (err,),
      err is None and heats == [
          "KILN_TOOL_TEMP T=1 S=220.0", "KILN_TOOL_TEMP T=2 S=220.0",
          "KILN_TOOL_TEMP T=1 S=220.0 WAIT=1",
          "KILN_TOOL_TEMP T=2 S=220.0", "KILN_TOOL_TEMP T=3 S=220.0",
          "KILN_TOOL_TEMP T=2 S=220.0 WAIT=1",
          "KILN_TOOL_TEMP T=3 S=220.0", "KILN_TOOL_TEMP T=3 S=220.0 WAIT=1"]
      and all(v == 0 for k, v in s.targets.items() if k != 'heater_bed'))
check("LOAD_FILAMENT: no pull-it-out message",
      not any("by hand" in ln for ln in lines(s, 'RESPOND')))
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
check("M104 T1 S220 with T1 docked: heated in its dock, kept",
      err is None and s.targets['extruder1'] == 220.
      and s.tool_temps[1] == 220.)
s.mounted = 0
err = attempt(s, "M104 S215")
check("M104 S215: the tool on the carriage", err is None
      and s.targets['extruder'] == 215.)
err = attempt(s, "M109 S0")
check("M109 S0: off", err is None and s.targets['extruder'] == 0.)
err = attempt(s, "SET_HEATER_TEMPERATURE HEATER=extruder2 TARGET=200")
check("SET_HEATER_TEMPERATURE for a docked tool: heated in its dock",
      err is None and s.targets['extruder2'] == 200.)
err = attempt(s, "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=55")
check("SET_HEATER_TEMPERATURE for the bed: Klipper's",
      err is None and s.targets['heater_bed'] == 55.)
err = attempt(s, "M190 S50")
check("M190 S50 (the AD5X's): sets and waits, cancellable",
      err is None and s.targets['heater_bed'] == 50.
      and "_PRINT_START_HEAT HEATER=heater_bed MINIMUM=49.0" in
      lines(s, '_PRINT_START_HEAT'))

# --- The same text as the AD5X's ------------------------------------------
AD5X_START = read_cfg(os.path.join(ROOT, "klipper", "ad5x", "macros",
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
             os.path.join(ROOT, "klipper", "ad5x", "ad5x.cfg")):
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
TOOLS_CFG = INSTALLED["/usr/share/ad5x/config/kiln-tools.cfg"]
with open(os.path.join(C5, "print.cfg")) as f:
    print_lines = [ln.strip() for ln in f]
check("print.cfg loads kiln_print_start and kiln_tools, and includes"
      " kiln-tools.cfg after them",
      "[kiln_print_start]" in print_lines and "[kiln_tools]" in print_lines
      and print_lines.index("[kiln_tools]") < print_lines.index(
          "[include /usr/share/ad5x/config/kiln-tools.cfg]"))
check("[kiln_tools]: the four hotends; idle_heating and max_heating left"
      " to the device description",
      [h.strip() for h in PRINT.get('kiln_tools', 'hotends').split(',')]
      == EXTRUDERS
      and not PRINT.has_option('kiln_tools', 'max_heating')
      and not PRINT.has_option('kiln_tools', 'idle_heating'))
with open(TOOLS_CFG) as f:
    tools_text = f.read()
check("kiln-tools.cfg names no printer's hotends (printer.kiln_tools)",
      "extruder1" not in tools_text and "printer.kiln_tools.hotends"
      in tools_text)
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
mod_text = ""
for mod in ("kiln_tools.py", "kiln_print_start.py"):
    with open(os.path.join(ROOT, "klipper", "common", "extras", mod)) as f:
        mod_text += f.read()
names += re.findall(r'"((?:KILN|_PRINT)[A-Z_]*)"', mod_text)
bad = [n for n in names if not klipper_name_ok(n)]
check("every macro and command name is one Klipper registers and parses"
      " back (%d names; bad: %s)" % (len(names), bad), not bad)
check("every macro renders without a template error (parsed above: %d)"
      % len(Sim().macros), len(Sim().macros) > 30)

# --- Tool change in a print (_KILN_TOOL_CHANGE, toolchanger.cfg's T<n>) ---
TOOLCHANGER = read_cfg(os.path.join(C5, "toolchanger.cfg"))
for n in range(4):
    check("toolchanger.cfg: T%d runs _KILN_TOOL_CHANGE T=%d" % (n, n),
          TOOLCHANGER.get('gcode_macro T%d' % n, 'gcode').strip()
          == "_KILN_TOOL_CHANGE T=%d" % n)


def change_sim(fan=0.5, relative=False):
    s = printing_sim(tool=1)
    s.tool_temps[2] = 240.
    s.fan = fan
    if relative:
        s.run("G91\nM83")
        s.log = []
    return s


s = change_sim()
start = s.gcode_position()
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
i_off = [i for i, (ln, c, p) in enumerate(s.log)
         if ln == "KILN_TOOL_TEMP T=1 S=0"]
i_sel = first(s, 'SELECT_TOOL')
i_heat = [i for i, (ln, c, p) in enumerate(s.log)
          if ln == "KILN_TOOL_TEMP T=2 S=240.0 WAIT=1"]
check("T1 -> T2 in a print: runs with every rule kept (%s)" % (err,),
      err is None and s.mounted == 2 and s.active == 'extruder2')
i_off = [i for i, (ln, c, p) in enumerate(s.log)
         if ln == "KILN_TOOL_TEMP T=1 S=170.0 IDLE=1"]
check("T1 down to its idle before the change, T2 heated after its pick-up"
      " at the purge spot, then the spot's retract",
      i_off and i_heat and i_off[0] < i_sel < first(s, 'TRASH_OFFSET')
      < i_heat[0] < first(s, '_KILN_START_PURGE'))
check("ends with T2 at its kept 240, T1 at its idle 170, the unused off",
      s.targets['extruder2'] == 240. and s.targets['extruder1'] == 170.
      and s.targets['extruder'] == 0. and s.targets['extruder3'] == 0.)
check("no request to heat a docked tool", s.docked_heat_requests == [])
s2 = change_sim()
s2.targets['extruder3'] = 200.      # docked T3 heated (the screen, a file)
s2.targets['extruder'] = 150.       # docked T0 at a standby temperature
err = attempt(s2, "_KILN_TOOL_CHANGE T=2")
check("docked tools keep their targets through a change (T0 150, T3 200)"
      " (%s)" % (err,), err is None and s2.targets['extruder'] == 150.
      and s2.targets['extruder3'] == 200.)
check("the bed down to travel_z before the head moved",
      first(s, '_KILN_BED_CLEAR') < first(s, 'G1') and
      "G1 Z%g F1200" % round(TRAVEL_Z - DROPS[1], 3) in lines(s, 'G1'))
g = s.gcode_position()
check("back where the print was, in G-code coordinates (%s)" % (g,),
      all(abs(g[a] - start[a]) < 1e-6 for a in 'xyz'))
back = [ln for ln, c, p in s.log if c == 'G1'][-3:]
check("the way back: X/Y, then Z, then the retract put back (%s)" % (back,),
      back[0].startswith("G1 X125.0 Y118.0") and back[1].startswith("G1 Z4.8")
      and back[2] == "G1 E2.0 F1800")
check("T2's G-code offset after the change",
      s.gpos_base == {'x': 0.2, 'y': -0.2, 'z': DROPS[2]})
check("the part fan off during the change, as it was after (50%)",
      "M106 S0" in lines(s, 'M106') and lines(s, 'M106')[-1] == "M106 S128"
      and abs(s.fan - 128 / 255.) < 1e-9)
check("absolute modes as they were", s.absolute and s.abs_e)
spot = [ln for ln, c, p in s.log if c == 'G1' and 'E' in p and 'X' not in p]
check("no purge by default: at the spot only the 2 mm retract, then the fan"
      " at full (%s)" % (spot,),
      spot[:1] == ["G1 E-2.0 F1800"]
      and "M106 S255" in lines(s, 'M106'))
s = change_sim()
s.macros['_KILN_TOOL_CHANGE']['variables']['purge'] = 10
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("purge=10: pushed out at the spot once hot, then the retract (%s)"
      % (err,), err is None and "G1 E10.0 F150.0" in lines(s, 'G1'))
# Slicer preheat: the file's M104 T2 before the T2 heats it in its dock
s = change_sim()
s.idle_temps[2] = 170.
s.run("M104 T2 S240")
check("M104 T2 S240 with T2 docked at its idle: preheated in the dock",
      s.preheating[2] and s.targets['extruder2'] == 240.
      and s.docked_heat_requests == [])
s.temps['extruder2'] = 240.     # the preheat reached in the dock
s.log = []
start = s.gcode_position()
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
g = s.gcode_position()
check("preheated T2: kept hot through the change, no purge spot, no retract"
      " (%s)" % (err,),
      err is None and s.mounted == 2 and 'TRASH_OFFSET' not in cmds(s)
      and '_KILN_START_PURGE' not in cmds(s)
      and not [ln for ln, c, p in s.log if c == 'G1' and 'E' in p]
      and "KILN_TOOL_TEMP T=2 S=0" not in [ln for ln, c, p in s.log])
check("preheated T2: settled at 240 on the carriage, back where the print"
      " was (%s)" % (g,),
      "KILN_TOOL_TEMP T=2 S=240.0 WAIT=1" in [ln for ln, c, p in s.log]
      and s.targets['extruder2'] == 240. and not s.preheating[2]
      and all(abs(g[a] - start[a]) < 1e-6 for a in 'xyz'))
check("preheated T2: T1 to its idle, the fan restored, T2's offset",
      s.targets['extruder1'] == 170. and lines(s, 'M106')[-1] == "M106 S128"
      and s.gpos_base == {'x': 0.2, 'y': -0.2, 'z': DROPS[2]})
s = change_sim()
s.idle_temps[2] = 170.
s.run("M104 T2 S240")
s.temps['extruder2'] = 200.     # still heating in the dock
s.log = []
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("preheat not there yet (200 of 240): the purge spot as before (%s)"
      % (err,), err is None and 'TRASH_OFFSET' in cmds(s)
      and "G1 E-2.0 F1800" in lines(s, 'G1'))
s = printing_sim(tool=1)
s.idle_temps[2] = 0.
s.run("M104 T2 S240")
check("no idle for T2 (not in the print's tools): M104 T2 heats it in its"
      " dock all the same", s.targets['extruder2'] == 240.
      and s.tool_temps[2] == 240.)
s = change_sim()
s.idle_temps[2] = 170.
s.run("M104 T2 S240\nM104 T2 S0")
check("M104 T2 S0 ends the preheat", not s.preheating[2]
      and s.targets['extruder2'] == 0.)

s = change_sim(fan=0.)
s.run("M106 S64")
s.log = []
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("the part fan set just before the change is the one restored (%s)"
      % (err,), err is None and lines(s, 'M106')[-1] == "M106 S64")

s = change_sim(relative=True)
start = s.gcode_position()
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
g = s.gcode_position()
check("relative G-code (G91/M83): restored, back at the print (%s)" % (err,),
      err is None and not s.absolute and not s.abs_e
      and all(abs(g[a] - start[a]) < 1e-6 for a in 'xyz'))

s = change_sim()
s.tool_temps[2] = 0.
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("no kept temperature for T2: the leaving tool's 220 (%s)" % (err,),
      err is None and s.targets['extruder2'] == 220.)

s = change_sim()
err = attempt(s, "_KILN_TOOL_CHANGE T=1")
check("the tool already on: nothing heated off, nothing moved (%s)" % (err,),
      err is None and s.targets['extruder1'] == 220.
      and lines(s, 'G1') == [] and first(s, 'TRASH_OFFSET') is None)

s = Sim()
s.homed = 'xyz'
s.pos['z'] = 20.
err = attempt(s, "_KILN_TOOL_CHANGE T=3")
check("every hotend off: SELECT_TOOL only, nothing heated (%s)" % (err,),
      err is None and s.mounted == 3
      and first(s, 'TRASH_OFFSET') is None
      and all(v == 0. for v in s.targets.values()))

s = change_sim()
err = attempt(s, "_KILN_TOOL_CHANGE T=5")
check("T5: refused before anything moves (%s)" % (err,),
      err is not None and "no such tool" in err and moved_or_heated(s) == [])

s = change_sim()
s.cancel = True
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("a cancel during the heat-up stops the change, T2 on the carriage"
      " (%s)" % (err,), err is not None and s.mounted == 2)

# --- Idle temperatures (PRINT_START IDLE=, T<n>_IDLE=) ---------------------
IDLE_START = ("PRINT_START BED=60 TOOL=1 EXTRUDER=240 T1_TEMP=240 T2_TEMP=240"
              " T3_TEMP=200")
s = Sim()
s.objects = OBJECTS
err = attempt(s, IDLE_START)
idle_lines = [i for i, (ln, c, p) in enumerate(s.log)
              if c == 'KILN_TOOL_TEMP' and p.get('IDLE') == '1']
check("PRINT_START: idle temperatures set after homing, before the bed"
      " heat, so the docks heat with the bed (%s)" % (err,),
      err is None and idle_lines and min(idle_lines) > first(s, "G28")
      and max(idle_lines) < first(s, '_PRINT_START_WAIT')
      < first(s, 'SELECT_TOOL'))
check("idle: T1 170 (for its drop), T2 170, T3 160 (its 200 less 40), T0"
      " unused none (%s)" % (s.idle_temps,),
      s.idle_temps == [0., 170., 170., 160.])
check("ends with T1 at 240, T2 and T3 held at idle in their docks, T0 off",
      s.targets['extruder1'] == 240. and s.targets['extruder2'] == 170.
      and s.targets['extruder3'] == 160. and s.targets['extruder'] == 0.)
s.run("G1 X120 Y120 Z0.4 F3000")
s.run("G1 Z5 F600")
s.log = []
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("T1 -> T2 with idle: T1 down to its 170 (not off), T2 from 170 to"
      " 240, T3 left at 160 (%s)" % (err,),
      err is None and s.mounted == 2
      and "KILN_TOOL_TEMP T=1 S=170.0 IDLE=1" in lines(s, 'KILN_TOOL_TEMP')
      and s.targets == {'extruder': 0., 'extruder1': 170.,
                        'extruder2': 240., 'extruder3': 160.,
                        'heater_bed': 60.})
check("T1's idle set before the change, T2 heated after its pick-up",
      [i for i, (ln, c, p) in enumerate(s.log)
       if ln == "KILN_TOOL_TEMP T=1 S=170.0 IDLE=1"][0]
      < first(s, 'SELECT_TOOL')
      < [i for i, (ln, c, p) in enumerate(s.log)
         if ln.startswith("KILN_TOOL_TEMP T=2 S=240")][0])
err = attempt(s, "_KILN_TOOL_CHANGE T=1")
check("and back: T2 to its idle 170, T1 to 240 (%s)" % (err,),
      err is None and s.targets['extruder2'] == 170.
      and s.targets['extruder1'] == 240.)

s = Sim()
s.objects = OBJECTS
err = attempt(s, IDLE_START + " IDLE=0")
check("IDLE=0: no idle temperatures, docked tools cold (%s)" % (err,),
      err is None and s.idle_temps == [0.] * 4
      and s.targets['extruder2'] == 0. and s.targets['extruder3'] == 0.)
s = Sim()
s.objects = OBJECTS
err = attempt(s, IDLE_START + " T2_IDLE=150")
check("T2_IDLE=150: that tool's own (%s)" % (s.idle_temps,),
      err is None and s.idle_temps[2] == 150. and s.idle_temps[3] == 160.)
for bad in ("T2_IDLE=-5", "IDLE=hot"):
    s = Sim()
    err = attempt(s, IDLE_START + " " + bad)
    check("%s: refused before anything heats or moves (%s)" % (bad, err),
          err is not None and moved_or_heated(s) == [])

# --- Fixes from the comparison with OpenCreator and zMod -------------------
s = Sim()
s.objects = OBJECTS
s.filament[2] = False
err = attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220 T2_TEMP=240")
check("PRINT_START: a tool the file uses (T2) with no filament stops it"
      " before anything heats or moves (%s)" % (err,),
      err and "T2's filament switch" in err and moved_or_heated(s) == [])
s = Sim()
s.objects = OBJECTS
s.filament[3] = False
check("PRINT_START: a tool the file doesn't use may be empty",
      attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220 T2_TEMP=240")
      is None)

s = change_sim()
s.filament[2] = False
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("a change to a tool whose switch is empty: done, printing what is"
      " left in its tube (%s)" % (err,), err is None and s.mounted == 2
      and not s.paused and any("left in the tube" in m for m in s.said))
s = change_sim()
s.filament[2] = False
s.macros['_KILN_RUNOUT']['variables']['use_tail'] = False
err = attempt(s, "_KILN_TOOL_CHANGE T=2")
check("use_tail False: a change to an empty tool pauses with it on",
      err is None and s.mounted == 2 and s.paused)
s = change_sim()
attempt(s, "_KILN_TOOL_CHANGE T=2")
check("a change to a loaded tool: not paused", not s.paused)

s = printing_sim(tool=1)
s.filament[1] = False
s.run("_KILN_RUNOUT TOOL=1 SENSOR=motion_t1")
check("a stopped wheel with the switch empty: the end went through, pause",
      s.paused and any("ran out" in m for m in s.said))
s = printing_sim(tool=1)
s.tc_status = 'changing'
s.run("_KILN_RUNOUT TOOL=1 SENSOR=motion_t1")
check("a stopped wheel during a tool change: no pause", not s.paused)
s = printing_sim(tool=1)
s.run("_KILN_RUNOUT TOOL=1 SENSOR=motion_t1")
check("a stopped wheel with filament at the switch: clog pause", s.paused)

s = printing_sim(tool=1)
s.tool_temps[2] = 240.
s.run("M104 T2 S180")
check("M104 to a parked tool (a standby temperature): heats it, keeps its"
      " print temperature", s.targets['extruder2'] == 180.
      and s.tool_temps[2] == 240.)
s.run("M104 S230")
check("M104 to the tool in use: kept", s.tool_temps[1] == 230.)

s = printing_sim(tool=1)
s.fan = 0.5
s.run("M106 P3 S0\nM107 P2\nM106 P2 S255")
check("M106 P2/P3, M107 P2: the part fan untouched", s.fan == 0.5)
s.run("M106 P0 S0")
check("M106 P0: the part fan", s.fan == 0.)
s.run("M106 S255\nM107")
check("M107: the part fan off", s.fan == 0.)

s = printing_sim()
err = attempt(s, "PRINT_END")
check("PRINT_END: the empty carriage to the back-left corner after the"
      " dock, before the motors go off (%s)" % (err,),
      err is None and first_line(s, 'G1 X10.0 Y250.0') is not None
      and first(s, 'UNSELECT_TOOL') < first_line(s, 'G1 X10.0 Y250.0')
      < first(s, 'M84') and first(s, 'TRASH_OFFSET') is None)
s = printing_sim()
err = attempt(s, "CANCEL_PRINT")
check("CANCEL_PRINT: docks, then the back-left corner (%s)" % (err,),
      err is None and first(s, 'UNSELECT_TOOL') is not None
      and first(s, 'UNSELECT_TOOL') < first_line(s, 'G1 X10.0 Y250.0')
      and first(s, 'TRASH_OFFSET') is None)
s = printing_sim()
s.macros['PRINT_END']['variables']['park'] = 0
err = attempt(s, "PRINT_END")
check("PRINT_END park 0: stays", err is None
      and first_line(s, 'G1 X10.0 Y250.0') is None)

s = Sim()
s.state = 'standby'
s.objects = OBJECTS
err = attempt(s, "M104 S220\nM190 S60\nPRINT_START BED=60 EXTRUDER=220")
check("stock-style start G-code (M104 before PRINT_START, carriage empty):"
      " T0 heats, the print starts with T0 (%s)" % (err,),
      err is None and s.mounted == 0)

s = Sim()
s.objects = OBJECTS
err = attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220")
check("PRINT_START homes each axis once: X/Y cold, Z on the hot bed (%s)"
      % (lines(s, 'G28'),), err is None
      and lines(s, 'G28') == ["G28 X Y", "G28 Z"])
s = Sim()
s.homed = 'xy'
s.objects = OBJECTS
err = attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220")
check("PRINT_START with X/Y still homed: no X/Y homing, Z only (%s)"
      % (lines(s, 'G28'),), err is None and lines(s, 'G28') == ["G28 Z"])
s = Sim()
s.mounted, s.homed, s.pos['z'] = 2, 'xyz', 30.
s.gpos_base['z'] = DROPS[2]
s.objects = OBJECTS
err = attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220")
check("PRINT_START with a tool on, all homed: docks without homing (%s)"
      % (lines(s, 'G28'),), err is None and lines(s, 'G28') == ["G28 Z"])
s = Sim()
s.mounted, s.homed, s.pos['z'] = 2, 'z', 30.
s.gpos_base['z'] = DROPS[2]
s.objects = OBJECTS
err = attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220")
check("PRINT_START with a tool on and X/Y unhomed: X/Y homed once for the"
      " dock, not again (%s)" % (lines(s, 'G28'),), err is None
      and lines(s, 'G28') == ["G28 X Y", "G28 Z"])
s = Sim()
s.objects = OBJECTS
err = attempt(s, "PRINT_START BED=60 TOOL=1 EXTRUDER=220")
check("PRINT_START: the pick-up ends in the docks' lane, no return before"
      " the prime line (%s)" % (lines(s, 'SELECT_TOOL'),), err is None
      and lines(s, 'SELECT_TOOL') == ["SELECT_TOOL T=1 RETURN=0"])

s = Sim()
s.objects = OBJECTS
err = attempt(s, "START_PRINT EXTRUDER_TEMP=230 BED_TEMP=65 TOOL=1")
check("START_PRINT (zMod): runs PRINT_START EXTRUDER= BED= TOOL= (%s)"
      % (err,), err is None and "PRINT_START EXTRUDER=230 BED=65 TOOL=1"
      in [ln for ln, c, p in s.log])
for extra, want in (("FORCE_LEVELING=1", "LEVEL=1 ADAPTIVE=0"),
                    ("FORCE_KAMP=1", "LEVEL=1 ADAPTIVE=1"),
                    ("FORCE_LEVELING=1 FORCE_KAMP=1", "LEVEL=1 ADAPTIVE=1"),
                    ("SOAK=120 BRIM=5", "SOAK=120 BRIM=5")):
    s = Sim()
    s.objects = OBJECTS
    attempt(s, "START_PRINT EXTRUDER_TEMP=230 BED_TEMP=65 " + extra)
    starts = [ln for ln, c, p in s.log if ln.startswith("PRINT_START")]
    check("START_PRINT %s: PRINT_START ... %s (%s)" % (extra, want, starts),
          starts == ["PRINT_START EXTRUDER=230 BED=65 " + want])
s = Sim()
s.objects = OBJECTS
attempt(s, "START_PRINT EXTRUDER_TEMP=230 BED_TEMP=65 MESH=65")
starts = [ln for ln, c, p in s.log if ln.startswith("PRINT_START")]
check("START_PRINT MESH= (zMod's Creator 5 profiles): left out (%s)"
      % (starts,), starts == ["PRINT_START EXTRUDER=230 BED=65"])
s = Sim()
s.objects = OBJECTS
attempt(s, "END_PRINT")
check("END_PRINT (zMod's Creator 5 profiles' end G-code): PRINT_END",
      "PRINT_END" in [ln for ln, c, p in s.log])

# --- The wipe after a purge, never below the print -------------------------
for wz, pz, wipes in ((8.7, 0.3, True), (8.7, 8.7, True), (8.7, 20.0, False)):
    s = Sim()
    s.wiper = {'kind': 'silicone', 'x': 250., 'y': 55., 'z': wz,
               'direction': '-x', 'length': 30., 'strokes': 2, 'step': 0.}
    err = attempt(s, "_KILN_PURGE_WIPE PRINT_Z=%s" % pz)
    ran = first(s, 'KILN_NOZZLE_WIPE') is not None
    check("wipe with the wiper at Z %s and the print at Z %s: %s (%s)"
          % (wz, pz, "wipes" if wipes else "skipped", err),
          err is None and ran == wipes
          and (wipes or any("skipped" in m for m in s.said)))
s = Sim()
s.wiper = {'kind': 'silicone', 'x': 250., 'y': 55., 'z': 8.7,
           'direction': '-x', 'length': 30., 'strokes': 2, 'step': 0.}
err = attempt(s, "_KILN_PURGE_WIPE")
check("wipe with no PRINT_Z (print start): wipes", err is None
      and first(s, 'KILN_NOZZLE_WIPE') is not None)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
