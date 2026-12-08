<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# SimpleFOC for the Creator 5 main board (feasibility)

A feasibility prototype for the motor control layers 2 and 3 of
[mainboard-firmware.md](mainboard-firmware.md) (section 4.3): SimpleFOC as a pinned, unmodified
dependency, built without the Arduino core on a small shim of ours, driving a simulated
two-phase hybrid stepper on the host. **State: host only.** Nothing here has run on a GD32H7.

Run it: `tools/test_creator5_simplefoc.sh [csv dir]` (fetches SimpleFOC into
`firmware/builds/simplefoc/`, applies our patches, builds, runs; `SIMPLEFOC_SRC=` picks
another checkout). `python3 klipper/creator5/motor/sim/plot.py <csv dir>` draws the plots.

## 1. Pinned versions

| Repository | Pin | License |
|---|---|---|
| [simplefoc/Arduino-FOC](https://github.com/simplefoc/Arduino-FOC) | tag v2.4.0, `4f072b365f6e0185adca544071e595834405babc` (2026-02-18) | MIT |
| [simplefoc/Arduino-FOC-drivers](https://github.com/simplefoc/Arduino-FOC-drivers) | tag v1.0.9, `ed05aa1644de36cbd19f43e8ea5c3edb643cefa9` (2025-07-28), its current master | MIT; the MXLEMMING observer carries David Molony's attribution note, which stays in SimpleFOC's file |

The pins are in `klipper/mcu-deps/simplefoc/simplefoc.pins`. Both are the latest releases. The
Arduino-FOC `dev` branch (`ae7b3ad`, 2026-10-07, 60 commits ahead) already fixes two of the
problems below (section 6); re-pin to the release that carries them.

## 2. Where the files are

| Path | What | License |
|---|---|---|
| `klipper/mcu-deps/simplefoc/simplefoc.pins` | URLs and commits | GPLv3 (ours) |
| `klipper/mcu-deps/simplefoc/patches/<repository>/NNNN-*.patch` | Kiln's changes to SimpleFOC, `git am` format, one folder per repository, numbered in writing order | **MIT** (SimpleFOC's), `SPDX-License-Identifier: MIT` in each message |
| `klipper/creator5/motor/shim/` | The Arduino stand-in and the backend interface | GPLv3 (ours) |
| `klipper/creator5/motor/sim/` | Motor model, scenarios, plot script, Makefile | GPLv3 (ours) |
| `tools/test_creator5_simplefoc.sh` | Fetch, patch, build, run | GPLv3 (ours) |

Why `klipper/mcu-deps/`: SimpleFOC is a dependency of the MCU firmware, not a Buildroot package,
so it sits next to `klipper/mcu-patches/` rather than under `buildroot/patches/`. It is used by
the Creator 5 only, so it needs no `shared/`/`creator5/` split
([../../buildroot/patches/README.md](../../buildroot/patches/README.md)); if a second printer
ever uses it, its patches move into those folders by the same rules. No SimpleFOC file is in
Kiln's tree; checkouts go to `firmware/builds/` (ignored by git).

## 3. What SimpleFOC needs from its platform

Read off the pinned sources. The portable part (what we build):

`common/base_classes/{FOCMotor,CurrentSense,Sensor}.cpp`, `common/{foc_utils,lowpass_filter,pid,time_utils}.cpp`,
`communication/SimpleFOCDebug.cpp`, `StepperMotor.cpp`, `drivers/StepperDriver4PWM.cpp`,
`current_sense/GenericCurrentSense.cpp`, `sensors/GenericSensor.cpp`, and from the drivers
repository `encoders/MXLEMMING_observer/MXLEMMINGObserverSensor.cpp`.

It uses from "Arduino.h":

| Need | Used by | Shim |
|---|---|---|
| `micros()` (through `_micros()`) | PID, low-pass filters, loop timing, open loop, sensors (velocity), observer: each derives its own `dt` | `simplefoc_platform_micros()`, 32-bit wrap as on the MCU |
| `delay()`, `delayMicroseconds()` | `init()` (2 × 500 ms), `initFOC()` alignment, `Sensor::init()`, `GenericCurrentSense` offset calibration (1000 × 1 ms), `characteriseMotor()` | `simplefoc_platform_delay_us()` |
| `pinMode`, `digitalWrite` | `StepperDriver4PWM` enable pins | ignored / `simplefoc_platform_digital_write()` |
| `Print`, `Serial`, `F()`, `__FlashStringHelper`, `String`/`StringSumHelper` | `SimpleFOCDebug`, `FOCMotor::monitor()` | a minimal `Print` (no printf, so no float printf on the MCU); `Serial` writes to `simplefoc_platform_write()` |
| `abs()` on floats, `min()`/`max()` | `StepperDriver4PWM::setPwm`, the observer, `_atan2` | `using std::abs`; by-value templates. C's `int abs()` would silently truncate duty cycles |
| `fmod`, `fabsf`, `<stdint.h>` types | angle normalization, everywhere | libc |

And from its hardware API (`drivers/hardware_api.h`): `_configure4PWM()` and
`_writeDutyCycle4PWM()` only, forwarded to `simplefoc_platform_pwm4_configure/write()`. The other
PWM variants and the ADC API are not linked, so a build that needs them fails at link time
instead of running on a stub. Current sensing goes through `GenericCurrentSense` (a read
callback), the angle through `GenericSensor` (a read callback) or the observer.

**Result: it builds without the Arduino core and without modifying SimpleFOC**, with
`g++ -std=c++17 -fno-exceptions -fno-rtti -Wall` (two unused-variable warnings in SimpleFOC's
`CurrentSense.cpp`, none from our files). The one MIT patch (0001, section 6) is a bug fix, not
a build need: the build and the simulation run without it, but the observer then never starts
(section 5.4).

The shim (`klipper/creator5/motor/shim/`, about 300 lines): `Arduino.h` (declarations,
written from the Arduino API's documented behavior, not from its code), `arduino_shim.cpp`
(implementation) and `simplefoc_platform.h` (the C backend interface: micros, delay, text out,
four-PWM configure/write, enable pins). The host simulation provides the backend today; on the
MCU, Klipper's C code will (`timer_read_time()`, the power stage driver of layer 1).

## 4. Building it inside Klipper's firmware

Klipper's MCU build is C (`src/Makefile`, `scripts/` link step) with `-ffunction-sections
-fdata-sections`, `--gc-sections` and its own linker scripts. For a C++ static library:

- **Compile** SimpleFOC and the shim with `arm-none-eabi-g++ -std=c++17 -fno-exceptions
  -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit -mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16
  -mfloat-abi=hard` (Klipper's float ABI for the target), into `libsimplefoc.a` in `$(OUT)`. A
  small `src/motor/Makefile` fragment (in our Klipper patch) adds the rule and appends the
  archive to the link; `CONFIG_WANT_SIMPLEFOC` (selected by the Creator 5 board option) keeps
  every other build unchanged.
- **Link with `g++` semantics without libstdc++'s runtime**: Klipper links with `gcc`; add
  `-lsupc++` only if a pure-virtual or `operator new/delete` symbol is pulled in. SimpleFOC uses
  virtual functions (vtables need nothing at run time) and no `new`; our glue places the objects
  statically. Provide `__cxa_pure_virtual` (calls Klipper's `shutdown()`) and empty
  `operator delete(void*, size_t)` (referenced by virtual destructors) in our glue.
- **Static constructors**: SimpleFOC's objects have constructors. Klipper's start-up
  (`src/generic/armcm_boot.c`) leaves `__libc_init_array()` commented out, and its linker
  script (`armcm_link.lds.S`) discards `.init`/`.fini` and the ARM exception tables and doesn't
  place `.init_array` (read in OpenCreator's Kalico tree; to check on mainline at the
  `klipper.mk` commit). So no global C++ objects: our glue builds the motor objects with
  placement new in its init code, in Klipper's zeroed allocation. The second is also what makes the
  uninitialized members of v2.4.0's `FOCMotor` safe (section 6).
- **No blocking calls from Klipper tasks**: `StepperMotor::init()` waits 1 s, `initFOC()` and
  `GenericCurrentSense::init()` wait longer. Our glue doesn't call them at run time: it sets the
  fields they set (limits, `sensor_direction`, `zero_electric_angle`, `skip_align`, current
  sense offsets measured by layer 1 while the stage is off) and calls `enable()`. A non-blocking
  init is a patch to offer upstream (section 6).
- **Time**: every PID and filter calls `_micros()` and divides by its own `dt`. On the MCU we set
  each controller's fixed `Ts` (a public member) to the control period; that removes about ten
  timer reads and divisions per motor and period, and makes the loop deterministic.
- **Placement**: the current loop runs in the ADC end-of-conversion interrupt (layer 1), its code
  and data in ITCM/DTCM (`__attribute__((section(...)))` on the glue; SimpleFOC's objects via
  the archive's `.text` mapped to ITCM in our linker script fragment).
- `-Wl,--gc-sections` keeps only what is used: the monitor and debug printing go if
  `SIMPLEFOC_DISABLE_DEBUG` is defined (the MCU build does).

## 5. Simulation

`klipper/creator5/motor/sim/`: a two-phase hybrid stepper (PMSM equations with p = 50; R
1.7 Ω, L 2.6 mH, Kt 0.1729 N·m/A, the stock values), a load (J 3e-5 kg·m², rotor plus a 0.6 kg
carriage on a GT2 20-tooth pulley, 40 mm/rev; Coulomb friction 0.02 N·m, viscous 2e-5 N·m·s/rad,
detent 0.015 N·m), 24 V bus, a 0.24 V dead-time error, current sense with 10 mA rms noise and
12-bit quantization over ±5 A, 20 kHz, the PWM update one period after the sample (as on the
MCU). SimpleFOC's `StepperMotor` with `StepperDriver4PWM`, `GenericCurrentSense` and
`foc_current` torque control, current PI tuned by its own `tuneCurrentController()`.
1/16 microsteps (12.5 µm on the belt). Errors are against the continuous commanded path.

### 5.1 Current loop (rotor held, ideal angle)

| Bandwidth | Rise 10-90 % | Overshoot | Steady iq error | id |
|---|---|---|---|---|
| 500 Hz | 0.40 ms | 0.4 % | 4.4 mA rms | 3.5 mA rms |
| 1000 Hz | 0.15 ms | 15 % | 7.0 mA rms | 5.2 mA rms |
| 1500 Hz | 0.15 ms | 26 % | 11.2 mA rms | 7.5 mA rms |

The one-period PWM delay limits the bandwidth to about 1 kHz (used below). The steady errors are
the sense noise.

### 5.2 Step following

Angle mode (`MotionControlType::angle`, P_angle 250, velocity PI 0.2/20, about 180 Hz velocity
bandwidth) with the ideal angle from the model; open loop (`angle_openloop`, fixed 1.2 A) is
what stage B can do without a sensor.

| Move | Mode | Error rms / max (µm) | iq tracking (mA rms) |
|---|---|---|---|
| 50 mm at 500 mm/s, 20,000 mm/s² | staircase (steps as targets, no feed-forward) | 1306 / 1975 | 28 |
| | interpolated + velocity feed-forward | 29 / 77 | 27 |
| | + acceleration feed-forward (`feed_forward_current`) | 27 / 70 | (steps in the target) |
| | open loop | 122 / 304 | n/a |
| 50 mm at 150 mm/s, 5,000 mm/s² | staircase | 505 / 593 | 28 |
| | interpolated + velocity feed-forward | 7.9 / 22 | 10 |
| | open loop | 17 / 103 | n/a |
| 2 mm at 5 mm/s, 1,000 mm/s² | staircase | 19 / 31 | 21 |
| | interpolated + velocity feed-forward | 5.4 / 11 | 5 |
| | open loop | 15 / 103 | n/a |

- SimpleFOC's angle cascade fed Klipper's step positions directly lags by millimeters. The glue
  must rebuild the path between steps and its velocity from the step times (section 4.4 of the
  plan) and pass the velocity as `feed_forward_velocity`. Then a sensor-based loop follows to a
  few microsteps.
- Open loop rings at the stepper's own resonance (±250 µm on the fast move, the detent and the
  low damping); it is still a usable stage B, and its error at moderate speed is close to the
  closed loop's.
- d current stays below 13 mA rms in every closed-loop run; the peak phase current was 1.0 A.

### 5.3 The MXLEMMING observer, shadowing the fast and medium moves

The observer's electrical angle against the model's (rms, by speed):

| Speed (rev/s) | < 0.25 | 0.5-1 | 1-2 | 2-4 | 4-8 | 8-16 |
|---|---|---|---|---|---|---|
| Angle error (el. degrees) | 38-55 | 14 | 16 | 6-21 | 1.8 | 1.3 |

Above 4 rev/s (160 mm/s) it is good; below 1 rev/s it is unusable. With its flux linkage
derived from KV (its default) the error above 1 rev/s is 14-17° instead of 6-7° (section 5.5).

### 5.4 The observer in the loop (velocity mode)

- **Hand-over**: run on the model's angle to 4 rev/s, switch `linkSensor()` to the observer,
  ramp the target to zero over 4 s: it holds down to **0.30 rev/s (12 mm/s)** with the flux
  linkage set (15° rms before), 0.35 rev/s with the KV-derived one (22° rms), then loses the
  angle. Not usable for positioning at printing speeds' low end, and not at all at rest.
- **From standstill**: unpatched v2.4.0 never starts: `initFOC()` updates the observer with a
  zero flux estimate, `_atan2(0, 0)` is NaN, and the NaN stays in its `angle_track` for good.
  With patch 0001 it reaches 2 rev/s in this lightly loaded model after a stumble (about 0.15 s,
  angle errors up to 50°); that is luck of the noise, not a start-up method.

### 5.5 What breaks for two phases, and the patches it needs

1. **Clarke transform: nothing breaks.** The observer calls
   `CurrentSense::getABCurrents()`, which passes the phase currents through as α/β when the
   current sense is linked to a `StepperDriver`. (The plan expected a patch here; none needed.)
2. **Flux linkage from KV** is the three-phase line-to-line formula
   (`60 / (√3 π KV p 2)`). With the KV that makes `StepperMotor::estimateBEMF()` give the true
   back-EMF, it comes out √(2/3), 18 % low, and the per-axis clamp at ±flux linkage then distorts
   the angle (14-17° instead of 6-7°). Workaround: set `flux_linkage = Kt / p` (public).
   Patch: derive it for two-phase motors (or take it from Kt), in `init()`.
3. **Voltage used is the command, not what was applied**: the observer integrates
   `motor.Ualpha/Ubeta` of the previous `loopFOC()`, which the PWM applies one period later; the
   driver clamps each axis separately; dead time and switch drops are not in it. These are the
   low-speed error. Patch: an applied-voltage hook from the driver (one-period delay, clamp,
   optional dead-time compensation).
4. **No low-speed method**: a clamped open integrator with no correction loses the angle at
   about 12 mm/s and knows nothing at rest. This is the real gap for a stepper: a start-up and
   low-speed scheme (open-loop current drive with hand-over above a speed, then high-frequency
   injection or a model-based observer) is new work. Written from the papers in the plan
   (section 10) as an MIT contribution to SimpleFOC, as the plan intends, with a patent check
   for injection methods.
5. `_atan2(0, 0)` NaN (patch 0001).

## 6. MIT patches to SimpleFOC

| # | Repository | Change | State | Upstream |
|---|---|---|---|---|
| 0001 | Arduino-FOC | `_atan2()`: add `FLT_MIN` to the denominator, as its comment says (NaN at 0/0 kills the observer for good) | **written**, in `patches/Arduino-FOC/` | Offer: dev has the same bug |
| - | Arduino-FOC | `FOCMotor`: zero-initialize all state (`shaft_angle`, `shaft_velocity`, `electrical_angle`, the set points, `feed_forward_current/voltage`, `open_loop_timestamp`). On the stack they are garbage (Arduino sketches get away with it because their objects are globals, zeroed at start) | Not needed if the pin moves: dev `7ae4248` initializes the feed-forward members; the rest is offered then. Our glue builds objects in zeroed memory either way | Offer the remainder |
| - | Arduino-FOC | Single inductance → both axes: with `StepperMotor(pp, R, KV, L)` v2.4.0 leaves Ld `NOT_SET` and `tuneCurrentController()` sets the d gain to -12345 × L × 2π × bandwidth (d current at the voltage limit, 14 A in the model) | Fixed on dev (`05c2935`); until the re-pin we pass Ld = Lq | Already upstream |
| - | Arduino-FOC | `foc_current` cross-coupling uses `shaft_velocity`, which open loop sets to `velocity_limit` while the angle moves: garbage d/q voltages in open loop | dev disables the coupling (`b3e14ab`); for stage B we unset `axis_inductance` | Already upstream; a correct version (commanded velocity) to offer later |
| 0002 (to write) | Arduino-FOC-drivers | MXLEMMING: flux linkage for two-phase motors (5.5, item 2) | Next | Offer |
| 0003 (to write) | Arduino-FOC | Applied-voltage reporting from the driver (delay, per-axis clamp, dead time) for observers | With stage C | Offer |
| 0004 (to write) | Arduino-FOC | Non-blocking `init()`/`initFOC()` (state machine or a flag to skip the waits) | Before the MCU glue, or keep doing init in the glue | Offer |
| 0005 (to write) | Arduino-FOC | Voltage limit as a circle on the dq vector (now per axis, so up to √2 × the limit is asked and the driver clips each axis) | With stage B | Offer |
| later | Arduino-FOC-drivers | A low-speed sensorless observer for steppers (5.5, item 4) | Stage C/D | Offer |
| later | Arduino-FOC | A GD32H7 hardware driver | Only if it is generic; the board layer stays ours (GPLv3) | Maybe |

Everything here goes upstream except board specifics. Kiln-only behavior (limits, faults,
Klipper glue) stays in our GPLv3 code.

## 7. Cortex-M7 timing (estimate)

Not measured on an M7: no `arm-none-eabi-g++` on the build machine for this prototype. With one
on the `PATH`, `tools/test_creator5_simplefoc.sh` also builds the library for the M7 and prints
its size.

- Host (Ryzen 9 9950X, -O2): `loopFOC()` + `move()` in angle mode takes 120 ns with the ideal
  sensor, 150 ns with the observer, about 600-800 cycles at about 3.5 instructions per cycle, so
  about 2,000 instructions executed (static counts: `loopFOC` 305, `move` 152, PID 110 × 4
  controllers, low-pass 52 × 4, `setPwm` 93, `_sin` 55 × 4, the observer 150; about 12 float
  divisions and 2-3 `fmodf()` calls per period).
- Cortex-M7 at 600 MHz: dual-issue, single-cycle FPU ops, 14-cycle division, `fmodf()` in
  software (100-300 cycles). Estimate 2,500-3,500 cycles per motor per period with all loops at
  20 kHz: **4-6 µs per motor, 12-18 µs for three motors, 25-35 % of the 50 µs period.**
- With fixed `Ts` (no timer reads, no `dt` divisions), the angle and velocity loops downsampled
  to 5 kHz (`motion_downsample`), and angle normalization without `fmodf()`, the current loop
  alone is about 1,200-1,500 cycles: **2-2.5 µs per motor, 6-8 µs for three (12-16 %)**. The
  observer adds about 300 cycles per motor.
- Single-precision float throughout; two double promotions in the observer (`_2PI * 0.8` and
  similar literals), cheap on the GD32H7's double-precision FPU but worth a patch.

It fits, with margin once the timing reads go. The first thing to measure on the chip (DWT
cycle counter) in stage B.

## 8. Recommendation

- **Go with SimpleFOC for layers 2-3**: it builds unmodified without Arduino on a 300-line shim,
  its two-phase `StepperMotor` + `foc_current` path works on a 50-pole-pair stepper model (1 kHz
  current loop, about 7 mA rms tracking), and the cost fits three motors on the GD32H7.
- Pin v2.4.0 now with the workarounds above; re-pin to the next release (dev already has three
  fixes we hit). Send patch 0001 upstream.
- Stage B: SimpleFOC's open-loop angle mode with `foc_current` (cross-coupling off), the glue
  interpolating Klipper's steps. Then measure the loop time on the chip.
- Stage C: the MXLEMMING observer is good above about 4 rev/s (160 mm/s) only, and loses the
  angle below 12 mm/s. Sensorless closed loop for a printer needs a low-speed method that
  SimpleFOC doesn't have: that, not the framework, is the main open work, and what we offer back
  to SimpleFOC.
