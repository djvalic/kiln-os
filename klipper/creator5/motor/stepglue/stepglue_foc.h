// SPDX-License-Identifier: GPL-3.0-or-later
//
// The step glue's SimpleFOC side (stepglue_foc.cpp): one SimpleFOC
// StepperMotor per channel behind a C interface, so stepglue.c stays C.
// Internal to the glue.
#ifndef KILN_STEPGLUE_FOC_H
#define KILN_STEPGLUE_FOC_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

struct stepglue_foc_params {
    uint8_t pole_pairs;
    uint8_t mode;          // STEPGLUE_MODE_OPEN_LOOP or STEPGLUE_MODE_ANGLE
    uint8_t pwm_delay;     // periods (stepglue_board.pwm_delay)
    float r, l, ke;        // ohm, henry, V s/rad
    float vbus;            // V, the supply the duties are scaled to
    float vlimit;          // V, the highest winding voltage (at most vbus)
    float period;          // s, the control period
    float current_bw;      // Hz, current loop bandwidth
    float (*angle_read)(void); // STEPGLUE_MODE_ANGLE: rotor angle, rad
};

// What one control period hands SimpleFOC
struct stepglue_foc_in {
    float ia, ib;     // phase currents, A
    float angle;      // shaft angle target, rad (open loop: wrapped to one turn)
    float velocity;   // rad/s, the commanded speed
    float current;    // A: the open loop's current; the angle loop's limit
    float vd_ff, vq_ff; // V, feed-forward on the d and q axes
};

// 0, or -1 (channel already in use, SimpleFOC's driver set-up failed)
int stepglue_foc_create(uint8_t ch, const struct stepglue_foc_params *p);
void stepglue_foc_destroy(uint8_t ch);
// initStep() then initFOCStep(): microseconds to wait, 0 when done
uint32_t stepglue_foc_init_step(uint8_t ch);
// 1 ready, 0 not yet, -1 failed
int stepglue_foc_ready(uint8_t ch);
void stepglue_foc_enable(uint8_t ch, int on);
// One period: loopFOC() and move(), which write the PWM duties
void stepglue_foc_run(uint8_t ch, const struct stepglue_foc_in *in);
// The alpha/beta voltages the last stepglue_foc_run() set, V
void stepglue_foc_voltage(uint8_t ch, float *ua, float *ub);

// Calls of SimpleFOC's blocking delay (none expected: the glue only uses
// the stepped init), for the tests
extern uint32_t stepglue_foc_blocking_calls;
// Called on a C++ runtime error (pure virtual call): implemented by stepglue.c
void stepglue_foc_panic(void);

#ifdef __cplusplus
}
#endif

#endif // KILN_STEPGLUE_FOC_H
