# Data layout: /data/ad5x and /run

Where Kiln OS keeps its state on the printer, who writes each file, who
reads it, and what it means. The root file system is a read-only squashfs
that an update replaces whole. Everything that has to survive a reboot or
an update lives on the data partition.

- `/data` is the printer's `userdata` partition (p7, ext4, about 5.8 GB),
  stock's `/usr/data`. `S05ad5x-data` mounts it (the recovery OS mounts the
  same partition). Kiln OS keeps its files in **`/data/ad5x/`** and leaves
  stock's and zMod's files there alone. Updates never touch `/data`. One
  exception: Return to Flashforge firmware turns zMod's leftover include
  lines in stock's `config/printer.cfg` into comments (old file kept).
  With its box "Also remove Kiln OS's settings and files" it deletes
  everything in `/data/ad5x` but `stock/`, `stock.prev-*/`, `vendor/`,
  `recovery/touch-cal`, `bootloader/`, `return-stock/` and (unless asked)
  `printer_data/gcodes` ([recovery-os.md](recovery-os.md), "Kiln's data").
- `/run` and `/tmp` are tmpfs: empty at every boot.
- `usershare` (p6, stock's `/usr/prog`) is mounted read-only, to copy
  stock's root password, MAC address, saved Wi-Fi networks, Wi-Fi driver
  and per-printer calibration. Kiln OS writes there only in its own
  `kiln-stock-backup/` folder (`ad5x-stock-copy`, Return to Flashforge
  firmware) and stock's board-update marks (`Update`, `UpdateM`, Return to
  Flashforge firmware).

Paths below are under `/data/ad5x/` unless they start with `/`. "Main" and
"recovery" say which OS reads or writes a file. Who runs each script, and
when, is in [boot-order.md](boot-order.md).

### On the Creator 5

The Creator 5 image's `S05ad5x-data` follows the printer (`lib/printer.sh`,
[creator5/start-scripts.md](creator5/start-scripts.md)); the AD5X's steps are as
before (`tools/test_data_setup.py`). On a Creator 5:

- `usershare` is mounted read-only with `noload` (no journal replay), as
  `kiln-model` does. It has no `Adventurer5M.json`.
- Stock's calibration is on `userdata`: its Klipper `printer.cfg`
  (`/data/config`) and `/data/firmwareRes/config/*.json`, only read. In USB
  test mode `userdata` is mounted read-only with `noload` at
  `/tmp/userdata` for this. `unit.cfg` is made from it when missing
  or still the image's default (`ad5x-unit-cfg --printer creator5`: the tools' positions, docks and Z
  offsets, the hotends' and the bed's PID; stock's input shaper as data
  only, commented out), and its bed mesh goes into `printer.cfg`'s `SAVE_CONFIG`
  block as the `default` profile once, while `printer.cfg` is still the
  untouched first-boot copy ([creator5/klipper.md](creator5/klipper.md),
  "Stock calibration").
- The first-boot files (copied by `S05ad5x-data`, as on every printer)
  come from `/usr/share/kiln/defaults/creator5`: `printer.cfg`
  (`klipper/creator5/printer.cfg`, which includes
  `/usr/share/kiln/klipper/creator5/creator5.cfg`, `/run/kiln/klipper/*.cfg`,
  Kiln's core `kiln.cfg` and `unit.cfg`) and `unit.cfg` (the default
  without stock's calibration), and from `/usr/share/ad5x/defaults` the
  image's `moonraker.conf`. None of the AD5X's: no `local.cfg`,
  `plugins.cfg` or `macros/`, and no zMod plugin counterparts.
- A `printer.cfg` that doesn't include `creator5.cfg` (from the image, or
  next to it in a hand copy) is moved into `backup-full-config-N` and
  replaced by the default, without its `SAVE_CONFIG` block: it is another
  printer's (the AD5X's default on a bring-up `data.img`).
- Kiln's Klipper stays off: nothing writes `klipper.enable` on the Creator 5
  (on the AD5X `ad5x-mcu` does, `S60ad5x-eboard`). The owner creates it to
  turn Kiln's Klipper on; the image has the config, the modules and the
  boards' waker ready for it.
- Another printer's image (a codename the script doesn't know) gets the
  shared steps only and no Klipper config.

## Switches

A switch is a file whose presence (or content) turns something on or off.
Create it with `touch`, delete it to undo. Most take effect at the next
boot or the next start of the service.

| File | Effect | Default | Read by | Written by |
|---|---|---|---|---|
| `klipper.enable` | Klipper starts at boot. Created once the boards run Kiln's Klipper firmware. On the Creator 5 also the boards' waker (`S60kiln-boards-wake`). | created by the first start (AD5X); absent (Creator 5) | `S61klipper`, `S60kiln-boards-wake` (Creator 5) | `ad5x-mcu boot` (`S60ad5x-eboard`, AD5X); you (Creator 5) |
| `ifs-klipper.enable` | The IFS runs Klipper firmware: `ad5x-mcu` flashes it and keeps it current, `S61klipper` adds its `[mcu ifs]` config. Without it the IFS keeps Flashforge's firmware and `ifs.py` talks to that. | absent | `S61klipper`, `ad5x-mcu`, `ad5x_plugins.py` | you; the IFS firmware switch (`S68ad5x-update-agent`) creates it for a switch to Klipper; `ad5x-mcu flash-ifs` with Flashforge's `ifs.hex` (or `stock`) removes it |
| `ifs-switch.enable` | The owner allows the IFS firmware switch (Settings > Devices > IFS firmware, `POST /machine/kiln_os/ifs_firmware`): without it (and without `ifs-klipper.enable`, which counts too) a switch to Klipper is refused and the screen hides the row. The way back to stock needs none. `docs/ad5x/mcu-flashing.md`, "IFS firmware switch". | absent | `S68ad5x-update-agent`, Moonraker `kiln_os` | you, as root (or a plugin's root script you allowed); the switch keeps it when it puts stock back on an IFS that had `ifs-klipper.enable` |
| `kiln-host.enable` | Klipper runs on the Rust host kiln-host instead of Python klippy when it can (a test feature, `docs/kiln-host.md`). May hold `bin=` and `ready_timeout=` lines. Read at each start of Klipper. | absent | `S61klipper` (`ad5x_plugins.py host`), Moonraker `kiln_os` | you, as root; `KILN_HOST_ON` / `POST /machine/kiln_os/kiln_host` through `S68ad5x-update-agent` (renames `kiln-host.enable.off` back, else creates it empty) |
| `kiln-host.enable.off` | The kiln-host switch, switched off with `KILN_HOST_OFF` / `POST /machine/kiln_os/kiln_host?enable=false`: kept so its `bin=` and `ready_timeout=` lines come back at the next on. Nothing reads it while it has this name; delete it to forget the lines. | absent | `S68ad5x-update-agent`, Moonraker `kiln_os` (`saved_off`) | `S68ad5x-update-agent` (renamed from `kiln-host.enable`; an older one is replaced) |
| `kiln-agent.enable` | The root update agent's loop runs as the Rust program `/usr/bin/kiln-agent` instead of the shell script (a test feature, `docs/kiln-agent.md`): the same requests and answers. May hold a `bin=` line (an absolute path to another binary, root's and not writable by group or others, nor any folder above it: not in `/tmp`). Read when `S68ad5x-update-agent` starts its loop; when kiln-agent stops other than after a reboot, the shell loop takes over until the next start. | absent | `S68ad5x-update-agent` (`rust_agent`) | you, as root |
| `mainboard-reset.disable` | Creator 5 image only: `S59kiln-mainboard-reset` leaves the main board's NRST and BOOT0 (GPIO 49/50) alone at start: no claim, no pulse. Klipper's guard and `kiln-mainboard-reset` by hand still work (as root; Klipper's user can't claim the pins). For the hardware checks of [creator5/mainboard-firmware.md](creator5/mainboard-firmware.md), "Stage S". | absent (one pulse at every start) | `S59kiln-mainboard-reset` | you |
| `mcu.disable` | `ad5x-mcu boot` only starts the eboard and flashes nothing. | absent | `ad5x-mcu` | you |
| `helixscreen.disable` | HelixScreen does not start. (Older docs say `helixscreen.enable`: the screen is on by default now.) | absent | `S70helixscreen` | you |
| `helixscreen.drm` | HelixScreen draws through DRM instead of `/dev/fb0`, where the kernel has a DRM device (`/dev/dri/card0`: the opt-in 7.3). Ignored on 6.6 and stock. | absent | `S70helixscreen` | you |
| `wifi.disable` | No Wi-Fi at all: `wpa_supplicant` does not start, and in the main OS on NetworkManager `wlan0` is left unmanaged and down, so the screen has nothing to switch on. The screen's own Wi-Fi switch is separate (HelixScreen's `settings.json`; rfkill, or `nmcli radio wifi` on NetworkManager). | absent | `S42ad5x-wifi` (main and recovery), `S40ad5x-network` (main) | you |
| `network-legacy` | Main OS: the old network way at every start (`wpa_supplicant` and `udhcpc` from `S41ad5x-eth`/`S42ad5x-wifi`, HelixScreen's `wpa_supplicant` backend) instead of NetworkManager ([network.md](network.md)). The recovery OS always works this way. | absent | `S40ad5x-network` | you |
| `network-legacy.auto` | Main OS: as `network-legacy`, made by the printer: NetworkManager had no network at a start where one was expected and the old way then had one. Holds the date and the reason; delete it to try NetworkManager again ([network.md](network.md), "Safety net"). | absent | `S40ad5x-network` | `S40ad5x-network` (its check) |
| `recovery-update.disable` | The main OS never rewrites the recovery OS in slot A. | absent | `S99ad5x-update-recovery` | you |
| `watchdog.disable` | No hardware watchdog: a hung printer is not restarted on its own (a power cycle is needed, as before). Kiln's U-Boot then starts the kernel with the watchdog stopped, and `S05ad5x-watchdog` starts no feeder (and stops a watchdog that is running anyway). Takes effect at the next boot; `/etc/init.d/S05ad5x-watchdog start` applies it at once (with the feeder stopped first: `stop`). | absent (watchdog on, Kiln's kernels only) | `S05ad5x-watchdog` (main and recovery), U-Boot | you |
| `recovery/noauto` | The recovery OS installs nothing on its own at boot (no staged update, no USB stick, no rescue marker). | absent | `S85ad5x-auto` (recovery) | you |
| `kernel/mainline` | Start the opt-in mainline 7.3 kernel instead of 6.6. | absent | `S00ad5x-kernel`, `ad5x-kernel` | `ad5x-kernel mainline on` / `off` |
| `kernel/extended-memory` | Extended memory: on a 512 MiB board Kiln's kernels get the second bank (all 512 MiB) from the next start; without it every board runs in standard memory (256 MiB). Not on the first start after an install, nor while `kernel/extended-memory-failed` is there ([memory.md](memory.md), "Extended memory"). Root's, 0644. | absent | `S00ad5x-kernel`, Kiln's U-Boot, `ad5x-memory`, Moonraker `kiln_os` | `ad5x-memory extended on` / `off` (also via Kiln's API and the touch screen) |
| `kernel/cmdline-extra` | Extra kernel options added at the end of Kiln's kernel command line (for tests; `loglevel=8` brings the full console back). In standard memory a `mem=` word at 0x30000000 there is taken out. | absent | `S00ad5x-kernel` | you |
| `ssh/screen-reset.disable` | The touch screen's Reset root password (Settings > System) is turned off: the update agent refuses it. A factory reset still sets the password to `root` and removes this file. Root's, 0600, in root's 0700 `ssh/`; unlike the other switches, anything at this name (a link, a folder) counts, so an odd file never turns the reset back on. Never made by boot, install or update. | absent (the reset works) | `S68ad5x-update-agent`, `ad5x-passwd --status` | `ad5x-passwd --lock-reset` / `--unlock-reset` (SSH or a terminal only), `S68ad5x-update-agent` (removes it at a factory reset) |
| `umask-ssh` | `077`: root's SSH sessions create private files (umask 077) instead of 022. | absent (022) | `S50dropbear` (main) | `ad5x-umask off` / `on` |
| `klipper-mlock.disable` | Klipper's memory is not locked in RAM (`ad5x_mlock`), from klippy's next start. | absent (locked) | `klipper/ad5x/extras/ad5x_mlock.py` | you |
| `stock-copy.disable` | The main OS makes no second copy of the saved stock system on the usershare partition (`kiln-stock-backup/`). | absent | `S99ad5x-stock-copy` | you |
| `netconsole` | Kiln's own boot loader only: U-Boot's console goes over UDP (port 6666) to the computer whose IPv4 address is the file's first line; output only. | absent | Kiln's U-Boot (patches 0047, 0048) | you |
| `netconsole-input` | With `netconsole`: U-Boot also takes keys from the network. | absent | Kiln's U-Boot (patch 0048) | you |

## Configuration files you may edit

| File | What | Read by | Written by |
|---|---|---|---|
| `network.conf` | Ethernet: `MODE=dhcp` or `MODE=static`, `ADDRESS=a.b.c.d/nn`, `GATEWAY=`, `DNS="..."`, optional `IFACE=`. An invalid static setup falls back to DHCP. Shared with the recovery OS. The main OS on NetworkManager makes its Ethernet connection from it at every start, read the same way ([network.md](network.md)). | `/usr/lib/ad5x/network.sh` (`S41ad5x-eth`, main and recovery), `S40ad5x-network` (main) | you |
| `wpa_supplicant.conf` | Saved Wi-Fi networks (mode 0600). The first start copies stock's networks. A file it can't read is moved to `wpa_supplicant.conf.bad-<date>` and a new one started (old way). The main OS on NetworkManager makes its Wi-Fi connections from it at every start and writes networks joined, changed or forgotten on the screen back into it, keeping every line it doesn't change ([network.md](network.md)). | `S42ad5x-wifi`, `wpa_supplicant`, `S40ad5x-network` (main) | `S42ad5x-wifi`, `wpa_supplicant` (when the screen saves a network), `S40ad5x-network` and `lib/ad5x_network.py` (main, NetworkManager's write-back) |
| `camera.conf` | `CAMERA=off`, `RESOLUTION=`, `FPS=`, per camera `RESOLUTION_2=` etc. Not read if others can write it. | `S64ad5x-camera` | you |
| `screen.conf` | The screen in the browser: `SCREEN=off`, `FPS=`, `QUALITY=`. | `S65ad5x-screen` | you |
| `logo.jpg` | Your own boot logo (800x480 JPEG), replaces Kiln's. | `S07ad5x-board`, `ad5x-mcu` (board update screens) | you |
| `recovery/logo.jpg` | Your own recovery logo (800x480 baseline JPEG). | `S07ad5x-board` (recovery) | you |
| `nginx/*.conf` | Extra nginx servers, for example a second web UI on another port. Must be root's: nginx runs as root. | nginx (`include` at the end of `/etc/nginx/nginx.conf`) | you, as root |
| `kiln-os.token` | Read token for a private update server. `S68` makes it `root:klipper` 0640. | Moonraker `kiln_os` (`token_file`) | you |
| `ssh/authorized_keys` | Root's SSH keys (`/root/.ssh` is a link to `ssh/`, in both OSes). | dropbear | you |
| `ssh/root-password` | Root's password set with `passwd` / `ad5x-passwd`: one SHA-512 crypt hash (`$6$...`, never the password), root's, 0600. Used at every start of both OSes instead of stock's when it is a regular file of root's with one name, not a link, writable by root only, in `ssh/` (root's, no link), holding one valid `$1$`/`$5$`/`$6$` hash; anything else is ignored (a line in the boot log) and stock's password applies. Delete it (`ad5x-passwd --stock`) for stock's again. | `S05ad5x-data` (main and recovery, `lib/rootpw.sh`), `ad5x-passwd --status` | `ad5x-passwd` (written beside it and renamed), the touch screen's reset through `S68ad5x-update-agent` (`ad5x-passwd --default`: `root`) |

The Klipper config lives in `printer_data/config/` (below). Which file
there holds what is in [config-layout.md](config-layout.md).

## printer_data

`printer_data/` is Klipper's and Moonraker's data directory, owned by user
`klipper`. `/home/klipper/printer_data` is a link to it (board overlay), so
both paths name the same files.

| Path | What | Written by |
|---|---|---|
| `printer_data/config/` | `printer.cfg`, `unit.cfg`, `local.cfg`, `plugins.cfg`, `moonraker.conf`, `variables.cfg`, `macros/*.cfg` and the generated `plugins-active.cfg`, `moonraker-plugins.conf` and `.kiln-pinned/` (pinned plugins' Moonraker parts); see [config-layout.md](config-layout.md) | `S05ad5x-data` (first-boot copies, `macros/` templates), Klipper, `S61klipper`, `S62moonraker`, you |
| `printer_data/logs/` | `klippy.log` (and dated copies, at most 5 and 50 MB), `moonraker.log`, `helixscreen.log`, `wifi.log` (+ `.1`), `network.log` (+ `.1`, main OS); see [logs.md](logs.md) | the services, `S42ad5x-wifi` or `S46ad5x-wifi-log`, `S40ad5x-network` |
| `printer_data/gcodes/` | Uploaded print files | Moonraker |
| `printer_data/plugin-staging/` | A plugin while `INSTALL_PLUGIN` clones it; moved into `/data/ad5x/plugins/` in one step when complete, so Moonraker (which watches `config/plugins`) never sees a half-cloned plugin. Empty between installs | `ad5x_plugins.py` |
| `printer_data/kiln-catalog/` | A newer signed plugin list `UPDATE_PLUGIN_CATALOG` fetched (`plugin-catalog.json` and its `.sig`), used instead of the image's while its serial is higher (plugin API 1.17, docs/plugins.md "Plugin list updates"); delete the folder to go back to the image's list | `ad5x_plugins.py` |
| `printer_data/comms/klippy.sock` | Klipper's API socket | Klipper (`S61klipper` passes the path) |
| `printer_data/comms/log-mode` | `short` or `extended [until]`: log detail for Moonraker (`-v`) and HelixScreen | Klipper's `LOG_MODE` (`ad5x_log.py`); read by `S62moonraker`, `S70helixscreen` |
| `printer_data/comms/run-setup-wizard` | Run the setup wizard once more at the next screen start | `SETUP_WIZARD` (`ad5x_setup.py`); HelixScreen deletes it |
| `printer_data/comms/klippy-config.json` | Remembers whether the current `klippy.log` already holds the full config | Klipper (host patch 0006) |

## State the system keeps

| Path | What | Written by | Read by |
|---|---|---|---|
| `clock` | Last known time (seconds since 1970, UTC). The printer has no battery clock. | `ad5x-clock save` (`S51ad5x-clock`, every 15 min and at stop) | `ad5x-clock restore` (`S05ad5x-data`, main and recovery), `S00ad5x-kernel` (times in failure records) |
| `health/confirmed-release` | The release key of the last confirmed start (two lines: `/etc/ad5x-release`, then `content ID` from `/etc/kiln-content-id`, else kiln-version's `COMMIT`): another one at a start is a new release, checked by the printer stack; the older one-line format counts as another (`docs/boot-slots.md` "Boot confirmation") | `S99ad5x-booted` (each confirmed start) | `S99ad5x-booted` |
| `health/klippy-ready` | sha256 of klippy's `.cfg` files the last time klippy was ready: the same config again requires "ready" at a new release's first start | `printer-health` | `printer-health` |
| `health/log` | The boot confirmation's failures: time, which check (floor, printer-stack), why, release, kernel, memory mode; also when extended memory was not blamed for one. The newest 100 lines | `S99ad5x-booted` (`fail_record`; `failed` from `printer-health`), `S00ad5x-kernel`, `uboot_mem_mirror` | you |
| `kernel/userspace-failed` | One line per start that failed the floor or the printer stack check since the last confirmed one, `UBOOT\|PENDING\|CHECK\|WHY\|WHEN` (U-Boot's state of that start, the chain's `extended-memory-pending` line, `-` for none): the next start doesn't blame extended memory for it (`docs/boot-slots.md` "Failures kept on /data") | `S99ad5x-booted` (removed at a confirmed start), the recovery OS's `rc_uboot_fresh` (removed) | `S00ad5x-kernel`, `uboot_mem_mirror`, `rc_uboot_fresh` |
| `health.off` | Create it: the printer stack is never checked, the floor alone confirms a start (also during a check) | you | `S99ad5x-booted`, `printer-health` |
| `health.conf` | `HEALTH_REQUIRE_READY=auto` (default), `yes` or `no`: whether a new release's first start needs a ready klippy | you | `printer-health` |
| `kernel/pending` | "UPTIME slot S RELEASE": Kiln's kernel was staged and jumped to, userspace not reached yet | `S00ad5x-kernel` (stock pass) | `S00ad5x-kernel` (next boot: a failure), `S99ad5x-booted` |
| `kernel/started` | Kiln's kernel reached userspace, start-up not finished yet. "UPTIME slot S RELEASE direct" when a boot loader started it directly (no stock pass, no `pending`): `S99ad5x-booted` makes it `last-ok` as any other; the next stock pass drops such a marker without counting it | `S00ad5x-kernel` (renames `pending`, or writes it on a direct start) | `S00ad5x-kernel`, `S99ad5x-booted` |
| `kernel/unfinished` | How many starts in a row reached userspace but not `S99ad5x-booted` (the second one counts as failed) | `S00ad5x-kernel` | `S00ad5x-kernel` |
| `kernel/failed` | Release of Kiln's kernel that didn't finish starting (line 1) and why and when (line 2). While it names the image's release, boots stay on the stock kernel. | `S00ad5x-kernel` | `S00ad5x-kernel`, `ad5x-kernel`, Moonraker `kiln_os` (Fluidd warning, `GET /machine/kiln_os/kernel`) |
| `kernel/failed-mainline` | The same for the opt-in 7.3: boots go on with 6.6 | `S00ad5x-kernel` | same as `failed` |
| `kernel/history` | One line per failed or unfinished start | `S00ad5x-kernel` | `ad5x-kernel` (last line), you |
| `kernel/last-ok` | The last start of Kiln's kernel that finished | `S99ad5x-booted` | you, `ad5x-kernel` |
| `kernel/extended-memory-pending` | "UPTIME slot S RELEASE" as `pending`: this start (on the stock SPL's chain) is in extended memory and hasn't finished yet. Found by the next stock pass: the start in extended memory failed (`extended-memory-failed`), that start's `pending`/`started` dropped without counting it, our kernel started again in standard memory | `S00ad5x-kernel` (stock pass, before the jump, synced) | `S00ad5x-kernel`; removed by `S99ad5x-booted` |
| `kernel/extended-memory-failed` | One line, "REASON, WHEN" (WHEN: the clock, "after ... (last saved clock)" or "date unknown"): a start in extended memory didn't finish. While it is there every start is in standard memory | `S00ad5x-kernel` (stock pass); copied from Kiln's U-Boot's `failed-mem` record by `S00ad5x-kernel` (our kernel, started by U-Boot) or `S99ad5x-booted` (`lib/uboot.sh`) | `S00ad5x-kernel`, Kiln's U-Boot, `ad5x-memory` (`failed=`), Moonraker `kiln_os`; removed by `ad5x-memory extended on` (which also takes `failed-mem` out of U-Boot's records) |
| `kernel/extended-memory-testing` | Present while `S05ad5x-memtest` runs the second bank's test (written and synced before it, removed after). Found at a start: the test didn't finish, and it becomes `extended-memory-failed` ("memtest: start did not finish, WHEN") | `S05ad5x-memtest` | `S05ad5x-memtest` |
| `kernel/extended-memory-tested` | "memtest: N/65536 high-bank pages tested, 4 passes, T ms, WHEN": the second bank passed its one-time test; not run again (delete it to test again) | `S05ad5x-memtest` | `S05ad5x-memtest` |
| `vendor/` | Flashforge's driver modules and board tools copied from this printer (`module_driver/`, `bin/`, `lib/`, `MANIFEST`, `SHA256SUMS`). Needed only on the stock kernel (fallback, recovery OS). Never in an image. | installer, `ad5x-vendor ensure` (`S06ad5x-modules`) | `S06ad5x-modules`, `S07ad5x-board`, `/usr/bin/cmd_*` wrappers (both OSes) |
| `stock/` | The stock system saved before it was replaced: `rootfs.squashfs`, `kernel.img`, their sha256s (`SHA256SUMS`) | installer, `ad5x-update --replace-stock` | `ad5x-restore-stock` (both OSes), `ad5x-vendor` (to refill `vendor/`), `ad5x-status` |
| `stock/boot.img`, `stock/boot.img.sha256`, `stock/boot.img.info` | The first MiB of the eMMC (the boot ROM's block, the GPT, Flashforge's SPL and its data), saved once, read only, before a boot loader of Kiln's own is ever written there. Its sha256 is in its own file, not in `SHA256SUMS`; `boot.img.info` names the SPL (its banner). Saved only from Flashforge's boot loader (`INGE` at 0, a GPT, `LPSM` at 0x4400, U-Boot SPL 2013.07), not from Kiln's own. Saved again unless `boot.img` is exactly 1 MiB (1048576 bytes) and its sha256 file checks; `ad5x-restore boot` takes only exactly 1 MiB with `INGE`, a GPT (entries where its header says, ending before 0x4400, CRCs right) and the SPL table's partitions. Kept when stock is saved again | `S99ad5x-booted` (main OS in slot B, when missing) | `ad5x-restore --i-know /data/ad5x/stock boot` (recovery OS), you (copy it off the printer) |
| `mcu/` | Board firmware records and logs: `log`, `eboard`, `ifs`, `mainboard.uid`, `nations.log`, `iap.log`, `ifs.log`, `klipper-enabled`, `.mbver` | `ad5x-mcu` | `ad5x-mcu` (`ad5x-mcu status`), you |
| `helixscreen/config/settings.json` | HelixScreen's settings (language, Wi-Fi switch, touch calibration, wizard done). Seeded on the first start; an existing file is never replaced. | `S70helixscreen` (first start), HelixScreen | HelixScreen, `S42ad5x-wifi` and `S40ad5x-network` (Wi-Fi switch), `ad5x-touch-units`, the recovery UI (language) |
| `helixscreen/offer-setup-wizard` | One line (when, by whom): Kiln OS was installed again over stock with the screen's settings from before kept; the screen asks once "Run the setup wizard?" ([setup-wizard.md](setup-wizard.md), "After a reinstall") | the installer (`tools/install/ad5x-install.sh`, when `helixscreen/config/settings.json` exists) | HelixScreen (`HELIX_WIZARD_OFFER_FILE`, set by `S70helixscreen`); deleted at Run or Skip, or when a wizard runs anyway |
| `bootloader-notice/` | The main screen's boot loader notices: `starts` (complete starts of the main OS, capped), `update-seen` (the update notice that was shown), `install-dismissed` (the install notice was closed), `last` | `ad5x-bootloader-notice` (`S99ad5x-update-recovery`), HelixScreen (patch 0094) | `ad5x-bootloader-notice`; the notice itself goes to `/run/ad5x-bootloader-notice` for `S70helixscreen` |
| `bootloader/` | Kiln's own boot loader: `state` (the install record), `log`, `before-upgrade.img` (the old Kiln SPL, kept before an update of it) | `ad5x-bootloader-install` | `ad5x-bootloader-install`, the recovery screen |
| `return-stock/` | Return to Flashforge firmware: `request` (asked for from the main OS or a stick), `state` (a return that hasn't finished), `log`, `before-spl.img` | `ad5x-return-stock`, `ad5x-restore-stock`, `ad5x-boot-recovery` | `ad5x-return-stock`, the recovery screen |
| `helixscreen/cache/`, `helixscreen/.helixscreen/` | HelixScreen's cache and settings backups | HelixScreen | HelixScreen |
| `NetworkManager/` | Main OS: NetworkManager's state (DHCP leases, its secret key, timestamps; `/var/lib/NetworkManager` links here), 0700. Its connections are not here (they are made new in `/run` at every start). `NetworkManager.state` and `NetworkManager-intern.conf` are removed at every start. | NetworkManager, `S40ad5x-network` | NetworkManager |
| `recovery/touch-cal` | Touch range for the recovery UI, "min_x min_y max_x max_y" in stock-kernel units on every kernel (the UI converts it to raw units at use on our kernel) | `ad5x-touch-units --recovery-cal` (`S70helixscreen`) | `S80ad5x-recovery-ui` |
| `model.conf` | Creator 5 image only: the owner's choice of model (`MODEL=Creator5` or `Creator5Pro`) and of the Pro's extras, which wins over what `kiln-model` finds | the owner (`kiln-model set ...`) | `kiln-model` (`S05kiln-model`) |
| `model.last` | Creator 5 image only: the last model `kiln-model` found from stock's files, for a start where they can't be read | `kiln-model` | `kiln-model` |
| `recovery/update.log`, `recovery/update.tries` | Rewriting slot A with this image's recovery OS: log, and "ID tries" | `S99ad5x-update-recovery` | `S99ad5x-update-recovery`, you |
| `ssh/hostkeys/` | SSH host keys, shared by both OSes (bound at `/run/dropbear`) | dropbear | dropbear |
| `plugins/` | Other people's and your own plugins (git clones, owned by `klipper`). Never touched by updates. | you, `INSTALL_PLUGIN`, Moonraker's update manager | `ad5x_plugins.py`, `S62moonraker` |
| `plugins-root/<name>/` | Root's copy of a plugin's `root/` folder (root-owned), made when `install.sh` or `update.sh` ran; `.sha256` says which `root/` it is. Deleted after `uninstall.sh`. ([plugin-root-hooks.md](plugin-root-hooks.md)) | `S68ad5x-update-agent` | `S68ad5x-update-agent` (runs the scripts from it), `ad5x_plugins.py` (`root_installed`, whether `update.sh` must run) |
| `plugins-root/init.d/` | Plugins' boot scripts (`S<NN><plugin>[.suffix]`), put there by their root scripts | the plugins' root scripts | `S69ad5x-plugin-boot` |
| `plugins-root/init.d-early/` | Plugins' early boot scripts (plugin API 1.16, issue #98), run right after `/data` is mounted | the plugins' root scripts | `S06ad5x-early-hooks` |
| `recovery-pins` | J19 pins the recovery OS holds (`PB0 high`; plugin API 1.17, issue #98) | the plugins' root scripts | the recovery OS's `S06ad5x-early-pins` |
| `plugins-root/.off` | Skips all plugin boot scripts (create it from the recovery OS's SSH when one keeps the printer from working) | you | `S69ad5x-plugin-boot` |
| `web/fluidd/` | Fluidd that Moonraker can update (owned by `klipper`). Delete it and reboot to go back to the image's Fluidd. | `S61ad5x-web`, Moonraker's update manager | nginx (through `/run/nginx/fluidd-root.conf`) |
| `web/mainsail/` | Mainsail that Moonraker can update (owned by `klipper`), made the first time Mainsail is chosen (the mainsail-kiln plugin uses the same folder). Delete it and reboot to go back to the image's Mainsail. | `ad5x-webui`, `S61ad5x-web`, Moonraker's update manager | nginx (through `/run/nginx/fluidd-root.conf`) while Mainsail is chosen |
| `webui` | The web interface on port 80: one line `fluidd` or `mainsail`; missing or anything else is Fluidd ([web-interface.md](web-interface.md)) | `ad5x-webui` (root; the root agent for `POST /machine/kiln_os/webui`) | `S61ad5x-web`, `ad5x-webui`, Moonraker `kiln_os` |
| `apps/klipper/`, `apps/moonraker/` | Daily Klipper/Moonraker packages. Used only while newer than the image's copy and the OS is at least the package's `os_min`. Delete to go back to the image's copy. | `S68ad5x-update-agent` | `/usr/lib/ad5x/apps.sh` (`S61klipper`, `S62moonraker`), Moonraker `kiln_os` |
| `umask.log` | Log of `ad5x-umask` changes | `ad5x-umask` | you |

Kiln's append-only logs (`update/last.log`, `recovery/update.log`, `mcu/log`,
`kiln-log/agent.log`, `kiln-log/plugins-root.log`, `kiln-log/passwd.log`, `umask.log`) are cut to their last 64 KiB at each boot
(`kiln_logs_trim`, `S05ad5x-data`).

## Updates and installs

| Path | What | Written by | Read by |
|---|---|---|---|
| `kiln-update/` | Moonraker's drop folder (owned by `klipper`): the downloaded `kiln-os-*-update.zip` or `klipper-*.tar.gz` / `moonraker-*.tar.gz`, and the requests `install` (file name, sha256), `restart-moonraker`, `kernel-retry`, `boot-recovery`, `service` ("ACTION NAME": start, stop or restart of klipper, moonraker, nginx, helixscreen or ad5x-camera), `ifs-firmware` (`stock` or `klipper`), `kiln-host` (`on` or `off`) | Moonraker `kiln_os` (`service` through the `kiln_agent` provider), `ad5x_plugins.py` (`restart-moonraker`) | `S68ad5x-update-agent` |
| `kiln-update/plugin-request`, `kiln-update/plugin-<name>.tar` | A plugin root script request: action, plugin name, sha256 of the packed `root/` folder (the tar) | `ad5x_plugins.py` | `S68ad5x-update-agent` |
| `kiln-update/status` | The agent's answer to the last request (`rebooting`, `refused: ...`, ...). Renamed into place, never written through. | `S68ad5x-update-agent` | Moonraker `kiln_os` |
| `kiln-update/plugin-status` | The agent's answer to a plugin request (`ok`, `failed: ...`, `timed out`, `refused: ...`), renamed into place | `S68ad5x-update-agent` | `ad5x_plugins.py` |
| `kiln-stage/` | Root-only (0700) staging: each request and file is moved here before root reads, hashes or unpacks it | `S68ad5x-update-agent` | `S68ad5x-update-agent` |
| `kiln-log/agent.log` | Log of the update agent (root's folder, readable by `klipper`) | `S68ad5x-update-agent` | you (over SSH) |
| `kiln-status/ifs-firmware` | The IFS firmware switch's last run (`target`, `state` running/done/failed, `phase`, `reason`, `message`, `version`; root's folder, readable by `klipper`). A run the printer's restart cut short is marked failed (`interrupted`) at the agent's start | `S68ad5x-update-agent` (`ad5x-mcu ifs-status`, `flash-ifs`) | Moonraker `kiln_os` (`GET /machine/kiln_os/ifs_firmware`) |
| `kiln-log/passwd.log` | Root password changes: set, set to the default (and by what: the touch screen's reset or factory reset), back to stock's, the reset locked or unlocked. No passwords or hashes | `ad5x-passwd` | you (over SSH) |
| `kiln-log/mainboard-reset.log` | Creator 5 image only: each reset of the main board (NRST pulse) and each refused one, with its reason (at start, Klipper's guard, by hand). Group `klipper` may append (0660); trimmed to its last 64 KiB at each start | `kiln-mainboard-reset` | you (over SSH) |
| `kiln-log/plugins-root.log` | Output and result of each plugin root script and boot script | `S68ad5x-update-agent`, `S69ad5x-plugin-boot`, `S06ad5x-early-hooks` | you (over SSH) |
| `update/` | Updates staged for the recovery OS (`*.swu`, `*.zip`); after an install `*.done` or `*.failed`; `*.stale`: still staged when the main OS started, so staged before that start and never installed (docs/updates.md, "Staged updates"); `last.log`, `applied.list` (sha256s of USB stick images already installed), `.work/` | `ad5x-update` (main), the installer, `S99ad5x-booted` (`*.stale`), `ad5x-recovery-auto` (recovery) | `ad5x-recovery-auto`, `ad5x-status` (recovery) |
| `moonraker-tmp/` | Moonraker's temporary folder (`TMPDIR`, owned by `klipper`, 0700): uploads are written here whole, then renamed into `gcodes`; update downloads and components' temp files. Emptied at each Moonraker start | Moonraker | Moonraker |
| `swupdate-tmp/`, `swupdate-apply.PID/` | Recovery OS: where SWUpdate unpacks a `.swu` before writing it (the daemon's folder; a run of `ad5x-swu-apply` of its own), when the partition has 256 MiB free (else `/tmp`). Emptied at the next start of `S70swupdate` | SWUpdate (`S70swupdate`, `ad5x-swu-apply`) | SWUpdate |
| `.kiln-removed/` | Return to Flashforge firmware's step 9 ("Also remove Kiln OS's settings and files"): each part of Kiln's data is renamed in here, then the folder is deleted. One left by a power cut is deleted by the next such run | `ad5x-return-stock` | `ad5x-return-stock` |
| `install/` | First install from stock: `recovery.squashfs` + `recovery.sha256` (written into slot A after the first start), `recovery.tries`, `state` (`flag-set` after the install switched, `done` once the main OS started completely, `returned` after Return to Flashforge firmware), `install.log`, `dl/` | `tools/install/ad5x-install.sh`, `S99ad5x-install-recovery` | `S99ad5x-install-recovery`, `S99ad5x-update-recovery` and `S00ad5x-kernel` (while `recovery.squashfs` exists, slot A still holds stock) |

## /run (RAM, gone at reboot)

Main OS:

| Path | What | Written by | Read by |
|---|---|---|---|
| `/run/ad5x-boot.log` | Boot trace: each script's start and end, uptime first | `rcS`, `ad5x-bootlog` | you, `ad5x-bootlog` (copies it into `ota` at 64 KiB) |
| `/run/ad5x-booted` | This boot's start-up has finished (empty file): made after the boot flag is back on this slot (`lib/slot.sh`, `start_done`) | `S99ad5x-booted` | `S68ad5x-update-agent`, `ad5x-update`, `ad5x-boot-recovery` |
| `/run/ad5x/logo-early` | `S02` drew the default logo (its depth in bpp) | `S02ad5x-logo` | `S07ad5x-board` |
| `/run/ad5x/shadow` | `/etc/shadow` with root's password (Kiln's `ssh/root-password`, else stock's; with neither the default `root`, so SSH and the serial console take root/root, never an empty password; the image's own `/etc/shadow` has the same default, `post-build.sh`), bound over `/etc/shadow`, 0600; a change is written into it in place, so it applies at once (both OSes) | `S05ad5x-data`, `ad5x-passwd` | login, dropbear |
| `/run/ad5x/root-hash.stock` | Stock's root hash as `S05` read it from usershare, 0600, for `ad5x-passwd --stock` (both OSes) | `S05ad5x-data` | `ad5x-passwd` |
| `/run/ad5x/screen-request/` | Main OS: the touch screen's requests to the root agent, root's only (0700), so no request survives a restart and Moonraker, Klipper and plugins can't make one. `root-password-default` (HelixScreen writes one line, `KIND STAMP`: `reset` from the Reset root password button or `factory-reset` from its factory reset, and the seconds since boot when the press began; refused when that is over 10 s ago; [helixscreen-integration.md](helixscreen-integration.md)), answered in `root-password-default.status` (`done`, `refused: ...`, `failed: ...`); `root-password-reset.state` (`locked` or `unlocked`) for the button. Handled by the agent's own screen loop, every second (pid `/run/ad5x-update-agent-screen.pid`) | HelixScreen (requests), `S68ad5x-update-agent` (answers, state) | the same |
| `/run/ad5x/remote-touch` | Main OS: the last touch from the browser's screen view, `STATE SECONDS` (`down` or `up`, seconds since boot), 26 bytes; the agent refuses the touch screen's password reset while a browser holds the screen or touched it in the last 30 s | `ad5x-fbstream` (`S65ad5x-screen`) | `S68ad5x-update-agent` |
| `/run/dropbear` | Bind mount of `/data/ad5x/ssh/hostkeys` (`/etc/dropbear` points here) | `S05ad5x-data` | dropbear |
| `/run/kiln/model`, `model.env`, `model.json`, `klipper/*.cfg`, `os-release` | Creator 5 image only: the model and the Pro's extras found at this start; Klipper's include for the extras; on a 5 Pro the image's os-release with `VERSION_CODENAME="Creator5Pro"`, bound over `/usr/lib/os-release` | `kiln-model` (`S05kiln-model`) | Klipper (`printer.cfg` include), `kiln_os` (`info` `model`), HelixScreen (the codename) |
| `/run/kiln/boards/eboard`, `eheaterboard`, `levelboard` | Creator 5 image only, when Klipper is on: each small board's state at this start (`status=`, and after an answer to identify `version=` and `firmware=flashforge` or `other`) | `kiln-boards-wake --state` (`S60kiln-boards-wake`) | `S60kiln-boards-wake` |
| `/run/kiln/klipper/probe.cfg` | Creator 5 image only: includes the toolhead's probe file, `probe-kiln.cfg` on Kiln's toolhead firmware or `probe-stock.cfg` on stock's, else `z-no-probe.cfg`; absent with Klipper off ([creator5/klipper.md](creator5/klipper.md), "The probe and the toolhead firmware") | `S60kiln-boards-wake` | Klipper (`printer.cfg` include) |
| `/run/kiln/mainboard/` | Creator 5 image only, root's with group `klipper` (0770): `lock`, the main board's lock (`flock`; held during a pulse, and by a main-board flasher for as long as it drives BOOT0 or NRST); `last`, the last pulse as `UPTIME KIND REASON` (seconds since boot, `auto` or `manual`; automatic pulses are refused under 30 s after any pulse); `log`, this start's resets | `kiln-mainboard-reset` (`S59kiln-mainboard-reset`, Klipper's `creator5_mainboard_guard`) | the same |
| `/run/ad5x-sound.conf`, `/run/ad5x-sound/` | `PWM=pwmchip0/pwm13`: where the buzzer is (only on Kiln's kernels; the AD5X and the Creator 5); the player's pid | `S35ad5x-sound`, `ad5x-sound` | Klipper's `ad5x_sound`, `S70helixscreen` |
| `/run/ad5x-memory.conf` | `MEM_KB=` (MemTotal), `LOW_MEM=1` under 300000 kB (a 256 MiB board, or a 512 MiB one in standard memory) else `0`, `HW_MEM_MIB=256\|512` (the board's RAM: `ad5x.ram=` from the boot loader, else the bank at 0x30000000, else MemTotal >= 400000 kB), `MEM_MODE=standard\|extended` (`ad5x.memmode=`, else whether that bank is on the command line), `MEM_MODE_FIXED=0\|1` (1: an older Kiln U-Boot started this, `ad5x.uboot=1` without `ad5x.memmode=`; it can't choose the mode, only a boot loader update changes it) (docs/memory.md, `lib/memory.sh`) | `S04ad5x-memory` | `S64ad5x-camera`, Moonraker `kiln_os`, plugins |
| `/run/resolv.conf` | Name servers of a static `network.conf`, or NetworkManager's (`rc-manager=file`, `/etc/resolv.conf` links here) | `network.sh`, NetworkManager | the resolver |
| `/run/ad5x-network/mode` | Main OS: this start's network stack, `nm` or `legacy` ([network.md](network.md)) | `S40ad5x-network` | `S41ad5x-eth`, `S42ad5x-wifi`, `/etc/default/NetworkManager` (`S45NetworkManager`), `S46ad5x-wifi-log` |
| `/run/ad5x-network/connections/` | Main OS: NetworkManager's connections (keyfiles, 0600), made from `network.conf` and `wpa_supplicant.conf` at every start; NetworkManager saves joined networks here | `S40ad5x-network` (`lib/ad5x_network.py`), NetworkManager | NetworkManager, the write-back |
| `/run/ad5x-network/manifest`, `watch.pid`, `sync.lock` | The Wi-Fi networks made at this start (the write-back only takes out these), the `inotifyd` watcher's pid, the write-back's lock | `S40ad5x-network` | `S40ad5x-network`, `lib/ad5x_network.py` |
| `/run/NetworkManager/` | NetworkManager's runtime files; `conf.d/50-ad5x-wifi-disable.conf` while `wifi.disable` is there. Never made on the old way: HelixScreen takes its NetworkManager backend when this exists | `S40ad5x-network`, `S45NetworkManager`, NetworkManager | NetworkManager, HelixScreen |
| `/run/ad5x/ifs-mcu/*.cfg` | The IFS's `[mcu ifs]` config, while it answers as Klipper and no plugin drives it | `S61klipper`, `ad5x_plugins.py` | Klipper (`ifs.cfg` includes it) |
| `/run/ad5x/ifs-klipper` | The IFS answered as Klipper at this start | `S61klipper` | `ad5x_plugins.py` |
| `/run/moonraker/moonraker.conf` | Moonraker's top config (includes `moonraker-updates.conf`, your `moonraker.conf`, the plugins' list) | `S62moonraker` | Moonraker |
| `/run/nginx/fluidd-root.conf` | Which Fluidd nginx serves (`root ...;`); also nginx's pid and temp files | `S61ad5x-web`, `S63nginx` | nginx |
| `/run/ad5x-camera/`, `/run/ad5x-screen.pid`, `/run/ad5x-clock.pid`, `/run/ad5x-watchdog.pid`, `/run/ad5x-update-agent.pid`, `/run/ad5x-plugin-boot.pid`, `/run/ad5x-plugin-root/`, `/var/run/{klipper,moonraker,helixscreen}.pid` | pid files | the scripts | the scripts' `stop` |
| `/run/ad5x-target`, `/run/ad5x-recovery-write.pid` | Mount point and lock while a slot is written | `ad5x-update`, `ad5x-boot-recovery` | the same |

Recovery OS:

| Path | What | Written by |
|---|---|---|
| `/run/ad5x/flag-at-boot` | The boot flag as recovery found it (why you are here) | `S01ad5x-recovery` |
| `/run/ad5x/swupdate.log` | SWUpdate's log | `S70swupdate` |
| `/run/ad5x/ui.log` | Touch UI log | `S80ad5x-recovery-ui` |
| `/run/ad5x/auto.log`, `/run/ad5x/auto.done` | Boot-time install log, and "done" | `ad5x-recovery-auto` |
| `/run/ad5x/auto-install` | The boot-time install's state for the touch screen's Installing Kiln OS page (`state=`, `step=`, `steps=`, `file=`, `pid=`) | `ad5x-recovery-auto`, `ad5x-swu-apply` |
| `/run/ad5x/usb/<dev>` | USB stick mounts | `ad5x-usb` |
| `/run/ad5x/rescue-root` | Root of a system started from a rescue stick | `ad5x-usb-rescue` |
| `/run/ad5x/ready` | Start-up finished (date) | `S99ad5x-recovery-ready` |
| `/run/ad5x-watchdog.pid` | The watchdog feeder (on Kiln's 6.6 only) | `S05ad5x-watchdog` |

## Other places outside /data/ad5x

| Path | What |
|---|---|
| `ota` partition (p5), first 11 bytes | The boot flag: `ota:kernel2` = slot B (main OS), anything else = slot A (recovery). Written by `S01ad5x-tryboot`, `S99ad5x-booted`, `ad5x-update`, `ad5x-boot-recovery` and the recovery OS. |
| `ota` partition at 64 KiB | The boot trace copy, readable after a hang: `dd if=/dev/mmcblk0p5 bs=1024 skip=64 count=8` |
| `/sys/fs/pstore` | Kiln's kernel's crash log (ramoops), mounted by `S05ad5x-data` |
| `/data/config/mod_data/` | zMod's files, read once by `S05ad5x-data` to carry plugin choices over (the AD5X only). Kiln OS never changes them. |
| `/data/config/printer.cfg` | Stock's Klipper config. Kiln OS doesn't use it. Return to Flashforge firmware turns `[include]` lines stock's Klipper can't load (zMod leftovers) into comments (`#kiln-off ...`); the old file stays as `printer.cfg.before-kiln-return`. If it can't be written, it is left as it was and the return goes on (`cfg=failed` in `/data/ad5x/return-stock/state`). |
| usershare `kiln-stock-backup/` | The second copy of `/data/ad5x/stock` (`kernel.img`, `rootfs.squashfs`, `SHA256SUMS`, `MANIFEST.txt`, `boot.img` + `.sha256` + `.info`). `S99ad5x-stock-copy` (main OS), `ad5x-bootloader-install` step 0, and Return to Flashforge firmware (`boot.img` only; a failed copy is recorded as `usboot=failed` and tried again by a later run). A `boot.img` there stays when a newer copy has none. A new copy is made next to the old one; when there is no room for both, the old one's big files go first, unless it holds the only `boot.img` that checks. |
| `/etc/kiln-version`, `/etc/ad5x-release`, `/etc/ad5x-recovery`, `/etc/ad5x-recovery-id`, `/usr/lib/os-release` | Read-only release marks in the image (version, which OS, recovery content ID, `AD5X_PLUGIN_API`) |

## Rules for new files

- Kiln's files go under `/data/ad5x/`, never loose in `/data` (stock and
  zMod own the rest).
- Name a switch `<thing>.enable` (off by default) or `<thing>.disable` (on
  by default), and check it with `[ -f ... ]` only.
- Root must not read, follow or write through a file that user `klipper`
  can replace: see how `S68ad5x-update-agent` stages requests and renames
  its answers.
- An append-only log should be added to `KILN_APPEND_LOGS` in
  `buildroot/package/kiln-system/lib/logs.sh`, which keeps the last
  64 KiB of each at every boot.
- Add the file to this page in the same commit.
