#!/bin/sh
# kiln-model (buildroot/board/creator5/kiln-model), the Creator 5's model
# detection, on fixture roots: each layer (override, stock's machine name,
# stock's Klipper config, the cache, the default), the extras and their
# overrides, the files in /run/kiln, the os-release for HelixScreen, the
# Klipper includes, `set`, this unit's printer description (the variant's
# over the image's, kiln_has per unit), and that it does nothing on the
# AD5X's image.
# No mount, no board: KILN_MODEL_ROOT and KILN_MODEL_USERSHARE.
#
# usage: sh tools/test_kiln_model.sh   (any POSIX shell; also bash, dash)
ROOT=$(cd "$(dirname "$0")/.." && pwd)
KM=$ROOT/buildroot/board/creator5/kiln-model/kiln-model
LIB=$ROOT/buildroot/package/ad5x-system/lib
BOARD=$ROOT/buildroot/board
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fails=0

check() {	# NAME, then a command
	name=$1; shift
	if "$@" >/dev/null 2>&1; then echo "ok   $name"
	else echo "FAIL $name"; fails=$((fails + 1)); fi
}
has() { grep -qxF "$1" "$2"; }

# A Creator 5 image root; $1 the codename (Creator5, or AD5X)
newroot() {
	r=$(mktemp -d "$T/rXXXXXX")
	mkdir -p "$r/usr/lib" "$r/data/ad5x" "$r/data/config" "$r/run" "$r/us" "$r/klipper"
	printf 'NAME="Kiln OS"\nVERSION_CODENAME="%s"\nAD5X_PLUGIN_API="1.17"\n' \
		"${1:-Creator5}" > "$r/usr/lib/os-release"
	: > "$r/klipper/creator5-pro.cfg"
	# The descriptions the build writes (board/common/post-build.sh)
	mkdir -p "$r/usr/share/kiln/variants"
	(. "$BOARD/common/printer-desc.sh"
	 { echo "# Kiln OS printer description: creator5"; kiln_desc_merge "$BOARD" creator5; } \
		> "$r/usr/share/kiln/printer.conf"
	 { echo "# Kiln OS printer description: creator5/creator5-pro"
	   kiln_desc_merge "$BOARD" creator5/creator5-pro; } \
		> "$r/usr/share/kiln/variants/creator5-pro.conf")
	echo "$r"
}
# kiln_has CAP on ROOT's bound description: /run/kiln/printer.conf when
# kiln-model wrote one (S05kiln-model binds it), else the image's
unit_has() {	# ROOT CAP
	d=$1/usr/share/kiln/printer.conf
	[ -f "$1/run/kiln/printer.conf" ] && d=$1/run/kiln/printer.conf
	KILN_PRINTER_DESC=$d KILN_OS_RELEASE=$1/usr/lib/os-release sh -c '. "$1"; kiln_has "$2"' \
		sh "$LIB/printer.sh" "$2"
}
unit_hasnt() { ! unit_has "$@"; }
km() {	# ROOT args...
	r=$1; shift
	KILN_MODEL_ROOT=$r KILN_MODEL_USERSHARE=$r/us KILN_C5_KLIPPER_DIR=/klipper \
		AD5X_LIB=$LIB sh "$KM" "$@"
}
stock_startup() {	# ROOT MACHINE-line
	printf '#!/bin/sh\n\nWORK_DIR=/usr/prog\n%s\nPID=0029\n' "$2" > "$1/us/app_startup.sh"
}
env_is() { has "$2" "$1/run/kiln/model.env"; }

# 1. Stock's machine name: the 5 Pro, every extra, all the files
r=$(newroot)
stock_startup "$r" "MACHINE=Creator5Pro"
km "$r" detect > "$T/out"
check "stock Pro: model file" has Creator5Pro "$r/run/kiln/model"
check "stock Pro: source stock" env_is "$r" KILN_MODEL_SOURCE=stock
check "stock Pro: printer" env_is "$r" KILN_PRINTER=creator5
check "stock Pro: enclosure yes" env_is "$r" KILN_ENCLOSURE=yes
check "stock Pro: chamber heater yes" env_is "$r" KILN_CHAMBER_HEATER=yes
check "stock Pro: chamber fans yes" env_is "$r" KILN_CHAMBER_FANS=yes
check "stock Pro: extras from the model" env_is "$r" KILN_ENCLOSURE_SOURCE=model
check "stock Pro: one boot-log line" grep -q "kiln-model: Creator5Pro (stock), enclosure yes, chamber_heater yes, chamber_fans yes" "$T/out"
check "stock Pro: os-release codename" has 'VERSION_CODENAME="Creator5Pro"' "$r/run/kiln/os-release"
check "stock Pro: os-release keeps the image's name" has 'KILN_IMAGE_CODENAME="Creator5"' "$r/run/kiln/os-release"
check "stock Pro: os-release keeps the rest" has 'AD5X_PLUGIN_API="1.17"' "$r/run/kiln/os-release"
check "stock Pro: one codename line" test "$(grep -c '^VERSION_CODENAME=' "$r/run/kiln/os-release")" = 1
check "stock Pro: enclosure include" has "[include /klipper/creator5-pro.cfg]" "$r/run/kiln/klipper/enclosure.cfg"
check "stock Pro: no other include" test "$(ls "$r/run/kiln/klipper")" = enclosure.cfg
check "stock Pro: cache written" has MODEL=Creator5Pro "$r/data/ad5x/model.last"
check "stock Pro: json" python3 -c "
import json, sys
d = json.load(open(sys.argv[1]))
assert d == {'printer': 'creator5', 'model': 'Creator5Pro', 'source': 'stock',
    'extras': {'enclosure': {'present': True, 'source': 'model'},
               'chamber_heater': {'present': True, 'source': 'model'},
               'chamber_fans': {'present': True, 'source': 'model'}}}, d
" "$r/run/kiln/model.json"
check "stock Pro: unit description" test -f "$r/run/kiln/printer.conf"
check "stock Pro: unit description is the variant's" grep -qx "KILN_CODENAME='Creator5Pro'" "$r/run/kiln/printer.conf"
check "stock Pro: kiln_has ENCLOSURE" unit_has "$r" ENCLOSURE
check "stock Pro: kiln_has CHAMBER_HEATER" unit_has "$r" CHAMBER_HEATER
check "stock Pro: kiln_has CHAMBER_FANS" unit_has "$r" CHAMBER_FANS
check "stock Pro: kiln_has TOOLCHANGER (the base's)" unit_has "$r" TOOLCHANGER
check "stock Pro: kiln_has IFS no" unit_hasnt "$r" IFS
check "stock Pro: the image's description untouched" grep -qx "KILN_HAS_ENCLOSURE='no'" "$r/usr/share/kiln/printer.conf"
check "stock Pro: the unit description has the image's keys, in order" sh -c \
	"[ \"\$(grep -v '^#' '$r/run/kiln/printer.conf' | cut -d= -f1)\" = \"\$(grep -v '^#' '$r/usr/share/kiln/printer.conf' | cut -d= -f1)\" ]"
check "show prints model.env" sh -c "KILN_MODEL_ROOT=$r sh $KM show | grep -qx KILN_MODEL=Creator5Pro"
# Nothing of the Pro's left after the owner says Creator5 (a restart)
echo "MODEL=Creator5" > "$r/data/ad5x/model.conf"
km "$r" detect > /dev/null
check "override Creator5: model" has Creator5 "$r/run/kiln/model"
check "override Creator5: source" env_is "$r" KILN_MODEL_SOURCE=override
check "override Creator5: no os-release" test ! -e "$r/run/kiln/os-release"
check "override Creator5: no includes" test -z "$(ls "$r/run/kiln/klipper")"
check "override Creator5: enclosure no" env_is "$r" KILN_ENCLOSURE=no
check "override Creator5: cache kept" has MODEL=Creator5Pro "$r/data/ad5x/model.last"
check "override Creator5: no unit description" test ! -e "$r/run/kiln/printer.conf"
check "override Creator5: kiln_has ENCLOSURE no" unit_hasnt "$r" ENCLOSURE
check "override Creator5: no temporary files" test -z "$(find "$r/run/kiln" -maxdepth 1 -name '*.tmp')"

# 2. Stock's machine name: Creator5, quoted, CRLF, last line wins
r=$(newroot)
printf 'MACHINE=Creator5Pro\nMACHINE="Creator5"\r\n' > "$r/us/app_startup.sh"
km "$r" detect > /dev/null
check "stock Creator5 (quoted, CRLF, last wins)" has Creator5 "$r/run/kiln/model"
check "stock Creator5: extras no" env_is "$r" KILN_CHAMBER_FANS=no
check "stock Creator5: no os-release" test ! -e "$r/run/kiln/os-release"
check "stock Creator5: no unit description" test ! -e "$r/run/kiln/printer.conf"
check "stock Creator5: kiln_has CHAMBER_FANS no" unit_hasnt "$r" CHAMBER_FANS

# 3. Stock's name not a Creator 5's: on to stock's Klipper config
r=$(newroot)
stock_startup "$r" "MACHINE=AD5X"
printf '[include printer.base.cfg]\n' > "$r/data/config/printer.cfg"
printf '[heater_generic chamber_heater]\n[gcode_button frontDoor]\npin: !PE0\n' \
	> "$r/data/config/printer.base.cfg"
km "$r" detect > "$T/out"
check "foreign machine name: said" grep -q "'AD5X' is not a Creator 5's" "$T/out"
check "stock config: Pro" has Creator5Pro "$r/run/kiln/model"
check "stock config: source" env_is "$r" KILN_MODEL_SOURCE=stock-config
check "stock config: cached" has SOURCE=stock-config "$r/data/ad5x/model.last"

# 4. A commented-out door button is no evidence; nothing else: default
r=$(newroot)
printf '#[gcode_button frontDoor]\n[heater_generic chamber_heater]\n' \
	> "$r/data/config/printer.base.cfg"
km "$r" detect > /dev/null
check "no evidence: default Creator5" has Creator5 "$r/run/kiln/model"
check "no evidence: source default" env_is "$r" KILN_MODEL_SOURCE=default
check "no evidence: enclosure no" env_is "$r" KILN_ENCLOSURE=no
check "no evidence: chamber heater no" env_is "$r" KILN_CHAMBER_HEATER=no
check "no evidence: no cache" test ! -e "$r/data/ad5x/model.last"

# 5. The cache: stock's files unreadable at this start
r=$(newroot)
printf 'MODEL=Creator5Pro\nSOURCE=stock\n' > "$r/data/ad5x/model.last"
km "$r" detect > /dev/null
check "cache: Pro" has Creator5Pro "$r/run/kiln/model"
check "cache: source" env_is "$r" KILN_MODEL_SOURCE=cache
printf 'MODEL=Bogus\n' > "$r/data/ad5x/model.last"
km "$r" detect > /dev/null
check "bad cache: default" env_is "$r" KILN_MODEL_SOURCE=default

# 6. Extras set by the owner: a Creator 5 with an enclosure added, a Pro
# without its heater; a bad value is said and ignored
r=$(newroot)
stock_startup "$r" "MACHINE=Creator5"
printf 'ENCLOSURE=yes\nCHAMBER_FANS=maybe\n' > "$r/data/ad5x/model.conf"
km "$r" detect > "$T/out"
check "upgrade: model still Creator5" has Creator5 "$r/run/kiln/model"
check "upgrade: enclosure yes" env_is "$r" KILN_ENCLOSURE=yes
check "upgrade: enclosure from override" env_is "$r" KILN_ENCLOSURE_SOURCE=override
check "upgrade: enclosure include" test -f "$r/run/kiln/klipper/enclosure.cfg"
check "upgrade: bad value said" grep -q "CHAMBER_FANS=maybe is not yes, no or auto" "$T/out"
check "upgrade: bad value ignored" env_is "$r" KILN_CHAMBER_FANS=no
check "upgrade: unit description from the image's" grep -qx "KILN_CODENAME='Creator5'" "$r/run/kiln/printer.conf"
check "upgrade: kiln_has ENCLOSURE" unit_has "$r" ENCLOSURE
check "upgrade: kiln_has CHAMBER_FANS no" unit_hasnt "$r" CHAMBER_FANS
check "upgrade: kiln_has CHAMBER_HEATER no" unit_hasnt "$r" CHAMBER_HEATER
r=$(newroot)
stock_startup "$r" "MACHINE=Creator5Pro"
printf 'CHAMBER_HEATER=no\nMODEL=auto\n' > "$r/data/ad5x/model.conf"
km "$r" detect > /dev/null
check "Pro without heater: model from stock" env_is "$r" KILN_MODEL_SOURCE=stock
check "Pro without heater: heater no" env_is "$r" KILN_CHAMBER_HEATER=no
check "Pro without heater: enclosure yes" env_is "$r" KILN_ENCLOSURE=yes
check "Pro without heater: kiln_has CHAMBER_HEATER no" unit_hasnt "$r" CHAMBER_HEATER
check "Pro without heater: kiln_has CHAMBER_FANS" unit_has "$r" CHAMBER_FANS
check "Pro without heater: the variant's name" grep -qx "KILN_NAME='Flashforge Creator 5 Pro'" "$r/run/kiln/printer.conf"
# The enclosure's Klipper file not in the image: no include
rm "$r/klipper/creator5-pro.cfg"
km "$r" detect > /dev/null
check "no Klipper file: no include" test -z "$(ls "$r/run/kiln/klipper")"
# A bad MODEL= is said and the next layer answers
printf 'MODEL=Creator6\n' > "$r/data/ad5x/model.conf"
km "$r" detect > "$T/out"
check "bad MODEL said" grep -q "MODEL=Creator6 is not" "$T/out"
check "bad MODEL: stock answers" env_is "$r" KILN_MODEL_SOURCE=stock

# 7. A shell line in model.conf is text, never run
r=$(newroot)
printf 'MODEL=$(touch %s/pwned)\nENCLOSURE=`touch %s/pwned`\n' "$r" "$r" > "$r/data/ad5x/model.conf"
km "$r" detect > /dev/null
check "model.conf never run" test ! -e "$r/pwned"

# 8. set: writes model.conf, auto takes the line out, bad values refused
r=$(newroot)
km "$r" set model Creator5Pro > /dev/null
km "$r" set enclosure no > /dev/null
check "set model" has MODEL=Creator5Pro "$r/data/ad5x/model.conf"
check "set enclosure" has ENCLOSURE=no "$r/data/ad5x/model.conf"
km "$r" set model auto > /dev/null
check "set auto removes" sh -c "! grep -q MODEL= $r/data/ad5x/model.conf"
check "set auto keeps the rest" has ENCLOSURE=no "$r/data/ad5x/model.conf"
check "set bad model refused" sh -c "! KILN_MODEL_ROOT=$r sh $KM set model Pro"
check "set bad key refused" sh -c "! KILN_MODEL_ROOT=$r sh $KM set heaters yes"
check "set bad value refused" sh -c "! KILN_MODEL_ROOT=$r sh $KM set enclosure maybe"
check "set left no bad line" test "$(wc -l < "$r/data/ad5x/model.conf")" = 1

# 9. The AD5X's image: nothing written, nothing read
r=$(newroot AD5X)
stock_startup "$r" "MACHINE=Creator5Pro"
km "$r" detect > "$T/out"
check "AD5X image: said" grep -q "not a Creator 5 image" "$T/out"
check "AD5X image: no /run/kiln" test ! -e "$r/run/kiln"
check "AD5X image: no cache" test ! -e "$r/data/ad5x/model.last"
check "AD5X image: no unit description" test ! -e "$r/run/kiln/printer.conf"
check "show without a model fails" sh -c "! KILN_MODEL_ROOT=$r sh $KM show"

# 9b. The image's printer as lib/printer.sh reads it (the AD5X's start-up
# scripts read it the same way): no codename, another printer, the first
# VERSION_CODENAME line, the 5 Pro's own os-release still bound
for cn in "" Other; do
	r=$(newroot "$cn")
	[ -n "$cn" ] || sed -i '/^VERSION_CODENAME=/d' "$r/usr/lib/os-release"
	stock_startup "$r" "MACHINE=Creator5Pro"
	km "$r" detect > "$T/out"
	check "codename '$cn': not a Creator 5 image" grep -q "not a Creator 5 image (VERSION_CODENAME '$cn')" "$T/out"
	check "codename '$cn': no /run/kiln" test ! -e "$r/run/kiln"
done
r=$(newroot AD5X)
printf 'VERSION_CODENAME="Creator5"\n' >> "$r/usr/lib/os-release"
km "$r" detect > "$T/out"
check "the first codename line counts" test ! -e "$r/run/kiln"
r=$(newroot Creator5Pro)
stock_startup "$r" "MACHINE=Creator5Pro"
km "$r" detect > "$T/out"
check "codename Creator5Pro: a Creator 5" has Creator5Pro "$r/run/kiln/model"
check "codename Creator5Pro: no os-release of its own" test ! -e "$r/run/kiln/os-release"

# 9c. An image without a description (before it): no unit description,
# the rest as before; a unit description of an earlier start goes
r=$(newroot)
stock_startup "$r" "MACHINE=Creator5Pro"
km "$r" detect > /dev/null
check "a unit description to start with" test -f "$r/run/kiln/printer.conf"
rm -rf "$r/usr/share/kiln"
km "$r" detect > /dev/null
check "no image description: model still found" has Creator5Pro "$r/run/kiln/model"
check "no image description: no unit description" test ! -e "$r/run/kiln/printer.conf"
# A variant file without the model's codename: the image's, extras set
r=$(newroot)
stock_startup "$r" "MACHINE=Creator5Pro"
rm "$r/usr/share/kiln/variants/creator5-pro.conf"
km "$r" detect > /dev/null
check "no variant file: the image's with the extras" grep -qx "KILN_CODENAME='Creator5'" "$r/run/kiln/printer.conf"
check "no variant file: kiln_has ENCLOSURE" unit_has "$r" ENCLOSURE

# S05kiln-model binds both files and takes both off again
S05=$ROOT/buildroot/board/creator5/kiln-model/S05kiln-model
check "S05: binds the unit description" grep -q 'bind /run/kiln/printer.conf "\$DESC"' "$S05"
check "S05: unbinds it" test "$(grep -c 'unbind "\$DESC"' "$S05")" = 2

# 10. USB test mode: usershare bound at /tmp/usershare by the stick
r=$(newroot)
mkdir -p "$r/tmp/usershare"
printf 'MACHINE=Creator5Pro\n' > "$r/tmp/usershare/app_startup.sh"
KILN_MODEL_ROOT=$r KILN_C5_KLIPPER_DIR=/klipper AD5X_LIB=$LIB sh "$KM" detect > /dev/null
check "USB test mode: /tmp/usershare read" env_is "$r" KILN_MODEL_SOURCE=stock

echo
if [ $fails -eq 0 ]; then echo "all passed"; else echo "$fails failed"; exit 1; fi
