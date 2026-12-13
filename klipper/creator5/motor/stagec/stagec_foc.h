// SPDX-License-Identifier: GPL-3.0-or-later
//
// Stage C's SimpleFOC side (stagec_foc.cpp): per channel a StepperMotor in
// torque mode with foc_current, its current loop in a frame stagec.c picks
// every period, and the MXLEMMING flux observer (Arduino-FOC-drivers, with
// Kiln's MIT patches) on the same motor. A C interface, so stagec.c stays
// C. Internal to stage C (docs/creator5/stagec.md).
#ifndef KILN_STAGEC_FOC_H
#define KILN_STAGEC_FOC_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

struct stagec_foc_params {
    uint8_t pole_pairs;
    uint8_t pwm_delay;  // periods
    float r, l, ke;     // ohm, henry, V s/rad
    float vdt;          // V, the driver's dead-time loss the observer subtracts
    float vbus;         // V, the supply the duties are scaled to
    float vlimit;       // V, the highest winding voltage (at most vbus)
    float period;       // s
    float current_bw;   // Hz
    float flux_gain;    // 1/s, the observer's flux correction (drivers 0004)
};

// The observer's result for this period's sample
struct stagec_obs {
    float angle;          // electrical, 0..2 pi
    float flux_a, flux_b; // Wb
    float ua, ub;         // V, the voltage applied during the period that just ended
};

// What the current loop does this period
struct stagec_foc_in {
    float frame;          // electrical angle of the current loop's d axis, 0..2 pi
    float id, iq;         // A, set points in that frame
    float vd_ff, vq_ff;   // V, feed-forward in that frame
    float i_limit;        // A, the q set point's limit
    float vlim_q_min;     // the q axis' least share of the voltage limit (Arduino-FOC 0003)
};

struct stagec_foc_out {
    float id, iq;         // A, measured in the frame (SimpleFOC's filtered values)
    float vd, vq;         // V, commanded in the frame (after the limits)
};

int stagec_foc_create(uint8_t ch, const struct stagec_foc_params *p);
void stagec_foc_destroy(uint8_t ch);
uint32_t stagec_foc_init_step(uint8_t ch);
int stagec_foc_ready(uint8_t ch);
void stagec_foc_enable(uint8_t ch, int on);
// First in each period: hand over the sample, update the observer
void stagec_foc_observe(uint8_t ch, float ia, float ib, struct stagec_obs *o);
// Then: the current loop in the given frame (writes the PWM duties)
void stagec_foc_run(uint8_t ch, const struct stagec_foc_in *in, struct stagec_foc_out *out);
// The estimators' results: the motor's and the observer's parameters
void stagec_foc_set_params(uint8_t ch, float r, float l, float ke, float vdt, float flux_gain);
// Put the observer's flux estimate at an angle (the commanded position at rest)
void stagec_foc_set_flux(uint8_t ch, float angle, float ia, float ib);

#ifdef __cplusplus
}
#endif

#endif // KILN_STAGEC_FOC_H
