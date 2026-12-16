# Neptune 4 Max: going back to Elegoo's firmware

Kiln OS has no button for this on the Neptune. Going back is done the same
way as the install ([install.md](install.md)): the eMMC module comes out
and is rewritten in the USB adapter, and the mainboard's firmware is put
back from a microSD card.

> **Who this is for.** The same printer as install.md: the Neptune 4 Max
> with the ribbon-cable print head, mainboard ZNP-K1 V2.0, on which Kiln OS
> was installed with install.md.
>
> **Not tested.** Nobody has gone back from Kiln OS to Elegoo's firmware
> on a printer yet. The steps on the computer were tested with disk files
> the size of a module; the rest is written from OpenNept4une's guide for
> the same step.

## What Kiln OS changed on the printer

Two things, and both go back:

| Changed | By | Back with |
|---|---|---|
| Everything on the eMMC module (the system, your settings, your files) | step 4 of the install | your backup (below), or Elegoo's image |
| The mainboard's firmware (the "MCU") | step 5 of the install | Elegoo's firmware from a microSD card (below) |

Not changed: the touch screen's own firmware, the probe, anything else.

## Before you start

Save what you want to keep from Kiln OS: in Fluidd, download your
configuration files and any G-code files. Going back erases the module.

## 1. Put your backup back on the module

You need the two files from step 3 of the install: `neptune-stock.img.zst`
and `neptune-stock.img.zst.sha256`.

1. Printer off, power cable out. Take the eMMC module out and put it in
   the USB adapter, as in step 3 of the install.
2. In a terminal, in the install kit's folder:

   ```
   sudo sh kiln-emmc list
   sudo sh kiln-emmc restore /dev/sdX neptune-stock.img.zst
   ```

   It checks the backup file against its `.sha256` first, then that the
   module is as large as the one the backup came from, asks, writes, reads
   the module back and compares. Go on only after `verified`.

   If it says the backup is of a module of another size: this is not the
   module the backup was made from. For a module you replaced with a
   larger one, add `--any-size`.
3. Eject the adapter in the computer, then put the module back in the
   printer (two screws, the bottom cover).

**On Windows**, or with a backup made by another program: unpack the
backup to a plain `.img` file if your program needs that, and write it to
the module with the same program you used for the install, with its verify
step on.

Status: tested on a computer (disk files of 7.28 GiB and 29.72 GiB as the
module: after an install and a restore the module is byte for byte what it
was; a damaged backup, a backup without its `.sha256` and a module of
another size are refused). Not tested yet: a real module, and macOS.

## 2. Put Elegoo's firmware back on the mainboard

Elegoo's system is not expected to work with Kiln's firmware on the
mainboard: its Klipper is years older than the firmware Kiln put there
(not tried). So the mainboard needs Elegoo's firmware again.

Kiln OS can't give you this file: it is Elegoo's, and Kiln OS ships no
Elegoo files. Your backup doesn't hold it either (it is not on the
module). The OpenNept4une project documents the file for exactly this
step, `ElegooSD-restore.bin`, in its wiki page "Reverting back to Original
Elegoo Firmware & Software" and in the `mcu-firmware` folder of its
repository.

1. Copy that file **twice** to a FAT32 microSD card, once named
   `elegoo_k1.bin` and once named `X_4.bin`.
2. Printer off, nothing in the front USB port. Put the card into the
   mainboard's own microSD slot (step 5 of the install says where).
3. Switch on, wait **two minutes**, switch off, take the card out, switch
   on.

Elegoo's screen and web page should come up as before.

Status: not tested yet. That file is an older Elegoo build than the
Neptune 4 Max itself, and we don't know whether it is what your printer
had when you bought it; it is the file OpenNept4une's users go back with.

## Without a backup

If the backup is lost or damaged, the module can be written with Elegoo's
own image for the Neptune 4 Plus and Max, which Elegoo publishes with its
guide "How to Install the Firmware Image with the EMMC Model" (Elegoo's
wiki, Neptune 4). Write it to the module with balenaEtcher as that guide
says, then do step 2 above. You get Elegoo's system as that image has it,
not your printer's own settings: set the Z offset and level the bed again.

Status: not tested yet. Kiln OS doesn't ship, link or check that image.

## If it doesn't start afterwards

- The module can always be written again in the adapter: nothing on it can
  lock it.
- Elegoo's screen shows an error about the mainboard, or stays on its
  start picture: step 2 didn't take. Do it again: both file names, a
  FAT32 card, nothing in the front USB port, two minutes.
- You can go to Kiln OS again at any time with install.md.
