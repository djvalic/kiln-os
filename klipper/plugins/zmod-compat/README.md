# zmod-compat

Lets G-code and slicer profiles made for zMod print on this system. zMod's
macro names and parameters, mapped onto this system's own macros. On the
AD5X (the part `ad5x.cfg`), all of the table below; on the Creator 5 (the
part `creator5.cfg`), `START_PRINT` and `END_PRINT` only, run as its
`PRINT_START` and `PRINT_END` (docs/zmod-compat.md, "The Creator 5"):

| zMod | Here |
|---|---|
| `START_PRINT EXTRUDER_TEMP= BED_TEMP=` (`FORCE_LEVELING`, `FORCE_KAMP`, `TOOL=`) | `PRINT_START` (which draws the prime line; Z as `KILN_Z_MODE` says, `MESH_TEST=` / `PRINT_LEVELING=` here only get a line, as zMod's `START_PRINT` ignores them); `LINE_PURGE` after it only when that line is off (`variable_prime_line: 0`); a missing temperature: the one the file already set, else 245 / 80; one that is not a number (an unexpanded placeholder), a nozzle outside 170-350 C or a bed above 130 C stops the start with an error (bed 0 = off is accepted) |
| `END_PRINT` | `PRINT_END` (optional IFS unload first, `unload_filament: 1`: the bed goes off before it; a failed unload still switches the heaters and part fan off) |
| `SAVE_ZMOD_DATA USE_TRASH_ON_PRINT=0|1|2` | the purge mode (`use_trash_on_print`, read by the `nopoop` plugin); other zMod settings: a line says where they are here, nothing saved |
| `SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=0|1` | the tool map at `START_PRINT` (saved as `auto_assign_colors`): 1 or not set (default) matches the file's tools to the loaded slots for the print, as zMod; 0 keeps the printer's map mode and tool map (fixed, or `IFS_MAP_TOOL` / the screen's choice) |
| `SAVE_ZMOD_DATA MESH_TEST=0-4`, `PRINT_LEVELING=0|1` | Z before each print, `KILN_Z_MODE`: `MESH_TEST` 3, 4 `auto` (further off than 0.30 mm it meshes the print area, zMod's 3 stops), 1, 2 `stock` (the stock centre check, not zMod's min/max test), 0 `none` (no test: the saved mesh and Z offset, nothing probed, as zMod's 0); `PRINT_LEVELING=1` `mesh`, `=0` `stock` from mode mesh. A line says how it differs; another value is refused, nothing saved |
| `_GOTO_TRASH`, `_SBROS_TRASH` | into the purge box / wipe on its edge |
| `_DISABLE_SENSOR`, `_ENABLE_SENSOR` | toolhead runout sensor off / back on |
| `TIMELAPSE_TAKE_FRAME` | nothing (moonraker-timelapse replaces it) |
| `SET_ACTIVE_SPOOL`, `CLEAR_ACTIVE_SPOOL` | Spoolman, once set up |
| `M600` | filament change: pause (every pause parks in the purge box, Kiln OS's pause park), then Z +50 mm at the box (the bed lowers; never raised back toward the nozzle); `RESUME` heats the nozzle back if it cooled, primes and brushes at the box, comes back with the bed still lowered (Y, then X), then raises the bed back over the print. With the park off (`[gcode_macro _KILN_PAUSE_PARK]` `variable_enable: False`) `M600` returns its own way as before and other pauses resume as without the plugin |
| `LINE_PURGE` | prime line; during a print skipped once `PRINT_START` has drawn its prime line, `LINE_PURGE FORCE=1` draws anyway |
| `LED_ON`, `LED_OFF`, `LED`, `M300` | chamber light, beep (none) |
| `NOZZLE_CONTROL WEIGHT=<g>` | the `nozzle-guard` plugin's limit and the guard on (`NOZZLE_GUARD ENABLE=1 THRESHOLD=<g>`); `WEIGHT=0` turns it off; no restart |
| `ZCONTROL_ON`, `ZCONTROL_PAUSE`, `ZCONTROL_AUTO`, `ZCONTROL_ABORT` / `ZCONTROL_OFF` / `ZCONTROL_STATUS` | `NOZZLE_GUARD ARM=1` / `ARM=0` / report; a hit always pauses (bed stays hot), Klipper is never stopped |
| `ZCONTROL_Z`, `SAVE_ZMOD_DATA ZCONTROL_Z=` | accepted, a line, no effect |

`TOOL=` (Bambufy's start G-code) must be a whole number or -1, as in
`PRINT_START`. Anything else loads no tool and the console shows an error:
an unexpanded `TOOL=[initial_tool]` (it used to load tool 0, issue #12), and
an empty `TOOL=`, which used to load tool 0 and now loads none. No `TOOL=`
loads none.

Keeping your own slot order: by default `START_PRINT` sends
`IFS_MAP_MODE MODE=loaded ZMOD=1`, so a zMod file's tools go to the loaded
slots by material and colour for that print and a mapping set before it
(fixed mode, `IFS_MAP_TOOL`, the screen) is not used.
`SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=0` turns that off (saved, kept over
restarts): `START_PRINT` leaves the map alone and the console shows
`START_PRINT: tool map kept (IFS map mode fixed), ...`.
`SAVE_ZMOD_DATA AUTO_ASSIGN_COLORS=1` turns the matching back on.

The nozzle commands need the `nozzle-guard` plugin (off by default); with
it off each shows one line and the file goes on printing.

Enabled by default. Full table and settings: `docs/zmod-compat.md`.
Pair with the `nopoop` plugin for zMod's prime-tower and slicer-purge
modes. Command names follow zMod (ghzserg/zmod); the macros are written
for this project.

Not here any more (1.6.0): `SET_PAUSE_NEXT_LAYER`, `SET_PAUSE_AT_LAYER`
and the `SET_PRINT_STATS_INFO` that checks them. Pause at a layer is
Mainsail's and Fluidd's, not zMod's own, and Kiln OS has it on every
printer now, with this plugin on or off (plugin API 1.24, which this
plugin asks for).
