#!/usr/bin/env python3
"""Restart one Creator 5 Pro MCU board with Klipper's own `reset` command
and check that its firmware comes back, as a FIRMWARE_RESTART would.

usage: mcu-reset-test.py NAME      (mcu, eheaterboard, eboard, levelboard)

Identify, send `reset` (the board's own Klipper command; stock's sets the
Flashforge boot loader's skip flag on the N32 boards), wait 2 s, identify
again. A board's outputs go to their reset state (off) while it restarts.
Nothing is configured.
"""
import sys
import time

sys.path.insert(0, "/usr/lib/klipper/klippy")
import serial  # noqa: E402
import reactor  # noqa: E402
import serialhdl  # noqa: E402

BOARDS = {
    "mcu": ("/dev/ttyS2", 230400),
    "eheaterboard": ("/dev/ttyS4", 230400),
    "eboard": ("/dev/ttyS5", 460800),
    "levelboard": ("/dev/ttyS7", 230400),
}


def session(port, baud, do_reset):
    r = reactor.Reactor()
    ser = serialhdl.SerialReader(r)
    out = {}

    def run(eventtime):
        dev = serial.Serial(baudrate=baud, timeout=0, exclusive=True)
        dev.port = port
        dev.rts = False
        dev.open()
        if not ser._start_session(dev):
            out["error"] = "no answer to identify"
        else:
            mp = ser.get_msgparser()
            out["version"] = mp.get_version_info()[1]
            cfg = ser.send_with_response("get_config", "config")
            out["is_config"] = cfg["is_config"]
            out["is_shutdown"] = cfg["is_shutdown"]
            if do_reset:
                cmd = mp.create_command("reset")
                ser.raw_send(cmd, 0, 0, ser.get_default_command_queue())
                r.pause(r.monotonic() + 0.2)
                out["reset"] = "sent"
        ser.disconnect()
        r.end()

    r.register_callback(run)
    r.run()
    r.finalize()
    return out


def main(name):
    port, baud = BOARDS[name]
    a = session(port, baud, True)
    print(f"{name}: before: {a}")
    if "error" in a:
        return 1
    time.sleep(2.0)
    b = session(port, baud, False)
    print(f"{name}: after reset: {b}")
    return 0 if "version" in b else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
