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

struct motor {
    struct timer init_timer;
    // init_queued: init_timer is on Klipper's timer list. Adding a timer
    // that is already on it corrupts the list (sched_add_timer assumes it
    // is not), so a start-up step waiting there is never added again.
    uint8_t ch, init_pending, init_queued;
};
void command_config_motor(uint32_t *args);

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
        stepglue_pin_step(ch);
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
    switch (stepglue_check(t->waketime)) {
    case STEPGLUE_FAULT_NONE:
        break;
    case STEPGLUE_FAULT_OVERCURRENT:
        shutdown("Motor overcurrent");
    case STEPGLUE_FAULT_SENSE:
        shutdown("Motor current sense fault");
    case STEPGLUE_FAULT_OVERRUN:
        shutdown("Motor control overrun");
    case STEPGLUE_FAULT_STEP_OVERFLOW:
        shutdown("Motor step queue overflow");
    case STEPGLUE_FAULT_STEP_RATE:
        shutdown("Motor steps too close (step_pulse_duration must be 100ns)");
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
    // Klipper's shutdown empties its timer list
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
    check(stepglue_set_current(m->ch, args[1], args[2], args[3]));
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

