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
| Wi-Fi | an SDIO module (AP6212 per Neptune OS), off in the device tree: no driver or firmware in the image | Neptune OS |
| USB | one USB 3.0 host (dwc3), USB 2.0 host (EHCI/OHCI), dwc2 OTG | device tree |
| Debug console | `ttyS2` at 1500000 baud on the front USB-C (a CH340C; serial only) | V2.0 pinout, Neptune OS |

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

1. The owner's Neptune OS (neptune-os, f40395c): docs/decisions 0003-0012, board/neptune, and what it measured on the printer
2. ZNP-K1 V2.0 pinout: https://github.com/OpenNeptune3D/OpenNept4une/blob/main/pictures/ZNP_K1%20V2.0_001_PIN.png
3. Armbian znp-k1 board config: https://github.com/OpenNeptune3D/Armbian-ZNP-K1-build/blob/main/config/boards/znp-k1.conf
4. OpenNept4une device trees: https://github.com/OpenNeptune3D/OpenNept4une/tree/main/dtb
5. OpenNept4une N4 Max configs: https://github.com/OpenNeptune3D/OpenNept4une/tree/main/printer-confs/n4max
6. OpenNept4une wiki: https://github.com/OpenNeptune3D/OpenNept4une/wiki
7. r6e Neptune 4 hardware notes: https://r6e.dev/neptune_4/hardware.html
