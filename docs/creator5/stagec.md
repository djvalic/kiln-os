<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Stage C: sensorless closed loop for the Creator 5 main board (simulation)

Stage C of [mainboard-firmware.md](mainboard-firmware.md): the X, Y and Z hybrid steppers driven
by field-oriented control on an observer's rotor angle, as stock's firmware does (stock is
closed-loop sensorless, with stall flags on PJ3/7/11: mainboard-firmware.md, 2.2). Built as a
hybrid with stage B's open loop ([stepglue.md](stepglue.md)): open loop at rest and at low speed,
closed loop above a crossover speed once the current sense's offset is known, blended both
ways. Klipper's steps stay the reference in both modes.

**State: simulation, and first runs on the printer's X motor** (section 10, items 7 and 9: the
primed start, the gains). Sections 4-7 are from the motor model of [simplefoc.md](simplefoc.md)
section 5 (stock X/Y values, 24 V, 20 kHz, current sense noise and quantization, dead time, the
PWM one period late), which has no saliency, no magnetic saturation and a known load, rigid unless
said (the belt experiment, section 4). The bench comparison against stock (section 9) is not run.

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
     observer confident for 2 ms, and the current sense's offset known (the glue's offset
     learning has a time constant's worth of turns, or the offset was set:
     [stepglue.md](stepglue.md), section 4). Before that the hybrid is open loop: an unknown
     offset reads as a current, and the closed loop turns it into real DC current and a false
     stall (section 6).
   - **Primed start** (`primed_time`, off by default): a move starting from rest closes the loop
     at once, whatever the speed: at rest in open loop the rotor sits at the commanded angle, so
     after 20 ms at rest the observer and the tracker are set to it, and for the next
     `primed_time` of movement the closed loop takes over. It failed on the printer (section 10,
     item 7); the simulation reports it (section P) but no longer checks it.
   - **Down**: below 2.0 rev/s (80 mm/s) once any priming has run out (1.5 until 2026-12-12:
     braking from 600 mm/s on the printer, Y fell back at 62 mm/s, the tracker's speed off the
     commanded; 2.0 ran clean).
   - **Blend**: 10 ms each way (1 ms from rest, where open loop makes no torque). The current
     vector is (1 − α) · open loop's (run current at the commanded angle, cut to what the bus
     holds at speed as in stage B) + α · closed loop's (q current on the tracker's angle), in a
     frame that slides from the commanded angle to the tracker's with α. Entering, the velocity
     loop's integrator starts at the q share of open loop's vector on the tracker's axis, less
     the acceleration feed-forward (bumpless).
   - **Confidence**: the flux estimate's length within 30 % of the flux linkage, the tracker within
     30° of the observer, the tracker's speed within 30 % (+0.2 rev/s) of the commanded speed
     (not while primed: the rotor only starts to follow). Both speeds go through the same
     0.5 ms filter (since 2026-12-12). Compared unfiltered, the speed check gave up the loop on
     the printer at 600 mm/s and 10,000 mm/s² (Y, 2 fallbacks in 2 runs, at 70 mm/s braking
     through the low-speed handover). The simulation shows why: the commanded speed from the
     steps jumps near a step crossing at low step rates (5 mm/s against 36 filtered), and on a
     belt the rotor rings around the commanded speed by tens of mm/s under hard braking. The
     tracker's own lag is small (a type-2 tracker at 1,500 Hz lags α × 0.12 ms: 1.5 mm/s at
     11,700 mm/s²). With the filter, the worst disagreement in the 600 mm/s runs at 5,000 to
     30,000 mm/s², rigid and on 10 and 30 N·m/rad belts, is 0.72 of the allowance (1.03 for
     2 periods once, on the 30 N·m/rad belt at 30,000; a fallback needs 10); unfiltered it was up
     to 3.3 (rigid) and 5.7 (belt). A lost observer is caught at most about 0.5 ms later.
   - **Loss of tracking** (fallback to open loop, 1 ms blend, no new handover for 20 ms, twice
     as long for each loss in a row up to 0.64 s, the count reset by 50 ms of closed loop): the
     observer not confident for 0.5 ms, or, once fully closed, the load angle above 60° for
     0.5 ms. The doubling keeps a motor the observer can't follow (a model far off, a belt
     resonance) in open loop instead of switching back and forth every 20 ms. During the blend into closed loop a large load angle is not a loss: open loop may
     hand over far behind, and closing the loop is what brings the rotor back.
   - **Stall**: the load angle above 75° (5/6 of a full step) for 0.5 ms with the commanded speed
     above 1 rev/s and the flux length right, in any state. Latched; reported in the status and,
     with `stall_fault` (the default), a glue fault: every channel off, Klipper shutdown
     ("Motor control fault" until stepglue_klipper.c has its message, section 8).
5. **Closed loop.** Velocity set point = commanded speed (0.5 ms filter) + 250/s × the load angle
   (as a mechanical angle); q current = PI (0.05 A·s/rad, 5 A/rad) on its error against the
   tracker's speed (0.5 ms filter) + the acceleration feed-forward (the commanded acceleration,
   0.5 ms filter, × 3.0e-5 kg·m², the stock motor and carriage of
   [simplefoc.md](simplefoc.md) section 5, over the torque constant), limited to the run current.
   The gains were 0.2 and 20, tuned on a rigid model; on the printer the belt between the rotor
   and the carriage left the velocity loop with the rotor's inertia alone (about a fifth of the
   total) above the belt's resonance, four to five times too stiff: it rang at about 470 Hz and
   switched in and out of closed loop all the time (section 10, item 9).
   At a handover the open loop's load angle (61° at 30,000 mm/s²) is taken over as a position
   offset and faded out over 40 ms (`lag_fade_ms`): pulling it in at once overshot the other way
   and tripped the stall check. With it, stock's 30,000 mm/s² holds on these gains (section 5);
   doubling the velocity gain also held it, but fell back nearly all the time on the 414 Hz belt.
6. **Current loop**: SimpleFOC's `foc_current` in torque mode, tuned to 1 kHz, its "sensor" the
   blended frame; the feed-forward R·i, the inductive drop of a vector turning at the commanded
   speed and the back-EMF on the frame's q axis (stage B's feed-forward is the same in the
   commanded frame), at most 90 % of the highest winding voltage, the PIs getting what is left
   (as the glue does). That voltage is the board's `vlimit_mv` (21.6 V on the Creator 5, two
   2.5 µs windows a period, [stepglue.md](stepglue.md) section 11), not the 24 V supply: stage C
   was given the supply until 2026-12-12 and would have asked for voltage the drive can't make.
   The feed-forward is turned ahead by one PWM period (`ff_advance` 1: the voltage takes effect
   a period after the sample). Turning the whole voltage vector ahead instead (the current
   loop's output too) was tried and made it worse.
   **Field weakening** (`fw_share` 0.85, 0 = off): in closed loop, a negative d current that
   keeps the steady-state voltage of the commanded speed and the closed loop's q current within
   85 % of that voltage, solved from vd = R·id − ωL·iq, vq = R·iq + ωL·id + ωψ (no feedback; at
   most 0.9 × the run current, 1 ms filter), the q current limited to what it leaves of the run
   current. The motor's ψ/L is about 1.33 A, near the run current, so a d current that size
   cancels most of the back-EMF: at 849 mm/s and 30,000 mm/s² the voltage needed falls from
   about 29 V to 18.4 V at about 1.6 A in all. An earlier field weakening on voltage feedback
   made things worse and was left out.
7. **Estimators** (the flux linkage on by default; R and the dead-time loss off since
   2026-12-12, so they come from the identification alone: on the printer, learned online, R
   drifted from 1.72 to 1.38 Ω on X during a bench sweep, the dead-time loss from 0.19 to 0.47 V,
   and the hybrid fell back to open loop 10 to 19 times per sweep from 120 mm/s up; with the
   estimator off, 0. Why it drifts is open. `online` in `stagec_default_config()`, a build-time
   setting):
   - R and the dead-time loss **at rest and below 0.1 rev/s** in open loop, once the sense's
     offset is known (an offset at one rest angle is indistinguishable from R and the dead time:
     50 mA pulled them to +7 % and 0.08 V of 0.24): the voltage along the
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
   **Since 2026-12-13 the results are reported, not used**, unless asked for
   (`MOTOR_IDENTIFY APPLY=1`): on the printer they depend on where in the electrical turn the
   rotor rests (section 6), and an unlucky rest made 600 mm/s fall back. Stage C runs on the
   configured values (`phase_resistance`, `phase_inductance`, `torque_constant`,
   `dead_time_loss`), sent at start-up (`motor_stagec_set_motor`). `MOTOR_IDENTIFY` waits
   for the result and prints it next to those, with the difference in percent.
9. **The fallback record**: when the loop is given up, the firmware keeps why (too slow for the
   observer, flux magnitude off, tracker error, tracker speed off the commanded, load angle
   beyond `lost_deg`: any of them), the commanded speed and acceleration, the load angle and
   the flux magnitude against its expected value. `MOTOR_STATUS` shows the last one, in motor
   mm/s and mm/s², with the count since start-up (`motor_stagec_query_fallback`).
10. **The missed-handover record** (since 2026-12-12): a move whose commanded speed passes the
    handover speed in open loop and falls back below it without a handover. The firmware keeps
    how long it was above the handover speed, how long each reason held the handover back (the
    observer's reasons from item 9, the current sense's offset not known yet, the hold-off
    after a fallback), the longest confident run against the 2 ms needed, and the fastest speed
    and largest acceleration. `MOTOR_STATUS` shows the last one next to the last fallback
    (`motor_stagec_query_missed`). Such a move runs open loop at whatever speed it reaches,
    above open loop's own cap if the closed-loop cap let it through: at 600 mm/s and
    20,000 mm/s² on the printer 1 to 2 of 6 moves stayed open loop, with the current cut by the
    bus voltage (2026-12-12), which is what this record was added to explain. The record
    found no missed handover there: those moves had **re-closed mid-blend** (item 11).
11. **Re-closing mid-blend** (since 2026-12-12): braking through `down_rps` starts the blend to
    open loop (`blend_ms`, 10 ms); a reversal that is back above `up_rps` with the observer
    confident before the blend ends turns it around without a new handover. At 600 mm/s and
    20,000 mm/s² back to back the motor spends about 8 ms below 80 mm/s, so the blend got
    80-90 % of the way to open loop, and the 10 ms back let the open loop carry much of the
    torque up to about 300 mm/s, where its current is cut by the bus voltage. The rest of the
    blend back now takes `reclose_blend_ms` (1 ms). `MOTOR_STATUS` counts these apart from the
    handovers ("re-closed mid-blend"). `stagec_sim --b2b` (6 x 200 mm at 600 mm/s, no dwell,
    1.8 A): 5 of 6 moves re-close at 20,000 and 30,000 mm/s², none at 5,000 and 10,000; the
    current cut 0.4 → 0.1 % at 20,000 and 0.5 → 0.3 % at 30,000, the error unchanged
    (12.8 / 95.6 µm and 19.7 / 141.5 µm rms / max), the same on a 30 N·m/rad belt. On the
    printer at 20,000 the cut went from 78-97 periods to none (2 of 6 moves re-closed per
    motor); at 30,000 it came back (143-285 periods) with only 1 of 6 re-closed: the others
    dropped fully to open loop and took a full handover, whose 10 ms blend runs the open loop's
    share far above its top speed at that acceleration (item 12).
12. **The dropped-re-close record** (since 2026-12-12): a blend to open loop that ran out, with a
    handover within 50 ms (`STAGEC_DROP_OPEN_MS`; longer is a stop). The firmware keeps the
    time in the blend above the handover speed and what held the re-close back meanwhile (the
    reasons of item 10), the longest confident run, the commanded speed and acceleration when
    the blend ran out, and the time fully open loop until the handover. `MOTOR_STATUS` shows the
    last one (`motor_stagec_query_dropped`). At 5,000 and 10,000 mm/s² every reversal is one,
    never back above the handover speed in the blend (sim: 5 of 6, the blend out at about
    4 mm/s, 22 ms open loop at 5,000).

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
| medium, 150 mm/s, 5,000 mm/s² | 12.3 / 55 | 3.8 / 18 | **10.5 / 53** | 66 % of the time | 0.6 / 3.6 | 25° |
| slow, 5 mm/s | 12.5 / 28 | 5.3 / 12 | **12.3 / 28** | 0 % | - | - |
| reversal | 14.9 / 55 | 6.0 / 18 | **14.5 / 53** | 0 % | - | 15° |
| hold (rest at 0.6 A) | 5.8 / 42 | 2.0 / 15 | **5.0 / 41** | 7 % | 0.6 / 2.0 | 17° |
| fast, ZV input shaper | 39.8 / 173 | 14.6 / 42 | **30.6 / 146** | 44 % | 0.7 / 3.0 | 69° |
| fast, 500 mm/s, 20,000 mm/s² (reported only) | 44.2 / 163 | 16.0 / 54 | 46.8 / 159, **overcurrent** | 37 % | 0.7 / 2.1 | 74° |

No fault, stall or fallback within the printer's limits (`max_accel` 5,000 mm/s²); every step
counted back. Peak phase current 1.50-1.52 A (the energizing step at rest; 1.2 A set). Without the
primed start the hybrid is open loop until the crossover, so it gains on the moves that cruise
above it (medium, shaped) and is stage B elsewhere. The unshaped fast move, four times the
printer's `max_accel`, crosses the crossover in 5 ms, half the blend: the closed loop takes over
late, overshoots (the rotor 62° ahead), falls back at 420 mm/s and open loop near the bus voltage
trips the glue's overcurrent. With the primed start (section P of the simulation, 20 ms) medium is
5.5 / 41 µm, hold 3.9 / 39, slow 13.3 / 65: worse than open loop at 5 mm/s, as on the printer.

**Handovers** (100 mm at 150 mm/s and 1,000 mm/s², through the crossover in about 40 ms):

| | rms / max µm | Largest error change within 20 ms of a handover | Torque off what the path needs there (1 ms mean) |
|---|---|---|---|
| Blend (default) | 7.1 / 47 | 33 µm | 24 mN·m (64 elsewhere while moving) |
| Hard switch (blend 0) | 7.0 / 47 | 38 µm | 27 mN·m (58) |
| Open loop only | 10.6 / 49 | - | (58) |

The torque deviation is dominated by the detent and friction the 1 ms mean doesn't filter: no
handover bump stands out of it with the blend. The model has no saliency, so the d current that
fades out during the blend makes no torque; on a real motor it does (reluctance torque) and the
blend matters more. On the 20,000 mm/s² move the blend overcurrents (above) and the hard switch
doesn't (34.5 / 161 µm, 4 handovers): beyond the printer's limits, reported only.

**Torque noise**: in closed loop 8 mN·m rms (torque less its 1 ms mean), against 3-8 in open loop:
the velocity loop on the tracker's speed passes sense noise (10 mA rms) through. With the old gains
(0.2, 20) it was 9-14.

**Belt** (`stagec_sim --belt`, an experiment, not a check): the rotor (5.4e-6 kg·m²) coupled to the
rest of the moving mass by a spring, 200 mm at 150 mm/s out and back:

| Belt stiffness (N·m/rad), resonance | Gains 0.05, 5 (default): closed, handovers / fallbacks | 0.025, 2.5 | Old 0.2, 20 |
|---|---|---|---|
| rigid | 90 %, 2 / 0 | 90 %, 2 / 0 | 90 %, 2 / 0 |
| 1, 76 Hz | 90 %, 2 / 0 | 4 %, stall | 1 %, 9 / 9, torque noise 58 mN·m |
| 3, 131 Hz | 90 %, 2 / 0 | 1 %, stall | 1 %, 9 / 9, 61 |
| 10, 239 Hz | 90 %, 2 / 0 | 2 %, stall | 1 %, 9 / 9, 71 |
| 30, 414 Hz | 90 %, 2 / 0 | 90 %, 2 / 0 | 1 %, 9 / 9, 75 |

The old gains fall back on any belt (before the fallback backoff: about 80 times in the 2.7 s);
half the new ones are too soft to hold the load. The printer's ringing at about 470 Hz fits the
stiffest case.

## 5. Results: speed limits on the 21.6 V drive

Out and back at the speed, 200 mm at the printer's 5,000 mm/s², 150 mm at 20,000 and stock's
30,000, motor speed on the 40 mm pulley (a 45° CoreXY move turns one motor √2 faster than the
toolhead: stock's `max_velocity` 600 is 849 mm/s at one motor). The board's 21.6 V limit
(section 2, item 6), 1.8 A run current (stock's), hybrid with the defaults; ok = no fault, no
stall, the rotor within 50 µm of the path at the end; rms / max µm, peak phase current:

| Motor speed | 5,000 mm/s² | 20,000 mm/s² | 30,000 mm/s² |
|---|---|---|---|
| 600 mm/s | ok, 5.7 / 36, 2.22 A | ok, 14.6 / 97 | ok, 27.3 / 143 |
| 700 mm/s | ok, 5.9 / 36 | ok, 14.7 / 98 | ok, 27.7 / 143 |
| 800 mm/s | ok, 5.8 / 36 | ok, 14.9 / 97 | ok, 27.4 / 143 |
| 849-850 mm/s | ok, 5.9 / 36 | ok, 14.8 / 97 | ok, 27.3 / 143 |
| 1,000 mm/s | ok, 6.0 / 36, 2.22 A | ok, 14.9 / 97, 2.22 A | not run |

Since 2026-12-12 the steps reach the glue with their scheduled times (MCU patch 0023) and the
path allows a step up to 10 µs to arrive (stepglue.md, section 2). Before, with the
simulation's steps running up to 2 µs late, the runs from 700 mm/s at 5,000 mm/s² were up to
6 µm rms worse, and those at 850 and 1,000 mm/s ended in the glue's overcurrent trip (2.67 and
2.72 A).

- **Before field weakening**, on the same 21.6 V (the model had run at 24 V): 600 mm/s at
  5,000 mm/s², 700 at 20,000, nothing at 30,000. Field weakening moves the limit from the
  voltage to the current; the 30,000 mm/s² rows needed the handover's lag fade as well.
- **At 1.2 A** the hybrid holds to 1,000 mm/s at 5,000 and 20,000 mm/s², and fails at 30,000
  (the acceleration needs about 0.93 A of q current, too much of 1.2 A in open loop at the
  handover).
- **The long 5,000 mm/s² cruises at 850 mm/s and above** ended in the glue's overcurrent trip
  until patch 0023: isolated peaks of 2.4-2.9 A while the average current vector was about
  0.65 A. The cause was the path, not the current loop: a step due just before a sample but run
  after it read as a step that hadn't come, and the path dropped its lead for that period (a
  jump of up to three steps at these speeds). With the allowance they hold to 1,000 mm/s at
  2.22 A.
- **On a belt** (`STAGEC_BELT_KB=<N·m/rad>` puts every run on one, as `--belt`; run before patch
  0023, not rerun since): at 30 N·m/rad
  (414 Hz, near the printer's 470 Hz ringing) 900 mm/s at 5,000, 1,000 at 20,000, 750 at
  30,000; at 10 N·m/rad (239 Hz) 850 at 5,000 and 20,000, nothing at 30,000. The belt decides
  whether stock's top case holds; a bench measurement, not this model.
- Sampling the current in whichever window is longer would lift the 21.6 V to about 23.4 V; with
  field weakening it added almost nothing in the model, so it isn't done.

**The host's cap in `mode: hybrid`** (`hybrid_top_speed()` in `creator5_motor.py`): the top
motor speed at which the steady state, at the full run current, fits in 85 % of the drive's
21.6 V with some d current between 0 and 0.9 × the run current (the firmware's field-weakening
range; the q current is what remains of the run current). It used to be 0.85 × V / k_e, which
ignored field weakening and stopped at 417 mm/s toolhead with k_e 0.22. As toolhead speed on
CoreXY (R 1.7 Ω, L 2.6 mH, 40.318 mm a turn):

| Run current (X/Y) | k_e 0.1729 | k_e 0.22 (the config) |
|---|---|---|
| 1.2 A | 983 mm/s | 714 mm/s |
| 1.5 A | 857 mm/s | 748 mm/s |
| **1.8 A** | **672 mm/s** | **685 mm/s** |
| 2.0 A | 570 mm/s | 612 mm/s |

The cap is not monotonic in current: more current gives more d current to cancel the back-EMF,
and more voltage drop across R and L. Above the cap the firmware still runs; the cap only refuses
a `max_velocity` the model says can't be held with the margin.

## 6. Results: identification and robustness

**On the printer, the rest position** (2026-12-13, Y at 1.8 A, the debug builds in
[foc-tuning-guide.md](foc-tuning-guide.md) section 3): identification is repeatable at one
spot (to 0.01 mH a turn later) but not from spot to spot. Y's L over one electrical turn
(0.8 mm, X stepped by 0.1 mm), the square wave on d:

| Rest | 30.0 | 30.1 | 30.2 | 30.3 | 30.4 | 30.5 | 30.6 | 30.7 |
|---|---|---|---|---|---|---|---|---|
| Kind | half step | full step | half | full | half | full | half | full |
| L (mH) | 3.14 | 2.69 | 2.91 | 2.75 | 3.15 | 2.94 | 3.50 | 3.03 |

Each phase's own L changes with the rotor angle (phase A alone 2.75-3.67 mH), and q reads
higher than d on average (Y 3.14 against 3.01, X 3.51 against 3.06): the rotor's teeth and the
holding current's saturation, not a phase mismatch. R (1.58-1.70 Ω) and the dead-time loss
(0.18-0.30 V) move with it, low R with high loss. At 600 mm/s (X 30-230 mm, 2,000 mm/s²,
both motors closed loop at 1.8 A), identified at the spot homing leaves at X 30.0:

| Y's model | Runs | Y fallbacks | Largest load angle Y / X |
|---|---|---|---|
| as identified there: 1.64 Ω, 3.15 mH, 0.24 V | 2 | 3, 3 | 38-43° / 32-33° |
| L fixed at 2.5 / 2.7 / 3.2 mH, R and loss as identified | 1 each | 3 / 3 / 2 | 28.6 / 14.8 / 35.7° / 13.7-16.9° |
| **fixed: 1.69 Ω, 2.7 mH, 0.18 V** (X 1.60 Ω, 3.0 mH, 0.25 V) | 3 | **0, 0, 0** | **16-17° / 13-16°** |
| identified at X 30.1 (Y 1.69 Ω, 2.70 mH, 0.18 V) | 2 | 0, 0 | 15° / 15-16° |

L sets the load angle at speed, best near 2.7 mH for Y (below its turn average of 3.0) and
3.0 for X (its identification read 3.4); R and the dead-time loss decide the fallbacks. Hence
the configured values in use and identification as a report (section 2, item 8).

**Identification** (true / identified / after the robustness moves below with online estimation):

| Model | R (Ω) | L (mH) | Dead time (V) | Flux linkage (V·s/rad) |
|---|---|---|---|---|
| stock | 1.700 / 1.704 / 1.706 | 2.60 / 2.60 / 2.60 | 0.24 / 0.24 / 0.24 | 0.1729 / - / 0.1733 |
| R +30 %, L −20 %, 0.36 V | 2.210 / 2.215 / 2.216 | 2.08 / 2.12 / 2.12 | 0.36 / 0.36 / 0.35 | 0.1729 / - / 0.1732 |
| R −30 %, L +20 %, 0.12 V | 1.190 / 1.193 / 1.196 | 3.12 / 3.08 / 3.08 | 0.12 / 0.12 / 0.12 | 0.1729 / - / 0.1734 |
| flux −10 % | 1.700 / 1.704 / 1.706 | 2.60 / 2.60 / 2.60 | 0.24 / 0.24 / 0.24 | 0.1556 / - / 0.1562 |
| sense gain +5 % | 1.700 / 1.623 / 1.625 | 2.60 / 2.47 / 2.47 | 0.24 / 0.24 / 0.24 | 0.1729 / - / 0.1733 |
| sense noise 30 mA | 1.700 / 1.712 / 1.708 | 2.60 / 2.59 / 2.59 | 0.24 / 0.23 / 0.23 | 0.1729 / - / 0.1738 |
| sense offset 20 mA (one phase, told 0) | 1.700 / 1.704 / 1.754 | 2.60 / 2.60 / 2.60 | 0.24 / 0.20 / 0.17 | 0.1729 / - / 0.1767 |

With the gain off, R and L come out divided by it, as they should for the observer.

**Robustness**: the model differs from what the firmware is told (the stock values, 0.24 V, a sense
offset of 0). Moves, within the printer's limits: 0.6 s at rest, 50 mm at 200 mm/s and
5,000 mm/s² out and back, 30 mm at 150 mm/s / 1,000 mm/s² out and back, 2 mm at 5 mm/s out and
back. Tracking rms / max µm; observer error above the crossover, electrical degrees rms / max;
f = fallbacks to open loop. No false stall and no fault in any case.

| Model | Fixed (no estimation) | Online only | **Identification + online** |
|---|---|---|---|
| exact | 10.9 / 54; 0.5 / 2.9 | 11.0 / 54; 0.7 / 3.1 | **10.9 / 54; 0.6 / 2.7** |
| R +30 % (a warm motor) | 12.2 / 81; 2.0 / 12 | 11.0 / 54; 0.7 / 3.0 | **10.9 / 54; 0.6 / 2.7** |
| R −30 % | 14.8 / 112; 2.2 / 14 | 11.1 / 54; 0.8 / 3.4 | **11.1 / 54; 0.6 / 2.6** |
| L +20 % | 18.7 / 141; 3.4 / 17; f 1 | 16.8 / 138; 2.9 / 15 | **10.9 / 54; 0.7 / 2.9** |
| L −20 % | 11.4 / 63; 1.6 / 9.7 | 11.5 / 65; 1.6 / 11 | **10.9 / 54; 0.5 / 2.6** |
| dead time 0.36 V | 11.5 / 54; 3.0 / 6.3 | 11.1 / 54; 0.7 / 3.3 | **10.9 / 54; 0.6 / 3.5** |
| dead time 0.12 V | 11.5 / 64; 1.1 / 6.7 | 11.0 / 53; 0.7 / 3.1 | **10.9 / 54; 0.6 / 2.2** |
| flux linkage −10 % | 12.2 / 60; 1.7 / 4.8 | 12.4 / 60; 0.7 / 4.4 | **12.4 / 60; 0.8 / 4.7** |
| sense gain +5 % on one phase | 11.7 / 53; 0.5 / 3.0 | 11.6 / 53; 0.8 / 4.5 | **11.9 / 53; 0.7 / 2.7** |
| sense offset 20 mA on one phase | 11.7 / 62; 1.9 / 9.9 | 11.6 / 64; 1.8 / 6.8 | **11.5 / 59; 1.8 / 6.7** |
| sense offset 50 mA on one phase | 14.1 / 86; 4.8 / 15; f 4 | 14.1 / 87; 3.7 / 13 | **13.8 / 76; 3.7 / 13** |
| sense noise 30 mA rms | 11.6 / 54; 2.4 / 7.4 | 11.6 / 54; 2.3 / 7.5 | **11.7 / 57; 2.3 / 7.1** |
| R +30 %, L −20 %, 0.36 V, gain +3 %, offset 30 mA | 16.9 / 115; 10 / 37; f 4 | 12.0 / 54; 13 / 27; f 6 | **12.8 / 61; 3.5 / 13** |

The identification with the dead time not told (0 V) gives the same as with it told. Before the
fallback backoff (section 2) the last row fell back 25 and 35 times and, fixed, stalled falsely.

What holds:
- **Resistance and dead time**: the online estimate at rest takes care of them (±30 % R, ±50 %
  dead time: the exact case's numbers). The plan's exit criterion, under 2 electrical degrees
  above the crossover with ±30 % R and ±20 % L, is met with identification + online (0.5-0.7° rms;
  the maximum is 2.2-3.5°).
- **Inductance** needs the identification (nothing online measures it); ±20 % without it costs
  up to 3° and a fallback.
- **Flux linkage**: the cruise estimate follows it to 0.4 %.
- **Current sense offsets**: an offset the firmware doesn't know is a flux error L·i_off that
  turns with the rotor (2° at 20 mA) and confuses the estimate at rest (the dead time comes out
  low). The glue learns the offset in open loop ([stepglue.md](stepglue.md), section 4), and the
  closed loop and the estimate at rest wait for it (section 2): on the printer's 75 mA (both
  phases, the X motor), 240 mm passes at 150 mm/s from an unknown offset close the loop after
  about 2 s of open loop, with no fallback, and leave 2 mA of real DC current (section O of the
  simulation). Without the wait the closed loop takes over before much is learned (open loop
  only learns; closed, the observer couples the phases): with the old gains 75 mA became
  −390 / +260 mA of real DC, with the new ones the hybrid fell back and stalled.
- **Noise**: 30 mA rms sense noise (3× the model's default) raises the observer's error to 2.3°
  rms without losing tracking.

## 7. Results: stall detection

100 mm at the speed (5,000 mm/s²), the rotor stopped dead 20 ms into the cruise, or a load torque
of 0.3 N·m (above the 0.21 N·m the 1.2 A run current makes) from then on:

| Speed | Blocked: detected after, the rotor behind by | Overloaded: detected after, behind by |
|---|---|---|
| 20 mm/s (0.5 rev/s) | not detected: below the detection's 1 rev/s | |
| 40 mm/s (1 rev/s) | 3.3 ms, 0.92 full steps | |
| 60 mm/s | 3.1 ms, 0.96 | 3.2 ms, 1.07 |
| 100 mm/s | 2.1 ms, 1.06 | |
| 200 mm/s | 1.3 ms, 1.29 | 2.9 ms, 1.08 |
| 400 mm/s | 0.9 ms, 1.81 | |
| 600 mm/s | the glue's overcurrent trip first (a dead stop at speed removes the back-EMF the feed-forward expects) | 3.0 ms, 1.08 |

Each detection is a `STEPGLUE_FAULT_STALL` with every channel off; with `stall_fault` 0 it is
only reported (status flag, count). No false stall in any other run within the printer's limits
(sections 4-6, with every parameter error). Below 1 rev/s there is no detection: the observer has no back-EMF to see, the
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
  options, the firmware check (`STEPGLUE_STAGEC`), the higher speed cap of section 5,
  `MOTOR_IDENTIFY`, and
  stage C's line in `MOTOR_STATUS`. Not yet: running the identification at start and saving
  it, the stall pin.
- Seen on the way, not changed: `stepglue_set_mode()` refuses going back from mode 0 to the mode
  the channel was set up with (`mode == c->mode` compares against 0 after an off).

**M7 build** (`m7/stagec.elf`, arm-none-eabi-gcc 10.3, three motors, stand-in board, hard
float): text 28,568 bytes, bss 15,416 (the glue alone: 18,344 / 11,624). Counted by
`count_cycles.py` (Unicorn; `KILN_PYTHON=` an interpreter with `unicorn` and `pyelftools`), per
`stepglue_control()` for three motors: hybrid in open loop 6,648 instructions (2,216 per motor),
held closed 6,911 (2,304 per motor), an estimated 8.9-15.8 µs at 600 MHz, 18-32 % of the
period; field weakening adds about 4 % to the closed loop (2,216 per motor before it). Stage
B's open loop is 1,235 per motor. To be checked with the DWT cycle counter on the chip. The
obvious savings: one sincos per period instead of four, and the observer's `fmodf`.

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
2. **Current sense offsets** (section 6): learned in open loop and waited for (section 2); the
   wait is about 2 s of open loop above 8 mm/s after each start of the firmware. The host could
   save the learned offsets and send them back (`stepglue_set_sense_offset()`, not yet a
   command), if they hold from one start to the next.
3. **The moving mass** (section 2, item 5): the acceleration feed-forward takes stock's
   3.0e-5 kg·m²; the q current during accelerations could identify it per axis (Y carries the
   X gantry). A two-mass model (rotor and carriage on the belt) in the velocity estimate would let
   the gains come back up without ringing.
4. **Speed cap for stage C** (section 5): with field weakening the model reaches stock's 600 mm/s
   (849 mm/s at one motor) at 30,000 mm/s² on a rigid load and on the 414 Hz belt to 750 mm/s;
   the cap is now the current, not the voltage. To be confirmed on the bench, with the motor
   current watched (field weakening runs about 1.6 A at the top), against stock on the same
   moves.
5. **Stall detection below 1 rev/s**: none (no back-EMF). High-frequency injection at standstill
   would give it, at the cost of noise, and needs a patent check before anything is written.
6. **The cost on the M7** (section 8): count, then measure; if three motors don't fit with margin,
   the motion loops at 5 kHz (as simplefoc.md section 7) and one sincos per period.
7. **Primed starts fail on the printer** (2026-12-10, X at 1.2 A, 2 mm moves at 5 mm/s after
   `MOTOR_IDENTIFY`): 11 handovers and 10 fallbacks in 10 moves (the model: 4 %), the peak
   current 1.42 A against the 1.2 A run current, and the motor squeaked. With the primed start
   off (`primed_time: 0`, the host's default and since 2026-12-10 the firmware's) the same test
   had no handovers, a 1.21 A peak, and was quieter. The model, with the gains of item 9, now
   shows it too (slow: 65 µm max against open loop's 28). On the chip: the longest control period 13.5 µs of 50 with X in hybrid and Y
   in open loop; the identification gave R 1.61 Ω and L 3.27 mH twice (configured 1.7, 2.6).
   Primed starts rely on the rotor sitting at the commanded angle at rest; a carriage pushed by
   hand while energized, or a large detent offset at hold current, breaks that for the next move
   until the observer sees back-EMF. The confidence check catches it only through the flux length.
8. **Z** (2.4:1 gear, 1.3 A) was not simulated; its speeds are far below the crossover, so it runs
   open loop.
9. **Ringing and toggling on the printer** (2026-12-10, X at 1.2 A, 120 and 140 mm/s, the
   accelerometer on the toolhead; rms of the acceleration in its counts): with the gains 0.2 and
   20 the closed loop rang at about 470 Hz and switched in and out all the time (6,769 at
   120 mm/s, 9,663 at 140). The belt model (section 4) gives the cause: above the belt's resonance
   the velocity loop sees the rotor alone. 0.05 and 5 without feed-forward: 2,890 and 1,705, 4
   handovers and 2 fallbacks; 0.1 and 10 with the acceleration feed-forward: 29 handovers and 25
   fallbacks, louder; **0.05 and 5 with it: 2,285 and 2,130, 5 handovers and 1 fallback**, the
   440-500 Hz band 571 and 222. These ran before the sense-offset wait and the fallback backoff
   (section 2); the open-loop vibration fix of the same day (the sense offset, stepglue.md
   section 4) was in all of them. With both (commit of 2026-12-10, after three 150 mm passes at
   60 mm/s to learn the offset): **1,703 and 1,642**, the electrical frequency 416 and 713,
   440-500 Hz 230 and 194; 4 handovers (one per move), no fallback, no stall. Stock's firmware
   on the same moves in open loop's speed range: 1,770-2,310.
10. **The supervisor timer runs early** (2026-12-10): three, then a fourth "Motor control overrun
    (no period for 2 periods)" with X in hybrid, the control interrupt itself fine. The 1 ms
    supervisor timer ran up to 0.44 ms before its waketime, and the check measured against the
    waketime. It now measures against the time read when it runs. Images with timer
    instrumentation in Klipper's dispatch never showed an early run in about 7 million
    dispatches; the first image without it overran within a minute, so the instrumentation
    hides it. Not from WFI (the M7 build has none) nor a timer added from the motor interrupt.
    Klipper runs the head of its timer list on every SysTick, so step timers could run early
    too: the cause matters beyond the supervisor.
11. **The motor model's leftovers** (2026-12-12, deferred while the motors meet their targets):
    with MCU patch 0022 the identification reads R 6 % lower with a positive phase current than
    with a negative one (1.60 against 1.71 Ω), so 1.60 to 1.79 Ω over one electrical turn;
    online R learning drifts low (item 7) for a reason not found; the flux estimate settles 27 %
    above stock's torque constant (0.22 against 0.1729, now the configured value for X and Y), a
    term the model is missing or a real difference. The debug builds that found patch 0022's
    cause (identification at chosen current levels, its raw means read back) are in
    [foc-tuning-guide.md](foc-tuning-guide.md) section 8.
12. **The motor values at speed** (2026-12-13): the L that works best at 600 mm/s is below the
    turn average measured at rest (section 6), and small differences in R and the dead-time
    loss decide whether the loop holds. A calibration on moves (sweep the values, keep those
    with the lowest load angle and no fallback), as `MOTOR_RIPPLE_CALIBRATE` does for the
    ripple, would give each printer its own; until then the values are this printer's, from
    the bench. Which speed and which part of the move the fallbacks come at is what the
    fallback record (section 2, item 9) is for.
13. **The open loop's current cut in a handover at 30,000 mm/s²** (2026-12-12): from rest the
    handover comes at 100 mm/s and the 10 ms blend ends near 460 mm/s, above the open loop's top
    speed at 1.8 A, so the open loop's share has its current cut for a few ms (139-143 periods
    a motor on the printer's sweep, no fallback; none at 20,000). A blend shortened under hard
    acceleration (at most 1.25-5 rev/s of speed rise, `STAGEC_B2B_DWELL=0.1 stagec_sim --b2b`,
    moves from rest) removed the cut at 20,000 but at 30,000 fell back and stalled, rigid and
    on 10 and 30 N·m/rad belts, where the 10 ms blend holds: the closed loop taking over that
    fast from an open loop at a large load angle is the bigger bump. Left as it is: the spec
    (no fallbacks, stalls or shutdowns) holds.
14. **The load angle under hard acceleration and braking** (2026-12-13): the closed loop's load
    angle grows with the acceleration (about 2.2° per 1,000 mm/s² in the simulation, 62-79° at
    25,000-30,000 mm/s² on the printer), and a fixed `lost_deg` / `stall_deg` gave up the loop
    mid-move: the fallback's open loop then stalled. Three changes, each from a bench failure:
    `fast_lag_deg` (100°: where open loop couldn't make the run current at the commanded speed,
    the load angle is left to the stall check), no hold-off after a fallback below the
    handover speed (only the 1 ms blend out, so the next move can hand over), and
    `lag_acc_deg` (60° per 1,000 motor rev/s² added to `lost_deg` and `stall_deg` while not in
    open loop) with `speed_acc_ms` (1 ms: the speed check's tolerance plus the commanded
    acceleration times this). With them: 25,000 mm/s² clean on the printer (Y-only 600 mm/s
    and diagonals at 600), 30,000 clean for Y-only at 600 and for diagonals at 560 (792 mm/s
    on the motor). Only `lag_acc_deg` is seen working in the simulation (`STAGEC_BELT_KB=10`
    or softer, `stagec_sim --b2b`): the speed check's braking fallbacks (why 0x08, 35-72 mm/s
    at 25,000-37,000 mm/s² on the printer) don't happen there. The blocked-rotor checks
    (section 7) run at a steady speed and don't change; a rotor blocked during a hard
    acceleration is caught up to the allowance later (about 45° at 30,000 mm/s²).
15. **Diagonals at 600 mm/s and 30,000 mm/s²** (2026-12-13): one motor runs at 849 mm/s and
    brakes at 42,400 mm/s², right at the closed loop's voltage limit at 1.8 A (the speed cap
    is 855 mm/s on the motor). In the simulation (`STAGEC_J_SCALE=0.8 STAGEC_BELT_KB=30
    STAGEC_B2B_SPEED=849 STAGEC_B2B_DIST=360 STAGEC_B2B_ACCS=42400 stagec_sim --b2b`) the
    braking's q current needs more voltage than there is (ωL about 20 Ω), the d and q
    currents overshoot to 2.7 A and the overcurrent check trips; at 800 mm/s on the motor it
    holds. On the printer 2 of 6 runs failed, both after a Y-only run at 600 mm/s and both
    with a handover in the 60 mm/s warm-up (85 mm/s on the motor, below the handover speed):
    a fallback braking at 246-455 mm/s with a load angle of 140-158°, then a stall; with
    `stall_shutdown: False` the current then ran past the sense's range ("Motor current
    sense fault") as the return move started in open loop. 4 runs without the Y-only part
    were clean, as were all at 560 mm/s. A speed limit per motor (diagonals at about 560 mm/s)
    keeps the motors out of it; why the warm-up handed over is open.
16. **The lock after a hard acceleration into the voltage limit** (2026-12-13): a diagonal
    joined to the move before it, at 600 mm/s and 28,000-30,000 mm/s², shut the printer down
    ("Motor current sense fault"). The capture (`motor_stagec_query_capture`, now with the
    d/q feed-forward and applied voltages) showed it: at the end of the acceleration the rotor
    ran ahead, the speed loop asked for -0.5 A of q current while +0.3 A flowed, and the q
    current PI, limited to what its 18.5 V feed-forward left of the 21.6 V limit (3.1 V),
    couldn't bring it down; the d PI wound to its rail on the cross-coupling term's error
    (ωL times the q current's miss, about 16 V) and the vector stayed pinned. Fixed by giving
    the current PIs the full range and letting the circle limit the vector, with
    back-calculation anti-windup of what it cuts (Arduino-FOC 0005, `circular_anti_windup`).
    The q set point is also kept to what the circle can drive at the rotor's speed
    (`iq_vclamp`, 1.0; in the simulation and on the printer it doesn't bind). Keeping a share
    of the limit for q instead (`vlim_q_min`, Arduino-FOC 0003's `circular_q_min`) made it
    worse on the printer (load angle 134°, then the sense fault) and stays 0. On the printer
    afterwards: joined diagonals at 30,000 mm/s² with no shutdown and no fallback.
17. **Diagonals at 600 mm/s and 30,000 mm/s² are past the drive's voltage** (2026-12-13): with
    the lock gone, the last 5 ms of the diagonal's acceleration (750-849 mm/s on the motor,
    42,400 mm/s²) leave the q axis no voltage, and the load angle peaks at 107° (no tool) or
    118-180° (tool 4 on the carriage: one motor slipped an electrical cycle). The options and
    the measurements: [acceleration-30k.md](acceleration-30k.md).
