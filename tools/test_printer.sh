#!/bin/sh
# Every test for one printer, in one command (CONTRIBUTING.md "Tests"): the lines
# of tools/tests.list whose printers are "all" or PRINTER. Python tests run
# with python3, bash scripts with bash, others with sh. A test not in this
# tree is reported and skipped. Ends 1 when a test failed.
# usage: tools/test_printer.sh PRINTER     (tools/check_printers.py --list)
#        tools/test_printer.sh --list PRINTER   the tests, without running
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
list=
[ "${1:-}" = --list ] && { list=1; shift; }
P=${1:?usage: tools/test_printer.sh [--list] PRINTER}
python3 "$HERE/check_printers.py" --list | grep -qx "$P" ||
	{ echo "test_printer: no printer $P (tools/check_printers.py --list)" >&2; exit 2; }
# As root (a builder container), each test runs as an unprivileged user
# instead: several refuse root on purpose (the scripts under test would
# then write to the real /sys and /run, or a case needs a user that can't
# write a file). The user: KILN_TEST_USER (a name or a number), else the
# owner of this tree when that is not root, else nobody. setpriv
# (util-linux) drops the rights.
AS=
if [ "$(id -u)" = 0 ] && [ -z "$list" ]; then
	u=${KILN_TEST_USER:-$(stat -c %u "$HERE/tests.list")}
	[ "$u" = 0 ] && u=nobody
	command -v setpriv >/dev/null ||
		{ echo "test_printer: as root the tests run as $u, through setpriv (util-linux): not found" >&2; exit 2; }
	uid=$(id -u "$u" 2>/dev/null) || uid=$u
	gid=$(id -g "$u" 2>/dev/null) || gid=$uid
	case $uid$gid in *[!0-9]*) echo "test_printer: no user $u (KILN_TEST_USER)" >&2; exit 2 ;; esac
	AS="setpriv --reuid=$uid --regid=$gid --clear-groups"
	# shellcheck disable=SC2086,SC2016
	$AS sh -c 'test -r "$1" && test -x "$2"' sh "$HERE/tests.list" "$HERE" ||
		{ echo "test_printer: user $uid can't read $HERE: set KILN_TEST_USER to one that can" >&2; exit 2; }
	# the build output some tests add to is that user's: the SimpleFOC,
	# stepglue and stage C tests fetch and build in firmware/builds/,
	# where build_mcu.sh run as root leaves root's folders
	B=$(dirname "$HERE")/firmware/builds
	{ mkdir -p "$B" && chown -R "$uid:$gid" "$B"; } ||
		{ echo "test_printer: can't give $B to user $uid" >&2; exit 2; }
	# HOME stays when that user can use it (a builder's HOME holds the
	# SDK and caches some tests look for), else a fresh one
	# shellcheck disable=SC2086,SC2016
	if ! $AS sh -c 'test -w "$HOME" && test -x "$HOME"' 2>/dev/null; then
		# the Ingenic SDK there is still found (test_kernel66_dts.sh)
		[ -z "${SDK:-}" ] && [ -d "${HOME:-/nonexistent}/workspace/ingenic-sdk-6.6" ] &&
			export SDK="$HOME/workspace/ingenic-sdk-6.6"
		TEST_HOME=$(mktemp -d)
		trap 'rm -rf "$TEST_HOME"' EXIT
		chown "$uid:$gid" "$TEST_HOME"
		AS="$AS env HOME=$TEST_HOME"
	fi
	# git in folders root made (build_mcu.sh's Klipper and SimpleFOC
	# checkouts) would stop as "dubious ownership" for that user
	if [ -z "${GIT_CONFIG_COUNT:-}" ]; then
		export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0='*'
	fi
	echo "== as root: the tests run as user $uid, group $gid"
fi
failed= ran=0 missing=0
while read -r file rest; do
	case $file in ''|'#'*) continue ;; esac
	printers=${rest%%--*}
	args=
	case $rest in *--*) args=${rest#*--} ;; esac
	hit=
	for p in $printers; do
		[ "$p" = all ] || [ "$p" = "$P" ] && hit=1
	done
	[ -n "$hit" ] || continue
	if [ -n "$list" ]; then echo "$file"; continue; fi
	t=$HERE/$file
	if [ ! -f "$t" ]; then
		echo "== $file: not in this tree, skipped"
		missing=$((missing + 1))
		continue
	fi
	case $file in
	*.py) run=python3 ;;
	*) if head -1 "$t" | grep -q bash; then run="bash"; else run="sh"; fi ;;
	esac
	echo "== $file"
	# shellcheck disable=SC2086,SC2016
	if $AS $run "$t" $args; then :; else failed="$failed $file"; fi
	ran=$((ran + 1))
done < "$HERE/tests.list"
[ -n "$list" ] && exit 0
echo "== $P: $ran run, $missing not in this tree${failed:+, failed:$failed}"
[ -z "$failed" ]
