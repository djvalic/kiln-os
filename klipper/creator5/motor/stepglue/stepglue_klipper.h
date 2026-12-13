// SPDX-License-Identifier: GPL-3.0-or-later
//
// What the GD32H7 chip layer calls in Kiln's step glue's Klipper side
// (stepglue_klipper.c; docs/creator5/stepglue.md, "Hardware interface").
#ifndef KILN_STEPGLUE_KLIPPER_H
#define KILN_STEPGLUE_KLIPPER_H

#include <stdint.h>

// The chip layer defines STEPGLUE_VPIN_BASE, the first of nine pin numbers
// past its real GPIOs: motor<ch>_step, _dir, _enable at
// STEPGLUE_VPIN_BASE + 3 * ch + 0, 1, 2.
#ifndef STEPGLUE_VPIN_BASE
#error "the chip layer defines STEPGLUE_VPIN_BASE"
#endif

// gpio_out_setup() and gpio_out_write() on a virtual pin
void stepglue_vpin_write(uint32_t vpin, uint8_t val);
// gpio_out_toggle() and gpio_out_toggle_noirq() on a virtual pin (Klipper's
// stepper code steps on both edges: one toggle, one step)
void stepglue_vpin_toggle(uint32_t vpin);

#endif
