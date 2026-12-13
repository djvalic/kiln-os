################################################################################
# Kiln Cargo package infrastructure
#
# Like Buildroot's pkg-cargo.mk, but for Kiln's own Rust target
# mipsel-kiln-linux-gnu (MIPS32r5, FP64, NaN2008, glibc), which Buildroot's
# host-rustc can't build for. Uses host-kiln-rust (pinned nightly) and
# builds std from rust-src for each package (-Zbuild-std). The target is
# chosen per CPU (KILN_RUST_TARGET_NAME below).
#
# A package sets the usual generic-package variables and then
# $(eval $(kiln-cargo-package)). Kiln's own crates are one Cargo workspace
# (rust/: one Cargo.lock): such a package's SITE is the workspace root and
# <PKG>_CARGO_PACKAGE the package to build. Optional:
#   <PKG>_CARGO_PACKAGE     workspace package to build (cargo -p NAME)
#   <PKG>_SUBDIR            Cargo.toml (and Cargo.lock) in a subdirectory
#   <PKG>_CARGO_TARGET_SPEC the target spec to build with (default: the
#                           tree's, KILN_RUST_TARGET_SPEC_SRC); a
#                           downloaded source names its own copy, so the
#                           build is the one its build script makes.
#                           Only for a target with a spec file (MIPS):
#                           a Rust built-in target ignores it
#   <PKG>_CARGO_ENV         extra environment for cargo build
#   <PKG>_CARGO_BUILD_OPTS  extra options for cargo build (e.g. --bin x)
#   <PKG>_CARGO_BINS        binaries to install into /usr/bin, each NAME
#                           or NAME:INSTALLED_NAME (default: the package's
#                           lowercase name without "kiln-rust-")
#   <PKG>_CARGO_PYO3        YES: a PyO3 extension module; adds python3
#                           and the PyO3 cross-build variables
#   <PKG>_CARGO_PYO3_MODULES  lib crate names to install as
#                           site-packages/NAME.so (default with PYO3:
#                           the package's name, "-" as "_")
#   <PKG>_CARGO_BIN_SHA256  NAME:SHA256 words: after the build, each
#                           binary NAME must have that sha256, or the build
#                           stops (a pinned source that must give a known
#                           binary; release builds only, not BR2_ENABLE_DEBUG;
#                           the pins are MIPS binaries: a Rust built-in
#                           target doesn't check them)
#   <PKG>_INSTALL_TARGET_CMDS  replaces the default install entirely
#
# Downloads, so the build itself runs offline (cargo --offline --locked):
#  - SITE_METHOD=local (Kiln's own crates in rust/): the dependencies
#    named in Cargo.lock (the whole workspace's) are vendored by
#    kiln-cargo-vendor into
#    $(DL_DIR)/<pkg>/<pkg>-vendor-<Cargo.lock sha256>.tar.gz, as part of
#    "make <pkg>-source" (and so "make source"). Cargo.lock must be
#    committed; it is the pin (sha256 of every crate).
#  - Downloaded sources: Buildroot's own cargo vendoring
#    (DOWNLOAD_POST_PROCESS = cargo) with host-kiln-rust's cargo; the
#    vendored tarball's sha256 goes into the package's .hash as usual.
#  - std's own crates come from rust-src (host-kiln-rust); before
#    configure they and the package's crates are linked into the build's
#    CARGO_HOME/registry/src (kiln-cargo-vendor-registry).
################################################################################

# Kiln's Rust target, per CPU. The packages are offered only where
# kiln-rust/Config.in.host's BR2_PACKAGE_HOST_KILN_RUST_ARCH_SUPPORTS says
# so (today the X2600's MIPS ABI alone).
#  - MIPS (the X2600: MIPS32r5, FP64, NaN2008, glibc): Kiln's own target
#    spec mipsel-kiln-linux-gnu (kiln-rust/mipsel-kiln-linux-gnu.json, or
#    the package source's copy, <PKG>_CARGO_TARGET_SPEC);
#  - aarch64: Rust's built-in aarch64-unknown-linux-gnu, no spec file
#    (KILN_RUST_TARGET_BUILTIN). Not turned on in ARCH_SUPPORTS until a
#    build and the programs' own tests have run on it.
# Set here, before the packages' .mk files are read (they use it then).
ifeq ($(BR2_mipsel),y)
KILN_RUST_TARGET_NAME = mipsel-kiln-linux-gnu
KILN_RUST_TARGET_BUILTIN =
else ifeq ($(BR2_aarch64),y)
KILN_RUST_TARGET_NAME = aarch64-unknown-linux-gnu
KILN_RUST_TARGET_BUILTIN = YES
endif

KILN_CARGO = $(KILN_RUST_PREFIX)/bin/cargo
KILN_RUSTC = $(KILN_RUST_PREFIX)/bin/rustc
# At download time (vendoring) the package's own per-package host dir is
# not filled yet (that happens before configure): use host-kiln-rust's,
# where it was installed
KILN_RUST_DL_PREFIX = $(if $(BR2_PER_PACKAGE_DIRECTORIES),$(PER_PACKAGE_DIR)/host-kiln-rust/host,$(HOST_DIR))/lib/kiln-rust
KILN_CARGO_DL = $(KILN_RUST_DL_PREFIX)/bin/cargo
# Registry cache for vendoring only (like Buildroot's BR_CARGO_HOME)
KILN_CARGO_HOME = $(DL_DIR)/kiln-cargo-home
KILN_CARGO_SCRIPTS = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-rust
KILN_CARGO_TARGET_VAR = $(call UPPERCASE,$(KILN_RUST_TARGET_NAME))
KILN_CARGO_TARGET_CVAR = $(subst -,_,$(KILN_RUST_TARGET_NAME))
KILN_CARGO_PROFILE = $(if $(BR2_ENABLE_DEBUG),debug,release)

# Environment for every cargo build. Nothing from the user's rustup or
# ~/.cargo/bin: our cargo and rustc by full path, PATH with ours first.
# Optimisation, LTO, codegen units, panic and strip come from the
# workspace's [profile.release] (rust/Cargo.toml), so the image carries
# what rust/build.sh builds and the checks test. Buildroot's own
# CARGO_PROFILE_* words (pkg-cargo.mk: opt-level from BR2_OPTIMIZE_*, 16
# codegen units, no LTO) are not passed on. <PKG>_CARGO_ENV comes later
# and can still set CARGO_PROFILE_RELEASE_* for one package.
# cc-rs (build scripts that compile C for the target) gets the target
# compiler through the per-target variables, the host compiler through
# HOST_CC, so neither leaks into the other.
KILN_CARGO_ENV = \
	PATH=$(KILN_RUST_PREFIX)/bin:$(BR_PATH) \
	CARGO=$(KILN_CARGO) \
	RUSTC=$(KILN_RUSTC) \
	RUSTC_WRAPPER= \
	CARGO_BUILD_RUSTC_WRAPPER= \
	RUSTUP_TOOLCHAIN= \
	RUSTFLAGS= \
	CARGO_ENCODED_RUSTFLAGS= \
	CARGO_INCREMENTAL=0 \
	CARGO_TARGET_$(KILN_CARGO_TARGET_VAR)_LINKER=$(TARGET_CC) \
	CC_$(KILN_CARGO_TARGET_CVAR)="$(TARGET_CC)" \
	CXX_$(KILN_CARGO_TARGET_CVAR)="$(TARGET_CXX)" \
	AR_$(KILN_CARGO_TARGET_CVAR)="$(TARGET_AR)" \
	CFLAGS_$(KILN_CARGO_TARGET_CVAR)="$(TARGET_CFLAGS)" \
	CXXFLAGS_$(KILN_CARGO_TARGET_CVAR)="$(TARGET_CXXFLAGS)" \
	HOST_CC="$(HOSTCC)" \
	HOST_CXX="$(HOSTCXX)" \
	PKG_CONFIG="$(PKG_CONFIG_HOST_BINARY)" \
	PKG_CONFIG_ALLOW_CROSS=1

# std without its default features (backtrace, panic-unwind), as
# rust/build.sh builds it. The target spec (--target, per package:
# <PKG>_CARGO_TARGET_SPEC) is the tree's or the package source's, not
# host-kiln-rust's installed copy, which an incremental build keeps from
# when host-kiln-rust was installed: a changed spec (e.g. +nomadd4)
# reaches the packages without rebuilding the toolchain.
KILN_CARGO_BUILD_STD_OPTS = \
	-Zbuild-std=std,panic_abort \
	-Zbuild-std-features= \
	$(if $(KILN_RUST_TARGET_BUILTIN),,-Zjson-target-spec)

define KILN_CARGO_DEFAULT_CONFIG
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "VENDOR"
endef
export KILN_CARGO_DEFAULT_CONFIG

################################################################################
# inner-kiln-cargo-package
#  argument 1 is the lowercase package name
#  argument 2 is the uppercase package name
#  argument 3 is the uppercase package name (no host packages here)
#  argument 4 is the type (target only)
################################################################################

define inner-kiln-cargo-package

ifneq ($(4),target)
$$(error $(1): kiln-cargo-package is for target packages only)
endif

$(2)_DEPENDENCIES += host-kiln-rust

ifeq ($$($(2)_CARGO_PYO3),YES)
$(2)_DEPENDENCIES += python3
$(2)_CARGO_PYO3_MODULES ?= $$(subst -,_,$(1))
# PyO3 reads the target Python's sysconfig data from the staging dir
$(2)_KILN_CARGO_PYO3_ENV = \
	PYO3_CROSS=1 \
	PYO3_CROSS_LIB_DIR=$$(STAGING_DIR)/usr/lib \
	PYO3_CROSS_PYTHON_VERSION=$$(PYTHON3_VERSION_MAJOR) \
	PYO3_CROSS_PYTHON_IMPLEMENTATION=CPython
endif

# --target: the spec file, or the built-in target's name
ifeq ($(KILN_RUST_TARGET_BUILTIN),YES)
$(2)_KILN_CARGO_TARGET = $$(KILN_RUST_TARGET_NAME)
else
$(2)_CARGO_TARGET_SPEC ?= $$(KILN_RUST_TARGET_SPEC_SRC)
$(2)_KILN_CARGO_TARGET = $$($(2)_CARGO_TARGET_SPEC)
endif

$(2)_CARGO_BINS ?= $$(if $$(filter YES,$$($(2)_CARGO_PYO3)),,$$(patsubst kiln-rust-%,%,$(1)))

# The package's own build output (if someone built it by hand) is not
# copied in
$(2)_OVERRIDE_SRCDIR_RSYNC_EXCLUSIONS += --exclude=/target --exclude=/VENDOR

ifeq ($$($(2)_SITE_METHOD),local)
$(2)_KILN_CARGO_MANIFEST = $$(if $$($(2)_SUBDIR),$$($(2)_SUBDIR)/)Cargo.toml
$(2)_KILN_CARGO_LOCK = $$($(2)_SITE)/$$(if $$($(2)_SUBDIR),$$($(2)_SUBDIR)/)Cargo.lock
else
# Buildroot's cargo vendoring at download time, run with our cargo
$(2)_DOWNLOAD_DEPENDENCIES += host-kiln-rust
$(2)_DOWNLOAD_POST_PROCESS = cargo
$(2)_DL_ENV += CARGO_HOME=$$(KILN_CARGO_HOME) RUSTC=$$(KILN_RUST_DL_PREFIX)/bin/rustc PATH=$$(KILN_RUST_DL_PREFIX)/bin:$$(BR_PATH)
ifneq ($$($(2)_SUBDIR),)
$(2)_DOWNLOAD_POST_PROCESS_OPTS += -m$$($(2)_SUBDIR)/Cargo.toml
endif
endif

ifndef $(2)_LICENSE
 ifdef $(3)_LICENSE
  $(2)_LICENSE = $$($(3)_LICENSE)
 endif
endif
ifneq ($$($(2)_LICENSE),)
$(2)_LICENSE += , vendored dependencies licenses probably not listed
endif

# Before configure: local vendored crates in place, a source replacement
# config, the package's and std's crates laid out under the build's
# CARGO_HOME as a registry build has them (kiln-cargo-vendor-registry:
# the same panic location paths, so the same bytes as rust/build.sh)
define $(2)_KILN_CARGO_VENDOR_SETUP
	$$(if $$($(2)_KILN_CARGO_MANIFEST), \
		rm -rf $$(@D)/VENDOR $$(@D)/.cargo && \
		gzip -dc $$($(2)_KILN_CARGO_VENDOR_TARBALL) | \
			$$(TAR) -C $$(@D) --strip-components=1 $$(TAR_OPTIONS) -)
	mkdir -p $$(@D)/VENDOR $$(@D)/.cargo
	test -s $$(@D)/.cargo/config.toml || \
		printf '%s\n' "$$$${KILN_CARGO_DEFAULT_CONFIG}" > $$(@D)/.cargo/config.toml
	$$(KILN_CARGO_SCRIPTS)/kiln-cargo-vendor-registry $$(@D)/VENDOR \
		$$(KILN_RUST_STD_VENDOR) $$(@D)/.cargo-home $$(@D)/.cargo/config.toml
endef
$(2)_PRE_CONFIGURE_HOOKS += $(2)_KILN_CARGO_VENDOR_SETUP

# Build. "cd" into the source (cargo finds .cargo/config.toml from the
# current directory, as pkg-cargo.mk explains). Own CARGO_HOME per build:
# nothing from ~/.cargo, nothing downloaded (--offline).
ifndef $(2)_BUILD_CMDS
define $(2)_BUILD_CMDS
	cd $$($$(PKG)_SRCDIR) && \
	$$(TARGET_MAKE_ENV) \
		$$(KILN_CARGO_ENV) \
		CARGO_HOME=$$(@D)/.cargo-home \
		$$($(2)_KILN_CARGO_PYO3_ENV) \
		$$($(2)_CARGO_ENV) \
		$$(KILN_CARGO) build \
			--offline \
			--locked \
			$$(if $$(BR2_ENABLE_DEBUG),,--release) \
			--manifest-path Cargo.toml \
			$$(if $$($(2)_CARGO_PACKAGE),-p $$($(2)_CARGO_PACKAGE)) \
			$$(KILN_CARGO_BUILD_STD_OPTS) \
			--target $$($(2)_KILN_CARGO_TARGET) \
			$$($(2)_CARGO_BUILD_OPTS)
endef
endif

# The known binaries (<PKG>_CARGO_BIN_SHA256), before anything is
# installed; MIPS pins, so not on a built-in target
ifeq ($$(BR2_ENABLE_DEBUG)$(KILN_RUST_TARGET_BUILTIN),)
ifneq ($$($(2)_CARGO_BIN_SHA256),)
define $(2)_KILN_CARGO_CHECK_BINS
	$$(foreach b,$$($(2)_CARGO_BIN_SHA256), \
		printf '%s  %s\n' $$(lastword $$(subst :, ,$$(b))) \
			$$($(2)_KILN_CARGO_OUT)/$$(firstword $$(subst :, ,$$(b))) | \
			sha256sum -c - || \
			{ echo "$(1): $$(firstword $$(subst :, ,$$(b))) is not the binary $(2)_CARGO_BIN_SHA256 names"; exit 1; }$$(sep))
endef
$(2)_POST_BUILD_HOOKS += $(2)_KILN_CARGO_CHECK_BINS
endif
endif

# Install: binaries into /usr/bin, PyO3 modules into site-packages.
# Copied from target/, not "cargo install" (that would build again).
$(2)_KILN_CARGO_OUT = $$($(2)_SRCDIR)/target/$$(KILN_RUST_TARGET_NAME)/$$(KILN_CARGO_PROFILE)
ifndef $(2)_INSTALL_TARGET_CMDS
define $(2)_INSTALL_TARGET_CMDS
	$$(foreach b,$$($(2)_CARGO_BINS), \
		$$(INSTALL) -D -m 0755 $$($(2)_KILN_CARGO_OUT)/$$(word 1,$$(subst :, ,$$(b))) \
			$$(TARGET_DIR)/usr/bin/$$(lastword $$(subst :, ,$$(b)))$$(sep))
	$$(foreach m,$$($(2)_CARGO_PYO3_MODULES), \
		$$(INSTALL) -D -m 0755 $$($(2)_KILN_CARGO_OUT)/lib$$(m).so \
			$$(TARGET_DIR)/usr/lib/python$$(PYTHON3_VERSION_MAJOR)/site-packages/$$(m).so$$(sep))
endef
endif

# Generic infrastructure: all the usual steps and variables ($(2)_DL_DIR)
$(call inner-generic-package,$(1),$(2),$(3),$(4))

# Local sources: the vendor tarball is the package's download. Its name
# changes with Cargo.lock, so a changed lock vendors again; an unchanged
# one is never fetched again (offline after the first "make source").
ifneq ($$($(2)_KILN_CARGO_MANIFEST),)
$(2)_KILN_CARGO_VENDOR_ID = $$(shell sha256sum $$($(2)_KILN_CARGO_LOCK) 2>/dev/null | cut -c1-16)
$(2)_KILN_CARGO_VENDOR_TARBALL = $$($(2)_DL_DIR)/$(1)-vendor-$$($(2)_KILN_CARGO_VENDOR_ID).tar.gz

$$($(2)_KILN_CARGO_VENDOR_TARBALL): | host-kiln-rust
	@$$(call MESSAGE,"Vendoring Cargo dependencies")
	@test -n "$$($(2)_KILN_CARGO_VENDOR_ID)" || \
		{ echo "$(1): no $$($(2)_KILN_CARGO_LOCK) (commit a Cargo.lock)"; exit 1; }
	$$(Q)mkdir -p $$($(2)_DL_DIR)
	$$(Q)CARGO_HOME=$$(KILN_CARGO_HOME) RUSTC=$$(KILN_RUST_DL_PREFIX)/bin/rustc \
		PATH=$$(KILN_RUST_DL_PREFIX)/bin:$$(BR_PATH) \
		$$(KILN_CARGO_SCRIPTS)/kiln-cargo-vendor \
		$$(KILN_CARGO_DL) $$($(2)_SITE) $$@ $$($(2)_KILN_CARGO_MANIFEST)

$(1)-source: $$($(2)_KILN_CARGO_VENDOR_TARBALL)
$$($(2)_TARGET_RSYNC): $$($(2)_KILN_CARGO_VENDOR_TARBALL)
endif

endef

################################################################################
# kiln-cargo-package -- the target generator macro
################################################################################

kiln-cargo-package = $(call inner-kiln-cargo-package,$(pkgname),$(call UPPERCASE,$(pkgname)),$(call UPPERCASE,$(pkgname)),target)
