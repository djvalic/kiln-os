// SPDX-License-Identifier: GPL-3.0-or-later
//
// A stand-in backend (shim/simplefoc_platform.h) for the Cortex-M7 loop
// build: time is a counter the caller advances, PWM writes are stored. In
// C, as Klipper's backend will be.
#include "simplefoc_platform.h"
#include "foc_loop.h"

uint32_t simplefoc_platform_micros(void)
{
    return foc_m7_in.time_us;
}

void simplefoc_platform_delay_us(uint32_t us)
{
    foc_m7_in.time_us += us;
}

void simplefoc_platform_write(const char *buf, size_t len)
{
    (void)buf;
    (void)len;
}

static int pwm_next;

void *simplefoc_platform_pwm4_configure(long pwm_frequency, const int pins[4])
{
    (void)pwm_frequency;
    (void)pins;
    if (pwm_next >= FOC_M7_AXES)
        return (void *)-1;
    return foc_m7_in.duty[pwm_next++];
}

void simplefoc_platform_pwm4_write(void *handle, const float duty[4])
{
    float *d = handle;
    for (int i = 0; i < 4; i++)
        d[i] = duty[i];
}

void simplefoc_platform_digital_write(int pin, int value)
{
    (void)pin;
    (void)value;
}
