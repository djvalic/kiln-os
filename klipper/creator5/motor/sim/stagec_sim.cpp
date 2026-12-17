// SPDX-License-Identifier: GPL-3.0-or-later
//
// Host simulation of stage C (docs/creator5/stagec.md): the step glue
// (stepglue.c, built with STEPGLUE_STAGEC) in mode STEPGLUE_MODE_HYBRID
// drives the two-phase hybrid stepper model (hybrid_stepper.h) from a step
// stream, through the glue's hardware interface, which this file provides
// as stepglue_sim.cpp does. The model can differ from what the firmware is
// told (resistance, inductance, dead time, current sense gain, offset and
// noise), and the rotor can be blocked.
//
// usage: stagec_sim [--steps DIR] [--csv DIR]
//   --steps DIR: Klipper's step streams (stepgen) for the stage B moves
//   --csv DIR: one CSV per run of the hybrid on the stage B moves, the
//     crossover ramp and the stall runs
// Exit status 1 if a check misses its limit (the CHECK lines).
#include <chrono>
#include <cinttypes>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <vector>

#include "hybrid_stepper.h"
#include "stagec.h"
#include "stepglue.h"
#include "stepglue_foc.h"
#include "stepglue_scenarios.h"

static const double FREQ = 600e6;
static const double TS = 50e-6;
static const double MM_PER_RAD = SG_ROTATION / (2 * M_PI);
static const double SENSE_LSB = 10.0 / 4096;
static const double STEP_MM = SG_STEP_DIST;
static const double FULL_STEP_MM = SG_ROTATION / 200.0;

// The highest winding voltage: the Creator 5's drive scheme (two 2.5 us
// windows a period, stepglue.md section 11); -DSIM_VLIMIT_MV= for others
#ifndef SIM_VLIMIT_MV
#define SIM_VLIMIT_MV 21600
#endif
extern "C" const struct stepglue_board stepglue_board = {
    3, 600000000u, 20000, 1, 24000, {2000, 2000, 1500}, {2500, 2500, 2000}, SIM_VLIMIT_MV};

// ---- the hardware interface (as stepglue_sim.cpp) ----

struct HwChan {
    bool on = false;
    float pending[4] = {0.5f, 0.5f, 0.5f, 0.5f}, active[4] = {0.5f, 0.5f, 0.5f, 0.5f};
    float ia = 0, ib = 0;
};
static HwChan g_hw[STEPGLUE_MAX_CHANNELS];
static uint32_t g_clock;
static int g_fb_mismatch, g_fb_runs; // hybrid runs whose fallback record disagreed / with a fallback

extern "C" {
uint32_t stepglue_hw_clock(void) { return g_clock; }
int stepglue_hw_pwm_setup(uint8_t ch) { return ch < STEPGLUE_MAX_CHANNELS ? 0 : -1; }
void stepglue_hw_pwm_write(uint8_t ch, const float duty[4])
{
    if (g_hw[ch].on)
        memcpy(g_hw[ch].pending, duty, sizeof(g_hw[ch].pending));
}
void stepglue_hw_pwm_on(uint8_t ch)
{
    g_hw[ch].on = true;
    for (float &d : g_hw[ch].pending) d = 0.5f;
}
void stepglue_hw_pwm_off(uint8_t ch)
{
    g_hw[ch].on = false;
    for (int i = 0; i < 4; i++) g_hw[ch].pending[i] = g_hw[ch].active[i] = 0.5f;
}
int stepglue_hw_sense(uint8_t ch, float *ia, float *ib)
{
    *ia = g_hw[ch].ia;
    *ib = g_hw[ch].ib;
    return 0;
}
}

// ---- moves, steps and the commanded path ----

struct Move { double dist, v, a, dwell; };
struct Scenario {
    std::string name, what;
    double lead = SG_LEAD; // s at rest before the first move
    std::vector<Move> moves;
};

struct Step { uint64_t clock; int dir; };
struct Stream {
    std::vector<Step> steps;
    std::vector<double> ref; // mm, at SG_REF_HZ from t = 0
    bool klipper = false;
    double ref_at(double t) const
    {
        double x = t * SG_REF_HZ;
        if (x <= 0) return ref.front();
        size_t i = (size_t)x;
        if (i + 1 >= ref.size()) return ref.back();
        double f = x - i;
        return ref[i] * (1 - f) + ref[i + 1] * f;
    }
};

// Klipper's queue_step commands, expanded as src/stepper.c does (stepgen's files)
static bool load_klipper(const std::string &dir, const std::string &name, Stream &st)
{
    std::string path = dir + "/" + name + ".steps";
    FILE *f = fopen(path.c_str(), "r");
    if (!f) return false;
    char line[256];
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == 'q') {
            unsigned long long first;
            long interval, count, add;
            int dir;
            if (sscanf(line + 1, "%llu %ld %ld %ld %d", &first, &interval, &count, &add, &dir) != 5)
                continue;
            uint64_t t = first;
            long iv = interval + add;
            for (long i = 0; i < count; i++) {
                st.steps.push_back({t, dir});
                t += iv;
                iv += add;
            }
        } else if (line[0] == 'r') {
            st.ref.push_back(atof(line + 1));
        }
    }
    fclose(f);
    st.klipper = true;
    return !st.ref.empty();
}

// Trapezoids from rest to rest, a step at each half-step crossing (what
// Klipper's itersolve does before compression)
static void make_steps(const Scenario &s, Stream &st)
{
    struct Seg { double t0, t1, p0, v0, a; };
    std::vector<Seg> segs;
    double t = s.lead, pos = 0;
    segs.push_back({0, t, 0, 0, 0});
    for (const Move &m : s.moves) {
        double d = std::fabs(m.dist), r = m.dist < 0 ? -1 : 1;
        if (d > 0) {
            double v = m.v, ta = v / m.a;
            if (m.a * ta * ta > d) { ta = std::sqrt(d / m.a); v = m.a * ta; }
            double tc = (d - m.a * ta * ta) / v;
            segs.push_back({t, t + ta, pos, 0, r * m.a});
            double p1 = pos + r * 0.5 * m.a * ta * ta;
            segs.push_back({t + ta, t + ta + tc, p1, r * v, 0});
            segs.push_back({t + ta + tc, t + 2 * ta + tc, p1 + r * v * tc, r * v, -r * m.a});
            t += 2 * ta + tc;
            pos += m.dist;
        }
        segs.push_back({t, t + m.dwell, pos, 0, 0});
        t += m.dwell;
    }
    double end = t + SG_TAIL;
    size_t si = 0;
    auto at = [&](double tt) {
        while (si + 1 < segs.size() && tt >= segs[si].t1) si++;
        while (si > 0 && tt < segs[si].t0) si--;
        const Seg &g = segs[si];
        if (tt >= g.t1) return pos;
        double dt = tt - g.t0;
        return g.p0 + g.v0 * dt + 0.5 * g.a * dt * dt;
    };
    for (int k = 0; k < (int)(end * SG_REF_HZ); k++) st.ref.push_back(at((double)k / SG_REF_HZ));
    si = 0;
    long sp = 0;
    double prev = 0;
    const double dt = 2e-7;
    for (double tt = dt; tt < end; tt += dt) {
        double p = at(tt) / STEP_MM;
        while (p > sp + 0.5) {
            double f = (sp + 0.5 - prev) / (p - prev);
            st.steps.push_back({(uint64_t)std::llround((tt - dt + f * dt) * FREQ), 1});
            sp++;
        }
        while (p < sp - 0.5) {
            double f = (prev - (sp - 0.5)) / (prev - p);
            st.steps.push_back({(uint64_t)std::llround((tt - dt + f * dt) * FREQ), -1});
            sp--;
        }
        prev = p;
    }
}

// ---- one run ----

// How the motor and the board differ from what the firmware is told
struct PlantErr {
    double R = 1, L = 1, Kt = 1;   // scales of the model's values
    double Vdt = 0.24;             // V, the model's dead-time loss
    double gain_a = 1, gain_b = 1; // current sense gain
    double off_a = 0, off_b = 0;   // A, current sense offset left after calibration
    double noise = 0.010;          // A rms
    double Jm = 0, Kb = 0, Cb = 0; // a belt (hybrid_stepper.h): rotor inertia, stiffness, damping
};

struct RunOpts {
    uint8_t mode = STEPGLUE_MODE_HYBRID;
    uint16_t run_ma = 1200, hold_ma = 600;
    int16_t lead_us = 75;
    PlantErr err;
    bool known = true;     // the firmware is told the stock values and the dead-time loss (0.24 V)
    bool identify = false; // the start-up identification before the first move
    bool ident_apply = true; // ... its results used (else only reported)
    bool sense_told = true; // the firmware is told the sense offset is 0 (else it learns it first)
    bool cfg_set = false;
    stagec_config cfg;
    double block_t = -1;   // the rotor blocked from this time on
    double load_t = -1, load_nm = 0; // a constant load torque from this time on
    double jitter_us = 2;
    const char *csv = nullptr;
    double dc_t0 = -1, dc_t1 = -1; // s: the plant's mean phase currents over this window
};

struct Event { double t; int to_closed; };

struct RunResult {
    double rms_um = 0, max_um = 0;          // whole run, after 20 ms
    double cl_rms_um = 0, cl_max_um = 0;    // while closed (blend complete)
    double obs_rms_deg = 0, obs_max_deg = 0;// tracker vs rotor, el., above the crossover
    double peak_a = 0, sat_pct = 0, closed_pct = 0;
    int handovers = 0, fallbacks = 0, stalls = 0, reclosures = 0;
    double stall_t = -1;                    // first stall
    double stall_lag_um = 0;                // the rotor behind the path then
    double final_um = 0;                    // rotor against the path at the end
    long steps_seen = 0;
    int fault = 0;
    double ident_r = 0, ident_l = 0, ident_vdt = 0;
    double r_end = 0, l_end = 0, ke_end = 0, vdt_end = 0;
    int ident_flags = 0;
    int fb_count = 0, fb_why = 0;           // the last fallback's record
    stagec_missed mh = {};                  // the last missed handover's record
    stagec_dropped dr = {};                 // the last dropped re-close's record
    stagec_fallback fb = {};                // the last fallback's record
    // handover transients: largest change of the error within 20 ms after a
    // handover start, and the largest torque deviation there (the torque's
    // 1 ms mean against what the path needs); torque_ripple: the same
    // deviation's largest value elsewhere while moving
    double ho_err_um = 0, ho_torque = 0, torque_ripple = 0;
    double max_load_deg = 0;
    double tq_noise_cl = 0, tq_noise_ol = 0; // rms torque less its 2 ms mean, closed / open (N m)
    double dc_a = 0, dc_b = 0;              // the plant's mean phase currents over dc_t0..dc_t1
};

struct Stats {
    double s2 = 0, mx = 0;
    long n = 0;
    void add(double x) { s2 += x * x; n++; mx = std::max(mx, std::fabs(x)); }
    double rms() const { return n ? std::sqrt(s2 / n) : 0; }
};

static HybridStepper *g_plant;
static float sensor_angle()
{
    double a = std::fmod(g_plant->s.th, 2 * M_PI);
    return (float)(a < 0 ? a + 2 * M_PI : a);
}

static double wrap_pi(double a)
{
    a = std::fmod(a + M_PI, 2 * M_PI);
    return a < 0 ? a + M_PI : a - M_PI;
}

// STAGEC_TUNE="key=value,..." overrides the defaults (for tuning by hand)
static void tune_env(stagec_config &c)
{
    const char *e = getenv("STAGEC_TUNE");
    if (!e) return;
    std::string s(e);
    size_t p = 0;
    while (p < s.size()) {
        size_t q = s.find(',', p);
        std::string kv = s.substr(p, q == std::string::npos ? std::string::npos : q - p);
        p = q == std::string::npos ? s.size() : q + 1;
        size_t eq = kv.find('=');
        if (eq == std::string::npos) continue;
        std::string k = kv.substr(0, eq);
        float v = (float)atof(kv.c_str() + eq + 1);
#define T(name) if (k == #name) c.name = (decltype(c.name))v;
        T(up_rps) T(down_rps) T(blend_ms) T(down_blend_ms) T(lost_blend_ms) T(reclose_blend_ms) T(fast_lag_deg) T(lag_acc_deg) T(speed_acc_ms) T(vlim_q_min) T(pll_hz) T(pos_kp) T(vel_kp) T(vel_ki)
        T(flux_tol) T(pll_tol_deg) T(lost_deg) T(lost_ms) T(stall_deg) T(stall_ms) T(stall_min_rps)
        T(stall_fault) T(online) T(flux_gain) T(ff_advance) T(primed_ms) T(accel_ff) T(fw_share) T(iq_vclamp) T(lag_fade_ms)
#undef T
    }
}

static RunResult run(const Stream &st, const RunOpts &o_in)
{
    RunOpts o = o_in;
    // STAGEC_BELT_KB=<N m/rad>: every run on a belt of that stiffness (as
    // --belt's, for the tables; an experiment, not a check)
    if (const char *kbe = getenv("STAGEC_BELT_KB")) {
        const double kb = atof(kbe), Jm = 5.4e-6, J = 3.0e-5;
        if (kb > 0 && o.err.Kb == 0) {
            o.err.Jm = Jm;
            o.err.Kb = kb;
            o.err.Cb = 2 * 0.02 * std::sqrt(kb * Jm * (J - Jm) / J);
        }
    }
    if (!o.cfg_set) {
        stagec_default_config(&o.cfg);
        o.cfg_set = true;
    }
    tune_env(o.cfg);
    RunResult res;
    stepglue_reset();
    for (auto &h : g_hw) h = HwChan();
    stepglue_foc_blocking_calls = 0;
    HybridStepperParams pp;
    // STAGEC_MOTOR="R,L,ke": another motor (ohm, H, V s/rad), the plant and
    // what the firmware is told (the printer's X: 1.60,0.0030,0.22)
    double mR = 1.7, mL = 2.6e-3, mK = 0.1729;
    if (const char *me = getenv("STAGEC_MOTOR"))
        sscanf(me, "%lf,%lf,%lf", &mR, &mL, &mK);
    pp.R = mR;
    pp.L = mL;
    pp.Kt = mK;
    pp.R *= o.err.R;
    pp.L *= o.err.L;
    pp.Kt *= o.err.Kt;
    pp.Vdt = o.err.Vdt;
    pp.Jm = o.err.Jm;
    pp.Kb = o.err.Kb;
    pp.Cb = o.err.Cb;
    // STAGEC_J_SCALE=<x>: the load's inertia this many times the model's
    // (an experiment, not a check)
    if (const char *js = getenv("STAGEC_J_SCALE"))
        if (atof(js) > 0)
            pp.J *= atof(js);
    // STAGEC_DRAG="Tc,B": the load's Coulomb friction (N m) and viscous drag
    // (N m s/rad) instead of the model's (an experiment)
    if (const char *de = getenv("STAGEC_DRAG"))
        sscanf(de, "%lf,%lf", &pp.Tc, &pp.B);
    HybridStepper plant(pp);
    g_plant = &plant;
    std::mt19937 rng(12345);
    std::normal_distribution<double> noise(0.0, 1.0);
    std::uniform_real_distribution<double> jit(0.0, o.jitter_us * 1e-6 * FREQ);
    double dc_sa = 0, dc_sb = 0;
    long dc_n = 0;
    auto sense = [&](double i, double g, double off) {
        return std::round((i * g + off + o.err.noise * noise(rng)) / SENSE_LSB) * SENSE_LSB;
    };

    g_clock = 1000;
    // the firmware is told the stock values
    stepglue_config cfg = {SG_MICROSTEPS, 50, (uint32_t)(mR * 1000 + 0.5), (uint32_t)(mL * 1e6 + 0.5),
                           (uint32_t)(mK * 1e6 + 0.5), o.lead_us};
    if (stepglue_configure(0, &cfg) || stepglue_set_current(0, o.run_ma, o.hold_ma, 500)) {
        res.fault = -1;
        return res;
    }
    stepglue_set_angle_sensor(0, sensor_angle);
    if (o.sense_told && stepglue_set_sense_offset(0, 0, 0)) { res.fault = -1; return res; }
    if (stepglue_set_mode(0, o.mode)) { res.fault = -2; return res; }
    for (uint32_t w; (w = stepglue_init_step(0));) g_clock += (uint32_t)(w * (FREQ / 1e6));
    if (o.mode == STEPGLUE_MODE_HYBRID) {
        if (o.cfg_set) stagec_set_config(0, &o.cfg);
        if (o.known) stagec_set_motor(0, (float)mR, (float)mL, (float)mK, 0.24f);
        if (o.identify) stagec_identify(0, o.ident_apply);
    }
    stepglue_pin_enable(0, 1);
    stagec_config cfgc;
    stagec_default_config(&cfgc);
    if (o.cfg_set) cfgc = o.cfg;

    uint32_t base_clock = (uint32_t)(0x100000000ULL - (uint64_t)(0.5 * FREQ));
    FILE *csv = o.csv ? fopen(o.csv, "w") : nullptr;
    if (csv) fprintf(csv, "t,ref_mm,pos_mm,err_um,state,alpha,load_deg,obs_err_deg,i_peak,ia,ib,id_true,iq_true,torque,vel_mms\n");
    size_t si = 0;
    int cur_dir = 1;
    std::vector<uint64_t> stamps(st.steps.size());
    for (size_t i = 0; i < st.steps.size(); i++) stamps[i] = st.steps[i].clock + (uint64_t)jit(rng);
    Stats err, cl, obs;
    long sat = 0, ticks = 0, closed = 0;
    const double end = st.ref.size() / (double)SG_REF_HZ;
    const int N = (int)(end / TS);
    std::vector<float> err_tr(N), torque_tr(N);
    std::vector<uint8_t> state_tr(N), moving_tr(N);
    std::vector<Event> events;
    int prev_state = STAGEC_OPEN;
    bool blocked = false;
    struct stepglue_status gst;
    stepglue_get_status(0, &gst);
    int k = 0;
    for (; k < N; k++) {
        const double t = k * TS;
        const uint64_t sample = (uint64_t)std::llround(t * FREQ);
        while (si < st.steps.size() && stamps[si] <= sample) {
            if (st.steps[si].dir != cur_dir) {
                cur_dir = st.steps[si].dir;
                stepglue_pin_dir(0, cur_dir > 0);
            }
            // runs late (stamps[si]), stamped with its scheduled time
            g_clock = base_clock + (uint32_t)stamps[si];
            stepglue_pin_step(0, base_clock + (uint32_t)st.steps[si].clock);
            si++;
        }
        if (o.load_t >= 0 && t >= o.load_t) plant.p_.T_load = o.load_nm;
        if (o.block_t >= 0 && t >= o.block_t && !blocked) {
            blocked = true;
            plant.p_.locked = true;
            plant.s.w = 0;
        }
        const double the_sample = pp.pole_pairs * plant.s.th;
        g_hw[0].ia = (float)sense(plant.s.ia, o.err.gain_a, o.err.off_a);
        g_hw[0].ib = (float)sense(plant.s.ib, o.err.gain_b, o.err.off_b);
        g_clock = base_clock + (uint32_t)sample;
        stepglue_control(g_clock);
        stagec_status sst;
        int state = STAGEC_OPEN;
        if (o.mode == STEPGLUE_MODE_HYBRID) {
            stagec_get_status(0, &sst);
            state = sst.state;
            res.handovers += sst.handovers;
            res.reclosures += sst.reclosures;
            res.fallbacks += sst.fallbacks;
            res.stalls += sst.stalls;
            res.max_load_deg = std::max(res.max_load_deg, sst.max_load_angle * 180 / M_PI);
            if (sst.stalls && res.stall_t < 0) {
                res.stall_t = t;
                res.stall_lag_um = (st.ref_at(t) - plant.s.th * MM_PER_RAD) * 1e3;
            }
            if (state == STAGEC_TO_CLOSED && prev_state == STAGEC_OPEN) events.push_back({t, 1});
            if (state == STAGEC_TO_OPEN && prev_state != STAGEC_TO_OPEN) events.push_back({t, 0});
            prev_state = state;
        }
        if ((res.fault = stepglue_fault()))
            break;
        const HwChan &h = g_hw[0];
        plant.step((h.active[1] - h.active[0]) * pp.Vbus, (h.active[3] - h.active[2]) * pp.Vbus, TS);
        if (!h.on) plant.s.ia = plant.s.ib = 0;
        memcpy(g_hw[0].active, g_hw[0].pending, sizeof(g_hw[0].active));

        const double tn = t + TS, pos = plant.s.th * MM_PER_RAD;
        const double e = (pos - st.ref_at(tn)) * 1e3;
        err_tr[k] = (float)e;
        state_tr[k] = (uint8_t)state;
        moving_tr[k] = st.ref_at(tn) != st.ref_at(t);
        torque_tr[k] = (float)plant.torque();
        if (tn > 0.02) err.add(e);
        if (state == STAGEC_CLOSED) { cl.add(e); closed++; }
        double rps = 0;
        if (k > 0) rps = std::fabs(st.ref_at(tn) - st.ref_at(t)) / TS / SG_ROTATION;
        double oe = 0;
        if (o.mode == STEPGLUE_MODE_HYBRID) {
            oe = wrap_pi(sst.est_angle - the_sample) * 180 / M_PI;
            if (rps > cfgc.up_rps && !blocked && !(o.load_t >= 0 && t >= o.load_t)) obs.add(oe);
        }
        res.peak_a = std::max(res.peak_a, std::max(std::fabs(plant.s.ia), std::fabs(plant.s.ib)));
        if (tn > o.dc_t0 && tn < o.dc_t1) { dc_sa += plant.s.ia; dc_sb += plant.s.ib; dc_n++; }
        if (k % 20 == 0) {
            stepglue_get_status(0, &gst);
            sat += gst.saturated;
        }
        ticks++;
        if (csv && k % 2 == 0) {
            stepglue_debug dbg;
            stepglue_get_debug(0, &dbg);
            fprintf(csv, "%.5f,%.5f,%.5f,%.2f,%d,%.3f,%.2f,%.2f,%.3f,%.3f,%.3f,%.3f,%.3f,%.4f,%.1f\n", tn,
                    st.ref_at(tn), pos, e, state, o.mode == STEPGLUE_MODE_HYBRID ? sst.alpha : 0.0,
                    o.mode == STEPGLUE_MODE_HYBRID ? sst.load_angle * 180 / M_PI : 0.0, oe,
                    std::max(std::fabs(plant.s.ia), std::fabs(plant.s.ib)), plant.s.ia, plant.s.ib,
                    plant.id(), plant.iq(), plant.torque(), dbg.velocity * STEP_MM);
        }
    }
    if (csv) fclose(csv);
    stepglue_get_status(0, &gst);
    res.steps_seen = gst.position;
    res.final_um = (plant.s.th * MM_PER_RAD - st.ref.back()) * 1e3;
    res.rms_um = err.rms();
    res.max_um = err.mx;
    res.cl_rms_um = cl.rms();
    res.cl_max_um = cl.mx;
    res.obs_rms_deg = obs.rms();
    res.obs_max_deg = obs.mx;
    res.sat_pct = 100.0 * sat / std::max(1L, ticks);
    res.closed_pct = 100.0 * closed / std::max(1L, ticks);
    if (o.mode == STEPGLUE_MODE_HYBRID) {
        stagec_status sst;
        stagec_get_status(0, &sst);
        // what came since the loop's last query
        res.handovers += sst.handovers;
        res.reclosures += sst.reclosures;
        res.fallbacks += sst.fallbacks;
        res.stalls += sst.stalls;
        res.ident_r = sst.ident_r;
        res.ident_l = sst.ident_l;
        res.ident_vdt = sst.ident_vdt;
        res.ident_flags = sst.flags & (STAGEC_ST_IDENT_DONE | STAGEC_ST_IDENT_FAIL);
        res.r_end = sst.r;
        res.l_end = sst.l;
        res.ke_end = sst.ke;
        res.vdt_end = sst.vdt;
        stagec_fallback fb;
        stagec_get_fallback(0, &fb);
        res.fb_count = fb.count;
        res.fb_why = fb.why;
        stagec_get_missed(0, &res.mh);
        stagec_get_dropped(0, &res.dr);
        stagec_get_fallback(0, &res.fb);
    }
    // the fallback record keeps count with the status's counter, and says why
    if (res.fb_count != res.fallbacks || (res.fallbacks && !res.fb_why))
        g_fb_mismatch++;
    if (res.fallbacks)
        g_fb_runs++;
    // handover transients: the torque (1 ms mean) against what the path
    // needs (J a + B w + Coulomb friction, the model's own values), within
    // 20 ms of each handover start, and the same elsewhere while moving
    const int win = (int)(0.020 / TS), avg = (int)(0.0005 / TS);
    auto need = [&](int i) {
        const double t = (i + 1) * TS, h = 2 * TS;
        double w = (st.ref_at(t + h) - st.ref_at(t - h)) / (2 * h) / MM_PER_RAD;
        double a = (st.ref_at(t + h) - 2 * st.ref_at(t) + st.ref_at(t - h)) / (h * h) / MM_PER_RAD;
        return pp.J * a + pp.B * w + pp.Tc * std::tanh(w / 0.05);
    };
    auto bump = [&](int i) {
        double m = 0;
        int n = 0;
        for (int j = std::max(0, i - avg); j <= std::min(k - 1, i + avg); j++) { m += torque_tr[j]; n++; }
        return std::fabs(m / std::max(1, n) - need(i));
    };
    std::vector<uint8_t> near(k + 1, 0);
    for (const Event &ev : events) {
        int i0 = (int)(ev.t / TS);
        double e0 = err_tr[std::min(i0, k - 1)];
        for (int i = i0; i < std::min(k, i0 + win); i++) {
            near[i] = 1;
            res.ho_err_um = std::max(res.ho_err_um, std::fabs(err_tr[i] - e0));
            res.ho_torque = std::max(res.ho_torque, bump(i));
        }
    }
    // the noise: torque less its 1 ms mean, rms in closed and in open loop
    Stats ncl, nol;
    for (int i = (int)(0.02 / TS); i < k; i += 3) {
        if (!near[i] && moving_tr[i]) res.torque_ripple = std::max(res.torque_ripple, bump(i));
        double m = 0;
        int n = 0;
        for (int j = std::max(0, i - avg); j <= std::min(k - 1, i + avg); j++) { m += torque_tr[j]; n++; }
        double ts = torque_tr[i] - m / std::max(1, n);
        if (state_tr[i] == STAGEC_CLOSED) ncl.add(ts);
        else if (state_tr[i] == STAGEC_OPEN && moving_tr[i]) nol.add(ts);
    }
    res.tq_noise_cl = ncl.rms();
    res.tq_noise_ol = nol.rms();
    res.dc_a = dc_n ? dc_sa / dc_n : 0;
    res.dc_b = dc_n ? dc_sb / dc_n : 0;
    return res;
}

// ---- checks ----

static int g_fail;
#define CHECK(cond, ...) do { \
        bool ok_ = (cond); printf("   %s ", ok_ ? "ok  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); \
        if (!ok_) g_fail = 1; } while (0)

static Scenario scen(const char *name, const char *what, std::vector<Move> moves, double lead = SG_LEAD)
{
    Scenario s;
    s.name = name;
    s.what = what;
    s.moves = moves;
    s.lead = lead;
    return s;
}

static Scenario from_sg(const sg_scenario &g)
{
    Scenario s;
    s.name = g.name;
    s.what = g.what;
    for (int i = 0; i < g.n; i++) s.moves.push_back({g.moves[i].dist, g.moves[i].v, g.moves[i].a, g.moves[i].dwell});
    return s;
}

static void unit_checks()
{
    printf("U. the hybrid mode in the glue (no motor model)\n");
    stepglue_reset();
    for (auto &h : g_hw) h = HwChan();
    g_clock = 0;
    stepglue_config cfg = {16, 50, 1700, 2600, 172900, 75};
    stepglue_configure(0, &cfg);
    stepglue_set_current(0, 1200, 600, 100);
    CHECK(stepglue_set_mode(0, STEPGLUE_MODE_HYBRID) == STEPGLUE_OK, "mode 3 (hybrid) accepted with stage C built in");
    CHECK(stepglue_set_mode(0, STEPGLUE_MODE_OPEN_LOOP) == STEPGLUE_E_STATE, "changing from hybrid to open loop refused");
    uint32_t calls = 0;
    for (uint32_t w; (w = stepglue_init_step(0)); calls++) g_clock += w * 600;
    stepglue_status st;
    stepglue_get_status(0, &st);
    CHECK((st.flags & STEPGLUE_ST_READY) && stepglue_foc_blocking_calls == 0,
          "stage C's SimpleFOC start-up stepped: ready after %u calls, no blocking call", calls + 1);
    stagec_status sst;
    stagec_get_status(0, &sst);
    CHECK(sst.state == STAGEC_OPEN && std::fabs(sst.r - 1.7f) < 1e-6 && sst.vdt == 0,
          "starts in open loop with the configured values (R %.2f ohm, dead-time loss unknown: %.2f V)", sst.r, sst.vdt);
    CHECK(stagec_identify(1, 1) == -1, "identification on a channel without stage C refused");
    stepglue_pin_enable(0, 1);
    uint32_t clk = g_clock;
    for (int i = 0; i < 10; i++) { clk += 30000; g_clock = clk; stepglue_control(clk); }
    CHECK(g_hw[0].on && !stepglue_fault(), "energized by the enable pin, no fault");
    printf("\n");
}

extern "C" float stagec_test_kick;

int main(int argc, char **argv)
{
    std::string steps_dir, csv_dir;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--steps") && i + 1 < argc) steps_dir = argv[++i];
        else if (!strcmp(argv[i], "--csv") && i + 1 < argc) csv_dir = argv[++i];
    }
    stagec_config def;
    stagec_default_config(&def);
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--b2b"))
            continue;
        // Experiment: the bench's sweep, back to back (no dwell between the
        // moves), 1.8 A hybrid; STAGEC_TUNE / STAGEC_BELT_KB apply (not a check);
        // STAGEC_B2B_DWELL=<s>: a stop between the moves instead
        const char *dw = getenv("STAGEC_B2B_DWELL");
        const double b2b_dwell = dw ? atof(dw) : 0;
        printf("back-to-back experiment: 6 x 200 mm at 600 mm/s, no dwell, 1.8 A hybrid\n"
               "   accel  | ho  re-closed  dropped  fb  st | closed %%  cut %%  peak A  load max deg | err rms/max um\n");
        // STAGEC_B2B_ACCS="a,b,...": these accelerations instead
        std::vector<double> accs = {5000.0, 10000.0, 20000.0, 30000.0};
        if (const char *ae = getenv("STAGEC_B2B_ACCS")) {
            accs.clear();
            for (const char *q = ae; *q; ) {
                accs.push_back(atof(q));
                const char *cm = strchr(q, ',');
                if (!cm) break;
                q = cm + 1;
            }
        }
        // STAGEC_B2B_SPEED=<mm/s>, STAGEC_B2B_DIST=<mm>: the moves' speed and
        // length (a diagonal drives one motor at 1.41 times the toolhead's)
        const char *spe = getenv("STAGEC_B2B_SPEED"), *dse = getenv("STAGEC_B2B_DIST");
        const double b2b_speed = spe ? atof(spe) : 600, b2b_dist = dse ? atof(dse) : 200;
        // STAGEC_B2B_PRE="dist,speed,accel": a move before the first, joined
        // to it with no stop (the bench's X move into a diagonal)
        double pre[3] = {0, 0, 0};
        if (const char *pe = getenv("STAGEC_B2B_PRE"))
            sscanf(pe, "%lf,%lf,%lf", &pre[0], &pre[1], &pre[2]);
        for (double acc : accs) {
            std::vector<Move> mv;
            if (pre[0] != 0)
                mv.push_back({pre[0], pre[1], pre[2] > 0 ? pre[2] : acc, 0});
            for (int k = 0; k < 6; k++)
                mv.push_back({k & 1 ? -b2b_dist : b2b_dist, b2b_speed, acc, k == 5 ? 0.05 : b2b_dwell});
            Scenario sb = scen("b2b", "", mv);
            Stream st;
            make_steps(sb, st);
            RunOpts o;
            o.run_ma = 1800;
            o.hold_ma = 900;
            // STAGEC_B2B_ERR="key=value,...": the plant's errors (PlantErr:
            // R, L, Kt scales, Vdt, gain_a/b, off_a/b in A, noise);
            // STAGEC_B2B_LEARN=1: the firmware learns the sense offset
            if (const char *ee = getenv("STAGEC_B2B_ERR")) {
                std::string es(ee);
                size_t q0 = 0;
                while (q0 < es.size()) {
                    size_t q1 = es.find(',', q0);
                    std::string kv = es.substr(q0, q1 == std::string::npos ? std::string::npos : q1 - q0);
                    q0 = q1 == std::string::npos ? es.size() : q1 + 1;
                    size_t eq = kv.find('=');
                    if (eq == std::string::npos) continue;
                    std::string k = kv.substr(0, eq);
                    double v = atof(kv.c_str() + eq + 1);
#define E(name) if (k == #name) o.err.name = v;
                    E(R) E(L) E(Kt) E(Vdt) E(gain_a) E(gain_b) E(off_a) E(off_b) E(noise)
#undef E
                }
            }
            if (const char *le = getenv("STAGEC_B2B_LEARN"))
                o.sense_told = atoi(le) == 0;
            // STAGEC_B2B_CSV=<path>: the trace of the last acceleration's run
            if (const char *ce = getenv("STAGEC_B2B_CSV"))
                if (acc == accs.back()) o.csv = ce;
            // STAGEC_B2B_CAPON=<bits>: the capture's triggers (STAGEC_CAP_ON_*; default a fault)
            const char *coe = getenv("STAGEC_B2B_CAPON");
            stagec_capture_arm(0, coe ? atoi(coe) : STAGEC_CAP_ON_FAULT, STAGEC_CAP_BRAKE_RPS);
            // STAGEC_B2B_KICK=<A>: the velocity integrator knocked off once at cruise
            if (const char *kk = getenv("STAGEC_B2B_KICK"))
                stagec_test_kick = atof(kk);
            RunResult r = run(st, o);
            // STAGEC_B2B_CAPTURE=<path>: the capture after the last acceleration's run
            if (const char *cpe = getenv("STAGEC_B2B_CAPTURE"))
                if (acc == accs.back()) {
                    FILE *cf = fopen(cpe, "w");
                    if (cf) {
                        uint8_t cst = 0;
                        uint16_t ctr = 0;
                        stagec_cap_sample smp;
                        fprintf(cf, "i,load,terr,flux,we,wt,acc,iq_sp,id_sp,iq,id,state,alpha,vd_ff,vq_ff,vd,vq,ke,vel_int\n");
                        for (uint16_t i = 0; i < STAGEC_CAP_N; i++) {
                            stagec_capture_get(0, i, &cst, &ctr, &smp);
                            fprintf(cf, "%u,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%u,%u,%d,%d,%d,%d,%d,%d\n", i, smp.load, smp.terr,
                                    smp.flux, smp.we, smp.wt, smp.acc, smp.iq_sp, smp.id_sp, smp.iq, smp.id,
                                    smp.state, smp.alpha, smp.vd_ff, smp.vq_ff, smp.vd, smp.vq, smp.ke,
                                    smp.vel_int);
                        }
                        fprintf(cf, "# state %u trig %u\n", cst, ctr);
                        fclose(cf);
                    }
                }
            printf("   %5.0f  | %2d  %9d  %7d  %2d  %2d | %8.1f  %5.1f  %6.2f  %12.1f | %6.1f / %6.1f%s\n", acc,
                   r.handovers, r.reclosures, r.dr.count, r.fallbacks, r.stalls, r.closed_pct, r.sat_pct, r.peak_a,
                   r.max_load_deg, r.rms_um, r.max_um, r.fault ? " FAULT" : "");
            if (r.fault) printf("            fault %d\n", r.fault);
            if (r.fb.count)
                printf("            last fallback: why 0x%02x at %.0f mm/s, %.0f mm/s^2, load %.1f deg, flux %.0f %%\n",
                       r.fb.why, r.fb.vel / 50 * MM_PER_RAD, r.fb.acc / 50 * MM_PER_RAD,
                       r.fb.load_angle * 180 / M_PI, r.fb.flux_ratio * 100);
        }
        return 0;
    }
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--belt"))
            continue;
        // Experiment: the hybrid on a belt-coupled load, per stiffness and
        // velocity gains (not a check)
        static const sg_scenario sb = {"belt", "2 x 200 mm at 150 mm/s, 5000 mm/s^2", 0, 2,
            {{200, 150, 5000, 0}, {-200, 150, 5000, 0.05}}};
        Scenario sc = from_sg(sb);
        Stream st;
        make_steps(sc, st);
        const double Jm = 5.4e-6, J = 3.0e-5;
        printf("belt experiment: 200 mm at 150 mm/s out and back, hybrid; rotor %.1e of %.1e kg m^2\n", Jm, J);
        printf("   Kb N m/rad  f_belt Hz  vel_kp vel_ki | closed %%  ho  fb  st  fault | err rms/max um | torque noise closed mN m\n");
        for (double kb : {0.0, 1.0, 3.0, 10.0, 30.0}) {
            for (double g : {1.0, 0.5, 0.25}) {
                RunOpts o;
                if (kb > 0) {
                    o.err.Jm = Jm;
                    o.err.Kb = kb;
                    const double je = Jm * (J - Jm) / J;
                    o.err.Cb = 2 * 0.02 * std::sqrt(kb * je);
                }
                stagec_default_config(&o.cfg);
                o.cfg.vel_kp *= (float)g;
                o.cfg.vel_ki *= (float)g;
                o.cfg_set = true;
                RunResult r = run(st, o);
                stagec_config used = o.cfg; // as run() has it, STAGEC_TUNE applied
                tune_env(used);
                const double fb = kb > 0 ? std::sqrt(kb * J / (Jm * (J - Jm))) / (2 * M_PI) : 0;
                printf("   %10.1f  %9.0f  %6.3f %6.1f | %7.0f  %3d %3d %3d  %5d | %6.1f / %6.1f | %7.1f\n", kb, fb,
                       used.vel_kp, used.vel_ki, r.closed_pct, r.handovers, r.fallbacks, r.stalls, r.fault,
                       r.rms_um, r.max_um, r.tq_noise_cl * 1e3);
            }
        }
        return 0;
    }
    printf("Stage C simulation: the hybrid (stage B open loop below %.1f rev/s, the MXLEMMING observer's\n"
           "closed loop above %.1f rev/s, primed start %.0f ms (0: off), %.0f ms blends) through\n"
           "the step glue, stock X/Y motor model (simplefoc.md 5), 20 kHz, %d microsteps, %.0f mm/rev, 24 V,\n"
           "run 1.2 A, hold 0.6 A unless said; the stage B moves on %s\n\n",
           def.down_rps, def.up_rps, def.primed_ms, def.blend_ms, SG_MICROSTEPS, SG_ROTATION,
           steps_dir.empty() ? "the simulation's own steps" : "Klipper's steps (itersolve + stepcompress)");
    unit_checks();

    // H: the stage B moves, open loop / angle loop on the model's angle / hybrid
    struct HCheck { std::string name; RunResult open, hyb; };
    std::vector<HCheck> hchecks;
    printf("H. following the step stream: rms / max error (um) against the commanded path;\n"
           "   the hybrid's share closed, handovers, observer error above the crossover (el. deg rms / max)\n");
    for (int si = 0; si < SG_N_SCENARIOS; si++) {
        Scenario s = from_sg(sg_scenarios[si]);
        Stream st;
        if (steps_dir.empty() || !load_klipper(steps_dir, s.name, st)) {
            if (sg_scenarios[si].shaper) continue;
            make_steps(s, st);
        }
        RunOpts o;
        o.mode = STEPGLUE_MODE_OPEN_LOOP;
        RunResult a = run(st, o);
        o.mode = STEPGLUE_MODE_ANGLE;
        o.lead_us = 0;
        RunResult b = run(st, o);
        o.mode = STEPGLUE_MODE_HYBRID;
        o.lead_us = 75;
        std::string csv;
        if (!csv_dir.empty()) { csv = csv_dir + "/stagec_" + s.name + ".csv"; o.csv = csv.c_str(); }
        RunResult c = run(st, o);
        printf("   %-8s open %6.1f / %6.1f | angle* %6.1f / %6.1f | hybrid %6.1f / %6.1f (closed %5.1f / %5.1f, %3.0f %%), %d handovers,"
               " obs %.1f / %.1f deg, load angle max %.0f deg, peak %.2f A%s%s\n",
               s.name.c_str(), a.rms_um, a.max_um, b.rms_um, b.max_um, c.rms_um, c.max_um, c.cl_rms_um, c.cl_max_um, c.closed_pct,
               c.handovers, c.obs_rms_deg, c.obs_max_deg, c.max_load_deg, c.peak_a, c.fault ? " FAULT" : "",
               c.stalls ? " STALL" : "");
        hchecks.push_back({s.name, a, c});
    }
    printf("   (angle*: the stage B angle loop on the model's rotor angle, a sensor the printer doesn't have)\n");
    for (const HCheck &h : hchecks) {
        if (h.name == "fast") {
            // 20000 mm/s^2, four times the printer's max_accel: through the
            // crossover in 5 ms, shorter than the blend (stagec.md, section 10)
            printf("   --   fast: beyond the printer's max_accel (5000 mm/s^2), reported only%s\n",
                   h.hyb.fault ? " (the hybrid faults)" : "");
            continue;
        }
        // The max error's allowance over open loop: 5 um; the input-shaped
        // moves 10 um. Those were set against a 24 V drive; at the board's
        // 21.6 V (stagec.md, section 5) open loop's max on them fell from
        // about 173 to 138 um, and the hybrid's peak sits 8-9 um above it
        // with a lower rms (as before these changes)
        const double max_allow = h.name == "shaped" ? 10.0 : 5.0;
        CHECK(!h.hyb.fault && !h.hyb.stalls && !h.hyb.fallbacks && h.hyb.steps_seen == 0
              && h.hyb.rms_um <= h.open.rms_um + 1.0 && h.hyb.max_um <= h.open.max_um + max_allow,
              "%s: hybrid %.1f / %.1f um, open loop %.1f / %.1f: no worse (max within %.0f um), no fault, stall or fallback",
              h.name.c_str(), h.hyb.rms_um, h.hyb.max_um, h.open.rms_um, h.open.max_um, max_allow);
    }

    // P: the primed start (closed loop at once from rest), off by default: it
    // failed on the printer (stagec.md, section 10); reported, not checked
    printf("\nP. the primed start (20 ms), off by default (it failed on the printer): rms / max error (um), handovers,\n"
           "   fallbacks, stalls; the hybrid without it above\n");
    for (const char *name : {"medium", "slow", "hold"}) {
        for (int si = 0; si < SG_N_SCENARIOS; si++) {
            if (strcmp(sg_scenarios[si].name, name)) continue;
            Scenario s = from_sg(sg_scenarios[si]);
            Stream st;
            if (steps_dir.empty() || !load_klipper(steps_dir, s.name, st)) make_steps(s, st);
            RunOpts o;
            stagec_default_config(&o.cfg);
            o.cfg.primed_ms = 20;
            o.cfg_set = true;
            RunResult r = run(st, o);
            printf("   %-8s %6.1f / %6.1f um, %d handovers, %d fallbacks, %d stalls%s\n", name, r.rms_um, r.max_um,
                   r.handovers, r.fallbacks, r.stalls, r.fault ? ", fault" : "");
        }
    }

    // X: through the crossover, both ways: the handover transients
    printf("\nX. handover transients, the hybrid with its blend against a hard switch: largest error change within\n"
           "   20 ms of a handover (um), largest deviation of the torque (1 ms mean) from what the path needs\n"
           "   there, and elsewhere while moving (mN m), torque noise (torque less its 1 ms mean, mN m rms)\n");
    {
        struct XS { Scenario s; const char *what; };
        XS xs[] = {
            {scen("crossover", "", {{100, 150, 1000, 0.05}, {-100, 150, 1000, 0.05}}),
             "100 mm at 150 mm/s, 1000 mm/s^2, out and back (slowly through the crossover)"},
            {scen("crossfast", "", {{50, 500, 20000, 0.05}, {-50, 500, 20000, 0.05}}),
             "the fast move: 50 mm at 500 mm/s, 20000 mm/s^2 (through the crossover in 5 ms)"},
        };
        for (const XS &x : xs) {
            Stream st;
            make_steps(x.s, st);
            printf("   %s\n", x.what);
            for (int variant = 0; variant < 3; variant++) {
                RunOpts o;
                stagec_default_config(&o.cfg);
                o.cfg_set = true;
                const char *name = "blend (default)";
                if (variant == 1) { o.cfg.blend_ms = 0; name = "hard switch"; }
                if (variant == 2) { o.mode = STEPGLUE_MODE_OPEN_LOOP; name = "open loop only"; }
                std::string csv;
                if (!csv_dir.empty() && variant < 2) {
                    csv = csv_dir + "/stagec_" + x.s.name + (variant ? "_hard.csv" : ".csv");
                    o.csv = csv.c_str();
                }
                RunResult r = run(st, o);
                printf("     %-16s %5.1f / %5.1f um, %d handovers, error change %5.1f um, torque off %5.1f (elsewhere %5.1f)"
                       " mN m, noise closed %4.1f open %4.1f, peak %.2f A%s\n", name, r.rms_um, r.max_um,
                       r.handovers, r.ho_err_um, r.ho_torque * 1e3, r.torque_ripple * 1e3, r.tq_noise_cl * 1e3,
                       r.tq_noise_ol * 1e3, r.peak_a, r.fault ? " FAULT" : "");
                if (variant == 0 && x.s.name == "crossfast")
                    printf("   --   crossfast: beyond the printer's max_accel (5000 mm/s^2), reported only\n");
                else if (variant == 0)
                    CHECK(!r.fault && !r.stalls && r.handovers >= 2 && r.fallbacks == 0,
                          "%s: %d handovers, no fallback, no stall", x.s.name.c_str(), r.handovers);
            }
        }
    }

    // V: the speed limits, open loop against the hybrid
    printf("\nV. top speed on 24 V: out and back at the speed, 200 mm at the printer's 5000 mm/s^2, 150 mm at 20000\n"
           "   and stock's 30000 (beyond the printer's max_accel: the hybrid's blend outlasts the crossover);\n"
           "   rms / max error (um), peak phase current, periods the open loop's current is cut by the bus voltage; motor speed\n"
           "   (on CoreXY a diagonal turns one motor sqrt 2 faster than the toolhead moves)\n");
    for (int cur = 0; cur < 2; cur++) {
        const uint16_t run_ma = cur ? 1800 : 1200, hold_ma = cur ? 900 : 600;
        const double runs[][2] = {{300, 5000}, {400, 5000}, {500, 5000}, {600, 5000}, {700, 5000},
                                  {800, 5000}, {850, 5000}, {900, 5000}, {1000, 5000},
                                  {300, 20000}, {400, 20000}, {500, 20000}, {600, 20000}, {700, 20000},
                                  {800, 20000}, {850, 20000}, {900, 20000}, {1000, 20000},
                                  {600, 30000}, {700, 30000}, {750, 30000}, {800, 30000}, {849, 30000}};
        for (const auto &va : runs) {
            const double v = va[0], acc = va[1];
            char nm[32];
            snprintf(nm, sizeof(nm), "v%.0f", v);
            const double dist = acc < 10000 ? 200 : 150;
            Scenario sv = scen(nm, "", {{dist, v, acc, 0.05}, {-dist, v, acc, 0.05}});
            Stream st;
            make_steps(sv, st);
            printf("   %.1f A, %4.0f mm/s (%4.1f rev/s), %5.0f mm/s^2:", run_ma * 1e-3, v, v / SG_ROTATION, acc);
            for (int m = 0; m < 2; m++) {
                RunOpts o;
                o.mode = m ? STEPGLUE_MODE_HYBRID : STEPGLUE_MODE_OPEN_LOOP;
                o.run_ma = run_ma;
                o.hold_ma = hold_ma;
                std::string csv;
                if (!csv_dir.empty() && m) {
                    char b[64];
                    snprintf(b, sizeof(b), "/stagec_speed_%.0f_%.0f_%u.csv", v, acc, run_ma);
                    csv = csv_dir + b;
                    o.csv = csv.c_str();
                }
                RunResult r = run(st, o);
                bool ok = !r.fault && !r.stalls && std::fabs(r.final_um) < 50 && r.max_um < 1000;
                printf(" %s %s %6.1f / %6.1f, %.2f A, cut %2.0f %%%s%s |", m ? "hybrid" : "open",
                       ok ? "ok  " : "LOST", r.rms_um, r.max_um, r.peak_a, r.sat_pct,
                       r.fault ? " fault" : "", r.stalls ? " stall" : "");
            }
            printf("\n");
        }
    }

    // I: the identification, against the model
    printf("\nI. the start-up identification (0.38 s at rest, 0.48 / 0.96 A on the rotor's d axis, then a 3 V\n"
           "   square wave at 2.5 kHz), and the estimates after the robustness moves (R below) with online on;\n"
           "   true / identified / after the moves\n");
    {
        Scenario mix = scen("mix", "", {{50, 200, 5000, 0.05}, {-50, 200, 5000, 0.05}, {30, 150, 1000, 0.05},
                                        {-30, 150, 1000, 0.05}, {2, 5, 1000, 0.05}, {-2, 5, 1000, 0.05}}, 0.6);
        Stream st;
        make_steps(mix, st);
        struct Case { const char *name; PlantErr e; };
        Case cases[] = {{"stock", {}}, {"R +30 %, L -20 %, 0.36 V", {1.3, 0.8, 1, 0.36}},
                        {"R -30 %, L +20 %, 0.12 V", {0.7, 1.2, 1, 0.12}},
                        {"flux -10 %", {1, 1, 0.9, 0.24}},
                        {"gain +5 % (both)", {1, 1, 1, 0.24, 1.05, 1.05}},
                        {"noise 30 mA", {1, 1, 1, 0.24, 1, 1, 0, 0, 0.03}},
                        {"offset A 20 mA", {1, 1, 1, 0.24, 1, 1, 0.02, 0, 0.01}}};
        for (const Case &c : cases) {
            RunOpts o;
            o.err = c.e;
            o.identify = true;
            o.known = false;
            RunResult r = run(st, o);
            const double R = 1.7 * c.e.R, L = 2.6 * c.e.L, ke = 0.1729 * c.e.Kt;
            bool ok = r.ident_flags == STAGEC_ST_IDENT_DONE;
            printf("   %-26s R %.3f / %.3f / %.3f ohm, L %.2f / %.2f / %.2f mH, dead time %.2f / %.2f / %.2f V,"
                   " flux %.4f / - / %.4f V s/rad%s\n", c.name, R, r.ident_r, r.r_end, L, r.ident_l * 1e3,
                   r.l_end * 1e3, c.e.Vdt, r.ident_vdt, r.vdt_end, ke, r.ke_end, ok ? "" : " IDENT FAILED");
            if (c.e.gain_a == 1 && c.e.noise < 0.02)
                CHECK(ok && std::fabs(r.ident_r / R - 1) < 0.05 && std::fabs(r.ident_l * 1e3 / L - 1) < 0.08
                      && std::fabs(r.ident_vdt - c.e.Vdt) < 0.06 && std::fabs(r.ke_end / ke - 1) < 0.05,
                      "%s: R within 5 %%, L within 8 %%, dead time within 0.06 V, flux within 5 %%", c.name);
        }
        // reported only: the configured values stay in use
        RunOpts o;
        o.err = cases[1].e;
        o.identify = true;
        o.ident_apply = false;
        RunResult r = run(st, o);
        CHECK(r.ident_flags == STAGEC_ST_IDENT_DONE && std::fabs(r.ident_r / (1.7 * 1.3) - 1) < 0.05
              && std::fabs(r.r_end - 1.7) < 1e-3 && std::fabs(r.l_end - 2.6e-3) < 1e-6,
              "identification without apply: measured R %.3f ohm reported, the configured model kept"
              " (R %.3f ohm, L %.2f mH)", r.ident_r, r.r_end, r.l_end * 1e3);
    }

    // S: stall detection
    printf("\nS. stall detection: 100 mm at the speed (5000 mm/s^2), the rotor blocked (stopped dead) 20 ms into\n"
           "   the cruise, or a load torque above what the run current makes (0.3 N m against 0.21 at 1.2 A);\n"
           "   detected after (ms), how far the rotor is behind the path by then (full steps of 0.2 mm), the\n"
           "   glue's fault\n");
    for (int kind = 0; kind < 2; kind++) {
        for (double v : {20.0, 40.0, 60.0, 100.0, 200.0, 400.0, 600.0}) {
            if (kind == 1 && v != 60.0 && v != 200.0 && v != 600.0) continue;
            char nm[32];
            snprintf(nm, sizeof(nm), "stall%.0f", v);
            Scenario ss = scen(nm, "", {{100, v, 5000, 0.05}});
            Stream st;
            make_steps(ss, st);
            const double t_block = SG_LEAD + v / 5000 + 0.02;
            RunOpts o;
            if (kind == 0) o.block_t = t_block;
            else { o.load_t = t_block; o.load_nm = 0.3; }
            std::string csv;
            if (!csv_dir.empty()) { csv = csv_dir + "/stagec_" + nm + (kind ? "_load.csv" : ".csv"); o.csv = csv.c_str(); }
            RunResult r = run(st, o);
            const double rps = v / SG_ROTATION;
            if (r.stall_t >= 0) {
                double ms = (r.stall_t - t_block) * 1e3;
                printf("   %-7s %3.0f mm/s (%4.2f rev/s): stall after %5.2f ms, the rotor %4.2f full steps behind, fault %s\n",
                       kind ? "load" : "blocked", v, rps, ms, r.stall_lag_um * 1e-3 / FULL_STEP_MM,
                       r.fault == STEPGLUE_FAULT_STALL ? "\"stall\"" : (r.fault ? "other" : "none"));
                // 2.1: above open loop's top speed the stall threshold is
                // fast_lag_deg (100 deg, not 75): caught about 0.1 ms later.
                // Faster, a rotor stopped dead runs that far behind within
                // the threshold (90 el. deg a full step) and stall_ms of the
                // path: the bound is that and 0.2 steps (at 600 mm/s the
                // overcurrent trip used to come first, 2026-12-13)
                const double lim = std::max(2.1, def.fast_lag_deg / 90.0
                                                     + v * def.stall_ms * 1e-3 / FULL_STEP_MM + 0.2);
                CHECK(r.fault == STEPGLUE_FAULT_STALL && r.stall_lag_um * 1e-3 / FULL_STEP_MM < lim,
                      "%s at %.0f mm/s: a stall fault, the rotor less than %.1f full steps behind",
                      kind ? "load" : "blocked", v, lim);
            } else {
                if (r.fault)
                    printf("   %-7s %3.0f mm/s (%4.2f rev/s): the glue's overcurrent trip first (fault %d), no stall flag\n",
                           kind ? "load" : "blocked", v, rps, r.fault);
                else
                    printf("   %-7s %3.0f mm/s (%4.2f rev/s): not detected%s\n", kind ? "load" : "blocked", v, rps,
                           rps < def.stall_min_rps ? " (below the detection's minimum speed)" : "");
                if (rps > def.stall_min_rps * 1.2)
                    CHECK(r.fault, "%s at %.0f mm/s: a fault (%d)", kind ? "load" : "blocked", v, r.fault);
            }
        }
    }
    {
        // reported only: no fault, the status says stalled
        Scenario ss = scen("stall_report", "", {{100, 200, 5000, 0.05}});
        Stream st;
        make_steps(ss, st);
        RunOpts o;
        stagec_default_config(&o.cfg);
        o.cfg_set = true;
        o.cfg.stall_fault = 0;
        o.block_t = SG_LEAD + 200.0 / 5000 + 0.02;
        RunResult r = run(st, o);
        CHECK(r.stalls == 1 && !r.fault, "stall_fault 0: reported (%d), no fault", r.stalls);
    }

    // R: robustness to what the firmware doesn't know
    printf("\nR. robustness: the model differs from what the firmware is told (the stock values, 0.24 V dead time).\n"
           "   Moves: 0.6 s at rest, 50 mm at 200 mm/s and 5000 mm/s^2 (the printer's max_accel) out and back,\n"
           "   30 mm at 150 mm/s and 1000 mm/s^2 out and back,\n"
           "   2 mm at 5 mm/s out and back. Per case: rms / max error (um), observer error above the crossover\n"
           "   (el. deg rms / max), fallbacks (f), stalls (s, all false here), faults; four ways:\n"
           "   fixed = no estimation; online = R and dead time at rest, flux at cruise; ident = the start-up\n"
           "   identification + online; blind = ident + online, the dead time not told (0)\n");
    {
        Scenario mix = scen("mix", "", {{50, 200, 5000, 0.05}, {-50, 200, 5000, 0.05}, {30, 150, 1000, 0.05},
                                        {-30, 150, 1000, 0.05}, {2, 5, 1000, 0.05}, {-2, 5, 1000, 0.05}}, 0.6);
        Stream st;
        make_steps(mix, st);
        struct Case { const char *name; PlantErr e; };
        std::vector<Case> cases;
        auto add = [&](const char *n, auto fn) { PlantErr e; fn(e); cases.push_back({n, e}); };
        add("exact", [](PlantErr &) {});
        add("R +30 %", [](PlantErr &e) { e.R = 1.3; });
        add("R -30 %", [](PlantErr &e) { e.R = 0.7; });
        add("L +20 %", [](PlantErr &e) { e.L = 1.2; });
        add("L -20 %", [](PlantErr &e) { e.L = 0.8; });
        add("dead time 0.36 V", [](PlantErr &e) { e.Vdt = 0.36; });
        add("dead time 0.12 V", [](PlantErr &e) { e.Vdt = 0.12; });
        add("flux -10 %", [](PlantErr &e) { e.Kt = 0.9; });
        add("gain A +5 %", [](PlantErr &e) { e.gain_a = 1.05; });
        add("offset A 20 mA", [](PlantErr &e) { e.off_a = 0.02; });
        add("offset A 50 mA", [](PlantErr &e) { e.off_a = 0.05; });
        add("noise 30 mA", [](PlantErr &e) { e.noise = 0.03; });
        add("all of R+30 L-20 dt.36 g3 o30", [](PlantErr &e) {
            e.R = 1.3; e.L = 0.8; e.Vdt = 0.36; e.gain_a = 1.03; e.off_a = 0.03; });
        int false_stalls = 0, faults = 0;
        double worst_obs = 0;
        printf("   %-30s | %-27s | %-27s | %-27s | %-27s\n", "", "fixed", "online", "ident", "blind");
        for (const Case &c : cases) {
            printf("   %-30s", c.name);
            for (int way = 0; way < 4; way++) {
                RunOpts o;
                o.err = c.e;
                stagec_default_config(&o.cfg);
                o.cfg_set = true;
                if (way == 0) o.cfg.online = 0;
                o.identify = way >= 2;
                o.known = way < 3;
                RunResult r = run(st, o);
                char fb[8] = "";
                if (r.fallbacks) snprintf(fb, sizeof(fb), "f%d", r.fallbacks);
                printf(" | %5.1f/%5.1f %4.1f/%4.1f %-3s%s%s", r.rms_um, r.max_um, r.obs_rms_deg, r.obs_max_deg, fb,
                       r.stalls ? "s" : " ", r.fault ? "F" : " ");
                false_stalls += r.stalls;
                faults += r.fault != 0;
                if (way >= 2 && (!strncmp(c.name, "R ", 2) || !strncmp(c.name, "L ", 2) || !strcmp(c.name, "exact")))
                    worst_obs = std::max(worst_obs, r.obs_rms_deg);
            }
            printf("\n");
        }
        CHECK(!false_stalls && !faults, "no false stall, no fault in any case (%d, %d)", false_stalls, faults);
        CHECK(worst_obs < 2.0, "identified + online, R +-30 %%, L +-20 %%: observer error under 2 el. deg rms above"
              " the crossover (worst %.1f)", worst_obs);
    }

    // T: the cost on the host, against stage B's open loop (the M7 count is
    // count_cycles.py's, with Unicorn)
    {
        double ns[3] = {0, 0, 0};
        for (int m = 0; m < 3; m++) {
            stepglue_reset();
            for (auto &h : g_hw) h = HwChan();
            g_clock = 0;
            stepglue_config cfg = {16, 50, 1700, 2600, 172900, 75};
            stepglue_configure(0, &cfg);
            stepglue_set_current(0, 1200, 600, 500);
            stepglue_set_mode(0, m ? STEPGLUE_MODE_HYBRID : STEPGLUE_MODE_OPEN_LOOP);
            for (uint32_t w; (w = stepglue_init_step(0));) g_clock += w * 600;
            if (m == 2) {
                stagec_config c;
                stagec_default_config(&c);
                c.test_closed = 1;
                c.stall_fault = 0;
                stagec_set_config(0, &c);
            }
            stepglue_pin_enable(0, 1);
            uint32_t clk = g_clock, next = clk + 1000;
            const int n = 200000;
            auto t0 = std::chrono::steady_clock::now();
            for (int k = 0; k < n; k++) {
                clk += 30000;
                while ((int32_t)(clk - next) >= 0) { g_clock = next; stepglue_pin_step(0, g_clock); next += 93750; }
                double th = 2 * 2 * M_PI * k * TS, the = 50 * th;
                g_hw[0].ia = (float)-std::sin(the);
                g_hw[0].ib = (float)std::cos(the);
                g_clock = clk;
                stepglue_control(clk);
            }
            ns[m] = std::chrono::duration<double, std::nano>(std::chrono::steady_clock::now() - t0).count() / n;
        }
        printf("\nT. cost on this host per period, one motor at 2 rev/s: open loop (stage B) %.0f ns, hybrid in open\n"
               "   loop %.0f ns (x%.2f), held closed %.0f ns (x%.2f)\n", ns[0], ns[1], ns[1] / ns[0], ns[2], ns[2] / ns[0]);
    }

    printf("\nO. sense offset learning in the hybrid: the sense 75 mA high on both phases (seen on the X\n"
           "   motor), 240 mm passes at 150 mm/s; the last pass's mean phase current within 15 mA\n");
    {
        static const sg_scenario so = {"offset", "4 x 240 mm at 150 mm/s, 5000 mm/s^2", 0, 4,
            {{240, 150, 5000, 0}, {-240, 150, 5000, 0}, {240, 150, 5000, 0}, {-240, 150, 5000, 0.05}}};
        Scenario s = from_sg(so);
        Stream st;
        make_steps(s, st);
        for (double ofs : {0.075, 0.0}) {
            RunOpts o;
            o.err.off_a = o.err.off_b = ofs;
            o.sense_told = false;
            o.dc_t1 = SG_LEAD + 4 * (240.0 / 150 + 150.0 / 5000) - 0.2;
            o.dc_t0 = o.dc_t1 - 1.0;
            RunResult r = run(st, o);
            CHECK(!r.fault && !r.fallbacks && std::fabs(r.dc_a) < 0.015 && std::fabs(r.dc_b) < 0.015,
                  "sense %+.0f mA: the last pass's mean phase current %+.1f / %+.1f mA, %d handovers, "
                  "%d fallbacks%s", ofs * 1e3, r.dc_a * 1e3, r.dc_b * 1e3, r.handovers, r.fallbacks,
                  r.fault ? ", fault" : "");
        }
    }
    printf("\nF. the fallback record (MOTOR_STATUS's last fallback)\n");
    CHECK(g_fb_mismatch == 0 && g_fb_runs > 0,
          "every hybrid run's record counts its fallbacks and names a reason (%d runs had fallbacks,"
          " %d disagreed)", g_fb_runs, g_fb_mismatch);

    printf("\nM. the missed-handover record (MOTOR_STATUS's last missed handover): out and back\n"
           "   twice at 200 mm/s, 5000 mm/s^2\n");
    {
        Scenario sm = scen("mh", "", {{100, 200, 5000, 0.05}, {-100, 200, 5000, 0.05},
                                      {100, 200, 5000, 0.05}, {-100, 200, 5000, 0.05}});
        Stream st;
        make_steps(sm, st);
        RunOpts o;
        RunResult r = run(st, o);
        printf("   defaults: %d handovers, %d missed\n", r.handovers, r.mh.count);
        CHECK(r.handovers == 4 && r.mh.count == 0, "defaults: every move hands over, none missed");
        o.cfg_set = true;
        stagec_default_config(&o.cfg);
        o.cfg.flux_tol = 0.001f; // the flux check never passes
        r = run(st, o);
        const double ms = 1000.0 / 20000;
        printf("   flux check never passes: %d handovers, %d missed; the last %.1f ms above the handover"
               " speed, %.1f ms held back by the flux check, why 0x%02x, longest confident run %u periods,"
               " up to %.1f mm/s\n", r.handovers, r.mh.count, r.mh.periods * ms, r.mh.blocked[1] * ms,
               r.mh.why, r.mh.conf_max, r.mh.vel / 50 * MM_PER_RAD);
        CHECK(r.handovers == 0 && r.mh.count == 4 && (r.mh.why & STAGEC_WHY_FLUX)
              && r.mh.blocked[1] >= 0.95 * r.mh.periods && r.mh.conf_max < 40
              && std::fabs(std::fabs(r.mh.vel / 50 * MM_PER_RAD) - 200) < 10,
              "flux check (almost) never passes: each move a missed handover, held back by the"
              " flux check at least 95 %% of the time, never confident long enough, at the move's speed");
    }
    printf("\nC. re-closing mid-blend: 6 x 200 mm at 600 mm/s, 20000 mm/s^2, no dwell, 1.8 A\n");
    {
        std::vector<Move> mv;
        for (int k = 0; k < 6; k++)
            mv.push_back({k & 1 ? -200.0 : 200.0, 600, 20000, k == 5 ? 0.05 : 0});
        Scenario sb = scen("reclose", "", mv);
        Stream st;
        make_steps(sb, st);
        RunOpts o;
        o.run_ma = 1800;
        o.hold_ma = 900;
        RunResult r = run(st, o);
        printf("   %d handovers, %d re-closed, %d fallbacks, current cut %.1f %%\n", r.handovers,
               r.reclosures, r.fallbacks, r.sat_pct);
        CHECK(!r.fault && !r.stalls && r.fallbacks == 0 && r.handovers + r.reclosures == 6
              && r.reclosures >= 4 && r.sat_pct < 0.25,
              "each move closed (a handover or a re-close mid-blend, counted apart), the open"
              " loop's current hardly cut");
        CHECK(r.dr.count == 0, "no dropped re-close (%d)", r.dr.count);
        // at 5000 mm/s^2 each reversal is long enough for the blend to run
        // out first: a dropped re-close each, never back above the handover
        // speed in the blend, then a short open loop
        for (auto &m : mv)
            m.a = 5000;
        Scenario s5 = scen("reclose5k", "", mv);
        Stream st5;
        make_steps(s5, st5);
        r = run(st5, o);
        const double ms = 1000.0 / 20000;
        printf("   at 5000 mm/s^2: %d handovers, %d re-closed, %d dropped (the last: %.1f ms above the"
               " handover speed in the blend, %.1f ms open loop, ran out at %.1f mm/s)\n", r.handovers,
               r.reclosures, r.dr.count, r.dr.fast * ms, r.dr.open * ms, r.dr.vel / 50 * MM_PER_RAD);
        CHECK(r.handovers == 6 && r.reclosures == 0 && r.dr.count == 5 && r.dr.fast == 0
              && r.dr.open > 0 && r.dr.open * ms < STAGEC_DROP_OPEN_MS,
              "at 5000 mm/s^2 each reversal a dropped re-close (5), recorded with its open-loop time");
    }
    printf("\n%s\n", g_fail ? "FAIL" : "ok");
    return g_fail;
}
