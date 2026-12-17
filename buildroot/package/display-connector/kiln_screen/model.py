"""The screen model: what the host told the TJC screen, page by page.

usage: imported by emulator.py, mirror.py and web.py (no command line)

The TJC screen (Nextion compatible) takes text instructions, each ended
by FF FF FF: "page NAME", "COMP.txt=\"...\"", "COMP.val=N", "vis COMP,0",
"fill", "xstr", "cls", "get ...", "sendme", "connect". It answers with
binary packets: 01 (done, with bkcmd=3), 70 (a string), 71 (a number),
66 (the page id), comok (to "connect"), and sends events: 65 (a touch:
page id, component id), 67 (a touch's x, y), 72 (a number typed in).

Model keeps, for each page, the last value the host set on each of its
components, the shapes and text drawn on the current page (fill, xstr,
cls), the page the screen is on, and the last lines of traffic. Values
are kept across page changes (the real screen reloads a page's own
defaults; the host sends what it shows again after a page change).

The page ids and names are those of display_connector's Elegoo mapping
(display_type = elegoo, the screen's stock firmware): the names from its
src/elegoo_display/mapper.py page_mapping, the ids from the page numbers
its src/response_actions.py reacts to. tools/test_tjc_screen.py checks both
against the pinned display_connector.
"""
import collections
import re
import struct
import sys
import threading
import time

EOL = b"\xff\xff\xff"
# The screen in the Elegoo firmware's orientation: portrait, as
# display_connector's drawing coordinates are (x up to 272, y up to 480)
WIDTH, HEIGHT = 272, 480
LOG_LINES = 60
# python-nextion sends this first, to end the screen's "active protocol
# reparse" mode; a screen answers nothing useful to it
REPARSE_EXIT = "DRAKJHSUYDGBNCJHGJKSHBDN"

# HMI page name -> (page id or None, display_connector's page name, title).
# None: display_connector never acts on a touch there by id (it draws the
# page itself, or the page has no buttons it handles).
PAGES = {
    "main": (1, "main", "Home"),
    "file1": (2, "files", "Files"),
    "file2": (3, "leveling", "Leveling"),
    "pretemp": (6, "prepare_temp", "Temperature"),
    "premove": (8, "prepare_move", "Move"),
    "prefilament": (9, "prepare_extruder", "Extruder"),
    # display_connector's settings page for every model since 2026-11 is
    # set_4_max (the stock N4 Max page, with a WLAN row); it still handles
    # "set"'s buttons
    "set": (11, "settings", "Settings"),
    "set_4_max": (126, "settings", "Settings"),
    "wifi_list": (131, "settings_wifi", "Wi-Fi"),
    "keybdA": (132, "settings_wifi_password", "Wi-Fi password"),
    # Stock pages display_connector relabels for Wi-Fi, by number: the
    # "Print mode" list, the "Leveling mode" list, the PID and the input
    # shaper result pages
    "134": (134, "settings_wifi_menu", "Saved network"),
    "136": (136, "settings_wifi_confirm", "Wi-Fi question"),
    "125": (125, "settings_wifi_message", "Wi-Fi"),
    "121": (121, "settings_wifi_error", "Wi-Fi failed"),
    "askprint": (18, "confirm_print", "Print this file?"),
    "printpause": (19, "printing", "Printing"),
    "printfinish": (24, "printing_complete", "Print complete"),
    "pauseconfirm": (25, "printing_pause", "Pause the print?"),
    "resumeconfirm": (26, "printing_stop", "Stop the print?"),
    "adjusttemp_pro": (27, "printing_filament", "Temperatures"),
    "adjusttemp": (28, "printing_filament", "Temperatures"),
    "tempset": (32, "settings_temperature", "Temperature presets"),
    "tempsetvalue": (33, "settings_temperature_set", "Preset"),
    "led": (84, "lights", "Lights"),
    # 85: display_connector's input_actions sets the flow rate there
    "flow_speed": (85, "printing_dialog_flow", "Flow"),
    "print_speed": (86, "printing_dialog_speed", "Speed"),
    "assist_level": (94, "leveling_screw_adjust", "Screws tilt adjust"),
    "pretemp_2": (95, "prepare_temp", "Temperature"),
    "if_emergency": (108, "printing_emergency_stop", "Emergency stop?"),
    "adjustzoffset3": (127, "printing_adjust", "Adjust"),
    "adjustspeed_3": (135, "printing_speed", "Speed"),
    "leveldata_36": (137, "leveling_z_offset_adjust", "Z probe offset"),
    "none_9": (None, "shutdown_dialog", "Power"),
    "language": (None, "settings_language", "Language"),
    "information": (None, "settings_about", "About"),
    "multiset": (None, "settings_advanced", "Advanced"),
    "leveling_121": (None, "printing_kamp", "Bed mesh"),
    "nofilament": (None, "printing_filament_runout", "Filament runout"),
    "fan_speed": (None, "printing_dialog_fan", "Fan"),
    "wifi_scaning": (None, "wifi_scaning", "Please wait"),
}
PAGE_BY_ID = {v[0]: k for k, v in PAGES.items() if v[0] is not None}
TITLE_BY_LOGICAL = {}
for _name, (_id, _logical, _title) in PAGES.items():
    TITLE_BY_LOGICAL.setdefault(_logical, _title)

# Component labels, from what display_connector writes into them
FIELD_LABELS = {
    "nozzletemp": "Nozzle", "bedtemp": "Bed", "out_bedtemp": "Outer bed",
    "nozzletemp_t": "Nozzle target", "bedtemp_t": "Bed target",
    "out_bedtemp_t": "Outer bed target", "nozzle": "Nozzle target",
    "bed": "Bed target", "hot_bed": "Outer bed target",
    "x_pos": "X", "y_pos": "Y", "z_pos": "Z", "zvalue": "Z",
    "pressure_val": "Speed", "printtime": "Print time",
    "flow_speed": "Flow", "printspeed": "Speed", "fanspeed": "Fan",
    "printvalue": "Progress", "printprocess": "Progress",
    "z_offset": "Z offset", "machine": "Printer", "lversion": "Screen",
    "fanstatue": "Fan", "filamentdec": "Filament sensor",
    "led1": "Part light", "led2": "Frame light",
    "targettemp": "Target", "targetspeed": "Target",
}
PAGE_FIELD_LABELS = {
    ("printpause", "t0"): "File",
    ("printpause", "b[37]"): "Time left",
    ("printfinish", "t0"): "Print time",
    ("printfinish", "t1"): "File",
    ("printfinish", "b[4]"): "Message",
    ("information", "b[9]"): "Size",
    ("information", "b[10]"): "Klipper",
    ("information", "b[16]"): "IP address",
    ("adjustzoffset3", "t9"): "IP address",
    ("askprint", "b[2]"): "File",
    ("askprint", "b[3]"): "Details",
    ("file1", "b[11]"): "Folder",
    ("tempsetvalue", "b[18]"): "Nozzle",
    ("tempsetvalue", "b[19]"): "Bed",
    ("prefilament", "b[8]"): "Amount (mm)",
    ("prefilament", "b[9]"): "Speed (mm/s)",
    ("leveldata_36", "b[19]"): "Title",
    ("leveldata_36", "b[20]"): "Z",
    ("adjusttemp", "b[35]"): "Target",
    ("assist_level", "b[1]"): "Title",
    ("assist_level", "b[2]"): "Step",
    ("assist_level", "b[3]"): "Status",
    ("file2", "b[12]"): "Title",
}
# Pictures display_connector uses as on/off switches: 77 on, 76 off
TOGGLE_PICS = {"77": "on", "76": "off"}
# Buttons whose label is a component's text (the file list)
BUTTON_TEXT = {("file1", 7 + i): "b[%d]" % (18 + i) for i in range(5)}
_BUTTON_FIELDS = {(page, field) for (page, _c), field in BUTTON_TEXT.items()}
# Components shown as a bar (0..100)
BARS = {("printpause", "printprocess")}
# Step pickers: display_connector shows the chosen step as picture
# BASE + index on one component; page -> (component, attribute, BASE, the
# step buttons' component ids in index order)
SELECTED = {
    "premove": ("p0", "pic", 10, (1, 2, 3)),
    "leveldata_36": ("b[11]", "pic", 7, (1, 2, 3)),
    "adjusttemp": ("p1", "pic", 56, (3, 4, 5)),
    "tempsetvalue": ("b[7]", "pic", 56, (1, 2, 3)),
}

ACTION_LABELS = {
    "files_picker": "Print", "files_page_next": "Next page",
    "files_page_prev": "Previous page", "begin_full_bed_level": "Bed mesh",
    "toggle_fan": "Fan", "toggle_filament_sensor": "Filament sensor",
    "print_opened_file": "Print", "go_back": "Back",
    "pause_print_button": "Pause / resume", "confirm_complete": "Done",
    "pause_print_confirm": "Pause", "stop_print": "Stop",
    "emergency_stop": "Emergency stop", "temp_heater_extruder": "Nozzle",
    "temp_heater_heater_bed": "Bed",
    "temp_heater_heater_bed_outer": "Outer bed", "temp_adjust_-": "-",
    "temp_adjust_+": "+", "temp_reset": "Reset", "extrude_+": "Extrude",
    "extrude_-": "Retract", "save_temp_preset": "Save",
    "preset_temp_extruder_down": "Nozzle -",
    "preset_temp_extruder_up": "Nozzle +",
    "preset_temp_bed_down": "Bed -", "preset_temp_bed_up": "Bed +",
    "toggle_part_light": "Part light", "toggle_frame_light": "Frame light",
    "retry_screw_leveling": "Retry", "zoffset_+": "Z offset +",
    "zoffset_-": "Z offset -", "speed_type_print": "Print speed",
    "speed_type_flow": "Flow", "speed_type_fan": "Fan",
    "speed_adjust_-": "-", "speed_adjust_+": "+", "speed_reset": "Reset",
    "abort_zprobe": "Abort", "zprobe_+": "Z +", "zprobe_-": "Z -",
    "save_zprobe": "Save", "shutdown_host": "Shut down host",
    "reboot_host": "Reboot host", "reboot_klipper": "Restart Klipper",
    "firmware_restart": "Firmware restart", "save_config": "Save",
    "wifi_open": "Wi-Fi", "wifi_refresh": "Refresh",
    "wifi_page_prev": "Previous page", "wifi_page_next": "Next page",
    "wifi_toggle": "Wi-Fi on / off", "wifi_menu_connect": "Connect",
    "wifi_menu_autoconnect": "Join at start",
    "wifi_menu_forget": "Forget", "wifi_confirm_yes": "Yes",
    "wifi_confirm_no": "No", "wifi_message_ok": "OK",
}
GCODE_LABELS = {
    "G28": "Home all", "G28 X": "Home X", "G28 Y": "Home Y",
    "G28 Z": "Home Z", "M84": "Motors off",
    "SET_HEATER_TEMPERATURE HEATER=extruder": "Nozzle off",
    "SET_HEATER_TEMPERATURE HEATER=heater_bed": "Bed off",
    "SET_HEATER_TEMPERATURE HEATER=heater_bed_outer": "Outer bed off",
}
INPUT_LABELS = {
    "set_temp_extruder_$": "Nozzle (°C)",
    "set_temp_heater_bed_$": "Bed (°C)",
    "set_temp_heater_bed_outer_$": "Outer bed (°C)",
    "set_extrude_amount_$": "Amount (mm)",
    "set_extrude_speed_$": "Speed (mm/s)",
    "set_flow_$": "Flow (%)", "set_speed_$": "Speed (%)",
}
_UNITS = (
    (r"move_([xyz])_([+-])$", lambda m: m[1].upper() + m[2]),
    (r"set_distance_(.+)$", lambda m: m[1] + " mm"),
    (r"zoffsetchange_(.+)$", lambda m: m[1] + " mm"),
    (r"zprobe_step_(.+)$", lambda m: m[1] + " mm"),
    (r"temp_increment_(.+)$", lambda m: m[1] + " °C"),
    (r"preset_temp_step_(.+)$", lambda m: m[1] + " °C"),
    (r"speed_increment_(.+)$", lambda m: m[1] + " %"),
    (r"set_preset_temp_(.+)$", lambda m: m[1].upper()),
    (r"start_temp_preset_(.+)$", lambda m: m[1].upper()),
    (r"open_file_(\d+)$", lambda m: "File %d" % (int(m[1]) + 1)),
    (r"wifi_select_(\d+)$", lambda m: "Network %d" % (int(m[1]) + 1)),
)

# Nextion's colour names (RGB565)
COLOR_NAMES = {"BLACK": 0, "WHITE": 65535, "RED": 63488, "BLUE": 31,
               "GRAY": 33840, "BROWN": 48192, "GREEN": 2016,
               "YELLOW": 65504}

# Panel packets with a fixed length (with the FF FF FF); the rest end at
# the first FF FF FF. 0x65 is 6 bytes on the Elegoo firmware (no press or
# release byte), 7 on a standard Nextion.
PANEL_LENGTHS = {0x66: 5, 0x67: 9, 0x68: 9, 0x69: 8, 0x71: 8, 0x72: 8,
                 0x86: 4, 0x87: 4, 0x88: 4, 0x89: 4, 0x24: 4, 0xFD: 4,
                 0xFE: 4}

ACK = ("ack", None)
NONE = ("none", None)

_ASSIGN = re.compile(r"^([A-Za-z_][\w\[\]]*(?:\.[\w\[\]]+){0,2})=(.*)$")
_CP0 = re.compile(r"^(?:([\w\[\]]+)\.)?cp0\.(write|close)\((.*)\)$")
_PAGE_REF = re.compile(r"^p\[(\d+)\]$")


def rgb565(value):
    """'#rrggbb' for an RGB565 number or a Nextion colour name."""
    value = str(value).strip()
    if value in COLOR_NAMES:
        n = COLOR_NAMES[value]
    else:
        try:
            n = int(value) & 0xFFFF
        except ValueError:
            n = 0
    r, g, b = (n >> 11) & 0x1F, (n >> 5) & 0x3F, n & 0x1F
    return "#%02x%02x%02x" % (r * 255 // 31, g * 255 // 63, b * 255 // 31)


def unquote(text):
    """A Nextion string literal ("...", \\" \\\\ \\r escapes) -> str."""
    out = []
    i = 1 if text.startswith('"') else 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append("\n" if nxt == "r" else nxt)
            i += 2
            continue
        if c == '"':
            break
        out.append(c)
        i += 1
    return "".join(out)


def split_args(text, count):
    """The first COUNT comma-separated arguments, then the rest as one."""
    parts = text.split(",", count)
    return [p.strip() for p in parts[:count]] + parts[count:]


def _int(text, default=0):
    try:
        return int(str(text).strip())
    except ValueError:
        return default


def action_label(action):
    """A short English label for one of display_connector's actions."""
    if action in ACTION_LABELS:
        return ACTION_LABELS[action]
    if action.startswith("page "):
        target = action[5:]
        return TITLE_BY_LOGICAL.get(target, target.replace("_", " "))
    m = re.match(r"printer\.send_gcode\('(.*)'\)$", action)
    if m:
        return GCODE_LABELS.get(m[1], m[1])
    for pattern, label in _UNITS:
        m = re.match(pattern, action)
        if m:
            return label(m)
    return action.replace("_", " ").capitalize()


def touch_event(page_id, component):
    """The panel's touch event (0x65) as the Elegoo firmware sends it."""
    return bytes([0x65, page_id & 0xFF, component & 0xFF]) + EOL


def number_event(page_id, component, value):
    """A number typed in on the panel (0x72: page, component, uint16)."""
    return (bytes([0x72, page_id & 0xFF, component & 0xFF]) +
            struct.pack("<H", value & 0xFFFF) + EOL)


def xy_event(x, y, pressed):
    """A touch's coordinates (0x67, sent with sendxy=1): x, y, 1 or 0."""
    return (b"\x67" + struct.pack(">HHB", x & 0xFFFF, y & 0xFFFF,
                                  1 if pressed else 0) + EOL)


def reply_bytes(result, bkcmd):
    """The bytes a screen answers for one apply_command() result."""
    kind, value = result
    if kind == "ack":
        return b"\x01" + EOL if bkcmd in (1, 3) else b""
    if kind == "string":
        return b"\x70" + str(value).encode("utf-8") + EOL
    if kind == "number":
        return b"\x71" + struct.pack("<i", int(value)) + EOL
    if kind == "page":
        return b"\x66" + bytes([int(value) & 0xFF]) + EOL
    if kind == "comok":
        # comok <touch>,<reserved>-<address>,<model>,<firmware>,<MCU code>,
        # <serial>,<flash size>; this one says it is Kiln's emulator
        return (b"comok 1,30601-0,TJC4827X243_011R,52,61488,"
                b"KILNEMULATOR0000,16777216" + EOL)
    return b""


class Actions:
    """display_connector's touch tables, for the buttons of a page."""

    def __init__(self, response=None, inputs=None, custom=None):
        self.response = response or {}
        self.inputs = inputs or {}
        self.custom = custom or {}

    @classmethod
    def load(cls, dc_dir=None):
        """Import src/response_actions.py of display_connector (from
        DC_DIR, else from the current directory or sys.path). Returns
        empty tables when it can't be imported."""
        if dc_dir and dc_dir not in sys.path:
            sys.path.insert(0, dc_dir)
        try:
            from src import response_actions as ra
        except Exception as e:  # the page then has no buttons, said below
            print("kiln_screen: no display_connector actions (%s)" % e,
                  file=sys.stderr)
            return cls()
        return cls(ra.response_actions, ra.input_actions,
                   ra.custom_touch_actions)

    def for_page(self, page, values):
        """Buttons, number inputs and touch areas of HMI page PAGE."""
        entry = PAGES.get(page)
        page_id = entry[0] if entry and entry[0] is not None else 0
        logical = entry[1] if entry else None
        buttons = []
        chosen = None
        if page in SELECTED:
            comp_, attr, base, ids = SELECTED[page]
            index = _int(values.get(comp_, {}).get(attr, -1), -1) - base
            if 0 <= index < len(ids):
                chosen = ids[index]
        for comp, action in sorted(self.response.get(page_id, {}).items()):
            if not action:
                continue
            label = action_label(action)
            enabled = True
            field = BUTTON_TEXT.get((page, comp))
            if field:
                text = values.get(field, {}).get("txt", "")
                enabled = bool(text)
                label = text or "-"
            buttons.append({"page_id": page_id, "comp": comp,
                            "label": label, "action": action,
                            "enabled": enabled,
                            "selected": comp == chosen})
        if page != "main" and not any(b["comp"] == 0 for b in buttons):
            # display_connector goes back on component 0 of any page
            buttons.insert(0, {"page_id": page_id, "comp": 0,
                               "label": "Back", "action": "go_back",
                               "enabled": True, "selected": False})
        inputs = [{"page_id": page_id, "comp": comp,
                   "label": INPUT_LABELS.get(action, action),
                   "action": action}
                  for comp, action in
                  sorted(self.inputs.get(page_id, {}).items())]
        hotspots = [{"x0": a[0], "y0": a[1], "x1": a[2], "y1": a[3],
                     "label": action_label(action), "action": action}
                    for a, action in self.custom.get(logical, {}).items()]
        return buttons, inputs, hotspots


class Model:
    """The screen as far as the host's commands and the panel's events
    tell. Thread-safe: the serial side and the web side share it."""

    def __init__(self, mode, actions=None, fw_version="1.2.14",
                 touch=False):
        self.mode = mode
        self.touch = touch
        self.actions = actions or Actions()
        self.fw_version = fw_version
        self.cond = threading.Condition()
        self.version = 0
        self.page = None
        self.page_source = None
        self.values = {}
        self.draw = []
        self.system = {"bkcmd": 2, "sleep": 0, "sendxy": 0, "dim": 100}
        self.thumbnails = {}
        self.last_touch = None
        self.log = collections.deque(maxlen=LOG_LINES)
        self.counts = {"host": 0, "panel": 0}
        self._panel_buf = b""

    # The host's side

    def apply_command(self, raw):
        """One instruction from the host (without FF FF FF). Returns what
        a screen answers: ("ack"|"string"|"number"|"page"|"comok"|"none",
        value); reply_bytes() makes the bytes."""
        text = raw.lstrip(b"\xff").decode("utf-8", "replace").strip()
        with self.cond:
            self.counts["host"] += 1
            if text and not text.startswith(REPARSE_EXIT):
                self._log(">", text)
            result = self._apply(text)
            self._changed()
        return result

    def _apply(self, text):
        if not text or text.startswith(REPARSE_EXIT):
            return NONE
        if text == "connect":
            return ("comok", None)
        m = _CP0.match(text)
        if m:
            page = self._page_name(m[1]) if m[1] else self.page
            if m[2] == "close":
                self.thumbnails[page] = 0
            else:
                self.thumbnails[page] = (self.thumbnails.get(page, 0) +
                                         len(unquote(m[3])))
            return ACK
        word, _, rest = text.partition(" ")
        rest = rest.strip()
        if word == "page":
            self._set_page(self._page_name(rest), "host")
            return ACK
        if word == "get":
            return self._get(rest)
        if word == "sendme":
            return ("page", self.page_id())
        if word == "vis":
            comp, _, on = rest.partition(",")
            self._set(None, comp.strip(), "vis", _int(on, 1))
            return ACK
        if word in ("cls", "fill", "xstr", "pic", "picq", "xpic"):
            self._draw(word, rest)
            return ACK
        m = _ASSIGN.match(text)
        if m:
            self._assign(m[1], m[2])
        return ACK

    def _page_name(self, ref):
        ref = ref.strip()
        m = _PAGE_REF.match(ref)
        if m:
            ref = m[1]
        if ref.isdigit():
            return PAGE_BY_ID.get(int(ref), "page %s" % ref)
        return ref

    def page_id(self):
        entry = PAGES.get(self.page)
        return entry[0] if entry and entry[0] is not None else 0

    def _set_page(self, name, source):
        if source == "panel" and name == self.page:
            return
        self.page = name
        self.page_source = source
        self.draw = []

    def _set(self, page, comp, attr, value):
        page = self.page if page is None else self._page_name(page)
        self.values.setdefault(page, {}).setdefault(comp, {})[attr] = value

    def _assign(self, lhs, rhs):
        rhs = rhs.strip()
        if rhs.startswith('"'):
            value = unquote(rhs)
        else:
            value = _int(rhs, None)
            if value is None:
                value = rhs
        parts = lhs.split(".")
        if len(parts) == 1:
            self.system[lhs] = value
        elif len(parts) == 2:
            self._set(None, parts[0], parts[1], value)
        else:
            self._set(parts[0], parts[1], parts[2], value)

    def _get(self, path):
        parts = path.split(".")
        if len(parts) == 1:
            return ("number", _int(self.system.get(path, 0)))
        page = None if len(parts) == 2 else parts[0]
        comp, attr = parts[-2], parts[-1]
        name = self.page if page is None else self._page_name(page)
        value = self.values.get(name, {}).get(comp, {}).get(attr)
        if attr == "txt":
            if value is None and (name, comp) == ("information", "lversion"):
                value = self.fw_version
            return ("string", "" if value is None else value)
        return ("number", _int(value if value is not None else 0))

    def _draw(self, word, rest):
        if word == "cls":
            self.draw = [{"op": "fill", "x": 0, "y": 0, "w": WIDTH,
                          "h": HEIGHT, "color": rgb565(rest)}]
            return
        if word == "fill":
            a = split_args(rest, 4)
            if len(a) == 5:
                self.draw.append({"op": "fill", "x": _int(a[0]),
                                  "y": _int(a[1]), "w": _int(a[2]),
                                  "h": _int(a[3]), "color": rgb565(a[4])})
            return
        if word == "xstr":
            # x,y,w,h,font,text colour,background,xcen,ycen,sta,"text"
            a = split_args(rest, 10)
            if len(a) == 11:
                self.draw.append({
                    "op": "text", "x": _int(a[0]), "y": _int(a[1]),
                    "w": _int(a[2]), "h": _int(a[3]),
                    "color": rgb565(a[5]), "bg": rgb565(a[6]),
                    "xcen": _int(a[7]), "ycen": _int(a[8]),
                    "fill": _int(a[9]) == 1, "text": unquote(a[10].strip())})
            return
        # pictures: the screen's own images, shown as an outline only
        a = [_int(x) for x in rest.split(",")]
        if word == "pic" and len(a) >= 2:
            self.draw.append({"op": "pic", "x": a[0], "y": a[1], "w": 16,
                              "h": 16})
        elif len(a) >= 4:
            self.draw.append({"op": "pic", "x": a[0], "y": a[1],
                              "w": a[2], "h": a[3]})

    # The panel's side

    def panel_bytes(self, data):
        """Bytes the panel sent to the host (its events and answers)."""
        with self.cond:
            self._panel_buf += data
            seen = False
            while True:
                packet = self._next_packet()
                if packet is None:
                    break
                seen = True
                self.counts["panel"] += 1
                self._apply_panel(packet)
            if len(self._panel_buf) > 4096:  # never a real packet
                self._panel_buf = b""
            if seen:
                self._changed()

    def _next_packet(self):
        buf = self._panel_buf
        if len(buf) < 4:
            return None
        kind = buf[0]
        length = PANEL_LENGTHS.get(kind)
        if kind == 0x65:
            if buf[3:6] == EOL:
                length = 6
            elif len(buf) >= 7 and buf[4:7] == EOL:
                length = 7
            elif len(buf) < 7:
                return None
        if length:
            if len(buf) < length:
                return None
            if buf[length - 3:length] == EOL:
                self._panel_buf = buf[length:]
                return buf[:length - 3]
        packet, eol, rest = buf.partition(EOL)
        if not eol:
            return None
        self._panel_buf = rest
        return packet

    def _apply_panel(self, p):
        kind = p[0] if p else None
        if kind == 0x65 and len(p) >= 3:
            name = PAGE_BY_ID.get(p[1])
            if name:
                self._set_page(name, "panel")
            self.last_touch = {"page_id": p[1], "comp": p[2],
                               "time": time.time()}
            self._log("<", "touch page %d component %d" % (p[1], p[2]))
        elif kind == 0x66 and len(p) >= 2:
            name = PAGE_BY_ID.get(p[1])
            if name:
                self._set_page(name, "panel")
            self._log("<", "page id %d" % p[1])
        elif kind in (0x67, 0x68) and len(p) >= 6:
            x, y, ev = struct.unpack(">HHB", p[1:6])
            self._log("<", "touch at %d,%d %s" %
                      (x, y, "press" if ev else "release"))
        elif kind in (0x69, 0x72) and len(p) >= 5:
            (value,) = struct.unpack("<H", p[3:5])
            self._log("<", "number %d on page %d component %d" %
                      (value, p[1], p[2]))
        elif kind == 0x70:
            self._log("<", "string %r" % p[1:].decode("utf-8", "replace"))
        elif kind == 0x71 and len(p) >= 5:
            self._log("<", "number %d" % struct.unpack("<i", p[1:5]))
        elif kind == 0x86:
            self.system["sleep"] = 1
            self._log("<", "asleep")
        elif kind == 0x87:
            self.system["sleep"] = 0
            self._log("<", "awake")
        elif kind == 0x88:
            self._log("<", "ready")
        elif p[:6] == b"comok ":
            self._log("<", p.decode("ascii", "replace"))
        elif len(p) == 1 and kind != 0x01:
            self._log("<", "error 0x%02x" % kind)

    # Shared

    def _log(self, direction, text):
        if len(text) > 120:
            text = text[:117] + "..."
        self.log.append([round(time.time(), 2), direction, text])

    def _changed(self):
        self.version += 1
        self.cond.notify_all()

    def wait(self, version, timeout):
        """Wait until the model differs from VERSION (or TIMEOUT s)."""
        with self.cond:
            self.cond.wait_for(lambda: self.version != version, timeout)
            return self.version

    def snapshot(self):
        """The current page, as the web page draws it (JSON-ready)."""
        with self.cond:
            page = self.page
            entry = PAGES.get(page)
            comps = self.values.get(page, {})
            fields = []
            for comp, attrs in comps.items():
                fields.append(self._field(page, comp, attrs))
            buttons, inputs, hotspots = self.actions.for_page(page, comps)
            return {
                "version": self.version, "mode": self.mode,
                "touch": self.touch, "page": page,
                "page_id": self.page_id(),
                "title": entry[2] if entry else (page or "No page yet"),
                "known_page": entry is not None,
                "page_source": self.page_source,
                "width": WIDTH, "height": HEIGHT,
                "sleeping": self.system.get("sleep") == 1,
                "sendxy": self.system.get("sendxy") == 1,
                "fields": fields, "draw": list(self.draw),
                "buttons": buttons, "inputs": inputs, "hotspots": hotspots,
                "thumbnail": self.thumbnails.get(page, 0),
                "last_touch": self.last_touch, "log": list(self.log),
                "counts": dict(self.counts),
            }

    @staticmethod
    def _field(page, comp, attrs):
        label = PAGE_FIELD_LABELS.get((page, comp)) or \
            FIELD_LABELS.get(comp) or comp
        text = None
        bar = None
        if "txt" in attrs:
            text = str(attrs["txt"])
        elif (page, comp) in BARS and "val" in attrs:
            bar = max(0, min(100, _int(attrs["val"])))
            text = "%d %%" % bar
        elif "val" in attrs:
            text = str(attrs["val"])
        else:
            pic = str(attrs.get("pic", attrs.get("picc", "")))
            if comp in ("fanstatue", "filamentdec", "led1", "led2"):
                text = TOGGLE_PICS.get(pic)
        # a file name is shown on its button, not twice
        on_button = (page, comp) in _BUTTON_FIELDS
        return {"comp": comp, "label": label, "text": text, "bar": bar,
                "hidden": attrs.get("vis") == 0 or on_button,
                "attrs": dict(attrs)}
