################################################################################
#
# kiln-metadata
#
################################################################################

# Moonraker's G-code metadata and 3MF reader in Rust (Moonraker patches
# 0012 and 0013 run it first), built from its public source
# github.com/djvalic/kiln-metadata. Cargo.lock pins the crates, vendored at
# download time (Buildroot's cargo post-process): kiln-metadata.hash covers
# the source and the crates. Built with host-kiln-rust (pkg-kiln-cargo.mk)
# and the source's own target spec, as its tools/build-mips.sh builds it:
# the same bytes as that build (package/kiln-rust-bin/README.md). Links
# the image's libz and libjpeg (the ones Pillow uses). To update: as
# kiln-host.mk says.
KILN_METADATA_VERSION = 770281b0af77aba1b6866e9a8abd4ae666295638
KILN_METADATA_SITE = https://github.com/djvalic/kiln-metadata.git
KILN_METADATA_SITE_METHOD = git
KILN_METADATA_LICENSE = GPL-3.0
KILN_METADATA_LICENSE_FILES = LICENSE
KILN_METADATA_DEPENDENCIES = zlib jpeg
KILN_METADATA_CARGO_PACKAGE = kiln-metadata
KILN_METADATA_CARGO_BINS = kiln-metadata
KILN_METADATA_CARGO_TARGET_SPEC = $(KILN_METADATA_SRCDIR)/targets/mipsel-kiln-linux-gnu.json
# The binary this source gives (tools/build-mips.sh, kiln-rust-bin's
# files/): any other result stops the build
KILN_METADATA_CARGO_BIN_SHA256 = kiln-metadata:980fd58473b6ff2494957579ae3fe5841460b2d4f07ec325a17f95f2d5e0a166

$(eval $(kiln-cargo-package))
