// SPDX-License-Identifier: GPL-3.0-or-later
//
// Kiln's step glue: Klipper's step stream to SimpleFOC targets on the
// Creator 5 main board (docs/creator5/stepglue.md). Plain C, no Klipper
// headers: Klipper's command layer (stepglue_klipper.c), the host
// simulation and the Cortex-M7 build all call this.
//
// Contexts:
//   stepglue_pin_*()       Klipper's step timer (the virtual step, dir and
//                          enable pins), any priority below the control
//                          interrupt
//   stepglue_control()     the board's ADC interrupt, every PWM period
//                          (stepglue_hw.h)
//   everything else        Klipper's command and task context
#ifndef KILN_STEPGLUE_H
#define KILN_STEPGLUE_H

#include <stdint.h>

#include "stepglue_hw.h"

#ifdef __cplusplus
extern "C" {
#endif

enum stepglue_mode {
    STEPGLUE_MODE_OFF = 0,       // never energized
    STEPGLUE_MODE_OPEN_LOOP = 1, // stage B: current vector at the commanded angle
    STEPGLUE_MODE_ANGLE = 2,     // angle loop on a rotor angle sensor (simulation
                                 // only until stage C provides one)
    STEPGLUE_MODE_HYBRID = 3,    // stage C: open loop at low speed, the observer's
                                 // closed loop above (../stagec/; refused unless
                                 // built with STEPGLUE_STAGEC)
    STEPGLUE_MODE_COUNT
};

// Faults: the first one is latched, every channel goes to the safe state
// at once and Klipper's command layer turns it into a shutdown.
enum stepglue_fault {
    STEPGLUE_FAULT_NONE = 0,
    STEPGLUE_FAULT_OVERCURRENT,   // a phase above the trip level
    STEPGLUE_FAULT_SENSE,         // current sample not valid
    STEPGLUE_FAULT_OVERRUN,       // control period missed or too late
    STEPGLUE_FAULT_STEP_OVERFLOW, // steps faster than the control loop consumes
    STEPGLUE_FAULT_STEP_RATE,     // two steps closer than any real move makes
    STEPGLUE_FAULT_FOC,           // SimpleFOC refused (init failed)
    STEPGLUE_FAULT_STALL,         // stage C: the rotor stopped following (stagec.h)
    STEPGLUE_FAULT_COUNT
};

// Configuration errors (returned by the set-up calls; Klipper's command
// layer makes each a shutdown at config time)
enum stepglue_error {
    STEPGLUE_OK = 0,
    STEPGLUE_E_CHANNEL,    // no such channel, or already configured
    STEPGLUE_E_PARAM,      // a value outside its range
    STEPGLUE_E_CURRENT,    // run current above the board's limit, hold above run
    STEPGLUE_E_STATE,      // not configured, or not allowed in this state
};

struct stepglue_config {
    uint16_t microsteps;      // per full step, 1..256, a power of two
    uint8_t pole_pairs;       // 50 for a 1.8 degree hybrid stepper
    uint32_t r_mohm;          // winding resistance
    uint32_t l_uh;            // winding inductance
    uint32_t ke_uvs;          // back-EMF constant (= torque constant), uV s/rad
    // Where on the step path each period aims, against the sampling
    // instant: > 0 ahead (extrapolated past the last step, makes up for the
    // PWM and current loop delay), < 0 behind (interpolated between known
    // steps, the motor that much late)
    int16_t lead_us;
};
#define STEPGLUE_MIN_LEAD_US (-2000)
#define STEPGLUE_MAX_LEAD_US 500

// Status flags
#define STEPGLUE_ST_CONFIGURED 0x01
#define STEPGLUE_ST_READY      0x02 // SimpleFOC initialized
#define STEPGLUE_ST_ENABLED    0x04 // energized
#define STEPGLUE_ST_HOLD       0x08 // at hold current
#define STEPGLUE_ST_FAULT      0x80

struct stepglue_status {
    uint8_t flags;
    uint8_t fault;         // the latched fault (shared by all channels)
    int32_t position;      // steps counted from the step pin
    uint16_t peak_ma;      // highest phase current since the last query
    uint32_t loop_ticks;   // longest stepglue_control() since the last query,
                           // all channels, in clock ticks
    uint16_t extrapolated; // periods without the next step known, since the last query
    uint16_t saturated;    // periods the feed-forward alone asked for more than the bus voltage
};

// Set-up (command context). In this order: config, current, mode, then
// init_step() until it returns 0.
int stepglue_configure(uint8_t ch, const struct stepglue_config *c);
int stepglue_set_current(uint8_t ch, uint16_t run_ma, uint16_t hold_ma, uint16_t hold_delay_ms);
int stepglue_set_mode(uint8_t ch, uint8_t mode);
// The current sense's offset while the bridge switches (mA, within the
// learning's +-200), known from elsewhere: the hybrid then needn't learn it
// in open loop before closing the loop (any time; learning goes on)
int stepglue_set_sense_offset(uint8_t ch, int16_t a_ma, int16_t b_ma);
// Learning the sense offset on (1, the default) or off (0: the offset set
// stays, as calibrated from the vibration it leaves; stepglue.md, section 12)
int stepglue_learn_sense_offset(uint8_t ch, uint8_t on);
// The sense offset in use (mA) and how much of the learning's time
// constant is behind it (ms, OFS_TAU_S at most)
int stepglue_get_sense_offset(uint8_t ch, int16_t *a_ma, int16_t *b_ma, uint16_t *learned_ms);
// Ripple correction, open loop only: harmonic k (1..STEPGLUE_RIPPLE_K) of
// the commanded electrical angle th adds cos_c cos(k th) + sin_c sin(k th)
// to it, in 1e-4 rad electrical (within +-3000); all 0 (the default): off.
// Per direction of the commanded motion (dir: STEPGLUE_RIP_FWD, the
// position counting up, STEPGLUE_RIP_REV, or STEPGLUE_RIP_BOTH); below
// a few Hz electrical the two blend, at rest their mean.
#define STEPGLUE_RIPPLE_K 8
#define STEPGLUE_RIP_FWD 0
#define STEPGLUE_RIP_REV 1
#define STEPGLUE_RIP_BOTH 2
int stepglue_set_ripple(uint8_t ch, uint8_t k, uint8_t dir, int16_t cos_c, int16_t sin_c);
// Harmonic k by speed instead: knot i (0.. STEPGLUE_RIPPLE_KNOTS - 1) at
// hz, the electrical frequency, interpolated in between and held beyond
// the first and last. Knot 0 starts a new schedule; each next one must
// follow on at a higher hz (both directions: knot i of both). Setting a
// constant drops that direction's schedule, a schedule replaces its constant
#define STEPGLUE_RIPPLE_KNOTS 6
int stepglue_set_ripple_knot(uint8_t ch, uint8_t k, uint8_t dir, uint8_t i, uint16_t hz,
                             int16_t cos_c, int16_t sin_c);
// SimpleFOC's start-up in steps: returns microseconds to wait before the
// next call, 0 when done (then STEPGLUE_ST_READY or a fault).
uint32_t stepglue_init_step(uint8_t ch);

// The virtual pins. Each step pin toggle is one step (Klipper's "step on
// both edges"); dir: 1 counts up; enable: 1 energizes (when the mode isn't
// off and SimpleFOC is ready).
// clock: the step's scheduled time (stepglue_hw_clock() ticks), not the
// time it runs
void stepglue_pin_step(uint8_t ch, uint32_t clock);
void stepglue_pin_dir(uint8_t ch, uint8_t value);
void stepglue_pin_enable(uint8_t ch, uint8_t value);

// Supervisor, from a Klipper timer: a fault if the control interrupt has
// not run for two periods. Returns the latched fault.
uint8_t stepglue_check(uint32_t now);
// The latched fault, STEPGLUE_FAULT_NONE if none.
uint8_t stepglue_fault(void);
// Which check raised STEPGLUE_FAULT_OVERRUN
enum {
    STEPGLUE_OVERRUN_NONE = 0,
    STEPGLUE_OVERRUN_SILENT, // the 1 ms check: no control period for 2 periods
    STEPGLUE_OVERRUN_NEVER,  // the control interrupt never started
    STEPGLUE_OVERRUN_GAP,    // a period's sample later than 1.5 periods after the last
    STEPGLUE_OVERRUN_EARLY,  // ... or earlier than half a period
    STEPGLUE_OVERRUN_LONG,   // a period's control took longer than the period
};
uint8_t stepglue_overrun_reason(void);
// Every channel to the safe state now (Klipper's shutdown, a fault).
void stepglue_stop_all(void);
// Clear everything (Klipper's reset after a shutdown, the simulation).
void stepglue_reset(void);

void stepglue_get_status(uint8_t ch, struct stepglue_status *st);

// Simulation and tests: the path the glue commanded in the last period
// (steps, steps/s, A) and a hook for a rotor angle sensor (radians,
// mechanical; STEPGLUE_MODE_ANGLE only).
struct stepglue_debug {
    int32_t pos_int;
    float pos_frac, velocity, current;
};
void stepglue_get_debug(uint8_t ch, struct stepglue_debug *d);
void stepglue_set_angle_sensor(uint8_t ch, float (*read)(void));
// When set, the path comes from here instead of the step pins (the
// simulation's ideal reference): position at clock t as *base + *off steps
extern int (*stepglue_test_path)(uint8_t ch, uint32_t t, int32_t *base, float *off);

#ifdef __cplusplus
}
#endif

#endif // KILN_STEPGLUE_H
