# Kiln OS updates in Moonraker's update manager (docs/updates.md)
#
# Adds a "Kiln OS" entry to update_manager, so Fluidd (and anything else
# using /machine/update/*) shows "Kiln OS vX -> vY" next to Fluidd and
# installs it with its Update button:
#   refresh: the newest release on the update server (GitHub or Gitea API)
#            for the printer's update channel, against /etc/kiln-version.
#            "stable" (the default): /repos/OWNER/REPO/releases/latest (no
#            drafts, no pre-releases). "test": the newest by version_key
#            among all releases vX.Y.Z[-SUFFIX] that are not drafts, so
#            release candidates (pre-releases) too, and the final release
#            once it is out. Switching back to stable never downgrades:
#            an older stable release is not offered.
#   update:  downloads kiln-os-VERSION-MAKER-MODEL-update.zip (device.json
#            release.asset_prefix, "flashforge-ad5x"), or the old name
#            kiln-os-VERSION-update.zip in a release without it (v1.3.0-rc5
#            and older), checks it against the release's SHA256SUMS, and
#            hands it to ad5x-update-agent (root, S68ad5x-update-agent),
#            which stages it for the recovery OS and reboots. The recovery
#            installs it into slot B and boots it.
# Another printer (docs/devices.md, "Root agent"): the same entry where
# device.json names the device's update format (updates.package, from
# device.toml [updates] package), the image has the device's installer
# (DEVICE_OS_UPDATE) and the owner turned updates on (OS_UPDATES_ENABLE,
# read at Moonraker's start): the file is
# kiln-os-VERSION-MAKER-MODEL-update.FORMAT, or the old name
# kiln-os-VERSION-ID-update.FORMAT, from the same release, checked the
# same way and handed to the agent's device mode, which runs the installer
# (the Neptune 4 Max's writes the slot that isn't running and reboots to
# try it once). Without all three no Kiln OS entry, as before.
# Klipper and Moonraker: their entries offer the daily packages
# (pre-releases "klipper-vX.Y.Z-N-gHASH", "moonraker-..."): the newest one
# newer than what runs and tested on this OS or an older one (os_min in its
# release notes). Update downloads klipper-....tar.gz, checks it, and the
# agent unpacks it into /data/ad5x/apps/NAME and restarts the service. The
# image's copy runs again when it is newer (after a Kiln OS update) or the
# package is deleted (lib/apps.sh has the same rules).
# The kernel (issue #42): when /data/ad5x/kernel/failed names the release of
# our kernel in this image (S00ad5x-kernel), the printer runs on the stock
# kernel: a Moonraker warning says so (Fluidd shows it). The same when the
# opt-in mainline 7.3 kernel (ad5x-kernel mainline on) failed and the
# printer fell back to 6.6 (/data/ad5x/kernel/failed-mainline). Endpoints:
#   GET  /machine/kiln_os/kernel        running, ours, failed, why, ...
#   POST /machine/kiln_os/kernel_retry  the agent runs "ad5x-kernel retry"
#                                       (clears both records) and reboots
#                                       (refused while printing)
# The "Kiln OS" update entry's status has the same under "kernel".
# The recovery OS (issue #47):
#   POST /machine/kiln_os/boot_recovery the agent runs "ad5x-boot-recovery"
#                                       (boot flag on slot A) and reboots
#                                       into the recovery OS (refused while
#                                       printing or still starting up)
#   POST /machine/kiln_os/return_stock  the same, and the recovery OS opens
#                                       Return to Flashforge firmware
#                                       (ad5x-boot-recovery --return-stock);
#                                       nothing is written before a tap there
# Both are for a printer with the feature (FEATURE_NEEDS: os.boot_recovery,
# os.return_stock; boot_recovery also the Neptune 4 Max's, through the
# agent's device mode and /usr/lib/kiln/device/boot-recovery): elsewhere
# /info doesn't list them and they answer 409 not_available. The AD5X's
# only (AD5X_ONLY_FEATURES without a FEATURE_NEEDS) are kernel_retry (and
# its Moonraker warning), the update channel, the IFS firmware switch and
# the Kiln OS, Klipper and Moonraker update entries: another printer's
# image has none of them (GET /machine/kiln_os/kernel still answers).
# Service restarts: the kiln_agent provider of Moonraker's machine
# component (service_provider below, Moonraker patch 0006) starts, stops
# and restarts klipper, moonraker, nginx, helixscreen and ad5x-camera
# through the agent (refused while printing).
# Reboot and shutdown: the same provider answers Moonraker's
# /machine/reboot and /machine/shutdown (and the reboot_machine and
# shutdown_machine remote methods) through the agent too, instead of
# upstream's "sudo reboot": refused while printing, while the recovery OS
# is being written and while start-up hasn't finished (docs/api.md).
# The plugin folder (docs/plugins.md): a link "plugins" in the config folder
# to /data/ad5x/plugins, made at Moonraker's start when missing, so Fluidd's
# file manager (Configuration) shows the plugins' files and can upload and
# edit them. Moonraker follows links to folders in a root and keeps .git
# folders out of reach. Fluidd 1.38 shows a root of its own read-only, so
# a link it is, not register_directory. Uploading runs nothing: root/
# scripts still need ENABLE_PLUGIN ... ROOT=1
# (klipper/common/extras/ad5x_plugins.py).
# For clients (docs/api.md):
#   GET  /machine/kiln_os/info          OS version, API version (the plugin
#                                       API's, from os-release), running
#                                       kernel, feature names, update channel
#   POST /machine/kiln_os/channel       ?channel=stable|test: the update
#                                       channel, kept in Moonraker's database
#                                       (namespace kiln_os, key
#                                       update_channel; survives updates)
#   GET  /machine/kiln_os/memory        Extended memory mode (512 MiB boards,
#                                       docs/memory.md): available, enabled,
#                                       active, restart_needed, failed,
#                                       bootloader_update_needed, ...
#   POST /machine/kiln_os/memory        ?enable=true|false: the agent runs
#                                       "ad5x-memory extended on|off" (only
#                                       the switch in /data/ad5x/kernel; the
#                                       next start uses it), also while
#                                       printing; 409 not_available on 256 MiB
#                                       and on another printer than the AD5X
#   POST /machine/kiln_os/memory_notice_seen
#                                       the one-time notice "Extended memory
#                                       available" is seen (database
#                                       namespace kiln_os, memory_notice_seen)
# The same notice as a Moonraker announcement (feed kiln_os) for Fluidd and
# Mainsail; dismissing it there counts as seen (snoozing doesn't). Klipper's
# macro KILN_MEMORY_MODE [ENABLE=0|1] (macros/system.cfg) calls the remote
# method kiln_memory_mode, answered in the G-code console.
# The IFS firmware switch (docs/ad5x/mcu-flashing.md, "IFS firmware switch"):
#   GET  /machine/kiln_os/ifs_firmware  available (the owner turned it on
#                                       and the image has Klipper's IFS
#                                       firmware), the running firmware,
#                                       the last switch: state idle,
#                                       running, done or failed, phase,
#                                       reason, message, version
#   POST /machine/kiln_os/ifs_firmware  ?target=stock|klipper: the agent
#                                       checks and answers at once, then
#                                       switches in the background (Klipper
#                                       stops for 1-4 minutes); klipper
#                                       only with the owner's opt-in,
#                                       refused while printing or while a
#                                       switch runs. No G-code starts it.
# The web interface on port 80 (docs/web-interface.md): Fluidd (the
# default) or Mainsail, one at a time:
#   GET  /machine/kiln_os/webui         the choice (/data/ad5x/webui), what
#                                       nginx serves, the UIs this printer
#                                       has, their versions, the update
#                                       entries; also brings the update
#                                       manager's entries in line with the
#                                       choice (ad5x-webui over SSH asks
#                                       for it after a switch)
#   POST /machine/kiln_os/webui         ?name=fluidd|mainsail: the agent
#                                       runs "ad5x-webui --no-sync NAME"
#                                       (nginx reloaded, no reboot), also
#                                       while printing; refused while the
#                                       mainsail-kiln plugin serves both
# Only the chosen UI may use Moonraker: a websocket that identifies as
# the other one (client_name fluidd or mainsail, type web) is told "!!
# This printer now uses NAME: reload the page" and closed, at a switch and
# at every reconnect (not while the mainsail-kiln plugin serves both;
# other clients, such as the touch screen, slicers or agents, never).
# Only the served UI has an update entry (Fluidd's from moonraker-
# updates.conf, Mainsail's registered here with the same settings): the
# other's is parked in this component and comes back at a switch, with
# no Moonraker restart. Klipper's macro KILN_WEBUI [NAME=] (macros/
# system.cfg) calls the remote method kiln_webui, answered in the console.
# The Rust Klipper host (docs/kiln-host.md), a test feature:
#   GET  /machine/kiln_os/kiln_host     the owner's switch (/data/ad5x/
#                                       kiln-host.enable), the host of
#                                       Klipper's last start and why
#                                       (S61klipper's record)
#   POST /machine/kiln_os/kiln_host     ?enable=true|false: the agent
#                                       creates the switch (or renames
#                                       kiln-host.enable.off back) or
#                                       renames it to .off, then restarts
#                                       Klipper; refused while printing,
#                                       while an update runs and while the
#                                       IFS firmware is switched
# Klipper's macros KILN_HOST_ON and KILN_HOST_OFF (macros/system.cfg) call
# the remote method kiln_host, answered in the console; KILN_HOST calls it
# without enable (the state only). Each print's history entry records the
# host it started on: the auxiliary field klipper_host ("kiln-host" or
# "klippy", provider kiln_os), from printer.kiln_plugins.host
# (ad5x_plugins on releases before v1.3.0) as read at klippy_ready.
# Every endpoint answers an object (Moonraker adds HTTP's one "result");
# errors are KilnError: an HTTP status by kind and "[REASON] text"
# (docs/api.md, "Errors").
#
# [kiln_os]
# server: https://github.com    # or a Gitea server, e.g. http://HOST:3000
# repo: OWNER/REPO
# token_file: /data/ad5x/kiln-os.token   # read token, for a private repo
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from __future__ import annotations
import asyncio
import datetime
import hashlib
import json
import logging
import os
import pathlib
import re
import time
import urllib.request
from typing import (TYPE_CHECKING, Any, Callable, Dict, List, Optional,
                    Tuple)

from ..common import RequestType
from ..utils.exceptions import AgentError
from .update_manager.base_deploy import BaseDeploy

if TYPE_CHECKING:
    from ..common import WebRequest
    from ..confighelper import ConfigHelper
    from .http_client import HttpClient

VERSION_FILE = pathlib.Path("/etc/kiln-version")
WORK_DIR = pathlib.Path("/data/ad5x/kiln-update")
AGENT_REQUEST = WORK_DIR / "install"
AGENT_STATUS = WORK_DIR / "status"
AGENT_KERNEL_RETRY = WORK_DIR / "kernel-retry"
AGENT_BOOT_RECOVERY = WORK_DIR / "boot-recovery"
AGENT_RETURN_STOCK = WORK_DIR / "return-stock"
AGENT_REBOOT = WORK_DIR / "reboot"
AGENT_SHUTDOWN = WORK_DIR / "shutdown"
AGENT_IFS = WORK_DIR / "ifs-firmware"
PLUGINS_DIR = pathlib.Path("/data/ad5x/plugins")
PLUGINS_LINK = "plugins"
APPS_DIR = pathlib.Path("/data/ad5x/apps")
APP_SUB = {"klipper": "klippy", "moonraker": "moonraker"}
KERNEL_DIR = pathlib.Path("/data/ad5x/kernel")
OUR_KERNEL = pathlib.Path("/usr/lib/ad5x/kernel66/release")
MAINLINE_KERNEL = pathlib.Path("/usr/lib/ad5x/kernel-mainline/release")
KERNEL_WARNING = "kiln_os_kernel"
# AD5X_PLUGIN_API: post-build.sh copies PLUGIN_API_VERSION from Klipper's
# ad5x_plugins.py here, so Moonraker reads the same number Klipper offers
OS_RELEASE = pathlib.Path("/usr/lib/os-release")
# What this OS offers clients (docs/api.md, "Feature names"); "updates" and
# "lane_data" are added while their components run
FEATURES = ("ifs", "soak", "setup_wizard", "plugins", "kernel_retry",
            "boot_recovery", "3mf_upload", "print_error", "return_stock",
            "ifs_firmware", "webui", "kiln_host")
# The printer this image is for: /etc/kiln/device.json (DEVICE_JSON),
# which the build makes from board/<device>/device.toml (docs/devices.md):
# its id ("ad5x", "creator5"), codename and hardware features. Without the
# file (an image older than it, with a newer Moonraker package from
# /data/ad5x/apps) os-release's VERSION_CODENAME decides, as before:
# "AD5X", or "Creator5" for the Creator 5 / 5 Pro image ("Creator5Pro"
# where the Creator 5 image's kiln-model found a Pro and bound a generated
# os-release over it). Features only the AD5X has so far are reported
# where the device has the hardware they need (FEATURE_NEEDS) or, for the
# rest, on the AD5X only, so a client hides them elsewhere, and their
# endpoints that change something answer 409 not_available there:
#   ifs, ifs_firmware             its IFS (Klipper's ifs.py, the IFS
#                                 board's firmware)
#   lane_data                     filament lanes: the IFS slots, or a
#                                 tool changer's tools (kiln_lanes)
#   soak, setup_wizard            Klipper's ad5x_soak and ad5x_setup, in
#                                 the AD5X's Klipper config only
#   kernel_retry                  the fallback to its stock kernel in the
#                                 boot slots (S00ad5x-kernel)
#   boot_recovery, return_stock   its recovery OS in slot A, its stock
#                                 firmware
#   updates                       Kiln OS releases and the daily Klipper
#                                 and Moonraker packages: made for the
#                                 AD5X and installed into its slots
#   memory_mode                   its boot paths' memory mode
# An os-release without the name (none was made for another printer)
# counts as the AD5X.
AD5X_CODENAME = "AD5X"
AD5X_ID = "ad5x"
AD5X_ONLY_FEATURES = ("ifs", "soak", "setup_wizard", "kernel_retry",
                      "boot_recovery", "return_stock", "ifs_firmware",
                      "updates", "lane_data", "memory_mode")
# The device feature (device.toml's [features], docs/devices.md "Feature
# names": dotted, unlike the names above, which clients have read since
# long before devices) each of these needs; the others stay the AD5X's
# (its Klipper config, boot slots and update packages)
FEATURE_NEEDS = {"ifs": "filament.ifs", "ifs_firmware": "filament.ifs",
                 "lane_data": "filament.lanes",
                 "boot_recovery": "os.boot_recovery",
                 "return_stock": "os.return_stock",
                 "memory_mode": "os.extended_memory"}
# What the device is (the build's, read-only root) and its "runtime"
# features found at this start (the device's probe-features, e.g. the
# Creator 5 Pro's chamber heater: {"chamber.heater": true|false}); a
# "runtime" feature without an answer there is false, never assumed
DEVICE_JSON = pathlib.Path("/etc/kiln/device.json")
DEVICE_FEATURES = pathlib.Path("/run/kiln/device-features.json")
DEVICE_SCHEMA = 1
# Kiln OS updates on another printer (docs/devices.md, "Root agent"): the
# device's installer the agent's device mode runs, the owner's switch
# (root's folder: no client can make it), the update formats device.json
# may name, and how long the agent may take to answer (the installer
# checks the file and writes and reads back a whole slot: a few hundred
# MiB on eMMC)
DEVICE_OS_UPDATE = pathlib.Path("/usr/lib/kiln/device/os-update")
OS_UPDATES_ENABLE = pathlib.Path("/data/ad5x/os-updates.enable")
DEVICE_PACKAGES = ("squashfs",)
DEVICE_INSTALL_WAIT = 900
# The update channel (docs/updates.md, "Test channel"): in Moonraker's
# database, so it survives Kiln OS updates; only POST /machine/kiln_os/channel
# writes it (a protected namespace)
CHANNELS = ("stable", "test")
DEFAULT_CHANNEL = "stable"
DB_NAMESPACE = "kiln_os"
DB_CHANNEL_KEY = "update_channel"
# Extended memory mode (docs/memory.md): S04ad5x-memory's record of this
# start (MEM_KB, LOW_MEM, HW_MEM_MIB=256|512, MEM_MODE=standard|extended,
# MEM_MODE_FIXED=0|1: an older Kiln U-Boot that can't choose the mode),
# the switch (written by ad5x-memory, root) and the failure record of a
# start in extended mode that didn't finish (line 1: reason, date), both in
# KERNEL_DIR
MEMORY_CONF = pathlib.Path("/run/ad5x-memory.conf")
MEMORY_SWITCH = "extended-memory"
MEMORY_FAILED = "extended-memory-failed"
AGENT_MEMORY = WORK_DIR / "memory-mode"
MEMORY_MODES = ("standard", "extended")
DB_NOTICE_KEY = "memory_notice_seen"
# The notice (the touch screen's bell and a Moonraker announcement). The
# bell waits for Settings > Advanced settings (HelixScreen 0109); the
# announcement can't know that switch, so it names it (issue #121: a new
# install starts with it off, and Settings > System is hidden then)
NOTICE_FEED = "kiln_os"
NOTICE_TITLE = "Extended memory available"
NOTICE_TEXT = (
    "This printer has 512 MiB of memory. Kiln OS uses 256 MiB by default, "
    "the same on every AD5X. You can switch Extended memory on in Settings "
    "> System on the touch screen (turn on Advanced settings at the bottom "
    "of Settings first), or with KILN_MEMORY_MODE ENABLE=1 in the console. "
    "It isn't needed; it is off by default.")
NOTICE_URL = ("https://github.com/kilnos-labs/kiln-os/blob/main/docs/api.md"
              "#get-machinekiln_osmemory")
# Device notes: what a printer's own boot check found, in plain words
# (the Neptune 4 Max's /usr/libexec/neptune/board-notes: another mainboard
# firmware than Kiln's, a toolhead board the image isn't for;
# docs/neptune4max/install.md "What the printer tells you"). Only on an
# image with DEVICE_NOTES_MARKER: each DEVICE_NOTES/*.json (root's folder;
# title, text, url) is a Moonraker announcement in the feed
# DEVICE_NOTES_FEED, removed when its file goes. Read at the start and
# every DEVICE_NOTES_POLL seconds; nothing runs without the marker (the AD5X)
DEVICE_NOTES_MARKER = pathlib.Path("/usr/lib/kiln/device/board-notes")
DEVICE_NOTES = pathlib.Path("/run/kiln/notices")
DEVICE_NOTES_FEED = "kiln_device"
DEVICE_NOTES_POLL = 20.
DEVICE_NOTES_MAX = 8
MEMORY_FAILED_TEXT = ("Extended memory was turned off: the printer didn't "
                      "finish starting with it.")
REMOTE_MEMORY = "kiln_memory_mode"
# The IFS firmware switch: the agent's status of the last switch (root's
# folder, S68ad5x-update-agent ifs_job), the owner's opt-in (either file;
# root's folder, so only the owner over SSH, or a plugin's root script the
# owner allowed, makes one), the image's Klipper firmware for the IFS and
# its version, and S61klipper's record that the IFS answered as Klipper
IFS_STATUS = pathlib.Path("/data/ad5x/kiln-status/ifs-firmware")
IFS_OPTIN = pathlib.Path("/data/ad5x/ifs-switch.enable")
IFS_KLIPPER_ENABLE = pathlib.Path("/data/ad5x/ifs-klipper.enable")
IFS_IMAGE = pathlib.Path("/usr/share/ad5x/mcu/ifs.hex")
IFS_IMAGE_VERSION = pathlib.Path("/usr/share/ad5x/mcu/IFS_VERSION")
IFS_ANSWERS_KLIPPER = pathlib.Path("/run/ad5x/ifs-klipper")
IFS_TARGETS = ("stock", "klipper")
IFS_STATES = ("running", "done", "failed")
IFS_KEYS = ("target", "state", "phase", "reason", "message", "version")
# The web interface on port 80 (lib/webui.sh has the same rules): the
# choice (root's folder; ad5x-webui writes it), the updatable copies and
# the image's files, nginx's port 80 root line (the name stays
# fluidd-root.conf for every UI: plugins read it), and the nginx server
# the mainsail-kiln plugin writes when it serves both UIs itself
WEBUI_CHOICE = pathlib.Path("/data/ad5x/webui")
WEBUI_WEB = pathlib.Path("/data/ad5x/web")
WEBUI_SHARE = pathlib.Path("/usr/share")
WEBUI_ROOT_CONF = pathlib.Path("/run/nginx/fluidd-root.conf")
WEBUI_PLUGIN_CONF = pathlib.Path("/data/ad5x/nginx/mainsail.conf")
WEBUI_PLUGIN = "mainsail-kiln"
WEBUIS = ("fluidd", "mainsail")
DEFAULT_WEBUI = "fluidd"
WEBUI_TITLES = {"fluidd": "Fluidd", "mainsail": "Mainsail"}
# The update entry kiln_os registers for a UI the config doesn't have
# (Mainsail; Fluidd's is in moonraker-updates.conf), as there
WEBUI_REPOS = {"fluidd": "fluidd-core/fluidd",
               "mainsail": "mainsail-crew/mainsail"}
AGENT_WEBUI = WORK_DIR / "webui"
# Only the chosen interface may use Moonraker: a websocket that identifies
# as the other (server.connection.identify, type "web", client_name
# "fluidd" or "mainsail", as Fluidd 1.38 and Mainsail 2.19 send it) gets
# this line in its console, then is closed after WEBUI_CLOSE_DELAY s (so
# the line goes out first), at each reconnect too. Close code 1008:
# policy violation.
WEBUI_SHUT_OUT_TEXT = "!! This printer now uses {}: reload the page"
WEBUI_CLOSE_DELAY = 1.0
WEBUI_CLOSE_CODE = 1008
REMOTE_WEBUI = "kiln_webui"
# The Rust Klipper host (docs/kiln-host.md): the owner's switch (root's
# folder: the agent writes it), the same file switched off (it keeps its
# bin= and ready_timeout= lines for the next "on"), S61klipper's record of
# the host it started (JSON, ad5x_plugins.py: host, reason; only while the
# switch was on at that start) and the binaries S61klipper looks for
# without a bin= line
KILN_HOST_ENABLE = pathlib.Path("/data/ad5x/kiln-host.enable")
KILN_HOST_OFF = pathlib.Path("/data/ad5x/kiln-host.enable.off")
KILN_HOST_RECORD = pathlib.Path("/run/ad5x/klipper-host")
KILN_HOST_BINS = (pathlib.Path("/usr/bin/kiln-host"),
                  pathlib.Path("/data/ad5x/kiln-host/kiln-host"))
KILN_HOSTS = ("klippy", "kiln-host")
AGENT_KILN_HOST = WORK_DIR / "kiln-host"
REMOTE_KILN_HOST = "kiln_host"
# The history entry's field (Moonraker's history auxiliary_data): only the
# host's name, nothing else about the printer's setup
HISTORY_HOST_FIELD = "klipper_host"
# The plugin manager's names (docs/devices.md, "Kiln names"): Kiln's first
PLUGIN_OBJECTS = ("kiln_plugins", "ad5x_plugins")
# A Kiln OS release tag (not the daily packages "klipper-v...", not "sources")
OS_TAG = re.compile(r"v\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?")


# Errors (docs/api.md, "Errors"): an HTTP status by kind (400 a bad or
# missing parameter, 409 refused because of the printer's state, 500 a
# failure on the printer, 502 a download, 503 the root agent or the
# database not there or not answering) and a short reason for programs.
# Moonraker's HTTP error body has only "code" and "message" (and a
# traceback), so the reason starts the message, "[REASON] text", on both
# transports. Over the websocket Moonraker also passes an AgentError's data
# on as the JSON-RPC error's "data": {"reason": REASON} there. AgentError
# is Moonraker's class for errors that carry data; its own code (424) is
# replaced by ours.
class KilnError(AgentError):
    def __init__(self, reason: str, message: str, code: int) -> None:
        super().__init__(f"[{reason}] {message}", {"reason": reason})
        self.status_code = code
        self.reason = reason


# kernel_retry's and boot_recovery's reply: the object itself, as every
# Kiln endpoint (Moonraker adds the one "result" of HTTP replies). "result"
# is deprecated: touch screens before v0.1.0-rc1 (HelixScreen 0055) read
# result.result and get this code through a daily Moonraker package; it
# goes at the next major API version (docs/api.md). Clients read "state".
REBOOTING: Dict[str, str] = {"state": "rebooting", "result": "rebooting"}


def bad_parameter(message: str) -> KilnError:
    return KilnError("bad_parameter", message, 400)


# The agent's refusals ("refused: TEXT" in its status file) by the start of
# TEXT (S68ad5x-update-agent, ad5x-boot-recovery); anything else it refuses
# is "refused". tools/test_kiln_os.py checks that every refusal in those
# scripts has a reason here.
AGENT_REFUSALS: Tuple[Tuple[str, str], ...] = (
    ("a print is running", "printing"),
    ("the print state is unknown", "print_state_unknown"),
    ("no answer from Moonraker", "print_state_unknown"),
    ("start-up has not finished", "starting_up"),
    ("the recovery OS is being written", "recovery_updating"),
    ("slot A doesn't hold the recovery OS", "no_recovery"),
    # another printer's /usr/lib/kiln/device/boot-recovery
    ("the recovery partition holds no whole recovery", "no_recovery"),
    ("this update is for", "wrong_device"),
    # the device mode (another printer's installer, docs/devices.md)
    ("an update is waiting for a reboot", "update_pending"),
    ("Kiln OS updates are off", "not_enabled"),
    ("this update is not", "bad_update"),
    ("this printer isn't running from slot A or B", "not_available"),
    ("this printer has 256 MiB", "not_available"),
    ("the IFS firmware is being switched", "ifs_switching"),
    ("the IFS firmware switch is off", "not_enabled"),
    ("the IFS is set to Kiln's Klipper firmware", "ifs_klipper"),
    ("this image has no Klipper firmware for the IFS", "not_available"),
    ("the printer is busy", "printer_busy"),
    # ad5x-webui
    ("the mainsail-kiln plugin serves both", "plugin_manages_webui"),
    ("this image has no", "not_available"),
)
# Refusals that are failures on the printer (500)
AGENT_REFUSAL_FAILURES = ("can't write the boot flag",)


def agent_error(status: str) -> KilnError:
    """The error for an agent status that is a refusal or a failure"""
    kind, _, text = status.partition(":")
    # One line: the message is also HTTP's reason phrase
    text = "; ".join(t.strip() for t in text.splitlines() if t.strip()) \
        or kind
    if kind == "refused" and not text.startswith(AGENT_REFUSAL_FAILURES):
        reason = next((r for start, r in AGENT_REFUSALS
                       if text.startswith(start)), "refused")
        return KilnError(reason, text[:1].upper() + text[1:], 409)
    return KilnError("agent_failed", f"The update agent failed: {text}", 500)


def not_on_this_printer(feature: str) -> None:
    """409 not_available for an AD5X_ONLY_FEATURES name this printer
    doesn't offer (feature_offered)"""
    if not feature_offered(feature):
        raise KilnError("not_available",
                        f"Not available on this printer ({feature})", 409)


def read_kiln_version() -> Dict[str, str]:
    info = {"VERSION": "v0.0.0", "COMMIT": "", "DATE": ""}
    try:
        for line in VERSION_FILE.read_text().splitlines():
            key, sep, val = line.partition("=")
            if sep:
                info[key.strip()] = val.strip()
    except OSError:
        # Images from before /etc/kiln-version: older than any release
        info["VERSION"] = "v0.0.0"
    return info


def read_api_version() -> Optional[str]:
    """AD5X_PLUGIN_API from os-release, None when missing"""
    try:
        for line in OS_RELEASE.read_text().splitlines():
            key, sep, val = line.partition("=")
            if sep and key.strip() == "AD5X_PLUGIN_API":
                return val.strip().strip('"\'') or None
    except (OSError, ValueError):
        pass
    return None


def read_codename() -> str:
    """VERSION_CODENAME from os-release ("AD5X", "Creator5",
    "Creator5Pro"), "" when missing"""
    try:
        for line in OS_RELEASE.read_text().splitlines():
            key, sep, val = line.partition("=")
            if sep and key.strip() == "VERSION_CODENAME":
                return val.strip().strip('"\'')
    except (OSError, ValueError):
        pass
    return ""


# What the Creator 5 image's kiln-model found at this start (the model
# and the Pro's extras, board/creator5/kiln-model); never on the AD5X
MODEL_JSON = pathlib.Path("/run/kiln/model.json")


def read_model() -> Optional[Dict[str, Any]]:
    """kiln-model's answer, None when there is none or it can't be read"""
    try:
        data = json.loads(MODEL_JSON.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_json_object(path: pathlib.Path) -> Optional[Dict[str, Any]]:
    """A JSON object from a file, None when missing, unreadable or not
    an object"""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class NoDeviceFile(Exception):
    """The newest release has no update file for this printer (not the
    AD5X): KilnDeploy.refresh says so without the words "Update check failed"
    """


def read_device_notes() -> Dict[str, Tuple[str, str]]:
    """DEVICE_NOTES' notes, {title: (text, url)}: the first
    DEVICE_NOTES_MAX files; one that isn't a short title and text (and an
    https link or none) is skipped"""
    notes: Dict[str, Tuple[str, str]] = {}
    try:
        names = sorted(n for n in os.listdir(DEVICE_NOTES)
                       if n.endswith(".json"))
    except OSError:
        return notes
    for name in names[:DEVICE_NOTES_MAX]:
        note = read_json_object(DEVICE_NOTES / name) or {}
        title, text, url = (note.get(k, "") for k in ("title", "text", "url"))
        if (isinstance(title, str) and isinstance(text, str)
                and isinstance(url, str) and 0 < len(title) <= 80
                and 0 < len(text) <= 1200
                and (url == "" or url.startswith("https://"))):
            notes[title] = (text, url)
    return notes


def read_device() -> Dict[str, Any]:
    """The device this image is for: id, codename, name, status and
    features ({name: bool}, the "runtime" ones merged from
    DEVICE_FEATURES), source "device.json"; API 1.22: compatible (its
    "vendor,model" names, the ones a plugin's devices match), pending
    (the "runtime" features the start's probe hasn't answered: false in
    features until it does) and feature_params (feature -> its
    parameters, device.json's feature_params, only the ones that are
    objects, as Klipper's ad5x_plugins reads them; {} without them).
    Without a usable DEVICE_JSON: id and codename from os-release (none
    counts as the AD5X), features, compatible, pending and feature_params
    None (unknown: the AD5X-only features follow is_ad5x), source
    "os-release"."""
    dev = read_json_object(DEVICE_JSON)
    feats = dev.get("features") if dev is not None else None
    if dev is None or dev.get("schema") != DEVICE_SCHEMA \
            or not isinstance(dev.get("id"), str) or not dev["id"] \
            or not isinstance(feats, dict):
        codename = read_codename()
        return {"id": (AD5X_ID if codename in ("", AD5X_CODENAME)
                       else codename.lower()),
                "codename": codename or AD5X_CODENAME, "name": None,
                "status": None, "features": None, "compatible": None,
                "pending": None, "feature_params": None,
                "source": "os-release"}
    found = read_json_object(DEVICE_FEATURES) or {}
    merged: Dict[str, bool] = {}
    pending: List[str] = []
    for name, val in feats.items():
        if val == "runtime":
            merged[name] = found.get(name) is True
            if not isinstance(found.get(name), bool):
                pending.append(name)
        else:
            merged[name] = val is True
    compatible = dev.get("compatible")
    if not isinstance(compatible, list) or \
            not all(isinstance(c, str) for c in compatible):
        compatible = []
    params = dev.get("feature_params")
    if not isinstance(params, dict):
        params = {}
    return {"id": dev["id"], "codename": str(dev.get("codename") or ""),
            "name": dev.get("name"), "status": dev.get("status"),
            "features": merged, "compatible": compatible,
            "pending": sorted(pending),
            "feature_params": {k: v for k, v in params.items()
                               if isinstance(v, dict)},
            "source": "device.json"}


def is_ad5x() -> bool:
    """This image is the AD5X's (AD5X_ONLY_FEATURES and Extended memory
    are there)"""
    return read_device()["id"] == AD5X_ID


def device_has(feature: str) -> bool:
    """The device has this hardware feature (device.json, docs/devices.md);
    without device.json: is_ad5x(), as before"""
    feats = read_device()["features"]
    if feats is None:
        return is_ad5x()
    return feats.get(feature) is True


def device_updates() -> Optional[Tuple[str, str]]:
    """Kiln OS updates on a printer that isn't the AD5X (docs/devices.md,
    "Root agent"): (device id, update format) when device.json names a
    format (updates.package), the image has the device's installer and
    the owner's switch is there; None otherwise, and always on the AD5X
    (its updates are its own)"""
    if is_ad5x():
        return None
    dev = read_json_object(DEVICE_JSON) or {}
    upd = dev.get("updates")
    pkg = upd.get("package") if isinstance(upd, dict) else None
    did = dev.get("id")
    if pkg not in DEVICE_PACKAGES or not isinstance(did, str) or \
            not re.fullmatch(r"[a-z][a-z0-9]*", did):
        return None
    if not DEVICE_OS_UPDATE.is_file() or not OS_UPDATES_ENABLE.is_file() \
            or OS_UPDATES_ENABLE.is_symlink():
        return None
    return did, pkg


def asset_prefix() -> Optional[str]:
    """The maker and model in this printer's release file names
    (device.json release.asset_prefix, from device.toml [release]:
    "flashforge-ad5x"); None without one (an image from before it)"""
    dev = read_json_object(DEVICE_JSON) or {}
    rel = dev.get("release")
    pre = rel.get("asset_prefix") if isinstance(rel, dict) else None
    if not isinstance(pre, str) or \
            not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)+", pre):
        return None
    return pre


def feature_offered(feature: str) -> bool:
    """A FEATURES name is offered on this printer: AD5X_ONLY_FEATURES need
    their device feature (FEATURE_NEEDS) or, for the rest, the AD5X;
    "updates" also another printer's (device_updates)"""
    if feature not in AD5X_ONLY_FEATURES:
        return True
    if feature == "updates" and not is_ad5x():
        return device_updates() is not None
    need = FEATURE_NEEDS.get(feature)
    return device_has(need) if need else is_ad5x()


def version_key(ver: str) -> tuple:
    # vMAJOR.MINOR.PATCH[-pre][-test.RUN][+build]: build metadata doesn't
    # count, a pre-release sorts before its release (v1.0.0-rc2 < v1.0.0),
    # numbers in it compare as numbers (rc2 < rc10), and a builder test
    # build VERSION-test.RUN sorts just below VERSION. The same as
    # tools/release_version.py, which picks the versions the builder releases.
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?", ver.strip())
    if m is None:
        return (-1, -1, -1, (0, ()), 0, "")
    core = tuple(int(x) for x in m.group(1, 2, 3))
    pre, run = m.group(4) or "", ""
    t = re.fullmatch(r"(.*?)(?:^|-)test\.(.+)", pre)
    if t:
        pre, run = t.groups()
    parts = tuple((0, int(x), "") if x.isdigit() else (1, 0, x)
                  for x in re.findall(r"\d+|[A-Za-z]+", pre))
    return core + ((0, parts) if pre else (1, ()), 0 if t else 1, run)


def pick_release(rels: Any, channel: str) -> Optional[Dict[str, Any]]:
    """The release a channel offers from a release list (GitHub's or
    Gitea's /releases): the newest Kiln OS tag by version_key, drafts left
    out; pre-releases (release candidates) only on "test". None when there
    is none. (The stable channel asks the server for releases/latest; this
    gives the same release from a list.)"""
    best: Optional[Dict[str, Any]] = None
    if not isinstance(rels, list):
        return None
    for rel in rels:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        tag = str(rel.get("tag_name", ""))
        if OS_TAG.fullmatch(tag) is None or "test." in tag:
            continue
        if channel != "test" and rel.get("prerelease"):
            continue
        if best is None or version_key(tag) > version_key(
                str(best["tag_name"])):
            best = rel
    return best


def describe_key(ver: str) -> tuple:
    # "v0.13.0-812-gabc1234-ad5x" (git describe) or "v0.0.1+3.gabc" (OS)
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)(?:-(\d+))?", ver.strip())
    if m is None:
        return (-1, -1, -1, -1)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)),
            int(m.group(4) or 0))


def short_describe(ver: str) -> str:
    # For Fluidd's semver compare: "v0.13.0-812" (N as a numeric
    # pre-release field compares right among versions of one tag)
    k = describe_key(ver)
    return f"v{k[0]}.{k[1]}.{k[2]}-{k[3]}" if k[0] >= 0 else ver


def app_root(name: str) -> pathlib.Path:
    # Same rules as lib/apps.sh: a package is used while it is newer than
    # the image's copy and the OS is at least its os_min
    sub = APP_SUB[name]
    img = pathlib.Path("/usr/lib") / name
    d = APPS_DIR / name
    try:
        meta = dict(line.split("=", 1) for line in
                    (d / "kiln-app").read_text().splitlines() if "=" in line)
        pkg_ver = (d / sub / ".version").read_text().strip()
        img_ver = (img / sub / ".version").read_text().strip()
    except (OSError, ValueError):
        return img
    os_ver = read_kiln_version()["VERSION"]
    if (version_key(os_ver) >= version_key(meta.get("os_min", "v999.0.0"))
            and describe_key(pkg_ver) > describe_key(img_ver)):
        return d
    return img


def read_text(path: pathlib.Path) -> str:
    try:
        return path.read_text().strip()
    except (OSError, ValueError):   # ValueError: not UTF-8
        return "?"


def read_record(path: pathlib.Path) -> str:
    """A kernel record file, "" when missing or unreadable"""
    try:
        return path.read_text()
    except FileNotFoundError:
        return ""
    except PermissionError as e:
        logging.info(f"kiln_os: can't read {path}: {e}")
        return ""
    except (OSError, ValueError) as e:
        logging.info(f"kiln_os: {path} unreadable: {e}")
        return ""


def kernel_status() -> Dict[str, Any]:
    """The running kernel, ours in this image and S00ad5x-kernel's record
    (failed: the release on line 1, why and when on line 2)."""
    ours = read_text(OUR_KERNEL)
    failed = read_record(KERNEL_DIR / "failed").splitlines()
    try:
        unfinished = int(read_record(KERNEL_DIR / "unfinished").strip())
    except ValueError:
        unfinished = 0
    running = os.uname().release
    failed_rel = failed[0].strip() if failed else ""
    mainline = read_text(MAINLINE_KERNEL)
    mainline = "" if mainline == "?" else mainline
    mfailed = read_record(KERNEL_DIR / "failed-mainline").splitlines()
    mfailed_rel = mfailed[0].strip() if mfailed else ""
    return {
        "running": running,
        "stock": running.startswith("5.10."),
        "ours": "" if ours == "?" else ours,
        "failed": failed_rel,
        "failed_why": failed[1].strip() if len(failed) > 1 else "",
        "ours_failed": ours != "?" and failed_rel == ours,
        "unfinished": unfinished,
        "mainline": mainline,
        "mainline_on": (KERNEL_DIR / "mainline").exists(),
        "mainline_failed": bool(mainline) and mfailed_rel == mainline,
        "mainline_failed_why": mfailed[1].strip() if len(mfailed) > 1 else "",
    }


def link_plugins(config_dir: str) -> str:
    """The "plugins" link in the config folder to PLUGINS_DIR: made when
    nothing has that name; anything else there (the user's own folder or
    link) is left alone. Returns what was found or done."""
    if not config_dir:
        return "no config folder"
    link = pathlib.Path(config_dir) / PLUGINS_LINK
    if link.is_symlink():
        if os.readlink(link) == str(PLUGINS_DIR):
            return "linked"
        return f"{link} is a link to {os.readlink(link)}; left alone"
    if link.exists():
        return f"{link} exists and is not the link; left alone"
    if not PLUGINS_DIR.is_dir():
        return f"no {PLUGINS_DIR}"
    try:
        link.symlink_to(PLUGINS_DIR, target_is_directory=True)
    except OSError as e:
        return f"can't make {link}: {e}"
    return "link made"


def safe_kernel_status() -> Dict[str, Any]:
    """kernel_status(), or {"error": ...}: a broken record must never stop
    the component or the update status (the endpoints turn the error into
    a 500, reason kernel_records_unreadable)"""
    try:
        return kernel_status()
    except Exception as e:
        logging.exception("kiln_os: kernel status")
        return {"error": str(e)}


def kernel_notice(st: Dict[str, Any]) -> str:
    """The warning while our kernel (or the opt-in mainline one) is
    recorded as failed, else ''."""
    if not st.get("ours_failed"):
        if not (st.get("mainline_failed") and st.get("mainline_on")):
            return ""
        why = st["mainline_failed_why"]
        why = f" ({why})" if why else ""
        return (
            f"Running the 6.6 kernel: the mainline {st['mainline']} kernel "
            f"you turned on failed to start{why}. The printer works as "
            "usual on 6.6. To try it again: POST /machine/kiln_os/"
            "kernel_retry (the printer reboots), or 'ad5x-kernel retry' over "
            "SSH, then reboot. 'ad5x-kernel mainline off' stops trying it.")
    why = f" ({st['failed_why']})" if st["failed_why"] else ""
    return (
        "Running the stock kernel: Kiln's kernel failed to start"
        f"{why}. Sound and some drivers are unavailable. To try it again: "
        "POST /machine/kiln_os/kernel_retry (the printer reboots), or "
        "'ad5x-kernel retry' over SSH, then reboot.")


def read_memory_conf() -> Dict[str, str]:
    """/run/ad5x-memory.conf as a dict; {} when missing or unreadable"""
    conf: Dict[str, str] = {}
    for line in read_record(MEMORY_CONF).splitlines():
        key, sep, val = line.partition("=")
        if sep:
            conf[key.strip()] = val.strip().strip('"\'')
    return conf


def memory_status(seen: bool) -> Dict[str, Any]:
    """Extended memory mode: GET /machine/kiln_os/memory's object. SEEN:
    the notice was seen (database). Without HW_MEM_MIB in the record (an
    older S04ad5x-memory) the mode is not available. A failure record
    turns the switch off as far as the next start goes (the boot paths
    start standard until "ad5x-memory extended on" removes it), so enabled
    is false then and the failure is in "failed". MEM_MODE_FIXED=1 (an
    older Kiln U-Boot started this): only a boot loader update changes the
    mode, so bootloader_update_needed is true, and restart_needed and
    notice_pending are false (a restart wouldn't do it). Not available on
    another printer than the AD5X (is_ad5x): the mode is chosen by the
    AD5X's boot paths, whatever the board's RAM."""
    conf = read_memory_conf()
    try:
        hw: Optional[int] = int(conf.get("HW_MEM_MIB", ""))
    except ValueError:
        hw = None
    if hw not in (256, 512):
        hw = None
    try:
        mem_kb: Optional[int] = int(conf.get("MEM_KB", ""))
    except ValueError:
        mem_kb = None
    active = conf.get("MEM_MODE", "")
    if active not in MEMORY_MODES:
        active = "standard"
    lines = read_record(KERNEL_DIR / MEMORY_FAILED).splitlines()
    failed = lines[0].strip() if lines else ""
    switch = KERNEL_DIR / MEMORY_SWITCH
    enabled = (switch.exists() or switch.is_symlink()) and not failed
    available = hw == 512 and feature_offered("memory_mode")
    update = available and conf.get("MEM_MODE_FIXED") == "1"
    return {
        "available": available,
        "enabled": enabled,
        "active": active,
        "restart_needed": (available and not update
                           and enabled != (active == "extended")),
        "failed": failed or None,
        "notice_pending": (available and not update
                           and active == "standard"
                           and not enabled and not seen),
        "bootloader_update_needed": update,
        "hw_mem_mib": hw,
        "mem_kb": mem_kb,
    }


def parse_enable(val: Any) -> bool:
    """enable= of POST /machine/kiln_os/memory and KILN_MEMORY_MODE"""
    v = str(val).strip().lower() if val is not None else ""
    if v in ("true", "1", "on", "yes"):
        return True
    if v in ("false", "0", "off", "no"):
        return False
    raise bad_parameter(
        "No enable given (true or false)" if not v
        else f"enable must be true or false, not '{val}'")


def memory_report(st: Dict[str, Any]) -> List[str]:
    """KILN_MEMORY_MODE's answer in the G-code console"""
    if not st["available"]:
        hw = st["hw_mem_mib"]
        if hw == 512:
            return ["Extended memory: not available on this printer"]
        has = f"this printer has {hw} MiB" if hw else \
            "this printer's memory size is unknown"
        return [f"Extended memory: not available ({has}; it needs 512 MiB)"]
    lines = [f"Extended memory: {'on' if st['enabled'] else 'off'} "
             f"(this start: {st['active']})"]
    if st["failed"]:
        lines.append(f"{MEMORY_FAILED_TEXT} ({st['failed']})")
    if st["bootloader_update_needed"]:
        lines.append("Needs a boot loader update to take effect: this boot "
                     "loader can't choose the memory mode")
    if st["restart_needed"]:
        lines.append("Takes effect at the next start (restart the printer)")
    return lines


# The web interface on port 80 (docs/web-interface.md, lib/webui.sh)

def webui_dirs(name: str) -> Tuple[pathlib.Path, pathlib.Path]:
    """NAME's updatable copy in /data and the image's files"""
    return WEBUI_WEB / name, WEBUI_SHARE / name


def webui_dir(name: str) -> pathlib.Path:
    """The folder nginx serves for NAME: the copy, else the image's"""
    copy, image = webui_dirs(name)
    return copy if (copy / "index.html").is_file() else image


def webui_available(name: str) -> bool:
    return name in WEBUIS and any(
        (d / "index.html").is_file() for d in webui_dirs(name))


def webui_stored() -> str:
    """The stored choice as written ("" when none, not a plain file or
    unreadable)"""
    if not WEBUI_CHOICE.is_file() or WEBUI_CHOICE.is_symlink():
        return ""
    try:
        with WEBUI_CHOICE.open("rb") as f:
            raw = f.read(32)
    except OSError:
        return ""
    # The first line, the whitespace around it taken off (spaces inside
    # stay: "main sail" is no name); the same rule as lib/webui.sh
    return raw.decode("ascii", "replace").split("\n", 1)[0].strip(
        " \t\r\n\v\f")


def webui_choice() -> str:
    """The UI for port 80: the stored one when valid and on this printer,
    else Fluidd"""
    c = webui_stored()
    return c if c in WEBUIS and webui_available(c) else DEFAULT_WEBUI


def webui_version(name: str) -> Optional[str]:
    """release_info.json's version of what nginx would serve for NAME"""
    f = webui_dir(name) / "release_info.json"
    if f.is_symlink():
        return None
    try:
        m = re.search(r'"version"\s*:\s*"([^"]*)"', f.read_text()[:4096])
    except (OSError, ValueError):
        return None
    # "v1.38.0" -> "1.38.0", as lib/webui.sh's webui_ver
    return re.sub(r"^v", "", m.group(1)) if m else None


def webui_served() -> Optional[str]:
    """The UI nginx's port 80 root line names (None: neither, or no line
    yet)"""
    line = read_record(WEBUI_ROOT_CONF).strip().splitlines()
    line = line[0].strip() if line else ""
    for name in WEBUIS:
        if line in (f"root {d};" for d in webui_dirs(name)):
            return name
    return None


def webui_plugin() -> Optional[str]:
    """The plugin that serves both UIs and picks port 80 itself"""
    return WEBUI_PLUGIN if WEBUI_PLUGIN_CONF.is_file() else None


def webui_active() -> str:
    """The interface port 80 serves: nginx's root line when it names one
    (the files ad5x-webui keeps in line with what nginx runs), else the
    choice. The two differ only when a plugin put its own line back
    (mainsail-kiln's DISABLE_PLUGIN restores Fluidd's) until the next
    start or switch."""
    return webui_served() or webui_choice()


def webui_wanted() -> Tuple[str, ...]:
    """The UIs that get an update entry: the one served, both while the
    plugin serves both"""
    return WEBUIS if webui_plugin() else (webui_active(),)


def webui_status() -> Dict[str, Any]:
    """GET /machine/kiln_os/webui's object, without the update part.
    mismatch: nginx serves the other interface than the choice (no plugin
    serving both): a switch to the choice (POST) puts them in line, as
    the next start does."""
    served, plugin = webui_served(), webui_plugin()
    mismatch = plugin is None and served is not None \
        and served != webui_choice()
    return {
        "webui": webui_choice(),
        "default": DEFAULT_WEBUI,
        "served": webui_served(),
        "mismatch": mismatch,
        "available": [n for n in WEBUIS if webui_available(n)],
        "versions": {n: webui_version(n) for n in WEBUIS
                     if webui_available(n)},
        "plugin": webui_plugin(),
    }


def read_ifs_record() -> Dict[str, str]:
    """The agent's status of the last IFS firmware switch (key=value
    lines); {} when there is none or it can't be read"""
    rec: Dict[str, str] = {}
    for line in read_record(IFS_STATUS).splitlines():
        key, sep, val = line.partition("=")
        if sep and key in IFS_KEYS:
            rec[key] = val.strip()
    return rec


def ifs_firmware_status(ifs_version: Optional[str] = None
                        ) -> Dict[str, Any]:
    """GET /machine/kiln_os/ifs_firmware's object. IFS_VERSION: Klipper's
    printer.ifs.version ("3.0.7" on Flashforge's firmware, "Klipper ..."
    on Klipper's), None when Klipper didn't say. The running firmware:
    unknown during a switch; klipper when S61klipper found the IFS
    answering as Klipper at Klipper's last start; else from ifs.version;
    else what the last switch put on; else unknown."""
    rec = read_ifs_record()
    state = rec.get("state", "")
    if state not in IFS_STATES:
        state = "idle"
    target = rec.get("target", "")
    if target not in IFS_TARGETS:
        target = ""
    enabled = IFS_OPTIN.is_file() or IFS_KLIPPER_ENABLE.is_file()
    if state == "running":
        firmware = "unknown"
    elif IFS_ANSWERS_KLIPPER.exists():
        firmware = "klipper"
    elif ifs_version:
        firmware = ("klipper" if ifs_version.startswith("Klipper")
                    else "stock")
    elif state == "done" and target:
        firmware = target
    else:
        firmware = "unknown"
    image_version = read_record(IFS_IMAGE_VERSION).strip()
    return {
        "available": (enabled and IFS_IMAGE.is_file()
                      and feature_offered("ifs_firmware")),
        "enabled": enabled,
        "firmware": firmware,
        "state": state,
        "target": target or None,
        "phase": rec.get("phase") or None if state == "running" else None,
        "reason": rec.get("reason") or None if state == "failed" else None,
        "message": rec.get("message") or None if state == "failed" else None,
        "version": rec.get("version") or None if state == "done" else None,
        "klipper_version": image_version or None,
    }


def read_host_record() -> Tuple[str, str, bool]:
    """S61klipper's record of the host it started, as ad5x_plugins.py's
    read_host reads it: (host, reason, there). ("klippy", "", False)
    without one (the switch was off at Klipper's start, or Klipper is
    stopped) or when it is unusable."""
    try:
        rec = json.loads(KILN_HOST_RECORD.read_text())
    except (OSError, ValueError):
        return "klippy", "", False
    if not isinstance(rec, dict) or rec.get("host") not in KILN_HOSTS \
            or not isinstance(rec.get("reason", ""), str):
        return "klippy", "", False
    return rec["host"], rec.get("reason", ""), True


def kiln_host_default() -> str:
    """The device's default Klipper host (device.json klipper_host, from
    device.toml [klipper] host): "kiln-host" only when it says so"""
    dev = read_json_object(DEVICE_JSON)
    if dev is not None and dev.get("klipper_host") == "kiln-host":
        return "kiln-host"
    return "klippy"


def kiln_host_switch() -> Tuple[bool, bool]:
    """The switch's three states, as S61klipper and ad5x_plugins.py
    host_switch read them: (on, explicit). The owner's on
    (kiln-host.enable) or off (kiln-host.enable.off), else the device's
    default"""
    if os.path.lexists(KILN_HOST_ENABLE):
        return True, True
    if os.path.lexists(KILN_HOST_OFF):
        return False, True
    return kiln_host_default() == "kiln-host", False


def kiln_host_status() -> Dict[str, Any]:
    """GET /machine/kiln_os/kiln_host's object"""
    enabled, explicit = kiln_host_switch()
    host, reason, there = read_host_record()
    return {
        "enabled": enabled,
        # API 1.21: the device's default and whether the switch is unset
        # (the default applies)
        "default_host": kiln_host_default(),
        "is_default": not explicit,
        "saved_off": KILN_HOST_OFF.is_file(),
        "host": host,
        "reason": reason or None,
        # The switch changed since Klipper's last start (or Klipper is
        # stopped while the switch is on)
        "restart_needed": enabled != there,
        "binary": any(b.is_file() for b in KILN_HOST_BINS),
    }


def kiln_host_report(st: Dict[str, Any]) -> List[str]:
    """The kiln-host state in the G-code console"""
    host = "kiln-host" if st["host"] == "kiln-host" else "Python klippy"
    default = " (this printer's default)" if st.get("is_default") else ""
    lines = [f"kiln-host switch: {'on' if st['enabled'] else 'off'}"
             f"{default}; Klipper runs on {host}"]
    if st["reason"]:
        end = "" if st["reason"].endswith(".") else "."
        how = ("on by this printer's default" if st.get("is_default")
               else "switched on")
        lines.append(f"kiln-host is {how}, but this printer runs on "
                     f"Python klippy: {st['reason']}{end} Printing works "
                     f"as usual.")
    return lines


# One request at a time: the agent answers every request in one status file
AGENT_LOCK = asyncio.Lock()


async def ask_agent(server, request: pathlib.Path, content: str,
                    done: Tuple[str, ...], timeout: int = 120) -> str:
    """Write a request for S68ad5x-update-agent (root) and wait for its
    status: one starting with DONE, or an error for failed/refused."""
    async with AGENT_LOCK:
        return await _ask_agent(server, request, content, done, timeout)


async def _ask_agent(server, request: pathlib.Path, content: str,
                     done: Tuple[str, ...], timeout: int) -> str:
    tmp = request.with_name(request.name + ".tmp")
    try:
        AGENT_STATUS.unlink(missing_ok=True)
        tmp.write_text(content)
        tmp.rename(request)
    except OSError as e:
        # No folder for requests: S68ad5x-update-agent never started
        raise KilnError("agent_unavailable",
                        f"The update agent isn't available ({e})", 503)
    for _ in range(timeout):
        await asyncio.sleep(1.)
        status = read_text(AGENT_STATUS)
        if status.startswith(done):
            return status
        if status.startswith(("failed", "refused")):
            raise agent_error(status)
    # Not picked up later by surprise (an agent without this request)
    request.unlink(missing_ok=True)
    raise KilnError(
        "agent_timeout", f"The update agent didn't answer in {timeout} s "
        "(is S68ad5x-update-agent running?)", 503)


# Fluidd's service buttons and the update manager's restarts
# (/machine/services/restart|stop|start, managed_services): Moonraker's
# machine component with "[machine] provider: kiln_agent" (Moonraker patch
# 0006) uses service_provider() below. Moonraker runs as klipper and can't
# run init scripts: the root agent gets "service" ("ACTION NAME") and runs
# the init script it maps NAME to (S68ad5x-update-agent, service_request),
# refused while a print may run. For moonraker and nginx (both carry the
# reply back) it answers "done: restarting NAME" first and acts after.
# The services and the actions each allows (the agent checks the same)
SERVICES: Dict[str, Tuple[str, ...]] = {
    "klipper": ("start", "stop", "restart"),
    "moonraker": ("restart",),
    "nginx": ("restart",),
    "helixscreen": ("start", "stop", "restart"),
    "ad5x-camera": ("start", "stop", "restart"),
}
# Where each one's init script keeps its pid (the cameras: one per camera)
SERVICE_PIDS: Dict[str, str] = {
    "klipper": "/var/run/klipper.pid",
    "moonraker": "/var/run/moonraker.pid",
    "nginx": "/run/nginx/nginx.pid",
    "helixscreen": "/var/run/helixscreen.pid",
    "ad5x-camera": "/run/ad5x-camera/*.pid",
}
AGENT_SERVICE = WORK_DIR / "service"
PROC = pathlib.Path("/proc")


def pid_running(path: pathlib.Path) -> bool:
    try:
        pid = int(path.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return False
    return pid > 0 and (PROC / str(pid)).is_dir()


def service_state(name: str) -> Dict[str, str]:
    """Moonraker's service state from the init script's pid file(s)"""
    pat = pathlib.Path(SERVICE_PIDS[name])
    running = name == "moonraker" or any(
        pid_running(p) for p in pat.parent.glob(pat.name))
    if running:
        return {"active_state": "active", "sub_state": "running"}
    return {"active_state": "inactive", "sub_state": "dead"}


async def service_action(server, action: str, name: str) -> str:
    """Ask the root agent to start, stop or restart a service; its answer,
    or an error (refused while printing, unknown service or action)"""
    allowed = SERVICES.get(name)
    if allowed is None:
        raise bad_parameter(f"Service '{name}' not available")
    if action not in allowed:
        raise bad_parameter(
            f"Service action '{action}' not available for {name}")
    status = await ask_agent(server, AGENT_SERVICE, f"{action} {name}\n",
                             ("done",), timeout=90)
    logging.info(f"kiln_os: {action} {name}: {status}")
    return status


# Moonraker's /machine/reboot and /machine/shutdown on Kiln OS: the agent
# gets "reboot" or "shutdown" and answers "rebooting" / "shutting down"
# before it acts, or refuses (printing, print_state_unknown, starting_up,
# recovery_updating: S68ad5x-update-agent, power_request). 30 s: the
# agent's checks take at most ~10 s, its loop 3 s.
async def machine_power(server, what: str) -> str:
    """Ask the root agent to reboot or shut down the printer; its answer,
    or an error (a refusal is 409 with the agent's reason)"""
    if what == "reboot":
        request, done = AGENT_REBOOT, "rebooting"
    elif what == "shutdown":
        request, done = AGENT_SHUTDOWN, "shutting down"
    else:
        raise bad_parameter(f"Machine action '{what}' not available")
    status = await ask_agent(server, request, f"{what}\n", (done,),
                             timeout=30)
    logging.info(f"kiln_os: {what}: {status}")
    return status


def service_provider(base: type) -> type:
    """The kiln_agent provider class on Moonraker's BaseProvider (passed
    in by machine.py, which imports this module only for this provider)"""

    class KilnAgentProvider(base):  # type: ignore[valid-type,misc]
        async def initialize(self) -> None:
            self._refresh(notify=False)
            pstats = self.server.lookup_component("proc_stats")
            pstats.register_stat_callback(self._update_service_status)

        def _update_service_status(self, sequence: int) -> None:
            if sequence % 2 == 0:   # every other second, as systemd_cli
                self._refresh(notify=True)

        def _refresh(self, notify: bool) -> None:
            for name in SERVICES:
                new = service_state(name)
                if self.available_services.get(name) != new:
                    self.available_services[name] = new
                    if notify:
                        self.server.send_event(
                            "machine:service_state_changed", {name: new})

        async def do_service_action(self, action: str,
                                    service_name: str) -> None:
            await service_action(self.server, action, service_name)
            self._refresh(notify=True)

        # Upstream runs "sudo reboot" / "sudo poweroff" here; on Kiln OS
        # the agent checks first (machine_power)
        async def reboot(self) -> None:
            await machine_power(self.server, "reboot")

        async def shutdown(self) -> None:
            await machine_power(self.server, "shutdown")

        async def extract_service_info(
            self, service_name: str, pid: int,
            properties: Optional[List[str]] = None, raw: bool = False
        ) -> Dict[str, Any]:
            if service_name not in SERVICES:
                return {}
            return {"unit_name": service_name, "is_default": True,
                    "manager": "kiln_agent"}

    return KilnAgentProvider


class Source:
    """The update server (GitHub or Gitea API) and the hand-over to the
    root agent."""

    def __init__(self, server, server_url: str, repo: str,
                 token_file: pathlib.Path) -> None:
        self.server = server
        self.server_url = server_url.rstrip("/")
        self.repo = repo
        self.token_file = token_file
        self.http: HttpClient = server.lookup_component("http_client")
        self.releases_url = f"{self.server_url}/{self.repo}/releases"
        # The two APIs return the same release fields (tag_name, body,
        # prerelease, assets[].name/size/browser_download_url)
        if re.match(r"https?://(www\.)?github\.com$", self.server_url):
            self.api_base = f"https://api.github.com/repos/{self.repo}"
        else:
            self.api_base = f"{self.server_url}/api/v1/repos/{self.repo}"

    def headers(self) -> Dict[str, str]:
        # Re-read each time: the token can be added without a restart
        tok = read_text(self.token_file)
        if tok and tok != "?":
            return {"Authorization": f"token {tok}"}
        return {}

    async def api(self, path: str) -> Any:
        url = f"{self.api_base}/{path}"
        resp = await self.http.get(url, headers=self.headers(),
                                   enable_cache=False, request_timeout=20.)
        resp.raise_for_status()
        return resp.json()

    async def fetch_checked(self, url: str, sums_url: str, name: str,
                            size: int, notify: Callable[..., None]
                            ) -> Tuple[pathlib.Path, str]:
        """Download NAME into WORK_DIR and check it against SHA256SUMS."""
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        for old in WORK_DIR.iterdir():
            if old.name.endswith((".zip", ".tar.gz", ".part",
                                  ".squashfs")):
                old.unlink()
        dest = WORK_DIR / name
        notify(f"Downloading {name} ({max(size, 0) // (1024 * 1024)} MiB)...")
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(
                None, self._download, url, dest, size, loop, notify)
            resp = await self.http.get(sums_url, headers=self.headers(),
                                       enable_cache=False)
            resp.raise_for_status()
        except KilnError:
            raise
        except Exception as e:
            raise KilnError("download_failed", f"Download failed: {e}", 502)
        want = ""
        for line in resp.text.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("*") == name:
                want = parts[0]
        if not want:
            dest.unlink()
            raise KilnError("download_failed", f"{name} not in SHA256SUMS",
                            502)
        notify("Checking the download...")
        have = await loop.run_in_executor(None, sha256_file, dest)
        if have != want:
            dest.unlink()
            raise KilnError(
                "download_failed",
                f"Download damaged (sha256 {have}, expected {want})", 502)
        return dest, want

    def _download(self, url: str, dest: pathlib.Path, size: int,
                  loop: asyncio.AbstractEventLoop,
                  notify: Callable[..., None]) -> None:
        # In a thread: Moonraker's download_file can't send the token
        req = urllib.request.Request(url, headers=self.headers())
        part = dest.with_name(dest.name + ".part")
        last = 0.0
        done = 0
        with urllib.request.urlopen(req, timeout=60) as resp, \
                part.open("wb") as out:
            size = int(resp.headers.get("Content-Length") or size)
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                now = time.monotonic()
                if size > 0 and now - last > 5.:
                    last = now
                    loop.call_soon_threadsafe(
                        notify, f"Downloading: {done * 100 // size}%")
        if size > 0 and done != size:
            part.unlink()
            raise KilnError("download_failed",
                            f"Download incomplete ({done}/{size})", 502)
        part.rename(dest)

    async def hand_over(self, name: str, sha: str, done: Tuple[str, ...],
                        timeout: int = 180) -> str:
        """Ask S68ad5x-update-agent (root) to install WORK_DIR/NAME.
        180 s: what the agent does before it answers (Moonraker's print
        state, up to 10 s; ad5x-update copying and checking the ~80 MB
        zip, about a minute on the printer; a daily package's unpack is
        shorter) three times over. It never waits for a recovery OS write
        (it refuses at once, recovery_updating)."""
        return await ask_agent(self.server, AGENT_REQUEST,
                               f"{name}\n{sha}\n", done, timeout)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# The update manager's key for Kiln OS. Fluidd looks entries up by their
# "name" (hasUpdate, the Update button), so key and name must be the same.
KILN_OS = "Kiln OS"


class KilnDeploy(BaseDeploy):
    """The "Kiln OS" entry: Kiln OS releases (tags vX.Y.Z)."""

    def __init__(self, config: ConfigHelper, src: Source,
                 channel: Callable[[], Any],
                 device: Optional[Tuple[str, str]] = None) -> None:
        super().__init__(config, KILN_OS, KILN_OS)
        self.src = src
        # Another printer's (device_updates): its id and update format;
        # None on the AD5X
        self.device = device
        # The maker and model in the release file names (asset_prefix);
        # None: the old names only
        self.prefix = asset_prefix()
        # async: the update channel ("stable" or "test")
        self.get_channel = channel
        self.channel = DEFAULT_CHANNEL
        local = read_kiln_version()
        self.version = local["VERSION"]
        self.remote_version = "?"
        self.release_url = src.releases_url
        self.zip_url = ""
        self.zip_name = ""
        self.zip_size = -1
        self.sums_url = ""
        self.notes = ""
        self.warnings: List[str] = []
        # the catalog plugins' check (PluginUpdates.check), run after
        # this entry's own
        self.after_refresh: Optional[Callable[[], Any]] = None

    async def initialize(self) -> Dict[str, Any]:
        storage = await super().initialize()
        for key in ("remote_version", "zip_url", "zip_name", "zip_size",
                    "sums_url", "notes", "channel"):
            if key in storage:
                setattr(self, key, storage[key])
        return storage

    def get_persistent_data(self) -> Dict[str, Any]:
        storage = super().get_persistent_data()
        storage.update({
            "remote_version": self.remote_version,
            "zip_url": self.zip_url,
            "zip_name": self.zip_name,
            "zip_size": self.zip_size,
            "sums_url": self.sums_url,
            "notes": self.notes,
            "channel": self.channel,
        })
        return storage

    def forget_release(self) -> None:
        """After a channel change: offer nothing until the next check"""
        self.remote_version = "?"
        self.zip_url = ""
        self.zip_name = ""
        self.zip_size = -1
        self.sums_url = ""
        self.notes = ""
        self._save_state()

    def _has_update(self) -> bool:
        return (self.zip_url != "" and
                version_key(self.remote_version) > version_key(self.version))

    async def refresh(self) -> None:
        self.warnings = []
        try:
            self.channel = await self.get_channel()
            if self.channel == "test":
                # Everything but drafts; the newest Kiln OS version wins
                # (v1.0.0-rc2 < v1.0.0: the final after its candidates)
                rel = pick_release(
                    await self.src.api("releases?limit=50&per_page=50"),
                    "test")
                if rel is None:
                    raise self.server.error("no Kiln OS release found")
            else:
                # "latest": no drafts and no pre-releases (release
                # candidates, the daily packages)
                rel = await self.src.api("releases/latest")
            assert isinstance(rel, dict)
            tag = str(rel.get("tag_name", ""))
            names = self.file_names(tag)
            assets = {a.get("name"): a for a in rel.get("assets", [])}
            # The new name first, then the old one (a release from before
            # the new names, or one that has both)
            zip_name = next((n for n in names if n in assets), names[0])
            wanted = " or ".join(names)
            if self.device is not None and zip_name not in assets \
                    and "SHA256SUMS" in assets:
                # A release from before this printer had update files (or
                # one without its file): nothing to offer, not a failed
                # check (the Neptune 4 Max on the stable channel, 2026-12-14)
                raise NoDeviceFile(
                    f"No Kiln OS update for this printer in release {tag} "
                    f"({self.channel} channel): it has no {wanted}")
            if zip_name not in assets or "SHA256SUMS" not in assets:
                raise self.server.error(
                    f"release {tag} has no {wanted} or SHA256SUMS")
            self.remote_version = tag
            self.zip_name = zip_name
            self.zip_url = assets[zip_name]["browser_download_url"]
            self.zip_size = int(assets[zip_name].get("size", -1))
            self.sums_url = assets["SHA256SUMS"]["browser_download_url"]
            self.notes = str(rel.get("body", ""))[:4000]
            self.release_url = str(rel.get("html_url", self.release_url))
        except NoDeviceFile as e:
            self.warnings.append(str(e))
            self.log_info(str(e))
        except Exception as e:
            msg = f"Update check failed: {e}"
            self.warnings.append(msg)
            self.log_exc(msg, traceback=False)
        self._save_state()
        self.log_info(f"local {self.version}, newest {self.remote_version} "
                      f"({self.channel} channel)")
        if self.after_refresh is not None:
            try:
                await self.after_refresh()
            except Exception:
                logging.exception("kiln_os: plugin list check")

    def file_names(self, tag: str) -> List[str]:
        """The release's update file for this printer, the names to look
        for in order (docs/releasing.md, "File names"): with an asset
        prefix kiln-os-TAG-PREFIX-update.zip (the AD5X) or
        kiln-os-TAG-PREFIX-update.FORMAT (another printer), then the old
        name every release up to v1.3.0-rc5 had: kiln-os-TAG-update.zip,
        kiln-os-TAG-ID-update.FORMAT"""
        if self.device is None:
            ext, old = "zip", f"kiln-os-{tag}-update.zip"
        else:
            did, ext = self.device
            old = f"kiln-os-{tag}-{did}-update.{ext}"
        if self.prefix is None:
            return [old]
        return [f"kiln-os-{tag}-{self.prefix}-update.{ext}", old]

    async def update(self) -> bool:
        if not self._has_update():
            self.notify("Kiln OS is up to date")
            return False
        _, sha = await self.src.fetch_checked(
            self.zip_url, self.sums_url, self.zip_name, self.zip_size,
            self.notify)
        if self.device is not None:
            # The agent's device mode: the device's installer checks it,
            # writes the other slot, and the agent reboots to try it
            self.notify("Writing the update into the other system slot...")
            await self.src.hand_over(self.zip_name, sha, ("rebooting",),
                                     timeout=DEVICE_INSTALL_WAIT)
            self.notify(
                f"Kiln OS {self.remote_version} written. The printer reboots "
                "now and tries it once; it keeps it when Klipper and "
                "Moonraker come up, else it starts the previous version "
                "again (2-5 minutes).", is_complete=True)
            return True
        # The agent stages it for the recovery OS (ad5x-update), reboots
        self.notify("Staging the update for the recovery OS...")
        await self.src.hand_over(self.zip_name, sha, ("rebooting",))
        self.notify(
            f"Kiln OS {self.remote_version} staged. The printer reboots "
            "now, installs it in the recovery OS and starts again (3-6 "
            "minutes).", is_complete=True)
        return True

    def notify(self, msg: str, is_complete: bool = False) -> None:
        self.cmd_helper.notify_update_response(msg, is_complete)

    def get_update_status(self) -> Dict[str, Any]:
        return {
            "name": KILN_OS,
            "configured_type": "kiln_os",
            "version": self.version,
            "remote_version": self.remote_version,
            # Whether an update is offered, by version_key (HelixScreen's
            # Firmware Update page reads it, patch 0117: a plain string
            # compare would offer an older release)
            "has_update": self._has_update(),
            "full_version_string": self.version,
            "remote_url": self.release_url.split("/releases")[0],
            "release_notes": self.notes,
            "channel": self.channel,
            "is_valid": True,
            "debug_enabled": False,
            "info_tags": [],
            "warnings": self.warnings,
            "anomalies": [],
            "kernel": safe_kernel_status(),
        }


class AppUpdates:
    """Daily Klipper/Moonraker packages on the update manager's own
    "klipper"/"moonraker" entries.

    Those entries must stay plain BaseDeploy objects (for Klipper, the
    update manager replaces anything else when Klippy connects), so this
    sets the methods on the instance instead of subclassing."""

    def __init__(self, upd: BaseDeploy, name: str, src: Source) -> None:
        self.upd = upd
        self.name = name
        self.src = src
        self.remote = ""          # newest usable package version
        self.url = ""
        self.sums_url = ""
        self.size = -1
        self.notes = ""
        self.warnings: List[str] = []
        self._base_init = upd.initialize
        self._base_data = upd.get_persistent_data
        upd.initialize = self.initialize            # type: ignore
        upd.get_persistent_data = self.get_persistent_data  # type: ignore
        upd.refresh = self.refresh                  # type: ignore
        upd.update = self.update                    # type: ignore
        upd.get_update_status = self.get_update_status  # type: ignore

    def running(self) -> Tuple[str, bool]:
        root = app_root(self.name)
        ver = read_text(root / APP_SUB[self.name] / ".version")
        return ver, root != pathlib.Path("/usr/lib") / self.name

    async def initialize(self) -> Dict[str, Any]:
        storage = await self._base_init()
        for key in ("remote", "url", "sums_url", "size", "notes"):
            if key in storage:
                setattr(self, key, storage[key])
        return storage

    def get_persistent_data(self) -> Dict[str, Any]:
        storage = self._base_data()
        storage.update({"remote": self.remote, "url": self.url,
                        "sums_url": self.sums_url, "size": self.size,
                        "notes": self.notes})
        return storage

    async def refresh(self) -> None:
        self.warnings = []
        os_key = version_key(read_kiln_version()["VERSION"])
        prefix = f"{self.name}-"
        best: Optional[Dict[str, Any]] = None
        try:
            rels = await self.src.api("releases?limit=50&per_page=50")
            for rel in rels:
                tag = str(rel.get("tag_name", ""))
                if rel.get("draft") or not tag.startswith(prefix + "v"):
                    continue
                m = re.search(r"^os_min:\s*(\S+)", str(rel.get("body", "")),
                              re.M)
                if m is None or version_key(m.group(1)) > os_key:
                    continue    # needs a newer Kiln OS than this one
                ver = tag[len(prefix):]
                if best is None or describe_key(ver) > describe_key(best["v"]):
                    best = {"v": ver, "rel": rel}
            if best is None:
                self.remote = ""
                self.url = ""
            else:
                rel = best["rel"]
                fname = f"{self.name}-{best['v']}.tar.gz"
                assets = {a.get("name"): a for a in rel.get("assets", [])}
                if fname not in assets or "SHA256SUMS" not in assets:
                    raise self.src.server.error(
                        f"{rel.get('tag_name')} has no {fname} or SHA256SUMS")
                self.remote = best["v"]
                self.url = assets[fname]["browser_download_url"]
                self.size = int(assets[fname].get("size", -1))
                self.sums_url = assets["SHA256SUMS"]["browser_download_url"]
                self.notes = str(rel.get("body", ""))[:4000]
        except Exception as e:
            msg = f"Update check failed: {e}"
            self.warnings.append(msg)
            self.upd.log_exc(msg, traceback=False)
        self.upd._save_state()

    def _has_update(self) -> bool:
        return (self.url != "" and
                describe_key(self.remote) > describe_key(self.running()[0]))

    async def update(self) -> bool:
        notify = self.upd.cmd_helper.notify_update_response
        if not self._has_update():
            notify(f"{self.name} is up to date")
            return False
        fname = f"{self.name}-{self.remote}.tar.gz"
        _, sha = await self.src.fetch_checked(
            self.url, self.sums_url, fname, self.size, notify)
        notify(f"Installing {self.name} {self.remote} and restarting it...")
        status = await self.src.hand_over(fname, sha, ("restart",))
        if self.name == "klipper":
            notify(f"Klipper {self.remote} installed and restarted",
                   is_complete=True)
        else:
            # The agent restarts Moonraker now: this connection ends
            notify(f"Moonraker {self.remote} installed; Moonraker "
                   "restarts now", is_complete=True)
        logging.info(f"kiln_os: {self.name} {self.remote}: {status}")
        return True

    def get_update_status(self) -> Dict[str, Any]:
        ver, from_pkg = self.running()
        remote = self.remote if self._has_update() else ver
        where = "daily package" if from_pkg else "part of Kiln OS"
        return {
            "name": self.name,
            "configured_type": "kiln_app",
            "version": short_describe(ver),
            "remote_version": short_describe(remote),
            "full_version_string": f"{ver} ({where})",
            "remote_url": self.src.releases_url.split("/releases")[0],
            "release_notes": self.notes,
            "channel": "dev",
            "is_valid": True,
            "debug_enabled": False,
            "info_tags": [],
            "warnings": self.warnings,
            "anomalies": [],
        }



# Kiln OS's catalog plugins in the update manager (plugin API 1.17,
# docs/plugins.md "Plugin list updates"): one entry per installed plugin
# the catalog pins (Kiln's own installed before they were pinned too), so
# Fluidd, Mainsail and HelixScreen's Firmware Update page list them.
#   refresh: UPDATE_PLUGIN_CATALOG (the signed plugin list, at most once a
#            minute for all entries; the Kiln OS entry's refresh runs it
#            too, so a newly installed plugin gets its entry), then the
#            entries from printer.ad5x_plugins
#   update:  UPDATE_PLUGIN NAME=..., waiting for its job (Klipper may
#            restart meanwhile); it refuses itself during a print
# The entries also follow Klipper's start and the plugin jobs' result
# lines (an Update tapped on the touch screen).
PLUGIN_TYPE = "kiln_plugin"
PLUGIN_CHECK_MIN_AGE = 60.
# the check fetches twice (two GETs of up to 30 s each) when the list's
# signature doesn't match at first (ad5x_plugins.fetch_catalog)
PLUGIN_CHECK_TIMEOUT = 180.
PLUGIN_UPDATE_TIMEOUT = 1200.
PLUGIN_POLL = 1.
# "// check catalog: ...", "// update webslicer: ...", "// root update x: "
PLUGIN_JOB_LINE = re.compile(
    r"^(?://\s*)?(?:check catalog|(?:root )?(?:install|update|remove|"
    r"uninstall) [a-z0-9_-]+): ")
# Klipper's refusal while a plugin list check runs (ad5x_plugins
# _start_job)
PLUGIN_CHECK_BUSY = "Busy: check catalog"
# Entries that are never a plugin's
RESERVED_ENTRIES = ("klipper", "moonraker", "system", KILN_OS) + WEBUIS


def serial_date(serial: Any) -> int:
    """The plugin list serial's day (YYYYMMDDNN, catalog_publish.py) as
    Unix time at 00:00 UTC; 0 when it isn't one"""
    text = str(serial)
    if not re.fullmatch(r"\d{10}", text):
        return 0
    try:
        day = datetime.datetime.strptime(text[:8], "%Y%m%d")
    except ValueError:
        return 0
    return int(day.replace(tzinfo=datetime.timezone.utc).timestamp())


def same_url(a: Any, b: Any) -> bool:
    """Two git URLs naming the same repository (case, .git, a slash)"""
    def norm(u: Any) -> str:
        u = str(u or "").strip().lower().rstrip("/")
        return u[:-4] if u.endswith(".git") else u
    return bool(norm(a)) and norm(a) == norm(b)


def plugin_rows(st: Any) -> Dict[str, Dict[str, Any]]:
    """name -> row for every installed (git) plugin the catalog pins in
    printer.ad5x_plugins ST: pinned installs, and Kiln's own installed
    from the catalog's repository before they were pinned (UPDATE_PLUGIN
    pins them). Community plugins installed by hand have no row."""
    rows: Dict[str, Dict[str, Any]] = {}
    if not isinstance(st, dict):
        return rows
    avail = st.get("available")
    cat = st.get("catalog")
    if not isinstance(avail, dict) or not isinstance(cat, dict):
        return rows
    for name, info in sorted(avail.items()):
        entry = cat.get(name)
        if not isinstance(info, dict) or info.get("source") != "user" \
                or not isinstance(entry, dict):
            continue
        want = str(entry.get("commit") or "")
        pinned = bool(info.get("pinned"))
        if not want or (not pinned and (
                entry.get("community")
                or not same_url(info.get("url"), entry.get("url")))):
            continue
        head = str(info.get("commit") or "")
        rows[name] = {
            "title": str(entry.get("title") or name),
            "author": str(entry.get("author") or ""),
            "url": str(entry.get("url") or ""),
            "commit": head,
            "catalog_commit": want,
            "pinned": pinned,
            "has_update": bool(head) and head != want,
        }
    return rows


class PluginUpdates:
    """The catalog plugins' update entries (PluginDeploy) and the plugin
    list check they share"""

    def __init__(self, server: Any, um: Any, config: Any) -> None:
        self.server = server
        self.um = um
        self.config = config
        self.entries: Dict[str, PluginDeploy] = {}
        # a plugin's own [update_manager] entry of the same name (an
        # install from before it was pinned), back when its row goes
        self.parked: Dict[str, Any] = {}
        self.rows: Dict[str, Dict[str, Any]] = {}
        self.catalog_info: Dict[str, Any] = {}
        self.last_check = 0.
        self.check_error = ""
        self.check_result = ""
        self.check_task: Optional[asyncio.Future] = None
        self.load_task: Optional[asyncio.Future] = None
        self.load_again = False

    def klippy(self) -> Any:
        return self.server.lookup_component("klippy_apis", None)

    async def query(self) -> Optional[Dict[str, Any]]:
        """printer.ad5x_plugins, or printer.kiln_plugins on a printer
        whose config has only Kiln's name (docs/devices.md, "Kiln
        names"); None when Klipper doesn't answer"""
        kapis = self.klippy()
        if kapis is None:
            return None
        for name in ("ad5x_plugins", "kiln_plugins"):
            try:
                res = await kapis.query_objects({name: [
                    "available", "catalog", "catalog_info", "job"]}, None)
            except Exception:
                return None
            if not isinstance(res, dict):
                return None
            if isinstance(res.get(name), dict):
                return res[name]
        return None

    async def load(self) -> bool:
        """The rows and entries from Klipper's status now"""
        st = await self.query()
        if st is None:
            return False
        info = st.get("catalog_info")
        self.catalog_info = info if isinstance(info, dict) else {}
        rows = plugin_rows(st)
        changed = rows != self.rows
        self.rows = rows
        if await self.sync() or changed:
            helper = getattr(BaseDeploy, "cmd_helper", None)
            try:
                if helper is not None:
                    helper.notify_update_refreshed()
            except Exception:
                logging.exception("kiln_os: plugin update entries")
        return True

    def _updating(self, name: str) -> bool:
        helper = getattr(BaseDeploy, "cmd_helper", None)
        try:
            return bool(helper is not None and helper.is_app_updating(name))
        except Exception:
            return False

    async def sync(self) -> bool:
        """An entry for every row and none for a plugin without one (not
        while it updates). Whether an entry came or went."""
        um = self.um
        changed = False
        for name in list(self.entries):
            if name in self.rows or self._updating(name):
                continue
            if um.updaters.get(name) is self.entries[name]:
                del um.updaters[name]
            del self.entries[name]
            if name in self.parked:
                um.updaters[name] = self.parked.pop(name)
            changed = True
            logging.info(f"kiln_os: plugin update entry {name} removed")
        for name in self.rows:
            if name in self.entries or name in RESERVED_ENTRIES:
                continue
            upd = PluginDeploy(self.config, name, self)
            try:
                await upd.initialize()
            except Exception:
                logging.exception(f"kiln_os: plugin update entry {name}")
                continue
            old = um.updaters.get(name)
            if old is not None:
                self.parked[name] = old
            um.updaters[name] = upd
            self.entries[name] = upd
            changed = True
            logging.info(f"kiln_os: plugin update entry {name}")
        return changed

    def request_load(self) -> None:
        """load() in the background; one at a time, once more when asked
        while one runs"""
        if self.load_task is not None and not self.load_task.done():
            self.load_again = True
            return
        self.load_task = asyncio.ensure_future(self._load_loop())

    async def _load_loop(self) -> None:
        while True:
            self.load_again = False
            try:
                await self.load()
            except Exception:
                logging.exception("kiln_os: plugin update entries")
            if not self.load_again:
                return

    async def on_klippy_ready(self) -> None:
        self.request_load()

    async def on_gcode_response(self, line: str) -> None:
        if isinstance(line, str) and PLUGIN_JOB_LINE.match(line):
            self.request_load()

    async def wait_job(self, name: str, actions: Tuple[str, ...],
                       timeout: float) -> Optional[Dict[str, Any]]:
        """The plugin job NAME's result (done or failed) after the command
        that started it; None after TIMEOUT. Klipper not answering (a
        restart) is waited out."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            await asyncio.sleep(PLUGIN_POLL)
            st = await self.query()
            job = st.get("job") if st else None
            if isinstance(job, dict) and job.get("name") == name \
                    and job.get("action") in actions \
                    and job.get("state") in ("done", "failed"):
                return job
        return None

    async def check(self, force: bool = False) -> None:
        """The plugin list check (UPDATE_PLUGIN_CATALOG), shared by every
        entry: one at a time, at most once a minute unless FORCE"""
        if self.check_task is not None and not self.check_task.done():
            await asyncio.shield(self.check_task)
            return
        if not force and time.time() < self.last_check + \
                PLUGIN_CHECK_MIN_AGE:
            return
        self.check_task = asyncio.ensure_future(self._check())
        await asyncio.shield(self.check_task)

    async def _check(self) -> None:
        self.last_check = time.time()
        self.check_error = ""
        kapis = self.klippy()
        if kapis is None:
            self.check_error = "Plugin list check: Klipper isn't connected"
            return
        started = True
        try:
            await kapis.run_gcode("UPDATE_PLUGIN_CATALOG")
        except Exception as e:
            # a check already running (UPDATE_PLUGIN_CATALOG from a macro
            # or the touch screen): its result is this one's
            started = PLUGIN_CHECK_BUSY in str(e)
            if not started:
                self.check_error = f"Plugin list check: {e}"
        if started:
            job = await self.wait_job("catalog", ("check",),
                                      PLUGIN_CHECK_TIMEOUT)
            if job is None:
                self.check_error = "Plugin list check: no answer from Klipper"
            elif job["state"] == "failed":
                self.check_error = \
                    f"Plugin list check failed: {job.get('message', '')}"
            else:
                self.check_result = str(job.get("message", ""))
        if self.check_error:
            logging.info(f"kiln_os: {self.check_error}")
        await self.load()


class PluginDeploy(BaseDeploy):
    """One catalog plugin's update entry"""

    def __init__(self, config: Any, name: str, owner: PluginUpdates) -> None:
        super().__init__(config, name, "Plugin")
        self.owner = owner

    def row(self) -> Dict[str, Any]:
        return self.owner.rows.get(self.name, {})

    async def refresh(self) -> None:
        await self.owner.check()
        self._save_state()

    def notify(self, msg: str, is_complete: bool = False) -> None:
        self.cmd_helper.notify_update_response(msg, is_complete)

    async def update(self) -> bool:
        row = self.row()
        title = row.get("title", self.name)
        if not row.get("has_update"):
            self.notify(f"{title} is up to date")
            return False
        kapis = self.owner.klippy()
        if kapis is None:
            raise self.server.error("Klipper isn't connected")
        self.notify(f"Updating {title} to {row['catalog_commit'][:7]}...")
        # Klipper's refusal (printing, another job) is the error
        await kapis.run_gcode(f"UPDATE_PLUGIN NAME={self.name}")
        job = await self.owner.wait_job(self.name, ("update", "root update"),
                                        PLUGIN_UPDATE_TIMEOUT)
        await self.owner.load()
        if job is None:
            raise self.server.error(f"{title}: no result from Klipper")
        if job["state"] == "failed":
            raise self.server.error(f"{title}: {job.get('message', '')}")
        self.notify(f"{title}: {job.get('message', '')}", is_complete=True)
        return True

    def commits_behind(self) -> List[Dict[str, Any]]:
        """The update as one "commit" in the git entries' shape: Fluidd
        offers Update by commits_behind_count and the hashes, not
        has_update (Mainsail 2.19 doesn't list kiln_plugin entries)"""
        row = self.row()
        if not row.get("has_update"):
            return []
        info = self.owner.catalog_info
        serial = info.get("serial", 0)
        want = str(row.get("catalog_commit", ""))
        title = row.get("title", self.name)
        return [{
            "sha": want,
            "author": row.get("author") or "Kiln OS plugin list",
            "date": str(serial_date(serial) or int(self.owner.last_check)),
            "subject": f"Plugin list {serial}: {title} {want[:7]}",
            "message": "",
            "tag": None,
        }]

    def get_update_status(self) -> Dict[str, Any]:
        row = self.row()
        commit = str(row.get("commit", ""))
        head = commit[:7] or "?"
        want = str(row.get("catalog_commit", ""))[:7]
        has = bool(row.get("has_update"))
        behind = self.commits_behind()
        return {
            "name": self.name,
            "configured_type": PLUGIN_TYPE,
            "version": head,
            # the same as version when there is nothing to update to
            "remote_version": want if has else head,
            "has_update": has,
            # what Fluidd reads for Update (commits_behind_count and the
            # hashes); HelixScreen: commits_behind_count, the same answer
            "current_hash": commit,
            "remote_hash": str(row.get("catalog_commit", "")) if has
            else commit,
            "commits_behind_count": len(behind),
            "commits_behind": behind,
            "full_version_string": head,
            "title": row.get("title", self.name),
            "pinned": bool(row.get("pinned")),
            "remote_url": row.get("url", ""),
            "release_notes": "",
            # the plugin list: image or download, its serial
            "catalog": dict(self.owner.catalog_info),
            "is_valid": True,
            "debug_enabled": False,
            "info_tags": [],
            "warnings": [self.owner.check_error] if self.owner.check_error
            else [],
            "anomalies": [],
        }

class KilnOS:
    def __init__(self, config: ConfigHelper) -> None:
        self.server = config.get_server()
        self.updates = False
        self.server.register_endpoint(
            "/machine/kiln_os/info", RequestType.GET, self._handle_info)
        self.server.register_endpoint(
            "/machine/kiln_os/kernel", RequestType.GET, self._handle_kernel)
        self.server.register_endpoint(
            "/machine/kiln_os/kernel_retry", RequestType.POST,
            self._handle_kernel_retry)
        self.server.register_endpoint(
            "/machine/kiln_os/boot_recovery", RequestType.POST,
            self._handle_boot_recovery)
        self.server.register_endpoint(
            "/machine/kiln_os/return_stock", RequestType.POST,
            self._handle_return_stock)
        self.server.register_endpoint(
            "/machine/kiln_os/channel", RequestType.POST,
            self._handle_channel)
        # GET and POST: JSON-RPC machine.kiln_os.get_memory and
        # machine.kiln_os.post_memory (Moonraker's names for an endpoint
        # with two request types)
        self.server.register_endpoint(
            "/machine/kiln_os/memory", RequestType.GET | RequestType.POST,
            self._handle_memory)
        self.server.register_endpoint(
            "/machine/kiln_os/memory_notice_seen", RequestType.POST,
            self._handle_memory_notice_seen)
        # JSON-RPC machine.kiln_os.get_ifs_firmware and post_ifs_firmware
        self.server.register_endpoint(
            "/machine/kiln_os/ifs_firmware",
            RequestType.GET | RequestType.POST, self._handle_ifs_firmware)
        # JSON-RPC machine.kiln_os.get_webui and post_webui
        self.server.register_endpoint(
            "/machine/kiln_os/webui", RequestType.GET | RequestType.POST,
            self._handle_webui)
        # JSON-RPC machine.kiln_os.get_kiln_host and post_kiln_host
        self.server.register_endpoint(
            "/machine/kiln_os/kiln_host",
            RequestType.GET | RequestType.POST, self._handle_kiln_host)
        # KILN_MEMORY_MODE, KILN_WEBUI, KILN_HOST_ON/OFF (macros/system.cfg)
        self.server.register_remote_method(REMOTE_MEMORY,
                                           self._remote_memory_mode)
        self.server.register_remote_method(REMOTE_WEBUI,
                                           self._remote_webui)
        self.server.register_remote_method(REMOTE_KILN_HOST,
                                           self._remote_kiln_host)
        # Each print's history entry: the Klipper host it started on
        self.klipper_host: Optional[str] = None
        self._register_history_host()
        # A connection of the web interface that isn't chosen is closed
        self.server.register_event_handler(
            "websockets:client_identified", self._on_client_identified)
        # Fluidd's and Mainsail's dismiss of the notice's announcement
        self.server.register_event_handler(
            "announcements:dismissed", self._on_announcement_dismissed)
        self.notice_lock = asyncio.Lock()
        # The device notes announced so far (None: not read yet)
        self.device_notes: Optional[Dict[str, Tuple[str, str]]] = None
        self.deploy: Optional[KilnDeploy] = None
        self.plugin_updates: Optional[PluginUpdates] = None
        # The web interfaces' update entries (update_manager's updaters
        # dict) and the ones parked while their UI isn't served
        self.um: Any = None
        self.webui_parked: Dict[str, Any] = {}
        self.webui_lock = asyncio.Lock()
        self.webui_tasks: set = set()
        self.webui_closing: set = set()
        self.webui_sync_task: Optional[asyncio.Future] = None
        self.webui_sync_again = False
        self.db = self.server.lookup_component("database", None)
        if self.db is not None:
            try:
                # Protected: clients can read it, only the endpoint writes
                self.db.register_local_namespace(DB_NAMESPACE)
            except Exception:
                logging.exception("kiln_os: database namespace")
        fm = self.server.lookup_component("file_manager", None)
        cfg_dir = fm.get_directory("config") if fm is not None else ""
        logging.info(f"kiln_os: plugin folder: {link_plugins(cfg_dir)}")
        # Browsable through the link, but left out of server.files.list
        # (Moonraker patch 0008): that list runs on the event loop at
        # ~14 ms per file on the AD5X, and Mainsail and Fluidd ask for the
        # config root at each page load (PR #70: ~2200 plugin files blocked
        # Moonraker for a minute). Registered whether or not the link is
        # ours: it only matters where the plugin folder is reached
        if fm is not None and hasattr(fm, "add_unlisted_path"):
            try:
                fm.add_unlisted_path(PLUGINS_DIR)
            except Exception:
                logging.exception("kiln_os: plugin folder unlisted")
        st = safe_kernel_status()
        # Its fix, kernel_retry, is the AD5X's only
        notice = kernel_notice(st) if is_ad5x() else ""
        if notice:
            self.server.add_warning(notice, KERNEL_WARNING)
        logging.info(f"kiln_os: kernel {st.get('running', '?')}, ours "
                     f"{st.get('ours') or 'none'}, "
                     f"failed {st.get('failed') or 'no'}")
        server_url = config.get("server")
        repo = config.get("repo")
        token_file = pathlib.Path(
            config.get("token_file", "/data/ad5x/kiln-os.token"))
        um = self.server.load_component(config, "update_manager", None)
        if um is None:
            self.server.add_warning(
                "[kiln_os]: needs [update_manager]; Kiln OS updates off")
            return
        # Before update_manager's own init: it initializes (and later
        # refreshes) only the entries left in its dict
        self.um = um
        try:
            self._webui_swap()
        except Exception:
            logging.exception("kiln_os: web interface update entries")
        cfg = um.app_config.read_supplemental_dict({"kiln_os": {}})
        self.plugin_updates = PluginUpdates(self.server, um, cfg)
        self.server.register_event_handler(
            "server:klippy_ready", self.plugin_updates.on_klippy_ready)
        self.server.register_event_handler(
            "server:gcode_response", self.plugin_updates.on_gcode_response)
        if not is_ad5x():
            # The daily packages are the AD5X's: Klipper's and Moonraker's
            # entries stay upstream's plain ones (nothing to update).
            # Kiln OS itself only where the device's image installs it and
            # its owner turned it on (device_updates); else no entry.
            # Plugins and web interfaces as above.
            dev = device_updates()
            if dev is None:
                logging.info("kiln_os: no Kiln OS updates on this printer "
                             f"({read_codename()})")
                return
            src = Source(self.server, server_url, repo, token_file)
            self.deploy = KilnDeploy(cfg, src, self.get_channel, dev)
            um.updaters[KILN_OS] = self.deploy
            self.deploy.after_refresh = self.plugin_updates.check
            self.updates = True
            self.apps = []
            logging.info(f"kiln_os: {dev[0]} updates "
                         f"({' or '.join(self.deploy.file_names('VERSION'))})"
                         f" from {server_url}/{repo}")
            return
        src = Source(self.server, server_url, repo, token_file)
        self.deploy = KilnDeploy(cfg, src, self.get_channel)
        um.updaters[KILN_OS] = self.deploy
        self.deploy.after_refresh = self.plugin_updates.check
        self.updates = True
        self.apps = []
        for name in ("klipper", "moonraker"):
            upd = um.updaters.get(name)
            if upd is not None and type(upd) is BaseDeploy:
                self.apps.append(AppUpdates(upd, name, src))
        logging.info(f"kiln_os: updates from {server_url}/{repo}")

    async def get_channel(self) -> str:
        """The update channel; "stable" when unset or unreadable"""
        if self.db is None:
            return DEFAULT_CHANNEL
        try:
            ch = await self.db.get_item(DB_NAMESPACE, DB_CHANNEL_KEY,
                                        DEFAULT_CHANNEL)
        except Exception:
            logging.exception("kiln_os: reading the update channel")
            return DEFAULT_CHANNEL
        return ch if ch in CHANNELS else DEFAULT_CHANNEL

    async def _handle_channel(self, web_request: WebRequest
                              ) -> Dict[str, Any]:
        # Kiln OS updates are the AD5X's only
        not_on_this_printer("updates")
        ch = web_request.get_str("channel", None)
        if ch is None:
            raise bad_parameter("No channel given (stable or test)")
        ch = str(ch).strip().lower()
        if ch not in CHANNELS:
            raise bad_parameter(
                f"Unknown update channel '{ch}' (stable or test)")
        if self.db is None:
            raise KilnError("database_unavailable",
                            "Moonraker's database is not available", 503)
        old = await self.get_channel()
        await self.db.insert_item(DB_NAMESPACE, DB_CHANNEL_KEY, ch)
        if ch != old and self.deploy is not None:
            # What the old channel offered is not offered on this one
            self.deploy.channel = ch
            self.deploy.forget_release()
        logging.info(f"kiln_os: update channel {old} -> {ch}")
        return {"channel": ch, "previous": old}

    async def _handle_info(self, web_request: WebRequest) -> Dict[str, Any]:
        # The reply is the object itself (Moonraker adds one "result")
        ad5x = is_ad5x()
        features = list(FEATURES)
        if self.updates:
            features.append("updates")
        if self.server.lookup_component("kiln_lanes", None) is not None:
            features.append("lane_data")
        if read_memory_conf().get("HW_MEM_MIB") == "512":
            features.append("memory_mode")
        features = [f for f in features if feature_offered(f)]
        dev = read_device()
        info = {
            "os_version": read_kiln_version()["VERSION"],
            "api_version": read_api_version(),
            "kernel": os.uname().release,
            "features": features,
            "update_channel": await self.get_channel(),
            # The device and its hardware features (docs/devices.md)
            # API 1.22: compatible, pending and feature_params
            "device": {k: dev[k] for k in ("id", "codename", "name",
                                           "status", "features",
                                           "compatible", "pending",
                                           "feature_params")},
        }
        if not ad5x:
            # The Creator 5's model and extras (kiln-model); the AD5X's
            # answer stays as it was
            model = read_model()
            if model is not None:
                info["model"] = model
        return info

    def _kernel_status(self) -> Dict[str, Any]:
        """The kernel status, or a 500 when the records can't be read (the
        update status keeps {"error": ...} instead: safe_kernel_status)"""
        st = safe_kernel_status()
        if "error" in st:
            raise KilnError("kernel_records_unreadable",
                            f"Can't read the kernel records: {st['error']}",
                            500)
        return st

    async def _handle_kernel(self, web_request: WebRequest) -> Dict[str, Any]:
        return self._kernel_status()

    async def _handle_kernel_retry(self, web_request: WebRequest
                                   ) -> Dict[str, Any]:
        # The AD5X's only: the fallback is to its stock kernel
        not_on_this_printer("kernel_retry")
        st = self._kernel_status()
        if not st["ours"]:
            raise KilnError("no_own_kernel",
                            "This image has no kernel of its own", 409)
        if not st["stock"] and not st["failed"] \
                and not st["mainline_failed"]:
            raise KilnError("nothing_to_retry",
                            "Kiln's kernel is running: nothing to retry", 409)
        # The agent refuses while printing, runs "ad5x-kernel retry" and
        # reboots
        await ask_agent(self.server, AGENT_KERNEL_RETRY, "retry\n",
                        ("rebooting",), timeout=30)
        self.server.remove_warning(KERNEL_WARNING)
        return dict(REBOOTING)

    async def _handle_boot_recovery(self, web_request: WebRequest
                                    ) -> Dict[str, Any]:
        # The agent refuses while printing or starting up, or without the
        # recovery OS in slot A; otherwise points the boot flag at it and
        # reboots. Where the device has a recovery to boot into
        # (FEATURE_NEEDS: os.boot_recovery): the AD5X, and another
        # printer whose image has /usr/lib/kiln/device/boot-recovery,
        # which the agent's device mode runs (the Neptune 4 Max: its
        # recovery once, the boot after it is Kiln OS again)
        not_on_this_printer("boot_recovery")
        await ask_agent(self.server, AGENT_BOOT_RECOVERY, "boot-recovery\n",
                        ("rebooting",), timeout=30)
        return dict(REBOOTING)

    async def _handle_return_stock(self, web_request: WebRequest
                                   ) -> Dict[str, Any]:
        # As boot_recovery, and the recovery OS opens Return to Flashforge
        # firmware (it writes nothing before a tap there). The AD5X's only
        not_on_this_printer("return_stock")
        await ask_agent(self.server, AGENT_RETURN_STOCK, "return-stock\n",
                        ("rebooting",), timeout=30)
        return dict(REBOOTING)

    # Extended memory mode (docs/memory.md)

    async def component_init(self) -> None:
        # After the announcements component's own init (a core component,
        # set up before the others): its entries are loaded by then
        await self._sync_memory_notice()
        if DEVICE_NOTES_MARKER.exists():
            await self._poll_device_notes()

    # Device notes (DEVICE_NOTES above)

    async def _poll_device_notes(self) -> None:
        try:
            await self._sync_device_notes()
        except Exception:
            logging.exception("kiln_os: device notes")
        asyncio.get_running_loop().call_later(
            DEVICE_NOTES_POLL,
            lambda: asyncio.ensure_future(self._poll_device_notes()))

    async def _sync_device_notes(self) -> None:
        ann = self.server.lookup_component("announcements", None)
        if ann is None:
            return
        want = read_device_notes()
        if want == self.device_notes:
            return
        entries = await ann.get_announcements(include_dismissed=True)
        have = set()
        for e in entries:
            if not isinstance(e, dict) \
                    or e.get("feed") != DEVICE_NOTES_FEED:
                continue
            title = e.get("title")
            if title in want and title not in have \
                    and e.get("description") == want[title][0]:
                # There already (dismissed or not): kept as it is
                have.add(title)
            else:
                await self._drop_notice(ann, e, False)
        for title, (text, url) in want.items():
            if title not in have:
                ann.add_internal_announcement(title, text, url, "high",
                                              DEVICE_NOTES_FEED)
                logging.info(f"kiln_os: device note announced: {title}")
        self.device_notes = want

    async def notice_seen(self) -> bool:
        if self.db is None:
            return False
        try:
            return bool(await self.db.get_item(DB_NAMESPACE, DB_NOTICE_KEY,
                                               False))
        except Exception:
            logging.exception("kiln_os: reading memory_notice_seen")
            return False

    async def memory_status(self) -> Dict[str, Any]:
        return memory_status(await self.notice_seen())

    async def _store_notice_seen(self) -> None:
        if self.db is None:
            raise KilnError("database_unavailable",
                            "Moonraker's database is not available", 503)
        await self.db.insert_item(DB_NAMESPACE, DB_NOTICE_KEY, True)

    async def set_memory_mode(self, enable: bool) -> Dict[str, Any]:
        """The switch through the agent ("ad5x-memory extended on|off");
        allowed while printing (only a file changes, the next start uses
        it). The owner has found the setting: the notice counts as seen."""
        st = await self.memory_status()
        if not st["available"]:
            hw = st["hw_mem_mib"]
            if hw == 512:
                raise KilnError("not_available", "Extended memory is not "
                                "available on this printer", 409)
            raise KilnError(
                "not_available", "Extended memory needs 512 MiB of memory; "
                + (f"this printer has {hw} MiB" if hw
                   else "this printer's memory size is unknown"), 409)
        mode = "on" if enable else "off"
        status = await ask_agent(self.server, AGENT_MEMORY, f"{mode}\n",
                                 ("done",), timeout=30)
        logging.info(f"kiln_os: extended memory {mode}: {status}")
        if self.db is not None:
            try:
                await self._store_notice_seen()
            except Exception:
                logging.exception("kiln_os: storing memory_notice_seen")
        await self._sync_memory_notice()
        return await self.memory_status()

    async def _handle_memory(self, web_request: WebRequest
                             ) -> Dict[str, Any]:
        if web_request.get_request_type() == RequestType.POST:
            return await self.set_memory_mode(
                parse_enable(web_request.get_str("enable", None)))
        return await self.memory_status()

    async def _handle_memory_notice_seen(self, web_request: WebRequest
                                         ) -> Dict[str, Any]:
        await self._store_notice_seen()
        await self._sync_memory_notice()
        return await self.memory_status()

    async def _remote_memory_mode(self, enable: Any = None) -> None:
        """KILN_MEMORY_MODE [ENABLE=0|1]: the mode, or switch it; the
        answer in the G-code console (Klipper doesn't wait for it)"""
        try:
            if enable is None:
                st = await self.memory_status()
            else:
                st = await self.set_memory_mode(parse_enable(enable))
            lines = [f"// {line}" for line in memory_report(st)]
        except Exception as e:
            if not isinstance(e, KilnError):
                logging.exception("kiln_os: KILN_MEMORY_MODE")
            lines = [f"!! KILN_MEMORY_MODE: {e}"]
        for line in lines:
            self.server.send_event("server:gcode_response", line)

    # The IFS firmware switch (docs/ad5x/mcu-flashing.md)

    async def _ifs_version(self) -> Optional[str]:
        """Klipper's printer.ifs.version; None when Klipper doesn't answer
        or has no ifs object (a plugin drives the IFS)"""
        kapis = self.server.lookup_component("klippy_apis", None)
        if kapis is None:
            return None
        try:
            res = await kapis.query_objects({"ifs": ["version"]}, None)
        except Exception:
            return None
        if not isinstance(res, dict) or not isinstance(res.get("ifs"), dict):
            return None
        ver = res["ifs"].get("version")
        return ver if isinstance(ver, str) and ver else None

    async def ifs_firmware_status(self) -> Dict[str, Any]:
        return ifs_firmware_status(await self._ifs_version())

    async def switch_ifs_firmware(self, target: str) -> Dict[str, Any]:
        """Ask the agent to switch the IFS to TARGET. It checks again
        (print state, idle_timeout, opt-in, a running switch), answers at
        once and switches in the background; the reply is the GET object
        with state running. The AD5X's only."""
        not_on_this_printer("ifs_firmware")
        if target not in IFS_TARGETS:
            raise bad_parameter(
                "No target given (stock or klipper)" if not target
                else f"target must be stock or klipper, not '{target}'")
        st = ifs_firmware_status()
        if st["state"] == "running":
            raise KilnError("ifs_switching",
                            "The IFS firmware is being switched, try again "
                            "in a few minutes", 409)
        if target == "klipper" and not st["enabled"]:
            raise KilnError(
                "not_enabled", "The IFS firmware switch is off (the owner "
                f"turns it on over SSH: touch {IFS_OPTIN})", 409)
        if target == "klipper" and not IFS_IMAGE.is_file():
            raise KilnError("not_available", "This image has no Klipper "
                            "firmware for the IFS", 409)
        status = await ask_agent(self.server, AGENT_IFS, f"{target}\n",
                                 ("done",), timeout=30)
        logging.info(f"kiln_os: IFS firmware {target}: {status}")
        return await self.ifs_firmware_status()

    async def _handle_ifs_firmware(self, web_request: WebRequest
                                   ) -> Dict[str, Any]:
        if web_request.get_request_type() == RequestType.POST:
            target = web_request.get_str("target", None)
            return await self.switch_ifs_firmware(
                str(target).strip().lower() if target is not None else "")
        return await self.ifs_firmware_status()

    # The Rust Klipper host (docs/kiln-host.md)

    async def _print_state(self) -> Optional[str]:
        """Klipper's print_stats.state; None when Klipper doesn't answer"""
        kapis = self.server.lookup_component("klippy_apis", None)
        if kapis is None:
            return None
        try:
            res = await kapis.query_objects({"print_stats": ["state"]}, None)
        except Exception:
            return None
        if not isinstance(res, dict) or \
                not isinstance(res.get("print_stats"), dict):
            return None
        st = res["print_stats"].get("state")
        return st if isinstance(st, str) else None

    def _update_running(self) -> bool:
        """The update manager runs an update (Kiln OS, a package, a web
        interface, ...)"""
        helper = getattr(self.um, "cmd_helper", None)
        try:
            return bool(helper is not None and helper.is_update_busy())
        except Exception:
            logging.exception("kiln_os: update manager state")
            return False

    async def set_kiln_host(self, enable: bool) -> Dict[str, Any]:
        """The kiln-host switch through the agent ("on": the switch file,
        "off": renamed to .off, or an empty .off: the owner's off, which
        beats the device's default; then Klipper restarts). Nothing is asked
        when the switch and the running host already are what is asked for.
        "on" with the switch on but Klipper on Python klippy restarts
        Klipper (the choice is made again). The reply is the GET object
        with "changed" and the agent's "message"."""
        st = kiln_host_status()
        want = "kiln-host" if enable else "klippy"
        if st["enabled"] == enable and st["host"] == want \
                and not st["restart_needed"]:
            return dict(st, changed=False, message=None)
        if self._update_running():
            raise KilnError("update_running", "An update is running, try "
                            "again when it has finished", 409)
        if ifs_firmware_status()["state"] == "running":
            raise KilnError("ifs_switching",
                            "The IFS firmware is being switched, try again "
                            "in a few minutes", 409)
        if await self._print_state() in ("printing", "paused"):
            raise KilnError("printing", "A print is running", 409)
        mode = "on" if enable else "off"
        status = await ask_agent(self.server, AGENT_KILN_HOST, f"{mode}\n",
                                 ("done",), timeout=30)
        logging.info(f"kiln_os: kiln-host {mode}: {status}")
        return dict(kiln_host_status(), changed=True,
                    message=status.partition(":")[2].strip() or None)

    async def _handle_kiln_host(self, web_request: WebRequest
                                ) -> Dict[str, Any]:
        if web_request.get_request_type() == RequestType.POST:
            return await self.set_kiln_host(
                parse_enable(web_request.get_str("enable", None)))
        return kiln_host_status()

    def _register_history_host(self) -> None:
        """The history field klipper_host, and the handlers that keep the
        running host known (Klipper's host is chosen at its start only)"""
        history = self.server.lookup_component("history", None)
        if history is None:
            return
        try:
            from ..common import HistoryFieldData
            history.register_auxiliary_field(HistoryFieldData(
                HISTORY_HOST_FIELD, "kiln_os", "Klipper host", "basic",
                reset_callback=self.history_host))
        except Exception:
            logging.exception("kiln_os: history field klipper_host")
            return
        self.server.register_event_handler(
            "server:klippy_ready", self._read_klipper_host)
        self.server.register_event_handler(
            "server:klippy_disconnect", self._forget_klipper_host)

    async def _read_klipper_host(self) -> None:
        """printer.kiln_plugins.host (printer.ad5x_plugins.host before
        v1.3.0) once Klipper is ready"""
        kapis = self.server.lookup_component("klippy_apis", None)
        host = None
        if kapis is not None:
            try:
                res = await kapis.query_objects(
                    {name: ["host"] for name in PLUGIN_OBJECTS}, None)
            except Exception:
                logging.exception("kiln_os: reading Klipper's host")
                res = None
            for name in PLUGIN_OBJECTS:
                obj = res.get(name) if isinstance(res, dict) else None
                val = obj.get("host") if isinstance(obj, dict) else None
                if val in KILN_HOSTS:
                    host = val
                    break
        self.klipper_host = host

    async def _forget_klipper_host(self) -> None:
        self.klipper_host = None

    def history_host(self) -> str:
        """The history field's value at a print's start: the host Klipper
        reported, else S61klipper's record (the same choice)"""
        if self.klipper_host in KILN_HOSTS:
            return self.klipper_host
        return read_host_record()[0]

    async def _remote_kiln_host(self, enable: Any = None) -> None:
        """KILN_HOST_ON / KILN_HOST_OFF (ENABLE=1|0): switch kiln-host; no
        enable: the state. The answer in the G-code console (Klipper
        doesn't wait for it; it restarts once the agent has answered)."""
        name = "KILN_HOST"
        try:
            if enable is None:
                lines = [f"// {x}" for x in
                         kiln_host_report(kiln_host_status())]
            else:
                on = parse_enable(enable)
                name = "KILN_HOST_ON" if on else "KILN_HOST_OFF"
                st = await self.set_kiln_host(on)
                if not st["changed"]:
                    lines = ["// kiln-host: already switched "
                             + ("on and running, no restart" if on
                                else "off, Klipper runs on Python klippy")]
                elif on:
                    lines = ["// kiln-host switched on: Klipper restarts "
                             "now. If kiln-host can't run this printer's "
                             "config, Python klippy runs it as usual and "
                             "Klipper's warning says why"]
                else:
                    lines = ["// kiln-host switched off: Klipper restarts "
                             "on Python klippy now"]
        except Exception as e:
            if not isinstance(e, KilnError):
                logging.exception(f"kiln_os: {name}")
            lines = [f"!! {name}: {e}"]
        for line in lines:
            self.server.send_event("server:gcode_response", line)

    # The web interface on port 80 (docs/web-interface.md)

    def _webui_ours(self, upd: Any, name: str) -> bool:
        """An update entry for NAME's copy (not one with another path: a
        user's own entry for something else of that name stays)"""
        path = getattr(upd, "path", None)
        try:
            return path is not None and pathlib.Path(path).resolve() \
                == (WEBUI_WEB / name).resolve()
        except (OSError, RuntimeError):
            return False

    def _webui_swap(self) -> List[Any]:
        """The update entries in line with webui_wanted(): an unwanted
        entry for a UI's copy is parked, a wanted one comes back from the
        park or is registered (only once the copy exists: Moonraker
        updates the copy). The entries that came in, for initialize()."""
        um = self.um
        if um is None:
            return []
        wanted = webui_wanted()
        added: List[Any] = []
        for name in WEBUIS:
            upd = um.updaters.get(name)
            if name in wanted and upd is None:
                upd = self.webui_parked.pop(name, None)
                if upd is not None:
                    um.updaters[name] = upd
                elif (WEBUI_WEB / name / "index.html").is_file():
                    um.register_updater(name, {
                        "type": "web", "channel": "stable",
                        "repo": WEBUI_REPOS[name],
                        "path": str(WEBUI_WEB / name)})
                    upd = um.updaters.get(name)
                if upd is not None:
                    added.append(upd)
                    logging.info(f"kiln_os: update entry {name} on")
            elif name not in wanted and upd is not None \
                    and self._webui_ours(upd, name):
                self.webui_parked[name] = um.updaters.pop(name)
                logging.info(f"kiln_os: update entry {name} parked (its "
                             "web interface isn't served)")
        return added

    def request_webui_sync(self) -> None:
        """sync_webui_updates in the background: a request never waits
        for the update manager's lock (an update may hold it for
        minutes). One runs at a time; a request while one runs makes it
        run once more afterwards."""
        if self.um is None:
            return
        if self.webui_sync_task is not None \
                and not self.webui_sync_task.done():
            self.webui_sync_again = True
            return
        self.webui_sync_task = asyncio.ensure_future(self._webui_sync_loop())

    async def _webui_sync_loop(self) -> None:
        while True:
            self.webui_sync_again = False
            try:
                await self.sync_webui_updates()
            except Exception:
                logging.exception("kiln_os: web interface update entries")
            if not self.webui_sync_again:
                return

    def webui_sync_pending(self) -> bool:
        return self.webui_sync_task is not None \
            and not self.webui_sync_task.done()

    async def sync_webui_updates(self) -> None:
        """At run time: _webui_swap under the update manager's lock (no
        update of an entry is cut short), then the new entries
        initialized and checked in the background"""
        um = self.um
        if um is None:
            return
        async with self.webui_lock:
            lock = getattr(um, "cmd_request_lock", None)
            if lock is not None:
                async with lock:
                    added = self._webui_swap()
            else:
                added = self._webui_swap()
            for upd in added:
                try:
                    await upd.initialize()
                except Exception:
                    logging.exception("kiln_os: web interface entry init")
                    continue
                name = getattr(upd, "name", "")
                if name and hasattr(um, "refresh_updater"):
                    # kept until done (the loop only holds weak references)
                    t = asyncio.ensure_future(self._webui_refresh(name))
                    self.webui_tasks.add(t)
                    t.add_done_callback(self.webui_tasks.discard)

    async def _webui_refresh(self, name: str) -> None:
        try:
            await self.um.refresh_updater(name)
        except Exception:
            logging.exception(f"kiln_os: refreshing {name}")

    def webui_entries(self) -> List[str]:
        """The web interfaces with an update entry now"""
        if self.um is None:
            return []
        return [n for n in WEBUIS if n in self.um.updaters]

    async def webui_full_status(self) -> Dict[str, Any]:
        """The GET object. Never waits for the update manager: the update
        entries follow in the background (update_entries_pending)."""
        st = webui_status()
        # after a switch over SSH (ad5x-webui asks for this GET)
        self.shut_out_webui_clients()
        um = self.um
        wanted = webui_wanted()
        entries = self.webui_entries()
        if um is not None and (
                any(n not in entries for n in wanted
                    if (WEBUI_WEB / n / "index.html").is_file()
                    or n in self.webui_parked)
                or any(n not in wanted and self._webui_ours(
                    um.updaters[n], n) for n in entries)):
            self.request_webui_sync()
        st["update_entries"] = entries
        st["update_entries_pending"] = self.webui_sync_pending()
        # Only when the entries couldn't be brought in line (a wanted UI
        # without an entry, nothing left to do): Moonraker's next start
        # sets them up
        st["moonraker_restart_needed"] = um is not None \
            and not st["update_entries_pending"] and any(
                n not in entries and (WEBUI_WEB / n).is_dir()
                for n in wanted)
        return st

    def webui_shut_out(self, sc: Any) -> Optional[str]:
        """The interface a connection SC identified as when it is the one
        not chosen (None: leave it, also for every other client and while
        the mainsail-kiln plugin serves both)"""
        data = getattr(sc, "client_data", None)
        if not isinstance(data, dict):
            return None
        name = str(data.get("name", "")).strip().lower()
        if str(data.get("type", "")).lower() != "web" or name not in WEBUIS:
            return None
        # Against what nginx serves (not the stored choice: they differ
        # when a plugin put its own line back); unknown: nobody is shut out
        served = webui_served()
        if webui_plugin() or served is None or name == served:
            return None
        return name

    def _webui_close(self, sc: Any) -> None:
        """Tell SC the chosen interface, then close it (once: a second
        call while it waits for the close does nothing)"""
        if sc in self.webui_closing:
            return
        self.webui_closing.add(sc)
        title = WEBUI_TITLES[webui_active()]
        text = WEBUI_SHUT_OUT_TEXT.format(title)
        try:
            sc.call_method("notify_gcode_response", [text])
        except Exception:
            logging.exception("kiln_os: telling a web interface to reload")

        def close() -> None:
            self.webui_closing.discard(sc)
            if getattr(sc, "is_closed", False):
                return
            try:
                sc.close_socket(WEBUI_CLOSE_CODE,
                                f"This printer now uses {title}")
            except Exception:
                logging.exception("kiln_os: closing a web interface")
        try:
            asyncio.get_running_loop().call_later(WEBUI_CLOSE_DELAY, close)
        except RuntimeError:
            close()

    def _on_client_identified(self, sc: Any) -> None:
        name = self.webui_shut_out(sc)
        if name is None:
            return
        logging.info(f"kiln_os: websocket {getattr(sc, 'uid', '?')} is "
                     f"{name}, not the chosen web interface: closed")
        self._webui_close(sc)

    def shut_out_webui_clients(self) -> int:
        """Close the connections of the interface not chosen (after a
        switch); the number closed"""
        wsm = self.server.lookup_component("websockets", None)
        if wsm is None:
            return 0
        n = 0
        for name in WEBUIS:
            try:
                clients = list(wsm.get_clients_by_name(name))
            except Exception:
                logging.exception("kiln_os: listing websocket clients")
                return n
            for sc in clients:
                if self.webui_shut_out(sc) is not None:
                    self._webui_close(sc)
                    n += 1
        if n:
            logging.info(f"kiln_os: {n} connection(s) of the other web "
                         "interface closed")
        return n

    async def set_webui(self, name: str) -> Dict[str, Any]:
        """Ask the agent to put NAME on port 80; the reply is the GET
        object with "changed", "previous" and the agent's "message" """
        if name not in WEBUIS:
            raise bad_parameter(
                "No name given (fluidd or mainsail)" if not name
                else f"name must be fluidd or mainsail, not '{name}'")
        if webui_plugin():
            raise KilnError(
                "plugin_manages_webui", f"The {WEBUI_PLUGIN} plugin serves "
                "both web interfaces (its WEB macro swaps ports 80 and 81); "
                "disable it to switch here", 409)
        if not webui_available(name):
            raise KilnError("not_available", "This image has no "
                            f"{WEBUI_TITLES[name]}", 409)
        previous = webui_choice()
        was_served = webui_served()
        status = await ask_agent(self.server, AGENT_WEBUI, f"{name}\n",
                                 ("done",), timeout=30)
        logging.info(f"kiln_os: web interface {previous} -> {name}: "
                     f"{status}")
        # (webui_full_status closes the old interface's connections)
        st = await self.webui_full_status()
        st["previous"] = previous
        st["changed"] = st["webui"] != previous \
            or st["served"] != was_served
        st["message"] = status.partition(":")[2].strip() or None
        return st

    async def _handle_webui(self, web_request: WebRequest
                            ) -> Dict[str, Any]:
        if web_request.get_request_type() == RequestType.POST:
            name = web_request.get_str("name", None)
            return await self.set_webui(
                str(name).strip().lower() if name is not None else "")
        return await self.webui_full_status()

    async def _remote_webui(self, name: Any = None) -> None:
        """KILN_WEBUI [NAME=fluidd|mainsail]: the web interface, or switch
        it; the answer in the G-code console"""
        try:
            if name is None or str(name).strip() == "":
                st = await self.webui_full_status()
                lines = [f"// Web interface on port 80: "
                         f"{WEBUI_TITLES[st['webui']]} (available: "
                         + ", ".join(WEBUI_TITLES[n] for n in st["available"])
                         + ")"]
                if st["plugin"]:
                    lines.append(f"// The {st['plugin']} plugin serves both "
                                 "(its WEB macro swaps them)")
            else:
                st = await self.set_webui(str(name).strip().lower())
                t = WEBUI_TITLES[st["webui"]]
                lines = [f"// Web interface on port 80: {t}"
                         + ("; reload the page" if st["changed"] else
                            " (no change)")]
        except Exception as e:
            if not isinstance(e, KilnError):
                logging.exception("kiln_os: KILN_WEBUI")
            lines = [f"!! KILN_WEBUI: {e}"]
        for line in lines:
            self.server.send_event("server:gcode_response", line)

    # The notice as a Moonraker announcement (feed kiln_os): there while
    # notice_pending, removed otherwise. Its id changes with each add
    # ("kiln_os/DATE"), so it is found by feed and title. A dismiss in
    # Fluidd or Mainsail marks the notice seen; a snooze (a dismiss with a
    # wake time) doesn't. Kiln's own "seen" dismisses it first, so clients
    # get Moonraker's announcement_dismissed.

    async def _notices(self, ann: Any) -> List[Dict[str, Any]]:
        try:
            entries = await ann.get_announcements(include_dismissed=True)
        except Exception:
            logging.exception("kiln_os: listing announcements")
            return []
        return [e for e in entries if isinstance(e, dict)
                and e.get("feed") == NOTICE_FEED
                and e.get("title") == NOTICE_TITLE]

    async def _sync_memory_notice(self) -> None:
        ann = self.server.lookup_component("announcements", None)
        if ann is None:
            return
        async with self.notice_lock:
            try:
                await self._sync_notice(ann)
            except Exception:
                logging.exception("kiln_os: memory notice announcement")

    async def _sync_notice(self, ann: Any) -> None:
        ours = await self._notices(ann)
        seen = await self.notice_seen()
        if not seen and self.db is not None and any(
                e.get("dismissed") and not e.get("dismiss_wake")
                for e in ours):
            # Dismissed while this component wasn't listening
            await self._store_notice_seen()
            seen = True
        st = memory_status(seen)
        if st["notice_pending"]:
            for e in ours[1:]:
                await self._drop_notice(ann, e, False)
            if not ours:
                entry = ann.add_internal_announcement(
                    NOTICE_TITLE, NOTICE_TEXT, NOTICE_URL, "normal",
                    NOTICE_FEED)
                logging.info("kiln_os: memory notice announced "
                             f"({entry.get('entry_id')})")
            return
        for e in ours:
            await self._drop_notice(ann, e, seen)

    async def _drop_notice(self, ann: Any, entry: Dict[str, Any],
                           dismiss: bool) -> None:
        eid = entry["entry_id"]
        try:
            if dismiss and not entry.get("dismissed"):
                await ann.dismiss_announcement(eid)
            await ann.remove_announcement(eid)
        except Exception as e:
            logging.info(f"kiln_os: announcement {eid}: {e}")

    async def _on_announcement_dismissed(self, data: Any) -> None:
        eid = str(data.get("entry_id", "")) if isinstance(data, dict) else ""
        ann = self.server.lookup_component("announcements", None)
        if ann is None or not eid.startswith(NOTICE_FEED + "/"):
            return
        entry = next((e for e in await self._notices(ann)
                      if e.get("entry_id") == eid), None)
        if entry is None or entry.get("dismiss_wake") or self.db is None:
            # Gone (Kiln removed it), snoozed, or nowhere to keep it
            return
        try:
            await self._store_notice_seen()
        except Exception:
            logging.exception("kiln_os: storing memory_notice_seen")
            return
        logging.info("kiln_os: memory notice dismissed in a web client")
        await self._sync_memory_notice()


def load_component(config: ConfigHelper) -> KilnOS:
    return KilnOS(config)
