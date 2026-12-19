# Motor ripple calibration

The Creator 5's X, Y and Z motors run on Kiln's own motor control. A stepper's motion is never
perfectly even. Within every electrical turn of the motor it runs a little ahead and a little
behind, at 1, 2, 4 and more times the turn rate. This is called ripple. On X and Y it can show as
fine, evenly spaced lines on walls printed at a steady speed. On Z it shakes the bed.

The ripple correction adds a small counter-wave to the motor current for each of these
harmonics. The correction is tied to the motor's angle and speed, so it works at any
acceleration. It is a different fix from the input shaper. The input shaper deals with the
frame ringing after the head speeds up, slows down or turns a corner. The printer needs both.

Everything here describes what we did and saw on our printer. It is provided as is; you run it on
your own hardware at your own risk.

## What Kiln ships

`creator5.cfg` carries `default_ripple_2` to `default_ripple_8` for each motor. Those are the
2x to 8x terms, by motor speed, measured on our printer:

| Motor | Measured with | Result on our printer |
|---|---|---|
| X, Y | The toolhead's accelerometer (2026-12-12) | 2x–8x near the measurement's noise floor |
| Z | An accelerometer on the bed (2026-12-19) | Summed 2x–8x ripple from 37,500 to 3,985 nm, quieter to the ear |

The 2x and higher terms come mostly from the motor itself (4x is mostly its detent), so ours
should be closer for another Creator 5 than no correction at all. The 1x term and the current
sense offset (`sense_offset`) come from each main board's current sensing, so Kiln doesn't ship
them. The firmware learns the offset on every printer.

You don't need to calibrate. Calibrate your own printer only if you want its own terms, or if you
see lines on walls that the defaults don't remove.

## Which accelerometer

| Motor | Accelerometer | Why |
|---|---|---|
| X, Y | The toolhead's (`lis2dw`, built in, the default) | The ripple shakes the head, where this sensor sits. |
| Z | One fixed to the bed or the plate | The ripple moves the bed. The toolhead's sensor barely feels it. |

The input shaper needs no extra sensor either: `SHAPER_CALIBRATE` with the toolhead's
accelerometer is enough. On our printer a bed accelerometer found the same frame resonance as
the toolhead.

### A sensor for the bed

You need two things: an accelerometer chip Klipper reads, and a small board that runs Klipper's
firmware and talks to the printer over USB.

- **The chip.** Klipper's drivers cover the ADXL345 (`[adxl345]`), LIS2DW and LIS3DH
  (`[lis2dw]`, `[lis3dh]`), MPU-6050, MPU-6500, MPU-9250 and MPU-9255 (`[mpu9250]`), ICM-20948
  (`[icm20948]`) and BMI160 (`[bmi160]`). Any of them works with `CHIP=`.
- **The board.** Any microcontroller Klipper builds for that has USB, such as an RP2040, a
  SAMD21 or an STM32. A board with the chip already on it is the simplest: no wiring, one USB
  cable. Many USB accelerometers sold for Klipper input shaping are an RP2040 with an ADXL345 or
  LIS2DW and come with Klipper on them. A loose chip breakout works too, wired over I2C or SPI to
  a board like a Raspberry Pi Pico.
- **Check before you buy** that the board's firmware can be replaced with Klipper's: a USB
  bootloader (UF2, SAM-BA or DFU) or a debug header. A board locked to its maker's firmware won't
  do.

The board we used is the only one we have tried: a SparkFun 9DoF Razor IMU M0 (SAMD21 with an
MPU-9250 on I2C). Its SAM-BA bootloader takes Klipper's SAMD21 build (8 KiB bootloader, flashed
with `bossac`), so it needed no wiring or extra tools. Give the sensor's section name with
`CHIP=`, for example `CHIP="mpu9250 bed"`. Our config, with the board on the printer's USB:

```
[mcu razor]
serial: /dev/serial/by-id/usb-Klipper_samd21g18a_<your board's id>-if00

[samd_sercom razor_i2c]
sercom: sercom3
tx_pin: razor:PA22
clk_pin: razor:PA23

[mpu9250 bed]
i2c_mcu: razor
i2c_bus: sercom3
i2c_address: 104
i2c_speed: 400000
```

Notes from our setup:

- Fix the board firmly to the plate or its handle, clear of anywhere the toolhead can reach, with
  enough cable slack for the bed's travel.
- Put it in a file of its own and include that from `printer.cfg`. Comment the include out when
  the board is unplugged: Klipper won't start with an `[mcu]` it can't find.
- Only configure the I2C address the chip really answers on. A query at an address with nothing
  there hung the board's firmware and shut Klipper down.
- On our printer, a USB board resetting (a firmware restart) once froze the printer's whole USB
  hub, Wi-Fi included, while its reserved DMA memory was nearly used up. With the camera stream
  stopped first (`/etc/init.d/S64ad5x-camera stop`), every reset after that was clean.

## Before you start

- X, Y and Z homed, with no tool on the carriage (`CALIBRATE` refuses one).
- The current sense offset learned: about 2 s of X/Y moves after Klipper starts.
- For Z, the commands lower the bed to Z 100 first (never raise it) and park the head at the home
  corner. Keep the plate clear.

## Measure

`MOTOR_RIPPLE_MEASURE` changes nothing. It reports each harmonic per speed and direction in nm,
with its noise floor:

```
MOTOR_RIPPLE_MEASURE                                        ; X and Y, toolhead sensor
MOTOR_RIPPLE_MEASURE STEPPER=stepper_z CHIP="mpu9250 bed"   ; Z, bed sensor
```

Options: `STEPPER=`, `SPEEDS=` (motor mm/s; Z defaults to 2, 3, 5, 7, 10, 15), `LENGTH=`,
`SETTLE=`, `CHIP=`, `Z=`, `X=`, `Y=`. A harmonic well above its noise floor is one a calibration
can lower. Z's measurement took about 30 s on our printer.

## Calibrate

```
MOTOR_RIPPLE_CALIBRATE                                        ; X, then Y
MOTOR_RIPPLE_CALIBRATE STEPPER=stepper_z CHIP="mpu9250 bed"   ; Z
```

For each speed and harmonic it tries small changes, keeps one only if a check shows that harmonic
clearly lower, and repeats over several passes (`PASSES=`). X and Y together took about 9 minutes
on our printer, Z about 6. The new terms are in use at once. Run `MOTOR_RIPPLE_MEASURE` again to
see the difference.

`SAVE_CONFIG` keeps them in `printer.cfg` as `ripple_1` to `ripple_8` plus `sense_offset`. A
printer's own `ripple_N` replaces the shipped `default_ripple_N`. To go back to the defaults,
delete that motor's `ripple_N` and `sense_offset` lines from the `#*#` block at the end of
`printer.cfg` and restart Klipper.

`MOTOR_RIPPLE STEPPER=<stepper>` shows the terms in use. With `HARMONIC=` and `COS=`/`SIN=` (or
`SCHEDULE=`) it sets one by hand, for experiments.

## More detail

[stepglue.md](stepglue.md) section 12 covers how the measurement and the calibration work and
our printer's results run by run. The code is `klipper/creator5/extras/creator5_ripple_calibrate.py`
and `creator5_motor.py`.
