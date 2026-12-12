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
| Klipper's plugin manager | Not in the Creator 5's config: no `ENABLE_PLUGIN`, no `printer.kiln_plugins`, no plugin loaded | `[kiln_plugins]` at the end of `klipper/creator5/creator5.cfg`, then `plugins-active.cfg` (below). Kiln's name for the AD5X's `[ad5x_plugins]` (`klipper/extras/kiln_plugins.py`, [../devices.md](../devices.md) "Kiln names"), so Klipper has `printer.kiln_plugins` only. `factory_cfg` names `creator5.cfg` (the AD5X's default is its `ad5x.cfg`) |
| Root update agent (`S68ad5x-update-agent`) | AD5X-only: ended at once, so a plugin's root scripts timed out (`ENABLE_PLUGIN ... ROOT=1` waited 6 minutes), Moonraker was never restarted after a plugin switch, and Moonraker's service, reboot and shutdown requests answered 503 | Runs on every printer. On another printer it takes the AD5X's requests (`install`, `kernel-retry`, `boot-recovery`, `return-stock`, `memory-mode`, `ifs-firmware`, the Rust agent's `step install-app`) out of its folder unread and refuses them ("this image has no ... on this printer", which Moonraker reports as `not_available`); the Rust `kiln-agent` is not started there. Everything else as on the AD5X: plugin root scripts, `restart-moonraker`, `service`, `reboot`, `shutdown`, `webui`, `kiln-host`, the screen's password reset ([start-scripts.md](start-scripts.md)) |
| Bring-up stick (`kernel-ingenic66/creator5/kiln-pre-init.sh`) | Stubbed `S68ad5x-update-agent` on every image | Leaves it to a Creator 5 image (`lib/printer.sh` says `creator5`), which gates it itself; any other image (the AD5X's, an image without `printer.sh`) still gets the stub |
| `device.toml` | `[kiln] plugin_object = "ad5x_plugins"`, port stage `plugins = "todo"`, `update_agent` with `kiln-agent` | `plugin_object = "kiln_plugins"`, `plugins = "in-progress"`, `update_agent` the shell agent only ([device.md](device.md)) |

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
    [kiln_plugins]
    plugins-active.cfg       enabled plugins that can run (generated)
  /run/kiln/klipper/*.cfg    found at this start: the Pro's enclosure,
                             probe.cfg (kiln-model, S60kiln-boards-wake)
  unit.cfg                   per-printer calibration
  SAVE_CONFIG block
```

As on the AD5X a plugin's options replace the factory defaults before it. Unlike the AD5X, the
hardware found at start (`creator5-pro.cfg` through `enclosure.cfg`, `probe.cfg`) comes after
the plugins, so its sections win over a plugin's; the plugin include sits in `creator5.cfg` so
that a `printer.cfg` written at an earlier first boot gets it with the image. The Creator 5 has
no `macros/` folder and no `local.cfg` yet.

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
| shipped `zmod-compat`, `nopoop`, `bambufy-compat`, `recommend` | made for the AD5X, kept off | `devices: ["flashforge,ad5x"]`. `S05kiln-data` writes no `plugins.cfg` on the Creator 5, so none of them is on at first boot (`S05ad5x-data`'s zMod defaults are the AD5X's only); `ENABLE_PLUGIN` refuses them without `FORCE=1`. Don't force them: they are AD5X macros (IFS, purge box, probe speeds) |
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

- `tools/test_plugins_creator5.py`: the config ([kiln_plugins], its `factory_cfg`, the include
  last) and the plugin manager on the Creator 5's `device.json` with the image's catalog and
  shipped plugins (the table above), plus the AD5X unchanged.
- `tools/test_agent_printer.py`: one round of `S68ad5x-update-agent` per request (a plugin's real
  `root/install.sh` included). The AD5X (os-release AD5X, none, no file): the same answers,
  programs, logs and files as the script without its gate. The Creator 5 and 5 Pro: the AD5X's
  requests refused with none of the AD5X's programs run, the others answered as on the AD5X.
- `tools/test_printer_gate.py`: `S68ad5x-update-agent` is now partly gated (its static checks,
  start and stop on both printers).

## On the printer (not run yet)

On the bring-up stick, with an image built from this branch, on the Creator 5 Pro. No heater
or motion step is needed, so the boards may stay on their current firmware.

1. Build the Creator 5 image and copy its root and `kernel-ingenic66/creator5/kiln-pre-init.sh`
   to the stick as for any bring-up run ([install.md](install.md)).
2. Boot. In the stick's `kiln-c5/log/kiln-pre-*.txt`: "not stubbed: S68ad5x-update-agent",
   and stubs for the other eight.
3. Over SSH: `ps | grep update-agent` shows the agent and its screen loop;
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
10. Fluidd's Restart Klipper (service request through the agent) works; Moonraker's update
    page lists the catalog plugins.
11. The AD5X requests refused: as user `klipper`, `echo on > /data/ad5x/kiln-update/memory-mode`;
    within 3 s `/data/ad5x/kiln-update/status` says "refused: this image has no memory-mode on
    this printer (the AD5X's only)" and the agent log says why; nothing else happens.
12. `DISABLE_PLUGIN` / `REMOVE_PLUGIN` each plugin; reboot; no plugin boot script left running.

Report what steps 7 to 9 show in the Moonraker and agent logs; step 11 checks the agent's split
on the printer.
