#!/bin/sh
# Every test for one printer, in one command (docs/printers.md): the lines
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
	# shellcheck disable=SC2086
	if $run "$t" $args; then :; else failed="$failed $file"; fi
	ran=$((ran + 1))
done < "$HERE/tests.list"
[ -n "$list" ] && exit 0
echo "== $P: $ran run, $missing not in this tree${failed:+, failed:$failed}"
[ -z "$failed" ]
