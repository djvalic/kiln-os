# Creator 5 small boards: Kiln's Klipper firmware

Mainline Klipper firmware for the Creator 5's heater board and toolhead board (`eboard`), in
place of Flashforge's Klipper builds, and what the level board needs before it can follow.
**Built, not flashed.** Nothing here has run on a Creator 5 yet; flashing is a separate step
with the maintainer at the printer (section 5). The firmware is provided as is, at your own
risk; it describes what the boards do, it doesn't promise anything about a printer.

Why these boards first: they run the four hotends (heater board) and the extruder, part fan
and accelerometer (toolhead), all with chips mainline Klipper already supports (N32G455, as
the AD5X's boards). With our own build, what the boards do on a shutdown, a lost host or a
hang is mainline Klipper's, under our control, long before the main board project
([mainboard-firmware.md](mainboard-firmware.md)) is done.

Clean-room note: the stock images (`heaterBoard.hex`, `eBoard.hex`, `levelBoard.hex` from
the unit's control package) were read for their structure only: start address, the vector
table's first two words, size, the start record. Their data dictionaries were read as
Klipper reads them. Other facts are from other projects, each in [../borrowed.md](../borrowed.md)
"Facts". No code from stock, OpenCreator, Kalico or the recoveries is in our build.

## 1. The boards and their configs

| | Heater board (`eheaterboard`) | Toolhead (`eboard`) | Level board (`levelboard`) |
|---|---|---|---|
| Chip | N32G455 | N32G455 | N32G430 |
| X2600 port | ttyS4 | ttyS5 | ttyS7 |
| Config | `klipper/mcu-configs/creator5-heaterboard.mainline.config` | `klipper/mcu-configs/creator5-eboard.mainline.config` | none: no mainline target (section 6) |
| Target | `MACH_N32G455` (mainline's STM32F1 code, as the AD5X) | same | |
| Clock | 144 MHz from a 12 MHz crystal | same | 128 MHz |
| Serial | USART1 (PA9 TX, PA10 RX), 230400 | USART1, **460800** | USART1, 230400 |
| Application | 0x08010000 (`STM32_FLASH_START_10000`) | same | 0x08004000 |
| RAM | 128 KiB (stack top 0x20020000, our patch 0003) | same | 16 KiB |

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

`tools/build_mcu.sh --printer creator5` builds both boards:

```
tools/build_mcu.sh --printer creator5        # mainline only
# -> firmware/builds/creator5/<version>/{heaterboard.hex,eboard.hex,*.dict,SHA256SUMS}
```

It applies `klipper/mcu-patches/shared/` and `creator5/` (none yet) in number order, like
the AD5X build with `ad5x/` (`buildroot/patches/README.md`). Without `--printer` the script
does what it did. Before writing anything, it refuses a Creator 5 image unless it starts at
0x08010000, has no gaps (the boot stage places 1 KiB blocks one after another; the hex carries
no addresses it uses), starts with stock's stack pointer 0x20020000, has its reset vector inside
the image, and has the reset vector as its start record (as stock's hex files).

Patches the boards get, all in `shared/`:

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

**Creator 5 build** (GCC 10.3, the compiler stock's dictionaries name): `v0.13.0-806-g1c19921e3`; sha256 `9f22518b…` (`heaterboard.hex`), `de887393…` (`eboard.hex`), the same on a
second build.

| Image | Range | Size | Gaps | SP | Reset vector | 1 KiB frames |
|---|---|---|---|---|---|---|
| ours `heaterboard.hex` | 0x08010000-0x0801A574 | 42356 | 0 | 0x20020000 | 0x08016EA9 | 42 |
| ours `eboard.hex` | 0x08010000-0x0801A574 | 42356 | 0 | 0x20020000 | 0x08016EA9 | 42 |
| stock `heaterBoard.hex` | 0x08010000-0x080187BC | 34748 | 8 | 0x20020000 | 0x0801622D | 34 |
| stock `eBoard.hex` | 0x08010000-0x0801AA3C | 43580 | 8 | 0x20020000 | 0x08017F1D | 43 |

The two images differ in 7 bytes (the baud rate). Hex start records are the reset vector, as
stock's. Our heater image is 7.4 KiB larger than stock's, well within the flash.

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
firmware there is no probe until it is mapped there (the open question in
[klipper.md](klipper.md)); Z can't home, as with the draft today.

Lost with stock: the toolhead's eddy probe and Flashforge's pressure-advance helper. Neither
is used by the draft.

## 4. What changes for the user

- The boards' firmware version is Kiln's (`identify` reports `v0.13.0-806-g…`).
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

What `flash_iap.py` needs for the Creator 5 (not written yet; a separate change):

| | Now (AD5X) | Creator 5 |
|---|---|---|
| Ports | ttyS5 (eboard), ttyS4 (IFS, with F37) | ttyS4 heater, ttyS5 toolhead, ttyS7 level board; **never F37** (the guard keys on ttyS4, the heater board's port here: it must key on the printer instead) |
| Ack after `A` | 0x06 only | 0x06 on the heater board; the toolhead's is not known; **0x01 on the level board**. Accept the board's byte, or any byte, as stock's tool does |
| Waiting for `Ready` (check before writing) | `boot_eboard.py --listen`, 2 s | at least 24 s: the banner repeats at intervals over 5 s; open all three ports first (a closed port drops the banner) |
| HUPCL | `flash_iap.py` already leaves it clear (its own `cflag`); `boot_eboard.py` keeps it set | clear on every port, or closing it may reset the board |
| Request from our own firmware | `~ \x1c Request Serial Bootloader!! ~` at 230400 | 230400 heater, 460800 toolhead |

The frame and CRC code stays as it is. Parity: the `C`/frame exchange at 8E1 as
`IAPCommand`; the `Ready`/`A` handshake was measured at 8N1 by KF (SC models the toolhead's at
8E1). A dry run (`--dry-run`: `C` and the 0x06 only, nothing written) on each board settles it
before any write; power-cycle after a dry run before writing, as after an interrupted write.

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
   - Loses the eddy probe (PG0) and needs the config change in section 3 first.
3. **Level board**: not before a port exists (section 6).

Both boards carry the same boot stage, so recovery doesn't decide the order.

### 5.3 Steps (each board, one at a time)

1. Kiln's bring-up system (from RAM, nothing on the eMMC) with Klipper off, so nothing holds
   the ports or sends `A`. No eMMC backup needed: nothing on it is written.
2. Copy the unit's stock image for that board (`heaterBoard.hex` / `eBoard.hex` from
   `/usr/prog/PROGRAM/control/<ver>/` on the printer, md5 checked against its `md5sum.list`)
   next to ours: the way back.
3. Power the printer off and on (the unit's remote plug) so the board sits in its boot stage.
4. Listen for `Ready` on the board's port (at least 24 s). No banner: stop.
5. Dry run (`C` → 0x06), power-cycle, listen again.
6. Write our `heaterboard.hex` (or `eboard.hex`), check every frame's 0x06 and the 0x06 after
   EOT, send `A`.
7. `identify` at 230400 (460800): version `v0.13.0-806-g1c19921e3`, 144 MHz.
8. Klipper by hand with the small boards only (no heater on the main board), the test order in
   [klipper.md](klipper.md): sensors first, then an out-of-range reading to see a shutdown
   reported, then `FIRMWARE_RESTART` (board back without a power cycle), then one hotend.

### 5.4 Recovery

- **Bad application** (wrong crystal, a crash, no answer): after power-on the boot stage
  doesn't start the application until it gets `A`, so a bad image never runs unless woken.
  Power-cycle, don't send `A`, flash stock's image (or a fixed one).
- **Interrupted write**: the boot stage stays; on the AD5X it then ignores `C` until a power
  cycle and takes a new write afterwards. Expect the same here.
- **Back to stock**: flash the stock hex the same way; or stock's own path: the unit's control
  package carries `IAPCommand`, the four images, `run.sh` and an `Update` flag (OpenCreator
  Kalico's package checks list them), the scheme that reflashes the AD5X's boards at boot
  ([../ad5x/mcu-flashing.md](../ad5x/mcu-flashing.md) section 4 A). How the Creator 5's
  `run.sh` drives the boards is not read yet; check before relying on it.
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
| Parity or ack byte differs from the AD5X | Medium | Dry run first; tool accepts the board's ack |
| `PG0` probe on our toolhead firmware | Certain if the draft config is used as is | Remove `[probe]` first (section 3) |
| Boot stage damaged by a write | Unknown, not seen on the AD5X | No way back but SWD: find the headers before the toolhead, if possible |
| Stock app started by mistake after flashing | Harmless: protocol error | Flash stock back to use stock |

## 6. Level board (N32G430): what a port needs

Stock: a 16 KiB Flashforge boot stage, the application at 0x08004000, 16 KiB RAM (stack top
0x20004000: our read of `levelBoard.hex`), 128 MHz, USART1 at 230400 (dictionary and MF).
Klipper there reads the bed probe: an LC oscillator counted by TIM8 on PA0, judged by a
detector in the firmware, reported as the virtual pin PD0 (MF, a byte-identical recovery).

What mainline lacks:

1. **A chip target.** The N32G430 is not an STM32F1 copy as the N32G455 is: its GPIO, RCC,
   flash wait states, ADC and interrupt numbers (USART1 on 36) differ (SC and MF, checked
   against the N32G430 manual by SC). Needed: Kconfig entry (`MACH_N32G430`), clock setup
   (128 MHz), GPIO and pin muxing, USART, the timer Klipper uses, IWDG, flash at 0x08004000
   with 16 KiB RAM, a reset that suits the boot stage.
2. **Reset and boot stage.** The level board's boot stage keeps no skip flag (stock writes
   none, and none is known for this boot stage), so after `reset` it waits for `A`. Either
   Kiln wakes it before every Klipper connect (the Creator 5 waker, with the 0x01 ack) or
   Klipper skips its reset ([klipper.md](klipper.md)).
3. **The probe.** Mainline's eddy support is the LDC1612 chip; this board has none. Needed: our
   own counter (TIM8 external clock on PA0, sampled on a fixed period) reporting raw counts as a
   sensor stream, with the detection on the host or a mainline-style trigger, written and
   tuned by us on the hardware. OpenCreator's detector (`c5_levelboard.c`) reads like a
   decompile (Kiln's review of OpenCreator's code, kept by the maintainer) and is not used, not even as a reference for its constants.

**OpenCreator's N32G430 chip port** (`src/stm32/n32g430*`, GPL-3.0; the same review says
"adapt") can come in later as a reviewed patch: taken from
OpenCreator Kalico at a pinned commit, rebased on mainline `9cb99754c`, in
`klipper/mcu-patches/creator5/` at the next free number with an `Origin:` header naming the
repository and commit, a row in [../borrowed.md](../borrowed.md) "Code", and our changes
listed. Before that: read it whole for provenance (headers without a named holder, any sign of
code lifted from the vendor's SDK, whose notice would have to go along), drop its
`irq_wait` change for all N32 parts (the review: it changes behavior for N32G45x users, our
AD5X boards), keep it to the chip layer (no `C5_*` board code, no `c5_endstop.c`), and check
each register fact against the N32G430 manual. Its `C5_*` Kconfig options and board files
stay out. The build then gets a `creator5-levelboard.mainline.config`, the same structure
check (start 0x08004000, stack 0x20004000) and, at 16 KiB RAM, only the features the board
needs.

Nothing of this is written now.
