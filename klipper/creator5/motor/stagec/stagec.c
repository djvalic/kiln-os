// SPDX-License-Identifier: GPL-3.0-or-later
//
// Stage C: the hybrid of open loop and the observer-driven closed loop
// (stagec.h, docs/creator5/stagec.md).
//
// Every period:
//  1. The observer (SimpleFOC's MXLEMMING, stagec_foc.cpp) integrates the
//     applied voltage; a tracker (a second-order PLL) smooths its angle
//     and gives the speed.
//  2. The load angle: the commanded electrical angle (the step position,
//     taken back to the sampling instant) minus the tracker's. Klipper's
//     steps stay the reference: the closed loop drives the load angle to
//     zero, it never has a position of its own.
//  3. The supervisor: open loop below the crossover, closed loop above it
//     when the observer is confident, a blend between the two each way;
//     back to open loop when tracking is lost; a stall when the load angle
//     stays above a step.
//  4. The current set point: a blend of open loop's vector (run current at
//     the commanded angle) and closed loop's (q current from the position
//     and velocity loops, on the tracker's angle), in a frame that slides
//     from the commanded angle to the tracker's with the blend; the d/q
//     voltage fed forward (resistance, inductance, back-EMF).
//  5. The estimators: R and the dead-time loss at rest and at low speed,
//     the flux linkage at cruise; and on request the identification at
//     rest (R and the dead-time loss from two current levels, L from a
//     voltage square wave), all through SimpleFOC's current loop.
#include <math.h>
#include <string.h>

#include "stepglue_hw.h"
#include "stagec.h"
#include "stagec_foc.h"

#define TWO_PI 6.28318531f
#define PI_F 3.14159265f
#define DEG (PI_F / 180.0f)
#define DT_RAMP_A 0.02f     // the observer's dead-time ramp (dead_time_current)
#define REST_PERIODS 400    // at rest this long: the observer gets the commanded angle
#define HOLDOFF_PERIODS 400 // no new handover this long after a loss of tracking,
#define HOLDOFF_MAX_SHIFT 5 // doubled for each loss in a row (up to 32 times)
#define HOLDOFF_SLOW_PERIODS 40 // below the handover speed: only the 1 ms
                                // blend out (2 ms at 20 kHz)
#define STEADY_PERIODS 1000 // 50 ms closed: tracking holds, the losses in a row reset
#define CONF_PERIODS 40     // confident this long before a handover
#define CONF_MIN_RPS 0.5f   // no confidence below this (no back-EMF to see:
                            // at rest the flux sits at its clamp, the angle drifts)
#define VEL_LPF_S 0.0005f   // the tracker's speed, filtered for the velocity loop
#define RPS_LPF_S 0.002f    // the commanded speed, filtered for the handover decisions
#define WE_LPF_S 0.0005f    // ... and for the closed loop's feed-forward
#ifdef STAGEC_TEST
float stagec_test_kick; // A, added once to the velocity integrator at cruise (the simulation)
#endif
#define R_TAU_S 2.0f        // online R: memory of the weighted sums
#define R_SOLVE_PERIODS 20
#define R_MAX_RPS 0.1f      // online R: below this commanded speed only
#define KE_MIN_RPS 2.5f     // online flux linkage: above this commanded speed only
#define KE_LPF_S 0.005f
#define KE_TAU_S 0.1f
#define KE_SETTLE 100       // periods of steady cruise before it counts
#define VFF_SHARE 0.85f     // as the glue's open loop
#define FW_LPF_S 0.001f     // field weakening's d current, filtered
// identification, in seconds
#define ID_SETTLE_S 0.1f
#define ID_MEASURE_S 0.05f
#define ID_INJECT_S 0.08f
#define ID_HALF 4           // periods per half of the square wave
#define ID_VOLT 3.0f        // V, its amplitude

struct sc_chan {
    uint8_t created, ready, enabled;
    struct stagec_setup s;
    struct stagec_config cfg;
    float ts, pp, el_per_step;
    int32_t steps_per_eturn;
    // estimates in use, and the configured values (bounds)
    float r, l, ke, vdt;
    float u_last[2]; // V, the voltage applied during the last period
    uint8_t u_open;  // ... and that period was all open loop
    float r0, l0, ke0;

    // hybrid
    uint8_t state;
    float alpha;
    float pll_th, pll_w, wf;
    float pll_a, pll_b, wf_k;
    float rps_f, rps_k; // the commanded speed, filtered for the supervisor
    float we_f, wef_k;  // the commanded speed, filtered for the closed loop
    float pll_wf;       // the tracker's speed through the same filter (the speed check)
    float acc_f, we_f_prev; // its derivative (el. rad/s^2), filtered
    float vel_int;
    float cap_v[4];     // the capture's voltages: d/q feed-forward, d/q applied (V)
    uint16_t conf_cnt, lost_cnt, stall_cnt, holdoff, rest_cnt, closed_cnt;
    uint8_t lost_run;    // losses of tracking in a row
    uint16_t primed;    // periods the observer's angle from rest is still good for
    uint8_t stalled, confident;
    uint8_t reclosing;  // TO_CLOSED from partway through TO_OPEN
    uint8_t ol_short;   // open loop can't make the run current at the commanded speed
    float lag_acc;      // el. rad: the load angle the commanded acceleration explains (closed)
    float load_angle, max_load;
    uint16_t handovers, fallbacks, stalls, reclosures;
    uint8_t why;        // STAGEC_WHY_* this period (observer not confident)
    float flux_ratio;   // the flux magnitude over ke / pole pairs, this period
    struct stagec_fallback fb; // the last fallback
    uint8_t mh_on;      // above the handover speed in open loop: mh_cur is being kept
    struct stagec_missed mh_cur, mh; // this window; the last missed handover
    uint8_t dr_on;      // a blend to open loop (or the open loop after it) being kept
    struct stagec_dropped dr_cur, dr; // this one; the last dropped re-close
    struct stagec_handover ho; // the last handover from open loop
    float we_pk[2];      // |raw commanded speed| peaks: this 32 periods, the last
    uint8_t pk_n;
    float prev_ia, prev_ib;
    float we_s; // the commanded speed through a 5 ms filter: cruising when it agrees with we_f
    float id_sp, iq_sp, frame;
    float id_fw;        // field weakening's d current, filtered (A, <= 0)
    float lag_off;      // the handover's load angle still carried (el. rad, fading)
    float iq_cl_prev;   // A, the closed loop's q current last period

    // online R and dead-time loss: exponentially weighted sums
    float s11, s12, s22, s1y, s2y;
    uint16_t r_cnt;
    // online flux linkage
    float ke_d, ke_q;
    uint16_t ke_cnt;

    // identification
    uint8_t ident_req, ident_flags;
    uint8_t ident_apply; // use the identification's results (else report only)
    uint8_t model_set;   // motor values set (stagec_set_motor): the model is known
    uint8_t id_phase;
    uint32_t id_t;
    float id_frame, id_level[2];
    float id_sum[2][5]; // ua, ub, ia, ib, n
    float id_zy, id_zx;
    int8_t id_s[3];      // the square wave's sign, this and the two periods before
    float ident_r, ident_l, ident_vdt;
};

static struct sc_chan sc[STEPGLUE_MAX_CHANNELS];

// The dropped-re-close record, once per period after the supervisor
// decided (prev: the state it decided in): a window opens with a blend to
// open loop; a re-close drops it; the blend running out keeps it open
// through the open loop that follows, until a handover (kept as the last
// dropped re-close) or STAGEC_DROP_OPEN_MS (a stop, dropped)
STEPGLUE_RAM static void dropped_reclose(struct sc_chan *c, int prev, int fast, int sense_ok)
{
    struct stagec_dropped *w = &c->dr_cur;
    if (prev != STAGEC_TO_OPEN && c->state == STAGEC_TO_OPEN) {
        memset(w, 0, sizeof(*w));
        c->dr_on = 1;
        return;
    }
    if (!c->dr_on)
        return;
    if (prev == STAGEC_TO_OPEN) {
        if (fast) {
            if (w->fast < 0xffff)
                w->fast++;
            uint8_t b = (c->confident ? 0 : c->why) | (sense_ok ? 0 : STAGEC_MISS_SENSE)
                        | (c->holdoff ? STAGEC_MISS_HOLDOFF : 0);
            w->why |= b;
            for (int i = 0; i < STAGEC_MISS_REASONS; i++)
                if ((b & (1u << i)) && w->blocked[i] < 0xffff)
                    w->blocked[i]++;
            if (c->conf_cnt > w->conf_max)
                w->conf_max = c->conf_cnt;
        }
        if (c->state == STAGEC_OPEN) {
            w->vel = c->we_f;
            w->acc = c->acc_f;
        } else if (c->state != STAGEC_TO_OPEN) {
            c->dr_on = 0; // re-closed
        }
    } else if (prev == STAGEC_OPEN && c->state == STAGEC_OPEN) {
        if (w->open < 0xffff)
            w->open++;
        if (w->open * c->ts > STAGEC_DROP_OPEN_MS * 1e-3f)
            c->dr_on = 0; // a stop, not a reversal
    } else if (prev == STAGEC_OPEN && c->state == STAGEC_TO_CLOSED) {
        uint16_t n = c->dr.count + 1;
        c->dr = *w;
        c->dr.count = n;
        c->dr_on = 0;
    } else {
        c->dr_on = 0;
    }
}

// The missed-handover record, once per period before the supervisor
// decides: a window opens when the commanded speed passes the handover
// speed in open loop and closes at a handover (dropped) or when the speed
// falls below it again in open loop (kept as the last missed handover)
STEPGLUE_RAM static void missed_handover(struct sc_chan *c, int fast, int sense_ok)
{
    struct stagec_missed *w = &c->mh_cur;
    if (c->state == STAGEC_OPEN && fast) {
        if (!c->mh_on) {
            memset(w, 0, sizeof(*w));
            c->mh_on = 1;
        }
        if (w->periods < 0xffff)
            w->periods++;
        uint8_t b = (c->confident ? 0 : c->why) | (sense_ok ? 0 : STAGEC_MISS_SENSE)
                    | (c->holdoff ? STAGEC_MISS_HOLDOFF : 0);
        w->why |= b;
        for (int i = 0; i < STAGEC_MISS_REASONS; i++)
            if ((b & (1u << i)) && w->blocked[i] < 0xffff)
                w->blocked[i]++;
        if (c->conf_cnt > w->conf_max)
            w->conf_max = c->conf_cnt;
        if (fabsf(c->we_f) > fabsf(w->vel))
            w->vel = c->we_f;
        if (fabsf(c->acc_f) > fabsf(w->acc))
            w->acc = c->acc_f;
    } else if (c->mh_on) {
        c->mh_on = 0;
        if (c->state == STAGEC_OPEN) {
            uint16_t n = c->mh.count + 1;
            c->mh = *w;
            c->mh.count = n;
        }
    }
}

STEPGLUE_RAM static float wrap_pi(float x)
{
    return x - TWO_PI * floorf((x + PI_F) * (1.0f / TWO_PI));
}

STEPGLUE_RAM static float wrap_2pi(float x)
{
    return x - TWO_PI * floorf(x * (1.0f / TWO_PI));
}

// sin and cos to about 4e-6, any angle
STEPGLUE_RAM static void sincos_f(float x, float *s, float *c)
{
    x = wrap_pi(x);
    float xs = x > 0.5f * PI_F ? PI_F - x : (x < -0.5f * PI_F ? -PI_F - x : x);
    float xc = wrap_pi(x + 0.5f * PI_F);
    xc = xc > 0.5f * PI_F ? PI_F - xc : (xc < -0.5f * PI_F ? -PI_F - xc : xc);
    float x2 = xs * xs;
    *s = xs * (1.0f + x2 * (-1.0f / 6 + x2 * (1.0f / 120 + x2 * (-1.0f / 5040 + x2 * (1.0f / 362880)))));
    x2 = xc * xc;
    *c = xc * (1.0f + x2 * (-1.0f / 6 + x2 * (1.0f / 120 + x2 * (-1.0f / 5040 + x2 * (1.0f / 362880)))));
}

STEPGLUE_RAM static float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : (x > hi ? hi : x);
}

STEPGLUE_RAM static float sat1(float x)
{
    return clampf(x * (1.0f / DT_RAMP_A), -1.0f, 1.0f);
}

void stagec_default_config(struct stagec_config *cfg)
{
    memset(cfg, 0, sizeof(*cfg));
    cfg->up_rps = 2.5f;      // 100 mm/s on a 40 mm pulley
    cfg->down_rps = 2.0f;    // 80 mm/s (1.5 fell back braking at 600 mm/s on the printer)
    cfg->blend_ms = 10.0f;
    // down: 0 uses blend_ms. 3 ms was tried (2026-12-15): it removed the
    // re-closes in reversals but the handovers then fell back at 20,000
    // and 30,000 mm/s^2 (up to 74.8 deg), worse than the 10 ms blend
    cfg->down_blend_ms = 0.0f;
    cfg->lost_blend_ms = 1.0f;
    cfg->reclose_blend_ms = 1.0f; // the rest of the open loop's share goes at once
    // where a fallback could only end in a stall: the load angle left to the
    // stall check at this (2026-12-13: falling back at 62-67 deg at 600 mm/s
    // stalled the motors at 25,000-30,000 mm/s^2 on the printer)
    cfg->fast_lag_deg = 100.0f;
    // the load angle grows with the acceleration (about 2.2 deg per
    // 1000 mm/s^2, 90 deg per 1000 rev/s^2, in the simulation): a fixed
    // lost_deg/stall_deg gave up the loop mid-acceleration at 25,000-30,000
    // mm/s^2 on the printer and on a soft belt in the simulation (2026-12-13)
    cfg->lag_acc_deg = 60.0f;
    // braking at 25,000-37,000 mm/s^2 the speed check failed at 35-72 mm/s
    // on the printer, load angle 4-11 deg, flux right (2026-12-13)
    cfg->speed_acc_ms = 1.0f;
    // vlim_q_min (the q axis' share of the voltage limit) stays 0: at
    // 849 mm/s with 42,400 mm/s^2 the d axis took all of it and the q axis
    // got 0 V for the last 4-6 ms of the acceleration; keeping 0.35 for q
    // froze the vector at both limits instead (load angle 134 deg, then a
    // current sense fault on the printer; stalls in the simulation once its
    // drag matched the printer's) (2026-12-13)
    cfg->pll_hz = 1500.0f;
    cfg->pos_kp = 250.0f;
    cfg->accel_ff = 3.0e-5f / 0.1729f; // the stock motor and carriage (simplefoc.md 5)
    cfg->vel_kp = 0.05f;
    cfg->vel_ki = 5.0f;
    cfg->flux_tol = 0.3f;
    cfg->pll_tol_deg = 30.0f;
    cfg->lost_deg = 60.0f;
    cfg->lost_ms = 0.5f;
    cfg->stall_deg = 75.0f;  // 5/6 of a full step
    cfg->stall_ms = 0.5f;
    cfg->stall_min_rps = 1.0f;
    cfg->stall_fault = 1;
    // R and the dead-time loss from identification only: learned online
    // on the printer, R drifted 20 % low and the closed loop fell back on
    // most moves (stagec.md, section 2, item 7)
    cfg->online = STAGEC_ONLINE_KE;
    cfg->flux_gain = 300.0f;
    cfg->ff_advance = 1.0f;  // the PWM delay (stagec.md section 5)
    cfg->primed_ms = 0.0f;   // off, as the host sends it: primed starts failed on the printer
    cfg->fw_share = 0.85f;
    cfg->iq_vclamp = 1.0f;
    cfg->lag_fade_ms = 40.0f;
}

STEPGLUE_RAM static void push_params(uint8_t ch, struct sc_chan *c)
{
    stagec_foc_set_params(ch, c->r, c->l, c->ke, c->vdt, c->cfg.flux_gain);
}

static void apply_config(struct sc_chan *c)
{
    float wn = TWO_PI * c->cfg.pll_hz * c->ts;
    c->pll_a = clampf(1.4f * wn, 0.0f, 1.0f);
    c->pll_b = wn * wn;
    c->wf_k = c->ts / (VEL_LPF_S + c->ts);
    c->rps_k = c->ts / (RPS_LPF_S + c->ts);
    c->wef_k = c->ts / (WE_LPF_S + c->ts);
}

int stagec_create(uint8_t ch, const struct stagec_setup *s)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || sc[ch].created)
        return -1;
    struct sc_chan *c = &sc[ch];
    memset(c, 0, sizeof(*c));
    c->s = *s;
    if (c->s.vlimit <= 0 || c->s.vlimit > c->s.vbus)
        c->s.vlimit = c->s.vbus;
    stagec_default_config(&c->cfg);
    c->ts = s->period;
    c->pp = s->pole_pairs;
    c->steps_per_eturn = 4 * (int32_t)s->microsteps;
    c->el_per_step = TWO_PI / (float)c->steps_per_eturn;
    c->r = c->r0 = s->r;
    c->l = c->l0 = s->l;
    c->ke = c->ke0 = s->ke;
    c->vdt = s->vdt;
    apply_config(c);
    struct stagec_foc_params p = {
        .pole_pairs = s->pole_pairs, .pwm_delay = s->pwm_delay,
        .r = s->r, .l = s->l, .ke = s->ke, .vdt = s->vdt,
        .vbus = s->vbus, .vlimit = c->s.vlimit, .period = s->period, .current_bw = s->current_bw,
        .flux_gain = c->cfg.flux_gain,
    };
    if (stagec_foc_create(ch, &p))
        return -1;
    c->created = 1;
    return 0;
}

static void capture_reset(uint8_t ch);

void stagec_destroy(uint8_t ch)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    stagec_foc_destroy(ch);
    memset(&sc[ch], 0, sizeof(sc[ch]));
    capture_reset(ch);
}

uint32_t stagec_init_step(uint8_t ch)
{
    struct sc_chan *c = &sc[ch];
    uint32_t w = stagec_foc_init_step(ch);
    if (!w)
        c->ready = stagec_foc_ready(ch) == 1;
    return w;
}

int stagec_ready(uint8_t ch)
{
    return stagec_foc_ready(ch);
}

void stagec_set_config(uint8_t ch, const struct stagec_config *cfg)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    struct sc_chan *c = &sc[ch];
    c->cfg = *cfg;
    apply_config(c);
    push_params(ch, c);
}

void stagec_set_motor(uint8_t ch, float r, float l, float ke, float vdt)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    struct sc_chan *c = &sc[ch];
    // the online estimators' and the identification's bounds follow
    c->r = c->r0 = r;
    c->l = c->l0 = l;
    c->ke = c->ke0 = ke;
    c->vdt = vdt;
    c->model_set = 1;
    push_params(ch, c);
}

int stagec_identify(uint8_t ch, int apply)
{
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created || !sc[ch].ready)
        return -1;
    sc[ch].ident_req = 1;
    sc[ch].ident_apply = apply ? 1 : 0;
    sc[ch].ident_flags = 0;
    return 0;
}

STEPGLUE_RAM void stagec_enable(uint8_t ch, int on)
{
    struct sc_chan *c = &sc[ch];
    stagec_foc_enable(ch, on);
    c->enabled = on ? 1 : 0;
    c->state = STAGEC_OPEN;
    c->alpha = 0;
    c->vel_int = 0;
    c->conf_cnt = c->lost_cnt = c->stall_cnt = c->holdoff = c->rest_cnt = c->closed_cnt = 0;
    c->lost_run = 0;
    c->id_phase = 0;
    c->id_fw = 0;
    c->lag_off = 0;
}

/****************************************************************
 * Identification at rest (state STAGEC_IDENTIFY)
 ****************************************************************/

STEPGLUE_RAM static uint32_t periods(struct sc_chan *c, float s)
{
    return (uint32_t)(s / c->ts + 0.5f);
}

// Returns 1 while running. Sets the frame and set points.
STEPGLUE_RAM static int identify(uint8_t ch, struct sc_chan *c, const struct stagec_in *in,
                    const struct stagec_obs *o, struct stagec_foc_in *f)
{
    const uint32_t settle = periods(c, ID_SETTLE_S), meas = periods(c, ID_MEASURE_S);
    const uint32_t inject = periods(c, ID_INJECT_S);
    if (in->stepping && in->vel != 0) {
        // steps came: abandon it
        c->ident_flags = STAGEC_ST_IDENT_FAIL;
        c->id_phase = 0;
        return 0;
    }
    uint32_t t = c->id_t++;
    int level = c->id_phase - 1; // phases 1, 2: the two current levels; 3: injection
    if (c->id_phase <= 2) {
        if (t >= settle) {
            float *sum = c->id_sum[level];
            sum[0] += o->ua;
            sum[1] += o->ub;
            sum[2] += in->ia;
            sum[3] += in->ib;
            sum[4] += 1.0f;
        }
        if (t + 1 >= settle + meas) {
            c->id_phase++;
            c->id_t = 0;
        }
    } else {
        // the square wave on d: the instrument is the sign that made the
        // voltage just applied (computed two periods ago)
        int8_t z = c->id_s[2];
        if (t > 2 && z) {
            float cs, sn;
            sincos_f(c->id_frame, &sn, &cs);
            float ya = c->ts * (o->ua - c->r * 0.5f * (in->ia + c->prev_ia));
            float yb = c->ts * (o->ub - c->r * 0.5f * (in->ib + c->prev_ib));
            float xa = in->ia - c->prev_ia, xb = in->ib - c->prev_ib;
            // phases whose current stays away from zero only (the dead
            // time is not linear there)
            float wa = fabsf(c->id_level[1] * cs) > 0.25f ? z * cs : 0;
            float wb = fabsf(c->id_level[1] * sn) > 0.25f ? z * sn : 0;
            c->id_zy += wa * ya + wb * yb;
            c->id_zx += wa * xa + wb * xb;
        }
        if (t + 1 >= inject) {
            // the results
            float v[2][2], i[2][2];
            for (int k = 0; k < 2; k++) {
                float n = c->id_sum[k][4];
                v[k][0] = c->id_sum[k][0] / n;
                v[k][1] = c->id_sum[k][1] / n;
                i[k][0] = c->id_sum[k][2] / n;
                i[k][1] = c->id_sum[k][3] / n;
            }
            float dva = v[1][0] - v[0][0], dvb = v[1][1] - v[0][1];
            float dia = i[1][0] - i[0][0], dib = i[1][1] - i[0][1];
            float den = dia * dia + dib * dib;
            float r = den > 0.01f ? (dva * dia + dvb * dib) / den : 0;
            // the dead-time loss: what is left of the voltage, per phase
            float vdt = 0, wsum = 0;
            for (int ph = 0; ph < 2; ph++) {
                float cur = i[1][ph];
                if (fabsf(cur) > 0.1f) {
                    vdt += fabsf(cur) * (v[1][ph] - r * cur) * (cur > 0 ? 1.0f : -1.0f);
                    wsum += fabsf(cur);
                }
            }
            vdt = wsum > 0 ? vdt / wsum : 0;
            float l = fabsf(c->id_zx) > 1e-6f ? c->id_zy / c->id_zx : 0;
            c->ident_r = r;
            c->ident_l = l;
            c->ident_vdt = vdt;
            if (r > c->r0 / 3 && r < 3 * c->r0 && l > c->l0 / 3 && l < 3 * c->l0
                && vdt > -0.1f && vdt < 3.0f) {
                c->ident_flags = STAGEC_ST_IDENT_DONE;
                // L in particular depends on where in the electrical turn
                // the rotor rests (docs/creator5/stagec.md, section 6):
                // used only when asked for
                if (c->ident_apply) {
                    c->r = r;
                    c->l = l;
                    c->vdt = vdt < 0 ? 0 : vdt;
                    push_params(ch, c);
                    // the online sums restart from these
                    c->s11 = c->s12 = c->s22 = c->s1y = c->s2y = 0;
                }
            } else {
                c->ident_flags = STAGEC_ST_IDENT_FAIL;
            }
            c->id_phase = 0;
            return 0;
        }
    }
    // set points: d current at the frame where the rotor rests, the
    // resistive drop fed forward; the square wave in the last phase
    f->frame = c->id_frame;
    f->id = c->id_level[c->id_phase <= 2 ? c->id_phase - 1 : 1];
    f->iq = 0;
    f->vd_ff = c->r * f->id;
    f->vq_ff = 0;
    int8_t s = 0;
    if (c->id_phase == 3)
        s = ((c->id_t / ID_HALF) & 1) ? -1 : 1;
    c->id_s[2] = c->id_s[1];
    c->id_s[1] = c->id_s[0];
    c->id_s[0] = s;
    f->vd_ff += ID_VOLT * s;
    f->i_limit = in->run;
    return 1;
}

/****************************************************************
 * Online estimators
 ****************************************************************/

// R and the dead-time loss, from the voltage along the current at rest
// and at low speed in open loop: v = R i + vdt g, g the dead-time's
// projection. Weighted least squares with a pull towards the values in use.
STEPGLUE_RAM static void online_r(uint8_t ch, struct sc_chan *c, const struct stagec_in *in,
                     const struct stagec_obs *o, float frame)
{
    float sn, cs;
    sincos_f(frame, &sn, &cs);
    float y = o->ua * cs + o->ub * sn;
    float x1 = in->ia * cs + in->ib * sn;
    float x2 = sat1(in->ia) * cs + sat1(in->ib) * sn;
    if (x1 < 0.2f)
        return;
    float lam = 1.0f - c->ts / R_TAU_S;
    c->s11 = lam * c->s11 + x1 * x1;
    c->s12 = lam * c->s12 + x1 * x2;
    c->s22 = lam * c->s22 + x2 * x2;
    c->s1y = lam * c->s1y + x1 * y;
    c->s2y = lam * c->s2y + x2 * y;
    if (++c->r_cnt < R_SOLVE_PERIODS)
        return;
    c->r_cnt = 0;
    // enough data: 0.1 s of it at 1 A
    if (c->s11 < 0.1f / c->ts)
        return;
    // ridge towards the current values, about 1 % of the data's weight
    float mu = 0.01f * c->s11;
    float a = c->s11 + mu, b = c->s12, d = c->s22 + mu;
    float ry = c->s1y + mu * c->r, vy = c->s2y + mu * c->vdt;
    float det = a * d - b * b;
    if (det <= 0)
        return;
    float r = (d * ry - b * vy) / det;
    float v = (a * vy - b * ry) / det;
    c->r = clampf(r, 0.5f * c->r0, 2.0f * c->r0);
    c->vdt = clampf(v, 0.0f, 2.0f);
    push_params(ch, c);
}

// The flux linkage at cruise: the back-EMF's length from the voltage
// equation, in the commanded frame (whatever the rotor's angle)
STEPGLUE_RAM static void online_ke(uint8_t ch, struct sc_chan *c, const struct stagec_in *in,
                      const struct stagec_obs *o, float th_mid, float w_mech, int gate)
{
    float ia = 0.5f * (in->ia + c->prev_ia), ib = 0.5f * (in->ib + c->prev_ib);
    float ea = o->ua - c->r * ia - c->l * (in->ia - c->prev_ia) / c->ts - c->vdt * sat1(ia);
    float eb = o->ub - c->r * ib - c->l * (in->ib - c->prev_ib) / c->ts - c->vdt * sat1(ib);
    float sn, cs;
    sincos_f(th_mid, &sn, &cs);
    float ed = ea * cs + eb * sn, eq = -ea * sn + eb * cs;
    float k = c->ts / (KE_LPF_S + c->ts);
    c->ke_d += k * (ed - c->ke_d);
    c->ke_q += k * (eq - c->ke_q);
    if (!gate) {
        c->ke_cnt = 0;
        return;
    }
    if (c->ke_cnt < KE_SETTLE) {
        c->ke_cnt++;
        return;
    }
    // the filtered speed passed the gate; the raw one can still be 0
    if (fabsf(w_mech) < 1.0f)
        return;
    float ke = sqrtf(c->ke_d * c->ke_d + c->ke_q * c->ke_q) / fabsf(w_mech);
    c->ke += (ke - c->ke) * c->ts / KE_TAU_S;
    c->ke = clampf(c->ke, 0.7f * c->ke0, 1.3f * c->ke0);
    push_params(ch, c);
}

/****************************************************************
 * One period
 ****************************************************************/

// Field weakening: the d current (<= 0) that puts the steady-state voltage
// of electrical speed we and q current iq on vmax, from
//   vd = R id - X iq,  vq = R iq + X id + E   (X = we L, E = we psi):
//   |v|^2 = (R^2 + X^2) id^2 + 2 X E id + X^2 iq^2 + (R iq + E)^2
// 0 while id = 0 fits; the least voltage (id = -X E / (R^2 + X^2)) where
// nothing fits. Limited to -id_max.
STEPGLUE_RAM static float fw_id(const struct sc_chan *c, float we, float iq, float vmax,
                                float id_max)
{
    const float x = we * c->l, e = we * c->ke / c->pp;
    const float a = c->r * iq + e;
    const float c0 = x * x * iq * iq + a * a - vmax * vmax;
    if (c0 <= 0)
        return 0;
    const float z2 = c->r * c->r + x * x;
    const float b = x * e;
    const float disc = b * b - z2 * c0;
    float id = disc > 0 ? (-b + sqrtf(disc)) / z2 : -b / z2;
    if (id > 0)
        id = 0;
    return id < -id_max ? -id_max : id;
}

// The q currents the voltage circle can drive in steady state at
// electrical speed we with d current id, from the same equations:
//   |v|^2 = (R^2 + X^2) iq^2 + 2 (R (X id + E) - X R id) iq
//           + (R id)^2 + (X id + E)^2  <=  vmax^2
// Where none fits, both ends the least voltage's q current.
STEPGLUE_RAM static void iq_range(const struct sc_chan *c, float we, float id, float vmax,
                                  float *lo, float *hi)
{
    const float x = we * c->l, e = we * c->ke / c->pp;
    const float cq = x * id + e;
    const float z2 = c->r * c->r + x * x;
    const float b = c->r * cq - x * c->r * id;
    const float c0 = c->r * c->r * id * id + cq * cq - vmax * vmax;
    const float disc = b * b - z2 * c0;
    const float mid = -b / z2;
    const float half = disc > 0 ? sqrtf(disc) / z2 : 0;
    *lo = mid - half;
    *hi = mid + half;
}

// The capture (one channel at a time)
static struct {
    uint8_t ch, state, decim, events, on, accel_prev;
    float brake_rps;
    uint16_t head, count, post, trig;
} cap = { .ch = 0, .on = STAGEC_CAP_ON_FAULT, .brake_rps = STAGEC_CAP_BRAKE_RPS };
// the ring apart (zeroed at start-up, not stored in the image as the
// initialized struct is)
static struct stagec_cap_sample cap_buf[STAGEC_CAP_N];

void stagec_capture_arm(uint8_t ch, uint8_t on, float brake_rps)
{
    cap.ch = ch;
    cap.on = on;
    cap.brake_rps = brake_rps;
    cap.state = STAGEC_CAP_RUNNING;
    cap.decim = cap.events = cap.accel_prev = 0;
    cap.head = cap.count = cap.post = cap.trig = 0;
}

// A capture frozen before a config_reset would stay frozen: back to the
// start-up arming when its channel goes
static void capture_reset(uint8_t ch)
{
    if (ch == cap.ch)
        stagec_capture_arm(0, STAGEC_CAP_ON_FAULT, STAGEC_CAP_BRAKE_RPS);
}

int stagec_capture_get(uint8_t ch, uint16_t index, uint8_t *state, uint16_t *trig,
                       struct stagec_cap_sample *smp)
{
    memset(smp, 0, sizeof(*smp));
    *state = cap.state;
    *trig = 0;
    if (ch != cap.ch)
        return -1;
    // oldest first: past the head once the ring has filled
    const uint16_t oldest = cap.count < STAGEC_CAP_N ? 0 : cap.head;
    *trig = (uint16_t)((cap.trig + STAGEC_CAP_N - oldest) % STAGEC_CAP_N);
    if (index < cap.count)
        *smp = cap_buf[(oldest + index) % STAGEC_CAP_N];
    return 0;
}

static inline int16_t cap_i16(float v)
{
    return v > 32767.f ? 32767 : v < -32768.f ? -32768 : (int16_t)(v >= 0 ? v + 0.5f : v - 0.5f);
}

STEPGLUE_RAM static void capture(uint8_t ch, struct sc_chan *c, float delta, float e,
                                 float id_m, float iq_m, uint8_t ev_bits)
{
    if (ch != cap.ch || cap.state == STAGEC_CAP_FROZEN)
        return;
    // braking from speed: event bit 0x80 (in the sample's state)
    if ((cap.on & STAGEC_CAP_ON_BRAKE) && c->rps_f > cap.brake_rps && c->we_f * c->acc_f < 0
        && fabsf(c->acc_f) > STAGEC_CAP_BRAKE_ACC && cap.state == STAGEC_CAP_RUNNING)
        ev_bits |= 0x80;
    // the end of an acceleration to above brake_rps: event bit 0x80 too
    const uint8_t accel = c->we_f * c->acc_f > 0 && fabsf(c->acc_f) > STAGEC_CAP_BRAKE_ACC;
    if ((cap.on & STAGEC_CAP_ON_ACCEND) && cap.accel_prev && !accel && c->rps_f > cap.brake_rps
        && cap.state == STAGEC_CAP_RUNNING)
        ev_bits |= 0x80;
    cap.accel_prev = accel;
    cap.events |= ev_bits;
    if (cap.state == STAGEC_CAP_RUNNING
        && (((cap.on & STAGEC_CAP_ON_FAULT) && (ev_bits & 0x60)) || (ev_bits & 0x80))) {
        cap.state = STAGEC_CAP_TRIGGERED;
        cap.trig = cap.head; // the next sample written
    }
    if (++cap.decim < STAGEC_CAP_DECIM)
        return;
    cap.decim = 0;
    struct stagec_cap_sample *p = &cap_buf[cap.head];
    p->load = cap_i16(delta * (18000.f / PI_F));
    p->terr = cap_i16(e * (18000.f / PI_F));
    p->flux = cap_i16(c->flux_ratio * 1000.f);
    p->we = cap_i16(c->we_f);
    p->wt = cap_i16(c->pll_wf);
    p->acc = cap_i16(c->acc_f * 0.01f);
    p->iq_sp = cap_i16(c->iq_sp * 1000.f);
    p->id_sp = cap_i16(c->id_sp * 1000.f);
    p->iq = cap_i16(iq_m * 1000.f);
    p->id = cap_i16(id_m * 1000.f);
    p->vd_ff = cap_i16(c->cap_v[0] * 1000.f);
    p->vq_ff = cap_i16(c->cap_v[1] * 1000.f);
    p->vd = cap_i16(c->cap_v[2] * 1000.f);
    p->vq = cap_i16(c->cap_v[3] * 1000.f);
    p->ke = cap_i16(c->ke * 1e4f);
    p->vel_int = cap_i16(c->vel_int * 1000.f);
    p->state = (uint8_t)(c->state | (c->confident ? 0x10 : 0) | cap.events);
    p->alpha = (uint8_t)(c->alpha * 255.f + 0.5f);
    cap.events = 0;
    cap.head = (uint16_t)((cap.head + 1) % STAGEC_CAP_N);
    if (cap.count < STAGEC_CAP_N)
        cap.count++;
    if (cap.state == STAGEC_CAP_TRIGGERED && ++cap.post >= STAGEC_CAP_POST)
        cap.state = STAGEC_CAP_FROZEN;
}

STEPGLUE_RAM int stagec_run(uint8_t ch, const struct stagec_in *in)
{
    struct sc_chan *c = &sc[ch];
    int ev = 0;
    uint8_t cap_ev = 0; // the capture's event bits this period
    struct stagec_obs o;
    stagec_foc_observe(ch, in->ia, in->ib, &o);
    c->u_last[0] = o.ua;
    c->u_last[1] = o.ub;
    c->u_open = c->alpha <= 0.0f;

    // The command: electrical angle at sample + lead, and the speed
    int32_t b = in->base % c->steps_per_eturn;
    if (b < 0)
        b += c->steps_per_eturn;
    const float th_cmd = ((float)b + in->off) * c->el_per_step; // 0..2 pi (+ a step)
    const float we = in->vel * c->el_per_step;                  // el. rad/s
    const float w_mech = we / c->pp;
    // the speed the handover decisions use: filtered (the glue's velocity
    // jitters by a quarter between steps at low step rates)
    c->rps_f += c->rps_k * (fabsf(w_mech) * (1.0f / TWO_PI) - c->rps_f);
    if (fabsf(we) > c->we_pk[0])
        c->we_pk[0] = fabsf(we);
    if (++c->pk_n >= 32) {
        c->pk_n = 0;
        c->we_pk[1] = c->we_pk[0];
        c->we_pk[0] = 0;
    }
    const float rps = c->rps_f;
    c->we_f += c->wef_k * (we - c->we_f);
    c->acc_f += c->wef_k * ((c->we_f - c->we_f_prev) / c->ts - c->acc_f);
    c->we_f_prev = c->we_f;
    // back to the sampling instant: the observer's time
    const float th_ref = th_cmd - we * c->s.lead_s;

    // The tracker on the observer's angle
    float th_pred = c->pll_th + c->pll_w * c->ts;
    float e = wrap_pi(o.angle - th_pred);
    c->pll_th = wrap_2pi(th_pred + c->pll_a * e);
    c->pll_w += c->pll_b / c->ts * e;
    c->wf += c->wf_k * (c->pll_w / c->pp - c->wf);
    const float delta = wrap_pi(th_ref - c->pll_th);
    c->load_angle = delta;

    // Confidence
    const float psi = c->ke / c->pp;
    const float mag = sqrtf(o.flux_a * o.flux_a + o.flux_b * o.flux_b);
    const int flux_ok = fabsf(mag - psi) < c->cfg.flux_tol * psi;
    // the tracker's speed near the commanded one (not while primed: the
    // rotor only starts to follow). Both through the same 0.5 ms filter:
    // the commanded speed from the steps jumps near a crossing at low step
    // rates, and on the belt the rotor rings around the commanded speed by
    // tens of mm/s under hard braking; unfiltered, the two read as a lost
    // observer at the low-speed handover (600 mm/s at 10,000 mm/s^2 on the
    // printer, 2026-12-12; docs/creator5/stagec.md, section 4)
    c->pll_wf += c->wef_k * (c->pll_w - c->pll_wf);
    const int agree = c->primed
        || fabsf(c->pll_wf - c->we_f) < 0.3f * fabsf(c->we_f) + 0.2f * TWO_PI * c->pp
                                         + c->cfg.speed_acc_ms * 1e-3f * fabsf(c->acc_f);
    const int moving = c->primed || rps > CONF_MIN_RPS;
    const int tracking = fabsf(e) < c->cfg.pll_tol_deg * DEG;
    c->confident = moving && flux_ok && tracking && agree;
    c->why = (moving ? 0 : STAGEC_WHY_SLOW) | (flux_ok ? 0 : STAGEC_WHY_FLUX)
             | (tracking ? 0 : STAGEC_WHY_TRACK) | (agree ? 0 : STAGEC_WHY_SPEED);
    c->flux_ratio = psi > 0 ? mag / psi : 0;

    struct stagec_foc_in f;
    memset(&f, 0, sizeof(f));
    f.i_limit = in->run;
    f.vlim_q_min = c->cfg.vlim_q_min;

    // The identification, when asked for, at rest
    if (c->ident_req && c->state == STAGEC_OPEN && !in->stepping && in->vel == 0) {
        c->ident_req = 0;
        c->state = STAGEC_IDENTIFY;
        c->id_phase = 1;
        c->id_t = 0;
        c->id_frame = wrap_2pi(th_cmd);
        c->id_level[0] = 0.4f * in->run;
        c->id_level[1] = 0.8f * in->run;
        memset(c->id_sum, 0, sizeof(c->id_sum));
        c->id_zy = c->id_zx = 0;
        memset(c->id_s, 0, sizeof(c->id_s));
    }
    if (c->state == STAGEC_IDENTIFY) {
        if (identify(ch, c, in, &o, &f)) {
            struct stagec_foc_out out;
            stagec_foc_run(ch, &f, &out);
            c->frame = f.frame;
            c->id_sp = f.id;
            c->iq_sp = 0;
            c->prev_ia = in->ia;
            c->prev_ib = in->ib;
            return 0;
        }
        c->state = STAGEC_OPEN;
        c->rest_cnt = 0;
    }

    // At rest in open loop the rotor sits at the commanded angle: the
    // observer and the tracker start from there
    if (c->state == STAGEC_OPEN && in->vel == 0) {
        if (c->rest_cnt < REST_PERIODS) {
            c->rest_cnt++;
        } else {
            stagec_foc_set_flux(ch, wrap_2pi(th_ref), in->ia, in->ib);
            c->pll_th = wrap_2pi(th_ref);
            c->pll_w = 0;
            c->wf = 0;
            c->pll_wf = 0;
            c->primed = (uint16_t)(c->cfg.primed_ms * 1e-3f / c->ts + 0.5f);
        }
    } else {
        c->rest_cnt = 0;
        if (c->primed && in->vel != 0)
            c->primed--;
    }

    // The supervisor
    if (c->holdoff)
        c->holdoff--;
    // closed: the share of the load angle the commanded acceleration explains
    c->lag_acc = c->state == STAGEC_OPEN ? 0
        : c->cfg.lag_acc_deg * DEG * 1e-3f * fabsf(c->acc_f) / (TWO_PI * c->pp);
    const float lost = c->cfg.lost_deg * DEG + c->lag_acc;
    const int lost_periods = (int)(c->cfg.lost_ms * 1e-3f / c->ts + 0.5f);
    const float blend_step = c->ts / (c->cfg.blend_ms * 1e-3f + c->ts);
    // Above the crossover; or, starting from rest, at once: the observer
    // starts from the commanded angle and holds it for a while (primed_ms),
    // so a move's acceleration is closed loop from its first step
    // (only on a sense whose offset is known: the observer and the closed
    // loop take an offset for a current, stepglue.md section 4)
    int up = in->sense_ok && (rps > c->cfg.up_rps || (c->primed && in->vel != 0));
    int down = rps < c->cfg.down_rps && !c->primed;
    if (c->cfg.test_closed)
        up = 1, down = 0, c->confident = 1;
    c->conf_cnt = c->confident ? (c->conf_cnt < 0xffff ? c->conf_cnt + 1 : c->conf_cnt) : 0;
    const int fast = rps > c->cfg.up_rps && !c->cfg.test_closed;
    const int prev_state = c->state;
    c->ol_short = (c->ke + c->pp * c->l * in->run) * fabsf(w_mech) > VFF_SHARE * c->s.vlimit;
    // closed and fast_lag_deg on: a load angle that open loop couldn't
    // carry on from is left to the stall check
    const int lag_ok = c->cfg.fast_lag_deg > 0 && c->ol_short;
    missed_handover(c, fast, in->sense_ok);
    switch (c->state) {
    case STAGEC_OPEN:
        if (up && (c->conf_cnt >= CONF_PERIODS || (c->primed && c->confident)) && !c->holdoff) {
            c->state = STAGEC_TO_CLOSED;
            c->handovers++;
            {
                struct stagec_handover *h = &c->ho;
                h->count++;
                h->flags = (c->primed ? STAGEC_HO_PRIMED : 0) | (in->stepping ? STAGEC_HO_STEPPING : 0);
                h->rps = rps;
                h->vel_raw = we;
                h->vel_peak = fmaxf(c->we_pk[0], c->we_pk[1]);
                h->vel = c->we_f;
                h->acc = c->acc_f;
                h->conf = c->conf_cnt;
            }
            // bumpless: the velocity loop starts from the torque open loop
            // makes now (the q share of its vector on the tracker's axis),
            // less what the acceleration feed-forward already adds; from
            // rest (primed) the open loop makes none and the feed-forward
            // carries the acceleration
            float s1, c1;
            sincos_f(th_cmd - c->pll_th, &s1, &c1);
            c->vel_int = in->cur * s1;
            c->lag_off = c->cfg.lag_fade_ms > 0 ? delta : 0;
            if (!c->primed)
                c->vel_int -= c->cfg.accel_ff * c->acc_f / c->pp;
            c->lost_cnt = 0;
        }
        break;
    case STAGEC_TO_CLOSED:
    case STAGEC_CLOSED:
        // Lost: the observer no longer confident, or, once closed, the load
        // angle beyond what the closed loop should ever let it reach (open
        // loop may hand over with a large one: closing the loop is what
        // brings it back)
        if (!c->confident || (c->state == STAGEC_CLOSED && fabsf(delta) > lost && !lag_ok)) {
            if (++c->lost_cnt >= lost_periods) {
                c->state = STAGEC_TO_OPEN;
                c->fallbacks++;
                // what it looked like: for MOTOR_STATUS
                c->fb.count++;
                c->fb.why = c->why | (fabsf(delta) > lost ? STAGEC_WHY_LOAD : 0);
                c->fb.vel = c->we_f;
                c->fb.acc = c->acc_f;
                c->fb.load_angle = delta;
                c->fb.flux_ratio = c->flux_ratio;
                cap_ev |= 0x20;
                ev |= STAGEC_EV_FALLBACK;
                // each loss in a row waits twice as long: a model too far
                // off for the observer then stays in open loop, not
                // switching back and forth. Below the handover speed only
                // the short blend out: the move is slow or ending, and the
                // next one must be free to hand over at speed (2026-12-13:
                // a speed-check fallback at 35 mm/s, braking at
                // 34,000 mm/s², held the return move in open loop until
                // it stalled)
                if (fast) {
                    c->holdoff = HOLDOFF_PERIODS << c->lost_run;
                    if (c->lost_run < HOLDOFF_MAX_SHIFT)
                        c->lost_run++;
                } else {
                    c->holdoff = HOLDOFF_SLOW_PERIODS;
                }
                break;
            }
        } else {
            c->lost_cnt = 0;
        }
        if (down) {
            c->state = STAGEC_TO_OPEN;
        } else if (c->state == STAGEC_TO_CLOSED) {
            // from rest (primed) the rotor sits at the commanded angle and the
            // open loop makes no torque: the short blend
            if (c->primed)
                c->alpha += c->ts / (c->cfg.lost_blend_ms * 1e-3f + c->ts);
            else if (c->reclosing && c->cfg.reclose_blend_ms > 0)
                c->alpha += c->ts / (c->cfg.reclose_blend_ms * 1e-3f + c->ts);
            else
                c->alpha += blend_step;
            if (c->alpha >= 1.0f) {
                c->alpha = 1.0f;
                c->state = STAGEC_CLOSED;
            }
        }
        break;
    case STAGEC_TO_OPEN:
        c->alpha -= c->holdoff ? c->ts / (c->cfg.lost_blend_ms * 1e-3f + c->ts)
                    : c->cfg.down_blend_ms > 0 ? c->ts / (c->cfg.down_blend_ms * 1e-3f + c->ts)
                    : blend_step;
        if (c->alpha <= 0) {
            c->alpha = 0;
            c->state = STAGEC_OPEN;
        } else if (up && c->confident && !c->holdoff) {
            c->state = STAGEC_TO_CLOSED;
            c->reclosures++;
            c->reclosing = 1;
            // bumpless, as at a handover: the velocity loop takes over the
            // torque the open loop's share makes now (its vector's q share
            // on the tracker's axis), so its share can go without the
            // rotor losing it (2026-12-15: re-closed at the end of a
            // reversal at 150 mm/s, the rotor fell 40 mm/s behind in
            // 1.4 ms and fell back at 61 deg)
            float s1, c1;
            sincos_f(th_cmd - c->pll_th, &s1, &c1);
            c->vel_int += (1.0f - c->alpha) * (in->cur * s1 - c->iq_cl_prev);
        }
        break;
    }
    if (c->state != STAGEC_TO_CLOSED)
        c->reclosing = 0;
    dropped_reclose(c, prev_state, fast, in->sense_ok);
    if (c->state == STAGEC_CLOSED) {
        if (c->closed_cnt < STEADY_PERIODS && ++c->closed_cnt == STEADY_PERIODS)
            c->lost_run = 0;
    } else {
        c->closed_cnt = 0;
    }
    const float al = c->alpha;

    // Open loop's current: the glue's, cut to what the bus can hold at
    // this speed (as the glue's open loop does)
    float i_ol = in->cur;
    float aw = fabsf(w_mech);
    float vmax = VFF_SHARE * c->s.vlimit;
    if ((c->ke + c->pp * c->l * i_ol) * aw > vmax) {
        float fit = (vmax / aw - c->ke) / (c->pp * c->l);
        i_ol = fit > in->hold ? fit : in->hold;
        if (al < 1.0f)
            ev |= STAGEC_EV_SATURATED;
    }

    // Closed loop's q current: position (the load angle) and velocity
    float iq_cl = 0;
    // the q current's room: what field weakening's d current leaves of the
    // run current
    const float iq_max = c->id_fw < 0 ? sqrtf(fmaxf(in->run * in->run - c->id_fw * c->id_fw, 0))
                                      : in->run;
    if (al > 0 || c->state == STAGEC_TO_CLOSED) {
        // the open loop's lag at the handover taken over, then faded out:
        // the position loop doesn't pull it in at once (it overshoots)
        if (c->lag_off != 0) {
            c->lag_off -= c->ts / (c->cfg.lag_fade_ms * 1e-3f + c->ts) * c->lag_off;
            if (fabsf(c->lag_off) < 1e-4f)
                c->lag_off = 0;
        }
        float w_sp = c->we_f / c->pp + c->cfg.pos_kp * (delta - c->lag_off) / c->pp;
        float ev_w = w_sp - c->wf;
#ifdef STAGEC_TEST
        // test: the integrator knocked off once at cruise (stagec_test_kick A)
        if (stagec_test_kick != 0 && c->state == STAGEC_CLOSED && rps > 15.0f
            && fabsf(c->acc_f) < 20000.0f) {
            c->vel_int += stagec_test_kick;
            stagec_test_kick = 0;
        }
#endif
        // the q current's range: the run current, and (iq_vclamp) what
        // the voltage circle can drive at the rotor's speed and the field
        // weakening's d current. A set point past it left the cross-
        // coupling feed-forward off by X (iq - iq_sp) on the d axis
        float lo = -iq_max, hi = iq_max;
        if (c->cfg.iq_vclamp > 0) {
            float vlo, vhi;
            iq_range(c, c->wf * c->pp, c->id_fw, c->cfg.iq_vclamp * c->s.vlimit, &vlo, &vhi);
            lo = fmaxf(lo, fminf(vlo, hi));
            hi = fminf(hi, fmaxf(vhi, lo));
        }
        c->vel_int = clampf(c->vel_int + c->cfg.vel_ki * ev_w * c->ts, lo, hi);
        // the acceleration's torque fed forward: the PI only corrects
        float iq_ff = c->cfg.accel_ff * c->acc_f / c->pp;
        iq_cl = clampf(c->cfg.vel_kp * ev_w + c->vel_int + iq_ff, lo, hi);
    }
    c->iq_cl_prev = iq_cl;

    // The current vector: the blend of both, in a frame sliding from the
    // commanded angle to the tracker's
    float so, co, st, ct, sf, cf;
    // the open loop's vector: at the commanded angle plus the ripple
    // correction, calibrated in open loop (docs/creator5/foc-tuning-guide.md)
    sincos_f(th_cmd + in->rip, &so, &co);
    sincos_f(c->pll_th, &st, &ct);
    const float frame = wrap_2pi(th_cmd + al * wrap_pi(c->pll_th - th_cmd));
    sincos_f(frame, &sf, &cf);
    float ia_sp = (1.0f - al) * i_ol * co - al * iq_cl * st;
    float ib_sp = (1.0f - al) * i_ol * so + al * iq_cl * ct;
    f.frame = frame;
    f.id = ia_sp * cf + ib_sp * sf;
    f.iq = -ia_sp * sf + ib_sp * cf;
    // Feed-forward: R i, the inductive drop of a vector turning at the
    // commanded speed, and the back-EMF on the frame's q axis
    // (closed loop: the filtered speed; the glue's jitters between steps)
    const float wff = we + al * (c->we_f - we);
    // Field weakening, the closed loop's share: a negative d current where
    // the back-EMF and the inductive drop would need more than fw_share of
    // the highest winding voltage (the current PIs keep the rest)
    {
        float idw = 0;
        if (c->cfg.fw_share > 0 && al > 0)
            idw = fw_id(c, c->we_f, iq_cl, c->cfg.fw_share * c->s.vlimit, 0.9f * in->run);
        c->id_fw += c->ts / (FW_LPF_S + c->ts) * (idw - c->id_fw);
        f.id += al * c->id_fw;
    }
    float vd = c->r * f.id - wff * c->l * f.iq;
    float vq = c->r * f.iq + wff * c->l * f.id + c->ke * wff / c->pp;
    if (c->cfg.ff_advance > 0 && al > 0) {
        float sa, ca;
        sincos_f(al * c->cfg.ff_advance * we * c->ts, &sa, &ca);
        float t = vd * ca - vq * sa;
        vq = vd * sa + vq * ca;
        vd = t;
    }
    f.vd_ff = vd;
    f.vq_ff = vq;
    struct stagec_foc_out out;
    stagec_foc_run(ch, &f, &out);
    c->cap_v[0] = f.vd_ff;
    c->cap_v[1] = f.vq_ff;
    c->cap_v[2] = out.vd;
    c->cap_v[3] = out.vq;
    c->frame = frame;
    c->id_sp = f.id;
    c->iq_sp = f.iq;

    // Stall: the load angle above a step for long enough, wherever the
    // observer can be trusted (commanded speed above the minimum, flux
    // length right)
    if (rps > c->cfg.stall_min_rps && flux_ok) {
        if (fabsf(delta) > c->max_load)
            c->max_load = fabsf(delta);
        const float stall_deg = c->cfg.fast_lag_deg > 0 && c->ol_short && c->state == STAGEC_CLOSED
                                ? c->cfg.fast_lag_deg : c->cfg.stall_deg;
        if (fabsf(delta) > stall_deg * DEG + c->lag_acc) {
            if (++c->stall_cnt >= (uint16_t)(c->cfg.stall_ms * 1e-3f / c->ts + 0.5f) && !c->stalled) {
                c->stalled = 1;
                c->stalls++;
                cap_ev |= 0x40;
                ev |= STAGEC_EV_STALL | (c->cfg.stall_fault ? STAGEC_EV_FAULT : 0);
            }
        } else {
            c->stall_cnt = 0;
        }
    } else {
        c->stall_cnt = 0;
    }

    // The capture (measured currents in the frame the set points are in)
    capture(ch, c, delta, e, in->ia * cf + in->ib * sf, -in->ia * sf + in->ib * cf, cap_ev);

    // The estimators
    if ((c->cfg.online & STAGEC_ONLINE_R) && c->state == STAGEC_OPEN && rps < R_MAX_RPS && in->sense_ok)
        online_r(ch, c, in, &o, frame);
    if (c->cfg.online & STAGEC_ONLINE_KE) {
        // cruising: the commanded speed through 0.5 and 5 ms filters within 2 %
        c->we_s += c->ts / (0.005f + c->ts) * (c->we_f - c->we_s);
        int steady = fabsf(c->we_f - c->we_s) < 0.02f * fabsf(c->we_f);
        int gate = rps > KE_MIN_RPS && steady
                   && (c->state == STAGEC_CLOSED || c->model_set
                       || (c->ident_flags & STAGEC_ST_IDENT_DONE));
        online_ke(ch, c, in, &o, th_ref - 0.5f * we * c->ts, w_mech, gate);
    }
    c->prev_ia = in->ia;
    c->prev_ib = in->ib;
    return ev;
}

int stagec_voltage(uint8_t ch, float *ua, float *ub)
{
    *ua = sc[ch].u_last[0];
    *ub = sc[ch].u_last[1];
    return sc[ch].u_open;
}

void stagec_get_fallback(uint8_t ch, struct stagec_fallback *fb)
{
    memset(fb, 0, sizeof(*fb));
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    *fb = sc[ch].fb;
}

void stagec_get_missed(uint8_t ch, struct stagec_missed *mh)
{
    memset(mh, 0, sizeof(*mh));
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    *mh = sc[ch].mh;
}

void stagec_get_handover(uint8_t ch, struct stagec_handover *ho)
{
    memset(ho, 0, sizeof(*ho));
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    *ho = sc[ch].ho;
}

void stagec_get_dropped(uint8_t ch, struct stagec_dropped *dr)
{
    memset(dr, 0, sizeof(*dr));
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    *dr = sc[ch].dr;
}

STEPGLUE_RAM void stagec_diag(uint8_t ch, float out[6])
{
    const struct sc_chan *c = &sc[ch];
    out[0] = c->load_angle * (180.0f / 3.14159265f);
    out[1] = c->pll_w;
    out[2] = c->alpha;
    out[3] = c->id_sp;
    out[4] = c->iq_sp;
    out[5] = c->flux_ratio;
}

void stagec_get_status(uint8_t ch, struct stagec_status *st)
{
    memset(st, 0, sizeof(*st));
    if (ch >= STEPGLUE_MAX_CHANNELS || !sc[ch].created)
        return;
    struct sc_chan *c = &sc[ch];
    st->state = c->state;
    st->flags = (c->state == STAGEC_CLOSED ? STAGEC_ST_CLOSED : 0)
                | (c->state == STAGEC_TO_CLOSED || c->state == STAGEC_TO_OPEN ? STAGEC_ST_BLENDING : 0)
                | (c->confident ? STAGEC_ST_CONFIDENT : 0) | (c->stalled ? STAGEC_ST_STALLED : 0)
                | (c->state == STAGEC_IDENTIFY ? STAGEC_ST_IDENT_RUN : 0) | c->ident_flags;
    st->load_angle = c->load_angle;
    st->max_load_angle = c->max_load;
    st->alpha = c->alpha;
    st->r = c->r;
    st->l = c->l;
    st->ke = c->ke;
    st->vdt = c->vdt;
    st->ident_r = c->ident_r;
    st->ident_l = c->ident_l;
    st->ident_vdt = c->ident_vdt;
    st->handovers = c->handovers;
    st->fallbacks = c->fallbacks;
    st->stalls = c->stalls;
    st->reclosures = c->reclosures;
    st->est_angle = c->pll_th;
    st->est_vel = c->pll_w;
    st->id_sp = c->id_sp;
    st->iq_sp = c->iq_sp;
    st->frame = c->frame;
    c->handovers = c->fallbacks = c->stalls = c->reclosures = 0;
    c->max_load = 0;
}
