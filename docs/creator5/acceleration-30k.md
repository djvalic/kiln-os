# Acceleration at 30,000 mm/s² on the Creator 5

Flashforge quotes 30,000 mm/s² for the Creator 5. `creator5.cfg` sets 20,000 mm/s² today.
This page records what limits 30,000 with Kiln's closed loop (stage C, [stagec.md](stagec.md))
at 600 mm/s, what the bench printer showed, and the three ways to handle it. Which one Kiln
ships is decided in a follow-up.

## The limit: one motor on a diagonal

The Creator 5 is a CoreXY printer. Each motor drives the sum or the difference of the X and Y
movement:
- A move along X or Y turns both motors at the toolhead's speed and acceleration.
- A 45° diagonal turns one motor alone at √2 times the toolhead's speed and acceleration. At
  600 mm/s and 30,000 mm/s², that motor runs at 849 mm/s and 42,400 mm/s².

At 849 mm/s:
- The motor's back-EMF is about 29 V and its inductive reactance (ωL) about 20 Ω.
- The drive can put at most 21.6 V on a winding: 24 V less the two 2.5 µs windows in each
  50 µs PWM period that the current sense needs.
- Field weakening (a negative d current) makes room for the back-EMF. But in the last
  4-6 ms of the acceleration, the d axis takes the whole 21.6 V. The q current that makes the
  torque gets about 0.9-1.0 A, where the acceleration needs about 1.2 A.

Holding that torque at that speed needs about 26 V. No control setting adds voltage. A drive
that skipped one of the two sense windows would gain about 6 % (about 22.8 V), not enough to
close the gap.

The rotor falls behind the commanded position while the torque is short. Once the speed
stops rising it catches up within about 8 ms.

## What the bench printer showed (2026-12-13)

Main board firmware with the current-PI anti-windup ([stagec.md](stagec.md), section 10,
items 16 and 17), X and Y closed loop at 1.8 A, 600 mm/s, 30,000 mm/s². The test sweep has
X-only and Y-only moves and both diagonals, each joined to the move before it.
`stall_shutdown: False`, so a stall is reported and the moves go on.

| Case | Straight moves (X, Y) | Diagonals | Position after the run |
|---|---|---|---|
| Carriage empty, 2 runs | No fallbacks, no stalls | One stall flag per run, X motor: load angle peaks at 107-110° (about 0.24 mm), then recovers | Within the homing scatter (about 0.15 mm) |
| Tool 4 on the carriage, 5,000 mm/s² | No fallbacks, no stalls | No fallbacks, no stalls; load angle at most 27° | Within the homing scatter |
| Tool 4 on the carriage, 30,000 mm/s² | No fallbacks, no stalls | X motor: peaks at 118°, recovers. Y motor: reaches 180° and slips one electrical cycle (4 full steps) | The motors disagree by 63 microsteps: the toolhead is off by about 0.25 mm in X and 0.40 mm in Y |

A load angle of 360° electrical is 4 full steps, 0.8 mm of belt. A slip is lost position:
Klipper doesn't know about it, and everything printed after it is shifted.

A tool adds mass, so it lowers the margin. The tools differ in mass, and the printer may run
with any of the four.

## Option 1: a limit per motor (Kalico's `limited_corexy`)

Kalico ships a CoreXY kinematics with acceleration limits, `limited_corexy`
(`klippy/kinematics/limited_corexy.py`, GPL-3.0, Mael Kerbiriou). It adds `max_x_accel` and
`max_y_accel`. For a move, the acceleration limit is the move's length divided by
`max(|x/max_x_accel + y/max_y_accel|, |x/max_x_accel - y/max_y_accel|)`. With both set to
30,000, that is a limit on each motor's acceleration:
- X-only and Y-only moves keep 30,000 mm/s².
- A pure diagonal gets about 21,200 mm/s² at the toolhead, which is 30,000 on its motor.
- Directions in between scale smoothly.

It also limits speed per motor: `max_velocity` applies to each belt, not to the toolhead. With
`max_velocity: 600`, a diagonal tops out at 424 mm/s at the toolhead. That keeps the motor at
or below 600 mm/s, well clear of the voltage limit, but diagonal travel is slower. Kiln could
take the acceleration part only and keep the speed limit on the toolhead, or keep both.

Cost: a host-side change (a Klipper kinematics module or patch, no board firmware), logged in
[../borrowed.md](../borrowed.md). Straight moves keep the quoted figure; diagonals don't.

## Option 2: a lower `max_accel`

Set `max_accel` to about 21,000 mm/s² (30,000 / √2). Then no move in any direction asks a
motor for more than 30,000 mm/s². That is the per-motor load that ran clean with tool 4 on.

Cost: one line in `creator5.cfg`. Straight moves lose about 30 % of their acceleration, and
the figure is below the quoted one. The 20,000 in the config today is this option with a
little margin.

## Option 3: keep 30,000 mm/s²

Leave `max_accel` at 30,000. What that brings:
- **Stall detection gets worse.** Today a full-speed diagonal trips the stall check (100°)
  with the carriage empty. To keep shutdown from stopping prints there, the check would have
  to allow a larger lag, or hold the acceleration allowance for a few ms after the acceleration
  ends. Either way, a jammed or blocked axis is caught later. With stall shutdown off, nothing
  is caught at all.
- **Positional errors are high.** With the carriage empty, a lag of about 0.24 mm at the end of
  each full-speed diagonal acceleration, which shows on printed lines. With a tool on, a slipped
  electrical cycle: about 0.4 mm of lost position at the toolhead that stays for the rest of
  the print.

## Next

Left for a follow-up:
- the choice between the three options;
- the joined bench with the chosen limits, with a tool on and with stall shutdown on;
- whether every tool behaves like tool 4.

The firmware and the measurements above are in the `c5-rebase-1.3` branch.
