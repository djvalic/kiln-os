#!/bin/bash
# Build Klipper MCU firmware for the boards around the SoC (Nations N32G455;
# the Creator 5 level board: N32G430; the Creator 5 main board: GD32H757).
#
# usage: tools/build_mcu.sh [--printer ad5x|creator5 [--stage-b] [--bench]] [mainline|xblax] [klipper checkout]
#   --printer ad5x (default): the AD5X's mainboard, eboard and IFS
#   --printer creator5: the Creator 5's heater board, toolhead (eboard),
#                       level board and main board, mainline only
#                       (docs/creator5/board-firmware.md,
#                       docs/creator5/mainboard-firmware.md "Stage A status");
#                       the main board as stage A (motor outputs held off)
#   --stage-b:          also the main board with motor control (stage B:
#                       Kiln's step glue on SimpleFOC, fetched into
#                       firmware/builds/simplefoc), as mainboard-stageb.*;
#                       not bench-tested, never the default
#                       (docs/creator5/stepglue.md, "Wiring")
#   --bench:            also the main board's bench build, stage A with the
#                       watchdog and fault test commands (debug_test_hang,
#                       debug_test_fault), as mainboard-bench.*; for the
#                       stage A exit tests only, never installed
#                       (docs/creator5/mainboard-firmware.md, "Stage A")
#   mainline (default): upstream Klipper plus klipper/mcu-patches (eboard
#                       restart and bootloader request, from xblax/klipper),
#                       klipper/mcu-configs/<printer>-<board>.mainline.config
#   xblax:              xblax/klipper (AD5M mod fork), klipper/mcu-configs/ad5x-<board>.config
#   The checkout defaults to firmware/builds/klipper-<source>.
# Output: firmware/builds/<version>/{mainboard.bin,eboard.hex,*.dict} (AD5X),
#         firmware/builds/creator5/<version>/{heaterboard,eboard,levelboard}.hex,
#         mainboard.bin (and mainboard.elf), *.dict; with --stage-b also
#         mainboard-stageb.bin, .elf and .dict; with --bench
#         mainboard-bench.bin, .elf and .dict
# Needs arm-none-eabi-gcc and arm-none-eabi-newlib (found as in
# tools/arm_toolchain.sh: KILN_ARM_TOOLCHAIN, PATH, ~/.local/arm-toolchain);
# --stage-b also the C++ library (Debian, Ubuntu:
# libstdc++-arm-none-eabi-newlib). Arm GNU 10.3-2021.10 and Debian's
# 14.2 both build every board (docs/creator5/board-firmware.md).
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=arm_toolchain.sh
. "$REPO/tools/arm_toolchain.sh"
if ! arm_toolchain_setup; then
    echo "no arm-none-eabi-gcc (see tools/arm_toolchain.sh)" >&2; exit 1
fi
PRINTER=ad5x
if [ "${1:-}" = --printer ]; then
    PRINTER=${2:?--printer needs a name}
    shift 2
fi
case "$PRINTER" in
    ad5x|creator5) ;;
    *) echo "unknown printer: $PRINTER" >&2; exit 1 ;;
esac
STAGE_B=0
if [ "${1:-}" = --stage-b ]; then
    [ "$PRINTER" = creator5 ] || { echo "--stage-b: Creator 5 only" >&2; exit 1; }
    STAGE_B=1
    shift
fi
BENCH=0
if [ "${1:-}" = --bench ]; then
    [ "$PRINTER" = creator5 ] || { echo "--bench: Creator 5 only" >&2; exit 1; }
    BENCH=1
    shift
fi
SOURCE=${1:-mainline}
if [ "$PRINTER" != ad5x ] && [ "$SOURCE" != mainline ]; then
    echo "$PRINTER: mainline only" >&2; exit 1
fi
case "$SOURCE" in
    mainline)
        KLIPPER_URL=https://github.com/Klipper3d/klipper
        KLIPPER_REV=9cb99754c   # v0.13.0-800, first release line with N32G45x at 144 MHz
        SUFFIX=.mainline ;;
    xblax)
        KLIPPER_URL=https://github.com/xblax/klipper
        KLIPPER_REV=fc2aaae69   # v0.13.0-285-gfc2aaae69-ffadm5, as shipped by the AD5M mod
        SUFFIX= ;;
    *) echo "unknown source: $SOURCE" >&2; exit 1 ;;
esac
KLIPPER=${2:-$REPO/firmware/builds/klipper-$SOURCE}

if [ ! -d "$KLIPPER" ]; then
    git clone -q "$KLIPPER_URL" "$KLIPPER"
fi
git -C "$KLIPPER" checkout -q --detach "$KLIPPER_REV"
if [ "$SOURCE" = mainline ]; then
    # Applied as commits with fixed author/committer data, so the version
    # string (and the build) is the same on every machine. shared/ and the
    # printer's folder are applied together in patch-number order (not
    # folder by folder), so the AD5X's commit chain, and with it the
    # version, is the one the flat folder gave. The Creator 5's patches
    # (creator5/, 0008 on) come after every shared one.
    mapfile -t PATCHES < <(
        shopt -s nullglob
        for p in "$REPO"/klipper/mcu-patches/{shared,"$PRINTER"}/*.patch; do
            printf '%s\t%s\n' "${p##*/}" "$p"
        done | LC_ALL=C sort | cut -f2-)
    for p in "${PATCHES[@]}"; do
        GIT_COMMITTER_NAME=ad5x GIT_COMMITTER_EMAIL=ad5x@localhost \
        GIT_COMMITTER_DATE="2026-10-15T00:00:00Z" \
            git -C "$KLIPPER" am -q --committer-date-is-author-date "$p"
    done
fi

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
VERSION=""
if [ "$PRINTER" = creator5 ]; then
    # The level board is an N32G430: creator5/ patches 0008 and 0009.
    # The main board is a GD32H757: 0010 and 0011 (motor outputs held off);
    # 0012 adds motor control, built only from mainboard-stageb's config.
    BOARDS="heaterboard eboard levelboard mainboard"
    if [ "$STAGE_B" = 1 ]; then
        BOARDS="$BOARDS mainboard-stageb"
        # SimpleFOC, pinned and patched (klipper/mcu-deps/simplefoc)
        arm_toolchain_cxx || exit 1
        SIMPLEFOC=${SIMPLEFOC_SRC:-$REPO/firmware/builds/simplefoc}
        SIMPLEFOC_SRC=$SIMPLEFOC "$REPO/tools/test_creator5_simplefoc.sh" --fetch-only
    fi
    [ "$BENCH" = 1 ] && BOARDS="$BOARDS mainboard-bench"
else
    BOARDS="mainboard eboard"
    # The IFS (filament unit) firmware is built for the mainline source only.
    [ "$SOURCE" = mainline ] && BOARDS="$BOARDS ifs"
fi
for board in $BOARDS; do
    cp "$REPO/klipper/mcu-configs/$PRINTER-$board$SUFFIX.config" "$WORK/$board.config"
    # The motor control's sources outside Klipper's tree (patch 0012)
    MOTOR=()
    [ "$board" = mainboard-stageb ] &&
        MOTOR=(KILN_MOTOR_DIR="$REPO/klipper/creator5/motor" SIMPLEFOC_DIR="$SIMPLEFOC")
    make -s -C "$KLIPPER" KCONFIG_CONFIG="$WORK/$board.config" OUT="$WORK/out-$board/" ${MOTOR[@]+"${MOTOR[@]}"} olddefconfig
    make -s -C "$KLIPPER" -j"${KILN_JOBS:-$(nproc)}" KCONFIG_CONFIG="$WORK/$board.config" OUT="$WORK/out-$board/" ${MOTOR[@]+"${MOTOR[@]}"}
    # IAPCommand wants Intel hex. Make it ourselves (mainline writes only
    # klipper.bin for stm32) and, like stock ADM_App.hex, put the reset
    # handler (vector table word 1) in the start-address record, not the
    # image start that plain objcopy writes.
    # --gap-fill 0x00: Klipper's linker script aligns the flash copy of
    # .data to 4 bytes outside any section (". = ALIGN(4)" after .text),
    # so when .text ends off a 4-byte boundary (it depends on the
    # compiler: GCC 14.2 left .text 1 byte short, GCC 10.3 happened not
    # to) the hex had a hole of 1 to 3 bytes there that the Creator 5's
    # check below refuses. The fill is what objcopy -O binary already
    # writes into klipper.bin, so the hex now holds exactly klipper.bin's
    # bytes; an image without a gap comes out the same as before.
    RESET=$(od -An -tx4 -j4 -N4 "$WORK/out-$board/klipper.bin" | tr -d ' ')
    arm-none-eabi-objcopy -O ihex --gap-fill 0x00 --set-start=0x$RESET \
        "$WORK/out-$board/klipper.elf" "$WORK/out-$board/klipper.hex"
    VERSION=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' \
        "$WORK/out-$board/klipper.dict")
done

if [ "$PRINTER" = creator5 ]; then
    # Each board's Flashforge boot stage takes an application at a fixed
    # address in 1 KiB blocks placed one after the other (the hex carries
    # no addresses it uses), and stock's images start with a fixed stack
    # pointer: 0x08010000 and 0x20020000 on the heater and toolhead boards
    # (N32G455), 0x08004000 and 0x20004000 on the level board (N32G430,
    # 64 KiB of flash). Refuse an image that differs from stock in any of
    # these: what the boot stage checks before it starts an application is
    # not known (the AD5X's IFS boot loader refused a stack it didn't
    # expect). The main board has no Flashforge boot stage (the chip's ROM
    # boot loader takes a raw image at 0x08000000); its own checker looks
    # at the image, the ELF and the data dictionary.
    for board in $BOARDS; do
        if [ "${board%%-*}" = mainboard ]; then
            # Stage A must have no motor control, stage B must have it,
            # the bench build is stage A with its test commands
            STAGE=a
            [ "$board" = mainboard-stageb ] && STAGE=b
            [ "$board" = mainboard-bench ] && STAGE=bench
            python3 "$REPO/tools/check_c5_mainboard_image.py" --stage "$STAGE" \
                "$WORK/out-$board/klipper.elf" "$WORK/out-$board/klipper.bin" \
                "$WORK/out-$board/klipper.dict" ||
                { echo "$board: not writing it" >&2; exit 1; }
            continue
        fi
        python3 - "$WORK/out-$board/klipper.hex" "$board" <<'PY'
import sys
path, board = sys.argv[1:]
# (application start, stock's stack pointer, end of flash; 256 KiB on the
# toolhead's N32G455, the smaller of the two)
app, stack, end = {
    "levelboard": (0x08004000, 0x20004000, 0x08010000),
}.get(board, (0x08010000, 0x20020000, 0x08040000))
data, base, start = {}, 0, None
for line in open(path):
    rec = bytes.fromhex(line.strip()[1:])
    n, addr, kind, body = rec[0], int.from_bytes(rec[1:3], "big"), rec[3], rec[4:4 + rec[0]]
    if kind == 0:
        for i, b in enumerate(body):
            data[base + addr + i] = b
    elif kind == 4:
        base = int.from_bytes(body, "big") << 16
    elif kind == 5:
        start = int.from_bytes(body, "big")
lo, hi = min(data), max(data) + 1
def word(a):
    return int.from_bytes(bytes(data[a + i] for i in range(4)), "little")
problems = []
if lo != app:
    problems.append(f"image starts at {lo:#x}, not {app:#x}")
if hi > end:
    problems.append(f"image ends at {hi:#x}, past the flash ({end:#x})")
# The toolhead's boot stage didn't run a 44-block image (it acked 'A',
# then sent 0x06 every 150 ms, no banner, no application); 42 blocks ran
# and stock's eBoard.hex is 43. The heater board has the same boot stage.
# (docs/creator5/board-firmware.md section 5.4)
if board != "levelboard" and hi - lo > 43 * 1024:
    problems.append(f"{hi - lo} bytes ({-(-(hi - lo) // 1024)} blocks), over"
                    " the 43 the boot stage is known to start")
if len(data) != hi - lo:
    problems.append(f"{hi - lo - len(data)} byte(s) of gaps")
elif word(lo) != stack:
    problems.append(f"stack pointer {word(lo):#x}, stock's is {stack:#x}")
elif not (lo < (word(lo + 4) & ~1) < hi and word(lo + 4) & 1):
    problems.append(f"reset vector {word(lo + 4):#x} outside the image")
elif start != word(lo + 4):
    problems.append("start record is not the reset vector")
if problems:
    sys.exit(f"{board}: " + "; ".join(problems) + "; not writing it")
PY
    done
    DEST="$REPO/firmware/builds/creator5/$VERSION"
    mkdir -p "$DEST"
    # A stage B image from an earlier run has the same version but maybe
    # other glue sources: only keep the one built now
    [ "$STAGE_B" = 1 ] || rm -f "$DEST"/mainboard-stageb.*
    [ "$BENCH" = 1 ] || rm -f "$DEST"/mainboard-bench.*
    for board in $BOARDS; do
        if [ "${board%%-*}" = mainboard ]; then
            # Written raw by the ROM boot loader; the ELF for debugging
            cp "$WORK/out-$board/klipper.bin" "$DEST/$board.bin"
            cp "$WORK/out-$board/klipper.elf" "$DEST/$board.elf"
        else
            cp "$WORK/out-$board/klipper.hex" "$DEST/$board.hex"
        fi
        cp "$WORK/out-$board/klipper.dict" "$DEST/$board.dict"
    done
    SUMS=(heaterboard.hex eboard.hex levelboard.hex mainboard.bin)
    [ "$STAGE_B" = 1 ] && SUMS+=(mainboard-stageb.bin)
    [ "$BENCH" = 1 ] && SUMS+=(mainboard-bench.bin)
    (cd "$DEST" && sha256sum "${SUMS[@]}" > SHA256SUMS)
    echo "Built $VERSION in $DEST"
    exit 0
fi

DEST="$REPO/firmware/builds/$VERSION"
mkdir -p "$DEST"
# The mainboard is flashed as a raw image (NationsCommand), the eboard as hex (IAPCommand).
cp "$WORK/out-mainboard/klipper.bin"  "$DEST/mainboard.bin"
cp "$WORK/out-mainboard/klipper.dict" "$DEST/mainboard.dict"
cp "$WORK/out-eboard/klipper.hex"     "$DEST/eboard.hex"
cp "$WORK/out-eboard/klipper.dict"    "$DEST/eboard.dict"
if [ -d "$WORK/out-ifs" ]; then
    # The IFS bootloader starts an application only if its stack pointer
    # passes (SP & 0x2FFE0000) == 0x20000000; a stack at 0x20020000 left the
    # IFS silent in its bootloader (2026-11-04). Refuse such an image.
    SP=$(od -An -tx4 -N4 "$WORK/out-ifs/klipper.bin" | tr -d ' ')
    if [ $(( 0x$SP & 0x2FFE0000 )) -ne $(( 0x20000000 )) ]; then
        echo "ifs: stack pointer 0x$SP fails the IFS bootloader check; not writing ifs.hex" >&2
        exit 1
    fi
    cp "$WORK/out-ifs/klipper.hex"  "$DEST/ifs.hex"
    cp "$WORK/out-ifs/klipper.dict" "$DEST/ifs.dict"
fi
(cd "$DEST" && sha256sum mainboard.bin eboard.hex $([ -f ifs.hex ] && echo ifs.hex) > SHA256SUMS)
echo "Built $VERSION in $DEST"
