#!/bin/sh
# Kiln bring-up, one shot: stock's app_startup.sh runs this from the USB
# stick before it starts its app. With kiln-c5/boot-kiln-once on the stick
# it deletes that flag and chainloads Kiln's bring-up system at once, so the
# heater, toolhead and level boards stay in their boot stage (nobody sent
# "A"). Without the flag it exits 1 and stock boots as always.
# Everything it does goes to the kernel log (stock's zMod keeps it in
# console.log if the jump doesn't happen).
D=$(dirname "$0")
F=$D/kiln-c5/boot-kiln-once
[ -f "$F" ] || exit 1
rm -f "$F"; sync
exec >/dev/kmsg 2>&1
echo "kiln hook: staging from $D"
# The jump runs from /tmp: the stick goes away when go-now unbinds USB
cp "$D/kiln-c5/chainload-c5.sh" /tmp/chainload-c5.sh || exit 1
sed -i 's|exec >/dev/console 2>&1 </dev/null|exec >/dev/kmsg 2>\&1 </dev/null|' /tmp/chainload-c5.sh
DIR=$D/kiln-c5 IMAGE=$D/kiln-c5/xImage-mcu sh /tmp/chainload-c5.sh stage \
	c5.root=kiln-root-c5e.squashfs c5.stick=/media \
	c5.init=/media/kiln-c5/kiln-pre-init.sh ad5x.noslot
rc=$?
echo "kiln hook: stage rc=$rc"
[ "$rc" -eq 0 ] || exit 1
sync
mount -o remount,ro "$D"
echo "kiln hook: go-now in the foreground"
sh /tmp/chainload-c5.sh go-now
echo "kiln hook: go-now returned $?"
# The jump didn't happen: stay out of stock's way, its startup goes on
rmmod chainload
exit 1
