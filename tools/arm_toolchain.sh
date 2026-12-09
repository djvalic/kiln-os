# SPDX-License-Identifier: GPL-3.0-or-later
#
# Find the arm-none-eabi toolchain for the boards' firmware. Sourced by
# tools/build_mcu.sh (AD5X and Creator 5 boards) and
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

# arm_toolchain_cxx: returns 0 when arm-none-eabi-g++ finds the C++
# standard headers (<new>, <cmath>: the Creator 5 main board's motor
# control, stage B), else says which package is missing and returns 1.
# The Arm GNU toolchain has them; Debian and Ubuntu's gcc-arm-none-eabi
# needs libstdc++-arm-none-eabi-newlib as well.
arm_toolchain_cxx() {
    if printf '#include <new>\n#include <cmath>\n' |
        arm-none-eabi-g++ -mcpu=cortex-m7 -mthumb -fsyntax-only -x c++ - 2>/dev/null; then
        return 0
    fi
    echo "arm-none-eabi-g++ has no C++ standard headers (<new>, <cmath>);" \
        "Debian, Ubuntu: apt install libstdc++-arm-none-eabi-newlib" >&2
    return 1
}
