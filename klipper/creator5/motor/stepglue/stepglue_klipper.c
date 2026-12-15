// SPDX-License-Identifier: GPL-3.0-or-later
//
// Klipper's side of Kiln's step glue (docs/creator5/stepglue.md,
// "Commands"): the motor commands, the virtual step/dir/enable pins, the
// stepped SimpleFOC start-up, the supervisor timer and the shutdown hook.
// Built into Klipper's main board firmware for the Creator 5; it needs
// Klipper's headers, the rest of the glue (stepglue.c, stepglue_foc.cpp)
// doesn't.
//
// The chip layer provides STEPGLUE_VPIN_BASE (the first of the nine
// virtual pin numbers) and routes gpio_out_setup/write/toggle of those pins
// to stepglue_vpin_write() and stepglue_vpin_toggle() (stepglue_klipper.h).
#include "basecmd.h" // oid_alloc
#include "board/irq.h" // irq_disable
#include "board/misc.h" // timer_read_time
#include "command.h" // DECL_COMMAND
#include "sched.h" // struct timer

#include "stepglue.h"
#include "stepglue_klipper.h"
#if STEPGLUE_STAGEC
#include "stagec.h"
#endif

#define SUPERVISOR_US 1000

// Klipper's names for the virtual pins: motor<channel>_step/_dir/_enable
DECL_ENUMERATION("pin", "motor0_step", STEPGLUE_VPIN_BASE + 0);
DECL_ENUMERATION("pin", "motor0_dir", STEPGLUE_VPIN_BASE + 1);
DECL_ENUMERATION("pin", "motor0_enable", STEPGLUE_VPIN_BASE + 2);
DECL_ENUMERATION("pin", "motor1_step", STEPGLUE_VPIN_BASE + 3);
DECL_ENUMERATION("pin", "motor1_dir", STEPGLUE_VPIN_BASE + 4);
DECL_ENUMERATION("pin", "motor1_enable", STEPGLUE_VPIN_BASE + 5);
DECL_ENUMERATION("pin", "motor2_step", STEPGLUE_VPIN_BASE + 6);
DECL_ENUMERATION("pin", "motor2_dir", STEPGLUE_VPIN_BASE + 7);
DECL_ENUMERATION("pin", "motor2_enable", STEPGLUE_VPIN_BASE + 8);
// The host module checks this before using the commands below
DECL_CONSTANT("STEPGLUE", 1);
#if STEPGLUE_STAGEC
// ... and this before mode 3 (hybrid) and the motor_stagec_* commands
DECL_CONSTANT("STEPGLUE_STAGEC", 1);
#endif

struct motor {
    struct timer init_timer;
    // init_queued: init_timer is on Klipper's timer list. Adding a timer
    // that is already on it corrupts the list (sched_add_timer assumes it
    // is not), so a start-up step waiting there is never added again.
    uint8_t ch, init_pending, init_queued;
};
void command_config_motor(uint32_t *args);

// The scheduled time of the step stepper_event() is running (Klipper's
// src/stepper.c with klipper/mcu-patches/creator5/0023): the step pins
// stamp each step with it, not the time the toggle comes
extern uint32_t stepper_event_time;

static struct timer supervisor;
static struct task_wake init_wake;
static uint8_t dir_level[STEPGLUE_MAX_CHANNELS];
static uint8_t need_reset;

/****************************************************************
 * Virtual pins (called by the chip layer's gpio functions)
 ****************************************************************/

STEPGLUE_RAM void
stepglue_vpin_write(uint32_t vpin, uint8_t val)
{
    uint32_t n = vpin - STEPGLUE_VPIN_BASE;
    uint8_t ch = n / 3;
    if (ch >= STEPGLUE_MAX_CHANNELS)
        return;
    switch (n % 3) {
    case 1:
        dir_level[ch] = !!val;
        stepglue_pin_dir(ch, dir_level[ch]);
        break;
    case 2:
        stepglue_pin_enable(ch, val);
        break;
    default:
        // the step pin's level means nothing: each toggle is a step
        break;
    }
}

STEPGLUE_RAM void
stepglue_vpin_toggle(uint32_t vpin)
{
    uint32_t n = vpin - STEPGLUE_VPIN_BASE;
    uint8_t ch = n / 3;
    if (ch >= STEPGLUE_MAX_CHANNELS)
        return;
    switch (n % 3) {
    case 0:
        stepglue_pin_step(ch, stepper_event_time);
        break;
    case 1:
        dir_level[ch] = !dir_level[ch];
        stepglue_pin_dir(ch, dir_level[ch]);
        break;
    default:
        break;
    }
}

/****************************************************************
 * Supervisor and shutdown
 ****************************************************************/

// Every millisecond: the control interrupt still running, and a fault it
// latched (the outputs are already off) reported as Klipper's shutdown
STEPGLUE_RAM static uint_fast8_t
supervisor_event(struct timer *t)
{
    // the time now, not the waketime: on the printer this timer has run up
    // to 0.44 ms before its waketime (cause open, stagec.md section 10),
    // which against the waketime read as the control interrupt silent
    switch (stepglue_check(timer_read_time())) {
    case STEPGLUE_FAULT_NONE:
        break;
    case STEPGLUE_FAULT_OVERCURRENT:
        shutdown("Motor overcurrent");
    case STEPGLUE_FAULT_SENSE:
        shutdown("Motor current sense fault");
    case STEPGLUE_FAULT_OVERRUN:
        switch (stepglue_overrun_reason()) {
        case STEPGLUE_OVERRUN_SILENT:
            shutdown("Motor control overrun (no period for 2 periods)");
        case STEPGLUE_OVERRUN_NEVER:
            shutdown("Motor control overrun (control never started)");
        case STEPGLUE_OVERRUN_GAP:
            shutdown("Motor control overrun (a period late)");
        case STEPGLUE_OVERRUN_EARLY:
            shutdown("Motor control overrun (a period early)");
        case STEPGLUE_OVERRUN_LONG:
            shutdown("Motor control overrun (control too long)");
        default:
            shutdown("Motor control overrun");
        }
    case STEPGLUE_FAULT_STEP_OVERFLOW:
        shutdown("Motor step queue overflow");
    case STEPGLUE_FAULT_STEP_RATE:
        shutdown("Motor steps too close (step_pulse_duration must be 100ns)");
    case STEPGLUE_FAULT_STALL:
        shutdown("Motor stall");
    default:
        shutdown("Motor control fault");
    }
    t->waketime += timer_from_us(SUPERVISOR_US);
    return SF_RESCHEDULE;
}

void
stepglue_shutdown(void)
{
    stepglue_stop_all();
    need_reset = 1;
    // Klipper's shutdown empties its timer list: the next configuration
    // adds the supervisor again (a config_reset keeps this file's state)
    supervisor.func = NULL;
    uint8_t oid;
    struct motor *m;
    foreach_oid(oid, m, command_config_motor) {
        m->init_queued = 0;
    }
}
DECL_SHUTDOWN(stepglue_shutdown);

/****************************************************************
 * Commands
 ****************************************************************/

static void
check(int err)
{
    switch (err) {
    case STEPGLUE_OK:
        return;
    case STEPGLUE_E_CHANNEL:
        shutdown("Invalid motor channel");
    case STEPGLUE_E_CURRENT:
        shutdown("Motor current above the board's limit");
    case STEPGLUE_E_STATE:
        shutdown("Motor command out of order");
    default:
        shutdown("Invalid motor parameter");
    }
}

void
command_config_motor(uint32_t *args)
{
    if (need_reset) {
        // a new configuration after a shutdown (config_reset)
        stepglue_reset();
        need_reset = 0;
    }
    struct motor *m = oid_alloc(args[0], command_config_motor, sizeof(*m));
    m->ch = args[1];
    struct stepglue_config cfg = {
        .microsteps = args[2], .pole_pairs = args[3], .r_mohm = args[4],
        .l_uh = args[5], .ke_uvs = args[6], .lead_us = (int16_t)args[7],
    };
    check(stepglue_configure(m->ch, &cfg));
    // The dir pin was set up with the stepper (config_stepper comes first)
    // and is only toggled from here on: take its level now
    stepglue_pin_dir(m->ch, dir_level[m->ch]);
    if (!supervisor.func) {
        irq_disable();
        supervisor.func = supervisor_event;
        supervisor.waketime = timer_read_time() + timer_from_us(SUPERVISOR_US);
        sched_add_timer(&supervisor);
        irq_enable();
    }
}
DECL_COMMAND(command_config_motor,
             "config_motor oid=%c channel=%c microsteps=%hu pole_pairs=%c"
             " r_mohm=%u l_uh=%u ke_uvs=%u lead_us=%hi");

static struct motor *
motor_oid_lookup(uint8_t oid)
{
    return oid_lookup(oid, command_config_motor);
}

void
command_motor_set_current(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    // the control interrupt reads the currents and the trip level together
    irq_disable();
    int err = stepglue_set_current(m->ch, args[1], args[2], args[3]);
    irq_enable();
    check(err);
}
DECL_COMMAND(command_motor_set_current,
             "motor_set_current oid=%c run_ma=%hu hold_ma=%hu hold_delay_ms=%hu");

static uint_fast8_t
init_event(struct timer *t)
{
    struct motor *m = container_of(t, struct motor, init_timer);
    m->init_queued = 0; // SF_DONE: off the list
    m->init_pending = 1;
    sched_wake_task(&init_wake);
    return SF_DONE;
}

void
command_motor_set_mode(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    check(stepglue_set_mode(m->ch, args[1]));
    if (args[1] != STEPGLUE_MODE_OFF) {
        m->init_pending = 1;
        sched_wake_task(&init_wake);
    }
}
DECL_COMMAND(command_motor_set_mode, "motor_set_mode oid=%c mode=%c");

// SimpleFOC's start-up, one step at a time, never blocking
void
stepglue_init_task(void)
{
    if (!sched_check_wake(&init_wake))
        return;
    uint8_t oid;
    struct motor *m;
    foreach_oid(oid, m, command_config_motor) {
        // A step already waiting on its timer carries the start-up on
        if (!m->init_pending || m->init_queued)
            continue;
        m->init_pending = 0;
        uint32_t wait = stepglue_init_step(m->ch);
        if (wait) {
            irq_disable();
            m->init_timer.func = init_event;
            m->init_timer.waketime = timer_read_time() + timer_from_us(wait);
            m->init_queued = 1;
            sched_add_timer(&m->init_timer);
            irq_enable();
        } else if (stepglue_fault()) {
            shutdown("Motor start-up failed");
        }
    }
}
DECL_TASK(stepglue_init_task);

void
command_motor_query(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stepglue_status st;
    irq_disable();
    stepglue_get_status(m->ch, &st);
    irq_enable();
    sendf("motor_status oid=%c flags=%c fault=%c position=%i peak_ma=%hu"
          " loop_ticks=%u extrapolated=%hu saturated=%hu"
          , args[0], st.flags, st.fault, st.position, st.peak_ma
          , st.loop_ticks, st.extrapolated, st.saturated);
}
DECL_COMMAND_FLAGS(command_motor_query, HF_IN_SHUTDOWN, "motor_query oid=%c");

void
command_motor_set_ripple(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    irq_disable();
    int ret = stepglue_set_ripple(m->ch, args[1], args[2], args[3], args[4]);
    irq_enable();
    check(ret);
}
DECL_COMMAND(command_motor_set_ripple,
             "motor_set_ripple oid=%c harmonic=%c dir=%c cos=%hi sin=%hi");

void
command_motor_set_ripple_knot(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    irq_disable();
    int ret = stepglue_set_ripple_knot(m->ch, args[1], args[2], args[3], args[4], args[5],
                                       args[6]);
    irq_enable();
    check(ret);
}
DECL_COMMAND(command_motor_set_ripple_knot,
             "motor_set_ripple_knot oid=%c harmonic=%c dir=%c knot=%c hz=%hu cos=%hi sin=%hi");

void
command_motor_query_offset(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    int16_t a, b;
    uint16_t learned;
    irq_disable();
    stepglue_get_sense_offset(m->ch, &a, &b, &learned);
    irq_enable();
    sendf("motor_offset oid=%c a_ma=%hi b_ma=%hi learned_ms=%hu", args[0], a, b, learned);
}
DECL_COMMAND_FLAGS(command_motor_query_offset, HF_IN_SHUTDOWN, "motor_query_offset oid=%c");

void
command_motor_set_offset(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    // The offset as given, then learning on (it goes on from there) or off
    irq_disable();
    int ret = stepglue_set_sense_offset(m->ch, (int16_t)args[1], (int16_t)args[2]);
    if (!ret)
        ret = stepglue_learn_sense_offset(m->ch, args[3] != 0);
    irq_enable();
    check(ret ? STEPGLUE_E_PARAM : STEPGLUE_OK);
}
DECL_COMMAND(command_motor_set_offset,
             "motor_set_offset oid=%c a_ma=%hi b_ma=%hi learn=%c");

#if STEPGLUE_STAGEC
/****************************************************************
 * Stage C (mode 3, hybrid; docs/creator5/stagec.md)
 ****************************************************************/

#define RAD_TO_MDEG 57295.78f

static int32_t
to_int(float v, float scale)
{
    float x = v * scale;
    if (x > 2147483520.0f)
        return 2147483647;
    if (x < -2147483520.0f)
        return -2147483647;
    return (int32_t)(x < 0 ? x - .5f : x + .5f);
}

// Tunables, as integers: up/down crossover in 0.01 rev/s, stall angle in
// electrical degrees, stall time in 0.1 ms, stall floor in 0.01 rev/s,
// stall_fault 0 or 1, the primed start in ms (0: off). The rest stay at
// stage C's defaults.
void
command_motor_stagec_config(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stagec_config cfg;
    stagec_default_config(&cfg);
    cfg.up_rps = args[1] * .01f;
    cfg.down_rps = args[2] * .01f;
    cfg.stall_deg = args[3];
    cfg.stall_ms = args[4] * .1f;
    cfg.stall_min_rps = args[5] * .01f;
    cfg.stall_fault = args[6] ? 1 : 0;
    cfg.primed_ms = args[7];
    if (cfg.down_rps <= 0 || cfg.up_rps <= cfg.down_rps || cfg.stall_deg <= 0
        || cfg.stall_deg > 180 || cfg.stall_ms <= 0)
        shutdown("Invalid motor parameter");
    irq_disable();
    stagec_set_config(m->ch, &cfg);
    irq_enable();
}
DECL_COMMAND(command_motor_stagec_config,
             "motor_stagec_config oid=%c up_crps=%hu down_crps=%hu"
             " stall_deg=%hu stall_dms=%hu stall_min_crps=%hu stall_fault=%c"
             " primed_ms=%hu");

// Measure R, L and the dead-time loss at rest (the motor energized, no
// steps); apply=1 uses the results, else they are only reported. ok=0:
// the channel isn't in mode 3 or not started up yet.
void
command_motor_stagec_identify(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    irq_disable();
    int ret = stagec_identify(m->ch, args[1]);
    irq_enable();
    sendf("motor_stagec_identify_result oid=%c ok=%c", args[0], ret == 0);
}
DECL_COMMAND(command_motor_stagec_identify,
             "motor_stagec_identify oid=%c apply=%c");

// The motor values stage C uses: R in micro-ohms, L in nH, ke in uV s/rad,
// the driver's dead-time loss in mV (after motor_set_mode 3)
void
command_motor_stagec_set_motor(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    if (!args[1] || !args[2] || !args[3] || args[4] > 3000)
        shutdown("Invalid motor parameter");
    irq_disable();
    stagec_set_motor(m->ch, args[1] * 1e-6f, args[2] * 1e-9f, args[3] * 1e-6f,
                     args[4] * 1e-3f);
    irq_enable();
}
DECL_COMMAND(command_motor_stagec_set_motor,
             "motor_stagec_set_motor oid=%c r_uohm=%u l_nh=%u ke_uvs=%u"
             " vdt_mv=%u");

// The last fallback since start-up (count 0: none): why (STAGEC_WHY_*),
// the commanded speed in milli-rad/s and acceleration in rad/s^2
// (electrical), the load angle in milli-degrees (electrical), the flux
// magnitude over its expected value in 1/1000
void
command_motor_stagec_query_fallback(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stagec_fallback fb;
    irq_disable();
    stagec_get_fallback(m->ch, &fb);
    irq_enable();
    sendf("motor_stagec_fallback oid=%c count=%hu why=%c vel_mrad=%i"
          " acc_rad=%i load_mdeg=%i flux_pm=%hu"
          , args[0], fb.count, fb.why, to_int(fb.vel, 1e3f), to_int(fb.acc, 1.f)
          , to_int(fb.load_angle, RAD_TO_MDEG)
          , (uint16_t)to_int(fb.flux_ratio, 1000.f));
}
DECL_COMMAND_FLAGS(command_motor_stagec_query_fallback, HF_IN_SHUTDOWN,
                   "motor_stagec_query_fallback oid=%c");

// The last missed handover since start-up (count 0: none): every reason
// that held it back (STAGEC_WHY_* / STAGEC_MISS_*), the control periods
// above the handover speed and those each reason held it back, the longest
// confident run (periods), the fastest commanded speed in milli-rad/s and
// the largest acceleration in rad/s^2 (electrical)
void
command_motor_stagec_query_missed(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stagec_missed mh;
    irq_disable();
    stagec_get_missed(m->ch, &mh);
    irq_enable();
    sendf("motor_stagec_missed oid=%c count=%hu why=%c periods=%hu conf_max=%hu"
          " slow=%hu flux=%hu track=%hu speed=%hu sense=%hu holdoff=%hu"
          " vel_mrad=%i acc_rad=%i"
          , args[0], mh.count, mh.why, mh.periods, mh.conf_max
          , mh.blocked[0], mh.blocked[1], mh.blocked[2], mh.blocked[3]
          , mh.blocked[5], mh.blocked[6]
          , to_int(mh.vel, 1e3f), to_int(mh.acc, 1.f));
}
DECL_COMMAND_FLAGS(command_motor_stagec_query_missed, HF_IN_SHUTDOWN,
                   "motor_stagec_query_missed oid=%c");

// The last dropped re-close since start-up (count 0: none): the blend to
// open loop ran out and a handover followed; the reasons as for a missed
// handover (periods above the handover speed in the blend), the periods
// fully open loop before the handover, the commanded speed (milli-rad/s)
// and acceleration (rad/s^2, electrical) when the blend ran out
void
command_motor_stagec_query_dropped(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stagec_dropped dr;
    irq_disable();
    stagec_get_dropped(m->ch, &dr);
    irq_enable();
    sendf("motor_stagec_dropped oid=%c count=%hu why=%c fast=%hu open=%hu"
          " conf_max=%hu slow=%hu flux=%hu track=%hu speed=%hu sense=%hu"
          " holdoff=%hu vel_mrad=%i acc_rad=%i"
          , args[0], dr.count, dr.why, dr.fast, dr.open, dr.conf_max
          , dr.blocked[0], dr.blocked[1], dr.blocked[2], dr.blocked[3]
          , dr.blocked[5], dr.blocked[6]
          , to_int(dr.vel, 1e3f), to_int(dr.acc, 1.f));
}
DECL_COMMAND_FLAGS(command_motor_stagec_query_dropped, HF_IN_SHUTDOWN,
                   "motor_stagec_query_dropped oid=%c");

// The capture (stagec.h): arm it on this channel (on: STAGEC_CAP_ON_* bits,
// the braking trigger from above brake_crps / 100 motor rev/s), and read one sample
// from index (0: oldest), 34 bytes as in struct stagec_cap_sample
// (little-endian); state STAGEC_CAP_*, trig the trigger's sample index
void
command_motor_stagec_capture_arm(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    irq_disable();
    stagec_capture_arm(m->ch, args[1], args[2] * 0.01f);
    irq_enable();
}
DECL_COMMAND(command_motor_stagec_capture_arm,
             "motor_stagec_capture_arm oid=%c on=%c brake_crps=%hu");

void
command_motor_stagec_query_capture(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    uint16_t index = args[1];
    struct stagec_cap_sample smp[1];
    uint8_t state = 0;
    uint16_t trig = 0;
    int ok = 0;
    irq_disable();
    ok = stagec_capture_get(m->ch, index, &state, &trig, &smp[0]) == 0;
    irq_enable();
    sendf("motor_stagec_capture oid=%c ok=%c state=%c trig=%hu index=%hu data=%*s"
          , args[0], ok, state, trig, index, (uint8_t)sizeof(smp), (uint8_t *)smp);
}
DECL_COMMAND_FLAGS(command_motor_stagec_query_capture, HF_IN_SHUTDOWN,
                   "motor_stagec_query_capture oid=%c index=%hu");

// The last handover from open loop since start-up (count 0: none): flags
// STAGEC_HO_*, the filtered speed the decision used (motor rev/s x 100),
// the raw commanded speed then and its peak over the last 32-64 periods,
// the filtered speed (milli-rad/s, el.), the acceleration (rad/s^2, el.),
// the periods the observer had been confident
void
command_motor_stagec_query_handover(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stagec_handover ho;
    irq_disable();
    stagec_get_handover(m->ch, &ho);
    irq_enable();
    sendf("motor_stagec_handover oid=%c count=%hu flags=%c crps=%hu"
          " raw_mrad=%i peak_mrad=%i vel_mrad=%i acc_rad=%i conf=%hu"
          , args[0], ho.count, ho.flags, (uint16_t)to_int(ho.rps, 100.f)
          , to_int(ho.vel_raw, 1e3f), to_int(ho.vel_peak, 1e3f)
          , to_int(ho.vel, 1e3f), to_int(ho.acc, 1.f), ho.conf);
}
DECL_COMMAND_FLAGS(command_motor_stagec_query_handover, HF_IN_SHUTDOWN,
                   "motor_stagec_query_handover oid=%c");

// Angles in milli-degrees (electrical), alpha in 1/1000, R in micro-ohms,
// L in nH, ke in uV s/rad, vdt in mV, velocity in milli-rad/s (el.).
// Handovers, fallbacks, stalls and max_load count since the last query.
void
command_motor_stagec_query(uint32_t *args)
{
    struct motor *m = motor_oid_lookup(args[0]);
    struct stagec_status st;
    irq_disable();
    stagec_get_status(m->ch, &st);
    irq_enable();
    sendf("motor_stagec_status oid=%c state=%c flags=%c load_mdeg=%i"
          " max_load_mdeg=%i alpha=%hu r_uohm=%u l_nh=%u ke_uvs=%u vdt_mv=%u"
          " ident_r_uohm=%i ident_l_nh=%i ident_vdt_mv=%i"
          " handovers=%hu fallbacks=%hu stalls=%hu vel_mrad=%i"
          " reclosures=%hu"
          , args[0], st.state, st.flags, to_int(st.load_angle, RAD_TO_MDEG)
          , to_int(st.max_load_angle, RAD_TO_MDEG), (uint16_t)to_int(st.alpha, 1000.f)
          , to_int(st.r, 1e6f), to_int(st.l, 1e9f), to_int(st.ke, 1e6f)
          , to_int(st.vdt, 1e3f), to_int(st.ident_r, 1e6f)
          , to_int(st.ident_l, 1e9f), to_int(st.ident_vdt, 1e3f)
          , st.handovers, st.fallbacks, st.stalls, to_int(st.est_vel, 1e3f)
          , st.reclosures);
}
DECL_COMMAND_FLAGS(command_motor_stagec_query, HF_IN_SHUTDOWN,
                   "motor_stagec_query oid=%c");
#endif // STEPGLUE_STAGEC
