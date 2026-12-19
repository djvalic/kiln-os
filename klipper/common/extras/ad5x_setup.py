# AD5X setup wizard steps (first boot and on demand)
#
# SETUP_WIZARD_STEP STEP=<selfcheck|pid|mesh|shaper|filament|ifs|trash|zoffset|
#                         soak|summary|finish>
# [ACTION=start|abort|adjust|accept] and the printer.ad5x_setup status
# object, the contract HelixScreen's AD5X wizard steps use
# (docs/setup-wizard.md). Not "AD5X_SETUP": Klipper reads a command name
# with a digit followed by letters as "AD5" plus parameters. Each step
# runs in the background (as virtual_sdcard does), taking the G-code lock
# only for each command it sends, so ACTION=abort/adjust/accept get
# through between them. The same
# actions are also a Klipper API endpoint, ad5x_setup/control (Moonraker:
# printer.ad5x_setup.control), which works even while a long command
# (PID_CALIBRATE, BED_MESH_CALIBRATE) holds the lock.
#
# Another printer's config has [kiln_setup] (kiln_setup.py, the same
# module): its steps are the ones its hardware has (KILN_STEPS, picked at
# connect from the config's objects: a probe, an accelerometer, Kiln's
# IFS module), with the "Other printers" steps below where the AD5X's own
# need its macros, IFS or bed weighing board, and the steps plugins add
# (register_step, plugin API 1.23: "Wizard steps from plugins"). Without
# a touch screen there, the wizard is a Fluidd/Mainsail prompt
# (ACTION=wizard) and each step's progress goes to the console too
# (docs/setup-wizard.md, "Other printers").
#
# Copyright (C) 2026  ad5x-open contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import logging
import math
import os
import re
import time

# Order on the screen. The mesh step comes before the Z offset step: the
# mesh's nozzle scrub doesn't yet work after a Z offset step (the offset
# is still applied there). The filament step (slot materials, which slot
# is in the toolhead) comes before the IFS tuning, which needs the
# toolhead empty. The purge box check sits before the Z offset (the test
# patch purges at the box); the soak calibration takes ~15 min, so it
# comes after the IFS tuning and before the summary.
STEPS = ("selfcheck", "pid", "mesh", "shaper", "filament", "ifs", "trash",
         "zoffset", "soak", "summary", "finish")

# Another printer's steps ([kiln_setup]), in screen order; each printer has
# the ones its config's objects allow (_kiln_steps), and a plugin's own
# (register_step). probe: the probe's own calibration (PROBE_CALIBRATE; a
# probe plugin replaces it with its own, e.g. kiln-eddy's drive current,
# height and tap), before anything that homes Z with it.
# nozzle: the nozzle size ([kiln_nozzle], one extruder), before anything
# sized from it (the Z offset patch).
KILN_STEPS = ("selfcheck", "nozzle", "probe", "pid", "mesh", "shaper",
              "filament", "ifs", "trash", "zoffset", "soak", "summary",
              "finish")

# Klipper's accelerometer sections: the self-check asks one only when the
# config has one (another printer may have none)
ACCEL_CHIPS = ("adxl345", "lis2dw", "lis3dh", "mpu9250", "icm20948",
               "bmi160")

# Largest single TESTZ (mm) ACTION=adjust sends in the paper test: the
# nozzle starts some 20-30 mm above the bed on a first calibration
PAPER_MAX_ADJUST = 5.

# printer.ad5x_setup prompt: what the step asks of the user. clear_bed:
# state waiting_user, "remove the test print from the bed", confirmed with
# ACTION=accept (also left after a Z offset step that failed or was aborted
# with a patch printed, as a reminder; accept clears it there too);
# head_unknown: state failed, the toolhead holds filament no slot with
# filament at the IFS cleared, pull it out by hand and start the step again;
# pick_slot: state failed, the slot can't be found on this printer (the
# extruder alone clears the toolhead sensor) or a strand of an unknown slot
# sits in the tube above it: the user names the slot (filament step
# HEAD=<n>), or pulls it out by hand (HEAD=0). Another printer's probe
# step (and a plugin's step, place_nozzle / paper_test): place_nozzle,
# state waiting_user, "move the nozzle by hand to about place_height above
# the bed centre", ACTION=accept when done (Z can't home before the probe
# is calibrated); paper_test, state waiting_user, Klipper's manual probe
# is open (TESTZ / ACCEPT, or ACTION=adjust DELTA= / ACTION=accept);
# resume, state waiting_user, a plugin's step saved and restarted Klipper
# (save_and_restart) and goes on with ACTION=accept (ACTION=abort: not).
# A plugin's step may also wait with a prompt of its own name (ask),
# answered with ACTION=answer ANSWER=<key>.
PROMPTS = ("clear_bed", "head_unknown", "pick_slot", "place_nozzle",
           "paper_test", "resume")
# A plugin step's name (register_step) and its answer keys (ask)
STEP_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
ANSWER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
# Core steps a plugin can't replace (register_step replaces=True)
FIXED_STEPS = ("selfcheck", "summary", "finish")
# Steps Kiln's own modules add (register_step kiln=True) where a printer
# has their section: a plugin may replace them as it does a core step
# (replaces=True: its step takes theirs, in their place). filament
# ([kiln_materials], a step of KILN_STEPS) works the same way.
KILN_MODULE_STEPS = ("purge_spot", "tool_offsets", "wiper")

# PRINT_START's status lines (_PRINT_STATUS, M117) -> printer.ad5x_setup
# action while the Z offset step's PRINT_START runs
START_ACTIONS = (("Homing", "homing"), ("Heating", "heating"),
                 ("Purging", "purging"), ("Cleaning", "cleaning"),
                 ("Checking Z", "probing"), ("Bed mesh", "probing"),
                 ("Loading", "loading"))

# Material names the filament step accepts (as ifs.py's parse_material)
MATERIAL_RE = re.compile(r"^[A-Za-z0-9+_.-]{1,16}$")

# Z offset test patch temperatures per material (nozzle, bed); MATERIAL=
# picks one, default the loaded IFS slot's type, else PLA.
PATCH_TEMPS = {"PLA": (220., 60.), "PLA-CF": (220., 60.), "SILK": (230., 60.),
               "PETG": (240., 70.), "PETG-CF": (250., 70.),
               "ABS": (250., 90.), "ASA": (250., 90.), "TPU": (230., 50.)}

# Sections the calibrations write that ad5x.cfg (an include) also sets:
# Klipper's SAVE_CONFIG refuses those ("conflicts with included value"),
# so finish writes them to tuning_file, which setup.cfg includes after
# ad5x.cfg.
TUNING_SECTIONS = ("extruder", "heater_bed", "input_shaper")

# print_stats states during which no step starts: they home, heat, probe,
# and finish restarts Klipper
BUSY_STATES = ("printing", "paused")

# Z speed (mm/min) for raising the bed from the bottom switch after homing:
# PRINT_START's and _HOME_ZXY's 10 mm/s. One G1 with X/Y at F6000 ran the
# 205 mm at max_z_velocity (25 mm/s); at 0.6 A the Z motor buzzed and
# skipped about 10 mm (Discord report, v1.1.0).
Z_UP_SPEED = 600.

# Where successive test patches go (offsets from patch_center, mm)
PATCH_SPOTS = ((0., 0.), (-40., 0.), (40., 0.), (0., -40.), (0., 40.))

class SetupAborted(Exception):
    pass

class StepRestarting(Exception):
    """save_and_restart: the step ends here, Klipper restarts"""

class HeaterOff:
    """Heater control swapped in on abort: holds the heater off and reports
    it settled, so a temperature wait in progress (M109, M190, the PID test
    of PID_CALIBRATE) ends at once with the heater off."""
    def __init__(self, heater):
        self.heater = heater
    def temperature_update(self, read_time, temp, target_temp):
        self.heater.alter_target(0.)
        self.heater.set_pwm(read_time, 0.)
    def check_busy(self, eventtime, smoothed_temp, target_temp):
        return False

class AD5XSetup:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        # [ad5x_setup]: the AD5X's wizard, its steps fixed (STEPS);
        # [kiln_setup]: another printer's, its steps from its hardware
        self.kiln = config.get_name() != "ad5x_setup"
        self.name = "kiln_setup" if self.kiln else "ad5x_setup"
        self.label = "Setup" if self.kiln else "AD5X setup"
        self.steps = ("selfcheck", "pid", "summary", "finish") \
            if self.kiln else STEPS
        # PID step (nozzle with the part fan as when printing)
        self.pid_nozzle = config.getfloat('pid_nozzle_temp', 220., above=0.)
        self.pid_bed = config.getfloat('pid_bed_temp', 60., above=0.)
        self.pid_fan = config.getfloat('pid_fan_speed', 1., minval=0.,
                                       maxval=1.)
        # Self-check: each live output runs check_time seconds, then off
        # (house rule: about 10 s). A heater passes when it rose by the
        # given amount, measured up to check_watch seconds after switching
        # off (the sensor lags).
        self.check_time = config.getfloat('check_time', 10., above=0.)
        self.check_watch = config.getfloat('check_watch', 10., minval=0.)
        self.check_nozzle_temp = config.getfloat('check_nozzle_temp', 120.,
                                                 above=0.)
        self.check_bed_temp = config.getfloat('check_bed_temp', 50., above=0.)
        self.nozzle_rise = config.getfloat('check_nozzle_rise', 3., above=0.)
        self.bed_rise = config.getfloat('check_bed_rise', .5, above=0.)
        # Another printer: its part fan ("fan", M106) unless it says;
        # its runout switch; no IFS required
        self.fans = [f.strip() for f in config.get(
            'check_fans', 'fan' if self.kiln else 'fanM106, pcb_fan').split(
                ',') if f.strip()]
        self.filament_sensor = config.get(
            'filament_sensor', 'filament_sensor' if self.kiln else 'toolhead')
        self.require_ifs = config.getboolean('require_ifs', not self.kiln)
        # Mesh: stock's levelling temperatures (AUTO_FULL_BED_LEVEL)
        self.mesh_bed = config.getfloat('mesh_bed_temp', 60., above=0.)
        self.mesh_nozzle = config.getfloat(
            'mesh_nozzle_temp', 0. if self.kiln else 140., minval=0.)
        self.heat_timeout = config.getfloat('heat_timeout', 900., above=0.)
        # Z offset test patch
        # (another printer without one: its bed centre, at connect)
        self.patch_center = config.getfloatlist(
            'patch_center', None if self.kiln else (107.5, 107.5), count=2)
        # Where the nozzle parks after a patch (Y; X the patch centre's):
        # behind the patches (another printer without one: at connect)
        self.patch_park_y = config.getfloat(
            'patch_park_y', None if self.kiln else 215.)
        self.patch_size = config.getfloat('patch_size', 30., above=5.)
        self.patch_speed = config.getfloat('patch_speed', 1800., above=0.)
        # Every run starts fresh at this offset, a little high, and is
        # lowered from there: the saved offset may be one never printed
        # with here (stock's or zMod's, carried over at install), and too
        # low scrapes the bed
        self.patch_start_z = config.getfloat('patch_start_z', .1)
        # ESTIMATE=1 on the Z offset step (Z_OFFSET_ESTIMATE, the load cells):
        # off until it has been checked against tuned offsets on printers
        self.estimate_enabled = config.getboolean('zoffset_estimate', False)
        self.max_adjust = config.getfloat('max_adjust', .5, above=0.)
        self.max_total_adjust = config.getfloat('max_total_adjust', 1.,
                                                above=0.)
        self.user_timeout = config.getfloat('user_timeout', 900., above=0.)
        # Nozzle-into-bed guard while a test patch prints: the bed weighing
        # board (ad5x_weight's background reading, at its monitor_rate)
        # over patch_guard_force grams above its baseline for
        # patch_guard_samples readings in a row stops the step (0: off).
        # 600 g is the nozzle-guard plugin's "low" limit: the patch is
        # squashed on purpose while the offset is tuned, and a nozzle
        # driven into the bed pushes far harder.
        self.guard_force = config.getfloat('patch_guard_force', 600.,
                                           minval=0.)
        self.guard_samples = config.getint('patch_guard_samples', 3,
                                           minval=1, maxval=20)
        # Files
        self.tuning_file = config.get(
            'tuning_file', '/home/klipper/printer_data/config/%s' % (
                'kiln-tuning.cfg' if self.kiln else 'ad5x-tuning.cfg',))
        self.wizard_flag = config.get(
            'wizard_flag', '/home/klipper/printer_data/comms/run-setup-wizard')
        # Sections SAVE_CONFIG moves to tuning_file: the AD5X's
        # TUNING_SECTIONS; another printer's the ones its read-only
        # includes set (Klipper refuses those: "conflicts with included
        # value"), e.g. a [probe] z_offset in an included probe file
        self.tuning_sections = TUNING_SECTIONS
        # Plugin steps (register_step, plugin API 1.23; not on the AD5X):
        # name -> its entry; the Z checks plugins add (register_z_homeable);
        # whether the steps were worked out yet (klippy:connect)
        self.plugin_steps = {}
        self.z_checks = []
        self.connected = False
        # A plugin step that saved and restarted Klipper (save_and_restart):
        # its name, then the parameters it ran with, kept until it runs on
        self.resume = None
        self.answer = None          # ask: the key answered, None not yet
        self.ask_keys = []          # ask: the keys its buttons send
        if self.kiln:
            self.tuning_sections = tuple(
                t.strip() for t in config.get('tuning_sections', '').split(
                    ',') if t.strip())
            self._kiln_options(config)
        # Status
        self.step = ""
        self.state = "idle"
        self.message = ""
        self.progress = 0.
        self.progress_fn = None     # live progress while a command runs
        self.results = {}
        self.checks = []
        self.pending_save = False
        # What the step does now (short key, see docs/setup-wizard.md) and
        # its slot or patch number (0 none); action_fn: live, as progress_fn
        self.action = ""
        self.action_arg = 0
        self.action_fn = None
        self.step_started = 0.      # Unix time the step started, 0 none
        self.prompt = None          # PROMPTS, None
        self.zoffset_plan = None    # slot, material, temperatures of the patch
        # The slot in the toolhead as this wizard run learned it: (slot,
        # how), how = "user" (HEAD=n), "found" (IFS_FIND_HEAD_SLOT found and
        # unloaded it), "loaded" (Kiln's IFS module had it)
        self.head_slot = 0
        self.head_how = ""
        # Runtime
        self.inline = False         # step runs inside the G-code command
        self.abort_requested = False
        self.stubbed = []           # (heater, control) replaced on abort
        self.z_deltas = []
        self.z_accept = False
        self.z_reprint = False
        self.z_start = 0.
        self.z_saved = None
        self.z_patched = False      # a test patch started printing
        self.guard_on = False       # patch guard watching
        self.guard_started = False  # it started the weight monitor
        self.guard_count = 0
        self.guard_peak = 0.
        self.guard_hit = None       # the step's message after a hit
        self.gcode.register_command('SETUP_WIZARD_STEP',
                                    self.cmd_SETUP_WIZARD_STEP,
                                    desc=self.cmd_SETUP_WIZARD_STEP_help)
        # SAVE_CONFIG keeps what it can't write itself: Klipper's own goes
        # on with whatever is left. Another printer: only when it names
        # sections to move
        self.save_config = None
        if not self.kiln or self.tuning_sections:
            self.save_config = self.gcode.register_command('SAVE_CONFIG',
                                                           None)
            self.gcode.register_command(
                'SAVE_CONFIG', self.cmd_SAVE_CONFIG, desc=(
                    "Save calibration results; options a read-only include "
                    "sets go to the tuning file" if self.kiln
                    else self.cmd_SAVE_CONFIG_help))
        webhooks = self.printer.lookup_object('webhooks')
        webhooks.register_endpoint("%s/control" % (self.name,),
                                   self._handle_control)
        self.printer.register_event_handler("klippy:ready", self._handle_ready)
        if self.kiln:
            self.printer.register_event_handler("klippy:connect",
                                                self._kiln_connect)
        self.printer.register_event_handler("ad5x_weight:sample",
                                            self._guard_sample)
    # Status object (cached values only)
    def get_status(self, eventtime):
        progress = self.progress
        if self.progress_fn is not None:
            try:
                progress = self.progress_fn()
            except Exception:
                logging.exception("ad5x_setup: progress")
        action = self.action
        if self.action_fn is not None:
            try:
                action = self.action_fn(eventtime) or action
            except Exception:
                logging.exception("ad5x_setup: action")
        try:
            filament = self._filament_status()
        except Exception:
            logging.exception("ad5x_setup: filament status")
            filament = None
        return {
            'step': self.step,
            'state': self.state,
            'message': self.message,
            'progress': round(max(0., min(1., progress)), 3),
            'results': dict(self.results),
            'checks': [dict(c) for c in self.checks],
            'pending_save': self.pending_save,
            'zoffset': round(self._zoffset(), 4),
            'estimate': self.estimate_enabled,
            'action': action,
            'action_arg': self.action_arg,
            'step_started': self.step_started,
            'prompt': self.prompt,
            'filament': filament,
            'zoffset_plan': (dict(self.zoffset_plan)
                             if self.zoffset_plan is not None else None),
            'steps': list(self.steps),
        }
    def _filament_status(self):
        """printer.ad5x_setup.filament: the slots with filament at the IFS,
        each slot's material, and the slot in the toolhead (cached values:
        the IFS module's last status and the toolhead sensor's last
        reading). None without Kiln's IFS module."""
        ifs = self.printer.lookup_object('ifs', None)
        if ifs is None:
            return None
        silk = ifs.last_status.get('silk_state') or 0
        # The module's channels: 4, or more behind a splitter
        chans = getattr(ifs, 'channels', (1, 2, 3, 4))
        present = [c for c in chans if silk >> (c - 1) & 1]
        mats = {}
        for c in chans:
            m = ifs.materials[c - 1] if len(ifs.materials) >= c else {}
            mats[str(c)] = m.get('type')
        head = self._head_full(ifs)
        slot, how = self._head_now(ifs, head)
        return {'present': present, 'materials': mats, 'head': slot,
                'head_source': how, 'head_filament': head}
    def _head_full(self, ifs):
        """The toolhead sensor as IFS_FIND_HEAD_SLOT reads it (the IFS
        module's head_sensor), the adc_filament_sensor only without it:
        True / False, None when there is no reading. No fallback when the
        IFS module has a head_sensor: IFS_FIND_HEAD_SLOT reads only that
        one, and a guess from the other sensor would start a find that
        refuses (Klipper test mode: no ADC readings)."""
        if (ifs is not None and hasattr(ifs, 'head_state')
                and getattr(ifs, 'head_sensor', None) is not None):
            try:
                return ifs.head_state()
            except Exception:
                return None
        sensor = self.printer.lookup_object(
            'adc_filament_sensor %s' % (self.filament_sensor,), None)
        if sensor is None or sensor.value is None:
            return None
        return bool(sensor.get_status(self.reactor.monotonic())[
            'filament_detected'])
    def _head_now(self, ifs, head):
        """(slot, how) for the toolhead now: how is "loaded" or "user"
        (filament in it, its slot known), "found" (the slot
        IFS_FIND_HEAD_SLOT found and unloaded, loaded again for the test
        patch), "unknown" (filament from a slot not known yet), "kept"
        (filament the IFS doesn't feed, used as it is: HEAD=keep, or no
        slot has filament), "tube" (a strand of an unknown slot sits in the
        tube above the sensor) or "empty"."""
        if getattr(ifs, 'tube_blocked', False):
            return 0, "tube"
        chan = self._known_channel(ifs)
        if chan:
            if self.head_slot == chan and self.head_how == "user":
                return chan, "user"
            return chan, "loaded"
        if head:
            return 0, ("kept" if self.head_how == "keep" else "unknown")
        if self.head_slot and self.head_how == "found":
            return self.head_slot, "found"
        return 0, "empty"
    def _known_channel(self, ifs):
        """The IFS module's loaded slot when Kiln loaded it or the user
        named it; 0 for none, and for a slot only adopted at startup
        (printer.ifs.loaded_source "adopted": the IFS pointed at it and the
        toolhead had filament, a guess the steps don't build on: they find
        the slot as for an unknown one)."""
        if ifs is None or getattr(ifs, 'channel_source', "") == "adopted":
            return 0
        return ifs.channel
    def _zoffset(self):
        """The live G-code Z offset during the zoffset step, else the
        saved print Z offset (variables.cfg zoffset)."""
        if self.step == "zoffset" and self.state in ("running",
                                                     "waiting_user"):
            gm = self.printer.lookup_object('gcode_move', None)
            if gm is not None:
                return gm.get_status()['homing_origin'].z
        return self._saved_zoffset() or 0.
    def _variables(self):
        sv = self.printer.lookup_object('save_variables', None)
        return sv.allVariables if sv is not None else {}
    def _saved_zoffset(self):
        if self.kiln:
            # Another printer: its own saved offset (zoffset_variable, a
            # number or {'z': ...}), if it names one
            z = self._variables().get(self.zoffset_variable) \
                if self.zoffset_variable else None
            if isinstance(z, dict):
                z = z.get('z')
            if isinstance(z, (int, float)) and not isinstance(z, bool) \
                    and math.isfinite(z):
                return float(z)
            return None
        z = self._variables().get('zoffset')
        if (isinstance(z, dict) and isinstance(z.get('z'), (int, float))
                and math.isfinite(z['z'])):
            return float(z['z'])
        return None
    def _set(self, message=None, progress=None):
        if message is not None:
            if self.kiln and message != self.message:
                self._echo(message)
            self.message = message
            logging.info("ad5x_setup: %s: %s", self.step, message)
        if progress is not None:
            self.progress = progress
    def _act(self, action, arg=0):
        """printer.ad5x_setup action/action_arg: what the step does now."""
        self.action = action
        self.action_arg = arg
    def _result(self, key, text):
        # New dict: Moonraker only sees changed objects
        results = dict(self.results)
        results[key] = text
        self.results = results
    def _handle_ready(self):
        # Results of earlier steps survive restarts (variables.cfg), so the
        # summary after finish's SAVE_CONFIG restart still has them.
        saved = self._variables().get(self.name)
        if not isinstance(saved, dict):
            return
        res = saved.get('results')
        if isinstance(res, dict):
            self.results = {str(k): str(v) for k, v in res.items()}
        if saved.get('restarting'):
            self.step = "finish"
            self.state = "done"
            self.message = saved.get('message') or "Saved"
            self.progress = 1.
            self.reactor.register_callback(lambda e: self._persist(False))
        elif self.kiln and isinstance(saved.get('resume'), dict):
            self._resume_ready(saved['resume'], saved.get('message'))
    def _persist(self, restarting):
        """Save the results (and whether finish is restarting Klipper)."""
        if self.printer.lookup_object('save_variables', None) is None:
            return
        data = {'results': dict(self.results), 'restarting': restarting,
                'message': self.message}
        # Only when a plugin step restarts Klipper (never on the AD5X)
        if self.resume is not None:
            data['resume'] = dict(self.resume)
        # The value goes through SAVE_VARIABLE's quoting: no quotes in it
        text = repr(data).replace('"', "'")
        script = 'SAVE_VARIABLE VARIABLE=%s VALUE="%s"' % (self.name, text)
        try:
            if self.inline:
                self.gcode.run_script_from_command(script)
            else:
                self.gcode.run_script(script)
        except self.printer.command_error as e:
            logging.warning("ad5x_setup: can't save results: %s", e)
    # Commands and the API endpoint
    cmd_SETUP_WIZARD_STEP_help = (
        "Setup wizard step: STEP=selfcheck|pid|mesh|shaper|filament|ifs|"
        "trash|zoffset|soak|summary|finish (another printer: also probe, "
        "nozzle SIZE=, a plugin's steps) [ACTION=start|abort|adjust|accept"
        "|answer ANSWER=] "
        "[DELTA=] [WAIT=1] [ESTIMATE=1] [MATERIAL_<n>=] [HEAD=<n>|AUTO]; "
        "ACTION=wizard asks the screen to run the wizard again")
    def cmd_SETUP_WIZARD_STEP(self, gcmd):
        action = gcmd.get('ACTION', 'start').lower()
        step = gcmd.get('STEP', '').lower()
        params = {k: v for k, v in gcmd.get_command_parameters().items()
                  if k not in ('STEP', 'ACTION', 'DELTA', 'WAIT')}
        delta = gcmd.get_float('DELTA', None)
        wait = gcmd.get_int('WAIT', 0)
        if action == 'start' and wait:
            # Runs here, inside this command (console/macros/tests): the
            # G-code lock stays taken, so only the API endpoint can abort,
            # adjust or accept.
            self._start(step, params, inline=True)
            return
        gcmd.respond_info(self._dispatch(step, action, params, delta))
    def _refuse(self, reason, msg):
        """A command error: the G-code console shows MSG as it is, the API
        endpoint "[REASON] MSG" (docs/api.md, "Errors")"""
        e = self.printer.command_error(msg)
        e.reason = reason
        return e
    def _handle_control(self, web_request):
        try:
            action = str(web_request.get('action', 'start')).lower()
            step = str(web_request.get('step', '')).lower()
            delta = web_request.get('delta', None)
            if delta is not None:
                try:
                    delta = float(delta)
                except (TypeError, ValueError):
                    raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: "
                                       "DELTA= must be a number")
            params = {}
            for key in ('material', 'extruder', 'bed', 'keep_bed', 'tube',
                        'channel', 'heaters', 'estimate', 'force', 'head',
                        'part', 'size',
                        'material_1', 'material_2', 'material_3',
                        'material_4'):
                if web_request.get(key, None) is not None:
                    params[key.upper()] = str(web_request.get(key))
            if self.kiln:
                # plugin API 1.23: a plugin step's answer, its parameters
                answer = web_request.get('answer', None)
                if answer is not None:
                    params['ANSWER'] = str(answer)
                extra = web_request.get('params', None)
                if isinstance(extra, dict):
                    for k, v in extra.items():
                        params.setdefault(str(k).upper(), str(v))
            msg = self._dispatch(step, action, params, delta)
        except self.printer.command_error as e:
            # The reason in front, for programs (Moonraker passes Klipper's
            # message on, always with 400)
            raise self.printer.command_error("[%s] %s" % (
                getattr(e, 'reason', 'failed'), e))
        except Exception as e:
            # Anything else would shut Klipper down (webhooks)
            logging.exception("ad5x_setup: control request")
            raise self.printer.command_error(
                "[internal_error] ad5x_setup: %s" % (e,))
        web_request.send({'state': self.state, 'step': self.step,
                          'message': msg})
    def _dispatch(self, step, action, params, delta):
        if self.kiln and self.prompt == "resume":
            # A plugin step restarted Klipper: on with it (accept), not
            # (abort), or another step started instead
            if action == 'accept':
                return self._resume_accept()
            if action == 'abort':
                return self._resume_drop("%s: %s not resumed" % (
                    self.label, self.step))
            if action == 'start':
                self._resume_drop(None)
        if (action == 'start' and step == "nozzle" and self.kiln
                and 'SIZE' not in params and step in self.steps):
            # The size buttons first; a button starts the step with SIZE=
            return self._nozzle_choice()
        if action == 'start':
            self._start(step, params, inline=False)
            return "%s: %s started" % (self.label, step)
        if action == 'abort':
            return self._abort()
        if action == 'close' and self.kiln:
            # The wizard prompt's Close: not shown again after each step
            self.menu = False
            self._prompt_end()
            return "%s: closed" % (self.label,)
        if action == 'wizard':
            if self._printing():
                raise self._refuse("printing", "SETUP_WIZARD_STEP: no setup "
                                   "wizard during a print")
            return self._request_wizard()
        if (action == 'accept' and self.prompt == "clear_bed"
                and self.state in ("failed", "aborted")):
            # The reminder after a Z offset step that stopped with a patch
            # on the bed: the print is off
            self.prompt = None
            return "%s: bed cleared" % (self.label,)
        if self.kiln and action == 'answer':
            return self._answer(params.get('ANSWER'))
        if (self.kiln and action == 'accept' and self.state == "waiting_user"
                and self.prompt not in (None, "place_nozzle", "paper_test",
                                        "clear_bed")
                and self.step in self.plugin_steps):
            # A plugin's question with an "accept" button
            return self._answer('accept')
        if (self.step == "probe" or self.prompt in (
                "place_nozzle", "paper_test")) and action in (
                    'adjust', 'accept'):
            return self._probe_answer(action, delta)
        if action in ('adjust', 'accept'):
            if self.state != "waiting_user" or self.step not in (
                    ("zoffset", "trash") if action == 'accept'
                    else ("zoffset",)) or (action == 'adjust'
                                           and self.prompt is not None):
                raise self._refuse("not_waiting", "SETUP_WIZARD_STEP: "
                                   "ACTION=%s works only while the %s is "
                                   "waiting for you" % (
                                       action, "Z offset test patch"
                                       if action == 'adjust' else "step"))
            if action == 'accept':
                self.z_accept = True
                return "%s: %s accepted" % (self.label, self.step)
            # (NaN passes both range checks: every comparison is false)
            if (delta is None or not math.isfinite(delta)
                    or abs(delta) > self.max_adjust):
                raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: "
                                   "DELTA= must be between -%g and %g" % (
                                       self.max_adjust, self.max_adjust))
            total = self._zoffset() + sum(self.z_deltas) + delta - self.z_start
            if (not math.isfinite(total)
                    or abs(total) > self.max_total_adjust + 1e-9):
                raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: Z "
                                   "offset would move more than %g mm from "
                                   "where it started"
                                   % (self.max_total_adjust,))
            self.z_deltas = self.z_deltas + [delta]
            return "%s: Z offset %+.3f" % (self.label, delta)
        raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: unknown "
                           "ACTION '%s'" % (action,))
    def _printing(self):
        ps = self.printer.lookup_object('print_stats', None)
        return ps is not None and ps.get_status(
            self.reactor.monotonic()).get('state') in BUSY_STATES
    def _start(self, step, params, inline):
        error = self.printer.command_error
        if step not in self.steps:
            raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: STEP "
                               "must be one of %s" % (", ".join(self.steps),))
        if getattr(self, 'held_off', None):
            raise self._refuse("restart_needed", "SETUP_WIZARD_STEP: %s was "
                               "left off by an aborted PID test: RESTART "
                               "Klipper first" % (", ".join(self.held_off),))
        if self.state in ("running", "waiting_user"):
            if (step == "zoffset" and self.step == "zoffset"
                    and self.state == "waiting_user" and self.prompt is None):
                self.z_reprint = True     # another patch beside the last
                return
            if self.prompt == "clear_bed":
                raise self._refuse("step_running", "SETUP_WIZARD_STEP: the "
                                   "Z offset is saved: remove the test print "
                                   "from the bed and accept first")
            raise self._refuse("step_running", "SETUP_WIZARD_STEP: step "
                               "'%s' is still running (ACTION=abort first)"
                               % (self.step,))
        if self._printing():
            raise self._refuse("printing", "SETUP_WIZARD_STEP: no setup "
                               "step during a print")
        self.step = step
        self.state = "running"
        self.abort_requested = False
        self.guard_hit = None
        self.progress = 0.
        self.progress_fn = None
        self.action_fn = None
        self._act("")
        self.prompt = None
        self.step_started = round(time.time(), 1)
        self._set("Starting", 0.)
        if inline:
            self._run_step(step, params, True)
            if self.state == "failed":
                raise error(self.message)
            return
        self.reactor.register_callback(
            lambda e: self._run_step(step, params, False))
    def _run_step(self, step, params, inline):
        self.inline = inline
        try:
            # A plugin's step (plugin API 1.23); another printer: its own
            # version of a step where there is one
            entry = self.plugin_steps.get(step) if self.kiln else None
            if entry is not None:
                run = entry['handler']
            else:
                run = (self.kiln and getattr(self, "_kstep_" + step,
                                             None)) \
                    or getattr(self, "_step_" + step)
            run(params)
            if self.state in ("running", "waiting_user"):
                self.state = "done"
                self.progress = 1.
            if step != "finish":
                self._persist(False)
        except SetupAborted:
            self.state = "aborted"
            self._set("Aborted")
        except StepRestarting:
            pass
        except self.printer.command_error as e:
            if self.abort_requested and not self.guard_hit:
                self.state = "aborted"
                self._set("Aborted")
            else:
                self.state = "failed"
                self._set(self.guard_hit or str(e))
        except Exception as e:
            logging.exception("ad5x_setup: step %s", step)
            self.state = "failed"
            self._set("Internal error: %s" % (e,))
        finally:
            self.progress_fn = None
            self.action_fn = None
            self._act("")
            if self.state not in ("aborted", "failed") \
                    and self.prompt == "head_unknown":
                self.prompt = None
            if (self.state in ("aborted", "failed") and step == "zoffset"
                    and self.z_patched):
                # A patch (or part of one) is on the bed: a retry prints
                # its first patch on the same spot
                self.prompt = "clear_bed"
            try:
                if self.state in ("aborted", "failed"):
                    self._make_safe(step)
            finally:
                self._restore_heaters()
                self.abort_requested = False
                self.guard_hit = None
                self.inline = False
                if self.kiln:
                    self._kiln_step_ended(step)
    # Abort
    def _abort(self):
        # Several hotends: nothing queued may start once they are off
        tools = self.printer.lookup_object('kiln_tools', None)
        if tools is not None:
            tools.clear_queue()
        if self.state not in ("running", "waiting_user"):
            pheaters = self.printer.lookup_object('heaters', None)
            if pheaters is not None:
                pheaters.turn_off_all_heaters()
            return "%s: nothing running (heaters off)" % (self.label,)
        self.abort_requested = True
        self._set("Aborting: heaters off, stopping after the current move")
        # The soak waits for the bed to reach its target; the heaters are off
        # now, so only its own abort flag ends that wait
        soak = self.printer.lookup_object('ad5x_soak', None)
        if soak is not None and getattr(soak, 'running', False):
            soak.abort = True
        # Heaters off now, without the G-code lock, ending any heater wait
        pheaters = self.printer.lookup_object('heaters', None)
        if pheaters is not None:
            for heater in pheaters.heaters.values():
                if not isinstance(heater.control, HeaterOff):
                    self.stubbed.append(
                        (heater, heater.set_control(HeaterOff(heater))))
        ifs = self.printer.lookup_object('ifs', None)
        if ifs is not None:
            ifs.stop_requested = True     # as IFS_STOP: ends a tuning feed
        return "%s: aborting %s" % (self.label, self.step)
    def _restore_heaters(self):
        # Back to the normal heater control (target 0). A heater whose
        # control already changed (PID_CALIBRATE restores its own) is left.
        for heater, control in self.stubbed:
            if not isinstance(heater.control, HeaterOff):
                continue
            if hasattr(control, 'peaks'):
                # PID_CALIBRATE's test control: its command never returned.
                # Leave the heater held off; a restart brings it back.
                logging.warning("ad5x_setup: %s left off after abort",
                                heater.get_name())
                self.held_off = getattr(self, 'held_off', []) + [
                    heater.get_name()]
                continue
            heater.set_control(control)
        self.stubbed = []
    def _make_safe(self, step):
        """After a failed or aborted step: heaters and part fan off; the Z
        offset step also parks and restores the saved Z offset."""
        script = ["TURN_OFF_HEATERS", "M106 S0"]
        if self.kiln:
            script = self._kiln_safe(step) + script
        elif step == "zoffset":
            script += ["_PARK_END", "M84 X Y E"]
            if self.z_saved is not None:
                script.append('SAVE_VARIABLE VARIABLE=zoffset VALUE="%r"'
                              % (self.z_saved,))
        for line in script:
            try:
                self._gcode_raw(line)
            except self.printer.command_error as e:
                logging.warning("ad5x_setup: cleanup '%s': %s", line, e)
    # Helpers
    def _gcode_raw(self, script):
        if self.inline:
            self.gcode.run_script_from_command(script)
        else:
            self.gcode.run_script(script)
    def _check(self):
        if self.abort_requested:
            if self.guard_hit:
                raise self.printer.command_error(self.guard_hit)
            raise SetupAborted()
        if self.printer.is_shutdown():
            raise self.printer.command_error("Klipper shut down")
    def _gcode(self, script):
        self._check()
        self._gcode_raw(script)
        self._check()
    def _pause(self, seconds):
        self.reactor.pause(self.reactor.monotonic() + seconds)
        self._check()
    def _batch(self):
        # Klipper's file output mode (tests): no temperatures to wait for
        return self.printer.get_start_args().get('debugoutput') is not None
    def _heater(self, name):
        pheaters = self.printer.lookup_object('heaters')
        try:
            return pheaters.lookup_heater(name)
        except self.printer.config_error as e:
            raise self.printer.command_error(str(e))
    def _temp(self, heater):
        return heater.get_status(self.reactor.monotonic())['temperature']
    def _homed(self):
        toolhead = self.printer.lookup_object('toolhead')
        status = toolhead.get_status(self.reactor.monotonic())
        return all(a in status['homed_axes'] for a in "xyz")
    def _home(self, z=False):
        """G28 when not homed; z: else G28 Z, so a Z position lost
        since (motor skipped on a move, a jog into the base) can't carry
        into the next probe. Another printer whose Z homes on a probe not
        calibrated yet: X and Y only."""
        if self.kiln and not self._z_homeable():
            self._act("homing")
            self._set("Homing X and Y (Z: calibrate the probe first)")
            self._gcode("G28 X Y")
            return
        if not self._homed():
            self._act("homing")
            self._set("Homing")
            self._gcode("G28")
        elif z:
            self._act("homing")
            self._set("Homing Z")
            self._gcode("G28 Z")
    def _to_centre(self):
        """Over the patch centre at Z10: the bed up first at Z_UP_SPEED
        (after homing it is at the bottom switch), then X/Y."""
        cx, cy = self.patch_center
        if self.kiln and not self._homed():
            # Z not homed (a probe not calibrated yet): X/Y only
            self._gcode("G90\nG1 X%.1f Y%.1f F6000" % (cx, cy))
            return
        self._gcode("G90\nG1 Z10 F%.0f\nG1 X%.1f Y%.1f F6000"
                    % (Z_UP_SPEED, cx, cy))
    def _settings(self, section):
        cf = self.printer.lookup_object('configfile')
        return cf.get_status(self.reactor.monotonic())['settings'].get(
            section, {})
    def _autosave(self, section):
        """Options a calibration left for SAVE_CONFIG in [section]."""
        fc = self.printer.lookup_object('configfile').autosave.fileconfig
        if fc is None or not fc.has_section(section):
            return {}
        return dict(fc.items(section))
    def _heat_and_wait(self, targets, prog):
        """Set heater targets {name: temp} and wait until each is within
        1 C of it (abortable, unlike M109/M190)."""
        heaters = {n: self._heater(n) for n in targets}
        self._act("heating")
        for name, temp in targets.items():
            self._gcode("SET_HEATER_TEMPERATURE HEATER=%s TARGET=%g"
                        % (name, temp))
        start = {n: self._temp(h) for n, h in heaters.items()}
        end = self.reactor.monotonic() + self.heat_timeout
        while not self._batch():
            temps = {n: self._temp(h) for n, h in heaters.items()}
            left = [n for n in targets if temps[n] < targets[n] - 1.]
            if not left:
                break
            done = min(max(0., (temps[n] - start[n])
                           / max(1., targets[n] - start[n])) for n in left)
            self._set("Heating: " + ", ".join(
                "%s %.0f/%.0f C" % ("bed" if n == "heater_bed" else "nozzle",
                                    temps[n], targets[n]) for n in targets),
                prog[0] + (prog[1] - prog[0]) * done)
            if self.reactor.monotonic() > end:
                raise self.printer.command_error(
                    "Heating timed out (%s)" % (", ".join(left),))
            self._pause(1.)
    def _pid_progress(self, name, a, b):
        heater = self._heater(name)
        peaks = getattr(heater.control, 'peaks', None)
        if peaks is None:
            return a
        return a + (b - a) * min(len(peaks), 12) / 12.
    # Steps
    def _step_selfcheck(self, params):
        self.checks = []
        total = 7. + len(self.fans)
        if self._tools() is not None:
            # the tool sensors, and a heater check per hotend after the first
            total += len(self._tools().hotends)
        def add(name, ok, detail, required=True):
            self.checks = self.checks + [{'name': name, 'ok': bool(ok),
                                          'detail': detail,
                                          'required': required}]
            self.progress = len(self.checks) / total
        def try_gcode(name, script, detail, required=True):
            try:
                self._gcode(script)
                add(name, True, detail, required)
            except self.printer.command_error as e:
                if self.abort_requested:
                    raise SetupAborted()
                add(name, False, str(e), required)
        # Boards. Klipper only gets ready with every MCU connected.
        now = self.reactor.monotonic()
        for name, mcu in self.printer.lookup_objects('mcu'):
            add("MCU %s" % (name.split()[-1],), True,
                mcu.get_status(now).get('mcu_version', 'connected'))
        # IFS (another printer: only one that has or needs one)
        self._act("checking")
        ifs = self.printer.lookup_object('ifs', None)
        if not self.kiln or ifs is not None or self.require_ifs \
                or self._ifs_owner():
            self._set("Checking the IFS")
            if ifs is None and self._ifs_owner():
                add("IFS", True, "driven by plugin %s" % (
                    self._ifs_owner(),))
            elif ifs is None:
                add("IFS", False, "not configured", self.require_ifs)
            elif not ifs.get_status(now)['connected']:
                add("IFS", False, ifs.error or "not connected",
                    self.require_ifs)
            else:
                try_gcode("IFS", "IFS_STATUS", "answers, version %s" % (
                    ifs.version,), self.require_ifs)
        # Accelerometer (another printer: only one that has one)
        if not self.kiln or self._accelerometer():
            self._set("Checking the accelerometer")
            if self._batch():
                # No sensor data in file output mode (the query would crash)
                add("Accelerometer", True, "not checked (file output mode)")
            else:
                try_gcode("Accelerometer", "ACCELEROMETER_QUERY", "answers")
        if self.printer.lookup_object('ad5x_weight', None) is not None:
            self._set("Checking the bed strain gauges")
            try_gcode("Bed strain gauges", "WEIGHT_TARE", "tared")
        sensor = self.printer.lookup_object(
            'adc_filament_sensor %s' % (self.filament_sensor,), None)
        if self.kiln:
            self._kiln_sensor_check(add)
        elif sensor is None:
            add("Toolhead filament sensor", False, "not configured")
        elif sensor.value is None:
            add("Toolhead filament sensor", False, "no reading")
        else:
            present = sensor.get_status(now)['filament_detected']
            add("Toolhead filament sensor", True, "%s (%.2f)" % (
                "filament" if present else "empty", sensor.value))
        # Fans, one at a time, check_time each
        for fan in self.fans:
            obj_name = fan if ' ' in fan else 'fan_generic %s' % (fan,)
            if self.kiln and fan == "fan":
                obj_name = "fan"        # the part fan: M106
            obj = self.printer.lookup_object(obj_name, None)
            label = {"fanM106": "Part fan", "pcb_fan": "Board fan"}.get(
                fan, "Part fan" if obj_name == "fan" else fan)
            if obj is None:
                add(label, False, "not configured")
                continue
            self._act("fan_test")
            self._set("%s should spin now (%.0f s)" % (label,
                                                       self.check_time))
            rpm = None
            on, off = ("SET_FAN_SPEED FAN=%s SPEED=1" % (fan,),
                       "SET_FAN_SPEED FAN=%s SPEED=0" % (fan,))
            if obj_name == "fan":
                on, off = "M106 S255", "M106 S0"
            try:
                self._gcode(on)
                self._pause(self.check_time)
                rpm = obj.get_status(self.reactor.monotonic()).get('rpm')
            finally:
                self._gcode_raw(off)
            if rpm is None:
                add(label, True, "ran %.0f s (no speed sensor)"
                    % (self.check_time,), False)
            else:
                add(label, rpm > 0, "%.0f rpm" % (rpm,))
        # Homing (another printer whose Z homes on a probe not calibrated
        # yet: X and Y; the probe step comes next)
        self._act("homing")
        self._set("Homing")
        if self.kiln and not self._z_homeable():
            try_gcode("Homing", "G28 X Y", "X and Y home")
            add("Homing Z", False, "not checked: calibrate the probe first "
                "(probe step)", False)
        else:
            try_gcode("Homing", "G28", "X, Y and Z home")
        # Heaters, together: check_time on, then off; rise measured until
        # check_watch after switching off
        tools = self._tools()
        if tools is not None:
            self._tool_checks(add, tools)
            self._multi_heater_test(add, tools)
            self._selfcheck_end()
            return
        ext, bed = self._heater('extruder'), self._heater('heater_bed')
        t_ext, t_bed = self._temp(ext), self._temp(bed)
        tgt_ext = min(max(self.check_nozzle_temp, t_ext + 40.), 200.)
        tgt_bed = min(max(self.check_bed_temp, t_bed + 15.), 90.)
        max_ext, max_bed = t_ext, t_bed
        start = self.reactor.monotonic()
        self._act("heater_test")
        try:
            self._gcode("SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%g\n"
                        "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=%g"
                        % (tgt_ext, tgt_bed))
            while self.reactor.monotonic() - start < self.check_time:
                max_ext = max(max_ext, self._temp(ext))
                max_bed = max(max_bed, self._temp(bed))
                self._set("Heater test: nozzle %.1f C, bed %.1f C" % (
                    self._temp(ext), self._temp(bed)))
                self._pause(.5)
        finally:
            self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0\n"
                            "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0")
        off = self.reactor.monotonic()
        while self.reactor.monotonic() - off < self.check_watch and (
                max_ext - t_ext < self.nozzle_rise
                or max_bed - t_bed < self.bed_rise):
            max_ext = max(max_ext, self._temp(ext))
            max_bed = max(max_bed, self._temp(bed))
            self._set("Heaters off; nozzle %.1f C, bed %.1f C" % (
                self._temp(ext), self._temp(bed)))
            self._pause(.5)
        if self._batch():
            # Klipper's test mode has no temperatures (tools/test_wizard.sh)
            add("Nozzle heater", True, "not tested (Klipper test mode)")
            add("Bed heater", True, "not tested (Klipper test mode)")
        else:
            add("Nozzle heater", max_ext - t_ext >= self.nozzle_rise,
                "+%.1f C in %.0f s" % (max_ext - t_ext, self.check_time))
            add("Bed heater", max_bed - t_bed >= self.bed_rise,
                "+%.1f C in %.0f s" % (max_bed - t_bed, self.check_time))
        self._selfcheck_end()
    def _selfcheck_end(self):
        failed = [c['name'] for c in self.checks
                  if not c['ok'] and c['required']]
        ok = len([c for c in self.checks if c['ok']])
        self._result("selfcheck", "%d of %d checks OK" % (
            ok, len(self.checks)))
        if failed:
            raise self.printer.command_error(
                "Self-check failed: %s" % (", ".join(failed),))
        self._set("All checks passed", 1.)
    def _tool_checks(self, add, tools):
        """Several tools: the tool changer's sensors agree"""
        changer = getattr(tools, 'changer', None)
        mounted = tools.mounted()
        explain = getattr(changer, 'explain', None)
        detail = explain() if explain is not None else (
            "none in use" if mounted == -1 else "T%d in use" % (mounted,))
        add("Tool sensors", mounted != -2, detail)
    def _multi_heater_test(self, add, tools):
        """Every hotend that may heat now (all of them with idle_heating,
        else the tool in use), at most max_heating at a time, the bed with
        the first group: check_time on, then off, the rise watched until
        check_watch after switching off"""
        pheaters = self.printer.lookup_object('heaters')
        names = list(tools.hotends)
        mounted = tools.mounted()
        may = [n for i, n in enumerate(names)
               if tools.idle_heating or i == mounted]
        size = tools.max_heating or len(may) or 1
        groups = [may[i:i + size] for i in range(0, len(may), size)]
        bed = self._heater('heater_bed')
        results = {}
        self._act("heater_test")
        for gi, group in enumerate(groups or [[]]):
            # Hotends heating up outside the test (a print's idle
            # temperatures, the screen) count against max_heating too
            skip = [names.index(n) for n in group]
            while tools.max_heating and not self._batch() and (
                    tools.heating_up(self.reactor.monotonic(), skip)
                    + len(group) > tools.max_heating):
                self._set("Heater test: waiting for the other hotends to"
                          " finish heating up")
                self._pause(1.)
            heaters = {n: self._heater(n) for n in group}
            if gi == 0:
                heaters['heater_bed'] = bed
            start = {n: self._temp(h) for n, h in heaters.items()}
            peak = dict(start)
            targets = {n: (min(max(self.check_bed_temp, t + 15.), 90.)
                           if n == 'heater_bed' else
                           min(max(self.check_nozzle_temp, t + 40.), 200.))
                       for n, t in start.items()}
            try:
                for n, h in heaters.items():
                    pheaters.set_temperature(h, targets[n])
                on = self.reactor.monotonic()
                while self.reactor.monotonic() - on < self.check_time:
                    self._heater_watch("Heater test", heaters, peak, names)
                    self._pause(.5)
            finally:
                for h in heaters.values():
                    pheaters.set_temperature(h, 0.)
            off = self.reactor.monotonic()
            while self.reactor.monotonic() - off < self.check_watch and any(
                    peak[n] - start[n] < (self.bed_rise if n == 'heater_bed'
                                          else self.nozzle_rise)
                    for n in heaters):
                self._heater_watch("Heaters off", heaters, peak, names)
                self._pause(.5)
            for n in heaters:
                results[n] = peak[n] - start[n]
        for i, n in enumerate(names):
            label = "Nozzle heater T%d" % (i,)
            if n not in may:
                add(label, True, "not tested: only the tool in use heats on"
                    " this printer", False)
            elif self._batch():
                add(label, True, "not tested (Klipper test mode)")
            else:
                add(label, results[n] >= self.nozzle_rise,
                    "+%.1f C in %.0f s" % (results[n], self.check_time))
        if self._batch():
            add("Bed heater", True, "not tested (Klipper test mode)")
        else:
            rise = results['heater_bed']
            add("Bed heater", rise >= self.bed_rise,
                "+%.1f C in %.0f s" % (rise, self.check_time))
    def _heater_watch(self, what, heaters, peak, names):
        """The heater test's peaks and its line on the screen"""
        for n, h in heaters.items():
            peak[n] = max(peak[n], self._temp(h))
        self._set("%s: %s" % (what, ", ".join(
            "%s %.1f C" % ("bed" if n == 'heater_bed'
                           else "T%d" % (names.index(n),), self._temp(h))
            for n, h in heaters.items())))
    def _step_pid(self, params):
        # HEATERS=extruder after a nozzle change (the bed didn't change),
        # bed, or both (default)
        which = str(params.get('HEATERS', 'both') or 'both').lower()
        tools = self._tools()
        if tools is not None:
            self._multi_pid(which, tools)
            return
        heaters = [h for h in (
            ("extruder", "nozzle", self.pid_nozzle),
            ("heater_bed", "bed", self.pid_bed))
            if which == 'both' or h[1] == which or h[0] == which]
        if not heaters:
            raise self.printer.command_error(
                "HEATERS is extruder, bed or both")
        self._home()
        self._to_centre()
        if self._batch():
            # Klipper's test mode: no temperatures, PID_CALIBRATE can't run
            self._result("pid", "not tuned (Klipper test mode)")
            self._set("PID: not tuned in Klipper test mode", 1.)
            return
        results = []
        n = len(heaters)
        for i, (name, label, target) in enumerate(heaters):
            prog = (i / float(n), (i + 1) / float(n))
            self._act("pid_" + label)
            self._set("PID tuning the %s at %.0f C (takes a few minutes)"
                      % (label, target), prog[0])
            fan = self.pid_fan if name == "extruder" else 0.
            self._gcode("M106 S%d" % (round(fan * 255),))
            self.progress_fn = (lambda n=name, p=prog:
                                self._pid_progress(n, p[0], p[1]))
            try:
                self._gcode("PID_CALIBRATE HEATER=%s TARGET=%g" % (
                    name, target))
            finally:
                self.progress_fn = None
                self._gcode_raw("M106 S0")
            vals = self._autosave(name)
            if 'pid_kp' not in vals:
                raise self.printer.command_error(
                    "PID_CALIBRATE gave no result for %s" % (name,))
            results.append("%s Kp=%s Ki=%s Kd=%s" % (
                label, vals['pid_kp'], vals['pid_ki'], vals['pid_kd']))
        self._result("pid", ", ".join(results))
        self.pending_save = True
        self._set("PID values ready to save", 1.)
    def _multi_pid(self, which, tools):
        """Several hotends: HEATERS=both (every hotend, then the bed),
        nozzle (every hotend), bed, or one hotend's name. The hotends with
        pid_tools_gcode (the printer's own, which tunes each tool where it
        must be), else PID_CALIBRATE each where it is."""
        names = list(tools.hotends)
        if which in ('both', 'nozzle'):
            hotends = names
        elif which == 'bed':
            hotends = []
        elif which in names:
            hotends = [which]
        else:
            raise self.printer.command_error(
                "HEATERS is both, nozzle, bed or one of %s"
                % (", ".join(names),))
        bed = which in ('both', 'bed')
        self._home()
        if self._batch():
            self._result("pid", "not tuned (Klipper test mode)")
            self._set("PID: not tuned in Klipper test mode", 1.)
            return
        parts = len(hotends) + bed
        results = []
        if hotends and self.pid_tools_gcode:
            numbers = ",".join(str(names.index(n)) for n in hotends)
            before = {n: self._autosave(n).get('pid_kp') for n in hotends}
            self._act("pid_nozzle")
            self._set("PID tuning %s at %.0f C, one tool at a time (takes a"
                      " few minutes each)" % (
                          ", ".join("T%d" % (names.index(n),)
                                    for n in hotends), self.pid_nozzle), 0.)
            self.progress_fn = lambda: len(
                [n for n in hotends
                 if self._autosave(n).get('pid_kp') != before[n]]) / float(
                     parts)
            try:
                self._gcode(self.pid_tools_gcode.format(
                    target=self.pid_nozzle, tools=numbers))
            finally:
                self.progress_fn = None
        elif hotends:
            mounted = tools.mounted()
            for n in hotends:
                if not tools.idle_heating and names.index(n) != mounted:
                    raise self.printer.command_error(
                        "T%d is not in use and this printer heats only the"
                        " tool in use: set pid_tools_gcode, or tune it on"
                        " the carriage" % (names.index(n),))
            self._to_centre()
            for i, n in enumerate(hotends):
                prog = (i / float(parts), (i + 1) / float(parts))
                self._act("pid_nozzle")
                self._set("PID tuning T%d at %.0f C (takes a few minutes)"
                          % (names.index(n), self.pid_nozzle), prog[0])
                self.progress_fn = (lambda n=n, p=prog:
                                    self._pid_progress(n, p[0], p[1]))
                try:
                    self._gcode("PID_CALIBRATE HEATER=%s TARGET=%g"
                                % (n, self.pid_nozzle))
                finally:
                    self.progress_fn = None
        for n in hotends:
            vals = self._autosave(n)
            if 'pid_kp' not in vals:
                raise self.printer.command_error(
                    "PID tuning gave no result for T%d" % (names.index(n),))
            results.append("T%d Kp=%s Ki=%s Kd=%s" % (
                names.index(n), vals['pid_kp'], vals['pid_ki'],
                vals['pid_kd']))
        if bed:
            prog = (len(hotends) / float(parts), 1.)
            self._act("pid_bed")
            self._set("PID tuning the bed at %.0f C (takes a few minutes)"
                      % (self.pid_bed,), prog[0])
            self.progress_fn = (lambda p=prog: self._pid_progress(
                'heater_bed', p[0], p[1]))
            try:
                self._gcode("PID_CALIBRATE HEATER=heater_bed TARGET=%g"
                            % (self.pid_bed,))
            finally:
                self.progress_fn = None
            vals = self._autosave('heater_bed')
            if 'pid_kp' not in vals:
                raise self.printer.command_error(
                    "PID_CALIBRATE gave no result for the bed")
            results.append("bed Kp=%s Ki=%s Kd=%s" % (
                vals['pid_kp'], vals['pid_ki'], vals['pid_kd']))
        self._result("pid", ", ".join(results))
        self.pending_save = True
        self._set("PID values ready to save", 1.)
    def _step_mesh(self, params):
        keep_bed = int(params.get('KEEP_BED', 0) or 0)
        # Z homed again when already homed: the first probe below runs on it
        self._home(z=True)
        self._to_centre()
        try:
            self._heat_and_wait({'heater_bed': self.mesh_bed,
                                 'extruder': self.mesh_nozzle}, (0., .3))
            # As a print's Z check: tare, probe the front edge, scrub the
            # nozzle along it, then the mesh. Plastic left on the tip
            # squashes a little more at every touch, and the probe's
            # samples then exceed samples_tolerance.
            self._act("cleaning")
            self._set("Cleaning the nozzle on the bed edge", .32)
            # The Z offset from the step before is still applied: clear it for
            # the tap and the scrub, as PRINT_START does (the scrub's height
            # is in the offset's frame)
            self._gcode("G90\n_SET_GCODE_OFFSET Z=0\nG1 Z5 F800\nG1 X60 Y-3 F30000\n"
                        "WEIGHT_TARE\nPROBE")
            self._scrub()
            # Home Z again before the mesh: the scrub runs below contact,
            # and a Z slip there would end up in the saved mesh (the next
            # homed print then starts below the bed). G28 Z only lowers
            # the bed to its switch, away from the nozzle (_HOME_ZXY)
            self._act("homing")
            self._set("Homing Z", .34)
            self._gcode("G28 Z\nG90\nG1 Z5 F%.0f" % (Z_UP_SPEED,))
            self._act("probing")
            self._set("Probing the bed", .35)
            self._gcode("BED_MESH_CALIBRATE PROFILE=default")
        except Exception:
            self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=heater_bed "
                            "TARGET=0")
            raise
        finally:
            self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0")
        if not keep_bed:
            self._gcode("SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0")
        bm = self.printer.lookup_object('bed_mesh').get_status(
            self.reactor.monotonic())
        points = [z for row in bm.get('probed_matrix') or [] for z in row]
        rows = bm.get('probed_matrix') or [[]]
        if points:
            self._result("mesh", "%dx%d points, range %.3f mm" % (
                len(rows[0]), len(rows), max(points) - min(points)))
        else:
            self._result("mesh", "done")
        self.pending_save = True
        self._set("Bed mesh ready to save", 1.)
    def _scrub(self):
        """_CHECK_Z_SCRUB's moves: along the bed's front edge just above
        where the probe (at X60 Y-3) fired, part fan on."""
        probe = self.printer.lookup_object('probe', None)
        if probe is None:
            return
        lp = probe.get_status(self.reactor.monotonic()).get(
            'last_probe_position')
        if lp is None:
            return
        z = lp.z + float(self._settings('probe').get('z_offset', 0.))
        logging.info("ad5x_setup: scrub: probe at %.3f, z_offset %.3f, "
                     "height %.3f", lp.z, float(
                         self._settings('probe').get('z_offset', 0.)), z)
        self._gcode("G90\nM106 S255\nG1 Z%.3f F1000\nG1 X130 F1200\n"
                    "G1 X150 F1200\nG1 Z%.3f F1000\nM106 S0\nG1 Z5 F6000"
                    % (z + .3, z + .1))
    def _step_shaper(self, params):
        try:
            import numpy  # noqa: F401  (SHAPER_CALIBRATE needs it)
        except ImportError:
            raise self.printer.command_error(
                "Vibration calibration needs numpy, which this system image "
                "doesn't have")
        self._home()
        for i, axis in enumerate("XY"):
            self._act("shaper_" + axis.lower())
            self._set("Measuring vibrations on %s (the printer buzzes)"
                      % (axis,), .05 + .45 * i)
            self._gcode("SHAPER_CALIBRATE AXIS=%s" % (axis,))
        vals = self._autosave('input_shaper')
        res = ["%s %s %.1f Hz" % (axis.upper(), vals['shaper_type_' + axis],
                                  float(vals['shaper_freq_' + axis]))
               for axis in "xy" if 'shaper_type_' + axis in vals]
        self._result("shaper", ", ".join(res) or "done")
        self.pending_save = True
        self._set("Input shaper ready to save", 1.)
    def _ifs_owner(self):
        """The plugin that drives the IFS instead of Kiln's [ifs] module
        (plugin.json owns_ifs), or ""."""
        plugins = self.printer.lookup_object(
            'kiln_plugins' if self.kiln else 'ad5x_plugins', None)
        return getattr(plugins, 'ifs_owner', "")
    def _find_head(self, ifs):
        """The toolhead holds filament from a slot Kiln doesn't know:
        IFS_FIND_HEAD_SLOT finds it and unloads it. Returns the slot.
        Failing, the step fails with prompt pick_slot (the user names the
        slot: the find can't tell on this printer, or a strand sits in the
        tube) or head_unknown (no slot cleared the sensor: pull it out by
        hand)."""
        self._act("finding_slot")
        self._set("Finding the slot in the toolhead: a short pull of each "
                  "slot with filament")
        try:
            self._gcode("IFS_FIND_HEAD_SLOT")
        except self.printer.command_error as e:
            if not self.abort_requested:
                result = getattr(ifs, 'find_result', "")
                if result in ("pick", "tube"):
                    self.prompt = "pick_slot"
                elif result == "none" or "by hand" in str(e):
                    self.prompt = "head_unknown"
            raise
        slot = getattr(ifs, 'head_found', 0)
        if not slot:
            self.prompt = "head_unknown"
            raise self.printer.command_error(
                "The toolhead holds filament from an unknown slot: pull it "
                "out by hand (cut the tip first), then Retry")
        self.head_slot, self.head_how = slot, "found"
        return slot
    def _tube_check(self, ifs):
        """A strand of an unknown slot in the tube above the toolhead
        sensor: nothing may load before the user names the slot."""
        if getattr(ifs, 'tube_blocked', False):
            self.prompt = "pick_slot"
            raise self.printer.command_error(
                "Filament from an unknown slot sits in the tube above the "
                "toolhead sensor: choose its slot (Filament step), or pull "
                "it out by hand and choose 'empty'")
    def _present_slots(self, ifs):
        st = ifs.get_status(self.reactor.monotonic())
        return st.get('loaded_channels') or []
    def _step_filament(self, params):
        """Slot materials (MATERIAL_<n>=, IFS_SET_MATERIAL) and the slot in
        the toolhead: HEAD=<n> says which, HEAD=AUTO (default) takes the
        one Kiln knows or finds it (IFS_FIND_HEAD_SLOT, which also unloads
        it; the Z offset step loads it again), HEAD=0 says it's empty."""
        ifs = self.printer.lookup_object('ifs', None)
        if ifs is None and self._ifs_owner():
            self._result("filament", "skipped: plugin %s drives the IFS"
                         % (self._ifs_owner(),))
            self._set("Filament step skipped", 1.)
            return
        if ifs is None:
            raise self.printer.command_error("No IFS configured")
        mats = {}
        for n in getattr(ifs, 'channels', (1, 2, 3, 4)):
            val = params.get('MATERIAL_%d' % (n,))
            if val is None:
                continue
            val = str(val).strip()
            if val and val != "?" and not MATERIAL_RE.match(val):
                raise self.printer.command_error(
                    "MATERIAL_%d: '%s' is not a material name" % (n, val))
            mats[n] = "" if val == "?" else val.upper()
        head = str(params.get('HEAD', 'AUTO') or 'AUTO').strip().upper()
        chans = getattr(ifs, 'channels', (1, 2, 3, 4))
        if head not in ('AUTO', 'KEEP', '0') + tuple(str(c) for c in chans):
            raise self.printer.command_error(
                "HEAD is 1-%d, 0 (empty), KEEP or AUTO" % (chans[-1],))
        self._act("setting_materials")
        for n, val in sorted(mats.items()):
            self._set("Slot %d: %s" % (n, val or "no material"), .05)
            self._gcode("IFS_SET_MATERIAL SLOT=%d TYPE=%s" % (n, val))
        filled = self._head_full(ifs)
        blocked = getattr(ifs, 'tube_blocked', False)
        if head == '0':
            if filled:
                raise self.printer.command_error(
                    "HEAD=0, but the toolhead sensor sees filament")
            if blocked or getattr(ifs, 'find_open', False):
                # Pulled out by hand: nothing in the toolhead or the tube
                self._gcode("IFS_SET_CHANNEL CHANNEL=0")
            self.head_slot, self.head_how = 0, ""
        elif head == 'KEEP':
            # Filament the IFS doesn't feed (or not known): used as it is
            # by the Z offset step; the IFS tuning needs it out
            self.head_slot, self.head_how = 0, "keep"
        elif head != 'AUTO':
            slot = int(head)
            if blocked:
                # The strand in the tube is this slot's: pull it back
                self._home()
                self._act("unloading", slot)
                self._gcode("IFS_FIND_HEAD_SLOT SLOT=%d" % (slot,))
                self.head_slot, self.head_how = slot, "found"
            else:
                if filled is False:
                    raise self.printer.command_error(
                        "HEAD=%d, but the toolhead sensor sees no filament"
                        % (slot,))
                if (ifs.channel != slot or getattr(ifs, 'find_open', False)
                        or getattr(ifs, 'channel_source', "") == "adopted"):
                    self._gcode("IFS_SET_CHANNEL CHANNEL=%d" % (slot,))
                self.head_slot, self.head_how = slot, "user"
        elif blocked:
            self._tube_check(ifs)
        elif filled and self._known_channel(ifs):
            self.head_slot, self.head_how = ifs.channel, "loaded"
        elif filled and not self._present_slots(ifs):
            # No slot has filament at the IFS: nothing to find it with
            self.head_slot, self.head_how = 0, "keep"
        elif filled:
            self._home()
            self.progress = .1
            self._find_head(ifs)
        elif not (self.head_slot and self.head_how == "found"):
            if (filled is False and not ifs.channel
                    and getattr(ifs, 'find_open', False)):
                # Pulled out by hand after a find that didn't end
                self._gcode("IFS_SET_CHANNEL CHANNEL=0")
            self.head_slot, self.head_how = 0, ""
        st = self._filament_status() or {}
        present = st.get('present') or []
        names = st.get('materials') or {}
        slots = ", ".join("%d %s" % (c, names.get(str(c)) or "?")
                          for c in present) or "none"
        where = {"loaded": "slot %d", "user": "slot %d (set)",
                 "found": "slot %d (found, unloaded)"}.get(
                     st.get('head_source'), "")
        where = (where % (st.get('head'),) if where
                 else st.get('head_source') or "empty")
        if st.get('head_source') == "kept":
            where = "filament kept as it is"
        self._result("filament", "slots with filament: %s; toolhead: %s"
                     % (slots, where))
        self._set("Filament: toolhead %s" % (where,), 1.)
    def _step_ifs(self, params):
        ifs = self.printer.lookup_object('ifs', None)
        if ifs is None and self._ifs_owner():
            # Its own tuning, not IFS_TUNE
            self._result("ifs", "skipped: plugin %s drives the IFS"
                         % (self._ifs_owner(),))
            self._set("IFS step skipped", 1.)
            return
        if ifs is None:
            raise self.printer.command_error("No IFS configured")
        args = "".join(" %s=%s" % (k, params[k]) for k in ("TUBE", "CHANNEL")
                       if params.get(k))
        self._home()
        # Filament in the toolhead from a slot Kiln doesn't know (loaded by
        # the stock firmware before the install, or after a restart): find
        # and unload it first; IFS_TUNE needs the toolhead empty then. A
        # known slot (Kiln loaded it or the user named it) stays: IFS_TUNE
        # measures its unload. One only adopted at startup is found too.
        self._tube_check(ifs)
        if self._head_full(ifs) and not self._known_channel(ifs):
            if self.head_how == "keep" or not self._present_slots(ifs):
                raise self.printer.command_error(
                    "The toolhead holds filament the IFS doesn't feed: the "
                    "IFS tuning needs it out. Pull it out by hand, or skip "
                    "this step")
            self._find_head(ifs)
        self._act("tuning_ifs")
        self._set("Tuning the IFS (QuickSwap-like)", 0.)
        def progress():
            if ifs.tune_message:
                self.message = "IFS: " + ifs.tune_message
            return ifs.tune_progress or 0.
        self.progress_fn = progress
        try:
            self._gcode("IFS_TUNE" + args)
        finally:
            self.progress_fn = None
        self._result("ifs", ifs._tune_summary())
        self._set("IFS tuned", 1.)
    def _start_action(self, eventtime):
        """The Z offset step's PRINT_START: its status line (M117) as an
        action."""
        ds = self.printer.lookup_object('display_status', None)
        msg = ""
        if ds is not None:
            msg = ds.get_status(eventtime).get('message') or ""
        for prefix, action in START_ACTIONS:
            if msg.startswith(prefix):
                return action
        return "preparing"
    def _step_zoffset(self, params):
        zo = self._variables().get('zoffset')
        # No saved value: abort puts zero back, not the patch's start offset
        self.z_saved = dict(zo) if isinstance(zo, dict) else {'z': 0.}
        self.z_deltas = []
        self.z_accept = self.z_reprint = False
        self.z_patched = False
        self.zoffset_plan = None
        ifs = self.printer.lookup_object('ifs', None)
        keep = str(params.get('HEAD', '') or '').strip().upper() == 'KEEP' \
            or self.head_how == "keep"
        if ifs is not None:
            self._tube_check(ifs)
        full = self._head_full(ifs)
        empty = full is False
        chan = self._known_channel(ifs) if not empty else 0
        if (ifs is not None and full and not chan and not keep
                and self._present_slots(ifs)):
            # Filament from a slot Kiln doesn't know: find and unload it,
            # then load it the normal way (purged, its material known).
            # HEAD=KEEP, or no slot with filament at the IFS: print with
            # it as it is. The find heats: the plan is out before, its slot
            # not known yet
            self._plan(params, ifs, 0)
            self._home()
            empty, chan = True, self._find_head(ifs)
        elif empty:
            chan = self._patch_slot()
            if not chan and self._ifs_owner():
                # Not Kiln's IFS slots: the plugin loads its own way
                raise self.printer.command_error(
                    "No filament in the toolhead: load it with plugin %s "
                    "first" % (self._ifs_owner(),))
            if not chan:
                raise self.printer.command_error(
                    "No filament in the toolhead: load a slot first")
        nozzle, bed = self._plan(params, ifs, chan)
        if empty:
            # The IFS step leaves the head empty: load the slot it cut out.
            # IFS_LOAD refuses an unhomed printer: home first (an abort's
            # M84 or the idle timeout unhomes it between steps)
            self._home()
            self._act("loading", chan)
            self._set("Loading slot %d" % (chan,), .02)
            self._gcode("IFS_LOAD SLOT=%d" % (chan,))
        # PRINT_START applies the saved offset (and its prime line prints
        # with it): save the fresh start for it; abort puts z_saved back
        start_z = self.patch_start_z
        if params.get('ESTIMATE') and str(params['ESTIMATE']).strip() not in (
                '', '0'):
            self._act("estimating")
            start_z = self._estimate_start(nozzle)
        self._gcode('SAVE_VARIABLE VARIABLE=zoffset VALUE="%r"'
                    % ({'z': round(start_z, 4)},))
        self._set("Preparing like a print: home, heat to %.0f/%.0f C, "
                  "clean the nozzle, check Z" % (nozzle, bed), .05)
        # LEVEL=0: the centre Z check only. A mesh here probed the whole bed
        # (adaptive without exclude_object labels), which the test patch doesn't need.
        self._act("preparing")
        self.action_fn = self._start_action
        try:
            self._gcode("PRINT_START BED=%g EXTRUDER=%g LEVEL=0"
                        % (bed, nozzle))
        finally:
            self.action_fn = None
        self.z_start = self._zoffset()
        index = 0
        while True:
            self.state = "waiting_user"
            self._act("printing_patch", index + 1)
            self._set("Test patch %d: press Closer until the lines touch and "
                      "flatten. Gaps or lifted edges: Closer. Squashed, "
                      "torn lines: Away" % (index + 1,), .5)
            self.z_patched = True
            self._guard_start()
            try:
                for line in self._patch_gcode(index):
                    self._apply_z_deltas()
                    self._gcode(line)
                if self.guard_on:
                    # The last lines are still queued: watched until done
                    self._gcode("M400")
            finally:
                self._guard_stop()
            self._act("waiting")
            self._set("Check the patch: adjust and print another, or accept",
                      .9)
            end = self.reactor.monotonic() + self.user_timeout
            while not (self.z_accept or self.z_reprint):
                self._apply_z_deltas()
                if self.reactor.monotonic() > end:
                    self._set("No answer for %.0f min: keeping the offset"
                              % (self.user_timeout / 60.,))
                    break
                self._pause(.1)
            self._apply_z_deltas()
            if not self.z_reprint:
                break
            self.z_reprint = False
            index += 1
        # Keep it: SET_GCODE_OFFSET (ad5x.cfg's wrapper) saves zoffset
        self.state = "running"
        self._act("saving")
        self._gcode("SET_GCODE_OFFSET Z=%.4f" % (self._zoffset(),))
        self._gcode("PRINT_END")
        # Saved: an abort from here on keeps it
        self.z_saved = None
        saved = self._saved_zoffset()
        self._result("zoffset", "Z offset %.3f mm" % (
            saved if saved is not None else self._zoffset(),))
        self._clear_bed()
    # Patch guard: the nozzle pressing into the bed (after a Z slip, a bad
    # mesh) stops the step as an abort does. ad5x_weight is Kiln's own
    # module (plugin API 1.10 reading); the nozzle-guard plugin only arms
    # in a print, which the wizard's PRINT_START is not.
    def _guard_start(self):
        self.guard_on = self.guard_started = False
        self.guard_count, self.guard_peak = 0, 0.
        weight = self.printer.lookup_object('ad5x_weight', None)
        if (not self.guard_force or weight is None
                or not hasattr(weight, 'monitor_start')):
            return
        st = weight.get_status(self.reactor.monotonic())
        if not st.get('connected'):
            logging.info("ad5x_setup: patch guard off: no bed weighing board")
            return
        # The prime line may still be printing: the baseline starts from a
        # still nozzle
        self._gcode("M400")
        if not st.get('monitor'):
            weight.monitor_start()
            self.guard_started = True
        weight.monitor_rebase()
        self.guard_on = True
        logging.info("ad5x_setup: patch guard on, limit %.0f g, %d readings",
                     self.guard_force, self.guard_samples)
    def _guard_stop(self):
        if self.guard_on:
            logging.info("ad5x_setup: patch guard: largest push %.0f g "
                         "(limit %.0f g)", self.guard_peak, self.guard_force)
        self.guard_on = False
        if self.guard_started:
            self.guard_started = False
            weight = self.printer.lookup_object('ad5x_weight', None)
            if weight is not None:
                weight.monitor_stop()
    def _guard_sample(self, eventtime, raw, force):
        if not self.guard_on:
            return
        self.guard_peak = max(self.guard_peak, abs(force))
        if abs(force) < self.guard_force:
            self.guard_count = 0
            return
        self.guard_count += 1
        if self.guard_count < self.guard_samples:
            return
        self.guard_on = False
        self.guard_hit = ("The nozzle pressed into the bed: stopped. Re-run "
                          "the Bed mesh step, then the Z offset step")
        logging.warning("ad5x_setup: patch guard: push of %.0f g (limit %.0f"
                        " g), %d readings: stopping the step", force,
                        self.guard_force, self.guard_samples)
        self.gcode.respond_raw("!! Z offset test patch: the bed felt %.0f g "
                               "(limit %.0f g). %s" % (
                                   abs(force), self.guard_force,
                                   self.guard_hit))
        # As ACTION=abort: heaters off now, the step stops after the
        # current line (the moves already queued, about 2 s, still run),
        # then parks, lifted, with the saved Z offset back
        self._abort()
    def _clear_bed(self):
        """After printing on the bed: wait until the user has taken the test
        print off (ACTION=accept), so the next step doesn't probe or print
        on it. The heaters are off by now. After user_timeout the step ends
        anyway (WAIT=1 holds the console until then), saying so. An abort
        here ends the step as done (what it printed for is saved)."""
        self.z_accept = False
        self.prompt = "clear_bed"
        self.state = "waiting_user"
        self._act("waiting")
        self._set("Remove the test print from the bed, then continue", .95)
        end = self.reactor.monotonic() + self.user_timeout
        try:
            while not self.z_accept:
                if self.reactor.monotonic() > end:
                    self.prompt = None
                    self.state = "running"
                    self._set("Saved. No answer for %.0f min: remove the "
                              "test print from the bed before the next step"
                              % (self.user_timeout / 60.,), 1.)
                    return
                self._pause(.1)
        except SetupAborted:
            self._set("Saved; remove the test print from the bed before the "
                      "next step")
            self.prompt = None
            self.state = "running"
            return
        self.prompt = None
        self.state = "running"
        self._set("Z offset saved", 1.)
    def _plan(self, params, ifs, chan):
        """Patch temperatures (nozzle, bed) from MATERIAL=, else slot chan's
        material, else PLA (a guess); EXTRUDER=/BED= override them.
        Published as printer.ad5x_setup.zoffset_plan before anything
        heats (before a find with chan 0, again once it found the
        slot)."""
        mat, source = params.get('MATERIAL'), "param"
        if not mat and ifs is not None and chan:
            mat, source = ifs.materials[chan - 1].get('type'), "slot"
        if not mat:
            mat, source = "PLA", "guess"
        mat = str(mat).upper()
        known = mat in PATCH_TEMPS
        nozzle, bed = PATCH_TEMPS.get(mat, PATCH_TEMPS["PLA"])
        if not known:
            source = "guess"
        nozzle = float(params.get('EXTRUDER') or nozzle)
        bed = float(params.get('BED') or bed)
        self.zoffset_plan = {'slot': chan, 'material': mat, 'nozzle': nozzle,
                             'bed': bed, 'guess': source == "guess",
                             'source': source}
        logging.info("ad5x_setup: zoffset plan %s", self.zoffset_plan)
        return nozzle, bed
    def _patch_slot(self):
        """Slot to load for the patch: the one this wizard run found or was
        told was in the toolhead, else the one IFS_TUNE unloaded, else T0's,
        else the first with filament (if the IFS has filament there)."""
        ifs = self.printer.lookup_object('ifs', None)
        if ifs is None:
            return 0
        st = ifs.get_status(self.reactor.monotonic())
        loaded = st.get('loaded_channels') or []
        for chan in (self.head_slot, getattr(ifs, 'tune_unloaded', 0),
                     st.get('tool_map', {}).get('0', 0)):
            if chan and chan in loaded:
                return chan
        return loaded[0] if loaded else 0
    def _apply_z_deltas(self):
        while self.z_deltas:
            delta, self.z_deltas = self.z_deltas[0], self.z_deltas[1:]
            self._gcode("SET_GCODE_OFFSET Z_ADJUST=%.4f MOVE=1" % (delta,))
            self._set("Z offset %.3f mm" % (self._zoffset(),))
    def _patch_gcode(self, index):
        """One layer, patch_size square, lines along X, beside the last
        patch; a prime line in front of it. Ends lifted, parked behind."""
        ext = self._settings('extruder')
        nozzle = float(ext.get('nozzle_diameter', .4))
        fil = float(ext.get('filament_diameter', 1.75))
        h = round(min(.3, max(.2, nozzle * .5)), 2)
        w = round(nozzle * 1.125, 3)
        # Extruded line cross-section (rectangle with round ends)
        e_mm = ((w - h) * h + math.pi * (h / 2.) ** 2) / (
            math.pi * (fil / 2.) ** 2)
        dx, dy = PATCH_SPOTS[index % len(PATCH_SPOTS)]
        cx, cy = self.patch_center[0] + dx, self.patch_center[1] + dy
        size, f = self.patch_size, self.patch_speed
        x0, x1, y0 = cx - size / 2., cx + size / 2., cy - size / 2.
        lines = ["G90", "M83", "G1 Z5 F1200",
                 "G1 X%.2f Y%.2f F12000" % (x0, y0 - 5.),
                 "G1 Z%.2f F600" % (h,), "G1 E3 F300",
                 "G1 X%.2f E%.4f F%.0f" % (x1, size * e_mm * 1.5, f / 2.),
                 "G1 Y%.2f F%.0f" % (y0, f)]
        for i in range(int(size / w) + 1):
            if i:
                lines.append("G1 Y%.3f E%.5f F%.0f" % (
                    y0 + i * w, w * e_mm, f))
            lines.append("G1 X%.2f E%.5f F%.0f" % (
                x0 if i % 2 == 0 else x1, size * e_mm, f))
        lines += ["G1 E-1 F1800", "G1 Z%.2f F600" % (h + 10.),
                  "G1 X%.2f Y%.2f F12000" % (self.patch_center[0],
                                             self.patch_park_y)]
        return lines
    def _estimate_start(self, nozzle):
        """Z offset from the load cells (Z_OFFSET_ESTIMATE, ad5x_zestimate):
        only when zoffset_estimate is on. The nozzle is hot first, as the
        estimate expects; the test patch then checks the result."""
        if not self.estimate_enabled:
            raise self.printer.command_error(
                "The Z offset estimate is off (zoffset_estimate: 1 in "
                "local.cfg, [ad5x_setup], once checked on this printer)")
        est = self.printer.lookup_object('ad5x_zestimate', None)
        if est is None:
            raise self.printer.command_error(
                "The Z offset estimate isn't in this image")
        # Z_OFFSET_ESTIMATE refuses an unhomed printer
        self._home()
        self._set("Heating the nozzle for the estimate", .02)
        self._heat_and_wait({'extruder': nozzle}, (0., .05))
        self._set("Estimating the Z offset from the bed load cells", .06)
        self._gcode("Z_OFFSET_ESTIMATE")
        val = est.get_status(self.reactor.monotonic()).get('estimate')
        if val is None:
            raise self.printer.command_error(
                "The estimate gave no result: use the test patch")
        self._result("estimate", "%.3f mm" % (val,))
        self._gcode("G1 Z10 F3000")
        self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0")
        return float(val)
    def _step_trash(self, params):
        """The purge box (trash bin): move there and check the nozzle is over
        it. TRASH_OFFSET X= Y= moves it (typed in the console for now);
        accept when it's right."""
        self._home()
        self.z_accept = False
        self._act("moving")
        self._gcode("_TRASH_CHECK")
        self._act("waiting")
        self.state = "waiting_user"
        self._set("Is the nozzle over the purge box? If not, TRASH_OFFSET "
                  "X= Y=; then accept", .9)
        end = self.reactor.monotonic() + self.user_timeout
        while not self.z_accept:
            if self.reactor.monotonic() > end:
                self._set("No answer: keeping the purge box where it is")
                break
            self._pause(.1)
        self.state = "running"
        self._gcode("G1 Z10 F3000")
        self._result("trash", "box at X%.1f Y%.1f" % self._purge_box_pos())
        self._set("Purge box checked", 1.)
    def _purge_box_pos(self):
        """(x, y) of the purge box as the macro _PURGE_BOX_POS (ad5x.cfg)
        holds it, the spot _TRASH_CHECK moved to: X 52.5 / Y 229 plus
        variables.cfg trash_offset (TRASH_OFFSET), else unit.cfg. Its
        variables are read, not the lookup made again: it runs at Klipper's
        start and after every TRASH_OFFSET, also one typed during the step.
        Without the macro (not in this config): the factory spot."""
        box = self.printer.lookup_object('gcode_macro _PURGE_BOX_POS', None)
        if box is None:
            return 52.5, 229.
        v = box.get_status(self.reactor.monotonic())
        return float(v.get('x', 52.5)), float(v.get('y', 229.))
    def _step_soak(self, params):
        """Bed heat soak calibration (BED_SOAK_CALIBRATE at 60 C, about 15
        minutes). Optional; starts from a cold bed, as the command requires.
        The Z offset step heats the bed, so a warm bed is cooled first (the
        heater off), not refused."""
        bed = self._heater('heater_bed')
        if self._temp(bed) > 40. and not int(params.get('FORCE', 0) or 0):
            self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0")
            end = self.reactor.monotonic() + self.heat_timeout
            self._act("cooling")
            while self._temp(bed) > 40.:
                self._set("Waiting for the bed to cool below 40 C (now %.0f C)"
                          % (self._temp(bed),), 0.)
                if self.reactor.monotonic() > end:
                    raise self.printer.command_error(
                        "The bed did not cool below 40 C in time")
                self._pause(1.)
        self._act("soak")
        self._set("Bed soak calibration at 60 C (about 15 minutes)", .05)
        self._gcode("BED_SOAK_CALIBRATE BED=60")
        self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0")
        self._result("soak", "calibrated at 60 C")
        self._set("Bed soak calibrated", 1.)
    def _step_summary(self, params):
        """Nothing to run: the results so far, for review before Save."""
        done = [k for k in self.results if k != "summary"]
        self._result("summary", "%d step(s) done" % (len(done),))
        self._set("Review the results, then Save", 1.)
    def _step_finish(self, params):
        cf = self.printer.lookup_object('configfile')
        moved = {s: self._autosave(s) for s in self.tuning_sections}
        moved = {s: v for s, v in moved.items() if v}
        self._act("saving")
        if moved:
            self._set("Writing %s" % (os.path.basename(self.tuning_file),), .3)
            self._write_tuning(moved)
            for section in moved:
                cf.remove_section(section)
            warn = self._overridden(moved)
        else:
            warn = []
        fc = cf.autosave.fileconfig
        to_save = fc is not None and bool(fc.sections())
        if not moved and not to_save:
            self.pending_save = False
            self._result("finish", "nothing to save")
            self._set("Nothing to save", 1.)
            return
        note = "Saved; Klipper restarts"
        if warn:
            note += ". Not in effect, overridden by: " + "; ".join(warn)
        self._result("finish", note)
        self.pending_save = False
        self.state = "done"
        self._set(note, 1.)
        self._persist(True)
        # Both restart Klipper; the screen reconnects (state comes back
        # from variables.cfg: step finish, done)
        self._gcode("SAVE_CONFIG" if to_save else "RESTART")
    cmd_SAVE_CONFIG_help = ("Save calibration results; ad5x.cfg's values go "
                            "to the tuning file, a probe z_offset to the "
                            "saved Z offset")
    def cmd_SAVE_CONFIG(self, gcmd):
        """Klipper's SAVE_CONFIG refuses options an included file sets
        ("conflicts with included value"): ad5x.cfg's PID, input shaper
        and [probe] z_offset. PID_CALIBRATE / SHAPER_CALIBRATE results go
        to tuning_file (as the wizard's finish step does). A probe
        z_offset from PROBE_CALIBRATE or Z_OFFSET_APPLY_PROBE becomes the
        print Z offset (variables.cfg zoffset), which this system uses
        instead (probe z_offset stays ad5x.cfg's): the same first layer,
        offset = old z_offset - new z_offset."""
        cf = self.printer.lookup_object('configfile')
        # The AD5X only: another printer keeps its probe's z_offset
        probe = {} if self.kiln else self._autosave('probe')
        if 'z_offset' in probe:
            old = float(self._settings('probe').get('z_offset', 0.))
            z = round(old - float(probe.pop('z_offset')), 4)
            cf.remove_section('probe')
            for opt, val in probe.items():
                cf.set('probe', opt, val)
            self.gcode.run_script_from_command(
                'SAVE_VARIABLE VARIABLE=zoffset VALUE="%r"\n'
                '_SET_GCODE_OFFSET Z=%.4f' % ({'z': z}, z))
            gcmd.respond_info("Z offset saved: %.3f mm (the print Z offset; "
                              "[probe] z_offset stays %.3f)" % (z, old))
        moved = {s: self._autosave(s) for s in self.tuning_sections}
        moved = {s: v for s, v in moved.items() if v}
        if moved:
            self._write_tuning(moved)
            for section in moved:
                cf.remove_section(section)
            msg = "%s saved to %s" % (", ".join(sorted(moved)),
                                      os.path.basename(self.tuning_file))
            warn = self._overridden(moved)
            if warn:
                msg += "; not in effect, overridden by: " + "; ".join(warn)
            gcmd.respond_info(msg)
        fc = cf.autosave.fileconfig
        if fc is not None and fc.sections():
            self.save_config(gcmd)
        elif moved:
            self.gcode.run_script_from_command("RESTART")
    def _write_tuning(self, moved):
        """Merge moved {section: {option: value}} into tuning_file."""
        sections = {}
        order = []
        try:
            with open(self.tuning_file) as f:
                section = None
                for line in f:
                    line = line.split('#', 1)[0].strip()
                    m = re.match(r"^\[([^]]+)\]$", line)
                    if m:
                        section = m.group(1).strip()
                        if section not in sections:
                            sections[section] = {}
                            order.append(section)
                    elif section and re.match(r"^[^:=]+[:=]", line):
                        key, val = re.split(r"[:=]", line, maxsplit=1)
                        sections[section][key.strip()] = val.strip()
        except OSError:
            pass
        for section, opts in moved.items():
            if section not in sections:
                sections[section] = {}
                order.append(section)
            sections[section].update(opts)
        if self.kiln:
            out = ["# Calibration results SAVE_CONFIG can't write into",
                   "# printer.cfg (a read-only included file sets them), from",
                   "# the setup wizard or SAVE_CONFIG ([kiln_setup]",
                   "# tuning_sections). Rewritten by the next save; delete a",
                   "# section to go back to the included file's values.", ""]
        else:
            out = ["# Calibration results of the AD5X setup wizard",
                   "# (SETUP_WIZARD_STEP STEP=finish). Included after the "
                   "system",
                   "# defaults (ad5x.cfg)",
                   "# and before unit.cfg/local.cfg, which still win. "
                   "Rewritten by",
                   "# the next wizard run; delete a section to go back to the",
                   "# defaults.", ""]
        for section in order:
            out.append("[%s]" % (section,))
            out += ["%s: %s" % kv for kv in sorted(sections[section].items())]
            out.append("")
        tmp = self.tuning_file + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write("\n".join(out))
            os.rename(tmp, self.tuning_file)
        except OSError as e:
            raise self.printer.command_error("Can't write %s: %s" % (
                self.tuning_file, e))
    def _overridden(self, moved):
        """Options in the printer's own config files (printer.cfg,
        unit.cfg, local.cfg) that would hide a moved value."""
        cfgdir = os.path.dirname(self.printer.get_start_args()['config_file'])
        found = []
        for name in ("printer.cfg", "unit.cfg", "local.cfg"):
            section = None
            try:
                with open(os.path.join(cfgdir, name)) as f:
                    lines = f.read().split("#*# <-")[0].splitlines()
            except OSError:
                continue
            for line in lines:
                line = line.split('#', 1)[0].rstrip()
                m = re.match(r"^\[([^]]+)\]$", line.strip())
                if m:
                    section = m.group(1).strip()
                    continue
                m = re.match(r"^([A-Za-z0-9_]+)\s*[:=]", line)
                if m and section in moved \
                        and m.group(1).lower() in moved[section]:
                    found.append("%s [%s] %s" % (name, section,
                                                 m.group(1).lower()))
        return found
    # Other printers ([kiln_setup]): the steps their hardware has, and their
    # own versions of the probe, mesh and Z offset steps (_kstep_*). The
    # self-check, PID, shaper, summary and finish are the AD5X's, with
    # [kiln_setup]'s defaults; the IFS steps come only with Kiln's IFS
    # module.
    STEP_LABELS = {
        "selfcheck": "Self-check", "nozzle": "Nozzle size",
        "probe": "Probe calibration",
        "pid": "PID tune", "mesh": "Bed mesh",
        "shaper": "Vibration compensation", "filament": "Filament",
        "ifs": "IFS tuning", "trash": "Purge box check",
        "zoffset": "Z offset (first layer)", "soak": "Bed soak calibration",
        "summary": "Summary", "finish": "Save (Klipper restarts)"}
    def _kiln_options(self, config):
        # Mesh step: a command of the printer's own (its print start's
        # mesh hook, so the wizard's mesh has a print's Z reference, and a
        # probe plugin's way of meshing), else BED_MESH_CALIBRATE
        self.mesh_gcode = config.get('mesh_gcode', '')
        # PID step on a printer with several hotends ([kiln_tools]): the
        # printer's own command that tunes the hotends where they must be
        # tuned ({target}: the temperature, {tools}: their numbers, as
        # "0,1,2,3"; the Creator 5's TOOLS_PID_CALIBRATE picks each tool
        # up). Empty: PID_CALIBRATE each hotend where it is.
        self.pid_tools_gcode = config.get('pid_tools_gcode', '')
        # place_height (mm): the nozzle is put this far above the bed by
        # hand before a probe Z can't home on yet is calibrated
        # (place_nozzle)
        self.place_height = config.getfloat('place_height', 20., above=5.)
        # Read and not used since the Eddy's probe step left Kiln's core
        # for the kiln-eddy plugin (plugin API 1.23): an older setup.cfg
        # or printer.cfg that sets them still loads
        for opt in ('mesh_scan_speed', 'tap_nozzle_temp'):
            config.get(opt, None)
        # Z offset step: the print start it runs ({bed}, {nozzle}: the
        # patch's temperatures), the command that keeps the offset found,
        # the print end, and the variables.cfg value the status shows as
        # the saved offset ("" none)
        self.start_gcode = config.get(
            'start_gcode', 'PRINT_START BED={bed:g} EXTRUDER={nozzle:g} '
            'BED_MESH=none')
        self.zoffset_save_gcode = config.get('zoffset_save_gcode',
                                             'Z_OFFSET_APPLY_PROBE')
        self.end_gcode = config.get('end_gcode', 'PRINT_END')
        self.zoffset_variable = config.get('zoffset_variable', '')
        # Runtime
        self.menu = False           # the wizard prompt was asked for
        self.echoed = ""            # the last message sent to the console
        self.probe_queue = []       # paper test: TESTZ lines to send
        self.z_before = None        # Z offset step: the offset to put back
    def _kiln_connect(self):
        self.connected = True
        self.steps = self._kiln_steps()
        th = self.printer.lookup_object('toolhead', None)
        if th is None or (self.patch_center is not None
                          and self.patch_park_y is not None):
            return
        # (the kinematics' limits: toolhead.get_status needs the MCU's
        # clock, not synced yet at connect)
        st = th.get_kinematics().get_status(self.reactor.monotonic())
        lo, hi = st['axis_minimum'], st['axis_maximum']
        if self.patch_center is None:
            self.patch_center = ((lo.x + hi.x) / 2., (lo.y + hi.y) / 2.)
        if self.patch_park_y is None:
            # behind the farthest patch (40 mm behind the centre)
            self.patch_park_y = min(self.patch_center[1] + 40.
                                    + self.patch_size, hi.y - 10.)
    def _has(self, name):
        return self.printer.lookup_object(name, None) is not None
    def _kiln_steps(self):
        """This printer's steps (KILN_STEPS order), from its config's
        objects: a probe (probe step, then mesh and Z offset), an
        accelerometer and resonance_tester (shaper), Kiln's IFS module
        (filament, IFS; the purge box with its macro), the soak module;
        then the plugins' steps (register_step): one that replaces a core
        step takes its place (also where the core wouldn't have it), a new
        one goes after the step it names, else before the summary."""
        kind = self._has('probe')
        have = {"selfcheck", "pid", "summary", "finish"}
        # One nozzle: its size (a printer with more tools sets each one's
        # in its config; SET_NOZZLE_SIZE refuses there)
        if self._has('kiln_nozzle') and not self._has('extruder1'):
            have.add("nozzle")
        # Several hotends ([kiln_tools]): each tool's nozzle has its own
        # height, so the one-nozzle probe calibration and first-layer Z
        # offset don't apply (a per-tool offsets step will)
        tools = self._tools()
        if kind:
            if tools is None:
                have.add("probe")
            if self._has('bed_mesh'):
                have.add("mesh")
            if tools is None and self._has(
                    'gcode_macro ' + self.start_gcode.split()[0]):
                have.add("zoffset")
        if self._accelerometer() and self._has('resonance_tester'):
            have.add("shaper")
        if self._has('ifs'):
            have |= {"filament", "ifs"}
            if self._has('gcode_macro _PURGE_BOX_POS'):
                have.add("trash")
        if self._has('ad5x_soak'):
            have.add("soak")
        added = []
        for name, entry in self.plugin_steps.items():
            if not self._step_available(entry):
                have.discard(name)
            elif entry['replaces']:
                have.add(name)
            else:
                added.append(name)
        steps = [s for s in KILN_STEPS if s in have]
        for name in added:
            # after: a step name, or several, the first one present
            at = steps.index("summary")
            for after in self.plugin_steps[name]['after'] or ():
                if after in steps:
                    at = steps.index(after) + 1
                    break
            steps.insert(at, name)
        return tuple(steps)
    def _step_available(self, entry):
        if entry['available'] is None:
            return True
        try:
            return bool(entry['available']())
        except Exception:
            logging.exception("ad5x_setup: step %s availability",
                              entry['name'])
            return False
    def _tools(self):
        """[kiln_tools] (several hotends) on another printer, else None"""
        if not self.kiln:
            return None
        return self.printer.lookup_object('kiln_tools', None)
    def _accelerometer(self):
        return any(self.printer.lookup_objects(c) for c in ACCEL_CHIPS)
    def _z_homeable(self):
        """Z can home: no check a plugin added (register_z_homeable) says
        it can't (a probe Z homes on that isn't calibrated yet)."""
        for check in self.z_checks:
            try:
                if check() is False:
                    return False
            except Exception:
                logging.exception("ad5x_setup: Z check")
        return True
    def _need_z(self):
        if not self._z_homeable():
            raise self.printer.command_error(
                "Z can't home before the probe is calibrated: run the probe "
                "step and Save first")
    def _pending(self, section):
        """Options a calibration set in [section] this session, not saved
        yet (SAVE_CONFIG writes them)."""
        cf = self.printer.lookup_object('configfile')
        items = cf.get_status(self.reactor.monotonic()).get(
            'save_config_pending_items') or {}
        return dict(items.get(section) or {})
    def _centre_xy(self):
        """Where the nozzle calibrates: [safe_z_home] home_xy_position
        (where Z homes), else the patch centre."""
        xy = self._settings('safe_z_home').get('home_xy_position')
        if isinstance(xy, (list, tuple)) and len(xy) == 2:
            return float(xy[0]), float(xy[1])
        return self.patch_center
    def _manual_probe_active(self):
        mp = self.printer.lookup_object('manual_probe', None)
        return mp is not None and bool(
            mp.get_status(self.reactor.monotonic()).get('is_active'))
    def _kiln_sensor_check(self, add):
        sensor = self.printer.lookup_object(
            'filament_switch_sensor %s' % (self.filament_sensor,), None)
        if sensor is None:
            add("Filament sensor", False, "not configured", False)
            return
        st = sensor.get_status(self.reactor.monotonic())
        add("Filament sensor", True, "filament" if st.get(
            'filament_detected') else "empty", False)
    def _kiln_safe(self, step):
        """Another printer's cleanup after a failed or aborted step, before
        heaters and fan off: a paper test still open is stopped; the Z
        offset step puts the offset back and ends like a print."""
        script = []
        if self._manual_probe_active():
            script.append("ABORT")
        if step == "zoffset":
            # From the print start on: end like a print (heaters, park)
            started = self.z_before is not None or self.z_patched
            if self.z_before is not None:
                gm = self.printer.lookup_object('gcode_move', None)
                now = gm.get_status()['homing_origin'].z if gm else 0.
                if abs(now - self.z_before) > 1e-6:
                    script.append("SET_GCODE_OFFSET Z_ADJUST=%.4f"
                                  % (self.z_before - now,))
                self.z_before = None
            if started:
                script.append(self.end_gcode)
        elif step == "probe" and self._homed():
            script += ["G91", "G1 Z10 F600", "G90"]
        return script
    def _echo(self, message):
        """Another printer has no wizard screen: the step's messages go to
        the console too, one line per kind (not every heating update)."""
        key = message.split(':')[0]
        if key == self.echoed:
            return
        self.echoed = key
        self.gcode.respond_info("%s %s: %s" % (self.label, self.step,
                                               message), log=False)
    def _prompt(self, title, text, buttons, footer=()):
        """A Fluidd/Mainsail prompt (Klipper's action:prompt_*): buttons
        (label, G-code, style)."""
        out = ["action:prompt_begin %s" % (title,)]
        out += ["action:prompt_text %s" % (t,) for t in text if t]
        out += ["action:prompt_button %s|%s|%s" % b for b in buttons]
        out += ["action:prompt_footer_button %s|%s|%s" % b for b in footer]
        out.append("action:prompt_show")
        for line in out:
            self.gcode.respond_raw("// " + line.replace('\n', ' '))
    def _prompt_end(self):
        self.gcode.respond_raw("// action:prompt_end")
    def _menu(self):
        """The wizard on a printer without its screen: each step a button
        (its result so far beside it), Save last."""
        text = ["Run the steps in order; each asks before it moves where "
                "it needs you. Results so far:"]
        buttons = []
        for i, step in enumerate(self.steps):
            res = self.results.get(step)
            label = "%d. %s" % (i + 1, self._step_label(step))
            if res:
                text.append("%s: %s" % (label, res))
            buttons.append((label, "SETUP_WIZARD_STEP STEP=%s" % (step,),
                            "primary" if step == "finish" else "secondary"))
        if self.state in ("running", "waiting_user"):
            text.append("Now: %s (%s)" % (self.step, self.message))
        self._prompt("Kiln setup", text, buttons, footer=[
            ("Abort step", "SETUP_WIZARD_STEP ACTION=abort", "error"),
            ("Close", "SETUP_WIZARD_STEP ACTION=close", "secondary")])
    def _ask(self, kind):
        """The prompt for a step waiting for the user."""
        w = "SETUP_WIZARD_STEP ACTION="
        abort = ("Abort", w + "abort", "error")
        if kind == "place_nozzle":
            self._prompt("Probe calibration", [
                "Z can't home before the probe is calibrated. With the "
                "motors off, turn the Z lead screws by hand until the nozzle "
                "is about %.0f mm above the bed. Then Continue: X and Y "
                "home and the nozzle moves to the bed centre." % (
                    self.place_height,)],
                [("Continue", w + "accept", "primary")], [abort])
        elif kind == "paper_test":
            self._prompt("Paper test", [
                "Put a sheet of paper under the nozzle. Lower the nozzle "
                "until the paper drags a little when you move it, then "
                "Accept (or Fluidd/Mainsail's own manual probe dialog: "
                "TESTZ, ACCEPT)."],
                [("%+g mm" % d, w + "adjust DELTA=%g" % d,
                  "secondary") for d in (-1., -.1, -.025, .025, .1, 1.)]
                + [("Accept", w + "accept", "primary")], [abort])
        elif kind == "patch":
            self._prompt("Z offset", [
                "Gaps between the lines or lifted edges: Closer. Squashed, "
                "torn lines: Away. Print another patch to check, Keep when "
                "the lines touch and are flat."],
                [("Closer 0.05", w + "adjust DELTA=-0.05", "secondary"),
                 ("Closer 0.01", w + "adjust DELTA=-0.01", "secondary"),
                 ("Away 0.01", w + "adjust DELTA=0.01", "secondary"),
                 ("Away 0.05", w + "adjust DELTA=0.05", "secondary"),
                 ("Print another", "SETUP_WIZARD_STEP STEP=zoffset",
                  "secondary"),
                 ("Keep", w + "accept", "primary")], [abort])
        elif kind == "clear_bed":
            self._prompt("Z offset saved", [
                "Remove the test print from the bed, then Done."],
                [("Done", w + "accept", "primary")])
        elif kind == "resume":
            self._prompt(self._step_label(self.step), [
                self.message, "Klipper restarted to load what was saved. "
                "Continue to go on with this step."],
                [("Continue", w + "accept", "primary")],
                [("Not now", w + "abort", "secondary")])
    def _nozzle_choice(self):
        """The nozzle step's sizes as Fluidd/Mainsail prompt buttons."""
        nz = self.printer.lookup_object('kiln_nozzle')
        st = nz.get_status(self.reactor.monotonic())
        size = st.get('size')
        buttons = [("%g mm%s" % (s, " (now)" if size is not None
                                 and abs(s - size) < .001 else ""),
                    "SETUP_WIZARD_STEP STEP=nozzle SIZE=%g" % (s,),
                    "primary" if size is not None and abs(s - size) < .001
                    else "secondary") for s in st.get('sizes', ())]
        self._prompt("Nozzle size", [
            "The nozzle fitted now: %s. Pick its size. A new size is saved "
            "(nozzle.cfg) and Klipper restarts; then run the wizard on from "
            "the next step. Slice with a profile for the same nozzle." % (
                "%g mm" % (size,) if size is not None else "unknown")],
            buttons, footer=[("Back", "SETUP_WIZARD_STEP ACTION=wizard",
                              "secondary")])
        return "%s: nozzle sizes shown" % (self.label,)
    def _kstep_nozzle(self, params):
        """Another printer: save the nozzle size (SET_NOZZLE_SIZE, which
        restarts Klipper when it changes). The result is kept first, so
        the wizard shows it after the restart."""
        nz = self.printer.lookup_object('kiln_nozzle')
        try:
            size = float(params.get('SIZE', ''))
        except ValueError:
            size = None
        sizes = nz.get_status(self.reactor.monotonic()).get('sizes', ())
        match = [s for s in sizes if size is not None and abs(s - size) < .001]
        if not match:
            raise self.printer.command_error(
                "Nozzle size: SIZE= one of %s (mm)" % (
                    ", ".join("%g" % s for s in sizes),))
        size = match[0]
        running = nz.get_status(self.reactor.monotonic()).get('size')
        if running is not None and abs(running - size) < .001:
            self._result("nozzle", "%g mm" % (size,))
            self._set("Nozzle size %g mm (unchanged)" % (size,), 1.)
            return
        self._result("nozzle", "%g mm (Klipper restarted)" % (size,))
        self._set("Saving nozzle size %g mm; Klipper restarts" % (size,), .5)
        self.state = "done"
        self._persist(False)
        self._gcode("SET_NOZZLE_SIZE SIZE=%g" % (size,))
    def _kiln_step_ended(self, step):
        """Another printer: the step's end in the console, and the wizard
        prompt again when it was open."""
        if self.state in ("done", "failed", "aborted"):
            res = self.results.get(step, "") if self.state == "done" else ""
            detail = res or self.message
            self.gcode.respond_info("%s %s: %s%s" % (
                self.label, step, self.state,
                ": " + detail if detail else ""), log=False)
        self.echoed = ""
        self._prompt_end()
        if self.menu:
            self._menu()
    def _wait_answer(self, prompt, message):
        """state waiting_user with prompt until ACTION=accept; no answer
        in user_timeout: an error."""
        self.z_accept = False
        self.prompt = prompt
        self.state = "waiting_user"
        self._act("waiting")
        self._set(message)
        self._ask(prompt)
        end = self.reactor.monotonic() + self.user_timeout
        try:
            while not self.z_accept:
                if self.reactor.monotonic() > end:
                    raise self.printer.command_error(
                        "No answer for %.0f min: stopped" % (
                            self.user_timeout / 60.,))
                self._pause(.1)
        finally:
            self.prompt = None
            self.state = "running"
            self._prompt_end()
    def _probe_answer(self, action, delta):
        """ACTION=accept / adjust while the probe step waits: the nozzle is
        placed (place_nozzle), or the paper test's TESTZ / ACCEPT."""
        if self.state != "waiting_user" or self.prompt not in (
                "place_nozzle", "paper_test") or (
                action == 'adjust' and self.prompt != "paper_test"):
            raise self._refuse("not_waiting", "SETUP_WIZARD_STEP: ACTION=%s "
                               "works only while the %s is waiting for you"
                               % (action, "paper test" if action == 'adjust'
                                  else "step"))
        if action == 'accept':
            self.z_accept = True
            return "%s: probe accepted" % (self.label,)
        if (delta is None or not math.isfinite(delta)
                or abs(delta) > PAPER_MAX_ADJUST):
            raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: DELTA= "
                               "must be between -%g and %g" % (
                                   PAPER_MAX_ADJUST, PAPER_MAX_ADJUST))
        self.probe_queue = self.probe_queue + ["TESTZ Z=%.3f" % (delta,)]
        return "%s: nozzle %+.3f mm" % (self.label, delta)
    def _paper_test(self, command):
        """Run a command that opens Klipper's manual probe (the paper test:
        PROBE_CALIBRATE, a probe plugin's own) and wait while it is
        open: TESTZ / ACCEPT from the console or the manual probe dialog,
        or ACTION=adjust / accept here. An ACCEPT sent here runs the
        calibration inside this step (its error fails the step)."""
        self.probe_queue = []
        self._gcode(command)
        if not self._manual_probe_active() and not self._batch():
            raise self.printer.command_error(
                "%s didn't start the paper test" % (command.split()[0],))
        self.z_accept = False
        self.prompt = "paper_test"
        self.state = "waiting_user"
        self._act("waiting")
        self._set("Paper test: lower the nozzle until the paper drags, then "
                  "accept", .3)
        self._ask("paper_test")
        end = self.reactor.monotonic() + self.user_timeout
        try:
            while self._manual_probe_active():
                while self.probe_queue:
                    line, self.probe_queue = (self.probe_queue[0],
                                              self.probe_queue[1:])
                    self._gcode(line)
                if self.z_accept:
                    self.z_accept = False
                    self.prompt = None
                    self.state = "running"
                    self._prompt_end()
                    self._act("probing")
                    self._set("Calibrating (the probe moves over the spot, "
                              "a couple of minutes)", .4)
                    self._gcode("ACCEPT")
                    break
                if self.reactor.monotonic() > end:
                    self._gcode("ABORT")
                    raise self.printer.command_error(
                        "No answer for %.0f min: the paper test was stopped"
                        % (self.user_timeout / 60.,))
                self._pause(.1)
        finally:
            self.prompt = None
            if self.state == "waiting_user":
                self.state = "running"
            self._prompt_end()
        # An ACCEPT from the console runs the calibration in that command:
        # the next command here waits for it (the G-code lock)
        self._gcode("M400")
    def _place_nozzle(self):
        """Before a probe Z homes on is first calibrated: the user puts the
        nozzle about place_height above the bed by hand (motors off), X and
        Y home (safe_z_home lifts Z by its z_hop first), the nozzle goes to
        the centre, and Z is taken as higher than it is (the paper test
        lowers it; too high is safe, too low could stop short of the
        bed). Returns that assumed Z."""
        self._gcode("M84")
        self._wait_answer("place_nozzle", "Move the nozzle by hand to about "
                          "%.0f mm above the bed, then continue"
                          % (self.place_height,))
        self._act("homing")
        self._set("Homing X and Y", .1)
        self._gcode("G28 X Y")
        x, y = self._centre_xy()
        z_hop = float(self._settings('safe_z_home').get('z_hop', 0.) or 0.)
        z = self.place_height + z_hop + 10.
        self._gcode("G90\nG1 X%.2f Y%.2f F6000\nSET_KINEMATIC_POSITION Z=%.1f"
                    % (x, y, z))
        return z
    def _kstep_probe(self, params):
        """The probe's Z offset by the paper test (PROBE_CALIBRATE). A
        probe plugin replaces this step with its own (register_step)."""
        self._home()
        x, y = self._centre_xy()
        self._gcode("G90\nG1 Z10 F600\nG1 X%.2f Y%.2f F6000" % (x, y))
        self._act("probing")
        self._set("Probing the bed", .1)
        self._paper_test("PROBE_CALIBRATE")
        z = self._pending('probe').get('z_offset')
        if z is None:
            raise self.printer.command_error(
                "The paper test ended without a result (aborted, or accepted "
                "without lowering the nozzle)")
        self._gcode("G91\nG1 Z10 F600\nG90")
        self._result("probe", "probe z_offset %s" % (z,))
        self.pending_save = True
        # (Klipper uses a new z_offset only after the restart)
        self._set("Probe Z offset ready: Save (Klipper restarts) before "
                  "the Z offset step", 1.)
    def _probe_unsaved(self):
        """A [probe] z_offset waiting for Save that isn't in effect yet:
        PROBE_CALIBRATE's, which Klipper uses only after the restart. A
        Z offset step now would print its patch at the old height, and
        Z_OFFSET_APPLY_PROBE would replace the calibrated value with the
        old one less the live offset. Not Z_OFFSET_APPLY_PROBE's own: the
        running z_offset less the live G-code offset is in effect."""
        z = self._pending('probe').get('z_offset')
        if z is None:
            return False
        try:
            z = float(z)
            live = float(self._settings('probe').get('z_offset', 0.) or 0.)
        except (TypeError, ValueError):
            return False
        gm = self.printer.lookup_object('gcode_move')
        return abs(z - (live - gm.get_status()['homing_origin'].z)) > .0015
    def _kstep_shaper(self, params):
        # SHAPER_CALIBRATE moves Z to its probe point: Z must home
        self._need_z()
        self._step_shaper(params)
    def _kstep_mesh(self, params):
        """Bed mesh like a print's: home, the bed at mesh_bed_temp (the
        nozzle at mesh_nozzle_temp when set), then mesh_gcode (the printer's
        own mesh, e.g. its print start's hook), else BED_MESH_CALIBRATE."""
        self._need_z()
        keep_bed = int(params.get('KEEP_BED', 0) or 0)
        self._home(z=True)
        self._to_centre()
        targets = {'heater_bed': self.mesh_bed}
        if self.mesh_nozzle:
            targets['extruder'] = self.mesh_nozzle
        command = self.mesh_gcode or "BED_MESH_CALIBRATE PROFILE=default"
        try:
            self._heat_and_wait(targets, (0., .3))
            self._act("probing")
            self._set("Probing the bed", .35)
            self._gcode(command)
        except Exception:
            self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=heater_bed "
                            "TARGET=0")
            raise
        finally:
            self._gcode_raw("SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0")
        if not keep_bed:
            self._gcode("SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0")
        bm = self.printer.lookup_object('bed_mesh').get_status(
            self.reactor.monotonic())
        rows = bm.get('probed_matrix') or [[]]
        points = [z for row in rows for z in row]
        if points:
            self._result("mesh", "%dx%d points, range %.3f mm" % (
                len(rows[0]), len(rows), max(points) - min(points)))
        else:
            self._result("mesh", "done")
        self.pending_save = True
        self._set("Bed mesh ready to save", 1.)
    def _kstep_zoffset(self, params):
        """First-layer test patch, as the AD5X's without its IFS, load cells
        and macros: start_gcode (the printer's print start, no mesh), a
        patch at the bed centre with live +/- (SET_GCODE_OFFSET Z_ADJUST),
        more patches beside it, then zoffset_save_gcode keeps the offset
        (Klipper's Z_OFFSET_APPLY_PROBE, or the printer's own wrapper) and
        end_gcode ends like a print."""
        self._need_z()
        self.z_deltas = []
        self.z_accept = self.z_reprint = False
        self.z_patched = False
        self.z_before = None
        self.zoffset_plan = None
        if self._probe_unsaved():
            raise self.printer.command_error(
                "The probe's new z_offset isn't in effect yet: Save first "
                "(Klipper restarts), then run this step")
        nozzle, bed = self._plan(params, None, 0)
        gm = self.printer.lookup_object('gcode_move')
        self.z_before = gm.get_status()['homing_origin'].z
        self._act("preparing")
        self._set("Preparing like a print: home, heat to %.0f/%.0f C, purge"
                  % (nozzle, bed), .05)
        self.action_fn = self._start_action
        try:
            self._gcode(self.start_gcode.format(bed=bed, nozzle=nozzle))
        finally:
            self.action_fn = None
        self.z_start = self._zoffset()
        # PRINT_START may set the offset itself (a probe's saved one): what
        # an abort puts back is the offset before the patches
        self.z_before = self.z_start
        index = 0
        while True:
            self.state = "waiting_user"
            self._act("printing_patch", index + 1)
            self._set("Test patch %d: Closer until the lines touch and "
                      "flatten; squashed, torn lines: Away" % (index + 1,), .5)
            self._ask("patch")
            self.z_patched = True
            self._guard_start()
            try:
                for line in self._patch_gcode(index):
                    self._apply_z_deltas()
                    self._gcode(line)
                if self.guard_on:
                    self._gcode("M400")
            finally:
                self._guard_stop()
            self._act("waiting")
            self._set("Check the patch: adjust and print another, or keep",
                      .9)
            end = self.reactor.monotonic() + self.user_timeout
            while not (self.z_accept or self.z_reprint):
                self._apply_z_deltas()
                if self.reactor.monotonic() > end:
                    self._set("No answer for %.0f min: keeping the offset"
                              % (self.user_timeout / 60.,))
                    break
                self._pause(.1)
            self._apply_z_deltas()
            if not self.z_reprint:
                break
            self.z_reprint = False
            index += 1
        self._prompt_end()
        self.state = "running"
        self._act("saving")
        live = self._zoffset()
        if self.zoffset_save_gcode:
            self._gcode(self.zoffset_save_gcode)
        self.z_before = None        # kept: an abort from here on keeps it
        self._gcode(self.end_gcode)
        self._result("zoffset", "Z offset %.3f mm" % (live,))
        if self.zoffset_save_gcode and self._save_waiting():
            # Z_OFFSET_APPLY_PROBE (the stock probe's z_offset, a probe
            # plugin's own section) left something for Save
            self.pending_save = True
        self._ask("clear_bed")
        self._clear_bed()
    # Wizard steps from plugins (plugin API 1.23, docs/plugin-api.md
    # "Wizard steps from plugins"): register_step and the helpers a step's
    # handler uses. Not on the AD5X: register_step and register_z_homeable
    # say False there and nothing changes. The helpers work only inside a
    # step's handler (it runs as the core steps do, in the background,
    # taking the G-code lock per command).
    def register_step(self, name, label, handler, after=None,
                      replaces=False, available=None, kiln=False):
        """Add a step (or replace one of Kiln's, replaces=True: its name
        and place). handler(params): the step, params the command's
        parameters (upper case names); returning is done, a command error
        failed (step_failed). after: the step it follows, or a list of
        them (the first one this printer has; default: before the
        summary). available(): False leaves the step out on this
        printer (asked at Klipper's connect). kiln: a step of Kiln's own
        modules (KILN_MODULE_STEPS, or replacing a core step): a plugin's
        step with replaces=True takes its place, whichever registers
        first. True when added (False also for a Kiln module's step a
        plugin already replaced)."""
        if not self.kiln:
            return False
        error = self.printer.config_error
        name = str(name)
        if not STEP_NAME_RE.match(name):
            raise error("register_step: '%s' is not a step name (a-z, 0-9, "
                        "_, starting with a letter)" % (name,))
        if not callable(handler) or (available is not None
                                     and not callable(available)):
            raise error("register_step %s: handler and available must be "
                        "callable" % (name,))
        kiln_names = KILN_STEPS + KILN_MODULE_STEPS
        if replaces and (name not in kiln_names or name in FIXED_STEPS):
            raise error("register_step %s: replaces=True takes one of "
                        "Kiln's steps: %s" % (name, ", ".join(
                            s for s in kiln_names if s not in FIXED_STEPS)))
        if not replaces and name in KILN_STEPS or not kiln and not replaces \
                and name in KILN_MODULE_STEPS:
            raise error("register_step %s: one of Kiln's steps; "
                        "replaces=True to take its place" % (name,))
        if isinstance(after, (list, tuple)):
            after = tuple(str(a) for a in after) or None
        elif after is not None:
            after = (str(after),)
        for a in after or ():
            if a == "finish" or not STEP_NAME_RE.match(a):
                raise error("register_step %s: after='%s' is not a step it "
                            "can follow" % (name, a))
        held = self.plugin_steps.get(name)
        # A core step keeps its place (KILN_STEPS); a Kiln module's step
        # its after, also when a plugin's step replaces it
        core = name in KILN_STEPS
        if held is not None:
            if kiln and not held['kiln']:
                # A plugin replaced it already: it stays, in this place
                if not core:
                    held['after'] = after
                    self._restep()
                return False
            if not held['kiln'] or kiln:
                raise error("register_step %s: another plugin %s it already"
                            % (name, "replaced" if replaces else "added"))
            # A plugin's step replaces the Kiln module's
            after = held['after']
        elif replaces and not kiln and not core:
            after = None     # set when the Kiln module's step registers
        self.plugin_steps[name] = {
            'name': name, 'label': str(label or name), 'handler': handler,
            'after': None if core else after, 'replaces': core,
            'available': available, 'kiln': bool(kiln)}
        self._restep()
        return True
    def _restep(self):
        if self.connected:
            self.steps = self._kiln_steps()
    def register_z_homeable(self, callback):
        """callback() False: Z can't home now (a probe Z homes on isn't
        calibrated): the self-check homes X and Y only, mesh, shaper and Z
        offset refuse to start. True when added."""
        if not self.kiln:
            return False
        if not callable(callback):
            raise self.printer.config_error(
                "register_z_homeable: callback must be callable")
        self.z_checks.append(callback)
        return True
    def _step_label(self, step):
        entry = self.plugin_steps.get(step)
        if entry is not None:
            return entry['label']
        return self.STEP_LABELS.get(step, step)
    def run_gcode(self, script):
        """Run G-code (each line under the G-code lock); stops the step on
        Abort"""
        self._gcode(script)
    def status(self, message=None, progress=None, action=None):
        """The step's message (console too), progress 0-1 and action key"""
        if action is not None:
            self._act(action)
        self._set(message, progress)
    def check(self):
        """Stop here when Abort was asked or Klipper shut down"""
        self._check()
    def pause(self, seconds):
        self._pause(seconds)
    def home(self, z=False):
        """G28 when not homed (z: else G28 Z); X and Y only while Z can't
        home"""
        self._home(z)
    def z_homeable(self):
        return self._z_homeable()
    def require_z(self):
        """A command error unless Z can home"""
        self._need_z()
    def centre_xy(self):
        """Where the nozzle calibrates: [safe_z_home] home_xy_position,
        else the bed centre"""
        return self._centre_xy()
    def place_nozzle(self):
        """The user puts the nozzle place_height above the bed by hand; X
        and Y home, the nozzle goes to centre_xy, Z is taken as high.
        Returns that Z."""
        return self._place_nozzle()
    def paper_test(self, command):
        """Run a command that opens Klipper's manual probe and wait for
        the paper test (prompt paper_test: ACTION=adjust / accept)"""
        self._paper_test(command)
    def heat_and_wait(self, targets, progress=(0., 1.)):
        """Heaters {name: temp} on, wait within 1 C (abortable)"""
        self._heat_and_wait(dict(targets), tuple(progress))
    def ask(self, title, text, buttons, prompt=None):
        """Wait for one of buttons [(label, key[, style])]; returns the
        key. The status prompt is prompt (default: the step's name); the
        answer comes with ACTION=answer ANSWER=<key> (endpoint: answer),
        or ACTION=accept for a key "accept". No answer in user_timeout: a
        command error."""
        if isinstance(text, str):
            text = [text]
        keys, shown = [], []
        for b in buttons:
            key = str(b[1])
            if not ANSWER_RE.match(key) or key in keys:
                raise self.printer.command_error(
                    "ask: '%s' is not an answer key" % (key,))
            keys.append(key)
            shown.append((str(b[0]), "SETUP_WIZARD_STEP ACTION=answer "
                          "ANSWER=%s" % (key,),
                          str(b[2]) if len(b) > 2 else "secondary"))
        if not keys:
            raise self.printer.command_error("ask: no buttons")
        self.answer = None
        self.ask_keys = keys
        self.prompt = str(prompt or self.step)
        self.state = "waiting_user"
        self._act("waiting")
        self._set(title)
        self._prompt(title, list(text), shown, [
            ("Abort", "SETUP_WIZARD_STEP ACTION=abort", "error")])
        end = self.reactor.monotonic() + self.user_timeout
        try:
            while self.answer is None:
                if self.reactor.monotonic() > end:
                    raise self.printer.command_error(
                        "No answer for %.0f min: stopped" % (
                            self.user_timeout / 60.,))
                self._pause(.1)
            return self.answer
        finally:
            self.ask_keys = []
            self.prompt = None
            if self.state == "waiting_user":
                self.state = "running"
            self._prompt_end()
    def _answer(self, key):
        """ACTION=answer ANSWER=<key> while a plugin step asks"""
        if self.state != "waiting_user" or not self.ask_keys:
            raise self._refuse("not_waiting", "SETUP_WIZARD_STEP: "
                               "ACTION=answer works only while a step asks "
                               "you something")
        if key not in self.ask_keys:
            raise self._refuse("bad_parameter", "SETUP_WIZARD_STEP: ANSWER= "
                               "one of %s" % (", ".join(self.ask_keys),))
        self.answer = key
        return "%s: %s answered %s" % (self.label, self.step, key)
    def result(self, text):
        """The step's result (status results.<step>), kept like a core
        step's"""
        self._result(self.step, str(text))
    def needs_save(self):
        """Something waits for Save (status pending_save)"""
        self.pending_save = True
    def pending(self, section):
        """Options set in [section] this session, not saved yet"""
        return self._pending(section)
    def settings(self, section):
        """[section] as Klipper read it (with the SAVE_CONFIG block)"""
        return dict(self._settings(section))
    def step_done(self, message=None):
        self._set(message, 1.)
    def step_failed(self, message):
        raise self.printer.command_error(str(message))
    def save_and_restart(self, message, params=None):
        """Save what waits (SAVE_CONFIG; nothing waiting: RESTART), Klipper
        restarts, and the wizard waits with prompt resume to run this step
        again with params (and RESUMED=1). Doesn't return."""
        params = {str(k).upper(): str(v) for k, v in (params or {}).items()}
        params['RESUMED'] = '1'
        self.resume = {'step': self.step, 'params': params}
        self._act("saving")
        self._set(message, 1.)
        self.state = "done"
        self._persist(False)
        self._gcode("SAVE_CONFIG" if self._save_waiting() else "RESTART")
        raise StepRestarting()
    def _save_waiting(self):
        cf = self.printer.lookup_object('configfile')
        st = cf.get_status(self.reactor.monotonic())
        return bool(self.pending_save or st.get('save_config_pending')
                    or st.get('save_config_pending_items'))
    def _resume_ready(self, saved, message):
        """At Klipper's ready: a plugin step saved and restarted Klipper"""
        step = str(saved.get('step', ''))
        params = saved.get('params')
        if not isinstance(params, dict):
            params = {}
        if step not in self.steps or step not in self.plugin_steps:
            # (a core step of that name, the stock probe's when the probe
            # plugin is off, isn't the step that restarted)
            self.message = ("Step %s is not here any more (its plugin is "
                            "off or gone): not resumed" % (step,))
            self.reactor.register_callback(lambda e: self._persist(False))
            return
        self.resume = {'step': step, 'params': {
            str(k): str(v) for k, v in params.items()}}
        self.step = step
        self.state = "waiting_user"
        self.prompt = "resume"
        self.progress = 0.
        self.message = "%s: Klipper restarted; continue the step" % (
            message or self._step_label(step),)
        self.reactor.register_callback(lambda e: self._ask("resume"))
    def _resume_accept(self):
        step, params = self.resume['step'], dict(self.resume['params'])
        self.resume = None
        self.prompt = None
        self.state = "idle"
        self._prompt_end()
        self._start(step, params, inline=False)
        return "%s: %s resumed" % (self.label, step)
    def _resume_drop(self, message):
        self.resume = None
        self.prompt = None
        self.state = "aborted" if message else "idle"
        if message:
            self.message = message
        self._prompt_end()
        self.reactor.register_callback(lambda e: self._persist(False))
        return message
    def _request_wizard(self):
        """SETUP_WIZARD: leave the flag for the screen (S70helixscreen
        reads it at its next start) and tell a running screen. Another
        printer (no wizard screen): the steps as a Fluidd/Mainsail
        prompt."""
        if self.kiln:
            self.menu = True
            self._menu()
            return ("Setup wizard: the steps are in the prompt (Fluidd, "
                    "Mainsail), or SETUP_WIZARD_STEP STEP=<%s>"
                    % ("|".join(self.steps),))
        try:
            with open(self.wizard_flag, "w") as f:
                f.write("requested by SETUP_WIZARD\n")
        except OSError as e:
            raise self.printer.command_error("Can't write %s: %s" % (
                self.wizard_flag, e))
        self.gcode.respond_info("action:ad5x_setup_wizard", log=False)
        return ("Setup wizard requested: the screen opens it now if it "
                "listens, else at its next start")

def load_config(config):
    obj = AD5XSetup(config)
    # Kiln's name too (docs/devices.md, "Kiln names"): [ad5x_setup] is also
    # printer.kiln_setup on the AD5X, for good; another printer's config has
    # [kiln_setup] (kiln_setup.py) and only that name
    if config.get_name() == "ad5x_setup":
        config.get_printer().add_object("kiln_setup", obj)
    return obj
