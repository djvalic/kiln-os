<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# SimpleFOC on the Creator 5 main board

SimpleFOC is the motor control layers 2 and 3 of
[mainboard-firmware.md](mainboard-firmware.md) (section 4.3): a pinned dependency with Kiln's
MIT patches, built without the Arduino core on a small shim of ours. It started as a
feasibility prototype on a simulated two-phase hybrid stepper (sections 3-8); it now drives the
printer's X, Y and Z motors in the main board's Klipper firmware, under the step glue
([stepglue.md](stepglue.md)) and stage C ([stagec.md](stagec.md)).

Get it: `tools/fetch_simplefoc.sh` clones SimpleFOC at the pinned commits into
`firmware/builds/simplefoc/` and applies our patches (`SIMPLEFOC_SRC=` picks another
directory). `tools/build_mcu.sh --printer creator5 --stage-b` runs it before building the
firmware. The simulations build by hand with
`make -C klipper/creator5/motor/sim SIMPLEFOC=$PWD/firmware/builds/simplefoc` (`stepglue_sim` and
`stagec_sim` are the step glue's and stage C's).

Test it: `tools/test_creator5_simplefoc.sh [csv dir]` builds and runs the simulation with
thresholds. With the arm-none-eabi toolchain it also builds the M7 loop (section 7), and with
Python's `unicorn` and `pyelftools` (`KILN_PYTHON=` picks the interpreter) counts its
instructions. `python3 klipper/creator5/motor/sim/plot.py <csv dir>` draws the plots.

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
| `klipper/mcu-deps/simplefoc/patches/<repository>/NNNN-*.patch` | Kiln's changes to SimpleFOC, `git am` format, one folder per repository, numbered in writing order | **MIT** (SimpleFOC's), `SPDX-License-Identifier: MIT` in each message; the folder's `LICENSE` and `README.md` say so |
| `klipper/creator5/motor/shim/` | The Arduino stand-in and the backend interface | GPLv3 (ours) |
| `klipper/creator5/motor/simplefoc.mk` | The library build, shared by `sim/` and `m7/` | GPLv3 (ours) |
| `klipper/creator5/motor/sim/` | Motor model, scenarios, plot script, Makefile | GPLv3 (ours) |
| `klipper/creator5/motor/m7/` | Cortex-M7 build of the loop, a stand-in backend, link script, emulated instruction count (section 7) | GPLv3 (ours) |
| `tools/arm_toolchain.sh` | Finds the arm-none-eabi toolchain (shared with `tools/build_mcu.sh`) | GPLv3 (ours) |
| `tools/fetch_simplefoc.sh` | Fetch at the pins, apply the patches | GPLv3 (ours) |
| `tools/test_creator5_simplefoc.sh` | Build and run the simulation; then the step glue's test | GPLv3 (ours) |
| `klipper/creator5/motor/stepglue/`, `tools/test_creator5_stepglue.sh` | The step glue: Klipper's steps to SimpleFOC ([stepglue.md](stepglue.md), section 9 here) | GPLv3 (ours) |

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
`CurrentSense.cpp`, none from our files). Kiln's MIT patches (section 6) are fixes and
features, not build needs; the simulation uses their interfaces, so it builds only with them.

The shim (`klipper/creator5/motor/shim/`, about 300 lines): `Arduino.h` (declarations,
written from the Arduino API's documented behavior, not from its code), `arduino_shim.cpp`
(implementation) and `simplefoc_platform.h` (the C backend interface: micros, delay, text out,
four-PWM configure/write, enable pins). The host simulation provides the backend today; on the
MCU, Klipper's C code will (`timer_read_time()`, the power stage driver of layer 1).

## 4. Building it inside Klipper's firmware

Checked against mainline Klipper at the `klipper.mk` commit (`29d4ec2d`), and by the M7 build
in `klipper/creator5/motor/m7/` (section 7), which compiles and links the way Klipper does.
Klipper's MCU build is C (`Makefile`, `src/stm32/Makefile`) with `-O2 -ffunction-sections
-fdata-sections -flto=auto -fwhole-program -fno-use-linker-plugin` (`Makefile` lines 32-36),
linked with `-nostdlib -lgcc -lc_nano`, `--gc-sections` and its own script
(`src/stm32/Makefile` lines 35-36, `Makefile` line 40). For a C++ static library:

- **Compile** SimpleFOC and the shim with `arm-none-eabi-g++ -std=c++17 -fno-exceptions
  -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit -mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16
  -O2 -ffunction-sections -fdata-sections -DSIMPLEFOC_DISABLE_DEBUG` into `libsimplefoc.a` in
  `$(OUT)`. A small `src/motor/Makefile` fragment (in our Klipper patch) adds the rule and
  appends the archive to the link; `CONFIG_WANT_SIMPLEFOC` (selected by the Creator 5 board
  option) keeps every other build unchanged.
- **Float ABI: Klipper builds an M7 soft-float.** Its M7 flags are `-mcpu=cortex-m7` and
  `-mthumb` only (`src/stm32/Makefile` lines 28, 31, 33): no `-mfpu`, so GCC's default
  `-mfloat-abi=soft`, and newlib's soft-float library. A hard-float `libsimplefoc.a` does not
  link with it (`ld: ... uses VFP register arguments`, tried). Two ways:
  - `-mfloat-abi=softfp` for SimpleFOC: FPU instructions inside, soft-float calls between
    files. Links with Klipper as it is (tried); 64 bytes more code; each float argument
    crosses in core registers (a move each way). `m7/Makefile` builds it with
    `FLOAT_ABI=softfp`.
  - `-mfpu=fpv5-d16 -mfloat-abi=hard` for the whole GD32H7 build (one line in our GD32H7
    target's `CFLAGS-$(CONFIG_MACH_GD32H7)`), with newlib's hard-float library. Cleaner and
    what the numbers in section 7 assume; touches only the new target.
  Either way the FPU must be switched on (CPACR CP10/CP11) before the first float instruction.
  Klipper's STM32H7 start-up does that only in CMSIS `SystemInit()` under `__FPU_USED`
  (`lib/stm32h7/system_stm32h7xx.c` line 147-149, `lib/cmsis-core/core_cm7.h` line 101), which
  is 0 in a soft-float build; our GD32H7 start-up sets CPACR itself.
  Stage A took the second way: the GD32H7 build (MCU patch 0010) is hard float, links newlib's
  hard-float library and `-lm`, and `ResetHandler` sets CPACR before any other code
  ([mainboard-firmware.md](mainboard-firmware.md) "Stage A status").
- **Link**: Klipper links C with `gcc -nostdlib -lgcc -lc_nano`. Add `-lm` (SimpleFOC's
  `_normalizeAngle()` calls `fmod`; `logf` comes in with `characteriseMotor()`); newlib's
  `impure_data` adds 100 bytes of `.data`. No libstdc++ and no `-lsupc++`: SimpleFOC uses no
  `new`, and our glue provides `__cxa_pure_virtual` (calls Klipper's `shutdown()`) and empty
  `operator delete(void *)`/`(void *, size_t)` (named by the virtual destructors' vtables,
  never called). `m7/foc_loop.cpp` does this and links.
- **LTO**: Klipper compiles its C with `-fwhole-program` and no linker plugin, so a C function
  called only from the (non-LTO) archive is dropped as unused. The backend functions
  (`simplefoc_platform_*`) must be `__visible` (`src/compiler.h` line 14,
  `externally_visible`), like Klipper's IRQ handlers.
- **Static constructors: Klipper's start-up runs none.** `reset_handler_stage_two()` copies
  `.data`, clears `.bss` and calls `armcm_main()`; the call to `__libc_init_array()` is
  commented out (`src/generic/armcm_boot.c` lines 90-103: "Initializing the C library isn't
  needed..."). The linker script discards `.init`/`.fini` and the exception tables
  (`src/generic/armcm_link.lds.S` lines 67-75) and names no `.init_array`, so one would land as
  an orphan section that nothing runs. So no global C++ object with a constructor that does
  work: our glue builds the motor objects with placement new in its init code, in zeroed memory
  (`m7/foc_loop.cpp`). That also makes the uninitialized members of v2.4.0's `FOCMotor` safe
  (section 6). Objects whose constructor is constant and destructor trivial are fine (GCC
  fills them in at compile time). Our shim's `Serial` was not: `Print`'s virtual destructor
  made GCC register its destruction from a static constructor (and need `__dso_handle`);
  `Print` now has a protected, non-virtual destructor. `m7/m7.ld` fails the link if any
  `.init_array` entry is left; Klipper's linker script does the same for the GD32H7 build
  (MCU patch 0010: `.init_array` and `.ctors` must be empty).
- **No blocking calls from Klipper tasks**: `StepperMotor::init()` waits 1 s, `initFOC()` and
  `GenericCurrentSense::init()` wait longer (6 s in all in the M7 build's emulated start-up).
  With Arduino-FOC 0004 (section 6) the glue steps `initStep()`/`initFOCStep()` from a
  Klipper timer instead (5.7). The current sense's own `init()` (offset calibration, 1 s)
  is not covered: layer 1 measures the offsets while the stage is off and sets them.
- **Time**: every PID and filter calls `_micros()` and divides by its own `dt`. On the MCU we set
  each controller's fixed `Ts` (a public member) to the control period; that removes the timer
  reads and the divisions for `dt` (about 350 of 1150 instructions per period, section 7) and
  makes the loop deterministic.
- **Placement**: the current loop runs in the ADC end-of-conversion interrupt (layer 1), its code
  and data in ITCM/DTCM (`__attribute__((section(...)))` on the glue; SimpleFOC's objects via
  the archive's `.text` mapped to ITCM in our linker script fragment).
- `-Wl,--gc-sections` keeps only what is used: the monitor and debug printing go with
  `SIMPLEFOC_DISABLE_DEBUG`.

## 5. Simulation

`klipper/creator5/motor/sim/`: a two-phase hybrid stepper (PMSM equations with p = 50; R
1.7 Ω, L 2.6 mH, Kt 0.1729 N·m/A, the stock values), a load (J 3e-5 kg·m², rotor plus a 0.6 kg
carriage on a GT2 20-tooth pulley, 40 mm/rev; Coulomb friction 0.02 N·m, viscous 2e-5 N·m·s/rad,
detent 0.015 N·m), 24 V bus, a 0.24 V dead-time error, current sense with 10 mA rms noise and
12-bit quantization over ±5 A, 20 kHz, the PWM update one period after the sample (as on the
MCU). SimpleFOC's `StepperMotor` with `StepperDriver4PWM`, `GenericCurrentSense` and
`foc_current` torque control, current PI tuned by its own `tuneCurrentController()`.
1/16 microsteps (12.5 µm on the belt). Errors are against the continuous commanded path.
All of Kiln's patches (section 6) applied; the observers are told the PWM delay
(`pwm_update_delay` 1) and the model's dead-time loss (0.24 V). Observer angles are compared
with the rotor's at the sampling instant (before 2026-12-08 they were compared one period
later, which hid part of the delay error).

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

The observer's electrical angle against the model's (rms, by speed; fast, medium and slow
moves), with the patches, and as unpatched v2.4.0 gives it (the observer on the last command,
section P of the simulation's output):

| Speed (rev/s) | < 0.25 | 0.5-1 | 1-2 | 2-4 | 4-8 | 8-16 |
|---|---|---|---|---|---|---|
| Patched (el. degrees) | 2-8 | 2.1 | 1.2 | 0.7-1.0 | 0.9 | 0.6 |
| v2.4.0 (el. degrees) | 39 | 14 | 17 | 9 | n/a | n/a |

The low-speed error was the voltage: the observer integrated the last command, which the PWM
applies one period later, and without the dead-time loss (0.24 V against a back-EMF of 1.1 V
at 1 rev/s). With the flux linkage derived from KV by the unpatched three-phase formula the
error above 1 rev/s is 12.8° instead of 0.7° (medium move).

### 5.4 The observer in the loop (velocity mode)

- **Hand-over**: run on the model's angle to 4 rev/s, switch `linkSensor()` to the observer,
  ramp the target to zero over 4 s. Patched, with the model's own parameters, it **holds to
  standstill** (1.7° rms). Unpatched it lost the angle at 0.30 rev/s (12 mm/s). With the
  parameters off, as on a real motor: winding resistance 20 % above the value SimpleFOC has
  (a warm motor), lost at 0.06 rev/s (2 mm/s); dead time 50 % above the compensated value, lost
  at 0.15 rev/s (6 mm/s).
- At standstill the flux observer still knows nothing new (no back-EMF): holding there is the
  integrator not drifting in a model with exact parameters, not position sensing.
- **From standstill**: unpatched v2.4.0 never starts: `initFOC()` updates the observer with a
  zero flux estimate, `_atan2(0, 0)` is NaN, and the NaN stays in its `angle_track` for good.
  With Arduino-FOC 0001 it reaches 2 rev/s in this lightly loaded model; that is luck of the
  noise, not a start-up method.

### 5.5 What breaks for two phases, and the patches it needs

1. **Clarke transform: nothing breaks.** The observer calls
   `CurrentSense::getABCurrents()`, which passes the phase currents through as α/β when the
   current sense is linked to a `StepperDriver`. (The plan expected a patch here; none needed.)
2. **Flux linkage from KV** was the three-phase line-to-line formula
   (`60 / (√3 π KV p 2)`). With the KV that makes `StepperMotor::estimateBEMF()` give the true
   back-EMF, it comes out √(2/3), 18 % low. **Patched** (Arduino-FOC-drivers 0001): `init()`
   uses √2 when the current sense is linked to a stepper driver; the derived value now equals
   the model's.
3. **Voltage used was the command, not what was applied.** **Patched** (Arduino-FOC 0002,
   Arduino-FOC-drivers 0002): the motor keeps the voltage in effect during the last period
   (after the driver's limits, `pwm_update_delay` late), the observer integrates it less an
   optional dead-time loss. Each part alone does little (5.3); both together are the gain.
   On hardware the dead-time loss must be measured (it depends on the gate driver, dead time
   and current), and the result depends on it (5.4).
4. **No low-speed method**: what makes it work in the model is exact parameters. A real motor
   (resistance drifting with temperature, dead time not exactly known, saturation, detent) needs
   a start-up and low-speed scheme (open-loop current drive with hand-over above a speed, then
   high-frequency injection or a model-based observer with parameter adaptation). New work,
   written from the papers in the plan (section 10) as an MIT contribution to SimpleFOC, with a
   patent check for injection methods.
5. `_atan2(0, 0)` NaN (Arduino-FOC 0001).

### 5.6 Voltage limit (Arduino-FOC 0003)

Velocity target 30 rev/s, beyond what 24 V drives, current limit 2 A, model angle:

| Limit | Speed reached | d current | Peak phase current | Largest dq vector |
|---|---|---|---|---|
| Per axis (v2.4.0) | 30 rev/s | 2.3 A rms | 2.4 A | 33 V |
| Circle (`circular_voltage_limit`) | 21.6 rev/s | 7 mA rms | 0.3 A | 24 V |

Per axis, the d axis takes up to the full limit of its own (the cross-coupling term asks for it)
and the vector reaches √2 × 24 V: the driver clips the phases and 2.3 A of d current flows that
nobody asked for, over the current limit; field weakening by accident. With the circle the motor
runs at the speed its voltage allows. For the printer the circle is the safe choice; field
weakening, if ever wanted, is a deliberate d current set point.

### 5.7 Start-up (Arduino-FOC 0004)

Full start-up with alignment (direction and the sensor's zero unknown, the model's angle as the
sensor with an offset), the plant running during the waits:

| | Time | Longest call | Calls | Result |
|---|---|---|---|---|
| `init()` + `initFOC()` (blocking) | 4.12 s | 3,124 ms | 2 | CW, zero 0.615 rad (expected 0.615) |
| `initStep()` + `initFOCStep()` | 4.12 s | 0 | 1,010 | the same |

Both then hold position (0.02 µm rms). The current sense alignment (`driverAlign()`) still runs
within one step (none for `GenericCurrentSense`).

## 6. MIT patches to SimpleFOC

| # | Repository | Change | State | Upstream |
|---|---|---|---|---|
| `Arduino-FOC/0001` | Arduino-FOC | `_atan2()`: add `FLT_MIN` to the denominator, as its comment says (NaN at 0/0 kills the observer for good) | **written** | Offer: dev has the same bug |
| `Arduino-FOC/0002` | Arduino-FOC | Motors keep the voltage applied during the last PWM period (`Ualpha_applied`, `pwm_update_delay`; the stepper drivers report their limited output) | **written**, 5.3-5.5 | Offer, with drivers 0002 |
| `Arduino-FOC/0003` | Arduino-FOC | `circular_voltage_limit`: limit the dq vector's length, d first; `circular_q_min`, a share kept for q (off: 0) | **written**, 5.6 | Offer |
| `Arduino-FOC/0005` | Arduino-FOC | `circular_anti_windup`: what the circle cuts off an axis comes off that axis' current PI integral (back-calculation, never past zero; `PIDController::unwind()`), so the PIs can have the full range | **written**, stage C ([stagec.md](stagec.md), section 10, item 16); applies after 0003 | Offer |
| `Arduino-FOC/0004` | Arduino-FOC | Non-blocking `initStep()`/`initFOCStep()`; `init()`/`initFOC()` become them with waits; the three motor classes' copies of `init()` merged into `FOCMotor::initDriverStep()` | **written**, 5.7; applies after 0002 (context only) | Offer |
| `Arduino-FOC-drivers/0001` | Arduino-FOC-drivers | MXLEMMING: flux linkage from KV for two-phase motors | **written**, 5.5 item 2 | Offer |
| `Arduino-FOC-drivers/0002` | Arduino-FOC-drivers | MXLEMMING: integrate the applied voltage, optional dead-time compensation; David Molony's attribution note unchanged | **written**, 5.3-5.5; needs Arduino-FOC 0002 | Offer, with Arduino-FOC 0002 |
| `Arduino-FOC-drivers/0003` | Arduino-FOC-drivers | MXLEMMING: optional fixed sample time `Ts` (no `_micros()` read and division per update) | **written**, stage C ([stagec.md](stagec.md), section 3) | Offer |
| `Arduino-FOC-drivers/0004` | Arduino-FOC-drivers | MXLEMMING: optional nonlinear flux correction `flux_gain` (Lee, Hong, Nam, Ortega, Praly, Astolfi 2010), written from the paper; the attribution note unchanged | **written**, stage C ([stagec.md](stagec.md), section 3) | Offer |
| - | Arduino-FOC | `FOCMotor`: zero-initialize all state (`shaft_angle`, `shaft_velocity`, `electrical_angle`, the set points, `feed_forward_current/voltage`, `open_loop_timestamp`). On the stack they are garbage (Arduino sketches get away with it because their objects are globals, zeroed at start) | Not needed if the pin moves: dev `7ae4248` initializes the feed-forward members; the rest is offered then. Our glue builds objects in zeroed memory either way | Offer the remainder |
| - | Arduino-FOC | Single inductance → both axes: with `StepperMotor(pp, R, KV, L)` v2.4.0 leaves Ld `NOT_SET` and `tuneCurrentController()` sets the d gain to -12345 × L × 2π × bandwidth (d current at the voltage limit, 14 A in the model) | Fixed on dev (`05c2935`); until the re-pin we pass Ld = Lq | Already upstream |
| - | Arduino-FOC | `foc_current` cross-coupling uses `shaft_velocity`, which open loop sets to `velocity_limit` while the angle moves: garbage d/q voltages in open loop | dev disables the coupling (`b3e14ab`); for stage B we unset `axis_inductance` | Already upstream; a correct version (commanded velocity) to offer later |
| - | Arduino-FOC | `absoluteZeroSearch()` calls `angleOpenloop()`, which in v2.4.0 only moves `shaft_angle` and no longer sets a voltage: the index search doesn't turn the motor (read in the code, not tested; 0004 keeps the behavior) | To check on dev | Report |
| later | Arduino-FOC-drivers | A low-speed sensorless observer for steppers (5.5, item 4). Stage C ([stagec.md](stagec.md)) works around the low end in our own code (open loop below the crossover, the observer set to the commanded angle at rest); a standstill method (injection) is still open | Stage D | Offer |
| later | Arduino-FOC | A GD32H7 hardware driver | Only if it is generic; the board layer stays ours (GPLv3) | Maybe |

Patches are numbered per repository in writing order and applied with `git am` in that order.
Each message carries `SPDX-License-Identifier: MIT` and says what it fixes and how it was
tested. The patched files keep SimpleFOC's MIT license and notices; none of SimpleFOC's code is
in Kiln's GPLv3 files.

Everything here goes upstream except board specifics. Kiln-only behavior (limits, faults,
Klipper glue) stays in our GPLv3 code.

## 7. Cortex-M7 build and timing (estimate)

`klipper/creator5/motor/m7/`: SimpleFOC, the shim and a per-motor loop (`foc_loop.cpp`, three
motors as on the board, angle mode with `foc_current`, as in section 5) built with
arm-none-eabi-g++ 10.3 for the M7 (`-mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16
-mfloat-abi=hard -O2`, section 4) and linked like Klipper (`-nostdlib`, `--gc-sections`, a
script with Klipper's sections that refuses `.init_array`). `tools/test_creator5_simplefoc.sh`
builds it when it finds the toolchain (`tools/arm_toolchain.sh`, shared with
`tools/build_mcu.sh`).

**Size, three motors** (with Kiln's patches): text 13,208 bytes, data 100 (newlib's
`impure_data`), bss 2,444 (about 780 bytes per motor's objects, the inputs; with drivers 0003 and
0004, 72 bytes of text and two floats per observer more than before them). About 6 KiB of the
text is construction, init and calibration (`characteriseMotor()` alone 1.3 KiB, pulled in by
`tuneCurrentController()`; the init state machine), about 4.5 KiB the loop with the observer,
the rest open loop, helpers and libm. Without the patches: 11,976 bytes text, 2,204 bss.
`FLOAT_ABI=softfp` adds about 64 bytes.

**Loop cost**: `m7/count_cycles.py` runs the ELF in Unicorn's Cortex-M7 emulation (QEMU's
Thumb-2 and FPv5 decoding), steps one motor 400 periods with a turning rotor and counts the
instructions executed per period. The cycles come from a coarse cost model (0.5-1 cycle per
instruction for dual-issue or not, 14 per `vdiv.f32`, 1-2 per taken branch; code and data in
TCM, no cache misses, no interrupt entry). **Not measured on a chip.**

| Per motor and 20 kHz period | Instructions | Of them `vdiv` | Est. cycles | µs at 600 MHz | 3 motors, share of 50 µs |
|---|---|---|---|---|---|
| As used in section 5, angle input | 1,168 | 10 | 910-1,670 | 1.5-2.8 | 9-17 % |
| same, MXLEMMING observer as the sensor | 1,385 | 14 | 1,090-1,980 | 1.8-3.3 | 11-20 % |
| fixed `Ts`, motion loops at 5 kHz (`motion_downsample` 3), angle input | 815 | 7 | 620-1,130 | 1.0-1.9 | 6-11 % |
| same, observer | 1,028 | 11 | 800-1,440 | 1.3-2.4 | 8-14 % |

(With the patches; unpatched v2.4.0 was 1,146 / 1,348 / 792 / 987 instructions: the applied
voltage and the dead-time compensation cost 20-40 instructions.)

Where it goes (v2.4.0, angle input): the four PI(D) controllers 285 instructions (each reads
the timer and divides for `dt` and the derivative), the four low-pass filters 132, `loopFOC()`
133, `_sin`/`_cos` 140, `move()` 95, `setPwm` 53, `fmodf` in `_normalizeAngle()` 40 (newlib's
integer implementation; less than the 100-300 cycles assumed before), the timer reads 33. With
fixed `Ts` the controllers drop to 138 and the filters to 50. The observer adds about 220
(its update 145, `_atan2` 33, a second `fmodf`).

Single-precision float throughout, except two `double` literals in the observer (`_2PI * 0.8`):
one `vcvt` each way on the GD32H7's double-precision FPU.

The earlier static estimate (2,500-3,500 cycles) was pessimistic; the emulated count puts three
motors at 9-20 % of the period with everything at 20 kHz, under 15 % with fixed `Ts`. The
first thing to measure on the chip (DWT cycle counter) in stage B, with interrupt entry, flash
wait states (if the code is not in ITCM) and the ADC reads added.

## 8. Recommendation

Written at the feasibility stage; the plan below is the one that was followed.

- **Go with SimpleFOC for layers 2-3**: it builds without Arduino on a 300-line shim, its
  two-phase `StepperMotor` + `foc_current` path works on a 50-pole-pair stepper model (1 kHz
  current loop, about 7 mA rms tracking), it builds and links for the M7 the way Klipper links
  (13 KiB for three motors), and the emulated cost fits three motors on the GD32H7 (section 7).
- Pin v2.4.0 with Kiln's eight MIT patches (six, plus stage C's two to the observer) and the workarounds above; re-pin to the next release
  (dev already has three fixes we hit). Send the patches upstream (section 6).
- Build: a GD32H7 target with hard float and CPACR set at start-up, `-lm`, no static
  constructors, `__visible` backend functions (section 4).
- Stage B: SimpleFOC's open-loop angle mode with `foc_current` (cross-coupling off) and the
  circular voltage limit, the glue rebuilding Klipper's path from its steps and starting the
  motors with `initStep()`/`initFOCStep()`: done in simulation (section 9). Then measure the loop
  time on the chip.
- Stage C ([stagec.md](stagec.md), done in simulation): a hybrid with stage B's open loop, the
  observer with two more MIT patches, our PLL, identification and online estimation; it follows
  to 850 mm/s on 24 V in the model. What follows here was the starting point.
- Stage C's starting point: with the applied voltage and dead-time compensation the MXLEMMING
  observer is good to about 1 rev/s (40 mm/s) in the model, and holds lower with exact parameters. On a real
  motor its low end depends on how well R and the dead-time loss are known (2-6 mm/s with 20-50 %
  errors). Sensorless closed loop at rest and at the low end still needs a method SimpleFOC
  doesn't have: that, not the framework, is the main open work, and what we offer back to
  SimpleFOC.

## 9. The step glue (stage B)

[stepglue.md](stepglue.md): our C glue from Klipper's step pins to the SimpleFOC objects above,
with its command set and the interface to the board layer. It rebuilds the path from the step
crossings (Klipper steps where the path crosses the middle between two positions), extrapolates
1.5 periods ahead for the PWM delay, feeds the velocity, back-EMF and inductive drop forward,
and runs SimpleFOC with fixed `Ts`, the stepped start-up and no static constructors.

Against section 5.2, on step streams from Klipper's own `itersolve` and `stepcompress`: open loop
at 500 mm/s 44 µm rms (was 122 without feed-forward), at 150 mm/s 12 (was 17); the angle loop on
the model's angle 16 and 3.8 (was 29 and 7.9 on the exact path). The reconstruction itself costs
1-2 µm rms against the exact path through the same glue (5 with input shaping). Open loop at speed hits the bus
voltage (stepglue.md, section 4): above about 460 mm/s at 1.2 A the glue cuts the current to what
24 V can hold, and the current PIs get only the headroom the feed-forward leaves (without that,
2.5 A peaks at 1.2 A set).

M7: 16.6 KiB of text and 7.4 KiB of bss for three motors with the glue (13.1 and 2.4 for the loop
alone, section 7); 3,379 instructions per period for three motors in open loop, 8-15 % of the
period (estimate).

## 10. Stage C

[stagec.md](stagec.md): the observer (with Arduino-FOC-drivers 0003 and 0004) driving SimpleFOC's
current loop in torque mode on a frame our hybrid chooses, blended with stage B's open loop;
identification, online estimation, fallback and stall detection; results against open loop and
against a real angle sensor, the speed limits on 24 V, the robustness to parameter errors, the
M7 build, and the bench comparison with stock.
