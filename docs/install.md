# Installing Kiln OS

How to put Kiln OS on a Flashforge AD5X that runs its stock firmware,
how to go back to stock, and what the installer does to the printer. Two
ways in: a USB stick (no tools needed) or SSH (with root access, for example
after zMod).

**Status (2026-11-23):** installed on one AD5X over SSH on 2026-10-19
(installer v0.0.3; stock firmware with zMod, stock running from slot B):
all six steps, the first start of the main OS and its writing of the
recovery OS, and every update since, from Fluidd. The USB-stick route
(stock's USB hook, the install screens) ran on the same printer on
2026-11-18, after a return to the stock firmware that removed Kiln OS's
data: all six steps and the screens worked; the restart at the end didn't
come by itself then, which v1.0.0-rc5 fixed (that fix has run under qemu
only so far, below). `tools/test_install.sh` runs both routes under qemu
every release, with and without zMod. The other slot layout (stock in
slot A) is **not yet tested on hardware**: it has run under qemu only.
For a printer that already runs the main OS from slot A, see
`docs/recovery-os.md`, "Main OS in slot A".

> **⚠ Your settings and configs do not come with you.** Kiln OS starts
> with its own Klipper configuration. It does **not** use the `printer.cfg`,
> macros or other `.cfg` files you edited on stock or zMod, your saved bed
> mesh, PID or input shaper results, Fluidd/Mainsail settings or print
> history. **Back up anything you want to keep before installing**
> (for example: download the `config` folder in Fluidd or Mainsail).
>
> Carried over: the Z offset, cutter and purge-box positions from stock's
> settings (`unit.cfg`), the Wi-Fi networks saved on stock's screen, and
> which zMod plugins were on
> (`docs/zmod-compat.md`). Nothing is deleted: the old files stay on the data
> partition and the stock system is saved for going back, but Kiln OS
> doesn't read them. After the install, run the setup wizard on the touch
> screen (PID, bed mesh, input shaper, Z offset; its Wi-Fi step joins a
> network if you don't use Ethernet).

> **The two boards get new firmware.** At its first start Kiln OS writes
> mainline Klipper firmware to the mainboard and the toolhead board (1 to 2
> minutes; the screen says "Updating the boards", with the board being
> written, its percentage, a bar and the elapsed time). If the screen then says
> "Switch off and on", do that: the toolhead board takes new firmware only
> right after power-on. Going back to stock puts Flashforge's board firmware
> back by itself at stock's first start (switch off and on). Details:
> `docs/ad5x/mcu-flashing.md`, "Automatic updates".

## What you need

- An AD5X running its stock firmware, with or without
  [zMod](https://github.com/ghzserg/zmod). Any firmware that still has stock's
  USB hook (`/usr/prog/app_startup.sh` runs `flashforge_init.sh` from a stick)
  works for the USB method; 3.1.0 has it.
- The install files of a release: `kiln-os-<version>-flashforge-ad5x-install.zip`
  (`kiln-os-<version>-install.zip` before v1.3.0-rc6; made by
  `tools/make_install_stick.sh`). It contains the recovery OS, the main OS as
  an update `.zip`, the installer and its screens. **It contains no
  Flashforge files and no kernel**: the drivers, board tools and kernel come
  from your own printer (see "Vendor files" and "Kernel" below).
- For the USB method: a USB stick, FAT32. 256 MB is enough; with 2 GB or more
  the installer also copies the printer's eMMC to the stick first (about
  1.3 GB, see "Backups").
- About 250 MB free on the printer's data partition (`/usr/data`): the saved
  stock system (~22 MB), the vendor files (~1 MB) and the images waiting for
  the first start.
- Network: the main OS uses the same Ethernet MAC as stock and DHCP. Wi-Fi
  starts with the networks saved on stock's screen (switched off ones stay
  off); join or change one on the touch screen (setup wizard, or any time
  in Settings > Connection > Network Settings), where the Wi-Fi switch
  also turns it off for good (it stays off after a restart, also without
  Ethernet, until you switch it back on there). Saved in `/data/ad5x/wpa_supplicant.conf`;
  `/data/ad5x/wifi.disable` turns Wi-Fi off completely. The main OS runs
  the network with NetworkManager, and goes back to the old way on its own
  if NetworkManager brings up no network ([network.md](network.md)).

## Method 1: USB stick (recommended)

1. Unzip `kiln-os-<version>-flashforge-ad5x-install.zip` into the top
   folder of a FAT32 stick. It holds `flashforge_init.sh`, `README.txt` and the folder
   `ad5x-install/`. **Never put an `AD5X-*.tgz` on the same stick**: stock
   would install it as a Flashforge firmware update.
   (On Linux, `sudo tools/make_install_stick.sh --device /dev/sdX` partitions,
   formats and fills a stick in one go; it asks you to type the device name.)
2. Printer off, stick in, printer on.
3. Stock starts, finds `flashforge_init.sh` and runs it before its own app.
   The screen shows "Installing, step n of 6" with a ring turning around
   the step number (a new picture about once a second, so you can see it
   is working) and how long the step usually takes. It takes a few minutes;
   step 2 takes up to 6 minutes when it also copies the eMMC to the stick.
   Don't switch the printer off.
4. **"Done, restarting"**: take out the USB stick. The printer restarts by
   itself into Kiln OS. Stock's start-up ignores a normal restart while the
   stick runs, so the installer forces one after a few seconds.
5. If the printer is still on, about 20 s later the screen says **"Switch
   off and on"**: take out the stick, then switch the printer off and on.
   This is safe: Kiln OS is installed and the switch is made.
6. Kiln OS starts. If stock ran from slot B, the recovery screen comes up
   first and installs the main system: **"Installing Kiln OS"**, step n of
   3, with a spinner and the elapsed time, and **"Don't switch the printer
   off"**. It takes a few minutes and
   restarts by itself. Then the main system starts; its first start takes a
   few minutes more (see "First start").
7. Leaving the stick in is harmless: Kiln OS never runs
   `flashforge_init.sh`. The log is `ad5x-install.log` on the stick.

The install screens on the stick are in English only: stock's start-up
hook has no language setting to go by. The recovery screen's Installing
Kiln OS page follows the touch screen language (English or Russian; a
printer set to another language shows English).

If the screen says **"Not installed"** or **"Installation failed"**, the
printer waits with the message on screen. To use it as before, remove the
stick and power-cycle: it starts its old firmware. Nothing is switched before every check
has passed, and the boot flag is the very last thing written. Read
`ad5x-install.log` on the stick for the reason. "Not installed" comes with
one of three lines:

- **"An earlier install didn't finish starting."** An earlier install
  already switched to Kiln OS, and the printer is back on stock (see "If
  the new system doesn't start"). To try again, put an empty file named
  `ad5x-install-retry` on the stick, next to `flashforge_init.sh`, and
  switch the printer off and on with the stick in.
- **"The printer has to restart once first."** The boot flag names the
  other slot (a Flashforge update waiting for its restart, for example).
  Remove the stick, switch the printer off and on, let it start, then try
  again with the stick.
- **"This printer can't be installed this way."** Any other reason: not an
  AD5X, not the stock firmware, a different eMMC layout, too little room
  on the printer. The log says which.

**Nothing happened?** If the printer starts its old firmware as usual with
the stick in, with no "Installing" screen and no `ad5x-install.log` on the
stick, stock didn't find or didn't run the stick. Stock's start-up looks
for it only once, early on (it waits 2 seconds for USB). Check:

- The stick is **FAT32**. Stock mounts only FAT; an exFAT or NTFS stick is
  skipped.
- `flashforge_init.sh` and the folder `ad5x-install/` are in the stick's
  **top folder**, not in a subfolder (unzipping can add one).
- **No other USB drive** is plugged in. Stock only looks at the first USB
  storage device (`sda`); with another one attached the stick can come up
  as `sdb` (issue #27). Unplug the others so the stick is the only one.
- **No `AD5X-*.tgz`** is on the stick. Stock installs that as a Flashforge
  firmware update instead and never runs `flashforge_init.sh`.

Then power-cycle with the stick in. If still nothing happens, try another
stick: a slow one may not be ready in time. Once Kiln OS is installed, its
updates and the recovery OS don't depend on any of this.

Markers you can put next to `flashforge_init.sh` on the stick:

| File | Effect |
|---|---|
| `ad5x-no-emmc-backup` | Skip the eMMC copy to the stick |
| `ad5x-install-retry` | Install again after an earlier attempt switched to Kiln OS and the printer is back on stock: the screen says "Not installed, an earlier install didn't finish starting" (see "If the new system doesn't start"). An empty file is enough. Deleted when used, so it can't start a loop |

## Method 2: SSH

You need root on the stock system: stock's own SSH (port 22). After zMod is
installed its password is `root`. Log in to **stock's** SSH, not a shell inside
zMod's chroot (the installer refuses to run there).

```
# on the computer: the ad5x-install folder from the stick zip
scp -r ad5x-install root@<printer>:/usr/data/ad5x-install
ssh root@<printer>
sh /usr/data/ad5x-install/ad5x-install.sh --check     # checks only, writes nothing
sh /usr/data/ad5x-install/ad5x-install.sh --reboot    # asks for YES, installs, restarts
```

`--check` prints what it would do: which slot gets which system, the saved
kernel, free space, whether zMod is there. Other options: `--yes` (don't
ask), `--emmc-backup DIR` (copy the eMMC to DIR, e.g. a mounted stick),
`--recovery`, `--main`, `--sums` with files or `http(s)://` URLs (fetched with
stock's curl) instead of the folder's files, `--retry`. `sh ad5x-install.sh
--help` lists them. Log: `/usr/data/ad5x/install/install.log`.

## What the installer does

The AD5X has two system slots on its eMMC (`docs/boot-slots.md`): slot A
(`kernel` p1 + `rootfs` p2) and slot B (`kernel2` p3 + `rootfs2` p4), and a
flag (`ota` p5) that tells the boot loader which one to start. Stock runs from
one of them; out of the factory both hold the same stock system. Kiln OS
puts its recovery OS in slot A and the main OS in slot B.

1. **Checks** (nothing is written before all pass):
   - an AD5X: device tree `ingenic,x2600` and stock's machine name `AD5X`;
   - the eMMC partitions where the boot loader expects them (names, start
     sectors and sizes of p1 to p7);
   - the running system is stock (not Kiln OS: then it says to use an
     update instead), it runs from the slot the boot flag names, and that
     slot's kernel partition holds a kernel (uImage);
   - the install files match `SHA256SUMS`, the main update has no kernel, the
     images fit their slots, and `/usr/data` has room;
   - no earlier install already switched to Kiln OS (see below).
2. **Stock is saved** to `/usr/data/ad5x/stock/`: `rootfs.squashfs` (the
   running root, its used bytes), `kernel.img` (the running slot's kernel
   partition), `SHA256SUMS`, `MANIFEST.txt`. Copied and read back. A copy that
   is already there and matches is kept (an older, different one is moved
   aside, its `boot.img` kept with the new copy). Return to Flashforge
   firmware uses it. Then the
   optional eMMC copy (stick, or `--emmc-backup`).
3. **Vendor files** are copied from the running stock system into
   `/usr/data/ad5x/vendor/` (below), from a fresh read-only mount of the stock
   root, so nothing zMod binds over it is taken.
4. **The free slot is written** and read back (sha256), then mounted to check
   it holds what it should:
   - stock in slot A (the usual case): the main OS goes into slot B;
   - stock in slot B (after a stock update): the recovery OS goes into slot A.

   Its kernel partition gets the printer's own stock kernel, copied from the
   running slot (skipped when it already matches).
5. **The other system waits for the first start**:
   - main in B: the recovery image is left in
     `/usr/data/ad5x/install/recovery.squashfs`;
   - recovery in A: the main OS update is left in `/usr/data/ad5x/update/`.
6. **The boot flag** is pointed at the written slot, read back, and the
   printer restarts (USB, or SSH with `--reboot`). First a normal `reboot`.
   From the stick, stock's init doesn't act on it (the stick runs inside
   stock's start-up scripts), so after 10 s the installer forces it:
   `reboot -f` (the same as stock's own updater uses), then the kernel's
   sysrq trigger if that returned. Over SSH the normal `reboot` works and
   runs stock's own shutdown, so the installer waits a minute before it
   forces anything (it doesn't cut that shutdown short). Each only after
   `sync` and with the flag read back. If the printer is still on after
   all of it (about 20 s from the stick, a minute and a bit over SSH), the
   screen and the log say to switch it off and on.

State: `/usr/data/ad5x/install/state` (`checked`, `backed-up`, `vendor`,
`slot-written`, `staged`, `flag-set`, `done`; `returned` after Return to
Flashforge firmware). The main OS writes `done` when it has started
completely (`S99ad5x-install-recovery`; with stock in slot A, after it has
also written the recovery OS). A new install accepts `done` and `returned`
without `--retry`; it refuses `flag-set` (see "If the new system doesn't
start"). Running the installer again
after a failure goes through the same steps; finished ones are checked and
not repeated (a matching stock copy, slot or kernel is left as is).

### First start

- **Main OS in slot B (stock was in A)**: the main OS starts with its
  try-once safety (`docs/boot-slots.md`): if it doesn't finish starting, the
  next power cycle returns to stock in slot A. Once it is fully up (SSH
  running, boot flag back on B), `S99ad5x-install-recovery` writes the recovery
  OS into slot A in the background: `ad5x-update --install-recovery
  --replace-stock` (stock saved again first, read-back check). Log:
  `/data/ad5x/install/install.log`. Up to three tries, one per start.
  From then on slot A holds the recovery OS and stock lives only in
  `/data/ad5x/stock`.
- **Recovery OS in slot A (stock was in B)**: recovery starts, finds the
  update in `/data/ad5x/update/`, installs it into slot B (checks, read-back),
  points the flag at B and restarts into the main OS. The recovery screen
  shows this as "Installing Kiln OS": step 1 unpacks and checks the update,
  step 2 writes it (with a percentage), step 3 restarts. **Don't switch the
  printer off** while it says so: a power cut in step 2 leaves slot B half
  written (the recovery OS then starts again and can install it again).
  When the main OS has started completely, the install state becomes `done`.

Either way the end state is the same: recovery in slot A, main OS in slot B,
stock saved in `/data/ad5x/stock`, vendor files in `/data/ad5x/vendor`, both
kernel partitions holding the printer's own stock kernel. The main OS uses
zMod's settings it finds on the data partition (plugins, `docs/zmod-compat.md`);
zMod's files stay where they are.

### If the new system doesn't start

With stock in slot A, a main OS that fails during start-up lands back on stock
at the next power cycle. If the install stick is still in, stock runs it
again; it sees that an earlier install already switched (state `flag-set`)
and stops with "Not installed, an earlier install didn't finish starting"
instead of installing in a loop. Take the stick out to use stock, look at
`/usr/data/ad5x/install/install.log` and the boot trace
(`docs/boot-slots.md`), and use `ad5x-install-retry` (stick: an empty file
next to `flashforge_init.sh`, as the screen says) or `--retry` (SSH) to try
again.

## Vendor files

The stock kernel needs Flashforge/Ingenic's out-of-tree drivers (display,
touch, backlight, Ethernet, I2C, ADC, PWM, GPIO, watchdog), and the board
needs stock's tools for its heartbeat and the display (`cmd_gpio`, `cmd_fb`,
`cmd_jpeg_display` with `libhardware2.so`, `libutils2.so`, `libjpeg.so.9`).
These files belong to Flashforge/Ingenic, so release images don't contain
them. Each printer uses its own copy:

| | |
|---|---|
| Where | `/data/ad5x/vendor/` (stock's `/usr/data/ad5x/vendor/`): `module_driver/` (stock's `/module_driver` as is), `bin/`, `lib/`, `MANIFEST` (source, date, kernel version magic), `SHA256SUMS` |
| Made by | the installer (from the running stock system), or at boot by `ad5x-vendor ensure` (`S06ad5x-modules`, main and recovery OS) |
| Used by | `S06ad5x-modules` (loads the drivers in stock's order), `/usr/bin/cmd_gpio`, `cmd_fb`, `cmd_jpeg_display` (our wrappers: they run stock's binaries from there with their own libraries and our C library), `S07ad5x-board` |
| Checked | at every start (`SHA256SUMS`); a missing or damaged copy is filled again |

At boot, a missing or damaged copy is filled from what is on the printer, in
this order:

1. the image itself, if it is a private build that bundles them;
2. a slot that holds the stock system (mounted read-only);
3. the saved stock system `/data/ad5x/stock/rootfs.squashfs` (read with
   `unsquashfs`, the stock kernel has no loop devices);
4. a slot that holds an older Kiln OS image that still bundled them
   (updates from private builds).

Stock's `usershare` partition (p6) holds only the Wi-Fi driver `8821cu.ko`,
which is loaded from there as before; it is not a source for the others.

If none of these exist, the system still starts, without display, touch,
backlight and Ethernet (Wi-Fi may still work), and says so on the console, in
the boot trace (`vendor: MISSING`) and in `ad5x-vendor status` (recovery:
`ad5x-status` key `vendor`). Fix: copy a stock root's files with
`ad5x-vendor populate SRC`, where SRC is a stock `rootfs.squashfs` or an
unpacked stock root.

```
ad5x-vendor status            # vendor=ok|missing|damaged, source=...
ad5x-vendor verify
ad5x-vendor populate [SRC]
```

## Kernel

Releases carry no Flashforge kernel. Kiln OS runs its own 6.6 from the
image (`/usr/lib/ad5x/kernel66`). With Flashforge's boot loader every start
begins on the printer's own 5.10 in the kernel partition, which
`S00ad5x-kernel` hands over to 6.6 and which stays as the fallback (the
drivers above are built for it). With Kiln's own boot loader both kernel
partitions hold Kiln's 6.6 and the recovery OS runs on it too
([own-boot-loader.md](own-boot-loader.md)). With Flashforge's boot loader:

- the installer copies the running slot's kernel into the other slot's kernel
  partition (and saves it in `/data/ad5x/stock/kernel.img`);
- updates (`.zip`, `.swu`) are rootfs-only: the recovery OS keeps the kernel in
  `kernel2` after checking it is a uImage; if `kernel2` holds none, it copies
  its own (`kernel`, p1), never one from the update;
- `ad5x-update --install-recovery` copies the main OS's kernel to slot A when
  they differ.

Private builds can still put the stock kernel in an update (`make_swu.sh -k`).

## Backups

- Always: stock root and kernel in `/data/ad5x/stock` (enough to put stock
  back, below).
- USB method, stick with room (about 1.3 GB): `ad5x-backup-install-<n>/` on the
  stick with the first MiB of the eMMC (GPT, boot loader) and partitions p1 to
  p6 (`boot.img`, `kernel.img` ... `usershare.img`, `SHA256SUMS`,
  `MANIFEST.txt`), in the format of the recovery OS's `ad5x-backup`, so
  `ad5x-restore` can write them back. `usershare` is copied while stock has it
  mounted. The data partition (p7, 5.8 GB, mounted) is not copied. Copy the
  folder to a computer.
- Recommended in addition: the full eMMC image of `docs/ad5x/emmc-backup.md`, or
  `ad5x-backup --all` from the recovery OS once it is installed.

## Going back to stock

**Return to Flashforge firmware** puts Flashforge's own firmware back. It
runs in the recovery OS and needs only the touch screen, and at most a USB
stick and a power cycle. It works on printers with Flashforge's boot loader
and on printers with Kiln's own boot loader.

### 1. Start it

Any of these:

- On the touch screen: **Settings > System > Return to Flashforge
  firmware** (turn on **Settings > Advanced settings** first), then
  **Restart**. The printer restarts into the recovery OS.
- On the recovery screen: the **Restore stock** tile.
- With a USB stick: an empty file named `kiln-return-to-stock` in the
  stick's top folder opens the page whenever the recovery OS starts, for
  example when the main OS no longer starts and the printer comes up in the
  recovery OS.
- Over SSH in the main OS: `ad5x-restore-stock --dry-run` (checks only),
  then `ad5x-restore-stock`, which asks and restarts into the recovery OS.

In each case the recovery screen opens the Return to Flashforge firmware
page by itself. **Nothing is changed until you tap Return to Flashforge
there** (twice, to be sure). Not while a print runs.

If you switched the IFS to Kiln's Klipper firmware (**Settings > Devices >
IFS firmware**), switch it back to **Stock** first: Kiln's own flasher
puts Flashforge's IFS firmware back more safely than stock's update, so the
touch screen and `ad5x-restore-stock` refuse until then (issue #124).

### 2. The files it needs

The page shows where it found Flashforge's files. It looks, in this order:

1. the copy of stock saved on the printer when Kiln OS was installed
   (`/data/ad5x/stock`);
2. a second copy on the usershare partition (Kiln OS makes it by itself);
3. on a USB stick: a copy made with **Save files to USB** on this page,
   the backup folder the install stick made (`ad5x-backup-install-N`), or
   **Flashforge's own update file** (`AD5X-....tgz`), downloaded from
   Flashforge's website and copied to the stick's top folder.

If it finds nothing, put Flashforge's update file on a stick and tap
**Check**. Any version works; stock can update itself afterwards. Tip: tap
**Save files to USB** now, while the printer's own copy is there, and keep
that stick.

### 3. Return

Tap **Return to Flashforge** and confirm. It takes a few minutes. **Don't
switch the printer off until the screen says it is done.** If the power
goes off anyway, the printer starts the recovery OS again, the page opens,
and **Continue** finishes the job from where it stopped.

When it is done, tap **Shut down**, then switch the printer off and on.
Flashforge's firmware starts and writes its own firmware back into the
mainboard and the toolhead board (that needs a real power cycle, not a
restart). The IFS keeps the Flashforge firmware it already runs: Kiln OS
switches off that part of stock's board update, as writing the IFS again
only risks it (issue #124). If the IFS still runs Kiln's Klipper firmware,
stock's update writes its own IFS firmware back too. If
Flashforge's update file is still on the stick, stock installs it fully at
that start; take the stick out afterwards.

### What it changes

- The main slot (B) gets Flashforge's system; Kiln OS there is gone. Your
  settings, prints and logs on the data partition stay, unless you tick
  **Also remove Kiln OS's settings and files** (below).
- **Also remove Kiln OS's settings and files** (off by default): once
  Flashforge's firmware is back, Kiln's data in `/data/ad5x` is deleted for
  good: printer settings (Z offset, mesh, `variables.cfg`), Moonraker's
  database, the screen's settings, network settings, plugins, SSH keys,
  logs, the update cache. Kiln's copy of Flashforge's own files
  (`/data/ad5x/stock`, `vendor`), the return's log and the print files
  stay. **...and the uploaded print files too** (usable only with the
  first box) deletes the print files as well. If the return doesn't finish,
  nothing is deleted. Stock's own files and the usershare partition are
  never touched, except stock's board update: switched on, without its IFS
  part unless the IFS runs Kiln's Klipper firmware (`IFSCommand` in
  stock's control folder renamed to `IFSCommand.kiln-skip`; stock's own IFS
  update on its Machine Info page and a stock update from a USB stick still
  work). Details: `docs/recovery-os.md`, "Kiln's data".
- The recovery OS stays in slot A as a safety net. Stock doesn't use it;
  stock's next firmware update writes over it.
- With Kiln's own boot loader on the printer: its second stage (U-Boot) is
  removed, and Flashforge's own boot loader goes back whenever the
  printer's own first MiB from before Kiln's boot loader is found (saved
  as `/data/ad5x/stock/boot.img`; if that one is missing, the page also
  looks in the usershare copy and on a USB stick, both in
  `kiln-stock-backup`). The page then shows **Also put back Flashforge's
  own boot loader**, ticked. Untick it to keep Kiln's small first stage
  (SPL): it starts Flashforge's firmware the way Flashforge's own boot
  loader does.
- If no `boot.img` of this printer is found, there is no box: the page says
  that Flashforge's own boot loader can't be put back because the printer's
  saved copy wasn't found. Kiln's small first stage then stays, and
  Flashforge's firmware works all the same. A return that was stopped
  (Continue) goes on with the choice it started with.
- If you keep Kiln's boot loader, `boot.img` is also copied to the usershare
  partition (`kiln-stock-backup`). So the way back to Flashforge's own boot
  loader stays even if the data partition is wiped later. If that copy
  fails, the return still finishes (`boot.img` stays in
  `/data/ad5x/stock`), and a later run of the return tries the copy again.
- zMod leftovers: if the printer had zMod before, stock's own
  `printer.cfg` (`/usr/data/config/printer.cfg`) may still have zMod's
  `[include ./mod/...]` and `[include ./mod_data/...]` lines. Once zMod's
  folder is gone, stock's Klipper stops at start with them (0 °C for nozzle
  and bed, the IFS can't be used). The page lists such lines, and the
  return turns them into comments (`#kiln-off ...`). Only lines whose file
  is missing, or zMod's lines when zMod is gone, are changed. The old file
  stays next to it as `printer.cfg.before-kiln-return`; your settings and
  the `SAVE_CONFIG` block are kept as they are. Settings you kept in zMod's
  `mod_data/user.cfg` no longer apply; copy what you need into
  `printer.cfg`. If `printer.cfg` can't be changed, the return still
  finishes and leaves the file as it was; the screen says "Flashforge's
  printer.cfg couldn't be changed", and the log lists the lines. If stock's
  Klipper then doesn't start, remove those `[include]` lines yourself (or
  put a `#` in front of them).
- Over SSH in the recovery OS the same tool is `ad5x-return-stock --check`
  and `ad5x-return-stock --yes` (`--status` shows how far it got; details
  in `docs/recovery-os.md`). It puts Flashforge's boot loader back the same
  way; `--keep-kiln-spl` keeps Kiln's SPL, and `--flashforge-spl` refuses
  to go on without a matching `boot.img`.

### Installing Kiln OS again

Your Kiln settings on the data partition (`/data/ad5x`: tuning, Z
offset, slot materials, plugins) are kept through the return and used
again, unless you ticked **Also remove Kiln OS's settings and files**:
then the new install is a first install, with the setup wizard. Only Kiln's record of which IFS slot is in the toolhead is dropped
(by the return, and again by the installer): stock has loaded and
unloaded since, so Kiln starts knowing no slot and the setup wizard's
Filament step finds it.

Your touch screen settings are kept too, and they say the setup wizard is
done, so the reinstalled printer would go straight to the home screen.
Instead, when the installer finds them it leaves a note
(`/data/ad5x/helixscreen/offer-setup-wizard`), and at the first start the
touch screen asks **Run the setup wizard?** (Flashforge's firmware may have
changed the filament, the Z offset or the boards in between). **Run** starts
the same wizard as Settings > Printer > Run Setup Wizard; **Skip** goes to
the home screen and doesn't ask again. Your settings stay either way.
Updates (Fluidd, `.swu`, recovery) never ask; a printer with no Kiln
settings from before gets the wizard as a first run
([setup-wizard.md](setup-wizard.md), "After a reinstall").

The Kiln OS install stick works again as on any stock printer; no
`ad5x-install-retry` file is needed after Return to Flashforge firmware,
nor after any install that finished (state `done`: Kiln OS started
completely). The installer refuses only when an earlier install switched
to Kiln OS and Kiln OS never finished starting (state `flag-set`): then it
needs `ad5x-install-retry`, and its screen says so. A printer installed with an older release
still has `flag-set`; its main OS changes it to `done` at its first start
on a release with this check.

### Older releases

Before v1.0.0-rc3 the recovery screen's Restore stock wrote only the stock copy in
`/data/ad5x/stock` back into slot B (`ad5x-restore-stock --reboot` over SSH
in the recovery OS), and refused on printers with Kiln's own boot loader.
Before v0.0.45 the main OS had no `ad5x-restore-stock` ("not found", issue
#35): boot the recovery OS by hand with `echo ota:kernel >
/dev/mmcblk0p5; sync; reboot`. If the recovery OS was never written to slot
A (`S99ad5x-install-recovery` gave up), slot A still holds stock, and that
reboot starts stock directly.

A Flashforge firmware update (`AD5X-*.tgz`) does nothing while Kiln OS
runs: only stock's own start-up reads the stick. While stock runs from
slot A with Kiln OS in slot B (before an install finished), stock's updater
would write slot B and overwrite Kiln OS. A whole-eMMC backup
(`docs/ad5x/emmc-backup.md`) restores everything, including the boot loader
area.

## Updating a printer that already runs Kiln OS

Use updates, not the installer (`docs/recovery-os.md`): `ad5x-update FILE.zip`
on the main OS, a `.zip`/`.swu` on a stick in the recovery OS, or the recovery
web page.

The first vendor-free update on a printer installed with an earlier build
(whose images still bundled the vendor files): nothing to do by hand. The new
main OS fills `/data/ad5x/vendor` at its first start from
`/data/ad5x/stock/rootfs.squashfs` (saved when the recovery OS was installed),
or from the older recovery image in slot A, before it loads the drivers. To
have it ready before the update, run the new `ad5x-vendor` once on the old
system, which copies its own bundled files:

```
ssh root@<printer> 'sh -s populate' < buildroot/package/flashforge-x2600/bin/ad5x-vendor
ssh root@<printer> 'sh -s status' < buildroot/package/flashforge-x2600/bin/ad5x-vendor
```

The kernel partitions stay as they are.

## SSH login and the root password

Log in with `ssh root@<printer>`. The password is stock's root password
until you set your own. After zMod's root package that is `root`; on a
printer installed straight from Flashforge's firmware it is Flashforge's,
which isn't public, so set one with the touch screen first (below). If
the printer has no password at all (none set, none from stock), SSH and
the serial console take `root` / `root`, also when the system fails early in
its start; run `passwd` to choose your own.

**Change it** over SSH:

```
passwd
```

It asks twice. The new password stays after restarts and updates, in the
main OS and the recovery OS (Kiln saves its hash in
`/data/ad5x/ssh/root-password`, never the password itself). `ad5x-passwd`
is the same command; `ad5x-passwd --stock` goes back to stock's password,
`ad5x-passwd --status` says which one applies.

**Forgot it, or never had one** (installed straight from stock):

1. On the printer's touch screen turn on Settings > Advanced settings
   (at the bottom of Settings), then open Settings > System.
2. Hold **Reset root password** for 5 seconds.
3. Log in with `ssh root@<printer>`, password `root`.
4. Run `passwd` and choose your own.

The reset works only from the printer's own screen: not from the screen
view in the browser, not from Fluidd or Moonraker, and not while a print
runs. Anyone who can touch the printer can use it.

**Turn the button off** (over SSH): `ad5x-passwd --lock-reset`;
`ad5x-passwd --unlock-reset` turns it on again. It is on by default. The
lock stops the button only: a **factory reset** (Settings > System >
Factory reset) still sets the password to `root` and removes the lock, so
there is always a way back in. A factory reset also puts all the touch
screen's settings back to their defaults (the setup wizard runs again).

SSH keys go in `/data/ad5x/ssh/authorized_keys`, used by both OSes.

## For developers

```
tools/make_install_stick.sh -o DIR [--zip FILE] [-r recovery.squashfs] [-m main.zip]
tools/check_vendor_free.sh FILE-or-DIR...     # 0 = no Flashforge/Ingenic files
tools/test_install.sh                          # vendor files + installer under qemu, with and without zMod
```

`make_install_stick.sh` refuses images that contain vendor files unless
`--private` (your own stick, never to be shared). Sources: installer
`tools/install/ad5x-install.sh` (with `tools/install/install-lib.sh`, the helpers it
shares with the Creator 5's installer), stick entry `tools/install/flashforge_init.sh`,
screens `tools/make_install_screens.py`, vendor helper
`buildroot/package/flashforge-x2600/bin/ad5x-vendor`.

## To check on the hardware

Done 2026-10-19 (SSH, stock in slot B, zMod present): writing the free
slot from stock, the first start of that layout, the main OS writing slot
A in the background (`S99ad5x-install-recovery`), `ad5x-vendor ensure` at
the first start.

Not done yet:

- The USB hook with our `flashforge_init.sh` on stock and on zMod, the screens
  (`cmd_jpeg_display` while stock's logo is up). Done on stock on
  2026-11-18: all six steps and the screens worked, but the plain `reboot`
  never came (stock's init waits for its start scripts, which include the
  stick). Not yet checked: the forced restart (`reboot -f`, then sysrq) and
  the "Switch off and on" screen.
- The recovery screen's Installing Kiln OS page during the first start
  after the stick (stock in slot B), and the install state `done` after the
  main OS's first complete start.
- Any install on a printer that never had zMod (qemu only:
  `tools/test_install.sh`, part C).
- A second mount of the running root (`mount -t squashfs -o ro /dev/mmcblk0p2`)
  on stock; the installer falls back to `/` if it fails.
- The other layout (stock running from slot A).
- `ad5x-vendor ensure` at the first start (`unsquashfs` of the saved stock
  root before any driver is loaded: a few seconds longer start-up, once).
- The eMMC copy to a FAT stick (time, 1 GB `usershare.img`).
- Return to Flashforge firmware: it ran on the developer's printer on
  2026-11-18 (Kiln OS's data removed, then the USB-stick install above).
  Laptop only so far (`tools/test_return_stock.sh`): the other sources,
  the decryption time of a Flashforge `.tgz` on the printer, stock 5.10
  and its programs started by Kiln's SPL, stock's own board update at the
  first start, and stock's next update writing slot A.
