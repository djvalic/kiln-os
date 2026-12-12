# shellcheck shell=sh
# shellcheck disable=SC2034 # settings for the scripts that source this
# Shared by the printer stack's init scripts (sourced).
PRINTER_USER=klipper
PRINTER_HOME=/home/klipper
# /home/klipper/printer_data is a link to this (image)
PD=/data/printer_data

KLIPPY_CPU=auto
KLIPPY_NICE=-10
OTHERS_AVOID_KLIPPY_CPU=yes
HOST_MCU=yes
DISPLAY=yes
DISPLAY_NICE=19
MOONRAKER_NICE=5
# Who the kernel kills first if memory runs out (no swap): never klippy or
# the host MCU while Moonraker or the display service can go
KLIPPY_OOM=-900
HOST_MCU_OOM=-900
MOONRAKER_OOM=100
DISPLAY_OOM=300
CAMERA=auto
CAMERA_RESOLUTION=1280x720
CAMERA_FPS=15
CAMERA_CONTROLS=
CAMERA_EXTRA=
CAMERA_NICE=10
CAMERA_OOM=500
[ -f /etc/neptune/printer.conf ] && . /etc/neptune/printer.conf
[ -f /data/neptune/printer.conf ] && . /data/neptune/printer.conf

# Expand a CPU list ("1,3-4") to one CPU number per line
cpu_list() {
	echo "$1" | tr ',' '\n' | while IFS=- read -r a b; do
		case "$a" in ''|*[!0-9]*) continue ;; esac
		[ -n "$b" ] || b=$a
		i=$a
		while [ "$i" -le "$b" ]; do echo "$i"; i=$((i + 1)); done
	done
}

# The CPU klippy runs on (a taskset -c list), or nothing for no pinning
klippy_cpu() {
	case "$KLIPPY_CPU" in
	none|'') ;;
	auto)
		iso=$(tr ' ' '\n' < /proc/cmdline | sed -n 's/^isolcpus=//p' | tail -n1)
		# isolcpus=[flag,...,]cpu-list: drop the flags (domain, managed_irq, nohz)
		iso=$(echo "$iso" | tr ',' '\n' | grep '^[0-9]' | paste -sd, -)
		[ -n "$iso" ] && cpu_list "$iso" | tail -n1
		;;
	*) echo "$KLIPPY_CPU" ;;
	esac
}

# Every online CPU except klippy's, as a taskset -c list (empty: no limit)
other_cpus() {
	[ "$OTHERS_AVOID_KLIPPY_CPU" = yes ] || return 0
	k=$(klippy_cpu)
	[ -n "$k" ] || return 0
	all=$(cpu_list "$(cat /sys/devices/system/cpu/online)")
	rest=$(echo "$all" | grep -vxF "$(cpu_list "$k")" | paste -sd, -)
	echo "$rest"
}

# Wait up to $2 seconds for the path $1 to exist
wait_for() {
	i=0
	while [ ! -e "$1" ] && [ $i -lt $(($2 * 10)) ]; do
		usleep 100000; i=$((i + 1))
	done
	[ -e "$1" ]
}

# Set the OOM-killer score of the process in pid file $1 to $2
oom_adjust() {
	p=$(cat "$1" 2>/dev/null) && [ -n "$p" ] && echo "$2" > "/proc/$p/oom_score_adj" 2>/dev/null
}

# Supervision (docs/decisions/0010-health-and-supervision.md). An init
# script's "start" runs "$0 supervise" in the background as root (pid file
# /run/<name>.sup.pid); that calls
#   supervise NAME STOPSIG PIDFILE command...
# which runs the command (a start-stop-daemon -S line without -b, so the
# service replaces it and keeps its pid) in the background, writes its pid
# to PIDFILE, calls the script's svc_post PID (CPU mask, OOM score), and
# restarts it when it exits: after 2 s, doubling up to 60 s, back to 2 s
# once it has run 5 minutes. stdout/stderr (tracebacks) go to
# printer_data/logs/<name>-stdout.log (256 KB, one old copy). SIGTERM or
# SIGINT stops the service with STOPSIG and ends the loop.
SUPERVISE_LOG_MAX=262144
# For start-stop-daemon -S under supervise: a pid file that never exists, so
# its "already running" check can't match (the real pid file briefly holds
# the launcher's own pid, which is BusyBox, like taskset)
SSD_NOCHECK=/run/neptune/ssd-nocheck.pid
supervise() {
	_n=$1 _sig=$2 _pf=$3
	shift 3
	_log=$PD/logs/$_n-stdout.log
	[ -d "$PD/logs" ] || _log=/var/log/$_n-stdout.log
	_stop=0 _delay=2 _cpid=
	trap '_stop=1; [ -n "$_cpid" ] && kill -"$_sig" "$_cpid" 2>/dev/null' TERM INT
	while [ "$_stop" = 0 ]; do
		if [ -f "$_log" ] && [ "$(wc -c < "$_log")" -gt "$SUPERVISE_LOG_MAX" ]; then
			mv -f "$_log" "$_log.1"
		fi
		echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) starting $_n" >> "$_log"
		rm -f "$_pf"
		"$@" >> "$_log" 2>&1 &
		_cpid=$!
		echo "$_cpid" > "$_pf"
		_t0=$(cut -d. -f1 /proc/uptime)
		command -v svc_post >/dev/null && svc_post "$_cpid"
		# wait returns early when a trapped signal arrives: wait until it is gone
		wait "$_cpid"; _rc=$?
		while kill -0 "$_cpid" 2>/dev/null; do wait "$_cpid"; _rc=$?; done
		rm -f "$_pf"
		_cpid=
		[ "$_stop" = 0 ] || break
		_up=$(( $(cut -d. -f1 /proc/uptime) - _t0 ))
		[ "$_up" -lt 300 ] || _delay=2
		echo "=== $_n exited (status $_rc after ${_up} s), restarting in $_delay s" >> "$_log"
		logger -t neptune-service "$_n exited (status $_rc after ${_up} s), restarting in $_delay s"
		sleep "$_delay" &
		wait $!
		_delay=$((_delay * 2)); [ "$_delay" -le 60 ] || _delay=60
	done
	trap - TERM INT
}

# start/stop for a supervised service: $1 name, $2 child pid file
supervised_start() {
	if start-stop-daemon -K -t -q -p "/run/$1.sup.pid"; then echo "$1: already running"; return 0; fi
	start-stop-daemon -S -b -m -p "/run/$1.sup.pid" -x /bin/sh -- "$0" supervise
}
supervised_stop() {
	stop_pidfile "/run/$1.sup.pid" TERM
	# the supervisor was killed before its service ended: stop that too
	[ -f "$2" ] && stop_pidfile "$2" TERM
	return 0
}

# Stop a start-stop-daemon service by pid file: SIGINT/TERM, wait, KILL
stop_pidfile() {
	pid=$1 sig=${2:-TERM}
	start-stop-daemon -K -q -p "$pid" -s "$sig"
	for i in 1 2 3 4 5 6 7 8 9 10; do
		start-stop-daemon -K -t -q -p "$pid" || break
		sleep 1
	done
	# still there after 10 s: kill it (BusyBox warns if it is already gone)
	start-stop-daemon -K -t -q -p "$pid" && start-stop-daemon -K -q -p "$pid" -s KILL
	rm -f "$pid"
}
