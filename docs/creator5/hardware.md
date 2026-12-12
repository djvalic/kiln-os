# Creator 5 hardware

What the boards are, how they connect, and which pins the stock firmware uses. Everything here
was read from a running printer (stock firmware with zMod), not measured on the board: the
device tree, the kernel's GPIO and USB state, the kernel modules and their parameters, and the
stock Klipper configuration. Connector names, voltage levels and anything only a meter or a
board photo can show are under [Still open](#11-still-open).

Clean-room note: this describes the hardware in our own words. The stock files were read on a
local copy; they are not in this repository.

> **Warning:** the SoC is the same Ingenic X2600 as the AD5X's, and on the AD5X it mixes 3.3 V
> and 1.8 V banks (see [../ad5x/pinout.md](../ad5x/pinout.md)). The levels on this board have
> not been checked. Don't connect anything to a pin until its level is known.

## 1. The boards

| Board | Chip | Link to the SoC | Klipper name | Role |
|---|---|---|---|---|
| Main board | Ingenic **X2600** (2x XBurst2 MIPS, a RISC-V core) | | | Runs Linux, Klipper's host, the screen |
| Main board | **GD32H757VMT6** (Cortex-M7, 600 MHz, LQFP100, 3840 KB flash; marking read on our unit, section 12). OpenCreator says GD32H737VGT6; the stock firmware calls itself `gd32h757zg` | UART2, 230400 baud | `mcu` | X, Y and Z motors, bed and chamber heaters, chamber fans |
| Toolhead | N32G455 (per OpenCreator), 144 MHz | UART5, 460800 baud | `eboard` | Extruder motor, tool grip motor, part fan, probe, accelerometer, Y endstop |
| Heater board | N32G455 (per OpenCreator), 144 MHz | UART4, 230400 baud | `eheaterboard` | The four hotends' heaters, thermistors and fans, tool docks, filament sensors, doors |
| Level board | N32G430 (per OpenCreator), 128 MHz | UART7, 230400 baud | `levelboard` | The tool alignment bowl under the plate (Pro): its LC sensor and the trigger PD0 (section 10); not a bed probe |

The clocks are the ones each board reports to Klipper at start. The three small boards' stock
Klipper firmware is built for the `stm32f103xe` target, as on the AD5X's N32G455, so the target
name is not the chip: the chip names are from OpenCreator's hardware page (not yet checked on
this unit's boards). The main MCU's firmware is Klipper too, built with Flashforge's motor
library (`mclib`, section 7).

## 2. Ingenic X2600 serial ports

The pin groups are the same as on the AD5X; only what sits on the other end differs.

| Port | Pins (function) | Device | Use |
|---|---|---|---|
| UART0 | PE9–PE12 (f1) | ttyS0 | Linux console, 115200 baud |
| UART2 | PD12, PD13 (f0) | ttyS2 | Main MCU (GD32H7) |
| UART3 | PB22, PB23 (f1) | ttyS3 | RS-485, driver enable on **PC3** (stock's GPIO table: gpio-67, `ingenic,rs485-tx-ena`, output low at idle). The filament drying box, with its own protocol (stock's firmwareExe, not Klipper), per [../borrowed.md](../borrowed.md) "Facts" |
| UART4 | PB24, PB25 (f1) | ttyS4 | Heater board |
| UART5 | PB26, PB27 (f1) | ttyS5 | Toolhead board |
| UART7 | PC4, PC5 (f1) | ttyS7 | Level board |

On the AD5X the RS-485 port (with the same PC3 enable) is UART4 and carries the IFS.

## 3. Other X2600 pins the stock firmware uses

| Pin | Use | Source |
|---|---|---|
| PB7 | Wi-Fi module power | `8821cu.ko power_on=PB07` (same pin as on the AD5X) |
| PB11 | Power key input (`KEY_POWER2`, interrupt) | kernel GPIO table |
| PC0, PC1 | I2C0 SCL, SDA: touch controller | device tree, kernel GPIO table |
| PC7 | Touch interrupt | `gt9xx_touch.ko gtp_irq_gpio=PC07` |
| PC8 | Touch reset | `gt9xx_touch.ko gtp_reset_gpio=PC08` |
| PC10 | Display reset | `lcd_kx070_u1.ko gpio_lcd_rst=PC10` |
| PC11 | A GPIO regulator, `GPIO-POWER0`, **active low**; stock leaves it off (PC11 high). No driver uses it; what it feeds is unknown | stock's `gpio_regulator.sh` (`regulator_gpio0=PC11 active_gpio0=0`), `/sys/class/regulator` (disabled, no users), GPIO registers (2026-12-09) |
| PC14 | Backlight enable, active high | kernel GPIO table (`backlight_gpio0`) |
| PE17 | Speaker amplifier enable, active high (stock leaves it low between sounds) | kernel GPIO table (`spk_gpio`, gpio-145 out lo, 2026-12 recon) |

## 4. USB

The X2600's USB1 port feeds a Genesys GL850-class hub (`05e3:0610`):

| Hub port | Device |
|---|---|
| 1 | USB socket (a USB stick, mounted on `/media`) |
| 2 | Camera: UVC, `05a3:9230` "Integrated Camera", MJPEG |
| 4 | Wi-Fi: Realtek RTL8821CU (`0bda:c811`), 802.11ac, out-of-tree `8821cu` driver in stock |

USB0 (OTG) is enabled in the device tree (stock uses it as an ADB gadget). Where it reaches a
connector is not known yet. There is no Ethernet: the device tree has no MAC enabled.

## 5. Display, touch, sound

- **Display:** 7-inch, a **480 x 800 portrait** panel in a landscape screen, driven by stock's
  `lcd_kx070_u1.ko`: LVDS, the same mode and LVDS settings as the AD5X's KX070, with its own
  timings (480x800@60, HBP 40 HFP 40 HSW 20, VBP 17 VFP 70 VSW 8). Stock's framebuffer is 480 x 800
  (32 bits per pixel, double buffered) and its app draws the landscape screen rotated. Stock also
  carries an ST7701S panel driver (480x800, its own timings), so another panel may be fitted on
  some units; `lcd.sh` picks the KX070 on this one.
  **Mounting:** the panel is turned 90 degrees clockwise in the screen: the framebuffer's top edge
  is the screen's right edge, its left edge the screen's top (checked with a test pattern). Upright
  landscape output is therefore rotated 270 degrees (counter-clockwise) into the 480x800
  framebuffer: `fbcon=rotate:3` for the console, the same for HelixScreen.
- **Touch:** Goodix GT9xx at I2C0 address 0x14, 800 x 480, two touch points, interrupt PC7, reset
  PC8. Stock also carries a `cst8xx_touch.ko` (Hynitron), the likely partner of the ST7701S panel.
  The AD5X uses a TSC2007 at 0x48 instead.
- **Sound:** the X2600's internal codec (`x2600_510_icodec_sound_card`) with the amplifier
  enable on PE17. Stock loads `soc_aic`, `soc_icodec` and the sound card module; its device
  tree has the AIC (I2S) and codec nodes. Kiln:
  the SDK's X2600 machine driver in `creator5.dts`, played through ALSA by Klipper's
  `kiln_sound` and HelixScreen ([../sound.md](../sound.md), "The Creator 5", with the test
  steps). The AD5X's speaker is a piezo on PWM 13 instead; whether its board also carries the
  codec amplifier is not known.
- **Buzzer:** a KUNLUN buzzer is on the main board (section 13). Its drive pin is **not known**;
  what the stock files we have show (our recon of the 5 Pro, outside the repo):
  - stock's kernel GPIO table names no buzzer: its only output named for sound is `spk_gpio`
    (PE17, the codec's amplifier). Stock's device tree lists the PWM controller's possible pin
    groups but gives the controller no pin mux, so it names no buzzer pin either;
  - stock's Klipper config has no section or macro named for a beeper, buzzer, tone or sound,
    and no `M300`; the four boards' data dictionaries have no such names either (a dictionary
    names commands, not what a pin drives, so this rules out little);
  - stock's start script on our 5 Pro bind-mounts `/bin/echo` over `/usr/bin/cmd_pwm` (by its
    name, stock's PWM command tool), so nothing played through it there. Whether Flashforge or
    zMod (installed on that printer) added the line is not known; it hints that something is
    driven from an X2600 PWM channel, but which channel and pin is unconfirmed;
  - the "buzzer" may also be the speaker itself (a magnetic transducer on the amplifier's
    output): not checked. Next steps: follow the buzzer's pads on the board, or with stock
    running read the X2600's PWM and GPIO registers before and during a stock UI sound.

## 6. eMMC

58.2 GiB eMMC (`A31M8C`), HS200, with two 4 MiB boot partitions and an RPMB partition. The
partitions and the boot chain are in [emmc-layout.md](emmc-layout.md).

## 7. Main MCU (GD32H7)

The main board MCU drives the X, Y and Z motors itself: there are no stepper driver chips that
Klipper configures. Klipper sends ordinary step and direction commands, and Flashforge's
firmware turns them into motor currents. Its host module (`mclib`) configures each motor at
start with:

- the motor's phase resistance, phase inductance and torque constant, and the bus voltage
  (24 V);
- run and hold current (X and Y 1.8 A and 1.5 A, Z 1.3 A and 1.1 A);
- step interpolation, and a stall threshold (used on Z);
- optional resonance damping (an amplitude and two phases, for three harmonics), set by a
  factory calibration macro.

That is a field-oriented current controller in the MCU. Mainline Klipper has no such driver and
no GD32H7 support. OpenCreator's Kalico fork has both: a GD32H7 port, the main board's hardware
layer and its own motor control. Kiln writes its own from facts ([README.md](README.md), plan;
[opencreator-and-kiln-os.md](opencreator-and-kiln-os.md)).

Pins on the GD32 (GD32 port names), from the stock configuration:

| Pin | Use |
|---|---|
| PJ0, PJ1, PJ2 | Step, direction, enable of the motor configured as `stepper_y` |
| PJ4, PJ5, PJ6 | Step, direction, enable of the motor configured as `stepper_x` |
| PJ8, PJ9, PJ10 | Step, direction, enable of Z (2.4:1 gear) |
| PJ3, PJ7, PJ11 | The motor control's stall flags (of the PJ0, PJ4 and PJ8 motors), read as endstops; the board's pin aliases name them the X, Y and Z endstops; PJ11 is used by stock's Z homing |
| PJ12, PJ13, PJ14 | Step, direction, enable of the firmware's `extruder` motor, unused on the Creator 5 (no stall flag) |
| PA15 | X endstop |
| PH2, PH3 | Named `enable_pin_tmc_x` and `enable_pin_tmc_y`, held low; writing them sets the motor control's two step-inhibit flags (steps pass only while both are 0) |
| PD2 | Bed heater |
| PC3 | Bed thermistor (4.7 kΩ pull-up) |
| PE13 | Chamber heater (80 % max power) |
| PC1 | Chamber thermistor |
| PC0 | A thermistor named `ptcTemp` |
| PB5 | Chamber light |
| PD14 | Main board fan |
| PE14 | Heater controller fan |
| PE11, PD12, PB10, PE5 | Chamber fans: circulation, heater, loop, cooling |
| PE0 | Front door switch |

The serial link to the X2600 uses PA9 and PA10.

## 8. Toolhead board (`eboard`)

| Pin | Use |
|---|---|
| PB14, PB15, PB12 | Extruder step, direction, enable (one motor for all four tools, 6.5:1 gear); a TMC2209 |
| PB11, PB10 | The extruder TMC2209's UART (rx, tx; address 0). Stock's config doesn't use it |
| PC14, PA2, PA3 | Tool grip motor step, direction, enable |
| PC15 | Tool grip motor endstop |
| PB0 | Grip motor driver current reference (PWM, an A4988) |
| PA1 | Grip motor current (ADC) |
| PB5 | Part cooling fan |
| PA15 | Y endstop |
| PA4 | LIS2DW accelerometer chip select (SPI1) |
| PA0 | An ADC read as `extruder_servo_value` |
| PG0 | The probe: a pin the firmware provides (the chip has no port G), set when the toolhead sensor (stock's `ff_eddy eboard`, threshold -20) crosses its threshold. The sensor is the pin on the toolhead, 13 mm left of and 4 mm in front of the nozzle (stock's `[probe]` offsets): pushing the pin pulls its reading down (about 45 525 at rest, to 45 040), checked 2026-12-10 |

## 9. Heater board (`eheaterboard`)

| Pin | Tool 1 | Tool 2 | Tool 3 | Tool 4 |
|---|---|---|---|---|
| Heater | PC6 | PC7 | PC8 | PC9 |
| Thermistor | PC0 | PA4 | PA5 | PA7 |
| Hotend fan | PC11 | PA1 | PA6 | PB10 |
| Dock: tool present | PC12 | PC4 | PB14 | PC5 |
| Dock: tool gripped | PC10 | PB6 | PD2 | PA12 |
| Filament present | PC13 | PC14 | PC3 | PA2 |
| Filament motion | PA15 | PB13 | PB11 | PB12 |

Also: PA3 switches the 24 V supply to the hotends (`DC24V_CTL`, on at start), PC1 reads a
current (ADC), PC2 is the top door switch.

## 10. Level board (`levelboard`)

An eddy-current probe for bed levelling (Flashforge's `ff_eddy` module; the toolhead board has
one too) and PD0, the input of the nozzle alignment bowl under the build plate (`e_stop` in
stock's config: `^!levelboard:PD0`, pull-up, active low). Checked 2026-12-10 with the plate off
and mainline Klipper reading PD0 as a button: a screwdriver touched to each side of the bowl's
rim trips it once per touch; pressing the plate does not. PD0 is not a wire: stock's level board
firmware reports it as a virtual pin, its detector on the LC oscillator it counts on PA0
([board-firmware.md](board-firmware.md) section 6, MF), so a touch that deflects the bowl trips
it; no electrical contact is needed. Stock's app (`firmwareExe`) moves each
nozzle into the bowl until the rim trips PD0 from several directions (`ESTOP AXES=`), fits a
circle through the contacts (`fitCircleByLeastSquares`), and sets the tools' X/Y and Z offsets
from the centers (`SET_GCODE_OFFSET`); from its strings, not traced through its code. Touching
the rim also moves the level board's sensor reading (stock's `ff_eddy levelboard`, read with
`get_basic_param num=0`: about 46 040 at rest, up to +600 on a touch); pressing the plate moves
neither, so nothing on this printer weighs the plate.

Stock's routine, its factory runs on our unit touch by touch, and Kiln's version:
[tool-alignment.md](tool-alignment.md). In short: stock's calibration log on our unit
(`calibration-mgr-test-SN….txt` in its config folder) has two
runs, each the bowl's center as the toolhead saw it for the probe pin (`TS`) and each nozzle
(`T0`-`T3`), in mm:

| Run | TS | T0 | T1 | T2 | T3 |
|---|---|---|---|---|---|
| 1 | 28.10, 214.03, -1.82 | 15.25, 213.73, 1.05 | 14.91, 213.91, 1.15 | 15.08, 213.61, 1.20 | 15.14, 213.46, 1.03 |
| 2 | 28.07, 213.87, -1.81 | 15.31, 213.57, 1.09 | 14.97, 213.78, 1.18 | 15.12, 213.48, 1.23 | 15.18, 213.33, 1.08 |

The bowl is at about X 15, Y 214 for the nozzles; the pin reads it about 12.8 mm further in X, as
the probe's `x_offset: -13`. The nozzles differ by up to about 0.4 mm in X/Y and 0.2 mm in Z; the
second run shifted everything about 0.15 mm in Y together.

## 11. Still open

- Connector names, positions and pin orders on every board; voltage levels of each X2600 bank.
- The drying box's protocol on the RS-485 bus (UART3).
- The display's interface and whether units ship with the ST7701S panel.
- Where USB0 (OTG) reaches a connector, and whether there is a recovery path over it like the
  AD5X's J28.
- The debug headers of the three small boards and their chip markings (the main board's are in
  section 12).
- Which of the 12 PWM pins goes to which AT8236 input (IN1/IN2 of which bridge), and what the
  ISEN shunts' voltage reaches the ADC through (section 12).
- The AC board's two switches (K2, K3) and their drivers (U29, U30): part numbers.
- The "S" pin of the toolhead and heater board links (section 12).
- The X2600's RISC-V core: stock's Klipper `start.sh` loads `/usr/prog/libmcu-bare.bin` (225 KB,
  a Klipper MCU firmware on Ingenic's HAL: GPIO, ADC, PWM, SPI, I2C) with `cmd_mcu write_firmware`
  and boots it before Klipper starts. Nothing connects to it: the Klipper config has only the four
  boards, and `soc_mcu.ko`'s virtual UART never appears in `/dev`. It looks like an unused leftover
  (stock's `klippy.py` has its reload commented out). Kiln leaves the core off, its 4 MiB reserved.
- What the SoC's ADC inputs (AUX0-15, PE5-PE20) are wired to; stock loads its ADC driver with
  only `adc_vref=1800`.

## 12. What the boards carry (photos of our 5 Pro, 2026-12-09)

Read from photos of the open case; part numbers are the markings, functions are from the
datasheets named.

**Main board, "FFP0331_Main_Board_V4.0.1", 2026-1-15:**

| Ref | Marking | What it is |
|---|---|---|
| U3 | GigaDevice GD32H757 VMT6 | The main MCU: GD32H757VMT6, LQFP100 (not the 144-pin `zg` stock's build names, nor OpenCreator's GD32H737VGT6). Its crystal: "SCTF 25.000", 25 MHz |
| U13, U14, U16, U17, U19, U20 | AT8236 GC05D1Y | Six single H-bridges for brushed DC motors, ESOP-8: one per motor winding (3 motors x 2 windings), each with a 0.1 Ω ("R100") current-sense resistor on its ISEN pin. Below |
| U15 | AH2X S-04L | Next to the MCU's core-voltage test point (TP37 `VCORE_MCU`); not identified |
| — | RTL8811CU | Wi-Fi module, 2.4/5 GHz (USB) |
| — | GL852G | USB 2.0 hub (Genesys Logic), own 12 MHz crystal |
| — | Rayson RS70B64G4 | Next to the X2600; probably the eMMC |
| J9 | VCC, CLK, DIO, GND | The GD32's SWD header |
| J10 | RX, TX, 24V | Connector next to J9 |
| J4 | V, TMS, TDI, TDO, TCK | JTAG header next to the X2600 |
| — | GND, RX, TX, VCC "Debug" | 4-pin header next to the eMMC; the X2600's console is UART0 (section 2), not yet checked that this is it |
| K4 | BOOT | Two pads near the X2600, next to an RST test point (TP8) |

**The motor bridges: AT8236.** Hangzhou Zhongke Microelectronics' datasheet (AT8236-S409-V1.1;
other vendors sell parts under the same number, and the marking doesn't name the vendor):
- Pins: 1 GND, 2 IN2, 3 IN1, 4 VREF, 5 VM, 6 OUT1, 7 ISEN, 8 OUT2, exposed pad GND.
- IN1/IN2: 0/0 both outputs high impedance, then sleep after 0.7-1.0 ms (20 µA); 1/0 OUT1 high,
  OUT2 low; 0/1 OUT1 low, OUT2 high; 1/1 both low (brake).
- Each input has a 100 kΩ pull-down: a floating input reads low. Logic high from 1.5 V.
- The chip sets its own dead time (250 ns); the four MOSFETs are inside. 5.5-36 V, 6 A peak,
  4 A continuous; overcurrent at 6-10 A (restart after 3 ms), thermal shutdown at 150 °C,
  undervoltage lockout at 4.7 V. Current limit from VREF and the ISEN resistor (gain 10).

So all 12 PWM pins low, or floating (reset, the ROM boot loader), leaves every bridge off and
then asleep. That is stage A's safe state ([mainboard-firmware.md](mainboard-firmware.md) 6.1),
stock's idle state (every channel at 0 %), and how OpenCreator's firmware drives the pins
(active high, 0 idle).

**AC board, "FFP0331_AC_Board_V1.5.0", 2025-12-24:** two switches in TO-220 with heatsinks
(K2, K3), each driven through a 6-pin part (U29, U30), with 330 Ω and 200 Ω resistors and a
100 nF X2 capacitor ("WQC"). The layout is that of triacs driven by opto-triacs; the markings are
under the heatsinks. Stock's config drives the bed heater on PD2 active high (no `!`).

**Toolhead and heater board links:** each goes through a "FFP0331_Extruder_EXP_Switch_Board_V2.0.2"
with 5 pins: GND, S, RX, TX, 24V: a UART and 24 V (UART5 to the toolhead, UART4 to the heater
board, section 2). What S carries is not known yet. Ruled out so far, from software:
- Not a GD32 output stock holds: at start (register dump state (a)) ports A-C have no plain
  output (analog, alternate function or pulled inputs only) and ports D-K are unclocked.
- Not an X2600 pin stock's drivers claim: only I2C0, the RS-485 enable, touch, LCD reset,
  backlight and speaker enable are (`/sys/kernel/debug/gpio` under stock).
- Nothing in stock's four firmware dictionaries or its config names it.
- OpenCreator and its Kalico fork don't mention it, PB19 or PC11 either (docs, configs and Creator 5
  sources read at oc@708b509d and kalico@d6ac2b4b). Their Raspberry Pi mode tunnels the boards'
  UARTs over USB and needs no extra wiring.
Stock's X2600 has one unexplained output: PB19 (GPIO 51), held low, next to BOOT0 (PB18) and
NRST (PB17); PC11 is `GPIO-POWER0`, an active-low regulator stock leaves off (high).
Driving PB19 high for 5 s under stock (2026-12-09, user watching) changed nothing seen or heard
(screen, LEDs, fans, motors) and logged nothing in the kernel: not a supply or reset line for
anything running. A strap read only at start-up, or no connection, remain possible.
- Not something the GD32's stock firmware drives: with stage A on the main board (2026-12-09) the
  toolhead, heater and level boards kept answering Klipper's identify; they also answer under Kiln
  with stock's application stopped.
Still possible: an X2600 pin set by the boot loader and claimed by no driver, a line set by the
board at the other end (a detect or wake signal), or a fixed level.

**Power supply:** ATAZ AM150-B24, 24 V 6.5 A.

## 13. Every chip we know of

One list, by board. **Seen**: the marking read on our 5 Pro (photos, 2026-12-09). **Stock**: what
stock's software reports on our unit (USB IDs, kernel modules, firmware dictionaries). **OC**:
OpenCreator's hardware page only, not yet checked here. A chip's function is from its datasheet
where one is named.

| Board | Ref | Chip | Function | Source |
|---|---|---|---|---|
| Main board | — | Ingenic X2600 | SoC: Linux, Klipper's host, screen | Seen; stock |
| Main board | — | Rayson RS70B64G4 | eMMC, 64 GB class (reports `A31M8C`, 58.2 GiB) | Seen; stock |
| Main board | U3 | GigaDevice GD32H757VMT6 | Main MCU: motors, bed and chamber heaters, fans. LQFP100, 3840 KB flash | Seen; ROM boot loader (3840 KiB); stock's build calls it `gd32h757zg` |
| Main board | X2 | SCTF 25.000 | 25 MHz crystal for U3 | Seen; register dump (PLL from 25 MHz) |
| Main board | U13, U14, U16, U17, U19, U20 | AT8236 (GC05D1Y) | Single H-bridge per motor winding, 0.1 Ω sense resistor each (section 12) | Seen; datasheet |
| Main board | U15 | "AH2X S-04L" | Not identified; next to U3's core-voltage test point | Seen |
| Main board | U4 | RTL8811CU module | Wi-Fi, 2.4/5 GHz, USB `0bda:c811`, driver `8821cu.ko` | Seen; stock |
| Main board | — | Genesys Logic GL852G | USB 2.0 hub, `05e3:0610`, own 12 MHz crystal | Seen; stock |
| Main board | — | KUNLUN buzzer | Buzzer | Seen |
| Main board | U9, U10, U11 | not read | 8-pin parts with inductors L13-L17 next to the X2600: its supplies (1.8, 1.5, 0.9, 3.3 V test points) | Seen (no markings read) |
| Main board | — | not seen | RS-485 transceiver for the drying box (UART3, enable PC3) | Stock (driver) |
| Main board | — | not seen | Speaker amplifier (enable PE17) and the X2600's codec output | Stock (`spk_gpio`, `soc_icodec`) |
| AC board | K2, K3 | under heatsinks | Mains switches for the AC heaters; layout of triacs | Seen |
| AC board | U29, U30 | not read | Their drivers; 6-pin, layout of opto-triacs | Seen |
| Power | — | ATAZ AM150-B24 | 24 V, 6.5 A supply | Seen |
| Toolhead (`eboard`) | — | N32G455CCL7 | MCU; stock's build targets `stm32f103xe`, 460800 baud | OC; stock dictionary |
| Toolhead | — | TMC2209 | Extruder stepper driver (UART) | OC |
| Toolhead | — | A4988 | Tool lock motor driver | OC |
| Toolhead | — | LIS2DW | Accelerometer (SPI); stock's firmware has `query_lis2dw` | OC; stock dictionary |
| Heater board (`eheaterboard`) | — | N32G455REL7 | MCU: hotend heaters and fans, docks, filament sensors, doors; target `stm32f103xe` | OC; stock dictionary |
| Level board (`levelboard`) | — | N32G430F8S7 | MCU: the tool alignment bowl (section 10); target `stm32f103xe` | OC; stock dictionary |
| Level board | — | not named | LC sensor of the alignment bowl | — |
| Links | — | FFP0331_Extruder_EXP_Switch_Board_V2.0.2 (x2) | Pass-through adapters, pads GND, S, RX, TX, 24V; no chips | Seen |
| Screen | — | not seen | Panel `lcd_kx070` (LVDS); touch controller Goodix GT9xx (`gt9xx_touch.ko`, I2C0) | Stock |
| Camera | — | not seen | USB camera `05a3:9230` | Stock (USB ID) |
| Motors | — | BJ42D29-30V22, BJ42D29-30V23 | NEMA 17 steppers | OC |

Not yet known: the drying box's electronics (stock ships a firmware image `VDS_V1.0.1` for it)
and the small boards' markings.
