# Neptune OS boot script: boot.scr on the FAT boot partition (p1).
# Compile: mkimage -C none -A arm64 -T script -d boot.cmd boot.scr
#
# eMMC layout (docs/plan.md): p1 boot (FAT), p2 recovery (FAT: Image,
# uInitrd, dtb/), p3 system_a, p4 system_b (squashfs with /boot/Image and
# /boot/<board>.dtb), p5 data (ext4).
#
# A/B with try-once and fallback. State in neptune/bootstate.txt on p1
# (KEY=VALUE, shared with Linux's neptune-bootstate):
#   SLOT       the slot that boots normally (a or b)
#   TRY        a slot to boot once after an update
#   BOOTCOUNT  boots since Linux last confirmed one (S99neptune-boot-ok)
# Every boot increments BOOTCOUNT here and writes it back (fatwrite).
#   - TRY set and not tried yet       -> boot TRY once
#   - TRY set and already tried       -> clear TRY, boot SLOT again
#   - BOOTCOUNT > BOOTLIMIT           -> boot the recovery (p2), and again
#                                        at every boot until Linux resets it
#                                        (the recovery's neptune-boot-main)
#   - BOOTCOUNT = 99                   -> the recovery on request
#                                        (neptune-boot-recovery), once: the
#                                        count is saved as 0 before it is
#                                        loaded, so the next boot is SLOT
#                                        again whatever the recovery does
# Settings from neptune/neptune.conf (only these names are imported):
#   BOARD       DTB name (default n4plus-n4max-v1.1-2.0; n4-n4pro-v1.1, n4-n4pro-v1.0)
#   KLIPPY_CPU  CPU isolated for klippy (default 3; "none" = no isolation)
#   BOOTLIMIT   failed boots before the recovery (default 3, at most 8)
#   EXTRA_BOOTARGS  appended to the kernel command line

test -n "${devtype}" || setenv devtype mmc
test -n "${devnum}" || setenv devnum 0
setenv nb_disk "${devtype} ${devnum}"

# An older U-Boot in the bootloader area (one without squashfs or setexpr,
# e.g. a first install that keeps the printer's proven bootloader) starts our
# own U-Boot from this partition first (loaded to RAM, nothing is flashed); it
# then runs this script again. Ours sets neptune_conf_vars (uboot/neptune.env).
if test -z "${neptune_conf_vars}" && test "${soc}" = "rk3328"; then
	if load ${nb_disk}:1 0x00800000 neptune/u-boot.bin; then
		echo "Neptune: older U-Boot, starting neptune/u-boot.bin (${filesize} bytes)"
		go 0x00800000
	fi
	echo "Neptune: WARNING older U-Boot and no neptune/u-boot.bin; the boot may fail"
fi
setenv nb_state neptune/bootstate.txt
setenv nb_addr ${scriptaddr}

setenv BOARD; setenv KLIPPY_CPU; setenv BOOTLIMIT; setenv EXTRA_BOOTARGS
if load ${nb_disk}:1 ${nb_addr} neptune/neptune.conf; then
	env import -t ${nb_addr} ${filesize} BOARD KLIPPY_CPU BOOTLIMIT EXTRA_BOOTARGS
fi
test -n "${BOARD}" || setenv BOARD n4plus-n4max-v1.1-2.0
test -n "${KLIPPY_CPU}" || setenv KLIPPY_CPU 3
test -n "${BOOTLIMIT}" || setenv BOOTLIMIT 3
if test ${BOOTLIMIT} -gt 8; then setenv BOOTLIMIT 8; fi

setenv SLOT; setenv TRY; setenv BOOTCOUNT
if load ${nb_disk}:1 ${nb_addr} ${nb_state}; then
	env import -t ${nb_addr} ${filesize} SLOT TRY BOOTCOUNT
fi
if test "${SLOT}" != "b"; then setenv SLOT a; fi
test -n "${BOOTCOUNT}" || setenv BOOTCOUNT 0
# The recovery on request: 99 is a count no failed boot reaches (the limit
# is at most 8). A boot script from before this (v1.3.0-rc4 and older)
# reads 99 as "above the limit" and leaves it; the recovery then resets it
# itself at its start (S01neptune).
setenv nb_once
# What the recovery is told (neptune.bootcount=): 99 on request
setenv nb_count
if test "${BOOTCOUNT}" = "99"; then
	setenv nb_once 1
	setenv nb_count 99
	setenv BOOTCOUNT 0
else
	# Counted in hex by setexpr; kept at or below 9 so hex = decimal
	if test ${BOOTCOUNT} -le ${BOOTLIMIT}; then setexpr BOOTCOUNT ${BOOTCOUNT} + 1; fi
	setenv nb_count ${BOOTCOUNT}
fi

setenv nb_slot ${SLOT}
# (on request: a TRY is left for the boot after the recovery)
if test -n "${TRY}" && test -z "${nb_once}"; then
	if test ${BOOTCOUNT} -le 1; then
		echo "Neptune: trying slot ${TRY} once (after an update)"
		setenv nb_slot ${TRY}
	else
		echo "Neptune: slot ${TRY} did not confirm its boot, back to slot ${SLOT}"
		setenv TRY
		setenv BOOTCOUNT 1
	fi
fi

# Save the state before booting anything (fatwrite overwrites the file;
# env export counts the trailing NUL in filesize, which stays out of the file)
env export -t ${nb_addr} BOOTCOUNT SLOT TRY
setexpr nb_size ${filesize} - 1
if fatwrite ${nb_disk}:1 ${nb_addr} ${nb_state} ${nb_size}; then
	echo "Neptune: SLOT=${SLOT} TRY=${TRY} BOOTCOUNT=${BOOTCOUNT} (limit ${BOOTLIMIT})"
else
	echo "Neptune: WARNING could not write ${nb_state}"
fi

setenv nb_isol
if test "${KLIPPY_CPU}" != "none"; then
	setenv nb_isol "isolcpus=${KLIPPY_CPU} nohz_full=${KLIPPY_CPU} rcu_nocbs=${KLIPPY_CPU}"
fi
setenv nb_console "console=ttyS2,1500000 earlycon"

# DTB: /boot/<BOARD>.dtb of the slot (dtb/<BOARD>.dtb on the recovery).
# BOARD=qemu (tools/qemu-image-test.sh) keeps the DT QEMU passed to U-Boot.
setenv nb_fdt ${fdt_addr_r}
if test "${BOARD}" = "qemu"; then
	setenv nb_fdt ${fdtcontroladdr}
	setenv nb_load_slot_fdt 'test 1 = 1'
	setenv nb_load_rec_fdt 'test 1 = 1'
else
	setenv nb_load_slot_fdt 'load ${nb_disk}:${nb_part} ${fdt_addr_r} /boot/${BOARD}.dtb'
	setenv nb_load_rec_fdt 'load ${nb_disk}:2 ${fdt_addr_r} dtb/${BOARD}.dtb'
fi

# boot_slot a|b: returns only when the slot could not be loaded
setenv boot_slot 'if test "${nb_try}" = "b"; then setenv nb_part 4; else setenv nb_part 3; fi; echo "Neptune: booting slot ${nb_try} (${nb_disk}:${nb_part}, board ${BOARD})"; if part uuid ${nb_disk}:${nb_part} nb_uuid && load ${nb_disk}:${nb_part} ${kernel_addr_r} /boot/Image && run nb_load_slot_fdt; then setenv bootargs "${nb_console} root=PARTUUID=${nb_uuid} rootfstype=squashfs ro rootwait init=/sbin/neptune-preinit panic=10 net.ifnames=0 neptune.slot=${nb_try} ${nb_isol} ${EXTRA_BOOTARGS}"; booti ${kernel_addr_r} - ${nb_fdt}; fi; echo "Neptune: slot ${nb_try} could not be loaded"'

setenv boot_recovery 'echo "Neptune: booting the recovery (${nb_disk}:2)"; if load ${nb_disk}:2 ${kernel_addr_r} Image && load ${nb_disk}:2 ${ramdisk_addr_r} uInitrd && run nb_load_rec_fdt; then setenv bootargs "${nb_console} loglevel=6 panic=10 net.ifnames=0 neptune.recovery=1 neptune.bootcount=${nb_count} ${EXTRA_BOOTARGS}"; booti ${kernel_addr_r} ${ramdisk_addr_r} ${nb_fdt}; fi; echo "Neptune: the recovery could not be loaded"'

if test -n "${nb_once}"; then
	echo "Neptune: the recovery on request, once (the next boot is slot ${SLOT} again)"
	run boot_recovery
	echo "Neptune: no recovery to start, slot ${SLOT} instead"
fi
if test ${BOOTCOUNT} -gt ${BOOTLIMIT}; then
	echo "Neptune: ${BOOTCOUNT} boots without confirmation (limit ${BOOTLIMIT}): recovery"
	run boot_recovery
else
	setenv nb_try ${nb_slot}
	run boot_slot
	if test "${nb_slot}" != "${SLOT}"; then
		setenv nb_try ${SLOT}
		run boot_slot
	fi
	run boot_recovery
fi
echo "Neptune: nothing bootable; network rescue: run neptune_net"
