# Creator 5 main board register dump

`kernel-ingenic66/creator5/mainboard-dump.py` reads the configuration registers of the main
board's GD32H7 while Flashforge's stock firmware runs on it. It is method M2 of
[mainboard-firmware.md](mainboard-firmware.md) section 3 ("Register dump through stock's
`debug_read`") and step 2 of its section 9: the first look inside the chip that needs no
probe, no scope and no change to the board.

**State: written and dry-run tested against a fake board, not yet run on the printer.**

The tool is provided as is; running it on a printer is at your own risk. This page describes
what it does and why, not a promise about what it can't do to a particular board.

## What it does

1. Opens `/dev/ttyS2` at 230400 baud and runs Klipper's identify handshake, as
   `mcu-identify.py` does. Nothing is configured.
2. Checks that the board is the GD32H7 (`MCU` constant starting with `gd32h7`) and that the
   firmware's dictionary has `debug_read order=%c addr=%u` exactly. Stock's has
   ([mainboard-firmware.md](mainboard-firmware.md) 2.1). Otherwise it stops before reading
   anything.
3. Sends `get_config` once and records `is_config` and `is_shutdown`.
4. Reads registers with `debug_read order=2` (one aligned 32-bit load each), in this order:
   the core and identity registers, the flash controller and the clock controller (RCU); then
   every other peripheral **only if its clock enable bit in the RCU is set**; timer
   capture/compare value registers **only for channels in output mode**.
5. Writes everything to JSON (`/tmp/mainboard-dump-<state>.json`) and prints a summary:
   identity, clocks and PLL, power supply mode, option bytes, each timer and its four channels,
   the ADCs, trigger and DMA routing, and a pin table for each GPIO port.

If the board stops answering, the dump stops at that register and keeps what it has (exit
code 2). The last register in the JSON then points at the one that failed.

How the read-only rule is built in, not just followed:

- After the handshake, the only function that sends anything refuses every command except
  `debug_read` and `get_config`. There is no code path that builds `debug_write`, `reset` or
  any configuration command.
- `debug_read` refuses any address that is not in the reviewed list, any unaligned address,
  and any address on the exclusion list below (a second check on the list itself).
- The list is fixed in the script; `--list` prints all of it without connecting.

## What it reads

473 registers in 31 groups (`--list` prints each with its address, clock gate and source):

| Group | Registers | Clock gate | What it answers |
|---|---|---|---|
| Cortex-M7 `CPUID` | 1 | none (core) | Core part and revision |
| `DBG_ID`, `DBG_CTL0` | 2 | none | Device ID code; trace pin assignment |
| Memory density word (0x1FF0F7E0) | 1 | none | Main flash size (high half, KB) |
| Flash controller (FMC): `CTL`, `STAT`, `OBCTL`, effective and pending option byte status, protection areas, boot addresses, `PID0/1` | 13 | none (the flash interface runs the firmware) | Security level, write protection, boot addresses, watchdog option, product ID |
| Clock controller (RCU): oscillators, PLL0-2, prescalers, clock sources, all clock enables, reset flags | 27 | none | Crystal and PLL setup, bus clocks, which peripherals are on, last reset cause |
| PMU `CTL0`, `CTL2`, `CTL3` | 3 | `APB4EN.4` | Supply mode (LDO, DC-DC, bypass), core voltage scaling |
| GPIO A-H, J, K: `CTL`, `OMODE`, `OSPD`, `PUD`, `ISTAT`, `OCTL`, `AFSEL0/1`, `IFL`, `IFTP` | 10 each | `AHB4EN.0-9` | Every pin's mode, type, speed, pull, alternate function, output and input level |
| TIMER0, TIMER7 (advanced): control, slave mode, channel control, prescaler, period, compare values, composite PWM, repetition, `CCHP` (output enable, dead time, break), multi-mode channels, break sources | 31 each | `APB2EN.0/1` | Which advanced timer drives motor PWM, dead time, break inputs |
| TIMER1-4, TIMER22: control, slave mode, channel control, prescaler, period, compare values, composite PWM | 18 each | `APB1EN.0-3/6` | Motor PWM timers, ADC trigger timers, the step time base |
| ADC0-2: `CTL0/1`, offsets, watchdog 0, regular and inserted sequences, oversampling, watchdog channel selections, differential mode; `SYNCCTL` of ADC0 and ADC2 | 24-25 each | `APB2EN.8-10` | Which channels are sampled, by which trigger, with DMA or not |
| SYSCFG: `PMCFG`, timer input selections, timer trigger configuration of TIMER0-4, 7, 22 | 29 | `APB4EN.0` | Timer trigger chains |
| TRIGSEL: external outputs, ADC triggers, TIMER0/7 break inputs, timer ETI and ITI14 inputs | 23 | `APB2EN.31` | What triggers the ADC samples (the sampling point in the PWM period) |
| DMAMUX request channels 0-15 | 16 | `AHB1EN.23` | Which DMA channel serves which request |
| DMA0, DMA1 channel control and peripheral address | 16 each | `AHB1EN.21/22` | Which DMA channels move ADC results, from which register |

Sources: register addresses and fields are taken from GigaDevice's GD32H7xx firmware library
V1.2.0 (BSD-3-Clause; the `gd32h7xx.h` memory map and the `gd32h7xx_<peripheral>.h` headers,
as mirrored in RT-Thread-packages `gd32-arm-cmsis` at 62766d01 and `gd32-arm-series` at
f465b9ab), which follows the register chapters of the GD32H7xx user manual. Only addresses and
bit positions are used; no code. Where the library's function comments limit a register to
some timers (for example `CCHP` and the repetition counter to TIMER0/7/14-16/40-44, composite
PWM to TIMER0-4/7/22/...), the list follows them. `CPUID` is the ARMv7-M architecture's.

### Why each kind of read leaves the board as it was

- **Configuration registers** (modes, prescalers, periods, compare values, sequences, routing,
  enables): a load returns the value and changes nothing. Stock's motor loop rewrites the
  compare values 20,000 times a second; a read in between doesn't disturb that.
- **Read-only status views** (input levels, PLL ready flags, reset flags, option byte status,
  flash status): their flags are cleared by writing, not by reading (the library clears
  `FMC_STAT`, `TIMER_INTF` and `ADC_STAT` flags by writes).
- **Only clocked peripherals.** A peripheral whose clock is off isn't read at all. Whether an
  unclocked GD32H7 peripheral faults on a read isn't known; stock's fault handler would hang
  with the outputs as they were ([mainboard-firmware.md](mainboard-firmware.md) 2.1), so the
  tool doesn't find out.
- **Interrupts.** Klipper's `debug_read` disables interrupts for the one load (mainline
  `src/debugcmds.c`), well under a microsecond. Stock's motor interrupts are delayed by that
  much, as by any other command.
- **Order.** The RCU and the always-present blocks are read first; nothing else is read
  before the RCU says its clock is on.

### Never read

`--list` prints every excluded address with its reason. In short:

| Registers | Why not |
|---|---|
| ADC `RDATA`, `IDATA0-3`, `SYNCDATA0/1` | Data registers: reading `RDATA` clears the end-of-conversion flag, and these hold the motor current samples and stock's analog readings. A read could take a sample away from stock's code |
| ADC `STAT` | Flags stock's ADC code polls; not needed |
| Timer `CHxCV` and `CHxCOMV_ADD` of a channel in input capture mode | Then they hold a capture result; on STM32-style timers reading it clears the capture flag. The GD32H7 manual's wording wasn't checked, so they are read only for output channels |
| Timer `MCHxCV` (TIMER0/7) | Can be capture registers too; not needed |
| Timer `CNT`, `INTF`, `SWEVG`, `DMATB` | Counter (changes every tick), flags, write-only event register, DMA transfer buffer (an access drives the timer's DMA burst) |
| GPIO `BOP`, `BC`, `TG`, `LOCK` | Write-only set/clear/toggle registers; `LOCK` reads are part of the lock key sequence |
| FMC `KEY`, `OBKEY` | Flash and option byte unlock keys: never touched |
| `RCU_INT`, DMA `INTF/INTC`, DMAMUX `RM_INTF/INTC` | Interrupt flags and flag-clear registers; not needed |
| USART0 (whole block) | The host link itself: its data register belongs to Klipper's receive path |

### Left out because the address isn't confirmed

- **The 96-bit unique ID.** The library reads the memory density word at 0x1FF0F7E0 but has
  no UID address. 0x1FF0F7E8-0x1FF0F7F0 is a guess by analogy with other GD32 families, so it
  is not in the default list; `--include-uncertain` adds it. An unmapped address could fault,
  and on stock that means a hang until NRST or a power cycle.
- **The general-purpose timers' `CFG` register** (offset 0xFC), which the library uses only
  for the advanced timers. Read for TIMER0/7 only.
- **The ADC sequence ranks.** The registers are read; the summary lists the channel numbers
  found but doesn't put them in rank order (the packing isn't worked out yet).

## Running it

On the bring-up system with the MCU ports on (`MCU=1` kernel, [bring-up.md](bring-up.md)):

1. **Power-cycle the printer**, then boot the bring-up system. The dump wants the board as
   stock's firmware leaves it after power-on (state (a) in
   [mainboard-firmware.md](mainboard-firmware.md) section 3): unconfigured, motors disabled.
   After a configuration that went wrong the board may not answer at all (bring-up.md: no
   answer, not even to `identify`, until a power cycle).
2. **Klipper stopped**: nothing else may have `/dev/ttyS2` open (the tool opens it exclusive).
3. **Motors disabled**: in state (a) no `config_mclib` has been sent, so no motor has current.
   Hand on the power switch (the HA plug) as for every main board test.
4. Check the list first: `python3 mainboard-dump.py --list`.
5. Run: `python3 mainboard-dump.py --state a`. The JSON goes to
   `/tmp/mainboard-dump-a.json`; copy it off the printer (the bring-up root is in RAM and on a
   read-only stick).

It takes a few seconds (about 350-470 round trips at 230400 baud). The output's first lines
say what `get_config` reported; `is_config 0` and `is_shutdown 0` is the expected state (a).

State (b), later: send the draft config's motor setup with the motors enabled at low current
and standing still, dump again with `--state b`, and compare:
`mainboard-dump.py --diff mainboard-dump-a.json mainboard-dump-b.json`. That shows what
enabling a motor changes (which timer channels, which pins) without reading anything of
stock's internals.

Without a board: `--self-test` runs the whole dump against a built-in fake board (a plausible
stock state, with TIMER0, TIMER1, PMU and ports F/G/J/K clock-off and two TIMER2 channels in
capture mode) and checks that nothing clock-off or capture-mode was read, that unknown and
excluded addresses and every other command are refused, and that the decoding is right.
`--fake VALUES.json` runs against a fake board given as `{"0xADDRESS": value}`; a read of an
address the file doesn't have fails, as an unexpected read would.

## What to expect

From the facts collected so far ([mainboard-firmware.md](mainboard-firmware.md) section 2), a
stock board after power-on probably shows: system clock from PLL0P at 600 MHz from a 25 MHz
HXTAL; TIMER3 and TIMER7 clocked, PB6-PB9 in alternate function 2 and PC6-PC9 in alternate
function 3, 20 kHz periods (CAR 14999 at a 300 MHz timer clock); PA9/PA10 on USART0 (AF7);
ADC0-2 on; DMA0 channels pointing at ADC data registers; option bytes at no protection (SPC
0xAA) with the factory boot addresses. Every one of these is a claim from other projects; the
dump confirms or corrects them. Whether stock already runs the PWM timers before any motor is
configured (`mclib_init` runs at start) is one of the things it shows.

## First results: state (a), 2026-12-09

On the Creator 5 Pro under the bring-up system (6.6 from the stick), Klipper stopped, about
6 s after an NRST pulse (`kiln-mainboard-reset`) rather than a power cycle: the GD32 itself
starts from reset either way, the power stage may not. `get_config`: `is_config 0`,
`is_shutdown 0`. 331 registers read, 142 skipped (clock off or channel not an output), 3.9 s;
the board kept running. Raw values: [data/mainboard-dump-a-20261209.json](data/mainboard-dump-a-20261209.json).

| What | Found | Against the claims |
|---|---|---|
| Core | CPUID 0x411FC272: Cortex-M7 r1p2; flash density 3840 KB; DBG_ID 0x22120418 | Matches the dictionary's `gd32h757zg` |
| Clock | PLL0P from HXTAL; PSC 5, N 120, P 1: 600 MHz from a 25 MHz crystal; AHB 300 MHz, timer clocks 300 MHz | Confirmed |
| Watchdog | IRC32K off, so the free watchdog isn't running; option byte NWDG_HW 1 (software watchdog) | Confirms: no watchdog in the stock firmware |
| Option bytes | SPC 0xAA (no read protection); boot addresses 0x08000000 / 0x1FF00000 (factory) | Confirmed; BOOT0 high would start the ROM boot loader |
| Motor PWM | TIMER3 (PB6-PB9, AF2), TIMER7 (PC6-PC9, AF3) and TIMER1 (PA0-PA3, AF1) running at 20 kHz (CAR 14999 at 300 MHz), every channel at 0 % with its output off | Confirmed; stock starts the timers before any motor is configured, outputs off |
| Fault cut-off | TIMER7 break input not enabled (BRK0EN 0, BRK1EN 0); POEN 1 | No hardware break line in use (unknown 5): a stall of the firmware leaves the outputs to software |
| Sense timing | TIMER2 and TIMER4 running at 20 kHz with four compare channels each at staggered duty (6.7/31.7/56.7/81.7 % and 7.5/32.5/57.5/82.5 %), no pins on them | Internal ADC trigger timing; TRIGSEL routes inputs 58/59 to ADC0 and 56/57 to ADC1 |
| ADCs | ADC0 and ADC1 on, scan, DMA (DMA0 channels 0/1 to their data registers); channel fields seen ADC0 0, 4, 5, 8, 9, 16 and ADC1 0, 3, 7, 16, 18, 19; ADC2 clock off | Current sense on ADC0/1 confirmed; ADC2 (PC0, PC1, PC3: the thermistors) only starts when Klipper configures them, where the PC0 hang is |
| Pins | PA9/PA10 USART0 (AF7); PA6, PA7, PB0, PB1, PC4, PC5 analog (current sense); PA15 input with pull-up (X endstop); ports D-K clock off | Confirmed; PE0 (a switch in the stock config) is not set up before Klipper configures it |
| Reset flags | BOR, pin, power, software | The pin flag from the NRST pulse |
| Clocks on | AHB1: DMA0, DMAMUX. AHB2: RAMECCMU1. AHB3: RAMECCMU0, CPU. AHB4: ports A-C. APB1: TIMER1-4, TIMER22. APB2: TIMER7, USART0, ADC0, ADC1, TRIGSEL. APB4: SYSCFG, PMU (bit names from GigaDevice's `gd32h7xx_rcu.h`, RT-Thread-packages/gd32-arm-series@f465b9ab) | Every set bit is a documented peripheral, so no undocumented block is running. Stock's motor control is software on timers, ADC and DMA: the chip's TMU (trigonometry), FAC (filters), HPDF (sigma-delta filters), CMP (comparators), TIMER0 and TIMER7's break input are all off |

## How the results answer the plan's unknowns

The numbers refer to [mainboard-firmware.md](mainboard-firmware.md) section 2.4.

| Unknown | Read from | How |
|---|---|---|
| 1 Chip and package | `DBG_ID`, `FMC_PID0/1`, density word, `CPUID`; which GPIO ports stock clocks | The ID and product ID registers against GigaDevice's tables; flash size. Ports F/G/J/K being clocked by stock hints at the 144-pin package but doesn't prove it (the registers exist on the die either way); the package marking (M1) settles it |
| 2 Clock and power | `RCU_CTL`, `PLL0`, `PLLALL`, `CFG0/1`, `PMU_CTL2/3` | Crystal or bypass, PLL source and factors (the crystal frequency follows from `CLOCK_FREQ`), bus prescalers, timer clock; LDO or DC-DC supply and voltage scaling (if stock clocks the PMU; if not, the summary says so) |
| 3 Power stage pins | GPIO tables, timer channel modes, `CHCTL2` polarity, `CCHP` dead time, `CTL1` idle states | Which pins carry PWM, active level, whether complementary outputs or dead time are used (dead time in the timer means one timer channel per half-bridge with complementary pins; none means the bridge driver inserts it or there is none) |
| 4 Current sense | ADC sequences and trigger modes, TRIGSEL, DMAMUX, DMA addresses, analog-mode pins | Which ADC channels sample the phases, which timer event triggers them (the sampling point), how results move |
| 5 Fault signals | `CCHP` BRK0EN/BRK1EN, `AFCTL0/1`, TRIGSEL break inputs, input-mode pins | Whether stock uses any break input or comparator; unused input pins near the bridges are candidates to trace (M1) |
| 6 Bus voltage, temperature | ADC2's configuration; analog-mode pins outside the known thermistor list | An analog pin stock samples that no config names is a candidate for the bus divider |
| 7 Timer per motor | Which of TIMER0/TIMER1 is clocked and running, with which pins in its alternate function | Settles TIMER1 (OpenCreator) vs TIMER0 (MF) for the third motor |
| 8 Heaters | GPIO table rows PD2, PE13 | Mode (output, push-pull or open drain), output level, pull, speed as stock leaves them; not what the heater does while the GD32 is in reset (M3/M5) |
| 9 SWD | PA13/PA14 rows, `DBG_CTL0` | Whether stock leaves them in their debug alternate function or reuses them |
| 10 Option bytes | `FMC_OBSTAT0_EFT/MDF`, `WP_EFT`, `BTADDR_EFT`, `DCRPADDR_EFT`, `SCRADDR_EFT` | Security level, write protection, boot addresses, pending changes |

**BOOT0 and NRST are not involved.** The tool opens the serial port with RTS held inactive, as
`mcu-identify.py` does, and never touches the X2600's GPIO 49 (NRST) or 50 (BOOT0). The board
keeps running stock's firmware throughout; nothing is reset.

What the dump can't answer: anything behind the GD32's pins (bridge parts, shunt values,
amplifier gain, what a floating input does to a bridge). Those stay with the photographs (M1),
the ROM boot loader session (M3) and the scope (M5).
