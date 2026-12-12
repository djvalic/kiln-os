#!/bin/sh
# kiln-mainboard-reset and S59kiln-mainboard-reset
# (buildroot/board/creator5/mainboard-reset), the Creator 5's main board
# reset, on a fake sysfs tree: the pins claimed without a level change
# (NRST made an output at the level it reads, BOOT0 with "low", never
# "out"), BOOT0 never written high and driven low before and after the
# pulse, the order of the writes, the pins exported through a stand-in
# kernel, the 30 s limit on automatic pulses, the flashing lock, the
# printer gate, a user that can't write BOOT0, the logs and the state, a
# read-only --status, and the start script's off switch.
# Every pin write is traced (KILN_GPIO_TRACE); nothing touches /sys.
#
# usage: sh tools/test_mainboard_reset.sh   (any POSIX shell; also bash,
# dash). Needs flock (util-linux or BusyBox). Not as root.
ROOT=$(cd "$(dirname "$0")/.." && pwd)
MR=$ROOT/buildroot/board/creator5/mainboard-reset/kiln-mainboard-reset
S59=$ROOT/buildroot/board/creator5/mainboard-reset/S59kiln-mainboard-reset
LIB=$ROOT/buildroot/package/ad5x-system/lib
SH=${TEST_SH:-sh}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
# TEST_BUSYBOX=ROOTFS: run the tools as the image's BusyBox under qemu
# (qemu-mipsel-static), the way the printer runs them; the shell too
# Not yet clean: 7 checks fail under this wrapper (the same before and
# after the tr fix), from the wrapper rather than the script; slow (>15 min).
if [ -n "${TEST_BUSYBOX:-}" ]; then
	BB=$TEST_BUSYBOX/bin/busybox
	Q=$(command -v qemu-mipsel-static) || { echo "TEST_BUSYBOX needs qemu-mipsel-static" >&2; exit 1; }
	mkdir "$T/bb"
	printf '#!/bin/sh\nexec %s -L %s %s "$(basename "$0")" "$@"\n' "$Q" "$TEST_BUSYBOX" "$BB" > "$T/bb/.run"
	chmod +x "$T/bb/.run"
	for a in $("$Q" -L "$TEST_BUSYBOX" "$BB" --list); do ln -s .run "$T/bb/$a"; done
	PATH=$T/bb:$PATH
	SH="$T/bb/sh"
fi
fails=0

check() {	# NAME, then a command
	name=$1; shift
	if "$@" >/dev/null 2>&1; then echo "ok   $name"
	else echo "FAIL $name"; fails=$((fails + 1)); fi
}
has() { grep -qxF "$1" "$2"; }
hasin() { grep -qF "$1" "$2"; }
no() { ! "$@"; }

if [ "$(id -u)" = 0 ]; then
	echo "not as root: the read-only pin cases need a user that can't write"
	exit 1
fi
command -v flock >/dev/null || { echo "needs flock"; exit 1; }

# A root: os-release with codename $1, pins exported as inputs reading
# $2 (NRST) and $3 (BOOT0), or not exported ("-")
newroot() {
	r=$(mktemp -d "$T/rXXXXXX")
	mkdir -p "$r/usr/lib" "$r/sys/class/gpio" "$r/run/kiln" "$r/data/ad5x" "$r/bin"
	if [ -n "$1" ]; then
		printf 'NAME="Kiln OS"\nVERSION_CODENAME="%s"\n' "$1" > "$r/usr/lib/os-release"
	else
		printf 'NAME="Kiln OS"\n' > "$r/usr/lib/os-release"
	fi
	: > "$r/sys/class/gpio/export"
	[ "$2" = - ] || pin "$r" 49 in "$2"
	[ "$3" = - ] || pin "$r" 50 in "$3"
	echo "100.25 50.00" > "$r/uptime"
	: > "$r/trace"
	: > "$r/calls"
	# Stand-ins that note their arguments: syslog and the boot trace
	for p in logger ad5x-bootlog; do
		printf '#!/bin/sh\necho "%s $*" >> "%s/calls"\n' "$p" "$r" > "$r/bin/$p"
		chmod +x "$r/bin/$p"
	done
	ln -s "$MR" "$r/bin/kiln-mainboard-reset"
	echo "$r"
}
pin() {	# ROOT PIN DIRECTION VALUE
	mkdir -p "$1/sys/class/gpio/gpio$2"
	echo "$3" > "$1/sys/class/gpio/gpio$2/direction"
	echo "$4" > "$1/sys/class/gpio/gpio$2/value"
}
run() {	# ROOT args... (exit status in $rc, output in $T/out)
	r=$1; shift
	PATH=$r/bin:$PATH KILN_SYS=$r/sys KILN_RUN=$r/run/kiln AD5X_DATA=$r/data \
		KILN_UPTIME=$r/uptime KILN_MB_GROUP=$(id -gn) KILN_GPIO_TRACE=$r/trace \
		AD5X_LIB=$LIB KILN_OS_RELEASE=$r/usr/lib/os-release \
		$SH "$MR" "$@" > "$T/out" 2>&1
	rc=$?
}
uptime_is() { echo "$2.50 1.00" > "$1/uptime"; }
val() { cat "$1/sys/class/gpio/gpio$2/$3"; }
rc_is() { [ "$rc" = "$1" ]; }
# No write ever drives BOOT0 high, and none uses "out" (low at once)
boot0_never_high() { ! grep -Eq '^50 (value 1|direction high)$' "$1/trace"; }
never_out() { ! grep -Eq ' direction out$' "$1/trace"; }
trace_is() {	# ROOT expected lines...
	r=$1; shift
	printf '%s\n' "$@" > "$T/want"
	cmp -s "$T/want" "$r/trace"
}

# 1. Static: shell syntax, executable
for f in "$MR" "$S59"; do
	check "syntax ${f##*/}" sh -n "$f"
	check "executable ${f##*/}" test -x "$f"
	for s in dash bash; do
		command -v $s >/dev/null && check "syntax ${f##*/} ($s)" $s -n "$f"
	done
done
check "post-build installs the helper" hasin "mainboard-reset/kiln-mainboard-reset" \
	"$ROOT/buildroot/board/creator5/post-build.sh"
check "post-build installs S59" hasin '"$1/etc/init.d/S59kiln-mainboard-reset"' \
	"$ROOT/buildroot/board/creator5/post-build.sh"
check "the shared post-build doesn't" no grep -q "mainboard-reset" \
	"$ROOT/buildroot/board/common/post-build.sh"
check "the AD5X defconfig runs only the AD5X's post-build" no grep -q "board/creator5" \
	"$ROOT/buildroot/configs/ad5x_defconfig"

# 2. The printer gate (lib/printer.sh kiln_creator5): AD5X, no codename,
# another printer, a codename that only starts like the Creator 5's: nothing
# at all
for cn in AD5X "" Other Creator5Max; do
	r=$(newroot "$cn" 1 0)
	run "$r" --reason test
	check "gate '$cn': refused (2)" rc_is 2
	check "gate '$cn': no pin write" test ! -s "$r/trace"
	check "gate '$cn': no /run state" test ! -e "$r/run/kiln/mainboard"
	check "gate '$cn': pins as they were" test "$(val "$r" 49 direction)$(val "$r" 50 value)" = in0
	run "$r" --setup
	check "gate '$cn': --setup refused" rc_is 2
	run "$r" --status
	check "gate '$cn': --status refused" rc_is 2
done

# 3. Setup on a Creator 5: inputs claimed at their level, BOOT0 low
r=$(newroot Creator5 1 1)
run "$r" --setup
check "setup: done" rc_is 0
check "setup: BOOT0 made an output with 'low', then 0; NRST 'high' (its level)" \
	trace_is "$r" "50 direction low" "50 value 0" "49 direction high"
check "setup: NRST still high" test "$(val "$r" 49 value)" = 1
check "setup: never 'out'" never_out "$r"
check "setup: BOOT0 never high" boot0_never_high "$r"
check "setup: /run folder" test -d "$r/run/kiln/mainboard"
check "setup: lock file" test -f "$r/run/kiln/mainboard/lock"
check "setup: NRST's value group-writable" test "$(stat -c %a "$r/sys/class/gpio/gpio49/value")" = 664
check "setup: /run folder mode" test "$(stat -c %a "$r/run/kiln/mainboard")" = 770
check "setup: the log on /data" test -f "$r/data/ad5x/kiln-log/mainboard-reset.log"
check "setup: no pulse" no hasin "49 value 0" "$r/trace"

# NRST read low as an input: kept low (no release before the pulse)
r=$(newroot Creator5 0 0)
run "$r" --setup
check "setup NRST low: 'low', not 'high'" trace_is "$r" "50 direction low" "50 value 0" "49 direction low"

# Already outputs: their direction stays, NRST's level too
r=$(newroot Creator5 - -)
pin "$r" 49 out 1; pin "$r" 50 out 0
run "$r" --setup
check "setup outputs: only BOOT0's value written" trace_is "$r" "50 value 0"

# 4. A pulse: BOOT0 low before and after, NRST low then high, 200 ms
r=$(newroot Creator5 1 0)
run "$r" --setup; : > "$r/trace"
t0=$(date +%s%N 2>/dev/null)
run "$r" --reason "by the test"
t1=$(date +%s%N 2>/dev/null)
check "pulse: done" rc_is 0
check "pulse: order" trace_is "$r" "50 value 0" "49 value 0" "49 value 1" "50 value 0"
check "pulse: NRST released" test "$(val "$r" 49 value)" = 1
check "pulse: BOOT0 low" test "$(val "$r" 50 value)" = 0
case $t0 in
*N | '') ;;
*) check "pulse: NRST held 200 ms (190: clock grain)" test $(( (t1 - t0) / 1000000 )) -ge 190 ;;
esac
check "pulse: state" has "100 manual by the test" "$r/run/kiln/mainboard/last"
check "pulse: /run log" hasin "main board reset (manual: by the test)" "$r/run/kiln/mainboard/log"
check "pulse: /data log" hasin "main board reset (manual: by the test)" "$r/data/ad5x/kiln-log/mainboard-reset.log"
check "pulse: syslog" hasin "logger -t kiln-mainboard-reset main board reset (manual: by the test)" "$r/calls"
check "pulse: boot trace" hasin "ad5x-bootlog   mainboard: reset (manual: by the test)" "$r/calls"
check "pulse: stdout" hasin "main board reset" "$T/out"

# A pulse without --setup first: the pins claimed the same way
r=$(newroot Creator5 1 1)
run "$r" --auto --reason lost
check "pulse unclaimed: done" rc_is 0
check "pulse unclaimed: order" trace_is "$r" "50 direction low" "50 value 0" "49 direction high" \
	"49 value 0" "49 value 1" "50 value 0"
check "pulse unclaimed: BOOT0 never high" boot0_never_high "$r"

# A reason with a newline stays one line
r=$(newroot Creator5 1 0)
run "$r" --reason "two
lines"
check "reason: one line in the state" test "$(wc -l < "$r/run/kiln/mainboard/last")" = 1
check "reason: unknown option refused" sh -c "! PATH=$r/bin:\$PATH KILN_SYS=$r/sys AD5X_LIB=$LIB KILN_OS_RELEASE=$r/usr/lib/os-release $SH $MR --bogus"

# 5. Not exported: a stand-in kernel makes the files when the number is
# written to "export" (input, its pull-up reads 1)
r=$(newroot Creator5 - -)
rm "$r/sys/class/gpio/export"
mkfifo "$r/sys/class/gpio/export"
(
	while :; do
		read -r n < "$r/sys/class/gpio/export" || break
		[ "$n" = stop ] && break
		pin "$r" "$n" in 1
	done
) &
kpid=$!
run "$r" --setup
check "export: setup done" rc_is 0
check "export: both exported" test -d "$r/sys/class/gpio/gpio49" -a -d "$r/sys/class/gpio/gpio50"
check "export: NRST kept high, BOOT0 low" trace_is "$r" "50 direction low" "50 value 0" "49 direction high"
echo stop > "$r/sys/class/gpio/export"
wait $kpid 2>/dev/null

# 6. Rate limit: automatic pulses at most one per 30 s, any pulse counts
r=$(newroot Creator5 1 0)
uptime_is "$r" 1000
run "$r" --auto --reason "Lost communication with MCU 'mcu'"
check "auto 1: done" rc_is 0
uptime_is "$r" 1020; : > "$r/trace"
run "$r" --auto --reason "Lost communication with MCU 'mcu'"
check "auto 20 s later: refused (4)" rc_is 4
check "auto 20 s later: no pin write" test ! -s "$r/trace"
check "auto 20 s later: says why" hasin "at most one every 30 s" "$T/out"
check "auto 20 s later: logged" hasin "no automatic reset" "$r/run/kiln/mainboard/log"
uptime_is "$r" 1031
run "$r" --auto --reason again
check "auto 31 s later: done" rc_is 0
uptime_is "$r" 1035
run "$r" --reason "by hand"
check "manual 4 s later: done (not limited)" rc_is 0
uptime_is "$r" 1050; : > "$r/trace"
run "$r" --auto --reason again
check "auto 15 s after a manual one: refused" rc_is 4
check "auto refused: state kept" has "1035 manual by hand" "$r/run/kiln/mainboard/last"

# 7. The lock: held by another (a flasher), nothing is written
r=$(newroot Creator5 1 0)
run "$r" --setup; : > "$r/trace"
flock "$r/run/kiln/mainboard/lock" sh -c "touch '$r/held'; sleep 3" &
fpid=$!
n=0; while [ ! -f "$r/held" ] && [ $n -lt 50 ]; do sleep 0.1; n=$((n + 1)); done
run "$r" --auto --reason lost
check "lock: auto refused (3)" rc_is 3
run "$r" --reason "by hand"
check "lock: manual refused (3)" rc_is 3
run "$r" --setup
check "lock: setup refused (3)" rc_is 3
check "lock: no pin write" test ! -s "$r/trace"
check "lock: logged" hasin "lock is held" "$r/run/kiln/mainboard/log"
check "lock: no state" test ! -s "$r/run/kiln/mainboard/last"
# The start script: lock held, no pulse, ends well
PATH=$r/bin:$PATH KILN_SYS=$r/sys KILN_RUN=$r/run/kiln AD5X_DATA=$r/data KILN_UPTIME=$r/uptime \
	KILN_MB_GROUP=$(id -gn) KILN_GPIO_TRACE=$r/trace AD5X_LIB=$LIB \
	KILN_OS_RELEASE=$r/usr/lib/os-release $SH "$S59" start > "$T/out" 2>&1
check "S59 lock: exit 0" test $? = 0
check "S59 lock: says so" hasin "being flashed" "$T/out"
check "S59 lock: no pin write" test ! -s "$r/trace"
wait $fpid
run "$r" --reason "after the flash"
check "lock released: done" rc_is 0

# 8. A user that can't write BOOT0 (klipper after --setup)
r=$(newroot Creator5 1 0)
pin "$r" 50 out 0
chmod 0444 "$r/sys/class/gpio/gpio50/direction" "$r/sys/class/gpio/gpio50/value"
run "$r" --reason klipper
check "no BOOT0 write, BOOT0 out low: done" rc_is 0
check "no BOOT0 write: only NRST written" trace_is "$r" "49 direction high" "49 value 0" "49 value 1"
r=$(newroot Creator5 1 0)
pin "$r" 50 out 1
chmod 0444 "$r/sys/class/gpio/gpio50/direction" "$r/sys/class/gpio/gpio50/value"
run "$r" --reason klipper
check "BOOT0 high, can't write it: refused (1)" rc_is 1
check "BOOT0 high: NRST untouched" test ! -s "$r/trace"
check "BOOT0 high: says why" hasin "BOOT0 (GPIO 50) is not held low" "$T/out"
r=$(newroot Creator5 1 0)
pin "$r" 50 in 0
chmod 0444 "$r/sys/class/gpio/gpio50/direction" "$r/sys/class/gpio/gpio50/value"
run "$r" --reason klipper
check "BOOT0 an input, can't claim it: refused" rc_is 1
check "BOOT0 an input: NRST untouched" test ! -s "$r/trace"

# 9. --status writes nothing
r=$(newroot Creator5 1 0)
mkdir -p "$r/sys/kernel/debug"
printf ' gpio-49  (                    |sysfs               ) out hi\n gpio-50  (                    |sysfs               ) out lo\n gpio-5   (x) in lo\n' \
	> "$r/sys/kernel/debug/gpio"
before=$(cd "$r" && find . -exec ls -ld {} + | md5sum)
run "$r" --status
check "status: done" rc_is 0
check "status: NRST" hasin "GPIO 49 (NRST): exported, direction in, value 1" "$T/out"
check "status: BOOT0" hasin "GPIO 50 (BOOT0): exported, direction in, value 0" "$T/out"
check "status: debugfs lines" test "$(grep -c 'gpio-' "$T/out")" = 2
check "status: no pulse yet" hasin "last pulse: none" "$T/out"
check "status: no write" test "$(cd "$r" && find . -exec ls -ld {} + | md5sum)" = "$before"
check "status: no pin write" test ! -s "$r/trace"

# 10. The start script
r=$(newroot Creator5Pro 1 1)
s59() {
	PATH=$r/bin:$PATH KILN_SYS=$r/sys KILN_RUN=$r/run/kiln AD5X_DATA=$r/data KILN_UPTIME=$r/uptime \
		KILN_MB_GROUP=$(id -gn) KILN_GPIO_TRACE=$r/trace AD5X_LIB=$LIB \
		KILN_OS_RELEASE=$r/usr/lib/os-release $SH "$S59" "$@" > "$T/out" 2>&1
}
touch "$r/data/ad5x/mainboard-reset.disable"
s59 start
check "S59 off: exit 0" test $? = 0
check "S59 off: pins left alone" test ! -s "$r/trace"
check "S59 off: no /run state" test ! -e "$r/run/kiln/mainboard"
check "S59 off: says so" hasin "mainboard-reset.disable" "$T/out"
rm "$r/data/ad5x/mainboard-reset.disable"
s59 start
check "S59 (5 Pro codename): exit 0" test $? = 0
check "S59: setup then one pulse" trace_is "$r" "50 direction low" "50 value 0" "49 direction high" \
	"50 value 0" "49 value 0" "49 value 1" "50 value 0"
check "S59: reason" hasin "manual start (S59kiln-mainboard-reset)" "$r/run/kiln/mainboard/last"
: > "$r/trace"
s59 stop
check "S59 stop: nothing" test ! -s "$r/trace"
r=$(newroot AD5X 1 1)
s59 start
check "S59 on the AD5X: exit 0" test $? = 0
check "S59 on the AD5X: nothing" test ! -s "$r/trace" -a ! -e "$r/run/kiln/mainboard" -a ! -s "$T/out"
# The log on /data is trimmed at start (64 KiB)
r=$(newroot Creator5 1 0)
mkdir -p "$r/data/ad5x/kiln-log"
i=0; while [ $i -lt 2000 ]; do echo "2026-12-08 00:00:00 an old line of the log, $i"; i=$((i + 1)); done \
	> "$r/data/ad5x/kiln-log/mainboard-reset.log"
s59 start
check "S59: log trimmed" test "$(wc -c < "$r/data/ad5x/kiln-log/mainboard-reset.log")" -le 66000

if [ $fails -gt 0 ]; then
	echo "$fails failed"
	exit 1
fi
echo "all passed"
