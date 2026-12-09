#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Kiln's step glue for the Creator 5 main board (docs/creator5/stepglue.md):
# Klipper's steps to SimpleFOC targets. Builds the glue on the host and runs
# its simulation, with step streams from Klipper's own host code when a
# Klipper checkout is at hand; builds it for the Cortex-M7 and checks
# Klipper's side of it against Klipper's headers and command tables.
#
# usage: tools/test_creator5_stepglue.sh [csv output dir]
#   SimpleFOC: fetched and patched by tools/test_creator5_simplefoc.sh
#     --fetch-only (SIMPLEFOC_SRC= picks another checkout).
#   Klipper: KLIPPER_SRC=, else firmware/builds/klipper-stepgen, made at
#     buildroot/package/klipper/klipper.mk's commit (a local clone of
#     firmware/builds/klipper-mainline when there is one, else GitHub).
#     Without one the simulation makes its own steps and the Klipper checks
#     are skipped.
#   With the arm-none-eabi toolchain (tools/arm_toolchain.sh): the M7
#     build, its size, a soft-float link, the Klipper side compiled; with
#     Python's unicorn and pyelftools (KILN_PYTHON=) the cost per period.
# Exit status: 1 if the simulation's checks or a build fail.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
MOTOR=$REPO/klipper/creator5/motor
SRC=${SIMPLEFOC_SRC:-$REPO/firmware/builds/simplefoc}
OUT=${SIMPLEFOC_OUT:-$SRC/build}
SIMPLEFOC_SRC=$SRC "$REPO/tools/test_creator5_simplefoc.sh" --fetch-only

# Klipper at the host's commit
KLIPPER_VERSION=$(sed -n 's/^KLIPPER_VERSION = //p' "$REPO/buildroot/package/klipper/klipper.mk")
KLIPPER=${KLIPPER_SRC:-$REPO/firmware/builds/klipper-stepgen}
if [ -z "${KLIPPER_SRC:-}" ] && [ ! -d "$KLIPPER/.git" ]; then
    if [ -d "$REPO/firmware/builds/klipper-mainline/.git" ] &&
        git -C "$REPO/firmware/builds/klipper-mainline" cat-file -e "$KLIPPER_VERSION^{commit}" 2>/dev/null; then
        git clone -q --shared "$REPO/firmware/builds/klipper-mainline" "$KLIPPER"
    else
        git clone -q https://github.com/Klipper3d/klipper "$KLIPPER" || rm -rf "$KLIPPER"
    fi
fi
if [ -d "$KLIPPER/.git" ] && [ -z "${KLIPPER_SRC:-}" ]; then
    git -C "$KLIPPER" checkout -q --detach "$KLIPPER_VERSION"
fi
if [ -d "$KLIPPER/klippy/chelper" ]; then
    have=$(git -C "$KLIPPER" rev-parse HEAD 2>/dev/null || echo unknown)
    [ "$have" = "$KLIPPER_VERSION" ] ||
        echo "note: $KLIPPER is at $have, not klipper.mk's $KLIPPER_VERSION"
else
    echo "(no Klipper checkout: the simulation makes its own steps; Klipper checks skipped)"
    KLIPPER=
fi

# SimpleFOC's own two unused-variable warnings (docs/creator5/simplefoc.md, section 3) filtered
quiet() { grep -v 'warning: unused variable\|warning: variable .* set but not used\|^ *[0-9]* | \|^ *| *\^\|In member function\|In file included\|from .*:[0-9]*[,:]$' || true; }
make -s -C "$MOTOR/sim" SIMPLEFOC="$SRC" OUT="$OUT/host" ${KLIPPER:+KLIPPER="$KLIPPER"} \
    "$OUT/host/stepglue_sim" ${KLIPPER:+"$OUT/host/stepgen"} 2>&1 | quiet
[ -x "$OUT/host/stepglue_sim" ] || { echo "FAIL: host build"; exit 1; }

FAIL=0
# shellcheck source=arm_toolchain.sh
. "$REPO/tools/arm_toolchain.sh"
if arm_toolchain_setup; then
    make -s -C "$MOTOR/m7" SIMPLEFOC="$SRC" OUT="$OUT/m7" "$OUT/m7/stepglue.elf" 2>&1 | quiet
    # Klipper builds an M7 soft-float: the glue links that way too
    make -s -C "$MOTOR/m7" SIMPLEFOC="$SRC" OUT="$OUT/m7-softfp" FLOAT_ABI=softfp \
        "$OUT/m7-softfp/stepglue.elf" 2>&1 | quiet
    echo "Cortex-M7 build of the step glue (arm-none-eabi-gcc $(arm-none-eabi-gcc -dumpversion), three motors, stand-in board):"
    arm-none-eabi-size "$OUT/m7/stepglue.elf" "$OUT/m7-softfp/stepglue.elf" | sed 's|/.*/m7|m7|'
    PY=${KILN_PYTHON:-python3}
    if "$PY" -c 'import unicorn, elftools' 2>/dev/null; then
        "$PY" -I "$MOTOR/m7/count_cycles.py" "$OUT/m7/stepglue.elf"
    else
        echo "(no unicorn/pyelftools for $PY: cost not counted; KILN_PYTHON= picks another)"
    fi
    if [ -n "$KLIPPER" ]; then
        # Klipper's side, compiled against Klipper's headers as its build
        # does, and its commands through Klipper's own command table tool
        INC=$OUT/klipper-inc
        mkdir -p "$INC"
        ln -sfn "$KLIPPER/src/generic" "$INC/board"
        printf '#define CONFIG_CLOCK_FREQ 600000000\n' > "$INC/autoconf.h"
        echo "CONFIG_CLOCK_FREQ=600000000" > "$INC/.config"
        if arm-none-eabi-gcc -mcpu=cortex-m7 -mthumb -O2 -std=gnu11 -Wall -Werror \
                -ffunction-sections -fdata-sections -I"$INC" -I"$KLIPPER/src" -I"$MOTOR/stepglue" \
                -DSTEPGLUE_VPIN_BASE=200 -c "$MOTOR/stepglue/stepglue_klipper.c" -o "$INC/stepglue_klipper.o" &&
            arm-none-eabi-objcopy -j .compile_time_request -O binary "$INC/stepglue_klipper.o" "$INC/ctr.bin" &&
            tr '\0' '\n' < "$INC/ctr.bin" | grep -v '^$' > "$INC/ctr.txt" &&
            (cd "$KLIPPER" && python3 scripts/buildcommands.py -d "$INC/dict.json" -k "$INC/.config" \
                "$INC/ctr.txt" "$INC/compile_time.c" > /dev/null) &&
            python3 - "$INC/dict.json" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
cmds = sorted(c for c in d["commands"] if "motor" in c)
assert len(cmds) == 4, cmds
assert any(r.startswith("motor_status ") for r in d["responses"])
assert len([p for p in d["enumerations"]["pin"] if p.startswith("motor")]) == 9
print("Klipper side: compiled against Klipper's headers, its commands in Klipper's dictionary:")
for c in cmds:
    print("  " + c)
EOF
        then :; else
            echo "FAIL: stepglue_klipper.c against Klipper's headers"
            FAIL=1
        fi
    fi
    echo
else
    echo "(no arm-none-eabi toolchain: Cortex-M7 build skipped; see tools/arm_toolchain.sh)"
fi

if [ -n "$KLIPPER" ]; then
    # The Klipper side's timers against a stand-in scheduler that refuses
    # a timer added while it is already on the list
    GLUE=$OUT/host/klipper-glue
    mkdir -p "$GLUE"
    ln -sfn "$KLIPPER/src/generic" "$GLUE/board"
    printf '#define CONFIG_CLOCK_FREQ 600000000\n' > "$GLUE/autoconf.h"
    if gcc -O1 -std=gnu11 -Wall -Werror -I"$GLUE" -I"$KLIPPER/src" -I"$MOTOR/stepglue" \
            -DSTEPGLUE_VPIN_BASE=200 "$MOTOR/sim/test_klipper_glue.c" -o "$GLUE/test_klipper_glue" &&
        "$GLUE/test_klipper_glue"; then :; else
        echo "FAIL: the Klipper side's timers"
        FAIL=1
    fi
    echo
fi

ARGS=()
if [ -n "$KLIPPER" ]; then
    mkdir -p "$OUT/host/steps"
    "$OUT/host/stepgen" "$OUT/host/steps"
    echo
    ARGS+=(--steps "$OUT/host/steps")
fi
if [ $# -gt 0 ]; then
    mkdir -p "$1"
    ARGS+=(--csv "$1")
fi
"$OUT/host/stepglue_sim" "${ARGS[@]}" || FAIL=1
exit $FAIL
