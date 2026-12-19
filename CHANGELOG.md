# Changelog

What changed for people using Kiln OS. Each release's notes (Gitea and
GitHub) take its section from here: `## vX.Y.Z (date)`, or `## Unreleased` when
the release has no section of its own yet. `tools/release.sh` renames
`## Unreleased` to the release's heading and starts a new empty one.

When an entry fixes a reported issue, add its number as `(issue #N)` in the
entry, so the GitHub release links to the issue. A release does not close
the issue: it is closed by hand after the release.

## Unreleased

- Creator 5 (experimental): **fixes found by comparing with OpenCreator and zMod**.
  - **Runout prints the filament left in the tube.** The filament can't be pulled back past the toolhead, so a runout at the filament switch no longer pauses: the print uses up what is left, and pauses when the motion sensor sees it stop moving (`use_tail: False` in `_KILN_RUNOUT` pauses at the switch instead). A stopped wheel with filament at the switch still pauses as a clog. `PRINT_START` checks the filament switch of every tool the file uses, not only the first. The new tool's motion sensor starts fresh at each pick-up; before, a runout seen while it was docked could hide a real one.
  - **Pressure advance per tool.** `SET_PRESSURE_ADVANCE` without `EXTRUDER=` stopped the print with T1-T3 on the carriage (their hotends have no motor of their own). Each tool now keeps its own pressure advance and smooth time, though the four share one extruder motor: `SET_PRESSURE_ADVANCE` (and `M900 K<value>`) sets the tool in use's, or the one named with `T=` or `EXTRUDER=` (with the carriage empty, Klipper's active extruder's, as `M104`, so an `M900` before `PRINT_START` no longer stops the print), and every pick-up puts the new tool's on the motor. Starting values: `pressure_advance` and `pressure_advance_smooth_time` in `[kiln_tools]` (one value or one per tool), else `[extruder]`'s. This is `[kiln_tools]`'s, for any printer whose tools share an extruder motor.
  - **`M106 P2`/`P3` no longer drive the part fan.** On the Pro they run the chamber fans, as on stock; elsewhere they are ignored.
  - **A slicer's standby temperature no longer becomes the tool's print temperature.** An `M104 T<n>` to a parked tool heats it to that temperature, and the tool's kept print temperature stays as it was. The kept temperature is set by the tool in use, an `M109`, or the tool's first temperature.
  - **No clog pause during a tool change** (the shared motor turns for the change).
  - **Tool change switches are read for up to 1 s** (`check_timeout`) instead of once, so a switch still settling no longer stops the print.
  - **`M104`/`M109` without `T` as stock Klipper's.** With the carriage empty they heat Klipper's active extruder (T0 after a start, otherwise the last tool picked up) instead of being refused, so a file that heats before `PRINT_START` starts as it would on stock Klipper or zMod. `M104 S0` turns off that hotend only, not every one. This is `[kiln_tools]`'s, for every multi-tool printer.
  - **Files sliced for zMod print with the zmod-compat plugin** (`ENABLE_PLUGIN NAME=zmod-compat`, off by default): zMod's `START_PRINT` (`EXTRUDER_TEMP=`, `BED_TEMP=`, `TOOL=`, `SOAK=`, `BRIM=`; `FORCE_LEVELING=1` a new full mesh, `FORCE_KAMP=1` one over the print area; `MESH=` from zMod's Creator 5 profiles is accepted and not needed) runs `PRINT_START`, and `END_PRINT`, the end G-code of zMod's profiles, runs `PRINT_END`. zmod-compat 1.7.0 is for the AD5X and the Creator 5: each printer loads only its own part of it, and nothing changes on the AD5X. OpenCreator's `C5_PRINT_START` can't be a Klipper macro name (Klipper reads it as the G-code `C5`), so files sliced for it need `PRINT_START` in the start G-code.
- Creator 5 (experimental): **shorter tool change and purge spot paths**.
  - **`UNLOAD_FILAMENT` says to pull the filament out by hand.** The unload only clears the tool's drive gears (the carriage's extruder motor is the only filament motor); a console line and a screen dialog now tell the owner to pull the rest out of the tube, from the spool side.
  - **Motor ripple correction ships for X, Y and Z.** `creator5.cfg` carries the 2x-8x terms measured on our printer (X/Y with the toolhead's accelerometer, Z with one on the bed: Z's ripple about 9 times lower), a start for every Creator 5. The 1x terms and the current-sense offset stay each printer's own. `MOTOR_RIPPLE_CALIBRATE` still measures a printer's own (`CHIP=` picks the accelerometer, one on the bed for Z); it is not part of the setup wizard. Guide: `docs/creator5/ripple-calibration.md`.
  - **The purge spot only moves away from the docked T3.** At the factory spot the head is already a few mm from it, so the setup wizard's purge spot check and `TRASH_OFFSET` keep Y at 250 or above (was 248) and X at 274 (was ±10 mm); the nozzle wiper's no-go area runs to the same Y 250.
  - **`TOOL_RECOVER` goes from the dock straight to the Z homing spot** instead of driving the empty carriage back to the X/Y home corner first: about 450 mm and 4-5 s less.
  - **Loading, unloading or purging several tools heats the next one in its dock** while the current one heats and loads, instead of each from cold in turn: about a minute less per extra tool. At most two hotends heat up at once, as before.
  - **`KILN_ALIGN_CYLINDERS` no longer drives to the purge spot after each cylinder** before the tool goes back to its dock (nothing was purged or wiped there): from the cylinder straight to the docks' lane, about 3 s and 250-300 mm less per tool.
  - **Resume goes back to the print in one diagonal** after leaving the purge spot along X to the lane, as a tool change does, instead of along Y and then X.
  - **A tool drop waits 0.2 s after the grip opens instead of 1 s** (`rest_delay` in `[creator5_toolchange]`). The grip's endstop already says it is open, and the switch check after leaving the dock catches a tool still held.
  - A tool change made by Kiln's own macros (in a print, print start, end, load, unload, purge, alignment, wiper setup) no longer drives the head back to where it was before going somewhere else: it ends in the docks' lane, and the next move takes its own way. `SELECT_TOOL`/`UNSELECT_TOOL RETURN=0` does this from the console.
  - From X 250 or less, the head goes to a dock's lane in one diagonal move, never past X 250 while Y moves.
  - Back from the docks' lane after a change (the console, the screen) in one diagonal move instead of along Y and then X.
  - A pick-up right after a drop no longer opens the grip a second time.
  - `TRASH_OFFSET MOVE=1` doesn't move when already at the purge spot, moves along X only when level with it, and goes diagonally from inside X 250.
  - `PRINT_START` no longer wipes the nozzle when nothing was purged.
- Creator 5 (experimental): **safer moves from the console and the screen**. `SELECT_TOOL` and `UNSELECT_TOOL` now lower the bed to 10 mm (`travel_z`) before any X/Y travel, never raise it, so the nozzle doesn't cross the plate or a part at print height. The return after a change never goes back past X 250 in front of the docks.
- Creator 5 (experimental): **cancel docks the tool**. `CANCEL_PRINT` now puts the tool back in its dock and the empty carriage in the back-left corner, as `PRINT_END`, so the next home doesn't need `TOOL_RECOVER`. Not homed, or the switches disagreeing: the tool stays.
- Creator 5 (experimental): **pause as Klipper's**. A pause no longer raises the idle timeout to 30 minutes: the config's idle timeout (10 minutes) applies, after which the heaters and motors go off and the print can't resume. The head still parks at the purge spot, where filament is loaded. `RESUME` no longer refuses when the filament switch reads empty (neither stock Klipper, zMod nor OpenCreator checks); it still heats the tool back and waits, as zMod and OpenCreator do. `idle_timeout` in `_KILN_PAUSE_PARK` brings the old idle timeout back.
- Creator 5 (experimental): **travel at 600 mm/s**. Head travel (tool changes, the purge spot, print start and resume) now runs at 600 mm/s, `[printer]`'s limit (was 100-200 mm/s); `limited_corexy` caps diagonals per motor. Into and out of a dock stays at `dock_speed` (20 mm/s, `[creator5_toolchange]`).
- Creator 5 (experimental): **the bed drop at the end is a setting**: `variable_lift` in `PRINT_END` (10 mm, as stock Klipper's example) now also sets the cancel's drop; a large value (250) drops the bed to the bottom.
- Creator 5 (experimental): **print start homes each axis once**. X and Y home cold, and only when they aren't homed already; Z once on the hot bed (was a full `G28` cold and `G28 Z` again hot), about 8 s shorter. The bed lowers away from the nozzle at 20 mm/s (`_KILN_BED_CLEAR` `speed`) instead of 10: before travel, after the prime line, at the end, at pause and resume. A probe that doesn't trigger now shows after the bed heats.
- Creator 5 (experimental): **the head waits in the back-left corner after a print or a cancel**. After `PRINT_END` or `CANCEL_PRINT` docks the tool, the empty carriage goes to the back-left corner, away from the door and the docks, so the print can be taken off and the nozzles reached (`park: 0` in `PRINT_END` keeps it in the docks' lane; `park_x`/`park_y` move the spot).
- Creator 5 (experimental): **resume purges at the purge spot**. `RESUME` pushes out 20 mm at the purge spot once the tool is hot, runs the part fan at full for 3 s so the strand breaks off there, and puts the retract back over the print, as OpenCreator's resume does (`purge`, `purge_speed`, `purge_cool` in `_KILN_PAUSE_PARK`; `purge: 0` for none).
- **A nozzle wiper of your own, set up step by step**. Wipers are add-ons whose kind and place differ from one printer to the next, so Kiln never assumes one. `NOZZLE_WIPER_SETUP` (in the Fluidd or Mainsail macro list), or the setup wizard's Nozzle wiper step, asks what it is (a silicone or rubber strip, a brush, the bed's edge, or none), then you jog the nozzle over where a stroke starts and ends and lower it until its tip just touches. A test wipe follows, then Save. Every move the setup makes is checked against the axis limits and the areas the printer marks as off limits (on the Creator 5, the docks). With a wiper saved, the Creator 5 wipes after each purge at the purge spot. `KILN_NOZZLE_WIPE PLAN=1` lists the moves without making them. `KILN_NOZZLE_WIPER` sets the wiper without the guided step: its fields by value, from where the nozzle is now (`HERE=`), or from a head pushed by hand with the motors off (`FIND=`, which homes X and Y and works out where the nozzle was). `AUTO=0` turns off the wipe after each purge. A saved wiper that no longer passes the checks is named with the reason instead of "no wiper set up". The setup's jog buttons move at `jog_speed` (50 mm/s on the Creator 5) instead of the travel speed. On the Creator 5 the wipe after a purge is skipped, with a console line, when the print is already taller than the wiper's height: going down to the wiper raises the bed. Not yet run on a printer.
- Creator 5 (experimental): **tool changes during a print**. A `T<n>` in a print with a hot tool no longer stops the print: the tool goes back to its dock, the new one is picked up, heated at the purge spot (to the temperature the file gave for it), and the print goes on where it was, the part fan as it was. There is no purge and no prime tower is needed: each tool keeps its own filament, and what oozes while heating stays at the purge spot. The OrcaSlicer process preset now has the prime tower off and the machine preset a 45 s tool change. During a print the other tools the file uses wait in their docks at an idle temperature, 170 C by default and never closer than 40 C to their print temperature (`IDLE=<C>` or `T<n>_IDLE=` on `PRINT_START`, `IDLE=0` for none), so a change heats the new tool from there instead of from cold. On the bench printer, a four-color PETG cylinder with 7 changes printed cleanly; each change took about 45 s from 170 C (60-69 s from cold). A tool the file heats before its change (`M104 T<n>`, OrcaSlicer's preheat) heats in its dock, whose nozzle holder stops the ooze, and its change then skips the purge spot.
- Creator 5 (experimental): **each tool's filament material, as the AD5X's IFS slots**. `KILN_SET_MATERIAL T=<n> TYPE= COLOR= TEMP=` (and the spool fields `SPOOL_ID=`, `VENDOR=`, `NAME=`, `FILAMENT_ID=`, `BED_TEMP=`) works as `IFS_SET_MATERIAL SLOT=`, with `KILN_MATERIALS` and `printer.kiln_materials`, and is kept across restarts. `LOAD_FILAMENT`, `UNLOAD_FILAMENT` and `PURGE_FILAMENT` heat a tool to its material's temperature (PETG 250, PLA 220, ...) when no print set one, instead of always 220. The setup wizard gets a **Filament** step, before Tool offsets: `MATERIAL_<n>=` per tool as on the AD5X, or it asks tool by tool and shows what each filament switch reads. The printed alignment cylinders and nozzle cleaning heat each tool to its material's temperature (was 245 and 240 for every tool), and both the wizard and `KILN_ALIGN_CYLINDERS` warn and stop first when a tool has no material set (`EXTRUDER=` still sets one temperature for all). A plugin that manages the filament itself turns this off with `[kiln_materials] enable: False` in its plugin.cfg, as a plugin that drives the AD5X's IFS sets `[ifs] enable: False`, and replaces the load macros and the wizard step with its own. The AD5X's material code is now shared with it and works as before. Not yet run on the printer.
- Creator 5 (experimental): **OrcaSlicer sees each tool's filament**. Moonraker's `lane_data` (OrcaSlicer's printer agent fills its filament list from it, as on the AD5X) now has the four tools as lane1..lane4, from `KILN_SET_MATERIAL`: type, color, temperature and the spool fields. A tool whose filament switch reads empty shows as an empty lane. `GET /machine/kiln_os/info` lists `lane_data` on the Creator 5 (it now follows the device's `filament.lanes`, which the AD5X has too).
- For plugin authors: plugin API 1.27 (`docs/plugin-api.md` "Several tools"; the version number moves to 1.27 with the release). The multi-tool commands and status objects are listed: `KILN_TOOL_TEMP`, `KILN_REQUIRE_TOOL`, the wrapped `M104`, `M109`, `SET_HEATER_TEMPERATURE`, `M900`, `SET_PRESSURE_ADVANCE` `T=`, `ACTIVATE_EXTRUDER` and `TURN_OFF_HEATERS`, `KILN_NOZZLE_WIPE`, `KILN_NOZZLE_WIPER`, `printer.kiln_tools`, `printer.kiln_materials`, `printer.kiln_nozzle_wipe`, `printer.kiln_tool_offsets`, `printer.kiln_print_start` `cancel`. A plugin for Trinamic X/Y drivers can ask for them: `hardware` `params` `"motion.drivers.type": "tmc"` fits the AD5X and the Neptune 4 Max, not the Creator 5 (its own motor control; `docs/devices.md`).
- **`lane_data` is left to a plugin that says it manages the lanes.** A plugin whose `plugin.json` has `"provides": ["lanes"]` (plugin API 1.27) now gets Moonraker's `lane_data` to itself: while it is enabled, Kiln writes nothing there and removes the lane records it wrote before, so the plugin's own lane data is what OrcaSlicer reads. AFC was already handled this way. A plugin that doesn't say so (Happy Hare driving the AD5X's IFS) keeps Kiln's lanes as before.
- Setup wizard, other printers: **a plugin's step can replace the steps Kiln's modules add** (on the Creator 5: purge spot check, tool offsets, filament, nozzle wiper) with `register_step(..., replaces=True)`, as it already could the core steps. The plugin's step takes their place.
- Creator 5 (experimental): **two more setup wizard steps**. **Purge spot check** (after the bed mesh): T0 goes to the purge spot, and X-/X+/Y-/Y+ buttons (1 or 0.2 mm) move it until it's over the purge box, or Factory spot puts it back; the spot is saved only at the end, and an abort leaves the old one. The purge spot's Y offset is now -2 to 5 mm (was ±10): further forward the head comes too close to T3's dock. **Tool offsets** (after vibration compensation): the step explains two ways and you choose. **Bed sensor:** the alignment bowl under the build plate measures the probe pin and every nozzle, cold. The step first offers to heat each nozzle in turn at the purge spot so you can wipe it clean (the nozzles must be extremely clean), then asks you to take the build plate off. Before anything touches the bowl, the probe pin checks that the plate really is off, and the step stops if it meets the plate. The bowl sets each tool's offset (X/Y and nozzle height); a paper test or printed test run later replaces the part it measures. Afterward it asks you to put the plate back and homes Z on it, also when a measurement fails. `KILN_ALIGN_BOWL` runs the same from the console. The bed sensor is offered once the level board and `[creator5_tool_align]` are set up. **Paper test and printed test:** a paper test for each tool's nozzle height (or skip a tool, or the rest), then the printed cylinder alignment for X/Y. The step comes from `[kiln_tool_offsets]`, for any printer with several tools. `TRASH_OFFSET SAVE=0` sets the spot without saving it. Not yet run on the printer.
- Creator 5 (experimental): **a setup wizard, first steps**. `SETUP_WIZARD` opens Kiln's setup wizard as a prompt in Fluidd or Mainsail (the screen's pages come later). It has a self-check of the boards, the accelerometer, the tool sensors, the part fan, homing, every hotend's heater (two at a time) and the bed. Then PID tuning of each tool on the carriage and of the bed, a full bed mesh, vibration compensation, and a summary before Save. Calibration values `SAVE_CONFIG` can't write into the read-only `creator5.cfg` go to `kiln-tuning.cfg`, including `TOOLS_PID_CALIBRATE`'s. The wizard picks its steps by what the printer has. A printer with several hotends gets these steps instead of the one-nozzle probe and first-layer steps, so the next multi-tool printer gets them too. Not yet run on the printer.
- **Multi-tool temperatures shared by every multi-tool printer**. The Creator 5's tool temperatures (`KILN_TOOL_TEMP`, idle temperatures, `M104`/`M109`/`SET_HEATER_TEMPERATURE` for any tool) are now Kiln's `[kiln_tools]` and `kiln-tools.cfg`, for any printer with more than one hotend: it asks the printer's tool changer which tool is in use, and reads from the device description whether a tool not in use may heat (`idle_heating`) and how many hotends may heat up at once (`max_heating`). The print start's cancellable waits are `[kiln_print_start]`. The Creator 5's `[creator5_print]` is gone; its status fields are now `printer.kiln_tools` and `printer.kiln_print_start`.
- Creator 5 (experimental): **heat any tool, docked or not**. The slicer, the screen and the web UIs can now set any tool's temperature, as on OpenCreator and zMod: a docked tool heats in its dock (OrcaSlicer's `M104 T<n>` preheat and standby temperatures included), and a tool in your hand heats to clean its nozzle. Kiln no longer turns off a docked hotend, caps idle temperatures at 180 °C, or refuses a tool change while a tool is hot. Klipper's idle timeout still turns every heater off after 10 minutes idle, and a failed tool change still turns them off.
- Creator 5 (experimental): **at most two hotends heating up at once**. The four hotends share the 24 V supply (150 W), and more of them heating up at full power can brown it out and reset the printer (as OpenCreator found, which heats at most two at once). A hotend asked to heat while two others are still more than 10 °C below their targets now waits its turn, with a console line, and heats once one of them is close. Lowering a temperature, holding one, and the bed are not limited. A temperature outside the hotend's range is refused at once, not queued; a queued heat-up that fails is dropped alone, with a console line, and an `M109` waiting for it stops with an error. A shutdown and the setup wizard's abort empty the queue, and the wizard's heater test waits for hotends heating up outside it. The limit is the printer's `max_heating` in its device description (`"tool.multi"`), and `[kiln_tools]` can override it. `PRINT_START` now sets the idle temperatures right after homing, so the tools heat in their docks, two at a time, while the bed heats, the first tool included.
- Creator 5 (experimental): **30,000 mm/s², limited per motor**. `creator5.cfg` now uses Kalico's `limited_corexy` kinematics with 30,000 mm/s² and 600 mm/s for each motor (was 20,000 mm/s² at the toolhead). A 45° diagonal turns one motor alone at √2 times the toolhead's speed and acceleration, more than the 24 V drive holds at 30,000 mm/s². Straight X and Y moves now get 600 mm/s and 30,000 mm/s², and a diagonal 424 mm/s and 21,200 mm/s² at the toolhead. `SET_KINEMATICS_LIMIT` reports the limits. On the bench printer with tool 0 and the input shaper: straight moves, diagonals, corners and squares at 30,000 mm/s² with no fallback or stall. `MOTOR_RIPPLE_CALIBRATE` checks its speeds against the per-motor limit. The OrcaSlicer machine preset's limits follow (30,000 mm/s²).
- Creator 5 (experimental): **no more "Motor steps too close" on fast diagonals**. A 45° move at 600 mm/s turns one motor at 849 mm/s, a step every 14.9 µs. A step held back by the motor control for more than two step intervals ran right before the next one, and the main board took the pair for a step/unstep pulse and shut the printer down. Each step is now stamped with the time Klipper scheduled it (`klipper/mcu-patches/creator5/0023`). On the bench printer at 20,000 mm/s², diagonals at 600 mm/s ran with no shutdown and no fallback. Needs the main board firmware from this version.
- Creator 5 (experimental): **an input shaper for X and Y**. `creator5.cfg` now sets MZV at 55 Hz on both axes. Without a shaper, the closed loop fell back to open loop after most corners at 20,000 mm/s² and nearly every one at 30,000 on the bench printer; with it, after none at either. 55 Hz is read off the motors, not measured with the accelerometer. Klipper's `SAVE_CONFIG` can't change a shaper set in an included file: after `SHAPER_CALIBRATE`, put the values in `unit.cfg`, whose new comment says so.
- Creator 5 (experimental): **fewer fallbacks after a reversal**. With `mode: hybrid`, when the closed loop takes over again partway through the blend to open loop (a re-close), its velocity loop now starts from the torque the open loop makes at that moment. Before, the rotor could fall 40 mm/s behind within 1.5 ms and the loop gave up. On the bench printer at 20,000 mm/s², X no longer fell back in squares. Needs the main board firmware from this version.
- Creator 5 (experimental): **fixes from a review of the motor control**. With `mode: hybrid`, the ripple correction (`MOTOR_RIPPLE_CALIBRATE`) now also applies to the open loop's share of the current in stage C, not only in plain open loop. Also fixed: setting a run current while a motor runs can no longer be read half-written by the control; a restart after a shutdown starts the motor supervisor again; a step after more than 7 s of rest can no longer be taken for a step/unstep pair; a late control period is told apart from an early one in the overrun message; `MOTOR_IDENTIFY` values below zero show as such. Needs the main board firmware from this version.
- Creator 5 (experimental): **the screen no longer draws half-finished frames**. HelixScreen drew each change straight into the picture on screen, so a scroll that redraws most of it (the Printer Manager) showed a tear. It now finishes each frame in memory and switches the panel to it in one step (the framebuffer has room for more than one screen). The Printer Manager's printer picture is also cut once to its size and kept, as on the home screen, instead of being decoded from the full-size image on every redraw, so it scrolls faster. The AD5X draws as before.
- Creator 5 (experimental): **putting back a tool left on the carriage, from the screen**. After a restart with a tool on the carriage, Z can't home (the nozzle sits below the probe pin). The screen now offers to put it back, shortly after start-up and again when Home would refuse Z; "Put T<n> back" runs `TOOL_RECOVER`: the bed always goes down first (at least 2 mm, 10 mm when there is room), X and Y home, the tool goes into its dock, then Z homes. Stay at the printer while it moves. `TOOL_RECOVER` now works on every Creator 5, with tool changes still off (`creator5.cfg` loads the tool change module and the grip motor; `toolchanger.cfg` keeps `T0`-`T3`). Because of that the home screen shows the tool switcher and the mounted tool on every Creator 5; choosing a tool answers that tool changes are off.
- Creator 5 (experimental): **print start without a purge by default, and no PETG strand dragged across the plate**. Each tool keeps its own filament, so there is no color to flush, and the prime line primes the nozzle: `PRINT_START` no longer purges at the purge spot unless the file asks for it with `PURGE=<mm>` (0-100). On the bench printer a purged PETG strand at the spot didn't break off reliably before the move to the prime line, whatever the purge, pumping, cooling or shaking; the spot has no wiper yet. After heating at the spot, `PRINT_START` retracts 2 mm, runs the part fan for 4 s and leaves at 200 mm/s, and the prime line now goes on the side of the objects nearest the purge spot, starting at its end nearest the spot, so what oozed while heating lands in the line instead of across the print.
- Creator 5 (experimental): **purge on demand, and a dialog when filament goes in**. `PURGE_FILAMENT [T=<n>] [MM=<mm>] [TEMP=<C>]` purges at the purge spot as `LOAD_FILAMENT` loads (the tool picked up and heated there, 20 mm by default, the heater off after; during a pause only the paused print's tool). When a tool's filament switch sees filament go in and no print is running, the screen asks: Load and purge, Purge only, or Not now; nothing moves until a button is pressed. Pull the purged strand off by hand.
- Creator 5 Pro (experimental): **door notice**. Opening the front or top door during a print shows a notice on the screen and the console and beeps once (with the sound on); closing it is a console line. Nothing pauses. `notify` in `_KILN_DOOR` (`'print'`, `'always'`, `'off'`) and `beep` change it. Any printer whose door switches call `_KILN_DOOR` gets the same. Not yet run on a printer.
- Screen: **no made-up LED strip**. A screen settings file without an LED section no longer gets a strip named `neopixel chamber_light`, which no Kiln printer has; the light stays unselected until one is chosen in Settings or set by the printer's preset.
- Creator 5 (experimental): **one saved offset per tool**: X/Y from T0 and the nozzle's height (where it meets the plate, about 3 mm below the probe pin; 2 to 5 mm allowed). Whichever calibration ran last sets it, whole, with nothing kept on top: the bowl, the paper test, the printed cylinders, or `KILN_Z_OFFSET T=<n> SET=<mm>` (or `ADJUST=`) and `KILN_XY_OFFSET`. Every pick-up applies it, so it holds across prints and restarts. Offsets saved by an earlier build are read once and kept. A Z adjust made during a print stays with that print; `KILN_Z_OFFSET SAVE=1` keeps it for the tool on the carriage when you ask. `KILN_Z_OFFSET` alone lists them. `KILN_Z_OFFSET_CALIBRATE T=<n>` is the paper test: the tool picked up over the bed at its saved height (the paper's first feel checks it), or about 3 mm over the plate when it has none, `TESTZ` until the paper drags lightly, `ACCEPT` saves it as the tool's height. On the screen, Calibration > Z offset runs it per print head: choose the head with the arrows (its saved offset shown), step, Accept, and Next for the following head.
- Creator 5 (experimental): **lining up the tools in X and Y by printing**, the alternative to the bowl for X/Y. `KILN_ALIGN_CYLINDERS TOOLS=0,1,2,3` prints a small cylinder with each tool, docks them with the bed kept hot, and the probe pin touches each cylinder's wall from the sides; `KILN_ALIGN_RESULT` reports each tool's X/Y error against the first, and `APPLY=1` corrects each tool's saved X/Y by it, applied at every pick-up. On the bench printer it found one tool 0.33 mm off in X after the bowl, and one correction brought it within about 0.1 mm. A measurement that finds something out of place gives up with a message and leaves the bed hot for another try. `KILN_XY_OFFSET T=<n> X= Y=` (or `ADJUST_X=`, `ADJUST_Y=`) sets it by hand; `KILN_ALIGN_LAYER T=<n>` stacks one-layer square outlines, one tool per layer, to check by eye; `KILN_ALIGN_DONE` ends that session.
- Creator 5 (experimental): **probing tolerates the sensor's slow drift**. The probe pin's rest reading drifts as the toolhead warms or cools; a check meant to catch a pin still pressed compared each touch with the first of the run and stopped a long measurement right after a print. It now compares each touch with the one before. This covers homing, probing, the bowl and the printed alignment.
- Creator 5 (experimental): **docking a tool from the screen moves the carriage out of the way**. After `UNSELECT_TOOL` (the screen's tool switcher, or the console) the empty carriage goes to the front center, the bed lowered first if needed, so the docks and the tools can be reached. Docks inside prints and calibrations stay where they are.
- Creator 5 (experimental): **the nozzle heats over the plate** at a print's start, above where the prime line begins, so what oozes lands on the plate instead of behind it; the purge spot only for `PURGE=`. **HelixScreen follows the print start**: `PRINT_START` names each step (`HELIX:PHASE`) and drops the soak when there is none (`HELIX:PLAN`).
- Creator 5 (experimental): **no more "Timer too close" from a busy host**. Each motor's speed cap was worked out again on every status update (4 a second, 70 ms each on the printer), which kept Klipper's main loop busy about 60% of the time once a tool was picked up and shut a print down during its bed mesh. The cap is now worked out once.
- Creator 5 (experimental): **OrcaSlicer profiles** in `docs/creator5/orcaslicer/`: Flashforge's Creator 5 Pro presets (shipped with OrcaSlicer) with Kiln's G-code and limits, object labels and PETG at 245/75 C. Add Flashforge's Creator 5 Pro in OrcaSlicer, then File > Import > Import Configs. One tool per print for now; not print-tested yet.
- Creator 5 (experimental): **the screen in Fluidd is upright**. The "screen" camera showed the Creator 5's touch screen on its side (the panel is portrait); it now turns it upright, and clicks on it still land where you click.
- Creator 5 (experimental): **prints no longer get too much filament**. The extruder pushed about twice the filament it was asked for, so solid layers overfilled and the nozzle plowed through them from the second layer on. The extruder's `rotation_distance` is now 34.94 (was 18.2), measured on the bench printer; a test square prints cleanly with it. The likely cause is the extruder's driver starting up at a different step setting than the config assumes; until it is set up explicitly, the measured value is used.

## v1.3.0-rc7 (2026-12-18)

- **More than four IFS slots with a splitter** (PR #126, thanks to
  DIEHARDave). An IFS splitter board, such as the IFS Jacker or LaneTag Hub,
  puts two to four IFS units on the printer's one IFS port as 8, 12 or 16
  slots. Kiln now reads the count from the board (`[ifs] channels: auto`,
  or a number), and every slot works like slots 1-4: `T4`-`T15`,
  materials, the tool map, auto-refill across units, pre-feed, tuning, the
  setup wizard and the slicer's lane list. It works with the Rust host
  (kiln-host, the default on the AD5X) and with Klipper's own klippy. The
  touch screen still shows slots 1-4. With one IFS, nothing changes.
- **Nozzle-hit guard: choose how long a push must last** (nozzle-guard
  1.2.0). The guard pauses a print when the bed feels a push over the
  limit for 0.6 s. Set your own time, from 0.2 to 4 seconds, with
  `NOZZLE_GUARD TIME=` in the console, for example `NOZZLE_GUARD TIME=1`;
  it is saved for every print. A shorter time catches a crash sooner; a
  longer one ignores the nozzle pressing on a prime tower for a moment.
  `NOZZLE_GUARD` alone now shows the time. A pop-up to set it comes with
  macro pack 1.6.0.
- **No boot loader update offer when the boot loader hasn't changed.**
  Its build date now changes only with the boot loader itself, not with
  edits to its documentation, so the screen no longer asks you to update
  it for nothing.
- **The touch screen's Safety & Alerts has a Trip time choice for the
  nozzle guard.** Under Sensitivity, with the guard on and Settings >
  Advanced settings on, pick how long a push must last before the print
  pauses: 0.4 s, 0.6 s (the default), 1 s or 2 s. It needs nozzle-guard
  1.2.0 or later; with an older one the row doesn't show.
- **Time remaining is closer early in a print** (issue #115). After the
  print start (purge, heat soak, mesh), the screen now follows the slicer's
  own progress, scaled to how fast your printer really runs, instead of how
  much of the file has been read. A slow first layer no longer makes it run
  long. Files without slicer progress keep the old estimate. Colour changes
  during the print are only counted if the slicer's filament change times
  are set.
- **The head no longer hits a taller part when a print by object ends**
  (Discord report #15). When OrcaSlicer prints one object after another
  and the last one is shorter than an earlier one, the end of the print
  lowered the bed only 10 mm before the head went to the back, and it
  could knock a taller part off the plate. The printer now keeps track of
  the tallest part of the print and lowers the bed at least 10 mm below it
  before the head crosses the plate: at the end, on a cancel, on a pause,
  at a colour change, and when the filament is unloaded at the end. For
  files made for zMod (zmod-compat 1.6.1) the same goes for the trip to
  the purge box at a colour change and for `M600`; after the purge the
  head comes back over the print still lifted and only then goes down.
  Prints of one object, or of objects printed together, move as before.
  Nothing to do on a printer; your slicer may also pass the height
  (`PRINT_END MAX_Z=[max_layer_z]`).

- **The screen app is now built the same way every time.** Building it
  twice from the same source now gives exactly the same file, so a new
  version of Kiln OS only changes the screen app when its source changed.
  The first version with this change has a screen app laid out a little
  differently inside; nothing you can see on the screen changes, and there
  is nothing to do on a printer.
- **The Extended memory notice in Fluidd and Mainsail no longer points
  to a hidden menu** (issue #121). On a new install with 512 MiB, the
  notice said to turn Extended memory on in Settings > System, which the
  touch screen hides until Advanced settings is on. It now says to turn
  on Advanced settings (at the bottom of Settings) first, or to send
  `KILN_MEMORY_MODE ENABLE=1` in the console. The touch screen's own
  notice still waits until Advanced settings is on.
- **Elegoo Neptune 4 Max (experimental): the heatbreak and mainboard fan
  no longer switches on and off at idle.** It turns on when the printer's
  computer reaches 60 °C (or the nozzle is above 50 °C), as before, but
  now stays on until it has cooled 5 °C below that, instead of stopping
  as soon as it drops under and starting again soon after. Nothing
  to do on a printer.
- **Ready for upcoming Klipper changes.** Kiln OS no longer relies on
  three things Klipper has marked for removal: the touch screen reads the
  last probe result from its new place, and the Probe accuracy screen's
  progress bar counts samples again with Klipper's new wording, as do
  the bed mesh and print start progress on printers that report each
  probe sample rather than "Probing point X/Y"; resuming
  after a power cut finds the extruder position even when extra axes are
  set up; and the timelapse plugin (1.0.4) does the same when it parks
  the head. Nothing changes for you now, and there is nothing to do on
  a printer.
- kiln-host (test feature, on by default on the AD5X) has both changes
  too: the nozzle guard's trip time (`NOZZLE_GUARD TIME=`) and the
  extruder position for power-loss resume with extra axes, as on Python
  klippy. kiln-host and kiln-agent from kiln-host ac8bde6 (bleeding-edge
  d6ee42ec).
- With the Rust update agent turned on, KILN_HOST_OFF now works on a
  printer that has no kiln-host switch file yet.
- GitHub release commits credit outside contributors as co-authors.
- Plugin list: kiln-notify 1.1.0 (security update), kiln-tailscale 0.2.1,
  kiln-timelapse 1.0.4, kiln-macro-pack 1.6.0, LaneTag v0.14.0 and
  diehard-pushraker v0.6.5 for every 1.3 printer.

## v1.3.0-rc6 (2026-12-17)

- **Security updates in the system.** OpenSSL moves to the 3.5 long-term line (3.5.9, from 3.6.2, whose line no longer gets fixes; it closes two high-rated and several lower-rated issues), the web server nginx to 1.30.9 (from 1.30.2), the SSH server dropbear to 2026.95 (from 2026.91; it now also refuses an `authorized_keys` file others can write, as SSH servers do) and, in the AD5X's recovery system, mbedTLS to 3.6.8. The camera streamer ustreamer moves to 6.67 and the Elegoo Neptune 4 Max (experimental) to Linux 7.3.9. Nothing to do on a printer.
- **The release files now say which printer they are for.** Each file
  carries the maker and model, so they are easy to tell apart on the
  release page: `kiln-os-VERSION-flashforge-ad5x-update.zip`, `-update.swu`,
  `-install.zip` and `-rescue.zip` for the AD5X, and
  `kiln-os-VERSION-elegoo-neptune4max-update.squashfs` for the Neptune 4
  Max. Printers still find their updates as before: the update files are
  also there under their old names for a while (the same files), so a
  printer on an older version updates as usual, and from this version on
  a printer looks for the new name first and the old one after it.
  Nothing to do on a printer. If you install or rescue by hand, pick the
  file with your printer's name (`docs/releasing.md`, "File names").
- **Fluidd 1.38.2** (from 1.38.1): file names are shown safely while you
  drag a file in the file list.
- **Klipper v0.14.0** (v0.14.0-17, from v0.13.0-827). `PROBE_ACCURACY` now
  also keeps its results in a `probe_accuracy` status object that macros can
  read. Cartesian and CoreXY moves now go through one shared step
  calculation in Klipper; the motion is the same. The printer boards keep
  their firmware: nothing is reflashed after this update, on the AD5X or on
  the Neptune 4 Max. On the AD5X this applies when Klipper runs as Python
  klippy (after a fallback, or with kiln-host switched off); kiln-host
  itself is unchanged.
- **⚠️ Using Happy Hare? Wait with this update.** Klipper v0.14 stops Happy Hare
  v4.2.0.4 and older at start (`expects 3 arguments, got 1`). The fixed Happy Hare
  v4.2.0.5 isn't out yet. I'll post in #beta-testing when it is. Without Happy Hare,
  nothing to do.
- Elegoo Neptune 4 Max (experimental): the touch screen service (OpenNeptune3D's display_connector, GPL-3.0) is updated from its June 2026 version to its latest (2026-11-19). It brings upstream's fixes: no crash when no filament sensor is configured, the screen found again after the service stopped uncleanly (old bytes on its serial line are cleared first), no crash on G-code files without a thumbnail, and the screen no longer stays on the bed mesh page after a mesh scan. Settings > WLAN now opens a Wi-Fi page that lists the networks around. On Kiln OS it can't change the network (only root may), so it says "Read only" and tells you to set Wi-Fi in `neptune.conf` or over SSH (`docs/neptune4max/wifi.md`). Kiln's change that only rewrites screen fields whose text changed is carried over. Tested with the screen stand-in, not yet on the printer.
- AD5X and Creator 5: **the touch screen is HelixScreen 1.2.0-alpha.12** (it was 1.2.0-alpha.5), with Kiln's changes carried over. What changes for you:
  - Settings > Display > **Light Off With Screen** turns the chamber light off a while after the screen sleeps (Light Off Delay: 1 minute to 1 hour) and back on when you wake it, only while the printer is idle. It replaces Kiln's own "Chamber light off when the screen sleeps": if you had that on, it stays on with a 1-minute delay. The IFS status light still goes dark with it and comes back when the screen wakes.
  - Picking a saved Wi-Fi network joins it without asking for the password again; a wrong saved password asks for a new one.
  - Moving Z by hand on the screen stops at Z 0: a jog down never goes below it, even when the screen's idea of the height was out of date.
  - English and Russian stay the only languages, as before; the language files are in HelixScreen's new smaller format.
  - Plus HelixScreen's own fixes and additions from 1.2.0-alpha.6 to alpha.12 (its release notes on GitHub).
- AD5X and Creator 5: **the 6.6 kernel moves from 6.6.18 to 6.6.164** (Linux 6.6.164-rt86 with Ingenic's X2600 drivers carried over), so it has the fixes of 147 stable releases since Ingenic's SDK: for the MIPS core, the eMMC, USB and the dwc2 USB controller, the rtw88 Wi-Fi driver, networking, ext4 and squashfs. Ingenic's own drivers (display, serial ports with the IFS, Ethernet) are the same as before. `uname -r` now shows `6.6.164-rt86-ad5x`. If the new kernel does not finish starting, the printer falls back as it does for any new kernel. Seven Wi-Fi patches Kiln carried for 6.6.18 are part of 6.6.164 itself now. Nothing to do on a printer.

### Tester checklist (everything new since v1.2.2)

Please report anything that fails in #beta-testing, with your printer, the version you came from, and what you saw.

**AD5X: update and start**
- [ ] The update installs from Fluidd (Software Updates → Kiln OS) and the printer starts back into Kiln OS (Settings shows v1.3.0-rc6).
- [ ] It starts normally after switching it off at the wall and on again: the screen comes up.
- [ ] If the screen offers a boot loader update: it installs, and the printer starts afterwards.
- [ ] Your settings, macros and installed plugins are all still there after the update.

**AD5X: screen (HelixScreen alpha.12)**
- [ ] Wi-Fi: joining a saved network doesn't ask for the password again. A wrong password asks for a new one.
- [ ] Settings > Display > Light Off With Screen: the chamber light goes off after the set delay, and comes back when you wake the screen.
- [ ] Moving Z down by hand on the screen stops at Z 0.
- [ ] English and Russian both show correctly (only those two are left).

**AD5X: Klipper and printing**
- [ ] Klipper starts with no warnings. Settings > System > Rust Klipper host (with Advanced settings on) says which host runs. Console command `KILN_HOST` says the same.
- [ ] A print with the IFS: colour changes, purge, and the first layer all work as on v1.2.2.
- [ ] Pause at a layer from Mainsail or Fluidd pauses at the right layer, with or without the zmod-compat plugin.
- [ ] If you switch the Rust Klipper host off: Klipper (Python) starts and prints as before.

**AD5X: plugins**
- [ ] Settings > Plugins lists plugins for your printer. Ones that need extra hardware are greyed out with what's missing. Ones for other printers (such as kiln-eddy) aren't offered.
- [ ] Installing, turning off and turning on a plugin still works. If you use Taglet, Macro pack or Sequences, they work on their new versions.
- [ ] Cameras: each camera shows once in Fluidd, not twice. Timelapse works if you use it.

**Elegoo Neptune 4 Max (experimental)**
- [ ] The update installs and starts (stays on the new slot).
- [ ] The touch screen starts, shows the right values, and its Wi-Fi page opens.
- [ ] Wi-Fi from the board's own module works.
- [ ] The setup wizard (`SETUP_WIZARD` in Fluidd or Mainsail) runs its steps for your probe, stock or Eddy.
- [ ] A print starts and finishes. `PRINT_START` takes your slicer's temperatures.
- [ ] Cancelling a print before the nozzle is hot ends cleanly.

## v1.3.0-rc5 (2026-12-16)

- **Built with Yocto.** This is the first Kiln OS built with Yocto (OpenEmbedded) instead of Buildroot, for the AD5X and the Elegoo Neptune 4 Max. Klipper, Moonraker, the screens, the plugins and your settings work as before; the update installs like any other. The recovery system is rebuilt with it and is written to the recovery partition after the first good start, as usual. Two builds of the same source now give the same files, byte for byte. Tested on an AD5X and a Neptune 4 Max; please report anything that behaves differently from v1.3.0-rc4 (logs from Fluidd or Mainsail help). The licences and the source code of everything in the image are published with the release, as before.
- AD5X: **a broken update now goes back by itself.** Until now the printer kept a new system as soon as SSH was running, even when nothing else worked (on 2026-12-16 a broken build couldn't find any user: no login, no web interface, no Klipper, and no automatic way back). Now every start first checks a few basics: the data partition is mounted, the system's users are found, root can log in, and SSH is listening. If one of them fails, the start doesn't count and the printer restarts into the recovery system (or, with Kiln's own boot loader, its fallback). On the first start of a new version it also waits until Moonraker and Klipper answer, for up to 5 minutes, and only then keeps the new version; it never restarts the printer while a print runs or is paused. A Klipper that was ready with your config before has to be ready again; a board firmware that is being updated, Klipper switched off or no Moonraker config don't count against it. The first start after an install from Flashforge's firmware checks only the basics. If the check keeps failing for a reason of your own (a config you changed), create `/data/ad5x/health.off` from the recovery system's SSH and the basics alone are enough. Writing the recovery system into slot A then happens after that check. Each failed check is kept with its time and reason in `/data/ad5x/health/log` (the newest 100 lines), so the reason is still there after the printer has started again. A failed check no longer turns extended memory off: the next start sees that the failure came from the check, not the memory. A power cut or a hang during start-up still counts against extended memory, as before; `ad5x-memory extended on` turns it back on. The basics wait up to 10 seconds for SSH to start listening. A new version is now told by the image's content, not only its name and date, so a second build with the same version name is checked too; the first start after this update checks the printer stack once more. Writing the recovery system into slot A no longer runs twice at the same time after a late confirmation (seen on a test printer: the second run failed, slot A was fine): the second run now waits for the first and then finds nothing left to write. The Creator 5 stays as it was (SSH running is enough) until it has had its own test; the Elegoo Neptune 4 Max's check is the same program, now shared, and behaves as before (`docs/boot-slots.md` "Boot confirmation").
- Elegoo Neptune 4 Max (experimental): the boot and recovery partitions of the eMMC image list their files in the same order in every build (folders sorted by name); before, the order depended on the build machine's folder, so two builds of the same version could differ. Nothing to do on a printer.
- Klipper's and Moonraker's precompiled Python files (`.pyc`) name each file by its path on the printer (`/usr/lib/klipper/...`, `/usr/lib/moonraker/...`) instead of the build machine's folder, so error tracebacks show real paths and the files no longer change with the folder the image is built in. Nothing to do on a printer.
- **Pause at a layer works on every printer, with or without zmod-compat.** Mainsail's and Fluidd's "pause at layer" (and the commands behind it, `SET_PAUSE_NEXT_LAYER` and `SET_PAUSE_AT_LAYER [LAYER=] [MACRO=]`) used to come from the zmod-compat plugin, so they were missing on a printer that can't run that plugin (the Creator 5, the Neptune 4 Max, coming ports) and on an AD5X with it switched off. They are now part of Kiln OS itself, the same macros with the same behaviour; the file still has to report its layers (`SET_PRINT_STATS_INFO CURRENT_LAYER=`, `docs/orcaslicer.md`). Nothing to do on an AD5X: zmod-compat 1.6.0, in this update, no longer has its own copy, and an older copy of the plugin installed by hand keeps working next to Kiln's. An owner's own `printer.cfg` on the Neptune 4 Max gets the macros through the `kiln.cfg` line it already has.
- For plugin authors: plugin API 1.24. `SET_PAUSE_NEXT_LAYER`, `SET_PAUSE_AT_LAYER` and the `SET_PRINT_STATS_INFO` that checks them (variables `pause_next_layer`, `pause_at_layer`) are in every printer's config (`klipper/common/kiln-macros.cfg`; `docs/plugin-api.md` "What every printer config provides", "Print"). A plugin that needs them asks for `"requires_os": "1.24"`; zmod-compat 1.6.0 does, so that version is never loaded on a Kiln OS without them (an older Kiln OS skips it with the reason).
- **Kiln OS's GitHub home is now `kilnos-labs/kiln-os`** (it was `djvalic/kiln-os`). The update check, the links on the touch screen and in the recovery, and the docs name the new address. Nothing to do on a printer: GitHub forwards the old address, so printers on older versions keep finding their updates.
- Neptune 4 Max (experimental): **the update agent, the watchdog and the boot logo start again with Kiln's packages in layers** (PR #123). The printer gets Kiln's shared layer without the Flashforge one, and five of the shared layer's start scripts read two of the Flashforge layer's files (the boot slot and the kernel kind) without checking for them. They now read them only where the image has them; a printer without them has no boot slot of that kind and runs Kiln's own kernel. The same for the shared start-up script (`rcS`), which stopped before any service started, and the plugins' start at boot. Nothing changes on the AD5X or the Creator 5.
- Creator 5 (experimental): **no more lock-up after a hard acceleration at full speed**. With `mode: hybrid`, a diagonal at 600 mm/s and 28,000-30,000 mm/s², joined to the move before it, shut the printer down ("Motor current sense fault"): after the acceleration the rotor ran ahead, and the current controllers, each limited to what its feed-forward left of the drive's voltage, held the wrong current until the drive locked. The current controllers now get the drive's full range, the voltage limit is applied to the voltage vector as a whole, and what it cuts is taken back out of the controllers (SimpleFOC patch Arduino-FOC 0005). The q current set point is also kept to what the drive can deliver at the motor's speed. On the bench printer afterwards: no shutdown and no fallback at 30,000 mm/s². Diagonals at 600 mm/s and 30,000 mm/s² are still past the drive's voltage (a motor can slip with a tool on), so the config stays at 20,000 mm/s² (`docs/creator5/acceleration-30k.md`). `MOTOR_STATUS` also shows the last handover from open loop and the learned current sense offset, and the main board's capture (`motor_stagec_query_capture`) records the voltages. Needs the main board firmware from this version.
- Creator 5 (experimental): **closed loop at 25,000-30,000 mm/s²**. With `mode: hybrid`, the closed loop allows the motor to lag further behind under hard acceleration and braking, in proportion to the acceleration, before it gives up (new tunables `fast_lag_deg`, `lag_acc_deg`, `speed_acc_ms`), and a fallback at low speed no longer keeps the next move in open loop for 20 ms. On the bench printer: 25,000 mm/s² with no fallbacks (straight and diagonal moves at 600 mm/s), 30,000 mm/s² with none for straight moves at 600 mm/s and diagonals at 560 mm/s; a diagonal at 600 mm/s and 30,000 mm/s² still fails now and then (`docs/creator5/stagec.md` section 10). The config stays at 20,000 mm/s². Needs the main board firmware from this version.
- Creator 5 (experimental): **X and Y in closed loop in the Creator 5 config**. `creator5.cfg` now runs X and Y with `mode: hybrid` at stock's 1.8 A run current, with the motor values measured on the bench printer, and raises the limits to 600 mm/s and 20,000 mm/s² (stock: 30,000). `crossover_down` now defaults to 2.0 rev/s (was 1.5): at 1.5 the closed loop gave up braking from 600 mm/s. Needs the main board firmware with the motor control (`mainboard-stageb.bin`).
- Creator 5 (experimental): **the buzzer**. Kiln OS plays its chimes, `M300` beeps and MIDI files (`[kiln_sound]`, the AD5X's sound module) and HelixScreen its UI sounds on the Creator 5's buzzer, which is on the same pin and PWM channel as the AD5X's (PC12, PWM 13); Settings > Sound > Printer Sounds shows on the Creator 5 too, and `device.toml` lists `sound.buzzer`. The AD5X plays as before.
- Elegoo Neptune 4 Max (experimental): when the newest release of the chosen channel has no update file for the printer (every stable release so far), the Kiln OS entry says "No Kiln OS update for this printer in release ..." instead of "Update check failed".
- Elegoo Neptune 4 Max (experimental), stock probe: the setup wizard's Z offset step no longer runs with a probe calibration that isn't saved yet. Klipper uses a new probe `z_offset` only after Save (it restarts), so the test patch printed at the old height, a few mm in the air on a new install, and Keep then replaced the calibrated `z_offset` with a wrong one. The probe step now says to Save first, and the Z offset step refuses until then.
- Elegoo Neptune 4 Max (experimental), stock probe: `PRINT_START` homes Z again when the printer is already homed (`G28 Z`), so Z is always taken with the bed at the print's temperature, as with the Eddy. Before, a print started on a printer that was still homed (after the wizard, a jog or a levelling macro) kept the earlier Z. The wizard's mesh step and `Auto_Full_Bed_Level` do the same.
- Elegoo Neptune 4 Max (experimental): the system image no longer carries about 3.7 MB of Buildroot's build bookkeeping files (`/.stamp_*`, `/.files-list*`), copied in by mistake with the Neptune's own files.
- Elegoo Neptune 4 Max (experimental): two reads or writes of the A/B boot state at the same moment (for example the boot check and an SSH session or Fluidd's recovery button) no longer get each other's mount: one of them could read the wrong slot, so a slot just updated stayed unconfirmed until the next boot.
- AD5X: the screen stream helper (`ad5x-fbstream`) also builds with libjpeg-turbo and with a 64-bit `time_t`, as the new build system uses; no change on the printer.
- The build date in `/etc/kiln-version` (and Moonraker's OS info) is now the date of the source commit, not the day the image was built, so two builds of the same commit are identical.
- Elegoo Neptune 4 Max (experimental): `PRINT_END` and `CANCEL_PRINT` with a cold nozzle (a cancel or a wizard abort before the nozzle heated) no longer stop halfway with "Extrude below minimum temp"; they skip the retract and still lift, present the bed and switch the motors off.
- Elegoo Neptune 4 Max (experimental): switching between the stock probe and a probe plugin (kiln-eddy) keeps the stock probe's calibration. `ENABLE_PLUGIN` moves the stock probe's saved `z_offset` (the `[probe]` section in `kiln-tuning.cfg`) aside to `.kiln-saved/probe-tuning.cfg` and says so; `DISABLE_PLUGIN` or `REMOVE_PLUGIN` puts it back. Before, Klipper didn't start after the switch to the Eddy until that section was deleted by hand (`Option 'pin' in section 'probe' must be specified`), and the stock probe was back at `z_offset` 0.0 afterwards. Both commands ask for `SAVE_CONFIG` or `RESTART` first while a probe `z_offset` isn't saved yet.
- Elegoo Neptune 4 Max (experimental): Kiln now tells you when your touch screen runs a firmware it was not tested with. At each start the display service writes the screen's model and UI version to `screen-firmware.txt` in the logs folder (Fluidd and Mainsail list it with the logs), with a line that says whether that version was tested with Kiln (only Elegoo's UI 1.2.12 so far), is untested but known to the screen service, or is unknown to both, and what to expect. The screen keeps working as before in every case; attach the file when you report a screen problem (`docs/neptune4max/README.md` "Screen firmware versions"). Runs on the owner's Neptune 4 Max (UI 1.2.12). Nothing changes on the AD5X or the Creator 5.
- Elegoo Neptune 4 Max (experimental): Wi-Fi. The board's own Wi-Fi module (an AP6212, 2.4 GHz) is switched on: the driver and its firmware (from linux-firmware) are in the image, and the printer gets a `wlan0` that Kiln's NetworkManager runs like the AD5X's. On the owner's printer the module is found and lists the networks around; joining one is not tested yet. The recovery stays on the cable.
- Elegoo Neptune 4 Max (experimental): a Wi-Fi network without SSH, from a file as single-board computer images take it. Write `WIFI_SSID=` and `WIFI_PSK=` (and `WIFI_COUNTRY=`, two letters, for your country's channels) into `neptune/neptune.conf` on the eMMC's boot partition; at its next start the printer saves the network, joins it at every start from then on, and takes the password out of that file again (the `WIFI_PSK` line is left empty, the `WIFI_SSID` line becomes a comment). No `WIFI_PSK` means an open network. What it did is in `wifi-setup.log` in Fluidd's and Mainsail's logs, never the password. Over SSH `nmcli device wifi connect "My network" password "..."` works as well (`docs/neptune4max/wifi.md`). Nothing changes on the AD5X.
- Elegoo Neptune 4 Max (experimental): a Kiln OS update now brings its recovery along. Until now the recovery (the small system on its own partition that is left when Kiln OS doesn't start) stayed the one from the day the printer was installed, whatever was updated since. Each Kiln OS now carries the recovery it was built with and, a minute or two after its first confirmed start, puts it on the recovery partition when that holds another one: only once Moonraker and Klipper came up healthy, never from a system that is still being tried after an update, never while a print runs. The new files are written next to the old ones and read back, then the names change over in a single write, so a power cut leaves either the old recovery or the new one, never half of each; if the new one doesn't read back right, the old one is put back. `neptune-recovery-update status` shows what the printer holds; `touch /data/ad5x/recovery-update.disable` turns it off (`docs/neptune4max/updates.md` "The recovery travels with Kiln OS"). The system image grows by about 10 MB (67 of the slot's 512 MB). Tested on a computer; not yet run on the printer. Nothing changes on the AD5X.
- Elegoo Neptune 4 Max (experimental): into the recovery and back. `neptune-boot-recovery` (as root), or `POST /machine/kiln_os/boot_recovery` from any client, starts the recovery at the next boot, once: the boot after it is Kiln OS again by itself, also when the recovery never shows up on the network, so asking for it can't leave the printer stuck there. Until now that API call ran into a timeout on this printer. After failed starts (the recovery as the fallback) nothing changes: the printer stays in the recovery, and the new `neptune-boot-main` there goes back to Kiln OS (`neptune-boot-main a` or `b` picks the slot). The recovery's banner, now also shown when you log in over SSH, says why it runs and names the way back. Until now the only way back was editing a file on the boot partition by hand (`docs/neptune4max/updates.md` "Into the recovery and back"). Tested on a computer; not yet run on the printer. Nothing changes on the AD5X.
- For people building Kiln OS: the Neptune 4 Max build (`buildroot/board/neptune4max/build.sh`) builds the recovery before the main image, which carries it; `build.sh system` alone needs a recovery built earlier and says so.
- Elegoo Neptune 4 Max (experimental): a guide for installing Kiln OS on a printer that runs Elegoo's firmware, and for going back (`docs/neptune4max/install.md`, `return-to-stock.md`). Only for the Max whose print head hangs on a ribbon cable (mainboard ZNP-K1 V2.0). The eMMC module is backed up and written in a USB adapter, the mainboard gets its firmware from a microSD card. Each step says what was tested: so far on a computer only, nobody has installed it on a stock printer. The files for it (the eMMC image as `.img.xz` and an install kit) are in a release only when its notes say so.
- Elegoo Neptune 4 Max (experimental): a tool for the computer, `kiln-emmc` (Linux and macOS, in the install kit), backs up the printer's eMMC module (read twice and compared), writes the image and reads it back, and restores a backup. It refuses a disk that is in use, the computer's own disk and anything larger than 64 GB.
- Elegoo Neptune 4 Max (experimental): the image's first partition (`NEPTUNE`) now carries the mainboard's firmware for a microSD card (folder `mcu-firmware`, with the steps), so a first install needs no second download for it.
- Elegoo Neptune 4 Max (experimental): the printer says in plain words when the mainboard doesn't answer or still runs Elegoo's firmware (the microSD step of the install is missing), and when a USB toolhead board answers (the image is not for that printer): as a note in Fluidd and Mainsail (the bell) and on the serial console. It can't tell the Neptune 4 models apart otherwise. A printer that already runs Kiln OS with a current Klipper firmware on its mainboard gets no note; nothing changes on the AD5X.

## v1.3.0-rc4 (2026-12-14)

- Plugin list: Kiln Fire 0.6.2 (a `www/SOURCES` file names the source of its WebAssembly files, for the new rule below; nothing else changes).
- For plugin authors: every plugin in the plugin list builds the programs it ships from source. A compiled file (a program, a library, WebAssembly) needs a `SOURCES` file next to it or above it that says what it is built from, and the plugin a build script that makes it again; `tools/check_plugin.py` refuses it otherwise (`docs/plugins.md` "Programs built from source", with the reasons).
- Return to Flashforge firmware no longer lets stock write the IFS again. Stock's board update at its first start wrote the eboard, the mainboard and the IFS; the IFS write wasn't needed (it already runs Flashforge's firmware unless you switched it to Klipper) and could leave the IFS not answering, on stock and on Kiln. Kiln now switches that part of stock's update off (the eboard and mainboard are still restored). While the IFS is set to Kiln's Klipper firmware, Return to Flashforge firmware asks you to switch it to Stock first (Settings > Devices > IFS firmware), as Kiln's own flasher does that more safely (issue #124; thanks to k0ra09 for the report and the logs).
- Elegoo Neptune 4 Max (experimental): Fluidd's and Mainsail's macros come sorted into groups as on the AD5X (Filament, Calibration, During print, Light & sound, System; print-start helpers and KAMP names hidden), written once while the web interface has no macro settings of its own. Nothing changes on the AD5X.
- Elegoo Neptune 4 Max (experimental): the BTT Eddy is a plugin now, kiln-eddy, instead of the `eddy.cfg` Kiln had in its config folder. Kiln's `printer.cfg` loads the probe from one file Kiln writes, `probe-active.cfg`: the stock probe, or with the plugin on, the Eddy (Z homing on the Eddy, a tap for Z at every print start, rapid_scan meshes, and the setup wizard's Eddy calibration, which now asks to go on after each Klipper restart). The plugin is offered only when a Klipper RP2040 is on USB at start (an Eddy shows up as one). Its print start no longer wraps `G28`, `SET_GCODE_OFFSET` or `Z_OFFSET_APPLY_PROBE`; the first-layer offset is kept as the tap's own (`tap_z_offset`). An owner's own `printer.cfg` replaces its `[include eddy.cfg]` with `[include /home/klipper/printer_data/config/probe-active.cfg]` and puts the Eddy's serial, offsets and mesh area in `kiln-eddy.cfg`; the saved Eddy calibration stays valid, and print macros that call `_PROBE_PRINT_START_BEGIN` or `_PROBE_HOME_AND_MESH` keep working (`docs/neptune4max/setup-and-print.md` "From Neptune OS's eddy.cfg to the kiln-eddy plugin"). Not yet run on the printer. Nothing changes on the AD5X or the Creator 5.
- For plugin authors: plugin API 1.23. A plugin can be the printer's probe (`plugin.json` `"provides": ["probe"]`): on a printer with a probe slot (`device.json` `probe_config`; the Neptune 4 Max) Kiln leaves its stock probe out while the plugin runs, stops Klipper with the reason when an enabled probe plugin can't run, and allows one probe plugin at a time; such a plugin defines the print start hooks `KILN_PROBE_PRINT_START` and `KILN_PROBE_HOME_AND_MESH` (the Neptune's names until now, `_PROBE_PRINT_START_BEGIN` and `_PROBE_HOME_AND_MESH`, stay as aliases) (`docs/plugin-api.md` "Probe plugins"). A plugin's Klipper module can add setup wizard steps or replace one of Kiln's (`register_step`, `register_z_homeable` and step helpers on `kiln_setup`; questions with `SETUP_WIZARD_STEP ACTION=answer ANSWER=`; `save_and_restart` and the `resume` prompt) (`docs/plugin-api.md` "Wizard steps from plugins"). `printer.kiln_plugins` `available.<name>.provides`, `printer.kiln_setup` `steps`; the Neptune 4 Max's feature `probe.eddy` is found at start (`docs/devices.md`). On the AD5X the wizard calls return False and a probe plugin is refused; nothing else changes.
- Elegoo Neptune 4 Max (experimental): turning the kiln-eddy plugin off (`DISABLE_PLUGIN` or `REMOVE_PLUGIN`) no longer leaves Klipper unable to start on the stock probe. The Eddy's calibration that `SAVE_CONFIG` wrote into `printer.cfg` is moved aside to `.kiln-saved/kiln-eddy.cfg` in the config folder (with a copy of `printer.cfg` as it was, the first time), and turning the plugin on again puts it back, unless the Eddy was calibrated again meanwhile. Meshes, PID and everything else in `printer.cfg` stay as they are. Not yet run on the printer. Nothing changes on the AD5X.
- For plugin authors: plugin API 1.23 also adds `plugin.json` `saved_sections` (with `provides` only): the plugin's sections in `printer.cfg`'s SAVE_CONFIG block, moved aside while it is off and back when it is on; refused while Klipper has unsaved SAVE_CONFIG changes. `printer.kiln_plugins` `available.<name>.saved_sections` and `saved_aside` (`docs/plugin-api.md` "Probe plugins").
- Elegoo Neptune 4 Max (experimental): the touch screen in the browser. With `SCREEN_MIRROR=yes` in `/data/neptune/printer.conf`, Fluidd (and Mainsail) get a "screen" camera tile with a view-only copy of the screen: the page it is on, the values the screen service writes to it (temperatures, position, print time, the file list) and its buttons, drawn by Kiln from what the service sends the screen (it is not a picture of the screen; the screen's own pictures, and pages it opens by itself, can't be shown). Off by default. For development, the same page runs as a stand-in screen on a laptop, which the screen service drives as the real one and which takes clicks as touches (`docs/neptune4max/README.md` "Screen in the browser"). Tested on a laptop; not yet run on the printer.
- Webcams: a camera that already has a webcam section in `moonraker.conf` (pointing at `/webcam/stream` or `/webcam/?action=stream`, or `/webcam2/...` for the second camera) is no longer listed twice in Fluidd. Kiln no longer adds its own "Chamber/Bed" or "Camera 2" entry for that camera and removes the one it added before, so the section's settings, such as its rotation, are what Fluidd uses. Without such a section nothing changes (found on the Neptune 4 Max, where the owner's section came from Neptune OS).
- Fluidd's webcam list no longer has a disabled "screen" entry on printers without a screen stream (no framebuffer, such as the Neptune 4 Max with its serial touch screen); Kiln removes the one it added earlier. On the AD5X nothing changes.
- Elegoo Neptune 4 Max (experimental): the nozzle's highest allowed temperature is 310 C instead of 330 C (Elegoo rates the hotend for 300 C). An owner's own `printer.cfg` keeps its value until changed by hand.
- Nozzle size on printers other than the AD5X: `SET_NOZZLE_SIZE SIZE=0.6` and a **Nozzle size** step in the setup wizard (Fluidd/Mainsail), as on the AD5X. The size is saved in `nozzle.cfg` next to `printer.cfg`, which then wins over `printer.cfg`'s `nozzle_diameter`, and Klipper restarts. On a printer with more than one extruder (the Creator 5) it is refused: each tool's size stays in its own section of the printer's config. The module is `[kiln_nozzle]` there, in Kiln's core `kiln.cfg`; on the AD5X `[ad5x_nozzle]` is also `printer.kiln_nozzle` (`docs/devices.md` "Kiln names"). Nothing else changes on the AD5X.
- Elegoo Neptune 4 Max (experimental): the heatbreak and mainboard fan works like the AD5X's board fan. It runs at full speed while a motor is enabled, a heater has a target, a print runs, the nozzle is above 50 °C or the board's CPU is at 60 °C or more, and stops 30 seconds after the last of those. Stock ran it at half speed for 12 hours after any use and after every power-on. This is in the default config for new installs; an existing `printer.cfg` keeps its own fan section until it is changed by hand.
- Elegoo Neptune 4 Max (experimental): the leftover `CAMERA_*` camera settings from Neptune OS are gone from `/etc/neptune/printer.conf`; they did nothing on Kiln OS. Camera settings are in `/data/ad5x/camera.conf`, as on the AD5X.
- Plugin list: kiln-eddy 0.1.0 (new, Elegoo Neptune 4 Max only): a BTT Eddy or Eddy Duo on USB as the printer's probe and Z endstop, with a tap at every print start, rapid_scan meshes and the setup wizard's Eddy calibration. Needs plugin API 1.23 (this version); offered once an Eddy is found on USB at start. Not shown on the AD5X.
- Plugin list: on the AD5X, a plugin the list says is made for other printers only (such as kiln-eddy, for the Neptune 4 Max's Eddy probe) is not shown on the touch screen, in Fluidd or Mainsail, and `INSTALL_PLUGIN` refuses it with the printer it is for. Every plugin the AD5X listed before is still listed. Other printers list every plugin as before, sorted by whether it fits.
- For plugin authors: a catalog entry needs to fit at least one printer it names, no longer the AD5X; a feature the printer finds at start may still be undetected (`tools/test_plugin_catalog.py`, `docs/plugin-api.md` "Which printers"). An entry whose `devices` leaves out `"flashforge,ad5x"` and `"*"` is hidden on the AD5X.
- For people building Kiln OS: the update builder's `plugin-repos` step gives the plugins' own tests a klippy for the build machine (`KLIPPY_DIR`, `tools/test_plugin_repos.sh`), which kiln-eddy's tests load the plugin into.
- Plugin list: Taglet 0.1.3 (a button back to Mainsail or Fluidd after a print or save).
- Plugin list: Tailscale 0.2.0, with an ARM build of tailscaled beside the AD5X's (for the Neptune 4 Max port); it needs 400 MB of memory instead of the AD5X's Extended memory switch, which on an AD5X still means Extended memory on a 512 MiB printer. Offered only on the AD5X and the Neptune 4 Max, the printers it has a build for.
- For people building Kiln OS: the update builder builds the Elegoo Neptune 4 Max's image in every run, from the same tree and with the same upstream updates as the AD5X's, checks it vendor-free and boots its whole eMMC image in QEMU; a failure there fails the run like any test. Each release then carries `kiln-os-VERSION-neptune4max-update.squashfs` in the same `SHA256SUMS` (`tools/release.sh --neptune4max`; experimental, and a Neptune installs it only after its owner turns updates on, `docs/neptune4max/updates.md`). The builder image adds QEMU for 64-bit Arm, mtools, zstd and SWIG 4.2 (`tools/builder/Dockerfile`). Nothing changes on the AD5X.
- For people building Kiln OS: the Neptune 4 Max build (`buildroot/board/neptune4max/build.sh`) takes the files Kiln's own packages installed last time out of the image before installing them again (`refresh-packages.sh`), so a file a package no longer installs no longer stays in a locally rebuilt image. Found when an old first-boot `printer.cfg` was still in `/usr/share/ad5x/defaults`, where a fresh install would have copied it before the Neptune's own.
- For people porting Kiln OS to a printer: device ids are lower case letters and digits, with the maker in front when the model name alone could be another maker's (`crealityk2plus`), and the build refuses two printers with the same id, codename or `"vendor,model"` (`docs/devices.md` "Device ids").
- For people porting Kiln OS to a printer: the build tree can hold more than one CPU family. A family's options are in `buildroot/platform/<platform>/platform.defconfig` (today `x2600`, the Ingenic X2600), every printer's in `buildroot/board/common/common.defconfig`, and `tools/make_defconfig.py` makes each defconfig from those and the printer's `defconfig.fragment`; `device.toml` names the printer's platform (`[soc] platform`) (`docs/devices.md` "Platforms"). The AD5X, its recovery OS and the Creator 5 build with the same options as before.
- For people porting Kiln OS to a printer: the Klipper config in the image follows the printer (`docs/devices.md` "Klipper config"). A printer other than the AD5X and the Creator 5 gets its own `klipper/<device>/` folder instead of the AD5X's config, and the start-up no longer replaces a `printer.cfg` that doesn't include `ad5x.cfg` on any printer but the AD5X, so another printer's own config is kept. Nothing changes on the AD5X or the Creator 5.
- For people porting Kiln OS to a printer: Kiln's Rust programs choose their Rust target by CPU (Kiln's own `mipsel-kiln-linux-gnu` on the X2600, Rust's built-in `aarch64-unknown-linux-gnu` prepared for aarch64 but not turned on yet), and on a CPU they don't support yet kiln-host, kiln-metadata, kiln-agent and the prebuilt `kiln-rust-bin` are left out of the image instead of breaking the build (`docs/devices.md` "Platforms"). The AD5X builds them as before.
- **Elegoo Neptune 4 Max, experimental** (device `neptune4max`, platform `rk3328`): Kiln OS images build for the Neptune 4 Max, with the board layer of the owner's Neptune OS (U-Boot, A/B slots, watchdog, health-checked boot, recovery), mainline Linux 7.3 with real-time preemption (6.18 LTS as the fallback) and the stock Klipper config with an optional BTT Eddy config. Runs on one printer (boots, Klipper ready, homes and meshes with the Eddy); no print yet, no published images (`docs/neptune4max/`). Kiln's start scripts gained switches for a printer with its own boot layer; nothing changes on the AD5X or the Creator 5.
- Elegoo Neptune 4 Max (experimental): Kiln drives the touch screen. It runs the same screen service as Neptune OS (OpenNeptune3D's display_connector, GPL-3.0, with the screen's stock Elegoo firmware); an existing `display_connector.cfg` is kept as it is, and `DISPLAY=no` in `/data/neptune/printer.conf` turns it off (`docs/neptune4max/README.md` "Touch screen"). Built and checked in QEMU; not yet run on the printer.
- Elegoo Neptune 4 Max (experimental): a USB camera counts as the printer's camera when one is plugged in, so plugins that need a camera (timelapse) can be installed. The camera is an add-on there, so the `camera` feature is found at start (`"runtime"`) and again when a camera is plugged in or out (`docs/devices.md` "Features found at start"). Nothing changes on the AD5X or the Creator 5.
- Elegoo Neptune 4 Max (experimental): `neptune-update --recovery FILE [SHA256]` writes Kiln's recovery image into the recovery partition (checks the image and the partition, reads it back, leaves the boot state alone), so a printer coming from Neptune OS gets Kiln's own recovery too (`docs/neptune4max/bring-up.md` "Updating Kiln on the printer").
- Elegoo Neptune 4 Max (experimental): the setup wizard. `SETUP_WIZARD` opens it in Fluidd or Mainsail as a list of steps, picked from the printer's hardware: a self-check, the probe's calibration (a BTT Eddy's drive current, height and tap, as Klipper's Eddy guide describes; or the stock probe's `PROBE_CALIBRATE`), PID, a bed mesh like a print's, a Z offset test patch, and Save. Moves start only when asked, and the very first Eddy calibration asks you to put the nozzle about 20 mm above the bed by hand. An owner's own `printer.cfg` adds one line to get it (`docs/neptune4max/setup-and-print.md`). Not yet run on the printer.
- Elegoo Neptune 4 Max (experimental): Kiln's default config has its own print macros, `PRINT_START`, `PRINT_END`, `CANCEL_PRINT`, `PAUSE` and `RESUME`, which take the temperature names the common slicers send (`BED_TEMP`, `BED`, `EXTRUDER_TEMP`, `HOTEND`, ...), and `KILN_Z_MODE MODE=mesh|none` (a mesh of the print area each print, or the saved mesh). With a bed temperature of 0 the print start no longer waits for the bed forever. An owner's own print macros stay as they are. Not yet run on the printer.
- Elegoo Neptune 4 Max (experimental): with the stock probe, saving its Z offset no longer fails with "conflicts with included value"; the value goes to `kiln-tuning.cfg` next to `printer.cfg`.
- For people porting Kiln OS to a printer: the setup wizard runs on other printers as `[kiln_setup]` and offers only the steps the printer's hardware allows; the status object has a new `steps` list (also on the AD5X, where it is the same steps as always) (`docs/setup-wizard.md` "Other printers"). Nothing changes on the AD5X.
- Printers other than the AD5X get Kiln's plugin manager: `ENABLE_PLUGIN`, `DISABLE_PLUGIN`, `LIST_PLUGINS` and `INSTALL_PLUGIN` were "Unknown command" there, so no plugin could be turned on (found on the Neptune 4 Max). The manager is now in Kiln's core Klipper file `/usr/share/kiln/klipper/kiln.cfg` (`[kiln_plugins]` and the plugin list, nothing a printer config already has), which Kiln's `printer.cfg` for the Neptune 4 Max and the Creator 5 draft include. An owner who keeps a `printer.cfg` of their own adds one line, `[include /usr/share/kiln/klipper/kiln.cfg]` (`docs/neptune4max/bring-up.md` "Plugins", `docs/plugin-api.md` "What every printer config provides"). On such a printer a plugin's root scripts are refused at once with the reason (the root update agent is the AD5X's only so far) instead of after six minutes. Nothing changes on the AD5X.
- Elegoo Neptune 4 Max (experimental): plugins with root scripts work there. The update agent that runs them as root on the AD5X now also runs on another printer whose `device.toml` asks for it (`[kiln] root_agent = true`), doing only the printer-neutral part: a plugin's `root/` scripts (`ENABLE_PLUGIN ... ROOT=1`), restarting Moonraker when a plugin's Moonraker part changes, and installing a Kiln OS update. The AD5X's own requests (boot slots, kernel, recovery, IFS, screen) never run there (`docs/devices.md` "Root agent", `docs/neptune4max/updates.md`). Nothing changes on the AD5X.
- Elegoo Neptune 4 Max (experimental): Kiln OS updates through Fluidd's Update button, off until the owner creates `/data/ad5x/os-updates.enable`. The update is the system image for one slot, `kiln-os-<version>-neptune4max-update.squashfs`, from the same release and `SHA256SUMS` as the AD5X's; the printer checks it is for this printer and that this start is confirmed, writes it into the other slot, reboots and tries it once, and goes back to the previous version when Klipper and Moonraker don't come up. Not tried on the printer yet, and no update file is published yet (`docs/neptune4max/updates.md`).
- For people porting Kiln OS to a printer: `device.toml` gains `[kiln] root_agent` and `[updates] package` (the format of the printer's update file, today `squashfs`), and the printer's own installer goes in `/usr/lib/kiln/device/os-update` (`docs/devices.md` "Root agent"). The AD5X's and the Creator 5's `device.json` stay the same.
- **Creator 5 / 5 Pro, experimental, not for printing yet** (device `creator5`; contributed by jolting): the Creator 5 image carries a draft Klipper config (four tools, the 5 Pro's chamber, the probe, the tool docks and tool change, off by default), Kiln's own firmware for the heater, toolhead and level boards and a mainline firmware for the main board's GD32H757 with Kiln's own motor control, tools to flash each board and to go back to stock's, a first installer for the eMMC, and start scripts that reset the main board and wake the small boards before Klipper. Kiln's Klipper stays off on a Creator 5 until its owner turns it on (`docs/creator5/`). Nothing of this goes into the AD5X image.
- Creator 5: the Klipper config, its modules and its first-boot `printer.cfg` and `unit.cfg` are installed the same way as any printer's but the AD5X's (`klipper/creator5/`), and the first-boot files are copied on every printer at start, so the Creator 5 and the Neptune 4 Max get theirs from `/usr/share/kiln/defaults/<device>` (`docs/devices.md` "Klipper config"). The Neptune 4 Max's `printer.cfg` moves there from `/usr/share/ad5x/defaults`; an existing `printer.cfg` is kept as before. Nothing changes on the AD5X.
- The screen stream's page (port 8092) is titled with the printer's name from the image (`Creator5 screen`); the AD5X's stays `AD5X screen`.
- For people building Kiln OS: `tools/build_mcu.sh` builds the board firmware with Debian's `gcc-arm-none-eabi` 14.2 as well as the Arm GNU Toolchain 10.3-2021.10 (found in `~/.local/arm-toolchain` or through `KILN_ARM_TOOLCHAIN`, `tools/arm_toolchain.sh`); the AD5X firmware it builds is unchanged. `tools/test_printer.sh PRINTER` runs every test listed for a printer in `tools/tests.list`.
- For people building or porting Kiln OS: `tools/extract-stock-files.sh` copies the Flashforge files Kiln OS reads or restores from a printer, a backup, an eMMC image or an update package into the git-ignored `stock/` and checks them against a printer's manifest (the Creator 5's so far; `docs/stock-files.md`). Nothing changes in the images.
- For people porting Kiln OS: the 6.6 kernel's device trees are split so hardware shared by Flashforge's X2600 printers is described once (`kernel-ingenic66/`); the AD5X's compiled device tree is byte for byte the same. The AD5X's installer helpers are in `tools/install/install-lib.sh`, shared with the Creator 5's installer, and the main board flashers share their GPIO and serial code (`mainboard_isp.py`); the AD5X's installer and `ad5x-flash-n32` work as before. Klipper MCU patch 0007 (the IFS's F37 request) moved to the shared folder; the AD5X's firmware version is unchanged.
- Creator 5 (experimental): the speaker works. Kiln OS plays its chimes, `M300` beeps and MIDI files (`[kiln_sound]`, the AD5X's sound module) and HelixScreen its touch sounds on the Creator 5's speaker through ALSA; Settings > Sound > Printer Sounds shows on the Creator 5 too, and `device.toml` lists `sound.buzzer`. Not tested on a printer yet: `docs/sound.md` has the steps. The AD5X plays as before.
- Creator 5 (experimental): plugins with root scripts work there. The Creator 5 image turns on the root update agent's device mode, as on the Neptune 4 Max (`[kiln] root_agent = true`): it runs a plugin's root scripts and restarts Moonraker when a plugin changes; Kiln OS updates are refused there, as the image has no installer yet. The bring-up USB stick no longer blocks the agent in such an image. Nothing changes on the AD5X.
- Creator 5 (experimental, not yet tested on the printer): plugins. Its Klipper config gets the plugin manager from Kiln's core `kiln.cfg`, as every printer but the AD5X does, so `ENABLE_PLUGIN`, `INSTALL_PLUGIN`, Settings > Plugins and `printer.kiln_plugins` work there (`docs/creator5/plugins.md`). Which plugins fit follows its `device.json`: notify, Obico and timelapse do; the AD5X's (the shipped zMod plugins, the IFS plugins, nozzle-guard) stay off. Nothing changes on the AD5X.
- Creator 5 (experimental): the main board's motor drive and closed loop. The drive now makes every winding voltage from two pulses (MCU patch 0022): a positive voltage above about 1.2 V used to be a single pulse, and the switching loss that changed there made the motor identification read R up to 30 % low, depending on where the rotor rested, and the closed loop fall back to open loop on most moves. Open-loop vibration dropped at 60–120 mm/s. Stage C no longer learns R and the dead-time loss online (they drifted; identification gives them), and X and Y's `torque_constant` is 0.22, the back-EMF the closed loop measures on these motors, which also lowers the open-loop speed cap at 1.2 A from 265 to 232 mm/s. On the bench, with both motors closed loop: no fallbacks from 200 to 300 mm/s.
- Creator 5 (experimental): the closed-loop speed cap. With `mode: hybrid`, the speed cap `creator5_motor` checks against `max_velocity` now counts the firmware's field weakening: 685 mm/s at 1.8 A on X and Y (it was 417 mm/s), so stock's 600 mm/s passes the check. Open loop's cap is unchanged.
- Creator 5 (experimental): a print start and end in the draft Klipper config (`klipper/creator5/print.cfg`): `PRINT_START` with a temperature per tool, the bed and the chamber, and the first tool (it homes with the carriage empty, heats, meshes, then picks up, heats and purges the first tool), `PRINT_END`, `CANCEL_PRINT`, a pause that parks at the purge spot and a resume that reheats only the paused tool, `M600`, a pause on filament runout of the tool on the carriage, and `LOAD_FILAMENT` / `UNLOAD_FILAMENT` per tool. A hotend heats only while its tool is on the carriage. A tool change to the tool already on the carriage now does nothing instead of stopping the print. Needs the tool change, which is still off; tested without a printer only.
- Creator 5 (experimental): the main board firmware runs its step timing and motor control from the chip's fast internal memory (MCU patch 0021), which ends the "Motor steps too close" stops that came and went with the build; its closed loop keeps within the drive's 21.6 V and weakens the field at speed. Tested on the printer with open-loop sweeps; the AD5X's firmware is unchanged.
- Creator 5 (experimental): **why a reversal dropped to open loop**. With `mode: hybrid`, `MOTOR_STATUS` also shows the last time the blend to open loop ran out shortly before a handover: the speed and acceleration then, how long the speed was back above the handover speed during the blend and what held the return to closed loop back, and how long the motor ran fully open loop. Needs the main board firmware from this version (new `motor_stagec_query_dropped`).
- Creator 5 (experimental): **less open-loop current on fast reversals**. With `mode: hybrid`, a reversal fast enough that the blend to open loop hasn't finished (600 mm/s at 20,000 mm/s²) now goes back to closed loop within 1 ms instead of 10, so the open loop no longer carries the start of the next move. `MOTOR_STATUS` counts these returns separately from the handovers ("re-closed mid-blend"). Needs the main board firmware from this version.
- Creator 5 (experimental): **why a move stayed open loop**. With `mode: hybrid`, `MOTOR_STATUS` also shows the last move that went past the handover speed without switching to closed loop: how long it was above that speed, what held the handover back and for how long (each of the observer's checks, the current sense's offset not yet known, the wait after a fallback), how close the observer came to the confidence the handover needs, and the move's top speed and acceleration. Needs the main board firmware from this version (new `motor_stagec_query_missed`).
- Creator 5 (experimental): **fewer closed-loop fallbacks under hard braking**. With `mode: hybrid`, the check that the motor's measured speed follows the commanded one now compares both through the same short filter. Braking hard through the low-speed handover (600 mm/s at 10,000 mm/s²), the closed loop gave up on it now and then: the commanded speed from the steps jumps at low step rates and the rotor rings on the belt, and the unfiltered check read that as lost tracking. Needs the main board firmware from this version.
- Creator 5 (experimental): **"Motor steps too close" at 600 mm/s fixed**. With both motors closed loop, moves at 600 mm/s and 3,500 mm/s² or more shut the printer down at 16 microsteps: the motor control interrupt held some steps back by about 21 µs, and the next step then came only 2–4 µs later. Each step now carries the time Klipper scheduled it for (MCU patch 0023), so a late step is no longer taken for a doubled one, and the motor follows the scheduled path, not the moment the step arrived. In the simulation the closed loop now holds 1,000 mm/s at 1.8 A, where the long 850 mm/s cruises used to trip the overcurrent check. Needs the main board firmware from this version.
- Creator 5 (experimental): **closed loop on the configured motor values; identification as a report; why it fell back**. With `mode: hybrid`, stage C now uses `phase_resistance`, `phase_inductance`, `torque_constant` and the new `dead_time_loss` (volt) from the config. `MOTOR_IDENTIFY` still measures them at rest, waits for the result and prints it next to the configured values; it only uses them with `APPLY=1`. On the printer the measurement depends on where the rotor rests (Y's L read 2.69–3.51 mH over one electrical turn), and identified at an unlucky spot the motors fell back to open loop at 600 mm/s on every run; with fixed values, none. `MOTOR_STATUS` now also shows the last fallback: why the closed loop gave up, at what motor speed and acceleration, with the load angle. Needs the main board firmware from this version (new `motor_stagec_set_motor` and `motor_stagec_query_fallback`); open loop is unchanged.

## v1.3.0-rc3 (2026-12-12)

- The plugin list before Klipper starts no longer stops when the system can't switch to the klipper user to read the printer's device files (it reads them as it is); found by the image test.
- **New plugin: Taglet 0.1.2** (any printer, plugin API 1.22): type a name and print a gift tag or a door sign from your phone, with holiday themes and templates, in one colour or several on an IFS printer. In the plugin list as "Taglet (name tags and gift tags)". Irons the plate, the letters and the decoration by default.
- Plugin list: Macro pack 1.5.0 (works on printers without a heated bed or with several extruders; Install more leaves out plugins made for other printers) and Sequences 0.3.5 (the end park into the purge box keeps to Kiln's box limits); list serial 2026121101.
- **Feature names are a registry** (for plugin authors and people porting Kiln OS to a printer, `docs/devices.md` "Feature names"): `klipper/common/features.toml` lists every hardware feature name with its meaning, its parameters, the plugin API version that added it and whether an owner can add it to a printer that doesn't have it. It adds 25 names from the device support work (`filament.runout`, `fan.aux`, `light.chamber`, `nozzle.clean`, `purge.location`, `motion.accelerometer` and more); `/etc/kiln/device.json` lists them too, and the names it had keep their values. The printer gets the registry as `/usr/share/kiln/features.json`. `device.json` also adds `compatible` (the printer's `vendor,model` names, which a plugin's `devices` list matches) and `feature_params` (today the number of filament lanes).
- **Plugins say which printers they are for** (plugin API 1.22, `docs/plugin-api.md` "Which printers"): on a printer other than the AD5X, a plugin that doesn't say it supports it, or is made for other printers, stays off until its owner confirms it with `ENABLE_PLUGIN NAME=<name> FORCE=1`; the confirmation is for that copy, so a changed plugin is asked about again, and root runs its boot scripts only for the confirmed copy. A plugin that needs hardware the printer doesn't have is refused. Nothing changes on the AD5X.
- **Plugin parts per printer** (plugin API 1.22, `docs/plugin-api.md` `parts`): a plugin can list config files that load only on printers with the hardware they need (an IFS part, a part for four lanes); Kiln includes them under the plugin's line in `plugins-active.cfg` at each start.
- **Plugin API 1.22**: `printer.ad5x_plugins` tells for each installed and catalog plugin its group on this printer (fits, needs extra hardware, made for another printer), what it is missing (also as a list of alternatives per need, `missing_choices`, for screens in other languages), whether it is a legacy plugin, which printers an installed plugin names (`devices`) and whether its owner confirmed it, plus the printer (`device`); `LIST_PLUGINS` adds these notes on printers other than the AD5X (`docs/plugin-api.md`).
- **Plugin tools know which printers** (`docs/plugin-first.md`): `tools/new_plugin.sh` makes `plugin.json` with `"devices": ["flashforge,ad5x"]`; `tools/check_plugin.py` checks `devices`, `hardware` and `parts` against the printers and feature names Kiln OS knows, and warns when they come with a `requires_os` below 1.22 (the printer would ignore them) or when a 1.22 plugin names neither printers nor hardware.
- Creator 5 (experimental): `device.toml` says only what its config has: the chamber light is found at start with the Pro's enclosure (`light.chamber`, from `probe-features`), the buzzer is off until a config drives it, and `filament.lanes` is not listed until something publishes lane data (`docs/creator5/device.md`).
- `GET /machine/kiln_os/info`'s `device` adds `compatible` and `pending` (the features found at start not answered yet) (`docs/api.md`, API 1.22).
- Kiln's shipped plugins say which printers they are for (plugin API 1.22): zmod-compat, nopoop, bambufy-compat, recommend and nozzle-guard the AD5X (zmod-compat until it is split into parts for other printers) (nozzle-guard needs the bed weighing board, `probe.load_cell`). On the AD5X they run as before.
- **v1.3 has its own plugin list** (`docs/plugins.md` "Plugin list updates"): the image's catalog is for OS line 1.3 (`1.3.json`; v1.2.x keeps `1.2.json`), and each of its 17 plugins says which printers it is for and what it needs (power-relay a relay, timelapse a camera, Happy Hare and AFC the IFS, ...). Every one fits the AD5X, so the AD5X's plugin list looks as before.
- **The plugin list on the touch screen sorts plugins for this printer** (plugin API 1.22, Settings > Plugins): plugins that need hardware the printer could get are greyed under NEEDS EXTRA HARDWARE with what is missing; plugins for other printers, or for hardware it can't get, are hidden behind a "Show plugins for other printers" switch and greyed with the reason when shown, naming the printers a plugin is made for ("made for the AD5X or the Creator 5"). Rows say "Legacy plugin" for a plugin on the old rules that nothing declares, "Not declared for this printer" once its owner confirmed it, what it works better with, the parts this printer doesn't get, and what is still being detected. Turning on a plugin not declared for this printer shows the warning first and goes on with `FORCE=1` (and `ROOT=1` when it has root scripts). On a printer that has the plugin manager only as `printer.kiln_plugins` the Plugins row shows too. English and Russian. On the AD5X the list looks as before.
- Plugins on printers other than the AD5X (plugin API 1.22): the plugin list written before Klipper starts (S61klipper, and Klipper's first config read) follows the device files `[ad5x_plugins]` or `[kiln_plugins]` names, so a plugin's parts load at the first start and no "Plugins changed after Klipper read" warning appears; `ENABLE_PLUGIN FORCE=1` puts the confirmed plugin in `plugins-active.cfg` and Moonraker's list at once (`RESTART=0` too); `INSTALL_PLUGIN`'s refusal names the printers a catalog plugin is for ("made for the AD5X").
- **kiln-host (test feature, on by default on the AD5X) follows plugin API 1.22**: with kiln-host running, which printers a plugin is for, its parts, the `FORCE=1` confirmations and the plugin list written before each config read work the same as on Python klippy, and a hand edit of `plugins.cfg` needs only one `RESTART`. kiln-host and kiln-agent from kiln-host 485c8611 (bleeding-edge 9356cafe).
- Plugins on an AD5X whose `/etc/kiln/device.json` is missing or broken (plugin API 1.22): the plugin manager uses the AD5X's own features and parameters there, so plugin parts that need the IFS or four lanes still load and plugins are sorted as with the file.
- Plugins that need a parameter of a feature (plugin API 1.22, `hardware` `params`, such as `tool.multi.count`) on a printer that has the feature but doesn't give that parameter: the plugin is refused as not for this printer's hardware ("needs tool.multi.count >= 4; this printer has none") and doesn't wait for the parameter to be detected; an owner can't add a parameter. On the AD5X plugins run as before.
- `GET /machine/kiln_os/info`'s `device` adds `feature_params`: each feature's parameters from `device.json` (`{"filament.lanes": {"count": 4}}`), null without the file (`docs/api.md`, API 1.22).
- kiln-host (test feature, on by default on the AD5X) follows plugin API 1.22 without `device.json` and for missing parameters: with kiln-host running, an AD5X without a working `/etc/kiln/device.json` uses its own features and parameters for plugin parts and sorting, and a plugin that needs a parameter the printer doesn't give is refused with the same message, as on Python klippy. kiln-host and kiln-agent from kiln-host 1c9d33cb (bleeding-edge d30457fd).

## v1.3.0-rc2 (2026-12-10)

- **The Rust Klipper host is now on by default on the AD5X**; switch it off in Settings > System > Rust Klipper host (test), shown with Settings > Advanced settings on, or with `KILN_HOST_OFF`; Python Klipper stays the fallback. An AD5X whose owner never touched the switch runs kiln-host after this update; one switched off stays off, through updates too. Python Klipper still takes over whenever kiln-host can't run the printer's setup (a plugin it can't run, for example). Other printers keep Python Klipper until kiln-host is tested on them (`docs/kiln-host.md`, `docs/devices.md`).
- **kiln-host on the touch screen**: Settings > System > Rust Klipper host (test), shown with Settings > Advanced settings on and only where the image has kiln-host. The line under the switch says which host runs, and why Python Klipper runs when the switch is on. Changing it asks first, because Klipper restarts; it is greyed while a print runs or is paused. English and Russian.
- **Which Klipper host printed it** (kiln-host, the Rust Klipper host, is a test feature, `docs/kiln-host.md`): the new console macro `KILN_HOST` says whether the kiln-host switch is on, which host Klipper runs on, and why Python klippy runs when the switch is on; it changes nothing. Each print's history entry now also records the host it started on (`kiln-host` or `klippy`, Moonraker's history field `klipper_host`), so a problem print can be matched to the host afterwards. Only the host's name is recorded.
- For plugin and app authors: plugin and Kiln API 1.21 (`docs/plugin-api.md`): the macro `KILN_HOST` and the history field `klipper_host` (`docs/api.md`); `GET /machine/kiln_os/kiln_host` adds `default_host` and `is_default`, and `/etc/kiln/device.json` adds `klipper_host` (the printer's default Klipper host).

## v1.3.0-rc1 (2026-12-10)

- **Patches by printer** (for people building Kiln OS): every patch series is now split into `shared/` (every printer), `ad5x/` and `creator5/` folders (`buildroot/patches/README.md`); U-Boot's patches stay as they were for now. The AD5X docs moved to `docs/ad5x/`, with a short page at each old path that links to the new one. The AD5X build is unchanged.
- **One tree, more than one printer** (`docs/devices.md`): each printer's `buildroot/board/<device>/device.toml` now says what it is (name, status, maintainers, and features with dotted names such as `filament.ifs`, `probe.load_cell` or `tool.multi`); the build turns it into `/etc/kiln/device.json` and os-release's codename, and Moonraker's `/machine/kiln_os/info` reports the printer and its features in a new `device` field. Build parts every printer uses moved to `buildroot/board/common/`. The AD5X's answers are unchanged.
- **Updates only install on the printer they are for**: update packages now name their printer (`sw-description`'s `ad5x` section and `kiln_device`, `device.txt` in the zip), and Kiln OS and the recovery OS refuse another printer's package before anything is written ("this update is for creator5, this printer is ad5x"; Moonraker's reason `wrong_device`). Packages from before still install on the AD5X, and older recovery OSes install the new ones.
- For plugin and app authors: plugin and Kiln API 1.20 (`docs/plugin-api.md`): the `device` object in `/machine/kiln_os/info`, the update refusal reason `wrong_device`, and `printer.kiln_setup`, `printer.kiln_resume`, `printer.kiln_plugins` and `printer.kiln_sound`, Kiln's names for the `ad5x_*` objects of the same meaning (the AD5X keeps both names; `docs/devices.md`).
- **Screen languages**: Korean and Turkish screen translations are removed. English and Russian are the languages I maintain.
- **Built-in plugin list**: the plugin list built into the image is the newer signed list, the same one printers already download.

## v1.2.2 (2026-12-10)

The v1.2.2 fixes, tested as v1.2.2-rc1 to rc4. Coming from v1.2.1, the main
changes:

- **Auto-refill works like zMod** (issue #117): the backup spool takes over
  when the end of the old filament reaches the toolhead, and a colour change
  right after a spool runs out pushes the old filament out at the purge box
  instead of stopping the print.
- **No more layer shifts after a colour change or an auto-refill:** the moves
  at the purge box accelerate more gently.
- **A paused print parks over the purge box** instead of oozing onto the part,
  and resume primes and brushes the nozzle before going back to the print.
- **Jogs and console moves stay in a safe area**, so a jog can't drive the
  head into the frame or the bed into the nozzle.
- **Print start:** the prime line keeps clear of the objects and the brim
  (`BRIM=`), a fourth Z mode `none`, and the bed-edge scrub as its own steps
  for your own print starts.
- **Nozzle brush and wipes:** the brush no longer slows down, more brushing
  and wiping per filament, and a cancel no longer hits the waste chute lever.
- **Nozzle-hit guard 1.1.0:** a limit for one print, and it is armed again
  after a resume or a power-loss resume.
- **`KILN_POWER_OFF_WHEN_COOL`:** switches the printer off after a print once
  the nozzle has cooled.
- **USB memory fix** in both kernels (PR #119, thanks Jolting).
- **Smaller fixes:** the bed lowers slowly at the end of a print,
  `UNLOAD_FILAMENT` finds an unknown slot, `CLEAR_NOZZLE` never raises the
  bed, and plugin updates show an Update button in Fluidd.
- **For plugin authors:** plugin API 1.19, see `docs/plugin-api.md`.

The test builds' own sections below have every change in detail.

## v1.2.2-rc4 (2026-12-09)

- **Z before print: none** (`KILN_Z_MODE MODE=none`, asked on Discord).
  A fourth mode that skips every Z test before a print: no mesh of the
  print area, no probe of the bed centre. The print uses your saved full
  bed mesh and Z offset, and the console says so. Nothing checks the bed
  then, so run a full `BED_MESH_CALIBRATE` now and then, and after you
  change or move the plate. With no full mesh saved, the print stops at
  the start, before anything heats or moves, and says what to do. The
  nozzle is still brushed at the purge box. A file's `PRINT_START
  LEVEL=1` still meshes for that print, and `LEVEL=0` does the stock
  centre check. zMod's `SAVE_ZMOD_DATA MESH_TEST=0` now sets this mode
  (before: stock). (zmod-compat 1.5.2.)
- **Prime line keeps clear of the brim** (Discord report). The line
  before the print is now drawn 10 mm from the objects (was 5 mm), and a
  wide brim could still reach it. When the slicer's start line passes the
  brim width, `PRINT_START ... BRIM=<mm>`, the line also keeps that much
  further away. A value that is not a number is ignored with a console
  line and the print starts as usual. `docs/print-start.md` has the
  OrcaSlicer line. A different distance:
  `[gcode_macro _PRIME_LINE]` `variable_gap:` in `local.cfg`. zMod's
  `START_PRINT` passes `BRIM=` on too (zmod-compat 1.5.2).

## v1.2.2-rc3 (2026-12-08)

- **No more layer shifts after a colour change or an auto-refill**
  (Discord reports, issue #117 thread). Since v1.2.2-rc1 the nozzle brush
  and the wipes at the purge box ran at the printer's full acceleration,
  right next to the back of the frame, and a pause or an auto-refill now
  makes many of those moves in a row. The motors could skip a step there,
  and the print carried on shifted. The moves at the purge box (the brush,
  the wipes, a colour change's purge, the pause park's way there and back,
  zMod's `_GOTO_TRASH` and `_SBROS_TRASH`) now accelerate at 5000 mm/s² at
  most; a brush pass takes about a third of a second longer. The rest of
  the print keeps its own acceleration. After an auto-refill the nozzle is
  brushed once, not twice: the resume no longer brushes again when the
  swap just did. On the way
  back into the box after such a swap, the head no longer moves sideways
  through the box. A purge box offset that would put the box less than
  1 mm from the end of the Y travel is held back to 1 mm (the console says
  so). To change the limit, in local.cfg: `[gcode_macro _KILN_BOX_MOTION]`
  with `variable_accel: 3000`. (zmod-compat 1.5.1.)
- **USB memory fix** (PR #119, thanks Jolting). When a USB device sent
  back less data than asked for, the USB controller could write a few
  bytes past the end of the kernel's buffer, into the memory behind it.
  Everything on USB goes through it: the Wi-Fi adapter, the camera and USB
  sticks. Fixed in both kernels (6.6 and the 7.3 test kernel).
- **Switch the printer off once a print is done and the nozzle has
  cooled.** Put `KILN_POWER_OFF_WHEN_COOL` in your slicer's end G-code
  after `PRINT_END` (or type it during a print): when the print has
  completed and the nozzle is below 50 °C, the printer shuts down. It
  never does while the print is paused, and cancelling the print or
  starting a new one forgets it; `KILN_POWER_OFF_WHEN_COOL CANCEL=1` keeps the printer on.
  `TEMP=` sets another temperature (50-100 °C) and `TIMEOUT=` how long it
  waits for the nozzle (one hour by default) before giving up. Without the
  power-relay plugin this only shuts Kiln OS down: the power supply stays
  on until you switch it off.
- **The bed-edge scrub as its own step** (for print starts of your own,
  such as the Kiln Sequences plugin's). `KILN_EDGE_PROBE` probes the
  bed's front edge and `KILN_EDGE_SCRUB` then wipes the nozzle along it
  and lets it cool to 140 °C, as the stock print start does. The scrub
  stops the start with a message if the edge wasn't probed first in the
  same print, and pauses the nozzle-hit guard while it rubs the bed. The
  factory print start does the same moves as before.
- **More wiping after a colour change, per filament** (Discord idea #12).
  The wipe on the purge box edge after each colour change can be longer
  for oozy filaments, for example four strokes for PETG instead of two,
  and can end with the nozzle brush: in local.cfg,
  `[gcode_macro _KILN_IFS_SWAP_WIPE]` with
  `variable_material_swap_wipes: {'PETG': 4}` and
  `variable_material_swap_brush: {'PETG': 1}`. Nothing changes unless you
  set them.
- **Nozzle-hit guard: a limit for one print.** `NOZZLE_GUARD
  PRINT_THRESHOLD=800` during a print (for example in the slicer's start
  G-code after `PRINT_START`) uses 800 g for that print only; it isn't
  saved, and the next print uses your saved limit again. `NOZZLE_GUARD`
  shows both. (nozzle-guard plugin 1.1.0.)
- **Nozzle-hit guard: armed when it should be.** Turned on during a pause
  (for example by zMod's `ZCONTROL_ON`), it now starts watching when you
  resume; before, it stayed off for the rest of the print without a word.
  It is also on again after resuming a print interrupted by a power cut.
  `NOZZLE_GUARD ARM=1` with no print running now says "not armed: no
  print running". The largest push `NOZZLE_GUARD` reports is now always
  the current print's: it starts at 0 when a print starts, and is no
  longer cleared by a bed-edge scrub. (nozzle-guard plugin 1.1.0.)
- **Auto-refill now switches spools when the old one is really used up**
  (Discord report #13, issue #117). With a backup spool in another slot, the swap
  started as soon as the IFS saw the slot go empty. By then the end of the
  old filament was already past the IFS drive, so it couldn't be pulled
  back: the swap stopped with "filament still in the toolhead" and the
  print stayed paused, with a long piece of filament left in the tube.
  Now the printer keeps printing that last piece (the console says which
  slot takes over), and when its end passes the toolhead sensor the print
  pauses, the backup slot loads into the empty toolhead, and the print
  resumes, the way zMod does it. Nothing has to be pulled out by hand.
  Without a backup spool the print pauses at the toolhead sensor, as
  before.
- **A colour change right after a spool ran out no longer stops the
  print** (Discord report #13, issue #117). When a slot ran empty at the
  IFS and the print changed to another colour before the end of that
  filament reached the toolhead, the change tried to pull the old
  filament back, which the IFS no longer holds, and failed with "filament
  still in the toolhead". Now the rest of the old filament is pushed out
  at the purge box, with the usual wipes, until the toolhead sensor is
  clear, and then the new colour loads. This works with or without
  auto-refill; with it, that colour's tools also move to the backup
  slot. If more comes out than the tube can hold, the change stops with a
  message saying so.
- **A paused print no longer oozes onto the part** (Discord report #9).
  Pause now pulls the filament back a little, lowers the bed 5 mm and
  parks the head over the purge box, so whatever drips falls into the
  box. Resume heats the nozzle back up if it cooled, pushes a little
  filament out at the box, brushes the nozzle (as many passes as the
  brush is set to for that filament, e.g. two for PETG with
  `variable_material_passes: {'PETG': 2}` on `_NOZZLE_BRUSH`), then goes
  back over the print with the bed still lowered and only then lowers it
  onto the print. This is the same for a pause from the screen, Fluidd
  or Mainsail, a filament runout, the IFS auto-refill, the nozzle-hit
  guard, a pause at a layer and zMod's `M600`. The nozzle stays at print
  temperature by default; to let it cool while you're away, set a
  standby temperature and wait in local.cfg:
  `[gcode_macro _KILN_PAUSE_PARK]` with `variable_standby_temp: 180` and
  `variable_standby_wait: 5` (minutes). `variable_retract`,
  `variable_lift`, `variable_prime` and `variable_wipe: False` change the
  rest, and `variable_enable: False` brings back the old pause that
  stays over the print. Without homing (a pause before the print has
  homed) the head stays where it is, as before. (zmod-compat 1.5.0.)
- For plugin and macro authors: plugin API 1.19 (the macros above,
  `_KILN_START_DONE STEP=probe`, `printer.ad5x_nozzle_guard`
  `print_threshold`, `IFS_RUNOUT`, `printer.ifs` `refill_pending`, the
  pause park's settings on `_KILN_PAUSE_PARK`; `PAUSE` now moves the
  head, see docs/plugin-api.md "Changes").
- **kiln-host (test feature): all of the above.** With kiln-host switched
  on, auto-refill, the colour change after a spool ran out, the nozzle-hit
  guard changes, the new macros and plugin API 1.19 work the same as on
  Python klippy. kiln-host and kiln-agent from kiln-host fd9aa2ba
  (bleeding-edge 80dccce9).

## v1.2.2-rc1 (2026-12-07)

- **The nozzle brush no longer gets slow after some prints** (Discord
  report). A print cancelled on its first layer, or a speed set on the
  screen, left Klipper's speed and acceleration low until a restart. The
  print start, the end and a cancel now put speed and flow back to 100%
  and the acceleration back to the printer's own (`_KILN_MOTION_RESET`);
  the brush and the box wipe always run at full speed. A speed, flow or
  `SET_VELOCITY_LIMIT` placed before `PRINT_START` in a slicer's start
  G-code no longer lasts into the print: put it after `PRINT_START`.
- **More brushing for oozy filaments** (Discord idea). `_NOZZLE_BRUSH` can
  brush several times, for all filaments or per filament type (for
  example `variable_material_passes: {'PETG': 2}` in local.cfg), and
  `PASSES=` sets it for one call. One pass, as before, by default.
- **A cancel at the purge box no longer hits the waste chute lever**
  (Discord report #7). Cancelling during the print start, with the head in
  the purge box, sent it diagonally to the park spot, sideways through the
  box and into the lever. It now leaves the box straight along Y first, as
  `KILN_PARK` does.
- **The bed lowers at 20 mm/s at the end of a print** (Discord idea #8),
  the speed Z homing uses, instead of 10 mm/s.
- **Jogs and console moves stay in a safe area** (Discord report #6).
  Moving the head by hand (the touch screen's jog pad, Fluidd, Mainsail, a
  `G1` typed in the console) could run it into the frame or drive the bed
  into the nozzle, because the jog used the printer's full range. Such
  moves now stay within X 0-220 and Y 0-220, and the bed can't be raised
  past just below where the probe last touched it. The screen's jog stops
  at the edge; a move past it gets "Move out of range (safe area ...)".
  Moves the printer makes itself (print files, the cutter, the purge box,
  homing, probing, the setup wizard) are unchanged. `SAFE_AREA` shows the
  area, and `SAFE_AREA ENABLE=0` turns it off until the next restart. For
  plugin and macro authors: Klipper's `toolhead.axis_minimum/maximum` now
  report this area (plugin API 1.18).
- **kiln-host (test feature): the same safe area.** With kiln-host
  switched on, jogs and console moves stay in the same safe area, with the
  same messages and `SAFE_AREA` command, and plugin API 1.18. kiln-host
  also gives v1.2.1's warning when `[save_variables]` points at another
  file. kiln-host and kiln-agent from kiln-host 2a0d53e4 (bleeding-edge
  e9eb7b70).
- **Plugin updates now show an Update button in Fluidd.** Fluidd listed
  each catalog plugin but never offered Update, because it looks at commits
  behind rather than the "has update" flag. An update now shows as one
  commit behind ("Plugin list <serial>: <plugin> <commit>"), and Update runs
  `UPDATE_PLUGIN` as before. Mainsail 2.19 doesn't list Kiln's update
  entries, so update plugins from the touch screen or Fluidd there. Two more
  fixes: a plugin list check that starts while another one runs now waits
  for its result instead of showing "Busy: check catalog", and a
  just-published list that GitHub serves with its old signature for a few
  minutes is fetched once more 10 s later instead of being refused.
- **`UNLOAD_FILAMENT` finds an unknown slot instead of retracting into the
  tube** (Discord report). When Kiln has no slot recorded but the toolhead
  sensor sees filament, it cuts, finds the slot and unloads it
  (`IFS_FIND_HEAD_SLOT HOME=1`). Before, it retracted 50 mm and left the
  strand in the tube above the sensor. `UNLOAD_FILAMENT SLOT=n` names the
  slot, also during a pause. During a print or a pause with the slot
  unknown it stops with a message asking for `SLOT=`. The 50 mm retract
  stays for printers without Kiln's IFS and for an empty toolhead sensor.
- **`CLEAR_NOZZLE` never raises the bed** (Discord report). It lifts to
  Z 5 only when the nozzle is closer to the bed than that, before moving to
  the purge box. After homing, or with the bed already lower, Z doesn't
  move. Before, it always went to Z 5, bringing the bed up from the bottom.

## v1.2.1 (2026-12-06)

- **Fluidd 1.38.1** (from 1.38.0): Fluidd's sandboxed code now runs in
  an isolated frame (a security fix), Klipper can be restarted from Fluidd
  when it isn't ready, and the G-code preview can colour by temperature.
- **Moonraker v0.11.0-11** (from v0.11.0-4): Spoolman tracks the filament
  position correctly, PrusaSlicer files show the right object height and
  filament weights, and file metadata values are checked before use.
  Kiln's 13 Moonraker patches apply unchanged.

- **A print ending near the top of the Z travel could leave the heaters
  on.** With a positive Z offset (or a bed mesh that is higher there), a
  print that ended at Z 210 or higher asked the end park for a move past
  the bottom switch. Klipper refused it ("Move out of range") and
  `PRINT_END` stopped before it switched the nozzle and bed heaters off. The park now counts the Z offset and the bed mesh, never
  moves the bed up, and `PRINT_END` switches the heaters and the part fan
  off before it parks. A cancel was not affected.
- **zMod's `END_PRINT` with the IFS unload could leave the nozzle hot**
  (zmod-compat 1.4.1). With `unload_filament: 1` the lane is unloaded
  before `PRINT_END`, and an unload that failed stopped `END_PRINT` there,
  so `PRINT_END` never switched the heaters off. In a print file Klipper's
  error handler still turned the heaters off, but not the part fan, and
  `END_PRINT` sent from the console or a macro left the nozzle and bed
  hot. The bed now goes off before the unload (only the nozzle needs heat
  for it), and a failed unload switches the heaters and the part fan off
  with the console line "END_PRINT: the IFS unload failed, PRINT_END did
  not run". The head stays where the unload stopped.
- **A warning when Kiln's saved settings are read from another file**
  (Discord report). Kiln keeps its saved values (Z offset, the bed centre
  the auto and stock Z checks compare with, Z mode, IFS state and more) in
  `variables.cfg`. A config that points `[save_variables]` at another file,
  such as Happy Hare's `mmu_vars.cfg`, moves all of them there, and Kiln
  then seems to forget them: auto said there was no full bed mesh although
  there was one. Klipper start now warns about it (Fluidd's and Mainsail's
  Klipper warnings and the console), names the file and the config that set
  it, and says what to do: run a full `BED_MESH_CALIBRATE` once and check
  the Z offset and `KILN_Z_MODE`, or point `[save_variables]` back to
  `variables.cfg`. Klipper still starts.
- **Clearer message when no bed centre is saved** (Discord report). When
  the default bed mesh exists but no bed centre was saved with it, `auto`
  now says exactly that ("no bed centre is saved with the default bed mesh,
  meshing the print area instead. A full BED_MESH_CALIBRATE (the whole bed)
  saves one") instead of "no full bed mesh yet". Without a default mesh it
  says no full bed mesh is saved yet. `stock`'s error says the same.
- **Every print start says which Z offset it uses** (Discord report). After
  the "Z before print:" line, one console line gives the offset: "Z offset
  for this print: 0.120 mm (saved 0.100 + centre +0.020)", or "(saved
  0.100)" when no centre drift is added. In every Z mode and in the factory
  print start.

## v1.2.0 (2026-12-05)

The v1.2 line, tested as v1.2.0-rc1 to rc9. Coming from v1.1.x, the main
changes:

- **Plugin updates without a Kiln OS update.** The plugin list is signed and
  fetched from GitHub: Check for updates on the touch screen, Fluidd or
  Mainsail shows new plugin versions and installs them in seconds. Kiln's own
  plugins follow tested versions too.
- **New plugins in the catalog:** Sequences (edit your print start as
  blocks), Kiln Fire (slice and print from your phone, 3MF too), Kiln Edge
  (filament tuning), Power relay (a mains relay on J19), Aux part fan, and the
  community plugin Obico.
- **One setting for Z before each print** (`KILN_Z_MODE`: mesh, auto or
  stock), a faster print start, and during a print only baby-steps are saved
  as your Z offset.
- **zMod-profile prints can keep your own slot order** (zmod-compat 1.4.0).
- **Touch screen:** HelixScreen 1.2.0-alpha.5, Kiln OS updates from the
  screen, and the screen's Z offset calibration and Z arrows fixed.
- **Power:** a power-off from the screen, Fluidd or Mainsail goes ahead, and a
  power relay stays on through a Kiln OS update.
- **Less CPU at idle**, and faster file reading in Moonraker.
- **Test feature, off by default: kiln-host**, Klipper's host rewritten in
  Rust (`KILN_HOST_ON`, `KILN_HOST_OFF`). Python Klipper stays the default.
- **For plugin authors:** plugin API 1.13 to 1.17 (own print start, early
  root hooks, pins held in the recovery OS, plugin list updates), see
  `docs/plugin-api.md`.

The test builds' own sections below have every change in detail.

## v1.2.0-rc9 (2026-12-05)

- **Plugin updates no longer wait for a Kiln OS update.** The printer
  fetches the newest plugin list for your Kiln OS version from GitHub,
  signed by Kiln OS, and only uses it when the signature checks out: with
  **Check for updates** in Settings > Plugins, with refresh in Fluidd or
  Mainsail, or at Moonraker's daily update check (or run
  `UPDATE_PLUGIN_CATALOG`). A plugin with a newer tested version then
  shows **Update available** in Settings > Plugins, gets a notice in the
  bell (once per version, never during a print), and is listed with an
  Update button in Fluidd's and Mainsail's update list and on the touch
  screen's Firmware Update page. Nothing updates by itself. The list's
  date is shown under PLUGIN LIST.

- **kiln-host connects to a USB board with no `baud:` line** (issue #109).
  Klipper uses 250000 when an `[mcu]` section gives no baud, and kiln-host
  only knew the rates with a fixed termios code, so a board like an EBB42
  on USB made kiln-host give way to Python klippy. kiln-host now sets any
  rate the way Python klippy's serial library does (Linux's custom-rate
  call). kiln-host and kiln-agent from kiln-host e29379b3 (bleeding-edge
  44ab9cfe), which also carries plugin list updates (plugin API 1.17) and
  the power-off marker for the power relay.

- **A power relay stays on through a Kiln OS update** (issue #98). The
  printer resets its pins when it restarts into the recovery system for
  an update, so a relay that cuts power unless a J19 pin is held (the
  power-relay plugin) could switch the printer off in the middle of the
  update. The recovery system now sets the pins a plugin lists in
  `/data/ad5x/recovery-pins` right after it starts. Plugin API 1.17. The
  update to rc9 itself still runs in the old recovery system (it is
  updated after the first start on rc9): keep the relay on another way
  for that one update.

- **Kiln's own plugins follow tested versions too.** Like community
  plugins, they are now pinned to a version that was tested with your
  Kiln OS, instead of following the newest code. A Kiln plugin you
  installed before switches over at its next Update. Plugin API 1.17.

- **Kiln Fire opens 3MF files**, including multicolour MakerWorld,
  Bambu Studio, OrcaSlicer and PrusaSlicer projects. It shows the file's
  plates, matches each file colour to the IFS slot with the nearest colour
  (tap to change), and the preview shows the slot colours. Only the model
  and its colours come from the file; Kiln Fire's own profile and each
  slot's temperatures are used. Colours painted on with a brush print in
  one colour for now. Plugin update (Kiln Fire 0.6.0); installed copies
  update from Fluidd or Mainsail.

- **New plugin in the catalog: Power relay** (issue #98). For a mains
  relay such as the BTT Relay V1.2 wired to a free pin on header J19: it
  drives the relay's input a few seconds into every start, so the relay
  no longer cuts power during a reboot, and lets it cut mains after a
  power-off from the touch screen, Fluidd or Mainsail. The pin (PB0 to
  PB3) and the level are in its settings. Switch it on in HelixScreen
  Settings > Plugins or with `INSTALL_PLUGIN NAME=power-relay` (it asks
  for root, to drive the pin).

- **A power-off from the touch screen, Fluidd or Mainsail goes ahead even
  if the power-off marker can't be written.** If something root had left
  at `/run/ad5x-poweroff` couldn't be written over (a folder), the update
  agent stopped instead of powering off, and later requests got no
  answer until a restart.

## v1.2.0-rc8 (2026-12-04)

- **zMod-profile prints can keep your own slot order** (zmod-compat
  plugin). A file sliced with a zMod profile always mapped its colours to
  the loaded IFS slots by material and colour, so a Fixed tool map or the
  slots you picked on the screen or with `IFS_MAP_TOOL` were not used. Type
  `SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=0` in the console (zMod's own setting
  for this) and such prints keep the map the printer has; the console says
  "tool map kept" at the start. It is off by default, so nothing changes
  unless you set it, and it stays set after a restart.
  `SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=1` turns the matching back on.

- **Plugins can run a root script a few seconds after the start**
  (issue #98, plugin API 1.16). A plugin that runs code as root may now
  also leave boot scripts in `/data/ad5x/plugins-root/init.d-early`. They
  run right after the data partition is mounted, about 4 seconds after the
  kernel starts on Kiln's boot loader, instead of half a minute after the
  screen. That is for things that can't wait, such as the GPIO a power
  relay watches: on a reboot the pin is reset, and a relay that cuts power
  10 seconds later now gets it back in time. They run in the background,
  5 seconds each, with the same checks as the other boot scripts, and not
  after a start-up that didn't finish, so a bad one can't stop the printer
  from falling back. `/data/ad5x/plugins-root/.off` switches them off too.
  For plugin authors: `docs/plugin-root-hooks.md`, "Early boot scripts".
  Also new for them: `/run/ad5x-poweroff` is there while the printer
  powers off from the touch screen, Fluidd or Mainsail, and not on a
  reboot, so a plugin's shutdown script can tell the two apart.

- **New plugin in the catalog: Kiln Edge (filament tuning).** A page in
  Mainsail's menu walks you through short test prints for the filament in
  one IFS slot: first layer (Z offset), pressure advance, flow,
  temperature, retraction and max volumetric speed, as a quick Express run
  or a Full one, with pictures of what to look for. You tap the best
  result and it is saved for that filament and nozzle; the pressure
  advance is then set whenever that filament loads, and HelixScreen and
  Kiln Fire get the values too. Switch it on in HelixScreen Settings >
  Plugins or with `INSTALL_PLUGIN NAME=edge` (it asks for root, to take its
  menu entry out again when switched off).

- **Kiln Fire 0.5.0** (plugin, catalog): Kiln Edge's "Slice a test model
  in Kiln Fire" link opens Kiln Fire with a small test model, the slot
  picked and the values Kiln Edge saved for that filament.

- **kiln-host runs again with the nozzle guard plugin on** (test feature).
  In v1.2.0-rc7 a comment added to the nozzle guard's Klipper module made
  it differ from the version kiln-host's own copy was made from, so a
  printer with kiln-host switched on ran Python klippy instead (it printed
  as usual and said why in the warnings). The comment is gone, and the
  builder now checks that these files match kiln-host before a release.

- **The touch screen's Settings > Updates row is gone.** It was
  HelixScreen's own updater, which Kiln OS switches off, so it only opened
  a page saying "Managed by your firmware". The screen is updated with
  Kiln OS.

- **Update Kiln OS from the touch screen:** Settings > System > Firmware
  Update lists Kiln OS (and Fluidd, Mainsail and plugins with updates)
  with an Update button, now without turning on Advanced settings. For
  Kiln OS it offers only a newer version than the one installed, says
  the printer restarts into its recovery system to install it (3 to 6
  minutes), and no longer shows a note about Flashforge firmware.

## v1.2.0-rc7 (2026-12-04)

- **NFC filament tags plugin updated to v0.8.0** (LaneTag for Klipper by
  DIEHARDave, catalog pin moved from v0.6.0). New in the plugin:
  `NFC_WRITE` writes a Spoolman spool or a filament to a tag, and
  `NFC_SCREEN` lets the printer's screen take over the slot prompt.

- **An update file with a space in its name is installed as one file.**
  The recovery OS's start-up update (a `.swu` or `.zip` in the printer's
  update folder) split the folder's list at spaces, so such a name was
  taken as two files and neither was found. It now splits only at line
  breaks.

- **Homing backs Y off its switch again** (issue #114, thanks
  alexshev86). When the Y endstop was already pressed at `G28`, homing was
  meant to move Y 20 mm away first so the switch can let go. Since v1.1.1
  it looked for the endstop under the wrong name (`y`; Klipper calls it
  `stepper_y`), so the move never ran, also on a resumed print. It runs
  again now.

- **kiln-host (test feature): the same Y back-off fix** (issue #114), so
  homing with the Y switch already pressed backs off first on kiln-host
  too. kiln-host also reports plugin API 1.15 when it can't read the
  paired klippy's version (before: 1.14).

## v1.2.0-rc6 (2026-12-03)

- **Aux part fan plugin, and a fan on the aux header no longer spins
  slowly by itself.** The AD5X mainboard has the 4-pin PLA_FAN header the
  AD5M Pro uses for its side (aux part cooling) fan. Nothing drove its pin,
  so a fan plugged in there crept round slowly all the time. The
  mainboard's firmware now holds it off from power-on (the mainboard and
  toolhead boards are updated once at the first start after this update;
  the screen shows the board update). The new community plugin **aux-fan**
  (`INSTALL_PLUGIN NAME=aux-fan ENABLE=1`, or Settings > Plugins >
  Community) runs the AD5M Pro side fan on that header, no board
  modification needed: the slicer's auxiliary fan (`M106 P2`) drives it,
  `AUX_FAN SPEED=0-100` sets it by hand, and the touch screen shows it as
  the aux fan. It runs at 30% or more; below that it is off, as the fan
  won't start. Wiring and Klipper config by VoronKor (zMod discussion
  #197), zMod support by ghzserg, idea and testing from twitchingLeg,
  mount by Joel Whitington (Printables 1495326).

- **For plugin authors: plugin API 1.15**: `M106`/`M107` `P2` and `P101`
  drive `[fan_generic chamber_fan]` when a config defines it (ignored as
  before otherwise; `P102` always).

## v1.2.0-rc5 (2026-12-03)

- **`M190` no longer waits for the bed to cool down.** A slicer start
  G-code with `M190 S40` after the start macro (zMod's start G-code has
  one) waited until a bed still warm from an earlier print had cooled to
  within 1 °C, so the print stopped right after the purge line and sat
  there. `M190 S` now waits only while the bed heats up, as in Marlin and
  Flashforge's own firmware; `M190 R` still waits either way.

- **During a print only baby-steps are saved as your Z offset** (issue
  #111). Before, any `SET_GCODE_OFFSET Z=` was saved, also one in a
  slicer's start or end G-code (for example `SET_GCODE_OFFSET Z=0`), so
  it replaced the baby-steps you made during the print. Now an absolute
  `Z=` sent while a print runs or is paused is used for that print only,
  and the console says so: "Z offset Z=0.000 from the print applied for
  this print only, not saved (baby-steps are saved)". Baby-steps from the
  screen, Fluidd or Mainsail are still saved as you make them: each one
  moves your saved offset by the step, also after a slicer's `Z=`, and the
  screen's Z offset calibration and the setup wizard still save when the
  printer is idle. Every save now prints one console line, for example
  "Z offset saved: -0.085 mm". At the end of a print or a cancel, and
  when Klipper starts, the live offset goes back to the saved one, so an
  adjustment afterwards starts from your saved value. A print resumed after a power cut gets
  its Z offset back without saving it.

- **One setting for what happens to Z before each print** (issue #111).
  `KILN_Z_MODE MODE=mesh` (the default, as before: a fresh mesh of the
  print area), `MODE=auto` (new, like zMod's AutoZOffset: the bed centre
  is probed after the nozzle is brushed, and the difference from your
  saved bed mesh is added to your Z offset for that print; if it is more
  than 0.30 mm off, or there is no saved mesh yet, the print area is
  meshed instead) or `MODE=stock` (the stock centre check: the
  difference is shown, not applied). The choice is saved and kept across
  restarts and updates; `KILN_Z_MODE` alone shows it. Every print start
  now prints one console line saying what it did, for example
  "Z before print: auto, centre +0.042 mm applied". A file's
  `PRINT_START LEVEL=1` still meshes for that print, and `LEVEL=0` runs
  the centre probe. If you had set `mesh_every_print` or `apply_drift`
  in `local.cfg`, nothing changes until you pick a mode. Coming from
  zMod, `SAVE_ZMOD_DATA MESH_TEST=3` or `4` picks `auto`, `0` to `2`
  pick `stock` and `PRINT_LEVELING=1` picks `mesh` (zmod-compat), with
  a console line saying how it differs from zMod; any other value is
  refused and nothing is saved.

- **Fixed: an added temperature fan or controller fan could stop the
  printer with "Timer too close" after the printer's computer was briefly
  busy.** A `temperature_fan` (it times its speed from the temperature
  reading) or a `controller_fan` set up in `local.cfg` or by a plugin
  could have a speed change timed in the past right after such a pause,
  and the boards shut down. The change now goes out a moment late instead,
  as LED, pin and M106 fan changes have done since issue #40. The
  printer's own fans as Kiln sets them up were not affected. Thanks to
  ghzserg (zMod), who took Kiln's fix into Klipper and added the fan part
  (Klipper PR #7447).

- **Touch screen: HelixScreen 1.2.0-alpha.5** (from alpha.1), with every
  Kiln change carried over. What you may notice on the screen:
  - The screen's heater calibration (PID) no longer saves on its own: it
    ends on a page with Save to Config, Keep for Now and Discard. The Z
    offset paper test saves as before.
  - Settings > Hardware Health lists every part the printer reports with
    its state; parts you already had count as accepted, so the first start
    after the update shows no list of "new" items. A light is never
    announced as new hardware on Kiln OS.
  - Clock tiles on the home screen can show analog, flip or nixie faces,
    and a new Analog Clock screensaver (Settings > Display > Clock Face).
    Screen dim and screensaver also offer 20 minutes, 30 minutes and 1 hour.
  - Wi-Fi: when the connection drops, Network Settings clears the address
    at once instead of after the next check; names with accents show and
    join correctly; the network name stays out of error messages.
  - IFS: a spool whose tail has left the IFS port but still sits in the
    toolhead stays loaded, so the start check no longer blocks that print;
    an idle Cancel sends nothing to the IFS; slot edits go to Kiln OS with
    the spool's brand, name and Spoolman link (next entry).
  - The screen's own log takes less than half the memory it did.
  - HelixScreen's new Automatic Updates setting does not apply: on Kiln OS
    the screen is updated with the system, and Settings > Updates keeps
    saying "Managed by your firmware".
  The language list stays English and Russian.

- **Kiln OS is now the only program that writes the IFS slots for
  OrcaSlicer** (issue #101). The four slot records OrcaSlicer reads
  (Moonraker's `lane_data`) used to be shared: the touch screen and the
  NFC tags plugin wrote their own details into them, and Kiln OS put its
  part back afterwards, checking once a minute. Now the touch screen
  (HelixScreen 1.2.0-alpha.5) and the NFC tags plugin send a spool's
  details (spool, brand, name, filament profile id, bed temperature) to
  Kiln OS with `IFS_SET_MATERIAL`, and only Kiln OS writes the records,
  marked as its own (`"writer": "kiln"`). At the first start after the
  update it rewrites all four, which removes what other programs left
  there (the screen's own fields, the NFC plugin's tag UID). Nothing
  changes with AFC installed: AFC still writes its own records.

- **kiln-host (test feature): Kiln checks your config before it starts
  kiln-host** (issue #109). Until now only plugins' Python files were
  checked, so a printer whose config had something kiln-host can't run yet
  (a chamber heater with a combined sensor, a BME280 sensor, `[z_tilt]`,
  ...) started kiln-host, saw it stop, and fell back to Python klippy with
  a vague warning. Now Kiln reads the config Klipper will load
  (printer.cfg and its includes, local.cfg, every enabled plugin) and goes
  straight to Python klippy when something isn't supported yet. The
  warning is plainer and names the plugin, the section and its file and
  line, for example `kiln-host is switched on, but this printer runs on
  Python klippy: hot-chamber: [heater_generic chamber]
  (plugins/hot-chamber/plugin.cfg:4): a heater's sensor of type
  temperature_combined is not ported to kiln-host yet. Printing works as
  usual.` When kiln-host itself stops on the config, the warning shows its
  own line (which section, which file) and where the details are.
  `ENABLE_PLUGIN` also warns when a plugin's config would send the next
  start to Python klippy.

- **kiln-host (test feature): after an emergency stop during a print, the
  log says where the file was**, as Python klippy does (the "Virtual
  sdcard" and "Upcoming" lines), and the print stops on the line it was
  at. Before, kiln-host left those lines out and ran one more line of the
  file. They are what showed why prints stopped after the purge line
  (the `M190` fix above).

- **The NFC filament tags plugin moved to v0.6.0 under its new name,
  LaneTag for Klipper** (repo lanetag-klipper, formerly FF_NFC and
  lanetag-nfc; the plugin name stays `ff_nfc`).
  Printers that installed it under an old name keep updating: Update in
  Settings > Plugins (`UPDATE_PLUGIN NAME=ff_nfc`) moves the plugin to the
  new address and to v0.6.0 by itself.

- **Sequences 0.2.2: switching it off now takes "Sequences" out of
  Mainsail's menu.** Kiln OS stops Moonraker without running a plugin
  component's own clean-up when a plugin is switched off, so the entry
  stayed. Sequences now has one root script that only removes its menu
  entry, so it asks for root once: after updating, Kiln shows a warning
  until you switch Sequences off and on again with Turn On in Settings >
  Plugins (or `ENABLE_PLUGIN NAME=sequences ROOT=1`). Kiln Fire does the
  same from its first version.

- **New plugin in the catalog: Kiln Fire** (`webslicer`). Slice and print
  from your phone with no slicer installed: open
  `http://<printer>:8484/`, pick an STL and a filled IFS slot, choose the
  quality, and press Send and print. Slicing runs in the browser
  (Kiri:Moto); the settings follow the nozzle size set in Kiln OS, with the
  same values as the Kiln OrcaSlicer profiles. A Tune page and Save as
  default keep your changes on the printer for every device, and Kiln Fire
  Full has every Kiri:Moto setting and multicolour from the IFS. Built only
  on what any plugin can use (Moonraker's API, `IFS_MAP_TOOL`, a root script
  for its nginx port). Mainsail gets **Kiln Fire** in its menu; in Fluidd
  the **WEBSLICER** macro button prints the link. Install from Settings >
  Plugins or `INSTALL_PLUGIN NAME=webslicer ENABLE=1 ROOT=1`.

- **For plugin authors: plugin API 1.14** (`docs/plugin-api.md`):
  `KILN_Z_MODE` and its status and saved setting, `_CHECK_Z_APPLY MODE=`,
  the new Z offset save rules, Kiln OS as the only writer of `lane_data`,
  the catalog's `old_urls` for a moved plugin repository, and kiln-host's
  check of a plugin's config sections.

- **Known issue:** after going back to a release older than this one,
  spool edits on the touch screen (HelixScreen) are not saved until
  Moonraker's `lane_data` is cleared.

## v1.2.0-rc4 (2026-12-02)

- **Fixed: the screen's Z up arrow brought the nozzle closer** (issue #108).
  Since v1.1.0, Print Tune's Z offset buttons were named for the AD5X's
  bed, which is what moves in Z: the top one raised the bed, so its up
  arrow brought the nozzle closer to the bed. On the AD5X's screen only the
  arrows show there. The Z buttons follow the nozzle again, as in v1.0: up
  moves the nozzle away from the bed (less squish), down brings it closer.
  The same goes for the Z offset calibration (Raise nozzle / Lower nozzle)
  and for resuming after a power loss, and the Motion screen's Z buttons
  now move the print head, up being away from the bed. If you picked a
  choice in Settings > Printing > Motion > Z Buttons Move yourself, it
  stays; choose Bed there to have the buttons follow the bed.
- **Fixed: the screen's Z offset calibration measured from 2 mm above the
  bed.** The paper test (Settings > Z offset calibration) lowered to Z0.1
  from the zero Kiln uses after homing, about 2 mm above the bed, so it
  saved the whole gap (-1.7 mm on one printer) and the next print's prime
  line ran into the bed. It now clears the offset and loads the saved bed
  mesh before it lowers, so Z0.1 is 0.1 mm above the bed and what you save
  is a small correction. Without a saved bed mesh it stops and asks for
  one (run the bed mesh first). (PR #107 by jolting)
- **A Z offset beyond ±1 mm is refused.** `SET_GCODE_OFFSET` from the
  screen, Fluidd, Mainsail or the console no longer sets or saves a Z offset
  outside -1.0 to 1.0 mm; the probe and the mesh find the bed, so the
  offset is only a small correction. A print start with such an offset
  saved earlier stops with a message instead of printing: run the Z
  offset calibration again, or `SET_GCODE_OFFSET Z=0` and tune from there.
  The range can be changed in local.cfg (`variable_min_z` /
  `variable_max_z` under `[gcode_macro SET_GCODE_OFFSET]`). (PR #107 by
  jolting)
- **Fixed: `S68ad5x-update-agent restart` did nothing.** The root update
  agent's init script had no `restart`, so the command that
  docs/kiln-agent.md gives for switching kiln-agent on or off silently
  left the old agent running. It now stops and starts the agent. Until
  then: `S68ad5x-update-agent stop`, then `start` (or reboot).

## v1.2.0-rc3 (2026-12-02)

- **New community plugin in the catalog: Obico.** Remote monitoring and
  AI print failure detection from [Obico](https://www.obico.io), by
  Hunter Laux ([Kiln-Obico](https://github.com/KilnOS-Plugins/Kiln-Obico)).
  Install it under Settings > Plugins > Community, then link the printer
  with the code from the Obico app: `OBICO_LINK CODE=123456`. It runs
  without root and sends webcam snapshots (no live video).

- **For testers: the root update agent in Rust (kiln-agent), off by
  default.** The root helper that installs updates, restarts services and
  reboots for Moonraker can run as a Rust program instead of the shell
  script: `touch /data/ad5x/kiln-agent.enable` and restart the agent. It
  answers the same requests the same way, with stricter checks of what
  it is asked. Whenever it stops, the shell script takes over again.
  Without the file nothing changes (docs/kiln-agent.md).
- **Less CPU at idle: the touch screen no longer asks NetworkManager for
  the Wi-Fi status every 5 seconds.** It started `nmcli` four times every
  5 seconds, which kept NetworkManager and the system message bus busy
  (about 2.5% CPU together on an idle printer). It now watches the
  network link in the kernel and asks NetworkManager only when something
  changes, and at least once a minute. The Wi-Fi icon, signal and address
  on the screen show the same as before.
- **Fixed: a folder could make the printer reboot after every start.** A
  folder named `reboot` or `shutdown` in the update agent's request folder
  (which Moonraker and plugins can write) was never removed, so the printer
  rebooted or powered off about two minutes after each start. Only a
  normal file counts as a request now; anything else is refused and moved
  out of the way, also when the agent starts. Also: an empty or damaged
  pid file of an IFS firmware switch or a recovery OS write no longer
  blocks reboots and updates (nor makes an update, Boot into recovery,
  Return to Flashforge firmware or the plugins' boot scripts wait for a
  write that isn't running), the recovery OS write's lock is never
  briefly empty, and an update's checksum must be a whole sha256.
- **For testers: switch the Rust Klipper host on and off without SSH.**
  Run `KILN_HOST_ON` or `KILN_HOST_OFF` from Fluidd, Mainsail or the
  console: the macro says which host Klipper runs now, switches, and
  restarts Klipper. It is refused while a print is running or paused.
  Switching off keeps your `bin=` and `ready_timeout=` lines for the next
  time you switch on (docs/kiln-host.md).
- **Rust Klipper host: the Sequences plugin can edit again.** kiln-host
  reported plugin API 1.12 instead of 1.13, so Sequences opened
  read-only. It now reports the same version as Kiln's plugin manager.
- **Rust Klipper host: no more "heater's MCU is not connected" at
  startup.** The first temperature readings after the boards connected
  were dropped with that message (about 8 lines in `klippy.log`). They
  are now taken, as Python klippy does; heating itself was not affected.
- **Rust Klipper host: less CPU at idle.** kiln-host rebuilt the whole
  config and command list for Moonraker and the screen four times a second
  just to find nothing had changed. That work is now about ten times
  cheaper, and what Moonraker and the screen receive is byte for byte the
  same.
- **Rust Klipper host: more Klipper modules.** `temperature_host`,
  `temperature_combined`, `controller_fan`, `temperature_fan`,
  `bed_screws` and `bed_tilt` now run on kiln-host too; before, a config
  with one of them started Python klippy instead.
- **Moonraker's Rust file reader hands odd 3MF files to Python.** A sliced
  3MF whose plate list holds characters that XML forbids is now read by
  Moonraker's own Python code, which ignores that list, as before
  kiln-metadata; kiln-metadata read it anyway and could list fewer plates.
- **For developers: the image builds its Rust programs from source.**
  New packages `kiln-host`, `kiln-metadata` and `kiln-agent` build them
  from their public source (github.com/djvalic/kiln-host and
  kiln-metadata, pinned by commit and sha256) with a pinned Rust nightly
  and the crates vendored at download time, byte for byte the same
  binaries as the prebuilt package `kiln-rust-bin`, which stays as the
  fallback. `configs/ad5x_defconfig` now picks the source packages.

## v1.2.0-rc2 (2026-12-01)

- **Faster file reading in Moonraker.** Moonraker now uses
  `kiln-metadata`, a Rust copy of its own Python code, to read each G-code
  file's slicer, times and thumbnails, and to check and unpack sliced
  `.gcode.3mf` uploads. The results are the same, quicker and with less
  memory. Whenever it isn't sure, fails or takes too long, Moonraker's
  Python code does the job as before.
- **For testers: the Rust Klipper host is in the image.** `kiln-host` is
  installed in `/usr/bin` but stays off: Python klippy runs as before
  until you create `/data/ad5x/kiln-host.enable` (docs/kiln-host.md).
  Both Rust programs come prebuilt from their public source
  (github.com/djvalic/kiln-host, github.com/djvalic/kiln-metadata; source
  commits and checksums in `buildroot/package/kiln-rust-bin/README.md`).

## v1.2.0-rc1 (2026-12-01)

- **New plugin in the catalog: Sequences.** See your print start, colour
  change and print end as blocks, with how long each step takes and which
  IFS slot each tool loads. Edit them for one file or as the default.
  Installing it changes nothing: Kiln's own sequences keep running until
  you switch yours on. Editing needs plugin API 1.13; on 1.12 it shows
  the sequences only.
- **Plugin API 1.13: plugins can build their own print start from
  Kiln's steps.** The steps Kiln's print start uses (heating waits that a
  cancel stops, the cancel check, the Z offset, the first-colour load)
  are now promised to plugins, under the names they already have, on
  both Klipper hosts. The print start's settings (`standby_temp`,
  `brush_temp`, `z_speed` and the others) can be read by plugins too. A
  plugin can set the first colour's flush and still use your own
  first-colour load from `local.cfg` (docs/plugin-api.md, "Print start
  helpers").
- **A faster, cleaner print start.** The bed starts heating right away,
  while the printer homes, and the nozzle waits at 140 °C instead of
  heating up early and oozing. If the bed is resting on the bottom
  switch, it is lifted a few millimetres before homing. After homing, the
  head moves to the purge box while the bed rises, in a single move. The
  first colour is changed only when it isn't already in the nozzle, and
  that change now happens while the bed heats rather than at the end. A
  colour that is already loaded gets no 90 mm purge at the box. The bed
  soak and the bed mesh both run with the nozzle at 140 °C, parked over
  the purge box. The nozzle is no longer cooled to 180 °C for brushing
  unless the colour was changed, and the probe-and-scrub on the bed's
  front edge is gone. The nozzle heats to print temperature in the purge
  box and wipes once on its edge. The prime line now runs on every start,
  including after a colour change, and the print begins with nothing
  pulled back (it used to start 0.5 mm short). The screen no longer says
  "Loading first colour" when nothing is loaded. zMod and Bambufy files
  (zmod-compat's `START_PRINT`) take the same path. New settings for
  `[gcode_macro PRINT_START]` in `local.cfg`: `standby_temp`,
  `brush_temp`, `z_speed` (bed speed for the long moves, 15 mm/s),
  `z_lift`, `box_z`. If you kept an edited `macros/print_start.cfg`, the
  update replaces it and keeps your copy as a `.bak` file, as before
  (docs/print-start.md).
- **Bed soak waits for the new start:** `_PRINT_START_HEAT` takes
  `MAXIMUM=` (wait until the nozzle has cooled to that temperature, or
  stop at once on a cancel). With `soak_mode: "probe"`, the nozzle now
  cools to 140 °C before the soak probes the bed, also after a
  first-colour change.

- **Opt-in: the Rust Klipper host (kiln-host).** With
  `/data/ad5x/kiln-host.enable`, Klipper starts on kiln-host instead of
  Python klippy, but only when every plugin you have on can run there.
  Otherwise, and whenever kiln-host stops or isn't ready in time, Python
  klippy starts as before, and Fluidd, Mainsail and
  `printer.ad5x_plugins.host_reason` say why. `ENABLE_PLUGIN` warns when a
  plugin would take the printer back to Python klippy. Without the file
  nothing changes (docs/kiln-host.md).
- **Plugins can say which Klipper host they are written for:**
  `"hosts": ["klippy", "kiln-host"]` in `plugin.json`, checked by
  `tools/check_plugin.py`.
- **Board tools now see kiln-host holding the serial ports**, as they
  already did for Python klippy (`ad5x-mcu status` doesn't query a board
  that is in use).
- **The Z motor gets its stock current again** (Discord report). Kiln ran
  the Z motor at 0.6 A, a value from the AD5M; the stock AD5X uses 0.9 A.
  At 0.6 A the motor could buzz and skip about 10 mm when the setup wizard
  lifted the bed from the bottom. Z now runs and holds at 0.9 A, as stock.
- **The setup wizard lifts the bed gently after homing** (Discord report).
  The PID and bed mesh steps moved the bed up 205 mm and the nozzle to the
  centre in one move, which ran Z at its top speed. The bed now comes up
  first at 10 mm/s (as the print start does), then the nozzle moves over.
  The same goes for `AUTO_FULL_BED_LEVEL`, `BED_LEVEL_SCREWS_TUNE`, the
  wizard's purge box check, `IFS_PURGE_TEST` and `BED_SOAK_CALIBRATE`. The
  bed mesh step also homes Z first when the printer was already homed, so
  a Z position lost since then can't reach the first probe.
- **The bed can no longer be driven into the base.** Klipper allowed Z
  moves 10 mm past the bottom switch (as stock), so a jog or a console move
  there pushed the bed into the base and the motor skipped. The bottom
  switch is now the end of Z travel in Fluidd, Mainsail, the touch screen
  and the console. The IFS swap's 5 mm lift stops at the bottom if it gets
  there, and a power-loss resume saved before this update lifts only as far
  as the new limit.
- **Homing backs off a pressed Y endstop again.** If the toolhead sat on
  the Y endstop, homing was meant to move it 20 mm away first, as stock
  does, but the check looked for a name mainline Klipper doesn't use, so
  it never ran. The power-loss resume had the same problem. Both now back
  off, and only X and Y are marked homed for that move (the stock way also
  marked Z homed wherever it was).
- **The first homing of a print no longer fails with "Communication
  timeout during homing".** Homing X needs the toolhead board and the
  mainboard to keep confirming to each other within 25 ms. A short stall
  of the printer's computer as a print starts could miss that, and the
  print stopped before it began (a retry worked). Kiln now allows 50 ms,
  as the stock firmware does.

## v1.1.0 (2026-11-30)

- **IFS settings can no longer be lost at startup.** Right after Klipper
  starts, Kiln may save the IFS tool-map mode (after a zMod-compat print
  that didn't end cleanly) or the slot it found in the toolhead. If a macro
  or another program saved a variable at the same moment, one of the two
  saves could be lost. Kiln's own saves now wait for the running command.
- **IFS commands no longer pause an idle printer.** Running two IFS tuning
  or find commands one right after the other (the setup wizard's IFS step
  does: it finds the slot, then tunes) could pause the printer with a
  filament runout in the middle of the second one. On the IFS with Klipper
  firmware, `IFS_FEED`, `IFS_RETRACT` and `IFS_PREFEED` could do the same.
  The toolhead runout check now stays off while these run and comes back
  2 seconds after the last one ends.
- **A new-spool pre-feed on the stock IFS firmware is safer.** If the IFS
  cable came loose while a new spool was being fed in, Klipper shut down.
  It now logs the failure and reconnects when the IFS answers again.
  `IFS_STOP` during such a pre-feed now ends it for good: before, the next
  status check fed the same spool again a few seconds later. A failed
  pre-feed is not retried until the spool is inserted again (as on the IFS
  with Klipper firmware), or `IFS_PREFEED CHANNEL=n` feeds it by hand.
- **IFS with Klipper firmware: a clear error without the toolhead sensor.**
  Kiln's own config always sets it; a config without `head_sensor` under
  `[ifs]` made every load feed to its length limit and fail, several times
  over. Loads, tool changes and `IFS_FEED` are now refused before anything
  moves, with a message that says why.
- **A failed IFS tuning unload cleans up after itself.** When the measured
  unload of `IFS_TUNE` or `IFS_TUNE_UNLOAD` failed, the part fan, the
  toolhead runout setting and the saved print state were not put back,
  and a strand left above the toolhead sensor was not noticed. It now
  cleans up as a failed `IFS_UNLOAD` does and tells you to pull the strand
  back with `IFS_FIND_HEAD_SLOT SLOT=n` when needed.
- **The stock IFS lets go of a lane after a motor fault.** When a motor
  fault (a stall) stopped `IFS_UNLOAD` or `IFS_FIND_HEAD_SLOT`, Kiln asked
  the IFS to release the lane before clearing the fault, the IFS refused,
  and the lane stayed clamped. The fault is now cleared first, so the
  spool can be pulled out by hand.
- **Loading from the IFS waits for a nozzle that is still heating.** When
  the nozzle temperature had been set but the nozzle was still cold (for
  example the setup wizard's Z offset step started right after heating
  began), `IFS_LOAD` pushed filament at once and failed with "Extrude
  below minimum temp". It now waits for the nozzle first.
- **Cancelling a print right after homing no longer drives the bed into the
  bottom of the printer** (Discord report #3). The park move after a cancel
  lowers the bed 10 mm, and right after homing the bed is already at the
  bottom; the move now stops at the bottom switch. The same limit for
  zmod-compat's `M600` lift (zmod-compat plugin 1.3.1).
- **Resuming a print after a power cut now backs off, restores the bed mesh
  and continues the file.** `RESUME_INTERRUPTED CONFIRM=1` called three
  helper steps whose names Klipper read as a different, unknown command
  (a name with a digit right after letters), so the resume went on without
  the Y backoff and the bed mesh, and the file never continued. The helpers
  are now `_KILN_RESUME_Y_BACKOFF`, `_KILN_RESUME_MESH` and
  `_KILN_RESUME_SELECT`.
- **Power-loss recovery now saves the print's progress during the print.**
  The save was skipped whenever the printer was in the middle of a G-code
  line, which during a normal print is nearly always, so after a power cut
  there was usually no recent state to resume from. It now waits for the end
  of the current line and saves every 10 seconds while printing (written
  3 seconds later, once the printer has carried out the moves before it), so
  a resume prints at most about 13 seconds of moves again.
- **A damaged power-loss state file no longer stops Klipper from starting.**
  A `print_resume.json` that wasn't a proper saved state (for example edited
  by hand, or missing a value) shut Klipper down at start. It is now ignored
  with a message saying why; `CLEAR_INTERRUPTED` removes it.
- **A damaged bed heat soak calibration no longer stops the print start.**
  If the saved calibration had no usable settle time (for example after
  editing `variables.cfg` by hand), `PRINT_START` failed with an internal
  error. That temperature now counts as not calibrated: the soak uses
  3 seconds per degree and the console says to run `BED_SOAK_CALIBRATE`
  again.
- **Klipper no longer gets stuck at full CPU if the bed weighing board's
  link drops.** After a read error on the board's serial port, Klipper kept
  trying to read it in a tight loop. It now closes the port, says the board
  is not connected, and opens it again every 10 seconds.
- **Nozzle guard: one "Nozzle hit detected" per pause.** The pause takes a
  few seconds to start while the printer finishes its queued moves, and a
  push still on the bed during that time counted as new hits, each with its
  own error line. Those readings now belong to the same hit. Nozzle guard
  plugin 1.0.2.
- **The Z offset no longer accepts "nan" or "inf".** `SET_GCODE_OFFSET`
  and the setup wizard's Closer/Away adjustment took a value like `nan`,
  which slipped past every range check, could not be saved, and left the
  printer unable to finish its next move. Such values are now refused with
  a message, and a saved Z offset that isn't a number is ignored.
## v1.0.1-rc7 (2026-11-29)

- **No more red "IFS_MAP_TOOL: slot N has no filament" errors after every
  print** (issue #104). When a print ends, HelixScreen maps the tools back to
  their own slots (T0 to slot 1 and so on), and Kiln refused that for empty
  slots. A tool to its own slot is the normal map, so it is now always
  accepted; mapping a tool to another, empty slot is still refused.
- **Time remaining works again for OrcaSlicer files** (issue #106). Moonraker
  read the slicer's estimate from the first "estimated printing time" text
  in the file, and OrcaSlicer's settings can hold those words as a template
  earlier on, so the estimate came out as 0 and HelixScreen and Fluidd had
  to guess. Moonraker patch 0011 reads only the line of its own.
- **The board fan no longer runs for half a minute after any command on an
  idle printer** (issue #105). It treated Klipper's "busy" state, which any
  G-code command sets (a plain `G4` too), as a print. It now stays on while
  motors are on, a heater has a target or a print job runs, as intended.
- **Large G-code uploads over Wi-Fi no longer drop the connection.** With
  the RTL8821CU Wi-Fi adapter, a big download to the printer (a G-code
  file over 20 MB, or an scp copy) could kill Wi-Fi 10 to 15 seconds in,
  and only a restart brought it back. The Wi-Fi driver now keeps and
  reuses its receive buffers, so a long fast transfer can't leave it
  unable to receive.
- **`SET_NOZZLE_SIZE` and `Z_OFFSET_ESTIMATE` no longer stop Klipper when
  used during a print.** They are meant to refuse during a print ("The
  nozzle size can't change during a print", "Not during a print"), but
  while a print was running or paused the check itself failed, and Klipper
  shut down with "Internal error on command", ending the print. They now
  refuse with their message and the print goes on.
- **Nozzle guard: no second pause right after RESUME.** When the guard
  paused a print, it measured the bed's new zero right away, while the
  nozzle could still be pressing on the part. That zero only follows slow
  drift, so after RESUME the bed read about as far off as the push was,
  and the guard paused the print again and again. It now measures the new
  zero when it starts watching again after the resume. Nozzle guard plugin
  1.0.1.

## v1.0.1-rc6 (2026-11-28)

- **The setup wizard can no longer print the Z offset test patch into the
  bed.** In the Bed mesh step the nozzle is cleaned on the bed's front
  edge just below touching; if Z slipped there, the saved bed mesh was
  lower than the bed, and the Z offset step's test patch (or the next
  print) went into the bed. The Bed mesh step now homes Z again after the
  cleaning, before it measures. And a print start now stops when the bed
  centre is more than 0.5 mm above the saved mesh, saying so. If you see
  that error, run the bed mesh again (the wizard's Bed mesh step, or
  `G28` then `BED_MESH_CALIBRATE`).
- **The setup wizard stops the Z offset test patch when the nozzle presses
  into the bed.** The bed's weighing board is watched while each patch
  prints; a push of more than 600 g for three readings in a row turns
  the heaters off, stops the patch, lifts and parks the nozzle and puts
  the old Z offset back. The screen then says: "The nozzle pressed into
  the bed: stopped. Re-run the Bed mesh step, then the Z offset step".
  This works whether the nozzle-hit guard is on or not.
- **The setup wizard homes by itself** instead of stopping with "home
  the printer first" in the Z offset step (when it loads the filament,
  or with the load cell estimate). Without a network connection there was
  no way to home from the wizard except skipping the step.

## v1.0.1-rc5 (2026-11-27)

- **The IFS status light is off while the printer is idle** and comes back
  when the screen wakes (IFS on Klipper firmware). It was wired the other
  way round, so "off" showed red and green together; green now means
  ready, blinking means working, red means a problem.
- **Wi-Fi no longer scans all the time while connected.** The touch
  screen's Wi-Fi status check made the Wi-Fi chip scan every channel about
  every 45 seconds, taking it off your network for about 12 seconds each
  time. This is the likely cause of Wi-Fi dropping a few minutes after
  start on some printers. The status check now reads the last scan; the
  scan on the Wi-Fi page still scans.
- **NFC filament tags plugin moved to v0.5.0** (DIEHARDave's FF_NFC, now
  named LaneTag USB). With the AFC plugin from the catalog, a scanned spool
  goes to the slot's AFC lane again: v0.4.0 did not find the lanes of
  AFC's v0.3.0. Without AFC, a scan now also gives the slot its Spoolman
  spool, vendor, name and bed temperature (plugin API 1.12, issue #101),
  and `NFC_ASSIGN` takes `LANE=` as well as `SLOT=`. The plugin keeps its
  name `ff_nfc`, so installs keep updating.

## v1.0.1-rc4 (2026-11-27)

- **`LOAD_FILAMENT` is refused while a print is running** (it would push
  filament into the part). Paused, for a filament change, it works as
  before.
- **Three more community plugins in the catalog**, by DIEHARDave: AFC
  (the AFC add-on with the IFS as an AFC unit), NFC filament tags (needs a
  USB NFC reader) and pushraker notifications. Install them from the
  Community tab in Settings > Plugins. Like Happy Hare, each installs at
  the author's release that Kiln tested.
- **Happy Hare in the catalog** now credits both authors (moggieuk for
  Happy Hare, Hunter Laux for the IFS port) and follows its release tags.
- **Community plugins that follow release tags skip pre-releases**, such
  as `-rc1` or `-beta` tags.
- **The IFS status light works on Klipper firmware.** It is green when
  the IFS is ready, blinks green while it works and turns red on a
  problem. Red stays until the next load or unload works, or until
  `IFS_RESET`. Before, it was always red. `IFS_LED ENABLE=0` switches it
  off, `IFS_LED ENABLE=1` on again. With "light off when the screen
  sleeps" on, the IFS light goes off too while the printer is idle; it
  stays on during prints and IFS work, and red always shows. Its two
  switches no longer show in Fluidd's and Mainsail's outputs.
- **Mainsail now has the same macro groups as Fluidd.** Filament, IFS,
  Calibration, During print, Light & sound, System and Uncategorized, each
  its own panel on Mainsail's dashboard, instead of one long list of every
  macro. A printer that updates gets them too, unless you already changed
  Mainsail's macro settings yourself.
- **The macro groups have colours**, the same in Fluidd and Mainsail:
  Filament green, IFS teal, Calibration purple, During print blue,
  Light & sound amber, System grey. A printer that updates gets them
  once, except where you already picked a colour yourself.
- **The Advanced settings switch on the touch screen** no longer has a
  line of text under it.
- **New plugin in the catalog: Macro pack.** Everyday printer macros for
  Fluidd and Mainsail, one click each and sorted into groups: light,
  preheat and cool down, park, purge, IFS slots, calibration and
  maintenance, and the camera (snapshots by hand or after the first layer
  and at the end of a print, cameras on, off or restarted). Install it
  from Settings > Plugins on the touch screen or
  with `INSTALL_PLUGIN NAME=macro-pack`. Its guide is on its GitHub wiki.
- **`IFS_PURGE_TEST` no longer pools filament around the nozzle.** Each
  dot was pushed out in one spot 0.6 mm above the bed, so the plastic
  went up around the nozzle and into its silicone sock. The nozzle now
  rises to 4 mm while each dot comes out, at the same speed, so the
  measurement is unchanged. More dots than fit one row (15) now go on
  in rows further back instead of stopping with "Move out of range"
  (`COUNT=` up to 90), and `STEP=0` is refused instead of failing.
- **Experimental: retract before the cut at colour changes** (thanks to
  painlessjeff2016, PR #99). Off by default; nothing changes unless you
  set `pre_cut_retract_length` (up to 20 mm) under `[ifs]` in
  `local.cfg`. Then, in prints where the slicer flushes at the purge box
  (zMod mode 2), a PLA to PLA colour change first pulls the old filament
  back that far, so less of the old colour stays in the nozzle and a
  smaller flush in the slicer may be enough; the new colour is pushed in
  that much further to fill the nozzle again. The same thing as zMod's
  `filament_unload_before_cutting` (`docs/zmod-compat.md`). Start low and
  watch the first changes.
- **Print start: the nozzle is at temperature before it brushes and probes**
  (thanks to painlessjeff2016, PR #100). The start now waits for the
  nozzle to cool to 180 °C before brushing it at the purge box, and to
  140 °C (part fan on, nozzle lifted) before the bed mesh or Z check, so
  less soft filament oozes onto the bed while it probes. Both the Kiln and
  the stock-style start do this; each cool-down can add up to a minute or
  so to the start, and a cancel still ends it within a second.
- **Mainsail is now built in, next to Fluidd.** You can choose which web
  interface opens at the printer's address. Fluidd stays the default, also
  on printers that update, so nothing changes until you pick Mainsail.
  Switch from the touch screen (Settings > System > Web interface, with
  Advanced settings on) or with
  `ad5x-webui mainsail` over SSH (`ad5x-webui fluidd` to go back);
  `KILN_WEBUI NAME=mainsail` in the console does the same. The switch
  takes a second, needs no restart and works while printing. Only the
  chosen interface can control the printer: a tab still open on the
  other one is disconnected with "This printer now uses Mainsail: reload
  the page", and a reload brings up the new one (if the browser first
  shows its stored copy of the old one, it clears it and reloads by
  itself). The unused interface is only files and takes no memory. If
  you use a hosted Fluidd or Mainsail (app.fluidd.xyz, my.mainsail.xyz)
  or one running elsewhere (Docker, Home Assistant) with this printer,
  it only connects while the printer is set to that same interface. Each
  interface keeps its own settings and gets its own updates. Mainsail
  doesn't list Kiln OS's own update entries: update Kiln OS from the
  touch screen or Fluidd. The mainsail-kiln plugin keeps
  working as before; while it is on, it decides which interface is on
  port 80, and the touch screen's Web interface row says "Managed by the
  mainsail-kiln plugin".
- **Touch screen: Settings can hide the settings most people never need.** A new switch, **Advanced settings**, sits at the bottom of Settings. Off, Settings shows only the everyday settings; on, it shows everything as before. A printer that updates keeps it on, so nothing disappears; a new install and a factory reset start with it off. While it is off these are hidden (they keep their values and keep working): Touch & Input, Purge Box, Updates and HelixScreen's own Plugins (Kiln's Plugins stay); on the Printer page the printer model and Manage Printers; on Printing: Machine Limits, Retraction Settings, Multi-Filament System Management, Z Offset by Material, Allow cold load/unload, Number slots from 0, Macro Buttons and Apply start options to prints from other apps; on Devices: Sensors, IFS firmware and Power Devices; on Safety & Alerts: Cancel Escalation, Confirm before running macros and the nozzle-hit guard's Sensitivity; on Connection: Printers, Host, API Key and Screen Sharing; on System: Performance, Storage, Firmware Update, Share Usage Data, Log detail, Reset root password, Boot into recovery, Return to Flashforge firmware and Extended memory; on Help & About: Upload Debug Bundle, Discord Community, Getting Started and User Guide. The guides say where to turn it on when a step needs one of these. While it is off, the screen's tips that would only lead to a hidden setting stay away (the Extended memory and boot loader notices wait until it is turned on), and messages about a real problem, such as a full disk or a rejected API key, say to turn it on first. Shortcuts to a hidden page, such as the Sensors, Retraction and Power chips on the Printer page, do nothing then.
- **Smaller system image.** Unused programs and leftover files are no
  longer in the image, to make room for Mainsail: build-only Python
  files, unused parts of Python, pictures of other Flashforge printers on
  the touch screen, and tools nothing on the printer runs. If you used
  the `sqlite3`, `tc` or `bridge` commands over SSH: they are gone (the
  database itself is unchanged).
- **Touch screen: the Wi-Fi network's name is no longer cut off.** In
  Settings > Network, a long network name ran under the page arrows and its
  end was hidden. It now ends in "..." before the arrows (issue #4). The
  same goes for long names in the Wi-Fi list, a static IPv4 address
  (which also pushed its arrow off the card), the IP and MAC lines, and
  long custom printer image names.
- **A slot can now carry its spool's details.** `IFS_SET_MATERIAL` takes
  `SPOOL_ID=` (the Spoolman spool), `VENDOR=`, `NAME=`, `FILAMENT_ID=`
  (OrcaSlicer's filament id, kept exactly as sent) and `BED_TEMP=` for each
  IFS slot, next to the type and colour, and keeps them over restarts. Kiln
  puts them into the slot list OrcaSlicer reads, so an NFC or Spoolman
  plugin can hand a scanned spool to Kiln instead of writing that list
  itself. Setting a different material type on a slot clears its spool
  details, as it means another spool; a new colour or temperature keeps
  them. Without a filament id Kiln still names its own profile for the
  slot's type. Plugins check for plugin API 1.12 (issue #101).

## v1.0.1-rc3 (2026-11-26)

- **Heads-up: the touch screen's Wi-Fi code changed again.** This candidate moves HelixScreen up to v1.2.0-alpha.1 to stay current with HelixScreen and to pick up its Wi-Fi fix (HelixScreen issue #2101, below). The network behind it (NetworkManager, or the old way with `/data/ad5x/network-legacy`) is unchanged, and all of Kiln's own Wi-Fi fixes are carried over, but the screen's part of joining a network is new code that has only had a short test on one printer. Please watch for Wi-Fi trouble after updating: the screen not joining, a saved network forgotten or its password lost, an address that never shows, or Wi-Fi gone after a restart. Report it as a GitHub issue with the printer's logs (docs/network.md, "If Wi-Fi misbehaves"). Ethernet is not affected.
- **The touch screen and the recovery screen are now in English and Russian only.** The other languages (Chinese, Japanese, German, Spanish, Italian, Portuguese and Turkish) are no longer offered in the setup wizard or in Settings. A printer set to one of them comes up in English after the update; Russian stays as it was. This makes room in the system partition, which was almost full.
- **Touch screen: HelixScreen v1.2.0-alpha.1** (was v1.1.0-rc.1). This is an alpha of HelixScreen's next line, taken now so the Wi-Fi fix below can be tried on the AD5X; it has not been tried on a printer yet. All of Kiln's screen changes are carried over. What you will notice:
  - **Left out to fit the system partition:** HelixScreen 1.2's pictures of other brands' filament units (an AD5X only shows its IFS) and its extra Chinese and Japanese glyphs for print file names, so a file named in Chinese or Japanese shows boxes in the file list.
  - **Wi-Fi joined, address pending:** while the network has not given the printer an address yet, Settings > Connection reads "Connected, getting address…", Network Settings shows "Getting address…" on the IP line and the home Network tile shows a warning icon; the address appears within about a second once it arrives (HelixScreen issue #2101).
  - **Setup wizard:** a new Appearance & Region step after Language (theme, dark mode, clock, units, temperature unit, date order, time zone). Its time zone row replaces Kiln's own time zone step in the first-start wizard; Settings > Run Setup Wizard still asks for the time zone. HelixScreen's new calibration page at the end of the wizard is skipped on the AD5X, where Kiln's tuning steps have calibrated the printer. The wizard has a new frame (title bar and Back, Skip and Next at the bottom).
  - **Z offset buttons** (Print Tune, Z offset calibration) are named for what moves: Raise bed and Lower bed, with the bed drawn between them.
  - New in Settings and Advanced, from HelixScreen: a guided cold pull, maintenance reminders, Fahrenheit and a date format, a static IPv4 address in Network Settings, Cut/Copy/Paste in text fields, and a smoother 3D preview.
  - Settings > Safety & Alerts no longer shows **Confirm shutdown and reboot**, new in 1.2: on Kiln OS, Advanced's Reboot and Shutdown always ask first, so the switch did nothing.
  - **IFS error messages say slot** (No filament in IFS slot 3, Filament stalled in IFS slot 2, ...), as the rest of the screen does, in every language. Russian uses «смещение по Z» throughout, and the setting is «Смещение по Z для материалов».
- With the afc-kiln plugin installed, OrcaSlicer and Fluidd show each IFS slot once, as AFC's lanes `T0`..`T3`. Before, Kiln also wrote its own `lane1`..`lane4` for the same slots, so every slot was listed twice. Kiln now checks for AFC each time Klipper starts: while AFC is there, Kiln leaves the slot list to AFC and deletes the `lane1`..`lane4` records it wrote; without AFC nothing changes (issue #101).
- **Root password: change it, and reset it from the touch screen.** Installed straight from Flashforge's firmware and couldn't log in over SSH? On the printer's touch screen open Settings > System and hold **Reset root password** for 5 seconds (a bar fills while you hold): you can then log in with `ssh root@<printer>`, password `root`. Run `passwd` there to choose your own: it now stays after restarts and updates, in the main OS and the recovery OS (before, a password changed with `passwd` didn't stay). The reset works only on the printer's own screen, not from the screen view in the browser, Fluidd or the network, and not while printing. To turn the button off: `ad5x-passwd --lock-reset` over SSH (`--unlock-reset` turns it on again). While it is off, the button shows greyed with that command. The lock stops only the button: Settings > System > Factory reset still sets the password to `root` and turns the lock off, and it also puts all the touch screen's settings back to their defaults. Its question says so, and its message before the screen restarts says whether the password was reset. Back to stock's password: `ad5x-passwd --stock`. If you never set a password, nothing changes: stock's password applies as before. A printer with no password at all (none set and none from stock) now takes `root`/`root` over SSH and on the serial console, never an empty password; that includes a start that fails early. How-to: `docs/install.md`, "SSH login and the root password".
- Plugins installed from the catalog keep their extra Moonraker update entries. Kiln leaves out only the plugin's own `[update_manager]` (the one for the plugin's folder), so a plugin that installs a web interface, such as mainsail-kiln with `[update_manager mainsail]`, can still keep that interface up to date from Fluidd. Before, every `[update_manager]` section was left out. Each such plugin's Moonraker part is now its own generated file (`config/.kiln-pinned/`), so two plugins with the same section, or an inline comment on an `[include]`, no longer stop Moonraker from starting.

## v1.0.1-rc2 (2026-11-25)

- **Community plugins** (plugin API 1.11): the plugin catalog can list plugins made by other people, in their own repositories. They are listed with their author's name and pinned: installing one from the catalog gives exactly the commit the catalog names, and `UPDATE_PLUGIN` moves only to the catalog's next commit, after automated checks (`tools/update_community_pins.py`; a change to a plugin's root scripts, submodules or Moonraker config is held for a person to read). A plugin you install by hand stays as before: not pinned, `UPDATE_PLUGIN` pulls, and its own update manager works in Fluidd. How to get a plugin listed: `docs/plugins.md` ("Community plugins"). happy-hare is listed this way, pinned to v4.1.0.5. On the touch screen, Settings > Plugins has two tabs, **Kiln OS** and **Community**: community plugins show who made them and a Root mark when they run scripts as root, a short note the first time the tab opens says they are made and supported by their authors, and the root question adds that root lets a plugin change system files. The whole Plugins screen is now in all 11 languages (it was English and Russian only).
- Installing a plugin no longer leaves a Moonraker warning ("file_manager: Error adding inotify watch to root 'config', path: .../plugins/.install-<name>/...") in Fluidd and on the printer screen: the plugin is cloned in `printer_data/plugin-staging/` and moved into `/data/ad5x/plugins/` in one step when complete, so Moonraker, which watches the plugins folder, no longer sees half-cloned folders vanish. Most likely with large plugins such as happy-hare.
- **Nozzle-hit guard** (new shipped plugin `nozzle-guard`, off by default): pauses the print when the nozzle hits the print or the bed. The bed weighing board is read 5 times a second during a print; a push over the limit (300 g by default; low / medium / high = 600 / 300 / 150 g) for 3 readings in a row pauses the print the way a filament runout does, the bed stays hot, and the touch screen shows the reason. It watches from the end of `PRINT_START`, not while homing or probing, during an IFS colour change or while paused. Turn it on in Settings > Safety & Alerts, or `ENABLE_PLUGIN NAME=nozzle-guard` and `NOZZLE_GUARD` (`docs/nozzle-guard.md`). The idea is zMod's `NOZZLE_CONTROL`, whose commands zmod-compat now maps to it; unlike zMod it never stops Klipper (which turns the bed off).
- **Plugin API 1.10**: the bed weighing board can be read in the background (`WEIGHT_MONITOR`, `printer.ad5x_weight` `force`, `peak`, `raw`, `baseline`, ..., the event `ad5x_weight:sample`), with a baseline that follows slow drift such as the bed heating.
- `Z_OFFSET_ESTIMATE` (off by default) uses the weighing board's measured scale, 56 raw counts per gram, instead of 43 (issue #94); its force limits are the same forces as before, now stated in true grams (300 g / 23 g).
- `Z_OFFSET_ESTIMATE` (off by default) no longer presses the nozzle into the bed when a bed mesh or Z offset is loaded, as one is after every print: it moved with ordinary G-code moves, which the mesh shifts, while the probe height it works from is not shifted. On a printer it went about 3 mm below where the probe fires and gave a wrong estimate (issue #94). It now moves in the probe's own coordinates and starts 1.2 mm above the trigger instead of 0.6, since plastic left on the nozzle can touch first. Measured with the nozzle hot and clean, the nozzle first touches the bed 0.2-0.25 mm above where the probe fires, close to the 0.25 mm `ad5x.cfg` assumes.
- **Belt Tension screen checked on an AD5X**: HelixScreen's Advanced > Belt Tension uses the toolhead accelerometer Kiln already drives; on the developer's printer both belt diagonals peaked at 52-53 Hz, inside Kiln's 20-80 Hz test range, and the accelerometer dropped no samples over its 500 kHz link.
- **Tailscale in the plugin catalog**: Settings > Plugins offers Tailscale (remote access): Fluidd and Moonraker from anywhere through your own Tailscale tailnet, with no ports opened on your router ([kiln-tailscale](https://github.com/djvalic/kiln-tailscale), Tailscale built from source for the AD5X). It needs Extended memory (a 512 MiB printer); measured on an AD5X: about 21 MB idle, up to 27 MB with Fluidd and the camera open remotely.

## v1.0.1-rc1 (2026-11-24)

**Kiln OS v1.0.1-rc1 is a release candidate for testers.** It's offered only to printers on the test channel; everyone else gets v1.0.1 once it's out. Everything below is new since v1.0.0.

- **Colour changes:** after the purge, the head now leaves the purge box the way the stock firmware does: the bed stays lowered while the head moves forward, then across, and the bed only comes back up once the head is over the print, so purge blobs no longer land on the back of the bed. The same for `M600` with the zmod-compat plugin.
- **OrcaSlicer:** Kiln profiles for every nozzle size, with process and filament profiles ([kiln-orca](https://github.com/djvalic/kiln-orca/releases/latest)), and OrcaSlicer's filament sync now picks them for each IFS slot.
- **Plugins:** Spool inventory (microspool, a spool server on the printer) is in the catalog. Settings > Plugins can switch on plugins that run code as root (it asks first). A plugin installed by hand shows up by itself. USB NFC card readers work for plugins without root, for spool-tag plugins such as FF_NFC.

**Please check these and tell us what you find, in #beta-testing on Discord or as a GitHub issue:**
- A print with 2 or more colours: no blobs on the back edge of the bed, and each colour starts cleanly after a change.
- If you use `M600`: the bed lowers before the head goes to the purge box, and the head comes back without dragging filament across the print.
- OrcaSlicer: import the profiles and print with them. If you try the prime tower with them, tell us how it went.
- Plugins: install Spool inventory from Settings > Plugins. If you have an NFC reader, try it with FF_NFC.

**To join the test channel** (from a computer on the same network): `curl -X POST 'http://PRINTER/machine/kiln_os/channel?channel=test'`, then refresh in Fluidd's Software Updates. `channel=stable` leaves it again; leaving never downgrades.

- **Purge blobs no longer land on the back of the bed after a colour change**: after the purge and wipe at the purge box, the head now leaves the box the way the stock firmware does. The bed stays lowered while the head moves straight forward, then across, and only comes back up once the head is over the spot where the print continues. Before, the bed came back up while the head was still leaving the box, so a blob still hanging from the nozzle could be dragged onto the back edge of the bed. Purge amounts and the wipe are unchanged.
- **The same for a filament change with `M600`** (zMod's command, with the zmod-compat plugin): the bed now lowers 50 mm, as on zMod, before the head goes to the purge box, and on Resume the head comes back the same way as after a colour change: forward, then across with the bed still lowered, and the bed only comes back up over the print. Before, the head waited at the box at print height and the bed came back up on the way, so filament purged by hand at the box could be dragged over the bed or the print. Pause and Resume from the screen or Fluidd, a runout and the IFS auto-refill move as before.
- **OrcaSlicer profiles that import, for every nozzle**: Kiln's OrcaSlicer profiles now live in [kiln-orca](https://github.com/djvalic/kiln-orca/releases/latest) (download the zip, File > Import > Import Configs): a printer profile per nozzle size (0.2-1.0 mm) with Kiln's G-code, process profiles, and a filament profile for each IFS slot material. The old ones in this repository didn't import (OrcaSlicer needs a version field they lacked) and left the tool-change retraction at OrcaSlicer's 10 mm; the new ones retract 3 mm and put the same 3 mm back, which undoes the printer's own pull-back after the purge. `docs/orcaslicer.md` now also says that OrcaSlicer's flush settings don't change the printer's purge, how to measure the purge (`IFS_PURGE_TEST`), that a painted top surface means a colour change on every top layer, and uses Flashforge's PLA temperatures (220 °C, bed 55/50).
- **OrcaSlicer's filament sync picks Kiln's filament profiles**: with OrcaSlicer 2.5's printer agent turned on (Preferences > Developer > "Use printer agents instead of print hosts", off by default), syncing the filaments from the printer now picks Kiln's own profile for each IFS slot (AD5X PLA, AD5X Silk PLA, AD5X PETG and so on), when the kiln-orca profiles are imported. Before, OrcaSlicer matched only the material name against its built-in profiles, so imported profiles were never chosen. Import the kiln-orca profile zip again after its next release: the older profiles don't carry the ids the printer now sends. A slot with a material you typed yourself is matched by name, as before. The printer and the touch screen no longer wipe each other's slot details: a slot linked to a Spoolman spool keeps its spool and, when the spool's filament names an OrcaSlicer profile, that profile, and only the slots that changed are written.
- **Settings > Plugins can switch on a plugin that runs code as root**: it asks first. Some plugins run part of their code as root, the system's administrator account, for example to set up USB devices. The touch screen's switch could not turn such a plugin on: Klipper refused the request and the switch went back, so only `ENABLE_PLUGIN NAME=... ROOT=1` in the console could turn it on. Now the switch shows a warning that says the plugin runs code as root and to turn it on only if you trust where it comes from; Turn On switches it on, and Klipper restarts once the plugin's root part is set up. A plugin like that installed from the catalog on the screen stays off until you switch it on this way. In every language of the touch screen.
- **Spool inventory in the plugin catalog**: Settings > Plugins on the touch screen (or `INSTALL_PLUGIN NAME=microspool ENABLE=1`) now offers Spool inventory, a spool server on the printer itself ([kiln-microspool](https://github.com/djvalic/kiln-microspool): microspool by sntgl, a small Spoolman-compatible server with a web page on port 7912). With the IFS, install Spoolman too, so each slot's spool counts its own prints.
- **A plugin installed by hand shows up on the touch screen by itself**: a plugin cloned over SSH into `/data/ad5x/plugins` wasn't listed in Settings > Plugins until `LIST_PLUGINS` was run or Klipper restarted. The list now notices a plugin added or removed by hand within a few seconds.
- **USB NFC card readers work for plugins without root**: a USB smart-card reader (ACR122U, ACR1552U and every other CCID/PC/SC reader) is now usable by the `klipper` user, so a plugin such as FF_NFC (spool tags) can drive it without a root part of its own. Only devices with a smart-card interface are opened this way; every other USB device keeps the default access. The kernels also have the driver for PL2303 USB serial adapters now, so those show up as `/dev/ttyUSB*` like CH340, CP210x and FTDI ones already do.
- Two leftover "experimental" mentions of Kiln's own boot loader are gone: the bench tools' README quoted the recovery screen's old button name, and the eMMC repair tool's message for a first MiB that would install Kiln's boot loader still called it experimental.
- Release tooling: a release can be built and tested once under its final name, kept aside, and published later with exactly those files, without a second build.
- Release tooling: the builder runs independent test steps at the same time, which shortens a full build and test run.

## v1.0.0 (2026-11-23)

**Kiln OS 1.0 is the first stable release.** From v1.0.0 on, every 1.x release keeps the plugin API (now 1.9), Kiln's web API, your config files and data, and the update and recovery path as they are, so plugins, slicer profiles, scripts and forks made for 1.0 keep working. A change that would break one of them waits for 2.0 ([what stays the same in 1.x](https://github.com/djvalic/kiln-os/blob/v1.0.0/docs/stability.md)). Kiln's own boot loader stays opt-in: it is offered only on known boards and asks twice before it installs ([boot loader guide](https://github.com/djvalic/kiln-os/blob/v1.0.0/docs/own-boot-loader.md)).

- **From v1.0.0-rc7:** the list below is everything that changed.
- **From v0.0.61, the last stable release:** this update also brings every change listed under v0.1.0-rc1 and v1.0.0-rc2 to rc7 in [CHANGELOG.md](https://github.com/djvalic/kiln-os/blob/v1.0.0/CHANGELOG.md). The biggest: Return to Flashforge firmware from the touch screen (Settings > System); NetworkManager runs Ethernet and Wi-Fi; a hung printer restarts by itself; bed screw levelling (`BED_LEVEL_SCREWS_TUNE`); the IFS buttons home the printer first; Happy Hare and git submodules for plugins; a rescue kit with every release; and Kiln's own boot loader as an opt-in from the recovery screen. One change you may notice: Kiln OS now uses 252 MiB of memory by default, also on printers with 512 MiB; Settings > System > Extended memory turns the rest on.
- **On the test channel:** a printer on a release candidate is offered v1.0.0 now. To get only stable releases from here on, switch back with `curl -X POST 'http://PRINTER/machine/kiln_os/channel?channel=stable'`. Switching back never downgrades.

- **Network Settings no longer says "Not connected" right after a Wi-Fi join that worked**: after you joined a network on the touch screen, the Wi-Fi line could stay at "Not connected" with no address, although the printer was connected (the network list showed it with a tick, and Fluidd answered on the new address). The screen read the Wi-Fi state from just before the join and was never told to look again. It now reads it after the join, so the network's name and address show at once. The setup wizard's Wi-Fi step had the same fault in its address line; it is fixed too.
- **A wrong Wi-Fi password says so**: when the network refused the password, the touch screen only said that the connection failed ("Connection failed. Check password." in Network Settings, "Connection failed: Connection failed" in the setup wizard), the same as for any other failure. It now says "Wrong password? The network did not accept it." in Network Settings, in the hidden-network dialog and in the setup wizard. Other failures still show their own reason. In every language of the touch screen.
- **The setup wizard no longer disappears when you put filament back into the IFS**: when a filament came out of the IFS during the wizard (for example during the IFS tuning) and you put it back, the touch screen opened the slot editor for the new spool over the wizard, and closing that editor hid the wizard for good: the home screen showed, the wizard could not be reached, and Settings > Printer > Run Setup Wizard did nothing until a restart. While the wizard is open, putting filament into a port no longer opens the slot editor (the wizard's own steps ask for the filament), nothing that closes over the wizard hides it any more, and Run Setup Wizard brings a running wizard back to the front.
- **The setup wizard's IFS tuning copes with a filament that comes out**: when a slot's filament came out of the IFS during the tuning, the step stopped with an error, and on the stock IFS firmware the printer could be left paused although nothing was printing. Putting the filament back fed it in, but the IFS error stayed. The tuning, and the filament step's search for the slot in the toolhead, now keep the toolhead's runout check off while they run (as they already did on the IFS's Klipper firmware); the tuning says "slot N: no filament at the IFS (did it come out?): put it back, then Retry", and saves nothing from the run it broke (before, it could save a wrong feed speed). Putting the filament back clears the error, and Retry tunes again from the start.
- **Kiln's own boot loader is no longer marked experimental**: the recovery screen's buttons are now **Install Kiln's boot loader** and **Update Kiln's boot loader**, without "(experimental)", and the main touch screen's notice names them the same way. Nothing else about it changed: it is still opt-in, offered only on known boards, asks twice and reads every step back, and its pages still say plainly that it has been proven on one printer so far and that a printer which doesn't start after it needs to be opened (J28 USB). On a board that isn't on the list, the recovery screen now also says where to help get it added: the boot loader guide's section "Is my printer one of the known boards?". In English and Russian, like the rest of the recovery screen.
- **Documentation brought up to date with the system**: the setup wizard guide no longer says the vibration step needs numpy that the image lacks (numpy has been in the image for a while) and counts the eleven AD5X steps; the config layout lists `macros/system.cfg` (the System buttons in Fluidd), says the setup wizard's Z offset step checks the centre only rather than meshing, and no longer lists a prime line setting `unretract` that is gone; the HelixScreen notes say Z offset changes from the screen, including baby-steps, are saved; the README and the install guide say the USB-stick install has been done on a printer, and the README gives zMod's licence correctly (Apache-2.0; its Klipper fork is GPL-3.0). The pages on booting, installing, recovery, updates, the plugin API, the web API and what stays the same in 1.x now describe Kiln's own boot loader, Return to Flashforge firmware and v1.0.0 as they are; the three serial console pages agree on measuring the header's voltage before connecting an adapter.
- The boot loader notice's log line now says "the same build as the disk: up to date" when the recovery OS carries the build that is already installed, instead of ending in "unknown".
- Release tooling: when Gitea refuses to create a release right after the tag push (HTTP 500, seen at v1.0.0-rc7), the release script waits and tries again, and uses a release it finds already made for the tag.

## v1.0.0-rc7 (2026-11-22)

- **Fluidd shows files it can't save as read-only** (issue #96): a plugin folder copied into `/data/ad5x/plugins` as root over SSH belongs to root, and Moonraker (user `klipper`) can't change its files. Fluidd still opened them for editing, but a save failed without any message and the file stayed unchanged. Moonraker now lists a file as read-only when it can't write the file or its folder, and a folder when it can't write into it, so Fluidd shows a lock and doesn't offer to save. `chown -R klipper:klipper /data/ad5x/plugins/<name>` makes such a plugin editable. Plugins kept up to date by Moonraker's update manager (the catalog's notify, timelapse, spoolman and happy-hare) are read-only in Fluidd as before, by design.
- **Return to Flashforge firmware puts Flashforge's own boot loader back by default**: on a printer with Kiln's own boot loader, going back used to remove only Kiln's second stage and keep Kiln's small first stage (SPL), unless you ticked "Also put back Flashforge's own boot loader". Now Flashforge's own boot loader goes back whenever the printer's saved copy of it (`boot.img`, on the printer, on the usershare partition or on a Kiln stick) is found: the box is ticked by default, and you can untick it to keep Kiln's SPL. When no saved copy is found, there is no box, and the page says plainly that Flashforge's own boot loader can't be put back because the printer's saved copy wasn't found; Flashforge's firmware works all the same, started by Kiln's SPL. The same goes for a return asked for from the main OS, a stick or over SSH (`ad5x-return-stock --keep-kiln-spl` keeps Kiln's SPL). A return that was stopped, for example by a power cut, goes on with the choice it started with, also one started by an older recovery. Printers with Flashforge's boot loader are not affected. Also in Russian.
- **The touch screen tells you when a boot loader update is waiting**: Kiln's own boot loader is only ever updated by hand on the recovery screen, which most people rarely open. When the printer has Kiln's boot loader and the recovery OS that came with an update carries a newer build of it, the main touch screen now says once: "A boot loader update is ready. To install it: Settings > System > Boot into recovery > Reboot / Power > Update Kiln's boot loader." On a printer that still has Flashforge's boot loader and whose board Kiln's boot loader supports, it says once, from the third start on, that Kiln OS has its own boot loader for this printer, how to install it, and to read the boot loader guide first. Both appear only when the printer is idle (not during the setup wizard, not while printing), close with OK, and don't come back (the update notice only for a newer build). Nothing is installed by them. In every language of the touch screen.
- **Boot into recovery is in every language**: Settings > System > Boot into recovery, its question, its description and its messages were English in every language but English and Russian. They are translated now in all of the touch screen's languages, and the boot loader notices name the row the way your language shows it.
- **The recovery screen no longer offers an older boot loader as an update**: when you go back to an older Kiln release, its recovery OS carries an older build of Kiln's boot loader than the one on the printer, and Reboot / Power used to offer it as "update available" with an Update button. The screen now tells newer from older by the builds' dates: a newer build is offered as before; with an older one the line says "installed, build X (this recovery carries an older build, Y)" and there is no Update button. Going back to the older build is still possible over SSH (`ad5x-bootloader-install --yes`, which says that it is a downgrade); the screen's Update refuses it. Also in Russian.
- **Install Kiln's boot loader no longer needs a file made over SSH**: the recovery screen's Reboot / Power page now offers Install Kiln's boot loader on every printer whose board is on the allowlist and doesn't have Kiln's boot loader yet. Until now it only appeared after `touch /data/ad5x/bootloader-offer.enable` over SSH; that file does nothing now. The install itself is unchanged: two confirmations, and every step is read back.
- **The recovery screen always says which boot loader the printer has** (issue #97): Reboot / Power showed nothing about the boot loader when there was nothing to install or update, which looked the same as the screen failing to read it. It now always has one line, for example "Kiln's boot loader: installed, build Nov 19 2026 - 08:31:00, up to date". It also says when an update is available (the Update button stays below it), when this recovery carries another build that isn't offered, when only Kiln's SPL is there, or that Flashforge's boot loader starts the printer. While the screen is still reading it at start-up it says "reading"; only when it really couldn't be read does it say so, in yellow. The line is for reading only; nothing happens when you tap it. Also in Russian.
- **The recovery screen in Russian no longer mixes in English reasons and update lines**: when Return to Flashforge firmware or Kiln's boot loader can't be done right now, the reason after "Not possible now:" was the tool's English text (for example "busy: start-up-actions"), and the home screen's "Last update" showed the English line of the update log. In Russian both are Russian now. The usual reasons (another job still running, an unfinished return, no Flashforge files, no or too old Kiln OS in slot B, too little free space and a few more) have their own text; any other reason says that a safety check failed and that Logs > This session has the details. The last update says when it was, whether it was installed or failed, and the file's name. In English the screen shows the tools' own text as before.
- **"Run the setup wizard?" is in every language**: the question after a reinstall over Flashforge's firmware was only in English and Russian, so in German and the other languages the screen showed an English question above translated Run and Skip buttons. It is now in all of the touch screen's languages. In Korean and Turkish, the "Cannot calibrate while printing" message (Run during a print) was English too; it is translated now.
- **Clearer Russian in two places**: the "Run the setup wizard?" question now says Flashforge's firmware may have changed the boards' firmware (it read as if the boards themselves had changed), and the recovery screen's last update line no longer depends on the grammatical gender of the update's name.

## v1.0.0-rc6 (2026-11-21)

- **Touch calibration works even when the saved calibration is damaged** (issue #90): with a damaged touch range saved, every tap landed on the top edge, so the touch calibration (from Settings or by holding the screen 10 seconds) could never finish. It now reads the taps with the touch screen's own range, so it always finishes; cancelling it keeps what was there. A saved range far outside what the touch screen can report is ignored at the start, and the touch calibration opens by itself.
- **The boot loader page shows the install's result after the restart**: at the first start through Kiln's boot loader, the recovery screen opened the page while its start-up actions were still running, checked at once, and showed "Not possible now: busy: start-up-actions" with Install greyed, instead of the result. The page now leads with the result: Kiln's boot loader is installed and this start came through it, or it is installed but this start didn't, with what to do. It waits for the start-up actions before it checks, then says "Kiln's boot loader is installed and up to date" with no Install button. Over SSH, `ad5x-bootloader-install` now says `result: already installed (this build)` (exit 0) when the printer already has this build's boot loader, even while another job runs, instead of refusing. Also in Russian.
- **Install Kiln's boot loader no longer calls a first install "stopped part-way"**: with a stock boot loader saved earlier and an empty U-Boot area (as Flashforge's factory reset leaves it), the check said "an earlier install stopped after part of the work", and the screen offered Continue, which skips the two confirmations. It now says "ready to install". An install really cut short (its record says so, or Kiln's SPL or part of its U-Boot is already on the printer) still goes on from where it stopped.
- **Settings and other long pages scroll with a finger drag again; the up/down arrows are easier to hit**: a drag on the rows of a Settings page (Printing, Devices, Safety & Alerts and the others) scrolls it again, and a tap on the arrows at the right edge pages even when the finger slips a little or lands between them.
- Docs: a pinout of the main board connectors, by alexshev86 (PR #92), with where J5 pins 13 and 19 go on the display board.
- Docs: a block diagram of the main board, and the bed weighing board's trigger to the probe input confirmed by a press test, by jolting (PR #93).
- Docs: the README says where to get help: bugs and feature requests as GitHub issues, questions and prints on the Kiln OS Discord.
- **A touch calibration that was converted twice is caught, and the screen asks for a new one**: a calibration made on Kiln's kernel before the settings recorded its units was taken for the stock kernel's units and converted again at the next start, so taps landed far off target or not at all. Kiln now checks the numbers: a calibration already in Kiln's units is kept as it is, and one that can't be right on either kernel (like the twice-converted one) is replaced with the calibration a fresh install starts with, so taps land roughly right, and the touch calibration opens by itself when the screen starts until you have calibrated again (issue #90).
- **A fresh install asks you to calibrate the touch screen at the first start**: the setup wizard now starts with the touch screen's calibration (tap the targets), so screens that read touches differently from the usual ones work too. Before, Kiln came with a ready-made calibration and the step was skipped; on some printers the touch screen then ignored every tap until it was calibrated in the settings, while the recovery screen worked (issue #90). Until you calibrate, taps map the way the recovery screen does. Printers already installed keep their calibration, and updates don't ask. The screen in the browser now also leaves out a calibration that isn't valid.
- **Hold the screen 10 seconds to calibrate the touch screen** (PR #91 by jolting, issue #90): if taps land in the wrong place, hold a finger still anywhere on the screen for 10 seconds and the touch calibration opens. In the setup wizard it goes back to the wizard's own touch calibration step; in Settings > Printer > Run Setup Wizard it ends that run first. An open dialog or the first-run tour is closed first (the tour comes back later). It does nothing on the lock screen, so it can't get past a PIN, or while a "please wait" or abort screen is up. The finger may lift for a moment or slip a little during the hold, but tapping is not a hold. Taps, long presses, scrolling and sliders work as before, but a 10 s hold on the jog pad or a slider opens the calibration too. Nothing happens on the calibration screen itself, and once it has opened, take your finger off the screen for 3 seconds before it can open again.
- **After a reinstall over Flashforge's firmware the touch screen offers the setup wizard**: Return to Flashforge firmware keeps your Kiln settings, and with them the record that the setup wizard was done, so a printer installed again from the install stick went straight to the home screen. Your settings are still kept, but at the first start the screen now asks "Run the setup wizard?", because the stock firmware may have changed the filament, the Z offset or the boards in between. **Run** starts the same wizard as Settings > Printer > Run Setup Wizard (every step can be skipped); **Skip** goes to the home screen and doesn't ask again. Also in Russian. Updates (Fluidd, `.swu`, recovery) never ask, and a printer without Kiln settings from before gets the wizard as a first run, as before.
- **Return to Flashforge firmware can remove Kiln OS's settings and files too**: the page has two new boxes, both off: **Also remove Kiln OS's settings and files** and, under it, **...and the uploaded print files too**. Ticked, Kiln's data on the printer (printer settings with the Z offset and mesh, network, plugins, SSH keys, logs, the screen's settings) is deleted once Flashforge's firmware is back and checked, so a later install of Kiln OS starts fresh with the setup wizard. Both confirmation steps say what is deleted, with its size, and that it can't be undone; the result says what was removed. Kiln's copy of Flashforge's own files, the return's log and (unless the second box is ticked) the print files stay; stock's own files and the usershare partition are never touched. If the return doesn't finish, nothing is deleted. Without the boxes nothing changes: your Kiln settings stay for a later install. Also in Russian.
- **The IFS buttons on the touch screen home the printer first**: after a restart (for example when the setup wizard finishes) the printer is not homed, and Unload on the IFS or Filament screen, the Unload quick button, Eject of the loaded slot and IFS tuning did nothing: the log only said "IFS: home the printer first (G28)". They now home an idle printer first, and the screen says "Homing first..." until it is done; Load homed before too and now shows the same. During a print or a pause the printer never homes by itself, and the message then says so. Typed in the console, `IFS_UNLOAD` and the other IFS commands still only ask you to home first; add `HOME=1` to have them home.
- **Recovery screen in Russian: no more missing letters, sizes and progress in Russian**: the recovery screen's font only had the Russian letters its texts happened to use: Д, Й, Л, М, Т, Ф, Х, Ц, Ч, Щ, Ъ, Ы, Ь, Ю, Я, Ё and ъ were missing, so any Russian text with them (`МБ`, for example) showed empty boxes. Its font now has the whole Russian alphabet (about 5.5 KB more). Sizes on the update, USB and restore pages show Russian units (`61 МБ`, `922.0 ГБ`), and the line under the progress bar of Return to Flashforge firmware and of the boot loader install now follows the screen language (for example «Шаг 4: запись ядра стоковой прошивки в kernel2 (p3)»). The log below it and the log files stay English.
- **Kiln's boot loader can be updated from the recovery screen**: on a printer that already has Kiln's own boot loader from an earlier release, Reboot / Power now shows **Update Kiln's boot loader**, so its fixes no longer need SSH. The page checks first, shows the build on the printer and the one after the update, asks twice with the same risk note as the install, and shows the result after the restart; if the power goes off during it, Continue finishes it. The button only ever updates: it can't install Kiln's boot loader over Flashforge's, and it isn't shown when the boot loader is already this release's. Also in Russian.
- **Install Kiln's boot loader shows up again on the recovery screen**: the recovery screen only read the boot loader details after it had run something (an update, a check, a backup), so right after starting the recovery OS the button under Reboot / Power was missing, even with `/data/ad5x/bootloader-offer.enable` in place. It now reads them as it starts.
- **The install stick says how to try again**: when an earlier install switched to Kiln OS but Kiln OS never finished starting, the stick refuses to install again (so it can't loop), but its screen only said "This printer can't be installed this way" and never mentioned the way out. It now says "An earlier install didn't finish starting" and how to try again: put an empty file named `ad5x-install-retry` next to `flashforge_init.sh` on the stick and switch the printer off and on. When the printer has to restart once before it can be installed (a Flashforge update waiting, for example), the screen now says that too instead of "can't be installed this way". The other refusals stay as before. The install guide and the stick's `README.txt` have a short "Nothing happened?" list: a FAT32 stick, the files in its top folder, no other USB drive plugged in, no `AD5X-*.tgz` on the stick (issue #90).

## v1.0.0-rc5 (2026-11-20)

- **A wrong IFS slot on record no longer sends the IFS after the wrong lane**: when Kiln started with filament in the toolhead but no slot on record, it took the slot the IFS pointed at as the one in the toolhead. That was only a guess, and on a fresh install over stock it was wrong: the setup wizard's IFS step then pulled slot 1 for a minute while slot 2's filament was in the toolhead, and stopped with "filament still in the toolhead". The wrong record even stayed through Return to Flashforge firmware and a new install. Now such a slot counts as a guess: the setup wizard finds the slot in the toolhead instead of trusting it, a print that starts with that slot loads it fresh first, and when pulling that slot back doesn't clear the toolhead, Kiln stops, records no slot as loaded, and says the slot was only a guess (Find the slot in the toolhead, or name it). A right guess works as before. Return to Flashforge firmware and the installer also forget which IFS slot Kiln last had in the toolhead, because the stock firmware loads and unloads on its own in between; all your other Kiln settings are kept. For developers: `printer.ifs.loaded_source` (`kiln`, `user`, `adopted`, or empty; plugin API 1.9).
- **Long screens show that something is happening**: "Updating the boards" at the first start (and after an update with new board firmware) now says which board is being written with its percentage ("Writing the toolhead board: 63%"), fills a bar, counts the elapsed time and turns a ring around its badge, and says it usually takes 1 to 2 minutes; before, it was one still picture for up to two minutes. The install stick's "Installing, step n of 6" screens turn a ring around the step number (a new picture about once a second) and say how long the step usually takes (step 2 up to 6 minutes with the eMMC copy to the stick). The recovery screen's Installing Kiln OS page and its other long jobs show the elapsed time next to the spinner. The final screens ("Done, restarting", "Switch off and on", failures) stay still as before, and none of this can slow down or stop the flashing or the install.
- **Joining a saved Wi-Fi network on the touch screen works the first time**: when you join a network the printer already has saved (one brought over from stock's screen, or one joined before), the screen now updates that saved network with the password you type and joins it. Before, the first try was refused ("stale/malformed saved profile" in `helixscreen.log`), and the screen deleted the network and saved it anew, which took about 12 s longer and left an old DHCP lease file behind. The network is now joined automatically at every start, and its password is written to `/data/ad5x/wpa_supplicant.conf` with its `disabled=1` taken out. A join that fails (a wrong password), or that you cancel by tapping another network, leaves the saved network as it was, so the printer still rejoins it with its old password after a restart. A join that takes longer than 30 s is waited for, and when it does join, the new password is the one kept. Lease files of networks no longer saved are deleted at the start.
- **Wi-Fi networks brought over from stock's screen no longer count as networks to join at the start**: stock saves its networks as "don't join automatically" (`disabled=1`) until one is joined, and Kiln keeps them that way after a fresh install. The start now counts them as such: `wifi.log` says, for example, "1 saved network(s), 0 to join automatically" and no longer waits a minute and reports "not joined after 60 s", and without an Ethernet cable the network safety net no longer switches to the old way (restarting the touch screen) 2 minutes after the first start while you are still in the setup wizard. `network.log` says why it stayed ("0 to join automatically").

- **The install stick restarts the printer by itself**: after "Done, restarting" the printer stayed on that screen and dropped off the network until it was switched off by hand. Stock's start-up ignores a normal restart while the stick's installer runs, because the installer runs inside it. The installer now forces the restart after 10 s (`reboot -f`, the same as stock's own updater, then the kernel's sysrq trigger), each only after the boot flag was written and read back. Over SSH with `--reboot` the normal restart works, so the installer waits a minute before it forces anything and doesn't cut stock's own shutdown short. If the printer is still on about 20 s later, the screen says "Switch off and on" in large text: take out the USB stick, then switch the printer off and on; that is safe then. The done screen now says "Take out the USB stick now" in large text too.
- **The recovery screen shows the install at the first start**: when the recovery OS installs the main system at its first start after the install stick, or an update the main OS staged, the touch screen now shows "Installing Kiln OS", step n of 3 (unpacking and checking, writing with a percentage, restarting), and a large "Don't switch the printer off", in English and Russian. Before, it showed its home screen for minutes as if nothing was happening. If the install fails, it says so, with the reason in Logs > Updates. If the recovery OS then goes on with the next update (another file in the update folder, or a USB stick), the screen shows that one's progress and "Don't switch the printer off" again instead of the old failure. A failure still on the screen no longer keeps an update you upload from the browser from showing.
- **The install stick no longer refuses a printer whose earlier install finished**: the install state stayed `flag-set` after a successful install, so a printer put back on stock any way other than Return to Flashforge firmware got "Not installed: an earlier install already switched to Kiln OS". The main OS now marks the install `done` at its first complete start, and the stick accepts that. It still refuses when Kiln OS never finished starting (no install loop).
- **Docs**: a page comparing Kiln OS with zMod, `docs/zmod-and-kiln-os.md` (PR #86 by jolting); the README now says whether other printers are supported (issue #87).
- **Kiln's own boot loader can no longer write its boot records past their space** (issue #83): U-Boot keeps a short record of failed starts in one 512-byte sector, and it now checks every line fits before writing it; a line that wouldn't fit is left out instead, so the record always stays readable. Nothing changes for the records it writes today.
- **The setup wizard finds the slot left in the toolhead**: on a fresh install the last print's filament is usually still in the toolhead, and Kiln doesn't know which slot it came from. The wizard's IFS step guessed the first slot with filament on its spool, pulled that lane for a minute and stopped with "filament still in the toolhead". Now it cuts the filament and first pulls it back with the extruder alone. If that already clears the toolhead sensor, pulling a slot can't show which one it is on that printer, so the filament goes back and the screen asks you to pick the slot (by its colour); nothing is loaded into the tube until you do. Otherwise it pulls each slot with filament back a few cm, one at a time, feeds each wrong one back to where it was, checks the right one by feeding it back to the sensor, and then unloads it the normal way. When no slot clears the sensor, the step says to pull the filament out by hand and Retry. If the search is stopped (Abort) or fails after the filament has left the toolhead sensor, the filament is left in the tube above the toolhead; Kiln remembers that, also across a restart, and refuses to load, unload or tune until you say which slot it is from (it then pulls that slot back; the message names the slot when the search knew it) or that you pulled it out by hand. Unload on the screen and `IFS_SET_CHANNEL` with a slot number no longer lift that block without moving anything, so the next load can't run into the filament left in the tube; the screen's Unload now says what to do instead of retracting the extruder for nothing. An Abort right as the search starts now stops it too. The same command works on its own in the console: `IFS_FIND_HEAD_SLOT` (`SLOT=n` names the slot instead).
- **Filament the IFS doesn't feed still prints the Z offset patch**: with a hand-fed strand, or no slot with filament at the IFS, the Z offset step prints with what is in the toolhead as before (or choose "keep" in the Filament step); it no longer tries to find a slot for it.
- **A restart after a stopped slot search no longer records the wrong slot as loaded**: the IFS then still has the last slot it tried selected, and Kiln's startup check took that one for the loaded slot.
- **An abort while the nozzle heats for an IFS unload or swap stops before the cut**, and an error inside one now always switches the runout sensor back on and puts the printer's state back, as a failed IFS move already did.
- **An IFS unload or colour change that stops halfway no longer loads into the old filament**: when an unload (Unload on the screen, `IFS_UNLOAD`, or the first half of a colour change) failed or was stopped after the filament had left the toolhead, Kiln still counted that slot as loaded. The next colour change then saw an empty toolhead, skipped pulling that slot back, and fed the new filament into the old one left in the tube. Now Kiln records nothing as loaded in that case and refuses to load, unload, tune or resume an interrupted print until the old filament is out: the message names the slot, `IFS_FIND_HEAD_SLOT SLOT=n` pulls it back, and `IFS_SET_CHANNEL CHANNEL=0` says you pulled it out by hand. If the filament is still in the toolhead, the slot stays loaded as before.
- **New wizard step: Filament**, before the IFS tuning: the touch screen lists the four IFS slots, which have filament and which are empty, with a material picker for each slot with filament (PLA, PLA-CF, SILK, TPU, ABS, PETG, PETG-CF or Unknown), and asks which slot is in the toolhead: Auto (the printer finds it as above), a slot, None, or "use the filament in the toolhead as it is" (for a hand-fed strand). Start sends your choices and shows the result line afterwards. When the printer can't tell the slot, the page asks "Which slot is in the toolhead?" with a button per slot showing its material and spool colour, and "I pulled it out by hand"; this also works from the IFS and Z offset pages. When a strand of an unknown slot is left in the tube, the Filament page says to name the slot first. The Z offset step then knows what it prints with.
- **The Z offset test patch prints at the right temperatures for the loaded material**: it used PLA's 220/60 C when no slot had a material set, which on a fresh install is always, so a PETG spool printed the patch at 220 C without a word. The patch now uses the material of the slot it prints with (PETG 240/70), loads the slot that was found in the toolhead, and tells the screen which slot, material and temperatures it will use before it heats (also before the search for the slot in the toolhead heats the nozzle, then again with the slot it found), and when they are only a guess. The Z offset page shows that plan as soon as the step starts, for example `Slot 2, PETG, 240/70 °C`, and says plainly when the material is unknown and PLA's temperatures are used, so you can Abort and set it first.
- **"Remove the test print from the bed"**: after the Z offset is saved, the wizard now waits until you confirm the test patch is off the bed: the Z offset page shows "Remove the test print from the bed" with a Done button. Before, it went straight on, and the bed soak step probed the bed with the patch still on it. When a Z offset test fails or is aborted after it printed, the page reminds you to clear the bed before Retry, with a Done button. For developers: one `accept` no longer ends the Z offset step; the first keeps the offset, a second (`prompt` `clear_bed`) says the bed is clear, and `accept` also clears that prompt after a Z offset step that failed or was aborted (`docs/api.md`).
- **The wizard screen shows what a running step is doing**: every setup step now shows the current action in words (Homing, Heating, Cleaning the nozzle, Probing the bed, Printing test patch 2, Finding the slot in the toolhead, Loading slot 2, ...), the nozzle and bed temperatures now and their targets, updated every second, and the time since the step started, above and below the old status line and progress bar. Before, a long step showed one line and a thin bar. When no slot clears the toolhead, the page says to cut the filament and pull it out by hand before Retry. These texts are in English and Russian. For developers: `printer.ad5x_setup` has `action`, `action_arg`, `step_started`, `prompt`, `filament` and `zoffset_plan`, `SETUP_WIZARD_STEP STEP=filament` takes `MATERIAL_<n>=` and `HEAD=`, and the plugin API is now 1.9 (`docs/setup-wizard.md`, `docs/plugin-api.md`).
- **The wizard's IFS step keeps a known slot for the unload measurement**: with a slot Kiln knows in the toolhead, the step no longer unloads it before the tuning, so the tuning measures the unload length again, as it was meant to.
- **Russian wording fixes on the touch screen**: stock firmware is «стоковая прошивка» everywhere (the recovery screen said «родная»); the Return to Flashforge firmware dialog in Settings > System now names the recovery screen's button as it reads (Return to Flashforge, «Вернуть Flashforge»), in English too; Extended memory's prompt says «Перезагрузить сейчас?» and its notice now also says, in Russian, that it is off by default. The recovery screen's boot loader install page, and its auto-install failure and Return to Flashforge printer.cfg lines, are now in Russian too (they were English only).
- **Recovery screen in Russian, more polish**: the Return to Flashforge page now says in Russian where Flashforge's files come from (for example «пакет обновления Flashforge AD5X-….tgz»), what the printer ends with, and how many printer.cfg lines it switches off; these lines were in English. Its button «Сохранить на USB» is no longer cut off, and the «Вернуть и стоковый загрузчик Flashforge» box is no longer hidden below the page. The result after a return or a boot loader install is shown in the screen's language instead of the tool's English line. The update list marks a file already on the printer «(на принтере)», backup sets show «разделов: 7», the home tile reads «Стоковая прошивка» on two lines instead of running into the edges, and the reboot dialogs read more naturally.
- **Kiln's own boot loader no longer reads a wrong eFuse word before setting up memory**: the SPL read an eFuse word at the wrong address and, if two of its bits were set, would have switched the memory chip's termination (ODT) and auto self-refresh off. Neither Flashforge's boot loader nor Ingenic's does this, and the word it meant holds check bits there, not settings. On the printers tested so far those bits read 0, so nothing changes on them; memory is now always set up from the memory table, as stock does.
- **Settings > About names the processor** (PR #84 by jolting): a new row, for example `Processor: X2600E, 256 MiB DDR3, SoC ID 0x18000, core 0.0`, so a bug report can say which board it came from. On the opt-in 7.3 kernel the processor variant is read from the chip's eFuse, read-only; the chip's serial number in the eFuse is not shown. On the default 6.6 kernel the row reads `X2600, 256 MiB, variant unknown, core 0.0`. The words follow the screen language, like the eMMC row.
- **Settings > About names the eMMC** (PR #85 by jolting): a new row, for example `eMMC: A31M8C (maker 0xEC), PRV 0x30, 58.2 GiB`, so a bug report can say which eMMC part the printer has (AD5X boards come with different ones). It works on every kernel and is hidden when there is no eMMC. "maker" and the size unit follow the screen language (Russian: `производитель`, `ГБ`).
- **`ad5x-kernel status` misread the recovery OS's notes**: after **Boot main OS** in the recovery OS, the kernel history ends with a line like `recovery OS: U-Boot's last fallback was: ...`, and `ad5x-kernel status` showed it as `last failed start: last on slot U-Boot's: ...`. It now shows that line as it is and reads the last start record before it.
- **The network runs on NetworkManager** (ported from PR #53 by jolting): in the main OS, NetworkManager now runs Ethernet and Wi-Fi, and the touch screen joins networks through it. Your settings stay where they were and are read the same way: `/data/ad5x/network.conf` (Ethernet, DHCP or static, stock's MAC) and `/data/ad5x/wpa_supplicant.conf` (saved Wi-Fi networks) are turned into NetworkManager's connections at every start, and a network you join, change or forget on the screen is written back into `wpa_supplicant.conf` right away, keeping your own lines. So the recovery OS, an older release and the old way below see the same networks. `/data/ad5x/wifi.disable` still keeps Wi-Fi off (issue #44), power saving stays off (issue #37), and the Wi-Fi passwords stay private (issue #31). WEP and enterprise (802.1X) networks aren't used by NetworkManager: they stay in the file, and the old way still joins them. The recovery OS doesn't change: it keeps `wpa_supplicant` and `udhcpc`.
- **A way back for the network, on its own and by hand**: if NetworkManager isn't running 30 s after the start, or no interface has an IPv4 address after 120 s while an Ethernet cable is in or a Wi-Fi network to join automatically is saved, the printer switches to the old way (`wpa_supplicant` and `udhcpc`, as in rc3) in the same start, and restarts the touch screen. If the old way then has a network, it stays for later starts too (`/data/ad5x/network-legacy.auto`, which says why; delete it to try NetworkManager again). To choose the old way yourself: `touch /data/ad5x/network-legacy` and restart. `printer_data/logs/network.log` (in Fluidd) says which way each start took and why. Details: `docs/network.md`.
- **Return to Flashforge firmware cleans up zMod leftovers in stock's printer.cfg**: on a printer that had zMod, stock's own `printer.cfg` can still name zMod's files (`[include ./mod/display_off.cfg]`, `./mod_data/plugins.cfg`, `./mod_data/user.cfg`) after zMod's folder is gone. Stock's Klipper then stops at start: the screen shows 0 °C for nozzle and bed and the IFS can't be used. The return page now lists such lines ("Flashforge's printer.cfg: ...") and the return turns them into comments (`#kiln-off ...`). Only lines whose file is missing, or zMod's lines when zMod is gone, are changed; your other settings and the `SAVE_CONFIG` block stay as they are, and the old file is kept as `printer.cfg.before-kiln-return`. Settings kept in zMod's `user.cfg` no longer apply; copy what you need into `printer.cfg`. If `printer.cfg` can't be changed (for example a full or damaged data partition), the return still finishes and leaves the file exactly as it was: the screen says "Flashforge's printer.cfg couldn't be changed" and the log lists the lines to remove yourself if stock's Klipper doesn't start. A later run of the return tries again.
- **The copy of Flashforge's boot loader is harder to lose**: the second copy of the stock files on the usershare partition (`kiln-stock-backup`) no longer drops its `boot.img` (this printer's own boot loader from before Kiln's) when a newer copy has none, for example after the data partition was wiped. That copy now writes only inside `kiln-stock-backup`, and Flashforge's files on usershare are never touched. Return to Flashforge firmware now finds `boot.img` in `/data/ad5x/stock`, then in the usershare copy, then on a USB stick, and when you keep Kiln's boot loader it also copies `boot.img` to usershare. If that copy fails or is cut short by a power cut, the return still finishes and a later run copies it. The usershare copy is made next to the old one; when there is no room for both, the old copy's big files are removed first, but never when it holds the only good `boot.img`. Installing Kiln's boot loader now checks there is room for that copy before it writes anything, instead of stopping at its first step. Installing or upgrading Kiln's boot loader after a wipe of the data partition takes `boot.img` back from usershare or a USB stick (after the same checks), instead of refusing.
- **The boot loader checks find `boot.img` after a wipe of the data partition too**: on a printer that already has Kiln's boot loader, `ad5x-bootloader-install --offer` (the recovery OS's `ad5x-status --slots`) and `--fingerprint` only looked for `boot.img` in `/data/ad5x/stock`. After a wipe they never reported a newer Kiln boot loader as an upgrade (`bootloader_upgrade=no`), and `--fingerprint` stopped with "no saved boot.img". They now also look in the usershare copy (`kiln-stock-backup`) and on a USB stick that is already plugged in, with the same checks as the install, and only read them.

## v1.0.0-rc4 (2026-11-18)

- **A bed tare could fail at random with "bad H7 reply"**: the weighing board sometimes sends its reading in two pieces, and Kiln read the reply as soon as "ok" had arrived, before the number. A tare at print start, before a mesh or a bed screws run could then stop with `ad5x_weight: bad H7 reply: 'command H7 ok. 8'` (seen once on my printer). Kiln now waits for the end of the line.
- **Bed screw levelling** (issue #69, asked for by GreatSunJester): `BED_LEVEL_SCREWS_TUNE`, with zMod's name and parameters, heats the bed to 80 and the nozzle to 130 (`BED_TEMP=`, `EXTRUDER_TEMP=`; 0 leaves that heater off), homes if needed, probes over each of the four bed screws (after one touch at the front-left screw that isn't counted, with the strain gauges zeroed right there) and says how far to turn each one to match the front-left screw (`01:20` = one turn and 20 minutes, CW or CCW). The nozzle then waits over the bed centre 50 mm up, and the heaters stay on so you can turn the screws and run it again. When the screws are done, make a new mesh (`AUTO_FULL_BED_LEVEL`). `SCREWS_TILT_CALCULATE` works on its own too (no heating; it zeroes the gauges and makes the uncounted first touch the same way), and HelixScreen's Screws Tilt screen and Fluidd now show up and work with it. The screw points and thread are zMod's (CW-M3); if turning as shown makes the bed worse, set `screw_thread: CCW-M3` under `[screws_tilt_adjust]` in `local.cfg`. Needs a printer check: that the nozzle sits over each screw.

- **The whole eMMC as a USB disk from a computer** (PR #75 by jolting, issue #68): with the printer in USB boot mode on J28, `u-boot/tools/ad5x_usbboot.py run-uboot spl-usb2.bin u-boot.bin` starts Kiln's SPL and U-Boot from the computer, which then offers the printer's whole eMMC as a USB disk to back up, restore or repair it, with nothing working on the eMMC. The start itself writes nothing (`u-boot/USB-BOOT.md`).
- **Ethernet in Kiln's U-Boot** (PR #77 by jolting): at the U-Boot prompt `dhcp`, `ping`, `wget` and `hash -v sha256` work, with the printer's own network address from usershare. A normal start doesn't touch the network hardware at all.
- **eMMC repair from a PC over USB** (PR #78 by jolting): `tools/ad5x_emmc_repair.py` checks, backs up and restores the printer's eMMC over J28 (`docs/emmc-repair.md`). The first MiB is built from the printer's own saved `boot.img`, so the boot loader installer and Return to Flashforge firmware keep working afterwards. Installing Kiln's boot loader this way needs `--install-boot-loader`, `/data` is kept unless `--new-data`, and nothing is written while any part of the eMMC is mounted on the PC.
- **Network rescue for a printer only USBCloner reaches** (PR #78 by jolting): one 1 MiB file written with USBCloner makes Kiln's U-Boot fetch the rest of the eMMC from a computer and check and write every piece (`tools/ad5x_emmc_image.py --rescue`, with `--keep-usershare` and `--keep-data`). It tries three times at most, then starts as usual; `ad5x_rescue clear` at the U-Boot prompt, or installing or upgrading Kiln's boot loader, removes a leftover record.
- **U-Boot's console over the network** (PR #79 by jolting): `echo <your computer's IP> > /data/ad5x/netconsole` sends Kiln's U-Boot console to that computer at every start (`tools/ad5x_netconsole.py`). Output only; keys from the network need `/data/ad5x/netconsole-input` as well and come only from that one address. Nothing of it is kept in U-Boot's settings.
- **A rescue kit with each release** (PR #80 by jolting): `kiln-os-VERSION-rescue.zip` holds the PC tools and the files that start Kiln's U-Boot over USB, to check, back up and repair a printer's eMMC when nothing on it starts.
- **Switch the IFS between Flashforge's firmware and Klipper's from the touch screen** (PR #41 by jolting): Settings > Devices > IFS firmware, or `POST /machine/kiln_os/ifs_firmware`. The switch to Klipper must first be turned on by the owner (`touch /data/ad5x/ifs-switch.enable` over SSH; an existing `ifs-klipper.enable` counts too). Going back to stock works for everyone and uses Flashforge's `ifs.hex` from the printer's own backup, md5 checked. Refused during a print. Klipper stops for 1 to 4 minutes while the root agent writes the firmware in the background, and reboots or updates asked for meanwhile are refused at once. Every IFS image is checked before anything is sent, and `ad5x-mcu flash-ifs stock` does the same over SSH.
- **HelixScreen on DRM, opt-in on the 7.3 kernel, and the browser screen view on DRM** (PR #61 by jolting): create `/data/ad5x/helixscreen.drm` and restart HelixScreen (`/etc/init.d/S70helixscreen restart`, or reboot) to have the touch screen draw through the kernel's display driver (DRM) instead of `/dev/fb0`; off by default, and nothing changes on the 6.6 and stock kernels. `/screen/` and Fluidd's Screen camera now show the picture the display shows on 7.3 with either backend. The screen stream no longer keeps DRM control after it starts, which would have stopped HelixScreen on DRM from drawing and the screen from blanking on 7.3.
- **Return to Flashforge firmware warns about a generated usershare**: when usershare was made by `ad5x_usershare.py` (no factory data), the return says so before it starts.

- **Kiln's own boot loader sets the eMMC pins to 1.8 V on every start** (issue #68, found by jolting): the printer's eMMC runs its signals at 1.8 V. The chip's boot ROM sets its eMMC pins to that only when it starts from the eMMC, not in USB boot mode, so after a start over USB (J28) the pins were at 3.3 V: the eMMC still answered, but reads were unreliable and U-Boot couldn't read it at all. jolting measured it on printer 2: at 3.3 V only 4 of the 8 sample points read, at 1.8 V all 8. Kiln's SPL now sets 1.8 V itself before it touches the eMMC, U-Boot checks again before it reads, and each prints a line on the serial console when it had to change it. A normal start from the eMMC finds it set already and prints nothing.
- **U-Boot reads and writes the eMMC by DMA** (PR #81 by jolting): with U-Boot's network console on, reads of the eMMC sometimes came back with one wrong word while the bus check still passed, so a kernel could fail its checks and the printer fall back to the SPL's own start (4 of 20 reads wrong on jolting's printer). U-Boot now moves eMMC data by the controller's ADMA2, as Ingenic's driver and Linux do: 0 of 54 reads wrong, at the same speed.
- **Kiln's own boot loader reads more eMMC chips, and says why when it can't** (issue #68): eMMC chips differ between AD5X printers. When a read fails, Kiln's SPL now moves the eMMC sample point to the middle of its window and reads again, for any read and not only the first. If that fails too, it starts the eMMC again at the slow 400 kHz setting and boots that way (about 2 minutes slower). Started over USB (J28), it sets the eMMC clock the way the boot ROM does on a normal start before its first read. Each failed read prints which step failed and the eMMC controller's status on the serial console, and "can't read 0xA400" is now told apart from "no U-Boot at 0xA400".
- **The right delay-loop value for the X2600E** (issue #68): Kiln's SPL and U-Boot now give the kernel `lpj=11476992` on printers with the 256 MiB X2600E chip (measured by jolting there, and what Flashforge's 2025 boot loader passes) and keep `lpj=11935744` on the X2600H.
- **Boot loader build check matches memory tables by chip** (PR #74 by jolting): `check_first_mib.py` now compares Kiln's memory tables with the stock SPL's by DDR ID instead of by name. Printers with Flashforge's November 2025 boot loader are still refused.

- **Upgrading Kiln's own boot loader**: `ad5x-bootloader-install` (recovery OS) now also upgrades a Kiln boot loader of another build, from an earlier install or the bench tools, to the one the recovery OS carries. It writes the new SPL first, then U-Boot up to the old one's end, keeps U-Boot's settings and records, and saves the old first MiB in `/data/ad5x/bootloader/before-upgrade.img`. `--status` shows both builds, and `--offer` adds `bootloader_upgrade=yes|no`. Before this it refused with "updating it isn't supported yet".
- **Extended memory with an older Kiln boot loader**: a printer started by a Kiln U-Boot from before the memory mode (such as the rc3 opt-in boot loader) can't switch modes until the boot loader is upgraded. `ad5x-memory status` says `bootloader_update_needed=1` instead of asking for a restart, Kiln's API adds `bootloader_update_needed` and no longer offers a restart or the notice, and the touch screen's Extended memory row says "Needs a boot loader update to take effect." The switch can still be set and counts after the upgrade.

- **Reboot and Shutdown on the touch screen ask only what you tapped**: under Advanced > Power, Reboot now asks "Restart the printer?" (Restart or Cancel) and Shutdown asks "Shut down the printer?" (Shutdown or Cancel), instead of both opening the same dialog with both choices. Both still go through Kiln's update agent, which refuses while a print runs and says why, and a short message now says when the printer accepted. The home screen's power tile keeps the dialog with both choices.
- **Extended memory, for printers with 512 MiB** (issue #68): every AD5X now runs the same: Kiln OS uses the low 252 MiB of memory by default, also on printers that have 512 MiB. On a printer with 512 MiB you can switch **Extended memory** on under Settings > System on the touch screen (or `KILN_MEMORY_MODE ENABLE=1` in the console, `POST /machine/kiln_os/memory?enable=true`, or `ad5x-memory extended on` over SSH) to use all of it from the next start. It isn't needed, it is off by default, and it stays as you set it across restarts and updates. **Printers with 512 MiB that run v1.0.0-rc3 used all of it until now; after this update they run in standard memory until you switch Extended memory on.** A one-time notice under the touch screen's bell (and in Fluidd and Mainsail's announcements) says so on those printers. The first start with Extended memory tests the upper 256 MiB once (a few seconds); if that test finds a fault, or a start with Extended memory doesn't finish, the printer switches it off by itself and starts in standard memory, and the touch screen says why. The recovery OS always runs in standard memory. With Kiln's own boot loader, U-Boot follows the same switch and counts a failed start with Extended memory as one of its tries. For developers: Kiln's kernels get `ad5x.ram=256|512 ad5x.memmode=standard|extended` on the command line, `/run/ad5x-memory.conf` has `HW_MEM_MIB` and `MEM_MODE`, the 6.6 kernel has `/proc/<pid>/pagemap` for the memory test, and the Kiln API is now 1.8 (`GET`/`POST /machine/kiln_os/memory`, `POST /machine/kiln_os/memory_notice_seen`, feature `memory_mode`; `docs/api.md`). The boot loader installer and Return to Flashforge firmware still recognise an X2600H in standard memory as an X2600H. `docs/memory.md` has the details.
- **The update agent clears a leftover "Return to Flashforge firmware" request at its start**, as it already did for the other requests.
- **No more "Overcurrent change detected" flood on the 7.3 kernel** (issue #82, reported by alexshev86): on the opt-in 7.3 kernel the USB port on the board's J28 footprint (the chip's USB boot connector, which has no power switch) reported a false overcurrent many times a second, with or without anything connected, filling the kernel log and rotating the system log about every 90 seconds. The port could also stay switched off, so a USB device plugged in there wasn't reachable. Its overcurrent detection is now off, as on the other USB port and in the stock firmware.
- **Kiln's own boot loader works on both AD5X chips** (PR #74 by jolting, issue #68): jolting found that the AD5X ships with two versions of its X2600 chip: the X2600H with 512 MiB of DDR3L memory and the X2600E with 256 MiB of DDR3, and that you can't tell which one a printer has from the outside. Kiln's SPL now reads the chip type from the chip's eFuse at power-on and sets up the memory for it, so one boot loader image works on both. Anything it can't read or doesn't expect gets the X2600H settings, exactly as before. On a 256 MiB printer neither the SPL nor U-Boot tells the kernel about a second memory bank it doesn't have. If the very first eMMC read fails its data check, the SPL tries once more with a different read timing (jolting's X2600E needed it over USB); printers that read fine see no change. The serial console says which chip and memory table it used (`SPL: SoC ID 38200 (variant 3), DDR ID 84`). Because it has not yet started from an X2600E's eMMC, the installer offers it on X2600E printers only over SSH with `--unsupported-board`, at your own risk, never on the touch screen.
- **The boot loader installer checks the chip** (issue #68): Install Kiln's boot loader now tells the chip from the memory size: an X2600H goes on as before, an X2600E only over SSH with `--unsupported-board` and the typed confirmation, and a printer where it can't tell is refused even with `--unsupported-board`, before anything is asked or written. The board fingerprint finds the memory tables by name, so printers with Flashforge's November 2025 boot loader (build 00437, on both chips) get a correct fingerprint, and it now shows the chip and the memory size. Return to Flashforge firmware can put Flashforge's own boot loader back on those printers too. The first install writes the chip and memory size into the install log.
- **Kiln OS on printers with 256 MiB of memory** (issue #68): Kiln OS now sets itself up at each start for the memory the printer has. On every printer the RAM folders `/tmp`, `/run` and `/dev/shm` have a size limit, so one of them filling up can't take the memory Klipper needs, and Moonraker keeps uploads on the data partition while they arrive instead of in RAM. When memory runs out, the camera is stopped first and Klipper last, so a print keeps going. On printers with less than about 300 MB, Kiln OS also adds 64 MiB of compressed swap in RAM (zram) and the camera uses fewer buffers. The recovery OS unpacks updates on the data partition instead of in RAM when there is room. Both kernels now report memory pressure in `/proc/pressure`. `docs/memory.md` has the details.
- **16 MiB more memory for Kiln OS, and leaner kernels** (issue #68): Kiln's 6.6 and 7.3 kernels now get the low 252 MiB of memory instead of the 236 MiB the stock firmware gives its own kernel, which kept 16 MiB back for Ingenic media drivers that Kiln OS doesn't use. This works the same with Flashforge's boot loader and with Kiln's own; the stock kernel still gets its own settings. The kernel crash log moved to the top of that area and shrank to 256 KiB, so the stock kernel's start on the way to Kiln's no longer overwrites it. Both kernels no longer load modules (nothing used them), carry only the USB webcam media drivers, and keep a smaller log buffer and display memory area; the 7.3 kernel also drops io_uring and its full symbol table, and uses about 1.5 MiB less memory.
- **Less memory for Moonraker and the touch screen, and Klipper kept in RAM** (issue #68): Moonraker and the touch screen now use at most two glibc memory pools instead of one per thread, which saves a few MiB. Moonraker no longer loads its D-Bus library or tries to connect when the system has no D-Bus (the "Unable to Connect to D-Bus" line in moonraker.log is gone), and the unused cron service is no longer in the system. Klipper now locks its memory in RAM, so memory pressure (and the compressed swap on 256 MiB printers) can't slow it down mid-print; the klippy.log line `ad5x_mlock:` says whether it worked. `touch /data/ad5x/klipper-mlock.disable` turns it off at Klipper's next start.
- **Kiln's own boot loader: a printer with nothing left to start waits in USB boot mode by itself** (thanks to alexshev86's tests 1 and 4, issue #68): alexshev86 found that with the SPL's header zeroed the chip goes into USB boot mode by itself (test 1), but with both kernel slots' headers zeroed Flashforge's SPL just hangs, and only a K4 short gets the chip into USB mode (test 4). Kiln's SPL no longer stops in that case: when its four tries (U-Boot, then each kernel slot) start nothing, it asks the chip's boot ROM for its USB mode, the same request as the soft entry alexshev86 found, and restarts into it. The printer then shows up on the white J28 USB connector as `a108:eaef`, ready for a restore with USBCloner, without K4. The serial console says `nothing started after 4 attempts ...: boot ROM USB mode (J28)`. Switching the power off and on still tries a normal start from the eMMC first (the request doesn't survive a power cut), and goes back to USB mode after the four tries if still nothing starts. If the boot ROM ever ignores the request and starts from the eMMC anyway, the SPL stops on that start, as it did before. This only matters on printers with Kiln's own boot loader installed; `docs/own-boot-loader.md` ("If nothing starts") has the details.

## v1.0.0-rc3 (2026-11-16)

- **Safer boot loader writes, and boards restored over USB recognised** (thanks to alexshev86's broken-SPL test, issue #68): alexshev86 zeroed the SPL's header sector on his AD5X on purpose and found that the boot ROM then goes into USB boot mode by itself, with no K4 short, and that the board comes back with Ingenic's USBCloner over J28 writing its own first MiB back. Kiln OS now uses that: the installer, Return to Flashforge firmware (with Flashforge's boot loader) and the bench tool `ad5x-spl-flash` zero the SPL's header sector first, write the rest of the SPL and the length, and write the header sector last, each read back. A power cut at any moment of that write leaves the old SPL, the new SPL, or no SPL at all (USB boot mode), never a header in front of half an SPL, which would start a broken SPL and need the printer opened and K4 shorted. Two things from his restored board are handled too: USBCloner writes its DDR type into 4 bytes of the SPL header (0x4480) that no SPL reads, which changed the board fingerprint, so the fingerprint now reads those bytes as zeros (the known boards' fingerprints stay the same, and the snippet in `docs/own-boot-loader.md` is updated); and his board keeps its GPT's partition entries at sector 32 rather than 2, which made `ad5x-restore boot`, the installer and Return to Flashforge firmware refuse its own saved first MiB. They now read where the entries are from the GPT header, check both GPT checksums, and accept entries that end before the SPL. `docs/own-boot-loader.md` has his proven USB restore steps.
- **One bed mesh and one prime line per print, also with KAMP** (issue #73): a slicer start G-code written for KAMP calls `BED_MESH_CALIBRATE` and `LINE_PURGE` after `PRINT_START`, which already meshes the print area and draws the prime line, so the print start meshed and purged twice. Now, while a print runs, a `BED_MESH_CALIBRATE` after `PRINT_START`'s mesh, or a `LINE_PURGE` (or `VORON_PURGE`) after its prime line or after a purge line that already ran in that print, is skipped, and the console says so and how to change it. `FORCE=1` runs it anyway; a `BED_MESH_CALIBRATE` with `PROFILE=` or `ADAPTIVE=0`, and anything outside a print (console, touch screen, setup wizard), always runs. To have the slicer's mesh instead of Kiln's, set `variable_mesh_every_print: 0` under `[gcode_macro PRINT_START]` in `local.cfg` (but not with KAMP's `Adaptive_Meshing.cfg` included: remove that instead, see below); for the slicer's purge line, `variable_prime_line: 0` under `[gcode_macro _PRIME_LINE]`. KAMP's files are not needed on Kiln OS: included in `local.cfg`, KAMP's `Adaptive_Meshing.cfg` replaces Kiln's `BED_MESH_CALIBRATE`, which then probes without the strain gauge tare and no longer saves the centre Z after a full mesh, so with `mesh_every_print: 0` the start would stop with "no saved centre Z" or use an old one. Klipper start now shows a warning naming the file when another config replaced `BED_MESH_CALIBRATE`, or brings its own `LINE_PURGE` while Kiln's prime line is on (in Fluidd's and Mainsail's Klipper warnings and in the console).
- **Opt-in 7.3 kernel updated to Linux 7.3.4** (only printers where you turned on the mainline kernel with `ad5x-kernel mainline on`; the default 6.6 kernel is unchanged): the latest 7.3 stable release, with fixes that matter here for the ext4 and FAT file systems (the data partition and USB sticks), the Wi-Fi driver (no write past the end of its key table when that table is full), webcams, USB and networking. Its two MIPS fixes are for huge pages, which Kiln's kernel does not use. The same AD5X patches apply unchanged. `uname -r` now says `7.3.4-ad5x`. If 7.3.3 had failed to start on your printer and it went back to 6.6, the new release gets a fresh try by itself; if 7.3.4 fails too, that start goes on to 6.6 as before.
- **Security fixes in the recovery OS: mbedTLS 3.6.7**: the recovery OS now has mbedTLS 3.6.7 (the long-term support release of 2026-07-07, with its security fixes) instead of 3.6.6. It is what checks Kiln OS updates there (each image's sha256, and the signature on a signed build) and what decrypts a Flashforge update package for Return to Flashforge firmware. Nothing changes in how either works.
- **Kiln's own boot loader, opt-in and experimental** (SPL and U-Boot port by jolting, testing by alexshev86; issue #68): the recovery OS now carries Kiln's own boot loader (Kiln's SPL and mainline U-Boot, built from `u-boot/`) and can install it at the user's own risk. With it no Flashforge code starts the printer: U-Boot starts Kiln OS's kernel directly and falls back by itself (7.3, then 6.6, then the recovery OS). Nothing changes on any printer unless you install it. The recovery screen offers **Install Kiln's boot loader (experimental)** under Reboot / Power only on printers whose stock boot loader matches a known board (two so far; it has been proven on one), and for now only after you turn the button on over SSH (`touch /data/ad5x/bootloader-offer.enable`), until the install has been tested on more printers; an install that stopped part-way is offered to finish either way. It asks twice with the risk spelled out, saves the printer's own boot loader first if it isn't saved yet, writes everything in an order where a power cut leaves either a printer that starts or (during the SPL write itself, a few milliseconds) one that goes to USB boot mode for the J28 restore, reads it back, finishes after a power cut, and after the restart shows whether the printer came up through it. Return to Flashforge firmware takes it out again. A printer that doesn't start after it can only be brought back with the printer opened (J28 USB), so please read `docs/own-boot-loader.md` first, and post your board's fingerprint in issue #68 (the snippet is there) whether it matches or not. `u-boot/` and the bench tools are now in the public source, with how to build the boot loader yourself.
- **IFS loads work again with IFS firmware 3.0.6** (issue #72, reported by ninjamida): Flashforge's IFS firmware 3.0.6 answers the stop command with only `F112 ok.`, where 3.0.7 says `F112 ok. yes.`. Kiln OS took the shorter answer as a refusal, so every load that stops at the toolhead sensor failed with "F112 refused", and with it Tune IFS loads. The stop now counts as refused only when the IFS says so (`error`), as zMod does. Printers on IFS firmware 3.0.7 and on Klipper IFS firmware are not affected.
- **A second copy of the stock firmware, and reinstalling after going back**: the main OS now keeps a copy of the stock files saved at install (and this printer's own boot loader copy, when there is one) on the usershare partition (`kiln-stock-backup`, about 22 MB, only when at least 64 MB stay free there), so Return to Flashforge firmware still finds them if the data partition is wiped. It is checked a minute after each start and copied again only when the files changed; `/data/ad5x/stock-copy.disable` turns it off. After Return to Flashforge firmware the Kiln OS install stick installs again without an `ad5x-install-retry` file, and when the installer moves an older stock copy aside it keeps the saved boot loader copy (`boot.img`) with the new one.
- **Return to Flashforge firmware from the touch screen and Fluidd's API**: Settings > System on the touch screen has Return to Flashforge firmware under Boot into recovery. After a confirmation the printer restarts into the recovery OS, which opens its Return to Flashforge firmware page by itself and changes nothing until you tap there. Greyed out while a print runs. Programs can do the same with `POST /machine/kiln_os/return_stock` (feature `return_stock` in `/machine/kiln_os/info`). `ad5x-restore-stock` over SSH in the main OS now leads to the same page, also on printers with Kiln's own boot loader, where it used to refuse; there the stock copy on the printer is no longer required, as the recovery OS can take Flashforge's update file from a USB stick. The touch screen also shows refusals of Boot into recovery without the reason code in front.
- **Return to Flashforge firmware from the recovery screen** (needed before Kiln's own boot loader goes on any printer): the recovery OS's Restore stock tile now opens Return to Flashforge firmware. It finds Flashforge's files by itself: the stock copy saved on the printer at install, its copy on the usershare partition, or on a USB stick a copy saved with Save files to USB, the install stick's backup folder, or Flashforge's own update file (`AD5X-*.tgz` from Flashforge's website, decrypted and checked against the package's own checksums). It checks everything first and writes nothing until you tap twice. With Kiln's own boot loader on the printer it removes Kiln's U-Boot and keeps Kiln's small first stage, which starts Flashforge's firmware the way Flashforge's own boot loader does; with this printer's saved first MiB it can also put Flashforge's own boot loader back. Each step is read back, the boot flag moves last, and after a power cut the recovery screen opens the page again and finishes from where it stopped. While a return is unfinished, Boot main OS and Install are locked. A USB stick with a file named `kiln-return-to-stock` opens the page at start (it still waits for a tap). Over SSH: `ad5x-return-stock --check`, then `--yes`; the recovery OS's `ad5x-restore-stock` runs it on printers with Kiln's boot loader.
- **Kiln's own boot loader starts no Flashforge kernel** (not installed by anything yet; bench printers only): it now starts the recovery OS only with Kiln's 6.6, never with a Flashforge kernel. The bench tools follow: `ad5x-uboot-flash` writes the boot loader only when both kernel slots hold Kiln's 6.6, and `ad5x-spl-flash --restore` puts the saved stock kernel back into both slots before Flashforge's boot loader.
- **With Kiln's own boot loader, no Flashforge kernel is left** (bench printers only; printers with Flashforge's boot loader keep its kernel exactly as before): once Kiln's own boot loader is on the printer, Kiln OS puts its own 6.6 kernel into both kernel slots and never puts Flashforge's 5.10 back. If the boot loader's second stage is missing or fails, the first stage now starts Kiln OS's 6.6 directly. Updates that bring a kernel, and restoring any other kernel into a slot, are refused there; going back to Flashforge's boot loader puts the saved stock kernel back into both slots first. The boot trace in the `ota` partition now keeps its newest lines when it grows past 8 KiB, so the last step before a reset is always there.
- **Mainsail and Fluidd no longer freeze Moonraker for a minute with big plugins installed** (found and fixed by DIEHARDave in PR #70): since v0.1.0-rc1 the config folder holds the `plugins` folder (a link to `/data/ad5x/plugins`), and Moonraker's flat list of the config folder, which Mainsail and Fluidd ask for at each page load, went through every installed plugin file. That list runs on Moonraker's event loop at about 14 ms per file on the AD5X, so with kiln-notify and afc-kiln installed (about 2200 files) each page load blocked Moonraker for close to a minute: the web pages didn't load and the connection to Klipper dropped. The plugin files are now left out of that list (Moonraker patch 0008); the `plugins` folder still opens in Fluidd and Mainsail, and editing and uploading in it work as before. If you put a `plugins` file in the config folder to work around it, delete it and restart Moonraker to get the folder back. Thank you, DIEHARDave.
- **Plugins can bring another project's Klipper modules** (plugin API 1.7, issue #48, PR #71 by DIEHARDave): Klipper module names in a plugin may now have capitals (`AFC_lane.py`, `[AFC_lane lane1]`), and `plugin.json` can list more module folders inside the plugin with `module_dirs`, such as a checkout of AFC-Klipper-Add-On (`"module_dirs": ["AFC-Klipper-Add-On/extras"]`). Their modules are imported the way Klipper imports its own: only when a config section, `printer.load_object()` or another module needs them, so modules for hardware the printer doesn't have stay out. A folder that isn't there yet is a warning, not an error. Names that differ only in case count as the same name (a module `Heaters.py` is refused like `heaters.py`, `Kiln_x.py` like `kiln_x.py`), and a module folder, or a module in it, that is a link leading out of the plugin's folder is not read. `tools/check_plugin.py` checks all of this. Plugins that use either need `"requires_os": "1.7"`; nothing changes for the others. Thank you, DIEHARDave.
- **Plugins with git submodules install in one go** (plugin API 1.7, issue #69, asked for by DIEHARDave): `INSTALL_PLUGIN` and `UPDATE_PLUGIN` (and Install and Update under Settings > Plugins) now also fetch a plugin's git submodules, such as the AFC-Klipper-Add-On checkout that afc-kiln reads through `module_dirs`, so the modules are there before Klipper first starts with the plugin and that start needs no network. Submodules are fetched over https only: a plugin whose `.gitmodules` names an `ssh://`, `git@`, `file://`, local or `ext::` URL, or a path outside the plugin, is refused before anything is fetched, and git is allowed no other transport for nested submodules either. If the submodules can't be fetched, an install leaves nothing behind and an update puts the previous version back. `UPDATE_PLUGIN` on a plugin with nothing new still fetches submodules that are missing, and restarts Klipper when that changed something. `REMOVE_PLUGIN` deletes the submodules with the plugin. Moonraker's update manager does not update submodules, so update such plugins with `UPDATE_PLUGIN`. `tools/check_plugin.py` warns about `.gitmodules` URLs the printer would refuse. Thank you, DIEHARDave.
- **Kiln's own boot loader no longer falls back to Flashforge's kernel** (not installed by anything yet; bench printers only): when Kiln OS's start keeps failing it goes 7.3 (opt-in) -> 6.6 -> the recovery OS, which runs on Kiln's 6.6, and never starts the printer's stock 5.10. It also leaves a note of what it started where a developer can read it (`devmem 0x10000034 32`: `0x00005511` is a normal start on 6.6). The bench drills follow: "6.6 fails" now ends in the recovery OS.
- **Started by Kiln's own boot loader, the start is its to judge** (nothing changes on printers with Flashforge's boot loader, which is every printer today): the boot flag stays on the main OS during start-up, as the boot loader counts starts that don't finish and falls back by itself; the stock kernel is never chainloaded; a start-up still unfinished 15 minutes after power-on (and no print running) restarts the printer through the watchdog, so the boot loader can count it. The main OS copies its own 6.6 kernel into the recovery slot, so the recovery OS runs on Kiln's kernel too. "Boot main OS" and an install in the recovery OS give the main OS fresh tries. Restore stock asks for Flashforge's boot loader to be put back first.
- **Kiln's own boot loader knows when a start went well** (nothing changes in how the printer starts yet): when Kiln OS's own boot loader starts the printer (a later release installs it), the main OS now tells it each time start-up has finished, so the boot loader falls back to another kernel or to the recovery OS only after starts that really didn't finish. If it ever falls back, `ad5x-kernel` over SSH and the boot log say which kernel failed and why, and `ad5x-kernel retry` clears that, as it does for Kiln OS's own kernel records. Printers started by Flashforge's boot loader are not affected.
- **Bench tools for the boot loader tests** (developers only; nothing on the printer uses them): the build now also makes `chainload_uboot.ko`, a variant of the module that starts Kiln's kernel, for starting Kiln's U-Boot from the recovery OS in a test. It is kept next to the images and is not in the system; the module the printer uses at every start is unchanged. `tools/bench/README.md` has the test steps.
- **A hung printer restarts by itself**: on Kiln OS's own kernels (6.6, and the opt-in 7.3), the printer's hardware watchdog is now on. If the printer freezes completely (touch screen, Fluidd and SSH all stuck), it restarts on its own after about two minutes instead of staying frozen until you switch the power off and on. This works in the main OS; the recovery OS has it too once it runs on Kiln's kernel (it still starts on the stock kernel by default), and it keeps working through long installs there. Shutting down from the touch screen, Fluidd or the recovery OS still switches the printer off, and it stays off. On the printer's stock kernel nothing changes. To turn the watchdog off: `touch /data/ad5x/watchdog.disable` over SSH and reboot (delete the file to turn it back on). Kiln OS's own boot loader, when a later release installs it, also keeps the watchdog running while the kernel starts, so a printer that hangs during start-up restarts too.
- **Groundwork for Kiln OS's own boot loader** (nothing changes in how the printer starts yet): the main OS and the recovery OS now also work when started by a boot loader of Kiln's own, which a later release brings. The main OS saves a copy of the first MiB of the eMMC (this printer's own boot loader) once to `/data/ad5x/stock/boot.img`, only while it is still Flashforge's, and saves it again if a power cut interrupted the copy; the recovery OS can write it back (`ad5x-restore --i-know /data/ad5x/stock boot`), and refuses a file that isn't a first MiB with this printer's partition table. A kernel copied into a slot is written so that a power cut can't leave a half-written kernel that looks whole, and the printer no longer points its boot flag at a slot whose kernel is damaged.
- **Boot into recovery checks the recovery kernel**: Boot into recovery (touch screen, `POST /machine/kiln_os/boot_recovery`) and Kiln OS updates are now refused with "slot A doesn't hold the recovery OS's kernel" when the recovery OS's kernel is incomplete, for example after a reboot cut short the recovery OS update that runs in the background after an update. Before, the printer could restart into a kernel that doesn't start. The next start now writes such a kernel again.
- **Recovery OS ready for Kiln's own kernel**: the recovery OS still starts on the printer's stock kernel, as before. Its start-up, touch screen and network now also work on Kiln's 6.6 kernel: heartbeat, logo and backlight without Flashforge's tools, the touch calibration converted to that kernel's units when it is used (the saved file stays as it is), no kernel messages over the touch screen, and Wi-Fi power saving switched off as in the main system. This is a step towards starting without Flashforge's kernel; nothing starts the recovery OS on 6.6 yet.
- **Own boot loader, groundwork** (not installed by anything yet; work by jolting): `u-boot/` builds mainline U-Boot and an SPL for the AD5X, checked for the boot ROM's size and memory limits, for later bench tests. After a review against the stock boot loader: the SPL arms its watchdog before anything that could hang, opens the serial port's clock and never waits on it for ever, sets the eMMC clock as the stock one does, and after a failure always tries the other slot instead of going round in circles; U-Boot hands over to the SPL instead of waiting at a prompt nobody sees, and stops at its prompt only for Ctrl-C or `kiln`; the first-MiB check refuses a printer whose stock boot loader has other memory or clock values, and the write plan touches only the boot loader's bytes. For the bench: the SPL can be started from the chip's USB boot mode over J28 with nothing written to the eMMC (`u-boot/USB-BOOT.md`, soft entry found by alexshev86), runs a short memory test when started that way, and opens the eMMC controller's clock before using it.
- **Reboot and Shutdown check before they act**: Reboot and Shutdown in Fluidd and on the touch screen now go through Kiln's update agent, which refuses while a print is running or paused, while the recovery OS is being written (in the minutes after a new release first starts), and in the first 10 minutes after power-on while start-up hasn't finished; Fluidd and the touch screen show why. Before, Fluidd's Reboot restarted the printer at once, even during a print, Fluidd's Shutdown always failed, and the touch screen restarted or powered off the printer itself without any check. The touch screen now greys its Shutdown tile and its Reboot and Shutdown rows while a print runs. A start that hangs can still be rebooted after 10 minutes (into the recovery OS). For client authors: `docs/api.md`, "POST /machine/reboot, /machine/shutdown".
- **Fluidd's Reboot and Shutdown work on Kiln's own kernels**: on 6.6 and 7.3 Moonraker took the printer for a container (its first process is BusyBox started as `/linuxrc`) and refused both with "Cannot reboot from within a lxc container". Moonraker now recognises it (Moonraker patch 0007), and `/machine/system_info` no longer reports `virtualization: lxc`.
- **Kiln OS update right after a new release no longer shows a timeout**: pressing Update in Fluidd while the printer was still writing the new recovery OS (a few minutes after a new release first starts) showed "the update agent didn't answer" although the printer then installed the update anyway. It is now refused at once with "the recovery OS is being written into slot A, try again in a few minutes", and nothing happens.
- **A forgotten update no longer installs by surprise**: an update that was staged but never installed (for example when the printer lost power between staging and its restart) stayed in place and was installed the next time the recovery OS started, maybe much later and for another reason. When the printer starts normally, such an update is now set aside (renamed `.stale`) and never installed without being asked again (`docs/updates.md`, "Staged updates").
- **Update time**: Fluidd's message after staging a Kiln OS update now says the printer takes 3-6 minutes to install it and start again (it said about 3 minutes, which was often too short).
- **Touch calibration stays right after a screen reset**: calibrating the touch screen on Kiln's own kernel after a reset of the touch screen's settings could leave touches landing in the wrong place after the next restart, because the calibration was converted a second time. The touch screen now records which kernel's units each calibration is in.

## v1.0.0-rc2 (2026-11-15)

- **Release candidates lead to v1.0.0**: the stable release after these candidates is v1.0.0, not v0.1.0, and the next candidate is v1.0.0-rc2 (the count goes on). Printers on the test channel get it as usual; `docs/stability.md` describes what stays the same in 1.x.
- **No shared-slot warning for tools the print doesn't use** (issue #67, reported by DIEHARDave): with the tool map mode `loaded`, a print could start with a warning such as "T2 (PLA #FFFFFF) and T3 (PLA #CD7F32) both use slot 4" although the file never uses T2. OrcaSlicer lists every filament of the project in the file, used or not, and the warning compared all of them. It now only compares the tools the file prints with, read from the `; filament used [mm]` line at the end of the file (tools at 0 mm are left out). Two tools that are both used and share a slot with different filament still get the warning. Files without that line (other slicers) work as before. The print itself was not affected.
- **Removing a plugin whose folder can't be deleted no longer shuts down Klipper** (found by jolting in PR #62): when the plugin's folder holds files Klipper can't delete (for example files a root script made), `REMOVE_PLUGIN` now switches the plugin off, keeps Klipper running and reports the removal as failed, naming the folder to delete by hand as root (`rm -rf /data/ad5x/plugins/<name>`). Before, the plugin was left off with its folder still there and Klipper stopped with an internal error.
- **The IFS stall sensors are named as such** (IFS on Klipper firmware only; PR #56 by jolting): `ifs_spool1_buffer` ... `ifs_spool4_buffer` are now `ifs_spool1_stall` ... `ifs_spool4_stall`. They read a magnet wheel the filament turns, so they show whether the filament moves (stock's stall detection), not a buffer position. A Fluidd graph, macro or setting that names the old sensors needs the new names. With the IFS on Flashforge's firmware (the default) nothing changes. Thank you.
- **Happy Hare in the plugin catalog** (issue #25, PR #62 by jolting): `INSTALL_PLUGIN NAME=happy-hare ENABLE=1`, or Install under Settings > Plugins on the touch screen, installs [Happy Hare](https://github.com/KilnOS-Plugins/kiln-happy-hare) for the IFS. It drives the IFS instead of Kiln's own IFS driver: tool changes park the filament just above the toolhead instead of pulling it back through the whole tube, the IFS feeds in step with the extruder, and the IFS's stall sensors detect a clog. It needs the IFS on Klipper firmware (`docs/mcu-flashing.md`); with Flashforge's IFS firmware the plugin is skipped and Kiln's IFS driver runs the IFS. A print that starts with an empty toolhead needs a `T0`-`T3` in the slicer's start G-code after `PRINT_START`, because `PRINT_START` doesn't load the first tool through the plugin yet. The plugin is maintained in its author's repository; updates come through Fluidd.
- **Fixed names for USB boards, eudev in place of mdev** (PR #64 and #65 by jolting): Kiln OS now sets up `/dev` with eudev, the device manager most Linux systems use, in the main OS and the recovery OS. Each USB serial board (a toolhead board such as the EBB42, a probe, an accelerometer) now also gets a fixed name under `/dev/serial/by-id/`, so `serial:` in its `[mcu]` section can name the board itself instead of `/dev/ttyACM0`, which can change when a second board is plugged in; the board guides for other Klipper printers work as written. USB serial ports keep the `dialout` group Klipper is in, as in v0.1.0-rc1 (issue #58). Cameras get `/dev/v4l/by-id/` names too. Your own udev rules go in `/data/ad5x/udev/rules.d` (the folder and each file owned by root and writable by root only); the main OS reads them at each start and names each rule it used or skipped in `dmesg`; the recovery OS never reads them. Network interfaces keep the names `eth0` and `wlan0`, and Klipper's user keeps its ids, so files in `/data` keep their owner across the update. The kernel no longer sets up the chip's H.264 video decoder, which nothing on the printer uses (the camera sends MJPEG): its driver crashed the kernel whenever a program opened it, and eudev looks at every video device at start-up. Thank you, jolting.

## v0.1.0-rc1 (2026-11-14)

- **Serial console and recovery docs** (PR #66 by Hunter Laux, with findings from alexshev86): a new page, `docs/serial-console.md`, explains how to get a root login over the mainboard's DEBUG header (3.3 V only, 115200 baud) when the network is down, why the boot loader and the recovery OS print nothing there, and how to use a small ESP32 board as a wireless serial cable. `docs/boot-slots.md` adds how a printer whose boot loader no longer starts was brought back through the J28 USB port with Ingenic's USBCloner, the second boot loader build found on newer printers, and the J28 port as a second USB port for a toolhead board. Thank you both.
- **IFS slots follow their Spoolman spool** (kiln-spoolman plugin 1.1.0, from the catalog): a slot linked to a spool with `SPOOLMAN_SET_SLOT` now takes the spool's material, colour and extruder temperature from Spoolman, so the touch screen no longer labels a PETG spool's slot PLA, and cold loads and auto-refill use the right material. It is set when you link a slot, when Klipper starts, and when the spool or its filament is edited in Spoolman; a slot is only written when it differs. A hand edit of a linked slot comes back to the spool's values at the next of these: edit the spool in Spoolman, or unlink the slot. A spool picked on the screen already set the slot this way. The plugin catalog now lists the plugin's Moonraker component (`spoolman_slots`), so the builder checks that it loads.
- **Kiln API: plain replies, status codes and reasons** (for client authors; `docs/api.md`, "Errors"): Kiln's Moonraker endpoints now answer like Moonraker's own. Changed since v0.0.61, API version still 1.6 (the version clients can check from v0.1.0-rc1 on):
  - `POST /machine/kiln_os/kernel_retry` and `POST /machine/kiln_os/boot_recovery` answer `{"state": "rebooting", "result": "rebooting"}`: over HTTP `{"result": {"state": "rebooting", "result": "rebooting"}}` (was `{"result": {"result": "rebooting"}}`), over the websocket that object is the JSON-RPC result (was `{"result": "rebooting"}`). Read `state`. The inner `result` is deprecated: it stays for touch screens before v0.1.0-rc1 and goes at the next major API version.
  - Errors have a status by kind instead of 400 for everything: 409 when refused because of the printer's state (a print is running, start-up hasn't finished, nothing to retry, no recovery OS in slot A), 503 when the root update agent or Moonraker's database isn't there or doesn't answer, 400 for a bad or missing parameter, 500 when something fails on the printer, 502 for a failed update download, 507 when an uploaded `.3mf` doesn't fit.
  - Every error starts with a short reason for programs, then the text for people: `[printing] A print is running` (was `Update agent: refused: a print is running`), `[agent_timeout] The update agent didn't answer in 30 s ...` (was `Update agent didn't answer ...`). Over the websocket the reason is also the error's `data`: `{"reason": "printing"}`. The same for `POST /machine/kiln_os/channel`, Fluidd's service buttons (`/machine/services/*`), the Kiln OS, Klipper and Moonraker updates, `.3mf` uploads (`[bad_3mf] ...`) and `/printer/ad5x_setup/control` (still 400 there, as for every Klipper endpoint). The reasons are listed in `docs/api.md`.
  - `GET /machine/kiln_os/kernel` with records it can't read answers 500 with the reason `kernel_records_unreadable` (v0.0.61 failed with an unexplained 500 then); the update status's `kernel` still shows `{"error": "..."}`.
  - The touch screen reads the new replies (HelixScreen patch 0070). A touch screen of v0.0.55 to v0.0.61 that gets a newer daily Moonraker or Klipper package keeps working, but shows refusals with the reason in front, for example "Can't boot into recovery: [printing] A print is running".
- **Z offset saves from the touch screen again** (issue #57): saving a Z offset on the screen could fail with an error about `_TEST_POINT`, so the offset was not kept. The screen took the printer for zMod, because the zmod-compat plugin (on by default) brings zMod's `SAVE_ZMOD_DATA` command, and sent a zMod-only command first. It now checks for zMod's `_TEST_POINT` macro as well, and saves through Kiln's own Z offset store, as it did before zmod-compat was on. If you added an empty `_TEST_POINT` macro as a stopgap, remove it after the update, so the screen uses Kiln's store (HelixScreen patch 0069).
- **MCUs on USB** (issue #58): a board plugged in over USB (an EBB42 or another CDC-ACM or USB-serial MCU, `/dev/ttyACM*` or `/dev/ttyUSB*`) could only be opened by root, so Klipper said it couldn't open the port. These ports now belong to the `dialout` group like the board's own serial ports, after every plug-in and restart, so the `chgrp`/`chmod` workaround is no longer needed. `/dev/serial/by-id/` names are still not made; use the `/dev/ttyACM0` name in `[mcu ...]`.
- **USB boards at Klipper's default baud rate**: an extra Klipper board on USB (a toolhead board such as the EBB42, a second MCU) stopped Klipper with `Failed to set custom baud rate (250000): [Errno 25] Inappropriate ioctl for device` unless its `[mcu]` section had a standard rate such as `baud: 230400`. The serial library Kiln OS ships (pyserial 3.5) set any non-standard rate the wrong way for the printer's MIPS processor. It now uses the printer's own numbers, taken from pyserial's current code, so the default 250000 and other custom rates work and the `baud: 230400` line is no longer needed (it does no harm if you keep it) (issue #59).
- **Test channel for release candidates**: Kiln OS release candidates (v0.1.0-rc1, v1.0.0-rc2, ...) are now offered only to printers that join the test channel: `curl -X POST 'http://PRINTER/machine/kiln_os/channel?channel=test'`, then refresh in Fluidd's Software Updates. A printer on the test channel gets each candidate and then v1.0.0 once it is out. Every other printer stays on the stable channel and keeps getting stable releases only. `channel=stable` leaves the test channel; it never installs an older version by itself (docs/updates.md, "Test channel: how to join and leave"). `GET /machine/kiln_os/info` shows the channel.
- **More documentation on GitHub**: where the logs are and how to get more detail (`docs/logs.md`), what to do when the IFS drops off (`docs/ifs-troubleshooting.md`), the plugins' root scripts (`docs/plugin-root-hooks.md`) and what Flashforge changed in its Klipper and what replaces it (`docs/klipper-fork-diff.md`).
- **Names kept for Kiln OS** (for plugin authors): Klipper modules, Moonraker components, config sections and macros starting with `kiln_` or `ad5x_` are now kept for Kiln OS and its own plugins (the shipped ones and the catalog's from Kiln's repositories, such as kiln-notify). Any other plugin that uses them can't be enabled and says which names to rename; `tools/check_plugin.py` reports the same.
- **Plugin folder in Fluidd**: Fluidd's file manager (Configuration) now shows your plugins as the `plugins` folder, so you can upload a plugin folder from the browser and edit its files like config files, without SSH. Uploading runs nothing: a plugin's root scripts still need `ENABLE_PLUGIN NAME=<name> ROOT=1`, and when the `root/` folder of an enabled plugin changes other than by a git update, its update script waits for `ENABLE_PLUGIN NAME=<name> ROOT=1` instead of running at the next start.
- **Release candidates as updates**: Kiln OS release candidates (v0.1.0-rc1, v1.0.0-rc2, ...) are offered in Fluidd's Software Updates like any release, in the right order: a printer on v0.0.61 is offered v0.1.0-rc1, later candidates after it, and v1.0.0 once it is out. A printer on a candidate is not offered an older one. A version has at most nine candidates (up to -rc9): Fluidd would list -rc10 as older than -rc9, so the release tools refuse it.
- **API reference for clients**: a new page, `docs/api.md`, lists everything Kiln OS adds to Klipper and Moonraker in one place, for anyone writing a slicer plugin, a dashboard or another client: Kiln's endpoints with example requests and replies, the upload additions, the update entries, the `lane_data` namespace, the status objects with every field, the G-code commands, versioning and the known quirks.
- **Version and features in one call**: `GET /machine/kiln_os/info` answers the Kiln OS version, the API version (the plugin API's, 1.6 now), the running kernel and the names of the features this system offers, so a client can check what it can use without guessing from versions.
- **Plugin tools**: `tools/new_plugin.sh NAME [--python] [--moonraker]` makes a new plugin folder from a template (plugin.json for this plugin API, a macro, optionally a Klipper module and a Moonraker component, tests, README), and `tools/check_plugin.py PATH` checks a plugin with the printer's own rules (name, plugin.json, requires_os, plugin.cfg, module names, the `root/` folder) plus unknown keys, reserved names and Python syntax, then runs its tests. Plugin tests can load a plugin through Kiln's plugin manager on a stand-in printer (`tools/plugin_harness.py`). New guide: `docs/plugin-first.md`, "Write your first plugin". The builder checks the catalog plugins with it too.
- **Plugins can run root scripts like zMod's**: a plugin may now bring scripts that run as root, for example to set up a second web page in nginx or a service that starts with the printer. Enabling such a plugin asks you first: `ENABLE_PLUGIN NAME=<name>` says it runs code as root, and `ENABLE_PLUGIN NAME=<name> ROOT=1` goes ahead (`INSTALL_PLUGIN NAME=<name> ENABLE=1 ROOT=1` from the catalog). Its install script runs first, and the plugin is switched on only if that worked. After that its update script runs by itself when the plugin is updated, and its uninstall script when you disable or remove it. None of them runs during a print. Enable only plugins you trust and read their `root/` folder first: these scripts can do anything on the printer. If one keeps the printer from working, `touch /data/ad5x/plugins-root/.off` from the recovery system stops its start-up scripts (`docs/plugin-root-hooks.md`). The older "named root actions" (`ad5x-dev-root`, `DEV_ROOT_REQUEST`), which no plugin used, are gone. Plugin API 1.6. The kernel now also refuses the usual link and FIFO tricks in shared folders (`fs.protected_*`).
- **Service restart buttons**: Fluidd's restart buttons for Klipper, Moonraker, the screen and the cameras work; refused while printing.
- **Third USB camera**: with three USB cameras plugged in, the third could take the port of the touch screen's browser stream, so the screen in the browser stopped working, and the third camera's tile in Fluidd stayed empty. Kiln OS streams at most two USB cameras (`/webcam/` and `/webcam2/`, unchanged); a third is now left off, with a line in the boot log that says so.
- **Empty camera tiles in Fluidd**: a camera that is no longer running (a third camera from before the two-camera limit, a camera that was unplugged, or all cameras with `CAMERA=off`) left its tile in Fluidd and HelixScreen, which then stayed empty. At each boot Kiln OS now hides the tile of the first or second camera while it is not running and shows it again when the camera is back, with the flip and rotation you set in Fluidd kept. Entries for a third camera, which can no longer run, and the old "camera1" entry from before the first camera was named "Chamber/Bed" are removed. Cameras you added yourself, and the screen tile, are never changed.
- **IFS back to stock firmware over serial**: `ad5x-mcu flash-ifs` with Flashforge's own `ifs.hex` wrote it fine but then said it failed, because it expected the IFS to answer as Klipper. It now recognises Flashforge's image, checks that the IFS answers as Flashforge's firmware (with its version) and reports success. It also turns the Klipper IFS off (removes `/data/ad5x/ifs-klipper.enable`), so the next start doesn't write Klipper back over it. Going back to Flashforge's firmware works whether or not the Klipper IFS was turned on (before, it was refused without `/data/ad5x/ifs-klipper.enable`). Writing Kiln's Klipper IFS firmware still needs that file and is checked as before.
- **IFS in `ad5x-mcu status`**: `ad5x-mcu status` now shows the IFS when it runs Flashforge's firmware too (`ifs=flashforge 3.0.7`), not only when it runs Klipper. While Klipper runs it shows `ifs=(in use by Klipper)` and leaves the IFS alone.
- **No cold print from a bad start line**: when the slicer's start G-code leaves a temperature placeholder unfilled (for example `START_PRINT EXTRUDER_TEMP=[nozzle_temperature_initial_layer]`), the print now stops before heating with a message naming the parameter and what it received. Before, zMod-style `START_PRINT` turned it into 0 and the print started with the nozzle or bed off. `START_PRINT` and `PRINT_START` also refuse a nozzle temperature below 170 C or above 350 C and a bed above 130 C. A bed temperature of 0 (bed off) is still accepted.
- **Colour changes purge into the moved purge box**: if you moved the purge box with `TRASH_OFFSET`, an IFS colour change still went to the box's old spot after the cut and for each purge round, while the print start already used the new spot. Colour changes now use the saved spot too. Without a saved `TRASH_OFFSET` nothing changes.
- **Plugins that can't run are skipped**: an enabled plugin that is incompatible with this system (for example after an update), broken, missing, needs a plugin that isn't on, or conflicts with one listed before it in `plugins.cfg` is now left out entirely, its settings and macros too, with one warning that says why. Before, its settings were still read and Klipper could stop with "not a valid config section". `requires` and `conflicts` are now checked at each Klipper start, not only by `ENABLE_PLUGIN`. Your `plugins.cfg` is not changed; Klipper reads a generated `plugins-active.cfg` next to it.
- **Two plugins that drive the IFS no longer stop Klipper**: if two enabled plugins both take over the IFS (`"owns_ifs": true`, such as Happy Hare), for example after editing `plugins.cfg` by hand, Klipper now starts with the first one in `plugins.cfg` and skips the second, with one warning that names both. Before, Klipper stopped with a config error. `ENABLE_PLUGIN` still refuses a second one; its message now names both plugins and says which one to disable first.
- **A plugin that drives the IFS no longer stops Klipper when the IFS isn't on Klipper firmware**: if such a plugin (`"owns_ifs": true`, such as Happy Hare) is on while the IFS runs Flashforge's firmware or didn't answer as Klipper at start-up, Klipper now starts without it, with one warning that says why and how to turn the Klipper IFS on (`/data/ad5x/ifs-klipper.enable`, then reboot), or to disable the plugin. The printer then works as if the plugin were off: Kiln's own IFS handling runs the IFS. Before, Klipper stopped with a config error.
- **Plugin API reference** (for plugin authors): `docs/plugin-api.md` now gives every command, macro, status field and `plugin.json` field the plugin API version it came with, lists the commands it was missing (`IFS_MAP_MODE`, `IFS_PREFEED`, `IFS_TUNE_SPEED`/`_LOAD`/`_UNLOAD`, `LOG_MODE`, `Z_OFFSET_ESTIMATE`, `TRASH_OFFSET`, ...) and status objects (`printer.ad5x_log`, `printer.ad5x_zestimate`), says which names are public and which internal, and which prefixes (`kiln`, `ad5x`) are kept for Kiln OS. When two enabled plugins bring the same Moonraker component, `python/` package or Klipper section, one of them loses without an error; Klipper now shows a warning that says which. `_PRIME_LINE`'s `unretract` variable is called `owed` since v0.0.30.

## v0.0.61 (2026-11-13)

- **Part Fan tile**: on the print screen, the Part Fan tile could read 100% at the start of a print while the part fan was off (it showed the board fan until the part fan had run once). It now shows the part fan from the start.
- **No part fan during the bed heat soak**: the part fan now switches off after the nozzle brushing at the start of a print, so it no longer blows on the bed while the bed heat soak waits.
- **No second splash**: the touch screen no longer shows HelixScreen's own logo after the Kiln logo; the Kiln logo stays until the home screen (or the setup wizard) appears, about 2 seconds sooner.
- **New Kiln logo at start-up**: the screen shown while the printer starts now has the Kiln OS logo (the ring with the K, and "KILN OS"). The recovery system's start-up screen has the same logo with "RECOVERY". Your own logo at `/data/ad5x/logo.jpg` still replaces it. The install-stick screens, the screens shown while the boards' firmware is updated, and the recovery system's touch screen use the same colours. Each install screen shows its state with a sign as well as a colour: the step number, a tick when done, a cross when it failed.
- **Boot logo on the opt-in 7.3 kernel** (issue #54): the start-up logo and the screens shown while the boards' firmware is updated came out garbled on the 7.3 kernel, which runs the screen in 16-bit colour. They now show correctly on both kernels, and so does your own logo at `/data/ad5x/logo.jpg`. The default 6.6 kernel shows them as before.
- **Boot logo sooner, and it stays**: the Kiln logo now comes up a few seconds into the printer's start and stays until the touch screen is ready, on both kernels. On the default kernel it barely showed before. Your own logo at `/data/ad5x/logo.jpg` still replaces it, a moment later.
- **Speaker on the opt-in 7.3 kernel** (issue #54): on the 7.3 kernel the speaker played nothing (no chimes, no `M300` beeps, no screen sounds), because the kernel left the speaker's clock stopped. It now starts that clock, as the default 6.6 kernel does, so the speaker works on 7.3 too.
- **Plugins that drive the IFS (Happy Hare)**: with such a plugin on, Kiln's own IFS macros (`T0`-`T3` if the plugin doesn't bring its own, `IFS_TUNE_RUN`, `IFS_TUNE_CLEAR`, `IFS_INFO`, `IFS_PURGE_TEST`, `IFS_PURGE_RESULT`, and bambufy-compat's tool changes) stop with a message that says why, instead of an unknown command or a template error. Resuming a print after a power cut that was saved before the plugin was turned on no longer stops at the IFS slot. The setup wizard's Z offset step with an empty toolhead asks you to load it with the plugin, not to load a slot. Without such a plugin nothing changes.
- **Release notes**: the notes on the Gitea server no longer say a first install needs zMod; it doesn't (USB stick or SSH from stock, with or without zMod), as the GitHub notes already said.
- **The touch screen's own tests run before every release**: each Kiln OS build now also runs HelixScreen's 26,000 unit tests on the exact touch screen code that goes into the update, Kiln's changes included. A change that breaks something on the screen now stops the release before it reaches your printer. Nothing changes on the printer itself.
- **Safer start of the opt-in 7.3 kernel**: the loader that starts Kiln's kernels now keeps the new kernel's settings above all the memory the 7.3 kernel clears as it starts. Before, a rare placement could have hung a 7.3 start until a power cycle (never seen). The 7.3 build now fails if a kernel would reach that memory. The default 6.6 kernel is unchanged.
- **IFS on the English screen**: some English messages on the touch screen still called the filament unit "AMS", for example "AMS is busy", the print start warnings about bypass and about filament in the toolhead, and the warning for a missing unit. They now say IFS. Other languages already did.
- **One Russian word for Auto-Refill** (issue #23): the screen calls Auto-Refill «Автозамена», but four Russian texts in the translation file still said «автопополнение». They now say «Автозамена» too. None of the four shows on the AD5X, so the screen looks the same.
- **Unload tile in your language** (issue #23): the Unload tile on the touch screen's home page showed "Unload" in every language. It now shows in the screen's language.
- **Print start steps on the touch screen match what the printer does**: the list of steps on the print status screen while a print starts was often wrong. "Heating nozzle" always said 0s, the heat soak showed twice, "Cleaning nozzle" stayed lit during the bed mesh, and the steps still to come were in the wrong order. The screen now follows Kiln's own print start step by step, in its real order: Homing, Heating, Heat soak, Cleaning nozzle, Bed mesh, Heating nozzle, Purge. The running step shows what the printer is doing right now (for example "Heat soak 0:09" or "Checking Z") in place of the separate line above the list, and a step that takes longer than expected no longer counts down to a stuck "0s". The printer's own step messages now read "Heating bed and nozzle", "Heating to print temperature" and "Bed mesh: print area" (or "whole bed"), also in Fluidd's console.
- **Safer IFS and toolhead firmware writes**: when the IFS or the toolhead board didn't answer one block of a firmware write in time, Kiln OS sent that block again. The board had in fact already written it, so it was written twice: the firmware was then broken but still started, and on the IFS only a repair with a debug probe brought it back (it happened once, on 2026-10-29). A block is now sent again only when the board says it was received wrong. With no answer the write stops before it is finished, so the board stays in its bootloader: switch the printer off and on and the write runs again. This only matters on printers that write those boards, such as with the IFS Klipper firmware turned on.
- **Fluidd 1.38.0**: the web page moves from 1.37.7 to 1.38.0. New in it: the G-code preview can colour by feature, speed or fan; the connection comes back more reliably after the printer restarts or the network drops; the file list keeps your selection and folder when it refreshes; and the print time estimate no longer runs away while the print start macro works. Fluidd's new Firmware Updates card needs a separate helper program (aldis) that Kiln OS doesn't carry, so it doesn't appear.

## v0.0.60

- **Mainline Linux 7.3 kernel, opt-in** (PR #46 by Hunter Laux): the image now carries a second kernel, mainline Linux 7.3.3 with Hunter Laux's AD5X port (74 patches: both CPU cores, the display through DRM, eMMC, USB, Ethernet, Wi-Fi, the IFS over RS-485, the speaker, the watchdog). Kiln OS still starts the 6.6 kernel by default; nothing changes unless you turn 7.3 on. A big thank you to Hunter Laux (@jolting) for this port: careful work on the X2600, written to mainline's standards and tested on a real AD5X, including a 2-hour print through the IFS.

  **How to try it** (over SSH; the printer must not be printing):
  1. Log in as root: `ssh root@<printer IP>` (the touch screen shows the IP under Settings > Connection > Network Settings), with the root password your printer had before Kiln OS (`root` if it came from zMod).
  2. Turn it on: `ad5x-kernel mainline on`
  3. Restart: `reboot`. The printer starts as usual.
  4. Check: `uname -r` says `7.3.3-ad5x`, or Fluidd's Settings > System shows it on the Kernel line. `ad5x-kernel` alone shows which kernel runs and whether 7.3 is on.
  5. Go back to 6.6 at any time: `ad5x-kernel mainline off`, then `reboot`.

  If a 7.3 start doesn't finish (it hangs, or the power goes off while it starts), the next start goes on to 6.6 by itself, and the touch screen and Fluidd say so with a warning. The printer then stays on 6.6 until you try 7.3 again with `ad5x-kernel retry` and `reboot` (or without SSH: `curl -X POST http://<printer IP>/machine/kiln_os/kernel_retry`, which restarts the printer), or turn it off. The stock kernel stays the last fallback, as before. A 7.3 problem after start-up (a driver, a hang during a print) doesn't fall back by itself: turn it off as in step 5, and open an issue saying what happened (the output of `ad5x-kernel` and `dmesg` helps; after a kernel hang its log is in `/sys/fs/pstore`).

  What differs on 7.3: both CPU cores run (6.6 also has two); the screen runs in 16-bit colour through the mainline display driver, write-combined, and the browser's screen view keeps working; a kernel hang reboots after 10 s and leaves its log; the eMMC runs at 50 MHz as on 6.6; the root filesystem is read without an extra copy and decompressed on both cores; the kernel worker that passes the boards' serial data to Klipper runs at Klipper's priority. On 7.3 every device interrupt (USB, camera, serial, eMMC) is taken by the first CPU core; 6.6 lets the second core take them too. 7.3 stays opt-in for now while that is worked out.
- **The touch screen's tour shows Kiln OS's own screens**: the short tour HelixScreen 1.1 brought pointed at screens Kiln OS doesn't have, called the IFS an AMS and mentioned firmware updates on the screen. It is now a tour of Kiln's screens: the top strip, the print card with Reprint Last, the IFS slots, Controls, loading and unloading, the IFS screen with Auto-Refill, More and Settings, in English and Russian. It shows once after the update (also if you skipped the old one); Settings > Help & About > Replay Welcome Tour shows it again.
- **The touch screen shows what the print start is doing**: while a print starts, the screen's step list covered the printer's status line, and it took the bed heat soak's countdown for the bed heating step it had already passed, so during a soak of a few minutes the screen showed an old step and the printer looked stuck. The list now shows the status line under the steps ("Heat soak 1:53", "Checking Z", "Cleaning nozzle on the bed edge", "Meshing print area"), and the soak shows as the Heat soak step. The console line for a slicer that purges no longer reads "Print start: …", which made the screen end its print-start view early.
- **Cancel during the print start stops it**: a cancel (from the touch screen, Fluidd or Mainsail) waited until the whole print start was done (heating, the bed heat soak, the Z check, cleaning and the mesh), several minutes in which the printer seemed to ignore it. Now heating and the soak stop within a second, and the other steps at the next safe point: a probe, the mesh or a colour load that is already running is finished first. The printer then cancels as usual (heaters off, park), and the screen message of the step it was on is cleared.
- **Print Tuning's Z offset arrows point the way the nozzle goes**: the button that brings the nozzle closer to the bed showed an arrow pointing up (the AD5X's bed moves up), under a picture of a nozzle. It now points down, and farther points up. The buttons do the same as before.
- **The home screen layout is locked**: a long press on the home screen opened its edit mode, and a swipe past the last page reached a + tile that added an empty page, both easy to do by accident. Both are now off until you turn on Settings > Touch & Input > Allow Home Screen Editing (on a printer where that setting was already changed, it stays as set). The tour says where to find it.
- **Printer warnings on the touch screen**: the warnings Fluidd shows (for example that the printer fell back to another kernel) now also appear on the touch screen, as a warning that stays until you close it and a row under the bell on the home screen.
- **Less work for the touch screen and the screen stream**: the touch screen no longer redraws the whole screen every 10 seconds (it was there to paint over kernel messages, which can't reach the AD5X's screen), and the browser's screen view stops streaming while its tab is hidden, also inside Fluidd's camera tile.
- **Fewer kernel messages on the serial console**: Kiln's kernels now print only warnings and errors on the serial port (`loglevel=5`; the stock boot line asks for everything). On 7.3, printing a burst of kernel messages at 115200 baud takes CPU time ahead of Klipper. `dmesg` still has every message, and a crash log keeps the full log.

## v0.0.59

- **Plugins can no longer steer the update agent's answers** (PR #52 by Hunter Laux): the update agent runs as root and wrote its answer and its log into a folder the `klipper` user owns, so code running as `klipper` (a plugin, for example) could put a link there and make root overwrite or extend another file, or put a FIFO there and stop updates. The answer is now written in a folder only root can open and then moved into place, and the log moved to `/data/ad5x/kiln-log/agent.log` (root actions log there too), which `klipper` can read but not change. The old `/data/ad5x/kiln-update/agent.log` is removed at start-up.

## v0.0.58

- **Touch screen: HelixScreen v1.1.0-rc.1** (from beta.18), the first 1.1 release candidate: the first start after the update shows a short tour of what's new once (the home screen, Print Status and the filament screens). Print History keeps View Full History in its header, names each material once ("ABS, PETG"), and going back from a job's details shows the list where you left it. Resume no longer reports a failure or offers the button again while the printer is still reheating. Kiln's own changes move to rc.1 unchanged; none of them is in HelixScreen itself yet, so none is dropped.
- **The toolhead board is updated without switching the printer off** (PR #39 by Hunter Laux): when an update brings new firmware for the toolhead board and the board already runs Kiln OS's Klipper firmware, the printer restarts the board into its bootloader and flashes it during start-up, instead of asking you to switch the printer off and on. If that doesn't work (for example right after the install, when Flashforge's firmware is still on the board, or when the write fails), the screen asks for the power-cycle as before. A write that is cut off is done again after the power-cycle the screen then asks for. Start-up is also about a minute faster when the toolhead board answers with another version. Over SSH: `ad5x-mcu flash-eboard`, with Klipper stopped first.
- **Wi-Fi doesn't act on garbage after a failed USB read** (from PR #46 by Hunter Laux): when the Wi-Fi adapter didn't answer a register read over USB, or answered only part of it, the Wi-Fi driver went on with the value of an earlier, unrelated read as if the adapter had sent it. It could then make wrong decisions or write wrong settings back into the adapter, which can show up as Wi-Fi that drops or stops working after a USB hiccup instead of recovering. A failed or short read now gives 0, and both are logged in `dmesg` as "read register 0x... failed with ...".
- **The IFS on Klipper firmware is found more reliably, and the screen shows its version** (from PR #41 by Hunter Laux): with the opt-in IFS Klipper firmware, the start-up check asks the IFS again every 20 ms instead of every 0.3 s, and waits up to 5 s instead of 2 s, because a busy IFS sometimes needed about 1.6 s to answer. If it didn't answer in time, Klipper started without the IFS. The IFS page on the screen now shows the Klipper version that runs on the IFS (for example "Klipper v0.13.0-806") instead of "klipper-mcu". With Flashforge's IFS firmware nothing changes.
- **Print start reads the job file once** (PR #24 by Hunter Laux, issues #22 and #40): the IFS filament check at print start read up to 512 KB from each end of the job file, twice, which made the printer pause for a moment while starting a print. It now reads 128 KB from each end, once per print, and the slicer's per-tool values at the end of the file win over any in the header. A file it can't read gives one warning in the console, and the tools then follow slot order.
- **The public source code builds again** (PR #50 by Hunter Laux): since v0.0.42 the image installs the open flashing tools `flash_iap.py` and `flash_n32.py`, but they were left out of the public repository, so a build from it stopped at `ad5x-system`. They are published now, and the export refuses a tree that is missing a file the build installs.
- **Russian fixes on the touch screen and the recovery screen** (PR #49 by alexshev86, issue #23): the connection status reads "Подключено", homing reads "паркуется" instead of "ищет ноль", the belt drawing's rear edge is labelled "СЗАДИ", the 12/24-hour choice reads "12-часовой" / "24-часовой", and dashes and quotes follow Russian usage. The belt tuning summary no longer shows "раунд(ов)". On the recovery screen the main menu tiles Install update and Reboot / Power read "Обновление" and "Питание", so they fit.

## v0.0.57

- **Daily Klipper and Moonraker packages install from Fluidd**: installing a daily package always failed with "not a klipper package" (or "not a moonraker package"), because the printer's `tar` can't unpack `.tar.gz` files by itself. The update agent now unpacks them with `zcat`, and when a package is refused, the reason from the unpacking is in `agent.log`.
- **The update agent only uses plain files from its download folder**: the install request and the download it names are moved into a folder only root can open before they are read, hashed or unpacked, and used only when they are ordinary files. A link, a FIFO or a hard link put there (by a plugin, for example) is refused at once instead of making root read another file (whose first line could end up in `agent.log`, which Fluidd shows), delete a file elsewhere, or wait forever. Requests must name one plain file name with a sha256; their text is no longer copied into the log. A package that holds device files, FIFOs or hard links to files outside it is refused.
- **A FIFO in Fluidd's or the plugins' files can no longer stop the start of the printer**: the start waited forever, without Klipper, Moonraker or the web pages, when Fluidd's `release_info.json` in `/data/ad5x/web/fluidd`, `plugins.cfg`, a plugin's `plugin.json` or the Moonraker plugin list was a FIFO. Fluidd's copy is now made again from the image when that file is not a plain file, and a plugins file that is not a plain file counts as missing, with a warning in the log.

## v0.0.56

- **Camera settings in camera.conf are used again** (issue #30): since v0.0.24 the camera service ignored every `/data/ad5x/camera.conf` and logged "camera: ... is not owned by root, not read", even for a correct file, so `CAMERA=off`, `RESOLUTION` and `FPS` had no effect. Its safety check used a command (`stat`) that the printer doesn't have. It now uses one the printer has, with the same rules: the file must be a plain file owned by root and not writable by group or others.
- **Files root creates are readable by plugins and the web server** (issue #31, see also #30): commands and scripts run over SSH as root, and services restarted from such a session, made files only root could read (umask 077), for example `/data/ad5x/camera.conf` or a plugin's files, so Klipper, Moonraker, plugins and nginx could not read them. Root's SSH sessions now use umask 022 like an interactive login, and every Kiln OS service sets 022 itself, whoever restarts it. Files that root created before this update keep their mode: run `chmod 644 FILE` on the ones that should be readable. If you want root's SSH files private, `ad5x-umask off` (then `/etc/init.d/S50dropbear restart` or a reboot); `ad5x-umask on` is now the default. A switch set before this version is not carried over.
- **Saved Wi-Fi passwords are private again**: when you saved a network on the touch screen, the file with the Wi-Fi passwords (`/data/ad5x/wpa_supplicant.conf`) became readable by every user on the printer, and so did a copy put aside as `wpa_supplicant.conf.bad-*`. They are now always readable by root only, and the printer fixes the ones already there at its next start. SSH keys, the update token and plugin grants already set their own private permissions, whatever the umask.

## v0.0.55

- **Taps land where you touch on every recovery screen** (issue #47): the recovery system's touch screen ignored the screen's calibration and used the touch driver's full range, which the panel never reaches at its edges. The home screen's large buttons still worked, but smaller buttons on other screens were off target and Back in the top corner could not be pressed at all. The main system now saves its touch calibration for the recovery system each time the touch screen starts, and the recovery system uses it. Without a saved calibration (before the first start of this version) it uses the panel's usual range instead of the driver's. Its log (`/run/ad5x/ui.log`) says which calibration it uses.
- **The recovery screen no longer stops reacting after an update from the browser** (issue #47): when a browser update started while a confirmation dialog was open, the dialog's invisible layer stayed over the progress page and swallowed every tap, and its countdown could crash the screen. Changing pages now always closes the dialog.
- **Boot into the recovery system without SSH** (issue #47): `POST /machine/kiln_os/boot_recovery` (for example `curl -X POST http://PRINTER/machine/kiln_os/boot_recovery`) restarts the printer into the recovery system, which then installs an update waiting on a USB stick or shows its touch screen. Unlike switching the printer off during start-up, this doesn't count as a failed start of Kiln's kernel, so the next start doesn't fall back to the stock kernel. It is refused while a print may be running, before start-up has finished, and when the recovery system isn't installed. Over SSH: `ad5x-boot-recovery`. A touch screen item for it comes separately.
- **Updates wait until the printer has finished starting** (issue #47): an update started from Fluidd in the first minute after power-on, before start-up had finished, restarted the printer at a moment that counted as an unfinished start of Kiln's kernel; a second one in a row put the printer on the stock kernel. Such an update is now refused with "start-up has not finished yet, try again in a minute". `ad5x-update` over SSH refuses too and shows how to wait for the end of start-up.
- **Updating from a USB stick is documented** (issue #47): the stick (FAT32 or ext4, with the release zip and an empty `ad5x-autoupdate` file) is read only when the printer starts the recovery system, never on a normal restart. `docs/updates.md`, "From a USB stick", says how to get there and what an interrupted start does to the kernel choice (and how `ad5x-kernel retry` fixes it).
- **Wi-Fi switched off on the touch screen stays off after a reboot** (issue #44): on a printer without Ethernet, the screen left Wi-Fi on at every start and switched its own setting back to on, so the off switch only lasted until the next restart. The screen now turns Wi-Fi off at its start whenever it was switched off, with or without Ethernet: the switch on the screen turns it back on (it warns about this when you switch Wi-Fi off without Ethernet). The printer still starts its Wi-Fi service at boot whatever the switch says, so switching Wi-Fi back on works, and the recovery system keeps Wi-Fi on.
- **The IFS settings no longer have two rows called "Endless Spool"**: in the filament system settings, the on/off switch is now called "Auto-Refill" and the section with the colour choice "Auto-Refill colour match", as in Settings > Filament Auto-Refill (in Russian "Автозамена" and "Автозамена: подбор цвета").
- **SELECTOR and HUB on the IFS drawing are translated**: the IFS screen's filament path labels showed in English in every language. In Russian they now read СЕЛЕКТОР and ХАБ.
- **No more "Configured filament sensor not found" after moving from zMod**: printers that came from zMod still had zMod's toolhead sensor name (`head_switch_sensor`) in the touch screen's settings, so Settings > Devices showed "Needs attention" and filament runout was set to a sensor that doesn't exist. The screen now uses the printer's real sensor (`toolhead`), with the same runout setting, and drops the old name from its list of expected hardware. This happens by itself at the screen's next start.
- **Boot into recovery from the touch screen** (issue #47): Settings > System > Boot into recovery restarts the printer into the recovery OS, where you can install an update from a USB stick or from its web page on port 8080. It asks first, and works with the network down. It is greyed during a print; when the printer refuses (a print is running, start-up hasn't finished yet, or the recovery OS isn't installed), the screen says why. To come back, tap Boot main OS on the recovery screen.

## v0.0.54

- **Touch screen updated to HelixScreen v1.1.0-beta.18** (from beta.17): Wi-Fi fixes upstream (a reply that came too late no longer goes to the next command, and switching Wi-Fi on starts its service when that failed at start; Kiln OS had its own fixes for both, which it now drops), fixes to the crash screen, and Restart Moonraker on the screen. Kiln's own changes move to beta.18; four more of them are now in HelixScreen itself and dropped (the keyboard's underscore, no page swipe where the home screen has arrows, the Wi-Fi IP and hidden networks in Network settings, the Ethernet row's refresh). The setup wizard's Wi-Fi step uses upstream's Add Hidden Network button. Russian texts are kept as they were.

## v0.0.53

- **klippy.log writes much less** (issue #40): Klipper's once-a-second Stats line is now written once a minute while the printer is busy. The last two minutes of them are kept in memory and written to the log when something goes wrong (a shutdown such as "Timer too close", or an MCU that doesn't answer at start), so a log of a problem still has them. `LOG_MODE MODE=extended` logs every line again, as before; `LOG_MODE MODE=extended HOURS=4` does that for four hours. `LOG_MODE` alone says which mode is on. On the touch screen: Settings > System > Log detail (Short / Extended). The config (about 45 KB) is now written once per log file instead of at every start and restart, a flood of messages from a board that's still in shutdown after an emergency stop is counted instead of logged line by line, old klippy logs are kept to 5 files and 50 MB, and Kiln's own small logs (updates, board tool) to their last 64 KB. The touch screen's log keeps only warnings and errors in short mode (debug in extended), and Moonraker logs every request in extended mode. Moonraker's database also writes much less to the printer's flash memory: the touch screen's presence update every 10 minutes no longer syncs a journal file three times.

- **The printer comes back by itself after an emergency stop and a reboot**: after an `M112` (or another shutdown) and a reboot of the printer, the boards stayed in shutdown and Klipper waited at "Can not update MCU config as it is shutdown" until a FIRMWARE_RESTART, while their messages filled the log. A fresh Klipper start now resets a board that is still in shutdown once, the same way FIRMWARE_RESTART does. A plain `RESTART` still leaves an emergency stop in place.
- **No more reactor error after an emergency stop's restart**: once, after an `M112`, klippy.log showed `AttributeError: 'NoneType' object has no attribute 'timer_is_running'`. A save that failed during start-up (fixed in v0.0.51) left Klipper's reactor waiting for an answer that then crashed it. Klipper now cleans that up, so such an error can't take the reactor down.

- **No more three errors in the touch screen's log at every print**: `[HeaterIconBinder] Required icon ... is missing` came from the print screen looking for the stock temperature chips that Kiln's printer tile replaces. And the touch screen no longer logs two lines at each start about a missing `release_info.json`.

## v0.0.52

- **More of the touch screen in Russian** (issue #23): the setup wizard's step texts, summary and restart messages, its Back and Cancel buttons (English in every language before), and the auto-refill dropdowns now show in Russian. Two Russian texts that were cut off are shorter, and texts that showed an empty box (the screen font has no `→` or `№`) are reworded. The IFS status of a colour change started by a zMod macro is translated too. A translator kit for helping with the Russian text is in `translations/ru/`.
- **The recovery screen in Russian** (issue #23): a first version of all its texts, for Russian speakers to check.
- **A Wi-Fi adapter that fails at start no longer loses the saved networks** (issue #45): when `wpa_supplicant` failed to start, the printer always blamed its config: it moved the saved networks to `wpa_supplicant.conf.bad-<date>` and started with none, so after a Wi-Fi adapter failure (such as the RTL8821CU firmware download in #43) the printer stayed off Wi-Fi until the password was entered again. The config is now set aside only when `wpa_supplicant` says it can't read it. Any other failure keeps it: the start is tried twice more, 2 s apart, and otherwise Wi-Fi stays down until the next start, with `wifi.log` saying why. A printer that already lost its network this way: move the newest `/data/ad5x/wpa_supplicant.conf.bad-*` back to `/data/ad5x/wpa_supplicant.conf` and restart the printer.
- **Tapping the Wi-Fi switch while Wi-Fi is down no longer turns Wi-Fi off for good** (issue #45): when Wi-Fi had not started, a tap on the switch failed and saved "off", so on a printer with Ethernet the radio was blocked at the next start, even with the adapter working again. Such a tap now changes nothing.
- **A light, pin or fan change after a short host stall no longer stops the printer with "Timer too close"** (issue #40): with the printer idle, a `SET_LED`, `SET_PIN`, `SET_FAN_SPEED` or `M106` was timed about 0.25 s ahead, and a host stall of that size (for example Moonraker zipping timelapse frames after a print) left it in the past, which shut the MCU down. Such a change is now sent a moment late instead. Nothing changes while the host keeps up.
- **klippy.log is much smaller during prints** (issue #40): Klipper logged its velocity and acceleration limits each time the slicer changed them, which is every feature: one log reached 82 MB in a single boot. The limits are now kept at the top of each log only. A plain `SET_VELOCITY_LIMIT` still shows them in the console.
- **Timelapse with "Save Frames" no longer stalls the printer** (issue #40, Timelapse plugin 1.0.1): after a print, the plugin zipped its frames inside Moonraker, which blocked Moonraker for seconds and starved Klipper. The zip now runs in the background at the lowest CPU and disk priority, and rendering uses one CPU core at the lowest priority, so they take a little longer. Kiln OS now has `ionice` for this. Update the plugin from the Plugins screen.

## v0.0.51

- **Klipper no longer shuts down at start with "Unable to save variable"**: after a zMod-made print that ended while Klipper was stopped (a power cut, a restart or an emergency stop during the print), the next start put the IFS tool map back and saved it at a moment newer Klipper does not allow, and Klipper shut down. It now saves just after the start. A printer that had this shutdown may have kept the "loaded" tool map: `IFS_MAP_MODE MODE=fixed` puts it back.
- **Homing and bed probing no longer stop with "Timer too close" after a large upload** (issue #40): the printer could pause for a fraction of a second right after receiving a large file, and a home or probe running at that moment ran out of queued steps. Klipper now keeps 0.3 s of steps queued during homing and probing instead of 0.1 s. Each home or probe touch pauses about 0.2 s longer.

## v0.0.50

- **A power cut during start-up no longer leaves the printer on the stock kernel for good** (issue #42): Kiln's kernel now marks itself as started as soon as it runs. A start that was cut off later (a power cut or reboot while the splash shows, Klipper or the screen still starting) lands in the recovery OS as before; after "Boot main OS", Kiln's kernel is tried again. Only a second such start in a row, or a kernel that never got that far, falls back to the stock kernel. A failure recorded before this version is tried once more, by itself. A recorded failure stays until it is retried by hand: updates don't clear it. `ad5x-kernel` now says at which stage it failed and roughly when (`why:`, `last failed start:` or `last unfinished start:`), instead of an uptime that looked like a failure time.
- **Fluidd says when the printer runs on the stock kernel** (issue #42): while Kiln's kernel is recorded as failed, Moonraker shows the warning "Running the stock kernel: Kiln's kernel failed to start. Sound and some drivers are unavailable.", with the stage and time and how to try again. `POST /machine/kiln_os/kernel_retry` tries Kiln's kernel again and reboots the printer (refused while printing or still starting up), without SSH; `GET /machine/kiln_os/kernel` shows the running kernel and the record (`docs/updates.md`).
- **The Wi-Fi log of the previous start is kept** (issue #43): `wifi.log` was emptied at every start, so when Wi-Fi died and the printer was restarted, its log was gone. The previous start's log is now kept as `wifi.log.1` (Fluidd lists it with the other logs). `wifi.log` also records the Wi-Fi driver's settings (rtw88 parameters such as `disable_lps_deep`) and its firmware version, so a log sent in shows what the adapter ran with.
- **Wi-Fi driver fixes for the printer's Wi-Fi adapter** (issue #43): six fixes from newer Linux versions for the RTL8821CU: the connection no longer dies after a missed beacon, adapters that could not join any network now join, the adapter's firmware no longer fails to load at start on some units, and an adapter that stops answering no longer stalls the printer for 30 s per access. The Wi-Fi firmware stays the same (v24.11.0).
- **A short Wi-Fi drop keeps the printer's address** (issue #44): when Wi-Fi dropped, the printer gave up its address at once, so every connection (Fluidd, SSH, the slicer) broke even when the network came back seconds later. The address now stays and is renewed when Wi-Fi joins again; `wifi.log` records each drop and join. With the Wi-Fi switch off, the radio is no longer blocked at start: the touch screen turns it off itself when Ethernet is up, and leaves it on without Ethernet, so the printer can't end up unreachable (the recovery system keeps Wi-Fi on).
- **Network Settings shows the right Wi-Fi state after Wi-Fi stalls** (issue #44): when Wi-Fi stopped answering for a while, the touch screen read each later answer as the reply to the command after it, so Network Settings could show stale or wrong networks and status until the screen restarted. Late answers are now dropped. The Wi-Fi switch also works again when the screen's Wi-Fi part failed to start (for example after Wi-Fi was restarted): switching it on starts it, where before it flipped back off.

## v0.0.49

- **No purge at the box at the print start when the slicer purges** (issue #38): with `use_trash_on_print` 0 or 2 (zMod's nopoop and slicer-purge profiles), `PRINT_START` no longer purges 90 mm at the purge box. The prime line in front of the objects flushes the nozzle instead, as zMod's line purge does; when the print start loads the first colour itself, the line runs after that load. The console says when the box purge is skipped. Trash mode (1, or not set) is unchanged. Set the variable before `PRINT_START` in the start G-code.
- **Colour changes on the prime tower from layer 2, as zMod** (issue #38): with `use_trash_on_print` 0 a colour change from layer 2 on no longer goes to the purge box. It cuts, goes back to the prime tower, unloads, loads and fills the nozzle there (12 mm), flattens the bead with a small square move and goes on. It only does this when the file reports its layers and labels its objects, and the head is at least 5 mm from every object; otherwise that change uses the box, so the bead never lands on a part. Layer 1 and mode 2 still use the box. `prime_at_print: False` in `local.cfg` (`[ifs]`) keeps every change at the box.
- **`SAVE_ZMOD_DATA USE_TRASH_ON_PRINT=0|1|2` works** (issue #38): zMod's documented way to set the purge mode gave "Unknown command" and the mode stayed as it was. It now sets `use_trash_on_print` (zmod-compat plugin). Other zMod settings are not saved: the console says which `local.cfg` setting they are here, or that they are ignored.
- **A plugin can drive the IFS itself** (plugin API 1.5, for Happy Hare, issue #25): on an IFS running Klipper firmware, a plugin whose `plugin.json` says `"owns_ifs": true` takes over the IFS from Kiln's IFS module. While it is on, Kiln's IFS pins and `IFS_*` commands are left out, and the setup wizard skips its IFS step. Plugins can now also bring Python packages, and their modules can load each other's config sections. Nothing changes on printers without such a plugin. Happy Hare itself is not part of Kiln OS: it comes as a plugin of its own.
- **Russian on the touch screen** (issue #23): the screen uses the stock Flashforge names where they share a term ("Смещение по Z", "Wi-Fi", "Компенсация вибраций"), and the Kiln OS screens (plugins, printer sounds, nozzle size, bed soak, IFS activity, auto-refill, the setup wizard) are in Russian too. Four Russian messages that repeated part of their text, and a slot counter that could show "{0}", are fixed. The screen's languages are now built from the translation files: before, Kiln OS's own translation changes (Russian, and the Korean and Turkish packs) never reached the screen.

## v0.0.48

- Klipper updated to upstream 282db76 (a documentation fix only). No other changes.

## v0.0.47

- **Klipper updated to v0.13.0-821** (from v0.13.0-816): upstream frees old pressure advance values instead of keeping them, which helps long prints that change pressure advance often (OrcaSlicer's adaptive pressure advance). The other upstream changes don't affect the AD5X: twist compensation is now off only for load cell and eddy current probes, and a homing event change. The board firmware stays as it is: no reflash.
- **The setup wizard can't start during a print**: "Run Setup Wizard" and "Check Purge Box" in Settings, and `SETUP_WIZARD_STEP` from the console, are refused while a print runs or is paused. Before, a step started this way would home, heat and probe in the middle of the print.
- **Touch screen controls that restart Klipper or move the printer stay off from the moment a print is started** (nozzle size, plugin switches and buttons, bed soak Calibrate), not only once the printer reports the print.
- **IFS "loaded" map mode: the first tool comes from the right slot** (issue #33): a print's first tool could load from the slot of the map from before the print (T0 from slot 1) when T0's filament was in another slot, so the print started with the wrong colour, or stopped when that slot was empty. The print start now sees the map for the file being printed. Later tool changes were not affected.
- **Wi-Fi no longer drops every few minutes** (issue #37): the Wi-Fi adapter started with power saving on, and with it the signal reading fell to about -95 dBm, so the printer lost the network and joined it again, over and over (SSH and Fluidd timing out, "Link lost" on the screen). Power saving is now off on wlan0 from the start and again at every join. `wifi.log` says so, and says if the adapter ever turns it back on.

## v0.0.46

- **Touch screen updated to HelixScreen v1.1.0-beta.17** (from beta.16): a tile removed in home screen edit mode can be brought back from the undo message, the edit buttons around small tiles no longer cover other tiles or take stray taps, the spool editor offers a close Spoolman filament before filing a new one, the spool picker marks only the spool linked to the slot, and a sleeping screen no longer wakes the processor every frame. Four Kiln OS screen patches were brought up to date for it (home layout, translations, chamber light at sleep, Print Status card).
- **The chamber light controls stay on after a fresh install**: HelixScreen beta.17 hides an AD5X's light controls on first setup, because Z-Mod declares a light on AD5X printers that have none. Kiln OS sets up the AD5X's light itself, so the home screen's light tile, the light button and "Chamber light off when the screen sleeps" stay. Settings > Devices > "Chamber light fitted" turns them off.

## v0.0.45

- **Sliced 3MF files print** (issue #35): with OrcaSlicer's "Use 3MF instead of G-code" on, the printer stored the `.gcode.3mf` and never printed it, while Orca showed it as sent. The sliced plate's G-code is now unpacked to `<name>.gcode` and printed like any G-code, with its thumbnails and filaments. A 3MF with several sliced plates gives one `<name>_plate<N>.gcode` per plate to start by hand; a project 3MF that was never sliced is refused with a message saying to slice it.
- **A print that is sent but doesn't start says why** (issue #35): when Orca (or anything else) uploads with "print", and the print can't start because one is already running or paused, or Klipper isn't ready or refuses the file, Fluidd's console now shows `!! Upload <file>: print not started: <reason>`. Before, nothing happened and nothing was said.
- **`ad5x-restore-stock` works from the main OS** (issue #35): it was only in the recovery OS, so over SSH on Kiln OS it answered "not found", and nothing said how to reach the recovery OS. Now `ad5x-restore-stock --dry-run` checks that the stock copy saved at install is intact, that no print is running and what slot A holds; `ad5x-restore-stock` then reboots into the recovery OS, where Restore stock puts stock back. If slot A still holds stock (the recovery OS was never written), it starts stock directly.
- **Going back to stock is explained** (issue #35): docs/install.md now gives the steps from the main OS, the power-off after the restore, and how to install Kiln OS again afterwards (`ad5x-install-retry` on the stick). The old "never apply a Flashforge update" warning is narrowed: Kiln OS ignores such a stick, and once stock is restored, a Flashforge update is the way to a printer that is stock in both slots.

## v0.0.44

- **Colour changes unload more reliably with the IFS on Klipper firmware** (issue #20): the extruder and the IFS now pull the old filament back together and stop as soon as the toolhead sensor is clear, as the stock firmware does. Before, the extruder pulled back first while the IFS held the filament, then the IFS pulled; a swap could stop with "filament still in the toolhead". IFS Tune now measures the unload the same way a swap does: run the unload tuning again after this update.

- **Touch screen updated to HelixScreen v1.1.0-beta.16** (from beta.15): each screen start no longer holds Moonraker near 100% for minutes on the AD5X, filament slots keep their details when Moonraker answers slowly, and a slow print start is no longer marked failed. Four Kiln OS screen patches were brought up to date for it.
- **Print Status screen: stats and IFS instead of the printer picture**: the right-hand card shows the nozzle, bed, part fan and speed two to a row (the chamber too when it reads), tinted with a bar on the left while heating, while the fan runs or when speed is overridden; a tap opens the same screens as before. Below them the IFS: a colour swatch per slot with its number, material and what is left, the loaded slot ringed, and during a swap a line saying what the IFS is doing. The chamber light button is in the More menu.
- **IFS slot sensors are not listed as temperatures** (IFS on Klipper firmware): the eight `ifs_spool…` readings are raw sensor values, so the touch screen keeps them out of its temperature widgets by default, as it does for `filamentValue` and `cutValue`.
- **The touch screen shows swaps the printer starts itself**: a tool change from the slicer or a macro, an auto-refill, a pre-feed or a tune shows on the IFS screen and in the Print Status card with its steps (heat, cut, retract, feed, purge) and a line such as "Swap to Slot 3 · Cutting filament", and the slots involved pulse. A long swap is no longer marked as timed out, and the runout pop-up waits while the IFS changes the filament. Needs the IFS driver's new `operation` and `phase` fields; without them the screen shows loading and unloading as before.
- **Endless Spool on the touch screen is the IFS auto-refill**: the Endless Spool switch in the filament system settings turns auto-refill on and off (`IFS_AUTO_REFILL ENABLE=`), the IFS screen says when no slot has a backup, and backups are the ones the IFS would pick. On a paused print with the toolhead empty, the runout pop-up waits 3 minutes for auto-refill only when it is on, the spool has a backup and no refill was tried; otherwise it comes after 30 seconds and says why nothing switched.
- **IFS settings in the filament system settings**: Colour match for auto-refill, Tool to slot (slot per file or auto colour), Tune IFS with its progress and the tuned feed speed and distances, and Pre-feed for each slot with filament. Tune and Pre-feed are refused during a print.
- **Setup wizard's Z-offset step loads the slot again**: when the IFS step had left the toolhead empty, the Z-offset step sent `IFS_LOAD CHANNEL=` and failed, because `IFS_LOAD` takes `SLOT=`. It now loads the slot the IFS step took out.
- **IFS tuning works with the IFS on Klipper firmware** (issue #20): `IFS_TUNE` (and the wizard's IFS step) measured nothing and stopped with "not connected". It now measures each slot's distance to the toolhead sensor and the unload length from the feeder moves, to about a millimetre. It does not search for a faster feed speed or run the tube test: the feeder has no stall detection, so a slipping or blocked lane would only be noticed after grinding the filament. Swaps keep the configured `load_speed`, and the tuning says so.
- **Selecting a slot no longer counts as loading it** (IFS on Klipper firmware, issue #20): `IFS_SELECT`, ejecting an idle slot and a load that failed marked the selected slot as the one in the nozzle, so the screen showed the wrong loaded slot and material. The loaded slot now changes only when a load succeeds. `active_channel` is where the selector points.
- **The screen can follow what the IFS is doing** (both firmwares): `printer.ifs` shows the running operation (`operation`: load, swap, unload, eject, prefeed, refill, tune, select, feed, retract), its step (`phase`: heating, cutting, unloading, homing, selecting, feeding, purging, priming), the slot it is for (`target_channel`), the slot of the last error (`error_channel`) and `mode` (`mcu` or `serial`). `activity` follows the step while the IFS itself reports ready (with Klipper firmware it always did, so it never showed loading or unloading), and reads `driver_error` after a motor, homing or feed failure until `IFS_RESET_DRIVER` or the next successful command. The tuned flush length is now in `tune.flush`.
- **IFS_RESET and IFS_RESET_DRIVER clear the error with the IFS on Klipper firmware** (issue #20): the motors were switched off but the error stayed on the screen. On stock firmware the reset now also reads the IFS state again, so a fault seen before the reset does not stay on the screen until the next poll.
- **IFS_FEED and IFS_RETRACT move the right slot on Klipper firmware** (issue #20): they moved whichever slot the selector pointed at; they now select the slot first.
- **Ejecting a spool on Klipper firmware no longer times out** (issue #20): the 1000 mm eject move was limited by `unload_timeout` (60 s), close to what the move takes; it now uses `eject_timeout` (120 s).
- **Filament push with feeder and extruder together on Klipper firmware** (issue #20): during the purge push and the prime the IFS feeder and the extruder took turns, step by step, instead of moving together; they now start each step at the same time. Not yet checked on a printer.
- **Slot sensors update within half a second on Klipper firmware** (issue #20): a spool put in or taken out showed on the screen up to 5 s later, and not at all during a swap. The inlet sensors are now read every 0.25 s (`presence_interval`), also while a swap runs; the new-spool pre-feed and auto-refill checks keep their own timing.
- **Chamber camera no longer freezes in Fluidd.** Fluidd shows the camera as a run of snapshots, and about one snapshot in ten was never answered, so the picture stopped after a few frames. The camera streamer (ustreamer) could miss a snapshot request when no live stream was open; it is now patched to answer every one.
- **Touching the screen from Fluidd works again after a touch calibration on HelixScreen beta.16.** The new calibration stores a flipped axis as a reversed range, which the browser screen view rejected, so taps from the browser landed in the wrong place. It now accepts reversed ranges and swapped axes.

## v0.0.43

- **Boards are flashed with Kiln OS's own tools** (issue #20, PR #32 by Hunter Laux): `ad5x-flash-n32` (mainboard) and `ad5x-flash-iap` (eboard and IFS) replace Flashforge's closed binaries. The mainboard flasher reads the chip's ISP reply (boot version, UCID, UID) before it erases, refuses firmware larger than 512 KB, and pulses reset after a failed attempt. The mainboard's UID is pinned after its first verified flash (`mainboard.uid`); a later flash refuses to write if the chip's UID differs, so a board swap is not flashed by mistake. The eboard is started with `A` after its image is written (its bootloader stays waiting without it), and a flash that does not report the application started is counted as failed. The IFS gets nothing after its image, as with stock `IFSCommand`: its bootloader starts the application itself.
- **IFS Klipper firmware works on the printer** (opt-in, `/data/ad5x/ifs-klipper.enable`; issue #20): the IFS firmware is rebuilt with PR 16's MCU patches (half-duplex RS-485, stack within 32 KiB, F37 bootloader entry) and has its own version, v0.13.0-806, so a new IFS build does not reflash the mainboard or eboard. The old IFS build sat in its bootloader: its stack pointer failed the bootloader's check. Tested on a printer: Klipper ready with the IFS as a Klipper MCU, selector homing and a feeder move.
- **New-spool pre-feed with the IFS on Klipper firmware** (issue #20): a spool inserted while the IFS runs Klipper firmware is now fed to the toolhead sensor and backed off, as on stock firmware. It runs only after Klipper is ready, never while a print runs or is paused, and waits until no other G-code command runs. Without a toolhead sensor, or with filament in the toolhead, the spool is not fed. The feed runs in short steps so it stops when the toolhead sensor sees the filament: one long move could not be stopped (Klipper switches the motor back on for the rest of the move), so the first printer test fed the full 600 mm. The toolhead runout check is off during the pre-feed: the back off empties the sensor, and that paused the idle printer as a runout. Tested on a printer with two spools: each stopped at the sensor (520 mm), backed off 100 mm, no pause.
- **IFS slot sensors read correctly with the IFS on Klipper firmware** (issue #20): the slot inlet sensors were scaled for 3.3 V where Klipper assumes 5 V, so every reading was about 1.5 times too high. Empty slots 2 and 4 read as loaded, and a spool put in slot 2 was not seen as new. Readings now match the stock firmware's.
- **Eboard flash no longer reported as failed after a good write** (issue #20): when the eboard answers the start command after its image with `R` instead of ACK, its bootloader is waiting again. `ad5x-mcu` now sends the start command once more and then checks the version (up to 60 s, counted from boot, not by the clock). Before, it only waited for the version: on a printer the eboard never answered in a 4-minute wait, and answered at once after the boot script's next start command, so a good flash was logged as failed and the failure screen showed.

- **Flashforge's flashing programs are no longer used**: the boards are written only by `ad5x-flash-n32`, `ad5x-flash-iap` and `ad5x-flash-ifs` (issue #20). The old fallback that copied `NationsCommand`, `IAPCommand`, `IFSCommand` and `ifsF37` from the printer's stock control directory is removed, and so is `ad5x-mcu flash-ifs stock` (writing Flashforge's IFS firmware from the printer). Stock's own board update is still armed before a board write, so a stock start still restores its boards. The IFS flash no longer sends the eboard's start command (`A`) after the image, matching stock `IFSCommand`: on a printer that `A` left the IFS with no firmware.

- **HelixScreen patches follow upstream v1.1.0-beta.15**: the builder's bump failed because patches 0016, 0017, 0024, 0028 and 0030 did not apply. Upstream beta.15 already has the 5 GHz band from scan results and its label refresh (0017), the Ethernet link-down status (0024), and the status-card scroll (in 0016), so those parts are dropped. The Wi-Fi IP from the kernel and the hidden-network SSID fix stay in 0016. 0028 and 0030 are refreshed to the beta.15 strings.

- **Fluidd's "screen" tile follows the streamer**: the tile is no longer a static `[webcam screen]` entry in `moonraker.conf`. `S65ad5x-screen` registers it at boot as a database webcam, enabled while the touch-screen streamer answers and disabled when `SCREEN=off` (in `/data/ad5x/screen.conf`) or the streamer does not answer, so it is not a dead tile. The page's touch input is unchanged. `tools/test_screen_tile.sh` covers the cases. Checked on a printer after boot: the tile is registered and enabled while the streamer answers, and `SCREEN=off` turns it off.

## v0.0.41

- **Crash log of our kernel** (issue #29): a kernel panic is kept in a reserved 1 MiB of RAM and shows up in `/sys/fs/pstore` after the next boot (`dmesg-ramoops-0`, `console-ramoops-0`). Kept out of Linux' RAM: the last 1 MiB.

## v0.0.40

- **Owner switch for root's SSH umask** (issue #31): `ad5x-umask on` makes files that root creates over SSH readable by the web server and plugins (umask 022); `off` (the default, 077) keeps them private. Run it over SSH as root; it applies after `/etc/init.d/S50dropbear restart` or a reboot. Interactive root logins already get 022.

## v0.0.39

### Fixed
- **zMod-compat print keeps the loaded-slot map for the whole print** (issue #12): the map went back to fixed on the first status poll, because the file's first line runs after the print has started. The zMod start now takes the print start itself, so the mapping holds for the print and is restored when it ends.

## v0.0.38

### Fixed
- **zMod start with an unexpanded TOOL reports the error** (issue #12): a start that sent TOOL=[initial_tool] showed "Malformed command" and stopped before homing. The error text had a '#' in it, which the config loader cuts. The text now reads "issue 12" and the start continues with no tool loaded, as before.

## v0.0.37

### Fixed
- **ad5x-update explains a printer that runs the main OS from slot A, and points to the recovery steps** (issue #26): updates refused such a printer with messages that did not say why. The refusals now say the printer runs the main OS from slot A, that updates don't support that layout, and where `docs/recovery-os.md` ("Main OS in slot A") gives the read-only triage and the safe path.
- **Print start no longer reads the whole job file on the main thread** (issue #22): the IFS filament scan read every line of the job, which took about 3 s on a large file and could stall the MCU into "Timer too close". It now reads only the start and the end of the file, where the slicers write the filament lines.
- **IFS slot changes from the console or a plugin show on the screen** (issue #13): the lane records Kiln writes for OrcaSlicer no longer carry the `vendor` key, which HelixScreen treated as its own, so a slot change (for example from `IFS_SET_MATERIAL`) was ignored on the screen. Each changed slot now gets the time of the change. Needs a printer check with HelixScreen.
- **A lane loaded under zMod is recorded at startup** (issue #13): when the IFS has a lane selected with a spool in it and the toolhead sensor sees filament, Kiln takes that lane as loaded. A load error that finds filament at the toolhead now names the fix (`IFS_UNLOAD SLOT=n`, or `IFS_SET_CHANNEL CHANNEL=n`).
- **A failed unload releases the lane on any error** (issue #13): not only IFS errors. If the release fails too, the error says `IFS_RELEASE CHANNEL=n` frees the lane.
- **Tool map reset after a paused print is cancelled** (issue #13): the map resets when a paused print ends, and `CANCEL_PRINT` resets it at once.
- **Idle timeout leaves heaters on during a print or pause**: the stock idle timer turned the heaters off and disabled the steppers after 30 minutes with no movement, even while a print was paused. It now does so only when no print is printing or paused, no IFS swap is running, and no heater target changed in the last minute; the console says when it turns them off or leaves them on.
- **Chamber light off at idle sleep with LED auto state on**: with "Chamber light off when the screen sleeps" on, the light now turns off when the screen sleeps while the printer is idle, even with LED auto state on. It still stays on while a print is preparing, running or paused, and on wake the light comes back with LED auto state's own colour.
### Changed
- **zMod-compat print start maps tools to loaded slots, as zMod does** (issue #12): a `START_PRINT` from a zMod file sets the IFS map to the loaded slots for that print (the first loaded slot for the first tool, matched by material and colour). The map goes back to what it was when the print ends, whether it completes, is cancelled, errors, or the printer restarts after a shutdown or power loss. Non-zMod files keep the fixed map. Needs a printer check on the latest build.
- **HelixScreen pinned to v1.1.0-beta.14** (was beta.13): the patch stack 0001-0035 applies to the beta.14 tag. New upstream features come with it: FILAMENTS chips on the print-file screen, OrcaSlicer exact filament preset ids, a move-clearance lift after a print, a CPU budget for the 3D preview, and the mixed-temperature material warning. The door-open warning stays off, because the AD5X has no door sensor. The stop-during-preparing and IFS unload paths need a supervised printer test.
- **Language picker** offers English, Chinese, Japanese, German, Spanish, Italian, Russian, Portuguese and Turkish (the stock 3.1.3 set without Korean, which waits for the Hangul font). French is removed from the picker; its translation stays in the source.
- **Home screen Toolhead tile** replaces the Motion tile on the AD5X layout (layout revision kiln-2, so existing layouts pick it up). It shows the toolhead position and plate, and a tap opens the Motion panel for homing and jog.
- **Install screen says what to do at the end** (issue #21): "Done, restarting" tells the user to remove the USB stick, and to power-cycle the printer if nothing happens after 3 minutes. Needs a new install stick to show.
- **Side-scroll buttons on by default on the AD5X** (issue #21): HelixScreen's page-scroll buttons are on for new installs and for units that have no saved choice yet. A choice made in the settings is kept.
- **Russian screen names**: "Z Offset" reads "Z-смещение" on the Russian screen, and the "Wifi" item reads "WiFi" as in the rest of the Russian text. Patch 0030 (translation YAML).
- **IFS wording kept in the translation source**: the non-English screens' IFS wording (patch 0028) now also lives in the translation YAML (patch 0030), so a rebuild keeps it. No change on the screen.

### Added
- **Korean and Turkish translations** of HelixScreen (patch 0032, 4455 keys each). Turkish is in the picker with its flag; Korean is not offered until the Hangul font is added. Native-speaker review is pending for the safety and warning text.
- **Recovery screens in the setup wizard's language**: the recovery UI reads the `language` key of the main OS's settings.json (same codes as the picker: en, zh, ja, de, es, it, ru, pt, ko, tr) and shows its strings from one table (`recovery-ui/i18n/`). Missing or unknown values give English. The translations themselves are still English placeholders, filled in later; Chinese, Japanese and Korean need a CJK font first.
- **Chamber light off when the screen sleeps** (Settings > Display, off by default): with the option on, the chamber light turns off when the screen goes to sleep, but not while a print is preparing, running or paused. It comes back on when the screen wakes or a print starts, with LED auto state's own colour if it is on.
- **Set the heater idle timeout**: `HEATER_IDLE_TIMEOUT MINUTES=n` sets how long the printer may sit with no print and no heater change before the nozzle and bed heaters go off (the stock idle timer, now settable). The value is saved and comes back after a restart. Default 30 minutes, the same as before; at least 5. Without MINUTES it shows the current value.
- **Developer root actions, Klipper side** (off by default; needs the owner's grant): a plugin lists the named root actions it needs in `plugin.json` (`root_actions`). `DEV_ROOT_REQUEST PLUGIN=<name> ACTION=<action> [ARGS="a b"]` asks root to run one, and `DEV_ROOT_STATUS` shows the declared actions, which are granted, and pending requests. Installing or enabling a plugin lists its root actions in the console; nothing is granted until the owner turns them on at the printer (`ad5x-dev-root enable`). Needs the root side and a printer check.
- **PAUSE and RESUME macros** (issue #13): `ad5x.cfg` has pass-through `PAUSE` and `RESUME` macros over `pause_resume`, so Mainsail stops warning "gcode_macro PAUSE/RESUME not defined". The print pauses and resumes as before, with no parking.
- **Extra nginx servers** (issue #13): nginx includes `/data/ad5x/nginx/*.conf` in its `http` block, for a second web UI or port (e.g. Mainsail on 81). Nothing is there by default. A file that does not parse stops nginx and the web UI.

## v0.0.33

### Fixed
- **zMod start keeps an unexpanded tool out of tool 0** (issue #12): `START_PRINT TOOL=[initial_tool]` used to load tool 0 through the zMod-compat plugin. Now no tool is loaded and the console shows an error, as for PRINT_START.
- **Public export keeps symlinks to printer paths** (issue #15): `tools/export_public.sh` dropped a link when its target exists only on the printer (`/data/...`). The link is now kept as a link.
- **Installer accepts a smaller user-data partition** (issue #14): stock 3.1.6 printers have a user-data partition of 11935744 sectors instead of 12238848. The installer now logs the difference and continues; the other partitions still have to match exactly. Needs a printer check on a 3.1.6 printer.

### Added
- **IFS backup from the printer itself**: at boot and with `ad5x-mcu tools`, the IFS flashing tools and Flashforge's IFS firmware (`IFSCommand`, `ifsF37`, `ifs.hex`) are copied from stock's copy on the usershare partition into `/data/ad5x/vendor/mcu`, so a return to stock needs no outside files. Best effort: a missing copy doesn't stop boot.
- **IFS Klipper firmware built** (`tools/build_mcu.sh`, `klipper/mcu-configs/ad5x-ifs.mainline.config`): `ifs.hex` is built from the eboard config with serial 115200 and PA11 driven high, and shipped in the image at `/usr/share/ad5x/mcu`. Not flashed by default.

## v0.0.32

### Added
- **IFS Klipper mode (code only, not active in this release)**: `ifs.py` can drive the filament unit's feeder and selector through Klipper (`mode: auto` in `ifs.cfg`, `klipper/generic-flashforge-ifs.cfg`) instead of the serial link. It needs the IFS board running Klipper firmware, which this release does not include, and it is only tried if `/data/ad5x/ifs-klipper.enable` exists. No file is created by default, so the IFS keeps its Flashforge firmware and serial link as before. Code from GitHub pull request #16 by Hunter Laux (`docs/deviations-from-stock.md`).
- **Half-duplex serial keep-alive** (GitHub pull request #16 by Hunter Laux, for the IFS on Klipper firmware): the keep-alive waits 20 ms after every command, not only after the last poll, so it cannot land on a command on the shared RS-485 line (`buildroot/package/klipper/0001-serialhdl-add-half-duplex-RS-485-TDD-support.patch`). Only used in the IFS Klipper mode, so not in this release.

### Fixed
- **Homing leaves the bed 5 mm off the Z stop**: after `G28 Z` the nozzle is lowered to Z 215, so the swap's +5 mm lift no longer runs the bed into the top of Z travel. Z zero and the mesh are unchanged.
- **IFS flash stops when the bootloader erase fails** (`ad5x-mcu flash-ifs`, boot path): ifsF37's exit status is checked before IFSCommand writes anything; a failure is logged to `/data/ad5x/mcu/ifsF37.log` and the flash stops. Before, the write went ahead regardless. Only in the IFS Klipper mode, so not in this release.
- **IFS as a Klipper MCU: IFS_STOP cuts a push** (IFS Klipper mode, not in this release; `klipper/extras/ifs.py`): the push moves the feeder and extruder in short steps, so a stop switches the feeder off within one step. Before, the whole push ran on after IFS_STOP.
- **IFS as a Klipper MCU: a load with no toolhead sensor stops at the length limit** (IFS Klipper mode, not in this release): the feeder has no stall detection, so without `head_sensor` a load used to run its full length and report success. It now fails with an error at `load_length`, and a warning at start says so.
- **IFS as a Klipper MCU: a selector that does not find its endstop fails the load** (IFS Klipper mode, not in this release): the homing error names the endstop, and the selector motor is switched off. Before, the G-code error escaped without a reset.
- **IFS as a Klipper MCU: a stop during the wait for queued moves is kept** (IFS Klipper mode, not in this release; not yet covered by a test): IFS_STOP pressed while an earlier move still runs is no longer cleared before the next command starts. **IFS errors name a failed reset**, in both modes: after an error the reset runs (F15 on the serial link, the motors off in MCU mode); if it fails, the error says so instead of hiding it.

## v0.0.31

### Fixed
- **Kernel (test boot first): eMMC clock cap 50 MHz** (`kernel-ingenic66/ad5x.dts`): stock caps the eMMC at 25 MHz; HS200 was negotiated and reads ran at about 21 MiB/s. Needs a test boot: 10 cold boots, no mmc errors, a read/write loop.
- **Kernel (test boot first): CMA reserve 32 MB to 16 MB** (`kernel-ingenic66/ad5x.config`): about 8 MB is in use. Needs a test boot: display and camera come up on a cold boot.
- **Kernel (test boot first): DMA probe no longer logs "IRQ pdmam not found"** (`kernel-ingenic66/patches/0008`): the X2600 PDMA node has no pdmam interrupt; the lookup is now optional.
- **Kernel (test boot first): `ifconfig eth0 hw ether` no longer warns "Incorrect netdev->dev_addr"** (`kernel-ingenic66/patches/0009`): the address setter updates both copies.
- **Webcam name**: the first camera is named "Chamber/Bed" in Fluidd, HelixScreen and Moonraker (was "camera1"). Later cameras keep "Camera n". Set in `init.d/S64ad5x-camera`; takes effect on the next boot.
- **Webcam: the dead USB device is no longer the main camera**: a UVC device with ID 0bda:d565 ("Snapshot Camera", on the board's OTG port) answered no probe, so the main webcam tile was dead while the bed camera on the hub worked. The camera script now skips that ID (`CAMERA_IGNORE` in `init.d/S64ad5x-camera`), so the bed camera is camera 1. Needs a printer test boot: `/webcam/?action=snapshot` returns a JPEG of the bed.
- **Motor currents set to the community values** (`klipper/ad5x.cfg`): X and Y run 1.1 to 0.9 A RMS, Z 0.9 to 0.6 A RMS (hold the same). The values come from the AD5M shipping settings, which the community reports working. Needs a printer check: a long print for step loss on X, Y and Z (Z under bed load), and a homing repeat test.
- **Homing: Y back-off no longer zeroes Z** (`klipper/ad5x.cfg`, `_HOME_ZXY`): `G28 Y` with Y already on its endstop set Z to 0 without homing Z. Z now keeps its current height. Needs a printer check: `G28 Y` with the carriage on the Y endstop, then `GET_POSITION`.
- **Docs: MCU version, RAM and homing notes** now match the printer (MCU v0.13.0-803, N32G455 128 KB RAM patch, the back-off difference from stock).
- **Runout sensor during swaps**: the toolhead sensor is now switched off during an IFS swap and put back to its previous state after it (`klipper/ifs.cfg`). The sensor was forced back on after a swap, even if it had been off before. It is now put back to the state it had. Needs a printer check: a multi-colour print with the sensor on.
- **Print start purge**: a colour already in the nozzle gets the prime line instead of a second 90 mm purge. A colour that has to be loaded skips the box purge, because the IFS swap purges (`macros/print_start.cfg`). Needs a printer check: the first layer after the first colour.
- **Print start retraction**: the 3 mm retraction the start leaves is put back on every path (prime line, IFS purge, prime line off, no room on the plate), so the first extrusion is not short (`macros/print_start.cfg`, `macros/prime_line.cfg`).
- **Print start checks**: a BED or EXTRUDER that is not a number (an unexpanded placeholder) stops the start with an error, instead of heating to 0. The factory fallback PRINT_START checks TOOL the same way (`ad5x.cfg`).
- **Print without a saved centre Z**: the start stops with an error and runs `BED_MESH_CALIBRATE` first. Before, the print ran with no mesh loaded (`klipper/ad5x.cfg`, `_CHECK_Z_APPLY`).
- **Quick actions and IFS_PURGE_TEST keep the extrusion mode**: LOAD_FILAMENT, UNLOAD_FILAMENT (without an IFS) and IFS_PURGE_TEST put back the M82/M83 mode they found (`macros/quick_actions.cfg`, `klipper/ifs.cfg`).
- **IFS_PURGE_RESULT** without `DOT=` gives a clear error (`klipper/ifs.cfg`).
- **UNLOAD_FILAMENT with a lane Kiln has no record of** (issue #13): when `ifs_loaded` is 0 but the IFS reports the selected lane as holding filament, UNLOAD_FILAMENT runs `IFS_UNLOAD` on that lane instead of a plain 50 mm retract. The plain retract is only used when no lane is loaded (`macros/quick_actions.cfg`). Needs a printer check: a lane loaded under zMod, then UNLOAD_FILAMENT.
- **A failed IFS unload releases the lane** (issue #13): when an unload fails, the lane is released after the error, so the spool can be pulled by hand. Not after `IFS_STOP` (`klipper/extras/ifs.py`, `_unload_toolhead`). Needs a printer check: an unload that fails with the toolhead sensor still reading filament.

- **Board fan during long macros** (issue #17): the board fan (`pcb_fan`, cools the TMC2209 drivers) is kept on by a reactor timer, `[pcb_fan_watch]` (`klipper/extras/pcb_fan_watch.py`), instead of a delayed_gcode that waited behind a long macro such as bed leveling. Same rule: on while a motor or heater is on or a print runs, off 30 s after. Needs a printer check: a bed level with the fan on, and the fan off 30 s after the level.
- **Wi-Fi (USB rtw88) crash at boot fixed** (`kernel-ingenic66/patches/0010`): receive started before mac80211 had a channel, and the receive status read a NULL channel. Receive now starts after the hardware is registered, as upstream does. Needs a kernel test boot before release: no oops in `dmesg`, Wi-Fi associates.
- **Wi-Fi regulatory database built into the kernel** (`kernel-ingenic66/ad5x.config`, `build.sh`, `ad5x-kernel66.mk`): cfg80211 asks for `regulatory.db` before the root filesystem is mounted, so the file on `/lib/firmware` was never found. It is now built in with its signature, from the wireless-regdb package. Needs a printer check after the next kernel build: no "failed to load regulatory.db" in `dmesg`, and `iw reg get` shows a country.

### Changed
- **IFS swaps refuse an empty slot** before anything is cut: a tool change to a slot with no filament stops with an error (`klipper/extras/ifs.py`, same check as `IFS_MAP_TOOL`).
- **Shared-slot warning**: at print start, a message when two tools map to one slot but the file names different filament for them. A message only; nothing else changes.
- **CLEAR_NOZZLE** description now says it moves to the purge box and brushes, with no purge and no heating.

## v0.0.29

- **IFS wording on the screen**: the touch screen says IFS everywhere: the "IFS is busy" and "No IFS Detected" messages, the wizard and print-start text, and the telemetry labels. Patch 0028. Code names are unchanged.

## v0.0.28

- **Spoolman grams on the slot tile**: a slot linked to a Spoolman spool shows its remaining grams under the material (for example 750g), where it used to show nothing. Slots without a Spoolman link are unchanged (HelixScreen patch 0027, `ams_state.cpp`).
- **New logo and brand guide** (`docs/brand/`): a frost-blue ring with four gaps, one per IFS slot, and a solid K. One colour; the slot is read by position. App icon and lockup included.
- **IFS channel count in one place** (`klipper/extras/ifs.py`): the four channels come from one constant, and the reply parser and the status lists follow it. No change on the printer: still four channels. This is groundwork for other IFS hardware; it does not add support for any.

## v0.0.27

### Added
- **Spoolman spool per IFS slot on the screen** (with the `kiln-spoolman` plugin only): the spool a slot was given with `SPOOLMAN_SET_SLOT` is linked to that slot in HelixScreen, and its name and remaining grams show in the IFS slot view. Without the plugin, or without Spoolman, nothing changes (HelixScreen patch 0026, `ams_backend_ad5x_ifs.cpp`). A spool picked on the screen stays until the plugin's value changes; clearing a slot in the plugin does not unlink it on the screen.

### Changed
- **HelixScreen v1.1.0-beta.13**: the screen moves from beta.11 to beta.13. Patches 0011 (home layout), 0013 (keyboard underscore) and 0016 (network menu) are rebased onto it.
- **First tool load of a print primes only when the slicer purges on the bed**: with `use_trash_on_print` 0 or 2, the first colour no longer purges at the purge box; the bed prime tower purges it. Trash mode still purges at the box (`klipper/extras/ifs.py`, `tools/test_ifs.py`). Needs a printer check: the first layer after the first colour, and that the prime fills the nozzle.

### Fixed
- **Print start loads the tool you chose** (issue #12): a `TOOL=` value that is not a number, such as an unexpanded `[initial_tool]`, used to load tool 0 (spool 1). Now no tool is loaded and the console shows an error. Use the number from your slicer's start G-code (`macros/print_start.cfg`).

## v0.0.24

### Fixed
- **Ethernet shows disconnected when unplugged** (issue #8): the Network Settings row
  kept saying "Connected" with the old address after the cable was pulled. It now
  shows "No cable" (HelixScreen patch 0024).
- **Network Settings updates while open**: the Ethernet row re-reads every 3 s
  while Network Settings is open, so plugging or unplugging the cable shows
  straight away (HelixScreen patch 0025). Nothing runs when the screen is closed.

### Changed
- **No LED strip prompts**: the setup wizard's LED step and the Hardware Health
  "LED strip available" item are no longer shown. The chamber LED is declared
  for every printer, so they asked everyone. The LED controls stay, and a strip
  is set up in Settings > LED Settings (HelixScreen patch 0023).
- **Camera settings file is read as data, not run**: `/data/ad5x/camera.conf`
  used to run as shell code as root at boot. It is now read as settings only:
  `CAMERA`, `RESOLUTION`, `FPS` and their numbered forms (`RESOLUTION_2`,
  `FPS_2`), each value checked. Other lines are skipped with a log line, and a
  file that is not owned by root, or that others can write, is not read. Write
  `FPS=15`: spaces around `=` are no longer accepted.

## v0.0.23

### Added
- **IFS tool map mode `loaded`**: `IFS_MAP_MODE MODE=loaded` maps each tool to
  the loaded slot that matches the file's filament: the same material with the
  nearest colour (from the file's `; filament_type` and `; filament_colour`
  lines, so files made before this change work too). Without those lines, tools
  use the loaded slots in slot order; with one slot loaded, every tool uses it.
  `MODE=fixed` (the default) keeps T0-T3 -> slots 1-4. The mode is saved across
  restarts and applied at each print start. An `IFS_MAP_TOOL` line in the file
  still wins.
- **Settings > Filament Auto-Refill > Tool to slot**: choose **Slot per file**
  (the file's own slot for each tool) or **Auto colour** (the `loaded` mode
  above, on the touch screen).

### Changed
- **Filament and cutter readings hidden from temperature charts**: the AD5X
  toolhead `filamentValue` and `cutValue` readings are raw sensor values, not
  temperatures. HelixScreen now starts them disabled, so they no longer show in
  the temperature widgets and graphs (HelixScreen patch 0022). They are still
  there for the printer's own use. There is no switch for them on the touch
  screen yet.

## v0.0.22

### Changed
- **IFS reconnects by itself**: when the IFS is not answering (at start, or
  after a loose cable), the printer tries again every 10 seconds, so a replug
  needs no restart. If it does not come back in line, see
  `docs/ifs-troubleshooting.md`.

### Fixed
- **IFS abort puts the printer back**: a swap that fails or is stopped restores
  the toolhead sensor, the part fan and the G-code state (`abort_gcode`). The Z
  lift stays, so a move never happens mid-print.
- **Home screen tiles stay put under a finger**:
  a tile held for about 0.4 s and then dragged no longer moves. A quick swipe
  from a tile still pages.

## v0.0.21

### Changed
- **Reboot host**: Moonraker's reboot works; `klipper` may run `/sbin/reboot` with no arguments.

### Fixed
- **Setup wizard**: Abort also stops a bed soak's wait; the soak's heat wait gives up after 15 min; a PID test that left a heater off refuses to start until Klipper restarts; an aborted Z offset step restores zero when no offset was saved; the summary step counts its steps correctly.
- **Buttons stay put under a finger**: a press that moved a little used to
  scroll the panel behind the button. Plain buttons no longer pass the drag
  on; list rows still scroll when dragged.
- **Reboot host works from Fluidd and HelixScreen**: Moonraker runs
  `sudo reboot`, and the image had no `sudo`. It now has `sudo`, with a rule
  letting only `klipper` run `/sbin/reboot`.
- **Fan step no longer comes back at every start**: the AD5X preset named an
  aux fan the printer doesn't have (`chamber_fan`), and the empty aux role was
  filled from it at each boot. The preset now leaves aux empty.
- **Dead cameras are not Fluidd tiles**: the camera list is no longer fixed in
  `moonraker.conf`. At boot each USB camera is registered once its stream
  answers, and disabled when it doesn't (the "Snapshot Camera" on the OTG port
  shows as disabled).

## v0.0.20

### Added
- **OrcaSlicer filament profiles** (`orca/`): `AD5X PLA`, `AD5X PETG` and
  `AD5X TPU`, starting points with temperatures and volumetric speed limits
  (see `orca/README.md`). Not yet tried in the Orca GUI.

### Changed
- **HelixScreen beta.11**, patches rebased onto it (0010, 0011 kept as before).
- **Moonraker** pin moved to `b559b9a`; **Klipper** pin moved to `v0.13.0-816`.
- **Orca printer profiles**: every machine G-code field is set.
- **Setup wizard: Z offset test** checks only the centre, not the whole bed
  (no full-bed mesh); the buttons say **Closer** and **Away** instead of
  `-` and `+`.
- **Setup wizard: purge box** is one row of arrows (Left, Right, Front, Back,
  Factory), so Accept and Abort fit on the page without scrolling. The 0.1 mm
  steps are gone; use 1 mm and Z offset as needed.
- **Setup wizard: bed soak** cools a warm bed first (heater off, up to 15 min
  of waiting, shown on the screen) instead of stopping with "the bed is still
  warm".
- **Setup wizard: IFS tuning** unloads filament left in the toolhead first, when
  the slot is known. If it isn't, the screen says to pull it out by hand, then Retry.

### Fixed
- **Network settings: Test Network stays on screen** when Wi-Fi and Ethernet
  are both connected. The status cards scroll above the button.
- **Wi-Fi IP shows right away** (issue #7): when wpa_supplicant's status has no
  IP address, the screen reads the address from the kernel, so a connected
  network no longer shows an empty IP.
- **No junk network names**: a hidden network whose name is all zero bytes is
  left out of the list (it showed as `\x00\x00…`).
- **Wi-Fi reachable after unplugging Ethernet** (issue #8): routes through a
  port with no cable are ignored, so the Wi-Fi replies no longer go out the
  dead Ethernet port. The printer needed a reboot before.
- **Wi-Fi band label** (issue #6): the "2.4GHz only" note follows the scan. A
  5 GHz network in the list means the radio can see 5 GHz.

## v0.0.18 (2026-10-22)
### Fixed
- **Home screen: a finger drifting to the edge no longer pages the screen**
  when the arrows page it (resistive touch): the Unload button in the corner
  is pressed reliably. Swiping still works in widget edit mode.
- **Keyboard: the second period on the number page is now an underscore**
  (`_`), for Wi-Fi passwords and commands. The period stays on the row above.
- **The purge box offset applies everywhere**: the box moves at the start
  of a print, the wipe and the nozzle brush used the fixed spot and ignored
  unit.cfg's offset; now every box move uses it (and TRASH_OFFSET's value).
- **Nozzle 10 °C hotter than the file** (245 instead of 235): a file whose
  start line is zMod's `START_PRINT` without `EXTRUDER_TEMP=` (Orca
  profiles that send their own `M104` first) got zMod's default of 245
  for the whole print. `START_PRINT` and `PRINT_START` now keep the
  temperatures the file already set and use the defaults only when it set
  none. Files that give `EXTRUDER_TEMP=` work as before.

### Added
- **Touch screen: purge box check, bed soak and summary steps** in the
  setup wizard, plus the Z offset's load cell estimate (off until
  `zoffset_estimate: 1`), Wi-Fi's Add Hidden Network in the wizard, and
  Settings > Purge Box to move the trash bin.
- **`TRASH_OFFSET X= Y= [RESET=1]`**: moves the purge box (the trash bin)
  from its factory spot (X 52.5, Y 229) and saves it, so it survives
  restarts and updates. X -10 to 10, Y -14 to 2 mm. `RESET=1` goes back to
  the value in unit.cfg. A menu entry and a wizard step can follow.
- **OrcaSlicer printer profiles for every nozzle size** (`orca/`):
  import one per nozzle (0.2 to 1.0 mm) in Orca with File > Import; each
  has the machine G-code and build area. Retraction is from the 0.6 mm
  profile, to be checked on the others (see `orca/README.md`).
- **Recommended OrcaSlicer machine G-code** (`docs/orcaslicer.md`): start,
  end, layer change and colour change G-code to paste into OrcaSlicer's
  printer settings, where the printer does the heating, mesh, first load
  and the purge at the box.

## v0.0.17 (2026-10-22)
### Fixed
- **Home screen: a finger drifting to the edge no longer pages the screen**
  when the arrows page it (resistive touch): the Unload button in the corner
  is pressed reliably. Swiping still works in widget edit mode.
- **Keyboard: the second period on the number page is now an underscore**
  (`_`), for Wi-Fi passwords and commands. The period stays on the row above.
- **The purge box offset applies everywhere**: the box moves at the start
  of a print, the wipe and the nozzle brush used the fixed spot and ignored
  unit.cfg's offset; now every box move uses it (and TRASH_OFFSET's value).
- **Nozzle 10 °C hotter than the file** (245 instead of 235): a file whose
  start line is zMod's `START_PRINT` without `EXTRUDER_TEMP=` (Orca
  profiles that send their own `M104` first) got zMod's default of 245
  for the whole print. `START_PRINT` and `PRINT_START` now keep the
  temperatures the file already set and use the defaults only when it set
  none. Files that give `EXTRUDER_TEMP=` work as before.

### Added
- **Touch screen: purge box check, bed soak and summary steps** in the
  setup wizard, plus the Z offset's load cell estimate (off until
  `zoffset_estimate: 1`), Wi-Fi's Add Hidden Network in the wizard, and
  Settings > Purge Box to move the trash bin.
- **`TRASH_OFFSET X= Y= [RESET=1]`**: moves the purge box (the trash bin)
  from its factory spot (X 52.5, Y 229) and saves it, so it survives
  restarts and updates. X -10 to 10, Y -14 to 2 mm. `RESET=1` goes back to
  the value in unit.cfg. A menu entry and a wizard step can follow.
- **OrcaSlicer printer profiles for every nozzle size** (`orca/`):
  import one per nozzle (0.2 to 1.0 mm) in Orca with File > Import; each
  has the machine G-code and build area. Retraction is from the 0.6 mm
  profile, to be checked on the others (see `orca/README.md`).
- **Recommended OrcaSlicer machine G-code** (`docs/orcaslicer.md`): start,
  end, layer change and colour change G-code to paste into OrcaSlicer's
  printer settings, where the printer does the heating, mesh, first load
  and the purge at the box.

## v0.0.16 (2026-10-21)
### Fixed
- **Nozzle 10 °C hotter than the file** (245 instead of 235): a file whose
  start line is zMod's `START_PRINT` without `EXTRUDER_TEMP=` (Orca
  profiles that send their own `M104` first) got zMod's default of 245
  for the whole print. `START_PRINT` and `PRINT_START` now keep the
  temperatures the file already set and use the defaults only when it set
  none. Files that give `EXTRUDER_TEMP=` work as before.

### Added
- **Recommended OrcaSlicer machine G-code** (`docs/orcaslicer.md`): start,
  end, layer change and colour change G-code to paste into OrcaSlicer's
  printer settings, where the printer does the heating, mesh, first load
  and the purge at the box.

## v0.0.15 (2026-10-21)

### Fixed
- **"WiFi system not ready" on the touch screen**: Wi-Fi now waits longer
  for a slow USB Wi-Fi adapter (10 s instead of 3), and a saved Wi-Fi
  file it can't read (for example one brought over from stock) is put
  aside so Wi-Fi still starts and a network can be joined again. Either
  used to leave the screen's Wi-Fi without its service.
- **A fresh install's first Z offset could overwrite the wizard's.** At
  start-up the offset carried over from stock is copied once; if a
  command was already running then (the setup wizard's Z offset step),
  the copy waited and wrote the old value over the new one afterwards.
  Found by the new emulated wizard test.
- **Setup wizard bed mesh: "Probe samples exceed samples_tolerance"**.
  The mesh step now cleans the nozzle first, as a print does (one touch
  at the bed's front edge, then a scrub along it). Plastic left on the tip
  squashed a little more at every touch, so the probe's three samples
  disagreed.

### Added
- **`logs/wifi.log`** (in Fluidd's log files): what Wi-Fi did at start:
  kernel, adapter driver, number of saved networks (no names or
  passwords), and the exact error if it didn't start. Send it along with
  `helixscreen.log` when Wi-Fi misbehaves.
- **Emulated setup wizard test on a fresh install** in every build: the
  image's own Klipper runs the wizard's steps on a newly installed data
  partition (with a Z offset carried over from stock), and the saved
  results are checked.

## v0.0.14 (2026-10-21)

### Fixed
- **`SAVE_CONFIG` after `PROBE_CALIBRATE`, `Z_OFFSET_APPLY_PROBE` or
  `PID_CALIBRATE`** no longer fails with "conflicts with included value".
  A probe Z offset becomes the printer's saved Z offset (the same first
  layer; the one the touch screen shows and every print uses), and PID or
  input shaper results go to `ad5x-tuning.cfg`, like the setup wizard's.
- **Setup wizard Z offset no longer scrapes the bed**: the test patch now
  starts fresh every time at 0.1 mm, a little high, instead of at the
  offset already saved (which after an install from stock or zMod was
  never tested on Kiln OS). Lower it with - until the lines touch and
  flatten, then Accept.
- **Hidden Wi-Fi networks** saved on the Flashforge screen are found
  now: every saved network is searched for by name (stock saves only the
  name and password). New hidden networks: Settings > Connection > Network
  Settings > Add Hidden Network (the setup wizard lists visible networks
  only).

## v0.0.13 (2026-10-21)

### Fixed
- **Wi-Fi works without Ethernet**: Wi-Fi now always starts, so the
  touch screen can find and join networks and remembers them: in the
  setup wizard, or any time in Settings > Connection > Network Settings.
  Before, a printer installed without Ethernet had no way to get online.
  The networks saved on the Flashforge screen come over on the first
  start.

### Added
- **Wi-Fi switch**: if you only use Ethernet, turn Wi-Fi off in Settings >
  Connection > Network Settings; it stays off after a restart (it comes
  back on by itself only when no Ethernet is connected, so the printer
  can't be cut off).

## v0.0.12 (2026-10-21)

### Changed
- **New home screen on the touch screen**: nozzle and bed temperature,
  fans and notifications along the top, a big print status card (progress,
  file, layer, time left; the last print when idle), and on the right the
  IFS slots, Preheat/Cool Down, the light switch, the live Z offset (tap
  it for baby steps), Motion and Unload (Preheat/Cool Down and Unload are
  greyed out while a print is running or paused). The printer
  picture, temperature graph (tap a temperature to open it) and tips are
  gone. A home screen you never rearranged switches to it with the update;
  one you edited stays as it is.

## v0.0.11 (2026-10-20)

### Added
- **Auto-refill settings**: `IFS_AUTO_REFILL MATCH=exact|similar|any` picks
  how close a backup spool's colour must be (default similar). The printer
  shows which slots back each other up, and a print that loads a slot with
  no backup gets a notice instead of a surprise pause later. A spool put
  in during a print is fed in when a refill needs it.
- **Nozzle size** in the setup wizard (after the time zone) and in
  Settings on the touch screen, or `SET_NOZZLE_SIZE SIZE=0.6`: kept in the
  printer's `nozzle.cfg`. The defaults stay for the 0.4 mm nozzle; line
  widths, purge lengths and the first-layer test follow the setting.
- `BED_SOAK_ENABLE ENABLE=0|1`: the bed heat soak on or off for every
  print (saved; calibrations are kept).
- **Bed heat soak on the touch screen** (Settings > Bed Heat Soak): on/off,
  the calibrated times, and Calibrate with progress and Stop.
- After a nozzle change in Settings, the screen offers just the hotend PID
  tune and the first-layer Z offset test, not the whole setup
  (`SETUP_WIZARD_STEP STEP=pid HEATERS=extruder`).

### Fixed
- The speaker played nothing: the PWM driver refuses to switch off a
  channel that was never set up, which the player did before every note.

### Changed
- **Our 6.6 kernel always.** No more choice of kernel (`ad5x-kernel own`
  / `stock` are gone): Kiln OS runs our kernel on every printer, new
  installs included. The stock kernel stays in its boot slot only as the
  fallback when a start of ours fails, until an update brings another
  release of ours (`ad5x-kernel retry` tries again).

- Bed soak calibration holds the nozzle at its temperature for 5 minutes
  before heating the bed (`NOZZLE_SOAK=`), so the hotend still growing
  isn't counted as bed movement.
- Bed soak calibration copes with the load cells' scatter (about 0.03 mm):
  readings are averaged over 3 rounds and "settled" means within 0.02 mm,
  so it ends on its own instead of running 25 minutes; the saved time is
  the centre's (where the Z check probes), with the slowest corner's
  alongside.
- zMod's `START_PRINT` (zMod-sliced files) passes `SOAK=` on to
  `PRINT_START`; the soak applied to those files already.
- A cooler bed than the calibrated one never soaks longer than measured
  (a 55 °C PLA print after the 60 °C calibration: 420 s, not 565 s).
- A bed temperature without its own calibration uses the nearest one,
  scaled by how far the bed heats (an 80 C PETG print after a 60 C
  calibration soaks longer, not shorter); at most 10 minutes.

## v0.0.7

### Added
- **The speaker works:** short chimes when a print starts, finishes,
  fails or pauses and when the IFS auto-refills; `M300` beeps and zMod's
  `PLAY_MIDI FILE=` plays your own MIDI files (config folder `midi/`).
  On/off, volume and the sound per event on the touch screen (Settings >
  Sound > Printer sounds) or with `SOUND_SETUP`. HelixScreen's own sounds
  play on it too.
- **Time zone** as the first step of the setup wizard (also in "Run Setup
  Wizard"), for the screen's clock.
- **Plugins on the touch screen:** Settings > Plugins switches plugins on
  and off and installs, updates and removes the ones from the catalog
  (Notifications, Timelapse, Spoolman). No SSH, no reboot: Moonraker
  restarts by itself when needed. Console: `INSTALL_PLUGIN NAME=`,
  `UPDATE_PLUGIN`, `REMOVE_PLUGIN` (plugin API 1.4).

### Changed
- **Bed heat soak** before the Z check: the bed waits a little after
  reaching its temperature when it started cold, so the plate has stopped
  growing when Z is measured; the purge and brushing count. How long:
  measured on your printer with `BED_SOAK_CALIBRATE BED=80` (probes the
  centre and corners until they stop moving, saved per temperature), else
  3 s per degree the bed rose, at most 10 minutes. Optional "probe until
  stable" mode; `PRINT_START SOAK=` overrides; settings in the printer's
  `macros/print_start.cfg`.

## v0.0.6

### Added
- `git` on the printer, so plugins from their own repositories can be
  installed and then updated from Fluidd (docs/plugins.md).
- Plugin API 1.3: plugins can bring Python libraries and Moonraker
  components. Two new plugins use it:
  [kiln-notify](https://github.com/djvalic/kiln-notify) (notifications with
  a photo to Telegram, Discord, ntfy, e-mail and 100+ more) and
  [kiln-timelapse](https://github.com/djvalic/kiln-timelapse) (timelapse
  videos, with ffmpeg built for the printer).

### Changed
- The Spoolman plugin moved to its own repository,
  [kiln-spoolman](https://github.com/djvalic/kiln-spoolman), and updates
  from Fluidd on its own. It is no longer in the image.

### Fixed
- Installed updates no longer pile up on the data partition (each
  left an ~80 MB copy behind; 26 of them filled 2 GB). Only the latest is
  kept, and earlier ones are removed when the next update is staged.
- The recovery OS shows its release and real build date (it showed a
  fixed 2026-06-16).

## v0.0.5

### Added
- **Power-loss recovery.** While printing, the print's state is saved every
  10 s. After a power cut, `RESUME_INTERRUPTED CONFIRM=1` continues the
  print where it stopped (no Z homing into the part); `CLEAR_INTERRUPTED`
  forgets it.
- **IFS auto-refill** (off by default, `IFS_AUTO_REFILL ENABLE=1`): when a
  slot runs out mid-print, the printer switches to another slot with the
  same material and colour and carries on.
- **OrcaSlicer filament sync:** the IFS slots (material, colour,
  temperature) appear in Moonraker's `lane_data`, which OrcaSlicer's
  Moonraker printer agent reads. See docs/orcaslicer.md.
- **Spoolman plugin** (shipped, off): a Spoolman spool per IFS slot; the
  loaded slot's spool becomes the active one.
- **Recovery OS updates itself** together with the main OS.
- Releases publish their source code (GPL).

### Changed
- Starts about 20 s faster (11.6 s from start-up to ready, was 33 s).
- The clock starts at the last known time instead of 1970 until the
  network time is there.
- Smaller image (79 MB, was 92 MB): Python libraries as bytecode only.
- HelixScreen v1.1.0-beta.10.
- Klipper's `PID_CALIBRATE` now suggests about half the values it used
  to (an upstream fix). If temperatures oscillate, run the PID step again.
