// SPDX-License-Identifier: GPL-3.0-or-later
//
// Stage C of the Creator 5 main board's motor control
// (docs/creator5/stagec.md): open loop (stage B) at low speed, the
// observer-driven closed loop above a crossover speed, with a blended
// handover both ways; the step position stays the reference in both.
// Parameter identification at start and online, loss-of-tracking fallback
// and stall detection. Plain C; its SimpleFOC side is stagec_foc.cpp.
//
// Called by the step glue (stepglue.c, mode STEPGLUE_MODE_HYBRID, behind
// STEPGLUE_STAGEC) from the control interrupt and the command context, as
// the glue calls its own SimpleFOC side.
#ifndef KILN_STAGEC_H
#define KILN_STAGEC_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// The hybrid's state
enum stagec_state {
    STAGEC_OPEN = 0,   // stage B: the current vector at the commanded angle
    STAGEC_TO_CLOSED,  // blending into the closed loop
    STAGEC_CLOSED,     // the current vector on the observer's q axis
    STAGEC_TO_OPEN,    // blending back
    STAGEC_IDENTIFY,   // the start-up identification (at rest)
};

// Tunables, in units a host module can pass as integers (docs/creator5/stagec.md)
struct stagec_config {
    float up_rps, down_rps;    // crossover with hysteresis, motor rev/s
    float blend_ms;            // handover blend, each way
    float down_blend_ms;       // the blend to open loop below the crossover (0: blend_ms)
    float lost_blend_ms;       // the blend back after a loss of tracking
    float fast_lag_deg;        // where open loop can't make the run current at the commanded speed
                               // (a fallback could only end in a stall): no fallback on the load
                               // angle, and the stall threshold this instead of stall_deg (0: off)
    float lag_acc_deg;         // closed, the load angle the commanded acceleration explains: lost_deg
                               // and stall_deg raised by this much per 1000 motor rev/s^2 (0: off)
    float speed_acc_ms;        // the speed check's tolerance raised by the commanded acceleration
                               // times this (the belt's ringing under hard braking; 0: off)
    float vlim_q_min;          // the voltage limit is d first, but the q axis keeps this share of it
                               // (0..0.9; 0: d may take it all)
    float reclose_blend_ms;    // back to closed loop partway through the blend to open loop:
                               // the rest of the blend takes this (0: blend_ms)
    float pll_hz;              // the angle tracker's bandwidth
    float pos_kp;              // 1/s: velocity set point per position error
    float accel_ff;            // A s^2/rad: q current per commanded acceleration (J / Kt)
    float vel_kp, vel_ki;      // A s/rad, A/rad: the velocity PI
    float flux_tol;            // observer confidence: |flux| within this share of the nominal
    float pll_tol_deg;         // ... and the tracker within this of the observer (el. degrees)
    float lost_deg, lost_ms;   // loss of tracking: |load angle| above, for this long
    float stall_deg, stall_ms; // stall: |load angle| above, for this long
    float stall_min_rps;       // no stall detection below this commanded speed
    uint8_t stall_fault;       // 1: a stall is a glue fault (Klipper shutdown); 0: reported only
    uint8_t online;            // STAGEC_ONLINE_* bits
    float flux_gain;           // 1/s, the observer's flux correction (0: the clamp only)
    float ff_advance;          // periods the closed loop's feed-forward voltage is advanced
    float primed_ms;           // closed loop from a move's start for this long (the observer
                               // set to the commanded angle at rest), whatever the speed; 0: off
    uint8_t test_closed;       // tests only (the M7 cost count): closed loop whatever the speed
    float lag_fade_ms;         // the open loop's load angle at a handover, taken over as the
                               // closed loop's position offset and faded out over this (0: none)
    float fw_share;            // field weakening: the closed loop's steady-state voltage kept
                               // within this share of the highest winding voltage by a negative
                               // d current (fed forward from the motor's equations); 0: off
    float iq_vclamp;           // closed loop: the q set point kept to what this share of the
                               // highest winding voltage drives in steady state at the rotor's
                               // speed (the motor's equations); 0: off
};
#define STAGEC_ONLINE_R  0x01 // R and the dead-time loss at rest / low speed
#define STAGEC_ONLINE_KE 0x02 // the flux linkage at cruise
void stagec_default_config(struct stagec_config *cfg);

// Set-up, from stepglue_set_mode() (STEPGLUE_MODE_HYBRID)
struct stagec_setup {
    uint8_t pole_pairs;
    uint16_t microsteps;
    uint8_t pwm_delay;
    float r, l, ke, vdt; // configured motor values; vdt: the driver's dead-time loss (V)
    float vbus, period, current_bw;
    float lead_s;        // the glue's path lead
    float vlimit;        // V, the highest winding voltage the board makes (0: vbus)
};
int stagec_create(uint8_t ch, const struct stagec_setup *s);
void stagec_destroy(uint8_t ch);
uint32_t stagec_init_step(uint8_t ch);
int stagec_ready(uint8_t ch);
void stagec_enable(uint8_t ch, int on);
// Tunables: any time (the defaults until then)
void stagec_set_config(uint8_t ch, const struct stagec_config *cfg);
// Start the identification (R, dead-time loss, L) at the next energized
// periods with no steps; it aborts if steps come. 0 or -1 (not ready).
// APPLY: use the results from then on; else they are only reported (the
// status's ident_*), next to the values in use
int stagec_identify(uint8_t ch, int apply);
// Motor values to use from now on (the configured ones, a saved
// identification; the simulation's "known" case); the estimators go on
// from them
void stagec_set_motor(uint8_t ch, float r, float l, float ke, float vdt);

// One control period (from the glue's control interrupt)
struct stagec_in {
    float ia, ib;        // A, this period's sample
    int32_t base;        // the commanded position at sample + lead, base + off steps
    float off;
    float vel;           // steps/s, the commanded velocity
    float cur;           // A, run or hold current now (the glue's)
    float run, hold;     // A, the run and hold currents
    uint8_t stepping;    // steps came within the hold delay
    uint8_t sense_ok;    // the sense's offset known: closed loop and online R allowed
    float rip;           // el. rad, the ripple correction (motor_set_ripple) added to
                         // the open loop's current angle (its share in the blend)
};
#define STAGEC_EV_STALL     0x01 // a new stall (latched)
#define STAGEC_EV_SATURATED 0x02 // open loop's current cut by the bus voltage
#define STAGEC_EV_FAULT     0x04 // the stall is a fault (stall_fault): the glue shuts down
#define STAGEC_EV_FALLBACK  0x08 // a new fallback to open loop
int stagec_run(uint8_t ch, const struct stagec_in *in);
// The alpha/beta voltage applied during the period before the last run, V;
// returns 1 if that period was all open loop (no blend)
int stagec_voltage(uint8_t ch, float *ua, float *ub);

// Status
#define STAGEC_ST_CLOSED      0x01 // closed loop (blend complete)
#define STAGEC_ST_BLENDING    0x02
#define STAGEC_ST_CONFIDENT   0x04 // observer confident this period
#define STAGEC_ST_STALLED     0x08 // a stall was detected (latched until reset)
#define STAGEC_ST_IDENT_RUN   0x10
#define STAGEC_ST_IDENT_DONE  0x20
#define STAGEC_ST_IDENT_FAIL  0x40
struct stagec_status {
    uint8_t state, flags;
    float load_angle;    // el. rad, commanded minus estimated, this period
    float max_load_angle;// el. rad, largest |load angle| since the last query (observer confident)
    float alpha;         // blend, 0 open .. 1 closed
    float r, l, ke, vdt; // the estimates in use
    float ident_r, ident_l, ident_vdt; // the identification's results (0: none)
    uint16_t handovers, fallbacks, stalls; // since the last query
    uint16_t reclosures; // since the last query: back to closed loop partway
                         // through a blend to open loop (not in handovers)
    float est_angle;     // el. rad, the tracker's angle (simulation)
    float est_vel;       // el. rad/s
    float id_sp, iq_sp;  // A, in the frame
    float frame;         // el. rad
};
void stagec_get_status(uint8_t ch, struct stagec_status *st);
// For the glue's fault history, from the control interrupt (reads only):
// load angle (el. deg), the tracker's speed (el. rad/s), the blend (0 open
// .. 1 closed), the d and q current set points (A), the flux ratio.
void stagec_diag(uint8_t ch, float out[6]);

// Why the observer was not confident (or the loop was given up): bits
#define STAGEC_WHY_SLOW   0x01 // below the speed the observer needs
#define STAGEC_WHY_FLUX   0x02 // the flux magnitude away from ke / pole pairs
#define STAGEC_WHY_TRACK  0x04 // the tracker's error beyond its tolerance
#define STAGEC_WHY_SPEED  0x08 // the tracker's speed away from the commanded one
#define STAGEC_WHY_LOAD   0x10 // closed, the load angle beyond lost_deg
// The last fallback since start-up (count 0: none yet); kept until the next
struct stagec_fallback {
    uint16_t count;      // fallbacks since start-up (wraps)
    uint8_t why;         // STAGEC_WHY_* in the period the loop was given up
    float vel;           // el. rad/s, the commanded speed (filtered), signed
    float acc;           // el. rad/s^2, the commanded acceleration (filtered)
    float load_angle;    // el. rad
    float flux_ratio;    // the flux magnitude over ke / pole pairs
};
void stagec_get_fallback(uint8_t ch, struct stagec_fallback *fb);

// A missed handover: the commanded speed went above the handover speed
// (up_rps) in open loop and fell back below it with no handover. What
// held it back, besides the STAGEC_WHY_* bits (observer not confident):
#define STAGEC_MISS_SENSE   0x20 // the current sense's offset not known yet
#define STAGEC_MISS_HOLDOFF 0x40 // waiting after a loss of tracking
#define STAGEC_MISS_REASONS 7    // blocked[i] counts bit (1 << i)
// The last missed handover since start-up (count 0: none yet)
struct stagec_missed {
    uint16_t count;       // missed handovers since start-up (wraps)
    uint8_t why;          // every STAGEC_WHY_* / STAGEC_MISS_* bit that held it back
    uint16_t periods;     // control periods above the handover speed (saturates)
    uint16_t blocked[STAGEC_MISS_REASONS]; // periods each bit held it back
    uint16_t conf_max;    // the longest confident run, periods (40 needed)
    float vel;            // el. rad/s, the fastest commanded speed (filtered), signed
    float acc;            // el. rad/s^2, the largest commanded acceleration (filtered), signed
};
void stagec_get_missed(uint8_t ch, struct stagec_missed *mh);

// A dropped re-close: the blend to open loop ran out (TO_OPEN to OPEN) and
// a handover followed within STAGEC_DROP_OPEN_MS, the motor fully open loop
// in between (a reversal the re-close mid-blend didn't catch). What held
// the re-close back while the commanded speed was above the handover speed
// in the blend: the same bits as a missed handover.
#define STAGEC_DROP_OPEN_MS 50
struct stagec_dropped {
    uint16_t count;       // dropped re-closes since start-up (wraps)
    uint8_t why;          // every STAGEC_WHY_* / STAGEC_MISS_* bit that held it back
    uint16_t fast;        // periods in the blend above the handover speed
    uint16_t open;        // periods fully open loop before the handover
    uint16_t blocked[STAGEC_MISS_REASONS]; // periods each bit held it back (in fast)
    uint16_t conf_max;    // the longest confident run in the blend, periods
    float vel;            // el. rad/s, the commanded speed (filtered) when the blend ran out
    float acc;            // el. rad/s^2, the commanded acceleration (filtered) then
};
void stagec_get_dropped(uint8_t ch, struct stagec_dropped *dr);

// The last handover from open loop (OPEN to TO_CLOSED; re-closes mid-blend
// not counted): what the decision saw. The handover needs the filtered
// speed (rps) above up_rps; the raw commanded speed then and its peak over
// the last 32-64 periods show whether a short spike in the speed from the
// steps put it there.
#define STAGEC_HO_PRIMED   0x01 // the primed start (from rest)
#define STAGEC_HO_STEPPING 0x02 // steps arriving (the glue's stepping flag)
struct stagec_handover {
    uint16_t count;      // handovers since start-up (wraps)
    uint8_t flags;       // STAGEC_HO_*
    float rps;           // motor rev/s, the filtered speed the decision used
    float vel_raw;       // el. rad/s, the commanded speed (unfiltered), signed
    float vel_peak;      // el. rad/s, the largest |raw speed| over the last 32-64 periods
    float vel;           // el. rad/s, the commanded speed (filtered), signed
    float acc;           // el. rad/s^2, the commanded acceleration (filtered)
    uint16_t conf;       // periods the observer had been confident
};
void stagec_get_handover(uint8_t ch, struct stagec_handover *ho);

// A capture of one channel's control (a diagnostic): every STAGEC_CAP_DECIM
// periods one sample into a ring of STAGEC_CAP_N; the first trigger after
// arming (STAGEC_CAP_ON_*) starts the STAGEC_CAP_POST samples after which
// it freezes. Channel 0 is armed at start-up for a fault and for the end
// of an acceleration to above STAGEC_CAP_BRAKE_RPS.
#define STAGEC_CAP_N 512
#define STAGEC_CAP_DECIM 4
#define STAGEC_CAP_POST 128
#define STAGEC_CAP_RUNNING 0
#define STAGEC_CAP_TRIGGERED 1
#define STAGEC_CAP_FROZEN 2
#define STAGEC_CAP_ON_FAULT 0x01 // a fallback or a stall
#define STAGEC_CAP_ON_BRAKE 0x02 // braking (|acc| above STAGEC_CAP_BRAKE_ACC) from above brake_rps
#define STAGEC_CAP_ON_ACCEND 0x04 // the end of an acceleration (|acc| below STAGEC_CAP_BRAKE_ACC) to above brake_rps
#define STAGEC_CAP_BRAKE_RPS 19.0f // motor rev/s (766 mm/s on X/Y)
#define STAGEC_CAP_BRAKE_ACC 50000.0f // el. rad/s^2 (6,400 mm/s^2 on X/Y)
struct stagec_cap_sample {
    int16_t load;        // load angle, 0.01 el. deg
    int16_t terr;        // the tracker's error against the observer, 0.01 el. deg
    int16_t flux;        // flux magnitude over ke / pole pairs, x 1000
    int16_t we;          // commanded speed (filtered), el. rad/s
    int16_t wt;          // the tracker's speed (filtered), el. rad/s
    int16_t acc;         // commanded acceleration (filtered), 100 el. rad/s^2
    int16_t iq_sp, id_sp; // current set points in the frame, mA
    int16_t iq, id;      // measured currents in the frame, mA
    int16_t vd_ff, vq_ff; // the feed-forward voltages (as sent), mV
    int16_t vd, vq;      // the voltages applied (feed-forward + current PIs, circle-limited), mV
    int16_t ke;          // the back-EMF constant in use, 0.1 mV s/rad
    int16_t vel_int;     // the velocity loop's integrator, mA
    uint8_t state;       // STAGEC_* state | 0x10 confident | 0x20 fallback | 0x40 stall | 0x80 brake / acceleration-end trigger (this sample)
    uint8_t alpha;       // the closed loop's share, x 255
};
// arm: clear and run on this channel; on: STAGEC_CAP_ON_* bits, brake_rps
// the braking trigger's least speed (motor rev/s)
void stagec_capture_arm(uint8_t ch, uint8_t on, float brake_rps);
// the sample index (0: oldest) of the channel's capture; returns -1 if the
// channel isn't the one captured. *state STAGEC_CAP_*, *trig the trigger's index
int stagec_capture_get(uint8_t ch, uint16_t index, uint8_t *state, uint16_t *trig,
                       struct stagec_cap_sample *smp);

#ifdef __cplusplus
}
#endif

#endif // KILN_STAGEC_H
