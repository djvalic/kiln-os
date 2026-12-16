#!/bin/bash
# Kiln OS, Neptune 4 Max (from the owner's Neptune OS, tools/qemu-image-test.sh).
# QEMU test of the whole eMMC image: U-Boot (qemu_arm64 build with the same
# boot script features) -> boot.scr A/B logic -> the real kernel and squashfs
# system from slot A/B -> preinit (data grow) -> Kiln's start scripts -> SSH
# -> the boot notes' way to Fluidd;
# then an update-style slot switch confirmed by the printer stack, a try that
# never confirms and falls back, and the recovery after BOOTLIMIT
# unconfirmed boots (from a recovery written by neptune-update --recovery).
# The recovery that travels with the system image: carried in the image,
# nothing written while p2 holds it, written by neptune-recovery-update when
# p2 holds another one (the kernel's FAT driver and fat-swap on a real
# partition), refused in a slot that is tried. The way back: a fallback
# stays in the recovery over a reboot until neptune-boot-main; the recovery
# on request (Moonraker's boot_recovery, the agent's device mode) is
# started once and the reboot after it is the slot again.
#
#   buildroot/board/neptune4max/test/qemu-image-test.sh [OUT_DIR]
#     (default: buildroot/output-neptune4max-image/out, from build.sh)
# Needs: qemu-system-aarch64, mtools, ssh-keygen, zstd. Runs as a normal user.
set -uo pipefail
BR=$(cd "$(dirname "$0")/../../.." && pwd)
OUT=${1:-${NEPTUNE_OUT_DIR:-$BR/output-neptune4max-image/out}}
WORK=${NEPTUNE_TEST_DIR:-$BR/output-neptune4max-image/qemu-image-test}
PORT=${NEPTUNE_TEST_PORT:-2223}
UBOOT=$OUT/bootloader/test/u-boot-qemu.bin
PASS=0 FAIL=0 QPID=
ok() { echo "PASS: $*"; PASS=$((PASS + 1)); }
bad() { echo "FAIL: $*"; FAIL=$((FAIL + 1)); }
check() { local d=$1; shift; if "$@"; then ok "$d"; else bad "$d"; fi; }
cleanup() { [ -n "$QPID" ] && kill "$QPID" 2>/dev/null; }
trap cleanup EXIT
rm -rf "$WORK"; mkdir -p "$WORK"; cd "$WORK" || exit 1

SSH=(ssh -p "$PORT" -i "$WORK/key" -o BatchMode=yes -o StrictHostKeyChecking=no
	-o UserKnownHostsFile="$WORK/known_hosts" -o LogLevel=ERROR -o ConnectTimeout=5 root@127.0.0.1)
r() { "${SSH[@]}" "$@" 2>/dev/null; }
# The recovery answers on the same port with its own host key
RSSH=(ssh -p "$PORT" -i "$WORK/key" -o BatchMode=yes -o StrictHostKeyChecking=no
	-o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 root@127.0.0.1)
rr() { "${RSSH[@]}" "$@" 2>/dev/null; }
wait_rssh() { local i=0; while [ $i -lt 300 ]; do rr 'test -f /etc/neptune-release' && return 0; sleep 3; i=$((i + 3)); done; return 1; }
# neptune-recovery-update's answers once no write runs (S99 starts one check)
# shellcheck disable=SC2016 # $i is the printer's shell's
rec_idle() { r 'i=0; while neptune-recovery-update busy && [ $i -lt 60 ]; do sleep 2; i=$((i + 2)); done'; }
wait_ssh() { local i=0; while [ $i -lt 300 ]; do r true && return 0; sleep 3; i=$((i + 3)); done; return 1; }
wait_log() { local i=0; while [ $i -lt "$2" ]; do grep -aq "$1" serial.log && return 0; sleep 1; i=$((i + 1)); done; return 1; }
reboot_vm() { r 'reboot' ; sleep 5; }
# S98printer-health / S99neptune-boot-ok run after sshd starts: wait for the
# confirmation (after an update S98 waits for Moonraker and klippy, slow in TCG)
wait_state() { local i=0; while [ $i -lt 300 ]; do r 'neptune-bootstate show' | tr '\n' ' ' | grep -q "$1" && return 0; sleep 2; i=$((i + 2)); done; return 1; }

echo "=== image"
zstd -dc "$OUT/neptune4max-emmc.img.zst" > emmc.img || exit 1
ls -l emmc.img
truncate -s 2G emmc.img     # room for the data partition to grow into
ssh-keygen -q -t ed25519 -N '' -f key
cp key.pub authorized_keys
# WIFI_*: a network from the boot partition (S39neptune-wifi; QEMU has no
# Wi-Fi device: saved, the connection made, the password out of the file)
# neptune.emmc: the recovery finds the disk (no MMC card type on virtio);
# the main system takes its disk from its root partition
printf 'BOARD=qemu\nEXTRA_BOOTARGS=console=ttyAMA0 neptune.emmc=/dev/vda\nKLIPPY_CPU=3\nWIFI_SSID=Kiln test net\nWIFI_PSK=qemu-pass word#1\nWIFI_COUNTRY=DE\nBOOTLIMIT=3\nHOSTNAME=neptune-qemu\n' > neptune.conf
P1=emmc.img@@16M
mcopy -o -i "$P1" authorized_keys neptune.conf ::/neptune/
mdir -i "$P1" ::/neptune
# A first install copies the mainboard's firmware from p1 to a microSD card
# (docs/neptune4max/install.md)
check "p1 carries the mainboard firmware for a microSD card (mcu-firmware/)" bash -c "l=\$(mdir -b -i '$P1' ::/mcu-firmware) && for f in elegoo_k1.bin X_4.bin README.txt; do printf '%s\n' \"\$l\" | grep -qx \"::/mcu-firmware/\$f\" || exit 1; done"
mcopy -o -i "$P1" ::/mcu-firmware/elegoo_k1.bin ::/mcu-firmware/X_4.bin .

echo "=== boot 1: slot A, first boot"
setsid qemu-system-aarch64 -M virt -cpu cortex-a53 -smp 4 -m 1024 -bios "$UBOOT" \
	-drive if=none,file=emmc.img,format=raw,id=d -device virtio-blk-device,drive=d \
	-netdev "user,id=n0,hostfwd=tcp:127.0.0.1:$PORT-:22" -device virtio-net-device,netdev=n0 \
	-display none -monitor none -serial file:serial.log &
QPID=$!
check "U-Boot ran boot.scr (slot a)" wait_log "Neptune: booting slot a" 180
check "ssh with the key from neptune/authorized_keys" wait_ssh
r 'cat /etc/kiln-version; cat /proc/cmdline; mount | grep -E " / | /data | /etc "; df -h /data | tail -1; cat /run/neptune/klippy-cpu; neptune-bootstate show'
check "root is squashfs" bash -c "${SSH[*]} 'mount' 2>/dev/null | grep -q ' / type squashfs'"
check "/data is ext4" bash -c "${SSH[*]} 'mount' 2>/dev/null | grep -q ' /data type ext4'"
check "/etc is the image's (no overlay)" bash -c "! ${SSH[*]} 'mount' 2>/dev/null | grep -q ' /etc type overlay'"
check "Kiln OS image (VERSION_CODENAME Neptune4Max)" bash -c "${SSH[*]} cat /usr/lib/os-release 2>/dev/null | grep -q 'VERSION_CODENAME=\"Neptune4Max\"'"
check "PREEMPT_RT kernel" bash -c "${SSH[*]} uname -v 2>/dev/null | grep -q PREEMPT_RT"
check "/data/ad5x/printer_data links to /data/printer_data" test "$(r readlink -f /data/ad5x/printer_data)" = /data/printer_data
check "printer_data owned by klipper, uid 1000" test "$(r "ls -ldn /data/printer_data | awk '{print \$3}'")" = 1000
check "klipper is uid 1000" test "$(r 'id -u klipper')" = 1000
# 2026-12-13: an earlier build's file left in the image (refresh-packages.sh)
check "no AD5X first-boot printer.cfg in the image (the Neptune's is in /usr/share/kiln/defaults)" test "$(r 'ls /usr/share/ad5x/defaults/printer.cfg 2>/dev/null; ls /usr/share/kiln/defaults/neptune4max/printer.cfg')" = /usr/share/kiln/defaults/neptune4max/printer.cfg
# QEMU's virt machine has no watchdog: the preinit runs a feeder only when
# /dev/watchdog0 exists; S05ad5x-watchdog never starts one here
check "watchdog: the preinit's feeder only, S05ad5x-watchdog stepped aside" test "$(r 'n=$(pidof watchdog | wc -w); [ -e /run/ad5x-watchdog.pid ] && n=x; [ -e /dev/watchdog0 ] && echo "$n" || echo "$((n + 1))"')" = 1
check "S04ad5x-memory left /tmp alone (no 24M cap)" bash -c "! ${SSH[*]} 'grep \" /tmp tmpfs.*size=24576k\" /proc/mounts' 2>/dev/null"
check "SSH refuses passwords (dropbear -s -g)" bash -c "${SSH[*]} 'cat /proc/\$(pidof dropbear | cut -d\" \" -f1)/cmdline' 2>/dev/null | tr '\\0' ' ' | grep -q -- '-s -g'"
check "data partition grown to the end of the 2 GiB disk (> 700 MiB)" test "$(r "df -k /data | awk 'NR==2{print \$2}'")" -gt 700000
# The image is smaller than any module: the GPT's backup copy is moved to
# the disk's end before the data partition grows (neptune-preinit)
check "GPT whole after the grow (its backup copy at the disk's end)" bash -c "${SSH[*]} 'sfdisk --verify \$(cat /run/neptune/emmc)' 2>&1 | grep -q 'No errors detected'"
check "p1's mainboard firmware is the system's own, under both names" test "$(sha256sum < elegoo_k1.bin)$(sha256sum < X_4.bin)" = "$(r 'sha256sum < /usr/share/neptune/firmware/stm32f401/klipper.bin; sha256sum < /usr/share/neptune/firmware/stm32f401/klipper.bin' | tr -d '\n')"
check "isolcpus=3 on the command line" bash -c "${SSH[*]} cat /proc/cmdline 2>/dev/null | grep -q 'isolcpus=3'"
check "klippy CPU file" test "$(r cat /run/neptune/klippy-cpu)" = 3
check "hostname from neptune.conf" test "$(r hostname)" = neptune-qemu
# Wi-Fi from neptune.conf (docs/neptune4max/wifi.md)
# Modes by ls -ln: the image's BusyBox stat has no -c (no
# FEATURE_STAT_FORMAT; nothing on the printer needs it)
check "Wi-Fi: the network from neptune.conf is saved (0600)" test "$(r 'grep -c "psk=\"qemu-pass word#1\"" /data/ad5x/wpa_supplicant.conf; ls -ln /data/ad5x/wpa_supplicant.conf | cut -c1-10' | tr '\n' ' ')" = "1 -rw------- "
check "Wi-Fi: NetworkManager's connection for it" r 'grep -q "^ssid=75;105;108;110;32;116;101;115;116;32;110;101;116;$" /run/ad5x-network/connections/kiln-wifi-1.nmconnection'
check "Wi-Fi: NetworkManager has the connection, with the password as written" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 90 ]; do nmcli -s -g 802-11-wireless-security.psk connection show \"Kiln test net\" 2>/dev/null | grep -qx \"qemu-pass word#1\" && exit 0; sleep 3; i=\$((i+3)); done; exit 1' 2>/dev/null"
check "Wi-Fi: the password is out of neptune.conf on the boot partition, the other lines kept" test "$(r 'mkdir -p /tmp/p1 && mount -t vfat -o ro $(cat /run/neptune/bootpart) /tmp/p1 && { grep -c "qemu-pass" /tmp/p1/neptune/neptune.conf; grep -cx "WIFI_PSK=" /tmp/p1/neptune/neptune.conf; grep -cx "#WIFI_SSID=Kiln test net" /tmp/p1/neptune/neptune.conf; grep -cxE "BOARD=qemu|KLIPPY_CPU=3|WIFI_COUNTRY=DE|BOOTLIMIT=3|HOSTNAME=neptune-qemu|EXTRA_BOOTARGS=console=ttyAMA0 neptune.emmc=/dev/vda" /tmp/p1/neptune/neptune.conf; umount /tmp/p1; }' | tr '\n' ' ')" = "0 1 1 6 "
check "Wi-Fi: the password is in no log and not in the preinit's copy" test "$(r 'grep -rl "qemu-pass" /data/printer_data/logs /run/neptune /var/log 2>/dev/null | wc -l')" = 0
check "Wi-Fi: the preinit's copy of neptune.conf is root's alone (600)" test "$(r 'ls -ln /run/neptune/boot/neptune.conf' | awk '{print $1, $3}')" = "-rw------- 0"
check "Wi-Fi: wifi-setup.log says what was done" r 'grep -q "Wi-Fi network \"Kiln test net\" (with a password)" /data/printer_data/logs/wifi-setup.log && grep -q "the password is out of neptune/neptune.conf" /data/printer_data/logs/wifi-setup.log'
check "Wi-Fi: the password is not on the serial console" bash -c "! grep -aq 'qemu-pass' serial.log"
check "Wi-Fi: country DE from WIFI_COUNTRY" bash -c "${SSH[*]} 'iw reg get' 2>/dev/null | grep -q '^country DE'"
check "governor performance" bash -c "${SSH[*]} cat /sys/devices/system/cpu/cpufreq/policy0/scaling_governor 2>/dev/null | grep -q performance || ! ${SSH[*]} test -e /sys/devices/system/cpu/cpufreq/policy0"
check "boot confirmed (BOOTCOUNT=0, SLOT=a)" wait_state 'SLOT=a TRY= BOOTCOUNT=0 RUNNING=a'
check "klippy started without klipper.enable (klipper-on)" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 120 ]; do kill -0 \$(cat /var/run/klipper.pid) 2>/dev/null && exit 0; sleep 2; i=\$((i+2)); done; exit 1' 2>/dev/null"
check "klippy pinned to CPU 3" bash -c "${SSH[*]} 'taskset -p \$(cat /var/run/klipper.pid)' 2>/dev/null | grep -q 'mask: 8\$'"
# The boot notes (board-notes, docs/neptune4max/install.md "What the
# printer tells you"). klippy stops on a config error here (QEMU has no
# thermal zone) before it tries the mainboard, so no note is due; the way
# from a note's file to Fluidd's bell (Moonraker's kiln_os, every 20 s) is
# tried with a note written by hand
wait_ann() { local i=0; while [ $i -lt 90 ]; do r 'wget -qO- http://127.0.0.1:7125/server/announcements/list' | grep -q "\"title\":\"QEMU trial note\",.*\"feed\":\"kiln_device\""; [ $? = "$1" ] && return 0; sleep 5; i=$((i + 5)); done; return 1; }
check "the console says which printer the image is for" wait_log "kiln: Kiln OS for the Elegoo Neptune 4 Max with the ribbon-cable print head" 120
check "a config error is no reason for a boot note" test "$(r 'sleep 30; ls /run/kiln/notices | wc -l')" = 0
r 'printf "%s" "{\"title\": \"QEMU trial note\", \"text\": \"Written by the test.\", \"url\": \"\"}" > /run/kiln/notices/trial.json'
check "a note's file becomes a Moonraker announcement (Fluidd's bell)" wait_ann 0
r 'rm /run/kiln/notices/trial.json'
check "the file gone: the announcement too" wait_ann 1
# The TJC screen service (S71neptune-display; no screen in QEMU, so only
# that it starts as klipper, from its marker, with the default settings)
check "screen marker /usr/lib/kiln/device/tjc-display" r 'test -e /usr/lib/kiln/device/tjc-display'
check "display_connector.cfg made from the image's default, owned by klipper" bash -c "${SSH[*]} 'grep -q \"^display_type = elegoo\" /data/printer_data/config/display_connector.cfg && ls -ln /data/printer_data/config/display_connector.cfg' 2>/dev/null | awk '{print \$3}' | grep -qx 1000"
# Without a screen display_connector exits (nextion: "No baud rate
# suited") and its supervisor starts it again, 2 s doubling to 60 s, so a
# screen that answers later is found. It runs as "-m display", or inside
# Kiln's kiln_screen.firmware (or .mirror) wrapper when that is there.
check "display_connector's supervisor runs" r 'start-stop-daemon -K -t -q -p /run/display.sup.pid'
check "display_connector runs as klipper (supervised)" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 120 ]; do ps w | grep -v grep | grep -qE \" klipper .*python3 -m (display|kiln_screen[.](firmware|mirror))\$\" && exit 0; sleep 2; i=\$((i+2)); done; exit 1' 2>/dev/null"
check "display_connector started again by its supervisor after it exits (no screen)" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 150 ]; do grep -q \"^=== display exited (status .*), restarting in \" /data/printer_data/logs/display-stdout.log && exit 0; sleep 3; i=\$((i+3)); done; exit 1' 2>/dev/null"
check "neptune-service knows display" bash -c "${SSH[*]} neptune-service status display 2>/dev/null | grep -q '^display '"
r 'tail -n 5 /data/printer_data/logs/display-stdout.log'
# The camera feature found at start (S60neptune-features; QEMU has no
# camera): answered false before Klipper and Moonraker, and kiln_os has it
# as found, not pending
check "features found at start: camera and probe.eddy false without them (device-features.json)" test "$(r cat /run/kiln/device-features.json)" = '{"camera": false, "probe.eddy": false}'
check "the udev rule for the camera feature is in the image" r 'test -f /etc/udev/rules.d/63-kiln-camera-feature.rules'
kiln_camera() {	# kiln_os's camera: "False []" when found absent, not pending
	local i=0 got
	while [ $i -lt 180 ]; do
		got=$(r 'wget -q -O - http://127.0.0.1:7125/machine/kiln_os/info' |
			python3 -c 'import json, sys; d = json.load(sys.stdin)["result"]["device"]; print(d["features"]["camera"], d["pending"])' 2>/dev/null)
		[ -n "$got" ] && { echo "$got"; return; }
		sleep 3; i=$((i + 3))
	done
}
check "kiln_os: camera false and not pending" test "$(kiln_camera)" = "False []"
# Kiln's plugin manager (klipper/common/kiln.cfg, included by the default
# printer.cfg): in the image, included, and read by klippy (its config
# dump in klippy.log). Whether LIST_PLUGINS runs is not checked here: in
# QEMU klippy stops at [temperature_sensor RockchipHost] (no thermal zone),
# before it loads [kiln_plugins]; tools/test_plugin_clash.py loads this
# config with Klipper and checks the commands.
check "Kiln's core /usr/share/kiln/klipper/kiln.cfg in the image" r 'grep -q "^\[kiln_plugins\]" /usr/share/kiln/klipper/kiln.cfg'
check "the first-boot printer.cfg includes kiln.cfg" r 'grep -qx "\[include /usr/share/kiln/klipper/kiln.cfg\]" /data/printer_data/config/printer.cfg'
check "klippy read [kiln_plugins] (klippy.log config dump)" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 120 ]; do grep -q \"^\\[kiln_plugins\\]\" /data/printer_data/logs/klippy.log && exit 0; sleep 2; i=\$((i+2)); done; exit 1' 2>/dev/null"
# The root agent's device mode (docs/neptune4max/updates.md): its marker
# and installer in the image, the loop running, klipper's request folder;
# Kiln OS updates off (no switch): no Kiln OS entry in Moonraker
check "root agent: marker and installer in the image" r 'test -e /usr/lib/kiln/device/root-agent && test -x /usr/lib/kiln/device/os-update'
check "root agent: the device mode's loop runs" bash -c "${SSH[*]} 'ps w | grep -v grep | grep -q \"S68ad5x-update-agent run\"' 2>/dev/null"
check "root agent: /data/ad5x/kiln-update is klipper's" test "$(r "ls -ldn /data/ad5x/kiln-update | awk '{print \$3}'")" = 1000
check "Kiln OS updates off by default: no Kiln OS entry" bash -c "! ${SSH[*]} 'wget -q -O - http://127.0.0.1:7125/machine/update/status' 2>/dev/null | grep -q '\"Kiln OS\"'"
# The recovery travels with the system image (docs/neptune4max/updates.md,
# "The recovery"): carried, and on a fresh image p2 holds the same one
check "the system image fits a slot (512 MiB)" test "$(stat -c %s "$OUT/neptune4max-system.squashfs")" -le $((512 * 1024 * 1024))
check "the image carries a recovery, whole (its SHA256SUMS)" r 'cd /usr/share/kiln/recovery && sha256sum -c SHA256SUMS >/dev/null'
rec_idle
check "p2 holds the carried recovery: nothing to write" r 'neptune-recovery-update check'
check "neptune-recovery-update status" bash -c "${SSH[*]} neptune-recovery-update status 2>/dev/null | grep -q '^partition: the same'"
check "no recovery write was logged on the first boot" r 'test ! -e /data/neptune/recovery-update.log'
check "boot-recovery: the device mode's hook and root's command" r 'test -x /usr/lib/kiln/device/boot-recovery && test -x /usr/bin/neptune-boot-recovery'
check "kiln_os offers boot_recovery" bash -c "${SSH[*]} 'wget -q -O - http://127.0.0.1:7125/machine/kiln_os/info' 2>/dev/null | grep -q '\"boot_recovery\"'"
r 'echo "# kept by the update" >> /data/printer_data/config/display_connector.cfg'
r 'echo x > /data/printer_data/config/test.cfg'

echo "=== boot 2: update-style switch to slot B (neptune-bootstate try b)"
r 'neptune-bootstate try b'
reboot_vm
check "U-Boot tried slot b once" wait_log "trying slot b once" 180
check "ssh after the switch" wait_ssh
check "Wi-Fi: the next start saves nothing again (one network, only the country in wifi-setup.log)" test "$(r 'grep -c "network={" /data/ad5x/wpa_supplicant.conf; grep -c "Wi-Fi network" /data/printer_data/logs/wifi-setup.log; grep -c "country DE set" /data/printer_data/logs/wifi-setup.log' | tr '\n' ' ')" = "1 0 1 "
check "running slot b" bash -c "${SSH[*]} cat /proc/cmdline 2>/dev/null | grep -q 'neptune.slot=b'"
check "slot b confirmed and now default" wait_state 'SLOT=b TRY= BOOTCOUNT=0 RUNNING=b'
r 'grep health /data/neptune/boot.log | tail -2; logread 2>/dev/null | grep neptune-health | tail -3'
if r 'test -x /usr/libexec/kiln/printer-health'; then
	check "printer stack confirmed the update (S98printer-health)" bash -c "${SSH[*]} grep -q 'health: slot b confirmed' /data/neptune/boot.log 2>/dev/null"
	check "Moonraker answers through nginx (port 80)" bash -c "${SSH[*]} 'wget -q -O - http://127.0.0.1/server/info' 2>/dev/null | grep -q klippy_state"
fi
check "printer_data kept" test "$(r cat /data/printer_data/config/test.cfg)" = x
check "an existing display_connector.cfg is kept as it is" r 'grep -q "^# kept by the update" /data/printer_data/config/display_connector.cfg'

echo "=== recovery update (neptune-update --recovery) from slot b"
# The recovery written here is the one boot 3 ends in
REC_SHA=$(sha256sum < "$OUT/neptune4max-recovery.vfat" | cut -d' ' -f1)
"${SSH[@]}" 'cat > /data/rec.vfat' < "$OUT/neptune4max-recovery.vfat" 2>/dev/null
"${SSH[@]}" 'head -c 1048576 /data/rec.vfat > /data/rec-short.vfat' 2>/dev/null
BS_BEFORE=$(r 'neptune-bootstate show')
check "--recovery refuses an image of the wrong size" bash -c "! ${SSH[*]} neptune-update --recovery /data/rec-short.vfat 2>/dev/null"
check "--recovery refuses a wrong sha256" bash -c "! ${SSH[*]} neptune-update --recovery /data/rec.vfat 0000 2>/dev/null"
r 'dd if=/dev/zero of=/dev/vda2 bs=1M count=1 conv=fsync status=none'
check "--recovery writes and verifies the recovery" bash -c "${SSH[*]} neptune-update --recovery /data/rec.vfat $REC_SHA 2>/dev/null | grep -q 'recovery written and verified'"
check "recovery partition holds the image" test "$(r "head -c 134217728 /dev/vda2 | sha256sum | cut -d' ' -f1")" = "$REC_SHA"
check "--recovery leaves the boot state as it was" test "$(r 'neptune-bootstate show')" = "$BS_BEFORE"
r 'rm -f /data/rec.vfat /data/rec-short.vfat'

echo "=== the recovery travels with Kiln OS (neptune-recovery-update) from slot b"
rec_idle
check "after --recovery with this build's image: p2 holds the carried recovery" r 'neptune-recovery-update check'
# another recovery on p2: an older release file and an initramfs that is none
r 'mkdir -p /tmp/p2 && mount -t vfat /dev/vda2 /tmp/p2 && echo "VERSION=v0.0.1-old" > /tmp/p2/neptune-release && head -c 2000000 /dev/urandom > /tmp/p2/uInitrd && sync && umount /tmp/p2'
check "check sees another recovery" bash -c "! ${SSH[*]} neptune-recovery-update check 2>/dev/null"
check "present: p2 holds no whole recovery now" bash -c "! ${SSH[*]} neptune-recovery-update present 2>/dev/null"
check "neptune-boot-recovery refuses without a whole recovery (exit 3)" test "$(r 'neptune-boot-recovery --no-reboot >/dev/null 2>&1; echo $?')" = 3
check "the boot state is as it was" test "$(r 'neptune-bootstate show')" = "$BS_BEFORE"
check "auto (S99neptune-recovery-update's) writes the carried recovery" r 'neptune-recovery-update auto'
check "p2 holds the carried recovery, read back" r 'neptune-recovery-update check'
check "present: a whole recovery again" r 'neptune-recovery-update present'
check "the write is logged (versions, OK)" r 'grep -q "recovery v0.0.1-old -> " /data/neptune/recovery-update.log && grep -q "OK: recovery " /data/neptune/recovery-update.log'
check "no KILNNEW files left on p2" test "$(r 'mount -t vfat -o ro /dev/vda2 /tmp/p2 && ls /tmp/p2 | grep -ci kilnnew; umount /tmp/p2')" = 0
check "p2 is a clean FAT file system (fsck.fat -n)" r 'fsck.fat -n /dev/vda2 >/dev/null'
check "U-Boot's names are there: Image, uInitrd, dtb/" test "$(r 'mount -t vfat -o ro /dev/vda2 /tmp/p2 && ls /tmp/p2 | sort | tr "\n" " "; umount /tmp/p2')" = "Image dtb neptune-release uInitrd "
check "a second auto writes nothing" bash -c "${SSH[*]} neptune-recovery-update auto 2>/dev/null | grep -q \"holds this image's recovery\""
check "off with /data/ad5x/recovery-update.disable" bash -c "${SSH[*]} 'touch /data/ad5x/recovery-update.disable; neptune-recovery-update auto; rm /data/ad5x/recovery-update.disable' 2>/dev/null | grep -q 'off ('"

echo "=== boot 3: a try of slot A that never confirms falls back to slot B"
# /etc is read-only on Kiln: the try fails the health check instead, which
# then demands a ready klippy (no MCU in QEMU) and reboots after 180 s
r 'mkdir -p /data/neptune && echo HEALTH_REQUIRE_READY=yes >> /data/neptune/printer.conf && neptune-bootstate try a'
reboot_vm
check "U-Boot tried slot a" wait_log "trying slot a once" 180
check "ssh (slot a, not confirmed)" wait_ssh
r 'neptune-bootstate show; ps | grep "[p]rinter-health"; tail -3 /data/neptune/boot.log'
# A slot that is tried and not confirmed: no recovery write, no recovery on request
check "tried slot: neptune-recovery-update write refused (exit 3)" test "$(r 'neptune-recovery-update write >/dev/null 2>&1; echo $?')" = 3
check "tried slot: neptune-boot-recovery refused (exit 3)" test "$(r 'neptune-boot-recovery --no-reboot >/dev/null 2>&1; echo $?')" = 3
: > serial.log
check "printer-health rebooted, next boot: back to slot b" wait_log "slot a did not confirm its boot, back to slot b" 420
check "ssh (slot b again)" wait_ssh
check "running slot b again" bash -c "${SSH[*]} cat /proc/cmdline 2>/dev/null | grep -q 'neptune.slot=b'"

echo "=== boot 4: BOOTLIMIT=3 unconfirmed boots -> recovery"
# Kiln's /etc is read-only, so the confirmation can't be switched off; the
# count U-Boot keeps on p1 is set as three unconfirmed boots would leave it
r 'sed -i /HEALTH_REQUIRE_READY/d /data/neptune/printer.conf'
wait_state 'SLOT=b TRY= BOOTCOUNT=0 RUNNING=b' >/dev/null
r 'mkdir -p /tmp/p1 && mount /dev/vda1 /tmp/p1 && sed -i "s/^BOOTCOUNT=.*/BOOTCOUNT=3/" /tmp/p1/neptune/bootstate.txt && cat /tmp/p1/neptune/bootstate.txt && umount /tmp/p1'
: > serial.log; r 'reboot'; sleep 5
check "U-Boot gives up on the slots" wait_log "boots without confirmation (limit 3): recovery" 180
check "recovery booted" wait_log "Kiln OS recovery (Neptune 4 Max)" 240
grep -a "Neptune" serial.log | head -20
check "ssh into the recovery (keys from neptune/authorized_keys)" wait_rssh
check "the recovery knows why it runs: fallback" test "$(rr 'cat /run/neptune/boot-reason')" = fallback
check "its banner names the way back" bash -c "${RSSH[*]} /usr/lib/neptune/banner show 2>/dev/null | grep -q 'Back to Kiln OS: neptune-boot-main'"

echo "=== boot 5: a fallback stays in the recovery over a reboot"
: > serial.log; rr 'reboot'; sleep 5
check "U-Boot starts the recovery again" wait_log "boots without confirmation (limit 3): recovery" 180
check "ssh into the recovery again" wait_rssh

echo "=== boot 6: neptune-boot-main goes back to Kiln OS"
: > serial.log
check "neptune-boot-main resets the boot count" bash -c "${RSSH[*]} neptune-boot-main 2>/dev/null | grep -q 'boot count reset (was 4), the next boot is slot b'"
sleep 5
check "U-Boot starts slot b" wait_log "Neptune: booting slot b" 180
check "ssh (Kiln OS again)" wait_ssh
check "slot b confirmed" wait_state 'SLOT=b TRY= BOOTCOUNT=0 RUNNING=b'

echo "=== boot 7: the recovery on request (POST /machine/kiln_os/boot_recovery), once"
# Moonraker -> the agent's device mode -> /usr/lib/kiln/device/boot-recovery
kiln_boot_recovery() {
	local i=0 got
	while [ $i -lt 180 ]; do
		got=$(r 'wget -q -O - --post-data= http://127.0.0.1:7125/machine/kiln_os/boot_recovery')
		case $got in *rebooting*) return 0 ;; esac
		sleep 5; i=$((i + 5))
	done
	echo "boot_recovery: $got"
	return 1
}
: > serial.log
check "Moonraker's boot_recovery answers rebooting" kiln_boot_recovery
check "U-Boot: the recovery on request, once" wait_log "the recovery on request, once (the next boot is slot b again)" 180
check "not counted as a failed boot" bash -c "! grep -aq 'boots without confirmation' serial.log"
check "ssh into the recovery" wait_rssh
check "the recovery knows why it runs: request" test "$(rr 'cat /run/neptune/boot-reason')" = request
check "its banner: the next start is Kiln OS" bash -c "${RSSH[*]} /usr/lib/neptune/banner show 2>/dev/null | grep -q 'Started on request'"
check "the boot count is 0 already (nothing to reset)" bash -c "${RSSH[*]} neptune-boot-main --no-reboot 2>/dev/null | grep -q 'the next boot is slot b already'"

echo "=== boot 8: a plain reboot of that recovery is Kiln OS again"
: > serial.log; rr 'reboot'; sleep 5
check "U-Boot starts slot b" wait_log "Neptune: booting slot b" 180
check "no recovery this time" bash -c "! grep -aq 'booting the recovery' serial.log"
check "ssh (Kiln OS again)" wait_ssh
check "slot b confirmed" wait_state 'SLOT=b TRY= BOOTCOUNT=0 RUNNING=b'
kill "$QPID" 2>/dev/null; wait "$QPID" 2>/dev/null; QPID=

echo "=== result: $PASS passed, $FAIL failed (logs in $WORK)"
[ "$FAIL" = 0 ]
