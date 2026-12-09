# Kiln OS printer description (docs/printers.md): follow and merge the
# chain of printer.conf files. Sourced by board/common/post-build.sh and
# tools (check_printers.py runs it with sh). POSIX sh.
#
# kiln_desc_file BOARD NAME: the description file of NAME, a folder under
#   BOARD (buildroot/board) or a variant "PRINTER/VARIANT"
#   (BOARD/PRINTER/variants/VARIANT.conf)
# kiln_desc_chain BOARD NAME: the files from the root (common) down to
#   NAME, one per line; fails on a missing file or a loop
# kiln_desc_merge BOARD NAME: every key of the root, in the root's order,
#   with its merged value, as KEY='value' lines (the image's copy);
#   KILN_DT_KNOWN is kiln_desc_known's
# kiln_desc_known BOARD: every KILN_DT_COMPATIBLE string a description
#   under BOARD sets (printers and variants), sorted, space-separated

kiln_desc_file() {
	case $2 in
	*/*) echo "$1/${2%%/*}/variants/${2#*/}.conf" ;;
	*) echo "$1/$2/printer.conf" ;;
	esac
}

kiln_desc_chain() {
	_kd_name=$2 _kd_out= _kd_n=0
	while [ -n "$_kd_name" ]; do
		_kd_f=$(kiln_desc_file "$1" "$_kd_name")
		[ -f "$_kd_f" ] || { echo "printer-desc: no $_kd_f" >&2; return 1; }
		_kd_n=$((_kd_n + 1))
		[ $_kd_n -le 16 ] || { echo "printer-desc: $2: parent loop" >&2; return 1; }
		_kd_out="$_kd_f
$_kd_out"
		_kd_name=$(sed -n 's/^KILN_PARENT=//p' "$_kd_f" | tail -1 | tr -d "\"'")
	done
	printf '%s' "$_kd_out"
}

kiln_desc_known() {
	for _kd_f in "$1"/*/printer.conf "$1"/*/variants/*.conf; do
		[ -f "$_kd_f" ] || continue
		sed -n 's/^KILN_DT_COMPATIBLE=//p' "$_kd_f" | tr -d "\"'"
	done | tr ' ' '\n' | sed '/^$/d' | sort -u | tr '\n' ' ' | sed 's/ $//'
}

kiln_desc_merge() {
	_kd_chain=$(kiln_desc_chain "$1" "$2") || return 1
	_kd_known=$(kiln_desc_known "$1")
	(
		for _kd_f in $_kd_chain; do
			# shellcheck source=/dev/null
			. "$_kd_f" || exit 1
		done
		# shellcheck disable=SC2034 # printed by the loop below (eval)
		KILN_DT_KNOWN=$_kd_known
		_kd_root=$(echo "$_kd_chain" | head -1)
		for _kd_k in $(sed -n 's/^\(KILN_[A-Z0-9_]*\)=.*/\1/p' "$_kd_root"); do
			eval "_kd_v=\${$_kd_k}"
			# shellcheck disable=SC2154 # set by the eval above
			printf "%s='%s'\n" "$_kd_k" "$_kd_v"
		done
	)
}
