// SPDX-License-Identifier: GPL-3.0-or-later
//
// What SimpleFOC needs from a C++ runtime in a firmware linked without
// libstdc++ (Klipper links -nostdlib -lgcc -lc_nano; docs/creator5/
// simplefoc.md, section 4). Not linked on the host, where libstdc++ has
// them.
#include <stddef.h>

#include "stepglue_foc.h"

// A pure virtual call can't happen with SimpleFOC's classes as the glue
// uses them; if it does, the motors go off and Klipper shuts down.
extern "C" void __cxa_pure_virtual(void)
{
    stepglue_foc_panic();
    for (;;)
        ;
}

// Named by the virtual destructors' vtables; nothing is ever deleted
void operator delete(void *) noexcept {}
void operator delete(void *, size_t) noexcept {}
