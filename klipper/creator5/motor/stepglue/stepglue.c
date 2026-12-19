// SPDX-License-Identifier: GPL-3.0-or-later
//
// Kiln's step glue (docs/creator5/stepglue.md): Klipper's steps in, one
// SimpleFOC target per motor and control period out.
//
// Klipper's stepper code toggles a virtual step pin at each step's
// scheduled time; stepglue_pin_step() queues it with that time (not the
// time it ran: a step can run late behind the control interrupt). Klipper's host generates a step when the commanded position crosses
// the middle between two step positions (klippy/chelper/itersolve.c), so a
// step to position p in direction d marks the instant the path crossed
// p - d/2. The control interrupt rebuilds the path from these crossings:
// straight lines between them, through the rest point p when the gap is
// long (a stop, a start or a reversal), extrapolated past the last one at
// its speed when the next isn't known yet. The velocity comes from the
// rebuilt path; the current from the run/hold state.
#include <math.h>
#include <string.h>

#include "stepglue.h"
#include "stepglue_foc.h"
#if STEPGLUE_STAGEC
// Stage C hook (docs/creator5/stagec.md, "Merge notes"): mode
// STEPGLUE_MODE_HYBRID runs ../stagec/ instead of the glue's own SimpleFOC
// side. Without STEPGLUE_STAGEC the glue is stage B's, unchanged.
#include "stagec.h"
#endif

#define barrier() __asm__ __volatile__("" : : : "memory")

#define RING 128 // steps queued per channel (power of two)
#define RING_MASK (RING - 1)
#define VEL_WINDOW 5       // periods the feed-forward velocity is averaged over
#define VEL_SPAN_US 250    // the velocity window over the step crossings
#define RUN_HIST 16        // crossings kept for it
#define REST_GAP_US 50000  // a longer gap between steps is a stop
#define START_HALF_US 1000 // time assumed from rest to the first crossing
#define REST_AGE_US 1000000 // a crossing this old is a rest: its age is held there
#define MIN_STEP_GAP_US 4  // closer steps: not a real move (see the doc)
// A step is stamped with its scheduled time but reaches the glue when
// Klipper's step timer gets to run it: a step this late is still not
// overdue (the path doesn't take it for a stop yet)
#define STEP_LATE_US 10
#define OVERCURRENT_SAMPLES 3
#define HOLD_RAMP_MS 50 // run -> hold current ramp
#define CURRENT_BW_HZ 1000.0f
#define VFF_SHARE 0.85f // of the bus voltage the open loop's feed-forward may use
// Sense offset learning: while the bridge switches the current sense reads
// higher than its offset measured with the bridge off (about +75 mA on X,
// 2026-12-10). Over a whole electrical turn at speed the phase voltage of
// a symmetric drive averages to zero, so its mean is R times the real DC
// current the loop makes to cancel the sense offset: move the offset
// against it, once per completed turn.
#define OFS_TAU_S 2.0f      // s, the learning time constant
#define OFS_MIN_HZ 10.0f    // electrical Hz: slower, a turn is dropped (not at speed)
#define OFS_MAX_A 0.2f      // the learned offset's bound
// Ripple correction (open loop): the commanded angle moved by
// sum over k of c_k cos(k th) + s_k sin(k th), th the commanded electrical
// angle, k = 1..STEPGLUE_RIPPLE_K; set per motor from accelerometer
// measurements (docs/creator5/stepglue.md, "Ripple on the printer")
#define RIP_UNIT 1e-4f    // rad (electrical) per count of stepglue_set_ripple
#define RIP_BLEND_HZ 6.0f // electrical: forward and reverse terms blend below this
#define RIP_MAX 3000      // counts: 0.3 rad electrical, a fifth of a full step

struct knot {
    uint32_t clock; // when the step happened
    int32_t pos;    // the step position after it
    int8_t dir;     // +1 or -1
};

struct channel {
    // configuration
    uint8_t configured, mode, foc_created;
#if STEPGLUE_STAGEC
    uint8_t stagec; // stage C hook: the SimpleFOC side is ../stagec/'s
#endif
    int8_t ready; // stepglue_foc_ready()
    uint16_t microsteps;
    uint8_t pole_pairs;
    float r, l, ke;
    int32_t steps_per_rev;
    float rad_per_step;
    int32_t lead_ticks;
    float run_a, hold_a, trip_a, hold_step_a;
    uint32_t hold_periods; // control periods without a step before hold
    float (*angle_read)(void);

    // step pins (Klipper's step timer)
    struct knot ring[RING];
    volatile uint16_t head;
    int32_t pos;
    int8_t dir;
    uint8_t have_step;
    uint8_t step_recent;    // the last step within STEP_STALE_US (the step
                            // rate check: the clock wraps after 7.16 s)
    volatile uint8_t enable_pin;
    volatile uint32_t last_step_clock;

    // control interrupt
    volatile uint16_t tail;
    struct knot k0; // the last crossing at or before the evaluated time
    uint8_t have_k0;
    uint32_t dt_prev; // ticks from the crossing before k0, 0 = k0 starts a run
    uint32_t run_clock[RUN_HIST];
    uint8_t run_n, run_i;
    float v_knot; // steps per tick at k0, 0 = not known
    int32_t hist_int[VEL_WINDOW];
    float hist_frac[VEL_WINDOW];
    uint8_t hist_pos;
    uint8_t energized, oc_count;
    uint16_t quiet_head; // the step count the quiet periods are counted from
    uint32_t quiet;      // control periods since it changed (held at hold_periods)
    float cur_a;
    float ofs[2]; // learned sense offset, A (sense offset learning)
    float ofs_u[2], ofs_th; // this turn's voltage sum (V) and electrical angle (rad)
    uint16_t ofs_n;         // periods in this turn
    int8_t ofs_dir;         // its direction, 0 none
    float ofs_s;            // s of whole turns learned so far (capped at OFS_TAU_S)
    float ofs_w0;           // el. rad/s at this turn's start
    // ripple correction per harmonic and direction (forward, reverse):
    // cos and sin, rad electrical; by speed: knots in its schedule, 0: rip
    float rip[STEPGLUE_RIPPLE_K][2][2];
    float knot_hz[STEPGLUE_RIPPLE_K][2][STEPGLUE_RIPPLE_KNOTS];
    float knot[STEPGLUE_RIPPLE_K][2][STEPGLUE_RIPPLE_KNOTS][2];
    uint8_t knots[STEPGLUE_RIPPLE_K][2];
    uint8_t rip_on;
    uint8_t ofs_fixed;      // the sense offset set, not learned
    struct stepglue_debug dbg;

    // status since the last query
    volatile uint16_t peak_ma, extrapolated, saturated;
};

static struct channel chans[STEPGLUE_MAX_CHANNELS];
static volatile uint8_t fault, stopped;

// Fault history: each channel's last DIAG_LEN periods (phase currents,
// winding voltages, speed, current target, closed loop), frozen when a
// fault stops the control; read with debug_read after a shutdown. Values
// as floats: ia, ib (A), ua, ub (V), vel (steps/s), cur (A), closed (0/1).
#define DIAG_LEN 32
#define DIAG_VALS 7
struct stepglue_diag {
    uint32_t magic;          // 0x5347444a once written
    uint8_t fault_ch;        // the channel whose sample was bad (0xff: none)
    uint8_t fault_code;
    uint8_t pos[STEPGLUE_MAX_CHANNELS]; // next slot per channel
    uint32_t fault_clock;    // the bad sample's clock
    float h[STEPGLUE_MAX_CHANNELS][DIAG_LEN][DIAG_VALS];
};
STEPGLUE_VISIBLE struct stepglue_diag stepglue_diag = { .fault_ch = 0xff };
// The slower history: every DIAG_SLOW_DIV-th period, the last
// DIAG_SLOW_LEN entries (100 ms) of channels 0 and 1 (X, Y): |i| (A),
// commanded vel (steps/s), |u| (V), closed (0/1), current target (A),
// load angle (el. deg), tracker speed (el. rad/s), blend, id_sp, iq_sp (A).
#define DIAG_SLOW_LEN 200
#define DIAG_SLOW_DIV 10
#define DIAG_SLOW_VALS 10
#define DIAG_SLOW_POST 40 // entries after the first fallback (20 ms), then frozen
struct stepglue_slow {
    uint32_t magic;
    uint16_t pos[2], div[2];
    uint16_t post;          // entries left to record after the trigger
    uint8_t state;          // 0 running, 1 triggered, 2 frozen
    uint8_t trig_ch;        // the channel that fell back first
    uint16_t trig_pos[2];   // each channel's slot at the trigger
    float h[2][DIAG_SLOW_LEN][DIAG_SLOW_VALS];
};
STEPGLUE_VISIBLE struct stepglue_slow stepglue_slow;
static volatile uint8_t control_running;
static volatile uint8_t overrun_why; // STEPGLUE_OVERRUN_*, the first one
static volatile uint32_t last_sample_clock, loop_ticks_max;
static uint32_t period_ticks;
// The time constants above in clock ticks (set by stepglue_configure(),
// so the interrupts don't divide)
static uint32_t rest_gap_ticks, start_half_ticks, vel_span_ticks, min_step_gap_ticks, rest_age_ticks, step_late_ticks;
#define STEP_STALE_US 1000000
static uint32_t step_stale_ticks;
int (*stepglue_test_path)(uint8_t ch, uint32_t t, int32_t *base, float *off);

// The highest winding voltage, V (stepglue_board.vlimit_mv)
STEPGLUE_RAM static float vlimit(void)
{
    uint16_t mv = stepglue_board.vlimit_mv ? stepglue_board.vlimit_mv : stepglue_board.vbus_mv;
    return mv * 1e-3f;
}

static uint32_t us_to_ticks(uint32_t us)
{
    return (uint32_t)((uint64_t)us * stepglue_board.clock_freq / 1000000u);
}

/****************************************************************
 * Faults and the safe state
 ****************************************************************/

STEPGLUE_RAM static void all_off(void)
{
    for (uint8_t ch = 0; ch < stepglue_board.channels; ch++)
        stepglue_hw_pwm_off(ch);
}

static void raise_fault(uint8_t code);

// The control interrupt didn't run, or not in time: outputs off
STEPGLUE_RAM static void overrun(uint8_t why)
{
    if (!fault)
        overrun_why = why;
    raise_fault(STEPGLUE_FAULT_OVERRUN);
}

uint8_t stepglue_overrun_reason(void)
{
    return overrun_why;
}

STEPGLUE_RAM static void raise_fault(uint8_t code)
{
    all_off();
    if (!fault)
        fault = code;
    stopped = 1;
}

STEPGLUE_VISIBLE void stepglue_foc_panic(void)
{
    raise_fault(STEPGLUE_FAULT_FOC);
}

STEPGLUE_RAM void stepglue_stop_all(void)
{
    all_off();
    stopped = 1;
}

uint8_t stepglue_fault(void)
{
    return fault;
}

// supervisor ticks a waiting motor has seen no control interrupt
static uint8_t silent;

STEPGLUE_RAM uint8_t stepglue_check(uint32_t now)
{
    if (fault)
        return fault;
    if (control_running) {
        int32_t since = (int32_t)(now - last_sample_clock);
        if (since > (int32_t)(2 * period_ticks))
            overrun(STEPGLUE_OVERRUN_SILENT);
        silent = 0;
        return fault;
    }
    // A motor waiting to be energized while the control interrupt never
    // started: the board layer isn't running it
    uint8_t waiting = 0;
    for (uint8_t ch = 0; ch < stepglue_board.channels; ch++)
        if (chans[ch].configured && chans[ch].enable_pin && chans[ch].ready == 1)
            waiting = 1;
    if (!waiting)
        silent = 0;
    else if (++silent >= 3)
        overrun(STEPGLUE_OVERRUN_NEVER);
    return fault;
}

void stepglue_reset(void)
{
    all_off();
    for (uint8_t ch = 0; ch < STEPGLUE_MAX_CHANNELS; ch++)
        if (chans[ch].foc_created) {
#if STEPGLUE_STAGEC
            if (chans[ch].stagec) {
                stagec_destroy(ch);
                continue;
            }
#endif
            stepglue_foc_destroy(ch);
        }
    memset(chans, 0, sizeof(chans));
    fault = stopped = control_running = overrun_why = silent = 0;
    last_sample_clock = loop_ticks_max = 0;
}

/****************************************************************
 * Set-up
 ****************************************************************/

STEPGLUE_RAM static struct channel *lookup(uint8_t ch)
{
    if (ch >= stepglue_board.channels || !chans[ch].configured)
        return NULL;
    return &chans[ch];
}

int stepglue_configure(uint8_t ch, const struct stepglue_config *cfg)
{
    if (ch >= stepglue_board.channels || chans[ch].configured)
        return STEPGLUE_E_CHANNEL;
    uint16_t ms = cfg->microsteps;
    if (!ms || ms > 256 || (ms & (ms - 1)))
        return STEPGLUE_E_PARAM;
    // Plausible stepper windings and constants; the stock motors are
    // 1.7 ohm, 2.6 mH, 0.1729 V s/rad (mainboard-firmware.md, 2.2)
    if (cfg->pole_pairs < 1 || cfg->pole_pairs > 100
        || cfg->r_mohm < 100 || cfg->r_mohm > 20000
        || cfg->l_uh < 100 || cfg->l_uh > 50000
        || cfg->ke_uvs < 1000 || cfg->ke_uvs > 2000000
        || cfg->lead_us < STEPGLUE_MIN_LEAD_US || cfg->lead_us > STEPGLUE_MAX_LEAD_US)
        return STEPGLUE_E_PARAM;

    struct channel *c = &chans[ch];
    memset(c, 0, sizeof(*c));
    c->microsteps = ms;
    c->pole_pairs = cfg->pole_pairs;
    c->r = cfg->r_mohm * 1e-3f;
    c->l = cfg->l_uh * 1e-6f;
    c->ke = cfg->ke_uvs * 1e-6f;
    // a two-phase motor: four full steps per electrical turn
    c->steps_per_rev = 4 * (int32_t)ms * cfg->pole_pairs;
    c->rad_per_step = 6.28318531f / (float)c->steps_per_rev;
    c->lead_ticks = cfg->lead_us < 0 ? -(int32_t)us_to_ticks((uint32_t)-cfg->lead_us)
                                     : (int32_t)us_to_ticks((uint32_t)cfg->lead_us);
    c->dir = 1;
    period_ticks = stepglue_board.clock_freq / stepglue_board.control_hz;
    rest_gap_ticks = us_to_ticks(REST_GAP_US);
    start_half_ticks = us_to_ticks(START_HALF_US);
    rest_age_ticks = us_to_ticks(REST_AGE_US);
    vel_span_ticks = us_to_ticks(VEL_SPAN_US);
    min_step_gap_ticks = us_to_ticks(MIN_STEP_GAP_US);
    step_stale_ticks = us_to_ticks(STEP_STALE_US);
    step_late_ticks = us_to_ticks(STEP_LATE_US);
    c->configured = 1;
    return STEPGLUE_OK;
}

int stepglue_set_current(uint8_t ch, uint16_t run_ma, uint16_t hold_ma, uint16_t hold_delay_ms)
{
    struct channel *c = lookup(ch);
    if (!c)
        return STEPGLUE_E_STATE;
    if (run_ma < 100 || run_ma > stepglue_board.max_run_ma[ch] || hold_ma > run_ma)
        return STEPGLUE_E_CURRENT;
    if (hold_delay_ms > 60000)
        return STEPGLUE_E_PARAM;
    // Trip: twice the run current, at least 500 mA over it, never above
    // the board's absolute level. Open loop near the voltage limit
    // overshoots by half (docs/creator5/stepglue.md, "Simulation")
    uint32_t trip = run_ma + (run_ma > 500 ? run_ma : 500);
    if (trip > stepglue_board.trip_ma[ch])
        trip = stepglue_board.trip_ma[ch];
    if (trip <= run_ma)
        return STEPGLUE_E_CURRENT;
    c->run_a = run_ma * 1e-3f;
    c->hold_a = hold_ma * 1e-3f;
    c->trip_a = trip * 1e-3f;
    c->hold_periods = (uint32_t)hold_delay_ms * stepglue_board.control_hz / 1000u;
    c->hold_step_a = (c->run_a - c->hold_a) * 1000.0f
                     / (HOLD_RAMP_MS * (float)stepglue_board.control_hz);
    return STEPGLUE_OK;
}

void stepglue_set_angle_sensor(uint8_t ch, float (*read)(void))
{
    if (ch < STEPGLUE_MAX_CHANNELS)
        chans[ch].angle_read = read;
}

int stepglue_set_sense_offset(uint8_t ch, int16_t a_ma, int16_t b_ma)
{
    struct channel *c = lookup(ch);
    if (!c || a_ma > OFS_MAX_A * 1000 || a_ma < -OFS_MAX_A * 1000 || b_ma > OFS_MAX_A * 1000
        || b_ma < -OFS_MAX_A * 1000)
        return -1;
    c->ofs[0] = a_ma * 0.001f;
    c->ofs[1] = b_ma * 0.001f;
    c->ofs_s = OFS_TAU_S;
    return 0;
}

int stepglue_learn_sense_offset(uint8_t ch, uint8_t on)
{
    struct channel *c = lookup(ch);
    if (!c)
        return -1;
    c->ofs_fixed = !on;
    c->ofs_u[0] = c->ofs_u[1] = c->ofs_th = 0;
    c->ofs_n = 0;
    c->ofs_dir = 0;
    return 0;
}

int stepglue_get_sense_offset(uint8_t ch, int16_t *a_ma, int16_t *b_ma, uint16_t *learned_ms)
{
    struct channel *c = lookup(ch);
    if (!c)
        return -1;
    *a_ma = (int16_t)(c->ofs[0] * 1000.0f);
    *b_ma = (int16_t)(c->ofs[1] * 1000.0f);
    *learned_ms = (uint16_t)(c->ofs_s * 1000.0f);
    return 0;
}

static void update_rip_on(struct channel *c)
{
    uint8_t on = 0;
    for (int i = 0; i < STEPGLUE_RIPPLE_K; i++)
        for (int d = 0; d < 2; d++)
            on |= c->knots[i][d] != 0 || c->rip[i][d][0] != 0 || c->rip[i][d][1] != 0;
    c->rip_on = on;
}

int stepglue_set_ripple(uint8_t ch, uint8_t k, uint8_t dir, int16_t cos_c, int16_t sin_c)
{
    struct channel *c = lookup(ch);
    if (!c)
        return STEPGLUE_E_STATE;
    if (k < 1 || k > STEPGLUE_RIPPLE_K || dir > STEPGLUE_RIP_BOTH || cos_c > RIP_MAX
        || cos_c < -RIP_MAX || sin_c > RIP_MAX || sin_c < -RIP_MAX)
        return STEPGLUE_E_PARAM;
    // The control interrupt reads these: the caller keeps it out (the
    // Klipper glue disables interrupts around this call)
    for (uint8_t d = 0; d < 2; d++) {
        if (dir != STEPGLUE_RIP_BOTH && dir != d)
            continue;
        c->rip[k - 1][d][0] = cos_c * RIP_UNIT;
        c->rip[k - 1][d][1] = sin_c * RIP_UNIT;
        c->knots[k - 1][d] = 0;
    }
    update_rip_on(c);
    return STEPGLUE_OK;
}

int stepglue_set_ripple_knot(uint8_t ch, uint8_t k, uint8_t dir, uint8_t i, uint16_t hz,
                             int16_t cos_c, int16_t sin_c)
{
    struct channel *c = lookup(ch);
    if (!c)
        return STEPGLUE_E_STATE;
    if (k < 1 || k > STEPGLUE_RIPPLE_K || dir > STEPGLUE_RIP_BOTH)
        return STEPGLUE_E_PARAM;
    uint8_t h = k - 1;
    if (i >= STEPGLUE_RIPPLE_KNOTS || !hz || cos_c > RIP_MAX || cos_c < -RIP_MAX
        || sin_c > RIP_MAX || sin_c < -RIP_MAX)
        return STEPGLUE_E_PARAM;
    for (uint8_t d = 0; d < 2; d++)
        if ((dir == STEPGLUE_RIP_BOTH || dir == d)
            && ((i && i != c->knots[h][d]) || (i && hz <= c->knot_hz[h][d][i - 1])))
            return STEPGLUE_E_PARAM;
    // As stepglue_set_ripple: the caller keeps the control interrupt out
    for (uint8_t d = 0; d < 2; d++) {
        if (dir != STEPGLUE_RIP_BOTH && dir != d)
            continue;
        c->knot_hz[h][d][i] = hz;
        c->knot[h][d][i][0] = cos_c * RIP_UNIT;
        c->knot[h][d][i][1] = sin_c * RIP_UNIT;
        c->knots[h][d] = i + 1;
        c->rip[h][d][0] = c->rip[h][d][1] = 0;
    }
    update_rip_on(c);
    return STEPGLUE_OK;
}

int stepglue_set_mode(uint8_t ch, uint8_t mode)
{
    struct channel *c = lookup(ch);
    if (!c || mode >= STEPGLUE_MODE_COUNT)
        return c ? STEPGLUE_E_PARAM : STEPGLUE_E_STATE;
    if (mode == STEPGLUE_MODE_OFF) {
        c->mode = mode;
        return STEPGLUE_OK;
    }
    if (c->foc_created)
        // one motor setup per configuration (stage B)
        return mode == c->mode ? STEPGLUE_OK : STEPGLUE_E_STATE;
    if (c->run_a <= 0)
        return STEPGLUE_E_STATE; // currents first
    if (mode == STEPGLUE_MODE_ANGLE && !c->angle_read)
        return STEPGLUE_E_STATE;
#if STEPGLUE_STAGEC
    if (mode == STEPGLUE_MODE_HYBRID) {
        struct stagec_setup s = {
            .pole_pairs = c->pole_pairs,
            .microsteps = c->microsteps,
            .pwm_delay = stepglue_board.pwm_delay,
            .r = c->r, .l = c->l, .ke = c->ke,
            .vdt = 0, // not known until identified or estimated at rest
            .vbus = stepglue_board.vbus_mv * 1e-3f,
            .period = 1.0f / (float)stepglue_board.control_hz,
            .current_bw = CURRENT_BW_HZ,
            .vlimit = vlimit(),
            .lead_s = (float)c->lead_ticks / (float)stepglue_board.clock_freq,
        };
        if (stagec_create(ch, &s))
            return STEPGLUE_E_CHANNEL;
        c->foc_created = c->stagec = 1;
        c->mode = mode;
        return STEPGLUE_OK;
    }
#else
    if (mode == STEPGLUE_MODE_HYBRID)
        return STEPGLUE_E_PARAM;
#endif
    struct stepglue_foc_params p = {
        .pole_pairs = c->pole_pairs,
        .mode = mode,
        .pwm_delay = stepglue_board.pwm_delay,
        .r = c->r, .l = c->l, .ke = c->ke,
        .vbus = stepglue_board.vbus_mv * 1e-3f,
        .vlimit = vlimit(),
        .period = 1.0f / (float)stepglue_board.control_hz,
        .current_bw = CURRENT_BW_HZ,
        .angle_read = c->angle_read,
    };
    if (stepglue_foc_create(ch, &p))
        return STEPGLUE_E_CHANNEL;
    c->foc_created = 1;
    c->mode = mode;
    return STEPGLUE_OK;
}

uint32_t stepglue_init_step(uint8_t ch)
{
    struct channel *c = lookup(ch);
    if (!c || !c->foc_created || c->ready)
        return 0;
#if STEPGLUE_STAGEC
    if (c->stagec) {
        uint32_t wait = stagec_init_step(ch);
        if (!wait) {
            c->ready = (int8_t)stagec_ready(ch);
            if (c->ready < 0)
                raise_fault(STEPGLUE_FAULT_FOC);
        }
        return wait;
    }
#endif
    uint32_t wait = stepglue_foc_init_step(ch);
    if (!wait) {
        c->ready = (int8_t)stepglue_foc_ready(ch);
        if (c->ready < 0)
            raise_fault(STEPGLUE_FAULT_FOC);
    }
    return wait;
}

/****************************************************************
 * Virtual pins (Klipper's step timer)
 ****************************************************************/

STEPGLUE_RAM void stepglue_pin_step(uint8_t ch, uint32_t clock)
{
    struct channel *c = lookup(ch);
    if (!c)
        return;
    // On the scheduled times: a step that ran late behind the control
    // interrupt and the next one, run right after it, are still a step
    // interval apart
    if (c->have_step && c->step_recent
        && clock - c->last_step_clock < min_step_gap_ticks) {
        // Klipper's step/unstep pair: the host isn't stepping on both edges
        raise_fault(STEPGLUE_FAULT_STEP_RATE);
        return;
    }
    c->pos += c->dir;
    uint16_t h = c->head;
    if ((uint16_t)(h - c->tail) >= RING) {
        raise_fault(STEPGLUE_FAULT_STEP_OVERFLOW);
        return;
    }
    struct knot *k = &c->ring[h & RING_MASK];
    k->clock = clock;
    k->pos = c->pos;
    k->dir = c->dir;
    barrier();
    c->head = h + 1;
    c->last_step_clock = clock;
    c->have_step = 1;
    c->step_recent = 1;
}

STEPGLUE_RAM void stepglue_pin_dir(uint8_t ch, uint8_t value)
{
    struct channel *c = lookup(ch);
    if (c)
        c->dir = value ? 1 : -1;
}

STEPGLUE_RAM void stepglue_pin_enable(uint8_t ch, uint8_t value)
{
    struct channel *c = lookup(ch);
    if (c)
        c->enable_pin = value ? 1 : 0;
}

/****************************************************************
 * Path reconstruction (control interrupt)
 ****************************************************************/

static uint32_t min_u32(uint32_t a, uint32_t b)
{
    return a < b ? a : b;
}

// Take the crossings up to clock t off the queue; keep the current run
// (same direction, no stop in between) for the velocity window
static void consume(struct channel *c, uint32_t t, uint16_t head)
{
    const uint32_t rest_gap = rest_gap_ticks;
    while (c->tail != head) {
        const struct knot *n = &c->ring[c->tail & RING_MASK];
        if ((int32_t)(n->clock - t) > 0)
            break;
        uint32_t dt = c->have_k0 ? n->clock - c->k0.clock : rest_gap;
        if (dt >= rest_gap || n->dir != c->k0.dir) {
            c->dt_prev = 0;
            c->run_n = 0;
        } else {
            c->dt_prev = dt;
        }
        c->k0 = *n;
        c->have_k0 = 1;
        c->run_clock[c->run_i] = n->clock;
        c->run_i = (uint8_t)((c->run_i + 1) % RUN_HIST);
        if (c->run_n < RUN_HIST)
            c->run_n++;
        c->tail++;
        // Velocity at k0: over the run's crossings within VEL_SPAN_US (at
        // least the last interval): Klipper's compressed steps come up to
        // max_stepper_error (25 us) early, too much for a single interval
        c->v_knot = 0;
        if (c->run_n >= 2) {
            const uint32_t span = vel_span_ticks;
            uint32_t w = 0;
            uint8_t k;
            for (k = 1; k < c->run_n; k++) {
                uint32_t tj = c->run_clock[(c->run_i + RUN_HIST - 1 - k) % RUN_HIST];
                uint32_t d = n->clock - tj;
                if (k > 1 && d > span)
                    break;
                w = d;
            }
            c->v_knot = (float)(k - 1) / (float)w; // steps per tick
        }
    }
}

// The commanded position at clock t (now: the sampling instant, t may be
// before or after it): *base + *off steps, *off within about a step of
// the last crossing so float keeps it exact. Returns 1 if extrapolated.
STEPGLUE_RAM static int reconstruct(struct channel *c, uint32_t t, uint32_t now, int32_t *base, float *off)
{
    uint16_t head = c->head;
    barrier();
    consume(c, t, head);
    if (!c->have_k0) {
        *base = 0;
        *off = 0;
        return 0;
    }
    // Offsets from the rest point p0 = k0.pos: k0's crossing is at -d0/2
    // At rest: hold the crossing's age at REST_AGE_US, long after the
    // path below has settled. Left to grow, the differences from it wrap
    // (2^32 ticks, 7.16 s at 600 MHz) and the path replays the stop: a
    // jump of up to a few steps, a click every 7 s per motor. (A crossing
    // up to the lead ahead of now is not old.)
    uint32_t age = now - c->k0.clock;
    if (age > rest_age_ticks && age < 0u - rest_age_ticks)
        c->k0.clock = now - rest_age_ticks;
    const float d0 = c->k0.dir;
    *base = c->k0.pos;
    const uint32_t e = t - c->k0.clock;
    if (c->tail != head) {
        // The next crossing is known: a straight line to it, or, after a
        // stop or before a start, c0 -> p0 in h_out, rest, p0 -> c1 in h_in
        const uint32_t rest_gap = rest_gap_ticks;
        const struct knot *n1 = &c->ring[c->tail & RING_MASK];
        uint32_t span = n1->clock - c->k0.clock;
        float c1 = (float)(n1->pos - c->k0.pos) - 0.5f * n1->dir;
        uint32_t half = span / 2;
        uint32_t h_out = c->dt_prev ? min_u32(half, c->dt_prev) : half;
        uint32_t h_in;
        if ((uint16_t)(c->tail + 1) != head) {
            const struct knot *n2 = &c->ring[(c->tail + 1) & RING_MASK];
            uint32_t dn = n2->clock - n1->clock;
            h_in = dn < rest_gap && n2->dir == n1->dir ? min_u32(half, dn) : half;
        } else {
            h_in = min_u32(half, start_half_ticks);
        }
        if (!h_out || !h_in)
            *off = c1;
        else if (e < h_out)
            *off = -0.5f * d0 + 0.5f * d0 * (float)e / (float)h_out;
        else if (e < span - h_in)
            *off = 0;
        else
            *off = c1 * (float)(e - (span - h_in)) / (float)h_in;
        return 0;
    }
    // Next crossing not known yet: on at the run's speed. Up to now, less
    // the time a step can take to reach the glue (STEP_LATE_US), the path
    // can't have reached the next crossing (no step came); past that it
    // goes on at that speed. A step overdue by half an interval means a
    // stop: settle on the rest point p0.
    float x; // steps from the crossing, in d0's direction
    if (c->v_knot > 0) {
        uint32_t e_now = now - c->k0.clock;
        e_now = (int32_t)e_now > (int32_t)step_late_ticks ? e_now - step_late_ticks : 0;
        float s_now = c->v_knot * (float)((int32_t)e_now < (int32_t)e ? e_now : e);
        if (s_now < 1.0f) {
            x = c->v_knot * (float)e;
        } else if (s_now < 1.5f) {
            x = 1.0f;
        } else {
            float g = (s_now - 1.5f) * (1.0f / 1.5f);
            x = g < 1.0f ? 1.0f - 0.5f * g : 0.5f;
        }
    } else {
        // the first step of a run: towards p0 as from rest
        uint32_t h = start_half_ticks;
        x = e < h ? 0.5f * (float)e / (float)h : 0.5f;
    }
    *off = d0 * (x - 0.5f);
    return 1;
}

/****************************************************************
 * Control interrupt
 ****************************************************************/

STEPGLUE_RAM static void set_energized(uint8_t ch, struct channel *c, uint8_t on)
{
    if (on == c->energized)
        return;
#if STEPGLUE_STAGEC
    // Stage C hook
    if (c->stagec) {
        if (on) {
            stagec_enable(ch, 1);
            stepglue_hw_pwm_on(ch);
            c->cur_a = c->run_a;
        } else {
            stepglue_hw_pwm_off(ch);
            stagec_enable(ch, 0);
        }
        c->energized = on;
        return;
    }
#endif
    if (on) {
        stepglue_foc_enable(ch, 1);
        stepglue_hw_pwm_on(ch);
        c->cur_a = c->run_a;
    } else {
        stepglue_hw_pwm_off(ch);
        stepglue_foc_enable(ch, 0);
    }
    c->energized = on;
}

// sin and cos of x (rad, any value) within 2e-4: the ripple correction's
// harmonics (no libm in the control interrupt)
STEPGLUE_RAM static void sincos_small(float x, float *sn, float *cs)
{
    const float pi = 3.14159265f, tau = 6.2831853f;
    x -= tau * (float)(int32_t)(x / tau);
    if (x > pi)
        x -= tau;
    else if (x < -pi)
        x += tau;
    // cos(x) = sin(x + pi/2), both reduced to [-pi/2, pi/2] by symmetry
    float y[2] = {x, x + pi / 2};
    if (y[1] > pi)
        y[1] -= tau;
    float r[2];
    for (int i = 0; i < 2; i++) {
        float v = y[i];
        if (v > pi / 2)
            v = pi - v;
        else if (v < -pi / 2)
            v = -pi - v;
        float v2 = v * v; // Taylor to x^9 on [-pi/2, pi/2]: under 4e-6
        r[i] = v * (1 - v2 / 6 * (1 - v2 / 20 * (1 - v2 / 42 * (1 - v2 / 72))));
    }
    *sn = r[0];
    *cs = r[1];
}

// Harmonic h's terms (h = k - 1) in direction d at electrical frequency hz
// (0 or more): its constant, or from its schedule, linear between knots
// and held beyond the ends
STEPGLUE_RAM static void dir_terms(const struct channel *c, uint8_t h, uint8_t d, float hz,
                                   float r[2])
{
    uint8_t n = c->knots[h][d], i = 1;
    if (!n) {
        r[0] = c->rip[h][d][0];
        r[1] = c->rip[h][d][1];
        return;
    }
    const float *kh = c->knot_hz[h][d];
    const float(*kv)[2] = c->knot[h][d];
    if (hz <= kh[0] || n == 1) {
        r[0] = kv[0][0];
        r[1] = kv[0][1];
        return;
    }
    while (i < n - 1 && hz > kh[i])
        i++;
    if (hz >= kh[i]) {
        r[0] = kv[i][0];
        r[1] = kv[i][1];
        return;
    }
    float f = (hz - kh[i - 1]) / (kh[i] - kh[i - 1]);
    r[0] = kv[i - 1][0] + f * (kv[i][0] - kv[i - 1][0]);
    r[1] = kv[i - 1][1] + f * (kv[i][1] - kv[i - 1][1]);
}

// The ripple correction at electrical angle th and frequency hz (signed:
// the direction): sum of c_k cos(k th) + s_k sin(k th), the harmonics by
// the angle sum recurrence. Below RIP_BLEND_HZ the forward and reverse
// terms blend linearly (their mean at rest): no step at a reversal.
STEPGLUE_RAM static float ripple_angle(const struct channel *c, float th, float hz)
{
    float s1, c1;
    sincos_small(th, &s1, &c1);
    float sk = s1, ck = c1, sp = 0, cp = 1, d = 0;
    float wf = 0.5f + hz * (0.5f / RIP_BLEND_HZ); // forward's weight
    wf = wf > 1.0f ? 1.0f : wf < 0.0f ? 0.0f : wf;
    if (hz < 0)
        hz = -hz;
    for (int k = 0; k < STEPGLUE_RIPPLE_K; k++) {
        float r[2], q[2];
        if (wf >= 1.0f) {
            dir_terms(c, (uint8_t)k, STEPGLUE_RIP_FWD, hz, r);
        } else if (wf <= 0.0f) {
            dir_terms(c, (uint8_t)k, STEPGLUE_RIP_REV, hz, r);
        } else {
            dir_terms(c, (uint8_t)k, STEPGLUE_RIP_FWD, hz, r);
            dir_terms(c, (uint8_t)k, STEPGLUE_RIP_REV, hz, q);
            r[0] = q[0] + wf * (r[0] - q[0]);
            r[1] = q[1] + wf * (r[1] - q[1]);
        }
        d += r[0] * ck + r[1] * sk;
        float sn = 2 * c1 * sk - sp, cn = 2 * c1 * ck - cp;
        sp = sk;
        cp = ck;
        sk = sn;
        ck = cn;
    }
    return d;
}

// Sense offset learning (OFS_TAU_S), one period: w the commanded speed
// (mechanical rad/s), u this period's phase voltages. A turn counts only
// if it ran at speed in one direction throughout.
STEPGLUE_RAM static void learn_offset(struct channel *c, float w, const float u[2])
{
    if (c->ofs_fixed)
        return;
    float we = w * c->pole_pairs;
    int8_t dir = we > 0 ? 1 : -1;
    float awe = we < 0 ? -we : we;
    if (c->r <= 0 || awe < 6.2831853f * OFS_MIN_HZ || dir != c->ofs_dir) {
        c->ofs_u[0] = c->ofs_u[1] = c->ofs_th = 0;
        c->ofs_n = 0;
        c->ofs_dir = awe < 6.2831853f * OFS_MIN_HZ ? 0 : dir;
        if (!c->ofs_dir)
            return;
        c->ofs_w0 = awe;
    }
    c->ofs_u[0] += u[0];
    c->ofs_u[1] += u[1];
    c->ofs_n++;
    c->ofs_th += awe / (float)stepglue_board.control_hz;
    if (c->ofs_th < 6.2831853f)
        return;
    // A whole turn: its mean voltage over R is the real DC current; only
    // at a steady speed (within 5 %): accelerating, the back-EMF and the
    // inductive drop don't cancel over the turn
    float w0 = c->ofs_w0;
    c->ofs_w0 = awe;
    if (awe > 1.05f * w0 || awe < 0.95f * w0) {
        c->ofs_u[0] = c->ofs_u[1] = c->ofs_th = 0;
        c->ofs_n = 0;
        return;
    }
    float turn_s = (float)c->ofs_n / (float)stepglue_board.control_hz;
    // the mean of all turns so far until a time constant's worth, then
    // the slow average: the first turns take most of the offset out
    float k = turn_s / (c->ofs_s + turn_s < OFS_TAU_S ? c->ofs_s + turn_s : OFS_TAU_S);
    for (int p = 0; p < 2; p++) {
        float o = c->ofs[p] - k * c->ofs_u[p] / ((float)c->ofs_n * c->r);
        c->ofs[p] = o > OFS_MAX_A ? OFS_MAX_A : o < -OFS_MAX_A ? -OFS_MAX_A : o;
    }
    c->ofs_u[0] = c->ofs_u[1] = c->ofs_th = 0;
    c->ofs_n = 0;
    c->ofs_s = c->ofs_s + turn_s > OFS_TAU_S ? OFS_TAU_S : c->ofs_s + turn_s;
}

STEPGLUE_RAM static void control_channel(uint8_t ch, struct channel *c, uint32_t sample_clock)
{
    float ia = 0, ib = 0;
    int bad = stepglue_hw_sense(ch, &ia, &ib);
    if (bad && c->mode != STEPGLUE_MODE_OFF) {
        if (!fault) {
            stepglue_diag.fault_ch = ch;
            stepglue_diag.fault_code = STEPGLUE_FAULT_SENSE;
            stepglue_diag.fault_clock = sample_clock;
        }
        raise_fault(STEPGLUE_FAULT_SENSE);
        return;
    }
    if (c->energized) { // off, the sense reads 0
        ia -= c->ofs[0];
        ib -= c->ofs[1];
    }
    // A step older than STEP_STALE_US: the step rate check leaves it be
    // (signed: a step's scheduled time can be after this sample's)
    if (c->step_recent && (int32_t)(sample_clock - c->last_step_clock) > (int32_t)step_stale_ticks)
        c->step_recent = 0;
    // Supervisor: the phase currents against the trip level
    float aa = ia < 0 ? -ia : ia, ab = ib < 0 ? -ib : ib;
    float peak = aa > ab ? aa : ab;
    uint16_t pk_ma = (uint16_t)(peak > 60.0f ? 60000 : peak * 1000.0f);
    if (pk_ma > c->peak_ma)
        c->peak_ma = pk_ma;
    if (c->trip_a > 0 && peak > c->trip_a) {
        if (++c->oc_count >= OVERCURRENT_SAMPLES) {
            raise_fault(STEPGLUE_FAULT_OVERCURRENT);
            return;
        }
    } else {
        c->oc_count = 0;
    }

    // The path, always (so the step queue drains while off)
    uint32_t t = sample_clock + (uint32_t)c->lead_ticks;
    int32_t base;
    float off;
    int extrapolated = reconstruct(c, t, sample_clock, &base, &off);
    if (stepglue_test_path)
        extrapolated = stepglue_test_path(ch, t, &base, &off);
    if (extrapolated && c->energized)
        c->extrapolated++;
    // velocity over the last VEL_WINDOW periods
    uint8_t hp = c->hist_pos;
    float vel = ((float)(base - c->hist_int[hp]) + (off - c->hist_frac[hp]))
                * (float)stepglue_board.control_hz / VEL_WINDOW;
    c->hist_int[hp] = base;
    c->hist_frac[hp] = off;
    c->hist_pos = (uint8_t)((hp + 1) % VEL_WINDOW);

    uint8_t want = c->enable_pin && c->mode != STEPGLUE_MODE_OFF && c->ready == 1;
    set_energized(ch, c, want);
    if (!c->energized)
        return;

    // Run current while steps come, hold after the delay (ramped down).
    // Counted in control periods from the last step seen here, not by
    // the clock: the time since the last step would wrap (2^32 ticks,
    // 7.16 s at 600 MHz) and bring run current back for the delay.
    uint16_t head = c->head;
    if (head != c->quiet_head) {
        c->quiet_head = head;
        c->quiet = 0;
    } else if (c->quiet < c->hold_periods) {
        c->quiet++;
    }
    const uint8_t stepping = c->have_step && c->quiet < c->hold_periods;
    if (stepping) {
        c->cur_a = c->run_a;
    } else if (c->cur_a > c->hold_a) {
        c->cur_a -= c->hold_step_a;
        if (c->cur_a < c->hold_a)
            c->cur_a = c->hold_a;
    }

#if STEPGLUE_STAGEC
    if (c->stagec) {
        // Stage C hook: the hybrid does the rest of the period
        // the ripple correction as in open loop below (stage C weighs it
        // by the open loop's share)
        float rip = 0;
        if (c->rip_on) {
            int32_t rb = (base - (int32_t)c->microsteps) % c->steps_per_rev;
            if (rb < 0)
                rb += c->steps_per_rev;
            float th = ((float)rb + off) * c->rad_per_step * c->pole_pairs;
            rip = ripple_angle(c, th, vel * c->rad_per_step * c->pole_pairs
                                      * (0.5f / 3.14159265f));
        }
        struct stagec_in si = {
            .ia = ia, .ib = ib, .base = base, .off = off, .vel = vel, .rip = rip,
            .cur = c->cur_a, .run = c->run_a, .hold = c->hold_a,
            .stepping = stepping,
            // the offset learned (one time constant) or set
            .sense_ok = c->ofs_s >= OFS_TAU_S,
        };
        int ev = stagec_run(ch, &si);
        {
            // closed loop the observer couples the phases: an offset error
            // isn't R times its own DC there; learn in open loop only
            float u[2];
            int open = stagec_voltage(ch, &u[0], &u[1]);
            learn_offset(c, open ? vel * c->rad_per_step : 0.0f, u);
            uint8_t dp = stepglue_diag.pos[ch];
            float *d = stepglue_diag.h[ch][dp];
            d[0] = ia;
            d[1] = ib;
            d[2] = u[0];
            d[3] = u[1];
            d[4] = vel;
            d[5] = c->cur_a;
            d[6] = open ? 0.0f : 1.0f;
            stepglue_diag.pos[ch] = (uint8_t)((dp + 1) % DIAG_LEN);
            stepglue_diag.magic = 0x5347444a;
            if (ch < 2 && stepglue_slow.state != 2
                && ++stepglue_slow.div[ch] >= DIAG_SLOW_DIV) {
                stepglue_slow.div[ch] = 0;
                uint16_t sp = stepglue_slow.pos[ch];
                float *e = stepglue_slow.h[ch][sp], sd[6];
                stagec_diag(ch, sd);
                e[0] = sqrtf(ia * ia + ib * ib);
                e[1] = vel;
                e[2] = sqrtf(u[0] * u[0] + u[1] * u[1]);
                e[3] = d[6];
                e[4] = c->cur_a;
                e[5] = sd[0];
                e[6] = sd[1];
                e[7] = sd[2];
                e[8] = sd[3];
                e[9] = sd[4];
                stepglue_slow.pos[ch] = (uint16_t)((sp + 1) % DIAG_SLOW_LEN);
                stepglue_slow.magic = 0x53474453;
                // count the trigger's tail on channel 0's entries (X and Y
                // record every period alike)
                if (stepglue_slow.state == 1 && ch == 0 && --stepglue_slow.post == 0)
                    stepglue_slow.state = 2;
            }
        }
        if (ev & STAGEC_EV_SATURATED)
            c->saturated++;
        if ((ev & STAGEC_EV_FALLBACK) && ch < 2 && stepglue_slow.state == 0) {
            stepglue_slow.state = 1;
            stepglue_slow.trig_ch = ch;
            stepglue_slow.post = DIAG_SLOW_POST;
            stepglue_slow.trig_pos[0] = stepglue_slow.pos[0];
            stepglue_slow.trig_pos[1] = stepglue_slow.pos[1];
        }
        if (ev & STAGEC_EV_FAULT)
            raise_fault(STEPGLUE_FAULT_STALL);
        c->dbg.pos_int = base;
        c->dbg.pos_frac = off;
        c->dbg.velocity = vel;
        c->dbg.current = c->cur_a;
        return;
    }
#endif
    struct stepglue_foc_in in;
    in.ia = ia;
    in.ib = ib;
    float w = vel * c->rad_per_step;
    if (c->mode == STEPGLUE_MODE_OPEN_LOOP) {
        // SimpleFOC puts the current a quarter electrical turn (one full
        // step) ahead of the angle: aim the angle one full step back, so
        // the rotor (unloaded) sits at the commanded position. Wrapped to
        // one turn, exact in float.
        int32_t b = (base - (int32_t)c->microsteps) % c->steps_per_rev;
        if (b < 0)
            b += c->steps_per_rev;
        in.angle = ((float)b + off) * c->rad_per_step;
        if (c->rip_on)
            // th: the angle's electrical value (a quarter turn behind the
            // commanded position: a fixed phase the calibration takes in)
            in.angle += ripple_angle(c, in.angle * c->pole_pairs,
                                     w * c->pole_pairs * (0.5f / 3.14159265f))
                        / c->pole_pairs;
        // The commanded frame: the current on q is the rotor's d axis, so
        // the back-EMF and the inductive drop add up on -d, (ke + p L i) w.
        // Above the speed where that reaches the bus voltage the current
        // can't be held; ask for no more than fits (never below hold):
        // without this the current loop loses control and the phase
        // current overshoots (docs/creator5/stepglue.md, "Voltage limit")
        float i = c->cur_a;
        float aw = w < 0 ? -w : w;
        float vmax = VFF_SHARE * vlimit();
        if ((c->ke + c->pole_pairs * c->l * i) * aw > vmax) {
            float fit = (vmax / aw - c->ke) / (c->pole_pairs * c->l);
            i = fit > c->hold_a ? fit : c->hold_a;
            c->saturated++;
        }
        in.current = i;
        in.vd_ff = -(c->ke + c->pole_pairs * c->l * i) * w;
        in.vq_ff = c->r * i;
    } else {
        in.angle = ((float)base + off) * c->rad_per_step;
        in.current = c->run_a;
        in.vd_ff = 0;
        in.vq_ff = c->ke * w; // the back-EMF on q; SimpleFOC decouples d
    }
    in.velocity = w;
    stepglue_foc_run(ch, &in);
    if (c->mode == STEPGLUE_MODE_OPEN_LOOP) {
        float u[2];
        stepglue_foc_voltage(ch, &u[0], &u[1]);
        learn_offset(c, w, u);
    }

    c->dbg.pos_int = base;
    c->dbg.pos_frac = off;
    c->dbg.velocity = vel;
    c->dbg.current = in.current;
}

STEPGLUE_RAM void stepglue_control(uint32_t sample_clock)
{
    uint32_t start = stepglue_hw_clock();
    if (stopped)
        return;
    if (control_running) {
        int32_t d = (int32_t)(sample_clock - last_sample_clock);
        if (d > (int32_t)(period_ticks + period_ticks / 2) || d < (int32_t)(period_ticks / 2)) {
            overrun(d > (int32_t)period_ticks ? STEPGLUE_OVERRUN_GAP : STEPGLUE_OVERRUN_EARLY);
            return;
        }
    }
    last_sample_clock = sample_clock;
    control_running = 1;
    for (uint8_t ch = 0; ch < stepglue_board.channels; ch++) {
        struct channel *c = &chans[ch];
        if (!c->configured || !c->foc_created)
            continue;
        control_channel(ch, c, sample_clock);
        if (stopped)
            return;
    }
    uint32_t took = stepglue_hw_clock() - start;
    if (took > loop_ticks_max)
        loop_ticks_max = took;
    // The next period's samples are due: taking longer is an overrun
    if (took > period_ticks)
        overrun(STEPGLUE_OVERRUN_LONG);
}

/****************************************************************
 * Status
 ****************************************************************/

void stepglue_get_status(uint8_t ch, struct stepglue_status *st)
{
    memset(st, 0, sizeof(*st));
    st->fault = fault;
    if (ch >= STEPGLUE_MAX_CHANNELS)
        return;
    struct channel *c = &chans[ch];
    st->flags = (c->configured ? STEPGLUE_ST_CONFIGURED : 0)
                | (c->ready == 1 ? STEPGLUE_ST_READY : 0)
                | (c->energized ? STEPGLUE_ST_ENABLED : 0)
                | (c->energized && c->cur_a < c->run_a ? STEPGLUE_ST_HOLD : 0)
                | (fault ? STEPGLUE_ST_FAULT : 0);
    st->position = c->pos;
    st->peak_ma = c->peak_ma;
    st->extrapolated = c->extrapolated;
    st->saturated = c->saturated;
    st->loop_ticks = loop_ticks_max;
    c->peak_ma = 0;
    c->extrapolated = 0;
    c->saturated = 0;
    loop_ticks_max = 0;
}

void stepglue_get_debug(uint8_t ch, struct stepglue_debug *d)
{
    *d = chans[ch].dbg;
}
