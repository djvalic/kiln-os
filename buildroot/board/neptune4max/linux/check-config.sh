#!/bin/sh
# Kiln OS, Elegoo Neptune 4 Max (from the owner's Neptune OS,
# board/neptune/linux/check-config.sh; PREEMPT_RT in place of PREEMPT).
# Fail the build if the final kernel .config lacks an option this board needs.
# Upstream renames (MFD_RK808 -> MFD_RK8XX_I2C in 6.5) silently drop options
# from a defconfig; this list catches that. Usage: check-config.sh <.config>
# Each line: SYMBOL=value, SYMBOL=value|value (any of them: an option whose
# type changed between 6.18 and 7.3), or "!SYMBOL" for an option that must
# be off.
cfg=${1:?usage: check-config.sh .config}
fail=0
while read -r want; do
	case "$want" in ''|\#*) continue ;; esac
	case "$want" in
	!*)	sym=${want#!}
		if grep -q "^CONFIG_$sym=[ym]" "$cfg"; then echo "kernel config: CONFIG_$sym must be off" >&2; fail=1; fi ;;
	*\|*)	sym=${want%%=*}; ok=
		for v in $(echo "${want#*=}" | tr '|' ' '); do
			grep -qx "CONFIG_$sym=$v" "$cfg" && ok=1
		done
		[ -n "$ok" ] || { echo "kernel config: CONFIG_$want missing (have: $(grep "^CONFIG_$sym=" "$cfg" || echo unset))" >&2; fail=1; } ;;
	*)	grep -qx "CONFIG_$want" "$cfg" || { echo "kernel config: CONFIG_$want missing (have: $(grep "^CONFIG_${want%%=*}=" "$cfg" || echo unset))" >&2; fail=1; } ;;
	esac
done <<'LIST'
# SoC, PMIC (eMMC supplies), eMMC
ARCH_ROCKCHIP=y
CLK_RK3328=y
MFD_RK8XX_I2C=y
REGULATOR_RK808=y
COMMON_CLK_RK808=y
RTC_DRV_RK808=y
I2C_RK3X=y
MMC_DW_ROCKCHIP=y
ROCKCHIP_IODOMAIN=y
ROCKCHIP_PM_DOMAINS=y
NVMEM_ROCKCHIP_EFUSE=y
# Ethernet (gmac2phy, integrated EPHY)
DWMAC_ROCKCHIP=y
ROCKCHIP_PHY=y
# Wi-Fi (AP6212 on SDIO; linux/wifi.config), its firmware in the image
CFG80211=y
BRCMFMAC=y
BRCMFMAC_SDIO=y
PWRSEQ_SIMPLE=y
EXTRA_FIRMWARE="brcm/brcmfmac43430-sdio.bin brcm/brcmfmac43430-sdio.AP6212.txt brcm/brcmfmac43430-sdio.clm_blob regulatory.db regulatory.db.p7s"
# MCU UART + console (PIO: the UARTs have no dmas in the DTS, 0009)
SERIAL_8250_DW=y
SERIAL_8250_CONSOLE=y
# Klipper's host MCU: GPIO lines through the v1 uAPI (off by default on 7.3)
GPIO_CDEV=y
GPIO_CDEV_V1=y
# SPI (ADXL), USB MCUs
SPI_ROCKCHIP=y
SPI_SPIDEV=y
USB_DWC3=y
USB_XHCI_PLATFORM=y
USB_EHCI_HCD_PLATFORM=y
USB_OHCI_HCD_PLATFORM=y
PHY_ROCKCHIP_INNO_USB2=y
USB_ACM=y
USB_SERIAL_CH341=y
# Filesystems the images use
EXT4_FS=y
VFAT_FS=y
NLS_CODEPAGE_437=y
NLS_ISO8859_1=y
SQUASHFS=y
SQUASHFS_ZSTD=y
OVERLAY_FS=y
BLK_DEV_INITRD=y
RD_ZSTD=y
DEVTMPFS_MOUNT=y
# cpufreq/thermal
CPUFREQ_DT=y
ROCKCHIP_THERMAL=y
# Hardware watchdog and reset cause (docs/decisions/0008-hardware-watchdog.md)
WATCHDOG=y
DW_WATCHDOG=y
WATCHDOG_SYSFS=y
!WATCHDOG_NOWAYOUT
DEVMEM=y
!IO_STRICT_DEVMEM
# Tuning (docs/tuning/rk3328-backlog.md)
HZ_1000=y
PREEMPT_RT=y
NO_HZ_FULL=y
RCU_NOCB_CPU=y
CPU_FREQ_DEFAULT_GOV_PERFORMANCE=y
CRYPTO_AES_ARM64_CE_BLK=y
CRYPTO_GHASH_ARM64_CE=y
!PM_DEVFREQ
!MODULES
CPU_IDLE_GOV_MENU=y
USB_AUTOSUSPEND_DELAY=-1
# Reliability (docs/decisions/0009-kernel-reliability.md)
PANIC_ON_OOPS=y
SOFTLOCKUP_DETECTOR=y
BOOTPARAM_SOFTLOCKUP_PANIC=y|1
HARDLOCKUP_DETECTOR_BUDDY=y
BOOTPARAM_HARDLOCKUP_PANIC=y
DETECT_HUNG_TASK=y
!BOOTPARAM_HUNG_TASK_PANIC
PSTORE_RAM=y
PSTORE_CONSOLE=y
PSI=y
LIST
[ $fail = 0 ] && echo "kernel config: all required options set ($cfg)"
exit $fail
