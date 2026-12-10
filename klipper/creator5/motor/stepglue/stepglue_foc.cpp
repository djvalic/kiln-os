// SPDX-License-Identifier: GPL-3.0-or-later
//
// The step glue's SimpleFOC side: per channel a StepperMotor with a
// StepperDriver4PWM and a GenericCurrentSense, and the backend SimpleFOC's
// shim runs on (shim/simplefoc_platform.h), on the glue's hardware
// interface (stepglue_hw.h). SimpleFOC is used as a pinned dependency
// (docs/creator5/simplefoc.md); nothing of it is copied here.
//
// Built the way Klipper's firmware needs it (docs/creator5/simplefoc.md,
// section 4): no global object with a constructor that does work (the
// SimpleFOC objects are placed with placement new in zeroed static
// memory), no blocking call (SimpleFOC's stepped init), fixed sample
// times on every controller and filter.
#include <new>
#include <string.h>

#include "Arduino.h"
#include "simplefoc_platform.h"
#include "StepperMotor.h"
#include "drivers/StepperDriver4PWM.h"
#include "current_sense/GenericCurrentSense.h"
#include "sensors/GenericSensor.h"

#include "stepglue.h"
#include "stepglue_foc.h"

namespace {

// The samples handed to SimpleFOC's current sense and sensor callbacks
struct Inputs {
    float ia, ib;
    float (*angle_read)(void);
};
Inputs inputs[STEPGLUE_MAX_CHANNELS];

template <int N> PhaseCurrent_s read_currents() { return {inputs[N].ia, inputs[N].ib, 0}; }
template <int N> float read_angle() { return inputs[N].angle_read(); }

PhaseCurrent_s (*const current_cb[STEPGLUE_MAX_CHANNELS])() = {
    read_currents<0>, read_currents<1>, read_currents<2>};
float (*const angle_cb[STEPGLUE_MAX_CHANNELS])() = {read_angle<0>, read_angle<1>, read_angle<2>};

// Pin numbers SimpleFOC passes back to _configure4PWM(): channel * 4 + leg
const int PINS_PER_CHANNEL = 4;

struct Axis {
    StepperDriver4PWM driver;
    StepperMotor motor;
    GenericCurrentSense cs;
    GenericSensor sensor;
    uint8_t mode;
    uint8_t init_phase; // 0 initStep(), 1 initFOCStep(), 2 done
    float vbus, current_bw; // vbus: the usable winding voltage (vlimit)

    Axis(uint8_t ch, const stepglue_foc_params &p)
        : driver(ch * PINS_PER_CHANNEL, ch * PINS_PER_CHANNEL + 1, ch * PINS_PER_CHANNEL + 2,
                 ch * PINS_PER_CHANNEL + 3),
          // KV as StepperMotor::estimateBEMF() needs it for a back-EMF of
          // ke * w (two phases: peak = KV-derived value * sqrt 2)
          motor(p.pole_pairs, p.r, 1.0f / (p.ke * _SQRT2 * _RPM_TO_RADS), p.l, p.l),
          cs(current_cb[ch]), sensor(angle_cb[ch]), mode(p.mode), init_phase(0), vbus(p.vlimit),
          current_bw(p.current_bw)
    {
    }
};

alignas(Axis) unsigned char axis_mem[STEPGLUE_MAX_CHANNELS][sizeof(Axis)];
Axis *axes[STEPGLUE_MAX_CHANNELS];

} // namespace

extern "C" int stepglue_foc_create(uint8_t ch, const struct stepglue_foc_params *p)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || axes[ch])
        return -1;
    if (p->mode == STEPGLUE_MODE_ANGLE && !p->angle_read)
        return -1;
    inputs[ch].ia = inputs[ch].ib = 0;
    inputs[ch].angle_read = p->angle_read;
    // SimpleFOC v2.4.0 leaves members uninitialized: start from zeroes
    memset(axis_mem[ch], 0, sizeof(axis_mem[ch]));
    Axis &a = *(axes[ch] = new (axis_mem[ch]) Axis(ch, *p));

    a.driver.voltage_power_supply = p->vbus;
    a.driver.voltage_limit = p->vlimit;
    a.driver.pwm_frequency = (long)(1.0f / p->period + 0.5f);
    if (!a.driver.init()) {
        stepglue_foc_destroy(ch);
        return -1;
    }
    // Offsets are the board layer's (stepglue_hw_sense() returns amps):
    // no calibration here, and no alignment moves
    a.cs.linkDriver(&a.driver);
    a.cs.skip_align = true;
    a.cs.initialized = true;

    StepperMotor &m = a.motor;
    m.linkDriver(&a.driver);
    m.linkCurrentSense(&a.cs);
    m.voltage_limit = p->vlimit;
    m.current_limit = 0;
    m.torque_controller = TorqueControlType::foc_current;
    m.circular_voltage_limit = true; // Arduino-FOC 0003
    m.pwm_update_delay = p->pwm_delay; // Arduino-FOC 0002
    m.motion_downsample = 0;
    if (p->mode == STEPGLUE_MODE_ANGLE) {
        // Not a.sensor.init(): Sensor::init() waits 1 ms. Zeroed, the sensor
        // starts from angle 0, where the simulation's rotor is; stage C's
        // observer gets a start-up of its own
        m.linkSensor(&a.sensor);
        m.controller = MotionControlType::angle;
        // the simulation's sensor is the model's angle: nothing to align
        m.sensor_direction = Direction::CW;
        m.zero_electric_angle = 0;
        m.velocity_limit = 200.0f;
    } else {
        m.controller = MotionControlType::angle_openloop;
        // angleOpenloop() then sets the angle the glue computed, as it is
        m.velocity_limit = 1e9f;
    }
    // Fixed sample times: no timer reads or divisions for dt
    const float ts = p->period;
    m.PID_current_q.Ts = m.PID_current_d.Ts = ts;
    m.LPF_current_q.Ts = m.LPF_current_d.Ts = ts;
    m.PID_velocity.Ts = m.P_angle.Ts = ts;
    m.LPF_velocity.Ts = m.LPF_angle.Ts = ts;
    return 0;
}

extern "C" void stepglue_foc_destroy(uint8_t ch)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || !axes[ch])
        return;
    axes[ch]->~Axis();
    axes[ch] = nullptr;
}

static void tune(Axis &a)
{
    StepperMotor &m = a.motor;
    // About 1 kHz: what the one-period PWM delay allows (simplefoc.md 5.1)
    m.tuneCurrentController(a.current_bw);
    if (a.mode == STEPGLUE_MODE_ANGLE) {
        // As the simulation's angle cascade (simplefoc.md 5.2)
        m.PID_velocity.P = 0.2f;
        m.PID_velocity.I = 20.0f;
        m.PID_velocity.D = 0;
        m.PID_velocity.output_ramp = 0;
        m.LPF_velocity.Tf = 0.0005f;
        m.P_angle.P = 250.0f;
        m.LPF_angle.Tf = 0;
    } else {
        // Open loop: SimpleFOC's cross-coupling terms use shaft_velocity,
        // which open loop doesn't know (simplefoc.md section 6); the glue
        // feeds the whole d/q voltage forward itself
        m.axis_inductance = {NOT_SET, NOT_SET};
    }
}

extern "C" uint32_t stepglue_foc_init_step(uint8_t ch)
{
    Axis &a = *axes[ch];
    if (a.init_phase == 0) {
        unsigned long w = a.motor.initStep(); // Arduino-FOC 0004
        if (w)
            return (uint32_t)w;
        a.init_phase = 1;
    }
    if (a.init_phase == 1) {
        unsigned long w = a.motor.initFOCStep();
        if (w)
            return (uint32_t)w;
        a.init_phase = 2;
        if (a.motor.motor_status == FOCMotorStatus::motor_ready)
            tune(a);
        // initStep() enabled the driver; the glue enables it when the pin says
        a.motor.disable();
    }
    return 0;
}

extern "C" int stepglue_foc_ready(uint8_t ch)
{
    Axis &a = *axes[ch];
    if (a.init_phase < 2)
        return 0;
    return a.motor.motor_status == FOCMotorStatus::motor_ready ? 1 : -1;
}

extern "C" void stepglue_foc_enable(uint8_t ch, int on)
{
    Axis &a = *axes[ch];
    if (on) {
        a.motor.enable(); // resets the controllers
        a.motor.feed_forward_voltage = {0, 0};
        a.motor.feed_forward_current = {0, 0};
    } else {
        a.motor.disable();
    }
}

extern "C" void stepglue_foc_run(uint8_t ch, const struct stepglue_foc_in *in)
{
    Axis &a = *axes[ch];
    StepperMotor &m = a.motor;
    inputs[ch].ia = in->ia;
    inputs[ch].ib = in->ib;
    m.current_limit = in->current;
    if (a.mode == STEPGLUE_MODE_ANGLE) {
        m.PID_velocity.limit = in->current;
        m.feed_forward_velocity = in->velocity;
    }
    // The feed-forward takes at most 90 % of the bus; the current PIs get
    // what it leaves (their output and integrator clamp at it: no windup
    // while the voltage is at its limit, as open loop is at speed)
    const float ff_max = 0.9f * a.vbus;
    float vd = _constrain(in->vd_ff, -ff_max, ff_max);
    float vq = _constrain(in->vq_ff, -ff_max, ff_max);
    m.feed_forward_voltage.d = vd;
    m.feed_forward_voltage.q = vq;
    m.PID_current_d.limit = a.vbus - fabsf(vd);
    m.PID_current_q.limit = a.vbus - fabsf(vq);
    m.loopFOC();
    m.move(in->angle);
}

extern "C" void stepglue_foc_voltage(uint8_t ch, float *ua, float *ub)
{
    *ua = axes[ch]->motor.Ualpha;
    *ub = axes[ch]->motor.Ubeta;
}

// ---- SimpleFOC's backend (shim/simplefoc_platform.h) ----

uint32_t stepglue_foc_blocking_calls;

extern "C" {

// Microseconds from the board's clock, extended so the result wraps at
// 2^32 us as Arduino's micros() does (the clock itself wraps sooner).
// SimpleFOC only uses it for loop time statistics here: every controller
// has a fixed Ts, open loop ignores it.
static uint32_t us_clock_last, us_count, us_rem;

uint32_t simplefoc_platform_micros(void)
{
    const uint32_t per_us = stepglue_board.clock_freq / 1000000u;
    uint32_t now = stepglue_hw_clock();
    uint32_t ticks = now - us_clock_last + us_rem;
    us_clock_last = now;
    us_count += ticks / per_us;
    us_rem = ticks % per_us;
    return us_count;
}

// The glue never blocks; a call here is a bug the tests catch
void simplefoc_platform_delay_us(uint32_t us)
{
    (void)us;
    stepglue_foc_blocking_calls++;
}

void simplefoc_platform_write(const char *buf, size_t len)
{
    (void)buf;
    (void)len;
}

void *simplefoc_platform_pwm4_configure(long pwm_frequency, const int pins[4])
{
    (void)pwm_frequency;
    int ch = pins[0] / PINS_PER_CHANNEL;
    if (pins[0] % PINS_PER_CHANNEL || ch >= STEPGLUE_MAX_CHANNELS
        || stepglue_hw_pwm_setup((uint8_t)ch))
        return (void *)-1;
    return (void *)(uintptr_t)(ch + 1);
}

void simplefoc_platform_pwm4_write(void *handle, const float duty[4])
{
    stepglue_hw_pwm_write((uint8_t)((uintptr_t)handle - 1), duty);
}

void simplefoc_platform_digital_write(int pin, int value)
{
    (void)pin;
    (void)value;
}

} // extern "C"
