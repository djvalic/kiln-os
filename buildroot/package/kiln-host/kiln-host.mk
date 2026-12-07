################################################################################
#
# kiln-host
#
################################################################################

# The Rust Klipper host (docs/kiln-host.md), built from its public source:
# github.com/djvalic/kiln-host, the export of Kiln OS's bleeding-edge
# branch (this commit: bleeding-edge e9eb7b70). The workspace is in rust/;
# Cargo.lock pins every crate, vendored at download time (Buildroot's cargo
# post-process), so the tarball's sha256 in kiln-host.hash covers the
# source and the crates. Built with host-kiln-rust (pkg-kiln-cargo.mk) and
# the source's own target spec, as its rust/build.sh builds it: the same
# bytes as that build (package/kiln-rust-bin/README.md has the sha256).
# To update: the new mirror commit here, kiln-host.hash moved away, "make
# kiln-host-source" (it warns that there is no hash file), then the
# sha256 of dl/kiln-host/kiln-host-COMMIT-git4-cargo4.tar.gz into a new
# kiln-host.hash; check that the binary is the one rust/build.sh makes.
KILN_HOST_VERSION = 2a0d53e4a3ad2092ca37ba170fccdfaf72a41c3d
KILN_HOST_SITE = https://github.com/djvalic/kiln-host.git
KILN_HOST_SITE_METHOD = git
KILN_HOST_SUBDIR = rust
KILN_HOST_LICENSE = GPL-3.0
KILN_HOST_LICENSE_FILES = LICENSE
KILN_HOST_CARGO_PACKAGE = kiln-host
KILN_HOST_CARGO_BINS = kiln-host
KILN_HOST_CARGO_TARGET_SPEC = $(KILN_HOST_SRCDIR)/targets/mipsel-kiln-linux-gnu.json
# The binary this source gives (rust/build.sh, kiln-rust-bin's files/):
# any other result stops the build
KILN_HOST_CARGO_BIN_SHA256 = kiln-host:d52c2d9d6e6799145f5e6c4cf5d0e7f3c0085865fc77c20351b7b94f7164c511

$(eval $(kiln-cargo-package))
