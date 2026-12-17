# AD5X on Ingenic's Linux 6.6 SDK kernel (the shortcut)

Status: **the kernel Kiln OS runs** by default (since 2026-10-20; the
mainline 7.3 kernel in `../kernel-mainline/` is opt-in), started
from RAM at every boot by the stock kernel (`chainload/`,
`S00ad5x-kernel`): Klipper, IFS, screen, touch and the speaker work.
Nothing is written to the boot slots; a start that doesn't reach userspace,
or two start-ups in a row that don't finish, fall back to the stock kernel
until `ad5x-kernel retry` (an update doesn't clear it: `build.sh` pins the
release string).

## Why this kernel

Ingenic's vendor kernel 6.6.18 for XBurst2 (X2000/X2600 SDK v1.0,
2025-02-21) has a driver for every compatible in the stock AD5X device tree,
including the display controller (`ingenic,dpu`), which mainline lacks. The
vendor drivers in `module_drivers/` are GPL. Compared with mainline
(`../kernel-mainline/`) this trades upstream quality for weeks instead of
months of work.

Source: Ingenic's Gitee (`ingenic-dev`) isn't reachable from here; a full
re-upload of the SDK is at
<https://github.com/Llixuma/ingenic-linux-kernel6.6-x2000-v1.0-20250221>
(`kernel/kernel-6.6`). Kiln builds from its own copy of that repository
(`INGENIC_SDK_URL` in `buildroot/PINS`), the SDK with one commit on top
that moves `kernel/kernel-6.6` to a newer 6.6 (below). Sparse clone:

```
git clone --filter=blob:none --sparse \
  "$(sed -n 's/^INGENIC_SDK_URL=//p' buildroot/PINS)" \
  ~/workspace/ingenic-sdk-6.6
git -C ~/workspace/ingenic-sdk-6.6 sparse-checkout set kernel/kernel-6.6
git -C ~/workspace/ingenic-sdk-6.6 checkout "$(sed -n 's/^INGENIC_SDK_COMMIT=//p' buildroot/PINS)"
```

## Kernel version

Since v1.3.0-rc6 the tree is Linux 6.6.164-rt86 (linux-stable-rt tag
`v6.6.164-rt86`) with the SDK's X2600 changes, not the SDK's 6.6.18-rt23:
147 stable releases of fixes (MIPS, MMC, USB and dwc2, rtw88, networking,
ext4/squashfs). How the SDK's changes were carried over (the commit on
top of the SDK says the same):

- The SDK's changes to v6.6.18-rt23, without its reformatting: Ingenic ran
  astyle over 165 upstream files. The 2853 files it adds and its real
  changes to 58 files are kept; 154 files it only reformatted are
  upstream's, and 11 keep only their real changes. Built at 6.6.18 with
  the same config, the result's code equals the SDK's except `__LINE__`
  constants (every object compared).
- That cherry-picked onto `v6.6.164-rt86`: three files conflicted, all USB
  (dwc2 `core_intr.c` and `hcd.c`, gadget `udc/core.c`), resolved keeping
  both sides; the new PCGCTL write in dwc2's L1 exit is left out, since
  the SDK removes that register.
- `module_drivers` follows two API changes stable took:
  `of_property_for_each_u32()` without its internal arguments (per-CPU
  OST, interrupt controller) and `pinctrl_gpio_direction_*()` taking the
  chip and offset.

Kiln's patches 0010-0016 (rtw88) are in 6.6.164 and were dropped; 0019 was
refreshed. `CONFIG_PREEMPT_RT` stays off, as before (the `-rt` tree is
kept so the release string and the scheduler code stay what the SDK
built).

## Build

```
kernel-ingenic66/build.sh        # SDK=, TOOLBIN=, JOBS=, NO_CONFIG=1, SDK_NO_RESET=1
```

`build.sh` stops unless the SDK is at `INGENIC_SDK_COMMIT` (`buildroot/PINS`),
and restores the SDK's tracked files under `kernel/kernel-6.6` to that commit
before it copies our files and applies the patches, so edits made by hand
there are lost (`SDK_NO_RESET=1` skips the check and the restore).

Uses the Buildroot toolchain (`buildroot/output/host/bin`, GCC 14). Output:
`$SDK/out-ad5x/xImage-ad5x-6.6`, a legacy uImage in stock's format
(load = entry = 0x80f00000, uncompressed self-extracting zboot), 5.9 MiB of
the 8 MiB slot. Kernel release `6.6.164-rt86-ad5x` (the SDK tree's
`localversion-rt` plus `CONFIG_LOCALVERSION`); `build.sh` fails a build
whose release string differs (`EXPECT_RELEASE`), because `S00ad5x-kernel`
records and compares it.

## Files

| File | What |
|---|---|
| `flashforge-x2600.dtsi` | What the AD5X and the Creator 5 main boards both have, on the SDK's `x2600.dtsi`: reserved memory and the crash log, backlight, power key, Wi-Fi power, console, I2C0, eMMC, USB, DMA and media blocks; every difference from stock marked `DEVIATION` |
| `flashforge-x2600-mcu-uarts.dtsi` | The serial ports to the MCU boards (UART2/4/5/7, the same pins on both printers), for a board file that turns them on |
| `flashforge-x2600-display.dtsi` | DPU + LVDS + KX070 panel; the board's display file sets the panel's compatible and size |
| `ad5x.dts` | AD5X board: its differences only (MCU ports, UART3, RS-485 enable, TSC2007 touch, eMMC at 50 MHz, Ethernet, speaker PWM); same pins, aliases (ttyS0/2/3/4/5/7, mmc0) as stock |
| `ad5x-display.dtsi` | AD5X panel: KX070, 800x480 |
| `creator5.dts`, `creator5-display.dtsi` | Creator 5 board (bring-up, MCU ports off) and its 480x800 panel; `docs/creator5/bring-up.md` |
| `creator5-mcu.dts` | `creator5.dts` with the MCU boards' serial ports on (`BOARD=creator5 MCU=1`) |
| `panel-kx070.c` | Panel driver in the SDK's fbdev panel style; `patches/shared/0001-*` hooks it into Kconfig/Makefile |
| `patches/shared/0002-*` | RS-485 transmit enable for the IFS UART |
| `patches/shared/0003-0007` | Ingenic's fbdev display driver on the X2600: no rotator line padding, the rotator clocked before its registers are written, no plain LPCDR write, no rotator setup without rotation, no RDMA start from a pan before probe started it (so the kernel starts the display from a cold boot) |
| `patches/shared/0008-*` | DMA: the PDMA's pdmam interrupt is optional on the X2600 |
| `patches/shared/0009-*` | Ethernet: setting the MAC address keeps the driver's shadow copy |
| `patches/shared/0017-*` | rtw88 USB: a failed or short register read returns 0, not an earlier read's value, and short reads are logged (from PR #46 by Hunter Laux; not upstream) |
| `patches/shared/0019-*` | rtw88 USB: receive buffers kept and reused instead of a 32 KiB allocation per received frame, so a long fast download (a large G-code upload) can't leave the adapter unable to receive; backport of upstream 3e3aa566dd18 (v6.14) with the frame copy from e9048e2935f7 (v6.14) |
| `patches/shared/0020-0021` | dwc2 USB host: a short IN transfer no longer overruns a DMA bounce buffer into the memory behind it, and the bounce bookkeeping (the caller's pointer, the copy-back) is fixed. The two commits of our upstream submission (v3: `usb: dwc2: hcd: Fix bookkeeping and copy-back of bounce buffers`, `usb: dwc2: hcd: Fix DMA overrun of short IN buffers`), unchanged; seen on the X2600 (red zones after short IN transfers) |
| `patches/shared/0018-*` | Watchdog: a watchdog the boot loader left running is kept and fed by the kernel until userspace opens `/dev/watchdog`; stopped on halt and poweroff; `set_timeout` works more than once, `start` sets the timeout, the real maximum (about 1431 s) |
| `diag/l2stale/` | Test only, never in an image: counts stale DMA reads through the Wi-Fi adapter's USB register reads (the count behind PR #46's L2 fix), built out of tree against `out-ad5x`; usage in `l2stale.c`. On the printer (2026-11-11): no stale read in 220,000 (11 runs, both modes, two boots), so 6.6 doesn't need PR #46's L2 fix |
| `ad5x.config` | Fragment on `x2600_halley7_linux_defconfig`: own DT, uinput, zram, UVC, rtw88 8821CU, tsc2007, gpio keys/backlight, watchdog |
| `build.sh` | Copies the files into the SDK tree, merges the config, builds, wraps the uImage |

Panel timings come from the numbers in stock's panel data (800x480@60,
HBP 88 HFP 40 HSYNC 48, VBP 35 VFP 13 VSYNC 3, LVDS mode, 108x64 mm); no
Flashforge code is used.

## Device trees

Hierarchical, as in the kernel's own trees: the shared hardware is
described once, and each board states only its differences.

```
x2600.dtsi (SDK, the SoC)
└── flashforge-x2600.dtsi          what both main boards have
    ├── ad5x.dts                    + flashforge-x2600-mcu-uarts.dtsi
    │                               + ad5x-display.dtsi -> flashforge-x2600-display.dtsi
    └── creator5.dts                + creator5-display.dtsi -> flashforge-x2600-display.dtsi
        └── creator5-mcu.dts        + flashforge-x2600-mcu-uarts.dtsi
```

The rule: hardware both boards have goes in a `flashforge-x2600*.dtsi`; a
board file only changes or extends it by label (`&msc0 { max-frequency
= ...; }`, `&backlight { default-on; }`, `status`), and adds what only it
has. Nothing is copied between board files. `build.sh` copies all the
`.dts` and `.dtsi` files into the SDK tree; which one is built is
`CONFIG_DT_X2600_MODULE_BASE_DTS_FILE` (from the config fragment, or
`x2600/creator5-mcu.dts` with `BOARD=creator5 MCU=1`, also with
`NO_CONFIG=1`).

`tools/test_kernel66_dts.sh` compiles each variant (ad5x, creator5,
creator5-mcu) as the kernel does and checks a few facts of each. With a
revision, `tools/test_kernel66_dts.sh REV` also requires each `.dtb` to be
byte-identical to the one `REV`'s files give, for changes that should not
change a compiled tree (moving nodes between files). The split into these files (2026-12) was checked so:
all three `.dtb`s are byte-identical to before.

The 7.3 mainline kernel (`../kernel-mainline/`) has its device tree as
patches (`ad5x.dts` on the series' `x2600.dtsi`, AD5X only). A Creator 5
tree there would follow the same structure: a shared Flashforge X2600
`.dtsi` with the AD5X's common nodes moved into it, and a thin board file
per printer.

## Open points before the first boot (2026-10, kept for reference)

Written before the kernel first ran; most are settled now (the IFS runs
over RS-485, Wi-Fi, Ethernet, the display and touch work on the printer).

1. **IFS RS-485 (UART4, driver enable on PC3):** `patches/shared/0002-*` adds the
   stock property `ingenic,rs485-tx-enable-gpio` to `ingenic_uart.c` (enable
   while sending, released on LSR.TEMT via a 20 us hrtimer poll). Compiles;
   untested. Check turnaround timing against the IFS on first boot.
2. Wi-Fi power on PB07 assumed active-high.
3. Ethernet: PHY found by scanning; assumes the PHY supplies the 50 MHz RMII
   reference (stock drives PC15 low as a GPIO).
4. Display: LVDS sets EPLL to 434 MHz (check other EPLL users); 31.0 MHz
   pixel clock (59.8 Hz); bpp 32; no reserved framebuffer memory.
5. Touch: mainline tsc2007 gives raw 0-4095 without axis flip (stock flips
   Y); HelixScreen's calibration handles it.
6. Memory: this kernel ignores `rmem=`/`rtos_size=`; the RTOS area
   4M@0xfc00000 is reserved in the DT. Read the real `mem=` from the printer.
   It is started with `mem=252M@0x0` and no `rmem=` (S00ad5x-kernel's
   `kiln_mem`, Kiln's U-Boot and SPL: `docs/memory.md`, "Memory map"); the
   crash log (ramoops) is the last 256 KiB of that, at 0x0fbc0000.
7. Userspace: stock's out-of-tree modules and `cmd_gpio` don't apply; the
   heartbeat (PC11) and backlight move to gpiod / the DT backlight. Wi-Fi
   needs `rtw88/rtw8821c_fw.bin`: built into the kernel, v24.11.0 from
   linux-firmware commit 07338f9d3308 (pinned with its sha256 in `build.sh`).
