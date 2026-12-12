# Vendored Armbian patches (U-Boot v2026.04, Makerbase MKS-PI)

Copied unchanged from Armbian's build framework, `patch/u-boot/v2026.04/board_mkspi/`
(upstream https://github.com/armbian/build, author Maxim Medvedev, July 2026), taken from
a mirror of Armbian-ZNP-K1-build, branch `armbian-2026`, commit
`9d25ed5c7d2cee234aa54f841eb03ce3f29d10c6`. GPL-2.0+ like U-Boot.

| File | What |
|---|---|
| 01-mkspi-rk3328-add-defconfig.patch | `configs/mkspi-rk3328_defconfig` (based on roc-cc-rk3328) |
| 02-mkspi-rk3328-add-dts.patch | `rk3328-mkspi.dts` (draft, from roc-cc) |
| 03-mkspi-rk3328-add-mkspi-changes.patch | MKS-PI DT: gmac2phy on, gmac2io off, PMIC IRQ, USB/SDIO power pins, UART0 |
| 04-mkspi-rk3328-add-u-boot-dtsi.patch | `rk3328-mkspi-u-boot.dtsi` (DDR3 timing include, SMBIOS) |

Not taken: the other files in `patch/u-boot/v2026.04/` (top-level `general-*`, `rk3288-*`,
`rk3576-*`, `rk3588-*`, UFS, btrfs, `cmd-fileenv`, `1001-fdt_fixup_ethernet-add-logs`) and the
overlay directories `defconfig/`, `dt_uboot/`, `dt_upstream_rockchip/`. None of them touches
code this board's configuration builds (RK3328, no SPL/TPL from U-Boot, no video, no UFS,
no btrfs), and the MKS-PI files above don't need them. Phase 1b's build applied all of them;
this set builds the same U-Boot for this board.

Our own patches are in `../`:
- 0001 gmac2phy (integrated EPHY, RMII) support for RK3328 (decision 0002)
- 0002 optional U-Boot 2022.x `eth1addr` scheme (ethaddr + 0x20), so the Neptune keeps the MAC
  the old Armbian U-Boot gave it
- 0003 DHCP option 66 (TFTP server) as `serverip`
