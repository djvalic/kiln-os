# Installing Kiln OS on an Elegoo Neptune 4 Max (experimental)

This is the way from Elegoo's own firmware to Kiln OS, and what to do when
something doesn't start. The way back is in
[return-to-stock.md](return-to-stock.md): read it before you begin, because
it depends on a backup you make in step 3.

> **Who this is for.** Only the **Elegoo Neptune 4 Max** whose print head
> hangs on a **flat ribbon cable**, with the mainboard **ZNP-K1 V2.0**.
>
> **Who this is not for.** The Neptune 4, 4 Pro and 4 Plus. A Neptune 4
> Max (or Plus) whose print head has a round **USB-C cable** (toolhead
> boards V2.2 and V2.3). Any Flashforge printer. The printer can't check
> this for you: the image starts on other Neptune 4 boards too, with the
> wrong pins and the wrong bed size.
>
> **Experimental.** Kiln OS runs on one Neptune 4 Max, its developer's,
> which has a BTT Eddy probe and was not installed this way. Nobody has
> done this install on a stock printer yet. Don't do it on a printer you
> rely on, and not without the backup of step 3.

## Who this is for

How to tell which printer you have:

- **The cable to the print head.** A wide flat ribbon: right. A round
  cable with a USB-C plug: wrong printer for this image.
- **The mainboard.** Its name and version are printed on the board:
  `ZNP-K1 V2.0`. You see it when the bottom cover is off (step 3).
- **The bed.** The Max's is 420 x 420 mm. The Plus has the same
  mainboard and a smaller bed (320 x 320 mm): the image starts on it, but
  its settings are the Max's, so the head would run into the frame.

What Kiln OS can't do on this printer today:

- **No Wi-Fi.** The image has no driver for the board's Wi-Fi chip. You
  need a **network cable** to your router.
- **The stock probe is not tested.** The printer Kiln runs on has another
  probe. The settings for Elegoo's probe are in the image and the setup
  wizard leads through them, but no print was made with them.
- **No way back without your backup** other than Elegoo's own image
  ([return-to-stock.md](return-to-stock.md)).

## What was tested

Each step below ends with one of these lines. They are meant literally.

| Line | Means |
|---|---|
| tested on a computer | run without a printer: a module-sized disk file, or the whole image started in an emulator (QEMU) |
| tested on one printer | done on the developer's Neptune 4 Max (which came from another system, not from Elegoo's firmware) |
| not tested yet | written from the board's documents and from OpenNept4une's guides; nobody at Kiln has done it |

Nothing here was tested on a printer with Elegoo's firmware.

## What you need

- **A USB adapter for the eMMC module.** The module is the printer's
  storage: a small board plugged onto the mainboard. Elegoo ships no
  adapter. The one named in Elegoo's and OpenNept4une's guides is the
  Makerbase "MKS EMMC-ADAPTER V2" (a USB stick with a socket for the
  module). Any adapter for this kind of module works.
- **A microSD card**, FAT32, for the mainboard's firmware (step 5). A card
  of 32 GB or less comes formatted that way.
- **A network cable** from the printer to your router.
- **A computer** with a USB port and about 10 GB free for the backup.
  Linux or macOS for the tool `kiln-emmc`; on Windows see "On Windows"
  in steps 3 and 4.
- Hex keys, and 20 minutes without hurry.
- From the Kiln OS release (its page lists the files):
  - `kiln-os-VERSION-elegoo-neptune4max-install.img.xz`, the image for the module;
  - `kiln-os-VERSION-elegoo-neptune4max-install-kit.zip`, with the mainboard
    firmware (`mcu-firmware/`) and the tool `kiln-emmc`;
  - `SHA256SUMS`, to check both downloads:
    `sha256sum -c --ignore-missing SHA256SUMS` (macOS:
    `shasum -a 256 -c SHA256SUMS`; the lines for files you didn't
    download say "FAILED open", which is fine).

  A release only has these files when it says so in its notes. A release
  without them carries only the update for printers already on Kiln OS.

## 1. Check the printer

Look at the cable to the print head and at the bed size ("Who this is
for"). If it is not the ribbon-cable Max: stop here.

Status: the check is by eye. Kiln OS can't do it for you.

## 2. Save your settings

Open the printer's web page (Fluidd, at the printer's address) and
download `printer.cfg` and any other file you changed, from the
configuration files. Note your Z offset. Kiln OS starts with its own
settings; yours are for comparing later, and they are part of the backup
too.

Status: not tested yet (Elegoo's web page is not ours).

## 3. Back up the eMMC module

This backup is the way back to exactly the printer you have now. Without
it, the only way back is Elegoo's public image, which may not match your
printer's version.

1. Switch the printer off and pull the power cable.
2. Lay the printer so that you reach the underside. Take off the cover
   over the mainboard (the silver screws).
3. The eMMC module is the small board held by two screws. Undo them and
   lift the module **straight up**. Touch the metal frame first, and hold
   the module by its edges.
4. While it is open: read the mainboard's name. It must say `ZNP-K1 V2.0`.
5. Put the module in the USB adapter (if the computer doesn't see it,
   turn it round: it fits both ways, only one works) and the adapter into
   the computer. If a window offers to format a disk: **cancel**.

Then, in a terminal in the unpacked install kit:

```
sudo sh kiln-emmc list
```

It lists the computer's disks. The module is the one marked `usable`
with about 7.8 GB (7.28 GiB), or about 32 GB if yours was upgraded. Your
computer's own disks are marked `refused`. Use the module's name where
the lines below say `/dev/sdX` (macOS: `/dev/diskN`).

If the list says the module is mounted, unmount it first, as the line
says (`umount ...`; macOS: `diskutil unmountDisk /dev/diskN`).

```
sudo sh kiln-emmc backup /dev/sdX neptune-stock.img.zst
```

It reads the whole module **twice** and compares. Only when both reads are
the same does it say `backup complete`, and writes
`neptune-stock.img.zst.sha256` beside the file. If it says `the two reads
differ`, the module or the adapter doesn't read reliably: reseat the
module and try again; don't go on without a complete backup.

Keep both files somewhere safe, and a second copy somewhere else.

`kiln-emmc` refuses, before it reads or writes anything: a partition in
place of a whole disk, a disk with anything mounted, the disk the
computer runs from, and any disk larger than 64 GB.

Status: tested on a computer (disk files of 7.28 GiB and 29.72 GiB as the
module: backup read twice, write, read back, restore byte for byte; every
refusal). Not tested yet: a real module in a real adapter, and macOS (the
macOS part of `kiln-emmc` was never run).

**On Windows.** `kiln-emmc` doesn't run there. The safest way is to start
the computer from a Linux live USB stick (Ubuntu's, for one) and use
`kiln-emmc` as above. Otherwise: read the whole module into a file with a
disk imaging program that can **read a whole disk** (not one partition),
do it a second time into another file, and compare the two with
`Get-FileHash FILE` in PowerShell: the two lines must be the same. Status:
not tested yet.

## 4. Write Kiln OS to the module

Everything on the module is replaced. Do step 3 first.

```
sudo sh kiln-emmc write /dev/sdX kiln-os-VERSION-elegoo-neptune4max-install.img.xz
```

It shows the disk and asks; type `yes`. It writes the image, reads it back
from the module and compares. Go on only after `verified: the module
holds the image`. If it says the module does NOT hold the image, reseat
the module and write again.

**On Windows**, or if you prefer a program with a window: balenaEtcher,
Raspberry Pi Imager ("Use custom") and Rufus all take the `.img.xz` file
as it is (their own documents say so). Pick the file, pick the
module, write, and let the program verify. Check twice that the target is
the module (about 7.8 GB), not another disk.

**Optional, for SSH.** Kiln OS has no password login. To log in over SSH
later, pull the adapter out and put it in again: a small disk named
`NEPTUNE` appears. Put your SSH public key into a file named
`authorized_keys` in its folder `neptune` (one key per line). The file
`README.txt` there lists the other settings.

Then eject the adapter in the computer ("safely remove") before you pull
it.

Status: tested on a computer (the release's image written to disk files
of both module sizes and read back; the image started in QEMU from a disk
larger than itself: it starts, grows its data partition to the end of the
disk, and SSH works with a key put on `NEPTUNE` this way). Not tested yet:
this image written to a real module and started on a printer (the
developer's printer got its Kiln system as an update, not as this image),
and the three window programs with this file.

## 5. The mainboard firmware (microSD card)

The mainboard has a second, small processor (the "MCU") that moves the
motors. It has its own firmware, and Elegoo's is its own, older Klipper
build. Kiln OS is built and tested with its own firmware on it, and later
firmware updates without a card only work once Kiln's is there. Do this
once.

1. Copy `elegoo_k1.bin` **and** `X_4.bin` to the microSD card, next to
   each other, not inside a folder. They are in the install kit's folder
   `mcu-firmware`, and also on the module's `NEPTUNE` disk in the folder
   `mcu-firmware` (the same files: one firmware under the two names the
   mainboard looks for).
2. Put the eMMC module back: its two screws, then the bottom cover (the
   printer must not run without it, it guides the cooling air). Plug in
   the network cable.
3. Unplug anything from the printer's front USB port (a camera there is
   a known cause for this step failing).
4. The card goes into the **mainboard's own microSD slot**, on the front
   panel beside the USB-C socket. On the Max this slot is behind the
   front cover: OpenNept4une's wiki page "Hidden microSD Slot Access"
   shows how to reach it.
5. Switch the printer on and wait **two minutes**. The mainboard takes
   the file by itself; nothing on the screen says so.
6. Switch off, take the card out, switch on.

How to tell it worked: on the card, one of the two files is now named
`.CUR`. That alone is not proof. The proof is in step 6: the web page
shows no note about the mainboard, and under **System** the `mcu` line's
version ends in `-kiln`.

Status: not tested yet (the card names and steps are OpenNept4une's and
the board maker's; the developer's printer got its mainboard firmware
another way). The firmware itself is the same Klipper build the system
image carries; that it is the same file under both names is checked at
every build.

## 6. First start

With the module in, the cable plugged and the printer on, wait about two
minutes. Find the printer's address in your router's list of devices (its
name is `neptune4max`), and open `http://<printer-ip>/` in a browser. Fluidd
opens.

The first start takes a little longer: the system makes its data
partition as large as the module.

Status: tested on a computer (QEMU: first start, data partition grown,
web server and Klipper's host started). The web page on port 80 with
Klipper ready: tested on one printer. The touch screen under Kiln OS: not
confirmed on a printer yet; use the web page.

## 7. The setup wizard

In Fluidd's console, type `SETUP_WIZARD` and follow it: it leads through
the probe, the heater tuning (PID), the bed mesh and the Z offset, and
saves each result. Compare with the `printer.cfg` you saved in step 2 if a
value looks far off. Details:
[setup-and-print.md](setup-and-print.md).

Stay at the printer for the first homing and be ready to switch it off.

Status: tested on a computer (the wizard's steps against a simulated
printer). On one printer: homing and the bed mesh with a BTT Eddy probe.
Not tested yet: the wizard's steps on a printer, Elegoo's stock probe, and
a print.

## What the printer tells you

Kiln OS can't see which Neptune it runs on. It reports the two things it
can see, on the web page (the bell at the top of Fluidd) and on the serial
console:

| Note | Means | Do |
|---|---|---|
| **The mainboard doesn't answer** | Klipper can't reach the MCU. After a fresh install: step 5 is missing or didn't take | Step 5 again: both files, FAT32 card, nothing in the front USB port, two minutes |
| **The mainboard still runs Elegoo's firmware** | The MCU answers with Elegoo's old firmware. Klipper may even look ready | Step 5. Don't print before |
| **This Kiln OS image is not for this printer** | A USB toolhead board answered: a Plus or Max with the USB-C cable | Don't heat or move anything. [return-to-stock.md](return-to-stock.md) |

No note does not mean the printer is the right one: a Neptune 4, 4 Pro or
4 Plus with a ribbon cable looks the same to the system, and a USB-C
toolhead board usually stays unpowered under this image and is then not
seen either.

Status: tested on a computer (which note comes from which start, with
simulated answers from Klipper; in QEMU, the way from a note to Fluidd's
bell and its removal). Not tested yet: on a printer, a mainboard that
really doesn't answer, and Elegoo's firmware on a real mainboard (whether
Klipper connects to it at all was only tried against its description
file).

## Updates

Kiln OS updates for this printer are off until you turn them on. As root
over SSH (needs the key from step 4):

```
touch /data/ad5x/os-updates.enable
/etc/init.d/S62moonraker restart
```

Then Fluidd's **Software Updates** has a `Kiln OS` entry. An update writes
the half of the storage that isn't running and starts it once; if Klipper
and the web server don't come up in three minutes, the printer goes back
to the system it had. Your settings stay. Details: [updates.md](updates.md).

An update does not rewrite the mainboard's firmware. When a release's
notes say the firmware changed: `neptune-flash-mcu mainboard` over SSH
writes it without a card (this works once Kiln's firmware is on the
board), or step 5 again.

Status: tested on a computer (QEMU: an update, a failed one going back).
One printer was updated by hand with the same tool. Not tested yet: the
update button on a printer.

## Recovery: when it doesn't start

- **The web page opens with a note or an error**: see "What the printer
  tells you". The web page and SSH work without the mainboard.
- **No web page after five minutes.** Check the cable and the router's
  list. The system starts a small rescue system by itself after three
  starts in a row that didn't finish; it is on the network as
  `neptune-recovery` (`neptune-recovery.local`) and takes SSH logins with the key from step 4. From a
  computer, the tool `neptune-flash`
  (`buildroot/board/neptune4max/tools/neptune-flash` in the repository)
  can then back up and rewrite the module over the network.
- **Nothing at all, or you want out**: the module comes out the same way
  as in step 3. Write the image again (step 4), or put your backup back
  ([return-to-stock.md](return-to-stock.md)). Nothing Kiln OS does can
  lock the module: with the adapter you can always rewrite it.

Status: tested on a computer (QEMU: the rescue system after three
unfinished starts, its SSH, backup and rewrite). Not tested yet: on a
printer.

## Where to ask

Questions: the Kiln OS Discord. Bugs: an issue on GitHub
(`kilnos-labs/kiln-os`), with what the web page shows and, if you can, the
files from Fluidd's **Logs**. Say that it is a Neptune 4 Max.
