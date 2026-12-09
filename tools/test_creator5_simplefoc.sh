#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Build SimpleFOC (pinned, plus Kiln's MIT patches) without the Arduino
# core, on Kiln's shim, and run the two-phase hybrid stepper simulation
# (docs/creator5/simplefoc.md).
#
# usage: tools/test_creator5_simplefoc.sh [--fetch-only] [csv output dir]
#   SimpleFOC is fetched into firmware/builds/simplefoc/ (not in git).
#   --fetch-only: fetch and patch, nothing else (tools/test_creator5_stepglue.sh).
#   Then runs tools/test_creator5_stepglue.sh (the step glue on SimpleFOC;
#   STEPGLUE=0 skips it).
#   With the arm-none-eabi toolchain (found as tools/arm_toolchain.sh
#   says) the library and the loop are also built for the Cortex-M7 (the
#   GD32H7's core) and their size printed; with Python's unicorn and
#   pyelftools (KILN_PYTHON= picks the interpreter) also the instructions
#   one control period executes.
# Exit status: 1 if the simulation (an ideal-sensor scenario missing its
# limit) or the step glue's test fails.
set -euo pipefail

FETCH_ONLY=0
if [ "${1:-}" = --fetch-only ]; then
    FETCH_ONLY=1
    shift
fi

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
[ "$FETCH_ONLY" = 0 ] || exit 0

SIM=$REPO/klipper/creator5/motor/sim
make -s -C "$SIM" SIMPLEFOC="$SRC" OUT="$OUT/host"

# shellcheck source=arm_toolchain.sh
. "$REPO/tools/arm_toolchain.sh"
if arm_toolchain_setup; then
    # The library, the shim and the per-motor loop (m7/foc_loop.cpp) for the
    # Cortex-M7 (the GD32H7's core): proves the MCU build, gives the code
    # size and, with Unicorn, the instructions per control period.
    make -s -C "$REPO/klipper/creator5/motor/m7" SIMPLEFOC="$SRC" OUT="$OUT/m7" 2>&1 \
        | grep -v 'warning: unused variable\|warning: variable .* set but not used\|^ *[0-9]* | \|^ *| *\^\|In member function' || true
    echo "Cortex-M7 build (arm-none-eabi-g++ $(arm-none-eabi-g++ -dumpversion), three motors):"
    arm-none-eabi-size "$OUT/m7/foc_loop.elf" | sed 's|/.*/||'
    PY=${KILN_PYTHON:-python3}
    if "$PY" -c 'import unicorn, elftools' 2>/dev/null; then
        "$PY" -I "$REPO/klipper/creator5/motor/m7/count_cycles.py" "$OUT/m7/foc_loop.elf"
    else
        echo "(no unicorn/pyelftools for $PY: loop cost not counted; KILN_PYTHON= picks another)"
    fi
    echo
else
    echo "(no arm-none-eabi toolchain: Cortex-M7 build skipped; see tools/arm_toolchain.sh)"
fi

ARGS=()
if [ $# -gt 0 ]; then
    mkdir -p "$1"
    ARGS=("$1")
fi
FAIL=0
"$OUT/host/simplefoc_sim" "${ARGS[@]}" || FAIL=1

if [ "${STEPGLUE:-1}" != 0 ]; then
    echo
    echo "== the step glue (tools/test_creator5_stepglue.sh) =="
    SIMPLEFOC_SRC=$SRC SIMPLEFOC_OUT=$OUT "$REPO/tools/test_creator5_stepglue.sh" "${ARGS[@]}" || FAIL=1
fi
exit $FAIL
