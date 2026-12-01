# kiln-rust-bin: Kiln's Rust programs, prebuilt

This package puts two prebuilt MIPS binaries of Kiln's Rust programs into
the image as they are. Their full source is public; each binary rebuilds
byte for byte from it.

| Installed as | Public source | Built with | sha256 | Size |
|---|---|---|---|---|
| `/usr/bin/kiln-host` | https://github.com/djvalic/kiln-host (Kiln OS bleeding-edge `e0bff10e`), crate `rust/kiln-host` | `rust/build.sh rust/kiln-host <buildroot host dir>` (release profile, no features: no test harness) | `2e4b5e6e2726e8db44019d79dd8ab3cc1fdb7be69e9d8c100ecf4efae364145d` | 5,246,296 bytes |
| `/usr/bin/kiln-metadata` | https://github.com/djvalic/kiln-metadata (kiln-metadata `06bd552`) | `tools/build-mips.sh <buildroot host dir>` (release profile) | `432be30dc2d61aa23c26fb8e6435f54114b28769ff629c82cd57464fce60f6b3` | 657,712 bytes |

Both: Rust nightly-2026-11-26, own target spec `mipsel-kiln-linux-gnu`
with `-Zbuild-std`, stripped. `readelf -A`: ISA MIPS32r5, hard float with
a 64-bit FPU, nan2008 (interpreter `/lib/ld-linux-mipsn8.so.1`). Shared
libraries: glibc and libgcc_s; kiln-metadata also libz.so.1 and
libjpeg.so.9 (the libraries Pillow uses on the printer).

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
