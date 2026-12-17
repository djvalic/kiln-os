#!/bin/bash
# Build the Neptune 4 Max install kit: what a first install from Elegoo's
# firmware needs beside the eMMC image (docs/neptune4max/install.md), as
# one zip for a release (tools/release.sh --neptune4max-install):
#   mcu-firmware/   the mainboard's Klipper firmware for a microSD card
#                   (elegoo_k1.bin, X_4.bin) and its README.txt, the same
#                   files as on the image's boot partition
#   kiln-emmc       the Linux and macOS tool that backs up, writes and
#                   restores the eMMC module in a USB adapter
#   README.txt      what is what, the steps in short
#
# usage: tools/make_neptune4max_kit.sh -m MCUDIR -V VERSION -o OUT.zip
#   -m MCUDIR   image/assemble.sh's out/mcu-firmware (elegoo_k1.bin, X_4.bin,
#               README.txt, VERSION)
#   -V VERSION  the release (vX.Y.Z...), in the folder's name and the README
#   -o OUT.zip  the kit
# Its folder is kiln-os-VERSION-elegoo-neptune4max-install-kit/, the maker
# and model from device.toml [release] asset_prefix (docs/releasing.md,
# "File names"), as the release's file names
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
die() { echo "make_neptune4max_kit: $*" >&2; exit 1; }
MCU= VERSION= OUT=
while [ $# -gt 0 ]; do
	case "$1" in
	-m) shift; MCU=${1:?-m needs a folder} ;;
	-V) shift; VERSION=${1:?-V needs a version} ;;
	-o) shift; OUT=${1:?-o needs a file} ;;
	*) sed -n '2,17p' "$0"; exit 2 ;;
	esac
	shift
done
[ -n "$MCU" ] && [ -n "$VERSION" ] && [ -n "$OUT" ] || { sed -n '2,17p' "$0"; exit 2; }
command -v zip > /dev/null || die "zip not installed"
for f in elegoo_k1.bin X_4.bin README.txt VERSION; do
	[ -s "$MCU/$f" ] || die "no $MCU/$f (buildroot/board/neptune4max/build.sh)"
done
cmp -s "$MCU/elegoo_k1.bin" "$MCU/X_4.bin" || die "elegoo_k1.bin and X_4.bin differ"
TOOL=$REPO/buildroot/board/neptune4max/tools/kiln-emmc
[ -f "$TOOL" ] || die "no $TOOL"

PRE=$(python3 "$REPO/buildroot/board/common/kiln_device.py" get \
	"$REPO/buildroot/board/neptune4max/device.toml" asset_prefix) && [ -n "$PRE" ] ||
	die "no [release] asset_prefix in buildroot/board/neptune4max/device.toml"
NAME=kiln-os-$VERSION-$PRE-install-kit
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
mkdir -p "$W/$NAME/mcu-firmware"
cp "$MCU/elegoo_k1.bin" "$MCU/X_4.bin" "$MCU/README.txt" "$W/$NAME/mcu-firmware/"
install -m 755 "$TOOL" "$W/$NAME/kiln-emmc"
cat > "$W/$NAME/README.txt" <<TXT
Kiln OS $VERSION: install kit for the Elegoo Neptune 4 Max (EXPERIMENTAL)

ONLY for the Neptune 4 Max whose print head hangs on a flat ribbon cable
(mainboard ZNP-K1 V2.0). NOT for the Neptune 4, 4 Pro or 4 Plus, not for a
Max whose print head has a round USB-C cable, and never for a Flashforge
AD5X. The printer can't check this for you.

The guide, every step in order, with what was and wasn't tested:
  docs/neptune4max/install.md           installing
  docs/neptune4max/return-to-stock.md   going back to Elegoo's firmware
in the Kiln OS repository, at the release $VERSION.

In this kit:
  mcu-firmware/   the mainboard's firmware (Klipper $(cat "$MCU/VERSION")) for a
                  FAT32 microSD card: elegoo_k1.bin and X_4.bin, and a
                  README.txt with the steps. The image has the same files on
                  its first partition (NEPTUNE, folder mcu-firmware).
  kiln-emmc       for Linux and macOS: backs up the printer's eMMC module in
                  a USB adapter (read twice and compared), writes the image
                  and reads it back, restores a backup. It refuses a disk
                  that is in use, the computer's own disk and anything
                  larger than 64 GB.  sh kiln-emmc --help
                  Windows: write the image with balenaEtcher, and make the
                  backup as install.md says.

You also need this release's kiln-os-$VERSION-$PRE-install.img.xz
(the image for the eMMC module) and its SHA256SUMS.

In short (install.md has the details and what was and wasn't tested):
  1. Save your printer.cfg from the printer's web page.
  2. Printer off and unplugged. Take the eMMC module out, put it in the
     USB adapter.
  3. sudo sh kiln-emmc list
     sudo sh kiln-emmc backup /dev/sdX neptune-stock.img.zst
     Keep that file and its .sha256: it is the way back.
  4. sudo sh kiln-emmc write /dev/sdX kiln-os-$VERSION-$PRE-install.img.xz
  5. Copy mcu-firmware/elegoo_k1.bin and X_4.bin to a FAT32 microSD card.
  6. Module back into the printer, card into the mainboard's microSD slot,
     network cable in (there is no Wi-Fi), switch on, wait two minutes,
     switch off, card out, switch on.
  7. Open the printer's address in a browser and run SETUP_WIZARD.
TXT
find "$W/$NAME" -exec touch -h -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" {} +
mkdir -p "$(dirname "$OUT")"
rm -f "$OUT"
(cd "$W" && find "$NAME" | LC_ALL=C sort | TZ=UTC zip -q -X "$(realpath -m "$OUT")" -@)
echo "make_neptune4max_kit: $OUT ($(stat -c %s "$OUT") bytes)"
