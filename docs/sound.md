# Sound

The AD5X has a small piezo speaker on pin PC12, driven by PWM channel 13
(the stock UI plays its tone tables there; it never uses the audio codec).
Kiln OS plays chimes on print events, `M300` beeps and MIDI files on it,
and HelixScreen plays its own UI sounds on the same channel.

The Creator 5 and 5 Pro have a speaker on the X2600's internal audio
codec instead, behind an amplifier whose enable is PE17
([creator5/hardware.md](creator5/hardware.md), section 5). Kiln OS plays
the same chimes, beeps and MIDI files there, through ALSA, and HelixScreen
its UI sounds (section "The Creator 5" below). Not tested on a printer yet.

## What it can do

A piezo on a PWM pin makes a square wave at one pitch at a time, so a
"song" is a list of notes: a MIDI file. The Creator 5's codec plays the
same square wave (made in software), so both printers sound alike. `ad5x-sound` plays one note at a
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
`files`, `playing`. On the Creator 5 the object is `printer.kiln_sound`
(the same module under Kiln's name, `[kiln_sound]`; docs/devices.md), with
the same save variable.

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
| `kernel-ingenic66/ad5x.dts` | `&pwm` with `pinctrl-0 = <&pwm13_pc>`: PC12 muxed to PWM 13 (the driver doesn't mux pins itself) |
| `S35ad5x-sound` | Exports `pwmchip0/pwm13`, lets user `klipper` drive it, writes `/run/ad5x-sound.conf` (`PWM=pwmchip0/pwm13`); no file means no speaker (e.g. on the stock kernel) |
| `/usr/bin/ad5x-sound` | The player: `tone FREQ MS`, `play FILE.mid`, `notes FILE.mid` (prints the notes), `stop`; one at a time |
| `klipper/extras/ad5x_sound.py` (`[ad5x_sound]`) | `M300`, `PLAY_MIDI`, `PLAY_SOUND`, `SOUND_STOP`, `SOUND_SETUP`, event sounds (watches `print_stats` and `ifs.refill`) |
| HelixScreen patch `0007` | Its sysfs PWM sound backend on our build (`HELIX_PWM_SOUND=0:13` from `S70helixscreen`), and the Printer Sounds card |

Never write the channel's `polarity`: this kernel driver applies it to
channel 0. HelixScreen and `ad5x-sound` share the channel, so a tap during
a chime cuts into it.

## The Creator 5

| Part | What |
|---|---|
| `kernel-ingenic66/creator5.dts` | The sound card: the SDK's X2600 machine driver (`ingenic,x2660-halley-sound`, `CONFIG_SND_ASOC_INGENIC_X2600E_HALLEY` in `creator5.config`; the AIC, I2S and codec drivers come with the SDK's X2600 config) linking the AIC's I2S to the internal codec, amplifier enable `ingenic,spken-gpio` = PE17, active high (stock's `spk_gpio` idles low). The driver drives PE17 itself: high (and 40 ms for the amplifier to start) when a playback stream opens, low when it closes, so the amplifier is off between sounds |
| `S35kiln-sound` (`buildroot/board/creator5/sound/`) | Creator 5 image only. With the card (`/dev/snd/pcmC0D0p`) and `aplay`: lets user `klipper` open the card (group `klipper` on `pcmC0D0p`, `controlC0`, `timer`) and writes `/run/ad5x-sound.conf` with `ALSA=default`. No card, no conf file: no speaker |
| `/etc/asound.conf` (`board/creator5/sound/asound.conf`) | `default` is a mixer (`dmix`) on card 0 at 48 kHz, stereo, open to every user: Klipper's chimes and HelixScreen's taps sound together instead of one failing with "device busy". 48 kHz because the SDK's machine driver clocks the codec from 24.576 MHz with an integer divider (`x2660_i2s_icdc_hw_params`): of the usual rates only 48 kHz and its divisors come out at the right speed, 44.1 kHz would play 9 % fast. `kiln_hw`: the card without the mixer, for tests |
| `/usr/bin/ad5x-sound` | The same player: with `ALSA=` (and no `PWM=`) it writes the square wave as samples (S16_LE mono, 48 kHz) into `aplay -D default`. Volume 100 is half of full scale. `SOUND_STOP` or a new sound kills `aplay` at once |
| `[kiln_sound]` (`klipper/creator5/creator5.cfg`) | `ad5x_sound.py` under Kiln's name: the same commands and events |
| HelixScreen | Its UI sounds use upstream's PCM pipe backend (an `aplay` child fed 44.1 kHz mono, which `default` converts); no Kiln setting needed. Patch `0129` (creator5) shows Settings > Sound > **Printer Sounds** for `kiln_sound` |
| `creator5_defconfig` | alsa-lib and alsa-utils' `aplay`, `amixer`, `speaker-test` (`board/creator5/defconfig.fragment`); the AD5X image has none of them |

The codec's own level is the ALSA control `Speaker Playback Volume`
(0-255, 0.5 dB steps from -121 dB; 255 is +6 dB). Kiln leaves it at the
kernel's default, 226 (-8 dB); the players set their own level. Stock's
setting is not known.

### Test on the printer

Not run yet. On a Creator 5 with an image of this branch, over SSH:

1. The card and the amplifier pin:
   `aplay -l` lists card 0 `creator5`, device 0;
   `dmesg | grep -i -e speaker -e "sound card"` shows "Speaker enable
   pin(N) request ok" and "Sound card registration succeeded";
   `cat /sys/kernel/debug/gpio | grep -i speaker` (if debugfs is mounted)
   shows `Speaker_en` out lo (PE17; stock's number was gpio-145).
2. The start script: `cat /run/ad5x-sound.conf` is `ALSA=default`;
   `ls -l /dev/snd` shows group `klipper` on `pcmC0D0p`, `controlC0` and
   `timer`.
3. The mixer control: `amixer -c 0 contents` lists
   `Speaker Playback Volume` (value 226).
4. A tone straight to the card, no mixer:
   `speaker-test -D kiln_hw -c 2 -r 48000 -t sine -f 1000 -l 1`
   (a 1 kHz tone on each channel in turn). If only one side sounds, note
   which: the speaker is on the codec's left output (`HPOUTL`).
   Louder or softer: `amixer -c 0 cset name='Speaker Playback Volume' 240`
   (back with 226).
5. Through the mixer: `speaker-test -c 2 -t sine -f 440 -l 1`, then the
   player as Klipper runs it:
   `su klipper -c '/usr/bin/ad5x-sound tone 1000 500'` and
   `ad5x-sound play /usr/share/ad5x/sounds/complete.mid --volume 70`.
   The pitch should match a 1 kHz reference (a phone tuner app reads
   about 1000 Hz; 1090 Hz would mean the rate is wrong).
6. Two at once: start `ad5x-sound play /usr/share/ad5x/sounds/complete.mid`
   and tap the screen during it: both sound.
7. From Klipper (Fluidd's console, with Klipper running):
   `SOUND_SETUP` (says "Speaker: found"), `M300 S1000 P300`,
   `PLAY_SOUND EVENT=complete`, `PLAY_MIDI FILE=start.mid`, `SOUND_STOP`
   during a long one, `SOUND_SETUP VOLUME=30` then `M300` again (quieter).
8. HelixScreen: Settings > Sound: UI sounds on, a tap clicks;
   **Printer Sounds** is shown and its play buttons sound. With
   `LOG_MODE` extended (docs/logs.md) and HelixScreen restarted, its log
   (`/data/ad5x/printer_data/logs/helixscreen.log`) names "PCM pipe
   backend".
9. Between sounds there should be no hiss or hum (the amplifier is off);
   a click when a sound starts or ends is the amplifier switching.

What to report if something fails: the step, the output of `aplay -l`,
`dmesg | grep -i -e snd -e sound -e icodec -e aic -e speaker`, and
`cat /proc/asound/card0/pcm0p/sub0/hw_params` while a sound plays.

zMod compatibility: `M300` and `PLAY_MIDI FILE=` work as in zMod; zMod's
`MIDI_START`/`MIDI_END` settings map to `SOUND_SETUP START=`/`COMPLETE=`.
