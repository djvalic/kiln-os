#!/usr/bin/env bash
# Build the Ingenic X2600 SDK Linux 6.6 kernel for the Flashforge AD5X.
#
#   kernel-ingenic66/build.sh   defconfig + fragment, zImage + modules, uImage
#   JOBS=8 kernel-ingenic66/build.sh     parallelism (default: nproc)
#   NO_CONFIG=1 kernel-ingenic66/build.sh  keep the existing out-ad5x/.config
#   BOARD=creator5 kernel-ingenic66/build.sh   the Creator 5 (bring-up;
#                                  MCU=1: with the MCU boards' serial ports,
#                                  creator5-mcu.dts):
#                             creator5.dts, ad5x.config + creator5.config,
#                             out-creator5/xImage-creator5-6.6;
#                             INITRAMFS=FILE sets CONFIG_INITRAMFS_SOURCE
#   SDK_NO_RESET=1 kernel-ingenic66/build.sh  don't check the SDK commit or
#                             restore its files (an SDK you change by hand)
#
# The SDK must be at INGENIC_SDK_COMMIT (buildroot/PINS). Its tracked files
# under kernel/kernel-6.6 are restored to that commit first, then
# touched only by (idempotently):
#   - copying the device trees (*.dts, *.dtsi) into module_drivers/dts/x2600/
#   - copying panel-kx070.c into module_drivers/.../ingenic/displays/
#   - applying patches/shared/*.patch (the panel hook, display, serial, Wi-Fi fixes), then
#     patches/$BOARD/*.patch if that folder exists (none does yet: every patch is shared)
#   SDK=DIR                   Ingenic SDK checkout (default ~/workspace/ingenic-sdk-6.6,
#                             github.com/Llixuma/ingenic-linux-kernel6.6-x2000-v1.0-20250221)
# Output: $SDK/out-ad5x/xImage-ad5x-6.6 (legacy uImage, load=entry=0x80f00000)
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=${REPO:-$(cd "$HERE/.." && pwd)}
SDK=${SDK:-$HOME/workspace/ingenic-sdk-6.6}
KSRC=${KSRC:-$SDK/kernel/kernel-6.6}
BOARD=${BOARD:-ad5x}
case $BOARD in
ad5x)		FRAGMENTS=("$HERE/ad5x.config"); TAG=ad5x; PATCHES=ad5x ;;
creator5)	FRAGMENTS=("$HERE/ad5x.config" "$HERE/creator5.config"); TAG=c5; PATCHES=creator5 ;;
*)		echo "unknown BOARD=$BOARD (ad5x, creator5)"; exit 1 ;;
esac
OUT=${OUT:-$SDK/out-$BOARD}
TOOLBIN=${TOOLBIN:-$REPO/buildroot/output/host/bin}
JOBS=${JOBS:-$(nproc)}
IMAGE=$OUT/xImage-$BOARD-6.6
MAX_SIZE=$((8 * 1024 * 1024))	# SPL limit for a kernel slot

export PATH=$TOOLBIN:$PATH
MAKE=(make -C "$KSRC" O="$OUT" ARCH=mips CROSS_COMPILE=mipsel-linux-
      HOSTCFLAGS="-Wno-error=incompatible-pointer-types -std=gnu11")

log() { printf '\n=== %s\n' "$*"; }

# The SDK at its pinned commit (INGENIC_SDK_COMMIT in buildroot/PINS); any
# other commit stops the build. The tree is patched in place below, so the
# files an earlier run changed (our patches, DIAG=1's hooks) first go back
# to the commit's version and the patches are applied fresh: a patch that
# was changed or dropped since can't linger. The builder starts each run
# from a clean checkout of the same commit (tools/builder/entrypoint.sh),
# so there this changes nothing. SDK_NO_RESET=1 skips both, for an SDK
# tree you are changing by hand.
SDK_PIN=$(sed -n 's/^INGENIC_SDK_COMMIT=//p' "$REPO/buildroot/PINS")
if [ -n "${SDK_NO_RESET:-}" ]; then
	echo "SDK_NO_RESET: $KSRC used as it is"
elif have=$(git -C "$KSRC" rev-parse HEAD 2>/dev/null); then
	if [ "$have" != "$SDK_PIN" ]; then
		echo "ERROR: the SDK is at $have, buildroot/PINS wants $SDK_PIN"
		echo "  (git -C $SDK checkout -f $SDK_PIN, or SDK_NO_RESET=1 to build it anyway)"
		exit 1
	fi
	log "SDK at the pinned ${SDK_PIN:0:12}: patched files back to it"
	git -C "$KSRC" checkout -q HEAD -- .
else
	echo "WARNING: $KSRC is not a git checkout: not checked against $SDK_PIN"
fi

log "sync board files into $KSRC"
# All of them: the board files include the shared flashforge-x2600*.dtsi;
# which one is built is CONFIG_DT_X2600_MODULE_BASE_DTS_FILE (below).
install -m 0644 "$HERE"/*.dts "$HERE"/*.dtsi "$KSRC/module_drivers/dts/x2600/"
install -m 0644 "$HERE/panel-kx070.c" \
	"$KSRC/module_drivers/drivers/video/fbdev/ingenic/displays/"
# patches/shared (every printer), then the printer's (ad5x, creator5)
for p in "$HERE"/patches/shared/*.patch "$HERE/patches/$PATCHES"/*.patch; do
	[ -e "$p" ] || continue
	if patch -d "$KSRC" -p1 -R --dry-run -s -f <"$p" >/dev/null 2>&1; then
		echo "already applied: $(basename "$p")"
	else
		patch -d "$KSRC" -p1 -N -s <"$p"
		echo "applied: $(basename "$p")"
	fi
done

# DIAG=1: the test-only MIPS diagnostics (diag/), which need OUT set to a separate dir
if [ -n "${DIAG:-}" ]; then
	log "diagnostics: diag/ad5x-diag.c and its hooks"
	install -m 0644 "$HERE/diag/ad5x-diag.c" "$KSRC/arch/mips/kernel/"
	for p in "$HERE"/diag/*.patch; do
		[ -e "$p" ] || continue
		if patch -d "$KSRC" -p1 -R --dry-run -s -f <"$p" >/dev/null 2>&1; then
			echo "already applied: $(basename "$p")"
		else
			patch -d "$KSRC" -p1 -N -s <"$p"
			echo "applied: $(basename "$p")"
		fi
	done
fi

# Wi-Fi firmware for the built-in rtw88 (linux-firmware, redistributable).
# Pinned to the linux-firmware commit that added v24.11.0 ("rtw88: 8821c: Update
# normal firmware to v24.11.00", 2022-04-07); the file is unchanged since then,
# so this is the same firmware earlier builds fetched from master.
FW=$SDK/firmware
FW_URL=https://git.kernel.org/pub/scm/linux/kernel/git/firmware/linux-firmware.git/plain
FW_COMMIT=07338f9d33089aba6853cb7b3a1d9a8676c83580
FW_SHA256=2ef409bc418549fcf294061dd0cae1fc22fd9da79b60524950b25de18732f3f0
fw_bin=$FW/rtw88/rtw8821c_fw.bin
if ! echo "$FW_SHA256  $fw_bin" | sha256sum -c --status 2>/dev/null; then
	log "fetch rtw88/rtw8821c_fw.bin (linux-firmware ${FW_COMMIT:0:12})"
	mkdir -p "$FW/rtw88"
	curl -fsSL -o "$fw_bin.tmp" "$FW_URL/rtw88/rtw8821c_fw.bin?id=$FW_COMMIT"
	if ! echo "$FW_SHA256  $fw_bin.tmp" | sha256sum -c --status; then
		echo "ERROR: rtw8821c_fw.bin sha256 mismatch: $(sha256sum "$fw_bin.tmp")"
		rm -f "$fw_bin.tmp"
		exit 1
	fi
	mv "$fw_bin.tmp" "$fw_bin"
fi

# regulatory.db for cfg80211 (built in: see ad5x.config). The buildroot package
# passes the wireless-regdb source directory as REGDB_DIR.
REGDB_DIR=${REGDB_DIR:?set REGDB_DIR to the wireless-regdb source dir}
install -m 0644 "$REGDB_DIR/regulatory.db" "$REGDB_DIR/regulatory.db.p7s" "$FW/"

mkdir -p "$OUT"
if [ -z "${NO_CONFIG:-}" ]; then
	log "config: x2600_halley7_linux_defconfig + ${FRAGMENTS[*]##*/}"
	"${MAKE[@]}" x2600_halley7_linux_defconfig
	# merge_config.sh -m: merge only; then olddefconfig resolves deps
	(cd "$OUT" && "$KSRC/scripts/kconfig/merge_config.sh" -m -O "$OUT" \
		"$OUT/.config" "${FRAGMENTS[@]}" ${DIAG:+"$HERE/diag/diag.config"})
	"$KSRC/scripts/config" --file "$OUT/.config" --set-str EXTRA_FIRMWARE_DIR "$FW"
	if [ -n "${INITRAMFS:-}" ]; then
		"$KSRC/scripts/config" --file "$OUT/.config" --set-str INITRAMFS_SOURCE "$INITRAMFS"
	fi
	"${MAKE[@]}" olddefconfig
	# Report fragment options that did not survive (missing/unmet deps)
	log "fragment check"
	missing=0
	while IFS= read -r line; do
		case "$line" in
		CONFIG_*=*) sym=${line%%=*}; want=${line#*=} ;;
		"# CONFIG_"*" is not set") sym=${line#\# }; sym=${sym%% *}; want=n ;;
		*) continue ;;
		esac
		have=$(grep -E "^$sym=" "$OUT/.config" | head -1 | cut -d= -f2- || true)
		[ -z "$have" ] && have=n
		[ "$want" = '""' ] && [ "$have" = n ] && continue	# empty string == unset
		if [ "$have" != "$want" ]; then
			echo "  $sym: wanted $want, got $have"
			missing=1
		fi
	done < <(cat "${FRAGMENTS[@]}" | awk '
		/^CONFIG_[A-Za-z0-9_]+=/ { k = $0; sub(/=.*/, "", k) }
		/^# CONFIG_[A-Za-z0-9_]+ is not set/ { k = $2 }
		k != "" { last[k] = $0; if (!(k in seen)) { seen[k] = 1; order[++n] = k } k = "" }
		END { for (i = 1; i <= n; i++) print last[order[i]] }')
	[ $missing = 0 ] && echo "  all fragment options applied"
fi

# The device tree: the board's (the config fragments set it), or with MCU=1
# on the Creator 5 creator5-mcu.dts (its MCU boards' serial ports on; without
# it they are off, as for the bring-up). Also with NO_CONFIG=1, so MCU= always
# takes effect.
DTS=x2600/$BOARD.dts
[ "$BOARD" = creator5 ] && [ "${MCU:-0}" = 1 ] && DTS=x2600/creator5-mcu.dts
if ! grep -qx "CONFIG_DT_X2600_MODULE_BASE_DTS_FILE=\"$DTS\"" "$OUT/.config"; then
	"$KSRC/scripts/config" --file "$OUT/.config" --set-str DT_X2600_MODULE_BASE_DTS_FILE "$DTS"
fi
echo "device tree: $DTS"

log "build zImage + modules (-j$JOBS)"
"${MAKE[@]}" -j"$JOBS" zImage modules 2>&1 | tee "$OUT/build-$BOARD.log"
rc=${PIPESTATUS[0]}
[ "$rc" = 0 ] || { echo "build failed ($rc), see $OUT/build-$BOARD.log"; exit "$rc"; }

log "DTC warnings for $BOARD"
grep -E "($BOARD|flashforge-x2600).*[Ww]arning" "$OUT/build-$BOARD.log" || echo "  none"

# The release string is what S00 records and compares (failed/last-ok), so a
# quick and a full build must agree on it. It comes from the SDK tree's
# localversion-rt plus CONFIG_LOCALVERSION; pin it here so a changed SDK checkout
# fails the build instead of silently changing the string.
EXPECT_RELEASE=${EXPECT_RELEASE:-6.6.18-rt23-$TAG}
got_release=$(cat "$OUT/include/config/kernel.release")
if [ "$got_release" != "$EXPECT_RELEASE" ]; then
	echo "ERROR: kernel release is '$got_release', expected '$EXPECT_RELEASE'"
	echo "  (set EXPECT_RELEASE if the SDK's localversion-rt changed on purpose)"
	exit 1
fi
echo "kernel release: $got_release"

ZIMAGE=$OUT/arch/mips/boot/compressed/zImage
log "uImage"
python3 "$REPO/kernel-mainline/tools/mkuimage.py" --load 0x80f00000 --entry 0x80f00000 \
	--name "Linux-6.6-$BOARD" "$ZIMAGE" "$IMAGE"

size=$(stat -c %s "$IMAGE")
printf '%s: %d bytes (%.2f MiB), limit %d\n' "$IMAGE" "$size" \
	"$(echo "$size / 1048576" | bc -l)" "$MAX_SIZE"
if [ "$size" -gt "$MAX_SIZE" ]; then
	echo "ERROR: image exceeds the 8 MiB kernel slot"
	exit 1
fi
ls -l "$OUT/vmlinux" "$ZIMAGE" "$IMAGE"
