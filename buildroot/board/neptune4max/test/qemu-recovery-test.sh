#!/bin/bash
# Kiln OS, Neptune 4 Max (from the owner's Neptune OS, recovery/test/qemu-test.sh).
# QEMU test of the Neptune recovery (qemu-system-aarch64 -M virt -cpu cortex-a53)
# with the printer's own kernel (it carries virtio/PL011 for this test).
# A 256 MiB virtio disk with an Armbian-like layout (p1 FAT at 16 MiB, p2 ext4)
# stands in for the eMMC (neptune.emmc=/dev/vda). Runs as a normal user.
# SSH uses a key made here and put in neptune/authorized_keys on the test
# disks (the image has no key built in).
#
#   buildroot/board/neptune4max/test/qemu-recovery-test.sh [OUTPUT_DIR]
#     (default: buildroot/output-neptune4max-recovery)
#
# Boots three times:
#   1. DHCP (QEMU user net): ssh, info, read-only checks, backup, restore
#      (size mismatch refused; a different image written and verified)
#   2. static IP from neptune/recovery.conf on the restored FAT partition:
#      write-part p1 (zstd and raw), refusals, truncated stream detected
#   3. no DHCP server: falls back to NET_FALLBACK_ADDRESS from neptune.conf
#      (serial log only)
#   4./5. persistent host key: made and saved to neptune/ on p1, same key
#      on the next boot
#   6. started on request (neptune.bootcount=99) by a boot script that left
#      BOOTCOUNT=99 in neptune/bootstate.txt: the count is reset at the
#      start (the one write), the banner says so at a login
#   7. started after failed boots (neptune.bootcount=4): the count stays;
#      neptune-boot-main refuses a slot without a system image, --force
#      resets the count
# Boots 1-3 run with neptune.hostkey=ram (nothing written by the recovery
# itself); the disk image is compared on the host after each poweroff.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BR=$(cd "$HERE/../../.." && pwd)
OUT=${1:-$BR/output-neptune4max-recovery}
IMG=$OUT/images
WORK=${NEPTUNE_TEST_DIR:-$BR/output-neptune4max-image/qemu-recovery-test}
PORT=${NEPTUNE_TEST_PORT:-2222}
HOSTTOOL=("$HERE/../tools/neptune-flash" -H 127.0.0.1 -p "$PORT" -i "$WORK/testkey")
KEY=$WORK/testkey
SSH=(ssh -p "$PORT" -i "$KEY" -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
	-o LogLevel=ERROR -o ConnectTimeout=5 root@127.0.0.1)
QPID=""
PASS=0
FAIL=0

say() { printf '\n=== %s\n' "$*"; }
ok() { echo "PASS: $*"; PASS=$((PASS + 1)); }
bad() { echo "FAIL: $*"; FAIL=$((FAIL + 1)); }
check() { # DESC CMD...
	local d=$1; shift
	if "$@"; then ok "$d"; else bad "$d"; fi
}
cleanup() { [ -n "$QPID" ] && kill "$QPID" 2>/dev/null || true; }
trap cleanup EXIT

rm -rf "$WORK"
mkdir -p "$WORK"
cd "$WORK"
ssh-keygen -q -t ed25519 -N '' -C neptune-qemu-test -f "$KEY"

# ------------------------------------------------------------------ images
# make_disk NAME CONF_TEXT OS_NAME : 256 MiB, p1 FAT 64 MiB @16 MiB, p2 ext4
make_disk() {
	local name=$1 conf=$2 os=$3
	rm -rf "$name.d"; mkdir -p "$name.d/root/etc" "$name.d/root/lib/modules/7.3.4-edge-rockchip64"
	echo "PRETTY_NAME=\"$os\"" > "$name.d/root/etc/os-release"
	echo "VERSION=26.11.0-test" > "$name.d/root/etc/armbian-release"
	head -c 20M /dev/urandom > "$name.d/root/payload.bin"
	mkfs.vfat -n BOOT -C "$name.fat" 65536 >/dev/null
	echo "fdtfile=rockchip/n4plus-n4max-v1.1-2.0.dtb" > "$name.d/armbianEnv.txt"
	mcopy -i "$name.fat" "$name.d/armbianEnv.txt" ::/armbianEnv.txt
	mmd -i "$name.fat" ::/neptune
	mcopy -i "$name.fat" "$KEY.pub" ::/neptune/authorized_keys
	if [ -n "$conf" ]; then
		printf '%s\n' "$conf" > "$name.d/neptune.conf"
		mcopy -i "$name.fat" "$name.d/neptune.conf" ::/neptune/neptune.conf
	fi
	mkfs.ext4 -q -F -L armbi_root -d "$name.d/root" "$name.ext4" 176M
	truncate -s 256M "$name.img"
	printf 'label: dos\nstart=32768, size=131072, type=c\nstart=163840, type=83\n' |
		sfdisk -q "$name.img"
	dd if="$name.fat" of="$name.img" bs=512 seek=32768 conv=notrunc status=none
	dd if="$name.ext4" of="$name.img" bs=512 seek=163840 conv=notrunc status=none
}

sha() { sha256sum "$1" | awk '{print $1}'; }

# ------------------------------------------------------------------ qemu
boot() { # DISK NETMODE(user|none) LOG [EXTRA_CMDLINE]
	local disk=$1 net=$2 log=$3 extra=${4-neptune.hostkey=ram} netargs
	if [ "$net" = user ]; then
		# shellcheck disable=SC2054 # commas belong to QEMU's option values
		netargs=(-netdev "user,id=n0,hostfwd=tcp:127.0.0.1:$PORT-:22" -device virtio-net-device,netdev=n0)
	else
		# a NIC with no DHCP server behind it
		# shellcheck disable=SC2054 # commas belong to QEMU's option values
		netargs=(-netdev "socket,id=n0,listen=127.0.0.1:$((PORT + 1))" -device virtio-net-device,netdev=n0)
	fi
	setsid qemu-system-aarch64 -M virt -cpu cortex-a53 -smp 4 -m 1024 \
		-kernel "$IMG/Image" -initrd "$IMG/rootfs.cpio.zst" \
		-append "console=ttyAMA0 neptune.emmc=/dev/vda panic=5 $extra" \
		-drive "file=$disk,if=none,format=raw,id=emmc" -device virtio-blk-device,drive=emmc \
		"${netargs[@]}" -display none -monitor none -serial "file:$log" -no-reboot &
	QPID=$!
}

wait_log() { # LOG PATTERN SECONDS
	local i=0
	while [ $i -lt "$3" ]; do
		grep -q "$2" "$1" 2>/dev/null && return 0
		kill -0 "$QPID" 2>/dev/null || return 1
		sleep 1; i=$((i + 1))
	done
	return 1
}

wait_ssh() {
	local i=0
	while [ $i -lt 120 ]; do
		"${SSH[@]}" true 2>/dev/null && return 0
		sleep 2; i=$((i + 2))
	done
	return 1
}

poweroff() {
	"${SSH[@]}" poweroff >/dev/null 2>&1 || true
	local i=0
	while kill -0 "$QPID" 2>/dev/null && [ $i -lt 60 ]; do sleep 1; i=$((i + 1)); done
	kill "$QPID" 2>/dev/null || true
	wait "$QPID" 2>/dev/null || true
	QPID=""
}

say "build output"
ls -l "$IMG/Image" "$IMG/rootfs.cpio.zst" "$IMG/rootfs.cpio.uboot"
check "uInitrd = U-Boot ramdisk header + rootfs.cpio.zst" \
	cmp -s <(tail -c +65 "$IMG/rootfs.cpio.uboot") "$IMG/rootfs.cpio.zst"
"$OUT/host/bin/mkimage" -l "$IMG/rootfs.cpio.uboot"

say "disk images"
make_disk disk1 "" "Fake Armbian 26.11 (test disk 1)"
make_disk disk2 $'NET_MODE=static\nNET_ADDRESS=10.0.2.15/24\nNET_GATEWAY=10.0.2.2' "Fake Neptune (test disk 2)"
make_disk disk3 $'NET_FALLBACK_ADDRESS=192.0.2.162/24\nNET_FALLBACK_GATEWAY=192.0.2.1' "Fake Armbian 26.11 (test disk 3)"
H3=$(sha disk3.img)
mkfs.vfat -n NEWBOOT -C fat3.img 40960 >/dev/null
echo "written by write-part" > note.txt && mcopy -i fat3.img note.txt ::/note.txt
cp disk1.img emmc.img
H1=$(sha disk1.img); H2=$(sha disk2.img)
echo "disk1 $H1"; echo "disk2 $H2"

# ------------------------------------------------------------------ boot 1
say "boot 1: DHCP"
boot emmc.img user serial1.log
check "banner on the serial console" wait_log serial1.log "Kiln OS recovery (Neptune 4 Max)" 240
check "ssh with the key from neptune/authorized_keys" wait_ssh
grep -E "neptune|eth0|ssh root|eMMC|Neptune" serial1.log | grep -v '^\s*$' | head -20
check "DHCP lease 10.0.2.15" grep -q "eth0 dhcp 10.0.2.15" serial1.log
check "eMMC write-protected at boot" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda /dev/vda1 /dev/vda2' | tr -d '\n')" = 111
check "password login refused (keys only)" \
	bash -c "! ssh -p $PORT -o BatchMode=yes -o PubkeyAuthentication=no -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1 true 2>/dev/null"
check "nothing from the eMMC mounted" bash -c "! ${SSH[*]} grep -q /dev/vda /proc/mounts"
check "getty on ttyAMA0" bash -c "${SSH[*]} ps | grep -q 'getty -L 0 ttyAMA0'"
check "mdnsd running" bash -c "${SSH[*]} pidof mdnsd >/dev/null"
"${SSH[@]}" 'cat /etc/neptune-release; uname -a; df -h / | tail -1; free -m | head -2'

say "neptune-flash info"
"${HOSTTOOL[@]}" info | tee info.txt
check "info: size" grep -q "emmc_bytes=268435456" info.txt
check "info: ext4 version probe" grep -q 'os="Fake Armbian 26.11 (test disk 1)"' info.txt
check "info: FAT probe (armbianEnv fdtfile)" grep -q "fdtfile=rockchip/n4plus-n4max-v1.1-2.0.dtb" info.txt
check "info leaves partitions read-only" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda1 /dev/vda2' | tr -d '\n')" = 11

say "backup"
check "backup with local --verify" "${HOSTTOOL[@]}" backup backup1.img.zst --verify
check "backup sha256 (device) = disk1" test "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["sha256"])' backup1.img.zst.json)" = "$H1"
check "backup decompresses to disk1" cmp -s <(zstd -dc backup1.img.zst) disk1.img
ls -l backup1.img.zst*
check "boot + info + backup wrote nothing (host compare while running)" test "$(sha emmc.img)" = "$H1"

say "restore refusals"
truncate -s 255M small.img
if "${HOSTTOOL[@]}" restore small.img --yes 2> refuse1.txt; then bad "host refused smaller image"; else
	grep -q "size mismatch" refuse1.txt && ok "host refused smaller image" || bad "host refusal message"; fi
cat refuse1.txt
if "${SSH[@]}" "neptune-flash restore --size 267386880 --yes" < /dev/null 2> refuse2.txt; then
	bad "device refused size mismatch"; else
	grep -q "size mismatch" refuse2.txt && ok "device refused size mismatch" || bad "device refusal message"; fi
cat refuse2.txt
if "${SSH[@]}" "neptune-flash restore --size 268435456" < /dev/null 2> refuse3.txt; then
	bad "device needs --yes"; else ok "device needs --yes"; fi

say "restore disk2 (zstd, from the laptop)"
zstd -q -T0 -3 disk2.img -o disk2.img.zst
check "restore disk2 verified on the device" "${HOSTTOOL[@]}" restore disk2.img.zst --yes
check "partitions read-only again after restore" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda /dev/vda1 /dev/vda2' | tr -d '\n')" = 111
"${SSH[@]}" "cat /run/neptune/flash.log"
poweroff
check "emmc.img == disk2.img after restore (host compare)" test "$(sha emmc.img)" = "$H2"

# ------------------------------------------------------------------ boot 2
say "boot 2: static IP from neptune/neptune.conf"
boot emmc.img user serial2.log
check "banner" wait_log serial2.log "Kiln OS recovery (Neptune 4 Max)" 240
check "ssh" wait_ssh
check "static address from the FAT config" grep -q "eth0 static 10.0.2.15/24" serial2.log
check "read neptune/neptune.conf" grep -q "read neptune/neptune.conf" serial2.log
grep -E "neptune|eth0" serial2.log | head -10

say "write-part"
check "write-part p1 (compressed on the fly) verified" "${HOSTTOOL[@]}" write-part p1 fat3.img --yes
check "write-part 1 --raw verified" "${HOSTTOOL[@]}" write-part 1 fat3.img --yes --raw
check "write-part by filesystem label (armbi_root)" "${HOSTTOOL[@]}" write-part armbi_root disk1.ext4 --yes
check "all read-only again after write-part" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda /dev/vda1 /dev/vda2' | tr -d '\n')" = 111
check "write-part p1 refused when larger than the partition" \
	bash -c "! ${HOSTTOOL[*]} write-part p1 disk1.ext4 --yes 2>/dev/null"
check "write-part refuses the whole disk" \
	bash -c "! ${SSH[*]} 'neptune-flash write-part /dev/vda --size 1 --yes' </dev/null 2>/dev/null"
head -c 3000000 fat3.img | zstd -q -c > trunc.zst
if "${SSH[@]}" "neptune-flash write-part p1 --size $(stat -c %s fat3.img) --yes" < trunc.zst 2> trunc.txt; then
	bad "truncated stream detected"; else
	grep -q "stream ended" trunc.txt && ok "truncated stream detected" || bad "truncated stream message"; fi
cat trunc.txt
check "write-part p1 again after the failed write" "${HOSTTOOL[@]}" write-part p1 fat3.img --yes
"${HOSTTOOL[@]}" sha256 p1 | tee p1sha.txt || true
"${HOSTTOOL[@]}" mcu 2>&1 | tee mcu.txt || true
check "mcu stub names flash-mainboard.sh" grep -q "flash-mainboard.sh" mcu.txt
poweroff
check "p1 region == fat3.img (host compare)" \
	cmp -s <(dd if=emmc.img bs=512 skip=32768 count=$(($(stat -c %s fat3.img) / 512)) status=none) fat3.img
check "p2 region == disk1.ext4 (host compare)" \
	cmp -s <(dd if=emmc.img bs=512 skip=163840 count=$(($(stat -c %s disk1.ext4) / 512)) status=none) disk1.ext4

# ------------------------------------------------------------------ boot 3
say "boot 3: no DHCP server -> static fallback from neptune.conf"
cp disk3.img emmc3.img
boot emmc3.img none serial3.log
check "fallback 192.0.2.162/24" wait_log serial3.log "eth0 fallback 192.0.2.162/24" 240
check "banner shows the fallback address" wait_log serial3.log "ssh root@192.0.2.162" 60
grep -E "neptune|eth0" serial3.log | head -10
kill "$QPID"; wait "$QPID" 2>/dev/null || true; QPID=""
check "boot 3 wrote nothing to the eMMC" test "$(sha emmc3.img)" = "$H3"

# ------------------------------------------------------------------ boot 4/5
say "boot 4/5: persistent host key on the FAT partition"
cp disk1.img emmc4.img
boot emmc4.img user serial4.log ""
check "ssh (boot 4)" wait_ssh
check "new host key saved to neptune/ on p1" wait_log serial4.log "new host key saved to neptune/dropbear_ed25519_host_key" 30
fp4=$(ssh-keyscan -p "$PORT" -t ed25519 127.0.0.1 2>/dev/null | ssh-keygen -lf - | awk '{print $2}')
check "eMMC read-only again after saving the key" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda /dev/vda1' | tr -d '\n')" = 11
poweroff
check "host key file on p1 (host check)" \
	bash -c "mdir -i emmc4.img@@16M ::/neptune 2>/dev/null | grep -qi dropbear"
boot emmc4.img user serial5.log ""
check "ssh (boot 5)" wait_ssh
fp5=$(ssh-keyscan -p "$PORT" -t ed25519 127.0.0.1 2>/dev/null | ssh-keygen -lf - | awk '{print $2}')
echo "host key boot 4: $fp4  boot 5: $fp5"
check "same host key on the next boot" test -n "$fp4" -a "$fp4" = "$fp5"
check "boot 5 used the saved key" grep -q "host key from neptune/dropbear_ed25519_host_key" serial5.log
poweroff

# ------------------------------------------------------------------ boot 6
say "boot 6: started on request (BOOTCOUNT=99 left by an older boot script)"
# bootstate DISK TEXT: neptune/bootstate.txt on the disk's p1
bootstate() { printf '%b' "$2" > bootstate.txt; mcopy -o -i "$1@@16M" bootstate.txt ::/neptune/bootstate.txt; }
state_of() { mtype -i "$1@@16M" ::/neptune/bootstate.txt 2>/dev/null | sort | tr '\n' ' '; }
cp disk1.img emmc6.img
bootstate emmc6.img 'BOOTCOUNT=99\nSLOT=b\n'
boot emmc6.img user serial6.log "neptune.hostkey=ram neptune.recovery=1 neptune.bootcount=99"
check "ssh (boot 6)" wait_ssh
check "S01neptune reset the boot count" grep -q "started on request; boot count reset, the next boot is slot b" serial6.log
check "why it runs: request" test "$("${SSH[@]}" 'cat /run/neptune/boot-reason')" = request
check "eMMC read-only again after the reset" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda /dev/vda1 /dev/vda2' | tr -d '\n')" = 111
check "banner at a login: started on request, the next start is Kiln OS" \
	bash -c "${SSH[*]} 'sh -l -c true' 2>/dev/null | grep -q 'Started on request'"
check "a command over SSH prints no banner (neptune-flash's streams)" \
	test "$("${SSH[@]}" 'echo plain')" = plain
check "neptune-boot-main: nothing left to reset" \
	bash -c "${SSH[*]} 'neptune-boot-main --force --no-reboot' 2>/dev/null | grep -q 'the next boot is slot b already'"
poweroff
check "boot state on p1: BOOTCOUNT=0, the slot kept (host check)" test "$(state_of emmc6.img)" = "BOOTCOUNT=0 SLOT=b "
check "p2 untouched (host compare)" \
	cmp -s <(dd if=emmc6.img bs=512 skip=163840 status=none) <(dd if=disk1.img bs=512 skip=163840 status=none)

# ------------------------------------------------------------------ boot 7
say "boot 7: started after failed boots; neptune-boot-main"
cp disk1.img emmc7.img
bootstate emmc7.img 'BOOTCOUNT=4\nSLOT=b\n'
boot emmc7.img user serial7.log "neptune.hostkey=ram neptune.recovery=1 neptune.bootcount=4"
check "ssh (boot 7)" wait_ssh
check "why it runs: fallback" test "$("${SSH[@]}" 'cat /run/neptune/boot-reason')" = fallback
check "banner: every start is the recovery, the way back" \
	bash -c "${SSH[*]} /usr/lib/neptune/banner show 2>/dev/null | grep -q 'Back to Kiln OS: neptune-boot-main'"
check "the count is left alone at the start" grep -q "recovery started: fallback" serial7.log
# this test disk has no slots (p3, p4)
check "neptune-boot-main refuses a slot without a system image" \
	bash -c "! ${SSH[*]} 'neptune-boot-main --no-reboot' 2>/dev/null"
check "neptune-boot-main --force resets the count" \
	bash -c "${SSH[*]} 'neptune-boot-main --force --no-reboot' 2>/dev/null | grep -q 'boot count reset (was 4), the next boot is slot b'"
check "eMMC read-only again after neptune-boot-main" \
	test "$("${SSH[@]}" 'blockdev --getro /dev/vda /dev/vda1 /dev/vda2' | tr -d '\n')" = 111
poweroff
check "boot state on p1: BOOTCOUNT=0 (host check)" test "$(state_of emmc7.img)" = "BOOTCOUNT=0 SLOT=b "

say "result: $PASS passed, $FAIL failed (logs in $WORK)"
[ "$FAIL" = 0 ]
