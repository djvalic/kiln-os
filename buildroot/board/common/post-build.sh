#!/bin/sh
# Runs after the target tree is assembled ($1 = target dir), in every
# printer's build (board/common: the parts every device uses; a device's
# own post-build.sh, if any, runs after it: docs/devices.md).
# - The device: /etc/kiln/device.json and os-release's VERSION_CODENAME from
#   board/<BR2_KILN_PRINTER>/device.toml (kiln_device.py).
# - Vendor files on the Flashforge X2600 printers (board/flashforge-x2600/
#   bundle-stock.sh): none by default (the printer's own
#   copies in /data/ad5x/vendor are used); a private build
#   (BR2_AD5X_BUNDLE_VENDOR=y or AD5X_VENDOR_FREE=0) copies the stock driver
#   modules and board tools from the local firmware download.
# - Drops Buildroot's S50nginx and sample pages: S63nginx starts nginx.
# - NetworkManager's state on /data, unused parts of it dropped (network-nm.sh).
# - Makes Klipper's prebuilt c_helper.so newer than its sources, so klippy
#   doesn't try to rebuild it (the printer has no compiler).
# - Compiles Klipper and Moonraker to bytecode: the root is read-only, so
#   Python can't cache it and would compile everything at every start.
set -e
TARGET=$1

# Root's password in the image: the default "root" instead of an empty one
# (lib/rootpw.sh, docs/install.md "SSH login and the root password")
. "$BR2_EXTERNAL_AD5X_PATH/board/common/root-default.sh"
root_default_shadow "$TARGET"

# Files of earlier builds that packages no longer install: Buildroot never
# removes anything from the target tree, so drop them here.
# S07ad5x-stock-helpers (replaced by S07ad5x-board) mounted slot A, now the
# recovery OS, and ran a second heartbeat. S50crond, the crond and crontab
# links and /etc/cron: from builds before busybox.fragment turned crond
# off (Kiln OS schedules nothing with cron).
for f in etc/init.d/S07ad5x-stock-helpers etc/init.d/S50crond \
		usr/sbin/crond usr/bin/crontab; do
	rm -f "$TARGET/$f"
done
rmdir "$TARGET/etc/cron/crontabs" "$TARGET/etc/cron" 2>/dev/null || true
REPO=$(cd "$BR2_EXTERNAL_AD5X_PATH/.." && pwd)

# Vendor files on the Flashforge X2600 printers (flashforge-x2600 in the
# image): none, or bundled in a private build (shared with the recovery
# image)
if grep -qx 'BR2_PACKAGE_FLASHFORGE_X2600=y' "${BR2_CONFIG:?}"; then
	. "$BR2_EXTERNAL_AD5X_PATH/board/flashforge-x2600/bundle-stock.sh"
	bundle_stock "$TARGET"
fi

rm -f "$TARGET/etc/init.d/S50nginx" "$TARGET/etc/logrotate.d/nginx"
rm -rf "$TARGET/usr/html"

# NetworkManager (docs/network.md): its state on /data (the root is
# read-only; S40ad5x-network makes the directory, the connections are in
# /run), and room in the 100 MiB slot: parts nothing here uses
. "$BR2_EXTERNAL_AD5X_PATH/board/common/network-nm.sh"
nm_target "$TARGET"

# Room in the 100 MiB slot: Python libraries' test suites, type stubs and C
# headers, numpy's Fortran wrapper generator and pip's bundled wheel
# (ensurepip): nothing on the printer uses them. With
# BR2_PACKAGE_PYTHON3_PYC_ONLY the libraries are bytecode only; Klipper and
# Moonraker (/usr/lib/klipper, /usr/lib/moonraker) keep their sources.
PYLIB=$(ls -d "$TARGET"/usr/lib/python3.* 2>/dev/null | head -1)
if [ -n "$PYLIB" ]; then
	find "$PYLIB/site-packages" -depth -type d \( -name tests -o -name test \) \
		-exec rm -rf {} +
	find "$PYLIB" \( -name '*.pyi' -o -name py.typed \) -delete
	# Bytecode only: the libraries' .pyc sit next to where the .py was;
	# __pycache__ copies (numpy installs its own) are never read
	if [ -f "$PYLIB/os.pyc" ]; then
		find "$PYLIB" -depth -type d -name __pycache__ -exec rm -rf {} +
	fi
	rm -rf "$PYLIB/ensurepip" "$PYLIB/site-packages/numpy/f2py" \
		"$PYLIB/site-packages/numpy/_core/include" \
		"$PYLIB"/site-packages/numpy/_pyinstaller
	# The libraries' build-only files: C/C++ sources and headers and Cython
	# declarations (greenlet, wrapt, cffi, streaming_form_data, numpy,
	# dbus_fast) next to their compiled modules. Klipper's chelper sources
	# are in /usr/lib/klipper, not here.
	find "$PYLIB/site-packages" -type f \( -name '*.c' -o -name '*.cpp' \
		-o -name '*.h' -o -name '*.hpp' -o -name '*.pxd' \) -delete
	# Bytecode never loaded: Python picks a compiled module (.so) over a
	# .pyc of the same name (dbus_fast ships both)
	find "$PYLIB/site-packages" -name '*.cpython-3*.so' | while read -r so; do
		rm -f "${so%%.cpython-3*}.pyc"
	done
	# Standard library parts nothing here uses: subinterpreters,
	# remote debugging (python -m asyncio ps), the profiler (cProfile),
	# demos and jokes, the build Makefile (config-3.*), numpy's test tools
	# (numpy imports numpy.testing only when asked for it)
	rm -rf "$PYLIB"/lib-dynload/_interp*.so \
		"$PYLIB"/lib-dynload/_remote_debugging.*.so \
		"$PYLIB"/lib-dynload/_lsprof.*.so \
		"$PYLIB/turtledemo" "$PYLIB/__phello__" "$PYLIB"/antigravity.py* \
		"$PYLIB"/this.py* "$PYLIB"/config-3.* \
		"$PYLIB/site-packages/numpy/testing" \
		"$PYLIB"/site-packages/numpy/conftest.py*
fi

# Room in the 100 MiB slot: programs nothing on the printer runs, which no
# Buildroot option leaves out. The sqlite3 shell (Moonraker uses the
# library through Python's sqlite3 module), sudo's log server, log sender
# and sudoers converter, iproute2's tc and bridge (NetworkManager and the
# network scripts use ip only) with tc's data, ustreamer-dump, lzo's
# example programs, git's Perl modules (no Perl), libstdc++'s gdb script
# and libevent's RPC generator.
rm -rf "$TARGET/usr/bin/sqlite3" "$TARGET/usr/bin/cvtsudoers" \
	"$TARGET/usr/sbin/sudo_logsrvd" "$TARGET/usr/sbin/sudo_sendlog" \
	"$TARGET/etc/sudo_logsrvd.conf" "$TARGET/sbin/tc" "$TARGET/sbin/bridge" \
	"$TARGET/usr/lib/tc" "$TARGET/usr/bin/ustreamer-dump" \
	"$TARGET/usr/libexec/lzo/examples" "$TARGET/usr/share/perl5" \
	"$TARGET"/usr/lib/libstdc++*-gdb.py "$TARGET/usr/bin/event_rpcgen.py"
rmdir "$TARGET/usr/libexec/lzo" 2>/dev/null || true

# git: only what cloning and updating a plugin over https needs (all
# builtins, plus git-remote-http(s), and git-submodule, a shell script
# over the builtin submodule--helper, for plugins with submodules, issue
# #69); its servers, mail/svn/p4/cvs tools and Perl/Python scripts (no
# Perl on the printer) go. git-sh-i18n--envsubst (2.5 MB) goes too: git
# submodule asks for it only for its usage text, and the plugin manager
# leaves out the "not a git command" lines that gives (git_output).
GC=$TARGET/usr/libexec/git-core
if [ -d "$GC" ]; then
	for f in "$GC"/*; do
		[ "$f" -ef "$TARGET/usr/bin/git" ] && continue
		case ${f##*/} in
		git-remote-http|git-remote-https|git-sh-setup|git-sh-i18n|git-submodule) ;;
		*) rm -rf "$f" ;;
		esac
	done
	rm -rf "$TARGET/usr/share/gitweb" "$TARGET/usr/share/git-core/templates/hooks" \
		"$TARGET/usr/bin/scalar" "$TARGET/usr/bin/git-shell" \
		"$TARGET/usr/bin/git-upload-archive" "$TARGET/usr/bin/git-cvsserver"
fi

# Kiln OS version (docs/updates.md): AD5X_VERSION from tools/release.sh,
# else from git: v0.1.2+3.gabc1234 (3 commits after the tag v0.1.2;
# "+" is build metadata, so the printer offers v0.1.3 but not v0.1.2).
# The printer's update check (Moonraker's kiln_os) reads /etc/kiln-version.
KVER=${AD5X_VERSION:-}
KCOMMIT=$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)
if [ -z "$KVER" ]; then
	d=$(git -C "$REPO" describe --tags --long --match 'v[0-9]*' 2>/dev/null || true)
	if [ -n "$d" ]; then
		KVER=$(echo "$d" | sed 's/^\(.*\)-\([0-9]*\)-g\([0-9a-f]*\)$/\1+\2.g\3/')
	else
		KVER="v0.0.0+dev.g$(echo "$KCOMMIT" | cut -c1-7)"
	fi
fi
# The commit's date, not the build's: two builds of one commit make the same
# image (KILN_DATE_EPOCH: a build system that has no .git here passes it)
KEPOCH=${KILN_DATE_EPOCH:-$(git -C "$REPO" log -1 --format=%ct 2>/dev/null || date +%s)}
KDATE=$(date -u -d "@$KEPOCH" +%Y-%m-%d)
printf 'VERSION=%s\nCOMMIT=%s\nDATE=%s\n' "$KVER" "$KCOMMIT" "$KDATE" \
	> "$TARGET/etc/kiln-version"

# The recovery OS this release goes with (docs/recovery-os.md, "Updates"):
# S99ad5x-update-recovery writes it into slot A when slot A holds another
# one. AD5X_RECOVERY_IMAGE (tools/autobuild.sh, tools/release.sh: the
# recovery image built just before this one); without it the image carries
# none and the printer keeps the recovery OS it has.
R=$TARGET/usr/share/ad5x/recovery
rm -rf "$R"
if [ -n "${AD5X_RECOVERY_IMAGE:-}" ]; then
	[ "$(head -c 4 "$AD5X_RECOVERY_IMAGE")" = hsqs ] ||
		{ echo "post-build: $AD5X_RECOVERY_IMAGE is not a squashfs image" >&2; exit 1; }
	# This printer's recovery OS only (board/flashforge-x2600-recovery/post-image.sh
	# writes rootfs.hwrevision next to it; an image without one is from
	# before the Creator 5's, so the AD5X's)
	rboard=ad5x
	[ -f "${AD5X_RECOVERY_IMAGE%/*}/rootfs.hwrevision" ] &&
		read -r rboard _ < "${AD5X_RECOVERY_IMAGE%/*}/rootfs.hwrevision"
	rprinter=$(sed -n 's/^BR2_KILN_PRINTER="\(.*\)"$/\1/p' "${BR2_CONFIG:?}")
	[ "$rboard" = "${rprinter:-ad5x}" ] ||
		{ echo "post-build: $AD5X_RECOVERY_IMAGE is the $rboard's recovery OS, this image is for the ${rprinter:-ad5x}" >&2; exit 1; }
	mkdir -p "$R"
	cp "$AD5X_RECOVERY_IMAGE" "$R/rootfs.squashfs"
	sha256sum < "$R/rootfs.squashfs" | cut -d' ' -f1 > "$R/rootfs.sha256"
	# its content ID (board/common/recovery/post-build.sh): what slot A is compared by
	cp "${AD5X_RECOVERY_IMAGE%/*}/rootfs.id" "$R/rootfs.id" ||
		{ echo "post-build: no rootfs.id next to $AD5X_RECOVERY_IMAGE" >&2; exit 1; }
	echo "post-build: recovery OS image included ($(wc -c < "$R/rootfs.squashfs") bytes)"
fi

# Marks our root filesystem (USB test mode looks for it)
echo "Kiln OS $KVER ($KDATE)" > "$TARGET/etc/ad5x-release"
# The printer this image is for (BR2_KILN_PRINTER) and what it is, from its
# board/<device>/device.toml alone (docs/devices.md): /etc/kiln/device.json
# (Moonraker's kiln_os, the update scripts) and os-release's
# VERSION_CODENAME. HelixScreen tells the printer by the codename (or by
# stock's /usr/prog, which our root doesn't have): the AD5X gets its
# factory touch fit, the Creator 5 none (its digitizer spans the panel).
# One image serves the Creator 5 and the 5 Pro: "Creator5" here, which one
# is fitted is found at run time.
KILN_PRINTER=$(sed -n 's/^BR2_KILN_PRINTER="\(.*\)"$/\1/p' "${BR2_CONFIG:?}")
DEVICE_TOML=$BR2_EXTERNAL_AD5X_PATH/board/${KILN_PRINTER:?no BR2_KILN_PRINTER}/device.toml
KILN_DEVICE_PY=$BR2_EXTERNAL_AD5X_PATH/board/common/kiln_device.py
"$HOST_DIR/bin/python3" "$KILN_DEVICE_PY" check "$DEVICE_TOML"
[ "$("$HOST_DIR/bin/python3" "$KILN_DEVICE_PY" get "$DEVICE_TOML" id)" = "$KILN_PRINTER" ] ||
	{ echo "post-build: $DEVICE_TOML is not BR2_KILN_PRINTER's ($KILN_PRINTER)" >&2; exit 1; }
mkdir -p "$TARGET/etc/kiln"
"$HOST_DIR/bin/python3" "$KILN_DEVICE_PY" json "$DEVICE_TOML" > "$TARGET/etc/kiln/device.json"
# The feature registry (klipper/common/features.toml) for readers on the
# printer: the plugin manager reads which features an owner can add
mkdir -p "$TARGET/usr/share/kiln"
"$HOST_DIR/bin/python3" "$KILN_DEVICE_PY" features > "$TARGET/usr/share/kiln/features.json"
# The root agent's device mode (device.toml [kiln] root_agent; docs/
# devices.md, "Root agent"): /usr/lib/kiln/device/root-agent, which
# S68ad5x-update-agent's gate (lib/printer.sh kiln_root_agent) looks for.
# Never on the AD5X (its agent runs in full; kiln_device.py refuses the
# key there), so its image gets nothing new here.
rm -f "$TARGET/usr/lib/kiln/device/root-agent"
if [ "$("$HOST_DIR/bin/python3" "$KILN_DEVICE_PY" get "$DEVICE_TOML" root_agent)" = true ]; then
	mkdir -p "$TARGET/usr/lib/kiln/device"
	: > "$TARGET/usr/lib/kiln/device/root-agent"
fi
CODENAME=$("$HOST_DIR/bin/python3" "$KILN_DEVICE_PY" get "$DEVICE_TOML" codename)
echo "VERSION_CODENAME=\"$CODENAME\"" >> "$TARGET/usr/lib/os-release"
# The OS name Fluidd/Moonraker show (ID stays buildroot)
sed -i -e 's/^NAME=.*/NAME="Kiln OS"/' \
	-e "s/^PRETTY_NAME=.*/PRETTY_NAME=\"Kiln OS $KVER ($KDATE)\"/" \
	"$TARGET/usr/lib/os-release"
# Plugin API version (docs/plugin-api.md), from ad5x_plugins.py
api=$(sed -n 's/^PLUGIN_API_VERSION = "\(.*\)"$/\1/p' \
	"$TARGET/usr/lib/klipper/klippy/extras/ad5x_plugins.py")
if [ -n "$api" ]; then
	echo "AD5X_PLUGIN_API=\"$api\"" >> "$TARGET/usr/lib/os-release"
fi

CH=$TARGET/usr/lib/klipper/klippy/chelper
if [ -f "$CH/c_helper.so" ]; then
	touch -d '+1 day' "$CH/c_helper.so" 2>/dev/null || touch "$CH/c_helper.so"
fi

# Same Python version on the host (host-python3) as on the target.
# unchecked-hash: the .pyc stays valid whatever the file times are.
# -s/-p: the code's file name is the path on the printer (/usr/lib/...),
# not the build folder's (tracebacks; the .pyc then don't change with the
# build folder), as display-connector.mk does
for d in usr/lib/klipper usr/lib/moonraker; do
	[ -d "$TARGET/$d" ] || continue
	"$HOST_DIR/bin/python3" -m compileall -q -j 0 \
		--invalidation-mode unchecked-hash -s "$TARGET" -p / "$TARGET/$d" >/dev/null
done

# The content ID, last (board/common/content_id.py): with /etc/ad5x-release
# the key the boot confirmation tells releases apart by (S99ad5x-booted),
# also two builds with the same release line
"$HOST_DIR/bin/python3" "$BR2_EXTERNAL_AD5X_PATH/board/common/content_id.py" "$TARGET"
