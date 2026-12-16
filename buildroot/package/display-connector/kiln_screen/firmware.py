"""Which firmware the touch screen runs, written down at each start.

usage: cd /usr/lib/display_connector && python3 -m kiln_screen.firmware
       (S71neptune-display runs display_connector so; kiln_screen.mirror
       installs the same hooks)

The screen's UI is its own firmware, and display_connector's page tables
are written for certain versions of it. Kiln OS was tested with the
versions in TESTED below, and with no other. This module runs
display_connector (its display.py, as "python3 -m display" does) with two
hooks:

- on the screen's answer to "connect" (comok: its model and the number of
  its TJC runtime), which display_connector reads and drops;
- on display_connector's own version check (check_valid_version, which
  reads the UI version from information.lversion.txt).

After the check it writes printer_data/logs/screen-firmware.txt (model,
UI version, display_type, tested or not, and what that means in plain
words; Fluidd and Mainsail list the file with the logs) and says the same
in display_connector's log when the version is not a tested one.

It never stops the screen: display_connector's own methods run first and
their result or error is passed on unchanged, and an error in here is
reported once and ignored. display_connector itself draws a warning line
on the screen for a version outside its own list; that is its doing.

Kiln OS, GPL-3.0. Standard library only.
"""
import functools
import os
import runpy
import sys

# The screen UI versions Kiln OS was tested with on a real screen, by
# display_type (display_connector.cfg). Add a version here once a screen
# with it has run Kiln: this is the only list.
TESTED = {
    "elegoo": ("1.2.12",),
    "openneptune": (),
}

STATUS_FILE = "~/printer_data/logs/screen-firmware.txt"

TESTED_OK = "tested"            # in TESTED
UNTESTED = "untested"           # not in TESTED, in display_connector's list
UNSUPPORTED = "unsupported"     # in neither list
NOT_READ = "not read"           # the screen gave no UI version

_reported = set()


def _once(what, err):
    if what not in _reported:
        _reported.add(what)
        print("kiln_screen firmware: %s: %r (reported once)" % (what, err),
              file=sys.stderr, flush=True)


def parse_comok(reply):
    """{"model", "runtime"} from the screen's answer to "connect":
    comok <touch>,<reserved>-<address>,<model>,<firmware>,<MCU code>,
    <serial>,<flash size>. The serial number is left out on purpose."""
    if not reply or reply[:6] != b"comok ":
        return {}
    parts = bytes(reply[6:]).decode("ascii", "replace").split(",")
    if len(parts) < 4:
        return {}
    return {"model": parts[2].strip(), "runtime": parts[3].strip()}


def judge(display_type, version, upstream, elsewhere=None):
    """(state, message): what VERSION means for a screen run as
    DISPLAY_TYPE. UPSTREAM is display_connector's own list for that type,
    ELSEWHERE {other display_type: its list}. The message is for the
    printer's owner."""
    tested = TESTED.get(display_type, ())
    tested_text = ", ".join(tested) if tested else "none yet"
    if not version:
        return NOT_READ, (
            "The screen did not report a UI version, so Kiln can't tell "
            "which firmware it runs. If the screen stays on its start "
            "picture or shows wrong pages, its firmware is likely not one "
            "display_connector knows. The printer itself is not affected: "
            "use Fluidd or Mainsail.")
    if version in tested:
        return TESTED_OK, "Kiln OS was tested with this screen firmware."
    if version in upstream:
        return UNTESTED, (
            "Kiln OS was not tested with this screen firmware (tested "
            "with %s: %s). display_connector lists %s as supported, so "
            "the screen should work. If a page looks wrong or a button "
            "does nothing, name this version in your report."
            % (display_type, tested_text, version))
    text = ("Neither Kiln OS (tested with %s: %s) nor display_connector "
            "knows this screen firmware. Pages can be missing or wrong "
            "and buttons can do nothing; the screen shows a warning line. "
            "The printer itself is not affected: use Fluidd or Mainsail."
            % (display_type, tested_text))
    for other, versions in sorted((elsewhere or {}).items()):
        if version in versions:
            text += (" %s is a version of the %s screen firmware: set "
                     "display_type = %s in display_connector.cfg and "
                     "restart the display service."
                     % (version, other, other))
    return UNSUPPORTED, text


def report_text(display_type, version, upstream, comok=None, elsewhere=None,
                error=None):
    """(state, message, the status file's text)."""
    state, message = judge(display_type, version, upstream, elsewhere)
    comok = comok or {}
    tested = TESTED.get(display_type, ())
    lines = [
        "Touch screen firmware, as the screen reported it when the display "
        "service last connected",
        "screen model: %s" % (comok.get("model") or "not reported"),
        "TJC runtime: %s" % (comok.get("runtime") or "not reported"),
        "UI version: %s" % (version or "not reported"),
        "display_type: %s" % display_type,
        "state: %s" % state,
        "tested with Kiln OS: %s" % (", ".join(tested) or "none yet"),
        "supported by display_connector: %s" % ", ".join(upstream),
    ]
    if error:
        lines.append("error: %s" % error)
    lines.append(message)
    return state, message, "\n".join(lines) + "\n"


def write_status(text, path=None):
    """Write the status file; nothing is written when it says the same
    already (the service reconnects more often than the screen changes)."""
    path = os.path.expanduser(path or STATUS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except (OSError, UnicodeDecodeError):
        pass
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def _display_type(communicator, openneptune_class):
    if openneptune_class and isinstance(communicator, openneptune_class):
        return "openneptune"
    return "elegoo"


def record(communicator, lists, error=None, path=None):
    """Judge COMMUNICATOR's screen, write the status file, log a warning
    for anything but a tested version. LISTS: {display_type: versions}
    from display_connector's classes. Returns the state."""
    dtype = _display_type(communicator, lists.get("_openneptune_class"))
    version = getattr(communicator, "_firmware_version", None)
    version = version.strip() if isinstance(version, str) else ""
    upstream = list(getattr(communicator, "supported_firmware_versions", ()))
    elsewhere = {k: v for k, v in lists.items()
                 if not k.startswith("_") and k != dtype}
    comok = parse_comok(getattr(getattr(communicator, "display", None),
                                "_kiln_comok", None))
    state, message, text = report_text(dtype, version, upstream, comok,
                                       elsewhere, error)
    try:
        write_status(text, path)
    except OSError as e:  # the log line below still says it
        _once("status file", e)
    logger = getattr(communicator, "logger", None)
    if logger is not None and state != TESTED_OK:
        line = "Kiln: screen %s, UI %s (%s): %s" % (
            comok.get("model") or "model not reported",
            version or "not reported", dtype, message)
        # display_connector's log file keeps errors only: a firmware it
        # doesn't know goes there, an untested one to its output
        if state == UNTESTED:
            logger.warning(line)
        else:
            logger.error(line)
    return state


def install(communicator_class, client_class, openneptune_class=None,
            path=None):
    """Hook COMMUNICATOR_CLASS.check_valid_version and CLIENT_CLASS's
    connect attempt. Returns the original methods."""
    orig_check = communicator_class.check_valid_version
    orig_attempt = client_class._attempt_connect_messages
    lists = {"elegoo": list(communicator_class.supported_firmware_versions),
             "_openneptune_class": openneptune_class}
    if openneptune_class is not None:
        lists["openneptune"] = list(
            openneptune_class.supported_firmware_versions)

    @functools.wraps(orig_attempt)
    async def attempt(self, *args, **kwargs):
        result = await orig_attempt(self, *args, **kwargs)
        try:
            if result and result[:6] == b"comok ":
                self._kiln_comok = bytes(result)
        except Exception as e:  # never in display_connector's way
            _once("comok", e)
        return result

    @functools.wraps(orig_check)
    async def check(self, *args, **kwargs):
        error = None
        try:
            return await orig_check(self, *args, **kwargs)
        except Exception as e:
            error = "%s: %s" % (type(e).__name__, e)
            raise
        finally:
            try:
                record(self, lists, error, path)
            except Exception as e:  # never in display_connector's way
                _once("status", e)

    client_class._attempt_connect_messages = attempt
    communicator_class.check_valid_version = check
    return orig_check, orig_attempt


def install_default():
    """The hooks on display_connector's own classes (from its folder).
    False, reported once, when its code is not as expected: the screen
    then runs without the firmware note."""
    try:
        from src import elegoo_display, openneptune_display, tjc
        install(elegoo_display.ElegooDisplayCommunicator, tjc.TJCClient,
                openneptune_display.OpenNeptuneDisplayCommunicator)
        return True
    except Exception as e:  # the screen matters more than the note
        _once("hooks not installed", e)
        return False


def main():
    install_default()
    # As "python3 -m display": display.py's module code is the service
    runpy.run_module("display", run_name="__main__", alter_sys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
