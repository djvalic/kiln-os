<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# The step glue: Klipper's steps to SimpleFOC (stage B)

The part of the Creator 5 main board firmware that turns Klipper's step stream into motor
targets: stage B of [mainboard-firmware.md](mainboard-firmware.md) (open-loop current-controlled
stepping), layer 5 ("Klipper glue") of its section 4.3, on SimpleFOC
([simplefoc.md](simplefoc.md)) for layers 2 and 3.

**State: host simulation and Cortex-M7 build only.** Nothing has run on a GD32H7. The GD32H7
chip layer and the power stage driver (layer 1) are separate work; the glue talks to them through
the narrow interface in section 7.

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
| `tools/test_creator5_stepglue.sh` | Builds and checks all of it |

## 2. Steps in

Klipper's X, Y and Z stay ordinary Klipper steppers. Each motor channel has three virtual
output pins, `motor<N>_step`, `motor<N>_dir`, `motor<N>_enable` (N = 0, 1, 2; which motor is
which: [mainboard-firmware.md](mainboard-firmware.md), 2.2). Klipper's unchanged `stepper.c`
toggles the step pin at each step's scheduled time; the chip layer routes that toggle to
`stepglue_pin_step()`, which stamps it with the clock and queues it (128 steps per channel).

- **One toggle, one step.** Klipper's host steps on both edges when the MCU declares
  `STEPPER_STEP_BOTH_EDGE` (mainline does) and `step_pulse_duration` is at most 500 ns
  (`klippy/stepper.py`, `_build_config`). The host module must set `step_pulse_duration:
  0.0000001`. Otherwise every step comes as a step/unstep pair a pulse duration apart and the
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
  top speed at the run current, over √2 for CoreXY (238.9 mm/s at 1.8 A), checked by
  `creator5_mclib` at config time ([klipper.md](klipper.md#speed-cap-until-closed-loop)). At
  speed the motor has less torque in open loop than stock's field-oriented control: stock speeds
  (600 mm/s) on 24 V need stage C (FOC puts the back-EMF on q, about 20 V at 500 mm/s, 1.2 A).
- **Angle loop (mode 2, simulation only).** SimpleFOC's angle cascade on a rotor angle sensor,
  with the path's velocity as `feed_forward_velocity` and the back-EMF fed forward on q. Only the
  simulation has a sensor (the model's angle); it shows what stage C gains.
- **Run and hold.** Run current while steps come; after `hold_delay_ms` without a step, down to
  hold over 50 ms; back to run at once on the next step.
- **Enable.** A channel is energized only with its enable pin set, its mode not off, and
  SimpleFOC's start-up done. It energizes at the current commanded position; like any stepper
  driver, the rotor snaps to the nearest equilibrium of that field (within two full steps).
- **Start-up.** SimpleFOC's `initStep()`/`initFOCStep()` (Arduino-FOC 0004), run one step at a
  time from a Klipper task, 1 s in all (SimpleFOC's settling waits), never blocking. Nothing in the
  glue calls a blocking SimpleFOC function; the tests count calls of the shim's delay and fail on
  any. The current sense offsets are the board layer's (it measures them with the stage off).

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
| `motor_set_current oid=%c run_ma=%hu hold_ma=%hu hold_delay_ms=%hu` | Run current (100 mA up to the board's limit for the channel: 2.0 A X/Y, 1.5 A Z), hold (at most run), delay to hold (up to 60 s). Allowed at any time |
| `motor_set_mode oid=%c mode=%c` | 0 off, 1 open loop (stage B), 2 angle loop (needs a sensor; refused on the printer until stage C). The first non-off mode builds SimpleFOC's objects and starts their start-up; changing between 1 and 2 later is refused |
| `motor_query oid=%c` → `motor_status oid=%c flags=%c fault=%c position=%i peak_ma=%hu loop_ticks=%u extrapolated=%hu saturated=%hu` | Status. Flags: 1 configured, 2 ready, 4 energized, 8 at hold, 128 fault. Position: steps counted from the step pin. Peak phase current, the longest control interrupt (all channels, in clock ticks), periods extrapolated, periods current-limited by the bus voltage, each since the last query. Works in shutdown |

The firmware declares `STEPGLUE=1` (Klipper constant) for the host module to check, and the nine
pins as Klipper pin names. The order at config time: `config_motor`, `motor_set_current`,
`motor_set_mode`; the Klipper stepper on `motor<N>_step`/`_dir` and `stepper_enable` on
`motor<N>_enable` as usual. Klipper's `buildcommands.py` accepts the set (the test runs it).

The plan's `motor_set_params` is folded into `config_motor`; its stall, damping and capture
commands are stages C and D. The host module (`creator5_motor.py`, refusing stock firmware and
checking the limits first for a clear message) is not written yet.

## 7. Hardware interface

What the board layer (the GD32H7 chip layer and power stage driver) provides, in
`stepglue_hw.h` and `stepglue_klipper.h`:

| Item | Context | What |
|---|---|---|
| `const struct stepglue_board stepglue_board` | Data | Channels (3), the clock's frequency (Klipper's `CONFIG_CLOCK_FREQ`), the control rate (20 kHz), the PWM delay in periods (1: duties preloaded), the bus voltage, and per channel the highest run current and the absolute trip level |
| `stepglue_hw_clock()` | Any | Klipper's clock (`timer_read_time()`) |
| `stepglue_hw_pwm_setup(ch)` | Start-up | Set a channel's four PWM outputs up, outputs safe; −1 for a channel the board doesn't have |
| `stepglue_hw_pwm_write(ch, duty[4])` | Control interrupt | Duties 0-1, legs 1A 1B 2A 2B (phase A = 1A − 1B), taken at the next period; ignored while off |
| `stepglue_hw_pwm_on(ch)` | Control interrupt | Hand the pins to the timer at 50 % (no voltage across the windings) |
| `stepglue_hw_pwm_off(ch)` | Any, also fault handlers | The safe state for the channel (the plan's `stage_off()`, 6.1): registers only, idempotent |
| `stepglue_hw_sense(ch, &ia, &ib)` | Control interrupt | This period's phase currents in A, offsets removed; nonzero if not valid |
| `stepglue_control(sample_clock)` | Called by the board | Once per PWM period from the ADC end-of-conversion interrupt, after all channels are sampled, with the clock at the sampling instant |
| `STEPGLUE_VPIN_BASE` | Build | The first of nine pin numbers past the real GPIOs |
| `stepglue_vpin_write(pin, val)`, `stepglue_vpin_toggle(pin)` | Called by the chip layer | `gpio_out_setup()`/`gpio_out_write()` and `gpio_out_toggle()`/`_noirq()` on a virtual pin |

**Priorities.** The control interrupt above Klipper's timer interrupt (the step pins); the step
queue is single-producer, single-consumer and needs no locks. A step stamped late because the
control interrupt held the timer off costs little (section 8, 10 µs stamps).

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
  the delay is taken out. The extrapolating default needs no hook in Klipper's stepper code.

Lead scan, rms / max µm (the simulation prints it for every move):

| Lead | Open loop, fast | Open loop, medium | Angle loop, fast | Angle loop, medium |
|---|---|---|---|---|
| +150 µs | fault: 2.65 A overshoot | 10.9 / 53 | | |
| **+75 µs** (open loop default) | **44.2 / 163** | **12.2 / 55** | | |
| +25 µs | | | 20.9 / 66 | 5.9 / 22 |
| **0** (angle loop default) | | | **16.0 / 54** | **3.8 / 18** |
| −100 µs | 73.9 / 205 | 29.7 / 68 | 26.9 / 50 | 10.9 / 21 |
| −500 µs | 189 / 365 | 77.9 / 128 | 147 / 249 | 59.9 / 75 |

Step timing (the default leads): with the steps up to 10 µs late instead of 2, 54.9 / 163 µm
(fast, open loop) and 15.5 / 52 (fast, angle loop); with uncompressed steps instead of Klipper's,
44.7 / 165 and 14.6 / 46. Klipper's step compression (steps up to 25 µs early) costs under 1.5 µm rms;
late stamps cost up to 11 µm rms in open loop at 500 mm/s, less elsewhere.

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
   time: [klipper.md](klipper.md#speed-cap-until-closed-loop)); a host warning from
   `saturated` can come with stage B's host module.
2. **Lead on the hardware**: +75 µs assumes one period of PWM delay and the model's current loop;
   measure on the bench (step response against the commanded angle) and adjust `lead_us`.
3. **The step timer's priority against the control interrupt**: the 10 µs stamp case costs 11 µm
   at 500 mm/s; if the board's ADC interrupt runs longer, a hook handing over the scheduled step
   time (not the stamp) would remove it.
4. **Trip margin**: twice the run current covers open loop's overshoot near the voltage limit
   (1.65 A at 1.2 A set). Check against the power stage's rating once known (2.4 item 3).
5. **Klipper clock rate**: the glue assumes nothing, but the simulation uses 600 MHz; the chip
   layer decides `CONFIG_CLOCK_FREQ`.
6. **The angle loop's angle** is unwrapped float (fine for the simulation); stage C's observer
   needs the same integer-plus-fraction handling as open loop.
7. **Stage C's sensor start-up**: `Sensor::init()` waits 1 ms, so the glue doesn't call it; the
   observer needs a non-blocking start.
