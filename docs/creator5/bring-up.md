# Creator 5 bring-up

How the Kiln OS kernel is tested on a Creator 5 before anything is installed. It follows the
AD5X's first boots ([../../kernel-ingenic66/chainload/README.md](../../kernel-ingenic66/chainload/README.md)):
the stock system starts Kiln's 6.6 kernel from RAM with chainload, nothing is written to the eMMC,
and a power cycle brings stock back.

## Safety

- **No motors, no heaters.** The bring-up kernel's device tree
  ([../../kernel-ingenic66/creator5.dts](../../kernel-ingenic66/creator5.dts)) has the serial
  ports of the four MCUs and the RS-485 port switched off. Every motor and heater is behind one of
  those boards, so nothing running on the bring-up kernel can move or heat anything. Stock's
  Klipper is stopped before the jump; the boards switch their outputs off when the host goes away.
- **No eMMC writes.** The bring-up system's root is an image on the USB stick, mounted read-only.
  Stock's `usershare` and `userdata` partitions are mounted read-only without journal replay
  (`ro,noload`), for reading stock's Wi-Fi settings and for inspection.
- **Back to stock on its own.** The bring-up kernel's `/init` arms the X2600's hardware watchdog
  (60 s) before anything else; the bring-up system pets it from busybox's `watchdog`. If the system
  doesn't come up, the board resets and the stock SPL boots stock as always. `reboot` over SSH does
  the same on purpose.
- The eMMC was backed up first ([emmc-layout.md](emmc-layout.md), "The backup").
- **The main board doesn't recover by itself.** Published analysis of the stock GD32 firmware
  ([../borrowed.md](../borrowed.md), "Facts") says it never starts its watchdog, its fault
  handlers loop forever, and it has no shutdown handler for the motor control. A hung main board
  keeps any enabled motor energized and its heater outputs (bed PD2, chamber PE13) at their last
  level until NRST or a power cycle; nothing the host sends can recover it. A motor gets current
  only while Klipper holds its enable pin at 0, at run current. So the bring-up configures no
  heater on the main board, enables no motor without a hand on the power switch (the HA plug),
  and keeps main board analog inputs to ones that read in range.

## The pieces

All under [../../kernel-ingenic66/](../../kernel-ingenic66/):

| File | What |
|---|---|
| `creator5.dts` | Device tree: the shared `flashforge-x2600.dtsi` (what the AD5X has too) plus the Creator 5's differences (Goodix touch, no Ethernet, eMMC at stock's 25 MHz, sound) and the MCU ports off |
| `creator5-mcu.dts` | `creator5.dts` with the four MCU boards' serial ports on (`MCU=1`) |
| `creator5.config` | Kernel options on top of `ad5x.config`: the device tree, Goodix touch, a built-in initramfs, loop devices |
| `build.sh` | `BOARD=creator5` builds it (`out-creator5/xImage-creator5-6.6`) |
| `creator5/c5-init.c` | `/init` of the built-in initramfs: arms the watchdog, mounts the USB stick read-only, loop-mounts `kiln-c5/root.squashfs`, switches to it |
| `creator5/mkroot.sh` | Builds the initramfs list and `root.squashfs` (busybox, Dropbear, wpa_supplicant from the Buildroot target, and `creator5/root/`) |
| `creator5/root/etc/` | The bring-up root's start: `inittab`, `c5-rc` (tmpfs, stock partitions read-only, Wi-Fi with stock's settings, SSH) |
| `creator5/chainload-c5.sh` | On the printer: stage the kernel, then stop stock and jump |
| `chainload/chainload.ko` | The AD5X's chainload module, unchanged: the Creator 5's stock kernel has the same version, vermagic (`5.10.186+ SMP preempt mod_unload MIPS32_R5 32BIT`) and module layout (`init` at 0xe0, `exit` at 0x16c) |

Why the root is on the stick: chainload stages an image of at most 8 MiB at 0x80f00000, and the
kernel unpacks itself below it, from 0x80010000. Kiln's 6.6 kernel already takes 13.8 MiB of the
15 MiB there, so only a few hundred KB of built-in initramfs fit: enough for `/init`, not for a
userland.

## Running it

Build (PC):

```
kernel-ingenic66/creator5/mkroot.sh OUT
BOARD=creator5 INITRAMFS=OUT/initramfs.list kernel-ingenic66/build.sh
```

Copy to the USB stick in the printer, folder `kiln-c5/`: `xImage` (the built
`xImage-creator5-6.6`), `root.squashfs`, `chainload.ko`, `chainload-c5.sh`. Then over SSH
(zMod's root login):

```
sh /media/kiln-c5/chainload-c5.sh stage     # harmless: loads, stages, prints
sh /media/kiln-c5/chainload-c5.sh go        # stops stock, jumps; SSH drops
```

The bring-up system takes the address stock's Wi-Fi settings give it (DHCP, host name `kiln-c5`)
and answers on SSH with key login as root.

### Kiln OS's own root

The same kernel can start Kiln OS's AD5X root image, unchanged and read-only, from the stick. Put
on the stick, in `kiln-c5/`: `kiln-root.squashfs` (Buildroot `images/rootfs.squashfs`),
`kiln-pre-init.sh`, and `data.img` (an ext4 image used as `/data`; root's SSH key in
`ad5x/ssh/authorized_keys`). Then:

```
sh /media/kiln-c5/chainload-c5.sh stage c5.root=kiln-root.squashfs c5.stick=/media \
    c5.init=/media/kiln-c5/kiln-pre-init.sh ad5x.noslot
sh /media/kiln-c5/chainload-c5.sh go
```

`kiln-pre-init.sh` runs first, inside Kiln's root: `/data` from `data.img`, "exit 0" bound over the
scripts that write the eMMC or drive the AD5X's MCU pins (boot slot and flag, recovery
installers, update agent, MCU start and flashing), `noload` on every read-only mount of stock's
`usershare`, stock's Wi-Fi networks (all enabled) into `/data/ad5x/wpa_supplicant.conf`, the
watchdog fed until Kiln's own `S05ad5x-watchdog` takes over (Kiln OS 1.x). Then Kiln's own
init. Use a root image of Kiln OS `main` built from a clean output directory. Klipper stays off, as Kiln does until
`/data/ad5x/klipper.enable` exists.

## Log

**2026-12-08, first unit (stock 1.2.9 control firmware, zMod).** eMMC backed up and checked
first (the first 218 MiB, GPT to `ota`, identical to the printer).

- Runs 1-2: the kernel booted (boot messages on the panel, read from a photo), but the system had
  no network and nothing logged it. Stock's busybox 1.31 `insmod` mangles quotes, so the first
  staging passed only the first word of the command line (`chainload-c5.sh` now passes it as one
  argument without quotes of its own). Run 1 was cut by a power cycle; the HA plug of printer 2 now
  powers the unit, for recovery.
- Run 3: the boot log on the stick showed why: busybox here has no `ip`, and stock's
  `wpa_supplicant.conf` marks the network it uses `disabled=1` (stock enables it at run time). The
  2-minute fallback rebooted into stock as designed.
- **Run 4: up on SSH 47 s after the jump.** On 6.6: both CPUs, 237 MiB RAM; eMMC (all seven
  partitions; stock's two mounted read-only, `norecovery`); USB (hub, stick, camera as
  `/dev/video0/1`, RTL8821CU); Wi-Fi (rtw88, firmware 24.11.0, WPA2, DHCP); Goodix touch (ID 911,
  firmware 1060, `event0`); framebuffer 800x480 (3 frames, DPU at 31.1 MHz) with backlight;
  hardware watchdog petted by busybox's `watchdog`. Only `ttyS0` exists: the MCU ports are off.
- Run 5-6, every device stock uses checked against the kernel (stock's DT, its module list and
  parameters): the panel is a 480x800 portrait KX070 variant (stock `lcd_kx070_u1`), now
  `ingenic,kx070-u1` in panel-kx070.c, driven native like stock, the console turned in software
  (`fbcon=rotate:3`: a test pattern photographed on the screen showed the panel turned 90 degrees clockwise; `rotate:1` was upside down); a sound card for the internal codec (SDK X2600 machine driver, speaker enable
  PE17): `pcmC0D0p/c`; hardware RNG (`/dev/hwrng`), eFuse read-only (`/dev/ingenic-efuse`), SAR
  ADC (16 channels, no pin mux: AUX is PE5-PE20, which includes the console and PE17),
  `usb_serial_simple` as stock.
- Not covered, on purpose: the RISC-V core's firmware and "virtual UART" (stock `soc_mcu.ko`, use
  unknown); the V4L2 rotator and Felix (H.264), off as on the AD5X; the JPEG blocks find no reserved
  memory and log "failed to init reserved mem" (as on the AD5X; Kiln doesn't use them). Goodix runs
  on the controller's own configuration (no `goodix_911_cfg.bin`), as stock.
- Run 7: **Kiln OS's own root** (v0.0.62, the AD5X image, unchanged) on SSH 49 s after the jump,
  nothing of the eMMC mounted at all (stock's `usershare` only briefly, read-only, `noload`).
  Running: Moonraker, HelixScreen, nginx, the camera stream (ustreamer, MJPEG), Wi-Fi with stock's
  networks, SSH, the watchdog; Klipper off by design. HelixScreen drew portrait (its settings
  carry the AD5X's `display.rotate` 0): upright with `display.rotate` 90 (LVGL counts the other
  way from fbcon: 270 was upside down), checked through a camera on the screen. Touch with the
  rotation not checked yet.
- Run 8: **Kiln OS `main` (v1.2.1, 6616d04)**, a clean Buildroot build (an incremental build over
  the older tree kept the old branch's start-up scripts: Kiln's own packages build in place and
  their stamps stood). Up 47 s after the jump, nothing of the eMMC mounted; `kiln-pre-init.sh`
  also stubs `S99ad5x-stock-copy` (it writes to `usershare`) and gives every start-up script's
  read-only ext4 mount `noload` (`main` mounts `usershare` from five). Kiln's own
  `S05ad5x-watchdog` feeds the watchdog (120 s), NetworkManager runs the Wi-Fi from stock's
  networks, HelixScreen shows `main`'s setup wizard upright (`display.rotate` 90 kept in the data
  image). Klipper off.
- Run 9: the **Creator 5 image** (`creator5_defconfig`, PR branch), with the touch declared as the
  panel's 480x800. Up on the stick like run 8, hostname `creator5`, nothing of the eMMC mounted.
  Touch first landed off target: the image's `/etc/os-release` said `VERSION_CODENAME="AD5X"`, so
  HelixScreen applied the AD5X's factory touch fit (X x1.17, Y x1.48). With `Creator5` it applies
  none, and taps land right with no calibration (checked on the screen); a calibration made anyway
  comes out near identity (scale 1.03). The build now writes the codename from `BR2_KILN_PRINTER`.
- MCU ports on (`MCU=1` kernel): all four boards answer Klipper `identify` with their stock
  firmware (main `gd32h757zg` 600 MHz; heater, toolhead `stm32f103xe` 144 MHz; level board 128 MHz),
  all four unconfigured after stock stops. Stock's `reset` sets the Flashforge boot loader's skip
  flag (BKP_DR1 = 0x1234) on the heater and toolhead boards, not on the level board. A sensors-only
  mainline Klipper (`creator5/c5-sensors.cfg`, no outputs) read the bed, chamber and four hotend
  thermistors (25-28 C), doors, docks, X/Y stops and filament switches; the PTC input is open on
  this unit (no chamber heater). The main board's stock firmware then stopped answering about 5 s
  after its configuration (a `GDMainboard` report, then silence) until a power cycle.
- The main board hang, bisected (`creator5/c5-step1*.cfg`, no outputs anywhere): the main
  board configured with nothing, with its two switches (PE0, PA15), or with the bed and chamber
  thermistors (PC3, PC1) stays up (40-60 s). With the PTC input (PC0) added it hangs as before:
  that input is open on this unit, so its reading is out of range, and **the stock GD32 firmware
  hangs on Klipper's ADC range check instead of reporting a shutdown**. A shutdown by `M112`
  (emergency_stop) is reported normally and `FIRMWARE_RESTART` (Klipper's `reset` command)
  brings the main board back. So on the stock main-board firmware an open or shorted bed or
  chamber thermistor would hang the board instead of shutting it down; what its heater outputs
  do then is not known. No heater may be configured on the stock main-board firmware until
  that is understood.

  **Open question: hang or shutdown?** Published analysis of the stock firmware
  ([../borrowed.md](../borrowed.md), "Facts") finds the documented out-of-range path to be
  upstream Klipper's: a normal `ADC out of range` shutdown. The `GDMainboard close=…
  Close_num=… Temp_waketime=…` message is a late-timer diagnostic (the caller, the time and the
  attempted wake time of the last "Timer too close") that the main board sends before every
  `shutdown` and `is_shutdown`, so it says nothing about temperatures. A shut-down MCU still
  answers emergency stop, reset and clock requests and gets `is_shutdown` for the rest, and the
  firmware's only built-in 5 s period is its `stats` report. What we saw: about 5 s after the
  configuration, a `GDMainboard` report and then no answer, not even to `identify`, until a
  power cycle. That suggests more than a shutdown, but the host log was not decoded for a
  `shutdown` message. Not explained yet; to check on the next run with Klipper's log at
  debug level.
- **PC11 toggled during runs 7-9 and the image test (found 2026-12-08).** Kiln's
  `S07ad5x-board` toggles PC11 once a second as the AD5X's heartbeat. On the Creator 5, PC11 is
  a GPIO regulator (`reg_gpio0`) that stock holds low, and the bring-up didn't stub `S07`. So
  Kiln's root (runs 7-9 and the Creator 5 image test) most likely switched that regulator on and
  off every second. What it feeds is not known; nothing visible misbehaved. Stopped by hand on
  the test unit (PC11 held low); Creator5 images skip the script (`lib/printer.sh`), and
  `kiln-pre-init.sh` now stubs `S07` and `S35` for older images. What `reg_gpio0` powers is an
  open question for the main-board survey.
  **Correction (2026-12-09):** the regulator is active low (`active_gpio0=0` in stock's
  `gpio_regulator.sh`), and stock leaves it off: PC11 high. "Held low" by hand therefore left it
  on until the next power cycle. Since then PC11 has read high under stock and under Kiln, which
  doesn't drive it ([hardware.md](hardware.md) section 3).

