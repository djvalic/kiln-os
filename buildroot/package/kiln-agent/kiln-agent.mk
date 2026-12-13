################################################################################
#
# kiln-agent
#
################################################################################

# The root update agent's request loop in Rust (docs/kiln-agent.md), built
# from its public source: crate rust/kiln-agent of github.com/djvalic/kiln-host,
# the same commit as kiln-host.mk (bleeding-edge d30457fd). Cargo.lock pins
# every crate, vendored at download time (Buildroot's cargo post-process),
# so kiln-agent.hash covers the source and the crates. Built with
# host-kiln-rust (pkg-kiln-cargo.mk) as rust/build.sh builds it: the same
# bytes as that build (package/kiln-rust-bin/README.md has the sha256).
# S68ad5x-update-agent runs it only with /data/ad5x/kiln-agent.enable.
# To update: as kiln-host.mk says, with the same commit as kiln-host.
KILN_AGENT_VERSION = 1c9d33cb63af917b16eb76992dc77882608c294b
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
KILN_AGENT_CARGO_BIN_SHA256 = kiln-agent:7a8b116b6232c65c0031433fcc948bb012fcbf5b9f0f921b5319c162e4514330

$(eval $(kiln-cargo-package))
