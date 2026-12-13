// SPDX-License-Identifier: GPL-3.0-or-later
//
// Host simulation: SimpleFOC (pinned, unmodified) drives a two-phase hybrid
// stepper model at 20 kHz through Kiln's Arduino shim
// (docs/creator5/simplefoc.md, "Simulation").
//
// usage: simplefoc_sim [output dir]
//   Prints a summary and, with an output dir, writes one CSV per scenario
//   (plot.py draws them). Exit status 1 if an ideal-sensor scenario misses
//   its limit (the checks at the end of main()).
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <new>
#include <random>
#include <string>
#include <vector>

#include "Arduino.h"
#include "simplefoc_platform.h"
#include "StepperMotor.h"
#include "drivers/StepperDriver4PWM.h"
#include "current_sense/GenericCurrentSense.h"
#include "sensors/GenericSensor.h"
#include "communication/SimpleFOCDebug.h"
#include "encoders/MXLEMMING_observer/MXLEMMINGObserverSensor.h"

#include "hybrid_stepper.h"

static const double TS = 50e-6;                    // 20 kHz control period
static const float CURRENT_BW = 1000;               // Hz, current loop
static const double STEP = 2 * M_PI / (200 * 16);  // 1/16 microstep, rad
static const double MM_PER_RAD = 40.0 / (2 * M_PI); // GT2 20-tooth pulley
static const double SENSE_NOISE = 0.010;           // A rms
static const double SENSE_LSB = 10.0 / 4096;       // 12 bit over +-5 A

// ---- the backend for Kiln's shim (simplefoc_platform.h) ----

static uint64_t g_t_us;
static float g_pending[4];
static int g_pwm_handle;
static bool g_verbose;
// While set, SimpleFOC's blocking waits run the plant (the init test);
// otherwise they only advance the clock.
static void (*g_delay_runs)(uint32_t us);

extern "C" {
uint32_t simplefoc_platform_micros(void) { return (uint32_t)g_t_us; }
void simplefoc_platform_delay_us(uint32_t us)
{
    if (g_delay_runs)
        g_delay_runs(us);
    else
        g_t_us += us;
}
void simplefoc_platform_write(const char *buf, size_t len)
{
    if (g_verbose)
        fwrite(buf, 1, len, stderr);
}
void *simplefoc_platform_pwm4_configure(long, const int[4]) { return &g_pwm_handle; }
void simplefoc_platform_pwm4_write(void *, const float duty[4])
{
    memcpy(g_pending, duty, sizeof(g_pending));
}
void simplefoc_platform_digital_write(int, int) {}
}

// ---- the rig: plant, SimpleFOC objects, sampled currents ----

// What the observers are told about the voltage (Arduino-FOC 0002 and
// Arduino-FOC-drivers 0002): the PWM update delay and the dead-time loss.
// The defaults match the model (one period, 0.24 V); the patch test in
// section P varies them.
struct ObserverVoltage {
    uint8_t pwm_update_delay = 1;
    float dead_time_voltage = 0.24f;
};
static ObserverVoltage g_obs_voltage;

// How the real motor differs from the parameters SimpleFOC is given (the
// patch tests): winding resistance (warmer than measured) and the driver's
// dead-time loss. Also a scale for the KV-derived flux linkage, to show the
// three-phase formula's error (Arduino-FOC-drivers 0001).
struct PlantError {
    double R_scale = 1.0;
    double Vdt = 0.24;
    double kv_flux_scale = 1.0;
};
static PlantError g_plant_error;

struct Rig;
static Rig *g_rig;
static PhaseCurrent_s read_currents();
static float read_angle();

static double wrap_pi(double a)
{
    a = std::fmod(a + M_PI, 2 * M_PI);
    return a < 0 ? a + M_PI : a - M_PI;
}

struct Rig {
    HybridStepper plant;
    StepperDriver4PWM driver{1, 2, 3, 4};
    StepperMotor motor;
    GenericCurrentSense cs{read_currents};
    GenericSensor ideal{read_angle};
    MXLEMMINGObserverSensor obs_kv{motor};  // flux linkage derived from KV
    MXLEMMINGObserverSensor obs_psi{motor}; // flux linkage set to the true value
    PhaseCurrent_s sample{0, 0, 0};
    float active[4] = {0, 0, 0, 0};
    std::mt19937 rng{12345};
    std::normal_distribution<double> noise{0.0, SENSE_NOISE};

    // KV such that StepperMotor::estimateBEMF() gives the true peak
    // back-EMF Kt*w: estimateBEMF = w / (KV sqrt2 RPM_TO_RADS)
    static float kv_for(const HybridStepperParams &p)
    {
        return (float)(1.0 / (p.Kt * std::sqrt(2.0) * (2 * M_PI / 60)));
    }

    explicit Rig(const HybridStepperParams &p)
        // Ld given too: v2.4.0 leaves Ld NOT_SET when only Lq is given and
        // tuneCurrentController() then sets PID_current_d.P = -12345 * L * 2 pi
        // * bandwidth (fixed on SimpleFOC's dev branch, 05c2935)
        : plant(actual(p)), motor(p.pole_pairs, (float)p.R, kv_for(p), (float)p.L, (float)p.L)
    {
        g_rig = this;
        g_t_us = 0;
        memset(g_pending, 0, sizeof(g_pending));
        obs_psi.flux_linkage = (float)plant.psi();
    }

    static HybridStepperParams actual(HybridStepperParams p)
    {
        p.R *= g_plant_error.R_scale;
        p.Vdt = g_plant_error.Vdt;
        return p;
    }

    double quantize(double i) { return std::round((i + noise(rng)) / SENSE_LSB) * SENSE_LSB; }

    void setup(Sensor *sensor, MotionControlType mc, float current_bw_hz)
    {
        driver.voltage_power_supply = (float)plant.p_.Vbus;
        driver.voltage_limit = (float)plant.p_.Vbus;
        driver.pwm_frequency = 20000;
        driver.init();
        cs.linkDriver(&driver);
        cs.init();
        motor.linkDriver(&driver);
        motor.linkCurrentSense(&cs);
        if (sensor)
            motor.linkSensor(sensor);
        motor.voltage_limit = (float)plant.p_.Vbus;
        motor.current_limit = 2.0f;
        motor.velocity_limit = 200.0f;
        motor.torque_controller = TorqueControlType::foc_current;
        motor.controller = mc;
        // the angle is known (model or observer): no alignment moves
        motor.sensor_direction = Direction::CW;
        motor.zero_electric_angle = 0;
        motor.pwm_update_delay = g_obs_voltage.pwm_update_delay;
        obs_kv.dead_time_voltage = obs_psi.dead_time_voltage = g_obs_voltage.dead_time_voltage;
        motor.init();
        ideal.init();
        obs_kv.init();
        obs_kv.flux_linkage *= (float)g_plant_error.kv_flux_scale;
        obs_psi.init();
        motor.initFOC();
        motor.tuneCurrentController(current_bw_hz);
        // velocity and angle loops, for J ~ 3e-5 kg m^2 and Kt 0.17:
        // ~180 Hz velocity bandwidth
        motor.PID_velocity.P = 0.2f;
        motor.PID_velocity.I = 20.0f;
        motor.PID_velocity.D = 0;
        motor.PID_velocity.output_ramp = 0;
        motor.LPF_velocity.Tf = 0.0005f;
        motor.P_angle.P = 250.0f;
        motor.LPF_angle.Tf = 0;
    }

    // One control period: sample, run SimpleFOC, then the plant for one
    // period with the duties computed in the previous period (the PWM
    // update lags the computation by one period, as on the MCU).
    void tick(const std::function<void()> &control)
    {
        sample.a = (float)quantize(plant.s.ia);
        sample.b = (float)quantize(plant.s.ib);
        sample.c = 0;
        control();
        const double vbus = plant.p_.Vbus;
        const double va = (active[1] - active[0]) * vbus;
        const double vb = (active[3] - active[2]) * vbus;
        plant.step(va, vb, TS);
        memcpy(active, g_pending, sizeof(active));
        g_t_us += (uint64_t)(TS * 1e6);
    }
};

// SimpleFOC's FOCMotor leaves some members uninitialized (shaft_angle,
// shaft_velocity, feed_forward_current/voltage, ...): fine for Arduino's
// global objects, which start zeroed, garbage on the stack. Build each rig
// in zeroed memory, as Klipper's zeroed allocation would be (SimpleFOC's
// dev branch initializes the feed-forward members, 7ae4248).
struct RigFree {
    void operator()(Rig *r) const { r->~Rig(); free(r); }
};
typedef std::unique_ptr<Rig, RigFree> RigPtr;
static RigPtr make_rig(const HybridStepperParams &p)
{
    void *m = calloc(1, sizeof(Rig));
    // the clock starts at 0 before the members (whose constructors read it)
    g_t_us = 0;
    return RigPtr(new (m) Rig(p));
}

static PhaseCurrent_s read_currents() { return g_rig->sample; }
static double g_sensor_offset; // rad, the sensor's zero against the model's
static float read_angle()
{
    double a = std::fmod(g_rig->plant.s.th + g_sensor_offset, 2 * M_PI);
    return (float)(a < 0 ? a + 2 * M_PI : a);
}

// ---- motion profiles ----

struct Move { double dist, v, a, dwell; };

struct Profile {
    struct Seg { double t0, t1, p0, v0, a; };
    std::vector<Seg> segs;
    double end = 0;
    void add(const Move &m, double &pos)
    {
        if (m.dist == 0) {
            segs.push_back({end, end + m.dwell, pos, 0, 0});
            end += m.dwell;
            return;
        }
        double dir = m.dist < 0 ? -1 : 1, d = std::fabs(m.dist);
        double v = m.v, ta = v / m.a;
        if (m.a * ta * ta > d) { ta = std::sqrt(d / m.a); v = m.a * ta; }
        double tc = (d - m.a * ta * ta) / v;
        double t = end, p = pos;
        segs.push_back({t, t + ta, p, 0, dir * m.a});
        p += dir * 0.5 * m.a * ta * ta; t += ta;
        segs.push_back({t, t + tc, p, dir * v, 0});
        p += dir * v * tc; t += tc;
        segs.push_back({t, t + ta, p, dir * v, -dir * m.a});
        p += dir * 0.5 * m.a * ta * ta; t += ta;
        segs.push_back({t, t + m.dwell, p, 0, 0});
        t += m.dwell;
        pos = p; end = t;
    }
    void at(double t, double &p, double &v) const
    {
        for (const Seg &s : segs)
            if (t < s.t1) {
                double dt = t - s.t0;
                p = s.p0 + s.v0 * dt + 0.5 * s.a * dt * dt;
                v = s.v0 + s.a * dt;
                return;
            }
        const Seg &s = segs.back();
        p = s.p0; v = 0;
    }
};

// mm on the belt -> rad
static Profile make_profile(double dist_mm, double v_mms, double a_mms2, double lead)
{
    Profile pr;
    double pos = 0;
    pr.add({0, 1, 1, lead}, pos);
    pr.add({dist_mm / MM_PER_RAD, v_mms / MM_PER_RAD, a_mms2 / MM_PER_RAD, 0.05}, pos);
    pr.add({-dist_mm / MM_PER_RAD, v_mms / MM_PER_RAD, a_mms2 / MM_PER_RAD, 0.05}, pos);
    return pr;
}

// ---- output ----

struct Csv {
    FILE *f = nullptr;
    Csv(const std::string &dir, const char *name, const char *header)
    {
        if (dir.empty())
            return;
        f = fopen((dir + "/" + name + ".csv").c_str(), "w");
        if (f)
            fprintf(f, "%s\n", header);
    }
    ~Csv() { if (f) fclose(f); }
};

struct Stats {
    double sum2 = 0, maxabs = 0;
    long n = 0;
    void add(double x) { sum2 += x * x; n++; if (std::fabs(x) > maxabs) maxabs = std::fabs(x); }
    double rms() const { return n ? std::sqrt(sum2 / n) : 0; }
};

static HybridStepperParams stock_motor()
{
    HybridStepperParams p; // defaults: the stock motor values and the load
    return p;
}

// ---- scenario A: current steps, rotor held ----

struct CurrentResult { double rise_ms, overshoot_pct, rms_err_ma, id_rms_ma; };

static CurrentResult run_current_step(const std::string &dir, float bw)
{
    HybridStepperParams p = stock_motor();
    p.locked = true;
    RigPtr rp = make_rig(p);
    Rig &r = *rp;
    r.plant.s.th = 0.3 / p.pole_pairs; // 0.3 rad electrical
    r.setup(&r.ideal, MotionControlType::torque, bw);
    char name[64];
    snprintf(name, sizeof(name), "current_step_bw%.0f", bw);
    Csv csv(dir, name, "t,iq_ref,iq,id,iq_meas,vq,vd");
    Stats err, idst;
    double t_10 = -1, t_90 = -1, peak = 0;
    const int N = (int)(0.03 / TS);
    for (int k = 0; k < N; k++) {
        double t = k * TS;
        float target = t < 0.005 ? 0.0f : (t < 0.018 ? 1.5f : -1.5f);
        r.tick([&] { r.motor.loopFOC(); r.motor.move(target); });
        double iq = r.plant.iq(), id = r.plant.id();
        if (t >= 0.005 && t < 0.018) {
            if (t_10 < 0 && iq >= 0.15) t_10 = t;
            if (t_90 < 0 && iq >= 1.35) t_90 = t;
            if (iq > peak) peak = iq;
            if (t > 0.008) { err.add(iq - 1.5); idst.add(id); }
        }
        if (t > 0.021) { err.add(iq + 1.5); idst.add(id); }
        if (csv.f)
            fprintf(csv.f, "%.6f,%.4f,%.5f,%.5f,%.5f,%.4f,%.4f\n", t, target, iq, id,
                    r.motor.current.q, r.motor.voltage.q, r.motor.voltage.d);
    }
    return {(t_90 - t_10) * 1e3, (peak - 1.5) / 1.5 * 100, err.rms() * 1e3, idst.rms() * 1e3};
}

// ---- scenarios B/C: following a Klipper-style step stream ----

// STAIRCASE: the step position as the angle target (no feed-forward).
// INTERP_FF: the path between steps (what the glue reconstructs from the
//   step times) and its velocity as SimpleFOC's feed_forward_velocity.
// INTERP_FFA: as INTERP_FF, plus the acceleration as feed_forward_current.q
//   (J a / Kt).
// OPENLOOP, OPENLOOP_INTERP: SimpleFOC's angle_openloop at a fixed current
//   (stage B, no sensor), on the step position or the interpolated path.
enum Follow { STAIRCASE, INTERP_FF, INTERP_FFA, OPENLOOP, OPENLOOP_INTERP, N_FOLLOW };
static bool is_openloop(int m) { return m == OPENLOOP || m == OPENLOOP_INTERP; }

struct FollowResult {
    double rms_um, max_um, iq_err_rms_ma, id_rms_ma, peak_a;
    double obs_kv_rms_deg, obs_psi_rms_deg; // shadow observers, |speed| > 1 rev/s
    std::vector<std::pair<double, double>> obs_bins; // (bin upper rev/s, rms deg) for obs_psi
};

static FollowResult run_follow(const std::string &dir, const char *name, Follow mode,
                               double dist, double v, double a)
{
    HybridStepperParams p = stock_motor();
    RigPtr rp = make_rig(p);
    Rig &r = *rp;
    Profile pr = make_profile(dist, v, a, 0.02);
    MotionControlType mc = is_openloop(mode) ? MotionControlType::angle_openloop
                                             : MotionControlType::angle;
    r.setup(is_openloop(mode) ? nullptr : &r.ideal, mc, CURRENT_BW);
    if (is_openloop(mode)) {
        // open loop: the commanded angle moves straight to each step
        r.motor.velocity_limit = 1e4f;
        r.motor.current_limit = 1.2f; // fixed run current, as a stepper driver
        r.motor.updateCurrentLimit(1.2f);
        // SimpleFOC's open loop reports shaft_velocity = velocity_limit while
        // the angle moves, and foc_current's d/q decoupling multiplies it by
        // p*L: with it on, the decoupling voltage is nonsense. Off here.
        r.motor.axis_inductance = {NOT_SET, NOT_SET};
    }
    // In open loop SimpleFOC puts the current on the q axis of the commanded
    // angle, so the rotor settles a quarter electrical turn (one full step)
    // ahead of it: count that as the zero.
    const double ol_offset = is_openloop(mode) ? (M_PI / 2) / p.pole_pairs : 0;
    Csv csv(dir, name, "t,cmd_mm,pos_mm,err_um,speed_revs,iq_ref,iq,id,obs_kv_err_deg,obs_psi_err_deg");
    Stats pos_err, iq_err, id_st, okv, opsi;
    const double bins[] = {0.25, 0.5, 1, 2, 4, 8, 16};
    Stats bin_st[7];
    double peak = 0;
    const int N = (int)((pr.end + 0.05) / TS);
    for (int k = 0; k < N; k++) {
        double t = k * TS, pc, vc;
        pr.at(t, pc, vc);
        double stair = std::round(pc / STEP) * STEP;
        bool interp = mode == INTERP_FF || mode == INTERP_FFA || mode == OPENLOOP_INTERP;
        float target = (float)(interp ? pc : stair);
        if (mode == INTERP_FF || mode == INTERP_FFA)
            r.motor.feed_forward_velocity = (float)vc;
        if (mode == INTERP_FFA) {
            double vn, pn;
            pr.at(t + TS, pn, vn);
            r.motor.feed_forward_current.q = (float)(p.J * (vn - vc) / TS / p.Kt);
        }
        // the observers see the currents sampled now: compare their angle
        // with the rotor's at this instant, not after the period
        const double the_sample = r.plant.th_e();
        r.tick([&] {
            r.obs_kv.update();
            r.obs_psi.update();
            r.motor.loopFOC();
            r.motor.move(target);
        });
        double th = r.plant.s.th - ol_offset;
        double e = (th - pc) * MM_PER_RAD * 1e3;
        if (t > 0.01) {
            pos_err.add(e);
            if (!is_openloop(mode)) iq_err.add(r.plant.iq() - r.motor.current_sp);
            id_st.add(r.plant.id());
        }
        double mag = std::hypot(r.plant.s.ia, r.plant.s.ib);
        if (mag > peak) peak = mag;
        double ekv = wrap_pi(r.obs_kv.electrical_angle - the_sample) * 180 / M_PI;
        double epsi = wrap_pi(r.obs_psi.electrical_angle - the_sample) * 180 / M_PI;
        double revs = std::fabs(r.plant.s.w) / (2 * M_PI);
        if (revs > 1 && t > 0.05) { okv.add(ekv); opsi.add(epsi); }
        for (int b = 0; b < 7; b++)
            if (revs < bins[b]) { if (t > 0.05) bin_st[b].add(epsi); break; }
        if (csv.f && k % 4 == 0)
            fprintf(csv.f, "%.5f,%.5f,%.5f,%.3f,%.4f,%.4f,%.4f,%.4f,%.2f,%.2f\n", t,
                    pc * MM_PER_RAD, th * MM_PER_RAD, e, r.plant.s.w / (2 * M_PI),
                    is_openloop(mode) ? 0.0 : r.motor.current_sp, r.plant.iq(), r.plant.id(), ekv, epsi);
    }
    FollowResult res{pos_err.rms(), pos_err.maxabs, iq_err.rms() * 1e3, id_st.rms() * 1e3, peak,
                     okv.rms(), opsi.rms(), {}};
    for (int b = 0; b < 7; b++)
        if (bin_st[b].n > 200)
            res.obs_bins.push_back({bins[b], bin_st[b].rms()});
    return res;
}

// ---- scenario D: the MXLEMMING observer in the loop (velocity mode) ----

struct ObserverLoopResult { double lost_at_revs; double rms_deg_above; bool started; };

// start_with_ideal: run on the model's angle until t_switch, then hand the
// loop to the observer and ramp the speed target down to zero.
static ObserverLoopResult run_observer_loop(const std::string &dir, const char *name,
                                            bool use_psi, bool start_with_ideal)
{
    HybridStepperParams p = stock_motor();
    RigPtr rp = make_rig(p);
    Rig &r = *rp;
    MXLEMMINGObserverSensor &obs = use_psi ? r.obs_psi : r.obs_kv;
    r.setup(start_with_ideal ? (Sensor *)&r.ideal : (Sensor *)&obs, MotionControlType::velocity, CURRENT_BW);
    if (!start_with_ideal)
        r.motor.LPF_velocity.Tf = 0.005f;
    Csv csv(dir, name, "t,target_revs,speed_revs,obs_err_deg,iq");
    const double t_switch = 0.6, v_top = 4 * 2 * M_PI, t_ramp = 4.0;
    const double T_end = start_with_ideal ? t_switch + t_ramp + 0.3 : 1.5;
    bool switched = false, lost = false;
    double lost_at = 0;
    Stats above;
    const int N = (int)(T_end / TS);
    for (int k = 0; k < N; k++) {
        double t = k * TS, target;
        if (start_with_ideal) {
            if (t < 0.3) target = v_top * t / 0.3;
            else if (t < t_switch) target = v_top;
            else target = v_top * std::max(0.0, 1 - (t - t_switch) / t_ramp);
            if (!switched && t >= t_switch) {
                // feed the observer's velocity state from now on
                r.motor.linkSensor(&obs);
                r.motor.LPF_velocity.Tf = 0.002f;
                switched = true;
            }
        } else {
            target = std::min(1.0, t / 0.5) * 2 * 2 * M_PI; // 0 -> 2 rev/s
        }
        const double the_sample = r.plant.th_e(); // as in run_follow()
        r.tick([&] {
            if (start_with_ideal && !switched)
                obs.update(); // shadow until the hand-over
            r.motor.loopFOC();
            r.motor.move((float)target);
        });
        double err = wrap_pi(obs.electrical_angle - the_sample) * 180 / M_PI;
        double speed = r.plant.s.w;
        if (start_with_ideal && switched && !lost) {
            if (std::fabs(err) > 90 || std::fabs(speed - target) > 0.25 * std::fabs(target) + 2) {
                lost = true;
                lost_at = target / (2 * M_PI);
            } else {
                above.add(err);
            }
        }
        if (csv.f && k % 4 == 0)
            fprintf(csv.f, "%.5f,%.4f,%.4f,%.2f,%.4f\n", t, target / (2 * M_PI),
                    speed / (2 * M_PI), err, r.plant.iq());
    }
    bool started = std::fabs(r.plant.s.w - 2 * 2 * M_PI) < 0.25 * 2 * 2 * M_PI;
    return {lost ? lost_at : 0.0, above.rms(), started};
}

// ---- loop cost on this host ----

static void time_loop(double &ns_ideal, double &ns_obs)
{
    HybridStepperParams p = stock_motor();
    for (int pass = 0; pass < 2; pass++) {
        RigPtr rp = make_rig(p);
    Rig &r = *rp;
        r.setup(pass ? (Sensor *)&r.obs_psi : (Sensor *)&r.ideal, MotionControlType::angle, CURRENT_BW);
        const int N = 200000;
        double total = 0;
        for (int k = 0; k < N; k++) {
            float target = (float)(k * TS * 2.0);
            r.sample.a = (float)r.quantize(r.plant.s.ia);
            r.sample.b = (float)r.quantize(r.plant.s.ib);
            auto t0 = std::chrono::steady_clock::now();
            r.motor.loopFOC();
            r.motor.move(target);
            auto t1 = std::chrono::steady_clock::now();
            total += std::chrono::duration<double, std::nano>(t1 - t0).count();
            r.plant.step((r.active[1] - r.active[0]) * p.Vbus, (r.active[3] - r.active[2]) * p.Vbus, TS, 2);
            memcpy(r.active, g_pending, sizeof(r.active));
            g_t_us += 50;
        }
        (pass ? ns_obs : ns_ideal) = total / N;
    }
}

// ---- the patches' effects ----

// Arduino-FOC-drivers 0001: the observer's flux linkage from KV, for a
// two-phase motor. Before it, the three-phase formula gave sqrt(2/3) of the
// true value (section 5.5); the follow runs above show the angle error with
// it ("flux from KV") next to the hand-set value's.
static int patch_flux_linkage()
{
    HybridStepperParams p = stock_motor();
    RigPtr rp = make_rig(p);
    Rig &r = *rp;
    r.setup(&r.ideal, MotionControlType::angle, CURRENT_BW);
    const double kv = r.obs_kv.flux_linkage, psi = r.plant.psi();
    const double three = psi * std::sqrt(2.0 / 3.0);
    printf("   flux linkage from KV (drivers 0001): %.4g Wb, model %.4g Wb (%+.1f %%); "
           "three-phase formula %.4g Wb (%+.1f %%)\n",
           kv, psi, (kv / psi - 1) * 100, three, (three / psi - 1) * 100);
    // the shadow observers on the medium move, above 1 rev/s
    FollowResult now = run_follow("", "", INTERP_FFA, 50, 150, 5000);
    const double keep = g_plant_error.kv_flux_scale;
    g_plant_error.kv_flux_scale = std::sqrt(2.0 / 3.0);
    FollowResult before = run_follow("", "", INTERP_FFA, 50, 150, 5000);
    g_plant_error.kv_flux_scale = keep;
    printf("     angle error above 1 rev/s, medium move: from KV %.1f deg rms "
           "(three-phase formula %.1f), set %.1f\n",
           now.obs_kv_rms_deg, before.obs_kv_rms_deg, now.obs_psi_rms_deg);
    return std::fabs(kv / psi - 1) > 0.01;
}

// Arduino-FOC 0002 + Arduino-FOC-drivers 0002: the observer integrates the
// voltage applied in the last period instead of the last command. Before,
// it used motor.Ualpha/Ubeta (the command of the previous loopFOC(), which
// the PWM applies one period later, before the driver's limits and without
// dead time): pwm_update_delay 0 and no dead time reproduce that here.
static void patch_applied_voltage()
{
    const ObserverVoltage keep = g_obs_voltage;
    const PlantError keep_plant = g_plant_error;
    struct { const char *name; ObserverVoltage v; double R_scale, Vdt; } variants[] = {
        {"last command (as before)", {0, 0.0f}, 1, 0.24},
        {"applied, 1 period late", {1, 0.0f}, 1, 0.24},
        {"applied + dead time", {1, 0.24f}, 1, 0.24},
        {"same, winding R +20 %", {1, 0.24f}, 1.2, 0.24},
        {"same, dead time 0.36 V", {1, 0.24f}, 1, 0.36},
    };
    printf("   observer voltage (Arduino-FOC 0002, drivers 0002), flux set: shadow angle error on the\n"
           "   medium move by speed (rev/s <: deg rms), and the hand-over ramp (as in D):\n");
    for (auto &v : variants) {
        g_obs_voltage = v.v;
        g_plant_error.R_scale = v.R_scale;
        g_plant_error.Vdt = v.Vdt;
        FollowResult f = run_follow("", "", INTERP_FFA, 50, 150, 5000);
        ObserverLoopResult d = run_observer_loop("", "", true, true);
        printf("     %-26s", v.name);
        for (auto &b : f.obs_bins) printf(" %g:%.1f", b.first, b.second);
        if (d.lost_at_revs > 0)
            printf(" | lost at %.2f rev/s (%.0f mm/s)\n", d.lost_at_revs, d.lost_at_revs * 40);
        else
            printf(" | held to standstill\n");
    }
    g_obs_voltage = keep;
    g_plant_error = keep_plant;
}

// Arduino-FOC 0003: the voltage limit as a circle. Velocity mode with the
// model's angle, the target ramped to 30 rev/s (1200 mm/s), beyond what
// 24 V can drive: the voltage saturates. Per axis (as before) the dq
// vector reaches sqrt(2) x 24 V and the driver clips each phase; as a
// circle it stays at 24 V.
struct CircleResult { double speed_revs, iq_ripple_ma, id_rms_ma, torque_ripple_mnm, vmax, peak_a; };

static CircleResult run_saturated(const std::string &dir, bool circular)
{
    HybridStepperParams p = stock_motor();
    RigPtr rp = make_rig(p);
    Rig &r = *rp;
    r.setup(&r.ideal, MotionControlType::velocity, CURRENT_BW);
    r.motor.circular_voltage_limit = circular;
    r.motor.velocity_limit = 1e3f;
    Csv csv(dir, circular ? "saturated_circle" : "saturated_per_axis", "t,speed_revs,iq,id,torque,vd,vq");
    const double v_top = 30 * 2 * M_PI, T = 0.8;
    Stats iq, id, tq, vmag;
    double peak = 0;
    double iq_mean = 0, tq_mean = 0, sp_mean = 0;
    std::vector<double> iqs, tqs;
    const int N = (int)(T / TS);
    for (int k = 0; k < N; k++) {
        double t = k * TS;
        float target = (float)(v_top * std::min(1.0, t / 0.4));
        r.tick([&] { r.motor.loopFOC(); r.motor.move(target); });
        double vm = std::hypot(r.motor.voltage.d, r.motor.voltage.q);
        if (t > 0.1) vmag.add(vm);
        peak = std::max(peak, std::hypot(r.plant.s.ia, r.plant.s.ib));
        if (t > 0.6) {
            iqs.push_back(r.plant.iq());
            tqs.push_back(r.plant.torque());
            id.add(r.plant.id());
            sp_mean += r.plant.s.w / (2 * M_PI);
        }
        if (csv.f && k % 4 == 0)
            fprintf(csv.f, "%.5f,%.4f,%.4f,%.4f,%.5f,%.3f,%.3f\n", t, r.plant.s.w / (2 * M_PI),
                    r.plant.iq(), r.plant.id(), r.plant.torque(), r.motor.voltage.d, r.motor.voltage.q);
    }
    for (double x : iqs) iq_mean += x / iqs.size();
    for (double x : tqs) tq_mean += x / tqs.size();
    for (double x : iqs) iq.add(x - iq_mean);
    for (double x : tqs) tq.add(x - tq_mean);
    return {sp_mean / iqs.size(), iq.rms() * 1e3, id.rms() * 1e3, tq.rms() * 1e3, vmag.maxabs, peak};
}

static int patch_circular_limit(const std::string &dir)
{
    printf("   voltage limit (Arduino-FOC 0003), velocity target 30 rev/s, saturated at 24 V,\n"
           "   last 0.2 s:\n");
    CircleResult res[2];
    for (int c = 0; c < 2; c++) {
        CircleResult &x = res[c] = run_saturated(dir, c);
        printf("     %-10s speed %5.2f rev/s | iq ripple %5.1f mA rms | id %6.1f mA rms | "
               "torque ripple %5.2f mN m rms | |Vdq| max %.1f V | peak %.2f A (limit 2)\n",
               c ? "circle" : "per axis", x.speed_revs, x.iq_ripple_ma, x.id_rms_ma,
               x.torque_ripple_mnm, x.vmax, x.peak_a);
    }
    // the circle keeps the commanded vector within the limit
    return res[1].vmax > 24.0 * 1.001;
}

// Arduino-FOC 0004: non-blocking init()/initFOC(). The full start-up with
// sensor alignment (direction and zero electric angle unknown, the model's
// angle as the sensor), once blocking, with the plant running during
// SimpleFOC's waits, and once with initStep()/initFOCStep(), the caller
// running the plant for the wait each step returns (as a Klipper timer
// would). Same calibration, but no wait inside SimpleFOC.
struct InitResult {
    double total_s, longest_ms;
    int steps;
    Direction dir;
    float zero;
    double el_err_deg, hold_um;
    FOCMotorStatus status;
};

static Rig *g_init_rig;
static void run_plant(uint32_t us)
{
    for (; us >= 50; us -= 50)
        g_init_rig->tick([] {});
    g_t_us += us;
}

static InitResult run_init(bool stepped)
{
    HybridStepperParams p = stock_motor();
    RigPtr rp = make_rig(p);
    Rig &r = *rp;
    Rig &rr = r;
    g_init_rig = &r;
    r.driver.voltage_power_supply = (float)p.Vbus;
    r.driver.voltage_limit = (float)p.Vbus;
    r.driver.pwm_frequency = 20000;
    r.driver.init();
    r.cs.linkDriver(&r.driver);
    r.cs.init();
    r.motor.linkDriver(&r.driver);
    r.motor.linkCurrentSense(&r.cs);
    r.motor.linkSensor(&r.ideal);
    r.motor.voltage_limit = (float)p.Vbus;
    r.motor.voltage_sensor_align = 3.0f; // 1.8 A
    r.motor.current_limit = 2.0f;
    r.motor.torque_controller = TorqueControlType::foc_current;
    r.motor.controller = MotionControlType::angle;
    r.ideal.init();
    // the rotor away from the alignment angle, and the sensor's zero
    // somewhere else, so the alignment has something to find
    r.plant.s.th = 0.4 / p.pole_pairs;
    g_sensor_offset = 0.0123;

    InitResult res{};
    const uint64_t t0 = g_t_us;
    uint64_t longest = 0;
    auto call = [&](const std::function<unsigned long()> &f) {
        uint64_t a = g_t_us;
        unsigned long w = f();
        longest = std::max(longest, g_t_us - a);
        res.steps++;
        return w;
    };
    if (stepped) {
        unsigned long wait;
        for (int foc = 0; foc < 2; foc++) {
            do {
                wait = call([&] { return foc ? r.motor.initFOCStep() : r.motor.initStep(); });
                run_plant((uint32_t)wait);
            } while (wait);
        }
    } else {
        g_delay_runs = run_plant;
        call([&] { return (unsigned long)r.motor.init(); });
        call([&] { return (unsigned long)r.motor.initFOC(); });
        g_delay_runs = nullptr;
    }
    res.total_s = (g_t_us - t0) * 1e-6;
    res.longest_ms = longest * 1e-3;
    res.status = r.motor.motor_status;
    res.dir = r.motor.sensor_direction;
    res.zero = r.motor.zero_electric_angle;
    res.el_err_deg = wrap_pi(r.motor.electricalAngle() - r.plant.th_e()) * 180 / M_PI;
    // then hold the position in closed loop for 0.2 s with the found alignment
    r.motor.tuneCurrentController(CURRENT_BW);
    r.motor.PID_velocity.P = 0.2f;
    r.motor.PID_velocity.I = 20.0f;
    r.motor.PID_velocity.D = 0;
    r.motor.PID_velocity.output_ramp = 0;
    r.motor.LPF_velocity.Tf = 0.0005f;
    r.motor.P_angle.P = 250.0f;
    r.motor.LPF_angle.Tf = 0;
    const float hold = r.motor.shaftAngle();
    const double th0 = r.plant.s.th;
    Stats e;
    for (int k = 0; k < 4000; k++) {
        rr.tick([&] { rr.motor.loopFOC(); rr.motor.move(hold); });
        if (k > 1000)
            e.add((r.plant.s.th - th0) * MM_PER_RAD * 1e3);
    }
    res.hold_um = e.rms();
    g_init_rig = nullptr;
    g_sensor_offset = 0;
    return res;
}

static int p_pole_pairs() { return stock_motor().pole_pairs; }

static int patch_nonblocking_init()
{
    printf("   start-up with alignment (Arduino-FOC 0004), blocking vs initStep()/initFOCStep():\n");
    InitResult res[2];
    for (int st = 0; st < 2; st++) {
        InitResult &x = res[st] = run_init(st);
        printf("     %-9s %.2f s in all, longest call %6.1f ms, %4d calls | "
               "status %d, direction %s, zero %.3f rad (expected %.3f), el. angle error %.2f deg, "
               "then holding %.2f um rms\n",
               st ? "stepped" : "blocking", x.total_s, x.longest_ms, x.steps, (int)x.status,
               x.dir == Direction::CW ? "CW" : x.dir == Direction::CCW ? "CCW" : "?", x.zero,
               std::fmod(0.0123 * p_pole_pairs(), 2 * M_PI),
               x.el_err_deg, x.hold_um);
    }
    // stepped: no wait inside SimpleFOC, the same calibration, ready
    bool ok = res[1].longest_ms == 0 && res[0].status == FOCMotorStatus::motor_ready && res[1].status == FOCMotorStatus::motor_ready &&
              res[1].dir == res[0].dir && std::fabs(res[1].zero - res[0].zero) < 1e-3f &&
              std::fabs(res[1].el_err_deg) < 5;
    return !ok;
}

int main(int argc, char **argv)
{
    std::string dir = argc > 1 ? argv[1] : "";
    g_verbose = getenv("SIMPLEFOC_SIM_VERBOSE") != nullptr;
    SimpleFOCDebug::enable(&Serial);
    int fail = 0;

    printf("SimpleFOC host simulation: 2-phase hybrid stepper, p=50, R=1.7 ohm, L=2.6 mH,\n"
           "Kt=0.1729 N m/A, J=3e-5 kg m^2, 24 V, 20 kHz, 1/16 steps, 40 mm/rev\n\n");

    printf("A. current steps 0 -> 1.5 -> -1.5 A, rotor held, foc_current, ideal angle\n");
    for (float bw : {500.0f, CURRENT_BW, 1500.0f}) {
        CurrentResult c = run_current_step(dir, bw);
        printf("   bandwidth %4.0f Hz: rise 10-90%% %.2f ms, overshoot %.1f %%, "
               "steady iq error %.1f mA rms, id %.1f mA rms\n",
               bw, c.rise_ms, c.overshoot_pct, c.rms_err_ma, c.id_rms_ma);
        if (bw == CURRENT_BW && (c.rise_ms > 0.6 || c.rms_err_ma > 30)) fail = 1;
    }

    struct { const char *name; double dist, v, a; } moves[] = {
        {"fast", 50, 500, 20000}, {"medium", 50, 150, 5000}, {"slow", 2, 5, 1000}};
    const char *modes[] = {"staircase", "interp_ff", "interp_ffa", "openloop", "openloop_interp"};
    printf("\nB/C. step following (error vs the continuous commanded path, belt um)\n");
    for (auto &m : moves) {
        printf("   %s: %g mm at %g mm/s, %g mm/s^2, out and back\n", m.name, m.dist, m.v, m.a);
        for (int mode = 0; mode < N_FOLLOW; mode++) {
            char name[64];
            snprintf(name, sizeof(name), "follow_%s_%s", m.name, modes[mode]);
            FollowResult f = run_follow(dir, name, (Follow)mode, m.dist, m.v, m.a);
            printf("     %-15s pos err rms %7.2f um max %7.2f um | iq track %6.1f mA rms | "
                   "id %5.1f mA rms | peak %.2f A\n",
                   modes[mode], f.rms_um, f.max_um, f.iq_err_rms_ma, f.id_rms_ma, f.peak_a);
            // limits for the ideal-sensor reference (regressions in the
            // shim or a re-pin show up here)
            if (mode == INTERP_FF && (f.rms_um > 40 || f.iq_err_rms_ma > 40)) fail = 1;
            if (mode == INTERP_FFA) {
                printf("       shadow MXLEMMING angle error above 1 rev/s: flux from KV %.1f deg rms, "
                       "flux set %.1f deg rms\n", f.obs_kv_rms_deg, f.obs_psi_rms_deg);
                printf("       flux set, by speed (rev/s <):");
                for (auto &b : f.obs_bins) printf(" %g:%.1f", b.first, b.second);
                printf(" deg rms\n");
            }
        }
    }

    printf("\nD. MXLEMMING observer as the loop's sensor (velocity mode)\n");
    ObserverLoopResult d0 = run_observer_loop(dir, "observer_from_standstill", true, false);
    printf("   from standstill, target 0 -> 2 rev/s: %s\n",
           d0.started ? "reached the target" : "did not start (no back-EMF to observe)");
    for (int psi = 0; psi < 2; psi++) {
        ObserverLoopResult d = run_observer_loop(dir, psi ? "observer_handover_psi" : "observer_handover_kv",
                                                 psi, true);
        printf("   hand-over at 4 rev/s, ramp to 0 (flux %s): ", psi ? "set" : "from KV");
        if (d.lost_at_revs > 0)
            printf("lost at %.2f rev/s (%.0f mm/s), %.1f deg rms before\n", d.lost_at_revs,
                   d.lost_at_revs * 40, d.rms_deg_above);
        else
            printf("held to standstill, %.1f deg rms\n", d.rms_deg_above);
    }

    printf("\nP. Kiln's MIT patches to SimpleFOC (klipper/mcu-deps/simplefoc/patches/)\n");
    fail |= patch_flux_linkage();
    patch_applied_voltage();
    fail |= patch_circular_limit(dir);
    fail |= patch_nonblocking_init();

    double ns_i, ns_o;
    time_loop(ns_i, ns_o);
    printf("\nE. host cost of loopFOC()+move(), angle mode, -O2: ideal sensor %.0f ns, "
           "observer %.0f ns per call\n", ns_i, ns_o);

    printf("\n%s\n", fail ? "FAIL: an ideal-sensor scenario missed its limit" : "ok");
    return fail;
}
