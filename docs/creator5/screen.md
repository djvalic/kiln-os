# The Creator 5's screen (HelixScreen)

What HelixScreen 1.2 (Kiln's build, `HELIX_KILN_CREATOR5`) shows on a Creator 5 or 5 Pro that
runs Kiln's draft Klipper config (`klipper/creator5/`), what Kiln changes for it, and what is
left for the tool changer work. Patches: `buildroot/patches/creator5/helixscreen/` (Creator 5
only; the AD5X build never applies them). None of this is tested on a printer yet.

## Upstream's Creator 5 support

HelixScreen already knows the machine:

- **Board identity** (`src/platform/board_identity.cpp`): `Creator5` or `Creator5Pro` from
  `VERSION_CODENAME` in `/etc/os-release`; it sets the panel (480 x 800 turned 90 degrees), the
  touch fit and the cache folder. It does not set the printer type.
- **Printer database** (`assets/config/printer_database.json`): "FlashForge Creator 5" and
  "FlashForge Creator 5 Pro", both `enclosed`, each with its picture and preset (`creator5`,
  `creator5_pro`), and a print start profile for Z-Mod's narration. Detection keys on objects
  Kiln's config doesn't have (`ff_toolchange`, `creator5_toolchanger`,
  `gcode_button extruder_grab1`); Kiln's four extruders score both entries the same.
- **Presets** (`assets/config/presets/creator5*.json`): written for stock Klipper and Z-Mod
  (`fan_generic fanM106`, `heater_fan heat_fan`, `led chamber_led`, `fd_ex0..3`, Park Tool
  `TOOLCHANGE_PARK`, Bed Mesh `BED_MESH_CALIBRATE`).
- **Tool changers** (`src/printer/ams_backend_toolchanger.cpp`, `toolchanger_addon.cpp`,
  `tool_state.cpp`): klipper-toolchanger's `toolchanger` and `tool T<n>` objects, plus three
  add-ons that drive the swap themselves: MedusaHC, Z-Mod's `zmod_color` (`_T_IN T=<n>`,
  `_T_OUT`) and Reforge's `ff_toolchange` (`SELECT_TOOL T=<n>`, a read-only `toolchanger` view
  built from the dock and grab sensors). With one of them the home screen shows the tool switcher
  and the filament screen each tool as a slot.

## What the draft config gets, before Kiln's patches

The first settings (`buildroot/board/creator5/helixscreen-settings.json`) name the `creator5`
preset and the type "FlashForge Creator 5". At the first start HelixScreen merges that preset.

| Area | What showed | Why |
|---|---|---|
| Name and picture | Creator 5 on both models | The seed's type is never revisited: detection runs only while no type is saved, and the board identity (Kiln's `kiln-model` sets `Creator5Pro`) doesn't touch it |
| Home: temperatures | One Nozzle Temperature tile (the active extruder, `extruder`) | No tool changer object, so upstream's layout for a single-nozzle printer |
| Home: bed | Bed Temperature reads 0 | It reads `heater_bed` only; the draft has `temperature_sensor bed` (the bed heater is off until the main board runs Kiln's firmware) |
| Home: chamber | Nothing on a Creator 5; on a Pro no chamber temperature (the filament sensor and the light take the slot's two cells) | Gated on the objects, which follow kiln-model's extras (`creator5-pro.cfg`) |
| Fans | Part and hotend fan roles named objects Kiln lacks (healed at discovery where HelixScreen can guess the replacement) | Stock names in the preset |
| Light | "Configured LED strip not found" | The preset names `led chamber_led`; Kiln's light is `output_pin chamber_light`, which discovery finds by itself |
| Filament sensors | The preset's four runout switches (`fd_ex0..3`) missing; Kiln's `filament_t0..3` unassigned | Stock names |
| Cool Down | Stopped at "unknown heater" after the four extruders | It names `heater_bed` (and `chamber_heater` on the Pro), neither in the draft |
| Macro buttons | Hidden | The preset's Park Tool and Bed Mesh entries aren't read at run time; the quick buttons follow macros the printer has, and the draft defines none |
| Tool switching | A tool change from the screen sends `T0`..`T3`, which don't exist | No tool change in the draft yet |
| Filament screen | No slots (no filament system, no tool changer) | Same |
| Chamber heater | No controls | Disabled in the draft |

## What Kiln changes (creator5 patches)

| Patch | Change |
|---|---|
| `0121-creator5-presets-kiln-objects` | Both presets name Kiln's objects: part fan `fan`, hotend fan `heater_fan hotend_fan`, no LED strip (discovery finds the Pro's light), runout switches `filament_t0..3`, Cool Down `TURN_OFF_HEATERS` (whatever heaters the config has), no stock macro entries. The Pro's chamber names stay: they are Kiln's, and a missing one falls back to what discovery finds |
| `0122-creator5-type-follows-kiln-model` | While the saved type is one of the two Creator 5 names, it follows the board identity (os-release, from `kiln-model`), and the preset with it: a Pro shows its name and picture and gets `creator5_pro` |
| `0123-creator5-home-layout-nozzle-temps` | Home layout for the 800 x 480 panel (`panel_widgets/creator5*/home.json`), below |

Home layout (tracks of half a cell, 12 x 8):

```
printer | nozzle | bed      | fans  | notifications
picture | temps  | filament | light | chamber temp
print status                | temperature graph
```

Nozzle Temperatures lists the four hotends. The light and chamber cells are gated on their
objects, so a Creator 5 leaves them empty. A home layout the owner has edited is kept. Once a
tool changer object is there, upstream's tool changer arrangement takes over (tool switcher, no
temperature tiles).

The chamber controls already follow the hardware: the chamber sensor, heater and fans are
Klipper objects only where `kiln-model` included `creator5-pro.cfg`, and HelixScreen shows a
chamber control only for an object it found. No change was needed for that.

## Left for the tool changer work (design, not implemented)

**Klipper side first.** HelixScreen drives a changer through objects, not macros. The cheapest
fit for Kiln's tool change (once grip and dock moves are understood, `docs/creator5/klipper.md`)
is an extra that publishes what Reforge's `ff_toolchange` does:

- a `toolchanger` object with `tool_number` (-1 none, -2 sensors disagree) and `status`
  (`ready`, `changing`, `picking`, `dropping`, `error`) read off `dock1..4` and `grip1..4`, and
  `tool_names`, `tool_numbers`;
- `tool T0`..`tool T3` objects with `extruder`, `fan`, `active`, `mounted`;
- `SELECT_TOOL T=<n>` and `UNSELECT_TOOL`, and `T0`..`T3` macros that call them (slicers emit
  `Tn`).

With those, upstream's tool changer backend shows the tool switcher, per-tool slots, the
mounted tool on the print status, and tool changes from the screen. A `toolchanger_addon.cpp`
provider row for Kiln (detected by its own object name, `owns_swap`, `SELECT_TOOL T=` as the
select prefix, `toolchanger_is_a_view`) is a small creator5 patch then; the Reforge row is the
model. Publishing klipper-toolchanger's object shape keeps Mainsail and Fluidd working too.

**Screen side, after that:**

- The `creator5` print start profile parses Z-Mod's console text; Kiln's `PRINT_START` should
  either print the same step lines or get its own profile.
- Per-tool offsets: upstream reads them from klipper-toolchanger or the add-ons
  (`tool_offsets.cpp`); Kiln's calibration (eddy probe on each tool) needs a reader once it
  exists.
- Per-tool filament: the four runout switches already carry their lanes; the motion sensors
  (`motion_t0..3`) all follow `extruder`, which is only right for the mounted tool. Map them to
  tools when the tool change sets the active extruder.
- Bed Temperature: becomes right by itself once `heater_bed` is enabled. Until then the bed
  thermistor shows in the temperature graph and Temperature Sensors, not on the bed tile.
- `enclosed`: the database marks the Creator 5 enclosed; Kiln treats the enclosure as a Pro
  extra. It only decides whether a chamber tile is offered (the tile still needs a sensor) and
  the bed drying wording. Change it in the database if it matters.
- Macro buttons: once Kiln defines `CLEAN_NOZZLE`, `LOAD_FILAMENT`, `UNLOAD_FILAMENT` and a bed
  mesh, the quick buttons find them by name; nothing to seed.

## Test on the printer

After an install on a fresh data partition (or with `/data/ad5x/helixscreen/config/settings.json`
removed so the seed is copied again):

1. In `settings.json`, `printers.default`: `type` "FlashForge Creator 5" and `preset`
   `creator5` on a Creator 5, "FlashForge Creator 5 Pro" and `creator5_pro` on a Pro. With the
   screen's log at info or debug, `helixscreen.log` has `Kiln OS: printer type ... (kiln-model)`
   on a Pro's first start and `Applied preset`.
2. Home: the Creator 5 (or 5 Pro) picture and name; Nozzle Temperatures with four rows beside
   it; on a Pro the filament, light and chamber cells, on a Creator 5 the filament cell only.
3. `settings.json`: `fans.part` is `fan`, `fans.hotend` `heater_fan hotend_fan`, `leds.strip`
   empty, the sensors `filament_switch_sensor filament_t0..3`; no "LED strip not found" toast.
4. Heat one hotend from Nozzle Temperatures, then Cool Down: all heaters go to 0 with no
   "unknown heater" error in the console.
5. `kiln-model set model Creator5Pro` on a Creator 5 (and back with `auto`), restart
   HelixScreen: the type and picture follow.
