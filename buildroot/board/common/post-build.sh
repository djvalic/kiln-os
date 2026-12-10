#!/bin/sh
# Runs first in every main image's build ($1 = target dir); then the
# printer's own board/<printer>/post-build.sh (each defconfig names both,
# docs/printers.md). Shared by every printer: nothing here names one.
# - The printer description (board/<printer>/printer.conf and its
#   parents, printer-desc.sh): the codename for os-release, and the merged
#   description as /usr/share/kiln/printer.conf, its variants' as
#   /usr/share/kiln/variants/<variant>.conf (kiln-model binds one).
# - Drops Buildroot's S50nginx and sample pages: S63nginx starts nginx.
# - NetworkManager's state on /data, unused parts of it dropped (network-nm.sh).
# - Drops the start scripts of other printers (board/*/init.d) that an
#   earlier build of this output directory left in the target.
# - Makes Klipper's prebuilt c_helper.so newer than its sources, so klippy
#   doesn't try to rebuild it (the printer has no compiler).
# - Compiles Klipper and Moonraker to bytecode: the root is read-only, so
#   Python can't cache it and would compile everything at every start.
#   The printer's post-build runs after this: it adds nothing to
#   /usr/lib/klipper or /usr/lib/moonraker.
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

# The printer this image is for and its description (docs/printers.md)
KILN_PRINTER=$(sed -n 's/^BR2_KILN_PRINTER="\(.*\)"$/\1/p' "${BR2_CONFIG:?}")
. "$BR2_EXTERNAL_AD5X_PATH/board/common/printer-desc.sh"
KILN_DESC=$(kiln_desc_merge "$BR2_EXTERNAL_AD5X_PATH/board" "${KILN_PRINTER:?no BR2_KILN_PRINTER}") ||
	{ echo "post-build: no printer description for $KILN_PRINTER" >&2; exit 1; }
CODENAME=$(echo "$KILN_DESC" | sed -n "s/^KILN_CODENAME='\(.*\)'$/\1/p")
[ -n "$CODENAME" ] || { echo "post-build: $KILN_PRINTER has no KILN_CODENAME" >&2; exit 1; }

# Start scripts of other printers (board/<printer>/init.d) from an
# earlier build in this output directory: Buildroot never removes
# anything from the target tree. The printer's post-build installs its own.
for d in "$BR2_EXTERNAL_AD5X_PATH"/board/*/init.d; do
	[ "$d" = "$BR2_EXTERNAL_AD5X_PATH/board/$KILN_PRINTER/init.d" ] && continue
	for s in "$d"/S*; do
		[ -f "$s" ] && rm -f "$TARGET/etc/init.d/${s##*/}"
	done
done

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
KDATE=$(date -u +%Y-%m-%d)
printf 'VERSION=%s\nCOMMIT=%s\nDATE=%s\n' "$KVER" "$KCOMMIT" "$KDATE" \
	> "$TARGET/etc/kiln-version"

# Marks our root filesystem (USB test mode looks for it)
echo "Kiln OS $KVER ($KDATE)" > "$TARGET/etc/ad5x-release"
# The printer's codename (its description's KILN_CODENAME: AD5X,
# Creator5): lib/printer.sh, Moonraker's kiln_os and HelixScreen tell the
# printer by it (HelixScreen also by stock's /usr/prog, which our root
# doesn't have). One image serves the Creator 5 and the 5 Pro: "Creator5"
# here, which one is fitted is found at run time (kiln-model).
echo "VERSION_CODENAME=\"$CODENAME\"" >> "$TARGET/usr/lib/os-release"
# The merged printer description, for code that asks for a capability
# (lib/printer.sh kiln_has, Moonraker's kiln_os; docs/printers.md)
mkdir -p "$TARGET/usr/share/kiln"
printf '# Kiln OS printer description: %s (board/common/printer-desc.sh)\n%s\n' \
	"$KILN_PRINTER" "$KILN_DESC" > "$TARGET/usr/share/kiln/printer.conf"
chmod 0644 "$TARGET/usr/share/kiln/printer.conf"
# Its variants' merged descriptions (KILN_VARIANTS; none on the AD5X):
# what kiln-model binds over printer.conf on such a unit
rm -rf "$TARGET/usr/share/kiln/variants"
VARIANTS=$(echo "$KILN_DESC" | sed -n "s/^KILN_VARIANTS='\(.*\)'$/\1/p")
for v in $VARIANTS; do
	vd=$(kiln_desc_merge "$BR2_EXTERNAL_AD5X_PATH/board" "$KILN_PRINTER/$v") ||
		{ echo "post-build: no description for the variant $KILN_PRINTER/$v" >&2; exit 1; }
	mkdir -p "$TARGET/usr/share/kiln/variants"
	printf '# Kiln OS printer description: %s/%s (board/common/printer-desc.sh)\n%s\n' \
		"$KILN_PRINTER" "$v" "$vd" > "$TARGET/usr/share/kiln/variants/$v.conf"
	chmod 0644 "$TARGET/usr/share/kiln/variants/$v.conf"
done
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
for d in usr/lib/klipper usr/lib/moonraker; do
	[ -d "$TARGET/$d" ] || continue
	"$HOST_DIR/bin/python3" -m compileall -q -j 0 \
		--invalidation-mode unchecked-hash "$TARGET/$d" >/dev/null
done
