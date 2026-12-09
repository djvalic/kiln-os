# Stock files

Kiln OS reads, restores or depends on some of Flashforge's own files: the small boards' stock
firmware for the way back, the stock kernel it is started from, the unit's calibration, the
vendor drivers the 5.10 kernel needs. None of them is in this repository, and none ever will be.
What is in the repository is a list of them per printer, and a tool that copies them from a
printer or a backup into a local folder that git ignores. The idea is LineageOS's
`proprietary-files.txt` and `extract-files.sh`.

| Printer | Manifest |
|---|---|
| AD5X | [`buildroot/board/ad5x/stock-files.txt`](../buildroot/board/ad5x/stock-files.txt) |
| Creator 5 / 5 Pro | [`buildroot/board/creator5/stock-files.txt`](../buildroot/board/creator5/stock-files.txt) |

Every printer has one ([printers.md](printers.md), "The per-printer folders");
`tools/check_printers.py` checks that it is there and in its format.

## The manifest

One file per line: where it is on the printer, its size, its sha256, where a Flashforge update
package carries it, which Kiln tools use it, and what it is. The format is in each file's
header. In short:

| Field | Values |
|---|---|
| Location | `usershare:/PATH`, `userdata:/PATH`, `rootfs:/PATH` (a `*` folder takes the highest version, as stock does for `PROGRAM/control/*`); `part:NAME:uimage`, `part:NAME:squashfs`, `part:NAME:BYTES` (a partition's raw start); `disk:OFFSET:BYTES` |
| Size, sha256 | known values; several hashes comma-separated when each is a known stock version; `-` not known yet; `varies` for what is the unit's own (calibration, settings, Wi-Fi, password hash), never hashed |
| Package | `PART:MEMBER` in an update package (`control-*.tar*:eBoard.hex`), or `-` |
| Used by | the Kiln tools that read or restore it; `stock-update` for stock's own board update |

Hashes are only of files that are the same on every unit with that stock version: board
firmware, flash tools, kernels, roots. The Creator 5's come from the unit backed up on
2026-12-08 (software 1.9.7, control 1.2.9); the AD5X's are mostly still to be filled in (its
docs record md5 prefixes only, cited in the manifest).

## Copying them

```
tools/extract-stock-files.sh PRINTER SOURCE        # into stock/PRINTER/ (git-ignored)
tools/extract-stock-files.sh -o DIR PRINTER SOURCE
```

| SOURCE | What |
|---|---|
| `ssh:root@HOST` | a printer running stock (zMod's root login); only reading commands run there (`test`, `cat`, `grep`, `sed`, `dd if=`) |
| a folder | a backup: partition images `NAME.img` (as `ad5x-backup` saves them, also split `.img.000`...), or partition trees `usershare/`, `userdata/`, `rootfs/`, with `boot.img`; or a folder holding one whole-eMMC image |
| `FILE.img`, `FILE.img.gz` | a whole-eMMC image (GPT): the Creator 5's backup, a USB cloner read |
| `FILE.tgz` | a Flashforge update package; an encrypted one with `--passfile FILE` (Flashforge's update password, which this repository keeps only in the recovery OS's `ad5x-ff-decrypt`) |

The source is only read: files inside images are read with `debugfs -c` and `unsquashfs -cat`,
partitions with `dd if=`. Everything is written into the target folder (a gzip'ed image is
unpacked into its `.work/` and removed at the end); a folder that the tool didn't make is
refused, an earlier run's is replaced only with `--force`.

The copies keep their place in the source (`usershare/PROGRAM/control/1.2.9/eBoard.hex`,
`part/kernel.img`, `package/control-1.2.9/eBoard.hex`). Each entry is reported as `ok` (its hash
matched), `copied` (nothing to check: no hash yet, or the unit's own), `MISMATCH` (kept for a
look), `MISSING` or `skipped` (an update package carries no partitions and no per-unit files).
`EXTRACTED.txt` keeps the report, `SHA256SUMS` the copies' hashes. Exit 0 when nothing is
missing or mismatched, 1 when something is, 2 for a usage or source error.

Typical uses: the Creator 5's stock board images for `kiln-boards-flash stock
stock/creator5/usershare/PROGRAM/control/1.2.9` ([creator5/board-firmware.md](creator5/board-firmware.md));
the AD5X's for the way back by hand ([ad5x/mcu-flashing.md](ad5x/mcu-flashing.md), section 4);
a check that a backup holds what a return to stock needs; port work on a new printer.

**Keep the folder to yourself.** Flashforge's files may not be shared: not in a commit, an
issue, a release or a chat. `stock/` is in `.gitignore`.

## Adding a file or a hash

- A new file Kiln reads or restores gets a line in its printer's manifest, in the same
  change as the code that uses it.
- A hash goes in only when the file is the same on every unit with that stock version, from a
  copy checked against something stock itself checks (its `md5sum.list`, the uImage CRCs), and
  the commit says where it came from (which unit and stock version). A newer stock version's
  hash is added to the list; the old one stays while units run it.
- `python3 tools/check_printers.py` checks the format; `tools/test_extract_stock_files.py` the
  tool.

The tool is provided as is, at your own risk; it describes what it copies and checks, it
promises nothing about a printer.
