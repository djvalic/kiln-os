# kiln-klipper-estimator

The MIPS build of klipper_estimator that Moonraker's `[analysis]` component
runs (docs/analysis.md). The binary is committed here as
`files/klipper_estimator_linux`, like the board firmware in
`klipper/mcu-firmware/`, because the image build carries no Rust toolchain.

## What it is

klipper_estimator (https://github.com/Annex-Engineering/klipper_estimator,
MIT, archived) reads G-code and works out the print time from Klipper's
motion model. Moonraker looks for it at
`<data_path>/tools/klipper_estimator/klipper_estimator_<platform>`; Kiln OS
sets `platform: linux` (the X2600 is neither x86_64 nor arm), so the file
must be named `klipper_estimator_linux`.

Note: the estimate is the print motion time only. It does not include the
start G-code (heat, home, mesh, prime line, heat soak) or the filament
changes of a multi-filament print, so the real print time is longer.

## How to rebuild it

The X2600 is mipsel (MIPS32r2, hard float). Rust needs a nightly toolchain
with `rust-src` and a custom target, plus Buildroot's cross gcc.

1. Build the Buildroot toolchain once (buildroot/README.md):
   `make -C buildroot/src O=$PWD/buildroot/output BR2_EXTERNAL=$PWD/buildroot ad5x_defconfig toolchain`
   The compiler is `output/host/bin/mipsel-buildroot-linux-gnu-gcc` (GCC 14.3.0).

2. Get a Rust nightly with the standard library source:
   `rustup toolchain install nightly --profile minimal --component rust-src`

3. Clone klipper_estimator (branch `master`) and add a target spec
   `targets/mipsel-kiln-linux-gnu.json` (little endian, mips32r2, glibc,
   `mipsel-buildroot-linux-gnu-gcc`). In `Cargo.toml` drop the `rustls-tls`
   feature (no ring/openssl cross build here).

4. Build against the Buildroot toolchain and strip:
   ```
   export PATH=$PWD/output/host/bin:$HOME/.cargo/bin:$PATH
   export TOOL_VERSION=0.0.1
   cargo +nightly build --release -p klipper_estimator \
       -Zbuild-std=std,panic_abort -Zbuild-std-features= -Zjson-target-spec \
       --target targets/mipsel-kiln-linux-gnu.json
   mipsel-buildroot-linux-gnu-strip \
       target/mipsel-kiln-linux-gnu/release/klipper_estimator -o klipper_estimator_linux
   ```

5. `./klipper_estimator_linux --version` prints the TOOL_VERSION. Copy it
   to `files/klipper_estimator_linux`, update `files/SHA256SUMS` and commit.
   Keep the `release_info.json` version in step.

## How it reaches the printer

`S61ad5x-estimator` copies it from `/usr/share/ad5x/estimator/` to
`/data/ad5x/printer_data/tools/klipper_estimator/` before Moonraker starts,
so a Kiln OS update brings a new estimator in. The live configuration is the
`[analysis]` section of the printer's `moonraker.conf` (docs/analysis.md).
