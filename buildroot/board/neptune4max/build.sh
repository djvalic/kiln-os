#!/bin/bash
# Kiln OS for the Elegoo Neptune 4 Max: build the main image, the recovery,
# U-Boot and the eMMC image (EXPERIMENTAL; docs/neptune4max/bring-up.md).
# The stages are the owner's Neptune OS's (its build.sh);
# Buildroot runs as for any Kiln device, from buildroot/src
# (buildroot/README.md).
#
#   buildroot/board/neptune4max/build.sh                 all four stages
#   buildroot/board/neptune4max/build.sh system uboot    only these, in this order
#     recovery   the recovery initramfs (configs/neptune4max_recovery_defconfig)
#     system     the main image (configs/neptune4max_defconfig; needs
#                recovery: the image carries it, post-build.sh)
#     uboot      U-Boot and the Rockchip boot images (uboot/build.sh; needs system)
#     image      the eMMC image and the slot image (image/assemble.sh; needs all three)
#
# Environment:
#   KERNEL=7.3|6.18   kernel series (default 7.3, the defconfigs'); 6.18 is the
#                     LTS fallback (linux/kernel-6.18.fragment), built in
#                     output-neptune4max-6.18 and output-neptune4max-recovery-6.18
#   N4M_JOBS=N        make -j (default: the number of CPUs)
#   N4M_CONFIG_EXTRA=FILE  Buildroot options added to both defconfigs (the
#                     update builder's ccache, tools/autobuild.sh)
# Output: buildroot/output-neptune4max[-6.18]/ (main image),
# buildroot/output-neptune4max-recovery[-6.18]/, and the results in
# buildroot/output-neptune4max-image[-6.18]/out/ (neptune4max-emmc.img.zst,
# neptune4max-system.squashfs, bootloader/, SHA256SUMS).
set -euo pipefail
BOARD=$(cd "$(dirname "$0")" && pwd)
BR=$(cd "$BOARD/../.." && pwd)
SRC=$BR/src
KERNEL=${KERNEL:-7.3}
case "$KERNEL" in
7.3) sfx= frag= ;;
6.18) sfx=-6.18 frag=$BOARD/linux/kernel-6.18.fragment ;;
*) echo "KERNEL=$KERNEL: 7.3 or 6.18" >&2; exit 1 ;;
esac
export N4M_SYSTEM=$BR/output-neptune4max$sfx
export N4M_RECOVERY=$BR/output-neptune4max-recovery$sfx
export N4M_WORK=$BR/output-neptune4max-image$sfx
export N4M_OUT=$N4M_WORK/out
export N4M_DL=$BR/dl/neptune4max-boot
JOBS=${N4M_JOBS:-$(nproc)}

stages=("$@")
[ ${#stages[@]} -gt 0 ] || stages=(recovery system uboot image)
for s in "${stages[@]}"; do
	case "$s" in system|recovery|uboot|image) ;; *) sed -n '2,27p' "$0"; exit 1 ;; esac
done
pin() { sed -n "s/^$1=//p" "$BR/PINS"; }
[ -d "$SRC/.git" ] || { echo "no Buildroot in $SRC (buildroot/README.md)" >&2; exit 1; }
have=$(git -C "$SRC" rev-parse HEAD)
[ "$have" = "$(pin BUILDROOT_COMMIT)" ] ||
	{ echo "Buildroot at $have, buildroot/PINS wants $(pin BUILDROOT_COMMIT)" >&2; exit 1; }
python3 "$BR/../tools/make_defconfig.py" --check neptune4max neptune4max-recovery
# Reproducible: the source commit's date, not the wall clock
SOURCE_DATE_EPOCH=$(git -C "$BR/.." log -1 --format=%ct 2>/dev/null || date +%s)
export SOURCE_DATE_EPOCH

# br OUT DEFCONFIG: Buildroot's .config from the defconfig (plus the 6.18
# fragment and N4M_CONFIG_EXTRA), redone when any of them changed; then the
# build, its log in OUT/build.log
br() {
	local out=$1 def=$BR/configs/$2
	mkdir -p "$out"
	{ cat "$def"; [ -z "$frag" ] || cat "$frag"
	  [ -z "${N4M_CONFIG_EXTRA:-}" ] || cat "$N4M_CONFIG_EXTRA"; } > "$out/kiln.defconfig.new"
	if ! cmp -s "$out/kiln.defconfig.new" "$out/kiln.defconfig" || [ ! -f "$out/.config" ]; then
		mv "$out/kiln.defconfig.new" "$out/kiln.defconfig"
		make -C "$SRC" O="$out" BR2_EXTERNAL="$BR" BR2_DEFCONFIG="$out/kiln.defconfig" defconfig
	else
		rm -f "$out/kiln.defconfig.new"
	fi
	if [ -n "$frag" ]; then
		grep -q '^BR2_LINUX_KERNEL_CUSTOM_VERSION_VALUE="6.18' "$out/.config" ||
			{ echo "$out/.config: not the 6.18 kernel" >&2; exit 1; }
	fi
	# Kiln's own packages (sources in this tree) are installed again every
	# time: Buildroot would keep the first copy it rsynced, and the files
	# an earlier copy installed are taken out first, so one it no longer
	# installs doesn't stay in the image (refresh-packages.sh).
	# display-connector: upstream's source, but Kiln's kiln_screen is
	# installed with it (2026-12-13: an output built before kiln_screen
	# existed kept the old install, and the image had no screen mirror)
	local refresh=()
	for p in klipper moonraker kiln-system neptune4max-system neptune4max-recovery display-connector; do
		if grep -q "^BR2_PACKAGE_$(echo "$p" | tr a-z- A-Z_)=y" "$out/.config"; then
			refresh+=("$p")
		fi
	done
	[ ${#refresh[@]} -eq 0 ] || "$BOARD/refresh-packages.sh" "$out" "${refresh[@]}"
	rm -f "$out/.build-rc"
	{ make -C "$SRC" O="$out" BR2_EXTERNAL="$BR" -j"$JOBS" 2>&1; echo $? > "$out/.build-rc"; } |
		tee "$out/build.log" | grep -aE --line-buffered '>>>|Error|error:|kernel config:' || true
	[ "$(cat "$out/.build-rc")" = 0 ] || { echo "build failed, see $out/build.log" >&2; exit 1; }
}

echo "Kiln OS for the Neptune 4 Max, kernel $KERNEL"
for s in "${stages[@]}"; do
	echo "==== stage: $s"
	case "$s" in
	system) br "$N4M_SYSTEM" neptune4max_defconfig ;;
	recovery) br "$N4M_RECOVERY" neptune4max_recovery_defconfig ;;
	uboot) "$BOARD/uboot/build.sh" ;;
	image) "$BOARD/image/assemble.sh" ;;
	esac
done
echo "==== done"
[ ! -d "$N4M_OUT" ] || ls -l "$N4M_OUT"
