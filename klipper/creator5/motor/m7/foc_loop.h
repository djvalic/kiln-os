// SPDX-License-Identifier: GPL-3.0-or-later
// The Cortex-M7 loop build's interface (foc_loop.cpp, count_cycles.py).
#ifndef KILN_FOC_M7_LOOP_H
#define KILN_FOC_M7_LOOP_H

#include <stdint.h>

#define FOC_M7_AXES 3

// foc_m7_init() flags
#define FOC_M7_OBSERVER 1 // MXLEMMING observer as the sensor (else the angle input)
#define FOC_M7_FIXED_TS 2 // fixed Ts on every controller, motion loops at 1/4 rate

struct FocM7Inputs {
    float ia[FOC_M7_AXES], ib[FOC_M7_AXES]; // phase currents, A
    float angle[FOC_M7_AXES];               // shaft angle, rad
    uint32_t time_us;                       // the backend's clock
    float duty[FOC_M7_AXES][4];             // last PWM write
};

#ifdef __cplusplus
extern "C" {
#endif
extern struct FocM7Inputs foc_m7_in;
void foc_m7_init(int flags);
void foc_m7_step(int axis, float target);
#ifdef __cplusplus
}
#endif

#endif
