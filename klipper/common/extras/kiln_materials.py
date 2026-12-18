# Filament materials: what Kiln keeps about the filament in a slot or a
# tool (type, color, handling temperature, the spool's details), and
# [kiln_materials], each tool's material on a printer with several hotends
# ([kiln_tools], the Creator 5).
#
# The helpers (parse_*, the type -> temperature table, update_material,
# load_material, material_status) are shared: the AD5X IFS module (ifs.py)
# keeps its slots' materials with them (IFS_SET_MATERIAL, ifs_materials),
# and [kiln_materials] keeps the tools' the same way, so a tool takes the
# same fields, parameters and rules as an IFS slot.
#
# [kiln_materials]:
#   KILN_SET_MATERIAL T=<n> TYPE= COLOR= TEMP= SPOOL_ID= VENDOR= NAME=
#                     FILAMENT_ID= BED_TEMP=
#       as IFS_SET_MATERIAL SLOT=: absent = keep, empty = clear, a new TYPE
#       clears the spool's details
#   KILN_MATERIALS     each tool's material
#   printer.kiln_materials: available, tool_count, tools ("0".."n-1": type,
#       color, temp, spool_id, vendor, name, filament_id, bed_temp), mounted
#       (the tool on the carriage's, or None), temperatures (type -> C),
#       present (the tools whose filament_sensor reads filament, None
#       without one), last (the wizard step's result). Moonraker's
#       kiln_lanes writes OrcaSlicer's lane_data from it (tool n = lane
#       n+1), as from the AD5X's ifs_materials.
#   Saved as the variable kiln_materials (a list of dicts, one per tool).
#   temp_<type>: a type's handling temperature (adds or replaces one of
#   MATERIAL_TEMPS), as [ifs] has. LOAD_FILAMENT and the like heat a tool
#   to its temp when the print set none.
#   The setup wizard's filament step (MATERIAL_<n>= for tool n, as the
#   AD5X's MATERIAL_<slot>=; without any, it asks tool by tool).
#   filament_sensor: the switch that says a tool has filament, {tool} for
#   its number (e.g. filament_t{tool}); the step shows which tools have.
#
# enable: False when a plugin manages the filament instead (its plugin.cfg
# sets it, as [ifs] enable: False on the AD5X; docs/plugin-api.md, "A
# plugin that manages the filament"): no kiln_materials object, no
# commands, no filament step (the plugin may register its own with
# register_step("filament", ..., replaces=True)).
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import re

# Nozzle temperature to move each material at (handling, not printing),
# as FX's ifs_materials.py uses. Override or add with temp_<type>.
MATERIAL_TEMPS = {"PLA": 220., "PLA-CF": 220., "SILK": 230., "TPU": 230.,
                  "ABS": 250., "PETG": 250., "PETG-CF": 250.}

def parse_color(text):
    """'#RRGGBB', 'RRGGBB', '#RGB' or 'RGB' -> (r, g, b) 0..255, or None."""
    m = re.match(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", (text or "").strip())
    if not m:
        return None
    digits = m.group(1)
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    v = int(digits, 16)
    return (v >> 16 & 0xff, v >> 8 & 0xff, v & 0xff)

def format_color(text):
    """Normalised '#RRGGBB', or None for an empty or invalid colour."""
    rgb = parse_color(text)
    return "#%02X%02X%02X" % rgb if rgb else None

def parse_material(text):
    """Material name (upper case) or None; raises ValueError if unusable.
    The stock UI writes '?' for an unset slot."""
    text = (text or "").strip()
    if text in ("", "?"):
        return None
    if not re.match(r"^[A-Za-z0-9+_.-]{1,16}$", text):
        raise ValueError(text)
    return text.upper()

# A slot's spool details (IFS_SET_MATERIAL SPOOL_ID= VENDOR= NAME=
# FILAMENT_ID= BED_TEMP=, plugin API 1.12, issue #101): kept per slot with
# the type, colour and temperature, written by kiln_lanes into lane_data.
SPOOL_FIELDS = ('spool_id', 'vendor', 'name', 'filament_id', 'bed_temp')
SPOOL_TEXT_MAX = 64
# Characters a slot text can't hold: quotes and the backslash would break
# the SAVE_VARIABLE line the materials are saved with (a Python repr in
# double quotes), ";" starts a G-code comment, "%" breaks save_variables'
# file (configparser interpolation: the save fails, Klipper shuts down;
# "%(x)s" is written but the file can't be read back at the next start)
SPOOL_TEXT_BAD = frozenset('"\'\\;%')
# [heater_bed] max_temp in ad5x.cfg (the default bed_max below; another
# printer passes its own)
BED_TEMP_MAX = 130
SPOOL_ID_MAX = 2 ** 31 - 1

def empty_material():
    m = {'type': None, 'color': None, 'temp': None}
    m.update((f, None) for f in SPOOL_FIELDS)
    return m

def set_material_type(m, mtype):
    """Set a slot entry's type (parsed). Another type is another spool:
    its details (SPOOL_FIELDS) are cleared; the same type keeps them (the
    screen and the setup wizard send TYPE= again). Every change of a
    slot's type goes through here."""
    if mtype != m.get('type'):
        m.update((f, None) for f in SPOOL_FIELDS)
    m['type'] = mtype

def parse_slot_text(text):
    """VENDOR=, NAME=, FILAMENT_ID=: the text as sent (spaces around
    dropped), None for empty; raises ValueError if it can't be kept."""
    text = ("" if text is None else str(text)).strip()
    if not text:
        return None
    if (len(text) > SPOOL_TEXT_MAX or not text.isprintable()
            or SPOOL_TEXT_BAD.intersection(text)):
        raise ValueError(text)
    return text

def parse_spool_id(text):
    """SPOOL_ID=: a Spoolman spool id (whole number from 1), None for
    empty; raises ValueError otherwise."""
    if isinstance(text, bool):
        raise ValueError(text)
    text = ("" if text is None else str(text)).strip()
    if not text:
        return None
    # No leading zeros: "012" is refused, not read as 12
    if not re.match(r"^[1-9][0-9]{0,9}$", text) or \
            int(text) > SPOOL_ID_MAX:
        raise ValueError(text)
    return int(text)

def parse_bed_temp(text, bed_max=BED_TEMP_MAX):
    """BED_TEMP=: degrees 0..bed_max, a plain whole number or decimal
    (rounded to whole degrees); None for empty or 0. Raises ValueError
    otherwise, also for a value above 0 that rounds to 0."""
    if isinstance(text, bool):
        raise ValueError(text)
    text = ("" if text is None else str(text)).strip()
    if not text:
        return None
    if not re.match(r"^[0-9]{1,3}(\.[0-9]{1,3})?$", text):
        raise ValueError(text)
    t = float(text)
    if t > bed_max:
        raise ValueError(text)
    deg = int(round(t))
    if t > 0. and not deg:
        raise ValueError(text)
    return deg or None

def material_temps(config):
    """MATERIAL_TEMPS with the section's temp_<type> options"""
    temps = dict(MATERIAL_TEMPS)
    for opt in config.get_prefix_options('temp_'):
        temps[opt[5:].upper()] = config.getfloat(opt, above=0.)
    return temps

def load_material(m, bed_max=BED_TEMP_MAX):
    """A saved entry (a dict from save_variables) as an entry: a field that
    can't be used is left empty"""
    out = empty_material()
    try:
        out['type'] = parse_material(m.get('type'))
    except ValueError:
        pass
    out['color'] = format_color(m.get('color'))
    t = m.get('temp')
    out['temp'] = float(t) if isinstance(t, (int, float)) \
        and t > 0 else None
    # Spool details (1.12); one that can't be used is dropped
    for f, parse in (('spool_id', parse_spool_id),
                     ('vendor', parse_slot_text),
                     ('name', parse_slot_text),
                     ('filament_id', parse_slot_text),
                     ('bed_temp', parse_bed_temp)):
        val = m.get(f)
        if parse is parse_slot_text and not isinstance(val, str):
            val = None
        try:
            out[f] = parse(val, bed_max) if parse is parse_bed_temp \
                else parse(val)
        except (TypeError, ValueError):
            out[f] = None
    return out

def material_args(gcmd):
    """TYPE=, COLOR=, TEMP= and the spool fields as sent (None: absent)"""
    vals = {'type': gcmd.get('TYPE', None), 'color': gcmd.get('COLOR', None),
            'temp': gcmd.get('TEMP', None)}
    vals.update((f, gcmd.get(f.upper(), None)) for f in SPOOL_FIELDS)
    return vals

class MaterialError(ValueError):
    pass

def update_material(m, vals, cmd, bed_max=BED_TEMP_MAX):
    """m (an entry) with vals (material_args) applied, as a new entry:
    absent keeps, empty clears, a new type clears the spool's details.
    MaterialError (the message names cmd) when a value can't be used or
    none is given."""
    if all(v is None for v in vals.values()):
        raise MaterialError("%s needs TYPE=, COLOR=, TEMP=, SPOOL_ID=, "
                            "VENDOR=, NAME=, FILAMENT_ID= or BED_TEMP="
                            % (cmd,))
    m = dict(m)
    mtype, color, temp = vals['type'], vals['color'], vals['temp']
    if mtype is not None:
        try:
            set_material_type(m, parse_material(mtype))
        except ValueError:
            raise MaterialError("%s: bad TYPE '%s'" % (cmd, mtype))
    if color is not None:
        if color.strip() and parse_color(color) is None:
            raise MaterialError("%s: COLOR must be RRGGBB or RGB hex"
                                % (cmd,))
        m['color'] = format_color(color)
    if temp is not None:
        try:
            t = float(temp) if temp.strip() else 0.
        except ValueError:
            raise MaterialError("%s: bad TEMP '%s'" % (cmd, temp))
        if t and not 150. <= t <= 350.:
            raise MaterialError("%s: TEMP must be 150-350" % (cmd,))
        m['temp'] = t or None
    # The spool's details (1.12): stored as sent, empty = clear; given
    # with a new TYPE, set after the type change cleared them
    for f, parse, what in (
            ('spool_id', parse_spool_id,
             "must be a whole number from 1, no leading zeros"),
            ('vendor', parse_slot_text, None),
            ('name', parse_slot_text, None),
            ('filament_id', parse_slot_text, None),
            ('bed_temp', parse_bed_temp,
             "must be 0-%d (whole degrees or a plain decimal, 0 "
             "clears)" % (bed_max,))):
        v = vals[f]
        if v is None:
            continue
        try:
            m[f] = parse(v, bed_max) if parse is parse_bed_temp \
                else parse(v)
        except ValueError:
            raise MaterialError("%s: %s %s" % (
                cmd, f.upper(), what or "must be at most %d printable "
                "characters, without \" ' \\ ; or %% (text with "
                "spaces or # goes in double quotes)" % (SPOOL_TEXT_MAX,)))
    return m

def material_temp(m, temps):
    """The entry's handling temperature: its own, else its type's"""
    if m['temp']:
        return m['temp']
    return temps.get(m['type']) if m['type'] else None

def material_status(m, temps):
    st = {'type': m['type'], 'color': m['color'],
          'temp': material_temp(m, temps)}
    st.update((f, m.get(f)) for f in SPOOL_FIELDS)
    return st

def spool_text(st):
    """The spool details of a material_status for a reply, "" none."""
    parts = []
    if st['spool_id'] is not None:
        parts.append("spool %d" % (st['spool_id'],))
    parts.extend(st[f] for f in ('vendor', 'name') if st[f])
    if st['filament_id']:
        parts.append("[%s]" % (st['filament_id'],))
    if st['bed_temp']:
        parts.append("bed %dC" % (st['bed_temp'],))
    return (" " + " ".join(parts)) if parts else ""

# The filament step's choices when it asks (MATERIAL_<n>= not given)
ASK_TYPES = ("PLA", "PETG", "ABS", "TPU")

class KilnMaterials:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.temps = material_temps(config)
        self.bed_max = BED_TEMP_MAX
        if config.has_section('heater_bed'):
            self.bed_max = int(config.getsection('heater_bed').getfloat(
                'max_temp', BED_TEMP_MAX))
        self.sensor = config.get('filament_sensor', '')
        if self.sensor:
            try:
                self.sensor.format(tool=0)
            except (KeyError, IndexError, ValueError) as e:
                raise config.error("[kiln_materials] filament_sensor: %s"
                                   % (e,))
        self.materials = []
        self.setup = None
        self.last = None
        self.printer.register_event_handler('klippy:connect',
                                            self._handle_connect)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('KILN_SET_MATERIAL', self.cmd_SET_MATERIAL,
                               desc=self.cmd_SET_MATERIAL_help)
        gcode.register_command('KILN_MATERIALS', self.cmd_MATERIALS,
                               desc=self.cmd_MATERIALS_help)

    def _tools(self):
        return self.printer.lookup_object('kiln_tools', None)

    def _count(self):
        kt = self._tools()
        return getattr(kt, 'count', 1) if kt is not None else 1

    def _handle_connect(self):
        n = self._count()
        self.materials = [empty_material() for _ in range(n)]
        sv = self.printer.lookup_object('save_variables', None)
        saved = sv.allVariables.get('kiln_materials') if sv else None
        if isinstance(saved, (list, tuple)):
            for i, m in enumerate(saved[:n]):
                if isinstance(m, dict):
                    self.materials[i] = load_material(m, self.bed_max)
        setup = self.printer.lookup_object('kiln_setup', None)
        if setup is not None and hasattr(setup, 'register_step') and \
                setup.register_step("filament", "Filament", self._step,
                                    replaces=True, kiln=True):
            self.setup = setup

    def _save(self):
        sv = self.printer.lookup_object('save_variables', None)
        if sv is None:
            return
        gcode = self.printer.lookup_object('gcode')
        gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=kiln_materials VALUE=\"%r\""
            % ([dict(m) for m in self.materials],))

    def status(self, n):
        return material_status(self.materials[n], self.temps)

    def temp(self, n):
        """Tool n's handling temperature (its own, else its type's), or
        None"""
        if not 0 <= n < len(self.materials):
            return None
        return material_temp(self.materials[n], self.temps)

    def _mounted(self):
        kt = self._tools()
        n = getattr(kt, 'mounted', -1) if kt is not None else -1
        if callable(n):
            n = n()
        return n if isinstance(n, int) and 0 <= n < len(self.materials) \
            else -1

    def set_material(self, n, vals, cmd='KILN_SET_MATERIAL'):
        """Tool n's material with vals (material_args) applied and saved;
        MaterialError when a value can't be used"""
        self.materials[n] = update_material(self.materials[n], vals, cmd,
                                            self.bed_max)
        self._save()
        return self.status(n)

    def _line(self, n, st, empty):
        return "T%d: %s %s%s%s" % (
            n, st['type'] or empty[0], st['color'] or empty[1],
            " %.0fC" % st['temp'] if st['temp'] else "", spool_text(st))

    cmd_SET_MATERIAL_help = ("Set a tool's material: T= TYPE= COLOR= (bare "
                             "hex) TEMP= SPOOL_ID= VENDOR= NAME= "
                             "FILAMENT_ID= BED_TEMP=; absent = keep, empty "
                             "= clear, a new TYPE clears the spool's; text "
                             "with spaces or # in double quotes")
    def cmd_SET_MATERIAL(self, gcmd):
        n = gcmd.get_int('T', minval=0, maxval=len(self.materials) - 1)
        try:
            st = self.set_material(n, material_args(gcmd))
        except MaterialError as e:
            raise gcmd.error(str(e))
        gcmd.respond_info(self._line(n, st, ("(no type)", "(no color)")))

    cmd_MATERIALS_help = "Report each tool's material"
    def cmd_MATERIALS(self, gcmd):
        mounted = self._mounted()
        gcmd.respond_info("\n".join(
            self._line(n, self.status(n), ("-", "-"))
            + (" (on the carriage)" if n == mounted else "")
            for n in range(len(self.materials))))

    def _has_filament(self, n):
        """The tool's switch says filament (True/False), None unknown"""
        if not self.sensor:
            return None
        obj = self.printer.lookup_object(
            'filament_switch_sensor ' + self.sensor.format(tool=n), None)
        if obj is None:
            return None
        st = obj.get_status(self.printer.get_reactor().monotonic())
        return bool(st.get('filament_detected'))

    # The setup wizard's filament step (kiln_setup register_step)
    def _step(self, params):
        s = self.setup
        n_tools = len(self.materials)
        given = {}
        for n in range(n_tools):
            val = params.get('MATERIAL_%d' % (n,))
            if val is None:
                continue
            val = str(val).strip()
            try:
                given[n] = parse_material(val) or ""
            except ValueError:
                s.step_failed("MATERIAL_%d: '%s' is not a material name"
                              % (n, val))
        bad = [k for k in params if k.startswith('MATERIAL_') and
               k[9:] not in [str(n) for n in range(n_tools)]]
        if bad:
            s.step_failed("%s: tools 0-%d (MATERIAL_<tool>=)"
                          % (bad[0], n_tools - 1))
        if not given:
            given = self._ask_types()
        s.status("Setting the materials", progress=.5,
                 action="setting_materials")
        for n, val in sorted(given.items()):
            s.status("T%d: %s" % (n, val or "no material"))
            self.set_material(n, {'type': val, 'color': None, 'temp': None,
                                  'spool_id': None, 'vendor': None,
                                  'name': None, 'filament_id': None,
                                  'bed_temp': None})
        parts = []
        for n in range(n_tools):
            st = self.status(n)
            has = self._has_filament(n)
            parts.append("T%d %s%s" % (
                n, st['type'] or "?",
                "" if has is None else (" (filament)" if has
                                        else " (empty)")))
        self.last = ", ".join(parts)
        s.result(self.last)
        s.step_done("Filament: %s" % (self.last,))

    def _ask_types(self):
        """No MATERIAL_<n>=: ask tool by tool (Keep leaves one as it is)"""
        s = self.setup
        out = {}
        for n in range(len(self.materials)):
            st = self.status(n)
            has = self._has_filament(n)
            text = ["What filament is in T%d? Now: %s." % (
                n, st['type'] or "not set")]
            if has is not None:
                text.append("T%d's switch reads %s." % (
                    n, "filament" if has else "no filament"))
            text.append("The type sets the temperature T%d is heated to "
                        "for loading and unloading. The slicer sets the "
                        "printing temperature." % (n,))
            buttons = [(t, t, "primary" if t == st['type'] else
                        "secondary") for t in ASK_TYPES]
            if st['type'] and st['type'] not in ASK_TYPES:
                buttons.append((st['type'], "same", "primary"))
            buttons += [("No filament", "none"), ("Keep", "keep")]
            key = s.ask("T%d: material" % (n,), text, buttons)
            if key == 'keep' or key == 'same':
                continue
            out[n] = "" if key == 'none' else key
        return out

    def get_status(self, eventtime):
        mounted = self._mounted()
        return {
            'available': True,
            'tool_count': len(self.materials),
            'tools': {str(n): self.status(n)
                      for n in range(len(self.materials))},
            'mounted': self.status(mounted) if mounted >= 0 else None,
            'temperatures': dict(self.temps),
            'present': self._present(),
            'last': self.last,
        }

    def _present(self):
        """The tools whose switch reads filament (as printer.ifs
        loaded_channels; kiln_lanes leaves the others' lanes empty), None
        without a switch for every tool"""
        found = []
        for n in range(len(self.materials)):
            has = self._has_filament(n)
            if has is None:
                return None
            if has:
                found.append(n)
        return found

def load_config(config):
    # enable: False when a plugin manages the filament (its plugin.cfg sets
    # it, as [ifs] on the AD5X): no object, no commands, no filament step.
    # The section's other options are accepted and unused.
    if not config.getboolean('enable', True):
        for option in config.get_prefix_options(''):
            config.get(option, None)
        return None
    return KilnMaterials(config)
