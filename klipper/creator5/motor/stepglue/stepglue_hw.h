// SPDX-License-Identifier: GPL-3.0-or-later
//
// The hardware interface of Kiln's step glue (docs/creator5/stepglue.md,
// "Hardware interface"): what the glue needs from the power stage driver
// (layer 1 of docs/creator5/mainboard-firmware.md, section 4.3), and the
// one call the driver makes into the glue.
//
// Implemented by the GD32H7 board layer in Klipper's firmware, by the host
// simulation (sim/stepglue_sim.cpp) and by a stand-in for the Cortex-M7
// size and cost build (m7/stepglue_m7.c). Plain C.
#ifndef KILN_STEPGLUE_HW_H
#define KILN_STEPGLUE_HW_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define STEPGLUE_MAX_CHANNELS 3

// Klipper compiles its C with -flto -fwhole-program and no linker plugin:
// a C symbol used only from the C++ objects (stepglue_foc.cpp, outside the
// LTO unit) would be dropped. Everything stepglue_foc.cpp and
// stepglue_cxxrt.cpp reach in C carries this (Klipper's __visible).
#define STEPGLUE_VISIBLE __attribute__((externally_visible))

// The control path runs from RAM in the firmware (Klipper copies
// .ramfunc sections there at boot): from the GD32H7's flash, its first
// run after a while fetched every instruction anew and took 180 us of the
// 50 us period (docs/creator5/stepglue.md section 11). Host builds: no
// effect.
#if defined(__arm__) && defined(STEPGLUE_VPIN_BASE)
#define STEPGLUE_RAM __attribute__((section(".ramfunc.stepglue")))
#else
#define STEPGLUE_RAM
#endif

// What the board is. Constant data, provided by the board layer
// (STEPGLUE_VISIBLE, as are stepglue_hw_clock(), _pwm_setup() and
// _pwm_write(), which SimpleFOC's side calls).
struct stepglue_board {
    uint8_t channels;           // power stages, at most STEPGLUE_MAX_CHANNELS
    uint32_t clock_freq;        // Hz of stepglue_hw_clock() (Klipper's CONFIG_CLOCK_FREQ)
    uint32_t control_hz;        // stepglue_control() calls per second (the PWM rate)
    uint8_t pwm_delay;          // periods from stepglue_control() to its duty taking effect
    uint16_t vbus_mv;           // motor supply
    // Per channel: the highest run current the glue accepts, and the
    // absolute trip level the supervisor never goes above (mA, peak phase
    // current)
    uint16_t max_run_ma[STEPGLUE_MAX_CHANNELS];
    uint16_t trip_ma[STEPGLUE_MAX_CHANNELS];
    // The highest winding voltage the board's drive scheme makes, if
    // below vbus_mv (0: vbus_mv). Duties stay scaled to vbus_mv.
    uint16_t vlimit_mv;
};
extern const struct stepglue_board stepglue_board;

// Klipper's clock (timer_read_time()), wrapping at 2^32.
uint32_t stepglue_hw_clock(void);

// Set channel ch's four PWM outputs up, left in the safe state. Returns 0,
// or -1 for a channel the board doesn't have.
int stepglue_hw_pwm_setup(uint8_t ch);
// Duty cycles 0..1 in the order 1A, 1B, 2A, 2B, as SimpleFOC's
// StepperDriver4PWM gives them: phase A's voltage is (1B - 1A) x Vbus,
// one of the two always 0. The board decides how its bridges make that
// voltage (the Creator 5's: stepglue.md section 11). Taken
// at the next PWM period (preloaded); ignored while the channel is off.
void stepglue_hw_pwm_write(uint8_t ch, const float duty[4]);
// Hand the outputs to the timer, duties at 0.5 (no voltage across the
// windings) until the next write.
void stepglue_hw_pwm_on(uint8_t ch);
// The safe state for one channel, now: no current can be driven. Registers
// only (no locks, no RAM state), callable from any context, idempotent.
void stepglue_hw_pwm_off(uint8_t ch);

// The phase currents sampled for this period, in amps, offsets removed.
// Returns 0, or nonzero if the sample is not valid (an ADC at a rail, the
// conversion missing): a current sense fault.
int stepglue_hw_sense(uint8_t ch, float *ia, float *ib);

// Called by the board, not the glue: once per PWM period from the ADC
// end-of-conversion interrupt, after every channel's currents are sampled.
// sample_clock: stepglue_hw_clock() at the sampling instant.
void stepglue_control(uint32_t sample_clock);


#ifdef __cplusplus
}
#endif

#endif // KILN_STEPGLUE_HW_H
