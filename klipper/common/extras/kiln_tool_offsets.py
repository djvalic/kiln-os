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
# The commands are the printer's: this module only asks, in order, and
# keeps the result. Options:
#   z_gcode:   opens the paper test for tool {tool} (required)
#   xy_gcode:  aligns tools {tools} ("0,1,2,3") in X/Y and saves the result
#   xy_text:   what xy_gcode does, shown before it runs
#
# Copyright (C) 2026  Kiln OS contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.

XY_TEXT = ("Each tool prints a small test piece, then the printer measures"
           " them and saves each tool's X/Y correction. The bed and the"
           " nozzles heat. Every tool needs filament loaded.")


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
                                    self._step, after="shaper",
                                    available=self._available):
            self.setup = setup

    def _available(self):
        kt = self._tools()
        return kt is not None and getattr(kt, 'count', 1) > 1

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
        done, skipped = [], []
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
        if self.xy_gcode and len(tools) > 1:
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
        if xy is not None:
            parts.append("X/Y %s" % ("aligned" if xy else "skipped",))
        self.last = "; ".join(parts) or "nothing done"
        s.result(self.last)
        s.step_done("Tool offsets: %s" % (self.last,))

    def get_status(self, eventtime):
        return {'xy': bool(self.xy_gcode), 'last': self.last}


def load_config(config):
    return KilnToolOffsets(config)
