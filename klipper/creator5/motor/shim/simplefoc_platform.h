// SPDX-License-Identifier: GPL-3.0-or-later
//
// The backend Kiln's SimpleFOC shim runs on (docs/creator5/simplefoc.md).
//
// arduino_shim.cpp implements the Arduino functions and SimpleFOC's
// hardware API (drivers/hardware_api.h) on these hooks. One backend is
// linked: the host simulation's (klipper/creator5/motor/sim/) today, the
// GD32H7 one inside Klipper's firmware later. Plain C, so Klipper's C code
// can provide them.
#ifndef KILN_SIMPLEFOC_PLATFORM_H
#define KILN_SIMPLEFOC_PLATFORM_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Microseconds since start, wrapping at 2^32 as on the MCU.
uint32_t simplefoc_platform_micros(void);
// Block (or, in the simulation, advance time) for us microseconds.
// SimpleFOC blocks only in init(), initFOC() and characteriseMotor();
// Kiln's glue doesn't call those from Klipper's tasks (see the doc).
void simplefoc_platform_delay_us(uint32_t us);
// Debug and monitor text.
void simplefoc_platform_write(const char *buf, size_t len);

// Four PWM outputs of one two-phase power stage (StepperDriver4PWM).
// configure returns an opaque handle, or (void *)-1 on failure; write
// takes duty cycles 0..1 in the order 1A, 1B, 2A, 2B.
void *simplefoc_platform_pwm4_configure(long pwm_frequency, const int pins[4]);
void simplefoc_platform_pwm4_write(void *handle, const float duty[4]);

// Enable pins (StepperDriver4PWM's en1/en2); may do nothing.
void simplefoc_platform_digital_write(int pin, int value);

#ifdef __cplusplus
}
#endif

#endif // KILN_SIMPLEFOC_PLATFORM_H
