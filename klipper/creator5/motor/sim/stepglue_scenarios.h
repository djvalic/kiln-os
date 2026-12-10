// SPDX-License-Identifier: GPL-3.0-or-later
//
// The moves the step glue simulation runs (docs/creator5/stepglue.md,
// "Simulation"), shared by stepgen.c (Klipper's own step generation) and
// stepglue_sim.cpp (which falls back to its own generator without a
// Klipper checkout). One axis, positions on the belt in mm; every move
// starts and ends at rest, as Klipper plans a reversal or an isolated
// move. Plain C.
#ifndef KILN_STEPGLUE_SCENARIOS_H
#define KILN_STEPGLUE_SCENARIOS_H

struct sg_move {
    double dist, v, a; // mm, mm/s, mm/s^2 (dist 0: only the dwell)
    double dwell;      // s at rest after it
};

struct sg_scenario {
    const char *name;
    const char *what;
    int shaper;        // 1: Klipper's ZV input shaper at 50 Hz (Klipper steps only)
    int n;
    struct sg_move moves[12];
};

#define SG_LEAD 0.1        // s at rest before the first move (enabled, holding)
#define SG_TAIL 0.05       // s after the last move
#define SG_ROTATION 40.0   // mm per motor turn (GT2 20-tooth pulley)
#define SG_MICROSTEPS 16
#define SG_STEP_DIST (SG_ROTATION / (200.0 * SG_MICROSTEPS))
#define SG_REF_HZ 20000    // reference samples per second (the control rate)
#define SG_SHAPER_HZ 50.0
#define SG_SHAPER_DAMPING 0.1

static const struct sg_scenario sg_scenarios[] = {
    {"fast", "50 mm at 500 mm/s, 20000 mm/s^2, out and back", 0, 2,
     {{50, 500, 20000, 0.05}, {-50, 500, 20000, 0.05}}},
    {"medium", "50 mm at 150 mm/s, 5000 mm/s^2, out and back", 0, 2,
     {{50, 150, 5000, 0.05}, {-50, 150, 5000, 0.05}}},
    {"slow", "2 mm at 5 mm/s, 1000 mm/s^2, out and back", 0, 2,
     {{2, 5, 1000, 0.05}, {-2, 5, 1000, 0.05}}},
    {"reversal", "1 mm zigzag at 100 mm/s, 5000 mm/s^2, then 4-step zigzag, no dwell", 0, 10,
     {{1, 100, 5000, 0}, {-1, 100, 5000, 0}, {1, 100, 5000, 0}, {-1, 100, 5000, 0},
      {0.05, 20, 2000, 0}, {-0.05, 20, 2000, 0}, {0.05, 20, 2000, 0}, {-0.05, 20, 2000, 0},
      {0.0125, 5, 1000, 0}, {-0.0125, 5, 1000, 0.05}}},
    {"hold", "10 mm at 100 mm/s, 1.2 s at rest (hold current), back", 0, 2,
     {{10, 100, 3000, 1.2}, {-10, 100, 3000, 0.05}}},
    {"shaped", "the fast move through Klipper's ZV input shaper at 50 Hz", 1, 2,
     {{50, 500, 20000, 0.05}, {-50, 500, 20000, 0.05}}},
};
#define SG_N_SCENARIOS ((int)(sizeof(sg_scenarios) / sizeof(sg_scenarios[0])))

#endif
