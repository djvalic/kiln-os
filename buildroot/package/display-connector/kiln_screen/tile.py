"""Fluidd's "screen" camera tile for the screen mirror (a Moonraker webcam).

usage: python3 -m kiln_screen.tile register|disable|remove
           [--moonraker URL] [--page URL] [--wait S]

  register  wait for Moonraker (up to --wait s), then for the mirror's
            page (--page, up to 30 s); add or update the webcam "screen"
            (service iframe: Fluidd and Mainsail show the page in the
            tile), enabled when the page answers, disabled when not
  disable   set Kiln's entry disabled (the service stopped)
  remove    delete Kiln's entry (the mirror is off)

Kiln's entry: a database webcam named "screen", service "iframe",
stream_url "/screen/", no snapshot_url. A webcam of the same name from
moonraker.conf is left alone (Moonraker refuses to change it). The AD5X's
S65ad5x-screen removes only its own entry (snapshot_url
"/screen/?action=snapshot"), so it leaves this one alone, and posting
this one replaces that one's fields.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

NAME = "screen"
STREAM = "/screen/"
FIELDS = {"name": NAME, "service": "iframe", "stream_url": STREAM,
          "snapshot_url": "", "aspect_ratio": "9:16", "location": "printer",
          "icon": "mdiMonitor"}


def _get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def wait_for(url, seconds):
    """True once URL answers (any 2xx), polling for up to SECONDS."""
    end = time.monotonic() + seconds
    while True:
        try:
            _get(url, timeout=3)
            return True
        except (OSError, urllib.error.URLError):
            if time.monotonic() >= end:
                return False
            time.sleep(2)


def post(moonraker, enabled):
    data = dict(FIELDS, enabled="true" if enabled else "false")
    req = urllib.request.Request(
        moonraker + "/server/webcams/item",
        data=urllib.parse.urlencode(data).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        r.read()


def kiln_entries(moonraker):
    cams = json.loads(_get(moonraker + "/server/webcams/list"))
    return [c for c in cams["result"]["webcams"]
            if c.get("source") == "database" and c.get("name") == NAME
            and c.get("service") == "iframe"
            and c.get("stream_url") == STREAM
            and not c.get("snapshot_url")]


def remove(moonraker):
    n = 0
    for cam in kiln_entries(moonraker):
        req = urllib.request.Request(
            moonraker + "/server/webcams/item?" +
            urllib.parse.urlencode({"uid": str(cam.get("uid", ""))}),
            method="DELETE")
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
        n += 1
    return n


def main(argv):
    ap = argparse.ArgumentParser(prog="kiln_screen.tile")
    ap.add_argument("action", choices=("register", "disable", "remove"))
    ap.add_argument("--moonraker", default="http://127.0.0.1:7125")
    ap.add_argument("--page", default="http://127.0.0.1:8092/state")
    ap.add_argument("--wait", type=float, default=120.0)
    ap.add_argument("--page-wait", type=float, default=30.0)
    args = ap.parse_args(argv)
    mr = args.moonraker.rstrip("/")
    if not wait_for(mr + "/server/info", args.wait):
        print("screen tile: Moonraker did not answer")
        return 1
    try:
        if args.action == "remove":
            n = remove(mr)
            print("screen tile: removed" if n else "screen tile: none")
            return 0
        if args.action == "disable":
            if kiln_entries(mr):
                post(mr, False)
                print("screen tile: enabled=false")
            return 0
        on = wait_for(args.page, args.page_wait)
        post(mr, on)
        print("screen tile: enabled=%s" % ("true" if on else "false"))
        return 0
    except (OSError, urllib.error.URLError, ValueError, KeyError) as e:
        print("screen tile: Moonraker refused (%s)" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
