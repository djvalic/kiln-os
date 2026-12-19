#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Fetch SimpleFOC at the pinned commits and apply Kiln's MIT patches
# (klipper/mcu-deps/simplefoc, docs/creator5/simplefoc.md). Used by
# tools/build_mcu.sh for the Creator 5 main board's motor control, and by
# hand to build the simulations in klipper/creator5/motor/sim/.
#
# usage: tools/fetch_simplefoc.sh
#   SimpleFOC goes to firmware/builds/simplefoc/ (not in git);
#   SIMPLEFOC_SRC= picks another directory. Running it again checks the
#   pinned commits out again and re-applies the patches.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DEPS=$REPO/klipper/mcu-deps/simplefoc
# shellcheck source=../klipper/mcu-deps/simplefoc/simplefoc.pins
. "$DEPS/simplefoc.pins"
SRC=${SIMPLEFOC_SRC:-$REPO/firmware/builds/simplefoc}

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
echo "SimpleFOC, pinned and patched: $SRC"
