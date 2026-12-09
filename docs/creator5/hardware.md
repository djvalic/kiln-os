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
| Main board | **GD32H7** (Cortex-M7, 600 MHz): GD32H737VGT6 per OpenCreator; the stock firmware calls itself `gd32h757zg` | UART2, 230400 baud | `mcu` | X, Y and Z motors, bed and chamber heaters, chamber fans |
| Toolhead | N32G455 (per OpenCreator), 144 MHz | UART5, 460800 baud | `eboard` | Extruder motor, tool grip motor, part fan, probe, accelerometer, Y endstop |
| Heater board | N32G455 (per OpenCreator), 144 MHz | UART4, 230400 baud | `eheaterboard` | The four hotends' heaters, thermistors and fans, tool docks, filament sensors, doors |
| Level board | N32G430 (per OpenCreator), 128 MHz | UART7, 230400 baud | `levelboard` | Bed probe (eddy current), the switch used for X/Y/Z stop checks |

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
| UART3 | PB22, PB23 (f1) | ttyS3 | RS-485, driver enable on **PC3** (the enable is the AD5X's; not confirmed here). The filament drying box, with its own protocol (stock's firmwareExe, not Klipper), per [../borrowed.md](../borrowed.md) "Facts" |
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
| PC11 | A GPIO regulator (`reg_gpio0`), held low | kernel GPIO table |
| PC14 | Backlight enable, active high | kernel GPIO table (`backlight_gpio0`) |
| PE17 | Speaker amplifier enable | kernel GPIO table (`spk_gpio`) |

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
  enable on PE17, as on the AD5X.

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
| PG0 | Named as the probe pin; the chip has no port G, so this is a pin the firmware provides (the eddy probe) |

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
one too) and PD0, a switch stock uses to check the X, Y and Z positions (`e_stop`).

## 11. Still open

- Connector names, positions and pin orders on every board; voltage levels of each X2600 bank.
- The drying box's protocol on the RS-485 bus (UART3), and whether PC3 is its driver enable.
- The display's interface and whether units ship with the ST7701S panel.
- Where USB0 (OTG) reaches a connector, and whether there is a recovery path over it like the
  AD5X's J28.
- The SWD (or other debug) headers of the GD32 and the three small boards; the chip markings.
- The GD32's motor power stage: which timer and pins drive each motor's bridge, and where the
  currents are sensed. OpenCreator's `src/stm32/c5_mainboardgd.c` has it; to be read and
  checked against this unit.
- The X2600's RISC-V core: stock's Klipper `start.sh` loads `/usr/prog/libmcu-bare.bin` (225 KB,
  a Klipper MCU firmware on Ingenic's HAL: GPIO, ADC, PWM, SPI, I2C) with `cmd_mcu write_firmware`
  and boots it before Klipper starts. Nothing connects to it: the Klipper config has only the four
  boards, and `soc_mcu.ko`'s virtual UART never appears in `/dev`. It looks like an unused leftover
  (stock's `klippy.py` has its reload commented out). Kiln leaves the core off, its 4 MiB reserved.
- What the SoC's ADC inputs (AUX0-15, PE5-PE20) are wired to; stock loads its ADC driver with
  only `adc_vref=1800`.
