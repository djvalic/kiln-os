# Neptune 4 Max: Wi-Fi (experimental)

The printer's own Wi-Fi module works in Kiln OS's main system: 2.4 GHz
networks, WPA2 (and open networks). The recovery stays on the Ethernet
cable. The touch screen's Wi-Fi page (Settings > WLAN) lists the networks
around but can't join one on Kiln OS ([README.md](README.md#wi-fi-on-the-screen)),
so a network is given to the printer in a file, as single-board computer
images take it, or with one command over SSH.

Seen on the owner's printer (2026-12-14): the module is found, its firmware
loads, `wlan0` is there and a scan lists the networks around. Joining a
network has not been tested yet, neither way below.

## With a file on the boot partition

The file is `neptune/neptune.conf` on the eMMC's first partition (FAT,
label `NEPTUNE`): the one a computer shows when the eMMC module is in its
USB adapter. `neptune.conf.example` next to it lists every setting; copy it
to `neptune.conf` if there is none yet. Add:

```
WIFI_SSID=My network
WIFI_PSK=the password
WIFI_COUNTRY=DE
```

| Key | What |
|---|---|
| `WIFI_SSID` | The network's name, as it is written (spaces and other characters are fine). A hidden network works too. |
| `WIFI_PSK` | Its password: 8 to 63 characters, or the 64 hex digits of a ready-made key. Leave the line out (or empty) for an open network. |
| `WIFI_COUNTRY` | The country the printer is in, two letters (`DE`, `US`, `GB`...). Without it the radio keeps to what is allowed everywhere (country "00"), which leaves channels 12 and 13 out or listen-only. Stays in the file and is set at every start. |

One setting per line, nothing after the value: a `# comment` on the same
line would become part of the name or password. A name or password that
starts or ends with a space goes in `"double quotes"`.

At its next start the printer saves the network on its data partition
(`/data/ad5x/wpa_supplicant.conf`, readable by root only), joins it, and
from then on joins it at every start. Then it **takes the password out of
`neptune.conf`**: the `WIFI_PSK` line is left empty and the `WIFI_SSID` line
becomes a comment, written over the old text in place, so the password does
not stay readable on the FAT partition. Everything else in the file stays
as it is. Until the network is saved (a password that is too short, the
data partition not mounted) the file is left alone.

To change the network or its password later, write both lines again. A
network that was removed on the printer does not come back from the file.
What the printer did with the file is in `wifi-setup.log` (Fluidd's and
Mainsail's log files; the password is never written there):

```
2026-12-14 10:02:11 country DE set for the radio (WIFI_COUNTRY)
2026-12-14 10:02:11 Wi-Fi network "My network" (with a password) in /data/ad5x/wpa_supplicant.conf: added
2026-12-14 10:02:11 the password is out of neptune/neptune.conf on the boot partition (WIFI_SSID is a comment there now)
```

Whether the network was joined is in `network.log` next to it ("network up
after ... s", with the addresses).

Limits: the eMMC keeps no promise that an overwritten block is gone for
good, so treat a password that was once in the file as one somebody with
the eMMC module and forensic tools could find. A WPA3-only network is not
expected to work (the file saves a WPA2 password). `/data/ad5x/wifi.disable` switches
Wi-Fi off altogether, as on the AD5X: the network is saved, not joined.

## Over SSH

With the Ethernet cable in:

```
nmcli device wifi list
nmcli device wifi connect "My network" password "the password"
```

Kiln saves it in `/data/ad5x/wpa_supplicant.conf`
([network.md](../network.md)), and the printer joins it at every start. The
country for one start: `iw reg set DE`; for every start, `WIFI_COUNTRY` in
`neptune.conf` (above).

## How it works

`S39neptune-wifi` (package `neptune4max-system`) reads the preinit's copy of
`neptune.conf` (in RAM, readable by root only), hands the network to `ad5x_network.py add` in the
environment (not on a command line), and that writes the block into
`wpa_supplicant.conf`, the file Kiln's network setup has always read.
`S40ad5x-network`, the next start script, makes NetworkManager's connection
from it like any saved network. Ethernet's settings are not touched. Tests:
`tools/test_neptune_wifi.sh` (the start script with fakes),
`tools/test_network_nm.py` (`add`), and the whole-image QEMU test (the file
on the image's boot partition, the network saved, the password gone).
The hardware side (pins, clocks, firmware and its licences):
[hardware.md](hardware.md#wi-fi).
