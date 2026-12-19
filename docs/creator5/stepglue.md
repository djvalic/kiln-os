<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# The step glue: Klipper's steps to SimpleFOC (stage B)

The part of the Creator 5 main board firmware that turns Klipper's step stream into motor
targets: stage B of [mainboard-firmware.md](mainboard-firmware.md) (open-loop current-controlled
stepping), layer 5 ("Klipper glue") of its section 4.3, on SimpleFOC
([simplefoc.md](simplefoc.md)) for layers 2 and 3.

**State: host simulation, Cortex-M7 build, and wired into the main board firmware as a build
option (section 11); nothing has run on a GD32H7.** The glue talks to the GD32H7 chip layer and
the power stage driver (layer 1, MCU patch `creator5/0012`) through the narrow interface in
section 7. The default main board build stays stage A, without motor control.

Run it: `tools/test_creator5_stepglue.sh [csv dir]` (also run by
`tools/test_creator5_simplefoc.sh`). It builds the glue on the host and runs its simulation on
step streams from Klipper's own host code, builds it for the M7, and compiles the Klipper side
against Klipper's headers.

## 1. Files

All ours, GPLv3, in `klipper/creator5/motor/`. SimpleFOC stays a pinned dependency
([simplefoc.md](simplefoc.md), sections 1 and 6); none of its code is in these files.

| Path | What |
|---|---|
| `stepglue/stepglue.h`, `stepglue.c` | The glue (C): step input, path reconstruction, current, enable, supervisor |
| `stepglue/stepglue_hw.h` | The hardware interface the board layer implements (section 7) |
| `stepglue/stepglue_foc.h`, `stepglue_foc.cpp` | SimpleFOC behind a C interface: one `StepperMotor` per channel, and the backend of the shim (`shim/simplefoc_platform.h`) on the hardware interface |
| `stepglue/stepglue_cxxrt.cpp` | `__cxa_pure_virtual` and `operator delete` for a firmware without libstdc++ |
| `stepglue/stepglue_klipper.c`, `.h` | Klipper's side: commands, virtual pins, the stepped start-up, supervisor timer, shutdown (built only inside Klipper's firmware) |
| `sim/stepglue_sim.cpp`, `sim/stepglue_scenarios.h` | The simulation (section 8) |
| `sim/stepgen.c` | Step streams from Klipper's `klippy/chelper` (linked from a Klipper checkout, not copied) |
| `m7/stepglue_m7.c` | A stand-in board for the M7 size and cost build |
| `firmware.mk` | Builds the C++ side and SimpleFOC for Klipper's firmware build (section 11) |
| `tools/test_creator5_stepglue.sh` | Builds and checks all of it |

The board's side (`creator5_motor.c`) is in MCU patch `klipper/mcu-patches/creator5/0012`, the
host module in `klipper/creator5/extras/creator5_motor.py` (section 11).

## 2. Steps in

Klipper's X, Y and Z stay ordinary Klipper steppers. Each motor channel has three virtual
output pins, `motor<N>_step`, `motor<N>_dir`, `motor<N>_enable` (N = 0, 1, 2; which motor is
which: [mainboard-firmware.md](mainboard-firmware.md), 2.2). Klipper's `stepper.c` toggles the
step pin at each step's scheduled time and, with MCU patch 0023, records that time
(`stepper_event_time`) first; the chip layer routes the toggle to `stepglue_pin_step()`, which
queues the step with its scheduled time (128 steps per channel).

- **Scheduled time, not arrival time.** The control interrupt runs above Klipper's step timer
  and takes about 22 µs of each 50 µs period (the current sense's DMA included). A step that
  falls due as it starts runs about 21 µs late, and the next one, due 21-25 µs after it at
  500-600 mm/s, runs right behind it. Stamped on arrival (until patch 0023), the pair looked like a
  step/unstep pair ("Motor steps too close", about 7,000 times per motor in one 600 mm/s run at
  5,000 mm/s² on the printer, 2026-12-12) and 37 % of the steps went into the path more than 2 µs
  late. Stamped with the scheduled time, a late step costs nothing. The path also allows a step
  up to 10 µs to arrive (`STEP_LATE_US`) before it takes a missing step for a stop: without that
  allowance, a step due just before a sample but run after it dropped the path's lead for that
  period, and the simulation's hybrid failed from 800 mm/s at 1.8 A (section 8).

- **One toggle, one step.** Klipper's host steps on both edges when the MCU declares
  `STEPPER_STEP_BOTH_EDGE` (mainline does), a driver module asks for it and
  `step_pulse_duration` is at most 500 ns (`klippy/stepper.py`, `_build_config`). The host module
  asks for it with 100 ns, as Klipper's TMC drivers do, and refuses a stepper that doesn't get
  it (section 11). Otherwise every step comes as a step/unstep pair a pulse duration apart and the
  motor would move twice as far: the glue refuses two steps closer than 4 µs
  ("Motor steps too close"; no real move comes near that: 600 mm/s on a CoreXY diagonal is a step
  every 17 µs).
- **What a step means.** Klipper's `itersolve.c` places a step where the commanded position
  crosses the middle between two step positions (`target = commanded_pos ± half_step`). So the
  step to position p in direction d marks the moment the path crossed p − d/2.
- **How exact the times are.** `stepcompress.c` packs the steps into `queue_step`
  (interval, count, add) and lets each one come early by up to the smaller of
  `max_stepper_error` (25 µs) and half the previous interval, never late. On the 500 mm/s move
  the steps come 1-15 µs early (5th to 95th percentile), up to 25 µs: up to one 12.5 µm step
  ahead of the path. That is Klipper's, the same for every step driver.
- **Later, optionally:** a hook in `stepper.c` that hands over the next step's time (the plan's
  4.4). The simulation shows it isn't needed (section 8).

## 3. The path

Every control period (20 kHz, from the ADC interrupt) the glue rebuilds the commanded position
at the time `t = sample + lead` from the queued crossings:

- **Next crossing known** (t is behind the newest step): a straight line from the last crossing
  to the next. If the gap is long against the neighboring intervals (a stop, a start, a
  reversal), the line goes through the rest point p instead: half a step out at the incoming
  step's pace, rest, half a step in at the outgoing step's pace. A reversal (the crossing back
  over the same point) peaks half a step out. Gaps over 50 ms are stops.
- **Next crossing not known** (t is past the newest step): on at the speed measured over the
  crossings of the last 250 µs (at least one interval; one interval alone is too noisy with
  stepcompress's early steps), but not past the next crossing before now: no step has come, so
  the path hasn't reached it. A step overdue by half an interval is a stop: the target settles
  on the rest point p, which is within half a step of where Klipper stopped.
- **At rest.** The last crossing's age is held at 1 s once it gets there (long after the path
  settled). Left to grow, the 32-bit clock differences from it wrap every 7.16 s (2³² ticks at
  600 MHz) and the path replayed the stop: a jump of up to three steps, a click every 7 s from
  each holding motor (heard and seen on the accelerometer, 2026-12-11).
- **Lead.** One signed parameter, `lead_us` (−2000 to +500). Ahead (> 0) the glue extrapolates
  and makes up for its own delays; behind (< 0) it interpolates between known steps and the motor
  runs that much late (bad for the extruder's sync and the corners on the toolhead's own MCU).
  Defaults: **+75 µs in open loop** (the duty computed now is applied during the next period:
  its middle is 1.5 periods away), **0 in the angle loop** (the loop's own tracking takes care of
  it). The simulation's scan is in section 8.
- **Velocity** for the feed-forward: the slope of the rebuilt path over the last 5 periods
  (250 µs).
- **Positions** stay integers (steps) plus a fraction under two steps, so float precision is
  never the limit; the open-loop angle is wrapped to one turn before it goes to SimpleFOC.

## 4. Current, enable, voltage limit

- **Open loop (mode 1, stage B).** SimpleFOC's `angle_openloop` with `foc_current`: the current
  vector at the commanded angle, current regulated by SimpleFOC's PI (tuned to 1 kHz). SimpleFOC
  puts the current a quarter electrical turn ahead of its angle; the glue aims one full step back
  so the unloaded rotor sits where Klipper commanded. SimpleFOC's own cross-coupling terms are off
  (they use a speed open loop doesn't know); the glue feeds the voltages forward itself: with the
  current on the rotor's d axis, back-EMF and the inductive drop both land on the commanded −d
  axis, (ke + p·L·i)·ω, and R·i on q.
- **Voltage limit.** Those two drops add on one axis, so open loop runs out of bus voltage early:
  at 1.2 A the stock motor reaches 24 V at about 460 mm/s, at 1.8 A (stock's run current) about
  370 mm/s. Past that point the current loop loses control and the phase current overshoots: 2.5 A
  peaks at 500 mm/s with 1.2 A set, before the fix. The glue now asks for no more current than
  85 % of the bus can hold at the commanded speed (never less than the hold current), gives the
  feed-forward at most 90 % of the bus and the current PIs only what it leaves (their output and
  integrator clamp there: no windup). The 500 mm/s move then peaks at 1.6 A. Periods where the
  current is cut this way are counted (`saturated` in the status) for the host to warn about.
  Until stage C the config caps the speed below this point: `max_velocity` at most 90 % of the
  top speed at the run current, over √2 for CoreXY (214.6 mm/s at 1.8 A on the 21.6 V the
  Creator 5's drive makes, section 11), checked by
  `creator5_motor` at config time ([klipper.md](klipper.md#speed-cap-until-closed-loop)). At
  speed the motor has less torque in open loop than stock's field-oriented control: stock speeds
  (600 mm/s) on 24 V need stage C (FOC puts the back-EMF on q, about 20 V at 500 mm/s, 1.2 A).
- **Angle loop (mode 2, simulation only).** SimpleFOC's angle cascade on a rotor angle sensor,
  with the path's velocity as `feed_forward_velocity` and the back-EMF fed forward on q. Only the
  simulation has a sensor (the model's angle); it shows what stage C gains.
- **Run and hold.** Run current while steps come; after `hold_delay_ms` without a step, down to
  hold over 50 ms; back to run at once on the next step. The delay counts control periods since
  the step count last changed, not clock time (which wraps every 7.16 s and brought run current
  back for the delay once a wrap).
- **Enable.** A channel is energized only with its enable pin set, its mode not off, and
  SimpleFOC's start-up done. It energizes at the current commanded position; like any stepper
  driver, the rotor snaps to the nearest equilibrium of that field (within two full steps).
- **Start-up.** SimpleFOC's `initStep()`/`initFOCStep()` (Arduino-FOC 0004), run one step at a
  time from a Klipper task, 1 s in all (SimpleFOC's settling waits), never blocking. Nothing in the
  glue calls a blocking SimpleFOC function; the tests count calls of the shim's delay and fail on
  any. The current sense offsets are the board layer's (it measures them with the stage off).
- **Sense offset learning.** While the bridge switches, the sense reads higher than the offset
  measured with the stage off: +72 mA (A) and +81 mA (B) on the X motor (2026-12-10, a run at
  100 mm/s with the current loop off). The loop cancels that reading with a real DC current of
  about −80 mA, which makes a torque ripple at the electrical frequency: the toolhead's
  accelerometer showed 5,000–11,000 mm/s² at that frequency against 220–450 under stock's firmware.
  Over a whole electrical turn at speed, the phase voltage of a symmetric drive averages to zero,
  so its mean is R times that DC current. The glue sums each phase's voltage over every turn run
  above 10 Hz electrical in one direction, and moves the offset against the turn's mean voltage
  over R: by the mean of all turns so far until 2 s of them, then with a 2 s time constant (the
  first turns take most of the offset out). Only turns at a steady speed count: one that reverses,
  or ends more than 5 % faster or slower than it began, is dropped (accelerating, the back-EMF
  and the inductive drop don't cancel over the turn; counted, the first turns of a move taught a
  wrong offset and stage B's hold test doubled its error). The learned offset (within ±0.2 A) is
  subtracted from the samples while the channel is energized, in open loop and in stage C's
  hybrid; stage C learns only while fully in open loop, and closes the loop only once 2 s of
  turns are in ([stagec.md](stagec.md), section 2). It starts from 0 at every configuration;
  `stepglue_set_sense_offset()` sets a known offset instead (and counts as learned). On the printer, after it
  the toolhead's vibration over 60–200 mm/s in open loop was 1,850–2,670 mm/s² rms, against
  1,770–2,310 under stock's firmware and 5,350–12,440 before.

## 5. Faults

The supervisor runs every period in the control interrupt, separate from the control math, and
every millisecond from a Klipper timer. The first fault is latched; every channel goes to the
safe state at once (`stepglue_hw_pwm_off()`, section 7) and stays there; the timer turns it into a
Klipper shutdown with the message below.

| Fault | Detected | Shutdown message |
|---|---|---|
| Phase current above the trip level for 3 periods (150 µs). Trip: twice the run current, at least run + 0.5 A, never above the board's absolute level (2.5 A X/Y, 2.0 A Z in the stand-in board) | Control interrupt | Motor overcurrent |
| Current sample not valid (the board layer says: ADC at a rail, conversion missing) | Control interrupt | Motor current sense fault |
| Control period late or early by half a period, the interrupt taking longer than a period, no interrupt for two periods, or never started while a motor waits to be energized | Control interrupt; 1 ms timer | Motor control overrun |
| Step queue full (the control loop isn't draining it) | Step pin | Motor step queue overflow |
| Two steps closer than 4 µs (section 2) | Step pin | Motor steps too close (step_pulse_duration must be 100ns) |
| SimpleFOC's start-up failed, or a C++ runtime error | Start-up task; runtime hook | Motor start-up failed / Motor control fault |

Klipper's own shutdown (M112 and any other) calls `stepglue_stop_all()` through
`DECL_SHUTDOWN`. After a shutdown, the next `config_motor` starts the glue from scratch.

## 6. Commands

Our own design. Integer units, ranges checked in the firmware; an out-of-range value is a
Klipper shutdown at config time, never clamped silently.

| Command | What |
|---|---|
| `config_motor oid=%c channel=%c microsteps=%hu pole_pairs=%c r_mohm=%u l_uh=%u ke_uvs=%u lead_us=%hi` | Binds power stage `channel` (0-2) to `oid`. Microsteps per full step (a power of two, 1-256), pole pairs (1-100), winding resistance (0.1-20 Ω), inductance (0.1-50 mH), back-EMF constant in µV·s/rad (= the torque constant, 0.001-2), lead (−2000 to +500 µs). A channel the board doesn't have, or configured twice, is refused |
| `motor_set_current oid=%c run_ma=%hu hold_ma=%hu hold_delay_ms=%hu` | Run current (100 mA up to the board's limit for the channel: 2.0 A X/Y, 1.5 A Z; the host's `creator5_motor` caps Z at 1.2 A, since Z's trip is at most 2.0 A and 1.4 A open loop at 2 mm/s tripped it on 2026-12-12), hold (at most run), delay to hold (up to 60 s). Allowed at any time |
| `motor_set_mode oid=%c mode=%c` | 0 off, 1 open loop (stage B), 2 angle loop (needs a sensor; refused on the printer until stage C). The first non-off mode builds SimpleFOC's objects and starts their start-up; changing between 1 and 2 later is refused |
| `motor_query oid=%c` → `motor_status oid=%c flags=%c fault=%c position=%i peak_ma=%hu loop_ticks=%u extrapolated=%hu saturated=%hu` | Status. Flags: 1 configured, 2 ready, 4 energized, 8 at hold, 128 fault. Position: steps counted from the step pin. Peak phase current, the longest control interrupt (all channels, in clock ticks), periods extrapolated, periods current-limited by the bus voltage, each since the last query. Works in shutdown |

The firmware declares `STEPGLUE=1` (Klipper constant) for the host module to check, and the nine
pins as Klipper pin names. The order at config time: `config_motor`, `motor_set_current`,
`motor_set_mode`; the Klipper stepper on `motor<N>_step`/`_dir` and `stepper_enable` on
`motor<N>_enable` as usual. Klipper's `buildcommands.py` accepts the set (the test runs it).

The plan's `motor_set_params` is folded into `config_motor`; its stall, damping and capture
commands are stages C and D. The host module, `creator5_motor.py`, sends them and checks the
limits first for a clear message (section 11).

The dir pin is set up with Klipper's stepper (`config_stepper`), before `config_motor`, and from
then on only toggled: `config_motor` takes the pin's level as it is, so a first move in the
negative direction counts the right way.

## 7. Hardware interface

What the board layer (the GD32H7 chip layer and power stage driver) provides, in
`stepglue_hw.h` and `stepglue_klipper.h`:

| Item | Context | What |
|---|---|---|
| `const struct stepglue_board stepglue_board` | Data | Channels (3), the clock's frequency (Klipper's `CONFIG_CLOCK_FREQ`), the control rate (20 kHz), the PWM delay in periods (1: duties preloaded), the bus voltage, per channel the highest run current and the absolute trip level, and the highest winding voltage the board's drive makes (`vlimit_mv`, 0: the bus voltage; SimpleFOC's voltage limits and the feed-forward use it, stage C's too, the duties stay scaled to the bus) |
| `stepglue_hw_clock()` | Any | Klipper's clock (`timer_read_time()`) |
| `stepglue_hw_pwm_setup(ch)` | Start-up | Set a channel's four PWM outputs up, outputs safe; −1 for a channel the board doesn't have |
| `stepglue_hw_pwm_write(ch, duty[4])` | Control interrupt | Duties 0-1 in the order 1A 1B 2A 2B as SimpleFOC's `StepperDriver4PWM` gives them (phase A's voltage = (1B − 1A) × bus, one of the two 0), taken at the next period; ignored while off. How the board's bridges make that voltage is the board's (Creator 5: section 11) |
| `stepglue_hw_pwm_on(ch)` | Control interrupt | Hand the pins to the timer at no voltage across the windings |
| `stepglue_hw_pwm_off(ch)` | Any, also fault handlers | The safe state for the channel (the plan's `stage_off()`, 6.1): registers only, idempotent |
| `stepglue_hw_sense(ch, &ia, &ib)` | Control interrupt | This period's phase currents in A, offsets removed; nonzero if not valid |
| `stepglue_control(sample_clock)` | Called by the board | Once per PWM period from the ADC end-of-conversion interrupt, after all channels are sampled, with the clock at the sampling instant |
| `STEPGLUE_VPIN_BASE` | Build | The first of nine pin numbers past the real GPIOs |
| `stepglue_vpin_write(pin, val)`, `stepglue_vpin_toggle(pin)` | Called by the chip layer | `gpio_out_setup()`/`gpio_out_write()` and `gpio_out_toggle()`/`_noirq()` on a virtual pin |

**Priorities.** The control interrupt above Klipper's timer interrupt (the step pins); the step
queue is single-producer, single-consumer and needs no locks. A step the control interrupt held
off carries its scheduled time (section 2), so it costs nothing (section 8, steps 10 µs late).

**Build (simplefoc.md, section 4).** `stepglue.c` and `stepglue_klipper.c` are C and go into
Klipper's build like its own files. `stepglue_foc.cpp` and `stepglue_cxxrt.cpp` go with
SimpleFOC into the C++ archive (`-fno-exceptions -fno-rtti -fno-threadsafe-statics
-fno-use-cxa-atexit`), linked with `-lm`. No static constructors (the M7 build's link script
refuses `.init_array`): SimpleFOC's objects are placed with placement new in zeroed static
memory. Klipper compiles C with `-flto=auto -fwhole-program` and no linker plugin, so every C
symbol the C++ objects use is marked `STEPGLUE_VISIBLE` (Klipper's `__visible`):
`stepglue_foc_panic()` in the glue, and in the board layer `stepglue_board`,
`stepglue_hw_clock()`, `stepglue_hw_pwm_setup()` and `stepglue_hw_pwm_write()`. The M7 build
compiles the glue's C that way, so a missing mark fails its link. Hard or soft float both link.

## 8. Simulation

`sim/stepglue_sim.cpp` runs the glue and its SimpleFOC side against the stock motor model of
[simplefoc.md](simplefoc.md) section 5 (two-phase hybrid stepper, 50 pole pairs, 1.7 Ω, 2.6 mH,
0.1729 N·m/A, the carriage load, detent, friction, dead time, current sense noise and
quantization, 20 kHz, the PWM one period late), through the hardware interface above: the model
is the board.

- **Steps:** Klipper's own host code at `klipper.mk`'s commit (`29d4ec2d`): `sim/stepgen.c`
  appends the moves to a `trapq` as the toolhead plans a move from rest to rest, generates steps
  with `itersolve` (cartesian kinematics, 0.0125 mm steps: 40 mm per turn, 16 microsteps, in
  5 ms flushes as Klipper's motion queue does) and compresses them with `stepcompress`
  (`max_stepper_error` 25 µs, a 600 MHz clock). The simulation runs the `queue_step` commands as
  the MCU's `stepper.c` does (interval, then interval += add). The reference path is Klipper's
  own commanded position for the stepper (`calc_position_cb`, input shaper included). Without a
  Klipper checkout the simulation makes its own steps at the same crossings, uncompressed.
- **Timing:** each step reaches the glue up to 2 µs late (a uniform random delay, the timer
  interrupt's latency), and 10 µs in a separate run. The clock wraps 0.5 s into every run.
- **Error:** the rotor against the commanded path at the same instant, on the belt, after the
  first 20 ms. "Ideal path" feeds the commanded path itself into the same glue (same feed-forward,
  current and lead): the reference the reconstruction is measured against.
- **Moves:** 50 mm out and back at 500 mm/s and 20,000 mm/s² (fast), 150 mm/s and 5,000 (medium),
  2 mm at 5 mm/s and 1,000 (slow); a reversal test (1 mm zigzag at 100 mm/s, then 4-step and
  1-step zigzags, no dwell); a hold test (10 mm, 1.2 s at rest, back); the fast move through
  Klipper's ZV input shaper at 50 Hz. Run 1.2 A, hold 0.6 A after 500 ms.
- **Sense offset:** four 240 mm passes at 150 mm/s with the sense 75 mA high while the bridge
  is on; the motor model's mean phase current over the last pass must be within 15 mA (without
  the learning it is about −70 mA), and within 15 mA with no offset too (+3.2 / −0.9 mA in both).
  `stagec_sim.cpp` runs the same check on the hybrid (+2.1 / −1.3 mA; closing the loop before the
  offset is learned: −390 / +260 mA there with the old gains).

### Results

Rms / max error in µm, the glue at its default lead (open loop +75 µs, angle loop 0):

| Move | Open loop, ideal path | **Open loop, glue** | Angle loop, ideal path | **Angle loop, glue** | Earlier ideal ([simplefoc.md](simplefoc.md) 5.2): open loop / angle loop |
|---|---|---|---|---|---|
| fast, 500 mm/s | 43.3 / 165 | **44.2 / 163** | 14.6 / 46 | **16.0 / 54** | 122 / 304; 29 / 77 |
| medium, 150 mm/s | 12.4 / 53 | **12.2 / 55** | 3.1 / 19 | **3.8 / 18** | 17 / 103; 7.9 / 22 |
| slow, 5 mm/s | 12.5 / 27 | **12.5 / 28** | 5.3 / 11 | **5.3 / 12** | 15 / 103; 5.4 / 11 |
| reversal | 14.4 / 53 | **14.9 / 55** | 6.2 / 18 | **6.0 / 18** | |
| hold (at rest: 0.60 A, 0.0 µm) | 5.9 / 39 | **5.8 / 42** | 1.8 / 15 | **2.0 / 15** | |
| fast, ZV shaper | 34.4 / 139 | **39.7 / 173** | 13.8 / 39 | **14.6 / 42** | |

Peak phase current with the glue: 1.5-1.65 A in open loop (1.2 A set), up to 1.4 A in the angle
loop. No fault, every step counted back to zero, no blocking call. (The earlier ideal is
simplefoc.md's step-following table: open loop without feed-forward at 1.2 A, and the angle loop
on the continuous path with velocity feed-forward. Its "interpolated" path was the exact
continuous one; steps alone as targets gave 1,306 µm rms at 500 mm/s.)

- **The reconstruction costs almost nothing.** With the glue the error stays within a few µm of
  the ideal path's in every move, open loop and angle loop. What is left is the motor's own: in
  open loop the load angle under acceleration (at 20,000 mm/s² and 1.2 A about 33 electrical
  degrees, 70 µm, more where the voltage cuts the current), in the angle loop the loop's tracking.
- **The feed-forward is the gain over the earlier ideal**: open loop at 500 mm/s from 122 to
  44 µm rms (back-EMF and inductive drop fed forward, the current held at the voltage limit), the
  angle loop from 29 to 16 (back-EMF on q, the time base right).
- **Extrapolate, don't delay.** Behind the step stream, the reconstruction is exact but the motor
  late: 0.5 ms behind gives 189 µm rms at 500 mm/s in open loop, the same 43 µm as the ideal once
  the delay is taken out. The extrapolating default needs only the steps' scheduled times from
  Klipper's stepper code (patch 0023, section 2).

Lead scan, rms / max µm (the simulation prints it for every move):

| Lead | Open loop, fast | Open loop, medium | Angle loop, fast | Angle loop, medium |
|---|---|---|---|---|
| +150 µs | 46.2 / 164 | 11.2 / 54 | | |
| **+75 µs** (open loop default) | **43.0 / 163** | **12.3 / 56** | | |
| +25 µs | | | 21.1 / 67 | 6.0 / 22 |
| **0** (angle loop default) | | | **16.1 / 55** | **3.8 / 18** |
| −100 µs | 73.5 / 203 | 29.7 / 72 | 26.7 / 49 | 10.8 / 21 |
| −500 µs | 189 / 363 | 77.8 / 130 | 147 / 249 | 59.7 / 75 |

Step timing (the default leads): with the steps run up to 10 µs late instead of 2, the same
43.0 / 163 µm (fast, open loop) and 16.1 / 55 (fast, angle loop): each step carries its
scheduled time (section 2). With uncompressed steps instead of Klipper's, 43.2 / 168 and
14.7 / 46. Klipper's step compression (steps up to 25 µs early) costs under 1.5 µm rms. Until
patch 0023 the steps were stamped when they ran, and steps 10 µs late cost up to 11 µm rms in
open loop at 500 mm/s; +150 µs of lead then ended in a 2.65 A overshoot.

## 9. Cortex-M7 size and cost

`m7/stepglue_m7.c` with the glue, its SimpleFOC side and SimpleFOC for three motors, built with
arm-none-eabi-gcc 10.3 (`-mcpu=cortex-m7 -mfpu=fpv5-d16 -O2`, the glue's C with Klipper's LTO
flags), linked like Klipper (`-nostdlib`, `--gc-sections`, no `.init_array`):

| | Text | Data | BSS |
|---|---|---|---|
| Hard float | 16,632 | 100 | 7,596 |
| `FLOAT_ABI=softfp` (links with Klipper's soft-float objects) | 16,656 | 100 | 7,596 |

Of it: SimpleFOC about 9.9 KiB of text, the glue (`stepglue.c`) 4.3 KiB, its SimpleFOC side
1.3 KiB, libm and libgcc 1.8 KiB. BSS: the three step queues 4.6 KiB (128 steps of 12 bytes per
channel; packing a step into 8 bytes would save 1.5 KiB), SimpleFOC's objects 2.1 KiB. The earlier
loop-only build (simplefoc.md section 7, with the observer) was 13.1 KiB text, 2.4 KiB bss.

**Cost per period** (`m7/count_cycles.py` in Unicorn, three motors stepping at 2 rev/s, the step
pin calls not counted; cycles from the same coarse model as simplefoc.md section 7, **not
measured on a chip**):

| Mode | Instructions, 3 motors | Per motor | Est. cycles | µs at 600 MHz | Share of 50 µs |
|---|---|---|---|---|---|
| Open loop (stage B) | 3,379 | 1,126 | 2,420-4,480 | 4.0-7.5 | 8-15 % |
| Angle loop on a sensor | 4,222 | 1,407 | 3,070-5,650 | 5.1-9.4 | 10-19 % |

The glue itself is about 300 instructions per motor (the reconstruction, supervisor, current and
feed-forward); the rest is SimpleFOC's loop. SimpleFOC's `micros()` calls (its loop time
statistics, 66 instructions per motor) could go.

## 10. Open questions

1. **Open loop's top speed on 24 V** (section 4): about 460 mm/s at 1.2 A, 370 mm/s at 1.8 A
   before the current has to be cut; stock reaches 600 mm/s with FOC. Decided: cap the speed
   until stage C (`max_velocity` 230 mm/s at 1.8 A, checked against the run current at config
   time by `creator5_motor`, section 11); the host module logs `saturated` periods as a warning.
2. **Lead on the hardware**: +75 µs assumes one period of PWM delay and the model's current loop;
   measure on the bench (step response against the commanded angle) and adjust `lead_us`.
3. **The step timer's priority against the control interrupt**: done (patch 0023, 2026-12-12).
   The board's control interrupt runs about 22 µs, so steps did run up to 22 µs late; each step
   now carries its scheduled time (section 2).
4. **Trip margin**: twice the run current covers open loop's overshoot near the voltage limit
   (1.65 A at 1.2 A set). Check against the power stage's rating once known (2.4 item 3).
5. **Klipper clock rate**: the glue assumes nothing, but the simulation uses 600 MHz; the chip
   layer decides `CONFIG_CLOCK_FREQ`.
6. **The angle loop's angle** is unwrapped float (fine for the simulation); stage C's observer
   needs the same integer-plus-fraction handling as open loop.
7. **Stage C's sensor start-up**: `Sensor::init()` waits 1 ms, so the glue doesn't call it; the
   observer needs a non-blocking start.

## 11. Wiring into the main board firmware (stage B build)

**Built, not run.** `tools/build_mcu.sh --printer creator5 --stage-b` builds, next to the
default stage A image, `mainboard-stageb.bin` (and `.elf`, `.dict`): Klipper with the glue,
SimpleFOC and the GD32H7 power stage driver. The default build (`mainboard.bin`) stays stage A,
motor outputs held off, until stage B passes its bench tests
([mainboard-firmware.md](mainboard-firmware.md), "Stage B status").

| Piece | Where | License |
|---|---|---|
| Power stage driver and current sense (the interface of section 7 on the GD32H7), virtual pins, Kconfig `GD32H7_CREATOR5_MOTORS` (off by default), the Makefile wiring | MCU patch `klipper/mcu-patches/creator5/0012`: `src/stm32/creator5_motor.c`, `gd32h7.h`, `stm32h7_gpio.c`, `Kconfig`, `Makefile` | GPLv3 (Klipper's) |
| The glue's C (`stepglue.c`, `stepglue_klipper.c`) | `klipper/creator5/motor/stepglue/`, compiled by Klipper's build from `KILN_MOTOR_DIR` | GPLv3 |
| The glue's C++ side (`stepglue_foc.cpp`, `stepglue_cxxrt.cpp`) and SimpleFOC with Kiln's shim | Built by `klipper/creator5/motor/firmware.mk` (called by Klipper's build) into `$(OUT)motor/` | GPLv3; SimpleFOC MIT, fetched at its pins and patched with its MIT patches (`klipper/mcu-deps/simplefoc/`), never copied |
| Build config | `klipper/mcu-configs/creator5-mainboard-stageb.mainline.config`: stage A's plus `CONFIG_GD32H7_CREATOR5_MOTORS=y` and a 4 KiB stack (the control interrupt nests over Klipper's timer with FPU state) | |
| Build check | `tools/check_c5_mainboard_image.py --stage b` (stage A: `--stage a`, the default) | |
| Host module | `klipper/creator5/extras/creator5_motor.py`, test `tools/test_creator5_motor.py` | GPLv3 |

**How the build is put together.** `build_mcu.sh --stage-b` fetches SimpleFOC with
`tools/fetch_simplefoc.sh` (`firmware/builds/simplefoc`, `SIMPLEFOC_SRC=` picks another) and runs Klipper's `make` with `KILN_MOTOR_DIR` (this folder)
and `SIMPLEFOC_DIR`. Patch 0012's `src/stm32/Makefile` then:

- compiles `stepglue.c` and `stepglue_klipper.c` as Klipper compiles its own C (its flags, LTO,
  `-DSTEPGLUE_VPIN_BASE=192`), into `$(OUT)src/stepglue/`, so their `DECL_COMMAND`s and pin
  names land in Klipper's command tables;
- calls `firmware.mk` with the build's own CPU flags (`-mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16
  -mfloat-abi=hard`, taken from Klipper's `CFLAGS`: the C++ can't end up on another float ABI),
  which builds SimpleFOC and the shim into `libsimplefoc.a` (`simplefoc.mk`) and the glue's two
  C++ files as objects (`__cxa_pure_virtual`, which SimpleFOC's vtables name, must be linked
  whether or not anything before the archive asks for it);
- links those two objects and the archive into `klipper.elf`, before `-lgcc -lm -lc_nano`.

The link script refuses static constructors (patch 0010), the build check refuses an image
without the motor commands, pins and the ADC interrupt on the control step, and Klipper's
`buildcommands.py` takes the four commands.

**The virtual pins.** `motor0_step` ... `motor2_enable` are pin numbers 192-200 (past port G and
below `ADC_TEMPERATURE`, 254). Patch 0012's `stm32h7_gpio.c` gives such a pin a `gpio_out`
without registers and routes `gpio_out_setup`, `_reset`, `_write`, `_toggle` and
`_toggle_noirq` to `stepglue_vpin_write()`/`stepglue_vpin_toggle()`; real pins take one more
branch. The host's batch mode against the stage B dictionary configures the three steppers on
them with `invert_step=-1 step_pulse_ticks=60` (both edges, 100 ns) and sends the motor setup
after them (`tools/test_creator5_motor.py KLIPPY DICT`).

**The power stage driver** (`creator5_motor.c`), on the facts of the state (a) dump
([mainboard-dump.md](mainboard-dump.md)) decoded with GigaDevice's headers
([../borrowed.md](../borrowed.md), "Facts"):

| Interface item | On the GD32H7 |
|---|---|
| `stepglue_board` | 3 channels, 600 MHz clock (Klipper's DWT clock), 20 kHz, PWM delay 1 period, 24 V (not measured), run current at most 2.0/2.0/1.5 A, trip 2.5/2.5/2.0 A, highest winding voltage 21.6 V (below) |
| channel → power stage | 0: TIMER3, PB6-PB9 (AF2); 1: TIMER7, PC6-PC9 (AF3); 2: TIMER1, PA0-PA3 (AF1). Timer channels 0 and 1 the inputs of phase A's bridge, 2 and 3 phase B's: **assumed**, `MOTOR_PROBE` checks it |
| `stepglue_hw_pwm_setup()` | The first call starts the whole power stage: the three PWM timers out of reset, edge aligned, 15,000 ticks (20 kHz), channels 0 and 2 in PWM mode 0, 1 and 3 in PWM mode 1, compare values preloaded, outputs disabled; TIMER4 (the sample timer); ADC0/ADC1 and their DMA; the interrupt. The four timers are started together, each PWM timer's counter set so its period ends 150 ticks after its channel's sample. The pins stay plain outputs, low |
| `stepglue_hw_pwm_on()` | Zero volts: each winding a 2 µs forward and a 2 µs reverse window (written through, not preloaded), the four outputs enabled, then the four pins switched to the timer in one write of the port's mode register. Not before the channel's current zero is measured; a `motor_probe` of the channel ends first |
| `stepglue_hw_pwm_write()` | Each phase's voltage as a forward and a reverse window (below), preloaded (taken at the next period); ignored unless the channel is on |
| `stepglue_hw_pwm_off()` | Output level low, then the four pins plain outputs in one write. GPIO registers only, any context; also from the shutdown handler. Stage A's `creator5_stage_off()` (boot, every shutdown, faults) still holds the timers in reset |
| `stepglue_hw_sense()` | The channel's two currents in A from this period's samples, `(raw - zero) × 1.1 A / 4096`, each taken in its winding's forward window; a fault (nonzero) when a sample is within 64 counts of a rail, a DMA result is missing or out of step, the channel's zero is outside 8192 ± 1638, or the channel is asked to be on before its zero is measured |
| `stepglue_control()` | From the ADC0/1 interrupt (priority 1: above Klipper's timer at 2, below its serial port at 0) at the end of ADC0's inserted sequence, with the interrupt's time as `sample_clock` |

**The drive** (2026-12-09, from the AT8236 datasheet: [hardware.md](hardware.md), section 12).
Each winding has its own H-bridge with two inputs: 1/0 and 0/1 drive the winding one way or the
other, 1/1 brakes (both low sides on), and 0/0 leaves the outputs open and the chip asleep after
0.7 ms. The 0.1 Ω sense resistor is in the bridge's low-side return, so it carries the winding
current only while the bridge drives. While it does, the reading is positive when the current
flows the way the bridge drives it and negative when it flows against it. Hence the amplifier
biased at mid-scale.

The first draft of this driver treated the four pins as independent half-bridge legs: SimpleFOC's
`StepperDriver4PWM` duties straight into the compare registers, 50 % on each for zero volts. On
this chip that leaves both inputs low for part of every period, so the winding is open and the
current falls through the body diodes against the supply. The voltage then depends on the current,
and a sample taken while the bridge brakes reads nothing. Now:

- **Input A** (timer channels 0 and 2, PWM mode 0) goes low for a window at the *end* of the
  period: the bridge drives forward (A low, B high). **Input B** (channels 1 and 3, PWM mode 1)
  goes low for a window at the *start*: reverse. In between both are high: brake. Both are never
  low together.
- The forward window is never shorter than 750 ticks (2.5 µs), and every voltage is two pulses
  (MCU patch 0022, 2026-12-12): a negative phase voltage *u* (as a share of the supply) gets the
  minimum forward window and a reverse window making up the difference, a positive one a reverse
  window of 2.5 µs and a forward window of *u* plus that. So the average voltage is *u* × 24 V
  whatever the current does, and the switching pattern is the same at every voltage. At zero
  volts that is 2.5 µs forward and 2.5 µs reverse. The ripple this adds is 24 V × 2.5 µs /
  2.6 mH, under 25 mA. Near the highest voltage the reverse window shrinks, keeping 0.5 µs of
  brake between the two.
- Until patch 0022, a positive voltage above 2.5 µs was a single forward pulse. The voltage lost
  to switching differs between one pulse and two, so where a positive phase voltage crossed
  about 1.2 V the winding's voltage jumped by up to 0.25 V against the one asked for. The
  identification at rest (two current levels) then read R about 30 % low and the dead-time loss
  three times too high, depending on where the rotor rested (X: 1.29 to 1.78 Ω over one
  electrical turn; 1.60 to 1.79 Ω with patch 0022), and stage C fell back to open loop on most
  moves ([foc-tuning-guide.md](foc-tuning-guide.md) section 8).
- So the highest winding voltage is 24 V less two minimum windows: 21.6 V
  (`stepglue_board.vlimit_mv`). The glue gives SimpleFOC that as its voltage limit and uses it
  for the feed-forward share, and the host's speed cap uses it
  ([klipper.md](klipper.md#speed-cap-until-closed-loop)).
- Every phase is sampled in its forward window, 150 ticks before the window (and the period)
  ends, after at least 600 ticks (2 µs) of drive: one sign, every period, no sample skipped.
  `SETTLE_TICKS` was first a guess of 450 ticks (1.5 µs). `MOTOR_PROBE` showed it too short
  (2026-12-12): at that minimum window (1.0 V) Z's phase A read 25-28 % of V/R and X's sense hit
  the rail, while from 660 ticks (1.1 V) up every phase read 97-99 %. The open loop uses the
  minimum window on every phase near and below zero volts, so the current loop chased wrong
  readings there: Z (whose phase voltage stays near 1.5 V) peaked at 1.6 A at a 1.0 A setting
  and shook 2-11 times more than stock's firmware. With 600 ticks every phase of all three
  motors reads 97-102 % at the new minimum (1.25 V), Z peaks at 1.02 A, and Z's vibration without
  ripple terms is stock's (2 / 5 / 10 mm/s: 190 / 447 / 184 mm/s² rms against stock's
  180 / 471 / 173, and 354 / 1011 / 1889 before).

In the simulation (24 V reference and the board's 22.08 V of the 2 µs minimum, `FLAGS=-DSG_VLIMIT_MV=22080`; not rerun at 21.6 V) every
scenario below the voltage limit gives the same numbers (within 0.1 µm): medium 12.4 / 53.0 µm, slow 12.5 / 26.5,
reversal 14.3 / 52.9, hold 5.9 / 39.3 with 0.60 A at rest, ideal path. Only the 500 mm/s
scenarios, above the speed cap, change: they hit the lower limit harder, and the shaped one
peaks at 2.33 A at the +75 µs lead (24 V: 1.65 A), which fails the simulation's 2.0 A check
there but stays under the 2.5 A trip. A model of the earlier idea, keeping a phase's last
reading when its window was too short, was much worse: 13.8 µm on the medium move, a wrong hold
current and up to 231 µm off at rest, an overcurrent fault at 500 mm/s.

**Current sense, as stock routes it** (the dump; TRIGSEL inputs 0x38-0x3B are TIMER4 CH0-CH3),
at instants of our own: each 150 ticks before its PWM timer's period ends, the three 3,000 ticks
(10 µs) apart, X last. Stock samples at 1120, 8620 and 12370 with its own pulse placement
(composite PWM, two compare values per channel).

| Channel | Pins (phase A, B) | ADC sequence | Triggered by | Read by |
|---|---|---|---|---|
| 2 (Z) | PA7 (ch 7), PA6 (ch 3) | ADC1 regular, ranks 0, 1 | TIMER4 CH0, 1500 ticks (10 %) | DMA0 channel 1 (request 10), circular |
| 1 (Y) | PC5 (ch 8), PC4 (ch 4) | ADC0 regular, ranks 0, 1 | TIMER4 CH2, 4500 ticks (30 %) | DMA0 channel 0 (request 9), circular |
| 0 (X) | PB1 (ch 5), PB0 (ch 9) | ADC0 inserted, ranks 0, 1 (IDATA0, IDATA1) | TIMER4 CH3, 7500 ticks (50 %) | The interrupt |

ADC0/1 run 14 bit at HCLK / 6 (50 MHz), offset-only calibration (stock's `CALMOD`), sample time
code 0, all as stock. Stock also samples PA4/PA5 on ADC1's inserted sequence (TIMER4 CH1,
32.5 %); what those are (bus voltage? a temperature?) is not known, so they aren't sampled. Stock
runs TIMER2 like TIMER4, 120 ticks earlier; no ADC trigger uses it, so it isn't started.
The DMA buffers are in cached RAM: each is one 32-byte cache line, invalidated before it is read,
and marked "not written" (and cleaned) after, so a missing transfer shows as a fault instead of
last period's value. With the X sample last, the Y and Z samples are 10 and 20 µs old when the
control step runs. The duties it writes are taken when each timer's period ends; the earliest,
Z's, is 30 µs after the interrupt.

**The zero.** For the first 1,024 periods (51 ms) after the power stage starts, with every
output off, each phase's samples are averaged. A zero outside 8192 ± 1638 counts (10 % of the
range), a sample at a rail or a missing one in that time, or an output switched on, marks the
channel bad: its sense then always reports a fault, and the glue shuts down ("Motor current sense
fault") as soon as that channel's mode isn't off, before anything is energized. A sense that is
unipolar, or a scale that is far off, ends here, not at the windings. The scale itself is not
checked by anything before the bench: a wrong scale reads the current wrong in proportion (and
with it the trip level).

**What is assumed, and how `MOTOR_PROBE` checks it without a scope.** Which timer channels form
a bridge, which sense pin reads it, the amplifier's sign and the scale are assumptions. The
firmware's `motor_probe channel input window settle periods` puts one drive window at the end of
the period on one input of a stopped channel (the other three high: that winding drives forward
or backward, the other brakes), waits `settle` periods and sums both sense readings (raw minus
zero) over `periods` periods. The window is 750-1875 ticks (1.25-3 V), at most 2 s, and refused
while the channel is energized or its zero isn't measured. It needs no motor set up: the first
probe starts the power stage (outputs off) when no motor has, and the host asks again after the
51 ms the zeros take. So it works with every motor in mode off, where nothing else can
energize one (`klipper/creator5/stageb-bench.cfg`). The current is limited by the
winding: window / period × 24 V / R, about 0.9 A at 1.5 V on X/Y less what the bridge's own
resistance takes. The rotor moves at most to the nearest full step. In steady state the current
flows the way the bridge drives, so a non-inverting amplifier reads it positive whichever input
is low.

`MOTOR_PROBE STEPPER=stepper_x [VOLTAGE=1.5] [TIME=0.1] [PIN=0,1,2,3]` probes the inputs one by
one (VOLTAGE refused when V/R exceeds the hold current) and reports for each: both sense pins'
mean readings, which one reads it, that current at the assumed scale against V/R, and whether
it is all as the firmware assumes (inputs 0 and 1 on sense A, 2 and 3 on sense B, positive).
In order, on the printer, motors stopped (`mode: off` or after `M84`):

1. The zeros: in the probe's report (and a bad zero refuses the probe and the motor).
2. `MOTOR_PROBE` on each motor: pairs, sense pins, sign. Anything not as assumed: change the
   firmware's mapping before energizing that motor.
3. The scale: the reading against V/R at two voltages (1.5 and 3 V); their difference takes out
   the bridge's own drop.
4. Then stage B's exit criteria ([mainboard-firmware.md](mainboard-firmware.md), stage B), the
   bench ones on the printer with the reduced current and speed it names.

**Where the code runs.** From flash, the first run of the energized control path fetched every
instruction anew and took 180 µs of the 50 µs period (the GD32H7's flash at 600 MHz, the
instruction cache cold). So the control path runs from RAM: the functions marked `STEPGLUE_RAM`
(the glue's control step, step path and switching, the board's interrupt, sense and PWM writes)
go to Klipper's `.ramfunc` section, and the link script (patch 0012) puts SimpleFOC, the glue's
C++ objects and libm there too, about 16 KiB copied at boot. A control step is then about 3.5 µs
for one motor.

**Diagnostics.** None are kept in the firmware. The records, the stall capture and the fault
record used to find the stage B hangs were removed once those were fixed
([mainboard-firmware.md](mainboard-firmware.md), stage B status, 2026-12-09 and 12-10).

**The host module** `creator5_motor.py`, one `[creator5_motor stepper_x]` section per motor:
the channel from the stepper's `motor<N>_*` pins (step, dir and enable of one channel, enable
not inverted), `run_current`, `hold_current` (above 0, at most run), `hold_delay`, `mode`
(`open_loop` or `off`; the angle loop is refused until stage C), the motor constants and
`bus_voltage` as `creator5_mclib`'s, `lead`. At identify it asks the stepper for steps on both
edges (as Klipper's TMC drivers do) and refuses a stepper that doesn't get them
(`step_pulse_duration` set above 100 ns); after `config_stepper` it sends `config_motor`,
`motor_set_current`, `motor_set_mode`. It refuses Flashforge's firmware (its `config_mclib`:
`creator5_mclib`'s) and a firmware without `STEPGLUE`, before sending anything. It checks the
speed cap ([klipper.md](klipper.md#speed-cap-until-closed-loop)) at config time and for
`MOTOR_SET_CURRENT`, reads `motor_status` once a second (logging current cut by the bus voltage,
at most once a minute) and reports it in its status and with `MOTOR_STATUS STEPPER=...`, and
runs `MOTOR_PROBE` (above). The
draft `creator5.cfg` still runs on the stock firmware with `creator5_mclib`; a config for Kiln's
firmware comes with the bench tests.

## 12. Ripple on the printer

Measured with the toolhead's LIS2DW (1600 Hz) on the production config (open loop X/Y/Z, build
plate on, carriage empty), the moves of stock's captures: X 30 to 180 and back three times at
each speed; and each motor alone, along the CoreXY diagonals ((1,1) turns only A, (1,-1) only
B) at the same motor speed. Band RMS (±4 Hz, mm/s²) at multiples of the electrical frequency
fe = v / 40.318 mm × 50 (v the motor's speed in mm/s); stock from the same moves under
Flashforge's firmware.

**R1 baseline (2026-12-11), X moves:**

| mm/s | fe Hz | 1× Kiln / stock | 2× | 3× | 4× | total |
|---|---|---|---|---|---|---|
| 60 | 74 | 1901 / 332 | 2293 / 638 | 577 / 107 | 1567 / 1411 | 3431 / 2532 |
| 80 | 99 | 1292 / 327 | 969 / 1419 | 555 / 175 | 1277 / 1355 | 2347 / 2050 |
| 100 | 124 | 666 / 399 | 1931 / 1979 | 435 / 86 | 469 / 465 | 2390 / 2251 |
| 120 | 149 | 1439 / 218 | 1334 / 1462 | 370 / 56 | 361 / 401 | 2414 / 1982 |
| 140 | 174 | 546 / 357 | 566 / 977 | 131 / 47 | 229 / 328 | 1635 / 1730 |
| 160 | 198 | 420 / 443 | 974 / 1690 | 119 / 48 | 55 / 143 | 1918 / 2241 |
| 200 | 248 | 704 / 443 | 351 / 528 | 28 / 32 | above Nyquist | 2073 / 1931 |

4× (mostly the motor's detent) is stock's; 2× is at or below stock's from 80 mm/s up; 1× and 3×
are 2 to 7 times stock's below 140 mm/s, and make the difference (60 mm/s: 35 % over stock in
all; 140 and 160 mm/s: under it). A 1× ripple is what a phase current offset
makes (section 4, sense offset learning); a gain mismatch between the phases makes 2×. Motor A alone is rougher than B at most speeds (2×:
1047 against 404 at 40 mm/s, 1423 against 470 at 140): the correction is per motor. x-140 run
twice: within 3 %.

**The correction.** On the open loop's commanded electrical angle θ the firmware adds
Σ c_k cos(kθ) + s_k sin(kθ), k = 1 to 4 (`ripple_1` to `ripple_4`, mrad electrical, within 300;
`MOTOR_RIPPLE` sets them live). Each term is found from the vibration's magnitude alone: the
band level at the terms in use, and with that term moved by +a, -a and +ja (a = 20 mrad), fits
|H + cG|² and gives the c that cancels it (stepglue_sim's test R checks the solve on the
model's detent: 1.07 µm to 0.06 µm).

**R2 (2026-12-11), all four terms, solved at 60 mm/s per motor, each motor alone:** 2× to 4×
summed over 40 to 200 mm/s fell from 15506 to 4162 on motor A (3.7 times) and from 10055 to
4397 on B (2.3 times); OpenCreator report 2.2 times on X and 2.5 on Y for harmonics 2 to 8
against their earlier tables (their tuning notes, read 2026-12-11). X moves at 60 mm/s: 1062
in all against stock's 2532. But the 1× term, right at 60 mm/s, overshoots from 120 mm/s up
(X at 200 mm/s: 1× 2405, 704 without it): the 1× error changes with speed.

**R3, 1× off:** 1× back at R1's levels, the rest as R2 (X: 2053, 1715, 1670, 1962 at 60,
120, 160, 200 mm/s; stock 2532, 1982, 2241, 1931).

**Where 1× comes from: not the sampling.** The sense samples 0.5 µs before the period's end,
inside the forward window, so it reads the current's ripple there and not the period's mean;
in closed form, for windows a = reverse/T and b = forward/T and lead l = 0.5 µs/T, the sample
reads L⁻¹·Vb·T·((a+b)/2 − l − (a²+b²)/2 + (b−a)·l) above the mean (13 mA at 0 V, 53 mA at
10 V). Modeled, that error grows with speed and makes 1× and 3×, as seen. Subtracting it in the
firmware (with a gain, swept on motor A at 120 mm/s) did move the learned offset (+89 mA without,
+51 with), and stopped it drifting with speed, but did not fix 1×: 1× was 1145 without, 1872 at
gain 1, 833 at the best gain (-0.5), where 3× doubled (128 to 241); 1× and 3× wanted opposite
gains. Fitted to the sweep, the model's 1× sits about 56° off the real error. The effect is
there but isn't what makes the vibration, so the model was taken out again. A fixed sense
offset (learning off, solved for the least 1× at 60 mm/s: +66/+63 mA against the learned
+86/+93) was worse than learning at speed: 1× wants something that changes with speed.

**Harmonics by speed.** So each `ripple_k` can be a schedule instead of a constant: up to 6
lines `mm/s: cos, sin`, sent as electrical Hz (`motor_set_ripple_knot`, per harmonic),
interpolated between knots and held beyond the ends (stepglue_sim's tests K and R). Each term
can differ by direction (`mm/s: cos, sin / cos, sin`, forward / reverse, forward the stepper's
position counting up): the firmware takes the commanded speed's sign, blends the two linearly
below 6 Hz electrical (their mean at rest, so a reversal has no step), and the host maps forward
and reverse onto the firmware's directions through the dir pin's inversion.
`MOTOR_RIPPLE STEPPER= HARMONIC=k SCHEDULE='50: c, s; 100: c, s'` sets one live; `HARMONIC=k
COS= SIN=` goes back to a constant.

**MOTOR_RIPPLE_CALIBRATE** (`klipper/creator5/extras/creator5_ripple_calibrate.py`) does the
whole of it on the printer, for stepper_x and stepper_y (or `STEPPER=`): X, Y and Z homed, no
tool on the carriage, the bed lowered to Z 100 (`Z=`, never raised), open loop. At each speed
(`SPEEDS=`, motor mm/s, default 15, 30, 60, 100, 150, 200) one motor alone runs its diagonal.
The measurement is coherent: the motor's electrical angle at each accelerometer sample comes
from the toolhead's move history (motion_report's trapq), and each harmonic's phasor is taken
over whole turns of the cruise (a Hann window over them: plain whole turns, missing by up to a
sample at the ends, leak 0.1 % of each harmonic into the others), three passes each way,
averaged per direction; the noise is read at k ± 0.5. Three captures (as is, +a cos, +a sin
for every harmonic at once, a = 20 mrad) give each harmonic's response, and a least-squares
step over both directions and the three axes; a fourth capture keeps it only if the harmonic
fell by 20 % or more (as OpenCreator keep a change). A harmonic too weak to measure (under
3 times the noise) or above 40 % of the sample rate takes the slower speed's terms. `PASSES=`
rounds (default 2). The terms stay in use and SAVE_CONFIG writes `ripple_1` to `ripple_4`,
each by speed. **MOTOR_RIPPLE_MEASURE** reports the same phasors as displacement (nm, a / (2π
k fe)²) per harmonic, direction and speed, summed as OpenCreator do (h2 to h8, both directions,
all speeds). `STEPPER=stepper_z` calibrates Z on its own (not mixed with X/Y): the head parks at
X 5 Y 5 (or `X=`/`Y=`) after the bed goes to `Z=`, the bed then runs up to 20 mm down and back
from there (never above `Z=`, within the Z range), at 2, 3, 5, 7, 10 and 15 mm/s by default
(checked against `max_z_velocity`); `SWEEP=1` is X/Y only. Since the 750-tick minimum window
(section 11) Z without terms is at stock's vibration, so Z needs no terms for now.
Test: `tools/test_creator5_ripple_calibrate.py`.

**R4 (2026-12-11), MOTOR_RIPPLE_CALIBRATE from no terms, defaults (about 25 min):**

| | stepper_x (A) | stepper_y (B) |
|---|---|---|
| ripple_1, mm/s: cos, sin | 50: 21.6, 53.9; 100: 22.4, 54.9; 150: 7.0, 29.9; 200: 4.8, 24.6 | 50: 26.5, 50.4; 100: 18.8, 40.5; 150: 8.8, 19.9; 200: 4.1, 14.9 |
| ripple_2 / ripple_4 | -3.3, 19.6 / -1.5, 20.5 | 2.5, 7.2 / 2.4, 11.5 |
| 3× | no term kept | no term kept |

Each motor alone at 50, 75, 100, 125, 150 and 200 mm/s (75 and 125 between knots), bands
summed over the speeds, terms off against on:

| | 1× | 2× to 4× | all |
|---|---|---|---|
| A | 6590 to 2462 (2.7 times) | 11140 to 3446 (3.2 times) | 17730 to 5908 (3.0 times) |
| B | 5510 to 2164 (2.5 times) | 7026 to 3424 (2.1 times) | 12536 to 5588 (2.2 times) |

Left: 3× (B up to 560 at 75 mm/s; no 3× term helped), B's 4× at low speed (496 at 50 mm/s,
from 1305), and 1× between knots (A 668 at 75, B 613 at 125): more knots (`SPEEDS=`, up to 6)
would take the last. (R4 ran the earlier band-level calibration: harmonic 1 by speed, 2 to 4 as
constants, from the magnitudes alone.)

**R5 (2026-12-11), the coherent calibration from no terms, defaults (21 min), measured with
MOTOR_RIPPLE_MEASURE before and after** (h2 to h8 displacement summed over 15 to 200 mm/s and
both directions, OpenCreator's measure):

| | before | after | OpenCreator before / after |
|---|---|---|---|
| A (stepper_x) | 62007 nm | 16834 nm (3.7 times) | X 5103 / 2344 |
| B (stepper_y) | 34085 nm | 13109 nm (2.6 times) | Y 3575 / 1449 |

The terms match R4's where both have them (ripple_2 A -3.3, 20.2 at 60 mm/s; ripple_4 A -0.6,
21.1). What is left is low speed: at 15 and 30 mm/s A still has 2× 1390 / 4414 nm, 3× 1715 /
992, 4× 3982 / 575 (both directions), against 100 mm/s and up where little stays (A: 144 to 261
nm 1×, under 70 for the rest). OpenCreator's before is not uncorrected (their earlier tables plus stock's
damping); the uncorrected readings in their notes are near ours (h4 8200 to 11300 nm at 12.8 mm/s
against our 7100 at 15; h2 about 3000 at 30 mm/s against our 8350 to 8950). Their measure is the
same as ours (a Hann-windowed phasor locked to the angle, the norm over three axes, a / (2π k
fe)²), so the after figures compare directly; theirs is per direction (forward and reverse
tables), ours one term for both, and A's leftover is lopsided by direction (h3 at 15 mm/s 406
forward, 1309 back; h1 at 30 mm/s 2590 against 1335). At 30 mm/s the first pass's step overshot (2×
835 to 5159 on A, not kept), the second recovered: at low speed the response to a term is less
linear, and more rounds (`PASSES=3`) may help there. Closed loop (stage C) is what closes the
rest.

**R6 (2026-12-11), per direction, from R5's terms (21 min):** each harmonic and direction solved
and kept on its own (one probe capture serves both: at speed each direction sees only its own
terms). h2 to h8 summed, MEASURE before and after:

| | R5 terms (both directions) | R6 (per direction) | OpenCreator after |
|---|---|---|---|
| A (stepper_x) | 17180 nm | 4597 nm | X 2344 |
| B (stepper_y) | 13300 nm | 4736 nm | Y 1449 |

R5's terms measured again on the new firmware read within 2 % of R5's after. 30 mm/s and up is
now under 250 nm per harmonic and direction for h2 to h8; what is left is 15 mm/s and h5 to h8
(uncorrected, about 1400 to 1800 nm of each sum). But 1× is not independent per direction: B's
1× at 60 mm/s went from 295 / 931 nm (forward / reverse) to 3973 / 2411 with its reverse term
unchanged. 1× is the sense offset's, and the offset is learned over both directions' turns: a
forward 1× term moves the learned offset and with it the reverse 1×.

**R7 (2026-12-11), 1× one term for both directions (`JOINT`), from R5's 1× and R6's 2× to 4×:**
h2 to h8 A 4676 to 4634, B 4436 to 5345; 1× summed A 10277 to 5636, B 12904 to 5953. B's 2× at
30 and 60 mm/s rose with its terms unchanged: moving 1× moves 2× (the offset's learning again), so
1× is now solved on its own first and the rest after it with 1× held.

**R8 (2026-12-11), harmonics 1 to 8, staged (pass 1: 1× alone; passes 2 and 3: 2× to 8× per
direction), from R7's terms:**

| | R7 terms | R8 | OpenCreator after |
|---|---|---|---|
| A (stepper_x) | 4766 nm | 3128 nm | X 2344 |
| B (stepper_y) | 4857 nm | 3736 nm | Y 1449 |

h8 went 634 to 66 (A) and 676 to 86 (B), h7 306 to 39, h6 131 to 42. 1× held (A 6501 to 6691,
B 4897 to 5710, within run-to-run spread: h2 to h8 sums repeat within 3 to 10 %, 1× within 15 to
45 %). 1× at 15 mm/s is at the noise floor (about 11 mm/s², 0.8 µm at 18.6 Hz). What is left: 1×
at 60 mm/s lopsided by direction (A 433 forward, 2013 back; B 377 / 1233), which one joint term
cannot take out; 2× at 30 mm/s (A back 447, B 437 / 357); 3× at 15 mm/s (A forward 355, B back
663). Before R8 the calibration had a bug: a speed not yet measured ran the slower speed's
(carried) value in its base capture, but the probes stepped from its own stored term, so the
first pass at each new speed solved against the wrong start. All figures are the bare carriage;
the tools change the load and want a run of their own.

**R9 (2026-12-11), 1× per direction, solved together, from R8's terms:** each direction's 1× term
probed on its own (four probe captures) and the pair solved from both directions' responses at
once, the learned offset's coupling included. h2 to h8 X 2909 nm, Y 2861 (R8 measured three times:
X 3293 to 3589, Y 3225 to 3533); 1× X 5222, Y 4672 (R8 about 6400, 5800). 1× at 60 mm/s is even
now: X 650 / 655 nm forward / back (R8 about 500 / 2000), Y 200 / 218. Two bugs on the way: a speed
not reached yet ran the slower speed's term (every speed of X's 1× ran 15 mm/s's term when no step
was kept: 1× 33718 nm, not saved), and numpy's first import held the host 0.9 s during a move (a
'Timer too close' shutdown). The saved per-direction terms then made the MCU config long enough
that commands timed from its start reached the main board late ('Timer too close' at every start):
creator5_motor now sends the ripple terms after the config, on connect.

**The noise floor.** MOTOR_RIPPLE_MEASURE gives each reading with its floor (the half orders next
to it) and the part above it (√(reading² − floor²)). R9: X 2803 nm read, floor 2279, above it 1407;
Y 3162, 2198, 2332. Most of the floor is at 15 mm/s (3× and 4× about 300 to 450 nm per direction).
Captures four times as long (`LENGTH=4`) did not lower it, so it is not random noise: the same
vibration comes back on every pass. A likely source is the belt: 2 mm teeth over 0.806 mm per
electrical turn mesh at order 0.403, with harmonics next to the half orders (1.61, 2.42, ...) and
on the even orders (2.02, 4.03, 6.05, 8.06). Every pass runs the same stretch of belt, so this
doesn't average out. Not tested yet: passes started at different fractions of the tooth pitch
would average it out and leave the ripple, which follows the motor angle.

**OpenCreator's calibration on this printer (2026-12-11).** Their main board firmware (built from
their source, not distributed) and host, their motor settings, the eboard on stock firmware, and
MOTOR_RIPPLE_MEASURE run unchanged on their host (the same moves, accelerometer and analysis as
R9). Their X endstop as configured (`PA15`) read triggered with the carriage at the centre; `!PA15`
worked. h2 to h8 in nm:

| | uncorrected | after MCLIB_RIPPLE_CALIBRATE (two measurements) | Kiln R9 |
|---|---|---|---|
| X | 39006 | 3759 / 3827 | 2909 / 2803 |
| Y | 19729 | 5701 / 4362 | 2861 / 3162 |

Their motor control starts about 40 % lower uncorrected (ours 62007 / 34085); after calibration ours
is 25 to 45 % lower, mostly 2× and 4× (their X: 2× 1500 to 1700, 4× 1200 to 1500 nm; ours 959,
828). Their 1× ends lower (X 3038 / 3377 against our 4922 / 5222): they calibrate 1× and 2× at the
speeds a sweep finds most vibration at (X: 10, 15.3, 27.1, 36.1, 63.8, 97.8 mm/s) and 4× to 8× as
one table over 20 speeds with a fixed lead; their fitted corrections differed across speeds by 3 %
(X) and 10 % (Y), and our own per-speed 2×, 4×, 6× and 8× terms are nearly flat with speed while 1×
falls from about 100 to 7 mrad. Their published figures (2344 / 1449) did not come out on this
printer; their two Y measurements differ by 30 %. Worth taking: 1× at the speeds a sweep picks,
old and new terms measured alternately when keeping, and one table with a lead for the even
harmonics.

**R10 (2026-12-11), 1× at speeds from a sweep, from R9's terms (not saved):** `SWEEP=1` reads 1×
at 12 speeds from 10 to 200 mm/s and puts 1×'s six terms at speeds picked from it; 1× captures run
8 moves and their keep decisions use the scatter of those moves as the noise. 1× in nm, both
directions summed, R9 → R10:

| speeds (mm/s) | X | Y |
|---|---|---|
| 15, 30, 60, 100, 150, 200 | 5222 → 5566 | 4672 → 7210 |
| 10, 13, 20, 23, 39 | 12119 → 6155 | 8668 → 8825 |
| 45, 75, 88, 120 | 13588 → 11664 | 3654 → 6015 |

h2 to h8 stayed (X 3114, Y 2767). X gained, Y lost, and the run took 41 minutes (R9: 22), so
the sweep is off by default. Below 40 mm/s 1× is at its floor either way (after: X 6155 read,
floor 6554). What the run shows: 1× changes sharply with speed in places. X reads 2000 to 3400 nm
per direction at 75 and 120 mm/s (93 and 149 Hz at 1×) before and after, but under 800 at 60, 88,
100 and 150; Y's step at 116 mm/s was kept (its verify capture's 1× fell to a third), yet
MEASURE at 120 reads 1722 / 1602 per direction (R9: 141 / 456). The sweep and
MEASURE disagreed between 116 and 120 for the same reason. Y's steps at 51 and 67 mm/s (63 and
83 Hz, inside the 55 to 80 Hz frame resonance OpenCreator reports) were not kept: the
correction made them worse. Near a resonance the term that cancels 1× turns quickly with
speed, so six interpolated terms can't follow it. Next: terms on and either side of each peak,
or a model of the resonance instead of a table.

**A tool on the carriage (2026-12-11, R9's terms, T0 cold):** MEASURE bare, then with T0 gripped,
in the same session (in-between speeds: bare from R10's run an hour before). nm, both directions
summed, bare → T0:

| speeds (mm/s) | X h2 to h8 | Y h2 to h8 | X 1× | Y 1× |
|---|---|---|---|---|
| 15, 30, 60, 100, 150, 200 | 2770 → 3340 | 3054 → 3464 | 5044 → 5793 | 5506 → 4976 |
| 10, 13, 20, 23, 39 | 10203 → 9390 | 11286 → 12024 | 12119 → 13327 | 8668 → 7387 |
| 45, 75, 88, 120 | 582 → 582 | 689 → 534 | 13588 → 6185 | 3654 → 4842 |

h2 to h8 at the calibrated speeds rose 21 % (X) and 13 % (Y), more than repeat measurements
differ (about 5 %). The large change is 1×'s peaks: X at 120 mm/s fell from about 3000 to 500 nm
per direction and at 75 from 2200 to 1100, while Y at 45 rose from about 650 to 1100 / 2200. The
tool's mass moves the resonances, so the speeds where 1× peaks differ with a tool on. Terms
calibrated with a tool on are worth trying; whether one set serves every tool is open (the
tools weren't weighed or measured one by one).

**The four tools (2026-12-12, cal12's terms, cold):** MEASURE with each tool gripped in turn,
then the in-between speeds again in reverse order with the bare carriage before and after. At
the calibrated speeds the tools agree within about 20 % (X 1× 5296 to 6343 nm, h2 to h8 1882 to
2785; Y 1× 8657 to 9277, h2 to h8 3507 to 4123), about what repeat measurements differ by. The
one large difference, Y 1× at 45 mm/s, did not repeat (per direction, first run → repeat):

| | T0 | T1 | T2 | T3 | bare |
|---|---|---|---|---|---|
| Y 1× at 45 mm/s | 1270 / 871 → 232 / 432 | 460 / 421 → 1207 / 800 | 1801 / 1982 → 1068 / 679 | 289 / 581 → 951 / 1087 | 925 / 1075, then 358 / 495 |

The bare carriage changed as much within six minutes as the tools differ, so this is the 1× term
at 45 mm/s (about 55 Hz, the bottom of the frame resonance) wandering, not the tools. The sense
offset hadn't moved: learned again after an hour of motion, X +87 / +93 mA and Y +82 / +92
against +86 / +94 and +82 / +91 fixed. One set of terms serves every tool; terms per tool aren't
worth their cost.

**R11 (2026-12-12), the sense offset fixed:** the offset is learned per motor first (1× off,
20 s at 60 mm/s) and fixed for the run, then saved with the terms (`sense_offset`). With it fixed a
1× term no longer moves the offset under it (learned, it took back about half of a 1× step over
5 s or more), so captures need no settling, 1× is solved per direction in one stage, a capture
with the same terms in use serves again, and the probe step grows below 60 mm/s as (60 / v)² up to
40 mrad (10 didn't move 1× past the noise at 15 mm/s). 9 minutes for both motors (R9: 22, R10:
41). nm, both directions summed, R9 → R11:

| speeds (mm/s) | X 1× | Y 1× | X h2 to h8 | Y h2 to h8 |
|---|---|---|---|---|
| 15, 30, 60, 100, 150, 200 | 5222 → 3930 | 4672 → 2318 | 2909 → 3448 | 2861 → 3277 |
| 10, 13, 20, 23, 39 | 12119 → 6052 | 8668 → 4893 | 11362 (R9 not measured) | 10932 |
| 45, 75, 88, 120 | 13588 → 3324 | 3654 → 1745 | 642 (R9 not measured) | 722 |

1× fell everywhere, most in the resonance band; h2 to h8 at the calibrated speeds came out 15 to
20 % higher, near how much repeat measurements of R8 differed (3293 to 3589). Saved. Open: whether
the fixed offset holds from a cold start.

**R12 (2026-12-12), on the 750-tick minimum window (section 11), from no terms:** the R11 terms
were found while the sense misread at the old 600-tick minimum, so every term was cleared and both
motors calibrated again (`OFFSET=1`, defaults). nm, both directions summed, at 15, 30, 60, 100,
150 and 200 mm/s:

| | X 1× | Y 1× | X h2 to h8 | Y h2 to h8 |
|---|---|---|---|---|
| no terms, 600-tick window (R9's "uncorrected") | | | 62007 | 34085 |
| no terms, 750-tick window | 57130 | 41396 | 64435 | 32614 |
| R11 terms, 600-tick window (as saved) | 3930 | 2318 | 3448 | 3277 |
| R11 terms, 750-tick window | 8103 | 8932 | 4246 | 4414 |
| first R12 run (X and Y) | 3390 | 3796 | 2663 | 5727 |
| R12 as saved (Y again alone) | 3071 | 3980 | 2996 | 2467 |
| noise floor of that measurement | 2605 | 3642 | 3232 | 3073 |

The window fix leaves X/Y without terms where they were: their ripple is the motors' own, and the
misreads mattered for Z, whose phase voltage stays near the minimum (section 11). The R11 terms
still helped there but less, so they no longer fitted. The relearned offsets hardly moved (X +77 /
+87 mA, was +86 / +93; Y +74 / +85, was +82 / +90): a real amplifier offset, not the misread. In
the first run Y's 3× at 15 mm/s came out at 1571 / 1964 nm per direction (noise about 550; R11:
about 300) with no 3× term kept; Y calibrated again alone from no terms read 187 / 395, so that
was the run, not the motor. As saved, X's and Y's h2 to h8 are under the measurement's noise floor
and 1× within 1.0 to 1.2 times it. Saved (`sense_offset` X 77, 87; Y 74, 85).
