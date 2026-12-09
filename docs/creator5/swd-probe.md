# The main board's SWD probe

A Seeed XIAO ESP32-C6 on the main board's SWD header (J9) that stops the GD32H7 in the
middle of a fault and reads it out over Wi-Fi. Made for stage B's open hang
([mainboard-firmware.md](mainboard-firmware.md), "Stage B status"): Klipper's timer system on the
board stops, and about half a second later the free watchdog resets the board and erases the
evidence. The probe watches the running board, and when the timers stop, it holds the watchdog,
turns the motor outputs off and halts the core before the reset can happen.

The parts:

| Part | What it is |
|---|---|
| `tools/c5_swd_probe/c5-swd-probe.yaml` | ESPHome configuration for the XIAO |
| `tools/c5_swd_probe/components/kiln_swd/` | The ESPHome component: bit-banged SWD, the trigger watcher, the HTTP endpoints |
| `tools/c5_swd.py` | The host side: arms the probe, decodes what it caught against `mainboard-stageb.elf` |
| `tools/test_c5_swd.py` | Tests of the decoding |

The SWD layer (bit timing, transactions, resync after a glitch, double-read block reads) is the
SH03 dryer updater's, which is known to work on a GD32 from a XIAO ESP32-C6.

This is a bench tool. Working inside the printer is at your own risk, and so is a halted
board: the probe turns the motor outputs off when it halts the core, but the heaters are on
other boards, so leave them off while you use it.

## 1. Wiring

| XIAO ESP32-C6 | Main board J9 |
|---|---|
| D0 / GPIO0 | CLK (SWCLK, PA14) |
| D1 / GPIO1 | DIO (SWDIO, PA13) |
| GND | GND |
| (not connected) | VCC |

Power the XIAO from its own USB supply. J9's VCC stays unconnected, so neither board powers the
other. Both sides run at 3.3 V. Keep the wires short (under 15 cm) and twist CLK with a ground
wire where you can. No Kiln configuration uses PA13 or PA14, so the firmware leaves SWD enabled.

J9 is inside the case ([hardware.md](hardware.md), the main board's part list).

## 2. Building and flashing the XIAO

```sh
cd tools/c5_swd_probe
cp secrets.yaml.example secrets.yaml   # fill in Wi-Fi and the web login
esphome run c5-swd-probe.yaml          # USB the first time, then --device <ip>
```

`secrets.yaml` is git-ignored. The endpoints are behind the web server's login, and the host
script reads it from `C5_SWD_USER` and `C5_SWD_PASSWORD`. Set `C5_SWD_PROBE` to the probe's URL
(default `http://c5-swd-probe.local`).

## 3. Using it

```sh
export C5_SWD_USER=admin C5_SWD_PASSWORD=... C5_SWD_PROBE=http://<probe-ip>
ELF=firmware/builds/creator5/<version>/mainboard-stageb.elf   # the build on the board

tools/c5_swd.py info                 # link check: IDCODE, CPUID, halted?, AP IDRs
tools/c5_swd.py --elf $ELF pcsample  # where the running core spends its time
tools/c5_swd.py arm                  # watch for the hang
#   ... run the moves (holdtest/stress scripts) until it hangs ...
tools/c5_swd.py status               # "triggered; motor outputs off; halted; ..."
tools/c5_swd.py --elf $ELF report    # decode the snapshot
tools/c5_swd.py --elf $ELF read SchedStatus 3
tools/c5_swd.py reset                # release the board; Klipper restarts on it
```

The **trigger** (`arm`): by default, the probe reads SysTick's current value (`0xE000E018`)
as fast as SWD allows (an estimated few thousand reads a second; not yet measured), and fires when it has not changed for 40 ms
and at least 16 reads in a row. Klipper keeps SysTick counting toward its next timer at all
times (each count is at most 28 ms at 600 MHz), so an unchanged value means the timer system has
stopped. Use `--ms` to change the time. Use `--addr` (an address or an ELF symbol) with `--mask`
to watch another word, and add `--eq VALUE` to fire on a value instead of on no change. Watching
only reads, so the board runs as usual. While the probe is armed, it refuses every other request
except `status` and `disarm`.

**When it fires** (`halt` does the same at once), the probe works in this order:

1. It sets `DBG_CTL4.FWDGT_HOLD`, so the free watchdog does not count while the core is halted.
2. It turns the motor outputs off, the way the firmware's `creator5_stage_off` does: PA0-PA3,
   PB6-PB9 and PC6-PC9 become push-pull outputs, low level first. Both AT8236 inputs low means
   the bridges float. The PWM timers keep running, but they no longer reach the pins.
3. It halts the core (`DHCSR`).
4. It cleans the D-cache by set and way. Debug reads bypass the core's write-back D-cache, so
   without this, RAM would read stale.
5. It keeps a snapshot: the core registers (R0-R12, SP, LR, the PC the core stopped at, xPSR,
   MSP, PSP, PRIMASK/BASEPRI/FAULTMASK/CONTROL), the fault and NVIC status, SysTick, `DWT_CYCCNT`
   (Klipper's clock), the reset flags, and the firmware's DTCM diagnostics (the overrun record at
   `0x20000100` and the control-step record at `0x20000180`).

The board stays halted until `reset`. That command clears the watchdog hold and the halt, then
requests a system reset; the firmware's start-up turns the outputs off again and Klipper
reconnects.

**The report** (`report`) decodes the snapshot against the ELF:

- where the core stopped and in which exception;
- every exception frame on the stack, which shows the code an interrupt interrupted;
- every code address on the stack;
- `SchedStatus` and Klipper's timer list, walked from its head, with each timer's function and
  its wake time relative to the clock. It stops at a NULL or a loop.

`read` reads more memory while the core is halted. While the core runs, `read` makes a single
pass; while it is halted, each block is read twice and must match.

## 4. Status

Written and compiled (ESPHome 2026.11.2). The decoding is tested against stand-in data and the
stage B ELF. It has not run against the board yet, because no XIAO ESP32-C6 has been wired to
J9. Not checked on the GD32H7:

- that AP0 is the core's AHB-AP, as on similar Cortex-M7 parts (`info` lists the AP IDRs);
- that `DWT_PCSR` is implemented (if not, `pcsample` reads zeros);
- that debug reads miss the D-cache, which is the reason for step 4 (the clean is harmless
  either way).
