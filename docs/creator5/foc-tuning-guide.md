# Tuning software FOC on a printer: what the Creator 5 port taught us

This guide is for anyone bringing up Klipper with motor control running in the MCU's own
software (field-oriented control, open or closed loop, on hybrid steppers) on a printer other
than the Creator 5. It lists the steps in the order we would follow them now, what to measure at
each step, and the mistakes that cost us days. The Creator 5's numbers are given as reference
points. Your motor, drive and belts will differ, so measure your own.

The design itself is described in [stepglue.md](stepglue.md) (steps in, open loop, faults,
commands), [stagec.md](stagec.md) (the sensorless closed loop) and
[mainboard-firmware.md](mainboard-firmware.md) (the plan and the stage logs). This page is the
practical summary.

Everything here describes what we did and what we saw on one unit. It is provided as is; you
run motor-control firmware on your own hardware at your own risk.

## Reference: the Creator 5 main board

| Item | Value |
|---|---|
| MCU | GD32H759 (Cortex-M7, 600 MHz), 64 KiB ITCM at 0x00000000 |
| Control rate | 20 kHz, from the ADC end-of-conversion interrupt, above Klipper's timer interrupt |
| Motors | Two-phase hybrid steppers, 50 pole pairs, R about 1.7–1.8 Ω, L 2.6–3.0 mH, ke 0.1729 V·s/rad |
| Mechanics | CoreXY, 40 mm per motor turn, 16 microsteps |
| Supply | 24 V; the drive makes at most 21.6 V across a winding (two 2.5 µs windows a period, [stepglue.md](stepglue.md) section 11) |
| Run current | 1.2 A on the bench, 1.8 A on stock's firmware |
| Library | SimpleFOC (MIT) with Kiln's patches, built without Arduino ([simplefoc.md](simplefoc.md)) |

## 1. Before any motor moves

- **An accelerometer on the toolhead.** Every tuning decision below was made from its data.
  Klipper's ADXL/LIS2DW capture is enough (1,600 Hz sees up to the 4th electrical harmonic at
  about 100 mm/s on a 50-pole-pair motor at 40 mm per turn).
- **The stock firmware's numbers on the same moves.** Capture the same moves under the
  vendor's firmware first. "Better or worse than stock" is the only judgment that holds up;
  absolute vibration numbers mean little on their own.
- **A way to reset and reflash the MCU from the host** without touching the printer. You will
  flash dozens of images. Our flasher reads every image back to verify it.
- **A simulation of motor, belt and Klipper's step stream** (ours: `klipper/creator5/motor/sim/`,
  [stagec.md](stagec.md) section 1). It runs Klipper's real `itersolve` and `stepcompress`, so
  the firmware sees the same step timing it gets on the printer. Most gain changes were tried
  there first.
- **Bench rules**, for us: someone at the printer for every move; the bed lowered well below
  the head before any X/Y motion; no Z homing or probing when the nozzle can reach the bed; a
  bench config with low `max_velocity` and `max_accel`; the MCU reset between runs so each run
  starts from the same state.

## 2. Know what voltage your drive really makes

The supply voltage is not the voltage across the winding. Dead time, bootstrap refresh and
current-sense windows eat into it. On the Creator 5, 24 V in gives at most 21.6 V. Stage C was
given the supply voltage until 2026-12-12, so it asked for voltage the drive couldn't make.
Give the firmware the real figure (`vlimit_mv` in the board description).

That voltage sets the **open-loop speed limit**. With the current on the rotor's d axis, the
back-EMF and the inductive drop add on one axis:

    V ≥ ω · (ke + p · L · i) + R · i        (ω mechanical, rad/s; p pole pairs)

At 1.2 A: 0.1729 + 50 × 0.0026 × 1.2 = 0.329 V·s/rad, so 24 V runs out at about 73 rad/s,
11.6 rev/s or 465 mm/s motor speed. Past that point the current loop loses control and the
phase current overshoots (2.5 A peaks with 1.2 A set, before the limit was added).

What we do about it:
- Never ask for more current than about 85 % of the voltage can hold at the commanded speed.
  Clamp the PI integrators there so they cannot wind up. Count the periods where this
  happens and report them to the host.
- Cap Klipper's `max_velocity` in config: 90 % of the top motor speed, divided by √2 on CoreXY.
  On CoreXY a diagonal toolhead move runs one motor at √2 times the toolhead speed.
  Klipper refuses a higher value unless the motors run closed loop (our host module checks
  this at config time; [klipper.md](klipper.md#speed-cap-until-closed-loop)).
- Closed loop moves the back-EMF onto q. That is what makes stock speeds (600 mm/s) reachable
  on the same voltage.

## 3. Motor constants: start from the datasheet, then measure

You need R, L, ke (= the torque constant in SI units) and the pole pairs. Datasheet values are
fine for open loop. The closed loop's observer needs them close, because its errors read as a
load angle.

- **Identification at rest** ([stagec.md](stagec.md) section 2, item 8; `MOTOR_IDENTIFY`):
  d current at the commanded angle (the rotor stays put) at two levels gives R and the
  dead-time loss. A square wave on the d voltage gives L. Use the square wave's sign as an
  instrumental variable, so current-sense noise doesn't bias L. Refuse results far from the
  configured values.
- **Repeat it, and at several rest positions.** Our R came out 1.785 and 1.802 Ω on two runs,
  1.786 on a third; the datasheet says 1.7. Repeating in place only shows the measurement is
  repeatable. On a hybrid stepper the rotor's teeth and the holding current's saturation make
  each phase's inductance depend on where the rotor rests: our Y read 2.69 to 3.51 mH over one
  electrical turn, the same each time at each spot ([stagec.md](stagec.md) section 6).
- **Don't let one rest position set the model.** Identified where homing happened to leave
  the rotor, our Y motor fell back at 600 mm/s on every run; the same moves with fixed values
  (R, L and the dead-time loss from a good spot) ran clean. We configure the values and use
  identification as a report, printed next to them. The L that works best at speed was below
  the turn average at rest: check it on moves (load angle against L at your top speed).
- **Debug builds that pin it down** (the diffs we used): report each phase's L and the q
  axis's next to the d axis's, by alternating the injection axis per identification; take L,
  then R and the loss too, from the config instead of the measurement. One changes the
  measurement, the other what the controller uses: each answers one question.
- **Check ke at speed.** Back-EMF learning at cruise moved our ke from 0.1729 to about 0.22
  on every run (section 8), sometimes to the estimator's +30 % limit. We now configure 0.22.
  Whether that is the motor's real ke or another error the estimate absorbs is still open.

## 4. Current sensing: the settle window and the offset

Most of our open-loop vibration came from how the current was sampled, not from the control
math.

- **Settle time.** A sample taken too soon after a bridge switches reads ringing, not current.
  Z on the Creator 5 sounded like a saw wave until the settle time was raised from 450 to 600
  timer ticks (the shortest window from 600 to 750). After that, Z ran as quietly as on stock.
  Open loop sits at the shortest window near zero volts, so a bad reading there is
  what the current loop chases. `MOTOR_PROBE` at the voltage of that window shows it: one of
  our phases read 25 % of V/R there. Find the minimum on
  your board with a scope or by sweeping the window and watching the accelerometer.
- **Offset while switching.** The sense reads differently with the bridge switching than with
  it off: +72 mA and +81 mA on our two phases. The loop then pushes a real DC current of the
  same size the other way. That makes a ripple at 1× the electrical frequency, 5,000–11,000
  mm/s² on our toolhead against stock's 220–450.
  The fix: over every steady-speed electrical turn, the phase voltage of a symmetric drive
  averages to zero, so its mean is R times the DC error; move the offset against it. Count
  only turns at a steady speed (±5 %), or acceleration teaches a wrong offset. Details:
  [stepglue.md](stepglue.md) section 4.
- **Don't close the loop before the offset is learned.** An unknown offset reads as a current,
  and the closed loop turns it into a false stall.

## 5. Timing: the control loop and the step path

The control interrupt (20 kHz) runs above Klipper's timer interrupt, which handles the
(virtual) step pins. Every step has to reach the motor code on time.

**The fault that took longest to find:** "Motor steps too close" (two steps under 4 µs apart)
on every start, at only 60 mm/s, after a change to code that wasn't on the step path at all. It
was **code layout and the instruction cache**. Moving code around changed which hot functions
shared cache lines, and the step interrupt sometimes ran late enough that two steps arrived
together.

How we proved it, and how to check yours:
1. Flash the last good image: clean (2 of 2 runs).
2. Build the **old** code with 536 bytes of padding added in front of the hot code: faulted 2 of 2.
   The code is unchanged and the fault follows the layout.
3. Build the **new** code with its own layout disturbed another way: faulted 2 of 2.
4. Run the step path and motor control from tightly coupled memory (ITCM on the M7: no cache,
   one-cycle fetch): the new code, A and B all clean, 2 of 2 each.

What we run now (MCU patch 0021): the step path (`stepper_event*`, `stepper_load_next`), the
timer dispatch, the SysTick handler, the GPIO write/toggle and all motor-control objects are
placed in a `.itcm` section. The reset handler zeroes the ITCM first (it has ECC) and the
start-up code copies the section in from flash. That is 27 KiB of our 64 KiB.

Rules we'd follow from day one on a cached MCU:
- Put the control loop and the step path in TCM (or locked cache) from the start, not after a
  fault shows up.
- Report the longest control interrupt (`loop_ticks` in `motor_query`) on every bench run.
- When a timing fault appears or disappears with an unrelated change, test layout first: add
  padding and see if the fault moves.
- Find the GPIO file your chip actually uses. Ours uses `stm32h7_gpio.c`, not `gpio.c`; the
  first attempt marked the wrong one and the toggle stayed in flash.

**The same fault again, at 600 mm/s (2026-12-12), and this time it wasn't layout.** At
600 mm/s and 3,500 mm/s² or more, with 16 microsteps, "Motor steps too close" came back on every
run. 8 microsteps hid it but cost 35-40 % more vibration. A debug build recorded, for every
step, how late it ran against its scheduled time, and where the control interrupt was:
- The control interrupt took 21.3-22.4 µs (the current sense's DMA wait included), at a higher
  priority than Klipper's step timer.
- In every close pair, the interrupt had started within 1.6 µs of the first step's scheduled
  time; that step ran about 21 µs late, and the next one, due 24 µs after it, ran 0.2 µs behind
  it.
- About 7,000 such pairs per motor in one run (4 % of the steps); 37 % of all steps ran more
  than 2 µs late.

The step code stamped each step when it ran, so every late step also went into the path at the
wrong time. The fix (MCU patch 0023 and the glue): Klipper's `stepper_event()` records the step's
scheduled time, and the glue stamps the step with it. A late step then costs nothing, and the
"too close" check compares scheduled times, which still catches a real step/unstep
misconfiguration. Two things to carry over:
- A step can now be due before a control sample but arrive after it. The path must not read
  that as a stop: ours allows 10 µs (`STEP_LATE_US`) before it does. Without the allowance the
  simulation failed from 800 mm/s.
- Making the interrupt faster only makes the problem rarer: at a higher step rate it comes back.
  Timestamp at the source.

## 6. Open loop first, and get it as good as stock

Closed loop builds on open loop: the handover starts from it, and it is the fallback. On the
Creator 5, open loop is SimpleFOC's `angle_openloop` with `foc_current`. The feed-forward of
R·i, the inductive drop and the back-EMF is applied by us, not by SimpleFOC's cross-coupling
terms.

- **Ripple compensation.** Hybrid steppers have detent and phase mismatch at 2× and 4× the
  electrical frequency (1× and 3× come from sensing errors). We add Σ c_k cos(kθ) + s_k sin(kθ),
  k = 1 to 4, to the commanded angle, per motor. `MOTOR_RIPPLE_CALIBRATE` solves the terms from
  coherent accelerometer captures, with a schedule by speed and direction
  ([stepglue.md](stepglue.md) section 12). The 1× error changes with speed, so a single
  constant overshoots at other speeds.
- **Bench criterion:** band RMS at 1×–4× and total RMS per speed, against stock's on the same
  moves. We moved on when the total was at or below stock's from 80 mm/s up.

## 7. Closed loop: handover, gains and the belt

Our closed loop is a hybrid: open loop at low speed, sensorless FOC above it, blended
([stagec.md](stagec.md) section 2). The parts that needed tuning on the printer:

- **Handover thresholds.** Up at 2.5 rev/s (100 mm/s on a 40 mm pulley) with the observer
  confident for 2 ms; down at 2.0 rev/s (1.5 fell back braking from 600 mm/s). A 10 ms blend each way. Below that speed the observer
  has too little back-EMF to work with.
- **Lag fade.** When the loop closes, open loop's load angle (61° at 30,000 mm/s²) is taken as
  a position offset and faded out over 40 ms. Pulling it in at once overshot the other way and
  tripped the stall check.
- **Velocity gains and the belt.** Gains tuned on a rigid model (0.2 A·s/rad, 20 A/rad) were
  four to five times too stiff on the printer. Above the belt's resonance the loop sees only
  the rotor's inertia, about a fifth of the total. It rang at about 470 Hz and kept switching
  in and out of closed loop. We now run 0.05 and 5. Put the belt in the simulation
  (`STAGEC_BELT_KB=<N·m/rad>`) and tune there first. The ringing shows as a narrow peak in the
  accelerometer spectrum and as fallback counts.
- **Fallback with backoff.** Each loss of tracking doubles the wait before the next handover
  (20 ms up to 0.64 s). A motor the observer can't follow then stays in open loop instead of
  switching every 20 ms. Fallback counts are the main health signal; see section 9.

## 8. R and the dead-time loss: check that the fit is well posed

Our firmware fits R and the dead-time loss from voltage and current, v = R·i + v_dt·g (g the
dead time's projection on the current): at rest by identification (`MOTOR_IDENTIFY`, two current
levels), and optionally online at low speed. It also learns ke (flux linkage) at cruise. Every
fallback on our bench followed a bad R / dead-time pair, whichever of the two produced it:

| X motor, hybrid | R / dead-time / ke | Fallbacks at 120 / 140 / 160 / 200 mm/s |
|---|---|---|
| All learning on (3 runs) | 1.54–1.56 Ω / 0.29–0.30 V / 0.205–0.209 | 5–6 of 6 at nearly every speed |
| R learning off, identification good (3 runs) | 1.78–1.80 Ω / 0.11 V / 0.2248 | 0 / 0 / 0 / 0 |
| R learning off, identification bad (1 run) | 1.30 Ω / 0.44 V / 0.207–0.212 | 5 / 6 / 4 / 6 |
| All learning off (1 run) | 1.79 Ω / 0.11 V / 0.1729 | 1 / 4 / 3 / 4 |

The two values trade against each other: R low goes with the dead-time loss high, so the
voltage at the two currents fitted still matches, but the observer, which needs the voltage at
every current, does not. Turning online learning off only moved the problem to identification,
which gave 1.30 Ω on one run and 1.78 Ω on the next on the same motor. The largest load angle
stayed under the 60° fallback threshold in these runs, so the fallbacks were the observer
losing confidence. With good values, ke learning helped (0 fallbacks against 1–4 with ke
fixed); it always went to its +30 % limit, which is unexplained (section 3).

**The cause on our board: the drive, not the fit.** Logging the raw voltage and current means
the fit uses, at ten rest angles over one electrical turn, showed that a phase with negative
current measured R correctly (1.69–1.86 Ω between the two levels) at every angle, and a phase
with positive current 30 % low (1.23–1.52 Ω), on both phases. Our drive's forward window is
never shorter than 2.5 µs (about 1.2 V), so the current can be sampled in it: a negative
voltage, or a positive one under 1.2 V, is two pulses a period (the minimum forward window and
a reverse window), a positive one above 1.2 V a single forward pulse. Identification's positive
phases sat across that boundary (0.7–1.1 V at the low level, 1.1–1.7 V at the high one), so the
voltage lost to switching changed between the two levels (245 mV more than R·i at 471 mA, 2 mV
at 942 mA, on one phase), and the fit read that as a lower R and a higher dead-time loss. We
changed the drive to two pulses at every voltage (MCU patch 0022): the identification then
read 1.60–1.79 Ω over the turn, and the closed loop held. Open-loop vibration dropped too (the
1× band at 60 mm/s from about 1,150 to 500 mm/s²), so a polarity-dependent drive error is
worth suspecting when 1× ripple won't go away. With the drive fixed, online R learning still
drifted (1.72 to 1.38 Ω in one sweep), so it stays off; R comes from identification.

**ke.** The back-EMF estimate always settled near 0.22 V·s/rad, 27 % above the datasheet's
0.1729, on both motors. Starting from the datasheet value, both-motor sweeps at 200 mm/s fell
back 4–7 times before the estimate caught up; configured at 0.22, there were 0 fallbacks at
200–300 mm/s on two runs and the largest load angle fell from 33–40° to 17–18°. If your
estimator consistently settles somewhere, configure that value.

What we'd do from the start:
- **Repeat identification** many times at rest before trusting it, and look at the scatter of
  each value, not one result. A fit with two unknowns from two current levels has no check
  on itself; fit more levels and look at the residual.
- **Log the raw numbers behind every fit**, per phase and per current direction. A drive whose
  output differs between modes or polarities shows up there and nowhere else.
- Bring the closed loop up with **all online estimators off**, then turn on **one at a time**
  and run the same bench sweep after each.
- **Print the estimated values** in every status report (ours: `R ... ohm, L ... mH, ke ...,
  dead-time loss ... V`). A value at its limit, or two values moving in opposite directions,
  is a finding to investigate before tuning anything else.

## 9. Field weakening: work out when it is active

Field weakening adds a negative d current so the voltage at speed fits in what the drive makes:
vd = R·id − ωL·iq, vq = R·iq + ωL·id + ωψ, with ψ = ke / p. What matters is ψ/L, the d current
that would cancel the back-EMF completely: 0.1729 / 50 / 0.0026 ≈ 1.33 A on our motor, close
to the run current. That is why field weakening is so effective here. In simulation, at 849
mm/s and 30,000 mm/s², it cut the voltage needed from about 29 V to 18.4 V.

The lesson is about debugging, not the formula. After one clean run with field weakening off,
we first blamed it for the fallbacks. The calculation shows our controller asks for no d current below
about 500 mm/s at these currents, so it could not affect a 120–200 mm/s bench. An image with
everything off still fell back, which proved it. **Calculate where a feature is active before
blaming it, and never trust one clean run.**

## 10. The bench procedure we use

1. Lower the bed, home X/Y, reset the main board (`accstart.sh` on our bench), start a bench
   Klipper with the image's config.
2. Warm up, then sweep: X 30↔180 mm at 60, 80, 100, 120, 140, 160, 200 mm/s. Then, with both
   motors hybrid, 200 / 250 / 300 mm/s on 80↔230.
3. After each speed, log from the status: handovers, fallbacks, stalls, the largest load angle,
   the learned constants, `loop_ticks`. Record the accelerometer during each move.
4. Vibration metric: high-passed acceleration, RMS over 20 ms windows during the cruise. Use
   the same metric for stock's captures.
5. Run every image **at least twice**. One run proves nothing: the "no field weakening" image
   was clean once by chance.
6. Finish by flashing the known-good image back and checking that Klipper reports ready.

**Bisecting a regression.** Build one image per feature with only that feature off (ours:
no field weakening, no lag fade, no feed-forward advance, all three off) plus a control with
everything on, and run them all on the same sweep. If every variant fails like the control,
none of those features is the cause. Then bisect the next layer (here, the estimators).
Name images by what they change (`v-noR.bin`, `v-nolearn.bin`) and keep them, so any result can
be rerun.

**Raising the limits.** Once the hybrid holds at the bench limits, raise one limit per step and
check the results before the next: current first (1.8 A at low speed), then speed (300 → 400 →
500 → 600 mm/s), then acceleration (2,000 → 5,000 → 10,000 → 20,000 → 30,000 mm/s²). Stop at the
first fallback, shutdown or unusual sound, and find its cause before going on.

## 11. Checklist for a new printer

- [ ] Real winding voltage measured, `vlimit_mv` set, open-loop speed cap computed and enforced in config
- [ ] Motor constants identified at rest, repeated, compared with the datasheet
- [ ] Current-sense settle window swept; offset learning on; 1× ripple near stock's
- [ ] Control loop and step path in TCM; longest control interrupt reported and well under one period
- [ ] Open-loop ripple calibrated; vibration at or below stock's on the same moves
- [ ] Simulation includes the belt; velocity gains tuned on it, then checked for ringing on the printer
- [ ] Identification repeated at rest and at several rotor angles; raw fit data checked per phase and current direction
- [ ] Motor values fixed in the config and checked at top speed (load angle against L); identification kept as a report
- [ ] Fallbacks read with their reason, speed and acceleration (the fallback record), not only counted
- [ ] Handovers counted against the moves that passed the handover speed; a missing one read with
      what held it back (the missed-handover record); re-closes mid-blend counted, and a
      reversal that dropped fully to open loop read with what held its re-close back (the
      dropped-re-close record)
- [ ] Closed loop up with online estimators off; each turned on alone and benched
- [ ] Every image run at least twice; known-good image flashed back after each session
- [ ] Limits raised one at a time, stopping at the first fallback
