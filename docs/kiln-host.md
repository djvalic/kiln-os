# kiln-host: the Rust Klipper host

**kiln-host** is a Klipper host written in Rust: it does the work of
Klipper's Python host (**Python klippy**) with less memory and CPU. Python
klippy stays on the printer and takes over whenever kiln-host can't run
your setup.

**On by default on the AD5X** (from Kiln OS v1.3.0): an AD5X whose owner
never touched the switch runs kiln-host after the update. Switch it off in
Settings > System > Rust Klipper host (test) (with Settings > Advanced
settings on) or with `KILN_HOST_OFF`; your choice stays through updates.
Every other printer keeps Python klippy by default until kiln-host has
been tested there (`docs/devices.md`, "Klipper host").

## The switch: on, off, or the printer's default

The switch has three states:

| State | Set by | File in `/data/ad5x` |
|---|---|---|
| on | `KILN_HOST_ON`, the screen, `POST ...enable=true`, by hand | `kiln-host.enable` |
| off | `KILN_HOST_OFF`, the screen, `POST ...enable=false`, by hand | `kiln-host.enable.off` |
| not set | nobody yet | neither |

Not set means the printer's default: `klipper_host` in
`/etc/kiln/device.json`, from `[klipper] host` in the device's
`device.toml` (`kiln-host` on the AD5X, `klippy` everywhere else and on
images without `device.json`). Your on or off always beats the default,
and `/data` is kept by updates, so an off stays off. `KILN_HOST`, the
screen and `GET /machine/kiln_os/kiln_host` say when the default applies
(`(this printer's default)`, `(default)`, `is_default`).

## Switching it on and off from Fluidd, Mainsail, the console or the screen

Three macros (Fluidd and Mainsail list them with the other Kiln macros;
in the console type the name):

- `KILN_HOST_ON`: switch kiln-host on. Klipper restarts.
- `KILN_HOST_OFF`: back to Python klippy. Klipper restarts.
- `KILN_HOST`: only says where things are, and changes nothing:
  `kiln-host switch: on; Klipper runs on kiln-host` (or `off`, or
  `Python klippy`; `on (this printer's default)` when the switch isn't
  set), and with the switch on but Python klippy running a
  second line with the reason.

On the touch screen: Settings > System > **Rust Klipper host (test)**,
shown with Settings > Advanced settings on and only where the image has a
kiln-host binary. The line under the switch says which host runs
(`Running: kiln-host`, `Running: Python Klipper`, or `On, but running
Python Klipper:` and the reason; `(default)` or `On by default` when the
switch isn't set; on a screen in another language the reason is left out
and `KILN_HOST` gives it). Changing it asks first,
since Klipper restarts; it is greyed while a print runs or is paused.

`KILN_HOST_ON` and `KILN_HOST_OFF` first say which host Klipper runs now
(and, when kiln-host is switched on but Python klippy runs, why), then
`Switching to kiln-host, Klipper restarts...`. Moonraker's answer follows
in the console: `kiln-host switched on: Klipper restarts now`, or
`already switched on and running, no restart` when there is nothing to
do. `KILN_HOST_ON` while the switch is on but Klipper still runs on Python
klippy restarts Klipper, so the choice is made again (after a plugin
that kept kiln-host off was turned off, for example).

They are refused while a print runs or is paused, while an update runs
and while the IFS firmware is being switched, and while Klipper runs a
command (a filament load). After the restart, see "Where to see it"
below for the host that runs.

Behind the macros: Moonraker's `POST /machine/kiln_os/kiln_host?enable=
true|false` (`docs/api.md`; `GET` gives the state). `/data/ad5x` is
root's, so Kiln's root agent (`S68ad5x-update-agent`) makes the change
and restarts Klipper; it logs it in `/data/ad5x/kiln-log/agent.log`.

**Off keeps your lines.** `KILN_HOST_OFF` doesn't delete the switch file:
it renames it to `/data/ad5x/kiln-host.enable.off`. `KILN_HOST_ON` renames
it back, so `bin=` and `ready_timeout=` lines you wrote come back with it.
Without a `.off` file, on creates an empty switch file; a switch file
that is already there is left as it is. Off without a switch file (the
default on the AD5X) creates an empty `.off`: that is your off, which
beats the default.

## Switching it on over SSH

The same by hand, as root on the printer:

```
touch /data/ad5x/kiln-host.enable
/etc/init.d/S61klipper restart
```

The file may be empty. It may also hold these lines (`#` starts a
comment):

| Line | Meaning | Default |
|---|---|---|
| `bin=/path/to/kiln-host` | The kiln-host binary to run | `/usr/bin/kiln-host` (the image's: Buildroot package `kiln-host`, built from github.com/djvalic/kiln-host), else `/data/ad5x/kiln-host/kiln-host` (a test build copied there by hand) |
| `ready_timeout=SECONDS` | How long kiln-host may take to be ready (10 to 3600) | 120 |

A line that isn't one of these, a `bin=` that isn't an absolute path or a
timeout out of range keeps Python klippy, and the reason says which line.

To switch it off: rename it to `kiln-host.enable.off` (as `KILN_HOST_OFF`
does; it keeps its lines), or `touch /data/ad5x/kiln-host.enable.off`.
Removing both files gives the printer's default back (kiln-host on the
AD5X, Python klippy elsewhere). Then
restart Klipper (`/etc/init.d/S61klipper restart` or reboot). The
switch is read only when Klipper starts: a change over SSH waits for that
restart.

## When kiln-host runs

Each time Klipper starts (boot, `S61klipper restart`, a service restart
from Fluidd or Mainsail), `S61klipper` asks `ad5x_plugins.py host`.
kiln-host runs only when all of these hold:

1. The switch is on: the switch file is there and can be read, or there
   is neither file and the printer's default is kiln-host.
2. Klipper is the image's (`/usr/lib/klipper`), not a newer daily
   package: kiln-host follows the image's Klipper and Kiln modules.
3. The binary runs: `kiln-host --native-ports` answers (as user
   `klipper`). It prints the plugin modules kiln-host has its own ports
   of, each with the sha256 of the exact Python file the port follows.
4. Every plugin that runs (enabled and not skipped) can run on kiln-host,
   checked in this order:
   - its `plugin.json` `hosts` doesn't list `kiln-host`: no;
   - without `hosts`, Kiln's own list of klippy-only plugins (`afc`,
     `happy-hare`): no;
   - `module_dirs` (Python modules loaded on demand): no;
   - every module in its `extras/` must have a native port in kiln-host,
     and the file must be exactly the version the port follows (same
     sha256). A plugin update that changes the file sends the printer
     back to Python klippy until kiln-host is updated too;
   - macros, Moonraker parts and `python/` libraries are fine: macros
     run the same on both hosts. A plugin's config sections are checked
     with the rest of the config (5.).
5. No section of the config Klipper will read is one kiln-host refuses
   (checked from plugin API 1.14):
   `printer.cfg` and everything it includes (Kiln's factory config,
   `unit.cfg`, `local.cfg`, your own includes, the `SAVE_CONFIG` block)
   and every running plugin's `plugin.cfg`. `kiln-host --unported`
   (asked as user `klipper`, like `--native-ports`) lists what kiln-host
   can't run yet:
   - Klipper modules without a port: a section whose first word is one of
     them, such as `[z_tilt]` or `[filament_switch_sensor runout]`;
   - sensor types it can't read anywhere (`sensor_type: BME280`,
     `DS18B20`, ...);
   - sensor types it can't use for a heater (`temperature_combined` and
     `temperature_host` in `[extruder]`, `[heater_bed]` or
     `[heater_generic ...]`; in a `[temperature_sensor ...]` they are
     fine).

   A kiln-host too old to know `--unported` (it refuses the option), or
   an answer Kiln can't read, skips this check: kiln-host starts and
   refuses such a section itself (see "If kiln-host stops"). The boot log
   says `klipper: config sections not checked before kiln-host: ...`
   then. A few refusals depend on more than one section (for example
   `homing_heaters` naming a `heater_generic`); kiln-host still finds
   those itself when it starts.

Otherwise Python klippy starts without trying kiln-host, and the reason
names each plugin that can't run and why, then each section kiln-host
refuses with its file and line (the first three, then how many more),
for example
`afc: AFC changes klippy's and Kiln's IFS objects at run time` or
`hot-chamber: [heater_generic chamber] (plugins/hot-chamber/plugin.cfg:4): a heater's sensor of type temperature_combined is not ported to kiln-host yet`.
A section in your own config has no plugin name in front:
`[temperature_sensor box] (local.cfg:12): sensor type BME280 is not ported to kiln-host yet`.

Native ports today: `spoolman_slots` (the spoolman plugin 1.1.1) and
`ad5x_nozzle_guard` (the shipped nozzle guard 1.1.0).

## If kiln-host stops

kiln-host runs under a small watcher (a shell process that waits). The
watcher starts Python klippy instead when kiln-host:

- exits during startup (exit 3: a config it can't run, or a crash);
- reports an error or shutdown state before it is ready;
- isn't ready within `ready_timeout` (it is stopped: INT, then KILL after
  10 s);
- ends later, for example at a `RESTART` with a config it refuses.

Then the choice is made again: when the reason is a plugin enabled while
kiln-host ran, that plugin is the reason; otherwise the record says
kiln-host failed. When kiln-host refused the config (exit 3), the reason
is kiln-host's own line, which names the section and its file, for
example `kiln-host stopped during startup (exit 3): [heater_generic
chamber] (/data/ad5x/plugins/hot-chamber/plugin.cfg:1): klippy module
'heater_generic' is not ported to kiln-host yet` (the list of files that
included it is left out; `/run/ad5x/kiln-host.err` has it). Both hosts
never run at once, and `S61klipper stop` ends the watcher first, so
nothing starts after a stop.

## Where to see it

- `GET /machine/kiln_os/kiln_host`: the switch, the host and why
  (`docs/api.md`).
- `printer.kiln_plugins.host` (`printer.ad5x_plugins.host` on the AD5X
  too, and on releases before v1.3.0): `klippy` or `kiln-host`.
- `printer.kiln_plugins.host_reason` (`ad5x_plugins` as above): empty normally; with the switch on
  but Python klippy running, why.
- A Klipper warning (Fluidd and Mainsail show it) when you switched it on
  but Python klippy runs (on by the printer's default, only after
  kiln-host stopped; a plugin that keeps Python klippy is in
  `host_reason` and `KILN_HOST`, not a warning): `kiln-host is switched on, but this printer runs
  on Python klippy: REASON. Printing works as usual.`, and after kiln-host
  stopped also `Details: /run/ad5x/kiln-host.err`. `KILN_HOST_ON`,
  `KILN_HOST_OFF` and `KILN_HOST` in the console say the same.
- The print history: each print's entry records the host it started on,
  so a print can be matched to kiln-host or Python klippy afterwards.
  Fluidd and Mainsail don't show it; read it from Moonraker's history,
  `GET /server/history/job?uid=JOB_ID` (or `/server/history/list`), in
  the job's `auxiliary_data`: the entry with `"name": "klipper_host"`,
  `"value": "kiln-host"` or `"klippy"` (docs/api.md). Only the host is
  recorded. Prints from before v1.3.0 have none.
- The boot log: `klipper: kiln-host BINARY (switched on in ...)`,
  `klipper: kiln-host BINARY (on by default on this printer, ...)` or
  `klipper: Python klippy, not kiln-host: REASON`.
- `/run/ad5x/klipper-host`: the record (JSON) both hosts read;
  `/run/ad5x/kiln-host.err`: kiln-host's own error output of the last
  start.
- `ENABLE_PLUGIN` while kiln-host runs, for a plugin that can't run
  there (its modules, or a section of its `plugin.cfg` that kiln-host
  refuses): `Plugin NAME can't run on kiln-host (WHY): Klipper's next
  start runs Python klippy`. The plugin is enabled all the same; with its
  `RESTART` Klipper comes back on Python klippy.

## Plugin authors

`plugin.json` may say which hosts the plugin is written for
(docs/plugin-api.md, `hosts`):

```json
"hosts": ["klippy", "kiln-host"]
```

`tools/check_plugin.py` checks the names. Listing `kiln-host` doesn't make
a Python module run there: that needs a native port, which Kiln keeps for
a few modules only. A plugin's config counts too (plugin API 1.14): a section of a Klipper
module kiln-host hasn't ported yet, or a sensor type it can't read, sends
the printer to Python klippy just as a Python module does (When kiln-host
runs, 5.). `kiln-host --unported` prints what that is today (one JSON
line: `modules`, `sensor_types`, `heater_sensor_types`); the list gets
shorter as kiln-host grows. A plugin that needs such a section can say so
with `"hosts": ["klippy"]`, which makes the reason plainer; without it
Kiln finds the section all the same. Plugins of macros and Moonraker
parts alone need nothing.
