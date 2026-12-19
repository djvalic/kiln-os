#!/usr/bin/env python3
"""[kiln_materials] (klipper/common/extras/kiln_materials.py): each tool's
material as the AD5X's IFS slots (KILN_SET_MATERIAL, KILN_MATERIALS,
printer.kiln_materials, the saved variable), the setup wizard's filament
step (MATERIAL_<n>=, or asked tool by tool), enable: False for a plugin
that manages the filament, on stand-ins.

usage: python3 tools/test_kiln_materials.py
"""
import ast
import importlib
import os
import shlex
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", "common", "extras")]
sys.modules["extras"] = extras
km = importlib.import_module("extras.kiln_materials")

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


class CommandError(Exception):
    pass


class ConfigError(Exception):
    pass


class Section:
    def __init__(self, printer, opts, sections=None):
        self.printer, self.opts = printer, dict(opts)
        self.sections = sections or {}
        self.error = ConfigError

    def get_printer(self):
        return self.printer

    def get(self, k, default=None):
        return self.opts.get(k, default)

    def getboolean(self, k, default=None):
        v = self.opts.get(k)
        return default if v is None else v.lower() in ('1', 'true')

    def getfloat(self, k, default=None, above=None):
        v = float(self.opts.get(k, default))
        if above is not None and v <= above:
            raise ConfigError(k)
        return v

    def get_prefix_options(self, prefix):
        return [k for k in self.opts if k.startswith(prefix)]

    def has_section(self, name):
        return name in self.sections

    def getsection(self, name):
        return Section(self.printer, self.sections[name])


class GCode:
    def __init__(self, printer):
        self.printer, self.cmds, self.log = printer, {}, []

    def register_command(self, name, fn, desc=None):
        self.cmds[name] = fn

    def run_script_from_command(self, script):
        self.log.append(script)
        w = script.split()
        if w[0] == "SAVE_VARIABLE":
            p = dict(a.split("=", 1) for a in shlex.split(script)[1:])
            self.printer.sv.allVariables[p['VARIABLE']] = \
                ast.literal_eval(p['VALUE'])


class GCmd:
    def __init__(self, params):
        self.params, self.out = params, []

    def get(self, k, default=None):
        return self.params.get(k, default)

    def get_int(self, k, default=None, minval=None, maxval=None):
        v = int(self.params.get(k, default))
        if (minval is not None and v < minval) or \
                (maxval is not None and v > maxval):
            raise CommandError("%s out of range" % (k,))
        return v

    def error(self, msg):
        return CommandError(msg)

    def respond_info(self, msg):
        self.out.append(msg)


class Switch:
    def __init__(self, on):
        self.on = on

    def get_status(self, eventtime):
        return {'filament_detected': self.on}


class Tools:
    count = 4

    def __init__(self):
        self.m = -1

    def mounted(self):
        return self.m


class Setup:
    """kiln_setup's helpers the step uses"""
    def __init__(self, answers=()):
        self.answers, self.asked, self.res = list(answers), [], None
        self.steps = {}

    def register_step(self, name, label, handler, after=None,
                      replaces=False, available=None, kiln=False):
        self.steps[name] = (handler, replaces, kiln)
        return True

    def ask(self, title, text, buttons):
        self.asked.append((title, text, buttons))
        return self.answers.pop(0)

    def status(self, message=None, progress=None, action=None):
        pass

    def result(self, text):
        self.res = text

    def step_done(self, message=None):
        pass

    def step_failed(self, message):
        raise CommandError(message)


class Printer:
    command_error = CommandError

    def __init__(self):
        self.objects, self.handlers = {}, {}
        self.sv = types.SimpleNamespace(allVariables={})
        self.objects['save_variables'] = self.sv
        self.objects['gcode'] = GCode(self)
        self.objects['kiln_tools'] = Tools()
        for n, on in enumerate((True, False, True, True)):
            self.objects['filament_switch_sensor filament_t%d' % n] = \
                Switch(on)

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def register_event_handler(self, ev, fn):
        self.handlers[ev] = fn

    def get_reactor(self):
        return types.SimpleNamespace(monotonic=lambda: 0.)


def make(opts=None, saved=None, setup=None, bed=True):
    p = Printer()
    if saved is not None:
        p.sv.allVariables['kiln_materials'] = saved
    if setup is not None:
        p.objects['kiln_setup'] = setup
    o = {'filament_sensor': 'filament_t{tool}'}
    o.update(opts or {})
    sec = Section(p, o, {'heater_bed': {'max_temp': '120'}} if bed else {})
    m = km.load_config(sec)
    if m is not None:
        p.handlers['klippy:connect']()
    return p, m


def run(p, cmd, params):
    g = GCmd(params)
    try:
        p.objects['gcode'].cmds[cmd](g)
        return "\n".join(g.out)
    except CommandError as e:
        return "error: %s" % (e,)


# --- Commands and status ----------------------------------------------------
p, m = make()
st = m.get_status(0)
check("status shape (%s)" % (sorted(st),), sorted(st) == [
    'available', 'last', 'mounted', 'present', 'temperatures',
    'tool_count', 'tools'] and st['present'] == [0, 2, 3]
    and st['tool_count'] == 4 and sorted(st['tools']) == ['0', '1', '2', '3']
    and st['mounted'] is None and st['temperatures']['PETG'] == 250.)
check("each tool's fields as an IFS slot's", sorted(st['tools']['0']) ==
      sorted(['type', 'color', 'temp'] + list(km.SPOOL_FIELDS)))
r = run(p, 'KILN_SET_MATERIAL', {'T': '1', 'TYPE': 'petg', 'COLOR': 'f00'})
check("set T1 PETG red (%s)" % (r,), r == "T1: PETG #FF0000 250C")
check("saved as kiln_materials", p.sv.allVariables['kiln_materials'][1]
      ['type'] == 'PETG' and len(p.sv.allVariables['kiln_materials']) == 4)
check("type temperature used for loading", m.temp(1) == 250.)
r = run(p, 'KILN_SET_MATERIAL', {'T': '1', 'TEMP': '240', 'SPOOL_ID': '7',
                                 'VENDOR': 'Acme'})
check("TEMP and spool fields (%s)" % (r,),
      r == "T1: PETG #FF0000 240C spool 7 Acme" and m.temp(1) == 240.)
r = run(p, 'KILN_SET_MATERIAL', {'T': '1', 'TYPE': 'PETG'})
check("same type keeps the spool", m.status(1)['spool_id'] == 7)
r = run(p, 'KILN_SET_MATERIAL', {'T': '1', 'TYPE': 'ABS'})
check("another type clears the spool (%s)" % (r,),
      m.status(1)['spool_id'] is None and m.status(1)['vendor'] is None)
r = run(p, 'KILN_SET_MATERIAL', {'T': '1', 'BED_TEMP': '125'})
check("BED_TEMP above this bed's max_temp (120) refused (%s)" % (r,),
      "BED_TEMP must be 0-120" in r)
r = run(p, 'KILN_SET_MATERIAL', {'T': '1'})
check("nothing to set refused (%s)" % (r,), "KILN_SET_MATERIAL needs" in r)
r = run(p, 'KILN_SET_MATERIAL', {'T': '4', 'TYPE': 'PLA'})
check("T beyond the tools refused", r.startswith("error"))
r = run(p, 'KILN_SET_MATERIAL', {'T': '2', 'TYPE': 'bad type'})
check("bad TYPE refused (%s)" % (r,), "bad TYPE" in r)
p.objects['kiln_tools'].m = 1
r = run(p, 'KILN_MATERIALS', {})
check("KILN_MATERIALS lists all, marks the carriage's (%s)" % (r,),
      r.splitlines()[1] == "T1: ABS #FF0000 240C (on the carriage)"
      and r.splitlines()[0] == "T0: - -")
check("status mounted is T1's", m.get_status(0)['mounted']['type'] == 'ABS')
check("no material: no temperature", m.temp(0) is None)

# --- Saved values back after a restart ---------------------------------------
saved = p.sv.allVariables['kiln_materials']
p2, m2 = make(saved=saved + [{'type': 'PLA'}])
check("loaded back (extra entries ignored)",
      [m2.status(n) for n in range(4)] == [m.status(n) for n in range(4)])
p3, m3 = make(saved=[{'type': 'bad type', 'temp': -5, 'bed_temp': 500},
                     'junk'])
check("unusable saved values dropped", m3.status(0)['type'] is None
      and m3.status(0)['temp'] is None and m3.status(0)['bed_temp'] is None)
p4, m4 = make({'temp_petg': '235', 'temp_asa': '255'})
run(p4, 'KILN_SET_MATERIAL', {'T': '0', 'TYPE': 'ASA'})
check("temp_<type> options", m4.temp(0) == 255.
      and m4.get_status(0)['temperatures']['PETG'] == 235.)

# --- enable: False (a plugin manages the filament) -------------------------
p5, m5 = make({'enable': 'False', 'temp_pla': '200'}, setup=Setup())
check("enable: False: no object, commands or step", m5 is None
      and not p5.objects['gcode'].cmds
      and not p5.objects['kiln_setup'].steps)

# --- The wizard's filament step ---------------------------------------------
s = Setup()
p6, m6 = make(setup=s)
check("filament step registered as Kiln's, replacing the core step",
      s.steps['filament'][1:] == (True, True))
step = s.steps['filament'][0]
step({'MATERIAL_0': 'pla', 'MATERIAL_2': 'PETG', 'MATERIAL_3': '?'})
check("MATERIAL_<n>= sets tools, ? clears (%s)" % (s.res,), s.res ==
      "T0 PLA (filament), T1 ? (empty), T2 PETG (filament), T3 ? (filament)")
check("no question with MATERIAL_<n>=", not s.asked)
try:
    step({'MATERIAL_4': 'PLA'})
    r = None
except CommandError as e:
    r = str(e)
check("MATERIAL_4 refused on four tools (%s)" % (r,), r and "tools 0-3" in r)
try:
    step({'MATERIAL_1': 'b@d'})
    r = None
except CommandError as e:
    r = str(e)
check("a bad material name refused (%s)" % (r,), r and "not a material" in r)
s.answers = ['PETG', 'keep', 'none', 'TPU']
step({})
check("asked tool by tool (%s)" % (s.res,), len(s.asked) == 4 and s.res ==
      "T0 PETG (filament), T1 ? (empty), T2 ? (filament), T3 TPU (filament)")
t0 = s.asked[0]
check("the question shows the current type and the switch",
      "Now: PLA" in t0[1][0] and "reads filament" in t0[1][1]
      and [b[1] for b in t0[2]] == ['PLA', 'PETG', 'ABS', 'TPU', 'none',
                                    'keep'])
run(p6, 'KILN_SET_MATERIAL', {'T': '0', 'TYPE': 'PA-CF'})
s.asked, s.answers = [], ['same', 'keep', 'keep', 'keep']
step({})
check("a type not on the buttons is offered to keep",
      ('PA-CF', 'same', 'primary') in s.asked[0][2]
      and m6.status(0)['type'] == 'PA-CF')

# --- No heater_bed: the AD5X default bed limit ----------------------------
p7, m7 = make(bed=False)
p8, m8 = make({'filament_sensor': ''})
check("no filament_sensor: present None", m8.get_status(0)['present'] is None)
check("without [heater_bed] the bed limit is %d" % km.BED_TEMP_MAX,
      m7.bed_max == km.BED_TEMP_MAX)

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
