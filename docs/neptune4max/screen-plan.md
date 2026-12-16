# Neptune 4 Max: a Kiln-styled touch screen (plan)

Status: **plan only**, nothing here is built or flashed. Today the screen runs
Elegoo's stock UI firmware, fed by display_connector (README.md, "Touch
screen"). This page is about what comes after that.

## The screen

- **TJC4827X243_011**: TJC (Taojingchi, the Chinese Nextion), 4.3 in,
  **480x272**, touch panel (a Goodix GT911 per notes on the Neptune 4, not
  confirmed for the Max), its own MCU and flash. The
  UI is a compiled `.tft` file that runs on the screen; the host sends
  Nextion instructions on `/dev/ttyS1` at 115200 (`page`, `t0.txt="..."`,
  `vis`, `pic`, numeric attributes, each ended by `0xFF 0xFF 0xFF`) and
  reads touch and return codes back.
- The stock UI runs it in **portrait**: display_connector's drawing
  coordinates go to x 272, y 480 (its `draw_kamp_page`, the shutdown
  dialog), so an own HMI is 272 x 480 too.
- Kiln's view of it in the browser (an emulator for development and a
  view-only mirror, README.md "Screen in the browser") is drawn from the
  host's instructions, not from the screen; it needs nothing flashed.
- TJC files are **not interchangeable with Nextion's**: a TJC screen needs a
  `.tft` built by **TJC's own USART HMI editor** (Windows) for its exact
  model string (`TJC4827X243_011`); a Nextion Editor file is refused.
- Stock firmware: display_connector's Elegoo mapping lists UI 1.2.11 to
  1.2.18 as supported at Kiln's pinned commit. The owner's screen reports
  **1.2.12**, the only version Kiln was tested with; the service writes
  down what each screen reports (README.md, "Screen firmware versions").

## Ways to load a `.tft`

| Way | How | Risk |
|---|---|---|
| microSD in the screen | the `.tft` alone on a FAT32 card in the screen's own slot (inside the screen housing), power on, wait, power off, card out | the safest: the screen's bootloader does it, no host involved; needs the printer opened |
| Over the serial line | the Nextion/TJC upload protocol: `whmi-wri <size>,<baud>,0`, then 4096-byte blocks, each acked with `0x05` (the newer protocol can answer `0x08` to skip ahead; OpenNeptune's `Nexus.py`, MPL-2.0, does this from the host on `/dev/ttyS1`) | display_connector must be stopped first; a cut upload leaves the screen blank until a good upload or the SD card; the 12 MB stock file takes about 18 minutes at 115200 (less at a higher upload baud, if the screen takes it) |

A blank or half-written screen is not bricked: its bootloader stays, and the
microSD path always restores it (Elegoo's `.tft` on a card). So the recovery
is the stock file on a card, kept ready before any trial.

## Options

### A. Keep Elegoo's stock UI (what runs now)

- Needs: nothing more. display_connector (GPL-3.0) fills Elegoo's pages.
- Kiln styling: none beyond text it writes (model name line colour,
  thumbnail background). Elegoo's look, Elegoo's pages; settings the stock
  UI doesn't have can't be shown.
- Licence: Elegoo's `.tft` is Elegoo's, unlicensed for redistribution:
  Kiln never ships it (it is on the screen already).
- Risk: none.

### B. OpenNeptune's display_firmware

- github OpenNeptune3D/display_firmware, **MIT**: themes ("Slate") with
  their HMI sources and built `.tft`, plus `Nexus.py` (MPL-2.0) and a
  flash script. display_connector already has the matching mapping
  (`display_type = openneptune`).
- Needs: the theme's `.tft` (fetched at build time from a pinned commit with
  a sha256, or downloaded by the owner), a serial upload or the SD card.
- Kiln styling: their themes are a start; changing colours or pages means
  editing the HMI in TJC's editor (Windows) and building a `.tft`.
- Risks: the project calls it alpha; the theme's pages must match the
  display_connector mapping we ship (same upstream, pin both together); the
  repository's `dev-resources/elegoo_neptune_klipper.HMI` looks derived from
  Elegoo's design, so check what each file is before taking it.

### C. Kiln's own TJC HMI project

- A new USART HMI project for `TJC4827X243_011`, Kiln's colours, fonts and
  icons (the style guide; one language on screen at a time, English first,
  standard Klipper names), its source (`.HMI`) and the built `.tft` in a
  Kiln repository under Kiln's licence, built by hand in TJC's editor
  (no command-line compiler exists; the build is not reproducible, so the
  `.tft` is published with its sha256 and the editor version).
- Host side: a display_connector **mapping** for Kiln's pages (a new
  `display_type`, as `openneptune` is one), kept as a Kiln patch or sent
  upstream; or later a small Kiln service of its own. Same serial protocol.
- Needs: Windows with the TJC USART HMI editor, a screen on the bench (or
  the printer's, with the SD card ready), the page list (status, print,
  files with thumbnails, temperatures, move, filament, settings, Kiln's
  update and plugin notices).
- Risk: the most work (pages, fonts, a mapping, tests on the screen); the
  same flash risk as B, with the same SD recovery.

## Recommendation

1. Now: **A** (shipped in this branch). It shows the printer on the
   screen with nothing flashed.
2. Next: **C, starting from B**. Take OpenNeptune's MIT theme as the
   starting HMI (licence allows it; keep its notice), restyle it to Kiln's
   look in TJC's editor, add the pages Kiln needs, and pin display_connector
   and the `.tft` together in the image. Upload over serial from a Kiln
   tool only after it is proven with the SD card on the owner's printer.
3. Never ship Elegoo's `.tft` or anything built from Elegoo's HMI.

Before any flash: read the screen's current UI version, keep Elegoo's stock
`.tft` on a FAT32 microSD as the way back, and stop the display service
(`neptune-service stop display`). Each flash is the owner's call.

## Open questions for the owner

- Is a Windows machine with TJC's editor available for the HMI work?
- SD card or serial upload for the first trial?
- Should Kiln's mapping go upstream to display_connector, or stay a Kiln
  patch?
