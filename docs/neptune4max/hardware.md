# Neptune 4 Max hardware

The facts Kiln OS's Neptune 4 Max device relies on. The machine-readable
form is `buildroot/board/neptune4max/device.toml` ([device.md](device.md)).
Where a fact was checked on the owner's printer under Neptune OS, it says
so; the rest is from the sources at the end.

## Mainboard: ZNP-K1 V2.0 (Plus/Max)

| Part | What | Source |
|---|---|---|
| SoC | Rockchip RK3328, 4x Cortex-A53 (aarch64), RK805 PMIC | Armbian znp-k1 board config, V2.0 pinout, Neptune OS |
| RAM | 1 GB DDR3 | Armbian znp-k1 board config, Neptune OS (MemTotal) |
| Storage | 8 GB eMMC on a removable module; Linux calls it `mmcblk1` (the SoC's SD controller is mmc0). No SPI flash | Neptune OS (on the printer), OpenNept4une wiki |
| Boot chain | Rockchip DDR init + miniloader (idbloader, sector 64), U-Boot (sector 16384), BL31 trust (sector 24576); no maskrom procedure known for this board: pulling the eMMC module into a USB adapter is the fallback | Neptune OS decisions 0003, 0006; OpenNept4une wiki |
| Ethernet | gmac2phy, the SoC's own 10/100 PHY (RMII) | device tree, Neptune OS (U-Boot patch 0001) |
| Wi-Fi | Ampak AP6212 module (Broadcom BCM43430A1, 2.4 GHz) on SDIO, driver brcmfmac: [Wi-Fi](#wi-fi) below. Found and scanning on the owner's printer; joining a network not tested yet | read on the printer (SDIO id `02d0:a9a6`), Elegoo's device tree (OpenNept4une `dtb/`) |
| USB | one USB 3.0 host (dwc3), USB 2.0 host (EHCI/OHCI), dwc2 OTG | device tree |
| Debug console | `ttyS2` at 1500000 baud on the front USB-C (a CH340C; serial only) | V2.0 pinout, Neptune OS |

## Wi-Fi

The module's Bluetooth half is not used: no UART is wired for it in any
device tree of this board (uart0 is the motion MCU).

| Signal | Where | Source |
|---|---|---|
| SDIO bus | the SoC's SDIO controller `mmc@ff510000` (4 bit, GPIO1_B4 to GPIO1_C1), 3.3 V, high speed (50 MHz); Linux names it `mmc2` | Elegoo's device tree (`sdio_vref = 3300`); on the owner's printer a 6.18 kernel with this node on found "new high speed SDIO card" there (Neptune OS, `docs/tests/netboot-20261113-uboot-kernel.log`) |
| WL_REG_ON (power) | GPIO1_C2, low = off (`mmc-pwrseq-simple` `reset-gpios`) | Elegoo's device tree; the same pin as the RK3328 reference boards (mainline `rk3328-evb.dts`); held low by the kernel while the node was off (read on the printer, 2026-12-14) |
| Host wake | GPIO1_C3, not used: interrupts come in-band on the SDIO bus (`cap-sdio-irq`) | Elegoo's device tree (`WIFI,host_wake_irq`) |
| 32 kHz sleep clock | the SoC's clock output on GPIO1_D4 (`SCLK_RTC32K`, 32768 Hz), which the kernel switches off at boot unless something holds it: the power sequence does (`ext_clock`). The RK805's second 32 kHz output is held on as well (`lpo`), because no schematic says which of the two the board wires to the module | the pin's function in Elegoo's device tree (`rtc-32k`); function 1 on GPIO1_D4 and the gated clock read on the printer (2026-12-14); which source feeds the module is not known |

Checked on the owner's printer with this image (2026-12-14): the SDIO
card on `mmc2` reports vendor `0x02d0`, device `0xa9a6` (Broadcom
BCM43430), the driver says "Firmware: BCM43430/1 wl0: Mar 30 2021 version
7.45.98.118" with no errors, `wlan0` is there and `nmcli device wifi list`
shows the networks around (2.4 GHz). So the chip, the SDIO bus, WL_REG_ON
and a working sleep clock are confirmed; which of the two 32 kHz sources
the module uses is still not known (both are on). `iw reg get` says country
00, the rules allowed everywhere, until a country is set
([wifi.md](wifi.md), `WIFI_COUNTRY`). Joining a network is not tested yet.

### Wi-Fi firmware

From Buildroot's `linux-firmware` package (release 20251011, its hash in
Buildroot), nothing from Elegoo or from a printer:

| File (`/lib/firmware`) | What | Licence |
|---|---|---|
| `brcm/brcmfmac43430-sdio.bin` (a link to `cypress/cyfmac43430-sdio.bin`) | the chip's firmware | `LICENCE.cypress` |
| `brcm/brcmfmac43430-sdio.clm_blob` (a link to `cypress/cyfmac43430-sdio.clm_blob`) | the country table | `LICENCE.cypress` |
| `brcm/brcmfmac43430-sdio.AP6212.txt` | the module's NVRAM (calibration and board settings); the device tree asks for it by name (`brcm,board-type = "AP6212"`) | GPL-2.0 (linux-firmware's `WHENCE`) |

Cypress's licence allows passing the two binary files on unchanged, in
object code form, with its text: that is in the image next to them
(`cypress/LICENCE.cypress`). The kernel has no modules, and a built-in driver
asks for its firmware before the root is mounted, so the same three files
and `wireless-regdb`'s `regulatory.db` (ISC licence) are also inside the
kernel image (`CONFIG_EXTRA_FIRMWARE`, `linux/wifi.config`), as the AD5X's
rtw88 firmware is. The recovery's kernel has no Wi-Fi: the module is
powered there and nothing drives it.

### Joining a network

[wifi.md](wifi.md): `WIFI_SSID` and `WIFI_PSK` in `neptune/neptune.conf` on
the boot partition, or `nmcli` over SSH.

## UARTs

| Linux | Controller | Use |
|---|---|---|
| `/dev/ttyS0` | uart0 `ff110000` | the motion MCU (STM32 USART1 PA9/PA10), 250000 baud, no flow control |
| `/dev/ttyS1` | uart1 `ff120000` | the TJC touch screen, 115200 |
| `/dev/ttyS2` | uart2 `ff130000` | the console |

uart0 and uart1 run **without DMA** (`/delete-property/ dmas` in
`rk3328-neptune.dtsi`), on 7.3 and 6.18 alike: Neptune OS decision 0009.
PIO is the most-tested 8250_dw path; the 64-byte FIFO takes 2.5 ms to fill
at 250000 baud. The DMA patch OpenNept4une carried is dropped.

## MCUs

| Name | Chip | Link | Firmware |
|---|---|---|---|
| `mcu` | STM32F402RCT6 (built as STM32F401), Elegoo's 32 KiB bootloader, app at 0x08008000 | `/dev/ttyS0`, 250000 | Klipper; flashed from a microSD in the MCU's own slot (`elegoo_k1.bin`), or over the ROM serial bootloader (`neptune-flash-mcu`, patch 0001) |
| `mcu rpi` | the Linux host MCU (`klipper_mcu`, `S55klipper-mcu`) | `/tmp/klipper_host_mcu` | Klipper, built by `neptune4max-mcu-firmware` |
| Eddy (add-on) | BTT Eddy / Eddy Duo, RP2040 over USB | `/dev/serial/by-id/...` | Klipper (`eddy-rp2040.config`) |

The V2.3 "USB-C" Max (from about December 2025) has a toolhead MCU on USB
and switches its 24 V rail from GPIO2_C2; this device doesn't cover it yet.

## Printer

Stock config: `klipper/neptune4max/printer.cfg` (from OpenNept4une's
`printer-confs/n4max` through Neptune OS's defaults).

- Cartesian, 430 x 430 x 505 mm
- TMC2209 over UART (X PB9, Y PD2, Z PC5, E PC4); sensorless X/Y (diag PC0, PB8)
- Probe: Elegoo's inductive probe on `^PA11`, x_offset -24.25, y_offset 20.45
- One `heater_bed` (PB10, thermistor PA0): the Max has no segmented bed in the stock config (the board's second bed output, PC8/PC2, is the Neptune 4 Pro's outer zone)
- Part fan PB7, heatbreak/board fan PC7, beeper PA2, runout switch PA12
- Frame and part lights on the host MCU (`rpi:gpiochip2/gpio2`, `gpio15`)
- ADXL345 headers on the SoC's SPI (`spidev0.0`/`0.1`, `S20neptune-spidev`); no accelerometer is fitted

## Sources

1. The owner's Neptune OS (f40395c): docs/decisions 0003-0012, board/neptune, and what it measured on the printer
2. ZNP-K1 V2.0 pinout: https://github.com/OpenNeptune3D/OpenNept4une/blob/main/pictures/ZNP_K1%20V2.0_001_PIN.png
3. Armbian znp-k1 board config: https://github.com/OpenNeptune3D/Armbian-ZNP-K1-build/blob/main/config/boards/znp-k1.conf
4. OpenNept4une device trees: https://github.com/OpenNeptune3D/OpenNept4une/tree/main/dtb
5. OpenNept4une N4 Max configs: https://github.com/OpenNeptune3D/OpenNept4une/tree/main/printer-confs/n4max
6. OpenNept4une wiki: https://github.com/OpenNeptune3D/OpenNept4une/wiki
7. r6e Neptune 4 hardware notes: https://r6e.dev/neptune_4/hardware.html
