#!/usr/bin/env python3
"""Ask the Creator 5 Pro's MCU boards who they are, read-only.

usage: mcu-identify.py [NAME ...]     (default: all four)

For each board: open its serial port, run Klipper's identify handshake
(the host asks for the data dictionary, nothing else), print the firmware's
version, build, clock, constants and command count, save the dictionary to
/tmp/mcu-<name>.json, close. No config, no clock sync, no command that
drives a pin: a Klipper MCU does nothing until a host configures it.
"""
import json
import sys

sys.path.insert(0, "/usr/lib/klipper/klippy")
import reactor  # noqa: E402
import serialhdl  # noqa: E402

BOARDS = {
    "mcu": ("/dev/ttyS2", 230400),
    "eheaterboard": ("/dev/ttyS4", 230400),
    "eboard": ("/dev/ttyS5", 460800),
    "levelboard": ("/dev/ttyS7", 230400),
}


def identify(name, port, baud):
    """one identify attempt (5 s), as klippy's connect_uart makes, without
    its retries"""
    import serial
    r = reactor.Reactor()
    ser = serialhdl.SerialReader(r)
    result = {}

    def run(eventtime):
        try:
            dev = serial.Serial(baudrate=baud, timeout=0, exclusive=True)
            dev.port = port
            dev.rts = False
            dev.open()
        except (OSError, IOError, serial.SerialException) as e:
            result["error"] = f"can't open: {e}"
            r.end()
            return
        if not ser._start_session(dev):
            result["error"] = "no answer to identify"
        else:
            msgparser = ser.get_msgparser()
            result["version"] = msgparser.get_version_info()
            result["constants"] = msgparser.get_constants()
            result["commands"] = len(msgparser.get_messages())
        ser.disconnect()
        r.end()

    r.register_callback(run)
    r.run()
    r.finalize()
    return result


def main(names):
    for name in names or BOARDS:
        port, baud = BOARDS[name]
        res = identify(name, port, baud)
        if "error" in res:
            print(f"{name:13} {port} {baud}: {res['error']}")
            continue
        app, ver = res["version"]
        c = res["constants"]
        print(f"{name:13} {port} {baud}: {ver} ({app}), "
              f"MCU {c.get('MCU')}, clock {c.get('CLOCK_FREQ')}, {res['commands']} messages")
        with open(f"/tmp/mcu-{name}.json", "w") as f:
            json.dump(res, f, indent=1, default=str)


if __name__ == "__main__":
    main(sys.argv[1:])
