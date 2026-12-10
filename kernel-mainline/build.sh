#!/usr/bin/env bash
# Build mainline Linux with the AD5X / Ingenic X2600 patch series.
#
#   kernel-mainline/build.sh          tree from the release tarball + patches/
#   KSRC=DIR kernel-mainline/build.sh build a development tree as it is
#                                     (git, patches committed on v$KVER)
#   JOBS=8, O=DIR                     parallelism, output directory
#   PLAIN=1                           ad5x_defconfig only, without kiln.config
#   BOARD=ad5x                        patches/shared, then patches/$BOARD
#   REGDB_DIR=DIR, FW=DIR             wireless-regdb source; firmware directory
#
# The series (patches/shared/*.patch, then patches/$BOARD/*.patch, git
# format-patch output) is written to
# mainline rules: see README.md. check.sh lints it.
# Output: $O/xImage-ad5x-mainline (legacy uImage, load = entry = 0x80f00000,
# for chainload: the image's /usr/lib/ad5x/kernel-mainline, started with
# "ad5x-kernel mainline on", or a test boot with chainload.sh, README.md).
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
KVER=7.3.4
KSHA256=b11b6df8295e8e991ff040b71aaa4994a8b55caa23b6b092907f195b5840fd1f
WORK=${WORK:-$HOME/workspace/kernel-mainline-ad5x}
TOOLBIN=${TOOLBIN:-$REPO/buildroot/output/host/bin}
JOBS=${JOBS:-$(nproc)}
BOARD=${BOARD:-ad5x}
MAX_SIZE=$((8 * 1024 * 1024))	# a kernel slot, and chainload's MAX_IMAGE
SAFE_MIN=$((0x02000000))	# chainload.c SAFE_MIN (build.sh runs from a copy: kept here)

log() { printf '\n=== %s\n' "$*"; }

if [ -z "${KSRC:-}" ]; then
	KSRC=$WORK/linux-$KVER
	tarball=$WORK/linux-$KVER.tar.xz
	mkdir -p "$WORK"
	if [ ! -f "$tarball" ]; then
		log "fetch linux-$KVER"
		curl -fsSL -o "$tarball.part" \
			"https://cdn.kernel.org/pub/linux/kernel/v${KVER%%.*}.x/linux-$KVER.tar.xz"
		mv "$tarball.part" "$tarball"
	fi
	echo "$KSHA256  $tarball" | sha256sum -c --quiet
	if [ ! -d "$KSRC/.git" ]; then
		log "unpack linux-$KVER"
		rm -rf "$KSRC"
		tar -xf "$tarball" -C "$WORK"
		git -C "$KSRC" init -q
		git -C "$KSRC" add -A
		git -C "$KSRC" -c user.name=build -c user.email=build@localhost \
			commit -q -m "Linux $KVER"
		git -C "$KSRC" tag "v$KVER"
	fi
	log "apply the series"
	git -C "$KSRC" checkout -q -f -B ad5x "v$KVER"
	git -C "$KSRC" clean -q -fdx
	shopt -s nullglob
	patches=("$HERE"/patches/shared/*.patch "$HERE/patches/$BOARD"/*.patch)
	[ ${#patches[@]} -eq 0 ] || git -C "$KSRC" -c user.name=build \
		-c user.email=build@localhost am -q --keep-cr "${patches[@]}"
	git -C "$KSRC" log --oneline "v$KVER..HEAD" | cat
fi

O=${O:-$WORK/out}
export PATH=$TOOLBIN:$PATH
# LOCALVERSION= : no "+" from setlocalversion (the tag is lightweight)
MAKE=(make -C "$KSRC" O="$O" ARCH=mips CROSS_COMPILE=mipsel-linux- LOCALVERSION= -j"$JOBS")

mkdir -p "$O"
log "config: ad5x_defconfig"
"${MAKE[@]}" ad5x_defconfig

# Kiln OS's kernel: the board defconfig plus kiln.config (Wi-Fi with its
# firmware built in, webcams, zram...). PLAIN=1: the board defconfig only.
if [ -z "${PLAIN:-}" ]; then
	# rtw88 firmware, pinned as in kernel-ingenic66/build.sh
	FW=${FW:-$WORK/firmware}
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
	# regulatory.db for cfg80211, from wireless-regdb (the buildroot package
	# passes its source directory as REGDB_DIR)
	if [ -n "${REGDB_DIR:-}" ]; then
		install -m 0644 "$REGDB_DIR/regulatory.db" "$REGDB_DIR/regulatory.db.p7s" "$FW/"
	fi
	[ -f "$FW/regulatory.db" ] && [ -f "$FW/regulatory.db.p7s" ] || {
		echo "ERROR: no regulatory.db in $FW: set REGDB_DIR to the wireless-regdb source"
		exit 1
	}
	log "config: + kiln.config"
	(cd "$O" && "$KSRC/scripts/kconfig/merge_config.sh" -m -O "$O" \
		"$O/.config" "$HERE/kiln.config" >/dev/null)
	"$KSRC/scripts/config" --file "$O/.config" --set-str EXTRA_FIRMWARE_DIR "$FW"
	"${MAKE[@]}" olddefconfig
	# An option of kiln.config that didn't survive (an unmet dependency)
	# fails the build, as in kernel-ingenic66/build.sh
	log "fragment check"
	missing=0
	while IFS= read -r line; do
		case "$line" in
		CONFIG_*=*) sym=${line%%=*}; want=${line#*=} ;;
		"# CONFIG_"*" is not set") sym=${line#\# }; sym=${sym%% *}; want=n ;;
		*) continue ;;
		esac
		have=$(grep -E "^$sym=" "$O/.config" | head -1 | cut -d= -f2- || true)
		[ -z "$have" ] && have=n
		[ "$want" = '""' ] && [ "$have" = n ] && continue	# empty string == unset
		if [ "$have" != "$want" ]; then
			echo "  $sym: wanted $want, got $have"
			missing=1
		fi
	done <"$HERE/kiln.config"
	[ $missing = 0 ] || { echo "ERROR: kiln.config options not applied"; exit 1; }
	echo "  all kiln.config options applied"
fi
log "build vmlinuz.bin"
"${MAKE[@]}" vmlinuz.bin 2>&1 | tee "$O/build.log"

# The SPL and chainload copy the payload to its load address and jump to
# it: it must be the raw self-extracting image (vmlinuz.bin), never the
# ELF file vmlinuz.
# The release string is what S00 records and compares (failed/last-ok);
# pin it so a changed config fails the build instead of changing it.
if [ -z "${PLAIN:-}" ]; then
	EXPECT_RELEASE=${EXPECT_RELEASE:-$KVER-ad5x}
	got_release=$(cat "$O/include/config/kernel.release")
	if [ "$got_release" != "$EXPECT_RELEASE" ]; then
		echo "ERROR: kernel release is '$got_release', expected '$EXPECT_RELEASE'"
		exit 1
	fi
	echo "kernel release: $got_release"
	echo "$got_release" > "$O/release"
fi
IMAGE=$O/xImage-ad5x-mainline
python3 "$HERE/tools/mkuimage.py" --load 0x80f00000 --entry 0x80f00000 \
	--name "Linux-$KVER-ad5x" "$O/arch/mips/boot/vmlinuz.bin" "$IMAGE"
size=$(stat -c %s "$IMAGE")
echo "$IMAGE: $size bytes (limit $MAX_SIZE)"
[ "$size" -le "$MAX_SIZE" ] || { echo "ERROR: larger than a kernel slot"; exit 1; }
# chainload puts the new kernel's argv above SAFE_MIN: the zboot's bss,
# cleared on entry, and its heap and stack must end below it
READELF=$(command -v mipsel-linux-readelf || command -v readelf)
read -r vaddr memsz < <("$READELF" -lW "$O/vmlinuz" | awk '$1 == "LOAD" { print $3, $6; exit }')
top=$(( (vaddr & 0x1fffffff) + memsz ))
printf 'zboot ends at 0x%08x (chainload SAFE_MIN 0x%08x)\n' "$top" "$SAFE_MIN"
[ "$top" -le "$SAFE_MIN" ] || { echo "ERROR: zboot bss ends above chainload's SAFE_MIN"; exit 1; }
