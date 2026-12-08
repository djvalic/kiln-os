#!/bin/sh
# c5-emmc-inspect.sh: what the Creator 5's eMMC holds for booting, read only
# (docs/creator5/install.md). Prints the boot flag and which slot the stock
# SPL starts with it, the GPT against the SPL's built-in partition table,
# whose SPL is in the first MiB, each slot's kernel (uImage header) and root
# (squashfs superblock), and which slot runs now. Nothing is written,
# mounted or changed: every read is dd if=, head or hexdump, there is no
# output but stdout, and it never runs a program that writes.
#
# usage: c5-emmc-inspect.sh [--full] [--cmdline FILE|-] [DISK]
#   DISK       the whole eMMC (default /dev/mmcblk0), or an image of its
#              start (at least the first 218 MiB: GPT to ota), such as the
#              backup in docs/creator5/emmc-layout.md
#   --full     also check each kernel's data CRC and print the SHA-256 of
#              each kernel (uImage) and root (squashfs bytes_used); reads
#              up to 2 x 108 MiB
#   --cmdline  the kernel command line to tell the running slot from
#              (default /proc/cmdline when DISK is a block device, none
#              for an image file; - for none)
#
# Runs on stock's BusyBox 1.31 (no od -t, so hexdump), on Kiln's bring-up
# system and on a PC. Exit status: 0 printed (whatever it found), 1 DISK
# can't be read, 2 usage.
#
# Output: KEY=value lines (stable, for scripts and the installer's checks),
# then a summary in words. Keys:
#   disk, disk_sectors (block devices only)
#   first_mib       ok (INGE at 0, EFI PART at 0x200, LPSM at 0x4400) or
#                   what is missing
#   boot_loader     flashforge | kiln | unknown, spl_banner
#   spl_table       matches (the SPL holds the start and length of p1-p7 as
#                   below) | differs: NAMES | unknown (no Flashforge SPL)
#   gpt_N           NAME START SECTORS ok|DIFFERS (N = 1..7; START and
#                   SECTORS as the GPT has them)
#   gpt             ok | differs
#   flag_hex        the first 16 bytes of ota (LBA 444416, where the SPL
#                   reads it, whatever the GPT says), flag the text
#   boots           A | B: what the SPL starts next ("ota:kernel2" over its
#                   first 11 bytes is slot B, anything else slot A)
#   running         A | B | none (root= on the command line), running_root
#   flag_agrees     yes | no | n/a (the running slot is the one the flag
#                   names; no: a switch is pending)
#   kernel_A/B      uimage NAME size=N load=0x.. ep=0x.. hcrc=ok|BAD|unchecked
#                   [dcrc=ok|BAD] [sha256=..] | none (no uImage magic: the
#                   SPL would jump into it as raw U-Boot)
#   kernel_A/B_kind stock (Linux-5.10*) | kiln (Linux-6.6-*) | uboot (Kiln's
#                   U-Boot proper) | other | none
#   root_A/B        squashfs used=N comp=NAME [sha256=..] | none
#   same_kernel     yes | no (the two slots' uImages are byte for byte the
#                   same; --full only), same_root likewise
#
# Tests (tools/test_c5_emmc_inspect.py) run it on image files built by the
# test; C5_INSPECT_SYS stands in for /sys (block device size only).
: "${C5_INSPECT_SYS:=/sys}"

full= cmdline= disk=
while [ $# -gt 0 ]; do
	case "$1" in
	--full) full=1 ;;
	--cmdline) [ $# -ge 2 ] || { sed -n '2,52p' "$0" >&2; exit 2; }
		cmdline=$2; shift ;;
	-h|--help) sed -n '2,52p' "$0"; exit 0 ;;
	-*) sed -n '2,52p' "$0" >&2; exit 2 ;;
	*) [ -z "$disk" ] || { sed -n '2,52p' "$0" >&2; exit 2; }
		disk=$1 ;;
	esac
	shift
done
disk=${disk:-/dev/mmcblk0}
if [ -z "$cmdline" ]; then
	if [ -b "$disk" ]; then cmdline=/proc/cmdline; else cmdline=-; fi
fi

# The layout the Creator 5's stock SPL has built in (Ingenic U-Boot SPL
# 2013.07-00437, Nov 2025; its table at 0x8C64 of the first MiB, 12-byte
# entries {name, start LBA, sectors}), the same as the GPT of the unit
# backed up on 2026-12-08. The SPL reads only ota and the kernel
# partitions by these numbers, never the GPT.
LAYOUT="kernel:2048:16384 rootfs:18432:204800 kernel2:223232:16384
rootfs2:239616:204800 ota:444416:2048 usershare:446464:2097152
userdata:2543616:11935744"
OTA_LBA=444416

# hex of COUNT bytes at byte OFFSET of the disk (bs=512 reads: a block
# device needs whole sectors; OFFSET's sector is skipped to first)
hexat() {	# OFFSET COUNT
	_s=$(($1 / 512)) _o=$(($1 % 512))
	_n=$(( (_o + $2 + 511) / 512 ))
	dd if="$disk" bs=512 skip=$_s count=$_n 2>/dev/null |
		tail -c +$((_o + 1)) | head -c "$2" | hexdump -v -e '1/1 "%02x"' 2>/dev/null
}
# little-endian hex -> decimal (up to 8 bytes; values here stay below 2^63)
le() {
	_h=$1 _r=
	while [ -n "$_h" ]; do
		_r=$_r${_h#"${_h%??}"}
		_h=${_h%??}
	done
	echo $((0x${_r:-0}))
}
be() { echo $((0x${1:-0})); }
# hex -> printable text: NULs end it, anything outside ' '..'~' is '.'
hextext() {
	_h=$1 _t=
	while [ ${#_h} -ge 2 ]; do
		_b=${_h%"${_h#??}"}
		_h=${_h#??}
		[ "$_b" = 00 ] && break
		_v=$((0x$_b))
		if [ $_v -ge 32 ] && [ $_v -le 126 ]; then
			_t=$_t$(printf "\\$(printf %03o $_v)")
		else
			_t=$_t.
		fi
	done
	printf '%s' "$_t"
}
# UTF-16LE name (GPT) -> text, ASCII only (its own variable names: the
# shell has no local ones, and hextext's would clobber these)
utf16() {
	_u=$1 _w=
	while [ ${#_u} -ge 4 ]; do
		_c=${_u%"${_u#????}"}
		_u=${_u#????}
		[ "$_c" = 0000 ] && break
		_w=$_w$(hextext "${_c%??}")
	done
	printf '%s' "$_w"
}
have() { command -v "$1" >/dev/null 2>&1; }
# CRC-32 of stdin as 8 hex digits, big-endian order, through gzip's
# trailer (BusyBox has gzip; no crc32 tool needed); empty without gzip
crc32() {
	have gzip || return 0
	# shellcheck disable=SC2046  # the four bytes, split on purpose
	set -- $(gzip -c | tail -c 8 | head -c 4 | hexdump -v -e '1/1 "%02x "')
	[ $# = 4 ] && echo "$4$3$2$1"
}
sha() { have sha256sum && sha256sum | cut -d' ' -f1; }

# readable at all?
h=$(hexat 0 4)
if [ ${#h} != 8 ]; then
	echo "c5-emmc-inspect: can't read $disk" >&2
	exit 1
fi
echo "disk=$disk"
if [ -b "$disk" ]; then
	n=$(cat "$C5_INSPECT_SYS/class/block/${disk##*/}/size" 2>/dev/null)
	[ -n "$n" ] && echo "disk_sectors=$n"
fi

# ---- first MiB
miss=
[ "$h" = 494e4745 ] || miss="$miss INGE@0"
[ "$(hexat 512 8)" = 4546492050415254 ] || miss="$miss EFI_PART@0x200"
[ "$(hexat 17408 4)" = 4c50534d ] || miss="$miss LPSM@0x4400"
echo "first_mib=${miss:+missing:}${miss:-ok}"
# whose SPL: as lib/slot.sh's boot_loader (sectors 34-81, 0x4400-0xA3FF)
banner=$(dd if="$disk" bs=512 skip=34 count=48 2>/dev/null |
	tr -c ' -~' '\n' | grep -e 'KILNCLK' -e '^U-Boot SPL 2013\.07' | head -n 1)
case "$banner" in
*KILNCLK*) bl=kiln ;;
"U-Boot SPL 2013.07"*) bl=flashforge ;;
*) bl=unknown ;;
esac
echo "boot_loader=$bl"
echo "spl_banner=$banner"
# The SPL's table: each partition's {start, sectors} as two little-endian
# words, right after its name pointer, somewhere in 0x4400-0xA3FF
splhex=$(hexat 17408 24576)
bad=
for e in $LAYOUT; do
	n=${e%%:*} r=${e#*:}
	st=${r%%:*} sz=${r#*:}
	pat=$(printf '%08x%08x' "$st" "$sz" | sed 's/\(..\)\(..\)\(..\)\(..\)\(..\)\(..\)\(..\)\(..\)/\4\3\2\1\8\7\6\5/')
	case "$splhex" in *"$pat"*) ;; *) bad="$bad $n" ;; esac
done
if [ $bl = flashforge ]; then
	echo "spl_table=${bad:+differs:}${bad:-matches}"
else
	echo "spl_table=unknown"
fi

# ---- GPT: the entries at 0x400 (128 bytes each), p1-p7 against LAYOUT
gpt=ok i=1
for e in $LAYOUT; do
	n=${e%%:*} r=${e#*:}
	st=${r%%:*} sz=${r#*:}
	ent=$(hexat $((1024 + (i - 1) * 128)) 128)
	gname=$(utf16 "$(echo "$ent" | cut -c113-256)")
	first=$(le "$(echo "$ent" | cut -c65-80)")
	last=$(le "$(echo "$ent" | cut -c81-96)")
	gsize=$((last - first + 1))
	[ "$first" = 0 ] && [ "$last" = 0 ] && gsize=0
	ok=ok
	# userdata: the SPL never reads it, its size is logged only
	if [ "$gname" != "$n" ] || [ "$first" != "$st" ]; then ok=DIFFERS
	elif [ "$gsize" != "$sz" ] && [ "$n" != userdata ]; then ok=DIFFERS
	fi
	[ $ok = ok ] || gpt=differs
	echo "gpt_$i=${gname:-?} $first $gsize $ok"
	i=$((i + 1))
done
echo "gpt=$gpt"

# ---- the boot flag, where the SPL reads it
fh=$(hexat $((OTA_LBA * 512)) 16)
# as lib/slot.sh's read_flag: 11 bytes, NULs and newlines dropped (and
# anything else unprintable shown as '.')
flag=$(dd if="$disk" bs=512 skip=$OTA_LBA count=1 2>/dev/null | head -c 11 |
	tr -d '\000\n' | tr -c ' -~' '.')
echo "flag_hex=$fh"
echo "flag=$flag"
# the SPL: strncmp(sector, "ota:kernel2", 11) == 0 -> kernel2
if [ "$(echo "$fh" | cut -c1-22)" = 6f74613a6b65726e656c32 ]; then boots=B; else boots=A; fi
echo "boots=$boots"

# ---- the running slot
running=none rroot=
if [ "$cmdline" != - ] && [ -r "$cmdline" ]; then
	rroot=$(sed -n 's/.*root=\([^ ]*\).*/\1/p' "$cmdline")
	case "$rroot" in
	/dev/mmcblk0p2|PARTLABEL=rootfs) running=A ;;
	/dev/mmcblk0p4|PARTLABEL=rootfs2) running=B ;;
	esac
fi
echo "running=$running"
echo "running_root=$rroot"
if [ $running = none ]; then echo "flag_agrees=n/a"
elif [ $running = $boots ]; then echo "flag_agrees=yes"
else echo "flag_agrees=no"
fi

# ---- the slots
lba_of() {	# name -> start LBA from LAYOUT (where the SPL looks)
	for e in $LAYOUT; do
		[ "${e%%:*}" = "$1" ] && { r=${e#*:}; echo "${r%%:*}"; return; }
	done
}
ksha_A= ksha_B= rsha_A= rsha_B=
for s in A B; do
	if [ $s = A ]; then kl=$(lba_of kernel) rl=$(lba_of rootfs)
	else kl=$(lba_of kernel2) rl=$(lba_of rootfs2); fi
	kh=$(hexat $((kl * 512)) 64)
	kind=none
	if [ "$(echo "$kh" | cut -c1-8)" = 27051956 ]; then
		ksize=$(be "$(echo "$kh" | cut -c25-32)")
		kname=$(hextext "$(echo "$kh" | cut -c65-128)")
		load=$(echo "$kh" | cut -c33-40) ep=$(echo "$kh" | cut -c41-48)
		want=$(echo "$kh" | cut -c9-16)
		# the header with its CRC field zeroed (each part read on its
		# own: head on a shared pipe may take more than it prints)
		got=$( { dd if="$disk" bs=512 skip="$kl" count=1 2>/dev/null | head -c 4
			printf '\000\000\000\000'
			dd if="$disk" bs=512 skip="$kl" count=1 2>/dev/null | head -c 64 | tail -c 56
			} | crc32)
		hc=unchecked
		[ -n "$got" ] && { [ "$got" = "$want" ] && hc=ok || hc=BAD; }
		line="uimage $kname size=$ksize load=0x$load ep=0x$ep hcrc=$hc"
		if [ -n "$full" ]; then
			# the uImage, header and data, at most the 8 MiB partition
			if [ "$ksize" -le $((16384 * 512 - 64)) ]; then
				dw=$(echo "$kh" | cut -c49-56)
				dg=$(dd if="$disk" bs=512 skip="$kl" count=16384 2>/dev/null |
					tail -c +65 | head -c "$ksize" | crc32)
				dc=unchecked
				[ -n "$dg" ] && { [ "$dg" = "$dw" ] && dc=ok || dc=BAD; }
				ks=$(dd if="$disk" bs=512 skip="$kl" count=16384 2>/dev/null |
					head -c $((ksize + 64)) | sha)
				line="$line dcrc=$dc${ks:+ sha256=$ks}"
				eval "ksha_$s=\$ks"
			else
				line="$line dcrc=BAD(size)"
			fi
		fi
		case "$kname" in
		Linux-5.10*) kind=stock ;;
		Linux-6.6-*|Linux-7.*) kind=kiln ;;
		"Kiln U-Boot"*) kind=uboot ;;
		*) kind=other ;;
		esac
		[ "$load" = 80100000 ] && kind=uboot
	else
		line=none
	fi
	echo "kernel_$s=$line"
	echo "kernel_${s}_kind=$kind"
	sb=$(hexat $((rl * 512)) 48)
	if [ "$(echo "$sb" | cut -c1-8)" = 68737173 ]; then
		used=$(le "$(echo "$sb" | cut -c81-96)")
		case $(le "$(echo "$sb" | cut -c41-44)") in
		1) comp=gzip ;; 2) comp=lzma ;; 3) comp=lzo ;; 4) comp=xz ;;
		5) comp=lz4 ;; 6) comp=zstd ;; *) comp=other ;;
		esac
		line="squashfs used=$used comp=$comp"
		if [ "$used" -gt $((204800 * 512)) ]; then
			line="$line BAD(larger than the slot)"
		elif [ -n "$full" ]; then
			rs=$(dd if="$disk" bs=512 skip="$rl" count=$(( (used + 511) / 512 )) 2>/dev/null |
				head -c "$used" | sha)
			line="$line${rs:+ sha256=$rs}"
			eval "rsha_$s=\$rs"
		fi
	else
		line=none
	fi
	echo "root_$s=$line"
done
if [ -n "$full" ]; then
	if [ -n "$ksha_A" ] && [ -n "$ksha_B" ]; then
		[ "$ksha_A" = "$ksha_B" ] && echo same_kernel=yes || echo same_kernel=no
	fi
	if [ -n "$rsha_A" ] && [ -n "$rsha_B" ]; then
		[ "$rsha_A" = "$rsha_B" ] && echo same_root=yes || echo same_root=no
	fi
fi

# ---- in words
echo "--"
echo "The SPL starts slot $boots next (flag '$flag')."
case $running in
none) echo "Not running from a slot (a stick, RAM, or an image file)." ;;
*) [ $running = $boots ] && echo "Running from slot $running, the one the flag names." ||
	echo "Running from slot $running, but the flag names slot $boots: a switch is pending." ;;
esac
[ "$gpt" = ok ] || echo "The GPT differs from what the SPL has built in: nothing may be installed."
[ $bl = flashforge ] && [ -n "$bad" ] && echo "The SPL's table lacks:$bad: not the known Creator 5 SPL."
[ $bl = flashforge ] || echo "No Flashforge SPL 2013.07 in the first MiB ($bl)."
exit 0
