#!/bin/bash
# Kiln OS for the Elegoo Neptune 4 Max: take Kiln's own packages out of a
# Buildroot output before they are built again (build.sh runs it).
#
#   refresh-packages.sh OUT PACKAGE...
#
# Buildroot's <pkg>-dirclean removes the package's build folder, not what
# it installed into OUT/target, so a file the package no longer installs
# stays in the image (2026-12-13: an old printer.cfg left in
# /usr/share/ad5x/defaults by an earlier klipper build, copied on a fresh
# install before the Neptune's own). For each PACKAGE this deletes from
# OUT/target the files OUT/build/packages-file-list.txt says it installed,
# except one another package also lists, then runs its dirclean; the next
# make installs it again and records its files again.
#
# Environment (tests): REFRESH_MAKE, the command run as
# "$REFRESH_MAKE <pkg>-dirclean" (default: Buildroot's make for OUT).
set -euo pipefail
[ $# -ge 2 ] || { sed -n '2,16p' "$0" >&2; exit 2; }
out=$1
shift
list=$out/build/packages-file-list.txt
if [ -z "${REFRESH_MAKE:-}" ]; then
	br=$(cd "$(dirname "$0")/../.." && pwd)
	REFRESH_MAKE="make -C $br/src O=$out BR2_EXTERNAL=$br"
fi
for pkg in "$@"; do
	case "$pkg" in *[!a-z0-9._-]*|"") echo "refresh: bad package name '$pkg'" >&2; exit 2 ;; esac
	if [ -f "$list" ] && grep -q "^$pkg," "$list"; then
		# This package's paths, minus any another package lists too
		awk -F, -v p="$pkg" '
			{ path = substr($0, length($1) + 2) }
			$1 == p { mine[path] = 1; next }
			{ other[path] = 1 }
			END { for (f in mine) if (!(f in other)) print f }' "$list" |
		while IFS= read -r f; do
			f=${f#./}
			case "$f" in ""|/*|*../*) continue ;; esac
			t=$out/target/$f
			if [ -f "$t" ] || [ -L "$t" ]; then
				rm -f -- "$t"
			fi
		done
		n=$(grep -c "^$pkg," "$list")
		echo "refresh: $pkg: $n installed files taken out of the target"
	fi
	$REFRESH_MAKE "$pkg-dirclean" >/dev/null
done
