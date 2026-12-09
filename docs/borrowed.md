# What Kiln OS takes from other projects

Kiln OS runs mainline Klipper and builds its own version from the best of three projects: zMod,
Kalico and OpenCreator (OpenCreator's Klipper fork is built on Kalico). We don't switch to any of
them; we cherry-pick what we need on top of mainline, adapt it, and record it here. Kiln OS's
general debt to zMod is described in [zmod-and-kiln-os.md](zmod-and-kiln-os.md), its debt to
OpenCreator in [creator5/opencreator-and-kiln-os.md](creator5/opencreator-and-kiln-os.md).

This page lists every piece taken: code, configuration, and facts we rely on without having
checked them ourselves. Each entry says where it came from (repository, path and commit, or
page), its license, where it went in Kiln OS, and what we changed.

Rules:

- Add the entry in the same change that brings something in.
- A Klipper patch taken from another project keeps its origin in its header
  (`Origin: <repository> <commit>`), in `buildroot/patches/<folder>/klipper/` (`shared/` or
  the printer's folder) like Kiln's own patches, and gets a row here.
- Code only from a repository with a license that allows it (table below). A repository
  without a license gives us facts and ideas, never code.
- Check each piece's own origin, not just the repository's license: zMod is Apache-2.0, but
  parts of it come from GPL projects (its `THIRD_PARTY_LICENSES.txt` lists Klipper, Moonraker,
  GuppyScreen, Fluidd, Mainsail and the AD5M Klipper mod under GPLv3, BusyBox and Buildroot
  under GPLv2). The row names the license of the piece itself.

## Licenses

Kiln OS is GPLv3. What may go where:

| Piece's license | Into Kiln OS's GPLv3 code (Klipper, Moonraker, tools, scripts) | Into the kernel (GPLv2 only) and U-Boot patches |
|---|---|---|
| GPLv3, GPLv3+ | Yes | No |
| GPLv2+ | Yes, as GPLv3 | Yes |
| GPLv2 only | No | Yes |
| Apache-2.0 (zMod's own code) | Yes, but not mixed into a GPLv3 file (below) | **No**: Apache-2.0 and GPLv2 don't mix |
| MIT, BSD | Yes, but not mixed into a GPLv3 file (below) | Yes, keeping the notice |
| No license | No (facts and ideas only) | No |

What we bring in under another license (Apache-2.0, MIT, BSD) is never merged into a file of
our own: Kiln's own files are GPLv3 only. It comes in one of two ways, with all its license
details covered:

- **As a dependency**, fetched at a pinned commit and built as it is; what we change in it is a
  patch under its own license, in a patch folder of its own, offered upstream where it fits
  (SimpleFOC for the Creator 5's motor control: [creator5/mainboard-firmware.md](creator5/mainboard-firmware.md)).
- **As a file of its own**, under its own license, with its copyright line, the license text or
  a pointer to it, a note that we changed it and how (Apache-2.0 section 4), and any NOTICE text
  (zMod has no NOTICE file today; if a later version adds one, its text goes along).

Either way the piece gets a row here and a line in the published sources' third-party notices.
- When a borrowed fact has been checked on our own unit, say so in its row. When borrowed code
  has been rewritten until nothing of it is left, move its row to "No longer used".

## Sources

| Short name | What | License |
|---|---|---|
| zMod | Mod for the Adventurer 5M, AD5X and Creator 5 Pro: [github.com/ghzserg/zmod](https://github.com/ghzserg/zmod) | Apache-2.0 for its own code; parts from other projects keep theirs |
| Kalico | Klipper fork: [github.com/KalicoCrew/kalico](https://github.com/KalicoCrew/kalico) | GPL-3.0 |
| OpenCreator Kalico | OpenCreator's Kalico, with the GD32H7 port, the Creator 5 board layers and its motor control: [github.com/FlashForge-C5-Modding-Group/kalico](https://github.com/FlashForge-C5-Modding-Group/kalico) | GPL-3.0 |
| OpenCreator | Creator 5 / 5 Pro custom firmware: [github.com/FlashForge-C5-Modding-Group/OpenCreator](https://github.com/FlashForge-C5-Modding-Group/OpenCreator), docs at [opencreatorcfw.github.io](https://opencreatorcfw.github.io/) | No license: facts only |
| MF | Klipper4FlashForge/mcu-firmware: a recovery of Flashforge's MCU images with notes on their behavior, read at `0b1a4f554ce5eeef549e5e278f6594f501a926ac` | GPL-3.0. Facts only: its sources are reconstructed from Flashforge's binaries, so no code is taken |
| SC | destinal/scribbler: an emulator of the Creator 5 boards, read at `763d0d118fcd5e54d339880d7c8141702a2d3174` | GPL-2.0. Facts only |
| SimpleFOC | Field-oriented motor control library, a pinned dependency of the Creator 5 main board firmware: [simplefoc/Arduino-FOC](https://github.com/simplefoc/Arduino-FOC) v2.4.0 `4f072b365f6e0185adca544071e595834405babc`, [simplefoc/Arduino-FOC-drivers](https://github.com/simplefoc/Arduino-FOC-drivers) v1.0.9 `ed05aa1644de36cbd19f43e8ea5c3edb643cefa9` | MIT (the MXLEMMING observer also carries David Molony's attribution note, kept in SimpleFOC's file) |
| KF | Klipper4FlashForge/firmware ("Reforge" mod), notes with decompiled stock routines and measurements on a Creator 5 Pro, read at `eda86c1fa19fd47c9efa77c8ee1d9638dc124450` | Not checked. Facts only |
| HelixScreen | The touch screen app Kiln OS ships: [github.com/prestonbrown/helixscreen](https://github.com/prestonbrown/helixscreen), read at v1.2.0-alpha.5 | GPL-3.0. Here: facts about which Klipper objects and fields it reads |
| klipper-toolchanger | Klipper tool changer extra: [github.com/viesturz/klipper-toolchanger](https://github.com/viesturz/klipper-toolchanger) | Not checked. Not read: its status field names reach us only as HelixScreen reads them |
| N32G430 docs | Nations Technologies' N32G430 series user manual V1.0 (UM, Chinese, 606 pages) and data sheet V1 (DS), and the register header `n32g430.h` v1.0.1 of Nations' N32G430 SDK, read as mirrored in [SoCXin/N32G430](https://github.com/SoCXin/N32G430) at `3c0c499f` (`docs/UM_N32G430系列用户手册V1.pdf`, `docs/DS_N32G430系列数据手册V1.pdf`, `src/firmware/CMSIS/device/n32g430.h`) | Vendor documentation; the header carries Nations' BSD-style notice. Facts only (register addresses, bit positions, limits); no code taken |
| GD32H7 library | GigaDevice's GD32H7xx firmware library V1.2.0 (headers and drivers), read as mirrored in RT-Thread-packages: [gd32-arm-cmsis](https://github.com/RT-Thread-packages/gd32-arm-cmsis) at `62766d01`, [gd32-arm-series](https://github.com/RT-Thread-packages/gd32-arm-series) at `f465b9ab` | BSD-3-Clause. Facts only (register addresses and bit positions); no code taken |

## Code and configuration

| Kiln OS file | Printer | From (repository, path, commit) | License | Changes |
|---|---|---|---|---|
| None: fetched at the pins in `klipper/mcu-deps/simplefoc/simplefoc.pins`, built as it is ([creator5/simplefoc.md](creator5/simplefoc.md)) | Creator 5 | SimpleFOC (above) | MIT | MIT patches in `klipper/mcu-deps/simplefoc/patches/` (Arduino-FOC 0001: `_atan2` NaN at 0/0, 0002: applied voltage for observers, 0003: circular voltage limit, 0004: non-blocking `init()`/`initFOC()`; Arduino-FOC-drivers 0001: MXLEMMING flux linkage for two-phase motors, 0002: MXLEMMING on the applied voltage with dead-time compensation), offered upstream |
| None: `klipper/creator5/motor/sim/stepgen.c` (a test tool, not in the image) links a Klipper checkout's `klippy/chelper/` (`itersolve.c`, `trapq.c`, `stepcompress.c`, `kin_cartesian.c`, `kin_shaper.c`, `pyhelper.c`, `msgblock.c`) at `klipper.mk`'s commit; the ZV shaper's two pulses are retyped from `klippy/extras/shaper_defs.py` (`get_zv_shaper`, a formula) | Creator 5 | Mainline Klipper `29d4ec2d` | GPL-3.0 | Not copied: built from the checkout ([creator5/stepglue.md](creator5/stepglue.md), section 8) |

## Facts

Hardware facts in the docs that come from another project and are not yet checked on our
own units, and interfaces we match. "Kind" in the From column: *measured* (seen on a printer), *binary-derived* (from
Flashforge's stock images, by disassembly or by reading their tables), *config* (from
Flashforge's or OpenCreator's printer configs), *interface* (object, field and command names
another program reads or sends). Paths are in the source repository.

| Fact | Printer | Used in | From | Checked on our unit |
|---|---|---|---|---|
| Main MCU is a GD32H737VGT6 (stock firmware calls itself `gd32h757zg`) | Creator 5 | [hardware.md](creator5/hardware.md) §1, §7 | [OpenCreator hardware page](https://opencreatorcfw.github.io/reference/architecture/hardware/), read 2026-12-08 | No |
| Toolhead and heater boards are N32G455, the level board an N32G430 | Creator 5 | [hardware.md](creator5/hardware.md) §1, [stock-klipper.md](creator5/stock-klipper.md) | same | No |
| The three small boards keep Flashforge's boot stage after every reset until released | Creator 5 | [stock-klipper.md](creator5/stock-klipper.md) | same | No |
| The main board's bootloader is the chip's ROM, entered with BOOT0 on SoC GPIO 50 and reset on GPIO 49 | Creator 5 | `kiln-mainboard-reset` (`board/creator5/mainboard-reset/`; NRST pulse with BOOT0 low, [mainboard-firmware.md](creator5/mainboard-firmware.md) "Stage S") | same | No |
| The main board drives the X/Y/Z windings directly from timer channels, 20 kHz loop, PI current control | Creator 5 | [hardware.md](creator5/hardware.md) §7 | [OpenCreator motor control page](https://opencreatorcfw.github.io/reference/architecture/motor-control/), read 2026-12-08 | No |
| The main board firmware's stall flags are the virtual pins PJ3, PJ7 and PJ11 (stock's pin aliases name them the X, Y and Z endstops) | Creator 5 | [klipper.md](creator5/klipper.md), `klipper/creator5/extras/creator5_mclib.py` (refuses them as endstops) | OpenCreator Kalico, `src/stm32/c5_mainboardgd_gpio.c` at efc2583b; MF `mcu/mainBoardGD/notes/gpio-trsync-recovery.md` (binary-derived) | No |
| Main board port J: PJ0-3 step/dir/enable/stall of the firmware's `stepper_y`, PJ4-7 `stepper_x`, PJ8-11 `stepper_z`, PJ12-14 step/dir/enable of `extruder` (no stall); writing PH2/PH3 sets two step-inhibit flags | Creator 5 | [klipper.md](creator5/klipper.md), [hardware.md](creator5/hardware.md) §7, `creator5_mclib.py` (motor from the pins), `creator5.cfg` | MF `mcu/mainBoardGD/notes/gpio-trsync-recovery.md`, `notes/motor-control.md` (binary-derived) | No |
| A main board motor gets current only while its enable pin is written 0, at run current and a fixed 45 degree electrical angle; a nonzero write zeroes the current and turns its PWM off | Creator 5 | [klipper.md](creator5/klipper.md), [bring-up.md](creator5/bring-up.md), `creator5.cfg` | MF `mcu/mainBoardGD/notes/gpio-trsync-recovery.md`, `notes/motor-publication-recovery.md` (binary-derived) | No |
| mclib units: rs mΩ, ls µH, km /10⁶ then /50 inside; microsteps as an exponent (16 = 4), not range-checked; currents mA, hold clamped to run, run not clamped; stall flagged while a filtered current is below stallthrs/1000 (0 = never); damping `tdx >> 1` selects the 1st/2nd/4th harmonic, amplitude and phases /1000 (radians), X and Y only; `mclib_identify_motor` a stub | Creator 5 | [klipper.md](creator5/klipper.md), `creator5_mclib.py` | MF `mcu/mainBoardGD/notes/motor-control.md` (binary-derived; "0 = off" derived there) | No |
| The main board firmware never starts its watchdog, its fault handlers loop forever, and it has no motor control shutdown handler: a hung board keeps enabled motors energized and its heater outputs (PD2, PE13) at their last level until NRST or power-off | Creator 5 | [klipper.md](creator5/klipper.md), [bring-up.md](creator5/bring-up.md), `creator5.cfg`, `creator5-pro.cfg`, `creator5_mclib.py`, `creator5_mainboard_guard.py` | MF `mcu/mainBoardGD/PLAN.md`, `notes/scheduler-recovery.md`, `notes/interrupt-hardware-recovery.md` (binary-derived; the consequence inferred there) | No |
| The main board's `queue_digital_out` moves a late request to now + 5 ms instead of failing | Creator 5 | [klipper.md](creator5/klipper.md), `creator5.cfg` | MF `mcu/mainBoardGD/notes/adc-output-runtime-recovery.md` (binary-derived) | No |
| `GDMainboard close/Close_num/Temp_waketime` is a late-timer diagnostic sent before every `shutdown` and `is_shutdown`; the main board's out-of-range path is upstream's "ADC out of range" shutdown | Creator 5 | [bring-up.md](creator5/bring-up.md) (open question) | MF `mcu/mainBoardGD/notes/scheduler-recovery.md`, `mcu/levelBoard/notes/eddy-sensor.md` §8 (binary-derived) | No: our run saw silence instead |
| The small boards' boot stage: 115200 8N1, banner `Ready` repeated at intervals over 5 s, host sends `A`, ack 0x01 on the level board and 0x06 on the heater board; closing a port with HUPCL set resets the board | Creator 5 | [klipper.md](creator5/klipper.md), `kiln-boards-wake` | KF `docs/notes/10-hardware.md`, `pkgs/anvil-core/payload/bin/ff_mcu_bringup.py` docstring (binary-derived and measured) | No |
| The toolhead and heater boards' `reset` sets the boot stage's skip flag (BKP 0x1234); the level board's writes none, so it waits in its boot stage after a reset | Creator 5 | [klipper.md](creator5/klipper.md), `creator5.cfg`, `creator5_boot_stage.py` | SC `docs/creator5-provenance.md`; MF `klipper/src/generic/armcm_reset.c` (behavior only) (binary-derived) | Yes, the bring-up's MCU reset test (2026-12-08) |
| The extruder driver is a TMC2209 (step PB14, dir PB15, enable PB12, UART PB11/PB10, address 0); the grip motor an A4988 (step PC14, dir PA2, enable PA3, current by PWM on PB0, endstop !PC15) | Creator 5 | [hardware.md](creator5/hardware.md) §8, `creator5.cfg`, `toolchanger.cfg` | SC `host/core/parts/boards/flashforge/creator5-eboard.json`; KF `docs/notes/10-hardware.md` (config) | Pins: yes, the stock config; driver chips: no |
| Heater board PA3 is the hotends' 24 V supply switch, held high | Creator 5 | `creator5.cfg` | SC `host/core/parts/boards/flashforge/creator5-heaterboard.json`; KF `docs/notes/10-hardware.md` (config) | No |
| The RS-485 port (X2600 UART3, ttyS3) carries the filament drying box, with its own protocol | Creator 5 | [hardware.md](creator5/hardware.md) §2 | KF `docs/notes/10-hardware.md`, `docs/notes/00-overview.md` (binary-derived, from stock's app) | No |
| Main board motor PWM: TIMER3 on PB6-PB9, TIMER7 on PC6-PC9, TIMER1 on PA0-PA3, four channels per motor, 20 kHz; current sense on PB1/PB0, PC5/PC4, PA7/PA6 (ADC0, ADC1); 25 MHz crystal | Creator 5 | [mainboard-firmware.md](creator5/mainboard-firmware.md) §2 | OpenCreator Kalico, `src/stm32/c5_mainboardgd.c`, `src/stm32/gd32h7.c` at a369eaad | No |
| GD32H7 register map: base addresses and register offsets of the RCU, GPIO, timers, ADCs, flash controller, DBG, PMU, SYSCFG, TRIGSEL, DMA and DMAMUX; clock enable bits; field positions used to decode them; which timers have which registers | Creator 5 | [mainboard-dump.md](creator5/mainboard-dump.md), `kernel-ingenic66/creator5/mainboard-dump.py` | GD32H7 library, `gd32h7xx.h` and `gd32h7xx_{rcu,gpio,timer,adc,fmc,dbg,pmu,syscfg,trigsel,dma}.h/.c` (vendor) | No |
| Heater and toolhead boards: 12 MHz crystal, USART1, flash 512 KiB (heater) and 256 KiB (toolhead) with the application at 0x08010000, 128 KiB RAM | Creator 5 | [board-firmware.md](creator5/board-firmware.md) §1, `klipper/mcu-configs/creator5-*.mainline.config` | OpenCreator Kalico, `src/stm32/Kconfig`, `scripts/build_c5_update.py` (board profiles) at a369eaad. Offset and stack also our read of the stock hex files | Offset, stack, clock, baud: yes (stock images, bring-up `identify`); crystal, flash size: no |
| The stock dictionaries' `RESERVE_PINS_serial` `PH10,PH9` is a naming bug for PA10/PA9 | Creator 5 | [board-firmware.md](creator5/board-firmware.md) §1 | MF `docs/provenance.md` (binary-derived) | Consistent with the stock config (PA9/PA10 unused); not measured |
| The Creator 5 control package's `IAPCommand` has sha256 `c258bf96…f68`, the same as the AD5X's stock `IAPCommand` (`tools/flash_iap.py`'s protocol) | Creator 5 | [board-firmware.md](creator5/board-firmware.md) §5.1 | OpenCreator Kalico, `scripts/build_c5_update.py` (`CANONICAL_IAP_SHA256`) at a369eaad; our hash of our AD5X copy | Our AD5X copy: yes; the unit's own: no |
| HelixScreen finds a tool changer by a `toolchanger` object and reads `status` (`ready`, `changing`, `error`, ...), `tool_number` (-1 none), `tool_numbers`, `tool_names` from it, and `active`, `mounted`, `detect_state` (`present`/`mounted`, `absent`), `extruder`, `fan`, `gcode_x/y/z_offset` from each `tool <name>` object (klipper-toolchanger's names); it sends `SELECT_TOOL`, `UNSELECT_TOOL`, `INITIALIZE_TOOLCHANGER`, `ASSIGN_TOOL`, `SET_TOOL_PARAMETER` unless a provider row in `toolchanger_addon.cpp` / `tool_offsets.cpp` says otherwise. No code | Creator 5 | `klipper/creator5/extras/creator5_toolchange.py` (publishes those objects), HelixScreen patch `creator5/0124` | HelixScreen `src/api/moonraker_discovery_sequence.cpp`, `src/printer/ams_backend_toolchanger.cpp`, `tool_state.cpp`, `toolchanger_addon.cpp`, `tool_offsets.cpp` at v1.2.0-alpha.5 (interface) | Not on a printer; Kiln's batch check (mainline Klipper) loads the objects |
| Level board: 16 KiB boot stage, application at 0x08004000, 16 KiB RAM, the boot stage's IAP as the other boards'; probe an LC oscillator counted by TIM8 on PA0, read as virtual pin PD0; the chip is an N32G430 (GPIO, RCC, IRQ map) | Creator 5 | [board-firmware.md](creator5/board-firmware.md) §6 | MF `mcu/levelBoard/README.md`, `notes/eddy-sensor.md`, `docs/provenance.md` (binary-derived); SC `docs/creator5-provenance.md` (N32G430 manual) | Offset and stack: yes (stock hex); the rest: no |
| Stock keeps each unit's calibration on `userdata`: `config/printer.cfg`'s `SAVE_CONFIG` block (hotend PID, input shaper, the bed mesh as `[bed_mesh MESH_DATA]`, Klipper's format) and `firmwareRes/config/`: `extruder.json` (`tN_offset_x/y/z`, `x/y/z_station_pos`), `zoffset.json` (`z_offset_t1`-`t4`), `general.json` (`zAxisOffset`), each a JSON object followed by a `/* ... */` comment | Creator 5 | [klipper.md](creator5/klipper.md) "Stock calibration", `tools/ad5x_unit_cfg.py` (`--printer creator5`), `S05ad5x-data` | Our read of the tested unit's `userdata` (eMMC backup, 2026-12-08), config; no file of it in the repository | Locations and format: yes (one unit). What the tool positions are measured against and that `z_offset_t1` is tool 0: no |
| The stock toolhead firmware's dictionary has `set_trigger_threshold threshold=%i` and `endstop_recover_state oid=%c` (its eddy probe) and lists PG0 as a pin; mainline Klipper's has neither command | Creator 5 | [klipper.md](creator5/klipper.md) "The probe and the toolhead firmware", `creator5_stock_probe.py`, `kiln-boards-wake` (`firmware=`) | Our read of the stock `eBoard` dictionary (the unit's control package) and of our mainline build's | Yes (both dictionaries, batch mode) |
| Level board probe: TIM8's external trigger input on PA0 (AF8) counts the oscillator; PA1 is driven high at start (purpose unknown); the oscillator runs at about 1 MHz and its frequency drops near its target (stock's value rises) | Creator 5 | [board-firmware.md](creator5/board-firmware.md) §6, `klipper/mcu-patches/creator5/0009`, `creator5_eddy.py` (period mode is the default) | MF `mcu/levelBoard/notes/eddy-sensor.md` §1, §4 (binary-derived; the frequency estimate is MF's own) | No. PA0 = TIM8_ETR AF8 agrees with the N32G430 manual |
| The level board's N32G430 has 64 KiB of flash (the N32G430 comes with 32 or 64 KiB) | Creator 5 | `creator5-levelboard.mainline.config` (`FLASH_SIZE`), `tools/build_mcu.sh` (image end check) | Our read of stock `levelBoard.hex` (it ends at 0x0800A850); DS table 1-1 (sizes) | Yes, from the stock image |
| N32G430 memory map: peripheral bases (APB1 0x40000000, APB2 0x40010000, AHB 0x40020000; TIM2 +0x0000, IWDG +0x3000, PWR +0x7000 on APB1; AFIO +0x0000, TIM1 +0x2C00, TIM8 +0x3400, USART1 +0x3800 on APB2; RCC +0x1000, FLASH +0x2000, GPIOA-D +0x3400-0x4000 on AHB); SRAM 16 KiB at 0x20000000; interrupt numbers (TIM2 27, USART1 36, TIM8_UP 43) | Creator 5 | `klipper/mcu-patches/creator5/0008` (`src/stm32/n32g430.h`) | N32G430 docs: UM figure 2-2 (p. 30, address map), header `n32g430.h` (bases, `IRQn`) | No |
| N32G430 RCC: CTRL (HSIEN 0, HSIRDF 1, HSEEN 16, HSERDF 17, PLLEN 24, PLLRDF 25), CFG (SCLKSW 1:0, SCLKSTS 3:2, AHBPRES 7:4, APB1PRES 10:8 and APB2PRES 13:11 with 0xx = /1, 100 = /2 ... 111 = /16, PLLSRC 16, PLLHSEPRES 17, PLLMULFCT 21:18 plus bit 27 (x2-x16, x17-x32), MCOPRES 31:28 where 0 and 1 are not allowed), APB2PRST/APB1PRST/AHBPCLKEN/APB2PCLKEN/APB1PCLKEN/AHBPRST at 0x0C/0x10/0x14/0x18/0x1C/0x28 with their bits (GPIOA-D 7-10, ADC 12, CRC 6, DMA 0; AFIO 0, BEEPER 1, TIM1 11, SPI1 12, TIM8 13, USART1 14, UART3 17, UART4 18, SPI2 19; TIM2-6 0-4, COMP 6, WWDG 11, USART2 17, I2C1/2 21/22, CAN 25, PWR 28), PLLHSIPRE at 0x40 (bit 0: HSI /2 into the PLL); limits 128 MHz (AHB), 64 MHz (APB2), 32 MHz (APB1); timer clock x2 when its APB divides; PLL input 4-32 MHz, output 32-128 MHz; HSI 8 MHz, -1.5..+2 % over -40..105 °C; LSI 40 kHz; HSE on PD14/PD15 | Creator 5 | `0008` (`n32g430.c`, `n32g430.h`), [board-firmware.md](creator5/board-firmware.md) §6.1 | N32G430 docs: UM RCC chapter (p. 70-98), p. 108 (HSE pins); DS tables 4-17, 4-18, 4-20 | No |
| N32G430 flash access: FLASH_AC LATENCY 2:0 (0 to 3 wait states per 32 MHz of HCLK), PRFTBFE 4, ICAHRST 6, ICAHEN 7 (clear, reset, set to enable the cache) | Creator 5 | `0008` (`n32g430.c`) | N32G430 docs: UM FLASH_AC (p. 47-48), iCache (p. 45) | No |
| N32G430 GPIO: PMODE 0x00 (2 bits: input, output, alternate, analog), POTYPE 0x04, SR 0x08 (1 bit slew rate), PUPD 0x0C (none, up, down), PID 0x10, POD 0x14, PBSC 0x18 (set low half, clear high half), AFL/AFH 0x20/0x24 (4 bits per pin), PBC 0x28, DS 0x2C; port C has PC13-15 only, port D PD0 and PD12-15; PA13/PA14 are SWD after reset | Creator 5 | `0008` (`n32g430.h`, `gpio_peripheral`) | N32G430 docs: UM GPIO registers (p. 126-135), table 5-4 (p. 108) | No |
| N32G430 alternate functions: USART1 TX on PA9 and RX on PA10 are AF5; TIM8_ETR on PA0 is AF8 | Creator 5 | `0008` (`serial.c`), `0009` (`freqcount.c`) | N32G430 docs: UM tables 5-16 and 5-13 (p. 112-113) | No |
| N32G430 USART: STS 0x00, DAT 0x04, BRCF 0x08 (integer 15:4, fraction 3:0, baud = clock / (16 x divider)), CTRL1 0x0C (UEN 13, TXDEIEN 7, TXCIEN 6, RXDNEIEN 5, TXEN 3, RXEN 2), status bits TXDE 7, TXC 6, RXDNE 5, OREF 3: the STM32F1's layout | Creator 5 | `0008` (`n32g430.h`, mainline `serial.c`) | N32G430 docs: UM USART chapter (p. 459, 478-483) | No |
| N32G430 IWDG: KEY 0x00 (0x5555 unlock, 0xAAAA reload, 0xCCCC start), PREDIV 0x04 (0 = /4), RELV 0x08, STS 0x0C; with /4 and 0xFFF the timeout is 409.6 ms; IWDG resets the chip by default (PWR_CTRL2.IWDGRSTEN reset value) | Creator 5 | `0008` (mainline `watchdog.c`) | N32G430 docs: UM IWDG chapter (p. 362-365), PWR_CTRL2 (p. 67) | No |
| N32G430 timers: CTRL1 (CNTEN 0, ARPEN 7), CTRL2 MMSEL 6:4 (010: update as TRGO), SMCTRL (SMSEL 2:0, TSEL 6:4, EXTF 11:8, EXTPS 13:12, EXCEN 14: external clock mode 2), DINTEN CC1IEN 1, STS (CC1ITF 1, cleared by reading CCDAT1; CC1OCF 9, cleared by writing 0), EVTGEN UDGN 0, CCMOD1 CC1SEL 1:0 (11: IC1 on TRC, needs TSEL), CCEN CC1EN 0, CNT/PSC/AR/CCDAT1 at 0x24/0x28/0x2C/0x34; TIM2's ITR1 is TIM8; ETR at most a quarter of the timer clock | Creator 5 | `0009` (`freqcount.c`), [board-firmware.md](creator5/board-firmware.md) §6.2 | N32G430 docs: UM TIM1/TIM8 chapter (p. 247-265), TIM2-TIM5 chapter (p. 307-322), tables 9-3 and 10-3 | No |
| Klipper's host places a step where the commanded position crosses the middle between two step positions (`klippy/chelper/itersolve.c`, `half_step`); `stepcompress.c` sends steps up to the smaller of `max_stepper_error` and half the previous interval early, never late; the MCU runs `queue_step` as first step at `interval`, then `interval += add` (`src/stepper.c`); the host steps on both edges when the MCU declares `STEPPER_STEP_BOTH_EDGE` and `step_pulse_duration` is at most 500 ns (`klippy/stepper.py`) | Creator 5 | [stepglue.md](creator5/stepglue.md) §2, §3 | Mainline Klipper `29d4ec2d` (*interface*), read 2026-12-08 | Not a hardware fact: checked by the simulation on Klipper's own code |

## No longer used

Nothing yet.
