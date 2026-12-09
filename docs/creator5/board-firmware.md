# Creator 5 small boards: Kiln's Klipper firmware

Mainline Klipper firmware for the Creator 5's heater board, toolhead board (`eboard`) and
level board, in place of Flashforge's Klipper builds. **Flashed on the maintainer's Creator 5
Pro** (heater board 2026-12-10, toolhead and level board 2026-12-12; section 5.2), with the
maintainer at the printer. The firmware is provided as is, at your own risk; it describes what the boards
do, it doesn't promise anything about a printer.

Why the heater and toolhead boards first: they run the four hotends (heater board) and the
extruder, part fan and accelerometer (toolhead), all with chips mainline Klipper already
supports (N32G455, as the AD5X's boards). The level board's N32G430 needed chip support of our
own (section 6). With our own build, what the boards do on a shutdown, a lost host or a
hang is mainline Klipper's, under our control, long before the main board project
([mainboard-firmware.md](mainboard-firmware.md)) is done.

Clean-room note: the stock images (`heaterBoard.hex`, `eBoard.hex`, `levelBoard.hex` from
the unit's control package) were read for their structure only: start address, the vector
table's first two words, size, the start record. Their data dictionaries were read as
Klipper reads them. The level board's chip support is written from Nations' N32G430 manual
and data sheet. Other facts are from other projects, each in [../borrowed.md](../borrowed.md)
"Facts". No code from stock, OpenCreator, Kalico or the recoveries is in our build.

## 1. The boards and their configs

| | Heater board (`eheaterboard`) | Toolhead (`eboard`) | Level board (`levelboard`) |
|---|---|---|---|
| Chip | N32G455 | N32G455 | N32G430 |
| X2600 port | ttyS4 | ttyS5 | ttyS7 |
| Config | `klipper/mcu-configs/creator5-heaterboard.mainline.config` | `klipper/mcu-configs/creator5-eboard.mainline.config` | `klipper/mcu-configs/creator5-levelboard.mainline.config` |
| Target | `MACH_N32G455` (mainline's STM32F1 code, as the AD5X) | same | `MACH_N32G430` (our patch 0008, section 6) |
| Clock | 144 MHz from a 12 MHz crystal | same | 128 MHz from the internal 8 MHz RC oscillator |
| Serial | USART1 (PA9 TX, PA10 RX), 230400 | USART1, **460800** | USART1 (PA9, PA10), 230400 |
| Application | 0x08010000 (`STM32_FLASH_START_10000`) | same | 0x08004000 (`STM32_FLASH_START_4000`) |
| RAM | 128 KiB (stack top 0x20020000, our patch 0003) | same | 16 KiB (stack top 0x20004000) |

Where each value comes from:

| Value | Evidence |
|---|---|
| 144 MHz, 230400 / 460800 | Stock dictionaries: `CLOCK_FREQ` 144000000 on both, `SERIAL_BAUD` 230400 (heater) and 460800 (toolhead); both boards answered `identify` with these in the bring-up ([bring-up.md](bring-up.md)) |
| 0x08010000 | Stock `heaterBoard.hex` and `eBoard.hex` both start at 0x08010000 (extended address record 0x0801, first data at offset 0) |
| Stack top 0x20020000 | Word 0 of both stock images. Our N32G455 patch (0003) gives the same; the AD5X's eboard boot loader refused 0x20010000 ([../ad5x/mcu-flashing.md](../ad5x/mcu-flashing.md)) |
| USART1 on PA9/PA10 | Stock's `RESERVE_PINS_serial` reads `PH10,PH9`, a Flashforge naming bug for PA10/PA9 (MF, binary-derived). Our own cross-check: no pin of the stock config on either board is PA9 or PA10, while USART2 (PA2/PA3) and USART3 (PB10/PB11) carry other functions. OpenCreator Kalico builds both boards for USART1 |
| 12 MHz crystal | OpenCreator Kalico's Creator 5 build profiles (`CLOCK_REF_FREQ` 12000000 for both boards); the AD5X's N32G455 boards use 12 MHz too. Not visible in a dictionary. A wrong crystal gives a wrong clock and no serial link: the board then stays silent, recoverable as in section 5.4 |
| Flash 256 KiB (toolhead) / 512 KiB (heater) | OpenCreator Kalico's profiles. Our configs keep the AD5X's `FLASH_SIZE` 0x20000 (128 KiB from the application start), inside both |

The heater board's config is the AD5X eboard's (`ad5x-eboard.mainline.config`) as
`olddefconfig` completes it: the only difference in the file is `RAM_SIZE`, which the AD5X file
still writes as 0x10000 and the build sets to 0x20000 from patch 0003 in both. The toolhead's
config differs from the heater board's only in the baud rate. So the heater board image is the AD5X
eboard firmware that has run on AD5X printers since 2026-10, apart from the version string
(the patch chain differs, section 2): the two builds' data dictionaries are identical but for
`version`.

## 2. Patches and the build

`tools/build_mcu.sh --printer creator5` builds all three boards, and the main board's
GD32H7 firmware too (`mainboard.bin`, [mainboard-firmware.md](mainboard-firmware.md) "Stage A
status"):

```
tools/build_mcu.sh --printer creator5        # mainline only
# -> firmware/builds/creator5/<version>/{heaterboard,eboard,levelboard}.hex, mainboard.bin,
#    mainboard.elf, *.dict, SHA256SUMS
tools/build_mcu.sh --printer creator5 --stage-b
# -> the same, plus mainboard-stageb.bin, .elf, .dict: the main board with motor control
#    (not bench-tested; mainboard-firmware.md "Stage B status")
```

Compilers: the Arm GNU Toolchain 10.3-2021.10, or Debian's `gcc-arm-none-eabi` 14.2 with
`libnewlib-arm-none-eabi` and, for `--stage-b`, `libstdc++-arm-none-eabi-newlib`
([CONTRIBUTING.md](../../CONTRIBUTING.md), "What a build needs"). The boards' hex files hold
exactly their `klipper.bin` bytes: `objcopy --gap-fill 0x00` fills the 1 to 3 bytes Klipper's
linker script can leave between `.text` and the flash copy of `.data` (GCC 14.2 left one in the
heater board's image, which the start-address check refused).

It applies `klipper/mcu-patches/shared/` and `creator5/` in number order, like
the AD5X build with `ad5x/` (`buildroot/patches/README.md`). Without `--printer` the script
does what it did. Before writing anything, it refuses a Creator 5 image unless it starts at
the board's application address (0x08010000; 0x08004000 on the level board), ends inside the
flash, has no gaps (the boot stage places 1 KiB blocks one after another; the hex carries no
addresses it uses), starts with stock's stack pointer (0x20020000; 0x20004000 on the level
board), has its reset vector inside the image, and has the reset vector as its start record
(as stock's hex files).

Patches the heater and toolhead boards get, all in `shared/` (the level board's, in
`creator5/`, are in section 6):

| Patch | On these boards |
|---|---|
| 0001 boot loader bypass (xblax) | `reset` writes 0x1234 to BKP_DR1 before resetting, for `MACH_N32G455 && STM32_FLASH_START_10000`: both boards match. Stock does the same on these two boards (seen in the bring-up), so `FIRMWARE_RESTART` brings them straight back |
| 0002 boot loader request (xblax) | Klipper's serial boot loader request resets without the flag, so the board waits in its boot stage, ready to be flashed: the way to reflash a board that runs our firmware without a power cycle (as `ad5x-mcu` does on the AD5X) |
| 0003 128 KiB RAM | Stack top 0x20020000, as stock |
| 0004, 0006 half-duplex RS-485 | Compiled out (`SERIAL_RS485_TDD` off) |
| 0007 F37 only on the IFS | See below |

**0007 moved from `ad5x/` to `shared/`.** Patch 0004 (shared) made every board with a boot
loader request reset when a block that fails its check starts with `F37` (the AD5X IFS
updater's request); 0007 limits that to `FLASHFORGE_IFS` builds. Filed under `ad5x/` with the
IFS patches, it left the Creator 5 build (shared only) with the `F37` reset on both boards:
a corrupted block on the heater board's link could have reset it into its boot stage. It
builds without `ad5x/` (`#if CONFIG_FLASHFORGE_IFS` is 0 where the option doesn't exist), so
it is shared. No content changed, so the AD5X's commit chain is the same.

**The AD5X build is byte-identical.** Built with the same toolchain before and after this
change (GNU Arm Embedded 10.3-2021.10; same checkout, `9cb99754c`):

| | Before | After |
|---|---|---|
| Version | v0.13.0-807-gf3371004a | v0.13.0-807-gf3371004a (also `klipper/mcu-dicts/FLASHED`) |
| `mainboard.bin` | 7ec59246… | identical (`cmp`) |
| `eboard.hex` | 86d50bde… | identical |
| `ifs.hex` | aec62403… | identical |
| `*.dict` | | identical, and equal to the committed `klipper/mcu-dicts/v0.13.0-807-gf3371004a/` apart from `build_versions` |

`tools/check_patch_order.py` passes, and `--apply mcu-patches <klipper 9cb99754c>` gives the
same tree in folder and number order for `--printer ad5x` (7 patches) and `--printer creator5`
(6). The committed AD5X binaries were built with GCC 16.2, so a GCC 10.3 build matches their
version and dictionaries, not their bytes.

**Creator 5 build** (GCC 10.3, the compiler stock's dictionaries name): `v0.13.0-808-g8cbd6ce92`
when `creator5/` held 0008 and 0009; with the main board's 0010 and 0011 it is
`v0.13.0-810-gb9ab7bb9e`, and the small boards' images are byte-identical apart from the version
string ([mainboard-firmware.md](mainboard-firmware.md)). At 808: sha256 `ad65c238…` (`heaterboard.hex`),
`37284549…` (`eboard.hex`), `15d5c773…` (`levelboard.hex`), the same on a second build.
The level board patches don't change the heater and toolhead images: built from 0001-0007
(`v0.13.0-806-g1c19921e3`) and from 0001-0009 they disassemble the same, and their data
dictionaries differ in `version` only.

**Since the main board's patches** (`creator5/` 0010 and 0011) the Creator 5 build is
`v0.13.0-810-gb9ab7bb9e`: sha256 `fdf176b8…` (`heaterboard.hex`), `3f1c0893…` (`eboard.hex`),
`6933d3db…` (`levelboard.hex`), the same on a second build. Built with the version string set
to the 808 build's, all three images are byte-identical to that build's: the two patches change
no code of these boards. With the real version only the compressed data dictionary differs (the
heater and toolhead images are 4 bytes longer, so the code after it moves); the dictionaries
differ in `version` only. The table below is the 808 build's.

**Since the main board's motor control patch** (`creator5/` 0012) the Creator 5 build is
`v0.13.0-811-gd32fb8aba`: sha256 `a9124fbd…` (`heaterboard.hex`), `ba564779…` (`eboard.hex`),
`ea4fccfb…` (`levelboard.hex`), the same on a second build. Patch 0012 changes only GD32H7 code,
and only with `GD32H7_CREATOR5_MOTORS` (`--stage-b`): built from the 0011 and the 0012 tree with
the same version string, all three images and the stage A main board are byte-identical, the
dictionaries too; with the real version the dictionaries differ in `version` only.

| Image | Range | Size | Gaps | SP | Reset vector | 1 KiB frames |
|---|---|---|---|---|---|---|
| ours `heaterboard.hex` | 0x08010000-0x0801A574 | 42356 | 0 | 0x20020000 | 0x08016EA9 | 42 |
| ours `eboard.hex` | 0x08010000-0x0801A574 | 42356 | 0 | 0x20020000 | 0x08016EA9 | 42 |
| ours `levelboard.hex` | 0x08004000-0x080074F8 | 13560 | 0 | 0x20004000 | 0x080045D1 | 14 |
| stock `heaterBoard.hex` | 0x08010000-0x080187BC | 34748 | 8 | 0x20020000 | 0x0801622D | 34 |
| stock `eBoard.hex` | 0x08010000-0x0801AA3C | 43580 | 8 | 0x20020000 | 0x08017F1D | 43 |
| stock `levelBoard.hex` | 0x08004000-0x0800A850 | 26704 | 12 | 0x20004000 | 0x080088D1 | 27 |

The heater and toolhead images differ in 7 bytes (the baud rate). Hex start records are the
reset vector, as stock's. Our heater image is 7.4 KiB larger than stock's, well within the
flash; our level board image is half the size of stock's.

## 3. What the Klipper side gets and loses

Compared with the stock dictionaries:

| | Heater board | Toolhead |
|---|---|---|
| Stock only (Flashforge's) | `get_basic_param`, `remove_peel`, `set_trigger_threshold`, `endstop_recover_state` (the eddy detector); `pa_action`, `get_emcu_pa_value` (`pa_adjust`); `get_mcu_version`; the `Eheaterboard close=…` late-timer report | the same, with `Eboard close=…` |
| Older forms stock has, mainline has newer ones | `i2c_read`/`i2c_write`/`i2c_modify_bits` (now `i2c_transfer`), software bus commands, `config_lis2dw` without bus type (heater only), `query_analog_in` and `analog_in_state` without batched reports | same |
| Ours only | mainline's sensors (LDC1612, load cell ADCs, other accelerometers), `trigger_analog`, SOS filter, displays | same |
| Constants | hard PWM 32768 steps (stock 255), `RECEIVE_WINDOW` 192 (stock 384) | same |

The draft config (`klipper/creator5/`) uses none of the stock-only commands: Klipper's batch
mode (mainline at `klipper.mk`'s `29d4ec2d6`, `creator5_mclib` added) configures all three MCUs
with the stock main board dictionary and our two dictionaries, as it does with stock's.

**One trap: the probe pin.** Stock's `[probe] pin: ^!eboard:PG0` is a pin stock's toolhead
firmware fakes for its eddy probe. Our firmware's pin list (mainline's) includes port G, so
Klipper would configure it without error, as a real GPIO on a chip believed to have no port G;
what that does is not known. The config keeps it out: `[probe]` is in `probe-stock.cfg`, which
is included only when the toolhead answered identify with the stock firmware's probe commands
at this start, and `[creator5_stock_probe]` stops Klipper before anything is sent if it meets
our firmware anyway ([klipper.md](klipper.md), "The probe and the toolhead firmware"). On our
firmware the pin is read through Kiln's frequency counter instead and `probe-kiln.cfg`'s
`[creator5_pin_probe]` homes Z and probes on it (section 5.2 below).

Lost with stock: Flashforge's pressure-advance helper, which the draft doesn't use.


## 4. What changes for the user

- The boards' firmware version is Kiln's (`identify` reports `v0.13.0-811-g…`).
- After power-on the boards wait in Flashforge's boot stage, as with stock: something must
  send `A` (stock's app does; Kiln needs its Creator 5 waker, [klipper.md](klipper.md)).
  `FIRMWARE_RESTART` brings them back without it (patch 0001).
- A shutdown, a lost host (heater outputs have Klipper's `max_duration`) or a hang (the
  chip's watchdog, about 0.5 s) behave as mainline Klipper: outputs off, the board reset.
  After a watchdog reset the board waits in its boot stage (no skip flag) until woken.
- **Stock can't use the boards any more.** Flashforge's app and Klipper expect stock's
  commands and stop with a protocol error. Going back to stock means flashing the stock images
  back (section 5.4).

## 5. Flashing plan (with the maintainer present)

### 5.1 The protocol and the tool

The boot stage takes the same IAP protocol as the AD5X's eboard: `C` until 0x06, 1030-byte
frames (0x01, block number, length, 1024 bytes, CRC-16/XMODEM), 0x06 per frame, 0x04 at the
end, then `A` to start the application. Evidence that it is the same: the `IAPCommand` in the
Creator 5's control package has sha256 `c258bf96…f68` (the hash OpenCreator Kalico's
`scripts/build_c5_update.py` requires of it), the same as our copy of the AD5X's stock
`IAPCommand`, the tool `tools/flash_iap.py` was written to match (115200 8E1).

The frame and CRC code stays as it is. Parity: the `C`/frame exchange at 8E1 as
`IAPCommand`; the `Ready`/`A` handshake was measured at 8N1 by KF (SC models the toolhead's at
8E1). The sync test (`C` and the 0x06 only, no image) on each board settles it before any write;
power-cycle after it before writing, as after an interrupted write.

**The flasher: `ad5x-flash-iap --printer creator5`** (`tools/flash_iap.py`, the AD5X's eboard
and IFS flasher; in the image as `/usr/bin/ad5x-flash-iap`). One tool for both printers: the
frame, CRC, `C`, frame-answer and EOT code is shared, and the Creator 5 has its own arguments
and checks on top. On a Creator 5 image (os-release `VERSION_CODENAME` `Creator5` or
`Creator5Pro`) it takes the Creator 5's arguments without `--printer`, so the AD5X's defaults
(`/dev/ttyS4` means the IFS, F37 first) can't apply there.

| | AD5X (as before) | Creator 5 |
|---|---|---|
| Ports | ttyS5 eboard, ttyS4 IFS (with F37) | `--board`: `heater` ttyS4, `toolhead` ttyS5, `level` ttyS7 (or Klipper's names `eheaterboard`, `eboard`, `levelboard`); `--port` for another |
| F37 | `--f37`, by default on ttyS4 or as `ad5x-flash-ifs` | **never**: `--f37` is refused, whatever the port or the program's name |
| Modes | flash, `--dry-run` (`C` to 0x06) | `--detect` (or `--dry-run`): reads only. `--sync-test`: `C` to 0x06, no image. `--write HEX`: the image. One of them is required; `--check-image HEX` checks an image without a port |
| Before writing | `ad5x-mcu` checks with `boot_eboard --listen` | the flasher itself listens for `Ready` at 115200 8N1, up to `--listen` seconds (24); no banner, nothing written |
| `C`, frames, EOT | 8E1 | 8E1 (`--parity none` for 8N1) |
| Ack after `A` | 0x06 | the board's own: 0x06 heater and toolhead, **0x01 level board**; the started application's first bytes may follow in the same read (logged). Another answer, or none: exit 3, written but not confirmed |
| Image check | none | `.hex` only; it must start at the board's application address (0x08010000, level board 0x08004000) with stock's stack pointer (0x20020000, 0x20004000), its reset vector inside it, and end within the flash: stock's images and ours pass |
| HUPCL | clear (its own `cflag`) | clear |
| Locks | none | the port with `flock` (as `kiln-boards-wake` and Klipper's pyserial): a port either holds is busy. `--sync-test` and `--write` also hold the main board's lock (`/run/kiln/mainboard/lock`, `kiln-mainboard-reset`'s): no main board reset and no other flash meanwhile. `--detect` doesn't need it |

Exit status (Creator 5): 0 done (`--detect`: the boot stage waits), 1 failed, 2 no banner
(nothing written), 3 written but the start not confirmed, 4 the port or the lock is held,
8 usage or a refused request (F37, an image for another board). `--detect` prints one line,
`NAME PORT boot-stage|quiet|noise|busy|error (...)`: `quiet` means no banner and nothing heard
(the application runs, or no power: Klipper's application sends nothing unasked, so reading
can't tell these apart).

The AD5X's behavior is unchanged: `tools/test_flash_iap.py` runs the old tool (frozen as
`tools/test_flash_iap/flash_iap.py.b73cff3`) and the new one side by side on the same fake
boards (ptys) and compares exit status, output, every byte the board receives and each serial
setting (8N1 or 8E1), under os-release `AD5X`, no codename, no file and another printer's.

**The steps: `kiln-boards-flash`** (`buildroot/board/creator5/boards-flash/`, Creator 5 image
only, by hand; it never runs at start):

```
kiln-boards-flash detect [BOARD...]           # listen on all named boards at once; writes nothing
kiln-boards-flash sync-test BOARD             # C until 0x06, no image; power-cycle afterwards
kiln-boards-flash kiln [--bundle DIR] [BOARD...]   # Kiln's firmware (default: the image's)
kiln-boards-flash stock DIR [BOARD...]        # stock's heaterBoard.hex, eBoard.hex, levelBoard.hex
```

- Boards are written in the order heater, toolhead, level, whatever order they are named in
  (default: all three); the first failure stops the rest.
- Before the first write every image is checked: Kiln's against the bundle's `SHA256SUMS`,
  stock's against `DIR/md5sum.list` where it lists them (as in the unit's
  `/usr/prog/PROGRAM/control/<ver>/`; stock's files are not in the repository, so the way
  back needs that folder), and each with `--check-image`.
- After each write `kiln-boards-wake --board NAME` checks that the application answers
  Klipper's identify (after an unconfirmed start it listens the full 24 s and sends `A` after a
  banner); Kiln's firmware must report the bundle's version.
- The bundle: `/usr/share/kiln/mcu/creator5` (`heaterboard.hex`, `eboard.hex`, `levelboard.hex`,
  `SHA256SUMS`, `VERSION`). `board/creator5/post-build.sh` installs it once
  `klipper/mcu-dicts/FLASHED_CREATOR5` names a build in `klipper/mcu-firmware/creator5/`;
  there is none yet, so until then use `--bundle` with `tools/build_mcu.sh --printer
  creator5`'s output folder (its version is read from `heaterboard.dict`).
- One `kiln-boards-flash` at a time (`/run/kiln/boards-flash.lock`). Log:
  `/run/kiln/boards-flash.log`. Exit status: 0 done, 1 failed, 2 usage or not a Creator 5,
  3 another one runs.

Tests: `tools/test_flash_iap.py` (fake boards on ptys; nothing touches a real port).

### 5.2 Order: heater board first

1. **Heater board** (ttyS4).
   - Its image is the AD5X eboard's firmware with only the version string changed: same chip
     target, clock, crystal, USART, baud (230400), offset and stack; that build has run on AD5X
     printers since 2026-10.
   - The most to gain: the four hotends and the 24 V hotend switch (PA3) come under mainline's
     shutdown, `max_duration` and watchdog.
   - Nothing the draft config uses is lost.
2. **Toolhead** (ttyS5), after the heater board has run Klipper's test steps 1 and 4
   ([klipper.md](klipper.md)).
   - New for our build: 460800 baud, the TMC2209's UART and the accelerometer on our firmware.
   - Loses stock's PG0 probe pin and needs the config change in section 3 first; the probe
     comes back through the frequency counter (below).
   - The probe pin's sensor on our firmware (MCU patch 0018): stock's registers, read on the
     board (2026-12-12), show TIM1 in external clock mode 2 counting PA12 (TIM1_ETR, no
     remap, a floating input), an update every 500 counts, and DMA1 channel 5 copying TIM8's
     count (free running) on each update: the reading is TIM8 ticks per 500 oscillator
     cycles (about 45 525 at rest at 144 MHz, so about 1.58 MHz; a push lowers it, the
     frequency rises). Our build counts the same pin with the level board's counter
     (section 6.2): TIM1 counts, TIM2 captures each block end on ITR0. That ITR0 is TIM1's
     TRGO was tested on the board under stock (TIM2 captured on TRC while TIM1's MMS was
     "update", and stopped when it was set back; every register restored). The eboard's
     config turns `CONFIG_STM32_FREQCOUNT` on; `creator5_eddy` reads it with
     `freqcount_mcu: eboard`.
   - **Flashed (2026-12-12, Creator 5 Pro).** `v0.13.0-818-g06247c076` `eboard.hex`
     (29,556 bytes, 29 blocks), from Kiln over the running firmware: a `debug_write` of
     SYSRESETREQ (0x05FA0004 to 0xE000ED0C) resets the board into its boot stage (the banner
     after 0.3-1.1 s; `BKP_DR1` is not 0x1234), no power cycle. Then `flash_iap.py --write`
     and `kiln-boards-wake --board eboard`, as on the heater board (the flasher's own `A`
     lands in the banner again). The probe pin's sensor at rest: 1,581,822 Hz, within
     ±40 Hz over 2 s (804 samples).
   - **Z homing and probing on it (2026-12-12).** A push raises the frequency (up to +28 kHz;
     a light touch +11 kHz). `creator5_pin_probe` arms mainline's `trigger_analog` at the rest
     value plus 2000 Hz before each probing move ([klipper.md](klipper.md), "The probe and the
     toolhead firmware"). On the unit: no trigger with the pin untouched (armed 3 s, twice);
     `G28` homed Z on the pin; `PROBE_ACCURACY SAMPLES=5` at 2 mm/s, range 0.0083 mm.
   - **The image has to stay small** (section 5.4, "Too large"): the toolhead's config leaves out the
     drivers the board can't use (displays, neopixel, thermocouples, load cell ADCs, LDC1612,
     angle sensors, accelerometers other than its LIS2DW). MCU patch 0019 offers that menu on
     the N32G455 without `-Os`; the heater board's config keeps every feature, and its build
     is unchanged.
3. **Level board**, last: the chip support is our own (section 6). Its boot stage acks `A`
   with 0x01.
   - **Flashed (2026-12-12, Creator 5 Pro).** `v0.13.0-819-g80b9f5793` `levelboard.hex`
     (13,416 bytes, 14 blocks). Into the boot stage: the running stock firmware's `reset`
     command the first time, a power cycle with the stick's `boot-kiln-once` flag after that.
     The boot stage answered EOT with `V` or 0x00 instead of an ack (exit 1); the image ran
     anyway. Klipper connected to it at 230400, with the other three boards.
   - **The first image (818) sent but never received**: identify got no answer while the
     board's `stats` messages arrived intact. A bench build that reported its own registers
     showed PA10 (receive) back at its reset state (alternate function 0, no pull-up) and one
     byte received: our `gpio_clock_enable` pulsed the GPIO port's reset each time a pin was
     set up, so setting up PA9 (transmit) undid PA10. MCU patch 0020 only turns the clock on,
     as mainline does for other chips. Not explained: PA9's mode bits also read back at their
     reset value, while its AF5 held and transmit worked. The boot stage leaves USART1's
     receive DMA off (CTRL3 0, no DMA channel enabled; read at the application's first
     instruction).

Both boards carry the same boot stage, so recovery doesn't decide the order.

### 5.3 Steps (each board, one at a time)

1. Kiln's bring-up system (from RAM, nothing on the eMMC) with Klipper off, so nothing holds
   the ports or sends `A`. No eMMC backup needed: nothing on it is written.
2. Copy the unit's stock image for that board (`heaterBoard.hex` / `eBoard.hex` from
   `/usr/prog/PROGRAM/control/<ver>/` on the printer, md5 checked against its `md5sum.list`)
   next to ours: the way back. `tools/extract-stock-files.sh creator5 ssh:root@HOST` (or the
   unit's backup) copies the whole control folder into `stock/creator5/` and checks it against
   `buildroot/board/creator5/stock-files.txt` (control 1.2.9's hashes,
   [../stock-files.md](../stock-files.md)).
3. Power the printer off and on (the unit's remote plug) so the board sits in its boot stage.
   A plain power cycle is not enough while the bring-up is chainloaded from stock: stock's app
   (`firmwareExe`) wakes the boards long before Kiln runs, and their `reset` skips the boot
   stage. On the bring-up, stock's own USB hook does it: `app_startup.sh` mounts the stick at
   `/mnt` and runs its `runFirmwareExe.sh` before it loads Wi-Fi or starts its app, and stops
   there when that exits 0. Ours, `kernel-ingenic66/creator5/runFirmwareExe.sh` (stick root), acts
   only when `kiln-c5/boot-kiln-once` exists on the stick: it deletes that flag and chainloads the
   bring-up system at once (the jump from `/tmp`, in the foreground, logged to the kernel log),
   so the boards are still waiting when Kiln comes up (about 20 s after power-on). Without the
   flag it exits 1 and stock boots as always. Nothing on the eMMC is written. So: `touch
   /media/kiln-c5/boot-kiln-once`, then power-cycle.
4. Listen for `Ready` on the board's port (at least 24 s): `kiln-boards-flash detect heater`
   (all three boards: `kiln-boards-flash detect`). No banner: stop.
5. Sync test (`C` → 0x06): `kiln-boards-flash sync-test heater`; power-cycle, listen again.
6. Write our `heaterboard.hex` (or `eboard.hex`): `kiln-boards-flash kiln --bundle DIR heater`.
   It checks every frame's 0x06 and the 0x06 after EOT, sends `A` and takes the board's ack.
7. `identify` at 230400 (460800): version `v0.13.0-811-gd32fb8aba`, 144 MHz (level board:
   128 MHz, `MCU` `n32g430`). `kiln-boards-flash` does this with `kiln-boards-wake` after each
   write and compares the version with the bundle's.

On a system without the Creator 5 image's files (the bring-up's root), `tools/flash_iap.py`
runs alone (Python 3 only): `flash_iap.py --printer creator5 --board heater --detect`, then
`--sync-test`, then `--write heaterboard.hex`, with `--lock` pointing at a writable path if
`/run/kiln` doesn't exist. `kiln-boards-flash` needs the image (`lib/printer.sh`,
`kiln-boards-wake`).

8. Klipper by hand with the small boards only (no heater on the main board), the test order in
   [klipper.md](klipper.md): sensors first, then an out-of-range reading to see a shutdown
   reported, then `FIRMWARE_RESTART` (board back without a power cycle), then one hotend.

**Heater board flashed (2026-12-10, Creator 5 Pro, control 1.2.9).** Kiln's
`v0.13.0-815-g19f331d91` `heaterboard.hex` (sha256 `70384e74…`), with `flash_iap.py --printer
creator5` from the bring-up system, the boards held in their boot stage by the USB hook (step 3):
- The hook's first version started the jump in the background (as `chainload-c5.sh go` does) and
  returned; the kernel was staged but the jump never ran and stock booted on. Running `go-now`
  from `/tmp` in the foreground fixed it.
- `--detect`: banner after 0.7-1.1 s. `--sync-test`: `C` answered 0x06 at 8E1. Power cycle
  (with the hook), `--detect`, `--write`: 42 frames and EOT acked. The answer to the flasher's
  `A` was `ReXV…`, not 0x06: the boot stage seems to send its banner again after EOT and the `A`
  landed in it. `kiln-boards-wake --board heater` then heard `Ready`, sent `A`, got 0x06 and
  identify answered `v0.13.0-815-g19f331d91`.
- Klipper (host `v0.13.0-827`, the heater board alone): the four hotend thermistors read
  27-29 C; tool0 with `max_temp: 5` shut the board down at once (`MCU 'eheaterboard' shutdown:
  ADC out of range`, which stock's firmware never did for a hotend, [klipper.md](klipper.md)
  "Heater, toolhead board firmware"); with the limit fixed, `FIRMWARE_RESTART` brought it back
  without a power cycle.
- One hotend (T0, picked up onto the carriage first, stock's PID): 27 to 48.6 C in 6 s, 51.7 C
  peak, then 50.3-51.0 C for a minute, as on stock's firmware; put back in its dock afterwards.
- The unit's stock images (`heaterBoard.hex`, `eBoard.hex`, `levelBoard.hex`, `md5sum.list`,
  md5s as listed) are in the bring-up's `/data/c5test/stock/`, the way back.

### 5.4 Recovery

- **Bad application** (wrong crystal, a crash, no answer): after power-on the boot stage
  doesn't start the application until it gets `A`, so a bad image never runs unless woken.
  Power-cycle, don't send `A`, flash stock's image (or a fixed one).
- **Too large** (toolhead, 2026-12-12): a 44-block image (44,716 bytes: every optional
  feature and the frequency counter) was written and acked, then never answered. After
  `A` (acked 0x06) the board sent 0x06 at 115200 about every 150 ms on its own, with no
  banner; Klipper's identify got no answer at any baud. The same code without the counter
  (42 blocks) ran, and so did the counter with the unused drivers left out (23 and
  29 blocks). Stock's `eBoard.hex` is 43 blocks. The flash past a 42-block image read
  back erased (0x0801A400-0x0801B800), so the boot stage keeps no record there. Why
  44 blocks fail is not known; `tools/build_mcu.sh` refuses a heater or toolhead image
  over 43 blocks. Recovery: power-cycle with the boot flag, write a smaller image.
- **Don't poll `C` by hand after a write**: after EOT and an `A` that landed in the banner,
  one `C` answered 0x06 and then the boot stage ignored `A` and `C` until a power cycle.
  Let `kiln-boards-wake` send `A` after the banner.
- **Interrupted write**: the boot stage stays; on the AD5X it then ignores `C` until a power
  cycle and takes a new write afterwards. Expect the same here.
- **Back to stock**: flash the stock hex the same way (`kiln-boards-flash stock DIR [BOARD]`,
  DIR holding the unit's `heaterBoard.hex`, `eBoard.hex`, `levelBoard.hex` and its
  `md5sum.list`: `stock/creator5/usershare/PROGRAM/control/<ver>` after
  `tools/extract-stock-files.sh`); or stock's own path: the unit's control
  package carries `IAPCommand`, the four images, `run.sh` and an `Update` flag (OpenCreator
  Kalico's package checks list them), the scheme that reflashes the AD5X's boards at boot
  ([../ad5x/mcu-flashing.md](../ad5x/mcu-flashing.md) section 4 A). Control 1.2.9's `run.sh`
  writes the toolhead, heater and level boards with `IAPCommand` (`/dev/ttyS5`, `ttyS4`,
  `ttyS7`) and the main board's `mainBoardGD.hex` with `ISPCommand`, and touches `Update`
  again when a write fails; not yet run on the unit.
  **Stock's images checked (2026-12-09, offline):** `flash_iap.py --printer creator5
  --check-image` accepts all three (`eBoard.hex` 0x08010000-0x0801AA3C, 43,580 bytes, 43 frames;
  `heaterBoard.hex` 0x08010000-0x080187BC, 34,748 bytes, 34 frames; `levelBoard.hex`
  0x08004000-0x0800A850, 26,704 bytes, 27 frames), as it does Kiln's builds. Each `.hex` holds the
  same firmware as the package's `.bin` of the same name: they differ only in the 8 or 12 padding
  bytes after the vector table, which the `.hex` leaves out (erased, 0xFF) and the `.bin` fills with
  zeros.
- **The boot stage itself**: whether an application write can damage it is not proven (no dump
  of it; the boot stage, not the tool, decides where blocks go, and on the AD5X it has
  survived every Kiln write). If it were lost, only SWD is left, and the small boards' debug
  headers are not known yet ([hardware.md](hardware.md) section 11). This is the flashing's
  main risk; we use only the protocol and the image layout stock uses, checked by the build.

### 5.5 Risks, in short

| Risk | Likelihood | Mitigation |
|---|---|---|
| Wrong crystal or USART guess: board silent | Low (two sources, pin cross-check) | Power-cycle, reflash stock |
| Boot stage rejects the image (stack, size) | Low: stack and layout as stock | Same |
| Parity or ack byte differs from the AD5X | Medium | `detect` and `sync-test` first; the tool takes the board's own ack (0x06, 0x01 on the level board), and an unexpected one is checked with identify before anything else |
| `PG0` probe on our toolhead firmware | Certain if `probe-stock.cfg` is included by hand | `S60kiln-boards-wake` includes `probe-kiln.cfg` instead, and `[creator5_stock_probe]` stops Klipper on a stale include (section 3) |
| Boot stage damaged by a write | Unknown, not seen on the AD5X | No way back but SWD: find the headers before the toolhead, if possible |
| Stock app started by mistake after flashing | Harmless: protocol error | Flash stock back to use stock |

## 6. Level board (N32G430)

**Correction (2026-12-10).** This section calls the level board's sensor a bed probe. On the
printer it reads the tool alignment bowl under the plate: a touch on the bowl's rim moves its
reading and trips PD0, pressing the plate does neither, and the bed probe is the toolhead's pin
([hardware.md](hardware.md) section 10). The firmware and counter below still apply: they are
what the bowl needs on Kiln's firmware. The bed-probe parts (6.3, mesh, Z) do not.

Stock: a 16 KiB Flashforge boot stage, the application at 0x08004000, 16 KiB RAM (stack top
0x20004000: our read of `levelBoard.hex`), 128 MHz, USART1 at 230400 (dictionary and MF).
Klipper there reads a probe: an LC oscillator counted by TIM8 on PA0, judged by a detector in
the firmware, reported as the virtual pin PD0 (MF, a byte-identical recovery). Stock's image
ends at 0x0800A850, past 32 KiB, so the chip is a 64 KiB part (the N32G430 comes with 32 or
64 KiB).

Mainline Klipper has no N32G430 target, and the N32G430 is not an STM32F1 copy as the N32G455
is: its GPIO mode registers are laid out as on the STM32F4, its RCC, flash controller and
interrupt numbers are its own. Kiln adds the chip and the probe counter as two Klipper patches
in `klipper/mcu-patches/creator5/`, written by us from Nations' N32G430 user manual and data
sheet (every register fact and its page in [../borrowed.md](../borrowed.md) "Facts").
OpenCreator's N32G430 port and its detector are not used, not even as a reference.

### 6.1 Chip support (patch 0008)

`MACH_N32G430` in `src/stm32/`:

- `n32g430.h`: the registers Klipper uses. They carry the STM32 names where the register is the
  same (USART, IWDG, timers, GPIO data registers), so mainline's `serial.c`, `watchdog.c`,
  `gpio.c`, `clockline.c` and the Cortex-M timer, boot and IRQ code build unchanged. `serial.c`
  only learns that USART1 on PA9/PA10 is AF5 here.
- `n32g430.c`: clock setup, peripheral clock lines (most APB bits follow the address, a few and
  the AHB ones don't), pin setup, the boot loader request.
- Clock: 128 MHz from the internal 8 MHz RC oscillator through the PLL (x16); APB1 32 MHz, APB2
  64 MHz (the chip's limits); flash latency 3 with prefetch and the instruction cache. The PLL is
  set up from HSI, as the boot stage may have left it running. A crystal build is possible
  (`STM32_CLOCK_REF_8M` and so on), but whether the board has a crystal (on PD14/PD15) and its
  frequency are not known: with a wrong one the board stays silent. The RC oscillator is good
  to -1.5..+2 % over temperature (data sheet), enough for the serial link; Klipper's clock
  sync follows its drift, and the probe values are converted with the measured rate (6.3).
- Only USART1 on PA10/PA9; ADC, SPI, I2C, hardware PWM, USB and CAN are not ported. Plain
  GPIO in and out works. Optional features are off except the probe counter
  (`HAVE_LIMITED_CODE_SIZE`): the image is 13.2 KiB.
- `reset` and the boot loader request are plain resets: the boot stage then waits for `A` (no
  skip flag is known for it), so Kiln wakes it (`kiln-boards-wake`, `creator5_boot_stage`,
  [klipper.md](klipper.md)), as for stock's firmware on this board.
- `src/generic/armcm_reset.c`: shared patch 0001's eboard reset (BKP register writes) is now
  compiled only for the builds that use it; chips without a BKP block didn't build.

### 6.2 The probe counter (patch 0009)

`STM32_FREQCOUNT` (`src/stm32/freqcount.c`, N32G430 only), reciprocal counting:

- TIM8 counts the signal's edges on its external clock input (PA0, AF8; prescaler and filter
  set by the host) and ends a block every *n* counts. The block end (update, sent as TRGO) makes
  TIM2, free running at half the system clock, capture its counter (CC1 on TRC = ITR1). The
  capture is turned into a system clock time, so each sample is *n* counts over the exact number
  of clock ticks they took (resolution one tick of 128 MHz).
- *n* follows the signal so that a block lasts about the requested sample period: 400 samples
  per second by default, whatever the oscillator's frequency.
- Each sample goes to the host as `sensor_bulk_data` (its clock and a 32-bit value, 8 bytes)
  and to mainline's `trigger_analog`, which stops a homing or probing move when the value
  passes a threshold. The value is `(n << shift) / ticks` in frequency mode (grows with the
  frequency) or `(ticks << shift) / n` in period mode (grows as the frequency drops):
  `trigger_analog` triggers on a rising value, and which way the coil goes near its target is not
  verified.
- Commands: `config_freqcount oid`, `freqcount_attach_trigger_analog oid trigger_analog_oid`,
  `query_freqcount oid rest_ticks flags shift filter prescale` (`rest_ticks=0` stops). Errors
  (`OVERRUN`: a block end was missed or the buffer was full; `RATE_TOO_HIGH`: still too fast with
  the longest block) are sent in place of a value and stop a probing move.

### 6.3 Host side: the same probe interface as the AD5X

The AD5X probes through mainline's `[probe]`: `printer.probe`, `PROBE`, `bed_mesh` and its
macros use that interface. The level board probe plugs into it through mainline's
`probe_eddy_current`, which offers the same interface (and `PROBE_EDDY_CURRENT_CALIBRATE`,
scanning, tap), with our counter as its sensor:

- `klipper/creator5/extras/creator5_eddy.py`: the counter's host side, in the shape
  `probe_eddy_current` expects of a sensor (its ldc1612 helper's interface). It converts values
  with the MCU clock rate Klipper measures and timestamps each sample with its own clock.
- `buildroot/patches/creator5/klipper/0011`: lets `probe_eddy_current`'s `sensor_type` name
  another module (`creator5_eddy`). Creator 5 image only.

```
[probe_eddy_current levelboard]
sensor_type: creator5_eddy
freqcount_mcu: levelboard        # default
freqcount_mode: period           # or frequency
#freqcount_rate: 400             # other rates need SciPy for the tap filter
#freqcount_filter: 0             # TIM8 ETR filter, 0-15
#freqcount_prescaler: 1          # 1, 2, 4 or 8 edges per count
#min_sensor_hz: 100000           # sets the value scale (period mode)
#max_sensor_hz: 5000000          # (frequency mode)
descend_z: 0.5
x_offset: 0
y_offset: 0
```

Values are Hz in frequency mode and the oscillator period in ns in period mode (the dump's
column is named after the mode: `freqcount/dump_freqcount`). Like `klipper/creator5/` as a
whole, nothing installs the module yet, and `creator5.cfg` doesn't use it.

Checked offline: `tools/test_creator5_eddy.py` (stand-in printer and MCU; with a Klipper
`klippy/` argument also Klipper's own `bulk_sensor`), and Klipper's batch mode (`klippy.py`
at `klipper.mk`'s commit with patch 0011 and the module, our level board dictionary, a minimal
cartesian config with `endstop_pin: probe:z_virtual_endstop`): the level board is configured
(`config_freqcount`, `config_trigger_analog`, `freqcount_attach_trigger_analog`), and `G28 Z`
starts the counter and arms `trigger_analog` with the calibrated threshold.

### 6.4 Not known yet (check before relying on it)

- **Whether the boot stage starts our image.** It does (section 5.2, 2026-12-12); what it
  answers EOT with (`V`, 0x00) is not understood.
- **The oscillator**: its frequency (one recovery estimates about 1 MHz from stock's timing;
  `min_sensor_hz`/`max_sensor_hz` leave room), and whether it drops (period mode, what the same
  recovery reads) or rises near its target.
- **What the probe senses.** Kiln's docs call it the bed probe, and stock's `e_stop` checks
  X/Y/Z positions against the level board ([stock-klipper.md](stock-klipper.md)). If the coil
  is fixed and senses the nozzle, `PROBE` over it gives a nozzle height (tool offsets), not a bed
  mesh.
- **PA1**: stock drives it high at start (MF; what it switches is not known, perhaps the
  oscillator's supply). Our firmware leaves it alone; an `[output_pin]` on `levelboard:PA1` can
  set it once its purpose is known.

On the printer, after the toolhead board (section 5.2): flash it the same way (the boot stage
acks `A` with 0x01), `identify` at 230400 (`MCU` `n32g430`, 128 MHz), then the dump with nothing
near the coil and with something near it, which shows the frequency and its direction; then
choose the mode and calibrate.

### 6.5 What is shared with the AD5X, and what isn't

- **Shared code**: mainline's STM32 code the AD5X boards run (serial, watchdog, GPIO, timer,
  boot) builds for the N32G430 unchanged; only the clock and pin setup are the chip's own. The
  boot loader request is the plain reset of shared patch 0002, for the same reason.
- **The patches stay in `creator5/`**, not `shared/`: a shared patch, even one that changes no
  AD5X byte, adds a commit to the AD5X's chain and with it changes its firmware version
  (`v0.13.0-807-gf3371004a`). `tools/build_mcu.sh` (no `--printer`) still gives that version and
  byte-identical `mainboard.bin`, `eboard.hex`, `ifs.hex` and dictionaries (`cmp`, GCC 10.3).
- **The N32G45x code path doesn't fit**: the AD5X's chips run mainline's STM32F1 code
  (`stm32f1.c`), whose RCC, GPIO and AFIO layout the N32G430 doesn't have.
- **Probing**: the same mainline probe interface as the AD5X (above). The AD5X's probe macros
  (`_CHECK_Z`, the print start Z check in `ad5x.cfg`) are built around its nozzle-contact probe
  and the weighing board's tare; the Creator 5 config has no counterpart yet, and what the
  level board's probe measures (6.4) decides whether they can be shared.
