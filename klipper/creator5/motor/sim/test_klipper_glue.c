// The step glue's Klipper side (stepglue_klipper.c) against a stand-in
// scheduler that refuses what Klipper's would silently get wrong: adding a
// timer that is already on its list (sched_add_timer assumes it isn't; the
// sorted list loses nodes or loops). The motor start-up's timer under a
// second motor_set_mode while a step waits, the start-up run to its end,
// and a shutdown with the timer queued.
//
// Built and run by tools/test_creator5_stepglue.sh with Klipper's headers.
//
// Copyright (C) 2026  Hunter Laux
//
// This file may be distributed under the terms of the GNU GPLv3 license.

#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../stepglue/stepglue_klipper.c"

static int failures;
#define CHECK(cond, ...) do {                                   \
        if (!(cond)) {                                          \
            printf("FAIL %s:%d: ", __FILE__, __LINE__);         \
            printf(__VA_ARGS__);                                \
            printf("\n");                                       \
            failures++;                                         \
        }                                                       \
    } while (0)

/****************************************************************
 * Klipper stand-ins
 ****************************************************************/

#define MAX_TIMERS 8
static struct timer *queued[MAX_TIMERS];
static int nqueued, double_adds;
static uint32_t now_ticks;
static jmp_buf shutdown_jmp;
static const char *shutdown_msg;

static int
find_timer(struct timer *t)
{
    for (int i = 0; i < nqueued; i++)
        if (queued[i] == t)
            return i;
    return -1;
}

void
sched_add_timer(struct timer *t)
{
    if (find_timer(t) >= 0) {
        double_adds++;
        return;
    }
    queued[nqueued++] = t;
}

void
sched_del_timer(struct timer *t)
{
    int i = find_timer(t);
    if (i >= 0)
        queued[i] = queued[--nqueued];
}

// Run every queued timer due by now, as Klipper's dispatch does
static void
run_timers(void)
{
    for (int i = 0; i < nqueued;) {
        struct timer *t = queued[i];
        if ((int32_t)(t->waketime - now_ticks) > 0) {
            i++;
            continue;
        }
        queued[i] = queued[--nqueued];
        if (t->func(t) == SF_RESCHEDULE)
            queued[nqueued++] = t;
        i = 0;
    }
}

void sched_wake_task(struct task_wake *w) { w->wake = 1; }
uint8_t
sched_check_wake(struct task_wake *w)
{
    uint8_t v = w->wake;
    w->wake = 0;
    return v;
}
void __noreturn
sched_shutdown(uint_fast8_t reason)
{
    (void)reason;
    shutdown_msg = "shutdown";
    longjmp(shutdown_jmp, 1);
}
uint32_t timer_read_time(void) { return now_ticks; }
uint32_t timer_from_us(uint32_t us) { return us * 600; }
void irq_disable(void) {}
void irq_enable(void) {}
irqstatus_t irq_save(void) { return 0; }
void irq_restore(irqstatus_t flag) { (void)flag; }
void command_sendf(const struct command_encoder *ce, ...) { (void)ce; }
// Klipper's build makes these from the compile-time requests
const struct command_encoder *ctr_lookup_encoder(const char *s)
{ (void)s; return NULL; }
uint8_t ctr_lookup_static_string(const char *s) { (void)s; return 0; }

static struct {
    void *type;
    void *data;
} oids[8];

void *
oid_alloc(uint8_t oid, void *type, uint16_t size)
{
    oids[oid].type = type;
    oids[oid].data = calloc(1, size);
    return oids[oid].data;
}

void *
oid_lookup(uint8_t oid, void *type)
{
    return oids[oid].type == type ? oids[oid].data : NULL;
}

void *
oid_next(uint8_t *i, void *type)
{
    for (uint8_t o = *i + 1; o < 8; o++) {
        if (oids[o].type == type) {
            *i = o;
            return oids[o].data;
        }
    }
    return NULL;
}

/****************************************************************
 * Step glue stand-ins: a start-up of STEPS steps, 20 ms apart
 ****************************************************************/

#define STEPS 3
static int init_steps_done;

int stepglue_configure(uint8_t ch, const struct stepglue_config *c)
{ (void)ch; (void)c; return STEPGLUE_OK; }
int stepglue_set_current(uint8_t ch, uint16_t r, uint16_t h, uint16_t d)
{ (void)ch; (void)r; (void)h; (void)d; return STEPGLUE_OK; }
int stepglue_set_mode(uint8_t ch, uint8_t mode)
{ (void)ch; (void)mode; return STEPGLUE_OK; }
int stepglue_set_ripple(uint8_t ch, uint8_t k, uint8_t d, int16_t c, int16_t s)
{ (void)ch; (void)k; (void)d; (void)c; (void)s; return STEPGLUE_OK; }
int stepglue_set_ripple_knot(uint8_t ch, uint8_t k, uint8_t d, uint8_t i, uint16_t hz, int16_t c,
                             int16_t s)
{ (void)ch; (void)k; (void)d; (void)i; (void)hz; (void)c; (void)s; return STEPGLUE_OK; }
int stepglue_set_sense_offset(uint8_t ch, int16_t a, int16_t b)
{ (void)ch; (void)a; (void)b; return 0; }
int stepglue_learn_sense_offset(uint8_t ch, uint8_t on)
{ (void)ch; (void)on; return 0; }
int stepglue_get_sense_offset(uint8_t ch, int16_t *a, int16_t *b, uint16_t *l)
{ (void)ch; *a = *b = 0; *l = 0; return 0; }
uint32_t
stepglue_init_step(uint8_t ch)
{
    (void)ch;
    if (init_steps_done >= STEPS)
        return 0;
    init_steps_done++;
    return 20000;
}
void stepglue_pin_step(uint8_t ch, uint32_t clock) { (void)ch; (void)clock; }
uint32_t stepper_event_time;
void stepglue_pin_dir(uint8_t ch, uint8_t v) { (void)ch; (void)v; }
void stepglue_pin_enable(uint8_t ch, uint8_t v) { (void)ch; (void)v; }
uint8_t stepglue_check(uint32_t now) { (void)now; return STEPGLUE_FAULT_NONE; }
uint8_t stepglue_fault(void) { return 0; }
void stepglue_stop_all(void) {}
void stepglue_reset(void) {}
void stepglue_get_status(uint8_t ch, struct stepglue_status *st)
{ (void)ch; memset(st, 0, sizeof(*st)); }

/****************************************************************
 * Tests
 ****************************************************************/

static void
advance_ms(uint32_t ms)
{
    now_ticks += timer_from_us(ms * 1000);
    run_timers();
    stepglue_init_task();
}

static void
reset_world(void)
{
    nqueued = double_adds = init_steps_done = 0;
    now_ticks = 1000;
    memset(oids, 0, sizeof(oids));
    memset(&supervisor, 0, sizeof(supervisor));
    init_wake.wake = 0;
}

static void
configure(void)
{
    uint32_t cfg[] = {0, 0, 16, 50, 1700, 2600, 172900, 0};
    command_config_motor(cfg);
    uint32_t mode[] = {0, STEPGLUE_MODE_OPEN_LOOP};
    command_motor_set_mode(mode);
}

static void
test_second_set_mode_while_a_step_waits(void)
{
    reset_world();
    configure();
    stepglue_init_task();             // step 1, its timer queued
    struct motor *m = motor_oid_lookup(0);
    CHECK(find_timer(&m->init_timer) >= 0, "start-up timer not queued");
    uint32_t mode[] = {0, STEPGLUE_MODE_OPEN_LOOP};
    command_motor_set_mode(mode);     // again, while step 1 waits
    stepglue_init_task();
    CHECK(double_adds == 0, "start-up timer added twice (%d)", double_adds);
    CHECK(init_steps_done == 1, "a step ran early: %d", init_steps_done);
    for (int i = 0; i < 2 * STEPS; i++)
        advance_ms(25);
    CHECK(init_steps_done == STEPS, "start-up stopped at step %d",
          init_steps_done);
    CHECK(find_timer(&m->init_timer) < 0, "start-up timer left queued");
    CHECK(double_adds == 0, "start-up timer added twice (%d)", double_adds);
}

static void
test_shutdown_with_the_timer_queued(void)
{
    reset_world();
    configure();
    stepglue_init_task();
    struct motor *m = motor_oid_lookup(0);
    stepglue_shutdown();
    nqueued = 0;                      // Klipper's shutdown empties the list
    CHECK(!m->init_queued, "init_queued survives a shutdown");
    uint32_t mode[] = {0, STEPGLUE_MODE_OPEN_LOOP};
    command_motor_set_mode(mode);
    stepglue_init_task();
    CHECK(find_timer(&m->init_timer) >= 0,
          "start-up not resumed after the shutdown");
}

int
main(void)
{
    if (setjmp(shutdown_jmp)) {
        printf("FAIL: unexpected %s\n", shutdown_msg);
        return 1;
    }
    test_second_set_mode_while_a_step_waits();
    test_shutdown_with_the_timer_queued();
    printf("%s: Klipper side's start-up timer\n", failures ? "FAIL" : "ok");
    return failures != 0;
}
