# Print-time estimate (Moonraker's `[analysis]`)

Moonraker can work out how long a print will take from its G-code, using
[klipper_estimator](https://github.com/Annex-Engineering/klipper_estimator)
(MIT). Kiln OS ships the estimator and turns the component on, so Fluidd
shows the estimated time for a file before it is printed.

## What you see

Open a G-code file in Fluidd: the estimated print time appears in the file's
details. Kiln OS runs the estimate automatically when a file is added, and
once more when its metadata is read. No button is needed.

## What the estimate is

The estimate is the **print motion time**: the time the toolhead spends
following the moves in the file, from Klipper's motion model and the machine
limits in the estimator's configuration.

It does not yet account for:

- the **start G-code** Kiln OS adds at the start of a print (heating, homing,
  bed mesh, the prime line, heat soak: [print-start.md](print-start.md));
- the **filament changes** of a multi-filament print (park, change, purge,
  return), which the IFS does between the file's moves.

Accounting for both is planned. Until then a real print takes longer than the
estimate, and the gap grows with a longer start sequence or more filament
changes. Treat the estimate as the print motion time, not the whole job.

## The configuration

The component reads its settings from the printer's `moonraker.conf`:

```ini
[analysis]
platform: linux
enable_auto_analysis: True
```

- `platform: linux` is required. Moonraker names the executable
  `klipper_estimator_<platform>` and, left at its default `auto`, detects
  only `x86_64` (→ `linux`) and `arm*` (→ `rpi`). The X2600 is neither, so
  auto-detection finds nothing and the component would look for a file that
  is never there.
- `enable_auto_analysis: True` runs the estimate when a file is added or its
  metadata is read. Without it the estimate is only on request
  (`POST /server/analysis/estimate`).

Change these in `printer_data/config/moonraker.conf` (the live file). The
image's copy (`moonraker/moonraker.conf`, installed to
`/usr/share/ad5x/defaults/`) is the template for a fresh printer_data.

## Where the estimator lives

- In the image: `/usr/share/ad5x/estimator/klipper_estimator_linux`.
- In use: `/data/ad5x/printer_data/tools/klipper_estimator/`
  (`data_path/tools/klipper_estimator`, the path Moonraker uses), put there
  by `S61ad5x-estimator` at boot when it is missing or not the image's. This
  is a copy Moonraker may update; deleting it and rebooting restores the
  image's version.

The binary is cross-built for the X2600 (mipsel); see
`buildroot/package/kiln-klipper-estimator/README.md`.

## Checking it

`GET /server/analysis/status` reports `estimator_ready`, the executable and
its version. On a printer the estimated time of a file is in its metadata
(`GET /server/files/metadata?filename=...`, `estimated_time`, seconds).

## Turning it off

Remove the `[analysis]` section (or set `enable_auto_analysis: False` for the
estimate on request only) in the live `moonraker.conf` and restart Moonraker.
