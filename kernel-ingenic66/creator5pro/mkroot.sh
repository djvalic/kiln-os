#!/usr/bin/env bash
# Creator 5 Pro bring-up: build the two pieces the bring-up kernel boots with.
#
#   kernel-ingenic66/creator5pro/mkroot.sh OUTDIR
#
#   OUTDIR/initramfs.list   gen_init_cpio list for the kernel's built-in
#                           initramfs (/init = c5-init.c, static); pass it to
#                           build.sh as INITRAMFS=OUTDIR/initramfs.list
#   OUTDIR/root.squashfs    the bring-up root, copied to the USB stick as
#                           kiln-c5/root.squashfs: busybox, dropbear,
#                           wpa_supplicant and their libraries from the
#                           Buildroot target, plus root/ (inittab, c5-rc)
#
#   TARGET=DIR    Buildroot target dir   (default: REPO/buildroot/output/target)
#   HOST=DIR      Buildroot host dir     (default: REPO/buildroot/output/host)
#   AUTHORIZED_KEYS=FILE  root's SSH keys (default: ~/.ssh/id_ed25519.pub)
#
# The root has no Kiln OS services and nothing that writes to the eMMC.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUTDIR=${1:?usage: mkroot.sh OUTDIR}
TARGET=${TARGET:-$REPO/buildroot/output/target}
HOST=${HOST:-$REPO/buildroot/output/host}
KEYS=${AUTHORIZED_KEYS:-$HOME/.ssh/id_ed25519.pub}
CC=$HOST/bin/mipsel-linux-gcc
STRIP=$HOST/bin/mipsel-linux-strip
READELF=$HOST/bin/mipsel-linux-readelf
MKSQUASHFS=$(command -v "$HOST/bin/mksquashfs" || command -v mksquashfs)

mkdir -p "$OUTDIR"
OUTDIR=$(cd "$OUTDIR" && pwd)

echo "== initramfs: /init"
"$CC" -static -Os -Wall -Wextra -o "$OUTDIR/c5-init" "$HERE/c5-init.c"
"$STRIP" "$OUTDIR/c5-init"
cat >"$OUTDIR/initramfs.list" <<EOF
dir /dev 0755 0 0
nod /dev/console 0600 0 0 c 5 1
dir /proc 0555 0 0
dir /sys 0555 0 0
dir /newroot 0755 0 0
dir /stick 0755 0 0
file /init $OUTDIR/c5-init 0755 0 0
EOF

echo "== root: from $TARGET"
R=$OUTDIR/root
rm -rf "$R"
mkdir -p "$R"/{bin,sbin,lib,usr/bin,usr/sbin,usr/lib,usr/share/udhcpc,etc,dev,proc,sys,tmp,run,var,root/.ssh,mnt/stick,mnt/prog,mnt/data}

# Programs, and every busybox applet link the target has
progs=(bin/busybox usr/sbin/dropbear usr/bin/dropbearkey usr/sbin/wpa_supplicant usr/sbin/wpa_cli)
for p in "${progs[@]}"; do
	[ -e "$TARGET/$p" ] || { echo "missing in target: $p"; exit 1; }
	cp -a "$TARGET/$p" "$R/$p"
done
(cd "$TARGET" && find bin sbin usr/bin usr/sbin -maxdepth 1 -type l) | while read -r l; do
	case $(readlink "$TARGET/$l") in
	*busybox) cp -a "$TARGET/$l" "$R/$l" ;;
	esac
done
cp -a "$TARGET/usr/share/udhcpc/default.script" "$R/usr/share/udhcpc/"

# Shared libraries, followed through DT_NEEDED
need() { "$READELF" -d "$1" 2>/dev/null | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p'; }
find_lib() { for d in lib usr/lib; do [ -e "$TARGET/$d/$1" ] && { echo "$d/$1"; return; }; done; }
declare -A have=()
queue=("${progs[@]}")
interp=$("$READELF" -l "$TARGET/bin/busybox" | sed -n 's/.*interpreter: \(.*\)\]/\1/p')
queue+=("${interp#/}")
while [ ${#queue[@]} -gt 0 ]; do
	f=${queue[0]}; queue=("${queue[@]:1}")
	for lib in $(need "$TARGET/$f"); do
		p=$(find_lib "$lib")
		[ -n "$p" ] || { echo "library not found: $lib (for $f)"; exit 1; }
		[ -n "${have[$p]:-}" ] && continue
		have[$p]=1
		mkdir -p "$R/$(dirname "$p")"
		cp -aL "$TARGET/$p" "$R/$p"
		queue+=("$p")
	done
done
mkdir -p "$R/$(dirname "${interp#/}")"
cp -aL "$TARGET/${interp#/}" "$R/${interp#/}"

# /etc: users, the boot scripts, writable files pointing into tmpfs
cp -a "$HERE/root/etc/." "$R/etc/"
cat >"$R/etc/passwd" <<'EOF'
root:x:0:0:root:/root:/bin/sh
EOF
echo 'root::0:0:99999:7:::' >"$R/etc/shadow"
echo 'root:x:0:' >"$R/etc/group"
echo /bin/sh >"$R/etc/shells"
ln -s /tmp/dropbear "$R/etc/dropbear"
ln -s /tmp/resolv.conf "$R/etc/resolv.conf"
install -m 0600 "$KEYS" "$R/root/.ssh/authorized_keys"
chmod 0700 "$R/root" "$R/root/.ssh"

echo "== root.squashfs"
rm -f "$OUTDIR/root.squashfs"
"$MKSQUASHFS" "$R" "$OUTDIR/root.squashfs" -all-root -comp xz -noappend -quiet
ls -l "$OUTDIR/c5-init" "$OUTDIR/root.squashfs"
echo "kernel: BOARD=creator5pro INITRAMFS=$OUTDIR/initramfs.list kernel-ingenic66/build.sh"
echo "stick:  kiln-c5/root.squashfs, plus the kernel and chainload (chainload-c5.sh)"
