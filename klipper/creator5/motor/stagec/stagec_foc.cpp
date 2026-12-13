// SPDX-License-Identifier: GPL-3.0-or-later
//
// Stage C's SimpleFOC side (stagec_foc.h, docs/creator5/stagec.md): per
// channel a StepperMotor with a StepperDriver4PWM and a
// GenericCurrentSense, in torque mode with foc_current, whose "sensor" is
// the frame stagec.c chooses every period (the commanded angle, the
// observer's, or a blend), and the MXLEMMING flux observer on the same
// motor. SimpleFOC is a pinned dependency (docs/creator5/simplefoc.md);
// nothing of it is copied here. The PWM backend is the step glue's
// (stepglue_foc.cpp): the same pin numbering, channel * 4 + leg.
//
// Built as the glue's SimpleFOC side is: objects placed in zeroed static
// memory (no static constructors), no blocking call, fixed sample times.
#include <new>
#include <string.h>

#include "Arduino.h"
#include "StepperMotor.h"
#include "drivers/StepperDriver4PWM.h"
#include "current_sense/GenericCurrentSense.h"
#include "sensors/GenericSensor.h"
#include "encoders/MXLEMMING_observer/MXLEMMINGObserverSensor.h"

#include "stepglue_hw.h"
#include "stagec_foc.h"

namespace {

struct Inputs {
    float ia, ib;
    float frame_mech; // the frame's electrical angle / pole pairs
};
Inputs inputs[STEPGLUE_MAX_CHANNELS];

template <int N> PhaseCurrent_s read_currents() { return {inputs[N].ia, inputs[N].ib, 0}; }
template <int N> float read_frame() { return inputs[N].frame_mech; }

PhaseCurrent_s (*const current_cb[STEPGLUE_MAX_CHANNELS])() = {
    read_currents<0>, read_currents<1>, read_currents<2>};
float (*const frame_cb[STEPGLUE_MAX_CHANNELS])() = {read_frame<0>, read_frame<1>, read_frame<2>};

const int PINS_PER_CHANNEL = 4;

struct Axis {
    StepperDriver4PWM driver;
    StepperMotor motor;
    GenericCurrentSense cs;
    GenericSensor frame;
    MXLEMMINGObserverSensor obs;
    uint8_t init_phase; // 0 initStep(), 1 initFOCStep(), 2 done
    float vbus, vlim, current_bw, inv_pp;

    Axis(uint8_t ch, const stagec_foc_params &p)
        : driver(ch * PINS_PER_CHANNEL, ch * PINS_PER_CHANNEL + 1, ch * PINS_PER_CHANNEL + 2,
                 ch * PINS_PER_CHANNEL + 3),
          // KV for StepperMotor::estimateBEMF() as the glue gives it
          motor(p.pole_pairs, p.r, 1.0f / (p.ke * _SQRT2 * _RPM_TO_RADS), p.l, p.l),
          cs(current_cb[ch]), frame(frame_cb[ch]), obs(motor), init_phase(0), vbus(p.vbus),
          vlim(p.vlimit > 0 && p.vlimit < p.vbus ? p.vlimit : p.vbus),
          current_bw(p.current_bw), inv_pp(1.0f / p.pole_pairs)
    {
    }
};

alignas(Axis) unsigned char axis_mem[STEPGLUE_MAX_CHANNELS][sizeof(Axis)];
Axis *axes[STEPGLUE_MAX_CHANNELS];

} // namespace

extern "C" int stagec_foc_create(uint8_t ch, const struct stagec_foc_params *p)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || axes[ch])
        return -1;
    inputs[ch].ia = inputs[ch].ib = inputs[ch].frame_mech = 0;
    memset(axis_mem[ch], 0, sizeof(axis_mem[ch]));
    Axis &a = *(axes[ch] = new (axis_mem[ch]) Axis(ch, *p));

    a.driver.voltage_power_supply = p->vbus;
    a.driver.voltage_limit = a.vlim;
    a.driver.pwm_frequency = (long)(1.0f / p->period + 0.5f);
    if (!a.driver.init()) {
        stagec_foc_destroy(ch);
        return -1;
    }
    a.cs.linkDriver(&a.driver);
    a.cs.skip_align = true;
    a.cs.initialized = true;

    StepperMotor &m = a.motor;
    m.linkDriver(&a.driver);
    m.linkCurrentSense(&a.cs);
    // The "sensor" is the frame stage C chooses: no alignment, no
    // Sensor::init() (it waits 1 ms)
    m.linkSensor(&a.frame);
    m.sensor_direction = Direction::CW;
    m.zero_electric_angle = 0;
    m.controller = MotionControlType::torque;
    m.torque_controller = TorqueControlType::foc_current;
    m.voltage_limit = a.vlim; // the board's drive scheme: duties stay scaled to vbus
    m.current_limit = 0;
    m.velocity_limit = 1e9f;
    m.circular_voltage_limit = true;   // Arduino-FOC 0003
    m.circular_anti_windup = true;     // Arduino-FOC 0005
    m.pwm_update_delay = p->pwm_delay; // Arduino-FOC 0002
    m.motion_downsample = 0;
    const float ts = p->period;
    m.PID_current_q.Ts = m.PID_current_d.Ts = ts;
    m.LPF_current_q.Ts = m.LPF_current_d.Ts = ts;
    m.PID_velocity.Ts = m.P_angle.Ts = ts;
    m.LPF_velocity.Ts = m.LPF_angle.Ts = ts;

    // The observer: parameters set here, not by its init() (which derives
    // the flux linkage from KV and calls Sensor::init(), which waits)
    MXLEMMINGObserverSensor &o = a.obs;
    o.flux_linkage = p->ke / p->pole_pairs;
    o.dead_time_voltage = p->vdt;      // drivers 0002
    o.Ts = ts;                         // drivers 0003
    o.flux_gain = p->flux_gain;        // drivers 0004
    return 0;
}

extern "C" void stagec_foc_destroy(uint8_t ch)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || !axes[ch])
        return;
    axes[ch]->~Axis();
    axes[ch] = nullptr;
}

extern "C" uint32_t stagec_foc_init_step(uint8_t ch)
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
        if (a.motor.motor_status == FOCMotorStatus::motor_ready) {
            a.motor.tuneCurrentController(a.current_bw);
            // Stage C feeds the whole d/q voltage forward itself
            a.motor.axis_inductance = {NOT_SET, NOT_SET};
        }
        a.motor.disable();
    }
    return 0;
}

extern "C" int stagec_foc_ready(uint8_t ch)
{
    Axis &a = *axes[ch];
    if (a.init_phase < 2)
        return 0;
    return a.motor.motor_status == FOCMotorStatus::motor_ready ? 1 : -1;
}

extern "C" void stagec_foc_enable(uint8_t ch, int on)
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

extern "C" void stagec_foc_observe(uint8_t ch, float ia, float ib, struct stagec_obs *o)
{
    Axis &a = *axes[ch];
    inputs[ch].ia = ia;
    inputs[ch].ib = ib;
    // What drove this sample's currents: the voltage of the period that
    // just ended (Arduino-FOC 0002), read before this period's loopFOC()
    o->ua = a.motor.Ualpha_applied;
    o->ub = a.motor.Ubeta_applied;
    a.obs.update();
    o->angle = a.obs.electrical_angle;
    o->flux_a = a.obs.flux_alpha;
    o->flux_b = a.obs.flux_beta;
}

extern "C" void stagec_foc_run(uint8_t ch, const struct stagec_foc_in *in, struct stagec_foc_out *out)
{
    Axis &a = *axes[ch];
    StepperMotor &m = a.motor;
    inputs[ch].frame_mech = in->frame * a.inv_pp;
    m.current_limit = in->i_limit;
    m.circular_q_min = _constrain(in->vlim_q_min, 0.0f, 0.9f);
    m.feed_forward_current.d = in->id;
    m.feed_forward_current.q = 0;
    // The feed-forward at most 90 % of the highest winding voltage. Each
    // current PI may take its axis anywhere in -vlim..vlim; the vector's
    // length is the circle's to limit, and what it cuts comes off the
    // PIs' integrals (Arduino-FOC 0005). Limiting each PI to what its
    // feed-forward leaves (vlim - |ff|, as the glue does) left the q PI
    // 3 V with an 18.5 V feed-forward: after a hard acceleration the
    // rotor ran ahead and the q current couldn't be brought down, the d
    // PI wound to its rail and the drive locked (printer, 2026-12-13)
    const float ff_max = 0.9f * a.vlim;
    float vd = _constrain(in->vd_ff, -ff_max, ff_max);
    float vq = _constrain(in->vq_ff, -ff_max, ff_max);
    m.feed_forward_voltage.d = vd;
    m.feed_forward_voltage.q = vq;
    m.PID_current_d.limit = a.vlim + fabsf(vd);
    m.PID_current_q.limit = a.vlim + fabsf(vq);
    // Torque mode: move() sets the q set point, loopFOC() uses it at once
    m.move(in->iq);
    m.loopFOC();
    out->id = m.current.d;
    out->iq = m.current.q;
    out->vd = m.voltage.d;
    out->vq = m.voltage.q;
}

extern "C" void stagec_foc_set_params(uint8_t ch, float r, float l, float ke, float vdt,
                                      float flux_gain)
{
    Axis &a = *axes[ch];
    a.motor.phase_resistance = r;
    a.motor.phase_inductance = l;
    a.obs.flux_linkage = ke * a.inv_pp;
    a.obs.dead_time_voltage = vdt;
    a.obs.flux_gain = flux_gain;
}

extern "C" void stagec_foc_set_flux(uint8_t ch, float angle, float ia, float ib)
{
    Axis &a = *axes[ch];
    float s, c;
    _sincos(angle, &s, &c);
    a.obs.flux_alpha = a.obs.flux_linkage * c;
    a.obs.flux_beta = a.obs.flux_linkage * s;
    a.obs.i_alpha_prev = ia;
    a.obs.i_beta_prev = ib;
    a.obs.electrical_angle = a.obs.electrical_angle_prev = angle;
}
