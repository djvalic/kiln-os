#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copy the stock (Flashforge) files a printer's manifest lists into a local,
# git-ignored folder, and check them against the manifest's hashes
# (docs/stock-files.md). Nothing of Flashforge's is ever committed: the
# manifest (buildroot/board/PRINTER/stock-files.txt) holds names, paths,
# sizes and hashes only.
#
# usage: tools/extract-stock-files.sh [-o DIR] [--force] [--passfile FILE]
#            PRINTER SOURCE
#   PRINTER   a printer id (tools/check_printers.py --list)
#   SOURCE    where the stock files are, one of:
#     ssh:HOST          a printer running stock, over SSH (root login, as
#                       zMod gives it); only reading commands run there
#                       (test, cat, grep, sed, dd if=)
#     DIR               a backup folder: the partitions as NAME.img (as
#                       ad5x-backup saves them, also split NAME.img.000 ...)
#                       or as folders NAME/ (mounted or copied trees:
#                       usershare/, userdata/, rootfs/), boot.img for the
#                       first MiB; or a folder holding one whole-eMMC image
#     FILE.img[.gz]     a whole-eMMC image (a dd of /dev/mmcblk0 from 0, at
#                       least up to the last partition), gzip'ed or not
#     FILE.tgz|FILE.tar[.*]  a Flashforge update package (encrypted as
#                       Flashforge ships it, or already decrypted): only the
#                       entries with a package member are in one
#   -o DIR        where to put them (default stock/PRINTER in the
#                 repository, git-ignored); files keep their place in the
#                 source (usershare/PROGRAM/control/1.2.9/eBoard.hex,
#                 part/kernel.img, package/control-1.2.9/eBoard.hex)
#   --force       replace DIR when an earlier run made it (EXTRACTED.txt)
#   --passfile F  an encrypted package's password, from the first line of F
#                 (or KILN_FF_DECRYPT: a command that decrypts stdin to
#                 stdout, such as the recovery OS's ad5x-ff-decrypt)
#
# Every manifest entry gets one line: ok (its hash matched), copied (no
# hash to check: unknown, or per unit), MISMATCH (not the manifest's
# hash or size; the copy is kept for a look), MISSING, or skipped (not in
# this kind of source). DIR/EXTRACTED.txt keeps the report, DIR/SHA256SUMS
# the copies' hashes. Exit 0 when nothing is missing or mismatched, 1 when
# something is, 2 for a usage or source error.
#
# Read-only on the source: files are read with cat, debugfs (read-only, -c)
# and unsquashfs -cat, partitions with dd if=. Everything written goes into
# DIR (its .work/ for unpacked images and packages, removed at the end).
#
# Needs bash, coreutils, python3 (partition tables); debugfs (e2fsprogs)
# and unsquashfs (squashfs-tools) for files inside partition images; tar,
# xz and gzip for packages; openssl for an encrypted one with --passfile.
# Test overrides: KILN_SSH (the ssh command, default
# "ssh -o BatchMode=yes"), KILN_STOCK_REMOTE_ROOT (a prefix for every path
# on the SSH host).
set -u -o pipefail
umask 022
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)

die() { echo "extract-stock-files: $*" >&2; exit 2; }
usage() { sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit "${1:-2}"; }

OUT= force= passfile=
while [ $# -gt 0 ]; do
	case $1 in
	-o) [ $# -ge 2 ] || usage; OUT=$2; shift ;;
	--force) force=1 ;;
	--passfile) [ $# -ge 2 ] || usage; passfile=$2; shift ;;
	-h|--help) usage 0 ;;
	-*) usage ;;
	*) break ;;
	esac
	shift
done
[ $# = 2 ] || usage
PRINTER=$1 SRC=$2
MANIFEST=$REPO/buildroot/board/$PRINTER/stock-files.txt
[ -f "$MANIFEST" ] || die "no manifest for '$PRINTER' ($MANIFEST)"
OUT=${OUT:-$REPO/stock/$PRINTER}

# --- the target folder: ours alone ---------------------------------------
case $OUT in /*) ;; *) OUT=$PWD/$OUT ;; esac
if [ -e "$OUT" ]; then
	[ -d "$OUT" ] || die "$OUT is not a folder"
	if [ -n "$(ls -A "$OUT")" ]; then
		[ -f "$OUT/EXTRACTED.txt" ] ||
			die "$OUT holds files this tool didn't put there: pick another -o"
		[ -n "$force" ] || die "$OUT is from an earlier run: --force replaces it"
	fi
fi
SSH_HOST=
case $SRC in
ssh:*) SSH_HOST=${SRC#ssh:}; [ -n "$SSH_HOST" ] || usage ;;
*) [ -e "$SRC" ] || die "no source $SRC"
   s=$(realpath "$SRC") o=$(realpath -m "$OUT")
   case "$o/" in "$s/"*) die "the target $OUT is inside the source" ;; esac
   case "$s/" in "$o/"*) die "the source is inside the target $OUT" ;; esac ;;
esac
if [ -n "$force" ] && [ -f "$OUT/EXTRACTED.txt" ]; then
	rm -rf "${OUT:?}"
fi
made=
[ -d "$OUT" ] || made=1
mkdir -p "$OUT" || die "can't make $OUT"
OUT=$(cd "$OUT" && pwd)
WORK=$OUT/.work
mkdir -p "$WORK"
export TMPDIR=$WORK
# A run that stops before its report leaves the target as it found it
# (empty, or not there): the folder is ours, or was empty (above)
cleanup() {
	rm -rf "$WORK"
	if [ ! -f "$OUT/EXTRACTED.txt" ]; then
		find "$OUT" -mindepth 1 -delete 2>/dev/null
		[ -n "$made" ] && rmdir "$OUT" 2>/dev/null
	fi
	return 0
}
trap cleanup EXIT

# --- helpers ------------------------------------------------------------
# u32be FILE OFF / u64le FILE OFF
u32be() { od -An -tu1 -j "$2" -N 4 "$1" | awk '{ print (($1 * 256 + $2) * 256 + $3) * 256 + $4 }'; }
u64le() { od -An -tu1 -j "$2" -N 8 "$1" | awk '{ v = 0; for (i = NF; i >= 1; i--) v = v * 256 + $i; printf "%.0f\n", v }'; }
fsize() { stat -L -c %s "$1"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
q() {	# single-quote for a remote shell; names with a quote are refused
	case $1 in *"'"*) return 1 ;; esac
	printf "'%s'" "$1"
}

# --- the source ------------------------------------------------------------
# KIND: ssh, dir, image or package. A file system (usershare, userdata,
# rootfs) is reached as tree:DIR (local), remote:DIR (SSH), ext4:IMG:OFF or
# squashfs:IMG:OFF; a partition as file:IMG:OFF:SIZE or remote:NAME.
KIND= DISK= PKG=
declare -A PARTS	# NAME -> "IMG OFF SIZE"
SSH_CMD=${KILN_SSH:-ssh -o BatchMode=yes}
RROOT=${KILN_STOCK_REMOTE_ROOT:-}

rsh() {	# run a command on the SSH host
	# shellcheck disable=SC2086
	$SSH_CMD "$SSH_HOST" "$1"
}

gpt_parts() {	# IMG -> NAME OFFSET SIZE lines, from the primary GPT
	python3 -I - "$1" <<'PY'
import struct, sys
with open(sys.argv[1], "rb") as f:
    f.seek(512)
    h = f.read(92)
    if h[:8] != b"EFI PART":
        sys.exit(1)
    lba, n, size = struct.unpack("<QII", h[72:88])
    f.seek(lba * 512)
    for _ in range(min(n, 128)):
        e = f.read(size)
        if e[:16] == b"\0" * 16:
            continue
        first, last = struct.unpack("<QQ", e[32:48])
        name = e[56:128].decode("utf-16-le", "replace").rstrip("\0")
        if name and " " not in name:
            print(name, first * 512, (last - first + 1) * 512)
PY
}

use_image() {	# a whole-eMMC image: its partitions
	img=$1
	case $img in
	*.gz) echo "unpacking $img (once, into $WORK)"
	      gzip -dc < "$img" > "$WORK/disk.img" || die "can't unpack $img"
	      img=$WORK/disk.img ;;
	esac
	gpt=$(gpt_parts "$img") || die "$1: no GPT (not a whole-eMMC image?)"
	while read -r n o s; do PARTS[$n]="$img $o $s"; done <<< "$gpt"
	DISK=$img
}

case $SRC in
ssh:*) KIND=ssh
	rsh "test -d $(q "$RROOT/usr/prog")" ||
		die "$SSH_HOST: no stock /usr/prog (not reachable, or not running stock)" ;;
*)
	if [ -d "$SRC" ]; then
		KIND=dir
		have=
		for f in "$SRC"/*.img "$SRC"/*.img.000; do
			[ -f "$f" ] || continue
			n=${f##*/}; n=${n%.000}; n=${n%.img}
			[ "$n" = boot ] && continue
			if [ "${f%.000}" != "$f" ]; then
				cat "${f%.000}".[0-9][0-9][0-9] > "$WORK/$n.img" || die "can't join $f"
				f=$WORK/$n.img
			fi
			PARTS[$n]="$f 0 $(fsize "$f")"; have=1
		done
		if [ -z "$have" ]; then
			for f in "$SRC"/*.img.gz "$SRC"/*.img; do
				[ -f "$f" ] || continue
				case $f in *.img) gpt_parts "$f" >/dev/null 2>&1 || continue ;; esac
				use_image "$f"; break
			done
		fi
	elif [ -f "$SRC" ]; then
		case $SRC in
		*.tgz|*.tar|*.tar.*) KIND=package PKG=$SRC ;;
		*) KIND=image; use_image "$SRC" ;;
		esac
	else
		die "$SRC is neither a folder nor a file"
	fi ;;
esac

declare -A FSD	# file system -> how to reach it
fs_desc() {	# NAME -> FSD[NAME]
	n=$1
	[ -n "${FSD[$n]+x}" ] && return
	d=none
	case $KIND in
	ssh) case $n in
	     usershare) d=remote:$RROOT/usr/prog ;;
	     userdata) d=remote:$RROOT/usr/data ;;
	     rootfs) d=remote:$RROOT ;;
	     esac ;;
	*) if [ "$KIND" = dir ] && [ -d "$SRC/$n" ]; then
		d=tree:$(cd "$SRC/$n" && pwd)
	   else
		cands=$n
		[ "$n" = rootfs ] && cands="rootfs rootfs2"	# stock's root, either slot
		for c in $cands; do
			[ -n "${PARTS[$c]+x}" ] || continue
			read -r img off _ <<< "${PARTS[$c]}"
			if [ "$(od -An -c -j "$off" -N 4 "$img" | tr -d ' ')" = hsqs ]; then
				d=squashfs:$img:$off; break
			elif [ "$(od -An -tx1 -j $((off + 1080)) -N 2 "$img" | tr -d ' ')" = 53ef ]; then
				d=ext4:$img:$off; break
			fi
		done
	   fi ;;
	esac
	FSD[$n]=$d
}

dbg() {	# IMG OFF REQUEST: debugfs, read-only, on the file system at OFF
	debugfs -c -R "$3" "$1?offset=$2" 2>/dev/null
}

# fs_ls DESC DIR: "TYPE NAME" lines (TYPE d, f or l; on the SSH host a
# link counts as what it points to: the printer's own paths)
fs_ls() {
	desc=$1 dir=$2
	case $desc in
	tree:*)
		(cd "${desc#tree:}$dir" 2>/dev/null || exit 0
		 for f in * .*; do
			case $f in .|..) continue ;; esac
			if [ -L "$f" ]; then echo "l $f"
			elif [ -d "$f" ]; then echo "d $f"
			elif [ -e "$f" ]; then echo "f $f"
			fi
		 done) ;;
	remote:*)
		rsh "cd $(q "${desc#remote:}$dir") 2>/dev/null || exit 0; for f in * .*; do case \$f in .|..) continue ;; esac; if [ -d \"\$f\" ]; then echo \"d \$f\"; elif [ -e \"\$f\" ]; then echo \"f \$f\"; fi; done" ;;
	ext4:*)
		IFS=: read -r _ img off <<< "$desc"
		dbg "$img" "$off" "ls -p $dir" | awk -F/ 'NF >= 6 && $6 != "." && $6 != ".." {
			t = substr($3, 1, 2); print (t == "04" ? "d" : t == "12" ? "l" : "f"), $6 }' ;;
	squashfs:*)
		IFS=: read -r _ img off <<< "$desc"
		sub=${dir#/}; sub=${sub%/}
		# shellcheck disable=SC2086
		unsquashfs -o "$off" -lls "$img" ${sub:+"$sub"} 2>/dev/null |
			awk -v d="squashfs-root/${sub:+$sub/}" '
			index($6, d) == 1 {
				rest = substr($6, length(d) + 1)
				if (rest == "" || index(rest, "/")) next
				t = substr($1, 1, 1); print (t == "d" ? "d" : t == "l" ? "l" : "f"), rest }' ;;
	esac
}

# fs_link DESC PATH: a symlink's target
fs_link() {
	desc=$1 p=$2
	case $desc in
	tree:*) readlink "${desc#tree:}$p" ;;
	ext4:*) IFS=: read -r _ img off <<< "$desc"
		dbg "$img" "$off" "stat $p" | sed -n 's/^Fast link dest: "\(.*\)"$/\1/p' ;;
	squashfs:*) IFS=: read -r _ img off <<< "$desc"
		unsquashfs -o "$off" -lls "$img" "${p#/}" 2>/dev/null |
			sed -n "s|.* squashfs-root${p} -> ||p" | head -n 1 ;;
	esac
}

# fs_type DESC PATH: d, f, l or nothing
fs_type() {
	p=$2
	[ "$p" = / ] && { echo d; return; }
	fs_ls "$1" "${p%/*}/" | awk -v n="${p##*/}" '$2 == n { print $1; exit }'
}

# fs_real DESC PATH: PATH with its symlinks followed inside the file system
fs_real() {
	desc=$1 p=$2 n=0
	case $desc in remote:*) echo "$p"; return ;; esac	# the printer's own paths
	while [ "$(fs_type "$desc" "$p")" = l ]; do
		n=$((n + 1)); [ $n -le 8 ] || return 1
		t=$(fs_link "$desc" "$p") || return 1
		case $t in /*) p=$t ;; *) p=${p%/*}/$t ;; esac
	done
	echo "$p"
}

# fs_cat DESC PATH > OUT
fs_cat() {
	desc=$1 p=$2
	case $desc in
	tree:*) cat "${desc#tree:}$p" ;;
	remote:*) rsh "cat $(q "${desc#remote:}$p")" ;;
	ext4:*) IFS=: read -r _ img off <<< "$desc"
		debugfs -c -R "cat $p" "$img?offset=$off" 2>/dev/null ;;
	squashfs:*) IFS=: read -r _ img off <<< "$desc"
		unsquashfs -o "$off" -cat "$img" "${p#/}" 2>/dev/null ;;
	esac
}

# resolve DESC PATTERN: the path a pattern names (a * component picks the
# highest version that holds the rest), or nothing
resolve() {
	desc=$1 pat=${2#/}
	_resolve "$desc" "" "$pat"
}
_resolve() {
	local desc=$1 have=$2 rest=$3 comp tail m
	comp=${rest%%/*}
	tail=
	[ "$comp" != "$rest" ] && tail=${rest#*/}
	case $comp in
	*[*?[]*)
		# shellcheck disable=SC2254
		for m in $(fs_ls "$desc" "$have/" | while read -r _ name; do
				case $name in $comp) echo "$name" ;; esac
			done | sort -rV); do
			if [ -z "$tail" ]; then echo "$have/$m"; return 0; fi
			_resolve "$desc" "$have/$m" "$tail" && return 0
		done
		return 1 ;;
	*)
		if [ -z "$tail" ]; then echo "$have/$comp"; return 0; fi
		_resolve "$desc" "$have/$comp" "$tail" ;;
	esac
}

# part_read NAME OFF LEN > OUT (LEN empty: the whole partition)
part_read() {
	name=$1 off=$2 len=$3
	if [ "$KIND" = ssh ]; then
		count=$(( (off % 512 + len + 511) / 512 ))
		rsh "d=; for u in $(q "$RROOT")/sys/class/block/*/uevent; do grep -qx PARTNAME=$name \"\$u\" 2>/dev/null || continue; d=$(q "$RROOT")/dev/\$(sed -n 's/^DEVNAME=//p' \"\$u\"); break; done; [ -n \"\$d\" ] && dd if=\"\$d\" bs=512 skip=$((off / 512)) count=$count 2>/dev/null" |
			tail -c +$((off % 512 + 1)) | head -c "$len"
		return
	fi
	[ -n "${PARTS[$name]+x}" ] || return 1
	read -r img poff psize <<< "${PARTS[$name]}"
	[ -n "$len" ] || len=$psize
	[ $((off + len)) -le "$psize" ] || return 1
	dd if="$img" bs=65536 iflag=skip_bytes,count_bytes skip=$((poff + off)) count="$len" 2>/dev/null
}
part_exists() {
	if [ "$KIND" = ssh ]; then
		rsh "grep -qx PARTNAME=$1 $(q "$RROOT")/sys/class/block/*/uevent 2>/dev/null"
	else
		[ -n "${PARTS[$1]+x}" ]
	fi
}
disk_read() {	# OFF LEN > OUT: the eMMC from its start
	off=$1 len=$2
	if [ "$KIND" = ssh ]; then
		rsh "dd if=$(q "$RROOT/dev/mmcblk0") bs=512 skip=$((off / 512)) count=$(( (off % 512 + len + 511) / 512 )) 2>/dev/null" |
			tail -c +$((off % 512 + 1)) | head -c "$len"
	elif [ -n "$DISK" ]; then
		dd if="$DISK" bs=65536 iflag=skip_bytes,count_bytes skip="$off" count="$len" 2>/dev/null
	elif [ "$KIND" = dir ] && [ "$off" = 0 ] && [ -f "$SRC/boot.img" ] &&
		[ "$(fsize "$SRC/boot.img")" -ge "$len" ]; then
		head -c "$len" "$SRC/boot.img"
	else
		return 1
	fi
}

# --- the package -------------------------------------------------------------
PKG_TAR=
pkg_open() {
	[ -n "$PKG_TAR" ] && return 0
	if [ "$(head -c 8 "$PKG")" = Salted__ ]; then
		if [ -n "${KILN_FF_DECRYPT:-}" ]; then
			# shellcheck disable=SC2086
			$KILN_FF_DECRYPT < "$PKG" > "$WORK/pkg.tar"
		elif [ -n "$passfile" ]; then
			openssl des3 -d -md md5 -salt -pass "file:$passfile" -in "$PKG" -out "$WORK/pkg.tar" 2>/dev/null
		else
			die "$PKG is encrypted: give --passfile FILE (Flashforge's update password) or KILN_FF_DECRYPT"
		fi || die "can't decrypt $PKG (wrong password?)"
		PKG_TAR=$WORK/pkg.tar
	else
		PKG_TAR=$PKG
	fi
	tar -tf "$PKG_TAR" > "$WORK/pkg.list" 2>/dev/null || die "$PKG: not a tar package"
}
# pkg_get PARTGLOB MEMBER OUT: sets PKG_WHERE (package/PART/MEMBER)
pkg_get() {
	glob=$1 member=$2 out=$3
	pkg_open
	# shellcheck disable=SC2254
	part=$(while read -r m; do
			b=${m##*/}
			case $b in $glob) echo "$m" ;; esac
		done < "$WORK/pkg.list" | sort -V | tail -n 1)
	[ -n "$part" ] || return 1
	b=${part##*/}
	inner=$WORK/parts/$b
	if [ ! -f "$inner" ]; then
		mkdir -p "$WORK/parts"
		tar -xOf "$PKG_TAR" "$part" > "$inner" 2>/dev/null || return 1
		tar -tf "$inner" > "$inner.list" 2>/dev/null || return 1
	fi
	m=$(grep -E "(^|/)$(printf '%s' "$member" | sed 's/[.[\*^$]/\\&/g')\$" "$inner.list" | head -n 1)
	[ -n "$m" ] || return 1
	PKG_WHERE=package/${b%%.tar*}/$member
	tar -xOf "$inner" "$m" > "$out" 2>/dev/null
}

# --- the entries ------------------------------------------------------------
REPORT=$WORK/report
: > "$REPORT"
: > "$WORK/sums"
nok=0 ncopied=0 nbad=0 nmiss=0 nskip=0
note() {	# STATUS LOCATION WHERE DETAIL
	printf '%-9s %s%s%s\n' "$1" "$2" "${3:+ -> $3}" "${4:+ ($4)}" | tee -a "$REPORT"
	case $1 in
	ok) nok=$((nok + 1)) ;;
	copied) ncopied=$((ncopied + 1)) ;;
	MISMATCH) nbad=$((nbad + 1)) ;;
	MISSING) nmiss=$((nmiss + 1)) ;;
	skipped) nskip=$((nskip + 1)) ;;
	esac
}
# verdict FILE SIZE SHA LOCATION WHERE
verdict() {
	f=$1 size=$2 want=$3 loc=$4 where=$5
	got=$(sha "$f") n=$(fsize "$f")
	echo "$got  $where" >> "$WORK/sums"
	case $want in
	varies) note copied "$loc" "$where" "per unit, $n bytes" ;;
	-) if [ "$size" = - ] || [ "$size" = varies ] || [ "$size" = "$n" ]; then
		note copied "$loc" "$where" "no hash in the manifest, $n bytes"
	   else
		note MISMATCH "$loc" "$where" "$n bytes, the manifest says $size"
	   fi ;;
	*) case ",$want," in
	   *",$got,"*) note ok "$loc" "$where" ;;
	   *) note MISMATCH "$loc" "$where" "sha256 $got, $n bytes: not the manifest's" ;;
	   esac ;;
	esac
}

# the manifest on fd 3: ssh and the rest keep their own stdin
while read -r loc size want pkg _users _purpose <&3; do
	case $loc in ''|'#'*) continue ;; esac
	tmp=$WORK/file
	rm -f "$tmp"
	if [ "$KIND" = package ]; then
		if [ "$pkg" = - ]; then
			note skipped "$loc" "" "not in an update package"
			continue
		fi
		PKG_WHERE=
		if pkg_get "${pkg%%:*}" "${pkg#*:}" "$tmp"; then
			mkdir -p "$OUT/${PKG_WHERE%/*}"
			mv "$tmp" "$OUT/$PKG_WHERE"
			verdict "$OUT/$PKG_WHERE" "$size" "$want" "$loc" "$PKG_WHERE"
		else
			note MISSING "$loc" "" "package member $pkg"
		fi
		continue
	fi
	case $loc in
	usershare:/*|userdata:/*|rootfs:/*)
		fs=${loc%%:*} pat=${loc#*:}
		fs_desc "$fs"
		desc=${FSD[$fs]}
		if [ "$desc" = none ]; then
			note MISSING "$loc" "" "no $fs in this source"
			continue
		fi
		p=$(resolve "$desc" "$pat") && p=$(fs_real "$desc" "$p") &&
			[ "$(fs_type "$desc" "$p")" = f ] || { note MISSING "$loc"; continue; }
		where=$fs$p
		fs_cat "$desc" "$p" > "$tmp" || { note MISSING "$loc" "" "unreadable"; continue; } ;;
	part:*)
		IFS=: read -r _ name how <<< "$loc"
		where=part/$name.img
		part_exists "$name" || { note MISSING "$loc" "" "no partition $name"; continue; }
		case $how in
		uimage)
			part_read "$name" 0 64 > "$WORK/head"
			if [ "$(od -An -tx1 -N 4 "$WORK/head" | tr -d ' ')" != 27051956 ]; then
				note MISSING "$loc" "" "no uImage in $name"; continue
			fi
			len=$(( $(u32be "$WORK/head" 12) + 64 )) ;;
		squashfs)
			part_read "$name" 0 96 > "$WORK/head"
			if [ "$(head -c 4 "$WORK/head")" != hsqs ]; then
				note MISSING "$loc" "" "no squashfs in $name"; continue
			fi
			len=$(u64le "$WORK/head" 40) ;;
		*) len=$how ;;
		esac
		part_read "$name" 0 "$len" > "$tmp" &&
			[ "$(fsize "$tmp")" = "$len" ] || { note MISSING "$loc" "" "$name shorter than $len bytes"; continue; } ;;
	disk:*)
		IFS=: read -r _ off len <<< "$loc"
		where=disk/$off+$len.bin
		disk_read "$off" "$len" > "$tmp" && [ "$(fsize "$tmp")" = "$len" ] ||
			{ note MISSING "$loc" "" "no whole-eMMC image or boot.img"; continue; } ;;
	*)
		note MISSING "$loc" "" "unknown location (tools/check_printers.py checks the manifest)"
		continue ;;
	esac
	mkdir -p "$OUT/$(dirname "$where")"
	mv "$tmp" "$OUT/$where"
	verdict "$OUT/$where" "$size" "$want" "$loc" "$where"
done 3< "$MANIFEST"

sum="$nok ok, $ncopied copied without a hash to check, $nbad mismatched, $nmiss missing, $nskip skipped"
{
	echo "# Stock files of $PRINTER, copied by tools/extract-stock-files.sh"
	echo "# source: $SRC ($KIND)"
	echo "# manifest: buildroot/board/$PRINTER/stock-files.txt, sha256 $(sha "$MANIFEST")"
	echo "# date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
	echo "# Flashforge's files: keep them local, never commit or share them."
	echo "# $sum"
	cat "$REPORT"
} > "$OUT/EXTRACTED.txt"
sort -k2 "$WORK/sums" > "$OUT/SHA256SUMS"
echo "$sum; in $OUT"
[ $((nbad + nmiss)) = 0 ]
