# Kiln OS: starting our kernel from the stock 5.10 (sourced). The jump is
# chainload.ko's (kernel-ingenic66/chainload). Used by the main OS's
# S00ad5x-kernel and, on the Creator 5, by the recovery OS's
# S00ad5x-recovery-kernel (docs/creator5/recovery-os.md).
#   kiln_mem          the stock command line (stdin) for our kernels
#   chain_krp         kernel_restart_prepare's address (hex, no 0x), or false
#   chain_jump        the jump, once chainload.ko is in with the image:
#                     only returns when it was refused (chainload.ko is
#                     then taken out again)
# Shell and sysfs only; AD5X_SYS overrides /sys and AD5X_PROC /proc (tests).

# kiln_mem: the stock kernel's command line (stdin) for our kernels. They
# get the low 252 MiB, 0x0-0x0fbfffff: stock's mem=236M@0x0 becomes
# mem=252M@0x0, and rmem= (16 MiB at 0x0ec00000 that stock keeps for its
# media drivers, which neither of our kernels has) goes. The RISC-V core's
# 4 MiB at 0x0fc00000 stay reserved in their device trees, which keep their
# crash log (ramoops) at 0x0fbc0000. Everything else stays as it is, byte
# for byte; the stock kernel keeps its own command line. Kiln's U-Boot and
# SPL do the same (u-boot/patches/0031, x2600_args_kiln_low).
kiln_mem() {
	sed 's/^/ /; s/$/ /; s/ rmem=[^ ]*//g; s/ mem=236M@0x0 / mem=252M@0x0 /g; s/^ //; s/ $//'
}

chain_krp() {
	sed -n 's/^\([0-9a-f]*\) T kernel_restart_prepare$/\1/p' "${AD5X_PROC:-/proc}/kallsyms" | grep .
}

# chain_jump [MODULE]: MODULE (default chainload; the bench build of
# U-Boot proper: chainload_uboot) staged already
chain_jump() {
	cj_mod=${1:-chainload}
	# Nothing else runs yet; USB is the only bus master doing DMA
	for x in 13500000.otg 13540000.usb; do
		[ -e "${AD5X_SYS:-/sys}/bus/platform/drivers/dwc2/$x" ] &&
			echo $x > "${AD5X_SYS:-/sys}/bus/platform/drivers/dwc2/unbind"
	done
	for c in "${AD5X_SYS:-/sys}"/devices/system/cpu/cpu[1-9]*/online; do
		[ -f "$c" ] && echo 0 > "$c"
	done
	echo 1 > "${AD5X_SYS:-/sys}/module/$cj_mod/parameters/go"
	# not reached unless the jump was refused
	rmmod $cj_mod 2>/dev/null
	return 1
}
