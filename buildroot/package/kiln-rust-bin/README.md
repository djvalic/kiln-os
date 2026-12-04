# kiln-rust-bin: Kiln's Rust programs, prebuilt (fallback)

The image builds these programs from source: packages `kiln-host`,
`kiln-metadata` and `kiln-agent` (pkg-kiln-cargo.mk, the pinned Rust
nightly `host-kiln-rust`), from the same public source and commits as the
files here, byte for byte the same binaries (section "From source"
below). `configs/ad5x_defconfig` picks one: the three source packages
(the default) or `BR2_PACKAGE_KILN_RUST_BIN=y` (these files, the
fallback).

This package puts three prebuilt MIPS binaries of Kiln's Rust programs into
the image as they are. Their full source is public; each package file (`files/`) rebuilds byte
for byte from it. The image strips the installed copies in `/usr/bin`
again, so those are a little smaller.

| Installed as | Public source | Built with | sha256 | Size |
|---|---|---|---|---|
| `/usr/bin/kiln-host` | https://github.com/djvalic/kiln-host (Kiln OS bleeding-edge `0a16aac4`), crate `rust/kiln-host` | `rust/build.sh rust/kiln-host <buildroot host dir>` (release profile, no features: no test harness) | `bc7f8661c8a94dc8f8a8e1fd8d1d88f978db94add0e3664b3b934d0c7c9b30ba` | 5,574,012 bytes |
| `/usr/bin/kiln-metadata` | https://github.com/djvalic/kiln-metadata (kiln-metadata `770281b`) | `tools/build-mips.sh <buildroot host dir>` (release profile) | `980fd58473b6ff2494957579ae3fe5841460b2d4f07ec325a17f95f2d5e0a166` | 657,712 bytes |
| `/usr/bin/kiln-agent` | https://github.com/djvalic/kiln-host (Kiln OS bleeding-edge `0a16aac4`, which has be-13-agent `9f7b90c1`), crate `rust/kiln-agent` | `rust/build.sh rust/kiln-agent <buildroot host dir>` (release profile, opt-level "s" for the crate) | `dc94e7cd8c8f02c4065b5fd58b3de8c7e1b5f057a3b016830c08a0006c20aef3` | 264,368 bytes |

All three: Rust nightly-2026-11-26, own target spec `mipsel-kiln-linux-gnu`
with `-Zbuild-std`, stripped. `readelf -A`: ISA MIPS32r5, hard float with
a 64-bit FPU, nan2008 (interpreter `/lib/ld-linux-mipsn8.so.1`). Shared
libraries: glibc and libgcc_s; kiln-metadata also libz.so.1 and
libjpeg.so.9 (the libraries Pillow uses on the printer). kiln-agent was
built twice (the worktree and a clean `git archive` of `9f7b90c1`) with
the same sha256.

`files/SHA256SUMS` is checked at build time; a changed binary without a
new sum stops the build.

What uses them:

- `kiln-host`: only when the switch file `/data/ad5x/kiln-host.enable`
  exists. S61klipper then asks `ad5x_plugins.py host`, which runs
  `kiln-host --native-ports` and falls back to Python klippy for any
  reason (docs/kiln-host.md). Without the switch file nothing runs it.
- `kiln-metadata`: Moonraker patches 0012 (file_manager: metadata of
  G-code files) and 0013 (kiln_3mf.py: sliced 3MF uploads) run it first
  and run the Python code after any non-zero exit, a timeout or a kill.
- `kiln-agent`: only when the switch file `/data/ad5x/kiln-agent.enable`
  exists. S68ad5x-update-agent then runs it in place of its own loop and
  runs the shell loop again whenever it stops other than after a reboot
  (docs/kiln-agent.md). Without the switch file nothing runs it.
  `tools/test_kiln_agent.sh IMAGE_ROOT` checks this file under qemu.

kiln-agent has no from-source package (below): it is in the image only
with this package. With the from-source packages selected instead,
`/usr/bin/kiln-agent` is missing and S68 runs its shell loop (it logs
that the switch is on but the binary is missing).

## From source (packages kiln-host, kiln-metadata and kiln-agent)

| Package | Source, pinned in its .mk and .hash | Builds |
|---|---|---|
| `kiln-host` | git `https://github.com/djvalic/kiln-host.git` commit `c216ec18` (the export of bleeding-edge `0a16aac4`), workspace `rust/` | `cargo build -p kiln-host` with `rust/targets/mipsel-kiln-linux-gnu.json` |
| `kiln-agent` | the same commit as kiln-host | `cargo build -p kiln-agent` with `rust/targets/mipsel-kiln-linux-gnu.json` |
| `kiln-metadata` | git `https://github.com/djvalic/kiln-metadata.git` commit `770281b0` | `cargo build -p kiln-metadata` with `targets/mipsel-kiln-linux-gnu.json` |

All three: the workspace's own release profile, `-Zbuild-std=std,panic_abort
-Zbuild-std-features=`, `--offline --locked`, with host-kiln-rust (Rust's
dist files of 2026-11-26, sha256 in `package/kiln-rust/kiln-rust.hash`).
The crates in each `Cargo.lock` are vendored at download time (Buildroot's
cargo post-process) into the download tarball, whose sha256 is in the
package's `.hash`; std's own crates come from rust-src. Nothing is fetched
during the build. Before the build, `kiln-cargo-vendor-registry` lays the
vendored crates out under the build's `CARGO_HOME/registry/src`: with
`trim-paths` cargo writes a crates.io crate's panic location paths as
`/cargo/registry/<id>/NAME-VERSION/...` only from there (from a vendor
directory elsewhere they become `/cargo/deps/NAME-VERSION/...`, 256 bytes
of `.rodata` that differ from a registry build and move the data segment
by 64 KiB).

Checked 2026-12-01 on the laptop, in a copy of the laptop builder's output
(per-package directories, ccache, the same toolchain): the download
tarballs give the same sha256 when made again from scratch (new download,
new crates.io fetch), and the built
`target/mipsel-kiln-linux-gnu/release/kiln-host` and `kiln-metadata` (and
the copies installed into the package's `target/usr/bin`) have the sha256
in the table at the top, the same as `files/` here. Checked again
2026-12-04 for the rc7 commits (kiln-host and kiln-agent `c216ec18`,
kiln-metadata `770281b0`), downloaded from a local clone of the public
repository: kiln-host's and kiln-agent's builds pass their
`CARGO_BIN_SHA256` check, the sha256 in the table at the top.


To go back to the prebuilt files: `BR2_PACKAGE_KILN_RUST_BIN=y` in
`configs/ad5x_defconfig` in place of the three lines
`BR2_PACKAGE_KILN_HOST=y`, `BR2_PACKAGE_KILN_METADATA=y` and
`BR2_PACKAGE_KILN_AGENT=y` (kconfig then turns the source packages and
host-kiln-rust off), then a clean build, as the builder's release
builds are.
