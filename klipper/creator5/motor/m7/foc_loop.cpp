// SPDX-License-Identifier: GPL-3.0-or-later
//
// SimpleFOC's per-motor loop built for the Cortex-M7 (the GD32H7's core),
// three motors as on the Creator 5 main board: the code size of the motor
// control and, run in an emulator (count_cycles.py), the instructions one
// control period executes (docs/creator5/simplefoc.md, "Cortex-M7").
//
// Not the Klipper glue, but built the way it will be: no global C++
// objects (Klipper's start-up runs no static constructors), the objects
// placed with placement new in zeroed memory, SimpleFOC's blocking init
// run against a backend whose delay only advances a counter.
#include <new>

#include "Arduino.h"
#include "StepperMotor.h"
#include "drivers/StepperDriver4PWM.h"
#include "current_sense/GenericCurrentSense.h"
#include "sensors/GenericSensor.h"
#include "encoders/MXLEMMING_observer/MXLEMMINGObserverSensor.h"

#include "foc_loop.h"

// The stock motor (sim/hybrid_stepper.h): p 50, R 1.7 ohm, L 2.6 mH,
// Kt 0.1729 N m/A; KV as the simulation derives it.
static const int POLE_PAIRS = 50;
static const float R = 1.7f, L = 2.6e-3f;
static const float KV = 1.0f / (0.1729f * 1.41421356f * 0.104719755f);
static const float TS = 50e-6f; // 20 kHz

// The inputs a board layer would fill from the ADC and the timer
struct FocM7Inputs foc_m7_in;

template <int N> static PhaseCurrent_s read_currents()
{
    return {foc_m7_in.ia[N], foc_m7_in.ib[N], 0};
}
template <int N> static float read_angle() { return foc_m7_in.angle[N]; }

struct Axis {
    StepperDriver4PWM driver;
    StepperMotor motor;
    GenericCurrentSense cs;
    GenericSensor ideal;
    MXLEMMINGObserverSensor obs;

    Axis(PhaseCurrent_s (*rc)(), float (*ra)())
        : driver(1, 2, 3, 4), motor(POLE_PAIRS, R, KV, L, L), cs(rc), ideal(ra), obs(motor)
    {
    }
};

// Zeroed (.bss), as Klipper's allocation would be
alignas(Axis) static unsigned char axis_mem[FOC_M7_AXES][sizeof(Axis)];
static Axis *axes[FOC_M7_AXES];

static void setup(Axis &a, int flags)
{
    a.driver.voltage_power_supply = 24.0f;
    a.driver.voltage_limit = 24.0f;
    a.driver.pwm_frequency = 20000;
    a.driver.init();
    a.cs.linkDriver(&a.driver);
    a.cs.init();
    a.motor.linkDriver(&a.driver);
    a.motor.linkCurrentSense(&a.cs);
    a.motor.linkSensor(flags & FOC_M7_OBSERVER ? (Sensor *)&a.obs : (Sensor *)&a.ideal);
    a.motor.voltage_limit = 24.0f;
    a.motor.current_limit = 2.0f;
    a.motor.velocity_limit = 200.0f;
    a.motor.torque_controller = TorqueControlType::foc_current;
    a.motor.controller = MotionControlType::angle;
    a.motor.sensor_direction = Direction::CW;
    a.motor.zero_electric_angle = 0;
    a.motor.init();
    a.ideal.init();
    a.motor.pwm_update_delay = 1; // duty cycles preloaded, as on the board
    a.obs.flux_linkage = 0.1729f / POLE_PAIRS;
    a.obs.dead_time_voltage = 0.24f;
    a.obs.init();
    a.motor.initFOC();
    a.motor.tuneCurrentController(1000.0f);
    a.motor.PID_velocity.P = 0.2f;
    a.motor.PID_velocity.I = 20.0f;
    a.motor.PID_velocity.D = 0;
    a.motor.PID_velocity.output_ramp = 0;
    a.motor.LPF_velocity.Tf = 0.0005f;
    a.motor.P_angle.P = 250.0f;
    a.motor.LPF_angle.Tf = 0;
    if (flags & FOC_M7_FIXED_TS) {
        // A fixed sample time on every controller: no timer read and no
        // division for dt; the motion loops at a quarter of the rate.
        a.motor.motion_downsample = 3;
        a.motor.PID_current_q.Ts = a.motor.PID_current_d.Ts = TS;
        a.motor.LPF_current_q.Ts = a.motor.LPF_current_d.Ts = TS;
        a.motor.PID_velocity.Ts = a.motor.P_angle.Ts = 4 * TS;
        a.motor.LPF_velocity.Ts = a.motor.LPF_angle.Ts = 4 * TS;
    }
}

extern "C" void foc_m7_init(int flags)
{
    static PhaseCurrent_s (*const rc[FOC_M7_AXES])() = {read_currents<0>, read_currents<1>,
                                                         read_currents<2>};
    static float (*const ra[FOC_M7_AXES])() = {read_angle<0>, read_angle<1>, read_angle<2>};
    for (int i = 0; i < FOC_M7_AXES; i++) {
        axes[i] = new (axis_mem[i]) Axis(rc[i], ra[i]);
        setup(*axes[i], flags);
    }
}

// One control period of one motor: current loop, then the motion loops
extern "C" void foc_m7_step(int axis, float target)
{
    Axis &a = *axes[axis];
    a.motor.loopFOC();
    a.motor.move(target);
}

// What a C++ build without libstdc++'s runtime needs. SimpleFOC's classes
// have virtual destructors, so their vtables name operator delete; nothing
// calls it (no object is deleted).
extern "C" void __cxa_pure_virtual(void)
{
    for (;;)
        ;
}
void operator delete(void *) noexcept {}
void operator delete(void *, size_t) noexcept {}
