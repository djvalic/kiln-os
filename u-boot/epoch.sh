#!/bin/sh
# Print the boot loader's build time (SOURCE_DATE_EPOCH, seconds): the SPL's
# banner and the uImage header carry it, and printers offer a boot loader
# update when it differs from theirs. u-boot/build.sh, Buildroot's
# package/ad5x-bootloader and kiln-yocto's ad5x-bootloader recipe all take
# it from here, so every build of the same boot loader has the same date.
#
# It follows the boot loader's content only: the last commit to a file that
# goes into the binaries (the patches, build.sh, the tools build.sh runs,
# the build container), not README or USB-BOOT.md edits. A commit to those
# files that leaves the binaries as they were (a comment, a new way to call
# this script) can say so with a line "Boot-loader: unchanged" in its
# message; it is skipped.
#
# FLOOR: v1.3.0-rc5 and rc6 shipped 1797426040 (Dec 16 13:00:40 UTC), the
# date of a README-only commit under the old rule (any commit to u-boot/).
# The content rule alone gives an earlier date for the same binaries, which
# would show every printer a needless boot loader update; the floor keeps
# rc6's date until the content really changes.
#
# Without git (a source tarball) it prints the floor.
#
# usage: u-boot/epoch.sh  (from anywhere; the tree is the script's own)
FLOOR=1797426040
here=$(cd "$(dirname "$0")" && pwd)
t=$(git -C "$here" log -1 --format=%ct \
	--invert-grep --grep='^Boot-loader: unchanged$' -- \
	patches build.sh Containerfile \
	tools/ad5x_spl_image.py tools/spl_stack.py tools/check_first_mib.py \
	2>/dev/null) || t=
case $t in
'' | *[!0-9]*) t=0 ;;
esac
if [ "$t" -gt "$FLOOR" ]; then echo "$t"; else echo "$FLOOR"; fi
