# SPDX-License-Identifier: GPL-3.0-or-later
#
# Find the arm-none-eabi toolchain for the boards' firmware. Sourced by
# tools/build_mcu.sh (AD5X and Creator 5 small boards) and
# tools/test_creator5_simplefoc.sh (the Creator 5 main board's motor
# control), so both build with the same compiler.
#
# arm_toolchain_setup: puts the toolchain's bin/ first on PATH and returns
# 0, or returns 1 if none is found. Looked for, in order:
#   $KILN_ARM_TOOLCHAIN/bin   (a toolchain directory, if set)
#   arm-none-eabi-gcc on PATH (the distribution's package)
#   ~/.local/arm-toolchain/bin (an unpacked Arm GNU toolchain)
arm_toolchain_setup() {
    local dir
    if [ -n "${KILN_ARM_TOOLCHAIN:-}" ]; then
        dir=$KILN_ARM_TOOLCHAIN/bin
        if [ ! -x "$dir/arm-none-eabi-gcc" ]; then
            echo "KILN_ARM_TOOLCHAIN: no $dir/arm-none-eabi-gcc" >&2
            return 1
        fi
    elif command -v arm-none-eabi-gcc >/dev/null; then
        return 0
    elif [ -x "$HOME/.local/arm-toolchain/bin/arm-none-eabi-gcc" ]; then
        dir=$HOME/.local/arm-toolchain/bin
    else
        return 1
    fi
    PATH=$dir:$PATH
    export PATH
}
