#!/usr/bin/env bash
# The 6.6 kernel's device trees (kernel-ingenic66/*.dts, *.dtsi): each
# variant build.sh can build (BOARD=ad5x, BOARD=creator5, BOARD=creator5
# MCU=1) is preprocessed and compiled the way the kernel does it (cpp
# -nostdinc -undef -D__DTS__ -x assembler-with-cpp with the kernel's DT
# include paths, then dtc -b 0 with the kernel's warning flags), and then:
#   - no dtc warnings;
#   - a few facts each variant must keep: the compatible, the serial ports
#     (the Creator 5's MCU ports off without MCU=1, on with it), the touch
#     controller, the panel;
#   - with a git revision as the argument, each variant's .dtb must be
#     byte-identical to the one that revision's files give. Use it for a
#     change that should not change the compiled tree (moving nodes between
#     files, comments); on a difference it prints the sorted decompiled diff
#     (dtc -I dtb -O dts -s), so a change of order alone shows as no diff.
#     A revision from before creator5-mcu.dts existed gets its MCU variant
#     the way build.sh made it then: creator5.dts plus
#     '#include "creator5-mcu.dtsi"'.
#
# usage: tools/test_kernel66_dts.sh [REV]
#   SDK=DIR   Ingenic SDK (default ~/workspace/ingenic-sdk-6.6); skipped
#             without it. x2600.dtsi and x2600-pinctrl.dtsi come from the
#             SDK's pinned commit (buildroot/PINS) when it is a git checkout,
#             the dt-bindings headers from its working tree (no Kiln patch
#             touches them).
#   DTC=PATH  dtc (default: the one on PATH)
# The SDK's DT headers include generated/autoconf.h (ingenic-pdma.h; and
# x2600.dtsi has #ifdef CONFIG_USB_DWC2_*): each variant gets one made from
# x2600_halley7_linux_defconfig plus the board's fragments, as build.sh
# merges them (the bool and tristate options; no dependency resolution, which
# the few options the DT reads don't need).
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SDK=${SDK:-$HOME/workspace/ingenic-sdk-6.6}
KSRC=$SDK/kernel/kernel-6.6
SOCDIR=module_drivers/dts/x2600
REV=${1:-}
DTC=${DTC:-dtc}

if [ ! -f "$KSRC/$SOCDIR/x2600.dtsi" ]; then
	echo "SKIP: no Ingenic SDK at $SDK (set SDK=)"
	exit 0
fi
command -v "$DTC" >/dev/null || { echo "SKIP: no dtc (set DTC=)"; exit 0; }
for t in cpp fdtget; do
	command -v $t >/dev/null || { echo "SKIP: no $t"; exit 0; }
done

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
bad() { echo "FAIL: $*"; fail=1; }

# The SoC files, from the pinned SDK commit when possible
PIN=$(sed -n 's/^INGENIC_SDK_COMMIT=//p' "$ROOT/buildroot/PINS")
mkdir "$T/soc"
for f in x2600.dtsi x2600-pinctrl.dtsi; do
	if ! git -C "$KSRC" show "$PIN:kernel/kernel-6.6/$SOCDIR/$f" >"$T/soc/$f" 2>/dev/null; then
		cp "$KSRC/$SOCDIR/$f" "$T/soc/$f"
	fi
done

# The kernel's flags (scripts/Makefile.lib: dtc_cpp_flags, DTC_FLAGS)
CPPFLAGS=(-nostdinc -I "$KSRC/scripts/dtc/include-prefixes"
	-I "$KSRC/module_drivers/include" -undef -D__DTS__ -x assembler-with-cpp)
DTCFLAGS=(-b 0 -Wno-interrupt_provider -Wno-unique_unit_address
	-Wno-unit_address_vs_reg -Wno-avoid_unnecessary_addr_size
	-Wno-alias_paths -Wno-graph_child_address -Wno-simple_bus_reg)

# autoconf DIR VARIANT: DIR/VARIANT/generated/autoconf.h from the defconfig
# and the fragments in DIR (build.sh's FRAGMENTS for that board)
autoconf() {
	local d=$1 v=$2 frags=("$1/ad5x.config")
	case $v in creator5*) frags+=("$1/creator5.config") ;; esac
	mkdir -p "$d/$v/generated"
	cat "$KSRC/arch/mips/configs/x2600_halley7_linux_defconfig" "${frags[@]}" | awk '
		/^CONFIG_[A-Za-z0-9_]+=/ { k = $0; sub(/=.*/, "", k); v = $0; sub(/^[^=]*=/, "", v) }
		/^# CONFIG_[A-Za-z0-9_]+ is not set/ { k = $2; v = "n" }
		k != "" { if (!(k in val)) order[++n] = k; val[k] = v; k = "" }
		END { for (i = 1; i <= n; i++) {
			k = order[i]
			if (val[k] == "y") print "#define " k " 1"
			else if (val[k] == "m") print "#define " k "_MODULE 1"
		} }' >"$d/$v/generated/autoconf.h"
}

# tree DIR: a directory with the board files of the working tree (no REV
# argument) or of a revision, the SoC files, and creator5-mcu.dts
tree() {
	local d=$1 rev=${2:-}
	mkdir -p "$d"
	if [ -z "$rev" ]; then
		cp "$ROOT"/kernel-ingenic66/*.dts "$ROOT"/kernel-ingenic66/*.dtsi \
			"$ROOT"/kernel-ingenic66/*.config "$d/"
	else
		git -C "$ROOT" archive "$rev" kernel-ingenic66 |
			tar -x -C "$d" --strip-components=1 --wildcards '*.dts' '*.dtsi' '*.config'
	fi
	cp "$T/soc/"* "$d/"
	if [ -f "$d/creator5.dts" ] && [ ! -f "$d/creator5-mcu.dts" ]; then	# the layout before creator5-mcu.dts
		{ cat "$d/creator5.dts"; echo '#include "creator5-mcu.dtsi"'; } >"$d/creator5-mcu.dts"
	fi
}

# compile DIR NAME: DIR/NAME.dts -> DIR/NAME.dtb (dtc's messages in NAME.log)
compile() {
	local d=$1 n=$2
	autoconf "$d" "$n"
	cpp "${CPPFLAGS[@]}" -I "$d/$n" -o "$d/$n.tmp" "$d/$n.dts"
	"$DTC" -I dts -O dtb -o "$d/$n.dtb" -i "$d" "${DTCFLAGS[@]}" "$d/$n.tmp" 2>"$d/$n.log"
}

VARIANTS="ad5x creator5 creator5-mcu"
tree "$T/new"
[ -z "$REV" ] || tree "$T/ref" "$REV"

for v in $VARIANTS; do
	if ! compile "$T/new" "$v"; then
		bad "$v: does not compile"; cat "$T/new/$v.log"; continue
	fi
	if [ -s "$T/new/$v.log" ]; then
		bad "$v: dtc warnings"; cat "$T/new/$v.log"
	fi
	echo "ok: $v compiles ($(stat -c %s "$T/new/$v.dtb") bytes)"
done
[ $fail = 0 ] || exit 1

# expect VARIANT PATH PROP VALUE: the property as fdtget prints it
# (strings without quotes; cells in hex, written here as x:fbc0000 40000)
expect() {
	local got t=s want=$4
	case $want in x:*) t=x; want=${want#x:} ;; esac
	got=$(fdtget -t "$t" "$T/new/$1.dtb" "$2" "$3" 2>/dev/null) || got=
	if [ "$got" = "$want" ]; then echo "ok: $1 $2 $3 = $want"
	else bad "$1 $2 $3: want '$want', got '${got:-(none)}'"; fi
}

# the serial ports, at x2600.dtsi's paths (uart0 at 0x10030000, 0x1000 apart)
uart() { echo "/apb/serial@1003${1}000"; }

expect ad5x / compatible "flashforge,ad5x ingenic,x2600"
expect creator5 / compatible "flashforge,creator5 ingenic,x2600"
expect creator5-mcu / compatible "flashforge,creator5 ingenic,x2600"
for n in 0 2 3 4 5 7; do expect ad5x "$(uart $n)" status okay; done
expect creator5 "$(uart 0)" status okay
for n in 2 3 4 5 7; do expect creator5 "$(uart $n)" status disabled; done
for n in 0 2 4 5 7; do expect creator5-mcu "$(uart $n)" status okay; done
expect creator5-mcu "$(uart 3)" status disabled	# RS-485: off on the Creator 5
expect ad5x /apb/i2c@10050000/touchscreen@48 compatible ti,tsc2007
for v in creator5 creator5-mcu; do
	expect "$v" /apb/i2c@10050000/touchscreen@14 compatible goodix,gt911
done
for v in $VARIANTS; do
	expect "$v" /reserved-memory/ramoops@fbc0000 reg "x:fbc0000 40000"
done
expect ad5x /display-dpi/panel-kx070 compatible ingenic,kx070
# the Creator 5's speaker: the internal codec's sound card, amplifier
# enable PE17 (docs/sound.md); the AD5X has none (its piezo is on PWM 13)
for v in creator5 creator5-mcu; do
	expect "$v" /sound compatible ingenic,x2660-halley-sound
	expect "$v" /sound status okay
	expect "$v" /sound ingenic,codec-dai icodec
	for n in aic@10020000 aic@10020000/i2s icodec@10021000; do
		expect "$v" "/apb/$n" status okay
	done
	# <&gpe 17 GPIO_ACTIVE_HIGH ...>: the cells after the phandle
	got=$(fdtget -t x "$T/new/$v.dtb" /sound ingenic,spken-gpio 2>/dev/null |
		cut -d' ' -f2-3) || got=
	if [ "$got" = "11 0" ]; then echo "ok: $v /sound ingenic,spken-gpio = PE17, active high"
	else bad "$v /sound ingenic,spken-gpio: want pin 0x11 active high, got '${got:-(none)}'"; fi
done
if fdtget "$T/new/ad5x.dtb" /sound compatible >/dev/null 2>&1; then
	bad "ad5x: has a /sound node"
else
	echo "ok: ad5x has no /sound node"
fi
for v in creator5 creator5-mcu; do
	expect "$v" /display-dpi/panel-kx070 compatible ingenic,kx070-u1
done

if [ -n "$REV" ]; then
	for v in $VARIANTS; do
		if [ ! -f "$T/ref/$v.dts" ]; then
			echo "skip: no $v at $REV"; continue
		fi
		if ! compile "$T/ref" "$v"; then
			bad "$v: does not compile at $REV"; cat "$T/ref/$v.log"; continue
		fi
		if cmp -s "$T/ref/$v.dtb" "$T/new/$v.dtb"; then
			echo "ok: $v.dtb byte-identical to $REV's ($(sha256sum <"$T/new/$v.dtb" | cut -c1-16))"
			continue
		fi
		bad "$v.dtb differs from $REV's"
		"$DTC" -I dtb -O dts -s "$T/ref/$v.dtb" >"$T/ref/$v.sorted" 2>/dev/null
		"$DTC" -I dtb -O dts -s "$T/new/$v.dtb" >"$T/new/$v.sorted" 2>/dev/null
		if diff -u "$T/ref/$v.sorted" "$T/new/$v.sorted"; then
			echo "  (sorted, the trees are the same: only the order differs)"
		fi
	done
fi

[ $fail = 0 ] && echo "all ok"
exit $fail
