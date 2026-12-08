#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Build SimpleFOC (pinned, plus Kiln's MIT patches) without the Arduino
# core, on Kiln's shim, and run the two-phase hybrid stepper simulation
# (docs/creator5/simplefoc.md).
#
# usage: tools/test_creator5_simplefoc.sh [csv output dir]
#   SimpleFOC is fetched into firmware/builds/simplefoc/ (not in git).
#   With arm-none-eabi-g++ on the PATH the library is also built for the
#   Cortex-M7 (the GD32H7's core) and its size and loop code printed.
# Exit status: the simulation's (1 if an ideal-sensor scenario misses its
# limit).
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DEPS=$REPO/klipper/mcu-deps/simplefoc
# shellcheck source=../klipper/mcu-deps/simplefoc/simplefoc.pins
. "$DEPS/simplefoc.pins"
SRC=${SIMPLEFOC_SRC:-$REPO/firmware/builds/simplefoc}
OUT=${SIMPLEFOC_OUT:-$SRC/build}

fetch() { # name url rev
    local dir=$SRC/$1
    if [ ! -d "$dir/.git" ]; then
        git clone -q "$2" "$dir"
    fi
    git -C "$dir" cat-file -e "$3^{commit}" 2>/dev/null || git -C "$dir" fetch -q origin
    git -C "$dir" checkout -q --detach "$3"
    # Kiln's MIT patches, as commits with fixed committer data
    for p in "$DEPS/patches/$1"/*.patch; do
        [ -e "$p" ] || continue
        GIT_COMMITTER_NAME=kiln GIT_COMMITTER_EMAIL=kiln@localhost \
        GIT_COMMITTER_DATE="2026-12-08T00:00:00Z" \
            git -C "$dir" am -q --committer-date-is-author-date "$p"
    done
}

mkdir -p "$SRC"
fetch Arduino-FOC "$ARDUINO_FOC_URL" "$ARDUINO_FOC_REV"
fetch Arduino-FOC-drivers "$ARDUINO_FOC_DRIVERS_URL" "$ARDUINO_FOC_DRIVERS_REV"

SIM=$REPO/klipper/creator5/motor/sim
make -s -C "$SIM" SIMPLEFOC="$SRC" OUT="$OUT/host"

if command -v arm-none-eabi-g++ >/dev/null; then
    # The library only (no simulation): proves the MCU build and gives the
    # code size. Hard float on the M7's double-precision FPU.
    make -s -C "$SIM" SIMPLEFOC="$SRC" OUT="$OUT/m7" CXX=arm-none-eabi-g++ \
        CXXFLAGS="-O2 -g -mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16 -mfloat-abi=hard -ffunction-sections -fdata-sections" \
        "$OUT/m7/libsimplefoc.a"
    echo "Cortex-M7 build (arm-none-eabi-g++ $(arm-none-eabi-g++ -dumpversion)):"
    arm-none-eabi-size -t "$OUT/m7/libsimplefoc.a" | tail -1
fi

ARGS=()
if [ $# -gt 0 ]; then
    mkdir -p "$1"
    ARGS=("$1")
fi
"$OUT/host/simplefoc_sim" "${ARGS[@]}"
