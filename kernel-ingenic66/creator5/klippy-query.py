#!/usr/bin/env python3
"""Read the sensor-only Klipper's state over its API socket.

usage: klippy-query.py [SOCKET]     (default /tmp/c5-uds)

Prints Klipper's state, every temperature_sensor's reading and every
gcode_button's state. Read-only (objects/query).
"""
import json
import socket
import sys


def call(sock, method, params, rid=[0]):  # noqa: B006  # the call counter
    rid[0] += 1
    msg = {"id": rid[0], "method": method, "params": params}
    sock.sendall(json.dumps(msg).encode() + b"\x03")
    buf = b""
    while True:
        buf += sock.recv(65536)
        while b"\x03" in buf:
            msg, buf = buf.split(b"\x03", 1)
            m = json.loads(msg)
            if m.get("id") == rid[0]:
                return m


def main(path):
    s = socket.socket(socket.AF_UNIX)
    s.connect(path)
    info = call(s, "info", {})["result"]
    print("state:", info.get("state"), "-",
          info.get("state_message", "").strip().splitlines()[0])
    objs = call(s, "objects/list", {})["result"]["objects"]
    want = {o: None for o in objs if o.startswith(("temperature_sensor ",
                                                   "gcode_button "))}
    st = call(s, "objects/query", {"objects": want})["result"]["status"]
    for o in sorted(st):
        v = st[o]
        if o.startswith("temperature_sensor"):
            print(f"{o[19:]:12} {v.get('temperature'):6.1f} C")
        else:
            print(f"{o[13:]:12} {v.get('state')}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/c5-uds")
