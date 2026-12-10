# Creator 5 / 5 Pro patches

Patches only the Flashforge Creator 5 and Creator 5 Pro get, after
`../shared/` (see `../README.md`).

`helixscreen/`: the screen on Kiln's Creator 5 config
([../../../docs/creator5/screen.md](../../../docs/creator5/screen.md)): the
presets name Kiln's Klipper objects (0121), the printer type follows
`kiln-model` (0122), a home layout with all four hotends (0123), Kiln's tool change
(`creator5_toolchange`) as a tool changer of its own (0124).

`klipper/`: `probe_eddy_current` takes a sensor from another module (0011), for the
level board's probe (`klipper/creator5/extras/creator5_eddy.py`,
[../../../docs/creator5/board-firmware.md](../../../docs/creator5/board-firmware.md)
section 6).
