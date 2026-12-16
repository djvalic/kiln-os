"""Kiln's web view of the Neptune 4 Max's TJC touch screen.

usage: python3 -m kiln_screen.emulator --help   (a screen for development)
       python3 -m kiln_screen.mirror            (display_connector, mirrored)
       python3 -m kiln_screen.tile register|disable|remove
       python3 -m kiln_screen.firmware          (display_connector, as run)

The screen (a TJC, the Chinese Nextion) runs its own UI firmware; the host
only sends it Nextion instructions and reads its touches. Nothing can be
read back from its frame, so this package keeps its own model of the
pages from the instructions display_connector sends (model.py) and draws
that model in a browser, in Kiln's colours (web.py, static/). It is not a
copy of the screen's picture.

- emulator.py: a stand-in screen on a pseudo-terminal. display_connector
  talks to it as to the real one; a click in the page is a touch.
- mirror.py: runs display_connector with a copy of its serial traffic going
  into the model, for the real screen. View only.
- tile.py: Fluidd's "screen" camera tile (a Moonraker webcam entry).
- firmware.py: runs display_connector and writes down which firmware the
  screen reports (logs/screen-firmware.txt), with a warning for a version
  Kiln was not tested with.

Kiln OS, GPL-3.0. Uses only the Python standard library; the mirror runs
inside display_connector (OpenNeptune3D, GPL-3.0) without changing it.
"""
