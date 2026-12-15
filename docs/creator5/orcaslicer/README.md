# OrcaSlicer profiles for the Creator 5 (Kiln)

Starting points for printing on the Creator 5 and 5 Pro with Kiln OS. Same layout as the
AD5X's ([kiln-orca](https://github.com/djvalic/kiln-orca)): import the three JSON files
(or a zip of these folders) with **File > Import > Import Configs...**, then choose the
printer **Creator 5 0.4 nozzle (Kiln)**. Its process and filament profiles appear with it.

| Folder | Profile | What it sets |
|---|---|---|
| `machine/` | `Creator 5 0.4 nozzle (Kiln)` | Four tools, each its own 0.4 nozzle (not one nozzle fed four filaments); 250 x 250 x 250; Klipper limits (600 mm/s, 20,000 mm/s²); relative E; retraction 0.8 mm at 35 mm/s, 0.4 mm Z hop; Kiln's G-code: `PRINT_START` (bed, tool, temperatures), `PRINT_END`, layer lines for the screen, `T[next_extruder]` |
| `process/` | `0.20mm Standard @Kiln Creator 5 0.4` | Walls 60 / 100 mm/s, infill 150, travel 300; 5,000 mm/s² (outer wall and top 3,000); prime tower off; object labels on (Kiln's mesh covers only the print area) |
| `filament/` | `Creator 5 PETG (Kiln)` | 245 C, bed 75 C on every plate type |

Things to know:

- **One tool per print for now.** Hot tool changes inside a print are not written yet
  ([feature-gaps.md](../feature-gaps.md)), so slice each plate with one tool. `PRINT_START`
  picks that tool up cold, heats it at the purge spot, draws a prime line and prints.
- **Speeds are cautious on purpose**, well under the printer's limits; raise them once a
  few prints come out clean.
- **Not print-tested yet**: retraction, cooling and the filament's flow are starting points.
- Each tool's Z offset and X/Y correction are the printer's (`KILN_Z_OFFSET`,
  `KILN_XY_OFFSET`, the printed alignment); nothing here sets offsets.

Checked with kiln-orca's `validate.py` against OrcaSlicer's option lists (main, after 2.5.4,
2026-12-14): every key known, per-tool values one per tool.
