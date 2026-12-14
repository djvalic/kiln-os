################################################################################
#
# kiln-rust (host only): pinned Rust nightly for the AD5X
#
################################################################################

# Rust's dist date (the nightly built from rustc 6c709eb42 of 2026-11-25).
# To bump: pick a date, take the four xz_hash values for rustc, cargo,
# rust-std (x86_64-unknown-linux-gnu) and rust-src from
# https://static.rust-lang.org/dist/DATE/channel-rust-nightly.toml into
# kiln-rust.hash, and rebuild kiln-rust-hello (readelf -A must still say
# MIPS32r5, FP64, nan2008). Nightly file names carry no version: the hash
# file is the pin, and a changed hash makes Buildroot download them again.
KILN_RUST_VERSION = 2026-11-26
KILN_RUST_RUSTC_VERSION = 1.102.0-nightly
KILN_RUST_SITE = https://static.rust-lang.org/dist/$(KILN_RUST_VERSION)
KILN_RUST_HOST_TRIPLE = x86_64-unknown-linux-gnu
KILN_RUST_LICENSE = Apache-2.0 or MIT
KILN_RUST_LICENSE_FILES = LICENSE-APACHE LICENSE-MIT COPYRIGHT

HOST_KILN_RUST_SOURCE = rustc-nightly-$(KILN_RUST_HOST_TRIPLE).tar.xz
HOST_KILN_RUST_EXTRA_DOWNLOADS = \
	cargo-nightly-$(KILN_RUST_HOST_TRIPLE).tar.xz \
	rust-std-nightly-$(KILN_RUST_HOST_TRIPLE).tar.xz \
	rust-src-nightly.tar.xz

# Own prefix, not $(HOST_DIR)/bin: no clash with Buildroot's host-rustc
KILN_RUST_PREFIX = $(HOST_DIR)/lib/kiln-rust
# KILN_RUST_TARGET_NAME (per CPU) is set in pkg-kiln-cargo.mk, read
# before the packages. Only MIPS has a spec file; a Rust built-in target
# (KILN_RUST_TARGET_BUILTIN) installs none.
KILN_RUST_TARGET_SPEC = $(KILN_RUST_PREFIX)/targets/$(KILN_RUST_TARGET_NAME).json
# The spec as Kiln's Rust sources carry it (rust/targets/ in kiln-host,
# targets/ in kiln-metadata; the same file): packages built from those
# sources use their own copy (<PKG>_CARGO_TARGET_SPEC, pkg-kiln-cargo.mk)
KILN_RUST_TARGET_SPEC_SRC = $(BR2_EXTERNAL_AD5X_PATH)/package/kiln-rust/$(KILN_RUST_TARGET_NAME).json
# Vendored crates of std (core, alloc, std's crates.io deps), shipped in
# rust-src; pkg-kiln-cargo.mk lays them out with each package's own
# crates (kiln-cargo-vendor-registry) so that -Zbuild-std works offline
KILN_RUST_STD_VENDOR = $(KILN_RUST_PREFIX)/lib/rustlib/src/rust/library/vendor

# The main tarball (rustc) is extracted into $(@D); the others next to it
define HOST_KILN_RUST_EXTRACT_EXTRA
	$(foreach f,$(HOST_KILN_RUST_EXTRA_DOWNLOADS), \
		mkdir -p $(@D)/extra/$(f:.tar.xz=)$(sep) \
		$(call suitable-extractor,$(f)) $(HOST_KILN_RUST_DL_DIR)/$(f) | \
			$(TAR) -C $(@D)/extra/$(f:.tar.xz=) --strip-components=1 \
			$(TAR_OPTIONS) -$(sep))
endef
HOST_KILN_RUST_POST_EXTRACT_HOOKS += HOST_KILN_RUST_EXTRACT_EXTRA

HOST_KILN_RUST_INSTALL_OPTS = --prefix=$(KILN_RUST_PREFIX) --disable-ldconfig

define HOST_KILN_RUST_INSTALL_CMDS
	rm -rf $(KILN_RUST_PREFIX)
	cd $(@D) && ./install.sh $(HOST_KILN_RUST_INSTALL_OPTS)
	$(foreach f,$(HOST_KILN_RUST_EXTRA_DOWNLOADS), \
		cd $(@D)/extra/$(f:.tar.xz=) && \
			./install.sh $(HOST_KILN_RUST_INSTALL_OPTS)$(sep))
	rm -rf $(KILN_RUST_PREFIX)/share/doc $(KILN_RUST_PREFIX)/share/man
	$(if $(KILN_RUST_TARGET_BUILTIN),,$(INSTALL) -D -m 0644 $(KILN_RUST_TARGET_SPEC_SRC) $(KILN_RUST_TARGET_SPEC))
	$(KILN_RUST_PREFIX)/bin/rustc -vV | grep -q '^release: $(KILN_RUST_RUSTC_VERSION)$$'
	test -d $(KILN_RUST_STD_VENDOR)
endef

$(eval $(host-generic-package))
