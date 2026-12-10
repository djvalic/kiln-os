// SPDX-License-Identifier: GPL-3.0-or-later
//
// Host simulation of Kiln's step glue (docs/creator5/stepglue.md): the
// glue (stepglue/stepglue.c) and its SimpleFOC side drive the two-phase
// hybrid stepper model (hybrid_stepper.h) from Klipper's step stream, at
// 20 kHz, through the glue's hardware interface, which this file provides.
//
// usage: stepglue_sim [--steps DIR] [--csv DIR]
//   --steps DIR: the step streams stepgen wrote from Klipper's own step
//     generation (DIR/<scenario>.steps); without it, the simulation makes
//     its own (the same crossing times, without Klipper's compression).
//   --csv DIR: one CSV per run.
// Exit status 1 if a check misses its limit (the CHECK lines).
#include <cinttypes>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <vector>

#include "hybrid_stepper.h"
#include "stepglue.h"
#include "stepglue_foc.h"
#include "stepglue_scenarios.h"

static const double FREQ = 600e6;      // Klipper's clock on the GD32H7 (assumed: the core clock)
static const double TS = 50e-6;        // 20 kHz
static const double MM_PER_RAD = SG_ROTATION / (2 * M_PI);
static const double SENSE_NOISE = 0.010; // A rms
static const double SENSE_LSB = 10.0 / 4096;
static const uint16_t RUN_MA = 1200, HOLD_MA = 600, HOLD_DELAY_MS = 500;

// 24 V, the whole of it usable: the glue's reference. The Creator 5's
// board makes at most 22.08 V of it (creator5_motor.c, two 2 us minimum
// windows per period): build with FLAGS=-DSG_VLIMIT_MV=22080 for that
// (docs/creator5/stepglue.md section 11 has both runs).
#ifndef SG_VLIMIT_MV
#define SG_VLIMIT_MV 0
#endif
extern "C" const struct stepglue_board stepglue_board = {
    3, 600000000u, 20000, 1, 24000, {2000, 2000, 1500}, {2500, 2500, 2000}, SG_VLIMIT_MV};

// ---- the hardware interface ----

struct HwChan {
    bool setup = false, on = false;
    float pending[4] = {0.5f, 0.5f, 0.5f, 0.5f}, active[4] = {0.5f, 0.5f, 0.5f, 0.5f};
    float ia = 0, ib = 0;
    bool sense_bad = false;
};
static HwChan g_hw[STEPGLUE_MAX_CHANNELS];
static uint32_t g_clock;
static int g_pwm_off_calls;

extern "C" {
uint32_t stepglue_hw_clock(void) { return g_clock; }
int stepglue_hw_pwm_setup(uint8_t ch)
{
    if (ch >= STEPGLUE_MAX_CHANNELS)
        return -1;
    g_hw[ch].setup = true;
    return 0;
}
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
    g_pwm_off_calls++;
}
int stepglue_hw_sense(uint8_t ch, float *ia, float *ib)
{
    *ia = g_hw[ch].ia;
    *ib = g_hw[ch].ib;
    return g_hw[ch].sense_bad;
}
}

static void hw_reset()
{
    for (auto &h : g_hw) h = HwChan();
    g_pwm_off_calls = 0;
}

// ---- step streams and the commanded path ----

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

// Klipper's: expand the queue_step commands as src/stepper.c does
static bool load_klipper(const std::string &dir, const sg_scenario &s, Stream &st)
{
    std::string path = dir + "/" + s.name + ".steps";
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

// Without Klipper: the same trapezoids, a step at each half-step crossing
// (what Klipper's itersolve does before compression)
static void make_own(const sg_scenario &s, Stream &st)
{
    struct Seg { double t0, t1, p0, v0, a; };
    std::vector<Seg> segs;
    double t = SG_LEAD, pos = 0;
    segs.push_back({0, t, 0, 0, 0});
    for (int i = 0; i < s.n; i++) {
        const sg_move &m = s.moves[i];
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
    auto at = [&](double tt) {
        for (const Seg &g : segs)
            if (tt < g.t1) { double dt = tt - g.t0; return g.p0 + g.v0 * dt + 0.5 * g.a * dt * dt; }
        return pos;
    };
    for (int k = 0; k < (int)(end * SG_REF_HZ); k++) st.ref.push_back(at((double)k / SG_REF_HZ));
    long sp = 0;
    double prev = 0;
    const double dt = 1e-7;
    for (double tt = dt; tt < end; tt += dt) {
        double p = at(tt) / SG_STEP_DIST;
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

struct RunOpts {
    uint8_t mode = STEPGLUE_MODE_OPEN_LOOP;
    int16_t lead_us = 0;
    double jitter_us = 2;  // step timestamps late by up to this (the timer interrupt)
    bool ideal = false;    // the continuous path instead of the glue's reconstruction
    const char *csv = nullptr;
    double sense_ofs = 0;  // A the sense reads high while the bridge is on (both phases)
    double dc_t0 = -1, dc_t1 = -1; // s: the plant's mean phase currents over this window
};

struct RunResult {
    double rms_um = 0, max_um = 0;          // against the path at the same instant
    double rms_lag_um = 0, max_lag_um = 0;  // against the path as late as the lead says
    double sat_pct = 0;
    double peak_a = 0, extrap_pct = 0;
    double hold_i = 0, hold_err_um = 0;     // the hold scenario: current and position at rest
    long steps_seen = 0;
    int fault = 0;
    uint32_t blocking = 0;
    double dc_a = 0, dc_b = 0;              // the plant's mean phase currents over dc_t0..dc_t1
};

struct Stats {
    double s2 = 0, mx = 0;
    long n = 0;
    void add(double x) { s2 += x * x; n++; mx = std::max(mx, std::fabs(x)); }
    double rms() const { return n ? std::sqrt(s2 / n) : 0; }
};

static HybridStepper *g_plant;
static const Stream *g_stream;
static uint32_t g_base_clock;

static float sensor_angle()
{
    double a = std::fmod(g_plant->s.th, 2 * M_PI);
    return (float)(a < 0 ? a + 2 * M_PI : a);
}

// The ideal: the commanded path itself at the glue's evaluation time
static int ideal_path(uint8_t, uint32_t t, int32_t *base, float *off)
{
    double ts = (int32_t)(t - g_base_clock) / FREQ;
    double p = g_stream->ref_at(ts) / SG_STEP_DIST;
    double b = std::floor(p);
    *base = (int32_t)b;
    *off = (float)(p - b);
    return 0;
}

static RunResult run(const sg_scenario &s, const Stream &st, const RunOpts &o)
{
    RunResult res;
    stepglue_reset();
    hw_reset();
    stepglue_foc_blocking_calls = 0;
    HybridStepperParams pp;
    HybridStepper plant(pp);
    g_plant = &plant;
    g_stream = &st;
    std::mt19937 rng(12345);
    std::normal_distribution<double> noise(0.0, SENSE_NOISE);
    std::uniform_real_distribution<double> jit(0.0, o.jitter_us * 1e-6 * FREQ);
    auto quant = [&](double i) { return std::round((i + noise(rng)) / SENSE_LSB) * SENSE_LSB; };

    g_clock = 1000;
    stepglue_config cfg = {SG_MICROSTEPS, 50, 1700, 2600, 172900, o.lead_us};
    // the lead that puts the motor on time: the PWM delay in open loop
    const int nominal = o.mode == STEPGLUE_MODE_OPEN_LOOP ? 75 : 0;
    const double late = o.lead_us < nominal ? (nominal - o.lead_us) * 1e-6 : 0;
    if (stepglue_configure(0, &cfg) || stepglue_set_current(0, RUN_MA, HOLD_MA, HOLD_DELAY_MS)) {
        res.fault = -1;
        return res;
    }
    stepglue_set_angle_sensor(0, sensor_angle);
    if (stepglue_set_mode(0, o.mode)) { res.fault = -2; return res; }
    // SimpleFOC's start-up, stepped as a Klipper timer would
    for (uint32_t w; (w = stepglue_init_step(0));) g_clock += (uint32_t)(w * (FREQ / 1e6));
    stepglue_test_path = o.ideal ? ideal_path : nullptr;
    stepglue_pin_enable(0, 1);

    // Scenario time 0: the clock wraps half a second in
    g_base_clock = (uint32_t)(0x100000000ULL - (uint64_t)(0.5 * FREQ));
    FILE *csv = o.csv ? fopen(o.csv, "w") : nullptr;
    if (csv) fprintf(csv, "t,ref_mm,pos_mm,err_um,cmd_mm,vel_mms,i_set,ia,ib\n");
    size_t si = 0;
    int cur_dir = 1;
    std::vector<uint64_t> stamps(st.steps.size());
    for (size_t i = 0; i < st.steps.size(); i++) stamps[i] = st.steps[i].clock + (uint64_t)jit(rng);
    Stats err, lag;
    long extrap = 0, sat = 0, ticks = 0;
    const double end = st.ref.size() / (double)SG_REF_HZ;
    const int N = (int)(end / TS);
    // the hold scenario: at rest from the end of the first move to the second
    double hold_t0 = -1, hold_t1 = -1;
    if (!strcmp(s.name, "hold")) { hold_t0 = SG_LEAD + 0.2 + HOLD_DELAY_MS * 1e-3 + 0.1; hold_t1 = SG_LEAD + 0.2 + 1.1; }
    Stats hold_e;
    double hold_i2 = 0;
    long hold_n = 0;
    double dc_sa = 0, dc_sb = 0;
    long dc_n = 0;
    struct stepglue_status stat;
    stepglue_get_status(0, &stat);
    for (int k = 0; k < N; k++) {
        const double t = k * TS;
        const uint64_t sample = (uint64_t)std::llround(t * FREQ);
        // the steps up to the sampling instant, each at its (late) stamp
        while (si < st.steps.size() && stamps[si] <= sample) {
            if (st.steps[si].dir != cur_dir) {
                cur_dir = st.steps[si].dir;
                stepglue_pin_dir(0, cur_dir > 0);
            }
            g_clock = g_base_clock + (uint32_t)stamps[si];
            stepglue_pin_step(0);
            si++;
        }
        const double so = g_hw[0].on ? o.sense_ofs : 0;
        g_hw[0].ia = (float)quant(plant.s.ia + so);
        g_hw[0].ib = (float)quant(plant.s.ib + so);
        g_clock = g_base_clock + (uint32_t)sample;
        stepglue_control(g_clock);
        if ((res.fault = stepglue_fault()))
            break;
        // the plant for one period, on the duties of the previous one
        const HwChan &h = g_hw[0];
        plant.step((h.active[1] - h.active[0]) * pp.Vbus, (h.active[3] - h.active[2]) * pp.Vbus, TS);
        if (!h.on) plant.s.ia = plant.s.ib = 0; // bridge off: no current
        memcpy(g_hw[0].active, g_hw[0].pending, sizeof(g_hw[0].active));

        const double tn = t + TS, pos = plant.s.th * MM_PER_RAD;
        const double e = (pos - st.ref_at(tn)) * 1e3;
        const double el = (pos - st.ref_at(tn - late)) * 1e3;
        if (tn > 0.02) { err.add(e); lag.add(el); }
        res.peak_a = std::max(res.peak_a, std::max(std::fabs(plant.s.ia), std::fabs(plant.s.ib)));
        if (tn > o.dc_t0 && tn < o.dc_t1) {
            dc_sa += plant.s.ia;
            dc_sb += plant.s.ib;
            dc_n++;
        }
        if (tn > hold_t0 && tn < hold_t1) {
            hold_e.add(e);
            hold_i2 += plant.s.ia * plant.s.ia + plant.s.ib * plant.s.ib;
            hold_n++;
        }
        if (k % 20 == 0) {
            stepglue_get_status(0, &stat);
            extrap += stat.extrapolated;
            sat += stat.saturated;
        }
        ticks++;
        if (csv && k % 2 == 0) {
            stepglue_debug d;
            stepglue_get_debug(0, &d);
            fprintf(csv, "%.5f,%.5f,%.5f,%.2f,%.5f,%.1f,%.3f,%.3f,%.3f\n", tn, st.ref_at(tn), pos, e,
                    (d.pos_int + d.pos_frac) * SG_STEP_DIST, d.velocity * SG_STEP_DIST, d.current,
                    plant.s.ia, plant.s.ib);
        }
    }
    if (csv) fclose(csv);
    stepglue_get_status(0, &stat);
    res.steps_seen = stat.position;
    res.rms_um = err.rms();
    res.max_um = err.mx;
    res.rms_lag_um = lag.rms();
    res.max_lag_um = lag.mx;
    res.extrap_pct = 100.0 * extrap / std::max(1L, ticks);
    res.sat_pct = 100.0 * sat / std::max(1L, ticks);
    res.hold_i = hold_n ? std::sqrt(hold_i2 / hold_n) : 0;
    res.hold_err_um = hold_e.rms();
    res.blocking = stepglue_foc_blocking_calls;
    res.dc_a = dc_n ? dc_sa / dc_n : 0;
    res.dc_b = dc_n ? dc_sb / dc_n : 0;
    stepglue_test_path = nullptr;
    return res;
}

// ---- the glue's own checks, without the motor model ----

static int g_fail;
#define CHECK(cond, ...) do { \
        bool ok_ = (cond); printf("   %s ", ok_ ? "ok  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); \
        if (!ok_) g_fail = 1; } while (0)

static void setup_bare(uint8_t mode = STEPGLUE_MODE_OPEN_LOOP, int16_t lead = 0)
{
    stepglue_reset();
    hw_reset();
    g_clock = 0;
    stepglue_config cfg = {16, 50, 1700, 2600, 172900, lead};
    stepglue_configure(0, &cfg);
    stepglue_set_current(0, 1200, 600, 100);
    stepglue_set_mode(0, mode);
    for (uint32_t w; (w = stepglue_init_step(0));) g_clock += w * 600;
}

static void tick(uint32_t &clk, int n = 1)
{
    for (int i = 0; i < n; i++) {
        clk += 30000; // 50 us at 600 MHz
        g_clock = clk;
        stepglue_control(clk);
    }
}

static void unit_checks()
{
    printf("U. the glue's set-up, supervisor and reconstruction (no motor model)\n");
    // set-up refusals
    stepglue_reset();
    hw_reset();
    stepglue_config cfg = {16, 50, 1700, 2600, 172900, 0};
    CHECK(stepglue_configure(3, &cfg) == STEPGLUE_E_CHANNEL, "a channel the board doesn't have is refused");
    stepglue_config bad = cfg;
    bad.microsteps = 12;
    CHECK(stepglue_configure(0, &bad) == STEPGLUE_E_PARAM, "microsteps not a power of two refused");
    bad = cfg;
    bad.l_uh = 0;
    CHECK(stepglue_configure(0, &bad) == STEPGLUE_E_PARAM, "zero inductance refused");
    bad = cfg;
    bad.lead_us = STEPGLUE_MIN_LEAD_US - 1;
    CHECK(stepglue_configure(0, &bad) == STEPGLUE_E_PARAM, "lead below %d us refused", STEPGLUE_MIN_LEAD_US);
    bad.lead_us = STEPGLUE_MAX_LEAD_US + 1;
    CHECK(stepglue_configure(0, &bad) == STEPGLUE_E_PARAM, "lead above %d us refused", STEPGLUE_MAX_LEAD_US);
    CHECK(stepglue_configure(0, &cfg) == STEPGLUE_OK, "stock motor values accepted");
    CHECK(stepglue_configure(0, &cfg) == STEPGLUE_E_CHANNEL, "a channel configured twice refused");
    CHECK(stepglue_set_mode(0, STEPGLUE_MODE_OPEN_LOOP) == STEPGLUE_E_STATE, "mode before currents refused");
    CHECK(stepglue_set_current(0, 2001, 600, 100) == STEPGLUE_E_CURRENT, "X/Y run current above 2.0 A refused");
    CHECK(stepglue_set_current(0, 1200, 1300, 100) == STEPGLUE_E_CURRENT, "hold above run refused");
    stepglue_configure(2, &cfg);
    CHECK(stepglue_set_current(2, 1600, 600, 100) == STEPGLUE_E_CURRENT, "Z run current above 1.5 A refused");
    CHECK(stepglue_set_current(0, 1200, 600, 100) == STEPGLUE_OK, "1.2 A run, 0.6 A hold accepted");
    CHECK(stepglue_set_mode(0, STEPGLUE_MODE_ANGLE) == STEPGLUE_E_STATE, "angle mode without a sensor refused");
    CHECK(stepglue_set_mode(0, STEPGLUE_MODE_OPEN_LOOP) == STEPGLUE_OK, "open loop accepted");
    uint32_t total = 0, calls = 0;
    for (uint32_t w; (w = stepglue_init_step(0)); calls++) total += w;
    stepglue_status st;
    stepglue_get_status(0, &st);
    CHECK((st.flags & STEPGLUE_ST_READY) && stepglue_foc_blocking_calls == 0,
          "SimpleFOC's stepped init: ready after %u calls, %.1f s of waits, no blocking call", calls + 1, total * 1e-6);

    // enable: energized only with the pin, the mode and init done
    uint32_t clk = 0;
    tick(clk, 2);
    CHECK(!g_hw[0].on, "not energized before the enable pin");
    stepglue_pin_enable(0, 1);
    tick(clk);
    CHECK(g_hw[0].on, "energized by the enable pin");
    stepglue_set_mode(0, STEPGLUE_MODE_OFF);
    tick(clk);
    CHECK(!g_hw[0].on, "mode off: off even with the pin set");
    stepglue_set_mode(0, STEPGLUE_MODE_OPEN_LOOP);
    tick(clk);
    stepglue_pin_enable(0, 0);
    tick(clk);
    CHECK(!g_hw[0].on, "pin low: off");

    // overcurrent: trip at max(2 x run, run + 0.5 A) = 2.4 A, three samples
    setup_bare();
    clk = g_clock;
    stepglue_pin_enable(0, 1);
    tick(clk);
    g_hw[0].ia = 2.39f;
    tick(clk, 10);
    CHECK(!stepglue_fault(), "2.39 A for 10 periods: no fault (trip 2.4 A)");
    g_hw[0].ia = -2.45f;
    tick(clk, 2);
    CHECK(!stepglue_fault(), "2.45 A for 2 periods: no fault yet");
    tick(clk);
    CHECK(stepglue_fault() == STEPGLUE_FAULT_OVERCURRENT && !g_hw[0].on && g_pwm_off_calls >= 3,
          "2.45 A for 3 periods: overcurrent fault, every channel off");
    setup_bare();
    stepglue_set_current(0, 2000, 1000, 100);
    clk = g_clock;
    stepglue_pin_enable(0, 1);
    tick(clk);
    g_hw[0].ib = 2.55f;
    tick(clk, 3);
    CHECK(stepglue_fault() == STEPGLUE_FAULT_OVERCURRENT, "run 2.0 A: the board's 2.5 A trip, not 4 A");
    g_hw[0].ia = 0;
    tick(clk, 5);
    CHECK(!g_hw[0].on, "stays off after the fault");

    // sense fault
    setup_bare();
    clk = g_clock;
    g_hw[0].sense_bad = true;
    tick(clk);
    CHECK(stepglue_fault() == STEPGLUE_FAULT_SENSE, "invalid current sample: sense fault");

    // control period missed: by the interrupt itself, and by the timer check
    setup_bare();
    clk = g_clock;
    stepglue_pin_enable(0, 1);
    tick(clk, 3);
    clk += 30000; // one period skipped
    tick(clk);
    CHECK(stepglue_fault() == STEPGLUE_FAULT_OVERRUN && !g_hw[0].on, "a skipped period: overrun fault, off");
    CHECK(stepglue_overrun_reason() == STEPGLUE_OVERRUN_GAP, "a skipped period: reason, a period late");
    setup_bare();
    clk = g_clock;
    stepglue_pin_enable(0, 1);
    tick(clk, 3);
    CHECK(stepglue_check(clk + 50000) == STEPGLUE_FAULT_NONE, "timer check within two periods: fine");
    CHECK(stepglue_check(clk + 70000) == STEPGLUE_FAULT_OVERRUN, "timer check, control silent for 2.3 periods: overrun");
    CHECK(stepglue_overrun_reason() == STEPGLUE_OVERRUN_SILENT, "timer check: reason, no period for 2 periods");

    // steps: both-edge misconfiguration, overflow
    setup_bare();
    clk = g_clock;
    tick(clk);
    g_clock = clk + 100;
    stepglue_pin_step(0);
    g_clock = clk + 100 + 1200; // 2 us later: Klipper's unstep toggle
    stepglue_pin_step(0);
    CHECK(stepglue_fault() == STEPGLUE_FAULT_STEP_RATE, "a step/unstep pair 2 us apart: step rate fault");
    setup_bare();
    clk = g_clock;
    tick(clk);
    for (int i = 0; i < 130; i++) { g_clock = clk + 6000 * i; stepglue_pin_step(0); }
    CHECK(stepglue_fault() == STEPGLUE_FAULT_STEP_OVERFLOW, "130 steps with the control loop stopped: overflow fault");

    // reconstruction at constant speed: 25 us steps (500 mm/s), 0.5 ms
    // behind: the path exact between crossings; 75 us ahead: extrapolated
    for (int16_t lead : {-500, 75}) {
        setup_bare(STEPGLUE_MODE_OPEN_LOOP, lead);
        stepglue_pin_enable(0, 1);
        clk = g_clock;
        const uint32_t iv = 15000; // 25 us
        uint32_t t0 = clk + 3000;
        int n = 0;
        Stats e;
        for (int k = 0; k < 400; k++) {
            uint32_t next = clk + 30000;
            while (t0 + n * iv <= next && n < 2000) { g_clock = t0 + n * iv; stepglue_pin_step(0); n++; }
            g_clock = next;
            tick(clk);
            stepglue_debug d;
            stepglue_get_debug(0, &d);
            double te = (double)(int32_t)(clk + lead * 600 - t0) / iv;
            double want = te + 0.5; // crossing of step n (position n + 1) at its time
            if (k > 40 && n < 2000)
                e.add(d.pos_int + d.pos_frac - want);
        }
        if (lead < 0)
            CHECK(e.mx < 0.01, "lead %d us, 40 kHz steps: path within %.4f steps of exact", lead, e.mx);
        else
            CHECK(e.mx < 0.01, "lead %d us, 40 kHz steps: extrapolated, within %.4f steps", lead, e.mx);
    }

    // hold current: run while stepping, hold after the delay, back to run
    setup_bare();
    clk = g_clock;
    stepglue_pin_enable(0, 1);
    g_clock = clk + 10;
    stepglue_pin_step(0);
    tick(clk, 20);
    stepglue_debug d;
    stepglue_get_debug(0, &d);
    CHECK(std::fabs(d.current - 1.2f) < 1e-4, "run current after a step: %.3f A", d.current);
    tick(clk, 2000 + 1000 + 100); // 100 ms delay + 50 ms ramp
    stepglue_get_debug(0, &d);
    stepglue_get_status(0, &st);
    CHECK(std::fabs(d.current - 0.6f) < 1e-4 && (st.flags & STEPGLUE_ST_HOLD), "hold current after the delay: %.3f A", d.current);
    g_clock = clk + 10;
    stepglue_pin_step(0);
    tick(clk);
    stepglue_get_debug(0, &d);
    CHECK(std::fabs(d.current - 1.2f) < 1e-4, "run current at once on the next step: %.3f A", d.current);
    printf("\n");
}

int main(int argc, char **argv)
{
    std::string steps_dir, csv_dir;
    for (int i = 1; i + 1 < argc; i += 2) {
        if (!strcmp(argv[i], "--steps")) steps_dir = argv[i + 1];
        else if (!strcmp(argv[i], "--csv")) csv_dir = argv[i + 1];
    }
    printf("Step glue simulation: SimpleFOC through Kiln's step glue, stock X/Y motor model\n"
           "(simplefoc.md 5), 20 kHz, %d microsteps, %.0f mm/rev, run %.1f A, hold %.1f A after %d ms,\n"
           "clock %.0f MHz (wraps 0.5 s into each run), step stamps up to 2 us late\n\n",
           SG_MICROSTEPS, SG_ROTATION, RUN_MA * 1e-3, HOLD_MA * 1e-3, HOLD_DELAY_MS, FREQ / 1e6);
    unit_checks();

    printf("S. following the step stream: error against the commanded path at the same instant,\n"
           "   rms / max um (and against the path delayed by the glue's delay, where it has one)\n");
    // role: 1 the ideal reference, 2 the glue at its default lead (checked
    // against the ideal), 0 a lead to compare
    struct Variant { uint8_t mode; const char *name; int role; int16_t lead; };
    const Variant variants[] = {
        {STEPGLUE_MODE_OPEN_LOOP, "ideal path", 1, 75},
        {STEPGLUE_MODE_OPEN_LOOP, "glue +150 us", 0, 150},
        {STEPGLUE_MODE_OPEN_LOOP, "glue +75 us", 2, 75},
        {STEPGLUE_MODE_OPEN_LOOP, "glue -100 us", 0, -100},
        {STEPGLUE_MODE_OPEN_LOOP, "glue -500 us", 0, -500},
        {STEPGLUE_MODE_ANGLE, "ideal path", 1, 0},
        {STEPGLUE_MODE_ANGLE, "glue +25 us", 0, 25},
        {STEPGLUE_MODE_ANGLE, "glue 0", 2, 0},
        {STEPGLUE_MODE_ANGLE, "glue -100 us", 0, -100},
        {STEPGLUE_MODE_ANGLE, "glue -500 us", 0, -500}};
    std::vector<std::string> checks;
    for (int si = 0; si < SG_N_SCENARIOS; si++) {
        const sg_scenario &s = sg_scenarios[si];
        Stream st;
        if (steps_dir.empty() || !load_klipper(steps_dir, s, st)) {
            if (s.shaper) {
                printf("   %s: skipped (needs Klipper's steps, --steps)\n", s.name);
                continue;
            }
            make_own(s, st);
        }
        RunResult ideal;
        printf("   %s: %s (%zu steps, %s)\n", s.name, s.what, st.steps.size(),
               st.klipper ? "Klipper's itersolve + stepcompress" : "own step generator");
        for (const Variant &v : variants) {
            RunOpts o;
            o.mode = v.mode;
            o.ideal = v.role == 1;
            o.lead_us = v.lead;
            std::string csv;
            if (!csv_dir.empty()) {
                char b[160];
                snprintf(b, sizeof(b), "%s/stepglue_%s_%s_%s%d.csv", csv_dir.c_str(), s.name,
                         v.mode == STEPGLUE_MODE_ANGLE ? "angle" : "open", v.role == 1 ? "ideal" : "lead",
                         v.lead);
                csv = b;
                o.csv = csv.c_str();
            }
            RunResult r = run(s, st, o);
            printf("     %-10s %-13s %6.1f / %6.1f", v.mode == STEPGLUE_MODE_ANGLE ? "angle*" : "open loop",
                   v.name, r.rms_um, r.max_um);
            if (r.rms_lag_um != r.rms_um) printf("  (late: %6.1f / %6.1f)", r.rms_lag_um, r.max_lag_um);
            else printf("  %22s", "");
            printf(" | peak %.2f A, extrap. %3.0f %%, V-limited %3.0f %%", r.peak_a, r.extrap_pct, r.sat_pct);
            if (!strcmp(s.name, "hold")) printf(", at rest %.2f A %.1f um", r.hold_i, r.hold_err_um);
            if (r.fault) printf(", FAULT %d", r.fault);
            printf("\n");
            if (v.role == 1)
                ideal = r;
            if (!v.role)
                continue;
            // the reference and the default: no fault, nothing blocking,
            // every step counted back to 0; the default close to the ideal
            const bool open = v.mode == STEPGLUE_MODE_OPEN_LOOP;
            char b[400];
            bool ok = !r.fault && !r.blocking && r.steps_seen == 0;
            if (v.role == 2) {
                const double k = open ? 1.25 : 1.5;
                ok = ok && r.rms_um <= k * ideal.rms_um + 3 && r.max_um <= k * ideal.max_um + 10
                     && r.peak_a <= (open ? 2.0 : 1.6);
            }
            if (open && !strcmp(s.name, "hold"))
                ok = ok && std::fabs(r.hold_i - HOLD_MA * 1e-3) < 0.05 && r.hold_err_um < 3;
            snprintf(b, sizeof(b), "   %s %s, %s %s: %.1f / %.1f um rms / max (ideal %.1f / %.1f), peak %.2f A%s%s",
                     ok ? "ok  " : "FAIL", s.name, open ? "open loop" : "angle", v.name, r.rms_um, r.max_um,
                     ideal.rms_um, ideal.max_um, r.peak_a, r.fault ? ", fault" : "",
                     r.steps_seen ? ", step count off" : "");
            checks.push_back(b);
            if (!ok) g_fail = 1;
        }
    }
    printf("   (* angle: SimpleFOC's angle loop on the model's rotor angle, the stage C preview)\n\n");
    printf("C. checks at the default leads (open loop +75 us, angle 0): no fault, the step count back\n"
           "   to 0, error within 1.25x (open loop) / 1.5x (angle) the ideal path's + 3 um rms, + 10 um max,\n"
           "   peak phase current within 2.0 A (open loop, run 1.2 A) / 1.6 A; hold: 0.6 A, within 3 um\n");
    for (auto &c : checks) printf("%s\n", c.c_str());

    printf("\nJ. step timing: the default leads on the fast and medium moves with the step stamps up\n"
           "   to 10 us late (the control interrupt holding off Klipper's step timer), and with the\n"
           "   simulation's own uncompressed steps instead of Klipper's (rms / max um)\n");
    for (int si = 0; si < 2; si++) {
        const sg_scenario &s = sg_scenarios[si];
        Stream kl, own;
        make_own(s, own);
        bool have_kl = !steps_dir.empty() && load_klipper(steps_dir, s, kl);
        for (uint8_t mode : {STEPGLUE_MODE_OPEN_LOOP, STEPGLUE_MODE_ANGLE}) {
            RunOpts o;
            o.mode = mode;
            o.lead_us = mode == STEPGLUE_MODE_OPEN_LOOP ? 75 : 0;
            printf("   %-6s %-9s", s.name, mode == STEPGLUE_MODE_ANGLE ? "angle" : "open loop");
            if (have_kl) {
                RunResult a = run(s, kl, o);
                o.jitter_us = 10;
                RunResult b = run(s, kl, o);
                o.jitter_us = 2;
                printf(" Klipper, 2 us: %5.1f / %5.1f | 10 us: %5.1f / %5.1f%s |", a.rms_um, a.max_um,
                       b.rms_um, b.max_um, b.fault ? " FAULT" : "");
            }
            RunResult c = run(s, own, o);
            printf(" uncompressed: %5.1f / %5.1f\n", c.rms_um, c.max_um);
        }
    }
    printf("\nO. sense offset learning: the sense reads 75 mA high while the bridge is on (seen on\n"
           "   the X motor); open loop learns it from the commanded voltage, so the motor's real DC\n"
           "   current (the 1x torque ripple) goes to 0. 240 mm passes at 150 mm/s, the last one's\n"
           "   mean phase current, within 15 mA\n");
    {
        static const sg_scenario so = {"offset", "4 x 240 mm at 150 mm/s, 5000 mm/s^2", 0, 4,
            {{240, 150, 5000, 0}, {-240, 150, 5000, 0}, {240, 150, 5000, 0}, {-240, 150, 5000, 0.05}}};
        Stream st;
        make_own(so, st);
        for (double ofs : {0.075, 0.0}) {
            RunOpts o;
            o.lead_us = 75;
            o.sense_ofs = ofs;
            o.dc_t1 = SG_LEAD + 4 * (240.0 / 150 + 150.0 / 5000) - 0.2;
            o.dc_t0 = o.dc_t1 - 1.0;
            RunResult r = run(so, st, o);
            CHECK(!r.fault && std::fabs(r.dc_a) < 0.015 && std::fabs(r.dc_b) < 0.015,
                  "sense %+.0f mA: the last pass's mean phase current %+.1f / %+.1f mA%s",
                  ofs * 1e3, r.dc_a * 1e3, r.dc_b * 1e3, r.fault ? ", fault" : "");
        }
    }
    printf("\n%s\n", g_fail ? "FAIL" : "ok");
    return g_fail;
}
