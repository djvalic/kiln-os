#!/bin/bash
# Kiln OS, Neptune 4 Max (from the owner's Neptune OS, tools/qemu-image-test.sh).
# QEMU test of the whole eMMC image: U-Boot (qemu_arm64 build with the same
# boot script features) -> boot.scr A/B logic -> the real kernel and squashfs
# system from slot A/B -> preinit (data grow) -> Kiln's start scripts -> SSH;
# then an update-style slot switch confirmed by the printer stack, a try that
# never confirms and falls back, and the recovery after BOOTLIMIT
# unconfirmed boots (from a recovery written by neptune-update --recovery).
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
printf 'BOARD=qemu\nEXTRA_BOOTARGS=console=ttyAMA0\nKLIPPY_CPU=3\nBOOTLIMIT=3\nHOSTNAME=neptune-qemu\n' > neptune.conf
P1=emmc.img@@16M
mcopy -o -i "$P1" authorized_keys neptune.conf ::/neptune/
mdir -i "$P1" ::/neptune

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
check "isolcpus=3 on the command line" bash -c "${SSH[*]} cat /proc/cmdline 2>/dev/null | grep -q 'isolcpus=3'"
check "klippy CPU file" test "$(r cat /run/neptune/klippy-cpu)" = 3
check "hostname from neptune.conf" test "$(r hostname)" = neptune-qemu
check "governor performance" bash -c "${SSH[*]} cat /sys/devices/system/cpu/cpufreq/policy0/scaling_governor 2>/dev/null | grep -q performance || ! ${SSH[*]} test -e /sys/devices/system/cpu/cpufreq/policy0"
check "boot confirmed (BOOTCOUNT=0, SLOT=a)" wait_state 'SLOT=a TRY= BOOTCOUNT=0 RUNNING=a'
check "klippy started without klipper.enable (klipper-on)" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 120 ]; do kill -0 \$(cat /var/run/klipper.pid) 2>/dev/null && exit 0; sleep 2; i=\$((i+2)); done; exit 1' 2>/dev/null"
check "klippy pinned to CPU 3" bash -c "${SSH[*]} 'taskset -p \$(cat /var/run/klipper.pid)' 2>/dev/null | grep -q 'mask: 8\$'"
# The TJC screen service (S71neptune-display; no screen in QEMU, so only
# that it starts as klipper, from its marker, with the default settings)
check "screen marker /usr/lib/kiln/device/tjc-display" r 'test -e /usr/lib/kiln/device/tjc-display'
check "display_connector.cfg made from the image's default, owned by klipper" bash -c "${SSH[*]} 'grep -q \"^display_type = elegoo\" /data/printer_data/config/display_connector.cfg && ls -ln /data/printer_data/config/display_connector.cfg' 2>/dev/null | awk '{print \$3}' | grep -qx 1000"
check "display_connector runs as klipper (supervised)" bash -c "${SSH[*]} 'i=0; while [ \$i -lt 120 ]; do ps w | grep -v grep | grep -q \" klipper .*python3 -m display\" && exit 0; sleep 2; i=\$((i+2)); done; exit 1' 2>/dev/null"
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
r 'echo "# kept by the update" >> /data/printer_data/config/display_connector.cfg'
r 'echo x > /data/printer_data/config/test.cfg'

echo "=== boot 2: update-style switch to slot B (neptune-bootstate try b)"
r 'neptune-bootstate try b'
reboot_vm
check "U-Boot tried slot b once" wait_log "trying slot b once" 180
check "ssh after the switch" wait_ssh
check "running slot b" bash -c "${SSH[*]} cat /proc/cmdline 2>/dev/null | grep -q 'neptune.slot=b'"
check "slot b confirmed and now default" wait_state 'SLOT=b TRY= BOOTCOUNT=0 RUNNING=b'
r 'grep health /data/neptune/boot.log | tail -2; logread 2>/dev/null | grep neptune-health | tail -3'
if r 'test -x /usr/libexec/neptune/printer-health'; then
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

echo "=== boot 3: a try of slot A that never confirms falls back to slot B"
# /etc is read-only on Kiln: the try fails the health check instead, which
# then demands a ready klippy (no MCU in QEMU) and reboots after 180 s
r 'mkdir -p /data/neptune && echo HEALTH_REQUIRE_READY=yes >> /data/neptune/printer.conf && neptune-bootstate try a'
reboot_vm
check "U-Boot tried slot a" wait_log "trying slot a once" 180
check "ssh (slot a, not confirmed)" wait_ssh
r 'neptune-bootstate show; ps | grep "[p]rinter-health"; tail -3 /data/neptune/boot.log'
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
kill "$QPID" 2>/dev/null; wait "$QPID" 2>/dev/null; QPID=

echo "=== result: $PASS passed, $FAIL failed (logs in $WORK)"
[ "$FAIL" = 0 ]
