// SPDX-License-Identifier: GPL-3.0-or-later
//
// Step streams from Klipper's own host code for the step glue simulation
// (docs/creator5/stepglue.md, "Simulation"). Linked with a Klipper
// checkout's klippy/chelper/ (trapq, itersolve, kin_cartesian, kin_shaper,
// stepcompress), at buildroot/package/klipper/klipper.mk's commit: the
// same trapezoids, step times, input shaping and step compression the
// Creator 5's host sends to its main board.
//
// usage: stepgen <output dir> [mcu clock Hz]
//   Writes <dir>/<scenario>.steps for each scenario of
//   stepglue_scenarios.h:
//     q <first_clock> <interval> <count> <add> <dir>   one queue_step each,
//         in order (the main board runs them as Klipper's src/stepper.c
//         does: first step at first_clock, then interval += add)
//     r <pos_mm>   the commanded position, one line per 1/SG_REF_HZ s from
//                  print time 0 (what Klipper's kinematics compute for the
//                  stepper, input shaper included)
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "itersolve.h"
#include "list.h"
#include "stepcompress.h"
#include "trapq.h"

#include "stepglue_scenarios.h"

struct stepper_kinematics *cartesian_stepper_alloc(double a_x, double a_y, double a_z);
struct stepper_kinematics *input_shaper_alloc(void);
int input_shaper_set_sk(struct stepper_kinematics *sk, struct stepper_kinematics *orig_sk);
int input_shaper_set_shaper_params(struct stepper_kinematics *sk, char axis, int n, double a[],
                                   double t[]);

#define MAX_ERROR_S 0.000025 // Klipper's default max_stepper_error

// One trapezoid per move, as Klipper's toolhead plans a move that starts
// and ends at rest (klippy/toolhead.py: accel, cruise, decel)
static double append_moves(struct trapq *tq, const struct sg_scenario *s)
{
    double t = SG_LEAD, pos = 0;
    for (int i = 0; i < s->n; i++) {
        const struct sg_move *m = &s->moves[i];
        double d = fabs(m->dist);
        if (d > 0) {
            double v = m->v, ta = v / m->a;
            if (m->a * ta * ta > d) {
                ta = sqrt(d / m->a);
                v = m->a * ta;
            }
            double tc = (d - m->a * ta * ta) / v;
            double r = m->dist < 0 ? -1 : 1;
            trapq_append(tq, t, ta, tc, ta, pos, 0, 0, r, 0, 0, 0, v, m->a);
            t += 2 * ta + tc;
            pos += m->dist;
        }
        t += m->dwell;
    }
    return t;
}

static struct move *find_move(struct trapq *tq, double t)
{
    struct move *m;
    list_for_each_entry(m, &tq->moves, node) {
        if (t < m->print_time + m->move_t)
            return m;
    }
    return list_last_entry(&tq->moves, struct move, node);
}

static int run(const char *dir, const struct sg_scenario *s, double freq)
{
    struct trapq *tq = trapq_alloc();
    struct stepper_kinematics *sk = cartesian_stepper_alloc(1., 0., 0.); // the X axis
    if (s->shaper) {
        // ZV (klippy/extras/shaper_defs.py, get_zv_shaper)
        double z = SG_SHAPER_DAMPING, df = sqrt(1. - z * z);
        double K = exp(-z * M_PI / df), t_d = 1. / (SG_SHAPER_HZ * df);
        double A[2] = {1., K}, T[2] = {0., .5 * t_d};
        struct stepper_kinematics *is = input_shaper_alloc();
        if (input_shaper_set_sk(is, sk) || input_shaper_set_shaper_params(is, 'x', 2, A, T)) {
            fprintf(stderr, "stepgen: input shaper set-up failed\n");
            return 1;
        }
        sk = is;
    }
    struct list_head msgs;
    list_init(&msgs);
    struct stepcompress *sc = stepcompress_alloc(&msgs);
    stepcompress_fill(sc, 0, (uint32_t)(MAX_ERROR_S * freq), 1, 2);
    stepcompress_set_time(sc, 0., freq);
    itersolve_set_trapq(sk, tq, SG_STEP_DIST);
    itersolve_set_position(sk, 0., 0., 0.);

    double end = append_moves(tq, s) + SG_TAIL;
    trapq_check_sentinels(tq);
    // In flushes of 5 ms, as Klipper's motion queue generates them
    for (double ft = 0.005; ; ft += 0.005) {
        if (ft > end)
            ft = end;
        if (itersolve_generate_steps(sk, sc, ft)) {
            fprintf(stderr, "stepgen: %s: step generation failed at %.3f s\n", s->name, ft);
            return 1;
        }
        if (ft >= end)
            break;
    }
    if (stepcompress_flush(sc, UINT64_MAX)) {
        fprintf(stderr, "stepgen: %s: step compression failed\n", s->name);
        return 1;
    }

    char path[512];
    snprintf(path, sizeof(path), "%s/%s.steps", dir, s->name);
    FILE *f = fopen(path, "w");
    if (!f) {
        perror(path);
        return 1;
    }
    fprintf(f, "# stepgen %s: %s; clock %.0f Hz, step %.6f mm, max_error %.0f us%s\n", s->name,
            s->what, freq, SG_STEP_DIST, MAX_ERROR_S * 1e6, s->shaper ? ", ZV 50 Hz" : "");
    // the history is newest first
    int max = 1 << 20;
    struct pull_history_steps *h = malloc(max * sizeof(*h));
    int n = stepcompress_extract_old(sc, h, max, 0, UINT64_MAX);
    long steps = 0;
    for (int i = n - 1; i >= 0; i--) {
        if (!h[i].step_count)
            continue;
        // the history keeps 64-bit intervals; queue_step sends the low 32 bits
        fprintf(f, "q %llu %d %d %d %d\n", (unsigned long long)h[i].first_clock,
                (int)(uint32_t)h[i].interval,
                abs(h[i].step_count), h[i].add, h[i].step_count < 0 ? -1 : 1);
        steps += abs(h[i].step_count);
    }
    int nref = (int)(end * SG_REF_HZ);
    for (int k = 0; k < nref; k++) {
        double t = (double)k / SG_REF_HZ;
        struct move *m = find_move(tq, t);
        fprintf(f, "r %.9f\n", sk->calc_position_cb(sk, m, t - m->print_time));
    }
    fclose(f);
    printf("  %-9s %6ld steps in %4d queue_step commands\n", s->name, steps, n);
    free(h);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: stepgen <output dir> [mcu clock Hz]\n");
        return 2;
    }
    double freq = argc > 2 ? atof(argv[2]) : 600e6;
    printf("Klipper step generation (itersolve + stepcompress), %.0f MHz clock:\n", freq / 1e6);
    for (int i = 0; i < SG_N_SCENARIOS; i++)
        if (run(argv[1], &sg_scenarios[i], freq))
            return 1;
    return 0;
}
