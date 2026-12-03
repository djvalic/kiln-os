################################################################################
#
# kiln-agent
#
################################################################################

# The root update agent's request loop in Rust (docs/kiln-agent.md), built
# from its public source: crate rust/kiln-agent of github.com/djvalic/kiln-host,
# the same commit as kiln-host.mk (bleeding-edge 152c64a3). Cargo.lock pins
# every crate, vendored at download time (Buildroot's cargo post-process),
# so kiln-agent.hash covers the source and the crates. Built with
# host-kiln-rust (pkg-kiln-cargo.mk) as rust/build.sh builds it: the same
# bytes as that build (package/kiln-rust-bin/README.md has the sha256).
# S68ad5x-update-agent runs it only with /data/ad5x/kiln-agent.enable.
# To update: as kiln-host.mk says, with the same commit as kiln-host.
KILN_AGENT_VERSION = 4cdf8055662bbe8a2b44e821a874a184adf3a253
KILN_AGENT_SITE = https://github.com/djvalic/kiln-host.git
KILN_AGENT_SITE_METHOD = git
KILN_AGENT_SUBDIR = rust
KILN_AGENT_LICENSE = GPL-3.0
KILN_AGENT_LICENSE_FILES = LICENSE
KILN_AGENT_CARGO_PACKAGE = kiln-agent
KILN_AGENT_CARGO_BINS = kiln-agent
KILN_AGENT_CARGO_TARGET_SPEC = $(KILN_AGENT_SRCDIR)/targets/mipsel-kiln-linux-gnu.json
# The binary this source gives (rust/build.sh, kiln-rust-bin's files/):
# any other result stops the build
KILN_AGENT_CARGO_BIN_SHA256 = kiln-agent:dc94e7cd8c8f02c4065b5fd58b3de8c7e1b5f057a3b016830c08a0006c20aef3

$(eval $(kiln-cargo-package))
