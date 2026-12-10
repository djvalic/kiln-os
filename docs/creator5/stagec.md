<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Stage C: sensorless closed loop for the Creator 5 main board (simulation)

Stage C of [mainboard-firmware.md](mainboard-firmware.md): the X, Y and Z hybrid steppers driven
by field-oriented control on an observer's rotor angle, as stock's firmware does (stock is
closed-loop sensorless, with stall flags on PJ3/7/11: mainboard-firmware.md, 2.2). Built as a
hybrid with stage B's open loop ([stepglue.md](stepglue.md)): open loop at rest and at low speed,
closed loop above a crossover speed and from the first step of a move that starts from rest,
blended both ways. Klipper's steps stay the reference in both modes.

**State: host simulation and Cortex-M7 build only.** Nothing here has run on a GD32H7 or a motor.
Every number below is from the motor model of [simplefoc.md](simplefoc.md) section 5 (stock X/Y
values, 24 V, 20 kHz, current sense noise and quantization, dead time, the PWM one period late),
which has no saliency, no magnetic saturation and a known load. The bench and the printer decide
(section 9).

Run it: `tools/test_creator5_stagec.sh [csv dir]` (SimpleFOC fetched and patched as for
[simplefoc.md](simplefoc.md); Klipper's own step streams when `tools/test_creator5_stepglue.sh`
has made its Klipper checkout, or `KLIPPER_SRC=`). `STAGEC_TUNE="key=value,..."` overrides the
tunables of `stagec_default_config()` for a run by hand (names as in `struct stagec_config`).

## 1. Files

| Path | What | License |
|---|---|---|
| `klipper/creator5/motor/stagec/stagec.h`, `stagec.c` | The hybrid: tracker, load angle, supervisor (handover, fallback, stall), the blended current set point and feed-forward, the estimators and the identification. Plain C | GPLv3 (ours) |
| `klipper/creator5/motor/stagec/stagec_foc.h`, `stagec_foc.cpp` | Its SimpleFOC side: per channel a `StepperMotor` in torque mode with `foc_current` on a frame stage C chooses, and SimpleFOC's MXLEMMING observer on the same motor; objects in zeroed static memory, no blocking call, fixed sample times | GPLv3 (ours) |
| `klipper/creator5/motor/stepglue/stepglue.c`, `stepglue.h` | The hook: `STEPGLUE_MODE_HYBRID` (3) and `STEPGLUE_FAULT_STALL`, everything else behind `#if STEPGLUE_STAGEC` (section 8) | GPLv3 (ours) |
| `klipper/mcu-deps/simplefoc/patches/Arduino-FOC-drivers/0003`, `0004` | MXLEMMING: fixed sample time; nonlinear flux correction (section 3) | **MIT** (SimpleFOC's) |
| `klipper/creator5/motor/sim/stagec_sim.cpp` | The simulation (sections 4-7), the hardware interface as `stepglue_sim.cpp` provides it | GPLv3 (ours) |
| `klipper/creator5/motor/m7/Makefile` (`stagec.elf`), `stepglue_m7.c`, `count_cycles.py` | The M7 build with stage C, its cost count (hybrid in open and in closed loop) | GPLv3 (ours) |
| `tools/test_creator5_stagec.sh` | Builds and checks all of it | GPLv3 (ours) |

Nothing of SimpleFOC is in these files. What stage C changes in SimpleFOC is the two MIT patches;
the hybrid, its estimators and its supervisor are our own code, written from the papers cited
and from textbook control. No code from Flashforge's `mclib`, OpenCreator's `c5_mclib.c`,
Klipper4FlashForge, VESC or MESC.

## 2. How it works

Every control period (20 kHz, the glue's control interrupt), for a channel in mode 3:

1. **Observer.** SimpleFOC's MXLEMMING flux observer (David Molony's design from MESC, ported to
   SimpleFOC; its attribution note stays in SimpleFOC's file) integrates the voltage applied
   during the last period less the resistive and inductive drops and the dead-time loss
   (Kiln's Arduino-FOC 0002 / drivers 0002), at the fixed sample time (drivers 0003), with the
   nonlinear flux correction of Lee, Hong, Nam, Ortega, Praly and Astolfi (drivers 0004).
2. **Tracker.** A second-order PLL (1.5 kHz) on the observer's electrical angle gives a smoothed
   angle and the speed.
3. **Load angle.** The commanded electrical angle (the glue's rebuilt step position, taken back
   from its +75 µs lead to the sampling instant) minus the tracker's: the electrical angle is all
   the observer gives, and the step position supplies the turns, so the load angle is wrapped to
   ±half an electrical turn (±2 full steps). The closed loop drives it to zero; it never has a
   position of its own. A lost step is a load angle that crosses the stall threshold.
4. **Supervisor** (states open, to closed, closed, to open, identify):
   - **Up**: commanded speed (filtered over 2 ms; the glue's own speed jitters by a quarter
     between steps at low step rates) above 2.5 rev/s (100 mm/s on the 40 mm pulley) with the
     observer confident for 2 ms, **or** a move starting from rest: at rest in open loop the rotor
     sits at the commanded angle, so after 20 ms at rest the observer and the tracker are set to
     it, and for the next 20 ms of movement ("primed") the closed loop takes over at once,
     whatever the speed. That puts the whole acceleration of a print move in closed loop: open
     loop's load angle under 20,000 mm/s² reaches 72 electrical degrees with ringing (the 160 µm
     of stage B).
   - **Down**: below 1.5 rev/s (60 mm/s) once the priming has run out.
   - **Blend**: 10 ms each way (1 ms from rest, where open loop makes no torque). The current
     vector is (1 − α) · open loop's (run current at the commanded angle, cut to what the bus
     holds at speed as in stage B) + α · closed loop's (q current on the tracker's angle), in a
     frame that slides from the commanded angle to the tracker's with α. Entering, the velocity
     loop's integrator starts at the q share of open loop's vector on the tracker's axis
     (bumpless).
   - **Confidence**: the flux estimate's length within 30 % of the flux linkage, the tracker within
     30° of the observer, the tracker's speed within 30 % (+0.2 rev/s) of the commanded speed
     (not while primed: the rotor only starts to follow).
   - **Loss of tracking** (fallback to open loop, 1 ms blend, no new handover for 20 ms): the
     observer not confident for 0.5 ms, or, once fully closed, the load angle above 60° for
     0.5 ms. During the blend into closed loop a large load angle is not a loss: open loop may
     hand over far behind, and closing the loop is what brings the rotor back.
   - **Stall**: the load angle above 75° (5/6 of a full step) for 0.5 ms with the commanded speed
     above 1 rev/s and the flux length right, in any state. Latched; reported in the status and,
     with `stall_fault` (the default), a glue fault: every channel off, Klipper shutdown
     ("Motor control fault" until stepglue_klipper.c has its message, section 8).
5. **Closed loop.** Velocity set point = commanded speed (0.5 ms filter) + 250/s × the load angle
   (as a mechanical angle); q current = PI (0.2 A·s/rad, 20 A/rad) on its error against the
   tracker's speed (0.5 ms filter), limited to the run current. No acceleration feed-forward (it
   would need the moving mass).
6. **Current loop**: SimpleFOC's `foc_current` in torque mode, tuned to 1 kHz, its "sensor" the
   blended frame; the feed-forward R·i, the inductive drop of a vector turning at the commanded
   speed and the back-EMF on the frame's q axis (stage B's feed-forward is the same in the
   commanded frame), at most 90 % of the bus, the PIs getting what is left (as the glue does).
7. **Estimators** (on by default):
   - R and the dead-time loss **at rest and below 0.1 rev/s** in open loop: the voltage along the
     current, v = R·i + v_dt·g (g the dead time's projection on the current), weighted least
     squares over about 2 s with a 1 % pull towards the values in use. Run and hold current and
     the turning current angle separate the two.
   - The flux linkage **at cruise** above 2.5 rev/s (closed loop, or open loop after the
     identification measured L): the back-EMF's length from the voltage equation in a turning
     frame, |v − R i − L di/dt − dead time| / ω, filtered over 5 ms, then followed with 0.1 s.
     Independent of the rotor angle, so the observer's errors don't feed back into it.
   - Bounds: R 0.5-2× and the flux linkage ±30 % of the configured values.
8. **Identification** (on request, at rest, 0.38 s): d current at the commanded angle (the
   rotor stays where it is) at 40 % and 80 % of the run current, 0.1 s to settle and 50 ms
   averaged each: R from the difference (per phase, weighted), the dead-time loss from what is
   left. Then a ±3 V square wave at 2.5 kHz on the d voltage at 80 %: L by an instrumental
   variable (the square wave's sign as the instrument, so sense noise doesn't bias it), only on
   phases whose current stays clear of zero. Results outside a third to three times the
   configured values are refused. All through SimpleFOC's current loop; the current sense
   gain cancels out (R and L come out divided by it, which is what the observer needs).

## 3. MIT patches to SimpleFOC (Arduino-FOC-drivers)

| # | Change | Result in the model |
|---|---|---|
| `0003` | MXLEMMING: `Ts`, a fixed sample time (no `_micros()` read and division per update; 0 keeps the measured time) | The same angle; on the MCU no timer read and no dependence on interrupt latency |
| `0004` | MXLEMMING: `flux_gain` (1/s, 0 = off), the nonlinear correction of Lee, Hong, Nam, Ortega, Praly, Astolfi (IEEE Trans. Power Electron. 25(2), 2010), written from the paper | Small but real, with fixed parameters: flux linkage 10 % off 1.7 against 3.7 electrical degrees rms; 50 mA sense offset no fallback against five; dead time half the compensated value no fallback against two. Exact parameters the same. 300/s used; 1000 is too much at 20 kHz |

Both apply after Kiln's earlier patches, keep the observer's defaults (old behavior when unset)
and David Molony's note, and are to be offered upstream with the earlier ones
([simplefoc.md](simplefoc.md), section 6). The simplefoc_sim and stepglue_sim results are
unchanged with them (they leave both off).

## 4. Results: following the step stream

Klipper's step streams (`itersolve` + `stepcompress`) of the stage B moves
([stepglue.md](stepglue.md), section 8), run 1.2 A, hold 0.6 A; error of the rotor against the
commanded path, rms / max µm; the stage B angle loop runs on the model's rotor angle, a sensor the
printer doesn't have:

| Move | Open loop (stage B) | Angle loop on a sensor | **Hybrid (stage C)** | Hybrid closed | Observer error above the crossover (el. °, rms / max) | Largest load angle |
|---|---|---|---|---|---|---|
| fast, 500 mm/s, 20,000 mm/s² | 44.2 / 163 | 16.0 / 54 | **14.4 / 48** | 49 % of the time | 0.7 / 2.5 | 27° |
| medium, 150 mm/s, 5,000 | 12.2 / 55 | 3.8 / 18 | **3.8 / 21** | 72 % | 0.6 / 3.4 | 7° |
| slow, 5 mm/s | 12.5 / 28 | 5.3 / 12 | **12.1 / 31** | 4 % (primed starts) | - | - |
| reversal | 14.9 / 55 | 6.0 / 18 | **13.0 / 46** | 5 % | - | 15° |
| hold (rest at 0.6 A) | 5.8 / 42 | 2.0 / 15 | **2.5 / 20** | 13 % | 0.7 / 2.2 | 4° |
| fast, ZV input shaper | 39.7 / 173 | 14.6 / 42 | **12.0 / 34** | 51 % | 0.7 / 2.8 | 23° |

No fault, stall or fallback; every step counted back. Peak phase current 1.50-1.52 A (the
energizing step at rest; 1.2 A set). The hybrid follows the fast moves better than the angle loop
on a real sensor (that one has no primed start and the stage B tuning), and three times better than
open loop. At low speed it is open loop, as stage B.

**Handovers** (100 mm at 150 mm/s and 1,000 mm/s², through the crossover in about 40 ms):

| | rms / max µm | Largest error change within 20 ms of a handover | Torque off what the path needs there (1 ms mean) |
|---|---|---|---|
| Blend (default) | 4.9 / 39 | 31 µm | 44 mN·m (61 elsewhere while moving) |
| Hard switch (blend 0) | 6.5 / 43 | 53 µm | 58 mN·m (64) |
| Open loop only | 10.6 / 49 | - | (61) |

The torque deviation is dominated by the detent and friction the 1 ms mean doesn't filter: no
handover bump stands out of it with the blend. The model has no saliency, so the d current that
fades out during the blend makes no torque; on a real motor it does (reluctance torque) and the
blend matters more. On the fast move the hard switch and the blend are the same (the primed start
hands over at rest).

**Torque noise**: in closed loop 9-14 mN·m rms (torque less its 1 ms mean), against 3-10 in open
loop: the velocity loop on the tracker's speed passes sense noise (10 mA rms) through. Halving the
velocity gains takes it to 14 from 17 at the cost of tracking (fast closed 29 against 20 µm rms).
A quieter velocity estimate (a mechanical model with the moving mass) is open (section 10).

## 5. Results: speed limits on 24 V

150 mm out and back at the speed, 20,000 mm/s² (stock's 30,000 where said), motor speed on the
40 mm pulley; ok = no fault, no stall, the rotor within 50 µm of the path at the end:

| Motor speed | Open loop 1.2 A | **Hybrid 1.2 A** | Open loop 1.8 A | **Hybrid 1.8 A** |
|---|---|---|---|---|
| 300 mm/s (7.5 rev/s) | ok, 21 / 168 µm | **ok, 7.5 / 47** | ok, 15 / 103 | **ok, 7.1 / 41** |
| 400 mm/s | ok, 30 / 168, current cut 68 % | **ok, 8.8 / 47** | ok, 16 / 102, cut 70 % | **ok, 8.5 / 42** |
| 500 mm/s | overcurrent (2.62 A) | **ok, 9.7 / 47** | overcurrent (2.65 A) | **ok, 9.3 / 41** |
| 600 mm/s | overcurrent | **ok, 10.4 / 48** | ok, 35 / 144, cut 61 % | **ok, 10.1 / 42** |
| 700 mm/s | ok, 60 / 167, cut 56 % | **ok, 11.0 / 47** | overcurrent | **ok, 10.7 / 41** |
| 800 mm/s | overcurrent | **ok, 13.4 / 47** | overcurrent | **ok, 13.1 / 47** |
| 850 mm/s (21.2 rev/s) | overcurrent | **ok, 17.1 / 81** | overcurrent | **ok, 16.3 / 78** |
| 900 mm/s | overcurrent | overcurrent | overcurrent | overcurrent |
| 600 mm/s, 30,000 mm/s² | overcurrent | **ok, 17.8 / 107** | overcurrent | **ok, 14.3 / 58** |
| 750 mm/s, 30,000 | overcurrent | **ok, 19.8 / 107** | overcurrent | **ok, 16.6 / 62** |
| 800 mm/s, 30,000 | overcurrent | overcurrent | overcurrent | overcurrent |

- **Closed loop removes stage B's speed cap** (238.9 mm/s at 1.8 A on 24 V, 219.5 on the
  22.08 V the board's drive makes,
  [klipper.md](klipper.md#speed-cap-until-closed-loop)): the motors follow to 850 mm/s
  (21 rev/s) at 20,000 mm/s² and 750 mm/s at 30,000, at 1.2 A and at 1.8 A alike. The limit is
  the back-EMF against the bus (0.1729 V·s/rad × 2π × 22.5 rev/s = 24.4 V at 900 mm/s), not the
  current: the run current sets the acceleration, the bus the speed. Peak phase current stays at
  what was set (1.52 A at 1.2 A, 2.24 A at 1.8 A: the energizing step at rest).
- **On CoreXY** a 45° move turns one motor √2 faster than the toolhead: 850/√2 = 601 mm/s at
  20,000 mm/s², 530 mm/s at 30,000. Stock's 600 mm/s and 30,000 mm/s² on a diagonal is past it in
  the model. A cap stays, higher: about 0.85 × V_bus / k_e motor speed (750 mm/s, 18.8 rev/s), so
  `max_velocity` ≤ 530 mm/s with stock's motors on 24 V, to be checked by stage C's host module
  as `creator5_mclib` checks stage B's.
- Past the limit the failure is the glue's overcurrent trip (the current loop loses control when
  the voltage runs out), a clean shutdown. Field weakening (negative d current at the voltage
  limit) was tried with a simple voltage feedback and made it worse in the model (overcurrent at
  800 mm/s, 1.8 A); left out.
- Open loop on these longer moves is worse than stage B's 50 mm table showed: at 1.2 A it trips
  at 500 and 600 mm/s, which the stage B speed cap keeps out of reach anyway.

## 6. Results: identification and robustness

**Identification** (true / identified / after the robustness moves below with online estimation):

| Model | R (Ω) | L (mH) | Dead time (V) | Flux linkage (V·s/rad) |
|---|---|---|---|---|
| stock | 1.700 / 1.704 / 1.706 | 2.60 / 2.60 / 2.60 | 0.24 / 0.24 / 0.23 | 0.1729 / - / 0.1728 |
| R +30 %, L −20 %, 0.36 V | 2.210 / 2.215 / 2.215 | 2.08 / 2.12 / 2.12 | 0.36 / 0.36 / 0.35 | 0.1729 / - / 0.1727 |
| R −30 %, L +20 %, 0.12 V | 1.190 / 1.193 / 1.196 | 3.12 / 3.08 / 3.08 | 0.12 / 0.12 / 0.11 | 0.1729 / - / 0.1729 |
| flux −10 % | 1.700 / 1.704 / 1.705 | 2.60 / 2.60 / 2.60 | 0.24 / 0.24 / 0.23 | 0.1556 / - / 0.1577 |
| sense gain +5 % | 1.700 / 1.623 / 1.625 | 2.60 / 2.47 / 2.47 | 0.24 / 0.24 / 0.23 | 0.1729 / - / 0.1728 |
| sense noise 30 mA | 1.700 / 1.712 / 1.704 | 2.60 / 2.59 / 2.59 | 0.24 / 0.23 / 0.23 | 0.1729 / - / 0.1730 |
| sense offset 20 mA (one phase) | 1.700 / 1.704 / 1.753 | 2.60 / 2.60 / 2.60 | 0.24 / 0.20 / 0.17 | 0.1729 / - / 0.1741 |

With the gain off, R and L come out divided by it, as they should for the observer.

**Robustness**: the model differs from what the firmware is told (the stock values and 0.24 V).
Moves: 0.6 s at rest, the fast move out and back, 30 mm at 150 mm/s / 1,000 mm/s² out and back,
2 mm at 5 mm/s out and back. Tracking rms / max µm; observer error above the crossover, electrical
degrees rms / max; f = fallbacks to open loop. No false stall and no fault in any case.

| Model | Fixed (no estimation) | Online only | **Identification + online** |
|---|---|---|---|
| exact | 10.0 / 49; 0.6 / 2.4 | 10.0 / 49; 0.6 / 2.4 | **10.1 / 49; 0.7 / 2.5** |
| R +30 % (a warm motor) | 14.5 / 91; 2.6 / 20 | 10.0 / 49; 0.7 / 2.5 | **10.0 / 48; 0.8 / 3.5** |
| R −30 % | 20.2 / 120; 8.0 / 41; f 14 | 10.1 / 49; 0.6 / 2.5 | **10.2 / 50; 0.7 / 2.6** |
| L +20 % | 11.9 / 83; 3.1 / 15 | 11.9 / 83; 3.2 / 15 | **10.1 / 50; 0.8 / 2.9** |
| L −20 % | 15.9 / 96; 9.1 / 21; f 12 | 16.1 / 100; 9.4 / 23; f 12 | **10.1 / 48; 0.6 / 2.1** |
| dead time 0.36 V | 16.3 / 110; 2.6 / 7.2 | 10.1 / 49; 0.7 / 2.8 | **10.1 / 49; 0.7 / 2.9** |
| dead time 0.12 V | 12.5 / 76; 2.2 / 6.0 | 10.0 / 49; 0.6 / 2.4 | **10.1 / 49; 0.6 / 2.4** |
| flux linkage −10 % | 11.9 / 56; 1.7 / 7.9 | 11.3 / 56; 1.0 / 7.4 | **11.3 / 56; 0.9 / 7.3** |
| sense gain +5 % on one phase | 10.4 / 49; 0.9 / 4.1 | 10.5 / 51; 0.8 / 4.2 | **10.8 / 57; 0.8 / 2.6** |
| sense offset 20 mA on one phase | 11.0 / 49; 2.1 / 9.0 | 12.8 / 78; 1.9 / 7.1 | **13.3 / 87; 2.0 / 6.9** |
| sense offset 50 mA on one phase | 14.1 / 61; 3.7 / 13 | 16.8 / 136; 3.1 / 12; f 1 | **17.8 / 151; 3.1 / 12; f 2** |
| sense noise 30 mA rms | 10.4 / 53; 2.3 / 8.1 | 10.4 / 53; 2.3 / 8.3 | **10.5 / 53; 2.3 / 7.9** |
| R +30 %, L −20 %, 0.36 V, gain +3 %, offset 30 mA | 17.6 / 123; 16 / 37; f 16 | 17.4 / 105; 12 / 25; f 16 | **15.8 / 108; 3.0 / 11; f 1** |

The identification with the dead time not told (0 V) gives the same as with it told.

What holds:
- **Resistance and dead time**: the online estimate at rest takes care of them (±30 % R, ±50 %
  dead time: the exact case's numbers). The plan's exit criterion, under 2 electrical degrees
  above the crossover with ±30 % R and ±20 % L, is met with identification + online (0.6-0.8° rms;
  the maximum is 2.1-3.5°).
- **Inductance** needs the identification (nothing online measures it); ±20 % without it costs
  3-9° and fallbacks.
- **Flux linkage**: the cruise estimate follows it to 1.4 %; most of the remaining error is from
  the moves before it has converged.
- **Current sense offsets are the weak point**: an offset is a flux error L·i_off that turns with
  the rotor (2° at 20 mA) and it confuses the estimate at rest (the dead time comes out low). The
  board layer's offset calibration has to hold the offsets to about 20 mA or better; an online
  offset estimate is open (section 10).
- **Noise**: 30 mA rms sense noise (3× the model's default) raises the observer's error to 2.3°
  rms without losing tracking.

## 7. Results: stall detection

100 mm at the speed (5,000 mm/s²), the rotor stopped dead 20 ms into the cruise, or a load torque
of 0.3 N·m (above the 0.21 N·m the 1.2 A run current makes) from then on:

| Speed | Blocked: detected after, the rotor behind by | Overloaded: detected after, behind by |
|---|---|---|
| 20 mm/s (0.5 rev/s) | not detected: below the detection's 1 rev/s | |
| 40 mm/s (1 rev/s) | 4.4 ms, 0.92 full steps | |
| 60 mm/s | 3.1 ms, 0.96 | 3.0 ms, 1.04 |
| 100 mm/s | 2.2 ms, 1.06 | |
| 200 mm/s | 1.3 ms, 1.29 | 3.5 ms, 1.05 |
| 400 mm/s | 0.9 ms, 1.79 | |
| 600 mm/s | the glue's overcurrent trip first (a dead stop at speed removes the back-EMF the feed-forward expects) | 3.6 ms, 1.03 |

Each detection is a `STEPGLUE_FAULT_STALL` with every channel off; with `stall_fault` 0 it is
only reported (status flag, count). No false stall in any other run (sections 4-6, with every
parameter error). Below 1 rev/s there is no detection: the observer has no back-EMF to see, the
same limit stock's sensorless detection has to live with (to be measured, section 9).

## 8. Merge notes (for the stage B integration)

Stage C was written while stage B went into the GD32H7 firmware; it touches only what the list
below says, and the stage B build is unchanged without `STEPGLUE_STAGEC` (the glue compiles to
the same code but for the refusal of mode 3: 8 bytes).

- **The hook** (`stepglue.c`, each block marked "Stage C hook", all under
  `#if STEPGLUE_STAGEC`): `stagec_create()` in `stepglue_set_mode()` for mode 3,
  `stagec_destroy()` in `stepglue_reset()`, `stagec_init_step()`/`stagec_ready()` in
  `stepglue_init_step()`, `stagec_enable()` in `set_energized()`, `stagec_run()` in
  `control_channel()` after the path and the run/hold current. `stepglue.h`:
  `STEPGLUE_MODE_HYBRID` (3) and `STEPGLUE_FAULT_STALL` before the counts.
- **Build**: `-DSTEPGLUE_STAGEC=1 -I.../stagec` on `stepglue.c`; `stagec.c` with the glue's C
  (Klipper's flags; nothing in it needs `STEPGLUE_VISIBLE`: no C++ calls it); `stagec_foc.cpp`
  with `stepglue_foc.cpp` into the C++ archive. `sim/Makefile` and `m7/Makefile` show both.
  `-lm` (floorf, sqrtf) is already linked for SimpleFOC.
- **In `stepglue_klipper.c`** (merged 2026-12-10, MCU patch 0016 builds it in): "Motor stall"
  for `STEPGLUE_FAULT_STALL`; `motor_stagec_config` (crossover, stall angle, time and floor,
  stall as a shutdown or not, in integers; the other tunables stay at their defaults),
  `motor_stagec_identify` and `motor_stagec_query` (state, load angle, the estimates, handovers,
  fallbacks, stalls); the constant `STEPGLUE_STAGEC`. The control path (`stagec_run()`,
  `stagec_enable()` and what they call) carries `STEPGLUE_RAM`: with LTO, the linker script's
  per-file placement doesn't reach C code. **Not yet:** `stagec_set_motor()` (the host restoring
  a saved identification) and the `motor<N>_stall` virtual input pin from `STAGEC_ST_STALLED`
  for Klipper's endstop/trsync or a `gcode_button`, as stock's PJ3/7/11 flags (it needs
  `gpio_in` on the virtual pins).
- **Board constant**: the driver's dead-time loss is the board's (gate driver, dead time, bus);
  `stagec_setup.vdt` is 0 in the hook, and the estimate at rest finds it. When the board layer
  knows it, `stepglue_board` is where it belongs.
- **Host module** (`creator5_motor.py`, merged): `mode: hybrid` with its crossover and stall
  options, the firmware check (`STEPGLUE_STAGEC`), the higher speed cap of section 5
  (0.85 × V_bus / k_e: 535 mm/s on CoreXY with stock's motors on 24 V), `MOTOR_IDENTIFY`, and
  stage C's line in `MOTOR_STATUS`. Not yet: running the identification at start and saving
  it, the stall pin.
- Seen on the way, not changed: `stepglue_set_mode()` refuses going back from mode 0 to the mode
  the channel was set up with (`mode == c->mode` compares against 0 after an off).

**M7 build** (`m7/stagec.elf`, arm-none-eabi-gcc 10.3, three motors, stand-in board, hard
float): text 26,000 bytes, bss 11,232 (the glue alone: 16,640 / 7,596): about 9.2 KiB of code
(stage C, its SimpleFOC side, the observer) and 3.6 KiB of state for three motors. Its cost per
period was not counted here (no Unicorn on this machine; `count_cycles.py` counts the hybrid in
open loop and held closed when it is there). On the host the hybrid costs 2.4-2.6× stage B's
open loop per motor; with stage B's 1,126 instructions per motor on the M7
([stepglue.md](stepglue.md), section 9) that suggests about 2,700-2,900 per motor, 20-35 % of
the period for three motors at 600 MHz: an estimate to replace with the count and then with the
DWT cycle counter on the chip. The obvious savings: one sincos per period instead of four, and
the observer's `fmodf`.

## 9. Bench comparison against stock (a plan; nothing run)

Whether Kiln's motor control is "better than stock" is decided by measurement, the same test on
the same printer with each firmware, stock first. Stock is closed-loop sensorless FOC with its own
tuning; its parameters come from stock's `[mclib stepper_*]` config. Each test logs the date, the
firmware (stock version, or Kiln commit and `motor_status`), room temperature, run and hold
currents (the same in both), and the raw data.

| Metric | How, on the printer | Stock | Kiln |
|---|---|---|---|
| **Tracking error at speed** | The toolhead's LIS2DW accelerometer (on both firmwares; Klipper's `ACCELEROMETER_MEASURE`) during a fixed move set: 50/150 mm moves at 50, 150, 300, 500, 600 mm/s and 5,000, 20,000, 30,000 mm/s², along X, Y and 45°. Integrate twice against the commanded path (from Klipper's `motion_report` dump) after removing the drift (rest before and after each move): error at the end of acceleration and decel, and the ringing after a stop, in µm. Second method, absolute: the level board's eddy probe over a sharp step edge fixed on the bed, crossed at each speed, 20 times each way; the edge's apparent position against the commanded crossing time is the lag at that speed (resolution about v / sample rate, averaged) | as is | stage B, then C |
| **Lost steps / max reliable speed** | `G28 X Y` and `GET_POSITION` (the steppers' MCU counts at the switches), then 1 hour of random moves at a given speed and acceleration (one generated G-code file for both), then `G28 X Y` and `GET_POSITION` again: the difference of the MCU counts is the steps lost, after subtracting the switches' own repeatability (10 homings without moves first). Raise the speed in steps (300 to 800 mm/s, also on 45°) until more than one full step is lost; the last passing speed is the max reliable speed | as is | B, C |
| **Current ripple / noise** | A current probe (or the shunt amplifier's test point, if M1 finds one) on one phase of X, at rest (hold), at 50, 150, 300 mm/s cruise: rms of the current less its fundamental, spectrum; plus sound: a microphone 30 cm from the printer, A-weighted level and spectrum at the same speeds, and the toolhead accelerometer's spectrum at cruise (Kiln: the `torque noise` of section 4 is the model's version) | as is | B, C |
| **Motor temperature at hold** | Thermocouples taped to the X, Y, Z motor cases; 30 min at rest energized (hold current as configured), then 30 min of a print-like move pattern; case temperature rise above room, steady state. Same currents in both; Kiln's closed loop at cruise uses only the q current the load needs, open loop always the run current | as is | B, C |
| **Stall detection latency** | A carriage stopped by hand (gloved, low run current, 0.6 A) or a padded stop bolted in the path at known positions, at 60, 100, 200, 400 mm/s: time from contact (the accelerometer's spike) to the stall report (stock: its PJ3/7/11 flag through Klipper; Kiln: `STEPGLUE_FAULT_STALL` or the stall pin), and the position lost (re-home and compare). Also the lowest speed at which each firmware detects at all, and false reports over 10 hours of printing | as is | C |
| **Print result** | The same models (a calibration cube, a ringing tower, a 600 mm/s speed benchmark at stock's limits): dimensions with calipers, ringing amplitude, layer shift (yes/no) | as is | B, C |

Bench first (stage B's exit criteria), the printer after; the stall test only with a current limit
and the stock way back armed. "Better than stock" per metric: Kiln's value with its 95 % range
(n ≥ 5 runs) not worse than stock's, and better on at least tracking at 300-600 mm/s, max reliable
speed or temperature, with no metric worse.

## 10. Open questions

1. **The model's limits**: no saliency (a hybrid stepper has some: the d current faded out in the
   blend makes reluctance torque), no saturation (L falls with current; the identification
   measures it at 80 % of run current only), detent and friction as constants. The bench decides
   how much of sections 4-7 carries over.
2. **Current sense offsets** (section 6): an online offset estimate (the mean of the measured
   current at rest against the set point, or with the bridge briefly off), or the board layer's
   calibration good to 20 mA.
3. **Torque noise in closed loop** (section 4): a velocity estimate from a mechanical model needs
   the moving mass, which could be identified from the q current during accelerations; then the
   velocity gains can come down.
4. **Speed cap for stage C** (section 5): 530 mm/s on CoreXY with stock's motors on 24 V, to be
   confirmed on the bench; whether stock goes past it (it claims 600 mm/s, 30,000 mm/s²) and how
   (field weakening?) is a measurement to make, not to copy.
5. **Stall detection below 1 rev/s**: none (no back-EMF). High-frequency injection at standstill
   would give it, at the cost of noise, and needs a patent check before anything is written.
6. **The cost on the M7** (section 8): count, then measure; if three motors don't fit with margin,
   the motion loops at 5 kHz (as simplefoc.md section 7) and one sincos per period.
7. **Primed starts fail on the printer** (2026-12-10, X at 1.2 A, 2 mm moves at 5 mm/s after
   `MOTOR_IDENTIFY`): 11 handovers and 10 fallbacks in 10 moves (the model: 4 %), the peak
   current 1.42 A against the 1.2 A run current, and the motor squeaked. With the primed start
   off (`primed_time: 0`, now the host's default) the same test had no handovers, a 1.21 A peak,
   and was quieter. On the chip: the longest control period 13.5 µs of 50 with X in hybrid and Y
   in open loop; the identification gave R 1.61 Ω and L 3.27 mH twice (configured 1.7, 2.6).
   Primed starts rely on the rotor sitting at the commanded angle at rest; a carriage pushed by
   hand while energized, or a large detent offset at hold current, breaks that for the next move
   until the observer sees back-EMF. The confidence check catches it only through the flux length.
8. **Z** (2.4:1 gear, 1.3 A) was not simulated; its speeds are far below the crossover, so it runs
   open loop except for primed starts.
