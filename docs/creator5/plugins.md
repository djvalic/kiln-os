# Plugins on the Creator 5

As of 2026-12-12. **Wired up, tested offline only**: nothing on this page has run on a Creator 5
yet. The steps to test it on the printer are at the end.

The plugin system is the AD5X's, unchanged: the same plugin manager (`ad5x_plugins.py`), the same
plugin API (1.22), the same catalog and the same root scripts and Moonraker parts
([../plugins.md](../plugins.md), [../plugin-api.md](../plugin-api.md)). The Creator 5 conforms
to it; no interface changed for it.

## What was missing, and what does it now

| Piece | Before | Now |
|---|---|---|
| Klipper's plugin manager | Kiln's core `kiln.cfg` was already in the Creator 5's `printer.cfg`, but `device.toml` named `ad5x_plugins` as the plugin object | `[kiln_plugins]` and the `plugins-active.cfg` include come from Kiln's core `/usr/share/kiln/klipper/kiln.cfg` (`klipper/common/kiln.cfg`), which `printer.cfg` includes after `creator5.cfg` and the hardware found at start, as on every printer but the AD5X ([../devices.md](../devices.md) "Klipper config"). Kiln's name for the AD5X's `[ad5x_plugins]` (`klipper/common/extras/kiln_plugins.py`, [../devices.md](../devices.md) "Kiln names"), so Klipper has `printer.kiln_plugins` only. `creator5.cfg` has no section of its own (two would clash) |
| Root update agent (`S68ad5x-update-agent`) | AD5X-only: ended at once, so a plugin's root scripts timed out (`ENABLE_PLUGIN ... ROOT=1` waited 6 minutes) and Moonraker was never restarted after a plugin switch | Its device mode, as on the Neptune 4 Max (`device.toml` `[kiln] root_agent = true`, [../devices.md](../devices.md) "Root agent"): a plugin's root scripts, Moonraker's restart for plugins, and an install, which is refused (the image has no `/usr/lib/kiln/device/os-update`). None of the AD5X's requests run there and the Rust `kiln-agent` doesn't start. Moonraker's service, reboot and shutdown requests, the web UI and kiln-host switches and the screen's requests stay unanswered (503 after Moonraker's wait) |
| Bring-up stick (`kernel-ingenic66/creator5/kiln-pre-init.sh`) | Stubbed `S68ad5x-update-agent` on every image | Leaves it to an image with the device mode's marker (`/usr/lib/kiln/device/root-agent`, never in the AD5X's image); any other image still gets the stub |
| `device.toml` | `[kiln] plugin_object = "ad5x_plugins"`, port stage `plugins = "todo"`, `update_agent` with `kiln-agent` | `root_agent = true`, `plugin_object = "kiln_plugins"`, `plugins = "in-progress"`, `update_agent` the device mode ([device.md](device.md)) |

Already shared and unchanged, so the Creator 5 had them before this:

- which plugins fit the printer: `/etc/kiln/device.json` from `buildroot/board/creator5/device.toml`
  (`compatible` `flashforge,creator5`, its features) and the feature registry, read by the plugin
  manager (plugin API 1.22, [../plugin-api.md](../plugin-api.md) "Which printers");
- `S61klipper` writes `plugins-active.cfg` before Klipper starts and `S62moonraker` the plugins'
  Moonraker list before Moonraker starts (both through `ad5x_plugins.py`); a missing
  `plugins.cfg` is no plugins, and `ENABLE_PLUGIN` writes the file;
- `S69ad5x-plugin-boot` and `S06ad5x-early-hooks` run the plugins' boot scripts (no slot on the
  bring-up stick: no wait);
- Moonraker's `kiln_os` reads the plugin manager under either name and lists catalog plugins in
  the update manager; HelixScreen's Settings > Plugins reads `kiln_plugins` where there is no
  `ad5x_plugins` (shared patch `0126`) and sorts the list for this printer;
- the image has the shipped plugins, the catalog and its key (`klipper.mk`, both printers).

## Config order

```
printer.cfg
  /usr/share/kiln/klipper/creator5/creator5.cfg   factory defaults (image)
  /run/kiln/klipper/*.cfg    found at this start: the Pro's enclosure,
                             probe.cfg (kiln-model, S60kiln-boards-wake)
  /usr/share/kiln/klipper/kiln.cfg                Kiln's core (image)
    [kiln_plugins]
    plugins-active.cfg       enabled plugins that can run (generated)
  unit.cfg                   per-printer calibration
  SAVE_CONFIG block
```

As on the AD5X a plugin's options replace the factory defaults before it. The hardware found at
start comes before the plugins too, so a plugin may change it; `unit.cfg` and `SAVE_CONFIG` win
over both. The Creator 5's first-boot `printer.cfg` has the `kiln.cfg` line; an owner who keeps
an older `printer.cfg` of their own adds `[include /usr/share/kiln/klipper/kiln.cfg]` before
`unit.cfg`. The Creator 5 has no `macros/` folder and no `local.cfg` yet.

[../plugin-api.md](../plugin-api.md) "What every printer config provides" lists what a plugin
may rely on. The Creator 5's config has `extruder`, `heater_bed`, `pause_resume`,
`idle_timeout`, `save_variables`, `respond`, `exclude_object`, `display_status` and now the
plugin manager. **It has no `[virtual_sdcard]` (so no `print_stats`) and no `PRINT_START` /
`PRINT_END` yet**: those come with the Creator 5's print start (feature-gaps.md, Top 10 item 3).
Until then a plugin that follows prints (timelapse, Obico, notify) loads but has no print to
follow.

## Which plugins, and how the others are kept off

From the image's catalog (serial 2026121201) and shipped plugins, as the plugin manager sorts
them on the Creator 5's `device.json` (`tools/test_plugins_creator5.py` checks the main ones):

| Plugin | On the Creator 5 | Why |
|---|---|---|
| `notify` | fits | catalog `devices: ["*"]`; Apprise and a camera photo, no printer pins |
| `timelapse` | fits | `devices: ["*"]`, `hardware: ["camera"]`; the Creator 5 has the camera (`camera` true). Its ffmpeg is built for the AD5X's ABI (mips32r5, hard float, FP64, NaN 2008, glibc), which is the Creator 5's too |
| `obico` | fits | `devices: ["*"]` in the catalog entry; its own `plugin.json` names no printers (a legacy plugin), so a clone made by hand needs `ENABLE_PLUGIN NAME=obico FORCE=1`, a catalog install doesn't (the entry's declaration counts for a pinned install) |
| `diehard-pushraker`, `microspool`, `taglet` | fit | `devices: ["*"]` |
| `spoolman` | needs extra hardware (shown greyed) | needs `filament.lanes`, which the Creator 5's `device.toml` doesn't list (nothing publishes lane data for its four spools yet) |
| `tailscale` | not for this printer | needs `os.extended_memory` (the AD5X's 512 MiB boot paths) |
| `happy-hare`, `afc` | made for the AD5X | `devices: ["flashforge,ad5x"]`, `hardware: ["filament.ifs"]`; `INSTALL_PLUGIN` refuses them, `ENABLE_PLUGIN` refuses a hand clone even with `FORCE=1` (the IFS need); `owns_ifs` plugins are also skipped while no IFS answers as Klipper, which it never does here |
| `macro-pack`, `sequences`, `webslicer`, `edge`, `power-relay`, `aux-fan`, `lanetag_klipper`, `ff_nfc` | made for the AD5X | `devices: ["flashforge,ad5x"]`: `INSTALL_PLUGIN` refuses them; a hand clone needs `FORCE=1` and may drive the wrong pins or positions |
| shipped `zmod-compat` | off; `ENABLE_PLUGIN NAME=zmod-compat` for files sliced for zMod | 1.7.0: `devices` names both printers, and `parts` loads `creator5.cfg` (`tool.multi`: zMod's `START_PRINT` and `END_PRINT`, run as `PRINT_START` and `PRINT_END`) here and `ad5x.cfg` (`filament.ifs`: the AD5X's macros) on the AD5X |
| shipped `nopoop`, `bambufy-compat`, `recommend` | made for the AD5X, kept off | `devices: ["flashforge,ad5x"]`. `S05kiln-data` writes no `plugins.cfg` on the Creator 5, so none of them is on at first boot (`S05ad5x-data`'s zMod defaults are the AD5X's only); `ENABLE_PLUGIN` refuses them without `FORCE=1`. Don't force them: they are AD5X macros (IFS, purge box, probe speeds) |
| shipped `nozzle-guard` | refused, `FORCE=1` too | needs `probe.load_cell` (the AD5X's bed weighing board) |

A plugin author makes a plugin for the Creator 5 by naming it in `plugin.json` (`"devices":
["flashforge,creator5"]`, or `["*"]` with the `hardware` it needs) with `"requires_os": "1.22"`
or later ([../plugin-api.md](../plugin-api.md) "Which printers"); `tools/check_plugin.py`
checks the names. Plugins themselves were not changed for this (they are released from their
own repositories).

## Not done here

- `[virtual_sdcard]`, `PRINT_START`, `PRINT_END` (above): the print start work.
- An installed Creator 5 (eMMC, slots): `S69ad5x-plugin-boot` waits for `S99ad5x-booted`'s
  boot flag on an installed slot, which the Creator 5 doesn't write yet (up to 5 minutes, then
  the boot scripts run): follows the slot backend ([start-scripts.md](start-scripts.md)).
- The recovery OS's pin hold for plugins (`/data/ad5x/recovery-pins`, J19) is the AD5X's
  recovery OS; there is no Creator 5 recovery OS yet.
- Kiln OS updates and daily Klipper/Moonraker packages stay refused on the Creator 5 (no update
  format for it). Plugin updates (`UPDATE_PLUGIN`, the plugin list) are git and work as on the
  AD5X.

## The tests (offline)

- `tools/test_plugins_creator5.py`: the config (`[kiln_plugins]` and the include last in
  `kiln.cfg`, `printer.cfg`'s include order, none in `creator5.cfg`) and the plugin manager on the Creator 5's `device.json` with the image's catalog and
  shipped plugins (the table above), plus the AD5X unchanged.
- `tools/test_plugin_root.sh --device`: the agent's device mode with a plugin's root scripts
  and Moonraker's restart; `tools/test_printer_gate.py`: its gate (`kiln_root_agent`) on both
  printers; `tools/test_kiln_device.py`: the marker only with `root_agent`.

## On the printer (not run yet)

On the bring-up stick, with an image built from this branch, on the Creator 5 Pro. No heater
or motion step is needed, so the boards may stay on their current firmware.

1. Build the Creator 5 image and copy its root and `kernel-ingenic66/creator5/kiln-pre-init.sh`
   to the stick as for any bring-up run ([install.md](install.md)).
2. Boot. In the stick's `kiln-c5/log/kiln-pre-*.txt`: "not stubbed: S68ad5x-update-agent (the
   image has its device mode)", and stubs for the others.
3. Over SSH: `ls /usr/lib/kiln/device/root-agent` exists; `ps | grep update-agent` shows the
   agent (one loop, no screen loop);
   `/data/ad5x/kiln-log/agent.log` has no error. `/data/ad5x/plugins-root/` exists.
4. Klipper on (`/data/ad5x/klipper.enable`, as for any Klipper test): `klippy.log` has no
   plugin warning; in the console `LIST_PLUGINS` prints plugin API 1.22 and the shipped plugins
   as made for the AD5X; Moonraker's `printer/objects/list` has `kiln_plugins` and no
   `ad5x_plugins`.
5. `ENABLE_PLUGIN NAME=zmod-compat RESTART=0`: refused ("Made for the AD5X ..."); nothing in
   `plugins.cfg`.
6. HelixScreen: Settings > Plugins shows; notify, obico and timelapse under available,
   happy-hare and afc only with "Show plugins for other printers".
7. `INSTALL_PLUGIN NAME=notify ENABLE=1` (Wi-Fi needed): cloned into `/data/ad5x/plugins/notify`,
   `plugins.cfg` has its line, Klipper restarts, and the agent log says "restarting Moonraker
   (plugins changed)"; Moonraker's log shows notify's component loading. `NOTIFY_SETUP` answers.
8. The same for timelapse (Fluidd shows the Timelapse tab after Moonraker's restart) and obico
   (`OBICO_LINK` answers; linking to the Obico server is optional).
9. A root script: a test plugin of your own with `root/install.sh` writing a file and
   `"devices": ["*"]`, `ENABLE_PLUGIN NAME=... ROOT=1`: done within seconds (not the 6 minute
   timeout), `/data/ad5x/kiln-log/plugins-root.log` has its run; `DISABLE_PLUGIN` runs
   `uninstall.sh`.
10. Moonraker's update page lists the catalog plugins.
11. The AD5X's requests untouched: as user `klipper`, `echo on > /data/ad5x/kiln-update/memory-mode`;
    the device mode leaves it unread (nothing in the agent log, no status; Moonraker itself
    answers 409 `not_available` for it on this printer); remove the file afterwards.
12. `DISABLE_PLUGIN` / `REMOVE_PLUGIN` each plugin; reboot; no plugin boot script left running.

Report what steps 7 to 9 show in the Moonraker and agent logs; step 11 checks that the device
mode runs none of the AD5X's requests on the printer.
