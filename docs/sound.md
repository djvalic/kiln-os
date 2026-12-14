# Sound

The AD5X has a small piezo speaker on pin PC12, driven by PWM channel 13
(the stock UI plays its tone tables there; it never uses the audio codec).
The Creator 5's buzzer, on its main board, is on the same pin and channel
(section "The Creator 5"). Kiln OS plays chimes on print events, `M300`
beeps and MIDI files on it, and HelixScreen plays its own UI sounds on the
same channel.

None of this is tied to the AD5X. Any printer whose buzzer is a PWM channel
of its SoC names that channel in its `device.toml`
(`"sound.buzzer" = { present = true, pwm_chip = 0, pwm_channel = 13 }`), and
`S35ad5x-sound` (package `kiln-system`) sets it up at start. A printer
whose description names no channel gets no buzzer from it.

## What it can do

A piezo on a PWM pin makes a square wave at one pitch at a time, so a
"song" is a list of notes: a MIDI file. `ad5x-sound` plays one note at a
time, the highest of those sounding together (usually the melody), and
skips drum tracks. Real audio (WAV) is not possible on this hardware.
Volume is the duty cycle (100 = 50 % duty, the loudest a square wave gets);
lower values are quieter, unevenly. Stock has on/off only.

## Using it

From the touch screen: **Settings > Sound > Printer Sounds**: on/off,
volume, and for each event the sound it plays (or Off), with a play
button to hear it.

From the console (Fluidd, HelixScreen, macros, slicer G-code):

```
M300 S1000 P200                  beep: S Hz, P milliseconds
PLAY_MIDI FILE=complete.mid      a MIDI file (zMod's command name)
PLAY_SOUND EVENT=complete        what an event plays
SOUND_STOP
SOUND_SETUP                      settings and the sound files
SOUND_SETUP ENABLE=0             all printer sounds off
SOUND_SETUP VOLUME=40
SOUND_SETUP COMPLETE=mytune.mid PAUSED=0
```

Events: `startup` (Klipper ready; off by default), `start` (print
started), `complete`, `error` (failed, or Klipper shut down),
`cancelled` (off by default), `paused` (filament runout, IFS problem,
`PAUSE`), `refill` (IFS auto-refill switched slots).

Settings are kept in the save variable `ad5x_sound`;
`printer.ad5x_sound` shows `speaker`, `enabled`, `volume`, `events`,
`files`, `playing`.

## Your own sounds

Put `.mid` files in the config folder's `midi/` (Fluidd: Configuration,
create the folder `midi`, upload), then pick them on the screen or with
`SOUND_SETUP <EVENT>=<file>` / `PLAY_MIDI FILE=<file>`. A file of yours
with the name of a shipped one replaces it. MIDI files found online vary
a lot: one with the melody on its own track (often piano) works best.
Playback stops after 10 minutes.

The shipped sounds (`start`, `complete`, `error`, `paused`, `refill`,
`startup`, `beep`) are short chimes of our own, written by
`tools/make_sounds.py` into `klipper/sounds/` (installed in
`/usr/share/ad5x/sounds`).

## How it fits together

| Part | What |
|---|---|
| `kernel-ingenic66/flashforge-x2600.dtsi` | `&pwm` with `pinctrl-0 = <&pwm13_pc>`: PC12 muxed to PWM 13 (the driver doesn't mux pins itself); the AD5X's and the Creator 5's device trees both include it |
| `device.toml` | `"sound.buzzer" = { present = true, pwm_chip = 0, pwm_channel = 13 }`: which PWM channel the buzzer is on, per printer (device.json `feature_params`; [devices.md](devices.md)) |
| `S35ad5x-sound` | Reads the chip and channel from device.json (`lib/device.sh`'s `kiln_feature_param`; without them 0 and 13), exports the channel (`pwmchip0/pwm13` on the AD5X and the Creator 5), lets user `klipper` drive it, writes `/run/ad5x-sound.conf` (`PWM=pwmchip0/pwm13`); no file means no buzzer (e.g. on the stock kernel). Runs on every printer |
| `/usr/bin/ad5x-sound` | The player: `tone FREQ MS`, `play FILE.mid`, `notes FILE.mid` (prints the notes), `stop`; one at a time |
| `klipper/common/extras/ad5x_sound.py` (`[ad5x_sound]`) | `M300`, `PLAY_MIDI`, `PLAY_SOUND`, `SOUND_STOP`, `SOUND_SETUP`, event sounds (watches `print_stats` and `ifs.refill`) |
| HelixScreen patch `0007` | Its sysfs PWM sound backend on our build (`HELIX_PWM_SOUND=<chip>:<channel>` from `S70helixscreen`, read from the conf file), and the Printer Sounds card |

Never write the channel's `polarity`: this kernel driver applies it to
channel 0. HelixScreen and `ad5x-sound` share the channel, so a tap during
a chime cuts into it.

zMod compatibility: `M300` and `PLAY_MIDI FILE=` work as in zMod; zMod's
`MIDI_START`/`MIDI_END` settings map to `SOUND_SETUP START=`/`COMPLETE=`.

## Another printer

A printer whose buzzer is on a PWM channel of the SoC needs no code of
its own: its device tree muxes the pin to the channel, its `device.toml`
says which channel (`"sound.buzzer" = { present = true, pwm_chip = N,
pwm_channel = M }`), and its Klipper config has `[kiln_sound]`.
`S35ad5x-sound`, `/usr/bin/ad5x-sound`, Klipper's module and HelixScreen
take the channel from there (`tools/test_buzzer_device.py` checks every
`device.toml` in the tree).

## The Creator 5

The buzzer on the Creator 5's main board is on PC12, PWM channel 13, the
AD5X's pin and channel (OpenCreator's hardware notes say the same; stock
plays it with its `cmd_pwm` tool). Everything above runs unchanged: the
shared device tree muxes the pin, `S35ad5x-sound` runs on both printers
with the channel from the Creator 5's `device.toml`, HelixScreen gets
`HELIX_PWM_SOUND=0:13`, and the Klipper module is
`[kiln_sound]` in `klipper/creator5/creator5.cfg` (the same module as
`[ad5x_sound]` under Kiln's name, `printer.kiln_sound`; HelixScreen patch
`0129` shows Printer Sounds for it). A 2.5 kHz tone on PWM 13 sounded on
the bench 5 Pro (2026-12-13).

Stock also loads the X2600's internal codec with a speaker amplifier
enable on PE17 (`spk_gpio`). On the bench 5 Pro nothing sounds from it:
with a sound card for the codec in Kiln's kernel, a stream playing, the
codec's output stage powered and PE17 high, there was no sound
(2026-12-13). Likely no speaker is fitted; Kiln OS doesn't drive the
codec.
