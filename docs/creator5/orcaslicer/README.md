# OrcaSlicer profiles for the Creator 5 Pro (Kiln)

Flashforge's own Creator 5 Pro presets, which ship with OrcaSlicer, with only what Kiln OS
needs changed. Each file here inherits its Flashforge preset and lists just the
differences, so Flashforge's speeds, retraction, cooling and filament settings come
straight from OrcaSlicer and follow its updates.

## Import

1. In OrcaSlicer, add Flashforge's **Creator 5 Pro** with the 0.4 nozzle (the printer
   selection, under Flashforge). The Kiln presets build on it; without it OrcaSlicer
   refuses them ("can not find parent").
2. **File > Import > Import Configs...**, pick the three JSON files (or a zip of the
   `machine/`, `process/` and `filament/` folders).
3. Choose the printer **Creator 5 Pro 0.4 nozzle (Kiln)**.

Every Flashforge process and filament made for the Creator 5 Pro 0.4 shows up with it
(PLA, PETG, ABS, TPU...), as well as the two Kiln presets below.

## What differs from Flashforge's presets

| Folder | Preset | Inherits | Changed |
|---|---|---|---|
| `machine/` | `Creator 5 Pro 0.4 nozzle (Kiln)` | `Flashforge Creator 5 Pro 0.4 nozzle` | Kiln's G-code: `PRINT_START` (bed, first tool, each used tool's temperature, chamber), `PRINT_END`, `PAUSE`, layer lines for the screen, `T[next_extruder]`. Machine limits as Kiln's config: 600 mm/s, 30,000 mm/s² (Kiln limits each motor, so diagonals run slower than the slicer estimates). Tool change time 45 s (measured with the docked tools at their idle temperature). |
| `process/` | `0.20mm Standard @Kiln Creator 5 Pro` | `0.20mm Standard @FF C5` | Object labels on: `PRINT_START` meshes only the objects' area and primes beside them (Flashforge's turn them off). Prime tower off. Everything else, accelerations included (up to 10,000 mm/s²), is Flashforge's. |
| `filament/` | `Flashforge HS PETG @Kiln Creator 5 Pro` | `Flashforge HS PETG @FF C5P` | 245 C and a 75 C bed, as PETG printed on the bench printer (Flashforge's: 235 C, 85 C). |

Flashforge's other processes work too, with their labels off: the mesh then covers the
whole plate and the prime line runs along its edge.

## Things to know

- **Several tools in one print.** `PRINT_START` picks the first tool up cold, heats it over
  the plate where the prime line starts, draws the line and prints; the other tools the file
  uses wait in their docks at an idle temperature (170 C). Each tool change heats the new
  tool at the purge spot and goes back to the print, about 45 s. The process has the prime
  tower off: each tool keeps its own filament, so there is nothing to flush.
- **The bed mesh covers 0-250 mm** of the 256 mm plate; the outer 6 mm use the mesh's edge.
- Each tool's offset (X/Y and nozzle height) is the printer's (`KILN_Z_OFFSET`,
  `KILN_XY_OFFSET`, the printed alignment); nothing here sets offsets.

Checked with kiln-orca's `validate.py` against OrcaSlicer's option lists (main, after 2.5.4,
2026-12-14): every key known.
