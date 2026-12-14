#!/bin/bash
# Kiln OS, Elegoo Neptune 4 Max: the boot loader. From the owner's Neptune
# OS (uboot/build.sh, f40395c), paths changed for Kiln's
# tree; what it builds and checks is the same.
#
# Build Neptune OS's bootloader: U-Boot v2026.04 (release tarball) + the
# Armbian MKS-PI patches vendored in patches/armbian/ + our patches/0*.patch
# + neptune.config/neptune.env, cross-compiled with the Buildroot toolchain of
# the system build; then the Rockchip-format images with pinned rkbin files:
#
#   idbloader.img  eMMC sector 64     DDR init v1.16 + miniloader v2.50 (rkbin)
#   uboot.img      eMMC sector 16384  our U-Boot, loaded to 0x00200000
#   trust.img      eMMC sector 24576  BL31 v1.44 (rkbin)
#
# idbloader.img and trust.img must come out byte-identical to what the
# printers already have (sha256 in buildroot/PINS); the build fails otherwise.
# Also builds u-boot-chainload.bin (TEXT_BASE 0x00800000) for testing a new
# U-Boot from the running one without writing anything (tools/netboot-test.sh),
# and test/u-boot-qemu.bin for the QEMU image test (board/neptune4max/test).
#
# Usage: board/neptune4max/uboot/build.sh   (normally by board/neptune4max/build.sh,
#        after the main image: it uses that build's cross compiler)
# Env: N4M_SYSTEM (the main image's Buildroot output), N4M_WORK (work
#      directory), N4M_OUT (results: N4M_OUT/bootloader), N4M_DL (downloads),
#      CROSS_COMPILE (default: the Buildroot toolchain in N4M_SYSTEM/host).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../../.." && pwd)
PINS=$HERE/../PINS
pin() { sed -n "s/^$1=//p" "$PINS"; }
VER=$(pin UBOOT_VERSION)
WORK=${N4M_WORK:?N4M_WORK not set}/uboot
OUT=${N4M_OUT:?N4M_OUT not set}/bootloader
DL=${N4M_DL:?N4M_DL not set}
CROSS_COMPILE=${CROSS_COMPILE:-${N4M_SYSTEM:?N4M_SYSTEM not set}/host/bin/aarch64-buildroot-linux-gnu-}
[ -x "${CROSS_COMPILE}gcc" ] || { echo "no cross compiler ${CROSS_COMPILE}gcc: build the main image first" >&2; exit 1; }
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$REPO" log -1 --format=%ct 2>/dev/null || date +%s)}
export SOURCE_DATE_EPOCH

# Host tools (Kiln OS; Neptune OS built these in its Ubuntu 24.04 container):
# U-Boot's mkimage and friends use OpenSSL's ENGINE API, which OpenSSL 4
# dropped, so they link the main build's host OpenSSL 3 when it is there;
# its pylibfdt needs SWIG before 4.3 (newer SWIG emits Python 2 calls
# U-Boot 2026.04's bindings can't build: "pip install swig==4.2.1" and put
# that swig first on PATH)
HOSTSSL=${N4M_SYSTEM:-}/host
if [ -n "${N4M_SYSTEM:-}" ] && [ -f "$HOSTSSL/lib/pkgconfig/libssl.pc" ]; then
	export PKG_CONFIG_PATH=$HOSTSSL/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}
	export HOSTLDFLAGS="-Wl,-rpath,$HOSTSSL/lib64 -Wl,-rpath,$HOSTSSL/lib${HOSTLDFLAGS:+ $HOSTLDFLAGS}"
fi
# "|| true": without swig the pipeline fails, and set -e would end the
# script here, before the message below (the builder, 2026-12-13)
swigv=$(swig -version 2>/dev/null | sed -n 's/^SWIG Version \([0-9]*\)\.\([0-9]*\).*/\1 \2/p' || true)
if [ -z "$swigv" ]; then
	echo "uboot: no swig (U-Boot's pylibfdt needs SWIG 4.2 or older)" >&2; exit 1
fi
set -- $swigv
if [ "$1" -gt 4 ] || { [ "$1" = 4 ] && [ "$2" -ge 3 ]; }; then
	echo "uboot: SWIG $1.$2 is too new for U-Boot $VER's pylibfdt; put SWIG 4.2 first on PATH (pip install swig==4.2.1)" >&2
	exit 1
fi

# fetch DEST SHA256 URL... : first URL that gives the right file
fetch() {
	local dest=$1 sum=$2 url; shift 2
	if [ -f "$dest" ] && echo "$sum  $dest" | sha256sum -c --quiet 2>/dev/null; then return 0; fi
	mkdir -p "$(dirname "$dest")"
	for url in "$@"; do
		if curl -fsSL --connect-timeout 20 --retry 2 -o "$dest.part" "$url" &&
			echo "$sum  $dest.part" | sha256sum -c --quiet 2>/dev/null; then
			mv "$dest.part" "$dest"; return 0
		fi
		echo "fetch: $url failed or wrong sha256" >&2
	done
	rm -f "$dest.part"; echo "fetch: no good copy of $(basename "$dest")" >&2; return 1
}

# ---- sources
tarball=$DL/uboot/u-boot-$VER.tar.bz2
IFS=, read -r -a urls <<< "$(pin UBOOT_URLS)"
fetch "$tarball" "$(pin UBOOT_SHA256)" "${urls[@]}"
declare -A RK
for name in DDR MINILOADER BL31 LOADERIMAGE TRUST_MERGER; do
	IFS=: read -r commit path sum <<< "$(pin RKBIN_$name)"
	RK[$name]=$DL/rkbin/$commit/$path
	fetch "${RK[$name]}" "$sum" "https://raw.githubusercontent.com/rockchip-linux/rkbin/$commit/$path"
done
chmod +x "${RK[LOADERIMAGE]}" "${RK[TRUST_MERGER]}"

rm -rf "$WORK"
mkdir -p "$WORK" "$OUT"
tar xjf "$tarball" -C "$WORK"
SRC=$WORK/u-boot-$VER
cd "$SRC"
for p in "$HERE"/patches/armbian/*.patch "$HERE"/patches/0*.patch; do
	echo "uboot: apply $(basename "$p")"
	patch -p1 -N -s --no-backup-if-mismatch < "$p"
done
cp "$HERE/neptune.env" board/rockchip/evb_rk3328/neptune.env

# ---- U-Boot, two load addresses
build() { # VARIANT TEXT_BASE
	local o=$WORK/build-$1
	mkdir -p "$o"
	{ cat configs/mkspi-rk3328_defconfig "$HERE/neptune.config"; echo "CONFIG_TEXT_BASE=$2"; } \
		> configs/neptune-$1_defconfig
	make -s O="$o" CROSS_COMPILE="$CROSS_COMPILE" neptune-$1_defconfig
	make -s O="$o" CROSS_COMPILE="$CROSS_COMPILE" -j"$(nproc)" u-boot-dtb.bin
	grep -qx "CONFIG_TEXT_BASE=$2" "$o/.config" || { echo "uboot: TEXT_BASE is not $2" >&2; exit 1; }
	for opt in ROCKCHIP_ETH1ADDR_PLUS_0X20 BOOTP_TFTP_SERVER_OPTION FAT_WRITE FS_SQUASHFS ENV_IS_NOWHERE; do
		grep -qx "CONFIG_$opt=y" "$o/.config" || { echo "uboot: CONFIG_$opt missing" >&2; exit 1; }
	done
}
build emmc 0x00200000
build chainload 0x00800000
# Test only: the same boot-script features on QEMU's virt machine
# (tools/qemu-image-test.sh boots the eMMC image with it)
q=$WORK/build-qemu
mkdir -p "$q"
cat configs/qemu_arm64_defconfig - > configs/neptune-qemu_defconfig <<'QEMU'
CONFIG_BOOTDELAY=1
# CONFIG_ENV_IS_IN_FLASH is not set
CONFIG_ENV_IS_NOWHERE=y
CONFIG_CMD_SETEXPR=y
CONFIG_FAT_WRITE=y
CONFIG_FS_SQUASHFS=y
CONFIG_CMD_SQUASHFS=y
CONFIG_ZSTD=y
CONFIG_CMD_PART=y
CONFIG_PARTITION_UUIDS=y
QEMU
make -s O="$q" CROSS_COMPILE="$CROSS_COMPILE" neptune-qemu_defconfig
make -s O="$q" CROSS_COMPILE="$CROSS_COMPILE" -j"$(nproc)" u-boot.bin

E=$WORK/build-emmc
mkdir -p "$OUT/test"
cp "$q/u-boot.bin" "$OUT/test/u-boot-qemu.bin"
cp "$E/u-boot-dtb.bin" "$OUT/u-boot-dtb.bin"
cp "$WORK/build-chainload/u-boot-dtb.bin" "$OUT/u-boot-chainload.bin"

# ---- Rockchip images
cd "$OUT"
"$E/tools/mkimage" -n rk3328 -T rksd -d "${RK[DDR]}" idbloader.img >/dev/null
cat "${RK[MINILOADER]}" >> idbloader.img
rm -f uboot.img
"${RK[LOADERIMAGE]}" --pack --uboot u-boot-dtb.bin uboot.img 0x200000 >/dev/null
t=$WORK/trust
mkdir -p "$t"
cat > "$t/trust.ini" <<EOF
[VERSION]
MAJOR=1
MINOR=0
[BL30_OPTION]
SEC=0
[BL31_OPTION]
SEC=1
PATH=${RK[BL31]}
ADDR=0x10000
[BL32_OPTION]
SEC=0
[BL33_OPTION]
SEC=0
[OUTPUT]
PATH=$OUT/trust.img
EOF
(cd "$t" && "${RK[TRUST_MERGER]}" trust.ini >/dev/null)

for f in idbloader.img:IDBLOADER_SHA256 trust.img:TRUST_SHA256; do
	have=$(sha256sum "${f%%:*}" | cut -d' ' -f1)
	want=$(pin "${f#*:}")
	[ "$have" = "$want" ] || { echo "uboot: ${f%%:*} sha256 $have, expected $want (the printers' current one)" >&2; exit 1; }
done
cat > versions.txt <<EOF
u-boot $VER + $(cd "$HERE/patches" && ls armbian/*.patch 0*.patch | tr '\n' ' ')
toolchain $("${CROSS_COMPILE}gcc" --version | head -1)
idbloader.img = mkimage -T rksd $(pin RKBIN_DDR | cut -d: -f2) + $(pin RKBIN_MINILOADER | cut -d: -f2) (eMMC sector 64)
uboot.img = loaderimage of u-boot-dtb.bin, load address 0x200000 (eMMC sector 16384)
trust.img = trust_merger, $(pin RKBIN_BL31 | cut -d: -f2) (eMMC sector 24576)
u-boot-chainload.bin = the same U-Boot at 0x00800000, for "go" tests from a running U-Boot
EOF
sha256sum idbloader.img uboot.img trust.img u-boot-dtb.bin u-boot-chainload.bin > SHA256SUMS
cat SHA256SUMS
echo "uboot: idbloader.img and trust.img match the pinned (on-printer) images"
