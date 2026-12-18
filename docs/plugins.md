# Plugins

Optional features, switched on and off per printer, without touching the
system image or the printer's own config files by hand. Shipped plugins
come with the image; anyone can publish their own as a git repository.
The interface plugins may rely on is in `docs/plugin-api.md`.

## Where things live

| What | Where | Changed by |
|---|---|---|
| Shipped plugins | `/usr/share/ad5x/plugins/<name>/` (read-only image; repo `klipper/plugins/`) | System updates only |
| Other people's and your own plugins | `/data/ad5x/plugins/<name>/` (owned by user `klipper`); `plugins` in Fluidd's file manager | You (Fluidd, SSH), or Moonraker's update manager; never system updates |
| Which plugins are on | `printer_data/config/plugins.cfg` | `ENABLE_PLUGIN` / `DISABLE_PLUGIN`, or you |
| Moonraker parts of the enabled plugins | `printer_data/config/moonraker-plugins.conf` (generated) | Klipper and `S62moonraker`; don't edit |
| Root's copies of the plugins' root scripts, and their boot scripts | `/data/ad5x/plugins-root/` (owned by root) | The update agent, when a plugin with root scripts is enabled, updated or disabled (`docs/plugin-root-hooks.md`) |
| Plugin manager | `klipper/common/extras/ad5x_plugins.py`, `[ad5x_plugins]` in `ad5x.cfg` (other printers: `[kiln_plugins]` in Kiln's core `kiln.cfg`, `docs/creator5/plugins.md`) | System updates |

`printer_data/config` is `/home/klipper/printer_data/config`, the same as
`/data/ad5x/printer_data/config`.

`printer_data/config/plugins` is a link to `/data/ad5x/plugins`, so
Fluidd's file manager (**Configuration**) shows the plugins as the
`plugins` folder: upload a plugin folder there (**Upload Folder**), and
open and edit your own plugins' files like config files (some are
read-only, see below). Moonraker's `kiln_os` component makes the link
when it starts and nothing has that name; your own
`plugins` file, folder or link in the config folder is left alone (the
plugins are then not shown). Moonraker keeps `.git` folders out of reach.
The plugin files are left out of Moonraker's flat file list of the config
folder (`server.files.list`, Moonraker patch 0008), which Mainsail and
Fluidd ask for at each page load: with big plugins it took a minute on
the AD5X. Browsing the folder, editing and uploading work as before.
Uploading runs nothing: `root/` scripts need `ENABLE_PLUGIN ... ROOT=1`
(`docs/plugin-root-hooks.md`).

Some plugin files are shown read-only in Fluidd, with a lock. Fluidd
then doesn't offer to save them.

- Plugins that Moonraker's update manager keeps up to date (a
  `type: git_repo` section in their `moonraker.conf`). All the catalog
  plugins are like this: `notify`, `timelapse`, `spoolman` and
  `happy-hare`. This is by design: Moonraker doesn't let anyone change a
  repository it updates. It applies while the plugin is enabled.
- Files that Moonraker can't write (Moonraker patch 0010). Moonraker runs
  as user `klipper`. A plugin folder copied in as root over SSH belongs to
  root, so Moonraker can't save its files. This fixes it:

  ```
  chown -R klipper:klipper /data/ad5x/plugins/<name>
  ```

A plugin of yours with the same name as a shipped one replaces it (its
directory is the one used).

## Using plugins

On the touch screen: **Settings > Plugins** lists the installed plugins
with an on/off switch each, and the catalog's plugins with an Install
button (HelixScreen, our patch `0005`). The same from the console
(Fluidd, HelixScreen, or a macro):

```
LIST_PLUGINS
ENABLE_PLUGIN NAME=recommend
DISABLE_PLUGIN NAME=recommend
```

These are zMod's command names, so its `name=` spelling works too.
`ENABLE_PLUGIN` and `DISABLE_PLUGIN` edit `plugins.cfg`, then restart
Klipper (`RESTART=0`: write only, restart later). They refuse:

- during a print (paused counts);
- an unknown name (the message lists what there is);
- a plugin whose `requires_os` doesn't fit this system's plugin API, whose
  `plugin.json` is missing or broken, which needs a plugin that is off
  (`requires`), or which can't be on together with one that is on
  (`conflicts`, either side may declare it), or which drives the IFS
  (`owns_ifs`) while another enabled plugin does;
- disabling a plugin that another enabled plugin requires;
- a plugin with root scripts (a `root/` folder with `install.sh`,
  `update.sh` or `uninstall.sh`) without `ROOT=1` (below).

`LIST_PLUGINS` shows the plugin API version, then one line per plugin:
`[on]`/`[off]`, name, version, shipped or user, author, description, and
notes (requires, conflicts, incompatible, "until RESTART" when the file
and the running Klipper differ, "missing" for an enabled plugin whose
directory is gone). The same data is in `printer.ad5x_plugins`
(`api_version`, `enabled`, `available`, `warnings`).

If a plugin stops Klipper with a config error, `DISABLE_PLUGIN` and
`LIST_PLUGINS` still work from the console (they are available while
Klipper isn't ready, as long as the error comes from the plugin's own
sections). Otherwise delete the plugin's line in `plugins.cfg` (Fluidd's
config editor) and `RESTART`.

`plugins.cfg` is a plain Klipper file with one line per enabled plugin:

```
[include /usr/share/ad5x/plugins/zmod-compat/plugi[n].cfg]
```

The `[n]` makes the path a pattern: a plugin that disappears (deleted, or
dropped from a later image) is skipped instead of stopping Klipper, and
`LIST_PLUGINS` reports it as missing. Hand edits are kept; the commands
only add or remove plugin lines (and drop duplicates).

### Plugins that run code as root

Some plugins need root for a step, like zMod's plugins do: an nginx server,
a device permission, a boot-time service. They ship scripts in a `root/`
folder, and enabling one says so: "runs code as root". Read the scripts in
the plugin's `root/` folder, then:

```
ENABLE_PLUGIN NAME=myplugin ROOT=1
```

On the touch screen, switching such a plugin on in Settings > Plugins asks
first: it says the plugin runs some of its code as root and to turn it on
only if you trust where it comes from. Turn On sends the command above
(HelixScreen patch `0097`). A plugin installed from the catalog there stays
off until you switch it on this way.

`root/install.sh` runs as root first; the plugin is switched on only when it
succeeded. After that, `root/update.sh` runs by itself when the plugin is
updated with git (`UPDATE_PLUGIN`, Moonraker's update manager), and
`root/uninstall.sh` when it is disabled or removed. A `root/` changed any
other way (uploaded or edited in Fluidd, copied in) waits for
`ENABLE_PLUGIN NAME=myplugin ROOT=1`. Nothing of
it runs during a print. Enable only plugins you trust: these scripts can do
anything on the printer. The details, for plugin authors too, are in
`docs/plugin-root-hooks.md`; the log is
`/data/ad5x/kiln-log/plugins-root.log`.

On a printer other than the AD5X, root scripts run where its image has the
root agent's device mode (`docs/devices.md`, "Root agent"; today the
Neptune 4 Max, `docs/neptune4max/updates.md`). Without it, `ROOT=1` is
refused at once ("no root update agent here").

## How they are loaded

`ad5x.cfg` (read-only, in the image) ends with:

```
[ad5x_plugins]
[include /home/klipper/printer_data/config/plugins-activ[e].cfg]
```

`plugins-active.cfg` is `plugins.cfg` as Klipper should read it: the
same lines, but the include line of each enabled plugin that can't run
is commented out with the reason. Such a plugin is skipped entirely (no
config, no Python extras, no Moonraker part) and Klipper shows one
warning for it: it is missing, its `plugin.json` is bad, its
`plugin.cfg` doesn't parse, its `requires_os` doesn't fit this system,
a plugin it `requires` isn't loaded (off, or skipped itself), it
`conflicts` with a plugin listed before it, or it drives the IFS
(`owns_ifs`) while the IFS didn't answer as Klipper firmware at this boot
(Kiln's IFS module runs the IFS then) or a plugin listed before it drives
it already (only one can; the warning names both) (`docs/plugin-api.md`).
`LIST_PLUGINS` marks it "skipped". `plugins.cfg` itself is not changed:
fix the cause or `DISABLE_PLUGIN`.

The file is generated next to `plugins.cfg` (don't edit it). Klipper
writes it just before it reads its config, at every start, `RESTART`
and `FIRMWARE_RESTART` (host Klipper patch 0009, `docs/ad5x/klipper-fork-diff.md`),
so hand edits of `plugins.cfg` apply at the next restart as before, also
after a start that stopped with a config error. It is also written when
plugins are switched, installed or updated, and by `S61klipper` before
Klipper starts (`ad5x_plugins.py klipper`, for a daily Klipper package
without patch 0009). Klipper warns "RESTART to load them" if it ever
finds the list behind `plugins.cfg`. With an older OS whose `ad5x.cfg`
still includes `plugins.cfg` itself (a newer daily Klipper package on
it), the list isn't used: a skipped plugin's extras and Moonraker part
stay out, but its config is read as before.

The `[e]` makes the include optional: no file, no error. So the
order of the whole config is: factory defaults (`ad5x.cfg`, with
`ifs.cfg` and `setup.cfg` / `ad5x-tuning.cfg`), the printer's editable
macros (`macros/*.cfg`, `docs/config-layout.md`), then the plugins in
`plugins.cfg` order, then `unit.cfg`, then `local.cfg`. Plugins may
change any default and the `macros/` files' macros; `local.cfg` still
overrides them. A plugin section
that already exists (for example `[ifs]` or `[gcode_macro T0]`) is
merged: the plugin's options replace those before it.

Existing printers needed no change to `printer.cfg`: the include sits in
`ad5x.cfg`, which comes with the image.

### Python extras

Klipper only loads modules from `klippy/extras`, which is in the
read-only image. `[ad5x_plugins]` comes before the plugins' sections, and
when Klipper creates it, it imports each enabled plugin's
`extras/<module>.py` (and, plugin API 1.5, each package
`extras/<package>/__init__.py`) as Klipper module `extras.<module>`, then
creates the objects for the config sections named after those modules,
the way Klipper's own loader does (`load_config` / `load_config_prefix`).
The plugin's `extras/` joins the path of Klipper's `extras` package, so
its modules import each other as Klipper's do, and
`printer.load_object()` finds them too. Plugin API 1.7: the folders a
plugin lists in `plugin.json` `module_dirs` join that path as well, and
their modules are imported when a section, `printer.load_object()` or
another module first needs them, as Klipper does with its own
(`docs/plugin-api.md`, "Module folders"). No Klipper patch: everything
stays in our extra. Rules:

- Only the code of enabled plugins that aren't skipped is loaded
  (valid `plugin.json` and `plugin.cfg`, `requires_os` fits, required
  plugins loaded, no conflict).
- A module named like a Klipper module (`extras/gcode_macro.py`, ...) or
  like another enabled plugin's module stops Klipper with a config error
  naming the plugin. Rename it. Since plugin API 1.7 names that differ
  only in case count as the same name (`Gcode_macro.py`).
- A `module_dirs` folder, or a module in it, that is a link leading out
  of the plugin's folder is not read; Klipper shows a warning.
- Two enabled plugins with the same Moonraker component, `python/`
  package or Klipper section don't stop anything: the first plugin's
  component or package is used, the later plugin's section options win.
  Klipper shows a warning for each (`docs/plugin-api.md`, "Names").
- Sections of plugin modules are created when `[ad5x_plugins]` is
  created. Look up other objects in `klippy:connect`, not in `__init__`
  (`printer.load_object()` creates one that isn't there yet).
- A RESTART loads the plugins' code afresh: a disabled plugin's modules
  are gone, an updated one's are read again.
- A plugin that drives the IFS itself (Happy Hare, ...) sets
  `"owns_ifs": true` in `plugin.json`: `docs/plugin-api.md`, "A plugin
  that drives the IFS".

### Moonraker parts

A plugin can ship `moonraker.conf` with Moonraker sections, typically its
own `[update_manager <name>]`. The printer's `moonraker.conf` belongs to
you and is never edited by the system, so `S62moonraker` starts
Moonraker on a small top file it writes at each start,
`/run/moonraker/moonraker.conf`:

```
[include /usr/share/ad5x/moonraker-updates.conf]
[include /home/klipper/printer_data/config/moonraker.conf]
[include /home/klipper/printer_data/config/moonraker-plugins.conf]
```

(`moonraker-updates.conf` is the system's own Moonraker setup: the
`[update_manager]` with Fluidd's update entry, so Fluidd can update itself
from Fluidd, the Kiln OS update entry (`[kiln_os]`) and the IFS slots for
OrcaSlicer (`[kiln_lanes]`).)

`moonraker-plugins.conf` lists the enabled plugins' `moonraker.conf`
files; `S62moonraker` regenerates it from `plugins.cfg` just before
Moonraker starts (`ad5x_plugins.py moonraker`, the same code Klipper
uses), and Klipper rewrites it whenever plugins change. When at least
one listed part has `[update_manager ...]` sections, the list adds
`[update_manager]` with `enable_system_updates: False` (this system has
no package manager). A plugin installed from the catalog (pinned) is
listed through its own generated copy in `config/.kiln-pinned/<name>.conf`:
its `moonraker.conf` without its own `[update_manager]`, relative
`[include]`s made absolute; one file per plugin, so a section two plugins
both have is merged by Moonraker as across any two files. Moonraker reads it at its start, so when a plugin
switch changes what Moonraker loads, Klipper asks the root update agent
(`S68ad5x-update-agent`) to restart Moonraker, which it does unless a print
runs (then the change waits for the next Moonraker start or reboot). If you
include `moonraker-plugins.conf` from `moonraker.conf` yourself,
`S62moonraker` leaves its own include out (Moonraker refuses the same file
twice).

## What system updates do and don't touch

- Replaced with each image: `ad5x.cfg`, `ifs.cfg`, `setup.cfg`, the
  shipped plugins in `/usr/share/ad5x/plugins`, `ad5x_plugins.py`.
- Replaced when the image's template changes: `macros/*.cfg` in the
  config directory (an edited file is kept as `<name>.cfg.bak-<date>`
  first; `docs/config-layout.md`).
- Never changed once they exist: `plugins.cfg`, `printer.cfg`,
  `unit.cfg`, `local.cfg`, `variables.cfg`, `ad5x-tuning.cfg`, and
  everything in `/data/ad5x/plugins`.
- `moonraker.conf`: only lines exactly as an earlier image shipped them
  are brought up to date (`ad5x-moonraker-migrate`); your copy is kept as
  `moonraker.conf.bak-<date>` and `config-updates.txt` says what changed.
- Regenerated (not yours to edit): `moonraker-plugins.conf`,
  `/run/moonraker/moonraker.conf`.

So an update can bring new versions of shipped plugins (enabled ones
change behaviour with it), new shipped plugins (off until enabled), and
can drop a shipped plugin (skipped, reported missing; disable it). It
never switches a plugin on or off. Shipped plugins keep the plugin API's
rules too (`docs/plugin-api.md`).

### First boot and the move from zMod

`S05ad5x-data` writes `plugins.cfg` once, when it doesn't exist, from the
image's default: `zmod-compat` and `nopoop`, so G-code sliced for zMod
prints (nopoop changes nothing until a file sets `use_trash_on_print`).
On a printer that ran zMod it also reads zMod's own files on the data
partition (`/data/config/mod_data/plugins.cfg` and `variables.cfg`) and
adds:

- `bambufy-compat` if zMod's `plugins.cfg` enables bambufy or its
  `variables.cfg` has `bambufy_*` variables (bambufy was installed; files
  sliced with Bambufy profiles call `_NOPOOP`);
- not `recommend`, even when zMod had it: it changes the probe speed, which moves the calibrated Z offset. Enable it by hand and re-run the Z offset step.

zMod's QuickSwap has no plugin here: `IFS_TUNE` (setup wizard) does the
same tuning in the IFS module. An existing `plugins.cfg` is never
touched; delete it and reboot to get the default again.

## Shipped plugins

| Plugin | Default | What |
|---|---|---|
| `zmod-compat` | on | zMod's macro names for slicer G-code and the console: `START_PRINT`, `END_PRINT`, `_GOTO_TRASH`, `_SBROS_TRASH`, sensors, timelapse, Spoolman, ... (`docs/zmod-compat.md`) |
| `nopoop` | on | zMod's purge modes: in a print, `use_trash_on_print` 0 (prime tower) or 2 (slicer flush) makes tool changes prime only, without purge rounds (0 from layer 2: on the prime tower, as zMod), and `PRINT_START` skips its purge at the box |
| `bambufy-compat` | off (on when migrating from a zMod with Bambufy) | Bambufy profiles: `_NOPOOP`, `_M106`; needs `zmod-compat` |
| `recommend` | off (also after zMod; probe speed moves the Z offset) | zMod's recommended probing, mesh and corner values |
| `nozzle-guard` | off | Pauses the print when the nozzle hits the print or the bed: the bed weighing board is read during the print and a push over the limit (300 g by default) pauses it, with the reason on the screen. Settings > Safety & Alerts on the touch screen, or `NOZZLE_GUARD` (`docs/nozzle-guard.md`) |

Each has a `README.md` in its directory.

## Plugins and kiln-host

With the Rust Klipper host on (docs/kiln-host.md; on by default on the
AD5X from v1.3.0), every
plugin that runs must be able to run there, or the printer starts Python
klippy and says which plugin kept it there and why
(`printer.ad5x_plugins.host_reason`). Macros and Moonraker parts run on
both, and so does config, as long as its sections use Klipper modules and
sensor types kiln-host has ported (`kiln-host --unported` lists the
others; a `plugin.cfg` with, say, a `[temperature_sensor]` of
`sensor_type: BME280` keeps the printer on Python klippy). Python modules
run on kiln-host only through
a native port Kiln keeps (spoolman and the nozzle guard today, each for
one exact file version); AFC and Happy Hare stay on Python klippy.
`ENABLE_PLUGIN` says so when a plugin would take the next start back to
Python klippy.

## Plugins in their own repositories

Installed into `/data/ad5x/plugins` from the catalog, pinned to the commit
the catalog names (plugin API 1.17; "Plugin list updates" below), and
updated with Update on the touch screen or `UPDATE_PLUGIN`, separately
from Kiln OS:

| Plugin | Repository | What |
|---|---|---|
| `spoolman` | [kiln-spoolman](https://github.com/djvalic/kiln-spoolman) | A Spoolman spool per IFS slot: the loaded slot's spool is the active one, and the slot takes the spool's material, colour and temperature (plugin API 1.3, `ifs:loaded`, Moonraker component `spoolman_slots`) |
| `notify` | [kiln-notify](https://github.com/djvalic/kiln-notify) | Notifications with a camera photo through Apprise (Telegram, Discord, ntfy, e-mail, ...): print events, progress, auto-refill, interrupted prints; set up with `NOTIFY_SETUP` (plugin API 1.3) |
| `timelapse` | [kiln-timelapse](https://github.com/djvalic/kiln-timelapse) | moonraker-timelapse with an ffmpeg built from source for the printer; Fluidd's Timelapse tab (plugin API 1.3) |
| `macro-pack` | [kiln-macro-pack](https://github.com/djvalic/kiln-macro-pack) | Everyday printer macros (`KILN_LIGHT`, `KILN_PREHEAT`, `KILN_PARK`, `KILN_PURGE`, IFS slots, calibration, camera snapshots...) grouped in Fluidd's and Mainsail's macro panels; refused while printing where they move or heat (plugin API 1.12) |
| `webslicer` | [kiln-webslicer](https://github.com/djvalic/kiln-webslicer) | **Kiln Fire**: slice and print from a phone or any browser with no slicer installed. Slicing runs in the browser (Kiri:Moto); the page shows the IFS slots, follows the nozzle size, sends with `IFS_MAP_TOOL` and Kiln's `PRINT_START`/`PRINT_END`; Tune page saved in Moonraker's database; Kiln Fire Full with every Kiri:Moto setting and multicolour; "Kiln Fire" in Mainsail's menu and the `WEBSLICER` macro's links (Moonraker component `webslicer`). Its root script adds an nginx server on port 8484 (plugin API 1.6) |

Community plugins in the catalog (next section) are listed there too.

They are listed in the image's catalog (`klipper/plugin-catalog.json`,
`/usr/share/ad5x/plugin-catalog.json`), which `INSTALL_PLUGIN` and
HelixScreen's Settings > Plugins offer, and each release is tested with
them (`tools/test_plugin_repos.sh`): their own tests, and Moonraker
starting with all of them enabled. A plugin's own test that is wrong at
one pinned release, while the plugin itself works, can be skipped at that
exact commit only, with its reason (`tools/plugin_test_skips.py`); the
skip ends when the pin moves. Today: LaneTag v0.14.0's
`tests/test_flsun_platform.py` (fixed upstream after the tag).

### Plugin list updates

Plugin API 1.17. The plugin list can change between Kiln OS releases:
a newer plugin version, a new plugin, a community plugin's new pin. The
printer fetches it from GitHub with `UPDATE_PLUGIN_CATALOG`: Check for
updates on the touch screen runs it, and so does Moonraker's update check
(refresh in Fluidd or Mainsail, and Moonraker's own daily check, which it
skips during a print). A fetch only changes what is offered: nothing
installs or updates by itself.

- **What is fetched.** `https://raw.githubusercontent.com/djvalic/kiln-catalog/main/<os_line>.json`
  and its signature (`.json.sig`). `os_line` is the Kiln OS line the image's
  catalog names (`"1.2"` on v1.2.x, `"1.3"` from v1.3.0-rc3): a 1.2
  printer only ever takes a 1.2 list, the one tested with 1.2 builds. The
  1.3 list's entries say which printers each plugin is for (`devices`,
  `hardware`; docs/plugin-api.md "Which printers"), which v1.2.x would
  ignore. Each entry fits at least one printer it names (a feature the
  printer finds at start, such as the Neptune 4 Max's Eddy, may still be
  undetected; `tools/test_plugin_catalog.py`). The AD5X leaves out an
  entry whose `devices` names other printers only (kiln-eddy, for the
  Neptune 4 Max): the touch screen, Fluidd and Mainsail don't list it,
  `INSTALL_PLUGIN` refuses it ("Plugin kiln-eddy is made for the Neptune 4
  Max; the AD5X doesn't offer it") and it shows no update. Every other
  entry is on the AD5X as before. Other printers list every entry, sorted
  by whether it fits.
- **Signed.** RSA (3072 bits) PKCS#1 v1.5 with SHA-256, by Kiln OS's
  catalog key; the printer has the public key
  (`/usr/share/ad5x/catalog-key.json`, `klipper/catalog-key.json`). A list
  that isn't signed by it, is for another OS line, isn't valid or offers
  no plugins is refused and changes nothing. HTTPS already says it came
  from GitHub; the signature says Kiln OS made it, so a taken-over
  account or address can't hand printers other code. Right after a
  publish GitHub's cache can serve the new list with the old signature
  for a few minutes: a signature that doesn't match is fetched once more
  10 s later, both files past the cache (since v1.2.2); the result line
  says "signature matched on the second fetch" when that helped, and a
  list that still doesn't match is refused ("fetched twice").
- **Used while newer.** Each list has a `serial` (YYYYMMDDNN). The
  printer keeps the fetched one at
  `/home/klipper/printer_data/kiln-catalog/plugin-catalog.json` and uses
  it instead of the image's while its serial is higher. An OS update
  whose own catalog is newer wins again; a lower serial is never taken,
  so nobody can hand a printer an older list. `printer.ad5x_plugins`
  `catalog_info` says which one is used (`source` `image` or `download`)
  and its serial.
- **Every plugin is pinned**, Kiln's own too. A new list moves no plugin
  by itself: a plugin whose pin moved shows an update (`available.<name>`
  `update`), and Update on the touch screen or `UPDATE_PLUGIN` moves it.
  A Kiln plugin installed from the catalog before its pin (plugin API
  1.16 and older) is pinned at its next `UPDATE_PLUGIN`; from then on its
  own `[update_manager]` is no longer given to Moonraker, as for every
  pinned install. Installs made by hand stay free.
- **Where updates show.** Settings > Plugins on the touch screen ("Update
  available" on the plugin's row), one bell notice per new tested version
  (never during a print), and Moonraker's update list: Kiln OS's
  Moonraker component (`kiln_os`) adds an entry per installed catalog
  plugin (`configured_type` `kiln_plugin`, versions as short commits), so
  Fluidd and HelixScreen's Firmware Update page list it next to Kiln OS.
  An update shows as one commit behind (the plugin list's serial, the
  plugin and its new commit), which is what Fluidd reads for its Update
  button (up to v1.2.1 Fluidd listed the entry but never offered Update).
  Mainsail 2.19 lists only update entries of its own types, so it shows
  neither these nor the Kiln OS entry. Its Update runs `UPDATE_PLUGIN`
  and waits for the result (Klipper restarts when the plugin is on;
  refused during a print). A check started while another one runs (Check
  for updates on the screen, a macro) waits for that one and uses its
  result. A Kiln plugin installed before it was pinned gets that entry in
  place of its own `[update_manager]` entry of the same name.

Publishing a list (the owner's step, from a computer with the private
key, never from a printer):

1. Move the pins: `tools/update_community_pins.py` for community plugins,
   the new commit in `klipper/plugin-catalog.json` for Kiln's own.
2. `tools/catalog_publish.py --bump OUT_DIR` (OUT_DIR: a clone of the
   kiln-catalog repository). It checks every plugin the same way, Kiln's
   own and community ones alike, before it signs anything:
   - each entry whose commit differs from the published list (or that is
     new) gets the community pin review: `tools/check_plugin.py` at the
     new commit, and a change in `root/` (scripts run as root),
     `.gitmodules` or `moonraker.conf` since the published commit holds
     the publish until a person has read it and passes `--accept NAME`;
   - `tools/test_plugin_catalog.py`;
   - `tools/test_plugin_repos.sh`: every catalog plugin at its pin, its
     own tests, all of them enabled in the line's Moonraker (`--rootfs`, a
     build of the catalog's os_line; needs bwrap: the builder container).

   A failure or a hold signs and writes nothing. Then it raises the serial
   in `klipper/plugin-catalog.json` (so the next OS build carries it too),
   writes `<os_line>.json` and its signature and checks the signature with
   the printer's own code. The private key is
   `~/.config/ad5x/catalog-private.pem`.
3. Commit the catalog change, and push `OUT_DIR`'s two files to the
   kiln-catalog repository.

## Community plugins

Plugins made by other people, listed in the catalog next to Kiln's own.
On the touch screen they are under Settings > Plugins > **Community**,
with their author's name; in `printer.ad5x_plugins` they have
`community: true` (plugin API 1.11).

| Plugin | Author | Repository | What |
|---|---|---|---|
| `happy-hare` | moggieuk (Happy Hare), Hunter Laux (AD5X IFS) | [kiln-happy-hare](https://github.com/KilnOS-Plugins/kiln-happy-hare) | Happy Hare v4 drives the IFS instead of Kiln's `[ifs]`: tool changes parked at the toolhead, the IFS feeder synced with the extruder, FlowGuard clog detection from the IFS stall sensors; needs the IFS on Klipper firmware (plugin API 1.5, `owns_ifs`); follows its release tags. Keep Kiln's `[save_variables]` file (`variables.cfg`): Happy Hare saves its calibration there too. Its messages name `mmu_vars.cfg`, but pointing `[save_variables]` at that file takes Kiln's saved Z offset, bed centre and Z mode with it (Klipper start warns about it since v1.2.1) |
| `afc` | DIEHARDave | [afc-kiln](https://github.com/DIEHARDave/afc-kiln) | AFC-Klipper-Add-On with the AD5X IFS as an AFC unit, Kiln doing the loads, unloads and swaps; needs the AD5X IFS or an AFC unit through AFC_FF (plugin API 1.7); follows its release tags |
| `lanetag_klipper` | DIEHARDave | [lanetag-klipper](https://github.com/DIEHARDave/lanetag-klipper) (formerly FF_NFC, lanetag-nfc) | LaneTag for Klipper, NFC/RFID filament tags: scan a spool, pick the IFS slot, and its material, colour and Spoolman spool are set; needs a USB NFC reader (PN532 or ACR122U); no root part on Kiln OS since v0.12.2 (it runs as user `klipper`; v0.11 to v0.12.1 had a USB watcher, and `NFC_STATUS` says how to remove root's old copy); conflicts with `nfc` (plugin API 1.6); follows its release tags |
| `ff_nfc` | DIEHARDave | the same repository | LaneTag for Klipper's old name, kept so installs named `ff_nfc` get the current release (v0.12.1 or later), which moves its own folder to `lanetag_klipper` at the next Klipper start (plugins.cfg and `[ff_nfc]` in local.cfg with it). From v0.12.2 there is no root part to move: if the old one was on (`ROOT=1`), `DISABLE_PLUGIN NAME=ff_nfc` removes root's copy and its boot script. The entry goes once those installs have moved |
| `diehard-pushraker` | DIEHARDave (pushraker by noon92) | [diehard-pushraker](https://github.com/DIEHARDave/diehard-pushraker) | pushraker notifications (ntfy, Pushover, Telegram, Discord, e-mail ... with snapshots), Discord status cards and update notices; root part: its settings page in nginx (port 82); conflicts with `notify` and `pushraker` (plugin API 1.6); follows its release tags |
| `obico` | Hunter Laux (moonraker-obico by the Obico team) | [Kiln-Obico](https://github.com/KilnOS-Plugins/Kiln-Obico) | Obico remote monitoring and AI print failure detection: moonraker-obico runs under Moonraker (no root), linked with `OBICO_LINK CODE=...` from the Obico app or a self-hosted Obico server; webcam snapshots, no live video (plugin API 1.3); follows its release tags |
| `aux-fan` | djvalic (Kiln OS); wiring and config by VoronKor (zMod, [discussion #197](https://github.com/ghzserg/zmod/discussions/197#discussioncomment-15126286)), idea from twitchingLeg | [ad5x-aux-fan](https://github.com/djvalic/ad5x-aux-fan) | An aux part cooling fan, the AD5M Pro's side fan, on the mainboard's 4-pin PLA_FAN header (`PB7`, no board modification): `[fan_generic chamber_fan]` with 1 kHz hardware PWM and off under 30% (the fan won't start lower), slicer `M106 P2`/`P101` (Kiln's `M106` routes them to it), `AUX_FAN SPEED=0-100`, the touch screen's aux fan (patch 0115); mount by Joel Whitington ([Printables 1495326](https://www.printables.com/model/1495326)) (plugin API 1.15); follows its default branch |

**Made and supported by their authors.** Kiln OS doesn't write these
plugins or test every change to them, and offers them as they are: you
use them at your own risk. Problems and questions go to the author's
page (the repository's issues). Any plugin can be switched off or
removed at any time (`DISABLE_PLUGIN`, `REMOVE_PLUGIN`, or Settings >
Plugins); a plugin with root scripts runs its `uninstall.sh` then.

**Pinned.** The catalog names one commit of each plugin (community
plugins since plugin API 1.11, Kiln's own since 1.17).
`INSTALL_PLUGIN` installs exactly that commit and `UPDATE_PLUGIN` moves to
the commit the catalog names, never to whatever the author pushed last
(git submodules follow that commit too). A newer version of a community
plugin comes with a catalog that names its new commit (a Kiln OS update,
or a plugin list update: "Plugin list updates"), after we looked at what
changed (above all its root scripts) and tested it with
`tools/test_plugin_repos.sh`. The plugin's folder is then a git
checkout of that commit ("detached HEAD"), not a branch.

A plugin installed by hand (`git clone`, then `ENABLE_PLUGIN`) isn't
pinned or checked, even when the catalog lists it: it gets what you clone,
`UPDATE_PLUGIN` is a `git pull`, and its own `[update_manager]` updates it
from Fluidd, as before. The touch screen lists it under Community.
Only an install from the catalog (`INSTALL_PLUGIN`, Install on the touch
screen) is pinned; it is marked so in its git settings (`kiln.pinned`).

**How the pins move.** Before a Kiln OS build (test builds about daily,
updates about once a week; not a fixed schedule),
`tools/update_community_pins.py` looks at each community plugin's newest
commit (its default branch, a branch named in the entry's `follow`, or
with `"follow": "tags"` its newest version tag) and checks it: the plugin
rules (`tools/check_plugin.py`), and what changed since the pinned commit
in `root/` (scripts that run as root), `.gitmodules` and `moonraker.conf`.
A change there is held until a person has read it; anything else that
passes moves the pin. The build then runs the plugins at their new pins:
their own tests and Moonraker starting with them
(`tools/test_plugin_repos.sh`). A plugin that fails stays on the last
commit that passed, and its author is told what failed.

**A renamed or moved repository** (plugin API 1.14). The entry's `url` becomes the new
address and its old ones go into `old_urls` (a list, https, on the same
allowed hosts). `UPDATE_PLUGIN` on a pinned install whose git origin is
one of the old URLs sets the origin to the new `url` and moves to the
catalog's commit as usual, so printers that installed the plugin under
its old name keep following the pins (without the entry it would treat
the install as made by hand and `git pull` the newest commit). The
origin then matches the plugin's own `[update_manager]` `origin` too. An
install whose origin is any other repository is left as it is.

### Getting a plugin listed

Ask on GitHub (an issue on [kiln-os](https://github.com/kilnos-labs/kiln-os))
or in #plugin-dev on the Kiln OS Discord. A listed plugin:

- **stays in your own repository.** Kiln OS doesn't host copies. Public
  GitHub repositories are accepted; another public git host over https
  can be added on request (`ALLOWED_HOSTS` in
  `tools/test_plugin_catalog.py`).
- **is pinned to a commit**: the build follows your default branch, a
  branch you name or your release tags (say which), as above.
- has a licence, a `README.md` that says what it does and how to remove
  it, and an issue tracker for its users;
- passes `tools/check_plugin.py`, uses no `kiln_`/`ad5x_` names ("Names"
  in `docs/plugin-api.md`) and doesn't take a name a Kiln plugin uses;
- may ship its own `[update_manager]` for people who install it by hand.
  When it is installed from the catalog (pinned), Kiln leaves that section
  out of what Moonraker loads, so Fluidd doesn't move it past the pin. The
  section left out is the one whose `path` is the plugin's folder
  (`~/printer_data/config/plugins/<name>` or `/data/ad5x/plugins/<name>`;
  `~` is the klipper user's home); other `[update_manager]` sections stay,
  such as one that keeps a web interface the plugin installs up to date;
- runs as root only through `root/` scripts (`docs/plugin-root-hooks.md`),
  and its `uninstall.sh` undoes what `install.sh` did;
- fetches git submodules over https only (plugin API 1.7);
- builds every program it ships from source ("Programs built from source"
  below).

#### Programs built from source

This applies to every listed plugin, Kiln's own included. A plugin may ship
compiled files (programs, libraries, WebAssembly) in its repository, as
long as anyone can make them again from source:

- **a `SOURCES` file** in the same folder or a folder above it, saying for
  each compiled file what it is built from: the upstream source (its URL,
  or "this repository"), the exact version, tag or commit, the plugin's
  own patches (kept in the repository, with their checksums), the
  compiler and the build options;
- **a build script** in the repository (`tools/build_*.sh`, `build*` or a
  `Makefile`) that makes them from that source for the printer;
- your changes to someone else's program published, as patches in the
  repository or as a public fork at a named commit.

A file the upstream project builds and publishes itself (a release asset, an
npm package, a file in its repository) may be taken unchanged instead: then
`SOURCES` names that release, its version and the file's checksum, the
upstream source it is built from, and the build script fetches exactly that
release. A changed copy is never "upstream's own build": changes mean
building it yourself.

Why:
- A binary nobody can rebuild can't be reviewed: the catalog pins a plugin
  so that everyone gets exactly the code that was looked at, and that only
  means something when the code can be seen.
- It can't be fixed by anyone but its author: a security fix in the
  upstream program, a new compiler, or a new printer with another CPU
  (Kiln OS runs on the AD5X, the Neptune 4 Max and the Creator 5, with
  MIPS and ARM processors) needs a rebuild.
- Licences such as the GPL require the source to be available with the
  binary.
- Kiln OS holds itself to the same rule: its own programs (kiln-host,
  ffmpeg in kiln-timelapse, tailscaled in the Tailscale plugin, microspool)
  are built from pinned source.

`tools/check_plugin.py` refuses a compiled file with no `SOURCES` file
next to it or above it, and compiled files with no build script; what
`SOURCES` says is checked when the plugin is reviewed. Data files (models,
fonts, test vectors) are not compiled files.

The catalog entry:

```
{
  "name": "myplugin",
  "title": "My plugin",
  "description": "One line on what it does",
  "url": "https://github.com/someone/myplugin.git",
  "commit": "<the 40-character commit id>",
  "follow": "release",
  "author": "someone",
  "requires_os": "1.11"
}
```

`follow` is optional (the default branch when left out; a branch name, or
`"tags"`). The build refuses a community entry without `commit` and
`author`, or on a host not on the list (`tools/test_plugin_catalog.py`).

`"name_optional": true` (build only; printers ignore the key) lets the
plugin's `plugin.json` leave out `"name"`: `tools/check_plugin.py` then
passes it for that entry (by folder name, or by repository for every
entry of it). Only for a plugin that moves its own folder under a new
name, like LaneTag (`ff_nfc` -> `lanetag_klipper`); every other plugin
names itself.

## Writing a plugin

Step by step, with the template and the checker: `docs/plugin-first.md`.

The layout, `plugin.json` fields and an example are in
`docs/plugin-api.md` ("Plugin layout"). In short: a directory named like
the plugin, with `plugin.json`, `plugin.cfg`, `README.md`, and optionally
`extras/*.py`, `moonraker.conf` and `root/` (scripts that run as root,
`docs/plugin-root-hooks.md`). Put it in `/data/ad5x/plugins/<name>`
(upload it into Fluidd's `plugins` folder; over SSH as user `klipper`, or
`chown -R klipper:klipper` it), then `ENABLE_PLUGIN NAME=<name>`.

### Installing from the catalog

The plugins in their own repositories that this release offers and was
tested with are in its catalog (`/usr/share/ad5x/plugin-catalog.json`):

```
INSTALL_PLUGIN NAME=notify ENABLE=1   (clone it into /data/ad5x/plugins, switch it on)
INSTALL_PLUGIN NAME=x ENABLE=1 ROOT=1 (the same for a plugin with root scripts)
UPDATE_PLUGIN NAME=notify             (git pull, or the catalog's commit for a
                                      community plugin; restarts what it needs if on)
REMOVE_PLUGIN NAME=notify             (switch it off and delete it)
```

Spoolman is installed the same way, with `INSTALL_PLUGIN NAME=spoolman ENABLE=1`.
It needs a Spoolman server: Spoolman on another computer (`[spoolman] server:`
in your `moonraker.conf`), or the catalog's Spool inventory on the printer
itself (`INSTALL_PLUGIN NAME=microspool ENABLE=1`: microspool, a small
Spoolman-compatible server with a web page on port 7912; its `[spoolman]`
replaces yours while it is on).
Use `INSTALL_PLUGIN`, not `ENABLE_PLUGIN`: the image has no spoolman copy of
its own (older images had an unusable one in `/usr/share/ad5x/plugins/spoolman`,
which is removed at each build).

`git` runs in the background (`printer.ad5x_plugins.job`, the result also
in the console); not during a print. A plugin whose repository has git
submodules (plugin API 1.7) gets them in the same job, over https only;
if they can't be fetched, nothing is installed, or the update goes back
to the version before (`docs/plugin-api.md`, "Submodules"). When a switch changes what Moonraker
loads (a plugin's `moonraker.conf`, `python/` or components), Moonraker is
restarted too (by the root update agent, `S68ad5x-update-agent`), so no
reboot is needed. A plugin not in the catalog is installed by hand as
below.

### Keeping a git plugin up to date

Not for plugins installed from the catalog: they follow the catalog's
pinned commit ("Community plugins", "Plugin list updates").

Moonraker's update manager updates a git repository; it doesn't switch
the plugin on or off (that stays `ENABLE_PLUGIN`), and it doesn't update
git submodules (a plugin with submodules is updated with
`UPDATE_PLUGIN`). Ship this in the
plugin's own `moonraker.conf`:

```
[update_manager myplugin]
type: git_repo
path: /data/ad5x/plugins/myplugin
origin: https://github.com/someone/ad5x-myplugin.git
primary_branch: main
is_system_service: False
managed_services: klipper
```

Clone it once by hand, as user `klipper` so Moonraker can pull:

```
cd /data/ad5x/plugins
su klipper -s /bin/sh -c 'git clone https://github.com/someone/ad5x-myplugin.git myplugin'
```

then `ENABLE_PLUGIN NAME=myplugin` (Moonraker restarts and reads the new
`[update_manager]`), or switch it on in Settings > Plugins on the touch
screen: a plugin cloned by hand is listed there within a few seconds (from
v1.0.1; before, only after `LIST_PLUGINS` or a Klipper restart). Fluidd then shows it under updates.
After an update Moonraker restarts Klipper (`managed_services: klipper`).
It asks the root update agent (`[machine] provider: kiln_agent`), the same
way Fluidd's restart buttons do. The agent refuses while a print is running.
A plugin that isn't enabled has no Moonraker part, so it isn't updated
either; enable it, or put the `[update_manager]` section in
`moonraker.conf` yourself.

Several printers: each printer has its own `plugins.cfg` and its own
clones; the same repository and the same image work on all of them.
