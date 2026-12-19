# Plugin API

What a plugin (`docs/plugins.md`) may rely on, and how that is versioned.
Every command, macro, status field, config option and file listed here
has a **since** version: the plugin API version from which every Kiln OS
release has it. Everything not listed here is internal and may change
with any system update ("Public and internal names" below).

## Version

Current: **1.26**.

- In Klipper: `printer.ad5x_plugins.api_version` (also printed by
  `LIST_PLUGINS`).
- On the system: `AD5X_PLUGIN_API="1.26"` in `/usr/lib/os-release`
  (`/etc/os-release`), for scripts.
- In the code: `PLUGIN_API_VERSION` in `klipper/common/extras/ad5x_plugins.py`
  (the build copies it to os-release). `tools/test_plugin_api_doc.py`
  checks that every command and status field of Kiln's Klipper modules
  is listed on this page or marked internal there.

Rules for system updates:

- **Minor** (1.4 -> 1.5): additions only (new commands, parameters,
  status fields, macros). Nothing listed here changes meaning or goes
  away. From 1.6 on, every addition raises the minor version (one exception, 1.9\*, below).
- **Major** (1.x -> 2.0): something listed here changed or was removed;
  "Changes" below lists what. Plugins built for 1.x are refused until
  updated.

A plugin states the version it was written for in `plugin.json`,
`requires_os: "1.0"`. It is accepted when the major numbers are equal and
the system's minor is the same or newer: `1.0` runs on 1.0, 1.3; not on
0.9 or 2.0. Without `requires_os` it is accepted (not recommended). Put
the highest **since** of what your plugin uses there.

`ENABLE_PLUGIN` refuses an incompatible plugin. Each time Klipper starts
(boot, `RESTART`, `FIRMWARE_RESTART`) an enabled plugin that can't run is
skipped entirely: its `plugin.cfg`, Python extras and Moonraker part are
not loaded, and Klipper shows one warning naming the plugin and the
reason. That is a plugin that is incompatible (enabled before an update
that made it so), missing, has a bad `plugin.json` or a `plugin.cfg`
Klipper can't parse, `requires` a plugin that isn't loaded (off, or
skipped itself), `conflicts` with a plugin listed before it in
`plugins.cfg`, or drives the IFS (`owns_ifs`) while the IFS isn't on
Klipper firmware or a plugin listed before it drives it already ("A
plugin that drives the IFS"). Its line stays in
`plugins.cfg` (`DISABLE_PLUGIN` removes it); `docs/plugins.md`, "How
they are loaded".

### History

| Version | Date | First release | What came |
|---|---|---|---|
| 1.0 | 2026-10-16 | (none) | The plugin layout, `plugin.json`, the commands, macros and status fields marked 1.0 |
| 1.1 | 2026-10-16 | v0.0.1 | Factory/user config split (`docs/config-layout.md`): the `macros/` files in the config order, `CONFIG_BACKUPS`, `printer.ad5x_config`, `PRINT_START`'s `mesh_every_print` and `retract`, `_PRIME_LINE`'s variables. The macros marked "macros/" now live in the printer's editable `macros/` files, with the same names and parameters |
| 1.2 | 2026-10-19 | v0.0.5 | The Klipper event `ifs:loaded`, IFS auto-refill, power-loss recovery |
| 1.3 | 2026-10-20 | v0.0.6 | A plugin's `python/` libraries and `moonraker/components/`, `git` on the printer |
| 1.4 | 2026-10-20 | v0.0.7 | The plugin catalog (`INSTALL_PLUGIN`, `UPDATE_PLUGIN`, `REMOVE_PLUGIN`), Moonraker restarted by a switch, the bed heat soak, the speaker, the nozzle size, auto-refill colour matching |
| 1.5 | 2026-11-07 | v0.0.49 | A plugin that drives the IFS (`owns_ifs`), packages in `extras/`, `printer.load_object()` finding plugin modules; and everything the 1.4 releases added after v0.0.7 that this page now lists (tool map mode, Z offset estimate, IFS operation status, swap abort template, ...) |
| 1.6 | 2026-11-13 | v0.1.0-rc1 | Root scripts like zMod's plugins have (`root/install.sh`, `update.sh`, `uninstall.sh`, `docs/plugin-root-hooks.md`), `ENABLE_PLUGIN ROOT=1`, `INSTALL_PLUGIN ROOT=1`, `printer.ad5x_plugins` `available.<name>.root` and `root_installed`, the job actions `root install`/`root update`/`root uninstall`; warnings when two plugins bring the same Moonraker component, `python/` package or Klipper section ("Names"); `kiln_` and `ad5x_` module, component, section and macro names refused for plugins that are not Kiln's own ("Names"); Moonraker's `[machine] provider: kiln_agent` (service restarts, "Moonraker"). The named root actions are removed ("Changes") |
| 1.7 | 2026-11-16 | v1.0.0-rc3 | Klipper module names with capitals (`extras/AFC_lane.py`; names that differ only in case count as one, also for the `kiln_`/`ad5x_` rule); `plugin.json` `module_dirs`: more Klipper module folders inside the plugin (a checkout of another project), imported when needed as Klipper imports its own ("Plugin layout", "Module folders"); `INSTALL_PLUGIN` and `UPDATE_PLUGIN` fetch the plugin's git submodules, https only ("Submodules"); `BED_MESH_CALIBRATE`, `LINE_PURGE` and `VORON_PURGE` skipped after `PRINT_START`'s mesh / prime line (or the same step already run) in the same print, `FORCE=1` (issue #73) |
| 1.8 | 2026-11-18 | v1.0.0-rc4 | Extended memory mode on printers with 512 MiB (`docs/memory.md`): the macro `KILN_MEMORY_MODE [ENABLE=0\|1]` (macros/ `system.cfg`), Moonraker's `GET`/`POST /machine/kiln_os/memory` and `POST /machine/kiln_os/memory_notice_seen` and the feature name `memory_mode` (`docs/api.md`); the IFS firmware switch: Moonraker's `GET`/`POST /machine/kiln_os/ifs_firmware`, the feature name `ifs_firmware` and the owner's opt-in `/data/ad5x/ifs-switch.enable` ("A plugin that drives the IFS"); bed screws: `[screws_tilt_adjust]`, `SCREWS_TILT_CALCULATE` with tare and the macro `BED_LEVEL_SCREWS_TUNE` (macros/ `quick_actions.cfg`, issue #69) |
| 1.9 | 2026-11-18 | v1.0.0-rc5 | The setup wizard's filament step (`SETUP_WIZARD_STEP STEP=filament`, `MATERIAL_<n>=`, `HEAD=`), `printer.ad5x_setup` `action`, `action_arg`, `step_started`, `prompt`, `filament`, `zoffset_plan`; `IFS_FIND_HEAD_SLOT`, `printer.ifs` `find_result`, `head_found`, `tube_blocked`, `loaded_source` (a slot only adopted at startup is a guess: `IFS_SWAP` to it loads it again, its unload is checked, the find and the wizard don't trust it). A Z offset step ends after a second `accept` (the test print is off the bed). `HOME=1` on `IFS_LOAD`, `IFS_UNLOAD`, `IFS_SWAP`, `IFS_EJECT`, `IFS_FIND_HEAD_SLOT`, `IFS_TUNE`: an idle printer that isn't homed homes first instead of the error, `printer.ifs` `phase` `homing_printer` meanwhile |
| 1.10 | 2026-11-24 | v1.0.1-rc2 | The bed weighing board's background reading (`WEIGHT_MONITOR START=1 [RATE=] / START=0 / RESET_PEAK=1 / REBASE=1`; `printer.ad5x_weight` `monitor`, `rate`, `raw`, `baseline`, `force`, `peak`, `samples`, `errors`, `counts_per_gram`), the event `"ad5x_weight:sample"` and the module calls `monitor_start(rate)`, `monitor_stop()`, `monitor_rebase()`; the shipped `nozzle-guard` plugin (`NOZZLE_GUARD`, `printer.ad5x_nozzle_guard`, docs/nozzle-guard.md) |
| 1.11 | 2026-11-25 | v1.0.1-rc2 | Community plugins (docs/plugins.md): catalog entries may name a `commit` (pinned: `INSTALL_PLUGIN` installs exactly it, `UPDATE_PLUGIN` moves to the catalog's commit), a `follow` (what `tools/update_community_pins.py` follows) and an `author`; `printer.ad5x_plugins` `catalog.<name>` `author`, `commit`, `community` and `available.<name>` `community`, `pinned`; a pinned install's own `[update_manager]` (the one whose `path` is the plugin's folder; others stay, from v1.0.1-rc3) is left out of what Moonraker loads. Installs made by hand are not pinned |
| 1.12 | 2026-11-26 | v1.0.1 | The spool's details per IFS slot (issue #101): `IFS_SET_MATERIAL` `SPOOL_ID=` (Spoolman spool, a whole number from 1 without leading zeros), `VENDOR=`, `NAME=`, `FILAMENT_ID=` (up to 64 printable characters; `"`, `'`, `\`, `;` and `%` are refused inside the value; text with spaces or `#` must be in double quotes, `NAME="Silk Red"`, `NAME="Red#2"`: unquoted, a space gives "Malformed command" and a `#` cuts the rest of the line; `FILAMENT_ID` kept exactly as sent, e.g. OrcaSlicer's own `OFDSrzZ8` (Generic PLA; `GFL99`-style ids are Bambu's and only match on Bambu printers)) and `BED_TEMP=` (0-130 C, a whole number or plain decimal, rounded; a value above 0 that rounds to 0 is refused); absent = keep, empty = clear (`BED_TEMP=0` too); a `TYPE=` other than the slot's type (another spool) clears all five, except those given in the same command; the same `TYPE=` again, `COLOR=`, `TEMP=` and `IFS_SET_COLOR` keep them; saved with the slot's type and colour. `printer.ifs_materials` `slots.<n>` (and `loaded`) `spool_id`, `vendor`, `name`, `filament_id`, `bed_temp`. kiln_lanes writes them into the slot's `lane_data` record as `spool_id`, `vendor_name`, `name`, `filament_id` (Kiln's `PKLN*` id only when the slot has none) and `bed_temp` (docs/api.md, "Database namespace lane_data"). A plugin sending them checks `printer.ad5x_plugins.api_version` >= 1.12 first: on older releases a call with only the new parameters is refused, and one with `TYPE=`, `COLOR=` or `TEMP=` as well (`TYPE=PLA SPOOL_ID=3`) sets those and silently ignores the new ones; the web interface on port 80, Fluidd or Mainsail (`docs/web-interface.md`): the macro `KILN_WEBUI [NAME=fluidd\|mainsail]` (macros/ `system.cfg`), Moonraker's `GET`/`POST /machine/kiln_os/webui` and the feature name `webui` (`docs/api.md`) |
| 1.13 | 2026-12-01 | v1.2.0 | The print start helpers ("Print start helpers"): `_PRINT_START_WAIT`, `_PRINT_START_CHECK`, `_KILN_START_DONE`, `_SET_GCODE_OFFSET`, `_CHECK_Z_APPLY` (and its variable `drift`), `_APPLY_Z_OFFSET` and `_PRINT_START_TOOL`, public under their old `_` names, the same on Python klippy and kiln-host; `_PRINT_START_TOOL` `FLUSH=` (passed on to `IFS_SWAP`); `PRINT_START`'s settings `standby_temp`, `brush_temp`, `z_speed`, `z_lift`, `box_z` (v1.2's start) readable with the older ones; `printer['gcode_macro _KILN_START_DONE']` `mesh`, `line` and `printer['gcode_macro _CHECK_Z_APPLY']` `drift`, `apply_drift`, `max_rise`; the Klipper host: `plugin.json` `hosts`, `printer.ad5x_plugins` `host` and `host_reason` (docs/kiln-host.md); its switch: the macros `KILN_HOST_ON` and `KILN_HOST_OFF` (macros/ `system.cfg`), Moonraker's `GET`/`POST /machine/kiln_os/kiln_host` and the feature name `kiln_host` (`docs/api.md`) |
| 1.14 | 2026-12-02 | v1.2.0 | Z before each print (issue #111): the macro `KILN_Z_MODE [MODE=mesh\|auto\|stock]` (macros/ `print_start.cfg`), the save variable `kiln_z_mode`, `printer['gcode_macro KILN_Z_MODE']` `mode` and `source`; `_CHECK_Z_APPLY` `MODE=auto\|stock\|drift` and `FILE=1` and its variable `auto_max`; `PRINT_START`'s `LEVEL=` follows the saved mode (`mesh_every_print` only while none is saved). `SET_GCODE_OFFSET` saving during a print changed: only `Z_ADJUST=` is saved, a `Z=` is for that print only, every save prints one console line, and `PRINT_END`/`CANCEL_PRINT` put the saved offset back ("Changes"). `M190 S` waits only while the bed heats, `M190 R` either way ("Print"). kiln_lanes is the only writer of the IFS slots' `lane_data` records (issue #101, "Changes"). The catalog's `old_urls` for a moved or renamed plugin repository (docs/plugins.md). With kiln-host switched on, the config's sections (every plugin's `plugin.cfg` included) are checked before it starts: a Klipper module or sensor type kiln-host hasn't ported keeps Python klippy, and `printer.ad5x_plugins` `host_reason` names the plugin, the section, its file and line; `kiln-host --unported` lists what that is today (docs/kiln-host.md) |
| 1.15 | 2026-12-03 | v1.2.0 | The aux part fan on the mainboard header the AD5M Pro uses (PB7, `[fan_generic chamber_fan]`, the `aux-fan` plugin): `M106`/`M107` `P2` and `P101` (also as `T`) drive `chamber_fan` when a config defines it; without it they are still ignored, and `P102` always is. The mainboard firmware holds PB7 low from power-on until Klipper configures it |
| 1.16 | 2026-12-04 | v1.2.0 | Early boot scripts (issue #98): `install.sh` and `update.sh` may also put boot scripts into `/data/ad5x/plugins-root/init.d-early` (same names and checks as `plugins-root/init.d`). `S06ad5x-early-hooks` runs them with `start` only, 5 s each, right after `/data` is mounted (a few seconds after the kernel starts), in the background; none run while `plugins-root/.off` exists, on a tmpfs `/data`, in USB test mode, on Flashforge's 5.10 kernel or after a start-up that didn't finish (docs/plugin-root-hooks.md, "Early boot scripts"). For what can't wait half a minute, for example a GPIO a power relay watches. And `/run/ad5x-poweroff`: written right before a power-off Kiln OS runs (the touch screen's Shutdown, Moonraker's `/machine/shutdown`), so a boot script's `stop` can tell it from a reboot; not written for a reboot or a `poweroff` typed over SSH |
| 1.17 | 2026-12-05 | v1.2.0 | Plugin list updates without an OS update (docs/plugins.md "Plugin list updates"): `UPDATE_PLUGIN_CATALOG` fetches the signed catalog for this OS line, `printer.ad5x_plugins` `catalog_info` (`source` image/download, `os_line`, `serial`, `url`) and `available.<name>` `update` (a pinned install not at the catalog's commit) and `commit` (the installed git commit). Moonraker lists each installed catalog plugin in its update manager (Fluidd and HelixScreen's Firmware Update; Mainsail 2.19 lists only its own entry types, 1.17\* below): refresh checks the plugin list, Update runs `UPDATE_PLUGIN`. The recovery OS holds the J19 pins a plugin's root scripts name in `/data/ad5x/recovery-pins` (issue #98, docs/plugin-root-hooks.md "Pins held in the recovery OS"). Every catalog plugin is pinned, Kiln's own too: `UPDATE_PLUGIN` pins an install of one of Kiln's own plugins made from the catalog's repository before it was pinned, so its own `[update_manager]` is left out of Moonraker from then on (1.11) |
| 1.18 | 2026-12-06 | v1.2.2 | The manual-move safe area (Discord report #6, "Manual moves: the safe area" below): a G0-G3 or `TESTZ` line sent by itself through Moonraker's `printer.gcode.script` must stay in X 0-220, Y 0-220 and above a Z floor; the command `SAFE_AREA [ENABLE=0\|1]`, the status object `printer.ad5x_envelope` (`enabled`, `x_min`, `x_max`, `y_min`, `y_max`, `z_floor`, `z_floor_source`, `machine_minimum`, `machine_maximum`) and the config section `[ad5x_envelope]`. Klipper's `printer.toolhead` `axis_minimum`/`axis_maximum` report the safe area from 1.18 (Z maximum unchanged); the machine range is in `machine_minimum`/`machine_maximum` and `printer.configfile.settings.stepper_*` ("Changes"). Speed after a print (Discord report): `_KILN_MOTION_RESET`, run by `PRINT_START`, `PRINT_END` and `CANCEL_PRINT`; `_PURGE_WIPE` and `_NOZZLE_BRUSH` move at the config's limits; `_NOZZLE_BRUSH` `PASSES=`, `variable_passes`, `variable_material_passes` |
| 1.19 | 2026-12-07 | v1.2.2 | Pieces for print sequences of the user's own (the kiln-sequences plugin's blocks): power off when cool, the macro `KILN_POWER_OFF_WHEN_COOL [TEMP=] [TIMEOUT=] [CANCEL=1]` and its variables `armed`, `phase`, `temp`, `timeout`, `waited`, `print_time`; stock's bed-edge scrub on its own, the macros `KILN_EDGE_PROBE` and `KILN_EDGE_SCRUB`, `_KILN_START_DONE` `STEP=probe` and its variable `probe`; the wipe after a colour change by material, `printer['gcode_macro _KILN_IFS_SWAP_WIPE']` `swap_wipes`, `material_swap_wipes`, `swap_brush`, `material_swap_brush` (the owner's `local.cfg` settings; ifs.cfg's `purge_gcode` ends with it, Discord idea #12); the nozzle-guard plugin 1.1.0's `NOZZLE_GUARD PRINT_THRESHOLD=` (this print's limit, not saved) and `printer.ad5x_nozzle_guard` `print_threshold`; its `ARM=1` during a pause arms it, watching from the resume (before: nothing), with no print running it answers "NOZZLE_GUARD: not armed: no print running", and right after `M24` it counts as in a print (the SD reader runs, `print_stats` not yet `printing`); `print_peak` starts at 0 when a file is loaded (`virtual_sdcard:reset_file`), not at each arm. `RESUME_INTERRUPTED` arms the guard after its `M24` when the plugin is on. `CANCEL_PRINT` cancels a pending `KILN_POWER_OFF_WHEN_COOL`. IFS auto-refill at the toolhead (Discord report #13): a slot that runs empty at the IFS only arms the refill, `printer.ifs` `refill_pending`, and the swap waits for the toolhead runout, whose `runout_gcode` runs the command `IFS_RUNOUT` ("Changes"). The pause park (Discord report #9): `PAUSE` parks the head in the purge box and `RESUME` heats, primes, brushes and goes back; its settings `printer['gcode_macro _KILN_PAUSE_PARK']` `enable`, `retract`, `lift`, `standby_temp`, `standby_wait`, `prime`, `wipe` ("Changes"). The moves at the purge box within the macro `_KILN_BOX_MOTION [CONFIG=1]`'s limits, its settings `accel` (5000) and `square_corner_velocity` (5), layer shifts after colour changes and auto-refill, issue #117 thread ("Changes"). Z before each print: the fourth mode `KILN_Z_MODE MODE=none` (no tare, probe or mesh: the saved `default` mesh and Z offset), `kiln_z_mode` and `printer['gcode_macro KILN_Z_MODE']` `mode` may be `none`; zmod-compat 1.5.2's `SAVE_ZMOD_DATA MESH_TEST=0` sets it. The prime line keeps clear of the brim (Discord report): `PRINT_START` `BRIM=`, `printer['gcode_macro _PRIME_LINE']` `brim`, `gap` 10 (was 5); zmod-compat 1.5.2's `START_PRINT` passes `BRIM=` on |
| 1.20 | 2026-12-08 | v1.3.0 | The printer and its hardware (docs/devices.md): `GET /machine/kiln_os/info`'s `device` object (`id`, `codename`, `name`, `status`, `features`, from `/etc/kiln/device.json`; the feature names are dotted, `filament.ifs`, `probe.bed`, `os.boot_recovery`, docs/devices.md "Feature names"), the update refusal reason `wrong_device` (409: an update package for another printer) (docs/api.md); Kiln's names for four Klipper objects, `printer.kiln_setup`, `printer.kiln_resume`, `printer.kiln_plugins` and `printer.kiln_sound`, the same objects as `ad5x_setup`, `ad5x_resume`, `ad5x_plugins` and `ad5x_sound`, which the AD5X keeps (docs/devices.md, "Kiln names") |
| 1.21 | 2026-12-10 | v1.3.0 | The Klipper host's state without a change: the macro `KILN_HOST` (macros/ `system.cfg`; Moonraker's remote method `kiln_host` without `enable`, the answer in the console); each print's history entry records the host it started on: Moonraker history's auxiliary field `klipper_host` (provider `kiln_os`, value `kiln-host` or `klippy`) in `/server/history/job` and `/server/history/list` (`docs/api.md`, `docs/kiln-host.md`). The kiln-host switch has three states (on, off, not set: the printer's default, kiln-host on the AD5X); `GET /machine/kiln_os/kiln_host` `default_host` and `is_default`; `/etc/kiln/device.json` `klipper_host` (`docs/devices.md`) |
| 1.22 | 2026-12-10 | v1.3.0 | Which printers a plugin is for ("Which printers"): `plugin.json` `devices`, `hardware` and `parts` (read with `requires_os` 1.22 or later; catalog entries may carry them too); on a printer other than the AD5X, `ENABLE_PLUGIN FORCE=1` and `INSTALL_PLUGIN FORCE=1` confirm a plugin not made for it, a plugin that needs missing hardware is refused, and root runs boot scripts only for the confirmed copy (a fourth `plugin-request` line, docs/plugin-root-hooks.md); parts load where their needs hold; `printer.ad5x_plugins` (`printer.kiln_plugins` on other printers) `available` and `catalog` add `group`, `missing`, `missing_choices`, `reason`, `pending`, `uses_missing`, `legacy`, `declared` (and `devices`, `confirm`, `confirmed`, `blocked`, `parts` per installed plugin), and `device`; the feature registry `/usr/share/kiln/features.json` and `device.json` `compatible` and `feature_params` (docs/devices.md), also in `GET /machine/kiln_os/info`'s `device` (docs/api.md); "What every printer config provides". Nothing changes on the AD5X |
| 1.23 | 2026-12-13 | v1.3.0 | Probe plugins and wizard steps from plugins ("Probe plugins", "Wizard steps from plugins"): `plugin.json` `provides` (`["probe"]`, read with `requires_os` 1.23 or later) and `saved_sections` (the plugin's calibration in `printer.cfg`'s SAVE_CONFIG block, moved aside while it is off: `.kiln-saved/`), the probe slot `probe-active.cfg` and `device.json` `probe_config` (docs/devices.md), the probe hooks `KILN_PROBE_PRINT_START` and `KILN_PROBE_HOME_AND_MESH` (the Neptune 4 Max's old `_PROBE_PRINT_START_BEGIN` and `_PROBE_HOME_AND_MESH` stay as aliases), `printer.kiln_plugins` `available.<name>.provides`, `saved_sections`, `saved_aside`; the wizard's `register_step`, `register_z_homeable` and step helpers on `printer.lookup_object('kiln_setup')`, `SETUP_WIZARD_STEP ACTION=answer ANSWER=` (endpoint `answer`, and `params` for a step's own parameters), `printer.kiln_setup` `steps` and the prompts `resume` and a plugin step's own; the feature `probe.eddy` found at start on the Neptune 4 Max. The Eddy's wizard code and `eddy.cfg` left Kiln's core for the kiln-eddy plugin ("Changes"). Nothing changes on the AD5X |
| 1.24 | 2026-12-14 | v1.3.0 | Pause at a layer on every printer ("What every printer config provides", "Print"): `SET_PAUSE_NEXT_LAYER`, `SET_PAUSE_AT_LAYER` and the `SET_PRINT_STATS_INFO` that checks them (the variables `pause_next_layer` and `pause_at_layer`, Mainsail's and Fluidd's names) are in Kiln's own config (`klipper/common/kiln-macros.cfg`, which the AD5X's `ad5x.cfg` and every other printer's `kiln.cfg` include) instead of the zmod-compat plugin, the same text. zmod-compat 1.6.0 has them no more and asks for 1.24, so it runs only where Kiln has them; an older zmod-compat on 1.24 still loads (Klipper merges the same sections). On the AD5X they are now there with zmod-compat off too |
| 1.25 | 2026-12-17 | v1.3.0 | The nozzle-guard plugin 1.2.0's trip time (docs/nozzle-guard.md): `NOZZLE_GUARD TIME=<s>` (0.2 to 4.0 s; the readings in a row, `TIME` x `rate` rounded half up, 1 to 20, saved as `nozzle_guard_samples` and read at start, the config's `samples` when missing or not a whole number 1 to 20; anything else outside the range is an error), the reply "NOZZLE_GUARD: trip time 0.6 s (3 readings at 5/s)"; `printer.ad5x_nozzle_guard` `rate` (readings a second) and `time` (`samples` / `rate`, to 0.1 s); `NOZZLE_GUARD` alone reports "trips after 0.6 s over 300 g (medium), 3 readings at 5/s" (before: "limit 300 g (medium), 3 readings in a row"). Nothing else changes; without `TIME=` the guard trips as before |
| 1.26 | 2026-12-18 | v1.3.0 | More than four IFS slots behind a splitter board (IFS Jacker, LaneTag Hub; PR #126 by DIEHARDave): `[ifs] channels` (`auto`, the default: F13's `channel_count`, else 4; or 1-16), `printer.ifs.board_channels` (the splitter's count, null for a plain IFS); `printer.ifs` and `printer.ifs_materials` per-slot fields, `tool_map`, `tune.load_dist` and `refill_backups` cover slots 1-n; `T4` up to `T<n-1>` are the IFS module's commands, registered while the count covers them. A lower count from the board is used outside a print only, after two F13 replies in a row agree; a saved loaded slot above the count counts as unknown. With one IFS nothing changes |
| 1.27 | (not yet) | (not yet) | Several tools on one printer (the Creator 5; "Several tools" below): `KILN_TOOL_TEMP`, `KILN_REQUIRE_TOOL`, kiln-tools.cfg's `M104`, `M109`, `SET_HEATER_TEMPERATURE` and `M900`, `SET_PRESSURE_ADVANCE` `T=`, `ACTIVATE_EXTRUDER` and `TURN_OFF_HEATERS` wrapped, `printer.kiln_tools`; each tool's material (`KILN_SET_MATERIAL`, `KILN_MATERIALS`, `printer.kiln_materials`, "A plugin that manages the filament"); the nozzle wiper (`KILN_NOZZLE_WIPE`, `KILN_NOZZLE_WIPER`, `NOZZLE_WIPER_SETUP`, `printer.kiln_nozzle_wipe`); `printer.kiln_tool_offsets` and `printer.kiln_print_start` `cancel`; `plugin.json` `provides` `"lanes"`; a plugin's `parts` checked as its `plugin.cfg` is (Klipper's parser, names reserved by Kiln); the `motion.drivers` parameter `type` (`tmc`, `integrated`; docs/devices.md) for `hardware` `params`. Nothing else changes; on a printer with one hotend none of the new modules is loaded |

**1.27**: numbered after development's 1.25 and 1.26. On the Creator 5
branch `PLUGIN_API_VERSION` is still 1.24; it becomes 1.27 when this
work is merged after them, and a plugin that uses what 1.27 lists asks
`requires_os` 1.27.

**1.5\*** marks the few items that came with a later 1.5 release:
`LOG_MODE` and `printer.ad5x_log` (v0.0.53), `printer.ad5x_soak.cancel`
(v0.0.60), and in the release after v0.0.60: `_PURGE_BOX_POS` and Kiln's
IFS macros stopping with a message while a plugin drives the IFS. A
plugin that uses them and must also run on an early 1.5 release checks
first (`'ad5x_log' in printer`, `'cancel' in printer.ad5x_soak`,
`'gcode_macro _PURGE_BOX_POS' in printer`).

**1.9\***: `HOME=1` on the IFS commands and `printer.ifs` `phase`
`homing_printer` came with v1.0.0-rc6, after 1.9 first shipped in rc5. A
plugin that uses them and must also run on rc5 checks first that the
printer knows the phase (v1.0.0 and later all do).

**1.17\***: up to v1.2.1 Fluidd never offered Update on a catalog
plugin's update entry: it reads the entry's hashes and commits behind,
not `has_update`. From v1.2.2 the entries also carry `current_hash`,
`remote_hash`, `commits_behind_count` and `commits_behind` (`docs/api.md`,
"Catalog plugins"). These are Moonraker update-manager fields for web
interfaces, not part of what a plugin relies on, so the API stays 1.17.
From v1.2.2 a check that finds another one running waits for its result,
and a plugin list whose signature doesn't match is fetched once more
before it is refused (docs/plugins.md "Plugin list updates").

### Changes

- `_PRIME_LINE` `variable_unretract` (1.1) was renamed `variable_owed`
  in Kiln OS v0.0.30 (the retraction the start left, put back first, then
  cleared). A plugin or `local.cfg` that set `unretract` sets `owed`.
- 1.6: the named root actions (`plugin.json` `root_actions`,
  `DEV_ROOT_REQUEST`, `DEV_ROOT_STATUS`, a developer feature outside the
  version promise) are removed; root scripts (`root/`,
  `docs/plugin-root-hooks.md`) replace them. No plugin used them, so this
  is a minor version.
- 1.14 (v1.2.0, issue #111): `SET_GCODE_OFFSET Z=` (1.0) no longer saves
  `zoffset` while a print is printing or paused; it sets the offset for
  that print only. `Z_ADJUST=` still saves: during a print the saved `zoffset` plus the
  step (not the live offset plus the step, which holds a file's `Z=`,
  the drift or the power-loss resume's value), at idle the live offset
  plus the step minus `drift` as before (the live offset is the saved
  one at idle: after `PRINT_END`/`CANCEL_PRINT` and from each Klipper
  start until Z is homed). `Z=` at idle still saves.
  A plugin that saves an absolute Z offset during a print sends
  `SAVE_VARIABLE VARIABLE=zoffset VALUE="{'z': <mm>}"` itself (or does it
  at idle). `PRINT_END` and `CANCEL_PRINT` now set the live offset back to
  the saved one with `_CHECK_Z_APPLY` `drift` 0: an end sequence that
  replaces them does the same (`_SET_GCODE_OFFSET Z=<saved>`, no `MOVE`).
- 1.14 (v1.2.0): kiln_lanes is the only writer of `lane1`..`lane4` in
  Moonraker's `lane_data` (without AFC) and signs them `"writer": "kiln"`;
  each write replaces the whole record, so keys another program stored
  there (HelixScreen's, FF_NFC's `ff_nfc_uid`) are removed (issue #101,
  `docs/api.md`, "Database namespace lane_data"). Before, it kept them. A
  plugin passes a slot's spool, vendor, name, `FILAMENT_ID` and bed
  temperature through `IFS_SET_MATERIAL` (1.12) instead. No command,
  parameter or status field changed, and the plugins that wrote
  `lane_data` stop doing so at 1.12 already; it is listed with 1.14, the
  version of the release that brings it.
- 1.18 (v1.2.2, Discord report #6): Klipper's `printer.toolhead`
  `axis_minimum` and `axis_maximum` report the manual-move safe area
  (X 0-220, Y 0-220, Z from `printer.ad5x_envelope.z_floor`; the Z maximum
  is unchanged) instead of the config limits (X -20 to 225, Y -20 to 232,
  Z -10). These are Klipper's fields, not listed here before; a macro that
  parks at `axis_maximum.y` now goes to 220 instead of 232. For the
  machine range read `printer.ad5x_envelope.machine_minimum` and
  `machine_maximum` or `printer.configfile.settings.stepper_x`
  `position_min`/`position_max`. Kiln's `_PRIME_LINE` and `IFS_PURGE_TEST`
  read the config range, so their moves are the same as before.
- 1.19 (v1.2.2, Discord report #13): IFS auto-refill (`IFS_AUTO_REFILL`,
  1.2) no longer swaps when the loaded slot runs empty at the IFS. By
  then the strand's end is past the IFS feeder and can't be pulled back,
  so that swap's unload stopped with "filament still in the toolhead" and
  the print stayed paused. The slot running empty now only arms the
  refill (`printer.ifs.refill_pending`); the print uses up the strand in
  the tube, and when its end passes the toolhead sensor, that sensor's
  runout pauses the print and its `runout_gcode` (new in `ad5x.cfg`) runs
  `IFS_RUNOUT`, which loads the backup slot (no cut, no unload: the
  toolhead is empty), maps the tools and resumes. `printer.ifs.refill`
  says "refilling from slot n" at the toolhead runout, not at the IFS. A
  print tool change away from the armed slot maps its tools to the backup
  slot and disarms the refill. A print's swap away from a slot that reads
  empty at the IFS while the toolhead sensor still sees its filament
  (armed or not, issue #117) no longer cuts and unloads: after
  `before_gcode` it runs `purge_start_gcode` and then `purge_gcode` rounds
  with `OLD` and `NEW` both the old slot and `FLUSH` up to `flush_length`
  until the toolhead sensor clears (at most the slot's tuned load
  distance, else `load_length`, plus 100 mm, then an error), and loads the
  new slot without a cut. A plugin that replaces `purge_gcode` sees those
  extra rounds. A plugin that replaces the toolhead
  sensor's `runout_gcode` calls `IFS_RUNOUT` from its own, or the refill
  never runs (the print stays paused at the runout, as without a backup).
- 1.19 (v1.2.2, layer shifts after colour changes and auto-refill,
  Discord reports, issue #117 thread): the moves at the purge box run
  within `_KILN_BOX_MOTION`'s limits (acceleration 5000 mm/s² at most,
  corner speed 5 mm/s) and put the caller's back: `_PURGE_WIPE`,
  `_NOZZLE_BRUSH`, the pause park's travel, and ifs.cfg's `cut_gcode`
  (the way to the box), `purge_start_gcode`, `purge_gcode`,
  `_KILN_IFS_SWAP_WIPE` and `prime_gcode`. `before_gcode` keeps the
  print's limits; `after_gcode` and `abort_gcode` put them back (with a
  `before_gcode` a plugin replaced, nothing is kept: the plugin's own
  templates put back what they change). A template a plugin replaces runs at whatever limits it
  sets: call `_KILN_BOX_MOTION` there for the same cap. `after_gcode`
  going back to a spot inside the box column (a swap during a parked
  pause) moves X at Y 220 or less, then along Y. After an auto-refill
  whose swap brushed (`_KILN_IFS_SWAP_WIPE` brush, `printer.ifs`
  `operation` `refill`), `RESUME` doesn't brush again. `_PURGE_BOX_POS`
  keeps the box spot 1 mm or more inside `stepper_y`'s `position_max`.
- 1.19 (v1.2.2, Discord report #9): `PAUSE` in a print (homed) moves the
  head. Before, it stayed where the print stopped; now it retracts 1 mm,
  lowers the bed 5 mm (at least to Z5, never past the bottom switch) and
  parks in the purge box, and `RESUME` heats back if needed, primes,
  brushes the nozzle there (`_NOZZLE_BRUSH`) and travels back over the
  print, lifted, before Klipper's `RESUME` lowers Z. Every pause takes
  this way: the screen's, a runout, the IFS auto-refill (its `IFS_SWAP`
  starts and ends at the park), the nozzle-hit guard, zmod-compat's `M600`
  (parks, then its 50 mm lift). A plugin that pauses and needs the head
  over the print (to probe or look there) moves it there itself after
  `PAUSE`; `variable_enable: False` is the owner's choice for every
  pause, not a plugin's. A second
  `PAUSE` while paused moves nothing. `RESUME` takes longer than before
  (the brush; a heat-up after the standby temperature).
- 1.22 (v1.3.0): on a printer other than the AD5X, a plugin that doesn't
  say it is for that printer (no `devices` or `hardware`, or a
  `requires_os` below 1.22) stays off until its owner confirms it with
  `ENABLE_PLUGIN NAME=<name> FORCE=1` ("Which printers"). Nothing changes
  on the AD5X; a plugin for the AD5X only needs nothing new.
- 1.23 (v1.3.0): the Neptune 4 Max's Eddy support left Kiln's core:
  `klipper/neptune4max/eddy.cfg` is gone, and the setup wizard's Eddy
  calibration and rapid_scan mesh (with the `[kiln_setup]` options
  `tap_nozzle_temp` and `mesh_scan_speed`, still read and ignored) moved
  to the kiln-eddy plugin ("Probe plugins"). The Neptune's probe hooks
  are `KILN_PROBE_PRINT_START` and `KILN_PROBE_HOME_AND_MESH` now; the
  old names stay as aliases. Nothing changes on the AD5X.
- 1.24 (v1.3.0): pause at a layer left the zmod-compat plugin for
  Kiln's own config (`kiln-macros.cfg`, every printer), the same three
  macros. On the AD5X `SET_PRINT_STATS_INFO` is now a macro over
  Klipper's with zmod-compat off too (it was with it on); a plugin that
  wraps it with `rename_existing` of its own defines the same section, so
  Klipper merges the two and the plugin's options replace Kiln's (as
  with any macro of Kiln's, "Rules for plugins").

## Plugin layout

A plugin is a directory named like the plugin (`a-z`, `0-9`, `-`, `_`;
starts with a letter or digit; at most 48 characters; "Names" below):

```
myplugin/                 the git repository; cloned as /data/ad5x/plugins/myplugin
  plugin.json             metadata (required)
  plugin.cfg              Klipper config (required, may be only comments)
  README.md               what it does, how to use it
  extras/                 optional: Klipper modules
    myplugin_led.py
    myplugin_lib/         optional (1.5): a package (__init__.py), imported as extras.myplugin_lib
  moonraker.conf          optional: Moonraker sections (update manager, ...)
  python/                 optional (1.3): pure-Python libraries the plugin needs
  moonraker/components/   optional (1.3): Moonraker components (name.py)
  root/                   optional (1.6): scripts that run as root (docs/plugin-root-hooks.md)
    install.sh              on ENABLE_PLUGIN ROOT=1, before the plugin is on
    update.sh               after an update that changed root/
    uninstall.sh            on DISABLE_PLUGIN / REMOVE_PLUGIN
  vendor/extras/          optional (1.7): more Klipper modules, listed in plugin.json module_dirs
```

The clone's directory name must match `name` in `plugin.json`
(`git clone <url> myplugin`).

Klipper module names are letters, digits and `_`, starting with a letter;
since 1.7 they may have capitals, as other projects' modules do
(`AFC_lane.py`, section `[AFC_lane lane1]`). Two names that differ only
in case count as one name: `Heaters.py` has the name of Klipper's
`heaters`, and `AFC_Lane.py` next to `AFC_lane.py` is the same module
twice. Plugins that use capitals need `"requires_os": "1.7"`.

**Module folders (`module_dirs`, 1.7).** A plugin that runs another
project's Klipper modules (AFC-Klipper-Add-On, cloned into the plugin
folder at a pinned commit) lists their folder in `plugin.json`:

```json
  "module_dirs": ["AFC-Klipper-Add-On/extras"]
```

Each folder joins the `extras` package path like the plugin's own
`extras/`, so its modules import each other (`from extras.AFC_utils import
...`) and `printer.load_object()` finds them. Unlike `extras/`, their
modules are imported the way Klipper imports its own: only when a config
section names one (`[AFC]`, `[AFC_stepper lane1]`, in `plugin.cfg` or
the user's config), `printer.load_object()` asks for one, or another
module imports it. Modules for hardware the printer doesn't have are
never imported. The same name rules apply: a module named like a Klipper
module or another module of an enabled plugin (in any case) stops
Klipper, and `kiln_`/`ad5x_` names are refused ("Names").

The folders are paths inside the plugin, `/` between folders: each part
letters, digits, `_`, `-` and `.`, not starting with `.` (so no `..` and
no hidden folders); not `extras`, `python`, `moonraker` or `root` or a
folder in them, which have their own use; at most 8. Anything else makes
`plugin.json` invalid, and the plugin can't be enabled. A folder that
isn't there (yet) gives a warning and the rest of the plugin loads; a
`RESTART` picks its modules up once it is. A folder, or a module in it,
that is a link leading out of the plugin's folder is not read (a
warning). Plugins that use `module_dirs` need `"requires_os": "1.7"`: an
older Kiln OS ignores the field and loads the plugin without these
modules.

**Submodules (1.7).** The other project can be a git submodule of the
plugin's repository (`git submodule add
https://github.com/ArmoredTurtle/AFC-Klipper-Add-On.git`, then
`"module_dirs": ["AFC-Klipper-Add-On/extras"]`). `INSTALL_PLUGIN` and
`UPDATE_PLUGIN` then run `git submodule update --init --recursive` after
the clone or pull, in the same background job, so the modules are there
before Klipper's first start and no network is needed then (a plugin
clone made shallow by hand gets shallow submodules). Rules, checked before anything is
fetched:

- URLs in `.gitmodules` are `https://`, or relative (`../other.git`),
  resolved against the plugin's own URL and staying on its host.
  `ssh://`, `git@host:`, `git://`, `http://`, `file://`, local paths and
  `ext::` are refused, and git itself is allowed no transport but https
  for the submodules and theirs (nested ones are fetched under the same
  rule).
- Submodule paths are folders inside the plugin (no `..`, nothing in
  `.git`); `update = !command` is refused.
- A failure (a refused URL, no network, a commit the submodule's
  repository doesn't have) fails the job: `INSTALL_PLUGIN` leaves
  nothing installed, `UPDATE_PLUGIN` puts the version from before the
  pull back (`git reset --keep`, its submodules as they were). Klipper
  restarts after an update only when the plugin is on and the plugin or
  its submodules changed.
- `UPDATE_PLUGIN` on a plugin with nothing new still fetches submodules
  that are missing (a plugin installed before it had them).
- `REMOVE_PLUGIN` deletes them with the plugin's folder (their git data
  is in its `.git/modules`).

Moonraker's update manager (`type: git_repo`) doesn't update submodules:
for a plugin with submodules, update with `UPDATE_PLUGIN` (Settings >
Plugins on the touch screen). Plugins with submodules need
`"requires_os": "1.7"`: an older Kiln OS clones the plugin without them.

`plugin.json`:

```json
{
  "name": "myplugin",
  "description": "One line for LIST_PLUGINS",
  "version": "1.2.0",
  "author": "Someone",
  "url": "https://github.com/someone/myplugin",
  "requires_os": "1.0",
  "requires": ["zmod-compat"],
  "conflicts": ["other-plugin"]
}
```

| Field | Required | Meaning | Since |
|---|---|---|---|
| `name` | yes (`tools/check_plugin.py` requires it; the printer uses the folder name when it is missing) | Same as the directory name | 1.0 |
| `description` | no | Shown by `LIST_PLUGINS` | 1.0 |
| `version` | no | Free text, shown by `LIST_PLUGINS` | 1.0 |
| `author`, `url` | no | Shown / available in `printer.ad5x_plugins` | 1.0 |
| `requires_os` | recommended | Plugin API version written for, `major.minor` | 1.0 |
| `requires` | no | Plugins that must be enabled first | 1.0 |
| `conflicts` | no | Plugins that can't be enabled together with this one | 1.0 |
| `owns_ifs` | no | `true`: the plugin drives the IFS instead of Kiln's `[ifs]` module ("A plugin that drives the IFS") | 1.5 |
| `module_dirs` | no | More folders of Klipper modules inside the plugin, relative to it (`["AFC-Klipper-Add-On/extras"]`, at most 8; no `..`, not in `extras`, `python`, `moonraker` or `root`). For code from another project that the plugin carries or fetches; see "Module folders" above | 1.7 |
| `hosts` | no | The Klipper hosts the plugin is written for: a list of `"klippy"` and/or `"kiln-host"` (docs/kiln-host.md). Without it Kiln decides from the plugin's files. A list without `kiln-host` keeps the printer on Python klippy while the plugin is on; listing `kiln-host` is the author's word, not a permission: Python modules still need a native port in kiln-host. Older systems ignore it, so it needs no `requires_os` | 1.13 |
| `devices` | no | The printers the plugin is made for: their `compatible` names (`"flashforge,ad5x"`, `/etc/kiln/device.json` `compatible`), or `["*"]` for any printer. Read only with `requires_os` 1.22 or later ("Which printers") | 1.22 |
| `hardware` | no | What the plugin needs from the printer: a list of the feature names it requires (docs/devices.md "Feature names"), or an object with `requires` (that list), `requires_any` (lists of names of which one will do), `uses` (features it uses when they are there) and `params` (`{"filament.lanes.count": ">=4"}`). A feature a printer finds at start (docs/devices.md "Features found at start": the Neptune 4 Max's `camera`, an add-on there) counts when it was found; the plugin manager reads the answer again at its next plugin command (such as `INSTALL_PLUGIN`), so a camera plugged in later counts from then on. Read only with `requires_os` 1.22 or later | 1.22 |
| `parts` | no | Config files of the plugin loaded only on printers that have what they need: `{"ifs.cfg": {"requires": ["filament.ifs"]}}`, each with `requires`, `requires_any` and `params` as in `hardware`. Kiln adds `[include <plugin>/<file>]` under the plugin's line in `plugins-active.cfg` for each part whose needs hold, decided at every start; a feature not detected yet leaves its part out until it is. Read only with `requires_os` 1.22 or later | 1.22 |
| `provides` | no | A part of the printer the plugin provides instead of Kiln's: `"probe"` ("Probe plugins"; a printer without a probe slot, `device.json` `probe_config`, the AD5X and the Creator 5 now, refuses the plugin) and, from 1.27, `"lanes"` (Moonraker's `lane_data`: Kiln's `kiln_lanes` writes none while the plugin is enabled; needs `requires_os` 1.27 or later). At most one enabled plugin provides each. Read only with `requires_os` 1.23 or later; an unknown name is an error | 1.23 |
| `saved_sections` | no | Only with `provides`: the sections Klipper's `SAVE_CONFIG` writes for the plugin into `printer.cfg`'s SAVE_CONFIG block (its calibration), `["probe_eddy_current btt_eddy", "temperature_probe btt_eddy"]`. Each must be a section of the plugin's own `plugin.cfg` (at most 8, Klipper section names). Turned off, the plugin manager moves them aside; turned on, it puts them back ("Probe plugins", "Calibration saved by SAVE_CONFIG"). Read only with `requires_os` 1.23 or later; anything else is an error | 1.23 |

### Which printers (1.22)

Kiln OS runs on more than one printer (docs/devices.md). A plugin says
which printers it is for with `devices` and what it needs with `hardware`
(`requires_os` 1.22 or later; a plugin that names neither, or asks an older
API, is a legacy plugin). On a printer that isn't the AD5X:

| The plugin | Hand install (`ENABLE_PLUGIN`) |
|---|---|
| names this printer, or `"*"`, and its `hardware` holds | enabled as usual |
| names neither (a legacy plugin) | refused with "This plugin doesn't say it supports this printer. It may have been made for the AD5X. Check its pins and settings first."; `ENABLE_PLUGIN NAME=<name> FORCE=1` turns it on |
| names other printers only | refused with "Made for the AD5X. It may drive the wrong pins on this printer." (the printers it names); `FORCE=1` turns it on |
| needs a feature this printer doesn't have | refused, with `FORCE=1` too |
| needs a feature the printer finds at start (`chamber.heater`) not found yet | waits until it is |
| needs a parameter (`params`) of a feature the printer has, but its `device.json` doesn't give that parameter | refused, with `FORCE=1` too: "needs tool.multi.count >= 4; this printer has none" (an owner can't add a parameter) |

`FORCE=1` confirms the copy of the plugin that is there: its git commit,
or for a copy without git a hash of its files. Kiln keeps the confirmation
in `/data/ad5x/plugins/.confirmed.json`. A plugin changed afterwards (an
`UPDATE_PLUGIN`, a `git pull` by hand) is asked about again: until then it
is skipped at start (`# skipped` in `plugins-active.cfg`), with no config,
extras, Moonraker part or root boot scripts. `UPDATE_PLUGIN` of a confirmed
plugin switches it off first (its `root/uninstall.sh` runs). Root keeps its
own mark of the confirmed copy and runs the plugin's boot scripts only while
the plugin still is that copy (docs/plugin-root-hooks.md).
Once confirmed, `plugins-active.cfg` has it at once (also with
`RESTART=0`, for the next `RESTART`).
`INSTALL_PLUGIN` refuses a catalog plugin that is for other printers
("Plugin NAME is made for the AD5X", the printers its entry names) or
needs hardware this printer doesn't have. None of this applies on the
AD5X: every plugin runs there as before. The AD5X only leaves out
catalog entries whose `devices` names other printers only (not
`"flashforge,ad5x"`, not `"*"`; owner 2026-12-13): they are not in
`printer.ad5x_plugins` `catalog` (so neither the touch screen nor
Moonraker's update entries list them), `INSTALL_PLUGIN` refuses them
("Plugin NAME is made for the Neptune 4 Max; the AD5X doesn't offer it"),
and a copy installed by hand gets no `update` from them. An entry without
`devices` (an older list, or `hardware` only) is listed there as before.
Every catalog entry fits at least one printer it names; a feature found
at start may still be undetected (`tools/test_plugin_catalog.py`). An AD5X whose `device.json` is
missing or can't be read counts as the AD5X with its own features and
parameters (as its `device.toml` gives them), so the parts and groups
come out as with the file.

`plugin.cfg` example:

```
# myplugin: chamber light level when idle (docs: README.md)
[myplugin_led]
idle_brightness: 0.2

[gcode_macro MYPLUGIN_IDLE_LIGHT]
description: Chamber light to the idle level
gcode:
  SET_LED LED=chamber_led WHITE={printer.configfile.settings.myplugin_led.idle_brightness}
```

`extras/myplugin_led.py` (Klipper module, GPLv3 like Klipper):

```python
class MyPluginLed:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.idle = config.getfloat('idle_brightness', 0.2,
                                    minval=0., maxval=1.)
        self.printer.register_event_handler("klippy:ready", self._ready)
    def _ready(self):
        reactor = self.printer.get_reactor()
        reactor.register_callback(self._set_light)
    def _set_light(self, eventtime):
        gcode = self.printer.lookup_object('gcode')
        gcode.run_script("SET_LED LED=chamber_led WHITE=%.2f" % self.idle)

def load_config(config):
    return MyPluginLed(config)
```

`moonraker.conf` example: see "Keeping a git plugin up to date" in
`docs/plugins.md`.

`python/` and `moonraker/components/` (1.3) are used only while the
plugin is enabled and compatible:

- `python/` goes at the end of Klipper's and Moonraker's `sys.path`
  (after their own libraries, so it can't replace them). For libraries
  the image lacks; pure Python (no compiler on the printer, no pip).
- `moonraker/components/<name>.py` is loaded by Moonraker like its own
  components when a `[<name>]` section names it (the plugin's
  `moonraker.conf` can hold that section). A name Moonraker already has
  is Moonraker's.
- Moonraker is restarted when a switch changes these (1.4; before: at its
  next start).

## Names

Kiln OS keeps these prefixes for itself and its own plugins (the shipped
ones and the catalog's): `kiln`, `ad5x` (any case, followed by `_`, `-`
or nothing) for plugin names, macros, commands, Klipper modules and
sections, Moonraker components, `python/` packages and save variables. A
plugin of yours doesn't use them, so a later system update can't take
its names.

The plugin manager enforces the `kiln_` and `ad5x_` prefixes for the names
it reads from a plugin's files. A plugin using one of them can't be
enabled (`ENABLE_PLUGIN` refuses it, `LIST_PLUGINS` shows why) and is
skipped if `plugins.cfg` names it; `tools/check_plugin.py` reports each
name as an error:

| Name | Refused | Since |
|---|---|---|
| Klipper modules | `extras/kiln_*.py`, `extras/ad5x_*.py` and packages of these names; 1.7: any case (`Kiln_x.py`), and in `module_dirs` too | 1.6 |
| Moonraker components | `moonraker/components/kiln_*.py`, `ad5x_*.py` and packages; 1.7: any case | 1.6 |
| Config sections in `plugin.cfg` | `[kiln_...]`, `[ad5x_...]`, also with a name after it (`[ad5x_log]`, `[kiln_x two]`) | 1.6 |
| Macros in `plugin.cfg` | `[gcode_macro KILN_...]`, `[gcode_macro AD5X_...]`, any case, also with leading `_` (`_AD5X_UNIT`) | 1.6 |

1.23: a plugin with `"provides": ["probe"]` may define the probe hook macros `KILN_PROBE_PRINT_START` and `KILN_PROBE_HOME_AND_MESH` ("Probe plugins"); its other names follow the rule.

Kiln's own plugins may use them: the shipped ones (`klipper/plugins/`)
and the catalog's plugins from Kiln's own repositories (a catalog `url`
starting with `https://github.com/djvalic/kiln-`, such as `kiln-notify`
with its `kiln_notify` component). A catalog plugin is known by its name,
so don't name your plugin like one. `tools/check_plugin.py --official`
checks a Kiln plugin that is not in the catalog yet.

Prefix everything of your own with your plugin's name:

| What | Your name | Example |
|---|---|---|
| Macros and commands | `MYPLUGIN_...`; helpers `_MYPLUGIN_...` | `MYPLUGIN_IDLE_LIGHT` |
| Klipper modules (`extras/`) and their sections | `myplugin_...` | `[myplugin_led]` |
| Moonraker components | `myplugin...` | `myplugin.py`, `[myplugin]` |
| `python/` packages | `myplugin...` (not a common library name: that one may arrive with the image later) | `myplugin_util/` |
| Save variables | `myplugin_...` | `SAVE_VARIABLE VARIABLE=myplugin_level` |

When two names meet anyway:

| Collision | What happens |
|---|---|
| A plugin in `/data/ad5x/plugins` named like a shipped one | Yours replaces the shipped one (`LIST_PLUGINS` shows `user`) |
| An `extras/` or `module_dirs` module named like a Klipper module, one of Kiln's, or another enabled plugin's (1.7: in any case) | Klipper stops with a config error naming the plugin |
| A G-code command a module registers twice (two plugins, or a plugin and Kiln) | Klipper stops (`gcode command ... already registered`) |
| A section two plugins define (`[gcode_macro X]`, `[ifs]`, ...) | Klipper merges them: the plugin later in `plugins.cfg` replaces the earlier one's options (a `gcode:` entirely). Klipper warns, unless the later plugin `requires` the earlier one (then it is meant) |
| A section a plugin shares with Kiln's config (`ad5x.cfg`, `ifs.cfg`, `macros/`) | Merged, the plugin's options win: that is how a plugin changes a default ("Config order"). No warning |
| A Moonraker component two plugins have | Moonraker's own components (also Kiln's `kiln_os`, `kiln_lanes`) come first, then the first plugin in `plugins.cfg`; the others' are not loaded. Klipper warns |
| A `python/` package two plugins have | The image's libraries come first, then the first plugin in `plugins.cfg`. Klipper warns |
| A save variable two plugins write | Nothing stops it: the last write wins. Use your prefix |

The warnings are Klipper's startup warnings (Fluidd, Mainsail and the
screen show them) and `printer.ad5x_plugins.warnings`.

## Rules for plugins

- Klipper merges sections of the same name from different files, so a
  `[gcode_macro PRINT_START]` in a plugin replaces options of ours (its
  `gcode:` replaces ours entirely); `rename_existing` can't wrap a macro
  that is itself defined in config. It does work for commands registered
  by Python modules (`SET_PRINT_STATS_INFO`, `M104`, `IFS_SWAP`, ...).
  Prefer new commands of your own over replacing listed macros; a plugin
  that replaces one takes over its upkeep.
- Don't redefine sections that belong to each printer's own calibration
  (`[gcode_macro _AD5X_UNIT]`), and don't write to files outside the
  config directory.
- Call only public commands and macros ("Public and internal names");
  read only the status fields listed here.

### What every printer config provides (1.22)

A plugin can rely on these in every Kiln OS printer's Klipper config.
The AD5X's config (`klipper/ad5x/ad5x.cfg` and the files it includes) has all
of them.

| Object | |
|---|---|
| `extruder` | `[extruder]`: the first tool's heater and motor |
| `heater_bed` | `[heater_bed]`, on a printer with a heated bed |
| `virtual_sdcard`, `print_stats` | Printing from files. `[virtual_sdcard]` loads `print_stats`, so `printer.print_stats.state` is always there |
| `pause_resume` | `[pause_resume]`, with the macros `PAUSE`, `RESUME` and `CANCEL_PRINT` over it |
| `idle_timeout` | Klipper loads it on every printer; Kiln's config sets its timeout |
| `save_variables` | `[save_variables]` and `SAVE_VARIABLE`; the file is `variables.cfg` in the config folder |
| `respond`, `exclude_object`, `display_status` | `RESPOND`, the object commands slicers send, `M117` and `M73` |
| The plugin manager | `ENABLE_PLUGIN`, `DISABLE_PLUGIN`, `LIST_PLUGINS` and `printer.kiln_plugins` (on the AD5X also `printer.ad5x_plugins`) |
| `PRINT_START`, `PRINT_END` | Kiln's print start and end macros ("Print") |
| `SET_PAUSE_NEXT_LAYER`, `SET_PAUSE_AT_LAYER`, `SET_PRINT_STATS_INFO` | 1.24: pause at a layer, under the names Mainsail and Fluidd use ("Print"); `klipper/common/kiln-macros.cfg` |

How a printer other than the AD5X gets the plugin manager: Kiln's core
Klipper file `/usr/share/kiln/klipper/kiln.cfg` (`klipper/common/kiln.cfg`,
in every image but the AD5X's) has `[kiln_plugins]`, `[kiln_nozzle]`
with the include of the printer's `nozzle.cfg` (written only by
`SET_NOZZLE_SIZE`; none, nothing changes) and the include of
`plugins-active.cfg`, and from 1.24 the include of `kiln-macros.cfg`
next to it (pause at a layer: three `gcode_macro` sections), and nothing
else, so it never defines a section of a printer's own hardware. A
`printer.cfg` that has the same three macros already (`mainsail.cfg`'s)
is merged with Kiln's by Klipper, the later file's winning; they rename
`print_stats`'s `SET_PRINT_STATS_INFO`, so the config needs
`[virtual_sdcard]` (the table above). Kiln's own `printer.cfg` for such a printer
includes it after the printer's sections (`klipper/neptune4max/printer.cfg`,
`klipper/creator5/printer.cfg`); an owner who keeps a `printer.cfg` of
their own (the Neptune 4 Max coming from Neptune OS) adds the one line
`[include /usr/share/kiln/klipper/kiln.cfg]` to it
(`docs/neptune4max/bring-up.md` "Plugins"). The AD5X keeps
`[ad5x_plugins]` in `ad5x.cfg` and never reads `kiln.cfg` (both would
register the same commands twice). `tools/test_plugin_clash.py` loads
each printer's config and checks that the plugin manager is there.

Klipper itself always has `toolhead`, `gcode_move` and `webhooks`. There
is no `[fan]` on the AD5X: its part fan is `[fan_generic fanM106]` behind
Kiln's `M106` and `M107`. Use `M106` and `M107`, not `printer.fan`.

A feature marked `true` in a printer's `device.toml` is really there.
When Klipper drives it, its object or command is in that printer's
config: `bed.mesh` has `[bed_mesh]`, `probe.bed` a `[probe]`,
`motion.accelerometer` an accelerometer and `[resonance_tester]`,
`fan.part` `M106` and `M107`, `sound.buzzer` `M300`, `filament.ifs`
`printer.ifs`. A plugin that requires a feature can use these without
checking again. A feature that isn't Klipper's (`net.wifi`, `camera`,
the `os.` ones) has no config object. One exception on the AD5X today:
`power.relay` is `true` because Kiln OS supports a relay that a plugin
adds (early boot hooks and the recovery OS's pins, issue #98). The AD5X
config has no relay of its own.

### Probe plugins (1.23)

A plugin can be the printer's probe instead of Kiln's stock one: a BTT
Eddy, a Beacon, a Cartographer. It says so in `plugin.json`:

```json
"requires_os": "1.23",
"provides": ["probe"]
```

The probe slot. A printer whose `device.json` has `probe_config` (the
Neptune 4 Max: `/usr/share/kiln/klipper/neptune4max/probe-stock.cfg`)
loads its probe from one generated file,
`/home/klipper/printer_data/config/probe-active.cfg`, which its
`printer.cfg` includes where the probe goes:

```
[include /home/klipper/printer_data/config/probe-active.cfg]
```

Kiln's plugin manager writes it with `plugins-active.cfg` (when Klipper
starts and when plugins change; don't edit it):

| Plugins | `probe-active.cfg` |
|---|---|
| none provides the probe | `[include <probe_config>]`: Kiln's stock probe |
| one provides it and runs | the stock probe left out, and the old hook names as aliases (below). The plugin's `plugin.cfg` comes through `plugins-active.cfg` as usual |
| one is enabled but can't run (missing hardware, a newer `requires_os`, a broken `plugin.json`) | the stock probe left out, and Klipper stops with "Plugin X provides the probe but can't run: ...": `DISABLE_PLUGIN NAME=X` brings the stock probe back. A printer never runs with a probe it wasn't set up for |

Rules:

- One plugin provides the probe. `ENABLE_PLUGIN` refuses a second one,
  and a second one listed in `plugins.cfg` is skipped with a warning.
- A printer without a probe slot (the AD5X, the Creator 5 now) refuses a
  plugin that provides the probe.
- The plugin brings the whole probe: the Klipper probe section
  (`[probe]`, `[probe_eddy_current <name>]`, ...), and what goes with it
  (`[bed_mesh]` options, `[safe_z_home]`, its MCU's options apart from
  the owner's `serial`). The printer's `[stepper_z]` already homes on
  `probe:z_virtual_endstop`.
- It defines the two probe hooks Kiln's `PRINT_START` calls:

| Macro | Called | Parameters |
|---|---|---|
| `KILN_PROBE_PRINT_START` | at the start of `PRINT_START`, before heating | none |
| `KILN_PROBE_HOME_AND_MESH` | after the bed is hot; also the wizard's mesh step (`mesh_gcode`) and the Neptune's `Auto_Full_Bed_Level` | `BED_MESH=adaptive\|full\|none\|<profile>` (default `adaptive`): home as the probe needs, then that mesh |

- The hooks' names before 1.23 (the Neptune 4 Max's
  `_PROBE_PRINT_START_BEGIN` and `_PROBE_HOME_AND_MESH`, which a
  `PRINT_START` of the owner's own may call) are aliases: Kiln's stock
  probe file defines them, and `probe-active.cfg` defines them for a
  plugin. A plugin doesn't define them.
- The stock probe's calibration in `kiln-tuning.cfg` (`[probe]`
  `z_offset`, from the setup wizard; `[kiln_setup]` `tuning_sections`
  names `probe`) follows the probe. Klipper reads that file with any
  probe and would stop on the section with a probe that isn't `[probe]`
  (no pin). `ENABLE_PLUGIN` of a probe plugin moves the section to
  `.kiln-saved/probe-tuning.cfg` and says so in one line;
  `DISABLE_PLUGIN` or `REMOVE_PLUGIN` puts it back, so the stock probe
  has its calibrated `z_offset` again. A `[probe]` section saved there
  while the plugin was the probe (a plugin whose probe is `[probe]`) is
  kept in `.kiln-saved/probe-tuning.<plugin>.cfg` the same way and never
  reaches the stock probe. Both commands are refused while Klipper has a
  `[probe]` option waiting for `SAVE_CONFIG` (`SAVE_CONFIG` or `RESTART`
  first): saved after the switch it would be the other probe's. A
  plugin enabled by editing `plugins.cfg` by hand skips this. Note for
  a plugin whose probe is `[probe]`: its `plugin.cfg` is read after the
  tuning file, so a `z_offset` it sets there wins over a saved one.

Calibration saved by SAVE_CONFIG. Klipper's `SAVE_CONFIG` writes a probe's
calibration into the SAVE_CONFIG block at the end of `printer.cfg`
(`#*# [probe_eddy_current btt_eddy]`, ...). Without the plugin nothing
reads those sections and Klipper doesn't start. A probe plugin lists them
in `plugin.json` (`requires_os` 1.23 or later, with `provides`):

```json
"saved_sections": ["probe_eddy_current btt_eddy", "temperature_probe btt_eddy"]
```

| When | What the plugin manager does |
|---|---|
| `DISABLE_PLUGIN` or `REMOVE_PLUGIN` (the plugin on) | Before the restart, takes exactly those sections (their `#*# [name]` line and its `#*#` lines) out of the SAVE_CONFIG block of the `printer.cfg` Klipper started with, and keeps them in `/home/klipper/printer_data/config/.kiln-saved/<plugin>.cfg`; the first time, a copy of `printer.cfg` as it was goes there too (`printer-<date>_<time>.cfg`). Both are written as new files and renamed into place. Nothing above Klipper's `#*# <--- SAVE_CONFIG --->` line changes, nor the block's other sections (meshes, PID). The console says what moved and where |
| `ENABLE_PLUGIN` | When `.kiln-saved/<plugin>.cfg` is there and the block has none of the sections, puts them back where they were (before the section that followed them, else at the block's end; a block with Klipper's marker is added when `printer.cfg` has none) in Klipper's format, and deletes the kept file. When the block has any of them (calibrated again meanwhile), `printer.cfg`'s are used and the kept file stays; the console says so |

- Refused, the plugin left as it was, when there is something to move and
  Klipper has `SAVE_CONFIG` changes not written yet
  (`printer.configfile.save_config_pending`): `SAVE_CONFIG` or `RESTART`
  first. Refused too when the block is damaged (lines Klipper wouldn't
  read): `DISABLE_PLUGIN` keeps the plugin on.
- With `RESTART=0`, Klipper's own copy of the block is changed the same
  way, so a `SAVE_CONFIG` before the restart doesn't undo it.
- `printer.kiln_plugins` `available.<name>.saved_sections` and
  `saved_aside` (its kept file is there); `LIST_PLUGINS` says
  "calibration moved aside".
- The AD5X has no probe slot: such a plugin is refused there, and nothing
  changes.

### Wizard steps from plugins (1.23)

On a printer other than the AD5X, a plugin's Klipper module can add a
step to the setup wizard or replace one of Kiln's (the probe plugin: the
`probe` step). The wizard is `printer.lookup_object('kiln_setup')`; on the
AD5X (`ad5x_setup`) the calls return `False` and change nothing. Register
in the module's `load_config` or at `klippy:connect` (`[kiln_setup]` may
load after the plugin):

```python
def _register(self):
    setup = self.printer.lookup_object('kiln_setup', None)
    if setup is not None and setup.register_step(
            "probe", "Eddy calibration", self._step, replaces=True):
        setup.register_z_homeable(self._z_homeable)
        self.setup = setup
```

| Call | What |
|---|---|
| `register_step(name, label, handler, after=None, replaces=False, available=None)` | `name`: `a-z0-9_`, starting with a letter, up to 32. `label`: the menu button. `handler(params)` runs the step in the wizard's thread; `params` are the command's parameters (upper-case names, `STEP` and `ACTION` too); returning is done, a command error is failed. `replaces=True` takes one of Kiln's steps by its name and place (not `selfcheck`, `summary`, `finish`), also one that a Kiln module adds on some printers (the Creator 5's `purge_spot`, `tool_offsets`, `wiper`, and `filament` from `[kiln_materials]`): the plugin's step takes its place whichever registers first, and Kiln's is left out; otherwise the name is new and the step goes after `after` (a step name, or a list of them: the first one the printer has), else before `summary`. `available()` returning False leaves the step out on this printer (asked at connect). A config error for a bad name, a name a plugin registered already, or one of Kiln's without `replaces`. Returns True when added. (`kiln=True` is for Kiln's own modules only) |
| `register_z_homeable(callback)` | `callback()` False: Z can't home now (a probe Z homes on isn't calibrated). The self-check then homes X and Y only, and mesh, shaper and Z offset refuse to start |

Helpers for the handler (all on the same object):

| Helper | What |
|---|---|
| `run_gcode(script)` | Run G-code; Abort stops the step |
| `status(message=None, progress=None, action=None)` | The step's message (also on the console), progress 0-1, action key |
| `check()`, `pause(seconds)` | Stop here on Abort; wait, abortable |
| `home(z=False)` | `G28` when not homed (`z=True`: `G28 Z` anyway); X and Y only while Z can't home |
| `z_homeable()`, `require_z()` | Whether Z can home; a command error unless it can |
| `centre_xy()` | `[safe_z_home] home_xy_position`, else the bed centre |
| `place_nozzle()` | Z can't home: motors off, the owner puts the nozzle `place_height` (20 mm) over the bed centre by hand (prompt `place_nozzle`), X and Y home, Z is set there. Returns that Z |
| `paper_test(command)` | Run a command that opens Klipper's manual probe (`PROBE_CALIBRATE`, `PROBE_EDDY_CURRENT_CALIBRATE`), and wait for the paper test (prompt `paper_test`, `ACTION=adjust DELTA=` and `ACTION=accept`) |
| `heat_and_wait(targets, progress=(0., 1.))` | Heaters `{name: temp}` on, wait within 1 C |
| `ask(title, text, buttons, prompt=None)` | A question with buttons `[(label, key[, style])]`; returns the key pressed. The answer is `SETUP_WIZARD_STEP ACTION=answer ANSWER=<key>` (the buttons send it; a key `accept` also takes `ACTION=accept`); `printer.kiln_setup.prompt` is `prompt` (default: the step's name). No answer in `user_timeout`: a command error |
| `result(text)`, `needs_save()` | The step's line in the summary (`results.<step>`); something waits for Save (`pending_save`) |
| `settings(section)`, `pending(section)` | A section as Klipper read it; its options set this session and not saved yet |
| `step_done(message=None)`, `step_failed(message)` | End the step here (failed: a command error) |
| `save_and_restart(message, params=None)` | `SAVE_CONFIG` (nothing waiting: `RESTART`). After the restart the wizard waits with prompt `resume`; Continue (`ACTION=accept`) runs the step again with `params` plus `RESUMED=1`, Not now (`ACTION=abort`) drops it. A step that is gone by then (its plugin off) isn't resumed. Doesn't return |

Everything else on the object is internal.

### A plugin that manages the filament (tool changers)

On a printer with several tools (the Creator 5), Kiln keeps each tool's
material in `[kiln_materials]` (print.cfg), the same fields and rules as
the AD5X's IFS slots: `KILN_SET_MATERIAL T=<n> TYPE= COLOR= TEMP=
SPOOL_ID= VENDOR= NAME= FILAMENT_ID= BED_TEMP=` (as `IFS_SET_MATERIAL
SLOT=`), `KILN_MATERIALS`, `printer.kiln_materials` (`available`,
`tool_count`, `tools` "0".."n-1" with `type`, `color`, `temp`, `spool_id`,
`vendor`, `name`, `filament_id`, `bed_temp`; `mounted`, the tool on the
carriage's, or null; `temperatures`; `last`), saved as the variable
`kiln_materials`. `LOAD_FILAMENT`, `UNLOAD_FILAMENT` and `PURGE_FILAMENT`
heat a tool to its material's temperature when no print set one. The
setup wizard's `filament` step sets the types (`MATERIAL_<n>=` for tool
n, or asked tool by tool).

A plugin that manages the filament itself (its own spool tracking,
loading, runout handling) takes over as a plugin that drives the AD5X's
IFS does:

- Its `plugin.cfg` sets `[kiln_materials]` `enable: False`. Kiln then
  makes no `printer.kiln_materials`, no `KILN_SET_MATERIAL` or
  `KILN_MATERIALS`, and no wizard `filament` step (the section's other
  options are accepted and unused).
- If it writes Moonraker's `lane_data` itself, its `plugin.json` says
  `"provides": ["lanes"]` (with `requires_os` 1.27 or later): while it is
  enabled, Moonraker's `kiln_lanes` writes no `lane_data` and deletes the
  `lane1`..`lane4` records Kiln wrote (at each Klipper start). Without
  it, Kiln keeps writing the lanes, empty ones when there is nothing to
  read.
- It replaces `LOAD_FILAMENT`, `UNLOAD_FILAMENT` and `PURGE_FILAMENT`
  (print.cfg) with its own `[gcode_macro ...]` as it needs (plugins.cfg
  comes after print.cfg). Kiln's work only with the tool's own extruder,
  so they keep working while it doesn't replace them. Kiln's runout
  (`_KILN_RUNOUT`) and filament-inserted (`_KILN_FILAMENT_INSERTED`)
  macros, which the tools' switches call, can be replaced the same way.
- Its own wizard step: `register_step("filament", label, handler,
  replaces=True)` (above). With `[kiln_materials]` still on, its step
  takes the place of Kiln's too.

### Manual moves: the safe area (1.18)

From 1.18, a G0, G1, G2, G3 or `TESTZ` line sent by itself through
Moonraker's `printer.gcode.script` (a web page, a Moonraker component,
the console, the touch screen) must stay inside the safe area in
`printer.ad5x_envelope`: X 0-220, Y 0-220, and not go down below
`z_floor` (the lowest Z where the probe has fired on this printer, minus
0.5 mm; `[stepper_z] position_min` until a probe result is known; the
default mesh's points don't count when `[bed_mesh]` sets
`zero_reference_position`). A move that starts outside it may only come
closer. Below the floor a line may go up but not end lower than where it
started (`TESTZ`'s way up, 0.5 mm past the target and back, is allowed). Otherwise Klipper refuses it
with "Move out of range (safe area ...; SAFE_AREA)". Moves inside any
`[gcode_macro]`, a Python extra or a print file are not limited, nor are
homing and probing. To reach the purge box or the cutter, put the moves in
a macro of your plugin or call `_PURGE_BOX` (zmod-compat: `_GOTO_TRASH`). Klipper's
`printer.toolhead` `axis_minimum`/`axis_maximum` report the safe area
("Changes", 1.18); for the machine range read
`printer.ad5x_envelope.machine_minimum`/`machine_maximum` or
`printer.configfile.settings.stepper_*`. The owner can turn it off
until the next restart with `SAFE_AREA ENABLE=0`, or for good with
`[ad5x_envelope] enable: False` in `local.cfg`; a plugin doesn't.
Fluidd's and Mainsail's own client macros (`_CLIENT_LINEAR_MOVE` in
their `mainsail.cfg`/`fluidd.cfg`) are not limited either: their moves
run inside a macro. Kiln OS doesn't ship them; an owner who includes one
gets jogs through it with the config range.

### A plugin that drives the IFS (1.5)

For a multi-material engine of its own (Happy Hare, ...) on an IFS
running Klipper firmware (`/data/ad5x/ifs-klipper.enable`, set by the
owner as root; `docs/deviations-from-stock.md`). From 1.8 the owner can
also turn on the IFS firmware switch instead (`/data/ad5x/ifs-switch.enable`;
Settings > Devices > IFS firmware, `docs/ad5x/mcu-flashing.md`), which writes
Klipper's firmware and the enable file itself. A plugin's
`root/install.sh` may create `ifs-switch.enable` (the owner allows root
scripts with `ROOT=1`); it must not flash the IFS itself. With
`"owns_ifs": true` in `plugin.json`:

- `ENABLE_PLUGIN` refuses it unless the IFS answered as Klipper at this
  boot, and while another plugin drives the IFS (the message names both
  and which one to disable).
- Only one plugin drives the IFS. With two enabled anyway (`plugins.cfg`
  edited by hand), the first one in `plugins.cfg` drives it and the
  second is skipped at each Klipper start, like a `conflicts` plugin,
  with one warning naming both; Klipper starts.
- Enabled while the IFS didn't answer as Klipper at this boot (no
  `ifs-klipper.enable`, the IFS back on Flashforge's firmware, or it
  didn't answer), it is skipped at each Klipper start, with one warning
  that says why and how to turn the Klipper IFS on (or `DISABLE_PLUGIN`).
  The printer then works as if the plugin were off: Kiln's `[ifs]`
  module runs the IFS, and so does a plugin that `requires` it get
  skipped. S61klipper, Klipper and Moonraker's plugin list decide this
  from the same record (`/run/ad5x/ifs-klipper`, written at boot).
- While it is enabled, Kiln's IFS pins (`generic-flashforge-ifs.cfg`:
  `[mcu ifs]`, the feeder and selector steppers, drivers, sensors) are
  left out from the next Klipper start; the plugin's `plugin.cfg` brings
  its own `[mcu ifs]` and pins. They come back when it is disabled.
- Its `plugin.cfg` must set `[ifs]` `enable: False`: Kiln's IFS module
  then makes no `printer.ifs`, `printer.ifs_materials` or `IFS_*`
  commands (the section's other options, such as templates, are
  accepted and unused), and the setup wizard skips its IFS step.
  Moonraker's `kiln_lanes` keeps writing `lane_data` (four empty lanes
  then) unless the plugin also says `"provides": ["lanes"]` (1.27, as
  above).
  `PRINT_START` loads no first tool then (it checks `'ifs' in printer`);
  the slicer's tool change does.
- `T0`-`T3` (`ifs.cfg`) are Kiln's IFS swaps, and `UNLOAD_FILAMENT`
  (`macros/`) only retracts 50 mm without Kiln's IFS: the plugin replaces
  them with its own `[gcode_macro ...]` (plugins.cfg comes after both).
- 1.5\*: `T0`-`T3` it leaves as they are stop with a message, as do
  `IFS_TUNE_RUN`, `IFS_TUNE_CLEAR`, `IFS_INFO`, `IFS_PURGE_TEST` and
  `IFS_PURGE_RESULT`; `RESUME_INTERRUPTED` restores no IFS slot, and the
  setup wizard's Z offset step with an empty toolhead asks to load it with
  the plugin.
- A plugin listed after it in `plugins.cfg` that defines `T0`-`T3` too
  replaces its tool changes (Klipper warns, "Names"). `bambufy-compat`
  does (its `T0`-`T3` drive Kiln's IFS; 1.5\*: they stop with a message
  then). Don't enable it together with such a plugin.
- Klipper stops with a config error naming the plugin when: two such
  plugins are enabled, the IFS doesn't answer as Klipper, `[ifs]` is still
  on, or `plugins.cfg` was edited by hand so the pins changed hands (then
  `RESTART` once: the pins are set for the next start).

## Config order

```
printer.cfg
  ad5x.cfg            factory defaults: hardware, stock behaviour (image)
    ifs.cfg           IFS and stock swap templates (image)
    setup.cfg         setup wizard (image)
      ad5x-tuning.cfg PID / shaper results (printer, optional)
    [ad5x_config]
    macros/*.cfg      editable defaults beyond stock, name order (printer, optional)
    [ad5x_plugins]
    plugins-active.cfg  plugins.cfg without the skipped plugins: enabled
                      plugins, in file order (printer, generated)
  unit.cfg            per-printer calibration (printer)
  local.cfg           your own overrides (printer)
  SAVE_CONFIG block
```

A plugin's options replace earlier values of the same section and
option, including those of the `macros/` files; `unit.cfg` and
`local.cfg` replace a plugin's. Without the `macros/` files (1.1) the
macros marked "macros/" below don't exist and `PRINT_START` is the stock
one (`docs/config-layout.md`): check with `'gcode_macro _PRIME_LINE' in
printer` before calling one.

## Paths

| Path | | Since |
|---|---|---|
| `/usr/share/ad5x/plugins/<name>` | Shipped plugins (read-only) | 1.0 |
| `/data/ad5x/plugins/<name>` | Installed plugins (user `klipper` owns the directory). Files user `klipper` can't write show read-only in Fluidd (`chown -R klipper:klipper` makes them editable), as does a plugin with a `type: git_repo` update entry while it is enabled (`docs/plugins.md`) | 1.0 |
| `/home/klipper/printer_data/config` | Config directory (= `/data/ad5x/printer_data/config`) | 1.0 |
| `.../config/plugins.cfg` | Enabled plugins | 1.0 |
| `.../config/plugins-active.cfg` | What Klipper reads: `plugins.cfg` with the skipped plugins left out (generated) | 1.5 |
| `.../config/variables.cfg` | `[save_variables]` file | 1.0 |
| `.../config/macros/*.cfg` | The printer's editable macros (refreshed by updates; `docs/config-layout.md`) | 1.1 |
| `/home/klipper/printer_data/gcodes` | G-code files (`virtual_sdcard`) | 1.0 |

## G-code commands and macros

"macros/": a macro in the printer's editable `macros/` files (1.1).

### Print

| Command | Parameters | What | Since |
|---|---|---|---|
| `PRINT_START` | `BED=` `EXTRUDER=` (temperatures), `TOOL=` (first slicer tool, -1 none), `LEVEL=1\|0` (new mesh / the centre probe: the stock Z check, 1.14: auto with `KILN_Z_MODE` auto; default `mesh_every_print`, 1.14: the saved `KILN_Z_MODE` when there is one, 1.19: in mode `none` no `LEVEL=` probes nothing; 0 in the factory one), `ADAPTIVE=0\|1` (mesh only the print area; default `adaptive_mesh`, 0 in the factory one); 1.4: `SOAK=` (bed heat soak seconds, 0 none); 1.19: `BRIM=` (brim width in mm, 0-50, the prime line keeps that much further from the objects; not a number: ignored with a console line) | Home, heat, purge, brush, Z check or mesh, load the first tool or prime line (macros/ `print_start.cfg`; factory: the stock start) | 1.0 |
| `PRINT_END` | `MAX_Z=` (optional: the print's tallest point from the slicer, OrcaSlicer's `[max_layer_z]`; not a number: ignored with a console line) | Retract, lift, park, heaters/fans/motors off. The park (also `CANCEL_PRINT`'s, and the pause park and the IFS swap's lift) goes at least 10 mm below the print's tallest part, which the printer samples during the print, before it crosses the plate (a print by object, Discord report #15) | 1.0; `MAX_Z=` unreleased |
| `CANCEL_PRINT` | | Cancel, park, heaters and fans off | 1.0 |
| `PAUSE`, `RESUME`, `CLEAR_PAUSE` | Klipper's | 1.19: in a print, homed, with `_KILN_PAUSE_PARK` `enable` on (the default), `PAUSE` retracts `retract` mm, lowers the bed `lift` mm (at least Z5; capped at the bottom switch minus the G-code offset and the mesh's highest point, as `PRINT_END`'s park; the bed already there: no move), then goes into the purge box: out of the box column along Y first, X only at Y 220 or less, into the box along Y. A second `PAUSE` while paused moves nothing. After `standby_wait` minutes the nozzle goes to `standby_temp` when that is lower than its target. `RESUME` after a parked pause: back into the box if the head was moved, `M109` to the higher of the target now and the one before the pause or standby when lower or cooler (5 C), the retract back plus `prime` mm, `_NOZZLE_BRUSH` (its passes by material) when `wipe`, out along Y, Y then X over the print at the park height (or higher, after `M600`), then Klipper's `RESUME` lowers Z and restores the G-code state. Not parked (not homed, not in a print, `enable` off): Klipper's moves as before. `CANCEL_PRINT` from a parked pause drops the standby and parks as always | 1.0 |
| `SET_PAUSE_NEXT_LAYER` | `[ENABLE=1\|0]` `[MACRO=PAUSE]` | Pause when the next layer starts (the next `SET_PRINT_STATS_INFO CURRENT_LAYER=`), once; `MACRO=` the command to run in place of `PAUSE` (`M600`), kept until changed. State: `printer['gcode_macro SET_PRINT_STATS_INFO'].pause_next_layer` (`enable`, `call`). Before 1.24: the zmod-compat plugin's | 1.24 |
| `SET_PAUSE_AT_LAYER` | `[ENABLE=1\|0]` `[LAYER=<n>]` `[MACRO=PAUSE]` | Pause when layer `LAYER` starts, once; `LAYER=` alone switches it on, `ENABLE=1` alone uses the layer set before. State: `...pause_at_layer` (`enable`, `layer`, `call`). The next layer's pause goes first when both are set. Before 1.24: the zmod-compat plugin's | 1.24 |
| `SET_PRINT_STATS_INFO` | Klipper's (`TOTAL_LAYER=` `CURRENT_LAYER=`) | Klipper's own (renamed `_SET_PRINT_STATS_INFO_BASE`, internal), then the two pauses above when `CURRENT_LAYER=` is given. A file that never sends it never pauses at a layer (`docs/orcaslicer.md`). Before 1.24: the zmod-compat plugin's | 1.24 |
| `_PRIME_LINE` | `FORCE=1` | Prime line in front of the print area (`variable_prime_line`); macros/ `prime_line.cfg` | 1.0 |
| `_PURGE_BOX` | | Into the purge box (no offsets applied) | 1.0 |
| `_PURGE_WIPE` | | Wipe on the box edge, ending outside; 1.18: at the config's velocity limits and 100 % speed, the caller's put back after; 1.19: the acceleration and corner speed capped by `_KILN_BOX_MOTION` | 1.0 |
| `_NOZZLE_BRUSH` | 1.18: `PASSES=` (1-5) | Brush the nozzle across the box; 1.18: as `_PURGE_WIPE`, and `PASSES=` times stock's strokes, else the macro's `variable_material_passes` for the loaded IFS slot's type (`{'PETG': 2}`), else `variable_passes` (1); 1.19: the acceleration and corner speed capped by `_KILN_BOX_MOTION` | 1.0 |
| `_KILN_BOX_MOTION` | `CONFIG=1` | The velocity limits of the moves at the purge box (layer shifts after colour changes, issue #117 thread): `SET_VELOCITY_LIMIT` with the acceleration at most `variable_accel` (5000 mm/s²) and the square corner velocity at most `variable_square_corner_velocity` (5 mm/s), never above the config's; 0 for either: no cap. `CONFIG=1`: from the config's limits (`printer.configfile.settings.printer`, as `_PURGE_WIPE` and `_NOZZLE_BRUSH` use it), else from the limits in effect. It doesn't put anything back: the caller reads `printer.toolhead` before and sends its own `SET_VELOCITY_LIMIT` after. `_PURGE_WIPE`, `_NOZZLE_BRUSH`, the pause park, the IFS swap templates' moves at the box and zmod-compat's `_GOTO_TRASH`/`_SBROS_TRASH` use it; a plugin's own moves at the box can too. Variables: the owner's settings (`local.cfg`), read only | 1.19 |
| `_KILN_MOTION_RESET` | | Speed and flow factor 100 % (`M220 S100`, `M221 S100`), velocity limits from the config (`printer.configfile.settings.printer`); `PRINT_START`, `PRINT_END` and `CANCEL_PRINT` run it. A plugin's own print start or end can call it | 1.18 |
| `KILN_POWER_OFF_WHEN_COOL` | `[TEMP=<C>]` (default and lowest: the hotend fan's `heater_temp`, 50; at most 100), `[TIMEOUT=<s>]` (60-86400, 3600), or `CANCEL=1` | Switch the printer off once the print has ended and the nozzle has cooled: armed during a print (a print end, after `PRINT_END`) it waits for the print to complete; a cancel, an error, a cleared print or a new print forgets it, and it never switches off while paused. Then every 10 s: nozzle heater off and below `TEMP`, Klipper idle (`idle_timeout` not `Printing`), then Moonraker's `shutdown_machine` (as `/machine/shutdown`: refused while start-up hasn't finished or the recovery OS is being written). Not cool within `TIMEOUT` s of the end: gives up, a console error line. Armed outside a print: from now. `CANCEL_PRINT` cancels it at once. A Klipper restart forgets it. Without the `power-relay` plugin (or another mains switch) this only shuts Kiln OS down; a console line says so when that plugin isn't enabled. Variables (read only): `armed` (0/1), `phase` (`""`, `print` waiting for the end, `cooling`), `temp`, `timeout`, `waited` (s since the end), `print_time` | 1.19 |
| `TRASH_OFFSET` | `X=` `Y=` (mm from the factory spot, -10..10 / -14..2), `DX=` `DY=` (added), `[MOVE=1]`, or `RESET=1` (back to unit.cfg's) | Move the purge box spot, saved; shows it without parameters | 1.5 |
| `M106` / `M107` | `S` 0-255, `P`/`T` index (2, 101, 102 ignored; 1.15: 2 and 101 drive `fan_generic chamber_fan` when it is defined, 102 still ignored) | Part fan (`fan_generic fanM106`); 1.15: the aux part fan (`chamber_fan`, the `aux-fan` plugin) | 1.0 |
| `M900` | `K=` `[E=]` | Pressure advance, Marlin style | 1.0 |
| `SET_GCODE_OFFSET` | Klipper's; `Z=`/`Z_ADJUST=` also saved as `zoffset` | Print Z offset. 1.13: a Z offset outside the macro's `min_z`..`max_z` (-1.0 to 1.0 mm, without `_CHECK_Z_APPLY`'s `drift`) is refused, nothing set or saved. 1.14 (issue #111): every save prints "Z offset saved: <z> mm"; while `printer.print_stats.state` is `printing` or `paused` only `Z_ADJUST=` is saved, as the saved `zoffset` (else `unit.cfg` `z_offset`) plus the step, range-checked on that value (from the live offset while `printer.ad5x_setup` is in its `zoffset` step, `running` or `waiting_user`), a `Z=` is applied and not saved (one console line says so), except while `printer.ad5x_setup` is in its `zoffset` step with state `running`; `PRINT_END` and `CANCEL_PRINT` set `_CHECK_Z_APPLY` `drift` to 0 and the live offset to the saved one (no move); so does each Klipper start, about 1 s after, when print_stats is not `printing`/`paused`, the wizard is not in its `zoffset` step and Z is not homed | 1.0 |
| `M190` | `S=<°C>` or `R=<°C>` (Marlin's) | 1.14: Kiln's macro, Klipper's own renamed `M190.1`. `S` sets the bed and waits only until it is within 1 °C below (through `_PRINT_START_WAIT`, which a cancel ends), never for it to cool down, as Marlin and Flashforge's firmware; `R` waits either way (`M190.1`); `S0` or no `S` sets the bed off without waiting. Before 1.14 Klipper's `M190`, which waits within 1 °C either way | 1.0 |
| `BED_MESH_CALIBRATE` | Klipper's; 1.7: `FORCE=1` | Tares the strain gauges first, saves the centre Z after; 1.7: while a print runs, skipped after `PRINT_START`'s mesh (or another mesh) of that print (a console line says so) unless `FORCE=1`, `PROFILE=` or `ADAPTIVE=0` (issue #73) | 1.0 |
| `LINE_PURGE`, `VORON_PURGE` | `FORCE=1` | The zmod-compat plugin's (or another config's) purge line; Kiln adds: while a print runs, skipped after `PRINT_START`'s prime line or another of these that ran in that print, unless `FORCE=1` (issue #73). Only there when a plugin or config defines it | 1.7 |
| `SAVE_CONFIG` | Klipper's | PID and input shaper results go to `ad5x-tuning.cfg`, a probe `z_offset` becomes the saved print Z offset; the rest as Klipper | 1.5 |
| `WEIGHT_TARE`, `LOAD_CELL_TARE` | | Zero the bed strain gauges | 1.0 |
| `WEIGHT_MONITOR` | `[START=1\|0]` `[RATE=hz]` (0.5-10, default `monitor_rate` 5) `[RESET_PEAK=1]` `[REBASE=1]` | Background reading of the bed force: the raw count a few times a second, the force in grams above a baseline that follows slow drift (bed heat, the print's weight) but not a push (`baseline_band` 100 g, `baseline_tc` 30 s). A reading is skipped while a tare or another weighing command has the board. Reports the state | 1.10 |
| `Z_OFFSET_ESTIMATE` | `[X=]` `[Y=]` `[MAX_FORCE=]` `[STEP=]` `[CLEAN=0]` `[SAVE=1]` | Estimate the print Z offset from the bed load cells (homed first); result in `printer.ad5x_zestimate`; `SAVE=1` sets it when the fit is good | 1.5 |
| `SAFE_AREA` | `[ENABLE=0\|1]` | The safe area for moves sent by hand ("Manual moves: the safe area"): shows it, its Z floor and where the floor comes from; `ENABLE=0` lets jogs and console moves use the whole machine range until Klipper restarts, `ENABLE=1` limits them again (refused when `[ad5x_envelope] enable: False` or the module could not start) | 1.18 |
| `LOAD_FILAMENT`, `UNLOAD_FILAMENT`, `CLEAR_NOZZLE`, `AUTO_FULL_BED_LEVEL` | as in macros/ `quick_actions.cfg` | Screen quick actions | 1.0 |
| `SCREWS_TILT_CALCULATE` | Klipper's (`DIRECTION=`, `MAX_DEVIATION=`, ...) | Probe at the four bed screws (`[screws_tilt_adjust]` in `ad5x.cfg`) and show the turns; tares the strain gauges over screw1 and makes one uncounted `PROBE` there first, refuses when not homed; results in Klipper's `printer.screws_tilt_adjust` | 1.8 |
| `BED_LEVEL_SCREWS_TUNE` | `BED_TEMP=` (80), `EXTRUDER_TEMP=` (130; 0 leaves a heater off), `DIRECTION=CW\|CCW` | zMod's bed screw levelling (macros/ `quick_actions.cfg`): heat, home if needed, `SCREWS_TILT_CALCULATE`, nozzle to the bed centre 50 mm up; heaters stay on; refused during a print | 1.8 |
| `_PRINT_STATUS` | `MSG=` (none: clear) | Status line on the screen (`M117`) and the console | 1.0 |
| `GET_FILAMENT_VALUE`, `GET_CUT_VALUE` | | Raw ADC of the toolhead filament sensor / the cutter sensor (stock names) | 1.0 |
| `HEATER_IDLE_TIMEOUT` | `[MINUTES=]` (at least 5) | Minutes with no print and no heater change before the heaters go off; saved; shows it without parameters | 1.5 |
| `KILN_Z_MODE` | `[MODE=mesh\|auto\|stock]`; 1.19: `none` | What `PRINT_START` (macros/ `print_start.cfg`) does about Z before each print, saved as `kiln_z_mode` (issue #111): `mesh` (the default) a new mesh of the print area (`adaptive_mesh: 0`: the whole bed); `auto` tare and probe the bed centre, its drift from the centre saved with the full mesh added to the saved Z offset for that print when at most `_CHECK_Z_APPLY`'s `auto_max` (0.30 mm) either way, else (or no saved centre or `default` mesh) a mesh of the print area for that print; `stock` the stock centre check (drift shown, not applied); 1.19: `none` no tare, probe or mesh: the saved `default` mesh loaded (`BED_MESH_PROFILE LOAD=default`) and the saved Z offset (`_CHECK_Z_APPLY` `drift` 0), the start stopped before anything heats or moves when no `default` mesh is saved, a `soak_mode` "probe" soaks by time. A file's `LEVEL=1` meshes, `LEVEL=0` probes the centre (auto, else stock; in mode none too). No mode saved: `mesh_every_print` and `apply_drift` as before. Every start prints one `Z before print: ...` line (and, since v1.2.1, one `Z offset for this print: ...` line after it). No `MODE`: shows the mode. The factory `PRINT_START` ignores it | 1.14 |
| `M300` | `[S=Hz]` `[P=ms]` | A beep on the speaker | 1.4 |
| `PLAY_MIDI` | `FILE=` | A MIDI file from the config folder's `midi/` or the image's sounds | 1.4 |
| `PLAY_SOUND`, `SOUND_STOP` | `EVENT=` startup\|start\|complete\|error\|cancelled\|paused\|refill | An event's sound / stop | 1.4 |
| `SOUND_SETUP` | `[ENABLE=0\|1]` `[VOLUME=0-100]` `[<EVENT>=<file>\|0]` | Speaker settings | 1.4 |
| `BED_SOAK_CALIBRATE` | `BED=` `[POINTS=5\|1]` `[NOZZLE=140]` `[INTERVAL=]` `[STABLE=0.005]` `[WINDOW=120]` `[MAX=1500]` `[FORCE=1]` | Measure the bed's settling after heating (`docs/print-start.md`) | 1.4 |
| `BED_SOAK_ENABLE` | `[ENABLE=0\|1]` | The soak on/off for every print, saved | 1.4 |
| `BED_SOAK_START`, `BED_SOAK_WAIT` | `BED=` `FROM=` `[SECONDS=]` `[MODE=time\|probe]` `[POINTS=]` | `PRINT_START`'s soak | 1.4 |
| `SET_NOZZLE_SIZE` | `SIZE=` 0.2\|0.25\|0.4\|0.6\|0.8\|1.0 `[RESTART=0]` | Saved in `nozzle.cfg`, Klipper restarts | 1.4 |
| `CONFIG_BACKUPS` | `ACK=1` (clear the notice) | List `macros/` files an update replaced and the backups of edited ones | 1.1 |
| `LOG_MODE` | `[MODE=short\|extended]` `[HOURS=]` | How much of Klipper's Stats line goes to `klippy.log` (short: once a minute while active; extended: every second, as upstream); `HOURS=` back to short after that long; saved; shows it without `MODE` (`docs/logs.md`) | 1.5\* |
| `G10`, `G11`, `SET_RETRACTION` | Klipper's `[firmware_retraction]` | | 1.0 |
| `G2`, `G3`, `G17`-`G19` | Klipper's `[gcode_arcs]` | | 1.0 |

### Print start helpers (1.13)

The steps Kiln's print starts are built from (macros/ `print_start.cfg`,
`ad5x.cfg`). A plugin that writes its own start, colour change or end
sequence (the kiln-sequences plugin) calls them, so its sequence handles
a cancel, the issue #73 marks and the saved Z offset as Kiln's start
does. From 1.13 they keep these names, parameters and guarantees within
1.x, and work the same on Python klippy and on kiln-host
(docs/kiln-host.md): they are macros, and the module they use, Kiln's
`ad5x_soak` (the heating wait, the cancel flag), has its own port in
kiln-host.

**An exception to the naming rule.** These names start with `_`, while
new public names don't ("Public and internal names"). They were Kiln's
internal start steps first, and plugins call them under these names, so
they keep them. The other steps of the start stay internal.

| Macro | Parameters | Guarantees | Since |
|---|---|---|---|
| `_PRINT_START_WAIT` | `HEATER=extruder\|heater_bed`, and at most one of `MINIMUM=<C>`, `MAXIMUM=<C>` | Waits for that heater; it sets no target (set it first with `M104`/`M140`). Without `MINIMUM`/`MAXIMUM`: as `M109`, until the heater has settled at its target (at once when the target is 0). `MINIMUM=`: until at or above it, as `TEMPERATURE_WAIT` (`PRINT_START` waits for the bed with `MINIMUM={bed - 1}`, so a hot bed is never waited on to cool). `MAXIMUM=`: until at or below it, a cooling wait (the part fan is yours to switch). A cancel during the print start ends the wait within a second with "Print start cancelled". Without `ad5x_soak`: `TEMPERATURE_WAIT` / `M109`, which a cancel doesn't end early | 1.13 |
| `_PRINT_START_CHECK` | none | Stops the running start with the error "Print start cancelled" when a cancel arrived during it (`printer.ad5x_soak.cancel`); otherwise, and without `ad5x_soak`, nothing. A cancel waits for the whole start (one G-code command) to end, so call this between steps; a probe, mesh or IFS swap already running is finished first. The waiting `CANCEL_PRINT` then runs as on any cancel | 1.13 |
| `_KILN_START_DONE` | `RESET=1`, or `STEP=mesh\|line`; 1.19: `STEP=probe` | `RESET=1`: nothing of this start done yet (both marks -1); call it first in a start sequence and in an end sequence (`PRINT_END` and `CANCEL_PRINT` do). `STEP=mesh` after the start's bed mesh, `STEP=line` after its prime line (`_PRIME_LINE` notes it itself): while a print runs, a later `BED_MESH_CALIBRATE`, `LINE_PURGE` or `VORON_PURGE` in the same print is skipped with a console line (1.7, issue #73). Outside a print `STEP=` notes nothing. Variables (read only): `mesh`, `line`, the print time of that step, -1 not in this print. 1.19: `STEP=probe` after a probe at the bed's front edge (X60 Y-3; `KILN_EDGE_PROBE` does it), variable `probe`; `RESET=1` clears it too, loading a file doesn't | 1.13 |
| `_SET_GCODE_OFFSET` | Klipper's `SET_GCODE_OFFSET` parameters (`Z=`, `Z_ADJUST=`, `MOVE=`, ...) | Klipper's own `SET_GCODE_OFFSET`, under the name Kiln's `SET_GCODE_OFFSET` renames it to: sets the offset without saving it as `zoffset`. For a temporary offset, `Z=0` at the start of a start sequence; the print's offset then comes from `_APPLY_Z_OFFSET` or `_CHECK_Z_APPLY` | 1.13 |
| `_CHECK_Z_APPLY` | 1.14: `[MODE=auto\|stock\|drift]` (none: `drift` with `apply_drift: 1`, else `stock`; pass `printer['gcode_macro KILN_Z_MODE'].mode` when it is `auto` or `stock` to follow the owner's setting), `[FILE=1]` (the line says the file's `LEVEL=0` chose it); without them, as in 1.13. Variables: `drift` (mm it added to the offset; set it to 0 at the start of a start sequence, `SET_GCODE_VARIABLE MACRO=_CHECK_Z_APPLY VARIABLE=drift VALUE=0`, before any `SET_GCODE_OFFSET`); `apply_drift`, `max_rise`, 1.14: `auto_max` (read only, the owner's `local.cfg` settings) | The centre Z check's end, after a `WEIGHT_TARE` and `PROBE` at the bed centre (X107.5 Y107.5): compares the centre with the one saved with the full mesh (`ad5x_center_z`). `stock`/`drift`: loads the saved `default` mesh, sets the saved Z offset (`_APPLY_Z_OFFSET`; plus the drift in `drift` mode between -0.5 and 2.0 mm); stops the start when no centre is saved, or the centre is more than `max_rise` (0.5 mm) above it with the drift not applied. `auto`: within `auto_max` (0.3 mm) either way the `default` mesh and the saved offset plus the drift; further off, or no saved centre or `default` mesh, `BED_MESH_CALIBRATE ADAPTIVE=1`, `_KILN_START_DONE STEP=mesh` and the saved offset instead (no error). Then `G1 Z5 F800`. One `Z before print: ...` console line. `drift` holds what it added, so a later `SET_GCODE_OFFSET` saves the offset without it | 1.13 |
| `_APPLY_Z_OFFSET` | `[DRIFT=<mm>]` (added, not saved; 0) | Sets the print Z offset (`MOVE=1`): the saved `zoffset.z`, else unit.cfg's `z_offset`, on top of whichever mesh is loaded. Call it after a new mesh. A saved offset outside `SET_GCODE_OFFSET`'s `min_z`..`max_z` is an error (the start stops). Since v1.2.1 it prints one console line, `Z offset for this print: <z> mm (saved <z>)`, with ` + centre <drift>` when `DRIFT=` is not 0 (`unit.cfg z_offset <z>` instead of `saved <z>` when none is saved): call it once per print start | 1.13 |
| `_PRINT_START_TOOL` | `CHANNEL=<slot 1-4>`; `[FLUSH=<mm>]` | The start's first-colour load: `IFS_SWAP CHANNEL=`, which as the print's first swap purges in full at the box, or only primes when the slicer purges (nopoop modes 0 and 2). `FLUSH=` is passed on to `IFS_SWAP` (mm per purge round, 0 or more; absent or empty: the swap's own, as before 1.13; text stops the start before the swap). The owner may replace it in `local.cfg`: call it rather than `IFS_SWAP`, so that version runs (it gets `FLUSH=` too and may ignore it) | 1.13 |
| `KILN_EDGE_PROBE` | none | 1.19. `G90`, `G1 Z5 F800`, `G1 X60 Y-3 F30000`, `WEIGHT_TARE`, `PROBE` (the front edge, as the factory start's Z check), then `_KILN_START_DONE STEP=probe`. For `KILN_EDGE_SCRUB` right after it | 1.19 |
| `KILN_EDGE_SCRUB` | none | 1.19. Stock's bed-edge scrub (its `checkZ`, as the factory start): part fan on, along the edge from X60 to X150 at Y-3, 0.3 then 0.1 mm above where the edge probe triggered, nozzle to 140 C (`M104 S140`), 2 s later up to Z5, waits there for 140 (`_PRINT_START_WAIT`, which a cancel ends), part fan off, "Cleaning nozzle on the bed edge" on the screen, `_PRINT_START_CHECK` before and after. Leaves the nozzle at 140: heat to print temperature afterwards. Refused (an error, the start stops) outside a printing print (paused too), without `KILN_EDGE_PROBE` (`_KILN_START_DONE` `probe`) in this print, or when the last `PROBE` was more than 0.5 mm from X60 Y-3 (a centre probe after it). With the nozzle-guard plugin armed: `NOZZLE_GUARD ARM=0` before the scrub and `ARM=1` after it (a new baseline; the print's largest push is kept) | 1.19 |

`PRINT_START`'s settings (`[gcode_macro PRINT_START]`, set in
`local.cfg`) are readable API from 1.13, as
`printer['gcode_macro PRINT_START']` ("Printer objects"). Read them; the
owner sets them. They are in macros/ `print_start.cfg` only; the factory
start (`ad5x.cfg`) has none of them (it meshes only with `LEVEL=1`):
check that a variable is there before using it.

| Variable | Default | Meaning | Since |
|---|---|---|---|
| `mesh_every_print` | 1 | 1 = a new mesh every print, 0 = the stock centre Z check against the saved mesh. 1.14: only while no `KILN_Z_MODE` is saved (`printer['gcode_macro KILN_Z_MODE'].mode` is the one in use) | 1.1 |
| `adaptive_mesh` | 1 | That mesh covers only the print area (1) or the whole bed (0) | 1.1 |
| `retract` | 3 | mm a first-colour change leaves retracted after its purge; the prime line puts it back | 1.1 |
| `soak_per_degree`, `soak_max` | 3, 600 | Bed soak without a calibration: seconds per degree the bed rose, at most `soak_max` seconds | 1.4 |
| `soak_mode`, `soak_points` | `"time"`, 1 | `"probe"`: probe until Z stops moving instead of waiting (1 = the centre, 5 = also the corners) | 1.4 |
| `standby_temp` | 140 | C, the nozzle while homing, brushing, soaking and probing | 1.13 |
| `brush_temp` | 180 | C, after a first-colour change the nozzle is brushed once it has cooled to this | 1.13 |
| `z_speed` | 15 | mm/s, the bed's long moves in the start | 1.13 |
| `z_lift` | 5 | mm the bed is lifted off the bottom Z switch before homing when it rests on it | 1.13 |
| `box_z` | 5 | Z at the purge box | 1.13 |

### Several tools (1.27)

On a printer with more than one hotend (`device.json` `tool.multi`; the
Creator 5), its config loads `[kiln_tools]` and includes kiln-tools.cfg
(klipper/common/kiln-tools.cfg). A printer with one hotend has none of
these; check `'kiln_tools' in printer` first.

| Command | Parameters | What | Since |
|---|---|---|---|
| `KILN_TOOL_TEMP` | `[T=<n>\|HEATER=<extruder name>]` `S=<C>` `[WAIT=1]`; `T= S= STORE=1`; `T= S= IDLE=1`; `RESET=1` | Sets that hotend's target and keeps S as the tool's print temperature (for its tool change). No `T`/`HEATER`: the tool in use, else Klipper's active extruder. S outside the hotend's `min_temp`..`max_temp` is refused, never queued. `WAIT=1` waits as `M109` (a cancel during the print start ends it). A tool not in use heats where it waits only on a printer whose docks allow it (`tool.multi` `idle_heating`), else its temperature is kept, with a console line. At most `max_heating` hotends heat up at once: one more waits in `heat_queue`, then is set; a queued heat-up that fails is dropped alone, with a console line. `STORE=1`: keep S as tool n's temperature only. `IDLE=1`: tool n's idle temperature in a print (S=0 drops it). `RESET=1`: forget the kept, idle and queued temperatures | 1.27 |
| `KILN_REQUIRE_TOOL` | `T=<n>` (-1: none) `[WHAT=<name>]` | Stops with an error unless tool n is in use and every other tool parked (`T=-1`: all parked); asks the tool changer when it runs | 1.27 |
| `M104`, `M109` | `S=` `[T=]` | kiln-tools.cfg: `KILN_TOOL_TEMP` (`M109`: `WAIT=1`); without T the tool in use | 1.27 |
| `SET_HEATER_TEMPERATURE` | Klipper's | kiln-tools.cfg: a hotend through `KILN_TOOL_TEMP HEATER=`, every other heater as Klipper's | 1.27 |
| `SET_PRESSURE_ADVANCE` | Klipper's, 1.27: `[T=<n>]` | With tools sharing one extruder motor: kept per tool (`T=`, `EXTRUDER=` a hotend, default the tool in use, else the active extruder's) and put on the motor at each pick-up | 1.27 |
| `M900` | `K=` | kiln-tools.cfg: the tool in use's pressure advance | 1.27 |
| `ACTIVATE_EXTRUDER` | Klipper's | Klipper's, then the shared motor gets that tool's pressure advance | 1.27 |
| `TURN_OFF_HEATERS` | Klipper's | Empties `kiln_tools`' heat-up queue, then Klipper's | 1.27 |
| `KILN_SET_MATERIAL`, `KILN_MATERIALS` | "A plugin that manages the filament" | Each tool's material (`[kiln_materials]`) | 1.27 |
| `KILN_NOZZLE_WIPE` | `[PLAN=1]` | With a wiper set up (`[kiln_nozzle_wipe]`): travel to it at its `travel_z`, the strokes, back up; refused unless X, Y and Z are homed, every point is in the axis limits and outside `keep_out`, and (with `kiln_tools`) a tool is in use. `PLAN=1` lists the moves only. No wiper: a console line, nothing moves | 1.27 |
| `KILN_NOZZLE_WIPER` | `[KIND=silicone\|brush\|bed_edge\|none]` `[X=] [Y=] [Z=] [DIRECTION=x\|-x\|y\|-y] [LENGTH=] [STROKES=] [STEP=] [AUTO=0\|1]`; `HERE=START\|END\|TOUCH`; `FIND=START\|END` | The wiper's settings without the guided step; no parameters shows them. Checked against the axis limits, `keep_out` and `z_min` before they are saved. Nothing moves but `FIND=` (homes X and Y) | 1.27 |
| `NOZZLE_WIPER_SETUP` | | The printer's macro: the setup wizard's wiper step on its own (`SETUP_WIZARD_STEP STEP=wiper`) | 1.27 |

### IFS (`klipper/ad5x/extras/ifs.py`)

| Command | Parameters | What | Since |
|---|---|---|---|
| `T0`-`T3` | | Load the slot the tool map names (macros in `ifs.cfg`); with more channels (`[ifs] channels`, 1.26), `T4`-`T15` up to `T<n-1>` are the module's commands and work the same: registered while the channel count covers them (none with one IFS), a name a macro or plugin already defines stays theirs | 1.0 |
| `IFS_SWAP` | `CHANNEL=` `[TEMP=]` `[FLUSH=mm]` `[ROUNDS=]` `[PURGE=0\|1]` `[HOME=1]` | Change to a slot. To the loaded slot: nothing to do, unless `printer.ifs.loaded_source` is `adopted` (then loaded again, 1.9). Not homed: refused; `HOME=1` (1.9): an idle printer homes first (`printer.ifs.phase` `homing_printer`), never during a print or a pause | 1.0 |
| `IFS_LOAD` | `SLOT=` `[TEMP=]` `[PURGE=0\|1]` `[HOME=1]` | Load a slot, unloading the loaded one first; `HOME=1` as `IFS_SWAP` (1.9) | 1.0 |
| `IFS_UNLOAD` | `[SLOT=]` `[TEMP=]` `[HOME=1]` | Cut and unload; the lane stays threaded. Refused while `printer.ifs.tube_blocked` (1.9); `HOME=1` as `IFS_SWAP` (1.9) | 1.0 |
| `IFS_EJECT` | `SLOT=` `[HOME=1]` | Pull a slot's filament out of the IFS (unloads the nozzle first when it is the loaded one; `HOME=1` as `IFS_SWAP`, 1.9) | 1.0 |
| `IFS_PREFEED` | `CHANNEL=` (not the loaded one) | Feed a new spool up to the IFS, as stock does | 1.0 |
| `IFS_MAP_TOOL` | `TOOL=` `SLOT=`, or `RESET=1` | Tool map for this print | 1.0 |
| `IFS_MAP_MODE` | `[MODE=fixed\|loaded]` `[ZMOD=1]` | Tool map mode, saved: fixed (`T0`-`T3` -> slots 1-4) or loaded (tools use the slots with filament); `ZMOD=1` puts the mode back at the print's end (zmod-compat's `START_PRINT`); shows it without `MODE` | 1.5 |
| `IFS_SET_MATERIAL` | `SLOT=` `[TYPE=]` `[COLOR=]` `[TEMP=]`; 1.12: `[SPOOL_ID=]` `[VENDOR=]` `[NAME=]` `[FILAMENT_ID=]` `[BED_TEMP=]` (the spool's details, absent = keep, empty = clear, a new `TYPE=` clears those not given with it; text with spaces or `#` in double quotes; into `lane_data`; see History, 1.12) | Slot material | 1.0 |
| `IFS_SET_COLOR` | `CHANNEL=` `COLOR=` | Slot colour | 1.0 |
| `IFS_SET_CHANNEL` | `CHANNEL=` (0 = none loaded) | Tell the module what is loaded (`loaded_source` `user`, 1.9). While `tube_blocked` only `CHANNEL=0` (pulled out by hand), which lifts it (1.9) | 1.0 |
| `IFS_STATUS`, `IFS_MATERIALS`, `IFS_STOP`, `IFS_RESET_DRIVER` | | Show state / materials, stop feeding, recover after a fault | 1.0 |
| `IFS_AUTO_REFILL` | `[ENABLE=0\|1]` (1.2) `[MATCH=exact\|similar\|any]` (1.4) | Auto-refill on runout | 1.2 |
| `IFS_RUNOUT` | | The toolhead sensor's runout (`[adc_filament_sensor toolhead]` `runout_gcode`, after its pause): an armed auto-refill (`printer.ifs.refill_pending`) loads the backup slot, maps the tools to it and resumes; nothing armed: nothing, the print stays paused. A plugin with its own toolhead runout handling calls it from there | 1.19 |
| `IFS_PURGE_TEST`, `IFS_PURGE_RESULT`, `IFS_SET_FLUSH` | `IFS_SET_FLUSH LENGTH=` or `RESET=1` | Purge tuning | 1.0 |
| `IFS_TUNE` | `[CHANNEL=]` `[SPEED=1]` `[LOAD=1]` `[UNLOAD=1]` `[TUBE=0]` `[TEMP=]` `[HOME=1]` | Swap tuning, all steps; saved in `variables.cfg`. `HOME=1` (1.9) for the unload of a loaded slot, as `IFS_SWAP` | 1.0 |
| `IFS_TUNE_SPEED`, `IFS_TUNE_LOAD` | `[CHANNEL=]` | One tuning step: the feed speed / each slot's load distance | 1.0 |
| `IFS_TUNE_UNLOAD` | `[CHANNEL=]` (loads it first when nothing is loaded) `[TUBE=1]` | One tuning step: the unload length | 1.0 |
| `IFS_TUNE_RESET` | | Forget the tuning | 1.0 |
| `IFS_FIND_HEAD_SLOT` | `[TEMP=]` `[SLOT=n]` `[HOME=1]` | Filament in the toolhead from a slot Kiln doesn't know (loaded before the install): cut; retract the extruder alone the unload length; if that cleared the toolhead sensor the slot can't be found this way (the strand goes back, `find_result` `pick`, or `tube` if it stayed above the sensor); else pull each slot with filament back that far, lane only, feeding a wrong one back, until one clears the sensor; that one is fed back to the sensor to confirm, then unloaded. Heats like `IFS_UNLOAD`, to at least `[ifs] find_temp` (240) when a slot it may try has no material. Nothing moves when the toolhead is empty or the slot is known (Kiln loaded it or the user named it: a slot only adopted at startup, `loaded_source` `adopted`, is found like an unknown one, tried first). No slot clears: an error (pull the filament out by hand). A failure or stop after the strand left the sensor sets `tube_blocked` (`find_result` `tube`; the error names the slot when it was known). `SLOT=n`: the user names the slot (recorded as loaded; with `tube_blocked`, lane n is pulled back out of the tube) | 1.9 |

Swap templates in `[ifs]` a plugin may replace (same parameters). A
later definition replaces a whole template. Templates must not call
`IFS_*` commands.

| Template | Parameters | When | Since |
|---|---|---|---|
| `before_gcode` | `OLD`, `NEW` | Start of a swap (saves the G-code state `ifs_swap`) | 1.0 |
| `cut_gcode` | `OLD`, `NEW`; 1.5: `AT_PRINT=1` when the swap primes at the print (go back to the print position, before_gcode's saved state, instead of the box) | The cut | 1.0 |
| `unload_gcode` | `OLD`, `NEW`, `LENGTH`, `SPEED`, `RETRACT` (1 when the template retracts the extruder, 0 on IFS Klipper firmware where the module retracts it with the feeder) | The unload | 1.0 |
| `purge_start_gcode` | `OLD`, `NEW`, `ROUND`, `ROUNDS` | Before each purge round | 1.0 |
| `purge_gcode` | `OLD`, `NEW`, `ROUND`, `ROUNDS`, `FLUSH`, `FLUSH_SPEED` | Each purge round | 1.0 |
| `prime_gcode` | `OLD`, `NEW` | After a prime-only swap at the box (macros/ `ifs_templates.cfg`) | 1.0 |
| `prime_at_print_gcode` | `OLD`, `NEW` | After a prime at the print position, instead of `prime_gcode` (macros/ `ifs_templates.cfg`) | 1.5 |
| `after_gcode` | `OLD`, `NEW` | End of a swap: back to the print as stock, Z still up, the bed lowered, Y, then X, then Z (to the position `before_gcode` notes; a replaced `before_gcode` that doesn't note it gets one `RESTORE_GCODE_STATE MOVE=1`) | 1.0 |
| `abort_gcode` | `OLD`, `NEW` | A swap failed or was stopped after `before_gcode` ran: put back the state without moving | 1.5 |

Options a plugin may set: `purge_mode_variable`, `prime_length`,
`prime_at_print` (1.5), `enable` (1.5, "A plugin that drives the IFS"),
and the documented lengths, speeds and timeouts in `ifs.cfg` (1.0).

Purge decision of a swap: `PURGE=` if given; else, while
`print_stats.state` is `printing` and `purge_mode_variable` is set, that
save variable: 0 or 2 = prime only, other = purge; else purge. A swap
that only primes does it at the print position (1.5; no
`purge_start_gcode`) when `prime_at_print` is on, the variable is 0,
`print_stats.info.current_layer` is 2 or more, the toolhead had filament
to cut, and `exclude_object` lists objects with outlines, none of them
current, the print position at least 5 mm outside each outline's
bounding box; else at the box.

### Power-loss recovery (`klipper/common/extras/ad5x_resume.py`)

| Command | Parameters | What | Since |
|---|---|---|---|
| `RESUME_INTERRUPTED` | `CONFIRM=1` | Continue the print a power cut ended (refused while `printer.ifs.tube_blocked`, 1.9); 1.19: arms the nozzle-guard plugin after the file continues (`NOZZLE_GUARD ARM=1`) when it is on | 1.2 |
| `CLEAR_INTERRUPTED` | | Forget it | 1.2 |

### Setup wizard and plugins

| Command | Parameters | What | Since |
|---|---|---|---|
| `SETUP_WIZARD_STEP` | `STEP=selfcheck\|pid\|mesh\|shaper\|ifs\|trash\|zoffset\|soak\|summary\|finish`, `ACTION=start\|abort\|adjust\|accept\|wizard`; 1.4: `STEP=pid HEATERS=extruder\|bed\|both`; 1.9: `STEP=filament` `[MATERIAL_<n>=]` `[HEAD=<n>\|0\|KEEP\|AUTO]`, `STEP=zoffset HEAD=KEEP`, `ACTION=accept` also confirms the prompt `clear_bed` (a Z offset step now needs two accepts: the offset, then the bed cleared); 1.23 (other printers): a plugin's step names (`printer.kiln_setup.steps`), `ACTION=answer ANSWER=<key>` answers a plugin step's question, a plugin step gets the command's other parameters ("Wizard steps from plugins"); the endpoint `kiln_setup/control` takes `answer` and `params` (an object of the step's parameters) | One wizard step (`docs/setup-wizard.md`); API endpoint `ad5x_setup/control` | 1.0 |
| `SETUP_WIZARD` | | Run the wizard again on the screen (macros/ `quick_actions.cfg`; `SETUP_WIZARD_STEP ACTION=wizard` does the same) | 1.0 |
| `ENABLE_PLUGIN`, `DISABLE_PLUGIN` | `NAME=` `[RESTART=0]`; 1.6: `ENABLE_PLUGIN ROOT=1`, needed for a plugin with root scripts (`docs/plugin-root-hooks.md`); 1.22: `ENABLE_PLUGIN FORCE=1`, the owner's confirmation of a plugin not made for this printer ("Which printers"); 1.23: `ENABLE_PLUGIN` refuses a second plugin that provides the probe, and one on a printer without a probe slot; `DISABLE_PLUGIN` moves a probe plugin's `saved_sections` out of `printer.cfg`'s SAVE_CONFIG block, `ENABLE_PLUGIN` puts them back; both refuse that while Klipper has unsaved SAVE_CONFIG changes; the stock probe's `[probe]` section in `kiln-tuning.cfg` is kept aside while a probe plugin is on and put back when it goes off ("Probe plugins") | Switch a plugin | 1.0 |
| `LIST_PLUGINS` | | The plugins and the API version | 1.0 |
| `INSTALL_PLUGIN` | `NAME=` (a catalog plugin) `[ENABLE=1]`; 1.6: `[ROOT=1]`; 1.22: `[FORCE=1]` (passed to `ENABLE_PLUGIN`) | Clone it into `/data/ad5x/plugins`; 1.7: with its git submodules ("Submodules") | 1.4 |
| `UPDATE_PLUGIN`, `REMOVE_PLUGIN` | `NAME=` (a plugin in `/data/ad5x/plugins`) | `git pull` / switch off and delete; 1.7: `UPDATE_PLUGIN` updates its git submodules too; 1.11: a pinned install (from a catalog entry with `commit`) moves to the catalog's commit instead of pulling; 1.17: an install of one of Kiln's own plugins from the catalog's repository gets pinned; 1.23: `REMOVE_PLUGIN` of an enabled probe plugin moves its `saved_sections` aside first, and the kept copy stays after the removal ("Probe plugins") | 1.4 |
| `UPDATE_PLUGIN_CATALOG` | | Fetch the newest signed plugin list for this OS line in the background (`job` name `catalog`, action `check`); used while its serial is higher than the one the system has (docs/plugins.md "Plugin list updates") | 1.17 |

### Buttons (macros/ `system.cfg`)

Fluidd lists only macros, not module commands; these run one command
each, for its macro panel.

| Macro | Runs | Since |
|---|---|---|
| `PLUGINS_LIST`, `PLUGIN_ENABLE NAME=`, `PLUGIN_DISABLE NAME=` | `LIST_PLUGINS`, `ENABLE_PLUGIN`, `DISABLE_PLUGIN` | 1.1 |
| `IFS_TUNE_RUN [CHANNEL=]`, `IFS_TUNE_CLEAR`, `IFS_INFO` | `IFS_TUNE`, `IFS_TUNE_RESET`, `IFS_STATUS` | 1.1 |
| `CONFIG_BACKUPS_SHOW [ACK=1]` | `CONFIG_BACKUPS` | 1.1 |
| `KILN_MEMORY_MODE [ENABLE=0\|1]` | Moonraker's remote method `kiln_memory_mode` (`docs/api.md`, `/machine/kiln_os/memory`): Extended memory on or off from the next start, or the mode without `ENABLE`; the answer in the console. Printers with 256 MiB answer "not available" | 1.8 |
| `KILN_WEBUI [NAME=fluidd\|mainsail]` | Moonraker's remote method `kiln_webui` (`docs/api.md`, `/machine/kiln_os/webui`): the web interface on port 80, Fluidd or Mainsail, switched at once (no reboot; reload the page), or which one without `NAME`; the answer in the console. Refused while the mainsail-kiln plugin serves both | 1.12 |
| `KILN_HOST` | Moonraker's remote method `kiln_host` without `enable` (`docs/api.md`): the kiln-host switch, the host Klipper runs on and why (a test feature, `docs/kiln-host.md`); changes nothing; the answer in the console | 1.21 |
| `KILN_HOST_ON`, `KILN_HOST_OFF` | Moonraker's remote method `kiln_host` (`docs/api.md`, `/machine/kiln_os/kiln_host`): the Rust Klipper host kiln-host on or off (a test feature, `docs/kiln-host.md`), then Klipper restarts; the answer in the console. Refused while a print runs or is paused | 1.13 |

## Public and internal names

**Public** (plugins, slicer G-code, the screen and other clients may call
them): every command and macro in the tables above. They keep their
names and parameters within a major version.

**Internal** (may change or go in any update; don't call them):

- Every name starting with `_` that is not in the tables above. The
  public ones that start with `_` are older names kept as they were:
  `_PRIME_LINE`, `_PURGE_BOX`, `_PURGE_WIPE`, `_NOZZLE_BRUSH`,
  `_PRINT_STATUS`, and the variables of `_AD5X_UNIT` and
  `_PURGE_BOX_POS` (read only), from 1.19 those of `_KILN_IFS_SWAP_WIPE`,
  `_KILN_PAUSE_PARK` and `_KILN_BOX_MOTION` (the owner's settings, read
  only); and from 1.13 the print start helpers
  (`_PRINT_START_WAIT`, `_PRINT_START_CHECK`, `_KILN_START_DONE`,
  `_SET_GCODE_OFFSET`, `_CHECK_Z_APPLY`, `_APPLY_Z_OFFSET`,
  `_PRINT_START_TOOL`, "Print start helpers"), kept under the names
  plugins already call. New public names don't start with `_`. The other
  steps of the start stay internal (`_PRINT_START_HEAT`,
  `_PRINT_START_LIFT`, `_PRINT_START_TO_BOX`, `_PRINT_START_MESH`,
  `_PRINT_START_END`, `_CHECK_Z`, `_CHECK_Z_SCRUB`, `_HOME_ZXY`; 1.27:
  `_PRINT_START_SLEEP`; 1.19:
  `_KILN_EDGE_SCRUB_MOVES`, `_KILN_POWER_OFF_CHECK`, and the pause park's
  steps and state `_KILN_PAUSE`, `_KILN_RESUME`, `_KILN_PAUSE_STATE`,
  `_KILN_PAUSE_TO_BOX`, `_KILN_PAUSE_STANDBY_APPLY`, `_KILN_RESUME_PRIME`,
  `_KILN_RESUME_TRAVEL`).
- These commands, bench and debugging tools: `IFS_SEND`, `IFS_SELECT`,
  `IFS_FEED`, `IFS_RETRACT`, `IFS_RELEASE`, `IFS_RESET`,
  `IFS_SET_CURRENT`, `WEIGHT_READ`, `WEIGHT_SEND`.
- `IFS_LED` (`[ENABLE=0|1] [SLEEP=0|1]`, the IFS's status light on
  Klipper firmware): for the user and the touch screen, not for plugins
  yet (`docs/api.md`).

The test `tools/test_plugin_api_doc.py` keeps this list and the code in
step.

## Printer objects and status fields

| Object | Fields | Since |
|---|---|---|
| `printer.ifs` | `connected`, `version`, `busy`, `channel` (loaded, 0 none), `state`, `selected`, `inserted[n]`, `colors[n]`, `silk[n]`, `stall[n]` (raw per-slot sensor counts as the IFS reports them, for diagnostics), `channel_count` (n: 4, or, 1.26, what a splitter reports), `board_channels` (1.26: the splitter's count, null for a plain IFS), `active_channel`, `loaded_channels`, `pending_insert_channels`, `activity`, `activity_channel`, `error`, `tool_map` (`"0"`-`"n-1"` -> slot), `tune` (`speed`, `load_dist` (`"1"`-`"n"`), `unload_dist`, `tube_unload`, `running`, `progress`, `message`; tuned values, null where the `[ifs]` defaults apply); 1.2: `auto_refill`, `refill` (last auto-refill message); 1.4: `refill_match`, `refill_backups` (`"1"`-`"n"` -> the slots that would take over, nearest colour first; `[]` none), `refill_notice` (a print loaded a slot with no backup; "" otherwise); 1.5: `map_mode` (`fixed`/`loaded`), `mode` (`mcu`/`serial`), `operation`, `phase`, `target_channel`, `error_channel`, `tune.flush` (`docs/helixscreen-integration.md`, section 0); 1.9: `find_result` (the last `IFS_FIND_HEAD_SLOT`: `found`, `pick`, `tube`, `none`, `error`; "" none), `head_found` (its slot, 0 none), `tube_blocked` (a strand sits in the tube above the toolhead sensor, after a `tube` result, or a find or an unload (`IFS_UNLOAD`, a swap's first half) that failed or was stopped after the strand had left the sensor (nothing recorded as loaded then): loads, `IFS_UNLOAD`, `IFS_SET_CHANNEL CHANNEL=n`, tuning and pre-feeds are refused until `IFS_FIND_HEAD_SLOT SLOT=n` pulls lane n back or `IFS_SET_CHANNEL CHANNEL=0` says it was pulled out by hand), `loaded_source` (how `channel` is known: `kiln` a load of Kiln's own, also a channel saved before 1.9; `user` named with `IFS_SET_CHANNEL` or `IFS_FIND_HEAD_SLOT SLOT=n`; `adopted` only a guess at startup (no slot saved, filament at the toolhead, the IFS pointing at it); "" nothing loaded; saved, kept across restarts. An `adopted` slot: `IFS_SWAP` to it loads it again, its first unload must clear the toolhead sensor or nothing is recorded as loaded, `IFS_FIND_HEAD_SLOT` finds the slot (that one first), the setup wizard treats it as unknown); 1.19: `refill_pending` (an armed auto-refill: `slot`, the slot that ran out at the IFS, and `backup`, the slot that takes over when the filament end reaches the toolhead; null none) | 1.0 |
| `printer.ifs_materials` | `available`, `channel_count`, `slots` (`"1"`-`"n"`: `type`, `color`, `temp`; 1.12: `spool_id`, `vendor`, `name`, `filament_id`, `bed_temp`, null when not set), `loaded`, `temperatures` | 1.0 |
| `printer.ad5x_setup` | `step`, `state`, `message`, `progress`, `results`, `checks`, `pending_save`, `zoffset`; 1.5: `estimate` (the Z offset step uses `Z_OFFSET_ESTIMATE`: setup.cfg `zoffset_estimate`); 1.9: `action` (what the step does now, a short key; "" idle), `action_arg` (its slot or patch number, 0 none), `step_started` (Unix time the step started, 0 none), `prompt` (null, `clear_bed`, `head_unknown`, `pick_slot`), `filament` (`present`, `materials`, `head`, `head_source` (`loaded`, `user`, `found`, `unknown`, `kept`, `tube`, `empty`), `head_filament`; null without Kiln's IFS module), `zoffset_plan` (`slot`, `material`, `nozzle`, `bed`, `guess`, `source`; null before the Z offset step) (`docs/setup-wizard.md`); 1.23: `steps` (the steps on this printer, in order: Kiln's and plugins'), `prompt` also `place_nozzle`, `paper_test` (other printers' probe step), `resume` (a plugin step saved and restarted Klipper: accept goes on, abort doesn't) and a plugin step's own prompt (its step name unless it names one) | 1.0 |
| `printer.ad5x_weight` | `connected`, `weight` | 1.0 |
| `printer.ad5x_weight` | `monitor` (background reading on), `rate` (readings/s, 0 when off), `raw` (last raw count), `baseline` (raw count the force is measured from), `force` (g above the baseline, + = pushed), `peak` (largest \|force\| since the start or `RESET_PEAK`), `samples`, `errors` (readings without a reply), `counts_per_gram` (56) | 1.10 |
| `printer.ad5x_config` | `notices` (lines of `config-updates.txt`), `backups` (`macros/*.bak-*`) | 1.1 |
| `printer.ad5x_resume` | `available`, `file`, `z`, `time` (an interrupted print) | 1.2 |
| `printer.ad5x_nozzle` | `size` (running), `saved` (nozzle.cfg, null), `local` (local.cfg sets it), `sizes` | 1.4 |
| `printer.ad5x_sound` | `speaker`, `enabled`, `volume`, `events` (event -> file, "" off), `files`, `playing` | 1.4 |
| `printer.ad5x_soak` | `enabled`, `calibration` (per bed temperature `settle`, `drift`, `warp`, `points`, `from`, `stable`, `date`), `running`, `soak`, `last`; 1.5\*: `cancel` (a cancel arrived during the print start and waits for it to end) | 1.4 |
| `printer.ad5x_zestimate` | Empty until the first `Z_OFFSET_ESTIMATE`, then: `estimate` (mm, the print Z offset it suggests), `press_in` (mm, first contact relative to where the probe fires), `stiffness` (g/mm), `r2` (fit quality, below 0.95 poor), `points`, `trigger_force` (g, null), `saved` (the saved Z offset then, null), `drift` (g), `first_touch` (mm above the trigger, null) | 1.5 |
| `printer.ad5x_log` | `mode` (`short`/`extended`), `until` (Unix time back to short, null) | 1.5\* |
| `printer.ad5x_mlock` | `locked` (Klipper's memory is locked in RAM), `flags` (`current,future,onfault`), `limit` (bytes, null: unlimited), `error` (why not, null; `off (...)` with `/data/ad5x/klipper-mlock.disable`) | 1.8 |
| `printer.ad5x_envelope` | `enabled` (moves sent by hand are limited now), `x_min`, `x_max`, `y_min`, `y_max` (the safe area, mm: `[ad5x_envelope]` intersected with the config range), `z_floor` (mm, toolhead Z: a hand move may not go down below it), `z_floor_source` (`saved_center` the bed centre saved with the default mesh, `bed_mesh` the default mesh's points, `probe` the last `PROBE` since Klipper started, `position_min` nothing known yet), `machine_minimum`, `machine_maximum` (`[x, y, z]`, the config limits); the area fields are null when the module could not start | 1.18 |
| `printer.ad5x_plugins` | `api_version`, `enabled`, `available` (per plugin: `source`, `description`, `version`, `author`, `url`, `requires_os`, `compatible`; 1.5: `owns_ifs`; 1.6: `root` (it has root scripts), `root_installed` (its `install.sh` ran); 1.11: `community` (not Kiln OS's own: a community catalog plugin, or installed by hand), `pinned` (installed pinned from the catalog); 1.17: `update` (pinned and the catalog names another commit: `UPDATE_PLUGIN` moves it), `commit` (the checked-out commit of a git install, "" otherwise); 1.22, on this printer ("Which printers"): `group` (`fits`, `addable`: needs extra hardware, `other`: made for another printer or not for its hardware), `missing` (the needs that don't hold, as English text: a `requires_any` group reads "a or b"), `missing_choices` (the same needs, each a list of its alternatives, `["a", "b"]` for a `requires_any` group and one item otherwise, for a screen to join in its own language), `reason` (`device`, `hardware` or ""), `pending` (features not detected yet), `uses_missing` (features it uses that this printer lacks), `legacy`, `declared` (it says which printers or hardware), `devices` (the effective `devices`: the catalog entry's for a catalog install, else `plugin.json`'s; `null` when none), `confirm` ("" when it runs without a confirmation, always on the AD5X; `undeclared` or `other`), `confirmed` (its owner confirmed this copy with `FORCE=1`), `blocked` (why it doesn't run on this printer now, ""), `parts` (part file -> whether it loads); 1.23: `provides` (`plugin.json` `provides`, `[]` when none), `saved_sections` (`plugin.json` `saved_sections`, `[]` when none), `saved_aside` (its calibration is moved aside, "Probe plugins")), `warnings`; 1.4: `catalog` (per plugin: `title`, `description`, `url`, `requires_os`, `compatible`, `installed`; 1.11: `author`, `commit` ("" when not pinned), `community`; 1.22: `devices`, `hardware`, `parts` (as the entry gives them, `null` when absent), `group`, `missing`, `missing_choices`, `reason`, `pending`, `uses_missing`, `declared` (the entry names devices or hardware), `legacy`), `job` (`name`, `action`, `state` idle/running/done/failed, `message`; 1.6: `action` `root install`/`root update`/`root uninstall` for the root scripts); 1.5: `ifs_owner` (the plugin driving the IFS at this start, "" Kiln's `[ifs]`); 1.13: `host` (the Klipper host of this start, `klippy` or `kiln-host`, docs/kiln-host.md) and `host_reason` ("" normally; with the kiln-host switch on but Python klippy running, why: the plugin and its reason, or why kiln-host stopped); 1.22: `device` (`id`, `ad5x`, `compatible`: the printer the groups are for); 1.17: `catalog_info` (`source`: `image` (the OS's catalog) or `download` (a newer one `UPDATE_PLUGIN_CATALOG` fetched), its `os_line` and `serial`, the `url` it is fetched from) | 1.0 |
| `printer.kiln_tools` | ("Several tools") `count`, `hotends` (extruder names, tool order), `mounted` (the tool in use and every other parked, -1 none in use, -2 anything else: a tool between docks, a changer that does not know), `tool_temps`, `idle_temps` (per tool, C, 0 none), `idle_heating`, `max_heating` (0 no limit), `heat_queue` (`[tool, C]` waiting to heat up), `pressure_advance`, `pressure_advance_smooth_time` (per tool) | 1.27 |
| `printer.kiln_materials` | `available`, `tool_count`, `tools`, `mounted`, `temperatures`, `last` ("A plugin that manages the filament") | 1.27 |
| `printer.kiln_nozzle_wipe` | `ready` (a wiper is set up), `after_purge` (the printer's macros wipe after each purge), `wiper` (`kind`, `x`, `y`, `z`, `direction`, `length`, `strokes`, `step`; null none), `wiper_error` (why the saved one was not used, null) | 1.27 |
| `printer.kiln_tool_offsets` | `xy` (the printer aligns the tools in X/Y), `sensor` (a sensor that measures every nozzle is there now), `last` (the step's last result) | 1.27 |
| `printer.kiln_print_start` | `cancel` (a cancel arrived during the print start and waits for it to end, as `printer.ad5x_soak.cancel`) | 1.27 |
| `printer['gcode_macro _AD5X_UNIT']` | `z_offset`, `cut_x_offset`, `cut_y_offset`, `x_offset`, `y_offset` (purge box at X 52.5 + `x_offset`, Y 229 + `y_offset`; cut at X `cut_x_offset` - 2.5, Y `cut_y_offset` - 7.5) | 1.0 |
| `printer['gcode_macro _PURGE_BOX_POS']` | `x`, `y` (the purge box spot, with the saved `TRASH_OFFSET`), `dx`, `dy` (its offset from X 52.5 / Y 229: `TRASH_OFFSET`, else unit.cfg's `x_offset`/`y_offset`); what every Kiln box move uses | 1.5\* |
| `printer['filament_switch_sensor toolhead']` | Klipper's runout fields (`enabled`, `filament_detected`); also `adc_filament_sensor toolhead`; `SET_FILAMENT_SENSOR SENSOR=toolhead` | 1.0 |
| `printer['fan_generic fanM106']`, `printer['fan_generic pcb_fan']` | Part fan, board fan | 1.0 |
| `printer['led chamber_led']` | Chamber light (`SET_LED LED=chamber_led WHITE=`) | 1.0 |
| `printer['temperature_sensor filamentValue']`, `printer['temperature_sensor cutValue']` | Toolhead filament and cutter ADCs (`QUERY_ADC`) | 1.0 |
| `printer['gcode_macro PRINT_START']` | `mesh_every_print`, `adaptive_mesh`, `retract`; 1.4: `soak_per_degree`, `soak_max`, `soak_mode`, `soak_points`; 1.13: `standby_temp`, `brush_temp`, `z_speed`, `z_lift`, `box_z` (with macros/ `print_start.cfg`; "Print start helpers") | 1.1 |
| `printer['gcode_macro _KILN_START_DONE']` | `mesh`, `line` (print time of the start's mesh / prime line, -1 not in this print; read only, "Print start helpers"); 1.19: `probe` (the last bed-edge probe) | 1.13 |
| `printer['gcode_macro KILN_POWER_OFF_WHEN_COOL']` | `armed`, `phase`, `temp`, `timeout`, `waited`, `print_time` (read only, "Print") | 1.19 |
| `printer['gcode_macro _KILN_IFS_SWAP_WIPE']` | The owner's settings (`local.cfg`; read only for plugins) for the end of each purge round of an IFS swap (ifs.cfg `purge_gcode`): `swap_wipes` (2: stock's two strokes into the purge box and back out to Y220; 0-5), `material_swap_wipes` (`{}`; by the new slot's material type, e.g. `{'PETG': 4}`, keys and types either case), `swap_brush` (0; 1: `_NOZZLE_BRUSH` after the last round), `material_swap_brush` (`{}`, by type, e.g. `{'PETG': 1}`). The new slot's type is `printer.ifs_materials` `slots.<NEW>.type`, else the loaded slot's. Defaults: the moves of before 1.19. A `purge_gcode` replaced in `local.cfg` doesn't use them | 1.19 |
| `printer['gcode_macro _KILN_PAUSE_PARK']` | The owner's settings (`local.cfg`; read only for plugins) for the pause park (Discord report #9, `PAUSE` and `RESUME`): `enable` (True; False: no park, `PAUSE`/`RESUME` as before 1.19), `retract` (1.0 mm; 0-10, only when the nozzle can extrude), `lift` (5.0 mm the bed lowers; the park is at least at Z5), `standby_temp` (0: keep the print temperature; else C after `standby_wait`, only when below the target), `standby_wait` (5 minutes; 0 never), `prime` (1.0 mm pushed out at the box on `RESUME` on top of the retract; the two together at most 20), `wipe` (True: `_NOZZLE_BRUSH` on `RESUME`, its `passes` and `material_passes`) | 1.19 |
| `printer['gcode_macro _CHECK_Z_APPLY']` | `drift` (set to 0 only, "Print start helpers"), `apply_drift`, `max_rise`; 1.14: `auto_max` (read only) | 1.13 |
| `printer['gcode_macro KILN_Z_MODE']` | `mode` (`mesh`, `auto` or `stock`, 1.19: `none`: what `PRINT_START` does about Z before each print), `source` (`saved` with `KILN_Z_MODE`, `legacy` from `mesh_every_print`/`apply_drift`, `default`); set at Klipper start and by `KILN_Z_MODE`, read only (empty for the first second after a start) | 1.14 |
| `printer['gcode_macro _PRIME_LINE']` | `prime_line`, `length`, `height`, `width` (0 = 2.5 x nozzle), `gap`, `flow`, `speed`, `prime`, `prime_speed`, `margin`, `wipe`, `retract`; 1.5: `owed` (was `unretract`, "Changes"); 1.19: `brim` (mm, set by `PRINT_START` from `BRIM=` for its line, 0 after it), `gap` 10 (was 5) (with macros/ `prime_line.cfg`) | 1.1 |

Save variables (`printer.save_variables.variables`, 1.0): `ifs_loaded`,
`ifs_materials`, `zoffset` (`{'z': ..}`), `ad5x_center_z`,
`use_trash_on_print` (nopoop), the `IFS_TUNE` values (`ifs_speed`,
`ifs_load_dist_<n>`, `ifs_unload_dist`, `ifs_tube_unload`, `ifs_flush`);
1.14: `kiln_z_mode` (`'mesh'`, `'auto'` or `'stock'`, 1.19: `'none'`;
absent when no mode is saved; change it with `KILN_Z_MODE`, not
`SAVE_VARIABLE`, so its status follows). Read them; write only your own (prefixed) variables, except
`use_trash_on_print`. Don't change `[save_variables]` `filename`: one
file holds Kiln's values and every plugin's, and another file takes Kiln's
saved values with it (Klipper start warns about it since v1.2.1).

## Python extras

- Loaded by `[ad5x_plugins]` as `extras.<module>`, only for enabled,
  compatible plugins; `load_config(config)` / `load_config_prefix(config)`
  as for any Klipper module (`docs/plugins.md`, "Python extras"; 1.0).
- 1.5: `extras/` may hold packages (`extras/<name>/__init__.py`); the
  plugin's modules import each other as Klipper's do (`from .mylib import
  x`), and `printer.load_object(config, '<module> <name>')` also finds
  plugin modules.
- Klipper is mainline (`KLIPPER_DESCRIBE` in `buildroot/package/klipper`,
  v0.14.0-17 now); its
  module interfaces are Klipper's, not part of this API's promise. Python
  3 is the image's (3.14 now); no compiler on the printer, no pip.
- Our modules' Python classes (`ifs.IFS`, ...) are internal: use their
  commands and status fields.
- Events (`printer.register_event_handler`): `"ifs:loaded"` (1.2), with
  the slot now in the nozzle (1-n, 0 = emptied), after every load,
  unload, swap and `IFS_SET_CHANNEL`. `"ad5x_weight:sample"` (1.10),
  with `eventtime`, `raw`, `force` (g above the baseline), after each
  background reading of the bed weighing board.
- `ad5x_weight`'s `monitor_start(rate=None)`, `monitor_stop()` and
  `monitor_rebase()` (1.10, `printer.lookup_object('ad5x_weight')`) start
  and stop the background reading and restart its baseline; the same as
  `WEIGHT_MONITOR`. Stop it when your plugin no longer needs it.

## Moonraker

A plugin's `moonraker.conf` is included after the printer's
`moonraker.conf` while the plugin is enabled (1.0; `docs/plugins.md`,
"Moonraker parts"). Moonraker v0.11.0, `[machine] provider: kiln_agent`
(1.6: klipper, moonraker, nginx, helixscreen and ad5x-camera restart
through the root agent, not while printing; before: `provider: none`, no
service restarts), no package manager.
