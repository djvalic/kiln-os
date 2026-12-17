# Creator 5 main board firmware (plan)

The plan for Kiln OS's own firmware on the Creator 5's main board MCU, the GD32H7: mainline
Klipper with a GD32H7 chip layer and motor control written by us. It replaces Flashforge's
firmware and its closed motor library (`mclib`), which drives the X, Y and Z windings directly
from the MCU. This is step 4 of the port ([README.md](README.md), "The plan").

**State: stage A's chip layer is written and builds; stage B is wired into the firmware as a
build option and builds; nothing has been flashed** ("Stage A status" and "Stage B status"
below). The default main board build is stage A (no motor control). Written so far on the host
only: the stage S reset watchdog, the SimpleFOC study ([simplefoc.md](simplefoc.md)), stage B's
step glue in simulation ([stepglue.md](stepglue.md)) and its host module, and stage C's
sensorless closed loop in simulation ([stagec.md](stagec.md)). Every fact below says where it
comes from; most are not yet checked on our unit.

Clean-room note: this page describes hardware and behavior in our own words. Nothing here is
taken from Flashforge's binaries or from code derived from them; facts other projects found in
those binaries are cited as facts (section 10).

## 1. Ground rules

- **Mainline Klipper semantics.** The X, Y and Z motors stay ordinary Klipper steppers
  (`config_stepper`, `queue_step`, `set_next_step_dir`, `reset_step_clock`,
  `stepper_get_position`, `stepper_stop_on_trigger`). Homing, input shaper, step compression and
  the host's motion planning stay unchanged. What is new is the part of the firmware that turns a
  step position into winding currents, and a small command set of our own design to configure it.
- **No ports of other motor control code.** Not Flashforge's `mclib`, not OpenCreator's
  `src/c5_mclib.c` (its provenance isn't documented, and the repository has no license; see
  [klipper.md](klipper.md), "Deliberately not copied"), not the `recovered/` sources of
  Klipper4FlashForge/mcu-firmware, not STMicroelectronics' motor control SDK (its license allows
  ST parts only). Facts these projects found are fine, with a citation and a row in
  [../borrowed.md](../borrowed.md).
- **A fact-based reimplementation on an open framework.** The motor control is built on
  SimpleFOC (MIT, [simplefoc/Arduino-FOC](https://github.com/simplefoc/Arduino-FOC) and
  [Arduino-FOC-drivers](https://github.com/simplefoc/Arduino-FOC-drivers)), a widely used open
  library that already handles two-phase steppers (driver, current sense, motor, PID and
  filters, modulation). It is an upstream dependency, as Klipper and HelixScreen are: fetched at
  a pinned commit, built as it is, and changed only by patches against it under its own MIT
  license, offered upstream. What is specific to this board (pins, timers, sense scale,
  limits, how stock behaves) comes only from cited facts. Where SimpleFOC has no answer (a
  sensorless observer for a 50-pole-pair stepper), published work and other open projects fill
  in, in our own code. Not OpenCreator's `c5_mclib.c` or any reconstruction of `mclib`.
- **SimpleFOC's community is the one we build with.** It is the active open community for
  portable FOC that includes steppers; VESC's large community works on three-phase motors on its
  own hardware, ODrive's and moteus' on their companies' boards, MESC's is small. So the motor
  control is SimpleFOC's, and our stepper work on it (above all sensorless operation of a
  50-pole-pair stepper) goes into SimpleFOC as MIT patches, back to SimpleFOC for its review.
  VESC, ODrive and moteus are references for ideas, not code sources.
- **No mixed licenses in Kiln's tree.** Everything Kiln writes is GPLv3. Other-licensed code
  never gets copied into Kiln's files: it stays in its own project, used as a pinned dependency,
  and Kiln's changes to it are patches under that project's license (for SimpleFOC: MIT, in a
  patch folder of their own, as Kiln's other upstreams have).
- **Better than stock, measurably.** Stock has no watchdog, no shutdown handler for the motors,
  no firmware current ceiling and no guard against bad parameters (section 2.3). Each of those
  is an exit criterion below, not a later improvement.
- **License.** The firmware is GPLv3 (Klipper's). Code may come from GPLv3/GPLv2+ projects,
  from MIT, BSD and Apache-2.0 projects with their notices (Apache-2.0 only into GPLv3 files,
  [../borrowed.md](../borrowed.md)), never from a repository without a license.
- **Never brick the way back.** The chip's ROM boot loader is the recovery path (section 2.1).
  Nothing we write ever touches the option bytes, which are the only thing that could take it away.

## 2. The hardware: what is known

Confidence levels used below:

- **measured**: seen on our unit (bring-up, 2026-12-08).
- **stock dict / stock config**: read from the stock firmware's data dictionary or the stock
  Klipper configuration on our unit.
- **binary-derived**: found by another project in Flashforge's firmware image (MF, section 10).
- **OC code**: stated by OpenCreator's Kalico fork (`src/stm32/c5_mainboardgd*.c`,
  `src/stm32/gd32h7*.c`). Treat it as a claim to check, not as a measurement.
- **ours**: our own reading of the stock image's structure or our own arithmetic.

### 2.1 Chip, boot, flashing

| Fact | Value | Source | Confidence |
|---|---|---|---|
| Chip | GD32H757VMT6: Cortex-M7, 600 MHz, LQFP100 (ports A-E, PH0/PH1), 3840 KB flash. Stock's build calls it `gd32h757zg`, OpenCreator says GD32H737VGT6; neither is the part fitted | chip marking (photo, 2026-12-09); ROM boot loader's flash size | measured |
| Crystal | 25 MHz HXTAL, PLL0 to 600 MHz (5 MHz reference x 120) | OC code `gd32h7.c` | OC code |
| Image | 45.5 KB at 0x08000000, no Flashforge boot stage; initial SP 0x2400B340 (AXI SRAM), reset vector 0x080003B9; the fault vectors point into ITCM (below 0x400), about 28 KB of code runs from ITCM | our read of the vector table in `mainBoardGD.bin`; MF | ours / binary-derived |
| Host link | USART0, PA9/PA10, 230400 baud, to the X2600's UART2 (`ttyS2`) | stock dict; measured (identify) | measured |
| Boot loader | The GD32's ROM boot loader, over USART0. The X2600 drives BOOT0 (GPIO 50, PB18) and NRST (GPIO 49, PB17), the same GPIO numbers as the AD5X's main board | OpenCreator docs; stock update logs ("Reboot board to isp", erase and write from 0x08000000) | update logs seen; pins not checked |
| Watchdog | None in stock: `watchdog_init` is compiled in but never called | MF | binary-derived |
| Faults | Stock's fault handlers loop forever; the PWM timers and GPIO keep their last state until NRST or power-off | MF | binary-derived (consequence inferred) |
| Debug reads | Stock's dictionary has Klipper's `debug_read order=%c addr=%u` (and `debug_write`). In mainline it runs even in shutdown (`HF_IN_SHUTDOWN`) and reads one 8/16/32-bit word with interrupts off | stock dict; mainline `src/debugcmds.c` | stock dict |

**Is the ROM boot loader always there?** The GD32's boot loader is in ROM and can't be erased.
Whether it starts depends on the BOOT0 level at reset and on the option bytes (boot addresses,
security protection); a high security protection level would block it for good. So: it is
always there **as long as nobody writes the option bytes**. Stock's updates use it, so on a stock
unit it works. Our tools never send option byte, write-protect or read-protect commands, and the
first ROM session (section 3) only reads, including the option bytes, to confirm the state. The
X2600 drives BOOT0 and NRST on its own, so no firmware on the GD32, however broken, can lock us
out. (Checked in GigaDevice's documents: the boot addresses and protection levels, AN111 table
2-1 and AN126; the boot loader's command list is read from the chip by `kiln-flash-gd32
--identify`.)

### 2.2 Motor drive

| Fact | Value | Source | Confidence |
|---|---|---|---|
| Motors | X and Y: two-phase hybrid steppers, 200 full steps, 1.7 ohm, 2.6 mH, torque/back-EMF constant 0.1729 N·m/A (V·s/rad), run 1.8 A, hold 1.5 A. Z: run 1.3 A, hold 1.1 A, 2.4:1 gear. Bus 24 V | stock config `[mclib stepper_*]` | stock config |
| Sensing | Sensorless: no encoder; position from a back-EMF observer | MF; OC code | binary-derived |
| Loop | 20 kHz (50 µs), current PI in d/q with about 1 kHz bandwidth (Kp = L·2π·1000) | MF (from constants); OC code (`C5_PWM_TICKS` 15000 at a 300 MHz timer clock) | binary-derived / OC code |
| PWM | Four PWM outputs per motor, i.e. one per half-bridge leg (two H-bridges per motor). OC: motor 0 on TIMER3 CH0-3 (PB6-PB9, AF2), motor 1 on TIMER7 CH0-3 (PC6-PC9, AF3), motor 2 on TIMER1 CH0-3 (PA0-PA3, AF1), edge-aligned, the complementary outputs of TIMER7 unused, no break input set. MF: four channels each on GPIOA/B/C, TIMER7 and TIMER3, main output enable on TIMER0 and TIMER7. TIMER1 vs TIMER0 is unresolved | OC code; MF | conflicting |
| Current sense | Two ADC inputs per motor, one per phase. OC: PB1/PB0, PC5/PC4, PA7/PA6 on ADC0 and ADC1, sampled 120 timer ticks (0.4 µs) into each PWM period via TIMER2/TIMER4 and TRIGSEL, read by DMA (Y, Z) and the ADC interrupt (X). Zero offset taken from the first 2000 samples at start. Scale "4096 counts = 1.1 A, zero at 8192" (Kalico) | OC code; MF; SC | OC code / binary-derived |
| Sign | OC's board code tracks a sign per phase with every PWM update (`c5_mclib_acq_polarity`). Together with "zero at 8192" this leaves open whether the sense signal is bipolar (amplified shunt per phase, biased at mid-scale) or unipolar (shunt in each bridge's return, sign from the bridge state) | OC code | open |
| Motor names | Firmware motor 0 = `stepper_x` (virtual pins PJ4-PJ7), 1 = `stepper_y` (PJ0-PJ3), 2 = `stepper_z` (PJ8-PJ11); PJ3/7/11 read the stall flag; PH2/PH3 writes inhibit steps. The X2600-side names and the board's own labels don't line up one to one | MF; OC code; stock config | binary-derived |
| Enable | Current flows only while the enable pin is written 0; enabling snaps the field to a fixed electrical angle (45°) | MF | binary-derived |
| Extruder | The firmware knows an `extruder` motor (4th), but no PWM timer is set up for it; the Creator 5's extruder is on the toolhead board | MF; stock config | binary-derived |

What these numbers mean for the design (ours, from the stock config values): the X/Y winding has
an electrical time constant of L/R = 1.5 ms, and at 24 V the current can change by at most about
9 A/ms. At 600 mm/s along X (rotation distance 40.318 mm) a motor turns 14.9 rev/s, 744 Hz
electrical (50 pole pairs). Its back-EMF is then about 16 V, the inductive drop at 1.8 A about
22 V and the resistive drop 3 V: about 29 V would be needed against a 24 V bus. So the top of the
speed range is **voltage-limited**, and on CoreXY diagonals a motor runs up to √2 faster. How
well the controller handles that region (the current angle, the voltage limit, no windup)
decides the usable acceleration at speed; it is where FOC earns its keep over open-loop
stepping.

### 2.3 Inputs, heaters, other outputs

| Fact | Value | Source | Confidence |
|---|---|---|---|
| Analog inputs | Polled on ADC2 (12-bit, ADC_MAX 4095). Valid pins and channels: PC2 0, PC3 1, PF9 2, PF7 3, PF5 4, PF3 5, PF10 6, PF8 7, PF6 8, PF4 9, PC0 10, PC1 11, PA0 12, internal temperature 18 | stock dict (ADC_MAX); MF (table) | binary-derived |
| Thermistors | Bed PC3 (Generic 3950, 4.7 kΩ pull-up, max 130 C); chamber PC1; PTC heater element (`ptcTemp`) PC0, open on our unit | stock config; measured (bring-up) | measured |
| Heaters | Bed PD2, chamber PE13 (stock caps it at 80 %). Soft PWM through `config_digital_out` (stock has no `config_pwm_out`); `max_duration` is supported | stock config; stock dict | stock dict |
| Stock deviation | Stock's `queue_digital_out` moves a late event to now + 5 ms instead of shutting down | MF | binary-derived |
| Range check | An out-of-range analog reading on stock: the board went quiet about 5 s later, `M112` and `reset` still worked. MF reads stock's path as a normal Klipper shutdown ("ADC out of range"), so this may have been a shutdown that our host didn't report, not a hang. Either way no heater may run on stock firmware | measured; MF | measured, cause open |
| Other outputs | Chamber light PB5, board fan PD14, heater controller fan PE14, chamber fans PE11, PD12, PB10, PE5; PH2/PH3 held low (stock names them TMC enables; MF: they inhibit steps) | stock config; MF | stock config |
| Inputs | X endstop PA15, front door PE0 | stock config; measured | measured |

### 2.4 Not known (what this plan needs answered)

1. **Chip and package**: done, GD32H757VMT6 (LQFP100) from the marking ([hardware.md](hardware.md) §12); patch 0010 offers ports A-E only.
2. **Clock and power configuration** the board needs: crystal frequency, the GD32H7's supply mode
   (LDO or DC-DC, set once per board design; a wrong setting is a known way to make an H7-class
   part refuse to run until the ROM boot loader is used), voltage scaling, wait states.
3. **Power stage per motor**: discrete MOSFETs with gate drivers, or integrated H-bridge chips;
   what each PWM input does (half-bridge leg, enable, phase); built-in dead time; what the bridge
   does when its inputs float (GD32 in reset or in the ROM boot loader) and when they are both low.
4. **Current sense chain**: shunt values and where they sit (per phase or per bridge return),
   amplifier gain and bias, bipolar or unipolar, bandwidth, ADC channel per phase, sampling point
   in the PWM period.
5. **Fault signals**: does any bridge or amplifier have a fault, overcurrent or overtemperature
   output, and does it reach a GD32 pin (ideally a timer break input)? Can a GD32 comparator see
   the sense signals (a hardware overcurrent trip)?
6. **Bus voltage and temperature**: is the 24 V bus measured on an ADC channel? Is there a
   temperature sensor near the power stage?
7. **Which timer drives which motor** (TIMER1 or TIMER0, see 2.2), and which physical motor is
   on which connector.
8. **Heaters**: are the bed and chamber heaters 24 V or mains through a relay or SSR; output
   polarity; any thermal cutoff fitted; what PD2/PE13 do while the GD32 is in reset.
9. **SWD**: is there a header, where, and does stock reconfigure PA13/PA14 (SWDIO/SWCLK) as GPIO?
10. **Option bytes**: boot addresses, protection level, any write protection set by stock.

## 3. Finding the rest, safely

Rules for every step in this section:

- **Read only.** No flash or option byte writes, no `debug_write`, no ROM boot loader command that
  erases or writes. The tools for this section are built read-only (a command allowlist), not
  just used carefully.
- **No heaters, low current.** No heater is configured on stock firmware (2.3). Motors only at the
  draft config's lowered currents ([klipper.md](klipper.md), "Testing on the hardware" step 2).
- **Power under remote control.** The unit's HA plug cuts power for recovery
  ([bring-up.md](bring-up.md)); a hung GD32 can also be reset from the X2600 by NRST.
- **Never halt the core with a motor energized** (SWD). A halted core leaves the bridges at their
  last duty with no current control.

### Methods, cheapest first

**M1. Photographs and markings (no power).** Both sides of the main board, in macro: the GD32's
marking, the crystal, every part between the GD32 and the motor connectors (bridges, gate
drivers, amplifiers, shunts and their resistor codes), the heater switching parts, any 4-, 5- or
10-pin header near the GD32 (SWD), test points. Then, with the board unpowered, a meter in
continuity mode from the GD32 pins named in 2.2 to the bridge inputs and from the sense inputs
back to the shunts. Answers 1, 3, 4, 5, 6, 8, 9 in part.

**M2. Register dump through stock's `debug_read`.** The bring-up system (Kiln's kernel with the
MCU ports on) runs mainline Klipper's host or `klippy/console.py` against the stock firmware and
reads the GD32's configuration registers: GPIO mode, output type, speed, pull, alternate function,
output and input data for every port; the clock controller (oscillator, PLL, bus prescalers,
peripheral clock enables); the power controller; each timer's control, mode, channel, compare,
prescaler, period and break/dead-time registers; the ADCs' control and sequence registers; DMA,
DMAMUX, TRIGSEL and SYSCFG routing; the flash controller's option byte status; the debug ID
register. Addresses come from the GD32H7 user manual. A script of ours with a fixed list, not a
free-form peek:

- **Read a peripheral only if its clock enable bit is set** (read the clock controller first). An
  unclocked or unmapped address faults, and stock's fault handler hangs with outputs as they were.
- **Never read data registers with side effects**: USART data, ADC data, SPI/I2C data, any
  clear-on-read status. Reading an ADC data register could take a sample from stock's motor loop.
- Two states: (a) after power-on, stock firmware unconfigured, motors disabled; (b) with the draft
  config's motor setup sent and the motors enabled at low current, standing still. Diffing the two
  shows what enabling a motor changes (which timer channels, which pin levels), without reading
  any of stock's internals.

The script is `kernel-ingenic66/creator5/mainboard-dump.py`, its list and how to run it in
[mainboard-dump.md](mainboard-dump.md).

Answers 1 (ID), 2, 7, 9 (PA13/PA14 mode), most of 3 and 4 (which pins, which timer modes,
polarity, dead time, sampling point), 5 (break inputs enabled or not) and 10 (option byte status
register).

**M3. A read-only ROM boot loader session.** Our own tool (section 4.4) in a read-only build:
BOOT0 high, NRST pulse, sync, then only the "get commands", "get version", "get ID" and "read
memory" commands (the ID, the option byte area and the application flash, to compare with
`mainBoardGD.bin`), then BOOT0 low and NRST again to start stock. This confirms the boot loader
path, the GPIO numbers and polarity, the chip ID and the protection state on our unit before
anything depends on them. While the GD32 sits in the boot loader all its pins float: measure in
the same session that no winding carries current (bench supply current, or a clamp probe) and
that the heater outputs stay off. Stock does the same thing at every update, so this is low risk,
but it is exactly the state our own flashing will put the board in.

**M4. SWD, if a header exists.** A CMSIS-DAP probe reading memory **without halting** (the
debug port reads the bus while the core runs) gives the same registers as M2, without stock's
fault handler in the way. Halting, breakpoints, flash and option byte writes are out. If stock
uses PA13/PA14 as GPIO, attaching needs connect-under-reset, which runs nothing of stock's
firmware and is then fine for reads. Optional: M2 covers almost everything.

**M5. Scope and meter on the running stock firmware.** With the motors enabled at low current,
standing and then moving slowly ([klipper.md](klipper.md) test order step 5):

- each PWM pin: frequency, edge or center alignment, polarity, the dead time at the bridge,
  the idle level with the motor disabled;
- each sense signal: bias with no current, waveform during a PWM period, the sampling instant
  (relative to the PWM edges);
- phase current with a current probe (or across the shunt) against the sense signal, which gives
  the gain from two or three current levels;
- the bus voltage ripple at the bridge under load;
- the heater outputs only with the heater disconnected, as a logic level, and only after stock's
  ADC behavior is understood.

| Unknown (2.4) | M1 photos | M2 debug_read | M3 ROM | M4 SWD | M5 scope |
|---|---|---|---|---|---|
| 1 chip | marking | ID register | get ID | ID register | |
| 2 clock, power | crystal marking | clock, power registers | | same | |
| 3 power stage | parts | pin modes, timer modes | float state | same | PWM, dead time |
| 4 current sense | shunts, amplifier | ADC routing, sample timing | | same | bias, gain, timing |
| 5 fault signals | traces | break input setup, input pins | | same | |
| 6 bus voltage, temperature | divider, sensor | analog channels in use | | same | |
| 7 timer per motor | traces | timer state per motor | | same | which winding moves |
| 8 heaters | parts | pin modes | float state | | logic level |
| 9 SWD | header | PA13/PA14 mode | | attach | |
| 10 option bytes | | option byte status | read | read | |

**Exit for this stage (stage 0):** every row of 2.4 answered or explicitly accepted as unknown
with a reason, written into [hardware.md](hardware.md) with its source, and a decision on the
safe state of every motor and heater pin (section 6.1).

## 4. Architecture

### 4.1 Where the code lives

| Piece | Place |
|---|---|
| GD32H7 chip layer and our motor control | Klipper MCU patches in `klipper/mcu-patches/creator5/` (0010 chip layer, 0011 motor outputs held off, 0012 the power stage driver under the step glue), `CONFIG_MACH_GD32H7`, the board option `GD32H7_CREATOR5_MAINBOARD` and the motor control option `GD32H7_CREATOR5_MOTORS` (off by default), kept out of the AD5X image; the glue itself in `klipper/creator5/motor/` |
| Register definitions | Our own `src/stm32/gd32h7.h` (in patch 0010), written from GigaDevice's user manual and library headers (addresses and bit positions only; no library file is copied) |
| Host module | `klipper/creator5/extras/creator5_motor.py` (for our firmware; `creator5_mclib.py` stays for stock's), with its test `tools/test_creator5_motor.py` |
| Firmware build | `tools/build_mcu.sh` with a Creator 5 main board config |
| Flasher | `tools/flash_gd32.py` (`kiln-flash-gd32` on the Creator 5 image): our own ROM boot loader client (the USART protocol GigaDevice's boot loader speaks, STM32 AN3155's command set), BOOT0/NRST on GPIO 50/49 with the AD5X's `tools/flash_n32.py` through the shared `tools/mainboard_isp.py`; `--identify`, `--read` and `--verify` read only (M3); never sends option byte or protection commands ("The flasher" in section 5) |
| Control math tests | Plain C, compiled and run on the build machine by a `tools/test_*` script, against a motor model of our own |

### 4.2 The chip layer: OpenCreator's port or our own

OpenCreator's GD32H7 port (`src/stm32/gd32h7.c`, `gd32h7.h`, `gd32h7_adc.c`, `gd32h7_gpio.c`,
`gd32h7_serial.c`, `gd32h7_watchdog.c`, about 1,200 lines, GPL-3.0) was judged "adapt" in the
review. Against writing our own from GigaDevice's user manual and Klipper's stm32 code:

| | Adapt OpenCreator's | Write our own |
|---|---|---|
| Work | Less: it runs on the board today | 1-2 weeks more |
| Provenance | GPL notice but no named author; its MPU setup says it mirrors stock's | Ours, from the manual |
| Chip | Hard-coded GD32H737VGT6, ports A-E only | Written for the part M1/M3 find, both packages selectable |
| Register text | GigaDevice SDK idiom typed in by hand, notice missing | GigaDevice's headers used as they are, notice kept |
| Upstream Klipper | Hard to offer: unknown author | Possible later |

**Decision: write our own chip layer**, reusing Klipper's generic Cortex-M code (`generic/armcm_*`)
and the stm32 files whose register layout matches the GD32H7's (to check per peripheral: GPIO and
USART look compatible). OpenCreator's port is a reference for values known to work on this board
(PLL settings, TCM wait states, the MPU region for DMA buffers); each value used is a fact with a
row in [../borrowed.md](../borrowed.md). If a piece ends up the same as theirs anyway, it is
taken with an `Origin:` header instead of being retyped.

What the chip layer must have for stage A: clocks and power, SysTick/DWT timing (`armcm_timer`),
USART0 at 230400 (Klipper's serial), GPIO, ADC2 for analog inputs with Klipper's range check, the
FWDGT watchdog, the reset command, a fault handler (6.3), the MPU and caches set so DMA buffers are
not cached.

### 4.3 Motor control layers

1. **Power stage driver** (board specific): the timers, the PWM pins, the sense ADC triggering and
   DMA, `stage_off()` (6.1). Knows nothing about motors.
2. **Current loop**: two PI controllers in the rotating frame of the commanded or estimated angle,
   back-EMF feed-forward, a voltage limit (circle, no integrator windup), dead-time handling, at
   20 kHz.
3. **Commutation**: where the current vector points. Stage B: the commanded angle from the step
   position. Stage C: the rotor angle from an observer, with the load angle controlled.
4. **Supervisor**: current, voltage, sense and timing limits (section 6), always on, separate from
   the loops it checks.
5. **Klipper glue**: virtual step/dir/enable pins, our commands, status and capture.

Layers 2 and 3 are SimpleFOC itself: its motor class with its `foc_current` torque mode, its
current sense and its PID and low-pass filter classes, and its stepper support with four PWM
outputs per motor (`StepperMotor`, `StepperDriver4PWM`). SimpleFOC is C++ written against a small
platform layer (time, PWM, ADC; normally the Arduino core); here it is built as a static library
inside the Klipper firmware build (C++ without exceptions or RTTI), and the Arduino core is not
used: a thin bridge of ours provides SimpleFOC's platform functions on the GD32H7 and connects it
to Klipper's C (step input, commands, status). The bridge and layers 1 and 4 are Kiln's own,
GPLv3 (SimpleFOC leaves protection to the application). Where SimpleFOC needs a change (two-phase
handling in the observer, a GD32H7 driver), it is a patch to SimpleFOC under MIT, offered
upstream.

A hybrid stepper is a two-phase synchronous motor with 50 pole pairs, so the two phase currents
are the α/β currents directly (no Clarke transform); the textbook PMSM equations apply with
p = 50. That is the basis for stages B to D, from textbooks and open projects (section 10), not
from stock.

### 4.4 How Klipper talks to it

**Steps.** Each motor gets three virtual output pins (`motor0_step`, `motor0_dir`,
`motor0_enable`, ... `motor2_*`) through Klipper's pin enumeration, and one virtual input,
`motor0_stall`. Klipper's own stepper code toggles the step pin; our pin handler adds one
microstep to the motor's commanded position and stamps it with the step's scheduled time,
which `stepper_event()` records for it (MCU patch 0023, `stepper_event_time`). Stage B
interpolates between steps from those time stamps. Stamping on arrival, as first built, didn't
hold: the control interrupt (about 22 µs of each 50 µs period, at a higher priority) held steps
off by up to 22 µs, and at 600 mm/s the step after a late one came 2-4 µs behind it ("Motor
steps too close"; [stepglue.md](stepglue.md), section 2).

Names are our own, not stock's `PJ*` pins: a stock config won't load by accident on our
firmware, and our config can't be loaded on stock's.

As built for stage B ([stepglue.md](stepglue.md)): each toggle is one step (the host must step on
both edges, `step_pulse_duration: 0.0000001`), and the glue extrapolates past the newest step by
default instead of interpolating behind it: in the simulation, on Klipper's own step streams,
that follows as well as the exact path without making the motor late, so the `stepper.c` hook
isn't needed.

**Commands (our design).** Units are SI-derived integers, ranges checked in the firmware, an out
of range value is a config error (Klipper shutdown at config time), never clamped silently:

| Command | Purpose |
|---|---|
| `config_motor oid=%c channel=%c` | Binds a power stage channel (0-2) to an oid. Refused for a channel the board doesn't have |
| `motor_set_params oid=%c r_mohm=%u l_uh=%u ke_uvs=%u` | Winding resistance, inductance, back-EMF constant (µV·s/rad). Refused if 0 or outside the board's plausible range |
| `motor_set_current oid=%c run_ma=%hu hold_ma=%hu hold_delay_ms=%hu` | Currents. `run_ma` above the board limit is refused; hold at most run |
| `motor_set_mode oid=%c mode=%c` | 0 off, 1 open-loop current control (stage B), 2 field-oriented (stage C) |
| `motor_set_stall oid=%c load_angle_mdeg=%u filter_ms=%hu` | Stall detection (stage D), 0 = off |
| `motor_set_damping oid=%c ...` | Resonance damping gains (stage D, defined then) |
| `motor_query oid=%c` → `motor_state oid=%c flags=%c fault=%c i_max_ma=%hu vbus_mv=%hu` | Status: enabled, faulted, stalled; peak current since last query; bus voltage if measured |
| `motor_capture oid=%c ...` → bulk data | Current and voltage samples for tuning, through Klipper's bulk sensor framework (as the accelerometers use) |

The firmware declares its limits as constants (`MOTOR_MAX_CURRENT_MA`, `MOTOR_CHANNELS`,
`MOTOR_CONTROL_HZ`), the host reads them and checks the config against them, and the firmware
enforces them again (section 6.2).

Stage B's set as implemented ([stepglue.md](stepglue.md), section 6): `config_motor` carries the
motor values above and the timing lead (no separate `motor_set_params`), `motor_set_current` and
`motor_set_mode` as above, `motor_query` answers `motor_status` with the position, the peak
current, the longest control period and how often the bus voltage limited the current. The limit
constants are not declared yet (the firmware enforces them; `STEPGLUE=1` marks the command set).

**Stock command compatibility: no.** Kiln doesn't run Flashforge's host module, so nothing needs
`config_mclib` and friends. A shim would carry stock's unit quirks (the double-scaled stall
threshold, the amps/milliamps hold check, `stallthrs=0` meaning off) and its unguarded inputs into
our firmware, and would let a stock config look valid on firmware that behaves differently. The
host module `creator5_mclib.py` stays for stock firmware only, and refuses to run when the
firmware lacks the stock commands (it already does); `creator5_motor.py` refuses the other way
round.

## 5. Stages

Each stage ends with its exit criteria met on the bench (section 6.4) before the printer, and on
the printer before the next stage starts.

### Stage S: a host-side reset watchdog for the stock firmware (now, before any of the stages below)

The printer runs Flashforge's main-board firmware until stage B is done, possibly for months, and
that firmware has no watchdog: a hang keeps enabled motors energized and the bed and chamber
heater outputs at their last level (section 2.3). The X2600 is wired to the GD32's reset and boot
pins, so Kiln can bound that hang from the Linux side: reset the main board when it stops
answering. Our own code throughout; no borrowed code.

**The pins.** GPIO 50 is BOOT0 and GPIO 49 is NRST on the AD5X (Kiln's `tools/flash_n32.py` and
`ad5x-mcu` already drive them through sysfs); OpenCreator reports the same numbers on the
Creator 5 (docs/borrowed.md, not checked on our unit). BOOT0 stays low at all times, so a reset
always starts the application, never the ROM boot loader.

**Design.**
- **Trigger: Klipper loses the main board.** A small Klipper extra of ours
  (`creator5_mainboard_guard`) watches for "Lost communication with MCU 'mcu'" (no reply for
  about 5 s) and then holds NRST low for 200 ms with BOOT0 low. A normal shutdown is not a
  trigger: the firmware reports it and its own shutdown path turns the motor enables off.
- **At every start.** A start script pulses NRST once before Klipper starts, so a main board left
  hung by an earlier crash or a reboot of the X2600 alone starts fresh. (Whether a reboot of the
  X2600 resets the boards by itself is not known; this makes it not matter.)
- **By hand.** A `MAINBOARD_RESET` G-code command and a `kiln-mainboard-reset` shell command for
  the same pulse.
- **Guards.** Never drives BOOT0 high; at most one automatic reset per 30 s, then it stops and
  says why (no reset loop against a board that keeps dying); takes the same lock as the flashing
  tools, so it never fires during a flash; logs every reset with its reason.
- **After the reset** Klipper is in shutdown, the board comes back unconfigured, and
  `FIRMWARE_RESTART` (by the owner, or Klipper's own restart when configured) brings it back.

**Implemented, not yet verified on hardware.** What is in the tree:

| Part | Where |
|---|---|
| The pulse, the one place that drives the pins | `kiln-mainboard-reset` (`buildroot/board/creator5/mainboard-reset/`, installed as `/usr/bin/kiln-mainboard-reset` by `board/creator5/post-build.sh`; the AD5X build never runs that script) |
| At every start | `S59kiln-mainboard-reset`: claims the pins, gives group `klipper` NRST's `value` (BOOT0 stays root's), one pulse; nothing with `/data/ad5x/mainboard-reset.disable`; no pulse while the lock is held |
| Klipper's trigger and `MAINBOARD_RESET` | `klipper/creator5/extras/creator5_mainboard_guard.py`, on by default in the draft `creator5.cfg` (`[creator5_mainboard_guard]`, `auto_reset`) |
| Tests | `tools/test_mainboard_reset.sh` (a fake sysfs tree, every pin write traced), `tools/test_creator5_mainboard_guard.py` (a stand-in printer) |

How it works:
- **Claiming without a glitch.** Exporting a sysfs GPIO doesn't change the pin. Writing `out` to
  `direction` drives it low at once (on NRST, a reset), and `value` can't be written while the pin
  is an input. So an input is made an output with `high` or `low`, which set the direction and
  the first level together: NRST at the level it reads (its pull-up's 1), BOOT0 always `low`. An
  output keeps its direction and level. Any write that would drive BOOT0 high is refused in the
  script itself.
- **The pulse.** Under the lock: BOOT0 low (driven by root; user `klipper`, which can't write it,
  checks that it reads as a low output and refuses otherwise), NRST 0, 200 ms, NRST 1, BOOT0 low
  again. A signal during the pulse releases NRST before the script ends.
- **The Klipper hook.** `mcu.py`'s `check_timeout` calls
  `printer.invoke_shutdown("Lost communication with MCU 'mcu'")` when the main board misses its
  clock queries for about 5 s, and every `klippy:analyze_shutdown` handler receives that message.
  The guard matches it exactly (the MCU's own "MCU shutdown", a spontaneous restart, M112 and the
  other boards don't match) and starts `kiln-mainboard-reset --auto` from a reactor callback, as
  shutdown handlers may not pause. Klipper shuts down once: when it is already in shutdown for
  another reason, a later loss of the main board raises no event (`MAINBOARD_RESET` by hand then).
- **`MAINBOARD_RESET [REASON=...]`.** Works in shutdown. Refused while a print runs or is paused;
  when Klipper is ready it shuts Klipper down first (the board's emergency stop; Klipper doesn't
  then count the reset as a lost board). Status: `printer.creator5_mainboard_guard` with
  `auto_reset`, `last_reset`, `last_reason`, `last_result` (`running`, `done`, `rate_limited`,
  `lock_held`, `failed`) and `resets`.
- **Rate limit.** An automatic pulse is refused when the last pulse of any kind (in
  `/run/kiln/mainboard/last`, seconds since boot) was under 30 s ago; by hand there is no limit.
- **Lock.** `/run/kiln/mainboard/lock`, taken with `flock`. The main board's flasher,
  `kiln-flash-gd32` ("The flasher" below), holds it from before it touches BOOT0 or NRST until
  BOOT0 is low again; no pulse happens in between.
- **Logs.** Each pulse and each refusal with its reason: `/data/ad5x/kiln-log/mainboard-reset.log`
  (trimmed to 64 KiB at start), `/run/kiln/mainboard/log`, syslog, the boot trace (root on an
  installed slot), and `klippy.log` plus the console for the guard's.
- **Only on a Creator 5.** Both scripts refuse on any image whose os-release codename isn't
  `Creator5` or `Creator5Pro` (`lib/printer.sh`, `kiln_creator5`).

**Before it is trusted: the checklist** (each step with the user present, motors disabled, no
heater configured). The image pulses at every start, so the first boot of a stick with it is made
with `/data/ad5x/mainboard-reset.disable` in place (the bring-up stick's `data.img`); with it the
pins are left alone.
1. Read-only, pins left alone (the disable file in place): `cat /sys/kernel/debug/gpio` (debugfs
   mounted) and `kiln-mainboard-reset --status` give GPIO 49/50's state under stock, before any
   export. Then `kiln-mainboard-reset --setup` as root and the same two again: both outputs, NRST
   still high, BOOT0 low, Klipper `identify` on `/dev/ttyS2` still answering (no reset). If 49/50
   don't look like NRST and BOOT0 (not claimed by another driver, NRST reading 1), stop.
2. One pulse with the board idle: `kiln-mainboard-reset --reason "check 2"`. Klipper `identify`
   stops answering, then answers again with the stock application (its dictionary, not the ROM
   boot loader), in a measured time; then the start script's pulse (remove the disable file and
   reboot, or `/etc/init.d/S59kiln-mainboard-reset start`) and `MAINBOARD_RESET` from Klipper the
   same way.
3. The known hang (the open PC0 input, docs/creator5/bring-up.md), with Klipper and the guard
   running: the guard logs "Lost communication with MCU 'mcu'", pulses, and the board answers
   again after `FIRMWARE_RESTART`. A second hang within 30 s: refused, and said so.
4. On a scope: the motor phases and the bed and chamber heater gates while NRST is low, to confirm
   the outputs are off during the reset (unknown 3 in section 2.4: what the power stage does with
   the GD32's pins floating).
   Without a scope, the thermistors give a coarse answer (2026-12-08, the 5 Pro, stock main-board
   firmware, Kiln's Klipper reading PC3/PC1 every 2 s between the steps): idle 2.5 h, bed
   26.6 °C, chamber 26.2 °C; after NRST held low for 60 s (BOOT0 low), bed 26.5-26.7 °C; after
   `kiln-flash-gd32 --identify` (a few seconds in the ROM boot loader), bed 26.5-26.6 °C, chamber
   26.0-26.2 °C. No heater stayed on for long enough to warm its thermistor. That doesn't rule
   out short pulses, and the gates themselves aren't measured, so step 4 stays open.

**Exit criteria.** Steps 1-4 pass; 20 forced hangs in a row recovered; no false trigger in 24 h of
normal running. Until then, and until step 4 shows the heater gates off during a reset, the rule
stands: no heater configured on the stock main-board firmware.

### Stage A: mainline Klipper on the GD32H7, motors held off

Chip layer (4.2), the board's pins, the analog inputs, heaters and fans, the flasher, the way back.
The motor PWM pins are driven to their safe level (6.1) as plain GPIO outputs at start and never
handed to a timer. No motor code is in this build.

Exit criteria:

- Flashed through the ROM boot loader with `flash_gd32.py`, verified by reading back; stock's
  image written back the same way and stock runs again (the way back, done twice).
- `identify`, clock sync and a 24-hour idle connection with no "Timer too close" and no lost
  messages; `FIRMWARE_RESTART` and a NRST reset from the X2600 both come back.
- Thermistors read like stock's (bed, chamber; PC0 where fitted). The open PC0 input on our unit,
  configured as a sensor, gives a clean Klipper shutdown ("ADC out of range") reported to the host,
  the board answering afterwards. This is the bring-up's failure, fixed.
- Watchdog: a test build's command that stops the main loop makes the FWDGT reset the board within
  its period, with every output at its safe level during and after (scope on the heater and PWM
  pins). A test build's forced hard fault does the same through the fault handler.
- Heaters, bed first, then chamber, each first into a dummy load (a lamp or resistor on the output)
  and then the real heater: `max_duration` cuts the heater when the host stops; `M112`, a host
  kill and an unplugged thermistor each end with the heater off; Klipper's `verify_heater` with
  its defaults.
- Fans, light and door switch as in the draft config.
- Motor PWM pins measured at their safe level in every state: running, shutdown, watchdog reset,
  ROM boot loader. Bench supply current with motors "off" equals the board's idle current.

### Stage A status (2026-12-09)

**First run on the board.** On the 5 Pro, in the printer (motors connected, no bench supply),
with the user present: `kiln-flash-gd32 --write` of `v0.13.0-811-gd32fb8aba` (24,504 bytes,
6 sectors), read back and verified. Klipper connected with a config of the two thermistors only
(no heater, no stepper): `MCU=gd32h757zg`, `CLOCK_FREQ=600000000`, the 12 motor pins in
`RESERVE_PINS_motor`, configured; bed 25.1 °C, chamber 24.7 °C. Then stock's application
(`mainBoardGD.bin`, 45,552 bytes, 12 sectors) written back the same way, the write check
reading the option bytes through stage A's `debug_read`; stock answered again (its 2018
compiler string, 69 messages). The way back: done once of the two the exit criteria ask for.

**Second cycle** (2026-12-09, Kiln on the MCU kernel): `v0.13.0-811-g672f7a713` (patch 0010 for the
LQFP100 part, 24,664 bytes, 7 sectors) written and verified; Klipper configured it (bed 24.0 °C,
chamber 24.1 °C); the toolhead, heater and level boards answered Klipper's identify while stage A
ran, so they need nothing stock's main board drives; stock written back, verified, and answering.
**The first exit criterion (the way back, twice) is met.**

**Short checks** (2026-12-09, same build, thermistors only):
- Thermistors read like stock's: one minute apart, stock bed 24.1-24.3 °C, chamber 24.2-24.3 °C;
  stage A bed 24.2-24.3 °C, chamber 24.2-24.4 °C.
- `FIRMWARE_RESTART`: the board reset by Klipper's command, reloaded, configured, ready.
- An NRST pulse from the X2600 with Klipper connected: twice. Once Klipper reported "Lost
  communication with MCU 'mcu'" after 5.6 s and shut down. Once it did not: the board answered
  `get_clock` again within moments, Klipper took the restarted clock for drift ("Resetting
  prediction variance", its frequency estimate falling from 600 MHz towards 558 MHz) and stayed
  "ready" with the sensors frozen, for at least 8 s until `FIRMWARE_RESTART` by hand. Both times
  `FIRMWARE_RESTART` brought the board back. **Mainline Klipper doesn't reliably notice a board that
  restarts and answers at once.** `creator5_restart_check` now closes it: it asks each board
  `get_config` every 2 s while Klipper is ready and shuts down with "MCU 'mcu' restarted: no
  longer configured" when one isn't (tested with a stand-in; on the board it ran against stock's
  firmware, 7 answers in 14 s; its shutdown on a real restart is to be seen on stage A, whose
  board answers again before Klipper's timeout).
- The open PC0 input as a sensor: "MCU 'mcu' shutdown: ADC out of range", a clean shutdown; the
  board answered `FIRMWARE_RESTART` and shut down again for the same reason. Stock hung on it
  (bring-up); this criterion is met.

**The watchdog and fault tests, prepared (2026-12-09):** `tools/build_mcu.sh --printer creator5 --bench`
builds `mainboard-bench.bin` (stage A plus `debug_test_hang` and `debug_test_fault`).
`tools/c5_mainboard_bench.py` (copied to the printer, Klipper stopped) refuses anything but
`--status` unless the board answers with both test commands; `--hang` and `--fault` clear the
reset flags (one `debug_write` of `RCU_RSTSCK`'s `RSTFC` bit), send the command, reconnect, time
the gap and read the flags: good is the free watchdog flag (`FWDGTRSTF`) alone. The steps: write
`mainboard-bench.bin`, `--status`, `--hang`, `--fault`, then stage A or stock back. What the motor
and heater outputs do meanwhile still needs a scope.

Still open: the 24-hour connection (`tools/klippy_soak_report.py` sums it up), the watchdog and fault tests (above), heaters, fans, and the motor pins
measured.

Holding the motor pins low before the power stage is known rests on: stock's idle state in the
register dump (every motor channel at 0 % with its output off), OpenCreator's firmware treating
the pins as active high with 0 as idle (no part numbers published), and the pins floating for
about 15 minutes in the ROM boot loader with no sign of current. The power stage's parts are
still to be read off the board (M1).

What is in the tree:

| Part | Where |
|---|---|
| Chip layer: `MACH_GD32H757` (`MACH_GD32H7`), register header, clocks, clock lines, ADC2, hard float | `klipper/mcu-patches/creator5/0010-stm32-add-GigaDevice-GD32H757-support.patch` |
| Creator 5 main board: motor pins reserved and held low, timers held in reset, fault handlers, bench test commands (off) | `klipper/mcu-patches/creator5/0011-stm32-hold-the-Creator-5-main-board-s-motor-outputs-off.patch` |
| Config | `klipper/mcu-configs/creator5-mainboard.mainline.config` |
| Build | `tools/build_mcu.sh --printer creator5` → `firmware/builds/creator5/<version>/mainboard.bin` (and `mainboard.elf`, `mainboard.dict`) |
| Build check | `tools/check_c5_mainboard_image.py` (run by the build); its test `tools/test_check_c5_mainboard_image.py` |

The build (GCC 10.3, `v0.13.0-810-gb9ab7bb9e`): `mainboard.bin` 24,508 bytes at
0x08000000-0x08005FBC, initial stack pointer 0x24020000 (top of 128 KiB in the AXI SRAM),
reset vector 0x080029E1, sha256 `ae4f1032…`; the same on a second build. About 24 KiB of the
3840 KiB flash and 1 KiB of RAM (`.data` and `.bss`) plus Klipper's dynamic memory and the
1 KiB stack.

**How each piece works and what it rests on.** Register facts are from GigaDevice's GD32H7xx
library V1.2.0 headers (addresses and bit positions; [../borrowed.md](../borrowed.md) "Facts"),
values from our state (a) dump ([mainboard-dump.md](mainboard-dump.md)).

| Piece | How | Relies on the STM32H7 being the same? |
|---|---|---|
| Boot | Image at 0x08000000, no boot loader of ours: the chip's ROM boot loader is chosen by BOOT0 (the X2600 drives it). `ResetHandler` enables the FPU, then mainline's Cortex-M start-up runs; VTOR is set to our table | No: boot addresses read in the dump (0x08000000 / 0x1FF00000) |
| Clock | Internal 64 MHz oscillator first (a boot loader may have left the PLL on), core voltage 0.9 V (LDOVS 2) if not already, crystal, one TCM wait state, bus prescalers, PLL0 (25 MHz / 5 × 120 = 600 MHz), switch. The written values are the dump's: PLL0 0x01001DC5, PLLALL 0x00020002, PLLADDCTL 0x03810101, CFG0 0x24001083 (the dump's 0x2400108F plus the switch status bits). The supply configuration (`PMU_CTL2`, LDO or SMPS) is not written: stock leaves it at 0x46, and the library's 600 MHz setup doesn't write it on 100 and 144 pin parts. No flash wait states: the GD32H7's flash controller has no such field | No; the order follows GigaDevice's 600 MHz example |
| Caches | I- and D-cache on (CMSIS `SCB_Enable*Cache`), as mainline's STM32H7 | Core only (Cortex-M7) |
| Timer | Mainline's `armcm_timer` (SysTick and the DWT cycle counter) at 600 MHz; the DWT software lock is cleared first in case this core has one | Core only |
| GPIO | Mainline's `stm32h7_gpio.c` and `gpioperiph.c` unchanged: the GD32H7's port registers (CTL, OMODE, OSPD, PUD, ISTAT, OCTL, BOP, AFSEL0/1) have the STM32H7's offsets and codes. Ports A-G only (the LQFP144 part has PH0/PH1, the crystal, and stock's `PJ`/`PH2`/`PH3` names are virtual pins: a stock config doesn't load). Port clocks: AHB4EN bits 0-7, J and K at 8-9 though their addresses skip port I | Yes: GPIO layout (library header and the dump's decoding agree) |
| Serial | Mainline's `stm32f0_serial.c` unchanged, as `STM32_SERIAL_USART1`: GigaDevice's USART0 is at the STM32H7 USART1's address (0x40011000) with its interrupt number (37) and the same CTL0/CTL2/BAUD/STAT/RDATA/TDATA bits; PA9/PA10 on AF7 as read in the dump. Clock from APB2 (300 MHz, USART0SEL 0): divider 1302, 230,414 baud (+0.006 %) | Yes: USART layout |
| Watchdog | Mainline's `watchdog.c` unchanged: the free watchdog (FWDGT, 0x58004800) is the STM32 IWDG with the same keys. Prescaler /4, reload 0xFFF on the 32 kHz IRC32K: 512 ms. IRC32K is switched on in the clock setup (the dump found it off under stock), so the watchdog doesn't depend on the start forcing it on. Kicked from Klipper's main loop task as on every Klipper board | Yes: watchdog layout |
| ADC | Our own `gd32h7_adc.c` on ADC2 (12 bit): synchronous clock HCLK/16 (18.75 MHz), calibration at first use, one software-triggered conversion at a time, sample time 479 cycles. Pins and channels are stock's table (2.3): PC2 0, PC3 1, PF9 2, PF7 3, PF5 4, PF3 5, PF10 6, PF8 7, PF6 8, PF4 9, PC0 10, PC1 11, internal temperature 18 (`ADC_TEMPERATURE`); PA0 (channel 12 there) left out, it is a motor pin. PC2/PC3 analog switches left as the chip resets them (open; the dump read 0x0F000000). `ADC_MAX` 4095, so Klipper's range check works unchanged | No: GigaDevice's own ADC |
| Reset, boot loader request | `reset`: a system reset. Klipper's serial boot loader request: also a plain reset; BOOT0 then decides between the ROM boot loader and this firmware | No |
| Float, libm, constructors | Hard float (`-mfpu=fpv5-d16 -mfloat-abi=hard`) for the whole GD32H7 build, with newlib's hard-float library; `ResetHandler` sets CPACR CP10/CP11 before any other code ([simplefoc.md](simplefoc.md) 4). `-lm` linked (before libc). The linker refuses `.init_array`/`.ctors`, which Klipper's start-up never runs. The stack is 1 KiB (FPU state in exception frames) | Core only |
| RAM | 128 KiB at 0x24000000 (AXI SRAM), as stock's image (its stack at 0x2400B340); RT-Thread's GD32H759 board files give the AXI SRAM 512 KiB, and the option bytes read in the dump give 64 KiB to ITCM and 128 KiB to DTCM | No |

Not in stage A's firmware: SPI, I2C, hardware PWM, USB, CAN, DMA and the MPU (DMA buffers
are stage B's), ADC0/ADC1 (the motor current sense).

**Motor outputs held off** (section 6.1, the stage A form of `stage_off()`):

- The twelve motor PWM pins (TIMER1 PA0-PA3, TIMER3 PB6-PB9, TIMER7 PC6-PC9) are reserved:
  the data dictionary's `RESERVE_PINS_motor` makes Klipper refuse any config that names one
  ("pin PA0 is reserved for motor", checked in batch mode), and the firmware refuses them too
  (`gpio_pin_to_regs`, so no command can configure them).
- `creator5_stage_off()` writes the output level low first, then makes each pin a push-pull
  output, then turns the three timers' clocks off and holds them in reset. Registers only.
- It runs first thing in `armcm_main()` (before the clock setup), from Klipper's shutdown
  handler (every shutdown, `M112` included), and from the NMI, HardFault, MemManage, BusFault
  and UsageFault handlers, which then spin until the watchdog resets the chip.
- Between reset and `armcm_main()` (a few microseconds) and while the chip is in reset or in the
  ROM boot loader, the pins are in their reset state (floating). Whether the power stage is safe
  then is unknown 3 in 2.4, for M3/M5.
- Low is the level the pins read under stock with the motors off (every channel at 0 % with its
  output off, input data 0). That low leaves every bridge without current is not measured.
- `GD32H7_TEST_COMMANDS` (off; bench builds only, which get their own version) adds
  `debug_test_hang` (interrupts off, endless loop: the watchdog test) and `debug_test_fault`
  (an undefined instruction: the fault path). The build check refuses a build that has them.

**Checks.** `tools/build_mcu.sh --printer creator5` refuses to keep a main board build unless
`tools/check_c5_mainboard_image.py` passes: the image starts at 0x08000000 and ends inside the
3840 KiB flash, the `.bin` is that span, the stack pointer is inside the RAM, the reset vector
is a Thumb address in the image, the ELF is hard float and `ResetHandler` touches the SCB, no
constructor sections, the five fault vectors on `creator5_fault`, and the dictionary's MCU,
clock, baud rate, serial and motor pin reservations, no test commands.
`tools/test_check_c5_mainboard_image.py` passes a real build and breaks it each way the check
should catch; with a `klippy/` it also runs Klipper's batch mode (each motor pin refused, a
heater pin and the bed thermistor accepted).

**The other builds.** The AD5X build (no `--printer`) is unchanged: `v0.13.0-807-gf3371004a`,
`mainboard.bin`, `eboard.hex`, `ifs.hex` and the three dictionaries identical (`cmp`, GCC 10.3).
The Creator 5's small boards now build as `v0.13.0-810-gb9ab7bb9e`; built with
the version string set to `v0.13.0-808-g8cbd6ce92`, their images are byte-identical to that
build's ([board-firmware.md](board-firmware.md) section 2).

**Not verified** (everything above is from documents and the dump, nothing has run):

- That the chip starts at all with this clock and power setup (the core voltage write, the
  untouched supply configuration, no flash wait states at 600 MHz).
- That the DWT cycle counter runs (Klipper's clock) and that SysTick's 24-bit reload is fine
  at 600 MHz, as on the STM32H7.
- The ADC: clock limit of ADC2, the calibration sequence, the sample time, software
  triggering with the external trigger off, the temperature sensor's channel (18) and its
  calibration (Klipper's `temperature_mcu` needs values for `gd32h757zg`).
- That the free watchdog resets the chip after 512 ms and that the fault handlers run.
- That low on the motor pins is the safe level of the power stage.

Next: the read-only ROM boot loader session (M3) with `kiln-flash-gd32 --identify` and a backup
of stock's firmware with `--read` (both read only, "The flasher" below), then the stage A exit
criteria above with the user present, on the bench supply.

### The flasher

`tools/flash_gd32.py`, installed on the Creator 5 image only as `/usr/bin/kiln-flash-gd32`
(`board/creator5/post-build.sh`). It talks to the GD32's ROM boot loader on USART0, which the
X2600 reaches as `/dev/ttyS2`. By hand only; nothing in the image runs it.

**State: tested against a fake boot loader (`tools/test_flash_gd32.py`); `--identify` run once
on the 5 Pro (2026-12-08, below); `--read`, `--verify` and `--write` not yet run on the board.** The tool is provided as is; running it on a printer is at your own risk. This
section describes what it does, not a promise about what it can't do to a particular board.

| Mode | What it does | Writes to the chip |
|---|---|---|
| `--identify` | Get (the boot loader's version and command list), Get Version, Get ID, the flash size word (0x1FF0F7E0), the option bytes (the flash controller's `OBSTAT0_EFT/MDF`, `DCRPADDR_EFT`, `SCRADDR_EFT`, `WP_EFT`, `BTADDR_EFT`, each a 4-byte Read Memory), the application's vector table; says whether a write would be allowed | No |
| `--read FILE` | The main flash from 0x08000000 into a new FILE (all of it by default, `--length` for less); never over an existing file | No |
| `--verify BIN` | Reads back as much flash as BIN has and compares | No |
| `--write BIN` | Erases the 4 KiB sectors BIN covers (in groups of 8), writes 256-byte blocks (blocks that are all 0xFF are skipped, the first block, the vector table, last), reads all of it back and compares | Main flash only |

Every mode, in this order:

1. Refuses unless the image is a Creator 5's (os-release codename `Creator5` or `Creator5Pro`;
   exit 2). `--write` also refuses a file that isn't an image for 0x08000000 (stack pointer in
   DTCM or AXI SRAM, reset vector a Thumb address inside it) or is larger than the flash, before
   anything is touched (exit 3).
2. Takes the main board's lock (`/run/kiln/mainboard/lock`, the one `kiln-mainboard-reset`
   takes) and then the port with `flock`, as Klipper's exclusive open does. Either one held:
   nothing is done (exit 4). Stop Klipper first.
   For `--identify` and `--write`, still before BOOT0 is touched: the six option byte registers
   read from the running application with Klipper's identify handshake and `debug_read`
   (32 bit, only those addresses; stock's firmware and mainline both have it). `--write` stops
   here (exit 3) if the application doesn't answer or its values fail a rule below.
3. BOOT0 (GPIO 50) high, NRST (GPIO 49) low for 200 ms, then high; 300 ms later 0x7F at 8E1
   (230400 baud unless `--baud`; see "Speed" below). Three tries.
4. Get, Get Version, Get ID, `OBSTAT0_EFT` through the boot loader; then the mode.
5. On every way out, also after an error, a NACK, a timeout and SIGINT, SIGTERM or SIGHUP:
   BOOT0 low, an NRST pulse (the application starts), and a check that BOOT0 reads low.
   Signals are blocked while the pins are put back.

BOOT0 high is written in one place in Kiln: the shared ROM entry (`tools/mainboard_isp.py`)
that this tool and the AD5X's `ad5x-flash-n32` call, under this lock on the Creator 5.
`kiln-mainboard-reset` still refuses any write that would drive it high. If the tool is killed
with SIGKILL while BOOT0 is high, the start script (`S59kiln-mainboard-reset`) drives it low at
the next start, or `kiln-mainboard-reset --setup` does it by hand.

What it doesn't do, by construction: every command is checked against an allowlist before a
byte of it is sent. The read-only modes allow Get, Get Version, Get ID and Read Memory only;
`--write` adds Write Memory and the erase (Extended Erase, or the one-byte Erase if that is the
one the boot loader lists). Go, Write Protect, Write Unprotect, Readout Protect, Readout
Unprotect and the special (mass) erase codes are in no list. Write Memory goes only to the main
flash; option bytes are never written. `--write` is refused (exit 3) unless the option bytes
read back and show: SPC 0xAA (no protection), SCR off, no DCRP or secure area, no sector write
protected, no pending option byte change, and the factory boot addresses (BOOT0 low 0x08000000,
high 0x1FF00000). The boot loader doesn't return those registers as the chip holds them ("The
probe" below), so they are read from the running application (step 2). `OBSTAT0_EFT`, which
the boot loader does return as it is, is read again in the boot loader and must match the
application's. `--identify` shows both and says whether a write would be allowed.
`--no-app-check` (with `--write` only) is for a board whose application no longer runs: the
application isn't asked, a warning says what goes unchecked, and only `OBSTAT0_EFT` (security
level and SCR) is checked. The full read-back after the write stays either way.

Why these rules: with the high protection level (SPC 0xCC) the chip no longer starts the ROM
boot loader (GigaDevice AN111 table 2-1), and with SCR on it starts from BOOT_ADDR0 whatever
BOOT0 says (AN126 2.2); either would close the way back. A boot loader of this family doesn't
report a write or erase on a protected sector as an error (ST AN3155 3.6-3.8), so every write is
read back. The vector table goes last so that an interrupted write leaves sector 0 starting
erased: the core then doesn't run half an image.

**Checked on the board** (2026-12-09, `--identify` with stock's firmware running): the
application's six values are the register dump's (SPC 0xAA, SCR 0, no DCRP or secure area,
`WP_EFT` 0x3FFFFFFF, no pending change, boot addresses 0x08000000 / 0x1FF00000), the boot
loader's `OBSTAT0_EFT` matches, and the tool says "Writing would be allowed".

**The first hardware step: identify, then a backup of stock.** Both read only. With the user
present, motors disabled, no heater configured, the supply current watched (M3 in section 3):

1. `kiln-flash-gd32 --identify`. Expect the commands listed, a chip ID, SPC 0xAA, boot addresses
   0x08000000 / 0x1FF00000, stock's vector table (stack 0x2400B340, reset 0x080003B9), and
   "Writing would be allowed". Klipper's `identify` answers again afterwards (stock runs). While
   the chip is in the boot loader its pins float: watch the supply current and the heater
   outputs (unknown 3 in 2.4).
2. `kiln-flash-gd32 --read /data/mainboard-stock.bin` (about 4 minutes for 3840 KiB at 230400;
   `--length 0x10000` reads only the first 64 KiB, stock's image is 45.5 KB). Copy it off the
   printer; its first 45.5 KB should match the control package's `mainBoardGD.bin`
   (`kiln-flash-gd32 --verify mainBoardGD.bin`).

**First run of `--identify`** (2026-12-08, the 5 Pro, user present, motors and heaters
unconfigured): synced at 57600 8E1 on the first try. Boot loader protocol 0x30, commands
00 01 02 11 21 22 31 44 63 73 82 92; Get Version 0x30; Get ID 0x0000 (no ID given, the expected
answer is not known yet); density word 3840 KiB; stock's vector table (stack 0x2400B340, reset
0x080003B9). Afterwards BOOT0 read 0, NRST 1, and Klipper's `identify` answered again with
stock's `gd32h757zg` dictionary at 600 MHz. No heater warmed (stage S step 4).

The option bytes read through the boot loader don't match what stock's firmware read
(`mainboard-dump.md`, state (a)):

| Register | Stock's firmware read | The boot loader's Read Memory |
|---|---|---|
| `OBSTAT0_EFT` | 0x01C6AAD0 | 0x01C6AAD0 |
| `OBSTAT0_MDF` | 0x01C6AAD0 | 0x000000D0 |
| `DCRPADDR_EFT`, `SCRADDR_EFT` | 0x000000FF | 0x000000FF |
| `WP_EFT` | 0x3FFFFFFF (no sector protected) | 0x000000FF |
| `BTADDR_EFT` | 0x1FF00800 (factory) | NACK |

Apart from `OBSTAT0_EFT`, only each value's low byte agrees. So the tool reported "Writing
would be REFUSED" (a pending change, write protection, `BTADDR_EFT` unreadable), as its rules
say. `--read` of the main flash doesn't depend on it.

**The probe** (2026-12-09, read only, 230400, raw results in
[data/ob-probe-20261209.json](data/ob-probe-20261209.json)): the flash controller block read
through the boot loader with 4-, 2- and 1-byte reads, in a different order, as one block, and
twice. `KEY` and `OBKEY` (+0x04, +0x08) were not read.
- The boot loader answers Read Memory at only five addresses of the block: +0x1C, +0x20, +0x28,
  +0x30 and +0x38. It NACKs `CTL`, `STAT`, `OBCTL`, `BTADDR_EFT`, `OBSTAT1_EFT`, `NODEC`,
  `PID0/1` and a read of the whole block.
- The answers are the same every time, whatever the size, start or order: +0x1C 0x01C6AAD0,
  +0x20 0x000000D0, +0x28 and +0x30 0x000000FF, +0x38 0x000000FF. Single-byte reads give
  `D0 00 00 00` at +0x20 and `FF 00 00 00` at +0x38. Not noise on the link.
- So what the boot loader returns at +0x20 and +0x38 is not the live register the application
  reads (0x01C6AAD0 and 0x3FFFFFFF). What it does return there isn't documented; `OBSTAT0_EFT`
  is the only one of the six that agrees in full.

For the write checks this means: the security level and SCR (`OBSTAT0_EFT`) can be checked
through the boot loader; write protection, a pending change and the boot addresses can't. The
application can read all of them: stock's and mainline Klipper both have `debug_read`, which
the register dump used (`mainboard-dump.md`).

**The backup of stock** (2026-12-08, `--read` at 57600, 13.5 min): 3,932,160 bytes, sha256
`a5d39fde713ad817887b090093dd8588196f0db6da953424e8bbb41fdb63ca62`, kept off the printer and
not committed (Flashforge's code). Its first 45,552 bytes are the control package's
`mainBoardGD.bin` byte for byte; everything after is erased (0xFF), so nothing else is stored in
the main flash. Thermistors before: bed 26.6 °C, chamber 25.9 °C; straight after the 13.5 min in
the boot loader: bed 26.2-26.3 °C, chamber 25.5 °C (stage S step 4).

**Speed.** The boot loader takes its speed from the sync byte, so `--baud` is the only control;
the protocol has no speed command. Measured on the 5 Pro with `--verify` of the backup's first
64 KiB: 115200 9.2 s, 230400 5.7 s, 460800 4.0 s, all matching; 921600 synced, then Get ID was
NACKed (the tool stopped and restored the pins). A full verify of all 3840 KiB at 460800 matched
in 125 s. The default is 230400, one step below the fastest that passed; `--baud 460800` for a
full read in about 2 minutes. Read Memory's data carries no checksum, so a read at a new speed is
trusted only after a `--verify` against a known file.

Exit status: 0 done, 1 failed, 2 usage or not a Creator 5, 3 refused, 4 lock or port held,
128 + the signal when interrupted.

What the tests check (`tools/test_flash_gd32.py`, a fake boot loader on a pty that answers only
after an NRST release with BOOT0 high, and a fake `/sys/class/gpio`): sync on the first and a
later try, a NACKed sync, no answer; each command NACKed; a timeout in the middle of a read; the
four modes; write round trips with Extended Erase and with Erase; a write the chip doesn't take;
each protection refused before any erase or write; an image that isn't one; the lock and the
port held by another (nothing done) and held by the flasher while it works; not a Creator 5;
usage errors; BOOT0 low and an NRST pulse at the end of every run that raised it, also after
SIGINT, SIGTERM and SIGHUP. `tools/test_flash_n32.py` runs the AD5X's `ad5x-flash-n32` side by
side with its copy from before the shared code moved out (30 cases: the same pin writes, sleeps,
serial bytes, output and exit status).

Open until the board answers: whether the GD32H7's boot loader reads the flash controller's
registers with Read Memory (if not, writing stays refused until we decide what else proves the
protection state); its chip ID; which erase command it lists and whether its page numbers are
the 4 KiB sectors (the read-back catches a mismatch); the fastest reliable baud rate; whether it
accepts 256-byte writes (GigaDevice's GD32F4 example sends 252).

### Stage B: open-loop current-controlled stepping

The current loop with the commanded angle from the step position. This is what a good stepper
driver does, with a real PI current loop instead of a chopper.

- Power stage driver: PWM per leg as the board needs it (3 in 2.4), sense sampling at the point
  M5 found quiet, offset calibration at start with plausibility limits (6.2).
- Current loop in the commanded frame, back-EMF feed-forward from the commanded speed, voltage
  limit, run/hold current with a delay, interpolation between steps.
- Host module `creator5_motor.py`; the draft config's X/Y/Z switched to our pins and commands.

**Done in simulation** ([stepglue.md](stepglue.md)): the glue from Klipper's step pins to
SimpleFOC (path reconstruction, velocity and back-EMF feed-forward, run/hold current, enable, the
supervisor's faults as Klipper shutdowns, the command set), run against the motor model on step
streams from Klipper's own `itersolve` and `stepcompress`: at 500 mm/s open loop follows to
44 µm rms (163 max; the exact path through the same glue: 43), at 150 mm/s to 12 µm, with
start/stop, reversals, hold and input shaping; built for the M7 (16.6 KiB, 8-15 % of the period
for three motors, estimated). Found on the way: **open loop runs out of bus voltage early**, about
460 mm/s at 1.2 A and 370 mm/s at 1.8 A on 24 V (back-EMF and inductive drop add up on one axis);
the glue cuts the current above that instead of losing control, but stock's 600 mm/s needs
stage C. Until then the config caps the speed (214.6 mm/s at 1.8 A with a 10 % margin on the
21.6 V the board's drive makes; 238.9 on 24 V; checked
at config time: [klipper.md](klipper.md#speed-cap-until-closed-loop)). Since then wired into
the firmware as a build option, with the power stage driver and the host module ("Stage B
status" below); nothing on hardware.

Exit criteria:

- On the bench with a loose motor and the supply limited to 1 A: current reaches the setpoint
  within 2 % at standstill, step response of the current loop as designed (about 1 kHz), no
  oscillation over the full speed range the voltage allows; the measured phase current matches a
  current probe within 5 %.
- Every fault in 6.2 triggered on purpose (sense wire opened, current limit set below the run
  current, control loop overrun forced in a test build) ends in PWM off and a reported shutdown.
- On the printer at reduced current and speed: `STEPPER_BUZZ`, `FORCE_MOVE`, `G28 X Y` on the
  switches, then moves up to stock's speeds and accelerations, with a position check against the
  X/Y switches after an hour of random moves (no lost steps). Z with its gear.
- Noise and vibration at 50-600 mm/s measured with the toolhead accelerometer, for comparison with
  stock at the same moves (recorded, not required to beat stock yet).

### Stage B status (2026-12-08, drive reworked 2026-12-09)

**2026-12-09, later: on the printer.** Stage B written to the board and run under Kiln's Klipper
(`klipper/creator5/stageb-bench.cfg` and variants). The committed build is
`v0.13.0-811-g70a058961`: `mainboard-stageb.bin` 47,844 bytes, sha256 `2803693e05f3…` (stage A's
`mainboard.bin` `9e1d15fe68aa…`); the tests below ran on that code with bring-up instrumentation in it
(and, for the moves, a soft start since dropped). What works:

- `MOTOR_PROBE` on X, Y and Z: every assumption of the firmware held (inputs 0/1 on sense A,
  2/3 on sense B, readings positive, zeros 8139-8201 of 8192). At 1.5 V the readings are 0.99 to
  1.06 of V/R on X and Y, 1.10 to 1.16 on Z; at 0.7 A hold the forward window (720 of 15,000
  ticks, 1.15 V) gives 1.64 Ω for winding plus bridge, so the 1.1 A per 4096 counts scale fits
  stock's 1.7 Ω.
- X and Y held at 0.3, 0.6, 0.7 and 1.0 A under current control (peak 1.009 A at 1.0 A), the
  control step 3.4-3.7 µs for one motor, about 7 µs for two; hundreds of switch-on and -off
  cycles.
- First motion: `FORCE_MOVE` X ±2 mm and Y +2 mm at 5 mm/s with the other motor holding, the
  step count exact (159 steps for 2 mm).

Fixed on the way, each found on the board: the ADC's DMA stopped after a few periods (the
continuous-request bit, DDM); the 4 KiB stack was ignored (the Kconfig option has no prompt: now
the default with motor control); the first energized step took 180 µs from flash, so the control
path runs from RAM (`.ramfunc` and the motor objects in the link script), 3.5 µs per step; the
overrun check timed samples by the interrupt's entry (now TIMER4's count); the DMA buffer is in
an uncached MPU region (no cache maintenance in the interrupt); concurrent status queries in the
host module crashed Klipper (now serialized). (A soft start on switch-on was tried and dropped:
with the current ramping, a move that starts right after the enable, as Klipper's do, falls
behind in open loop; the simulation's 500 mm/s move then faulted.)

**Open: a hang.** Now and then, around a motor switching on or off or a move (from once in two
cycles to none in 300, depending on the build), Klipper's main loop on the board stops: its
timer system stops dispatching, the host loses the board, the free watchdog resets it (outputs
off). The control interrupt keeps running to the end (checked: steps never more than 55 µs
apart). Seen without current (outputs held off) and without SimpleFOC's step, not with every
motor in mode off or with host traffic alone. The evidence so far points at Klipper's timer list
getting corrupted; the culprit is not found. A rarer second form: a "Motor control overrun"
(silent control) shutdown while the steps were in fact regular. Next was an SWD debugger on J9 ([hardware.md](hardware.md), section 12); the hangs were found
without one (below), and the probe built for it was removed.

**2026-12-09: a latent timer bug fixed.** Looking for the hang, the glue's own Klipper timers
were checked for the bug class the timer list showed (a timer added while it is still on the
list: nodes lost, a list out of order). One was there: a `motor_set_mode` arriving while a
start-up step waited on its timer added that timer again. The host sends the command once per
configuration, so this is not likely the hang. Fixed (the glue tracks whether the timer is on the
list; a shutdown clears that) and tested on the host against a stand-in scheduler that refuses
such an add (`klipper/creator5/motor/sim/test_klipper_glue.c`, run by
`tools/test_creator5_stepglue.sh`; the old code fails it). Build with the fix:
`mainboard-stageb.bin` 47,924 bytes, sha256 `c77c0f63222f…`; not yet on the board.

**2026-12-09, evening: the hang without motors, and two board facts.** Without a debugger, the
firmware got a stall capture (a priority-0 TIMER6 interrupt, since removed). What it and the
tests around it showed:

- The hang does not need motor control. It happened on a freshly reset board with no
  configuration, while a host opened a session, and twice the capture fired at the same cycle,
  about 5.2 s after start-up: Klipper's main loop had stood for 200 ms in `console_sendf`, from
  `stats_update`, on `READP(ce->max_size)`, a byte read from flash (the `stats` message's
  encoder). The capture then stopped at its first call into flash (`memcpy`) and the free
  watchdog reset the board. So flash reads stalled, with no fault raised. Not found yet: why. Next
  to read: the flash controller's ECC flags and error address (`FMC_STAT`, `FMC_ECCADDR`).
- A read of RAM not written since power-on stops the board too (the GD32H7's RAM has ECC; the
  free watchdog resets it): five such addresses tried, each did, while reads of written words
  never did. Klipper's start-up writes `.data` and `.bss` only, so the cache lines across their
  ends held such words. The Klipper patch
  `0013-armcm_boot-give-the-GD32H7-s-ECC-RAM-valid-ECC-at-re.patch` now zeroes all of the RAM
  at reset; with it those reads return zero. It did not stop the hang above.
- Build: `v0.13.0-812-gad3224796` (the stall capture and patch 0013), not on the board (the
  board ran the same code with a temporary SysTick test command, since dropped).

**2026-12-10: the hang while moving, and the external memory window.** With the cache fix (patch 0014) the
board still stopped now and then in the X and Y move tests (15 move pairs per run, the motors
held, then switched off): within 1 to 6 runs every time, a watchdog reset with no fault record
and no capture. Breadcrumbs without barriers (a barrier hid the configuration hang) put one stop
inside the control interrupt, in the motor switch-off's GPIO writes (`stepglue_hw_pwm_off`), with
the control interrupt's own record ending 696 cycles before; a counter in the serial interrupt
ruled out an interrupt storm. The core had now stood on three unrelated accesses (a cache line
operation, a GPIO write, a flash read), each time with no fault, and timing moved where.

- **The window.** In the ARMv7-M default memory map 0x60000000-0x9FFFFFFF is Normal, executable
  memory (DDI 0403E.b, Table B3-1), and the Cortex-M7 accesses Normal memory speculatively
  (AN4838 Rev 11, §3.4). On the GD32H757 0x60000000-0xDFFFFFFF is the EXMC and the OSPI
  interfaces (datasheet Rev 2.1, Table 2-2), with nothing fitted on this board. Stock's
  firmware traps it: its MPU region 0, read on the board under stock, is base 0, RASR
  0x1000873F (0x60000000-0xDFFFFFFF no access, execute never, Strongly-ordered, where the
  architecture permits no speculative data access, DDI 0403E.b §A3.5). OpenCreator's port says
  it mirrors stock here. Sources and the reading: [../borrowed.md](../borrowed.md).
- **Fixed** (patch `0015-stm32-Creator-5-main-board-no-access-to-the-external.patch`): the main
  board sets the same region at start-up, before the caches are on, on stage A and stage B, with
  MemManage faults on. Kiln's build now reads the same MPU state as stock (region 0, MPU_CTRL,
  SHCSR, CCR). Build `v0.13.0-815-g10d58b43c`, on the board: 12 of 12 move runs clean (180 move
  pairs, X and Y), 0 of 20 configurations hung. A first build that also blocked ITCM, the AXI
  SRAM above Klipper's 128 KiB and the SRAMs at 0x30000000 ran 12 of 12 clean too; stock blocks
  only the external window, and so does the patch.
- **Longer run:** 20 of 20 move runs of 50 pairs (1,000 move pairs, X and Y) clean.
- **Diagnostics removed:** the stall capture, the fault record, the DTCM records, the RAM vector
  table and the SWD probe were for finding these hangs and are gone; the patches are now 0012
  (motor control), 0013 (ECC RAM), 0014 (the DMA buffer) and 0015 (the external window).
- **Not yet known:** which access went into the window (a speculative fetch or read leaves no
  record), and whether the hang without a configuration (the old capture, 5.2 s after start-up)
  was the same thing. Longer runs and prints will tell.

**2026-12-09, night: the configuration hang found and fixed.** With a diagnostic patch (since removed) the stall
capture and the fault handlers run from RAM and stage B's vector table is in RAM, and a fault
leaves a record (0x20000600). Tests on the printer: klippy started (motors configured, never
enabled), stopped, the board reset by command before each start so every start configures it.

- **A false capture, and the overruns.** The first RAM capture fired right after each
  configuration on "SysTick stood still", and klippy then reported "Motor control overrun". A
  probe of SysTick's count during the capture showed it counting normally: the motor
  supervisor's timer repeats every 1 ms exactly, in step with the capture's 1 kHz tick, so
  SysTick read the same count at every tick. The capture's 64 KiB copy (127 µs at priority 0)
  then starved the control interrupt into the overrun shutdown. The capture now watches a Klipper
  timer of its own (every 1.7 ms) instead; after
  that, no false capture and no overrun in more than 60 starts.
- **The hang: a cache operation.** Without the false capture, the board hung while klippy
  configured it in 18 of 20 configurations: the free watchdog reset it, with no capture and no
  fault record. Breadcrumbs in the DTCM (each after a barrier, so a mark means everything before
  it completed) put the hang inside `SCB_CleanInvalidateDCache_by_Addr` on the motor control's
  64-byte DMA buffer, which the power stage's start-up ran once before making the buffer
  uncached through the MPU: every access before it had completed, the mark after it never came.
  It hangs with interrupts masked too. The same operation in the control interrupt had stopped
  the core now and then before, which is why the buffer was made uncached. Breadcrumbs after
  every command (a barrier and a DTCM store each) hid it completely (0 of 20): a timing-dependent
  hang, not explained further (no erratum for it found).
- **Fixed** (patch `0014-stm32-Creator-5-stage-B-the-DMA-buffer-uncached-from.patch`): the
  buffer's MPU region is set at start-up, before Klipper turns the caches on, and no cache
  maintenance is left in the motor control. 0 of 20 configurations hung; the sense zeros
  calibrate (`MOTOR_STATUS`: configured, ready). Build `v0.13.0-814-g7b2da9a38`, on the board.
- **Still open:** the hang without a configuration, seen once with the earlier capture (the main
  loop in `console_sendf` on a flash read, about 5.2 s after start-up). The first capture ran
  from flash and false-triggered, so that reading is not certain; the RAM capture and the fault
  record will show it if it comes back. Moves with the motors energized are not retested yet.

**2026-12-09: the drive fitted to the AT8236 bridges.** The first driver treated the four
inputs of a motor as half-bridge legs; the bridges turned out to be AT8236s (two inputs per
winding, 0/0 open, a sense resistor that reads only while the bridge drives). The driver now
makes each winding's voltage from a forward window at the end of the period and a reverse one at
its start, never open, with a forward window of at least 2.5 µs for the sense to read in. That
leaves 21.6 V of the 24 V as the highest winding voltage, and the speed cap is computed on that.
A `motor_probe` command and `MOTOR_PROBE` find the input pairs, sense pins, sign and scale on the
printer without a scope. Details and the simulation's numbers: [stepglue.md](stepglue.md),
section 11. Build `v0.13.0-811-gc7efe737f`: `mainboard-stageb.bin` 47,308 bytes, sha256
`9230153793dd…`; stage A's `mainboard.bin` 24,664 bytes, `ce30c0ade65c…` (its code unchanged,
the version string new). Still not flashed. The first session's config:
`klipper/creator5/stageb-bench.cfg` (main board alone, every motor in mode off).

**Built as an option, not the default.** `tools/build_mcu.sh --printer creator5
--stage-b` builds `mainboard-stageb.bin` (and `.elf`, `.dict`) next to stage A's
`mainboard.bin`; without `--stage-b` only stage A is built, and a stage B image left from an
earlier run is removed. Stage B becomes the default only after its bench tests.

| Build | What | Output |
|---|---|---|
| Default (stage A) | Chip layer, motor outputs held off, no motor code (`creator5-mainboard.mainline.config`) | `mainboard.bin`, `.elf`, `.dict` |
| `--stage-b` | Stage A plus the step glue on SimpleFOC and the power stage driver (`creator5-mainboard-stageb.mainline.config`: `GD32H7_CREATOR5_MOTORS`, 4 KiB stack) | also `mainboard-stageb.bin`, `.elf`, `.dict` |

What is in the tree, how it is wired, the power stage driver and the current sense:
[stepglue.md](stepglue.md) section 11. In short:

| Part | Where |
|---|---|
| Power stage driver, current sense, virtual `motor<N>_*` pins, Kconfig and Makefile wiring | `klipper/mcu-patches/creator5/0012-stm32-drive-the-Creator-5-main-board-s-motors-with-K.patch` (`src/stm32/creator5_motor.c`) |
| Step glue, its C++ side, the SimpleFOC build for the firmware | `klipper/creator5/motor/stepglue/`, `klipper/creator5/motor/firmware.mk`; SimpleFOC fetched at `klipper/mcu-deps/simplefoc/simplefoc.pins` with its MIT patches |
| Build check | `tools/check_c5_mainboard_image.py --stage b`: stage A's checks, plus `STEPGLUE`, the four motor commands, the nine pins, the sense pins reserved, the ADC0/1 interrupt on the control step; stage A must have none of it |
| Host module | `klipper/creator5/extras/creator5_motor.py`, test `tools/test_creator5_motor.py` (stand-in printer; with a Klipper `klippy/` and the stage B dictionary also Klipper's batch mode) |

The build (GCC 10.3, `v0.13.0-811-gd32fb8aba`): `mainboard-stageb.bin` 46,028 bytes
(0x08000000-0x0800B3CC), sha256 `9feac8f8…`, the same on a second build; stage A's
`mainboard.bin` 24,504 bytes, sha256 `5169ecf2…` (24,508 at 810: only the compressed data
dictionary, with the new version in it, differs). Stage B adds 21.0 KiB of flash: SimpleFOC, the
glue, the power stage driver and libm (the M7 stand-in build of the glue alone: 16.6 KiB,
[stepglue.md](stepglue.md) section 9). RAM: 9,704 bytes of `.bss` against stage A's 1,944 (the
step queues 4.6 KiB, SimpleFOC's objects 2.1 KiB), plus the 4 KiB stack, of 128 KiB.
No static constructors (the link script refuses them). Klipper's batch mode against the stage B
dictionary configures three steppers on the virtual pins with steps on both edges and the motor
setup after them.

**What stays as in stage A.** Patch 0012 changes no byte of the stage A image: built from the
0011 and the 0012 tree with the same version string, `mainboard.bin` and `mainboard.dict` are
identical (`cmp`); the same holds for the heater, toolhead and level boards. With the real version
the Creator 5 boards are now `v0.13.0-811-gd32fb8aba` (one commit more), their dictionaries differing from
the 810 build's in `version` only. The AD5X build (no `--printer`) is unchanged:
`v0.13.0-807-gf3371004a`, `mainboard.bin`, `eboard.hex`, `ifs.hex`, the dictionaries and
`SHA256SUMS` identical (`cmp`, GCC 10.3). The stage B image's version is the same as stage A's
(the glue lives outside Klipper's tree): tell them apart by the dictionary (`STEPGLUE`, the
`kconfig`), not the version.

**Safety, as stage A's plus:**

- The motor pins stay plain outputs, low, until the glue energizes a channel, which needs
  `config_motor`, `motor_set_current`, `motor_set_mode` (not off), SimpleFOC's start-up done
  (1 s) and the stepper's enable pin set; and the channel's current zero measured and in range.
- Every fault of the glue (overcurrent, sense, control overrun, step queue, steps too close,
  start-up) takes every channel to the safe state at once and becomes a Klipper shutdown within
  1 ms; every shutdown runs `stepglue_stop_all()`, the board's shutdown handler (sampling and its
  interrupt stopped) and stage A's `creator5_stage_off()` (timers held in reset). Fault handlers:
  as stage A.
- The sense pins (PA6, PA7, PB0, PB1, PC4, PC5) are reserved in stage B like the PWM pins: a
  config naming one stops with "reserved for motor_sense" (batch mode checked), and the firmware
  refuses them.

**Not verified yet:** the hang above; the sampling instants against the PWM edges and the
amplifier's settling (for a scope); motion beyond a few millimetres, homing, speed and the exit
criteria above; Z under power.

Next: the hang with a debugger, then longer moves and homing on X and Y at reduced current and
speed, watched on the camera.

### Stage C: closed-loop field-oriented control

A back-EMF observer for the rotor angle; above a crossover speed the current vector is placed by
the estimated angle (torque on the q axis, the d axis used against the voltage limit), below it
the stage B mode, with a smooth handover. Our own observer from the published designs (section
10): an Ortega-style flux observer with a PLL, the motor parameters measured by the firmware
itself at start (resistance from a DC step, inductance from the current slope) instead of typed
in.

Exit criteria:

- In a motor model (the C tests): angle error under 2 electrical degrees above the crossover with
  ±30 % wrong resistance and ±20 % wrong inductance; no false handovers.
- On the bench: the estimated angle against the commanded one over the speed range; the handover
  without a current step.
- On the printer: higher acceleration than stage B at 400-600 mm/s before lost steps, or the same
  with less current (both measured); motor and bridge temperature at a 2-hour print no higher than
  stock's on the same print.

### Stage C status (2026-12-08, simulation only)

[stagec.md](stagec.md): a hybrid on the step glue (mode 3, behind `STEPGLUE_STAGEC`), not yet the
plan's own observer: SimpleFOC's MXLEMMING flux observer with two more MIT patches (fixed sample
time; the Ortega-style nonlinear flux correction the plan names) and our PLL on it. Open loop at
rest and below 1.5 rev/s, closed loop above 2.5 rev/s and from the first step of a move that
starts from rest (the observer is set to the commanded angle at rest), blended both ways; the step
position stays the reference (the closed loop drives the load angle, commanded minus estimated, to
zero). Start-up identification of R, L and the dead-time loss through the current loop, R and the
dead-time loss estimated online at rest, the flux linkage at cruise; fallback to open loop on lost
confidence; stall detection (load angle above 5/6 of a full step for 0.5 ms, above 1 rev/s) as a
glue fault.

In the motor model, on Klipper's step streams: the 500 mm/s move at 14 µm rms / 48 max (open loop
44 / 163); the motors follow to 850 mm/s at 20,000 mm/s² and 750 mm/s at 30,000, at 1.2 and
1.8 A alike, so the stage B cap goes, but a cap stays (about 530 mm/s `max_velocity` on CoreXY,
24 V). Against the exit criteria above: the angle error above the crossover is 0.6-0.8° rms with
±30 % R and ±20 % L once identified (maximum 2.1-3.5°), no false handovers or stalls in any
parameter case; a blocked carriage is detected with the rotor about one full step behind (0.9-1.8)
from 1 rev/s up. Not met or not known: current sense offsets above about 20 mA degrade it, the
torque noise in closed loop is higher than open loop's, the M7 cost is estimated (20-35 % of the
period for three motors), and the model has no saliency or saturation. The bench comparison with
stock is planned in [stagec.md](stagec.md), section 9.

### Stage D: stall detection and resonance damping

- **Stall and lost steps**: the load angle (commanded minus estimated) above a threshold, or a
  whole electrical cycle slipped, reported as an event the host can pause on, and as the
  `motorN_stall` input for Klipper's trsync. Not used for homing: X and Y have switches, Z the
  probe.
- **Resonance damping**: mid-band instability damped from the estimated speed (a damping term on
  the current angle); torque ripple (detent and current harmonics) compensated from a table per
  motor measured with the toolhead accelerometer through `motor_capture`, our own calibration.

Exit criteria: a blocked carriage (by hand, at low current) detected within one full step in
every direction and at every speed in the stage C range, with no false detection in 10 hours of
printing; ripple harmonics measured lower than with damping off on the same moves.

### Stage E: install and update

`creator5-mcu` like the AD5X's `ad5x-mcu` ([../ad5x/mcu-flashing.md](../ad5x/mcu-flashing.md)):
identify at every start, flash through the ROM boot loader when the version differs, stock's own
update armed as the way back. Exit: an install from stock and a return to stock on our unit, each
twice.

## 6. Safety design

### 6.1 The safe state

One function, `stage_off()`, used by every path below: for each motor PWM pin, write the safe
output level first, then switch the pin from timer to plain GPIO output (this doesn't depend on
how the timer drives a disabled channel), then stop the timers; heater outputs low as plain GPIO;
fans to their shutdown values. It touches registers only (no RAM state, no locks), so the fault
handler can call it. The safe level of each pin is what M1/M2/M5 show to leave the bridge
without current (both legs low, or the bridge disabled), confirmed by measurement in stage A.

### 6.2 Fault handling

| Event | Detected by | Action |
|---|---|---|
| Klipper shutdown (any cause, incl. `M112`) | Klipper's shutdown hook | `stage_off()`, then the usual shutdown report. Stock has no motor shutdown handler |
| Host gone | Heaters' `max_duration` | Heaters off. Motors keep hold current (as any stepper), dropping to hold after the delay |
| Main loop stuck | FWDGT watchdog | Reset; all pins float until init, then safe (the board must be safe floating: checked in M3) |
| Hard fault, bus fault, NMI | Fault handlers | `stage_off()`, then wait for the watchdog. Stock loops with outputs as they were |
| Phase current above the trip level (a fixed margin over the run current, and an absolute board limit) for N samples | Supervisor, every control period | `stage_off()`, shutdown "Motor overcurrent" |
| Sense signal at the ADC rails, or the start offset outside its window | Supervisor | Motors refused or `stage_off()`, shutdown "Motor current sense fault" |
| Control loop not run in time (missed ADC trigger, overrun) | Counter checked from a Klipper timer | `stage_off()`, shutdown "Motor control overrun" |
| Bus voltage out of range (if measured) | Supervisor | `stage_off()`, shutdown |
| Bad parameters (channel, resistance or inductance 0 or implausible, current above the limit) | Command handlers | Config error at config time. Stock accepts a wild motor index, L = 0 and any current |
| Analog input out of range | Klipper's range check, unchanged | Clean shutdown, reported (stage A exit) |
| Chip temperature above a limit | Internal sensor through a `temperature_sensor` and a firmware check | Shutdown |
| Hardware fault line or comparator trip (if the board has one, 2.4 item 5) | Timer break input | PWM cut by hardware in nanoseconds, then shutdown |

**Current limits live in the firmware.** The board's absolute limit is a compile-time constant
(2.0 A for X/Y and 1.5 A for Z as in [klipper.md](klipper.md): our own margin, well under the
4 A continuous of the AT8236 bridges M1 found ([hardware.md](hardware.md); how hot the board runs
them is not measured)); a configured run current above it is refused, the trip
level is checked every control period. The host checks the same limits first, for a clear error
message, but is not relied on.

### 6.3 Debugging rules

- Never halt or single-step the core with a motor enabled; motor timers set to stop on debug
  halt where the chip allows it, and the bench supply's current limit as the backstop.
- Bench builds (the test commands for the watchdog and fault paths, `tools/build_mcu.sh --printer
  creator5 --bench`, `mainboard-bench.*`) are told apart by their `debug_test_hang` and
  `debug_test_fault` commands, in the data dictionary and in the board's identify answer: the
  build check refuses them in a normal build, `tools/c5_mainboard_bench.py` refuses to run without
  them, and `creator5-mcu` (stage E) is to refuse them on a printer. They share the normal build's
  version string (Klipper's build has no version suffix without a Makefile change).

### 6.4 Test rig

- **Bench supply**, 24 V, adjustable current limit; the main board alone on the bench, limit 0.5-1
  A at first, raised step by step. The supply is what keeps a firmware mistake from becoming a
  burnt bridge.
- **A spare main board**, if one can be bought: the GD32 and the X2600 are on the same board, so a
  spare runs Kiln OS on the bench with no printer around it. With a loose NEMA 17 (any 1.8°,
  1.5-2 A) per channel under test, and a dummy load (lamp or power resistor) on the heater outputs.
- **Without a spare**: the printer's own board, its power through the HA plug, belts and gear left
  in place but moves short and slow, currents low, heaters disconnected until stage A's heater
  tests.
- The X2600 console on a serial bridge, as on the AD5X, to see the system when the network isn't up.

## 7. Effort and risks

Weeks of focused work by one developer with the hardware at hand; ranges, because the unknowns in
2.4 decide a lot.

| Stage | Effort | Main risk |
|---|---|---|
| 0 Discovery | 1-2 weeks | A power stage or sense chain harder to drive than expected (unipolar sense, no fault line) |
| A Chip layer, heaters, flasher | 3-5 weeks | Clock or supply configuration (recoverable through the ROM boot loader); heater safety needs careful tests |
| B Open-loop current control | 4-6 weeks | Sense chain accuracy and timing; dead time; a damaged bridge on the first real current (bench supply limits it) |
| C Sensorless FOC | 6-10 weeks | Observer at low speed (back-EMF near zero, the known hard part); parameter errors |
| D Stall, damping | 4-8 weeks | False stall reports; damping that helps one printer but not another |
| E Install, update | 1-2 weeks | As the AD5X's, little |

About 5-8 months in total. Stages A and B alone (3 months) make the printer usable under Kiln OS
with open firmware: motion like a good stepper driver, without stock's motor control. C and D are
where "better than Flashforge" becomes measurable, and can follow later.

Main risks across stages:

- **Hardware destruction.** A wrong PWM pattern (both legs of a bridge on) or a runaway loop can
  destroy a power stage at full supply current. Mitigations: the safe-state measurement in stage
  A, the bench supply, current trips in firmware, a spare board.
- **The one unit.** Without a spare board every mistake is on the only printer. Buying one
  changes the risk more than any software measure.
- **Chip unknowns.** Settled: the part is a GD32H757VMT6, not the H737 OpenCreator's values are
  for, so those values are checked against the GD32H757 before they are used.
- **Scope creep in C/D.** Stage B is a complete, safe product on its own; C and D are not needed to
  print.

## 8. What to ask the maintainer for

| Item | Why | Needed by |
|---|---|---|
| Macro photos of both sides of the main board (and the chip markings legible) | M1: most of 2.4 | Stage 0 |
| Bench power supply, 24-30 V, 3 A or more, adjustable current limit | Every powered test of our firmware | Stage A |
| Oscilloscope, 4 channels if possible, 100 MHz class; a current probe if available | M5; stage A safe states; stage B | Stage 0 (M5) / A |
| SWD probe, CMSIS-DAP (for example the Raspberry Pi Debug Probe, open firmware) or J-Link; fine wires or a pogo adapter if the header is unpopulated | M4 and firmware debugging | Stage A |
| A spare Creator 5 main board, if Flashforge sells one | The bench rig; protects the printer | Stage B at the latest |
| One loose NEMA 17 stepper, 1.5-2 A, 1.8° | Bench motor | Stage B |
| GigaDevice's GD32H7 datasheet, user manual, firmware library and boot loader application note (from gd32mcu.com) | The register map, boot loader protocol, headers | Stage 0 |
| A thermocouple or IR thermometer | Bridge and motor temperatures | Stage B |

## 9. Next physical steps

1. Photograph the main board (M1) and read the GD32's marking. Nothing is powered.
2. The `debug_read` dump (M2), state (a) only, from the bring-up system: our script
   ([mainboard-dump.md](mainboard-dump.md)), allowlist reviewed first.
3. The read-only ROM boot loader session (M3), with the supply current watched:
   `kiln-flash-gd32 --identify`, then `--read` for a backup of stock ("The flasher" in
   section 5).
4. State (b) of M2 and the scope measurements (M5), once a scope is at hand.
5. Write the answers into [hardware.md](hardware.md) and decide the safe pin states (6.1); then
   stage A.

## 10. Sources and licenses

| Source | What we use | License | How |
|---|---|---|---|
| Mainline Klipper ([Klipper3d/klipper](https://github.com/Klipper3d/klipper), at `klipper.mk`'s commit) | Everything not GD32H7 or motor specific; `generic/armcm_*`, stm32 files where the registers match | GPL-3.0 | Base |
| GigaDevice GD32H7 datasheet, user manual, boot loader application note | Register map, boot loader protocol, electrical limits | Documentation | Facts |
| GigaDevice GD32H7xx firmware library V1.2.0 | Register addresses and bit positions for our own `gd32h7.h`; the order of its 600 MHz clock setup | Peripheral headers BSD-3-Clause; the device header `gd32h7xx.h` and `system_gd32h7xx.c` Apache-2.0 (checked 2026-12-08) | Facts only, no code |
| OpenCreator Kalico ([FlashForge-C5-Modding-Group/kalico](https://github.com/FlashForge-C5-Modding-Group/kalico)), `src/stm32/gd32h7*`, `src/stm32/c5_mainboardgd*.c` | Board facts (2.2), values known to work (PLL, MPU), the shutdown pattern | GPL-3.0, no named author | Facts; code only with `Origin:` if identical anyway |
| OpenCreator Kalico `src/c5_mclib.c`, `stepper_resonance_tester.py` | Nothing | Provenance not documented | Not read for design, not used |
| OpenCreator docs ([opencreatorcfw.github.io](https://opencreatorcfw.github.io/)) | BOOT0/NRST GPIO numbers, 20 kHz loop | No license | Facts |
| MF: [Klipper4FlashForge/mcu-firmware](https://github.com/Klipper4FlashForge/mcu-firmware) at 0b1a4f55, `mcu/mainBoardGD/notes/` | Stock behavior: no watchdog, no motor shutdown, ADC2 table, parameter handling (2.1-2.3) | GPL-3.0; its `recovered/` sources are not used | Facts only, never code |
| SC: [destinal/scribbler](https://github.com/destinal/scribbler) at 763d0d11 | Cross-checks (BOOT0/NRST, sense scale) | GPL-2.0 | Facts |
| KF: [Klipper4FlashForge/firmware](https://github.com/Klipper4FlashForge/firmware) at eda86c1f | Observations on a Creator 5 Pro | Not established | Facts only |
| Stock firmware on our unit: `mainBoardGD.dict.json`, stock config | Commands, constants, pins, motor values | Flashforge's (Klipper GPL-3.0 parts; `mclib` closed) | Facts; the image only for its structure (vector table, size) |
| SimpleFOC's MXLEMMING observer ([Arduino-FOC-drivers](https://github.com/simplefoc/Arduino-FOC-drivers) `src/encoders/MXLEMMING_observer/`, ported from MESC) | **Stage C's first observer:** the flux observer VESC also uses by default, already a SimpleFOC sensor; adapted to two phases by patches to SimpleFOC (its current input already takes a stepper's α/β currents; the flux linkage and the applied voltage are patched; low speed and standstill still need work, [simplefoc.md](simplefoc.md)) | MIT repository, but the observer code carries David Molony's note: BSD-3 use provided the note stays and he is credited as author. An attribution term like this is one GPLv3 section 7(b) allows; read once more before use (checked 2026-12-08) | Used from SimpleFOC as it is (the note stays in SimpleFOC's file); our two-phase change is a patch to it. If its terms are a problem, an Ortega observer from the 2010 paper as an MIT contribution to SimpleFOC |
| SimpleFOC ([simplefoc/Arduino-FOC](https://github.com/simplefoc/Arduino-FOC), [Arduino-FOC-drivers](https://github.com/simplefoc/Arduino-FOC-drivers)) | **The framework for layers 2-3:** two-phase stepper support with four PWM outputs (`StepperMotor`, `StepperDriver4PWM`), current-mode FOC (`foc_current`), current sense, PID and low-pass filters, modulation | MIT (checked on both repositories, 2026-12-08) | A pinned dependency, built as it is; Kiln's changes are MIT patches against it in their own patch folder, offered upstream; a row in borrowed.md |
| VESC firmware ([vedderb/bldc](https://github.com/vedderb/bldc)) | Sensorless observers (Ortega-style flux observer and its variants, PLL), fault handling of a mature motor controller | GPL-3.0-or-later in each source file's header (no license file at the repository root; checked on `motor/foc_math.c`, 2026-12-08): compatible with Kiln Reference for the observer and the fault handling (ideas, not code: the motor code stays MIT, see section 1) |
| MESC ([davidmolony/MESC_Firmware](https://github.com/davidmolony/MESC_Firmware)) | Sensorless FOC with a flux observer and high-frequency injection for low speed, and a stepper build (`MESC_F405RG_Stepper`): the closest open design to this board's problem | BSD-3-Clause **with added conditions** in each file (code taken into copyleft projects must stay permissively licensed, with a license-back): further restrictions that GPLv3 doesn't allow, so likely GPL-incompatible (checked 2026-12-08) | **Ideas only, no code:** its methods are textbook (the papers below); implemented from the papers and VESC |
| Prusa phase stepping ([prusa3d/Prusa-Firmware-Buddy](https://github.com/prusa3d/Prusa-Firmware-Buddy), `lib/Marlin/Marlin/src/feature/phase_stepping/`) | Stepper current-waveform correction calibrated with the accelerometer, against motor ripple: the open counterpart to stock's resonance damping, for stage D | GPL-3.0 for the code (graphics CC BY-NC-SA, not used), checked 2026-12-08 | Ideas; code possible with notice |
| CMSIS-DSP ([ARM-software/CMSIS-DSP](https://github.com/ARM-software/CMSIS-DSP)) | Cortex-M7 math kernels: Clarke/Park, sine/cosine, PID, filters | Apache-2.0 (checked 2026-12-08): only into GPLv3 files, with notice | Code, if it beats our own plain C |
| Ben Katz's motorcontrol ([bgkatz/motorcontrol](https://github.com/bgkatz/motorcontrol)) | A compact three-phase FOC current loop with an encoder | MIT (checked 2026-12-08) | Reference |
| moteus ([mjbots/moteus](https://github.com/mjbots/moteus)) | A well-tested three-phase FOC controller with an encoder: reference for structure and tests | Apache-2.0 (checked 2026-12-08): only into GPLv3 files, with notice | Ideas |
| Smart Stepper ([Misfittech/nano_stepper](https://github.com/Misfittech/nano_stepper)), uStepper | Nothing | No license (checked 2026-12-08) | Not used |
| hoverboard-firmware-hack-FOC ([EFeru/hoverboard-firmware-hack-FOC](https://github.com/EFeru/hoverboard-firmware-hack-FOC)) | Nothing needed (three-phase, Hall sensors) | GPL-3.0 | Not used |
| ODrive firmware 0.5.x ([odriverobotics/ODrive](https://github.com/odriverobotics/ODrive)) | Sensorless PLL estimator, motor parameter measurement at start | MIT (repository, checked 2026-12-08) | Ideas; code with notice if taken |
| Published work: Lee, Hong, Nam, Ortega, Praly, Astolfi, "Sensorless control of surface-mount permanent-magnet synchronous motors based on a nonlinear observer", IEEE Trans. Power Electronics, 2010; Bendjedia et al., sensorless position control of hybrid steppers with an extended Kalman filter, IEEE TPEL, 2012 | Observer theory for stage C | Papers | Ideas |
| STMicroelectronics MCSDK, GigaDevice motor control demos | Nothing | ST: licensed for ST parts only; GigaDevice's: not established | Not used |

The licenses marked "to confirm" are from memory and get checked on the repository itself before
anything is taken, as [../borrowed.md](../borrowed.md) requires.

## 11. Code reuse and licensing

The firmware is GPLv3, like the Klipper it is built on, and the binary Kiln ships is one GPLv3
work: its complete source is published with it, as for everything else Kiln builds
(`tools/publish_sources.sh`). Code from other projects comes in under these rules:

| Source | May we take code? | How |
|---|---|---|
| Klipper | Yes | GPL-3.0, the base |
| VESC (GPL-3.0-or-later per file) | Not for the motor code (it stays MIT for SimpleFOC); possible elsewhere | If ever taken, in separate GPL files with Benjamin Vedder's copyright lines |
| SimpleFOC (MIT) | As a dependency, not copied | Fetched at a pinned commit and built as it is; Kiln's changes to it are patches under MIT in a patch folder of their own, offered upstream. No SimpleFOC code is copied into Kiln's GPLv3 files, and no MIT file lives in Kiln's tree. |
| ODrive, Ben Katz's controller (MIT) | Ideas | Not copied (no mixed licenses in Kiln's tree) |
| CMSIS-DSP (Apache-2.0) | As a dependency, if needed | An unmodified pinned library with its own license, like SimpleFOC; never copied into Kiln's files. Apache-2.0 combines with GPLv3, not with GPLv2-only (never in the kernel or U-Boot). |
| moteus (Apache-2.0) | Ideas | Not copied |
| GigaDevice's GD32H7 firmware library | Only once its license is read | Vendor libraries often say "for use with our parts only". That is a further restriction GPLv3 doesn't allow. If the downloaded package says so, we write our own register headers from the user manual. |
| Prusa's firmware (GPL-3.0 code, CC BY-NC-SA graphics) | Code yes, graphics no | GPL notices kept |
| MESC (BSD-3 with added conditions for copyleft use) | No | Ideas only: likely GPL-incompatible |
| Repositories with no license (Smart Stepper, uStepper) | No | Nothing |
| Code of undocumented origin (OpenCreator's `c5_mclib.c`; Klipper4FlashForge's `recovered/`, their name for it) | No | Facts only, cited |
| ST's MCSDK | No | Its license is for ST parts only |
| Published papers | Ideas | Implemented in our own code. Some sensorless methods (variants of high-frequency injection in particular) have been patented. Before any stage ships, the methods used get a patent check. |
| Forum and Q&A snippets | Only with a known compatible license | Stack Overflow's CC BY-SA 4.0 is one-way compatible with GPLv3; its older CC BY-SA 3.0 posts are not, and unlicensed snippets aren't at all |

Kiln's tree holds only GPLv3 files plus patch folders for its dependencies (each patch under
the dependency's license, with an `Origin:`/`Upstream:` header as Kiln's patches have). Each
dependency gets a row in [../borrowed.md](../borrowed.md), and the firmware's published source
has a third-party notices file listing them and their licenses. A review checks the notices before a stage is
done. The GD32H7 chip layer is written to go upstream to mainline Klipper under its GPLv3; the
motor control stays in Kiln.
