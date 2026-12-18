# [kiln_tool_offsets]: the setup wizard's per-tool offsets step, for a
# printer with several tools ([kiln_tools]). Each nozzle sits at its own
# height and X/Y, so the wizard's one-nozzle probe and Z offset steps are
# left out there (docs/setup-wizard.md, "Printers with several tools");
# this step takes their place, tool by tool:
#
# 1. Nozzle height: the paper test for each tool, one after another (Skip
#    leaves a tool as it is). z_gcode opens Klipper's manual probe for
#    that tool's nozzle and saves the result on ACCEPT.
# 2. X/Y (xy_gcode, optional): the printer's own alignment of the tools
#    against each other, run only when asked (it heats and prints).
#
# A printer with a sensor that measures every nozzle on its own (the
# Creator 5's bowl under the build plate) lets the owner choose: the step
# explains both ways (sensor_text, manual_text) and asks, neither one
# preselected; the sensor's way replaces both of the above. Before it, a
# warning (sensor_warning: on the Creator 5, take the build plate off) to
# confirm; after it, a second one (sensor_after: put the plate back) and
# sensor_after_gcode (home Z again on the plate). A failed measurement asks
# the same before the step fails.
#
# The commands are the printer's: this module only asks, in order, and
# keeps the result. Options:
#   z_gcode:   opens the paper test for tool {tool} (required)
#   xy_gcode:  aligns tools {tools} ("0,1,2,3") in X/Y and saves the result
#   xy_text:   what xy_gcode does, shown before it runs
#   sensor_gcode:   measures tools {tools} with the sensor and saves each
#                   tool's X/Y/Z (optional)
#   sensor_object:  offered only while this object's status has enabled
#                   true (optional; e.g. creator5_tool_align)
#   sensor_text:    the sensor's way, explained with the choice
#   manual_text:    the paper test and xy_gcode's way, explained with it
#   sensor_warning: to do before it, confirmed with a button (required
#                   with sensor_gcode)
#   sensor_ready:   that button's label
#   sensor_after:   to do after it, confirmed with a button (optional)
#   sensor_after_ready: that button's label
#   sensor_after_gcode: runs once sensor_after is confirmed (optional)
#   clean_gcode:    heats tool {tool} where it can be wiped clean by hand;
#                   offered before the sensor (clean_offer), each tool in
#                   turn, then clean_text asks to wipe it (optional)
#   clean_done_gcode: after the wipe (and on an error): tool {tool} off
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.

XY_TEXT = ("Each tool prints a small test piece, then the printer measures"
           " them and saves each tool's X/Y correction. The bed and the"
           " nozzles heat. Every tool needs filament loaded.")


SENSOR_TEXT = ("The printer's own sensor measures each nozzle's height and"
               " X/Y. Nothing heats.")
CLEAN_OFFER = ("Every nozzle must be clean for the sensor. The printer can"
               " heat each one in turn so you can wipe it clean.")
CLEAN_TEXT = ("The nozzle is hot: don't touch it. Wipe all filament off"
              " its tip and sides.")
MANUAL_TEXT = ("A paper test for each nozzle's height, then printed test"
               " pieces measured for X/Y.")


def _check_template(config, option, template, **values):
    try:
        template.format(**values)
    except (KeyError, IndexError, ValueError) as e:
        raise config.error("kiln_tool_offsets: %s: %s (it may use only %s)"
                           % (option, e, ", ".join(
                               "{%s}" % (k,) for k in values)))


def parse_tools(raw, count):
    """'1,3' (or 'T1,T3') -> [1, 3]; None for anything else"""
    tools = []
    for part in str(raw).replace(' ', '').split(','):
        part = part.lstrip('Tt')
        if not part.isdigit() or int(part) >= count or int(part) in tools:
            return None
        tools.append(int(part))
    return tools or None


class KilnToolOffsets:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.z_gcode = config.get('z_gcode')
        _check_template(config, 'z_gcode', self.z_gcode, tool=0)
        self.xy_gcode = config.get('xy_gcode', '')
        if self.xy_gcode:
            _check_template(config, 'xy_gcode', self.xy_gcode,
                            tools="0,1")
        self.xy_text = config.get('xy_text', XY_TEXT)
        self.sensor_gcode = config.get('sensor_gcode', '')
        self.sensor_object = config.get('sensor_object', '')
        self.sensor_text = config.get('sensor_text', SENSOR_TEXT)
        self.manual_text = config.get('manual_text', MANUAL_TEXT)
        self.sensor_warning = self.sensor_ready = ''
        self.sensor_after = config.get('sensor_after', '')
        self.sensor_after_ready = config.get('sensor_after_ready', 'Done')
        self.sensor_after_gcode = config.get('sensor_after_gcode', '')
        if self.sensor_gcode:
            _check_template(config, 'sensor_gcode', self.sensor_gcode,
                            tools="0,1")
            self.sensor_warning = config.get('sensor_warning')
            self.sensor_ready = config.get('sensor_ready', 'Ready')
        self.clean_gcode = config.get('clean_gcode', '')
        self.clean_done_gcode = config.get('clean_done_gcode', '')
        for opt in ('clean_gcode', 'clean_done_gcode'):
            if getattr(self, opt):
                _check_template(config, opt, getattr(self, opt), tool=0)
        self.clean_offer = config.get('clean_offer', CLEAN_OFFER)
        self.clean_text = config.get('clean_text', CLEAN_TEXT)
        self.setup = None
        self.last = None
        self.printer.register_event_handler('klippy:connect',
                                            self._handle_connect)

    def _tools(self):
        return self.printer.lookup_object('kiln_tools', None)

    def _handle_connect(self):
        setup = self.printer.lookup_object('kiln_setup', None)
        if setup is not None and hasattr(setup, 'register_step') and \
                setup.register_step("tool_offsets", "Tool offsets",
                                    self._step,
                                    after=("filament", "shaper"),
                                    available=self._available, kiln=True):
            self.setup = setup

    def _available(self):
        kt = self._tools()
        return kt is not None and getattr(kt, 'count', 1) > 1

    def _sensor_available(self):
        if not self.sensor_gcode:
            return False
        if not self.sensor_object:
            return True
        obj = self.printer.lookup_object(self.sensor_object, None)
        if obj is None or not hasattr(obj, 'get_status'):
            return False
        et = self.printer.get_reactor().monotonic()
        return bool(obj.get_status(et).get('enabled', False))

    def _step(self, params):
        s = self.setup
        count = self._tools().count
        raw = params.get('TOOLS')
        if raw is None:
            tools = list(range(count))
        else:
            tools = parse_tools(raw, count)
            if tools is None:
                s.step_failed("TOOLS=%s: tools 0-%d, each once"
                              % (raw, count - 1))
        if self._sensor_available():
            key = s.ask("How to align the tools", [
                "There are two ways to measure where each nozzle sits."
                " Choose one:",
                "Bed sensor: %s" % (self.sensor_text,),
                "Paper test and printed test: %s" % (self.manual_text,)],
                [("Bed sensor", "sensor"),
                 ("Paper test and printed test", "manual")])
            if key == 'sensor':
                self._sensor(tools)
                return
        self._manual(tools)

    def _plate_back(self):
        s = self.setup
        if self.sensor_after:
            s.ask("Before going on", [self.sensor_after],
                  [(self.sensor_after_ready, "ready", "primary")])
        if self.sensor_after_gcode:
            s.status("Getting ready again", progress=.95)
            s.run_gcode(self.sensor_after_gcode)

    def _clean(self, tools):
        s = self.setup
        key = s.ask("Clean the nozzles", [self.clean_offer],
                    [("Heat each nozzle to clean it", "heat"),
                     ("They are clean already", "skip")])
        if key != 'heat':
            return
        for i, n in enumerate(tools):
            s.status("T%d: heating for cleaning" % (n,),
                     progress=.05 * i / len(tools), action="heating")
            try:
                s.run_gcode(self.clean_gcode.format(tool=n))
                s.ask("Clean T%d's nozzle" % (n,), [self.clean_text],
                      [("T%d is clean" % (n,), "done", "primary")])
            finally:
                if self.clean_done_gcode:
                    try:
                        s.run_gcode(self.clean_done_gcode.format(tool=n))
                    except self.printer.command_error:
                        pass

    def _sensor(self, tools):
        s = self.setup
        if self.clean_gcode:
            self._clean(tools)
        s.ask("Before the bed sensor", [self.sensor_warning],
              [(self.sensor_ready, "ready", "primary")])
        s.status("Bed sensor: measuring", progress=.1, action="measuring")
        try:
            s.run_gcode(self.sensor_gcode.format(
                tools=",".join(str(n) for n in tools)))
        except self.printer.command_error:
            # The plate is still off: say so before the step fails (an
            # abort ends the question at once)
            try:
                self._plate_back()
            except self.printer.command_error:
                pass
            raise
        self._plate_back()
        self.last = "bed sensor: %s measured" % (
            ", ".join("T%d" % (n,) for n in tools),)
        s.result(self.last)
        s.step_done("Tool offsets: %s" % (self.last,))

    def _no_material(self, tools):
        """The tools ([kiln_materials]) with no material set: the printed
        test heats each tool to its material's temperature"""
        mats = self.printer.lookup_object('kiln_materials', None)
        if mats is None or not hasattr(mats, 'status'):
            return []
        return [n for n in tools if n < len(mats.materials)
                and not mats.status(n)['type']]

    def _manual(self, tools):
        s = self.setup
        done, skipped = [], []
        print_xy = bool(self.xy_gcode) and len(tools) > 1
        missing = self._no_material(tools) if print_xy else []
        if missing:
            names = ", ".join("T%d" % (n,) for n in missing)
            key = s.ask("Materials first", [
                "%s %s no material set. The printed test heats each tool"
                " to its material's temperature: set the materials in the"
                " Filament step first, then run this step again." % (
                    names, "has" if len(missing) == 1 else "have"),
                "Or do the paper test now and the printed test later."],
                [("Stop and set the materials", "stop", "primary"),
                 ("Paper test only", "paper")])
            if key == 'stop':
                s.step_failed("Set the material of %s first (Filament "
                              "step), then run Tool offsets again" % (names,))
            print_xy = False
        for i, n in enumerate(tools):
            key = s.ask("T%d: nozzle height" % (n,), [
                "The paper test sets how high T%d's nozzle sits over the"
                " bed. The printer picks T%d up and lowers its nozzle over"
                " the spot where Z homes. Slide a sheet of paper under it,"
                " lower the nozzle until the paper drags lightly, then"
                " accept. Nothing heats." % (n, n)],
                [("Paper test", "test", "primary"),
                 ("Skip T%d" % (n,), "skip")]
                + ([("Skip the rest", "rest")] if i + 1 < len(tools)
                   else []))
            if key == 'rest':
                skipped += tools[i:]
                break
            if key == 'skip':
                skipped.append(n)
                continue
            s.status("T%d: paper test" % (n,),
                     progress=.8 * i / len(tools))
            s.paper_test(self.z_gcode.format(tool=n))
            done.append(n)
        xy = None
        if missing:
            xy = False
        elif print_xy:
            key = s.ask("X/Y alignment of the tools", [self.xy_text],
                        [("Print and measure", "print", "primary"),
                         ("Skip", "skip")])
            if key == 'print':
                s.status("X/Y alignment: printing and measuring",
                         progress=.8, action="printing")
                s.run_gcode(self.xy_gcode.format(
                    tools=",".join(str(n) for n in tools)))
                xy = True
            else:
                xy = False
        parts = []
        if done:
            parts.append("nozzle height set: %s" % (
                ", ".join("T%d" % (n,) for n in done),))
        if skipped:
            parts.append("height skipped: %s" % (
                ", ".join("T%d" % (n,) for n in skipped),))
        if missing:
            parts.append("X/Y skipped: no material for %s" % (
                ", ".join("T%d" % (n,) for n in missing),))
        elif xy is not None:
            parts.append("X/Y %s" % ("aligned" if xy else "skipped",))
        self.last = "; ".join(parts) or "nothing done"
        s.result(self.last)
        s.step_done("Tool offsets: %s" % (self.last,))

    def get_status(self, eventtime):
        return {'xy': bool(self.xy_gcode),
                'sensor': self._sensor_available(), 'last': self.last}


def load_config(config):
    return KilnToolOffsets(config)
