#!/bin/bash
# Kiln OS, Elegoo Neptune 4 Max: the eMMC image and the update images, from
# the main image, U-Boot and the recovery (board/neptune4max/build.sh runs
# it last). From the owner's Neptune OS (neptune-os,
# image/assemble.sh, f40395c): the same layout, partition UUIDs and labels,
# so an image of either OS fits a printer installed with the other.
#
# eMMC layout, GPT:
#   sector 64      idbloader.img      (raw, outside the partition table)
#   sector 16384   uboot.img          (raw)
#   sector 24576   trust.img          (raw)
#   p1 boot      64 MiB  FAT   boot.scr, neptune/ (settings, keys, boot state)
#   p2 recovery 128 MiB  FAT   Image, uInitrd, dtb/
#   p3 system_a 512 MiB  squashfs (rootfs with /boot/Image + DTBs)
#   p4 system_b 512 MiB  squashfs (same image at first)
#   p5 data      64 MiB  ext4 (empty), grown to the end of the eMMC on the first boot
# Env: N4M_SYSTEM (main image output), N4M_RECOVERY (recovery output),
# N4M_WORK (work directory), N4M_OUT (results; bootloader/ from uboot/build.sh).
# Output in N4M_OUT: neptune4max-emmc.img.zst, neptune4max-system.squashfs,
# neptune4max-recovery.vfat, neptune4max-boot.vfat, kiln-version, SHA256SUMS.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BOARD=$(cd "$HERE/.." && pwd)
REPO=$(cd "$BOARD/../../.." && pwd)
OUT=${N4M_OUT:?N4M_OUT not set}
SYS=${N4M_SYSTEM:?N4M_SYSTEM not set}
REC=${N4M_RECOVERY:?N4M_RECOVERY not set}/images/neptune-recovery
BL=$OUT/bootloader
H=$SYS/host/bin
W=${N4M_WORK:?N4M_WORK not set}/image
for f in "$SYS/images/rootfs.squashfs" "$REC/uInitrd" "$BL/idbloader.img" "$BL/uboot.img" "$BL/trust.img"; do
	[ -f "$f" ] || { echo "image: missing $f (build system, uboot and recovery first)" >&2; exit 1; }
done
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$REPO" log -1 --format=%ct 2>/dev/null || date +%s)}
export SOURCE_DATE_EPOCH E2FSPROGS_FAKE_TIME=$SOURCE_DATE_EPOCH
rm -rf "$W"
mkdir -p "$W/boot/neptune" "$W/recovery/dtb" "$W/data" "$W/tmp" "$W/in"

# p1 boot
"$H/mkimage" -C none -A arm64 -T script -n "Kiln OS boot" \
	-d "$BOARD/boot.cmd" "$W/boot/boot.scr" >/dev/null
cp "$BOARD/boot.cmd" "$W/boot/"
cp "$HERE"/bootfs/neptune/* "$W/boot/neptune/"
printf 'BOOTCOUNT=0\nSLOT=a\n' > "$W/boot/neptune/bootstate.txt"
# Our U-Boot at 0x00800000, started by boot.scr when an older U-Boot is in the
# bootloader area (the install keeps the printer's bootloader)
cp "$BL/u-boot-chainload.bin" "$W/boot/neptune/u-boot.bin"
cp "$SYS/target/etc/kiln-version" "$W/boot/neptune/release.txt"
# p2 recovery
cp "$REC/Image" "$REC/uInitrd" "$REC/neptune-release" "$W/recovery/"
cp "$REC"/dtb/*.dtb "$W/recovery/dtb/"
# p5 data: empty; the system fills it on its first boot (printer_data/ by
# S05ad5x-data)
find "$W/boot" "$W/recovery" "$W/data" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
"$H/../sbin/mke2fs" -q -t ext4 -L data -U 6e657074-756e-4f53-8064-617461000005 \
	-E hash_seed=6e657074-756e-4f53-8064-617461000005,root_owner=0:0 \
	-d "$W/data" "$W/in/data.ext4" 64M
cp "$SYS/images/rootfs.squashfs" "$W/in/rootfs.squashfs"
for f in idbloader.img uboot.img trust.img; do cp "$BL/$f" "$W/in/"; done

# Fixed UUIDs: the same input gives the same image (PARTUUIDs only need to
# be unique on one printer)
cat > "$W/genimage.cfg" <<CFG
image boot.vfat {
	vfat {
		label = "NEPTUNE"
		extraargs = "-i 4e505431"
		files = { "boot.scr", "boot.cmd", "neptune" }
	}
	size = 64M
}
image recovery.vfat {
	vfat {
		label = "RECOVERY"
		extraargs = "-i 4e505432"
		files = { "Image", "uInitrd", "neptune-release", "dtb" }
	}
	size = 128M
}
image neptune-emmc.img {
	hdimage {
		partition-table-type = "gpt"
		disk-uuid = "6e657074-756e-4f53-8000-000000000000"
	}
	partition idbloader {
		in-partition-table = false
		offset = 32K
		image = "idbloader.img"
	}
	partition uboot {
		in-partition-table = false
		offset = 8M
		image = "uboot.img"
	}
	partition trust {
		in-partition-table = false
		offset = 12M
		image = "trust.img"
	}
	partition boot {
		offset = 16M
		partition-type-uuid = "F"
		partition-uuid = "6e657074-756e-4f53-8000-000000000001"
		bootable = true
		image = "boot.vfat"
	}
	partition recovery {
		partition-type-uuid = "F"
		partition-uuid = "6e657074-756e-4f53-8000-000000000002"
		image = "recovery.vfat"
	}
	partition system_a {
		partition-type-uuid = "L"
		partition-uuid = "6e657074-756e-4f53-8000-000000000003"
		image = "rootfs.squashfs"
		size = 512M
	}
	partition system_b {
		partition-type-uuid = "L"
		partition-uuid = "6e657074-756e-4f53-8000-000000000004"
		image = "rootfs.squashfs"
		size = 512M
	}
	partition data {
		partition-type-uuid = "L"
		partition-uuid = "6e657074-756e-4f53-8000-000000000005"
		image = "data.ext4"
	}
}
CFG
# Each FAT on its own: genimage takes vfat "files" from --inputpath
PATH=$H:$H/../sbin:$PATH
for fs in boot recovery; do
	sed -n "/^image $fs.vfat {/,/^}/p" "$W/genimage.cfg" > "$W/$fs.cfg"
	rm -rf "$W/tmp"
	genimage --config "$W/$fs.cfg" --rootpath "$W/$fs" --tmppath "$W/tmp" \
		--inputpath "$W/$fs" --outputpath "$W/in" >/dev/null
done
sed -i '/^image boot.vfat {/,/^}/d; /^image recovery.vfat {/,/^}/d' "$W/genimage.cfg"
rm -rf "$W/tmp"
genimage --config "$W/genimage.cfg" --rootpath "$W/data" --tmppath "$W/tmp" \
	--inputpath "$W/in" --outputpath "$W"

# ---- results
rm -f "$OUT"/neptune4max-emmc.img.zst "$OUT"/neptune4max-*.squashfs "$OUT"/neptune4max-*.vfat
zstd -q -T0 -19 -f "$W/neptune-emmc.img" -o "$OUT/neptune4max-emmc.img.zst"
cp "$W/in/rootfs.squashfs" "$OUT/neptune4max-system.squashfs"
cp "$W/in/recovery.vfat" "$OUT/neptune4max-recovery.vfat"
cp "$W/in/boot.vfat" "$OUT/neptune4max-boot.vfat"
cp "$SYS/target/etc/kiln-version" "$OUT/kiln-version"
cd "$OUT"
{
	echo "# raw size of neptune4max-emmc.img: $(stat -c %s "$W/neptune-emmc.img") bytes, sha256 $(sha256sum < "$W/neptune-emmc.img" | cut -d' ' -f1)"
	sha256sum neptune4max-emmc.img.zst neptune4max-system.squashfs neptune4max-recovery.vfat neptune4max-boot.vfat kiln-version
	(cd bootloader && sha256sum idbloader.img uboot.img trust.img u-boot-chainload.bin | sed 's#  #  bootloader/#')
} > SHA256SUMS
"$H/../sbin/sfdisk" -l "$W/neptune-emmc.img" 2>/dev/null || sfdisk -l "$W/neptune-emmc.img" || true
cat SHA256SUMS
ls -l "$OUT"
