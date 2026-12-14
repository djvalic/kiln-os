// SPDX-License-Identifier: GPL-3.0-or-later
//
// A stand-in board for the Cortex-M7 build of the step glue
// (stepglue/stepglue_hw.h): three channels as on the Creator 5 main board,
// the clock and the phase currents in memory the caller (count_cycles.py)
// writes, PWM writes stored. In C, as the GD32H7 board layer will be.
#include <string.h>

#include "stepglue.h"
#if STEPGLUE_STAGEC
#include "stagec.h"
#endif

STEPGLUE_VISIBLE const struct stepglue_board stepglue_board = {
    .channels = 3,
    .clock_freq = 600000000u,
    .control_hz = 20000,
    .pwm_delay = 1,
    .vbus_mv = 24000,
    // X, Y 2.0 A; Z 1.5 A (mainboard-firmware.md, 6.2)
    .max_run_ma = {2000, 2000, 1500},
    .trip_ma = {2500, 2500, 2000},
    .vlimit_mv = 21600, // as the board's (creator5_motor.c)
};

struct sg_m7_inputs {
    uint32_t clock;
    float ia[3], ib[3];
    float angle[3]; // rotor angle (angle mode)
    float duty[3][4];
    uint8_t on[3];
};
STEPGLUE_VISIBLE struct sg_m7_inputs sg_m7_in;

STEPGLUE_VISIBLE uint32_t stepglue_hw_clock(void)
{
    return sg_m7_in.clock;
}

STEPGLUE_VISIBLE int stepglue_hw_pwm_setup(uint8_t ch)
{
    return ch < 3 ? 0 : -1;
}

STEPGLUE_VISIBLE void stepglue_hw_pwm_write(uint8_t ch, const float duty[4])
{
    memcpy(sg_m7_in.duty[ch], duty, sizeof(sg_m7_in.duty[ch]));
}

void stepglue_hw_pwm_on(uint8_t ch)
{
    sg_m7_in.on[ch] = 1;
}

void stepglue_hw_pwm_off(uint8_t ch)
{
    sg_m7_in.on[ch] = 0;
}

int stepglue_hw_sense(uint8_t ch, float *ia, float *ib)
{
    *ia = sg_m7_in.ia[ch];
    *ib = sg_m7_in.ib[ch];
    return 0;
}

static float angle0(void) { return sg_m7_in.angle[0]; }
static float angle1(void) { return sg_m7_in.angle[1]; }
static float angle2(void) { return sg_m7_in.angle[2]; }

// The entry points count_cycles.py calls (visible: this file is compiled
// as Klipper compiles its C, -flto -fwhole-program)

// One period: what the board's ADC interrupt does
STEPGLUE_VISIBLE void sg_m7_period(uint32_t sample_clock)
{
    stepglue_control(sample_clock);
}

// One step on a channel: what Klipper's step timer does
STEPGLUE_VISIBLE void sg_m7_step(uint8_t ch, uint32_t clock)
{
    stepglue_pin_step(ch, clock);
}

// The rest of what Klipper's side calls (stepglue_klipper.c), so the size
// counts it: the supervisor timer, the status query, dir and enable pins
STEPGLUE_VISIBLE uint8_t sg_m7_supervise(uint32_t now, uint8_t ch, struct stepglue_status *st)
{
    stepglue_pin_dir(ch, now & 1);
    stepglue_pin_enable(ch, 1);
    stepglue_get_status(ch, st);
    if (stepglue_check(now))
        stepglue_stop_all();
    return stepglue_fault();
}

// Configure the three motors as the Creator 5's (stock X/Y values, 16
// microsteps), run SimpleFOC's stepped start-up, enable. Returns 0, or the
// first channel that failed + 1.
STEPGLUE_VISIBLE int sg_m7_setup(int mode)
{
    static float (*const angle[3])(void) = {angle0, angle1, angle2};
    stepglue_reset();
    for (uint8_t ch = 0; ch < 3; ch++) {
        struct stepglue_config cfg = {16, 50, 1700, 2600, 172900,
                                      mode == STEPGLUE_MODE_ANGLE ? 0 : 75};
        if (stepglue_configure(ch, &cfg) || stepglue_set_current(ch, 1200, 600, 500))
            return ch + 1;
        stepglue_set_angle_sensor(ch, angle[ch]);
        if (stepglue_set_mode(ch, (uint8_t)mode))
            return ch + 1;
        uint32_t w;
        while ((w = stepglue_init_step(ch)))
            sg_m7_in.clock += w * 600u;
        stepglue_pin_enable(ch, 1);
    }
    return 0;
}

#if STEPGLUE_STAGEC
// Stage C (mode STEPGLUE_MODE_HYBRID) in closed loop whatever the speed, for
// the cost count: the stand-in's currents don't make the observer confident
STEPGLUE_VISIBLE void sg_m7_stagec_closed(int on)
{
    for (uint8_t ch = 0; ch < 3; ch++) {
        struct stagec_config cfg;
        stagec_default_config(&cfg);
        cfg.test_closed = (uint8_t)on;
        cfg.stall_fault = 0; // the stand-in rotor doesn't follow
        stagec_set_config(ch, &cfg);
    }
}
#endif
