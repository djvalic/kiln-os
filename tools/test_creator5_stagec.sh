#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Stage C of the Creator 5 main board's motor control
# (docs/creator5/stagec.md): the hybrid of open loop and the observer's
# closed loop, through the step glue built with STEPGLUE_STAGEC, in the
# host simulation (handovers, speed limits, identification, robustness to
# parameter errors, stall detection), and its Cortex-M7 build.
#
# usage: tools/test_creator5_stagec.sh [csv output dir]
#   SimpleFOC: fetched and patched by tools/test_creator5_simplefoc.sh
#     --fetch-only (SIMPLEFOC_SRC= picks another checkout).
#   Klipper's own step streams for the stage B moves when a Klipper
#     checkout is at hand (KLIPPER_SRC=, else the one
#     tools/test_creator5_stepglue.sh makes in firmware/builds/klipper-stepgen);
#     without one the simulation makes its own steps.
#   With the arm-none-eabi toolchain (tools/arm_toolchain.sh): the M7 build
#     with stage C and its size; with Python's unicorn and pyelftools
#     (KILN_PYTHON=) the cost per period.
# Exit status: 1 if the simulation's checks or a build fail.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
MOTOR=$REPO/klipper/creator5/motor
SRC=${SIMPLEFOC_SRC:-$REPO/firmware/builds/simplefoc}
OUT=${SIMPLEFOC_OUT:-$SRC/build}
SIMPLEFOC_SRC=$SRC "$REPO/tools/test_creator5_simplefoc.sh" --fetch-only

KLIPPER=${KLIPPER_SRC:-$REPO/firmware/builds/klipper-stepgen}
[ -d "$KLIPPER/klippy/chelper" ] || KLIPPER=

# SimpleFOC's own two unused-variable warnings (docs/creator5/simplefoc.md, section 3) filtered
quiet() { grep -v 'warning: unused variable\|warning: variable .* set but not used\|^ *[0-9]* | \|^ *| *\^\|In member function\|In file included\|from .*:[0-9]*[,:]$' || true; }
make -s -C "$MOTOR/sim" SIMPLEFOC="$SRC" OUT="$OUT/host" ${KLIPPER:+KLIPPER="$KLIPPER"} \
    "$OUT/host/stagec_sim" ${KLIPPER:+"$OUT/host/stepgen"} 2>&1 | quiet
[ -x "$OUT/host/stagec_sim" ] || { echo "FAIL: host build"; exit 1; }

FAIL=0
# shellcheck source=arm_toolchain.sh
. "$REPO/tools/arm_toolchain.sh"
if arm_toolchain_setup; then
    make -s -C "$MOTOR/m7" SIMPLEFOC="$SRC" OUT="$OUT/m7" "$OUT/m7/stagec.elf" "$OUT/m7/stepglue.elf" 2>&1 | quiet
    if [ -f "$OUT/m7/stagec.elf" ]; then
        echo "Cortex-M7 build with stage C (arm-none-eabi-gcc $(arm-none-eabi-gcc -dumpversion), three motors, stand-in board),"
        echo "against the step glue alone:"
        arm-none-eabi-size "$OUT/m7/stagec.elf" "$OUT/m7/stepglue.elf" | sed 's|/.*/m7|m7|'
        PY=${KILN_PYTHON:-python3}
        if "$PY" -c 'import unicorn, elftools' 2>/dev/null; then
            "$PY" -I "$MOTOR/m7/count_cycles.py" "$OUT/m7/stagec.elf"
        else
            echo "(no unicorn/pyelftools for $PY: cost not counted; KILN_PYTHON= picks another)"
        fi
    else
        echo "FAIL: the M7 build with stage C"
        FAIL=1
    fi
    echo
else
    echo "(no arm-none-eabi toolchain: Cortex-M7 build skipped; see tools/arm_toolchain.sh)"
fi

ARGS=()
if [ -n "$KLIPPER" ]; then
    mkdir -p "$OUT/host/steps"
    "$OUT/host/stepgen" "$OUT/host/steps" > /dev/null
    ARGS+=(--steps "$OUT/host/steps")
else
    echo "(no Klipper checkout: the simulation makes its own steps)"
fi
if [ $# -gt 0 ]; then
    mkdir -p "$1"
    ARGS+=(--csv "$1")
fi
"$OUT/host/stagec_sim" "${ARGS[@]}" || FAIL=1
exit $FAIL
