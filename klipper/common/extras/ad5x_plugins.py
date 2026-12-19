# Plugins: optional bundles of Klipper config (and Python extras, and a
# Moonraker part), switched on and off per printer
#
# A plugin is a directory <name>/ with plugin.json (metadata), plugin.cfg
# (Klipper config), README.md and optionally extras/*.py (Klipper modules)
# and moonraker.conf (Moonraker sections, e.g. its own [update_manager]).
# Shipped plugins come with the system image (shipped_dir, read-only,
# updated with the image); other people's and the user's own go in
# user_dir (never touched by system updates; a user plugin with a shipped
# plugin's name replaces it). Which plugins are on is kept only in the
# printer's own plugins.cfg (config dir), one [include] line each, which
# ad5x.cfg reads. The include paths are glob patterns ("plugi[n].cfg"): a
# plugin that disappears is skipped instead of stopping Klipper.
#
# ENABLE_PLUGIN NAME= / DISABLE_PLUGIN NAME= (zMod's command names) edit
# plugins.cfg and restart Klipper; LIST_PLUGINS shows them. A plugin is
# refused when its requires_os (plugin API version) doesn't fit this
# system's PLUGIN_API_VERSION, when a plugin it requires is off, or when a
# conflicting one is on.
#
# Skipped plugins: Klipper doesn't read plugins.cfg itself but
# plugins-active.cfg next to it (ad5x.cfg includes it): plugins.cfg with
# the include line of each enabled plugin that can't run commented out
# (missing, bad plugin.json or plugin.cfg, requires_os doesn't fit, a
# plugin it requires not loaded, a conflict with one listed before it, a
# plugin that drives the IFS while the IFS isn't on Klipper firmware, a
# second plugin that drives the IFS).
# So a skipped plugin's config, extras and Moonraker part all stay out,
# with one warning each. Written before each config read (every start,
# RESTART, FIRMWARE_RESTART: host Klipper patch 0009 calls
# before_config_read, so hand edits of plugins.cfg take effect then), when
# plugins change, and by S61klipper before Klipper starts ("ad5x_plugins.py
# klipper", for a Klipper without patch 0009). plugins.cfg is never
# changed for this. With an older ad5x.cfg that still includes plugins.cfg
# itself (a newer daily Klipper package on an older OS) the list isn't
# written and a skipped plugin's config is still read, as before.
#
# Extras: Klipper loads modules only from klippy/extras (read-only image).
# This module, loaded before the plugins' sections (ad5x.cfg declares it
# before including plugins.cfg), imports each enabled plugin's
# extras/<module>.py as extras.<module> and creates the objects for its
# config sections the way Klipper's load_object does. Only enabled,
# compatible plugins' code is loaded; a module name Klipper already has is
# refused. No Klipper change needed. Plugin API 1.5: a plugin's extras/ may
# hold packages (extras/<name>/__init__.py; the plugin's extras/ joins the
# extras package path, so its modules import each other as Klipper's do),
# and printer.load_object() also finds plugin modules.
# Plugin API 1.7: module names may have capitals (AFC_lane), and
# plugin.json "module_dirs" lists more folders of Klipper modules inside
# the plugin (a checkout of another project, e.g. AFC-Klipper-Add-On/extras).
# They join the extras package path too, but their modules are imported
# the way Klipper imports its own extras: only when a config section or
# printer.load_object() names one, or another module imports it. A missing
# folder, or one that a link leads out of the plugin folder, is a warning
# and is not read. A module name Klipper has, in any case (Heaters), is
# refused, and so are two modules whose names differ only in case.
#
# Name collisions between running plugins: an extras module two plugins
# have stops Klipper (above). A Moonraker component or python/ library two
# plugins have is the first one's (plugins.cfg order), a Klipper section
# two plugins define is merged (the later one's options win): no error, so
# Klipper shows one warning each (collisions), except for a section of a
# plugin the later one requires.
#
# Reserved names (plugin API 1.6): kiln_ and ad5x_ are kept for Kiln OS and
# its official plugins (shipped, or in the catalog from Kiln's own
# repositories). Any other plugin with an extras module, Moonraker
# component, plugin.cfg section or macro starting with one of them can't be
# enabled and is skipped, like a plugin with a bad plugin.json
# (reserved_names; tools/check_plugin.py reports the same).
#
# IFS owner (plugin API 1.5): a plugin with "owns_ifs": true in plugin.json
# drives the IFS itself (e.g. Happy Hare) instead of Kiln's [ifs] module.
# It needs the IFS on Klipper firmware (S61klipper writes IFS_KLIPPER_FLAG
# when the IFS answers as Klipper; without it the owner is skipped, so
# Kiln's [ifs] runs the IFS as if the plugin were off; plan, with the
# same flag in S61klipper, Klipper and S62moonraker), and its plugin.cfg
# sets [ifs] enable:
# False and brings its own [mcu ifs] and pins. Kiln's IFS pins
# (generic-flashforge-ifs.cfg, linked into IFS_MCU_DIR, which ifs.cfg
# includes) are then left out: sync_ifs_mcu keeps the link in step with
# plugins.cfg, at boot (S61klipper: "ad5x_plugins.py ifs-mcu") and
# whenever plugins change. One owner at a time: ENABLE_PLUGIN refuses a
# second one, and a second one enabled by hand is skipped like a conflict
# (plan: the first in plugins.cfg drives the IFS, one warning).
#
# Moonraker: run as a script (S62moonraker does, before Moonraker starts)
# it writes moonraker-plugins.conf, the [include] list of the enabled
# plugins' moonraker.conf files; Klipper rewrites it when plugins change.
# Moonraker reads it at its next start. A plugin's python/ (libraries) and
# moonraker/components/ (Moonraker components) directories (plugin API
# 1.3): Klipper gets python/ on sys.path before the extras load;
# "ad5x_plugins.py env" prints both lists for S62moonraker, which passes
# them to Moonraker (our patch to its components package).
#
# Catalog (plugin API 1.4): the plugins in their own repositories this
# release offers (/usr/share/ad5x/plugin-catalog.json, tested by the
# builder). INSTALL_PLUGIN NAME= [ENABLE=1] clones one into user_dir,
# UPDATE_PLUGIN pulls it, REMOVE_PLUGIN disables and deletes it; git runs
# in the background (printer.ad5x_plugins.job). When a switch changes what
# Moonraker loads, the root update agent (S68ad5x-update-agent) restarts
# Moonraker. HelixScreen's Settings > Plugins uses these. See
# docs/plugins.md and docs/plugin-api.md.
# Pinned entries (plugin API 1.11): a catalog entry may name a commit (40
# hex digits). INSTALL_PLUGIN then checks out exactly that commit (fetching
# it if the default branch doesn't have it) and UPDATE_PLUGIN fetches and
# moves to the catalog's commit, never to whatever the author pushed last;
# a new commit comes with a new catalog (a Kiln OS update). Community
# plugins (not from Kiln's own repositories) are always pinned: the build
# refuses a catalog without it (tools/test_plugin_catalog.py). Entries also
# carry author and community (docs/plugins.md "Community plugins").
# Submodules (plugin API 1.7, issue #69): a plugin with a .gitmodules gets
# its submodules after the clone or pull (git submodule update --init
# --recursive, in the same background job), https only: .gitmodules is
# checked first and git refuses every other transport (submodule_errors,
# SUBMODULE_PROTOCOLS). A failure leaves nothing installed, or puts the
# previous version back (UPDATE_PLUGIN). REMOVE_PLUGIN deletes them with
# the plugin's folder (their git data is in its .git/modules).
#
# Root scripts (plugin API 1.6, zMod's model; docs/plugin-root-hooks.md): a
# plugin may ship root/install.sh, root/update.sh and root/uninstall.sh.
# Klipper runs as klipper, so it asks the root update agent
# (S68ad5x-update-agent, lib/plugin-root.sh): it packs the plugin's root/
# folder into AGENT_DIR/plugin-<name>.tar, writes AGENT_DIR/plugin-request
# (action, name, sha256) and waits for AGENT_DIR/plugin-status (a timer, at
# most ROOT_WAIT; printer.ad5x_plugins.job meanwhile). Root runs the
# script from its own copy, PLUGINS_ROOT_DIR/<name>, never from the
# plugin's folder.
#   ENABLE_PLUGIN       a plugin with root scripts needs ROOT=1 (they run as
#                       root); install.sh runs first, and only when it says
#                       ok is plugins.cfg written and Klipper restarted
#   klippy:ready        an enabled plugin whose root/ differs from root's
#                       copy (its .sha256), after UPDATE_PLUGIN or
#                       Moonraker's update manager: update.sh runs by itself
#                       when root/ is what git checked out (or the plugin is
#                       shipped); a root/ changed any other way (uploaded in
#                       Fluidd's file manager, copied by hand) only gets a
#                       warning: ENABLE_PLUGIN NAME= ROOT=1 runs update.sh
#   DISABLE_PLUGIN,     uninstall.sh (root's copy) runs, then the plugin is
#   REMOVE_PLUGIN       switched off or removed, whatever it answered
#
# Klipper host (plugin API 1.13, docs/kiln-host.md): Kiln OS has two,
# Python klippy (always there) and the Rust kiln-host. The owner's switch
# has three states: on (/data/ad5x/kiln-host.enable), off
# (kiln-host.enable.off) or not set, which is the device's default
# (/etc/kiln/device.json klipper_host: kiln-host on the AD5X, klippy
# elsewhere; host_switch). Before Klipper starts, S61klipper asks
# "ad5x_plugins.py host": kiln-host only when the switch is on (or not set
# on a kiln-host device), Klipper is the image's (not a daily package),
# kiln-host's binary runs (kiln-host --native-ports, which also lists the plugin
# modules it has native ports of, each with the sha256 of the file the
# port follows), every plugin that runs can run there (choose_host,
# kiln_host_problem: plugin.json "hosts", Kiln's list of klippy-only
# plugins, no Python module or only modules with a current native port)
# and no section of the config Klipper reads is one kiln-host refuses
# (kiln-host --unported: klippy modules, sensor types; issue #109;
# skipped with an older binary). Otherwise Python klippy, with the
# reason, and kiln-host isn't tried. S61klipper starts Python
# klippy too when kiln-host stops, reports an error or isn't ready in
# time ("host-wait", "host-fallback"). Either way the choice is recorded
# in HOST_FILE, which both hosts read here: printer.ad5x_plugins host and
# host_reason, a warning when kiln-host is on but Python klippy runs, and
# ENABLE_PLUGIN says when a plugin would take the next start back to
# Python klippy. Without the switch nothing of this runs.
#
# Copyright (C) 2026  ad5x-open contributors
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import configparser
import errno
import hashlib
import hmac
import importlib
import io
import json
import logging
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import time

# The plugin API this system offers (docs/plugin-api.md): major.minor.
# Minor: additions only. Major: something plugins may use changed or went.
# post-build.sh copies it to /usr/lib/os-release as AD5X_PLUGIN_API.
PLUGIN_API_VERSION = "1.26"

CONFIG_DIR = "/home/klipper/printer_data/config"
SHIPPED_DIR = "/usr/share/ad5x/plugins"
USER_DIR = "/data/ad5x/plugins"
# INSTALL_PLUGIN clones here first, then moves the finished plugin into
# USER_DIR in one rename. Not inside USER_DIR: Moonraker watches it (as
# config/plugins) and warned about the half-cloned folders it saw vanish
# ("Error adding inotify watch"). Same file system as USER_DIR (/data), and
# not one of Moonraker's roots.
STAGING_DIR = "/home/klipper/printer_data/plugin-staging"
# Seconds between checks of USER_DIR for plugins added or removed by hand
DIR_CHECK = 2.

def dir_mtime(path):
    """The directory's change time, None when it isn't there."""
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None
CATALOG_FILE = "/usr/share/ad5x/plugin-catalog.json"
# Catalog updates without an OS update (plugin API 1.17,
# docs/plugins.md "Plugin list updates"): UPDATE_PLUGIN_CATALOG fetches
# CATALOG_URL for the image catalog's os_line, with its signature
# (<url>.sig, RSA PKCS#1 v1.5 SHA-256 by the key in CATALOG_KEY_FILE), and
# keeps it at CATALOG_DOWNLOAD. It is used instead of the image's while
# its os_line is the image's and its serial is higher (effective_catalog);
# a failed or refused download changes nothing. Checked here when it is
# fetched, not at every read: the klipper user who could swap the file
# can install any plugin by hand anyway.
CATALOG_DOWNLOAD = "/home/klipper/printer_data/kiln-catalog/plugin-catalog.json"
CATALOG_KEY_FILE = "/usr/share/ad5x/catalog-key.json"
CATALOG_URL = "https://raw.githubusercontent.com/djvalic/kiln-catalog/main/{line}.json"
CATALOG_MAX_BYTES = 512 * 1024
CATALOG_FETCH_TIMEOUT = 30.
# GitHub raw can serve a just-published list with the old signature for a
# while (its cache; seen 2026-12-05): a signature that doesn't match is
# fetched once more after CATALOG_RETRY_DELAY seconds, both files with a
# query that misses the cache (https only; the signature is over the
# bytes, so the address doesn't matter to it). Still no match: refused.
CATALOG_RETRY_DELAY = 10.
OS_LINE_RE = re.compile(r"^\d+\.\d+$")
# Picked up by S68ad5x-update-agent (root), which restarts Moonraker
MOONRAKER_RESTART_FILE = "/data/ad5x/kiln-update/restart-moonraker"
GIT_TIMEOUT = 600.
# Submodules (issue #69): INSTALL_PLUGIN and UPDATE_PLUGIN fetch a
# plugin's git submodules, over these transports only (GIT_ALLOW_PROTOCOL:
# git itself refuses file, ssh, git, http and ext:: for the submodules and
# theirs, whose .gitmodules can't be checked before they are fetched).
# The tests add "file"; nothing on the printer changes it.
SUBMODULE_PROTOCOLS = "https"
# Local git steps (sync, status, going back after a failed update)
GIT_LOCAL_TIMEOUT = 60.
# IFS owner: Kiln's IFS pins are linked into IFS_MCU_DIR (ifs.cfg includes
# it) while the IFS answers as Klipper (IFS_KLIPPER_FLAG, written by
# S61klipper) and no enabled plugin owns the IFS
IFS_MCU_DIR = "/run/ad5x/ifs-mcu"
IFS_KLIPPER_FLAG = "/run/ad5x/ifs-klipper"
# Why an IFS owner is skipped while the IFS doesn't answer as Klipper
IFS_NOT_KLIPPER = ("drives the IFS, which needs the IFS on Klipper "
                   "firmware, and the IFS didn't answer as Klipper at this "
                   "boot: Kiln's IFS module runs it instead. To use the "
                   "plugin: /data/ad5x/ifs-klipper.enable, then reboot "
                   "(docs/ad5x/mcu-flashing.md)")
GENERIC_IFS_CFG = "/usr/share/ad5x/config/generic-flashforge-ifs.cfg"
# The image's ad5x.cfg: whether it includes plugins-active.cfg (older
# ones include plugins.cfg itself)
FACTORY_CFG = "/usr/share/ad5x/config/ad5x.cfg"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
# Klipper module names (extras/, module_dirs): capitals allowed since
# plugin API 1.7 (AFC's AFC_lane, ...)
MODULE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
# plugin.json module_dirs (plugin API 1.7): at most this many folders;
# each path part letters, digits, '_', '-' and '.', not starting with '.';
# not in the folders the plugin layout gives a meaning (the first part)
MODULE_DIRS_MAX = 8
MODULE_DIR_PART_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
MODULE_DIRS_KEPT = ('extras', 'python', 'moonraker', 'root')
# plugin.json keys read_metadata reads; others are ignored here and
# reported by tools/check_plugin.py
PLUGIN_JSON_KEYS = ('name', 'description', 'version', 'author', 'url',
                    'requires_os', 'requires', 'conflicts', 'owns_ifs',
                    'module_dirs', 'hosts', 'devices', 'hardware', 'parts',
                    'provides', 'saved_sections')
# Name prefixes kept for Kiln OS and its official plugins (plugin API 1.6,
# docs/plugin-api.md "Names"): Klipper modules, Moonraker components,
# plugin.cfg sections and macros of any other plugin starting with them
# make it unusable (reserved_names; tools/check_plugin.py reports them).
# Official: shipped in the image, or in the catalog from one of Kiln's own
# repositories (OFFICIAL_URL_PREFIXES)
RESERVED_PREFIXES = ('ad5x_', 'kiln_')
RESERVED_MODULE_PREFIXES = RESERVED_PREFIXES
OFFICIAL_URL_PREFIXES = ('https://github.com/djvalic/kiln-',)
# A pinned catalog commit (plugin API 1.11): a full SHA-1
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
# git config key INSTALL_PLUGIN sets in a pinned install
PIN_GIT_KEY = "kiln.pinned"
# [include <dir>/<name>/plugin.cfg], with or without the glob brackets
INCLUDE_RE = re.compile(
    r"^\s*\[include\s+(?P<path>\S*/(?P<name>[A-Za-z0-9_.-]+)/"
    r"plugi(?:n|\[n\])\.cfg)\s*\]\s*$")
# print_stats states during which plugins can't be switched (it restarts)
BUSY_STATES = ("printing", "paused")

# Root scripts (docs/plugin-root-hooks.md): the scripts a plugin's root/
# folder may hold, root's copies of those folders, the root update agent's
# folder (requests, answers) and the most root takes
ROOT_HOOKS = ('install.sh', 'update.sh', 'uninstall.sh')
PLUGINS_ROOT_DIR = "/data/ad5x/plugins-root"
AGENT_DIR = "/data/ad5x/kiln-update"
ROOT_TAR_MAX = 8 << 20
# How long Klipper waits for root's answer: root gives a script 300 s, and
# the agent may be busy with something else for a moment first
ROOT_WAIT = 360.

# Plugin extras dirs on the extras package path and the plugin modules
# loaded, at this start (a RESTART runs in the same process)
_PLUGIN_EXTRAS_DIRS = []
_PLUGIN_MODULES = set()

PLUGINS_HEADER = """\
# Plugins enabled on this printer (docs/plugins.md). Written by
# ENABLE_PLUGIN / DISABLE_PLUGIN; hand edits are kept. One [include] line
# per plugin; the [n] makes the path a pattern, so a plugin that is gone
# is skipped instead of stopping Klipper. System updates never change
# this file.
"""

# What Klipper reads (ad5x.cfg includes it), next to plugins.cfg so that
# relative includes there mean the same
ACTIVE_NAME = "plugins-active.cfg"
ACTIVE_HEADER = """\
# The plugins Klipper loads (docs/plugins.md): plugins.cfg with the
# enabled plugins that can't run left out, and why. Written from
# plugins.cfg when Klipper starts and when plugins change; don't edit it,
# edit plugins.cfg.
"""
# plugins.cfg, shipped and user dir and the factory config of the last
# start in this process; before_config_read uses them (else the defaults)
_ACTIVE_SOURCE = {}

MOONRAKER_HEADER = """\
# Moonraker parts of the enabled plugins (docs/plugins.md). Generated from
# plugins.cfg when Moonraker starts and when plugins change; don't edit.
# Moonraker reads it after moonraker.conf (S62moonraker).
"""

# Klipper host (plugin API 1.13): the hosts' names (plugin.json "hosts",
# printer.ad5x_plugins host), the owner's switch for kiln-host, where its
# binary is looked for (the switch's bin= first), the image's klippy (a
# daily Klipper package runs on Python klippy), S61klipper's record of the
# host it started (both hosts read it), how long S61klipper waits for
# kiln-host to be ready and for kiln-host --native-ports
HOSTS = ('klippy', 'kiln-host')
KILN_HOST_ENABLE = "/data/ad5x/kiln-host.enable"
# The device's default host when the owner's switch is not set
# (device.json klipper_host, from device.toml [klipper] host)
DEVICE_JSON = "/etc/kiln/device.json"
KILN_HOST_BINS = ("/usr/bin/kiln-host", "/data/ad5x/kiln-host/kiln-host")
IMAGE_KLIPPY_DIR = "/usr/lib/klipper/klippy"
HOST_FILE = "/run/ad5x/klipper-host"
# kiln-host's error output of its last start (S61klipper's watcher)
HOST_ERR_FILE = "/run/ad5x/kiln-host.err"
HOST_READY_TIMEOUT = 120
HOST_READY_LIMITS = (10, 3600)
HOST_CHECK_TIMEOUT = 30.
HOST_REASON_MAX = 400
HOST_BIN_RE = re.compile(r"^/[A-Za-z0-9._+/-]+$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Catalog plugins that run on Python klippy only unless their plugin.json
# says otherwise ("hosts"; stage 8 decision O6): they change klippy's and
# Kiln's own objects at run time, which kiln-host doesn't have
KLIPPY_ONLY = {
    'afc': "AFC changes klippy's and Kiln's IFS objects at run time",
    'happy-hare': "Happy Hare drives its own steppers through klippy's "
                  "motion code",
}

# Which printers a plugin is for (plugin API 1.22, docs/plugin-api.md
# "Which printers", device support spec section 5). plugin.json (and a
# catalog entry, which wins for a catalog install) may say "devices" (the
# printers' compatible names, "*" for any) and "hardware" (features from
# the registry, klipper/common/features.toml: requires, requires_any,
# uses, params), and list "parts" (config files with their own requires).
# The device: DEVICE_JSON (compatible, features, feature_params) with its
# "runtime" features answered by DEVICE_FEATURES (no answer yet: None,
# unknown); which features an owner can add: FEATURES_FILE. Without a
# usable DEVICE_JSON the printer is the AD5X (an image from before it, or
# a broken one), with the AD5X's features and parameters (AD5X_FEATURES,
# AD5X_FEATURE_PARAMS).
# A plugin whose requires_os is below RULES_API, with no catalog entry
# carrying the fields, is a legacy plugin: today's rules.
DEVICE_FEATURES = "/run/kiln/device-features.json"
FEATURES_FILE = "/usr/share/kiln/features.json"
AD5X_ID = "ad5x"
AD5X_COMPATIBLE = ("flashforge,ad5x",)
# The AD5X's features and their parameters as read_device reads them from
# the AD5X's device.json, for when there is none (buildroot/board/ad5x/
# device.toml is the source; tools/test_plugin_devices.py checks these
# equal what it builds to)
AD5X_FEATURES = {
    'air.quality': False, 'bed.mesh': True, 'bed.plate_detect': False,
    'camera': True, 'chamber.door': False, 'chamber.filter': False,
    'chamber.heater': False, 'chamber.sensor': False, 'display.touch': True,
    'fan.aux': False, 'fan.board': True, 'fan.circulation': False,
    'fan.exhaust': False, 'fan.part': True, 'filament.ifs': True,
    'filament.lanes': True, 'filament.runout': True, 'home.z': True,
    'light.chamber': True, 'motion.accelerometer': True,
    'motion.belt_adjust': False, 'motion.belt_measure': True,
    'motion.current_control': True, 'motion.drivers': True,
    'motion.stall_detect': True, 'net.ethernet': True, 'net.wifi': True,
    'nozzle.clean': True, 'os.boot_recovery': True,
    'os.extended_memory': True, 'os.own_bootloader': True,
    'os.return_stock': True, 'power.button': True, 'power.relay': True,
    'print.power_loss_resume': True, 'probe.bed': True, 'probe.eddy': False,
    'probe.load_cell': True, 'probe.tare': True, 'probe.tool_offset': False,
    'probe.z_reference': False, 'purge.location': True,
    'safety.nozzle_force': True, 'sound.buzzer': True, 'tool.multi': False,
    'z.multi': False}
AD5X_FEATURE_PARAMS = {'filament.lanes': {'count': 4},
                       'motion.drivers': {'type': 'tmc'}}
RULES_API = (1, 22)
ANY_DEVICE = "*"
COMPATIBLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*,[a-z0-9][a-z0-9_.-]*$")
FEATURE_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
PARAM_RE = re.compile(r"^\s*(>=|<=|==|!=|>|<)?\s*(\S.*?)\s*$")
PART_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*"
                     r"(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*\.cfg$")
HARDWARE_KEYS = ('requires', 'requires_any', 'uses', 'params')
PART_KEYS = ('requires', 'requires_any', 'params')
# The fields 1.22 adds to plugin.json and catalog entries
DECLARE_KEYS = ('devices', 'hardware', 'parts')
# Roles a plugin can take over from the printer's own config (plugin API
# 1.23, plugin.json "provides"; read only with requires_os 1.23 or later):
# probe, the printer's probe (probe_text, PROBE_NAME); lanes (1.27, needs
# requires_os 1.27), Moonraker's lane_data: Kiln's kiln_lanes writes none
# while the plugin is enabled (it manages the filament and its lanes).
# At most one enabled plugin provides each.
PROVIDES_API = (1, 23)
PROVIDE_ROLES = ('probe', 'lanes')
ROLE_API = {'probe': (1, 23), 'lanes': (1, 27)}
ROLE_NAMES = {'probe': 'probe', 'lanes': 'filament lanes'}
# The probe slot (plugin API 1.23): next to plugins-active.cfg, written
# with it; on a printer whose device.json names its stock probe file
# (probe_config) and whose printer.cfg includes this file instead of that
# one. The AD5X has none.
PROBE_NAME = "probe-active.cfg"
PROBE_HEADER = """\
# The printer's probe (docs/plugin-api.md "Probe plugins"): Kiln's stock
# probe file, or, when an enabled plugin provides the probe, that plugin
# (its plugin.cfg, through plugins-active.cfg). Written by Kiln's plugin
# manager when Klipper starts and when plugins change; don't edit it.
"""
# The probe hooks' old names (before plugin API 1.23), kept as aliases: a
# PRINT_START of the owner's own may call them. The stock probe file has
# them; with a probe plugin this file does.
PROBE_ALIASES = (("_PROBE_PRINT_START_BEGIN", "KILN_PROBE_PRINT_START"),
                 ("_PROBE_HOME_AND_MESH", "KILN_PROBE_HOME_AND_MESH"))
# Macros a probe plugin defines although they start with KILN_: the hooks
# the printer's print start calls (docs/plugin-api.md "Probe plugins")
PROBE_HOOKS = ('kiln_probe_print_start', 'kiln_probe_home_and_mesh')
# A probe plugin's calibration in printer.cfg's SAVE_CONFIG block (plugin
# API 1.23, plugin.json "saved_sections", only with "provides"): moved
# aside when the plugin goes off (Klipper would stop on sections nothing
# reads), back when it comes on. The copies: SAVED_DIR_NAME next to
# plugins.cfg, one <plugin>.cfg each, and printer.cfg as it was the first
# time a section was moved (<name>-<date>.cfg)
SAVED_SECTIONS_MAX = 8
SAVED_SECTION_RE = re.compile(r"^[a-z0-9_]+( [a-z0-9_.-]+)?$", re.I)
SAVED_DIR_NAME = ".kiln-saved"
# The stock probe's [probe] section of the setup wizard's tuning file,
# kept in SAVED_DIR_NAME while a plugin is the probe (a plugin's own:
# probe-tuning.<plugin>.cfg)
PROBE_TUNING_NAME = "probe-tuning.cfg"
# Klipper's marker of the SAVE_CONFIG block (configfile.py AUTOSAVE_HEADER)
AUTOSAVE_HEADER = """
#*# <---------------------- SAVE_CONFIG ---------------------->
#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.
#*#
"""
# Most printer.cfg may hold for the plugin manager to edit it
PRINTER_CFG_LIMIT = 4 << 20

# Most a plugin file or plugins.cfg can hold (read_regular)
READ_LIMIT = 1 << 20

def read_regular(path, limit=READ_LIMIT):
    """The text of a regular file, at most limit bytes. Opened without
    blocking and checked on the open file: plugins.cfg and the plugins'
    files are klipper's, and root reads them at boot (S61klipper,
    S62moonraker), so a FIFO there must not stop the boot. OSError when
    missing, unreadable or not a regular file; ValueError when not UTF-8."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        chunks, size = [], 0
        while size < limit:
            chunk = os.read(fd, min(1 << 16, limit - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
    finally:
        os.close(fd)
    return b"".join(chunks).decode("utf-8")

def parse_version(text):
    """'1.2' -> (1, 2); None if not major.minor numbers."""
    m = re.match(r"^\s*(\d+)\.(\d+)\s*$", str(text or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None

def api_compatible(required, offered=PLUGIN_API_VERSION):
    """Same major version, offered minor at least the required one.
    No requirement given: compatible."""
    if required in (None, ""):
        return True
    req, have = parse_version(required), parse_version(offered)
    return bool(req and have and req[0] == have[0] and req[1] <= have[1])

def read_metadata(plugin_dir, name):
    """plugin.json as a dict with every field present; 'error' set when
    the file is unusable (the plugin can't be enabled then)."""
    meta = {'name': name, 'description': "", 'version': "", 'author': "",
            'url': "", 'requires_os': "", 'requires': [], 'conflicts': [],
            'owns_ifs': False, 'module_dirs': [], 'hosts': None,
            'devices': None, 'hardware': None, 'parts': None,
            'provides': [], 'saved_sections': [], 'error': None}
    path = os.path.join(plugin_dir, 'plugin.json')
    try:
        data = json.loads(read_regular(path))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except FileNotFoundError:
        meta['error'] = "no plugin.json"
        return meta
    except (OSError, ValueError) as e:
        meta['error'] = "plugin.json: %s" % (e,)
        return meta
    for key in ('description', 'version', 'author', 'url', 'requires_os'):
        if data.get(key) is not None:
            meta[key] = str(data[key])
    for key in ('requires', 'conflicts'):
        val = data.get(key) or []
        if isinstance(val, str):
            val = [v.strip() for v in val.split(",")]
        meta[key] = [str(v).strip().lower() for v in val if str(v).strip()]
    meta['owns_ifs'] = data.get('owns_ifs') is True
    meta['hosts'] = parse_hosts(data.get('hosts'))
    dirs, dirs_error = parse_module_dirs(data.get('module_dirs'))
    meta['module_dirs'] = dirs
    if data.get('name') not in (None, name):
        meta['error'] = "plugin.json name '%s' differs from the directory" % (
            data.get('name'),)
    elif meta['requires_os'] and parse_version(meta['requires_os']) is None:
        meta['error'] = "requires_os '%s' is not major.minor" % (
            meta['requires_os'],)
    elif dirs_error:
        meta['error'] = "plugin.json: module_dirs: %s" % (dirs_error,)
    # plugin API 1.22: which printers. A legacy plugin (requires_os below
    # RULES_API) keeps today's rules: its fields are not read (an older
    # Kiln OS doesn't either), and a bad one is no error
    if not is_legacy(meta['requires_os']):
        for key, val, err in declare_fields(data):
            meta[key] = val
            if err and not meta['error']:
                meta['error'] = "plugin.json: %s: %s" % (key, err)
    # plugin API 1.23: what it takes over from the printer's config (an
    # older requires_os: not read, as an older Kiln OS doesn't)
    req = parse_version(meta['requires_os'])
    if req is not None and req >= PROVIDES_API:
        meta['provides'], err = parse_provides(data.get('provides'), req)
        if err and not meta['error']:
            meta['error'] = "plugin.json: provides: %s" % (err,)
        meta['saved_sections'], err = parse_saved_sections(
            data.get('saved_sections'), meta['provides'],
            os.path.join(plugin_dir, 'plugin.cfg'))
        if err and not meta['error']:
            meta['error'] = "plugin.json: saved_sections: %s" % (err,)
    return meta

def section_key(name):
    """A config section's name as Klipper compares it (lower case, one
    space between words)"""
    return " ".join(name.split()).lower()

def parse_saved_sections(val, provides, cfg_path):
    """plugin.json "saved_sections" (plugin API 1.23): (names, error).
    Only with provides; each a section of the plugin's own plugin.cfg (a
    plugin can't move Kiln's or another plugin's calibration aside)."""
    if val is None:
        return [], None
    if not isinstance(val, list) or not all(isinstance(v, str)
                                            for v in val) or not val:
        return [], "a list of section names"
    if not provides:
        return [], "only with provides"
    if len(val) > SAVED_SECTIONS_MAX:
        return [], "at most %d" % (SAVED_SECTIONS_MAX,)
    bad = [v for v in val
           if not SAVED_SECTION_RE.match(" ".join(v.split()))]
    if bad:
        return [], "not a section name: %s" % (", ".join(bad),)
    own = set(section_key(s) for s in _cfg_sections(cfg_path))
    other = [v for v in val if section_key(v) not in own]
    if other:
        return [], "not a section of its plugin.cfg: %s" % (
            ", ".join(other),)
    out, seen = [], set()
    for v in val:
        if section_key(v) not in seen:
            seen.add(section_key(v))
            out.append(" ".join(v.split()))
    return out, None

def parse_provides(val, req=None):
    """plugin.json "provides" (plugin API 1.23): (roles, error). req, the
    plugin's requires_os: a role newer than it is an error"""
    if val is None:
        return [], None
    if not isinstance(val, list) or not all(isinstance(v, str)
                                            for v in val):
        return [], "a list of names"
    unknown = [v for v in val if v not in PROVIDE_ROLES]
    if unknown:
        return [], "unknown %s (this system knows %s)" % (
            ", ".join(unknown), ", ".join(PROVIDE_ROLES))
    if req is not None:
        newer = [v for v in val if ROLE_API[v] > req]
        if newer:
            return [], "%s needs requires_os %s or later" % (
                newer[0], ".".join(str(x) for x in ROLE_API[newer[0]]))
    return sorted(set(val)), None

def is_legacy(requires_os):
    """A plugin written for the rules before RULES_API (docs/plugin-api.md
    "Legacy plugins"): requires_os below it, or none"""
    req = parse_version(requires_os)
    return req is None or req < RULES_API

def parse_devices(val):
    """(list, error) for "devices": compatible names ("vendor,model") or
    "*" (any printer), each once; (None, None) when absent"""
    if val is None:
        return None, None
    if not isinstance(val, list) or not val or not all(
            isinstance(v, str) and (v == ANY_DEVICE or COMPATIBLE_RE.match(v))
            for v in val):
        return None, ("a list of printers' compatible names "
                      "(\"flashforge,ad5x\") or [\"*\"]")
    out = []
    for v in val:
        if v not in out:
            out.append(v)
    return out, None

def _names(val, what):
    if not isinstance(val, list) or not all(
            isinstance(v, str) and FEATURE_RE.match(v) for v in val):
        raise ValueError("%s: a list of feature names" % (what,))
    return list(val)

def _needs(val, keys, what):
    """requires / requires_any / uses / params of "hardware" or a part;
    ValueError when malformed"""
    if isinstance(val, list):
        val = {'requires': val}
    if not isinstance(val, dict):
        raise ValueError("a list of feature names or a table of %s"
                         % (", ".join(keys),))
    unknown = sorted(k for k in val if k not in keys)
    if unknown:
        raise ValueError("%s can't have %s" % (what, ", ".join(unknown)))
    out = {'requires': _names(val.get('requires', []), 'requires'),
           'requires_any': [], 'params': {}}
    if 'uses' in keys:
        out['uses'] = _names(val.get('uses', []), 'uses')
    groups = val.get('requires_any', [])
    if not isinstance(groups, list):
        raise ValueError("requires_any: a list of lists of feature names")
    for g in groups:
        out['requires_any'].append(_names(g, 'requires_any'))
        if not g:
            raise ValueError("requires_any: an empty choice")
    params = val.get('params', {})
    if not isinstance(params, dict):
        raise ValueError("params: a table of \"feature.parameter\": value")
    for k, v in params.items():
        feat, _, pname = k.rpartition('.')
        if not FEATURE_RE.match(feat) or not pname or \
                parse_param(v) is None:
            raise ValueError("params: %s: \"feature.parameter\": a number, "
                             "a word or \">=4\"" % (k,))
        out['params'][k] = v
    return out

def parse_hardware(val):
    """(needs, error) for "hardware": a plain list means requires;
    (None, None) when absent"""
    if val is None:
        return None, None
    try:
        return _needs(val, HARDWARE_KEYS, 'hardware'), None
    except ValueError as e:
        return None, str(e)

def parse_parts(val):
    """(file -> needs, error) for "parts": config files inside the plugin
    (not plugin.cfg), each with requires, requires_any, params (no
    devices: a plugin for one printer says so at the top)"""
    if val is None:
        return None, None
    if not isinstance(val, dict):
        return None, "a table of \"file.cfg\": {\"requires\": [...]}"
    out = {}
    for fn, needs in val.items():
        if not PART_RE.match(fn) or '..' in fn.split('/') or \
                fn == 'plugin.cfg':
            return None, "%s: a .cfg file inside the plugin" % (fn,)
        try:
            out[fn] = _needs(needs, PART_KEYS, 'a part')
        except ValueError as e:
            return None, "%s: %s" % (fn, e)
    return out, None

def declare_fields(data):
    """(key, value, error) for each of DECLARE_KEYS in a plugin.json or a
    catalog entry; a malformed one's value is None"""
    return [('devices',) + parse_devices(data.get('devices')),
            ('hardware',) + parse_hardware(data.get('hardware')),
            ('parts',) + parse_parts(data.get('parts'))]

def parse_param(val):
    """(op, value) for a "params" value: a bare number or version means
    at least (">="); None when it isn't one"""
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return ('>=', val)
    if not isinstance(val, str):
        return None
    m = PARAM_RE.match(val)
    if m is None:
        return None
    op, v = m.group(1), m.group(2)
    num = _number(v)
    if op is None:
        return ('>=', num) if num is not None else ('==', v)
    if op in ('>=', '<=', '>', '<') and num is None:
        return None
    return (op, num if num is not None else v)

def _number(text):
    try:
        return float(text) if '.' in text else int(text)
    except ValueError:
        return None

def read_features_file(path=FEATURES_FILE):
    """The features an owner can add (the registry's addable, from the
    build's features.json); empty when it can't be read (nothing counts
    as addable then)"""
    try:
        data = json.loads(read_regular(path))
        feats = data['features']
        return frozenset(n for n, e in feats.items()
                         if isinstance(e, dict) and e.get('addable') is True)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return frozenset()

def read_device(device_file=DEVICE_JSON, features_file=DEVICE_FEATURES,
                registry_file=FEATURES_FILE):
    """The printer, for the plugin rules: id, ad5x (True on the AD5X,
    where nothing of the rules changes anything), compatible, features
    (name -> True, False, or None for a "runtime" one with no answer yet
    in features_file), params (feature -> its parameters) and addable.
    Without a usable device_file: the AD5X with its own features and
    parameters (AD5X_FEATURES, AD5X_FEATURE_PARAMS; source 'none')."""
    try:
        dev = json.loads(read_regular(device_file, 1 << 16))
        if not isinstance(dev, dict) or not isinstance(dev.get('id'), str) \
                or not isinstance(dev.get('features'), dict):
            raise ValueError("not a device.json")
    except (OSError, ValueError):
        return {'id': AD5X_ID, 'ad5x': True,
                'compatible': list(AD5X_COMPATIBLE),
                'features': dict(AD5X_FEATURES),
                'params': {k: dict(v)
                           for k, v in AD5X_FEATURE_PARAMS.items()},
                'addable': read_features_file(registry_file),
                'probe_config': '', 'source': 'none'}
    try:
        found = json.loads(read_regular(features_file, 1 << 16))
        if not isinstance(found, dict):
            found = {}
    except (OSError, ValueError):
        found = {}
    feats = {}
    for name, val in dev['features'].items():
        if val == "runtime":
            ans = found.get(name)
            feats[name] = ans if isinstance(ans, bool) else None
        else:
            feats[name] = val is True
    comp = dev.get('compatible')
    if not isinstance(comp, list) or not all(isinstance(c, str)
                                             for c in comp):
        comp = list(AD5X_COMPATIBLE) if dev['id'] == AD5X_ID else []
    params = dev.get('feature_params')
    if not isinstance(params, dict):
        params = {}
    # plugin API 1.23: the stock probe file the probe slot includes
    probe = dev.get('probe_config')
    if not isinstance(probe, str) or not probe.startswith('/') \
            or not probe.endswith('.cfg'):
        probe = ''
    return {'id': dev['id'], 'ad5x': dev['id'] == AD5X_ID,
            'probe_config': probe,
            'compatible': list(comp), 'features': feats,
            'params': {k: v for k, v in params.items()
                       if isinstance(v, dict)},
            'addable': read_features_file(registry_file),
            'source': 'device.json'}

def devices_match(devices, device):
    """Whether a "devices" list names this printer: "*", or any entry of
    its compatible list; no list: any printer (hardware decides)"""
    if devices is None:
        return True
    return ANY_DEVICE in devices or any(c in device['compatible']
                                         for c in devices)

def catalog_hidden(entry, device):
    """Whether this printer leaves a catalog entry out (owner 2026-12-13):
    on the AD5X, an entry whose "devices" names other printers only (not
    "flashforge,ad5x", not "*"). An entry without "devices" (an older
    list, or hardware only) stays, and so does every entry on any other
    printer, which sorts them instead (sort_plugin)."""
    return bool(device['ad5x']) and entry.get('devices') is not None \
        and not devices_match(entry['devices'], device)

def shown_catalog(catalog, device):
    """The catalog (read_catalog) as this printer offers it: its entries
    without the ones catalog_hidden leaves out. The plugin list, the
    status (the screen, Moonraker's update entries), INSTALL_PLUGIN,
    UPDATE_PLUGIN's pin and the update notices all read this."""
    return {n: e for n, e in catalog.items()
            if not catalog_hidden(e, device)}

def _param_holds(op, want, have):
    if op == '==':
        return have == want
    if op == '!=':
        return have != want
    if isinstance(have, bool) or not isinstance(have, (int, float)):
        return False
    return {'>=': have >= want, '<=': have <= want, '>': have > want,
            '<': have < want}[op]

def needs_choices(needs, device):
    """(choices, pending, addable) for requires / requires_any / params on
    this printer: choices, the needs that don't hold, each a list of its
    alternatives (["power.relay"], ["probe.load_cell", "probe.eddy"] for a
    requires_any group, ["filament.lanes.count >= 4"]; a parameter
    device.json doesn't publish for a feature it has is missing too);
    pending, the features not known yet (a "runtime" feature without an
    answer, and a parameter of one); addable, whether every missing need
    could be fitted (a requires_any group when one of its choices could, a
    parameter when its feature could; never a parameter the printer's
    feature doesn't publish: the owner can't add that)."""
    feats, can_add = device['features'], device['addable']
    choices, pending, addable = [], [], True
    for name in needs.get('requires', []):
        have = feats.get(name, False)
        if have is None:
            pending.append(name)
        elif not have:
            choices.append([name])
            addable &= name in can_add
    for group in needs.get('requires_any', []):
        haves = [feats.get(n, False) for n in group]
        if any(h is True for h in haves):
            continue
        if any(h is None for h in haves):
            pending.extend(n for n, h in zip(group, haves) if h is None)
            continue
        choices.append(list(group))
        addable &= any(n in can_add for n in group)
    for key, val in sorted(needs.get('params', {}).items()):
        feat, _, pname = key.rpartition('.')
        op, want = parse_param(val)
        have_feat = feats.get(feat, False)
        params = device['params'].get(feat, {})
        if have_feat is None:
            pending.append(key)
        elif have_feat and pname not in params:
            choices.append(["%s %s %s" % (key, op, want)])
            addable = False
        elif not have_feat or not _param_holds(op, want, params[pname]):
            choices.append(["%s %s %s" % (key, op, want)])
            addable &= feat in can_add
    return choices, pending, addable

def choice_text(choice):
    """A missing need as English text (console messages, the status's
    missing): its alternatives joined with "or" ("a or b")"""
    return " or ".join(choice)

def needs_check(needs, device):
    """(missing, pending, addable) as needs_choices, each missing need as
    one English text ("power.relay", "probe.load_cell or probe.eddy",
    "filament.lanes.count >= 4")"""
    choices, pending, addable = needs_choices(needs, device)
    return [choice_text(c) for c in choices], pending, addable

def sort_plugin(devices, hardware, device):
    """The plugin list's group for a plugin on this printer (device
    support spec section 5, owner 2026-12-10): a dict with
      group    'fits' (devices match, requires hold), 'addable' (devices
               match, every need that doesn't hold could be fitted:
               "Needs extra hardware") or 'other' (made for another
               printer, or a need that can't be fitted: hidden behind
               "Show plugins for other printers")
      missing  the needs that don't hold, as English text ("a or b")
      missing_choices  the same needs, each a list of its alternatives
               (["a", "b"] for a requires_any group, one item otherwise):
               for a screen that joins them in its own language
      reason   'device' (made for another printer), 'hardware' (not for
               this printer's hardware) or '' (fits, addable)
      pending  features not known yet (a probe hasn't answered): they
               don't change the group; enabling waits for them
      uses_missing  "uses" this printer lacks (only for "works better
               with"; uses never filter)
    A plugin that declares nothing fits (who it is for is the
    confirmation's business, not the group's)."""
    out = {'group': 'fits', 'missing': [], 'missing_choices': [],
           'reason': '', 'pending': [], 'uses_missing': []}
    if hardware is not None:
        out['uses_missing'] = [u for u in hardware.get('uses', [])
                               if device['features'].get(u) is not True]
    if not devices_match(devices, device):
        out.update(group='other', reason='device')
        return out
    if hardware is None:
        return out
    choices, pending, addable = needs_choices(hardware, device)
    out.update(missing=[choice_text(c) for c in choices],
               missing_choices=choices, pending=pending)
    if choices:
        out.update(group='addable' if addable else 'other',
                   reason='' if addable else 'hardware')
    return out

# Confirmations (plugin API 1.22): on a printer that isn't the AD5X, a
# plugin that doesn't say it is for this printer stays off until its owner
# confirms it (ENABLE_PLUGIN NAME= FORCE=1). Kept in the user plugin
# folder (klipper's; /data/ad5x is root's), plugin -> the key of the copy
# confirmed (plugin_key): asked again when the plugin changes. Root keeps
# its own marker of the key in its copy of root/ (lib/plugin-root.sh:
# boot scripts run only while the plugin is that copy).
CONFIRM_NAME = ".confirmed.json"
CONFIRM_KEY_RE = re.compile(r"^(commit:[0-9a-f]{40}|files:[0-9a-f]{64})$")
# What the owner is told (spec section 5): a plugin that names no printer
# and no hardware, and one made for other printers only
CONFIRM_TEXT = {
    'undeclared': "This plugin doesn't say it supports this printer. It "
                  "may have been made for the AD5X. Check its pins and "
                  "settings first.",
    'other': "Made for %s. It may drive the wrong pins on this printer.",
}
# Printers' names for that text (others: the compatible name itself)
PRINTER_NAMES = {'flashforge,ad5x': "AD5X",
                 'flashforge,creator5': "Creator 5",
                 'elegoo,neptune4max': "Neptune 4 Max"}

def files_hash(plugin_dir):
    """sha256 over the plugin's files as lib/plugin-root.sh's pr_key
    makes it: each regular file (no links, nothing in .git, no
    __pycache__ contents) as a sha256sum line ("HASH  ./path"), lines in
    byte order, the whole hashed. OSError when a file can't be read."""
    paths = []
    for top, dirs, files in os.walk(plugin_dir):
        rel_top = os.path.relpath(top, plugin_dir)
        parts = [] if rel_top == '.' else rel_top.split(os.sep)
        if '.git' in parts or '__pycache__' in parts:
            dirs[:] = []
            continue
        for fn in files:
            full = os.path.join(top, fn)
            if fn == '.git' or not stat.S_ISREG(os.lstat(full).st_mode):
                continue
            paths.append("./" + "/".join(parts + [fn]))
    out = hashlib.sha256()
    for p in sorted(paths, key=lambda s: s.encode('utf-8',
                                                   'surrogateescape')):
        h = hashlib.sha256()
        with open(os.path.join(plugin_dir, *p[2:].split('/')), 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 16), b''):
                h.update(chunk)
        out.update(("%s  %s\n" % (h.hexdigest(), p)).encode(
            'utf-8', 'surrogateescape'))
    return out.hexdigest()

def plugin_key(info):
    """The key of the plugin's copy a confirmation is for: its git commit
    ("commit:..."), or for a copy without git a hash of its files
    ("files:..."); '' when it can't be made"""
    if info.get('commit'):
        return 'commit:' + info['commit']
    try:
        return 'files:' + files_hash(info['dir'])
    except OSError:
        return ''

def read_confirmed(path):
    """plugin -> the confirmed key ({} when missing or unusable)"""
    try:
        data = json.loads(read_regular(path))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str)
            and isinstance(v, str) and CONFIRM_KEY_RE.match(v)}

def confirm_kind(info, device):
    """'' when the plugin runs on this printer without a confirmation
    (always on the AD5X), else why it needs one: 'undeclared' (no
    devices, no hardware) or 'other' (devices name other printers only)"""
    if device['ad5x']:
        return ''
    if not info['declared']:
        return 'undeclared'
    if not devices_match(info['devices'], device):
        return 'other'
    return ''

def made_for(devices):
    """Who a "devices" list is for, in English: "the AD5X", "the AD5X or
    the Creator 5", "another printer" when it names none ("*" left out)"""
    names = ["the " + PRINTER_NAMES.get(d, d) for d in devices or ()
             if d != ANY_DEVICE]
    return " or ".join(names) or "another printer"

def confirm_text(info):
    """What the owner reads before confirming"""
    if info['confirm'] == 'other':
        return CONFIRM_TEXT['other'] % (made_for(info['devices']),)
    return CONFIRM_TEXT['undeclared']

NO_PROBE_SLOT = ("provides the printer's probe, and this printer's config "
                 "has no probe slot (docs/plugin-api.md \"Probe plugins\")")

def gate_reason(info, device):
    """Why the plugin can't run on this printer now (plan skips it,
    ENABLE_PLUGIN refuses it), or None. Never on the AD5X. A need that
    doesn't hold (FORCE=1 doesn't change that), then a confirmation not
    given for this copy, then a feature not known yet (enabling waits)."""
    if device['ad5x']:
        return None
    missing, pending, _ = needs_check(info['hardware'] or {}, device)
    if missing:
        return "needs %s; this printer has none" % (", ".join(missing),)
    if info['confirm'] and not info['confirmed']:
        return ("not confirmed for this printer: %s To run it anyway: "
                "ENABLE_PLUGIN NAME=%s FORCE=1" % (confirm_text(info),
                                                   info['name']))
    if pending:
        return "waiting for %s to be detected" % (", ".join(pending),)
    return None

def origin_url(plugin_dir):
    """The git install's remote.origin.url, read from .git/config (root
    reads it too); '' when there is none"""
    try:
        text = read_regular(os.path.join(plugin_dir, '.git', 'config'))
    except (OSError, ValueError):
        return ''
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('['):
            inside = line.replace(' ', '').lower() == '[remote"origin"]'
        elif inside and '=' in line:
            k, v = line.split('=', 1)
            if k.strip().lower() == 'url':
                return v.strip()
    return ''

def declaration(info, entry):
    """The plugin's effective declaration (plugin API 1.22): (devices,
    hardware, parts, source). A catalog install (pinned, from the entry's
    repository) takes each field its catalog entry carries ("catalog"),
    the rest from plugin.json ("plugin"); a legacy plugin's plugin.json
    fields don't count (read_metadata doesn't read them)."""
    out = {k: info.get(k) for k in DECLARE_KEYS}
    source = 'plugin' if any(v is not None for v in out.values()) else None
    if entry and info.get('pinned') and same_repo(
            origin_url(info['dir']), entry['url']):
        for k in DECLARE_KEYS:
            if entry.get(k) is not None:
                out[k] = entry[k]
                source = 'catalog'
    return out['devices'], out['hardware'], out['parts'], source

def parse_module_dirs(val):
    """(folders, error) for plugin.json module_dirs: a list of folders
    inside the plugin, relative to it, '/' separated ("AFC/extras"). Each
    part matches MODULE_DIR_PART_RE (so no "..", no hidden folders, no
    spaces); no absolute paths; not extras/, python/, moonraker/ or root/
    or a folder in them (MODULE_DIRS_KEPT); at most MODULE_DIRS_MAX.
    ([], None) when the key is absent."""
    if val is None:
        return [], None
    if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
        return [], "must be a list of folder names"
    if len(val) > MODULE_DIRS_MAX:
        return [], "at most %d folders" % (MODULE_DIRS_MAX,)
    out = []
    for v in val:
        parts = [p for p in v.split('/') if p not in ('', '.')]
        if v.startswith('/') or not parts or not all(
                MODULE_DIR_PART_RE.match(p) for p in parts):
            return [], "'%s' is not a folder inside the plugin" % (v,)
        if parts[0] in MODULE_DIRS_KEPT:
            return [], "'%s': %s/ has its own use in a plugin" % (
                v, parts[0])
        rel = '/'.join(parts)
        if rel not in out:
            out.append(rel)
    return out, None

def parse_hosts(val):
    """plugin.json hosts (1.13): the Klipper hosts the plugin is written
    for, the known names (HOSTS) in its order, each once; None (the
    default rules, kiln_host_problem) when absent, not a list of names or
    without a known one. tools/check_plugin.py reports what is wrong with
    it; here an unknown name is ignored."""
    if not isinstance(val, list):
        return None
    out = []
    for v in val:
        if isinstance(v, str) and v in HOSTS and v not in out:
            out.append(v)
    return out or None

def inside(path, base):
    """Whether path, with links followed, is base or inside it."""
    real, top = os.path.realpath(path), os.path.realpath(base)
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)

def module_dirs(plugin_dir):
    """The plugin's extra module folders (plugin.json module_dirs) as
    absolute paths, whether they exist or not; [] when plugin.json has none
    or can't be read."""
    meta = read_metadata(plugin_dir, os.path.basename(plugin_dir))
    return [os.path.join(plugin_dir, *d.split('/'))
            for d in meta['module_dirs']]

def unknown_keys(data):
    """plugin.json keys this plugin manager doesn't read, sorted."""
    return sorted(k for k in data if k not in PLUGIN_JSON_KEYS)

def cfg_error(path):
    """Why Klipper's config parser would stop on a plugin.cfg (comments
    cut at '#' and parsed as Klipper does), or None. Includes inside it
    aren't followed."""
    try:
        text = read_regular(path)
    except (OSError, ValueError) as e:
        return "plugin.cfg: %s" % (e,)
    text = "\n".join(line.split('#', 1)[0] for line in text.split('\n'))
    parser = configparser.RawConfigParser(
        strict=False, inline_comment_prefixes=(';', '#'))
    try:
        parser.read_string(text, path)
    except configparser.Error as e:
        return "plugin.cfg doesn't parse: %s" % (
            " ".join(str(e).split())[:200],)
    return None

def extras_modules(ext_dir):
    """(module name, file name) for each module (<name>.py) and package
    (<name>/__init__.py) in a plugin's extras/, by file name. The loader
    takes only names that match MODULE_RE."""
    out = []
    for fn in sorted(os.listdir(ext_dir)):
        if fn.endswith('.py') and os.path.isfile(os.path.join(ext_dir, fn)):
            out.append((fn[:-3], fn))
        elif os.path.isfile(os.path.join(ext_dir, fn, '__init__.py')):
            out.append((fn, fn))
    return out

def is_official(name, source, catalog):
    """Kiln OS's own plugin: shipped with the image, or a catalog entry
    (read_catalog) from one of Kiln's own repositories."""
    if source == 'shipped':
        return True
    entry = catalog.get(name)
    return bool(entry) and entry['url'].startswith(OFFICIAL_URL_PREFIXES)

def cfg_files(plugin_dir, parts=()):
    """A plugin's config files: plugin.cfg, then the given parts (plugin
    API 1.22, file names inside the plugin)"""
    return [os.path.join(plugin_dir, 'plugin.cfg')] + [
        os.path.join(plugin_dir, *fn.split('/')) for fn in parts]

def parts_cfg_error(plugin_dir, parts):
    """cfg_error for each part file there is (a part Klipper would read
    stops it as plugin.cfg would), naming the part; None when all parse"""
    for fn in sorted(parts or ()):
        path = os.path.join(plugin_dir, *fn.split('/'))
        if not os.path.isfile(path):
            continue
        err = cfg_error(path)
        if err:
            return err.replace("plugin.cfg", fn, 1)
    return None

def reserved_names(plugin_dir, probe=False, parts=()):
    """Where a plugin uses a name kept for Kiln OS (RESERVED_PREFIXES), as
    the loader reads it: extras/ modules and packages, Moonraker
    components, plugin.cfg sections ([kiln_x], [ad5x_x name]) and macros
    ([gcode_macro KILN_X], any case, leading _ ignored). A list of
    "extras/kiln_x.py", "moonraker/components/kiln_x.py",
    "plugin.cfg [kiln_x]"; [] when there is none. probe: the plugin
    provides the probe (plugin API 1.23), its hook macros (PROBE_HOOKS)
    are fine. parts: its part files (plugin API 1.22), checked as
    plugin.cfg is."""
    out = []
    for ext in [os.path.join(plugin_dir, 'extras')] + module_dirs(plugin_dir):
        if os.path.isdir(ext):
            rel = os.path.relpath(ext, plugin_dir).replace(os.sep, '/')
            out += ["%s/%s" % (rel, fn) for mod, fn in extras_modules(ext)
                    if MODULE_RE.match(mod)
                    and mod.lower().startswith(RESERVED_PREFIXES)]
    comps = os.path.join(plugin_dir, 'moonraker', 'components')
    for mod in _module_names(comps):
        if mod.lower().startswith(RESERVED_PREFIXES):
            fn = mod + '.py' if os.path.isfile(
                os.path.join(comps, mod + '.py')) else mod
            out.append("moonraker/components/%s" % (fn,))
    for label, path in zip(['plugin.cfg'] + list(parts),
                           cfg_files(plugin_dir, parts)):
        for sec in _cfg_sections(path):
            words = sec.split()
            name = words[0].lower()
            if name == 'gcode_macro' and len(words) > 1:
                name = words[1].lower().lstrip('_')
                if probe and words[1].lower() in PROBE_HOOKS:
                    continue
            if name.startswith(RESERVED_PREFIXES):
                out.append("%s [%s]" % (label, sec))
    return out

def reserved_error(names):
    """The plugin's error for reserved_names(), None when there are none."""
    if not names:
        return None
    return ("uses names kept for Kiln OS and its official plugins (%s): %s; "
            "start them with the plugin's name" % (
                ", ".join(RESERVED_PREFIXES), ", ".join(names)))

def is_core_module(mod, core_dir):
    """Whether Klipper's extras (core_dir) already have this module, in
    any case (plugin API 1.7: a plugin's Heaters would be taken for
    Klipper's heaters)."""
    try:
        names = os.listdir(core_dir)
    except OSError:
        return False
    low = mod.lower()
    for fn in names:
        if fn.lower() == low + '.py' or (fn.lower() == low and os.path.isdir(
                os.path.join(core_dir, fn))):
            return True
    return False

def scan(shipped_dir=SHIPPED_DIR, user_dir=USER_DIR,
         roots_dir=PLUGINS_ROOT_DIR, catalog_file=CATALOG_FILE,
         catalog_download=None, device=None):
    """name -> info for every directory holding a plugin.cfg; user plugins
    replace shipped ones of the same name. 'root': the plugin has root
    scripts; 'root_installed': root has its copy of them (roots_dir).
    'official': shipped, or from Kiln's own repositories (catalog_file);
    any other plugin with names kept for Kiln OS gets an 'error'.
    'update' (plugin API 1.17): installed pinned and the catalog names
    another commit (UPDATE_PLUGIN moves it there).
    Plugin API 1.22, on this printer (device, default read_device()):
    'sort' (sort_plugin), 'confirm' (confirm_kind), 'confirm_key' and
    'confirmed' (the owner confirmed this copy, CONFIRM_NAME in
    user_dir), 'blocked' (gate_reason: plan skips it)."""
    found = {}
    if device is None:
        device = read_device()
    # The whole list says which plugins are Kiln's own (is_official); the
    # entries this printer offers (shown_catalog) give pins and updates
    catalog = read_catalog(catalog_file, catalog_download)
    shown = shown_catalog(catalog, device)
    confirmed = read_confirmed(os.path.join(user_dir, CONFIRM_NAME))
    for source, base in (("shipped", shipped_dir), ("user", user_dir)):
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for name in names:
            d = os.path.join(base, name)
            if not NAME_RE.match(name) or not os.path.isfile(
                    os.path.join(d, 'plugin.cfg')):
                continue
            info = read_metadata(d, name)
            if not info['error']:
                info['error'] = cfg_error(os.path.join(d, 'plugin.cfg')) \
                    or parts_cfg_error(d, info.get('parts') or {})
            official = is_official(name, source, catalog)
            if not info['error'] and not official:
                info['error'] = reserved_error(reserved_names(
                    d, 'probe' in info['provides'],
                    sorted(info.get('parts') or {})))
            info.update({
                'dir': d, 'source': source, 'official': official,
                'compatible': api_compatible(info['requires_os']),
                'extras': os.path.isdir(os.path.join(d, 'extras')),
                'module_dirs': [os.path.join(d, *m.split('/'))
                                for m in info['module_dirs']],
                'moonraker': os.path.isfile(os.path.join(d,
                                                         'moonraker.conf')),
                'python': os.path.isdir(os.path.join(d, 'python')),
                'components': os.path.isdir(os.path.join(
                    d, 'moonraker', 'components')),
                'root': has_root(d),
                'root_installed': os.path.isdir(os.path.join(roots_dir,
                                                             name)),
                # plugin API 1.11: installed pinned from the catalog
                'pinned': source == 'user' and is_pinned(d)})
            entry = shown.get(name)
            # plugin API 1.17: the checked-out commit of a git install
            # ("" otherwise), and whether the catalog moved its pin
            info['commit'] = head_commit(d) if source == 'user' else ''
            info['update'] = bool(
                info['pinned'] and entry and entry['commit'] and
                info['commit'] not in ('', entry['commit']))
            # plugin API 1.22: which printers (declaration). Legacy: written
            # for the older rules and not tagged by the catalog. Declared:
            # it names its printers or its hardware
            devices, hardware, parts, decl = declaration(info, entry)
            info.update({'devices': devices, 'hardware': hardware,
                         'parts': parts, 'declared_by': decl,
                         'legacy': is_legacy(info['requires_os'])
                         and decl != 'catalog',
                         'declared': devices is not None
                         or hardware is not None})
            info['sort'] = sort_plugin(devices, hardware, device)
            info['confirm'] = confirm_kind(info, device)
            info['confirm_key'] = plugin_key(info) if info['confirm'] \
                else ''
            info['confirmed'] = bool(
                info['confirm_key']
                and confirmed.get(name) == info['confirm_key'])
            info['blocked'] = gate_reason(info, device)
            if not info['blocked'] and 'probe' in info['provides'] \
                    and not device.get('probe_config'):
                # plugin API 1.23: nowhere for its probe to go
                info['blocked'] = NO_PROBE_SLOT
            info['parts_on'] = parts_on(info, device)
            found[name] = info
    return found

def read_enabled(plugins_file):
    """(enabled names in file order, lines); a missing file is empty
    (lines None). Anything but a readable regular file counts as missing,
    with a warning."""
    try:
        lines = read_regular(plugins_file).splitlines()
    except FileNotFoundError:
        return [], None
    except (OSError, ValueError) as e:
        logging.warning("ad5x_plugins: %s unusable, no plugins enabled: %s",
                        plugins_file, e)
        return [], None
    names = []
    for line in lines:
        m = INCLUDE_RE.match(line)
        if m is not None and m.group('name') not in names:
            names.append(m.group('name'))
    return names, lines

def ifs_klipper(flag=None):
    """Whether the IFS answered as Klipper at this boot (flag, default
    IFS_KLIPPER_FLAG as it is when called: S61klipper's script mode)."""
    return os.path.exists(IFS_KLIPPER_FLAG if flag is None else flag)

def plan(names, found, dirs=None, ifs_flag=None):
    """(the enabled plugins that run, in plugins.cfg order; name -> why
    each other enabled plugin is skipped). Skipped: missing, a bad
    plugin.json or plugin.cfg, requires_os that doesn't fit, a required
    plugin that isn't loaded (also when it is skipped itself), a conflict
    with a plugin listed before it, owns_ifs while the IFS doesn't answer
    as Klipper (ifs_flag missing, ifs_klipper) or when a plugin listed
    before it drives the IFS already (only one can), a second plugin that
    provides the probe (plugin API 1.23) or the lanes (1.27)."""
    skipped = {}
    on_klipper = None
    for name in names:
        info = found.get(name)
        if info is None:
            skipped[name] = "enabled but missing (no plugin.cfg in %s)" % (
                " or ".join(dirs or ("the plugin folders",)),)
        elif info['error']:
            skipped[name] = info['error']
        elif not info['compatible']:
            skipped[name] = "needs plugin API %s, this system has %s" % (
                info['requires_os'], PLUGIN_API_VERSION)
        elif info.get('blocked'):
            # plugin API 1.22: not for this printer (never on the AD5X)
            skipped[name] = info['blocked']
        elif info['owns_ifs']:
            if on_klipper is None:
                on_klipper = ifs_klipper(ifs_flag)
            if not on_klipper:
                skipped[name] = IFS_NOT_KLIPPER
    while True:
        active = [n for n in names if n not in skipped]
        for i, name in enumerate(active):
            info = found[name]
            missing = [r for r in info['requires'] if r not in active]
            clash = [c for c in active[:i] if c in info['conflicts']
                     or name in found[c]['conflicts']]
            owner = [c for c in active[:i]
                     if info['owns_ifs'] and found[c]['owns_ifs']]
            role = [(r, c) for r in info['provides'] for c in active[:i]
                    if r in found[c]['provides']]
            if missing:
                skipped[name] = "needs plugin %s, which is not loaded" % (
                    ", ".join(missing),)
                break
            if clash:
                skipped[name] = ("conflicts with %s, listed before it in "
                                 "plugins.cfg" % (", ".join(clash),))
                break
            if owner:
                skipped[name] = ("drives the IFS, and so does %s, listed "
                                 "before it in plugins.cfg; only one plugin "
                                 "can" % (owner[0],))
                break
            if role:
                skipped[name] = ("provides the %s, and so does %s, "
                                 "listed before it in plugins.cfg; only one "
                                 "plugin can" % (ROLE_NAMES[role[0][0]],
                                                 role[0][1]))
                break
        else:
            return active, skipped

def active_path(plugins_file):
    return os.path.join(os.path.dirname(plugins_file), ACTIVE_NAME)

def parts_on(info, device):
    """The plugin's parts (plugin API 1.22) that load on this printer:
    the files there whose needs hold; a feature not known yet leaves its
    part out until it is. Decided at every write of plugins-active.cfg."""
    out = []
    for fn, needs in sorted((info.get('parts') or {}).items()):
        missing, pending, _ = needs_check(needs, device)
        if missing or pending:
            continue
        if os.path.isfile(os.path.join(info['dir'], *fn.split('/'))):
            out.append(fn)
    return out

def active_text(lines, skipped, found=None):
    """plugins-active.cfg: plugins.cfg's lines, a skipped plugin's include
    line commented out with the reason; under a plugin's line, its parts
    that load on this printer (parts_on, plugin API 1.22)."""
    out = ACTIVE_HEADER.splitlines()
    for line in lines or []:
        m = INCLUDE_RE.match(line)
        if m is not None and m.group('name') in skipped:
            out.append("# skipped (%s): %s" % (
                " ".join(skipped[m.group('name')].split()), line.strip()))
            continue
        out.append(line)
        info = (found or {}).get(m.group('name')) if m is not None else None
        if info is not None and os.path.dirname(m.group('path')) == \
                info['dir']:
            out.extend("[include %s/%s]" % (info['dir'], fn)
                       for fn in info.get('parts_on', ()))
    return "\n".join(out) + "\n"

def probe_path(plugins_file):
    return os.path.join(os.path.dirname(plugins_file), PROBE_NAME)

def probe_providers(names, found):
    """The plugins in names that provide the probe (plugin API 1.23)"""
    return [n for n in names if n in found
            and 'probe' in found[n].get('provides', ())]

def probe_text(device, enabled, active, skipped, found):
    """probe-active.cfg (plugin API 1.23), None on a printer without a
    probe slot: the stock probe file's include, or with a plugin that
    provides the probe running, the old hook names as aliases; an enabled
    provider that can't run leaves the slot empty (Klipper's start then
    stops at [kiln_plugins]: the stock probe in its place could drive the
    nozzle into the bed)."""
    stock = device.get('probe_config') if device else ''
    if not stock:
        return None
    out = PROBE_HEADER.splitlines()
    running = probe_providers(active, found)
    wanted = probe_providers(enabled, found)
    if running:
        out.append("# The probe: plugin %s" % (running[0],))
        for old, new in PROBE_ALIASES:
            out += ["", "[gcode_macro %s]" % (old,),
                    "description: Old name of %s" % (new,),
                    "gcode:", "    %s {rawparams}" % (new,)]
    elif wanted:
        out.append("# The probe: plugin %s, which can't run (%s); Kiln's "
                   "stock probe is left out" % (
                       wanted[0], " ".join(skipped.get(
                           wanted[0], "skipped").split())))
    else:
        out.append("[include %s]" % (stock,))
    return "\n".join(out) + "\n"

# plugin API 1.23: a probe plugin's sections of printer.cfg's SAVE_CONFIG
# block (plugin.json saved_sections)
def autosave_lines(lines):
    """The lines of a SAVE_CONFIG block (each "#*#" or "#*# ...", as
    Klipper reads them): (lines before the first section, [(section key,
    its lines without the "#*#" lines after it)]). ValueError on a line
    Klipper wouldn't read."""
    pre, chunks = [], []
    for line in lines:
        if not line.startswith("#*#") or (len(line) >= 4
                                          and not line.startswith("#*# ")):
            raise ValueError("a line in the SAVE_CONFIG block that isn't "
                             "Klipper's: %r" % (line[:40],))
        name = line[4:].strip()
        if name.startswith("[") and name.endswith("]"):
            chunks.append((section_key(name[1:-1]), [line]))
        elif chunks:
            chunks[-1][1].append(line)
        else:
            pre.append(line)
    for _, chunk in chunks:
        while len(chunk) > 1 and chunk[-1].rstrip() == "#*#":
            chunk.pop()
    return pre, chunks

def split_autosave(text):
    """printer.cfg as (everything up to and with Klipper's SAVE_CONFIG
    marker, untouched; its block as autosave_lines gives it), or (text,
    None) without a block. ValueError when Klipper wouldn't read the
    block either (its checks in configfile.py _find_autosave_data)."""
    pos = text.find(AUTOSAVE_HEADER)
    if pos < 0:
        if "\n#*# " in text:
            raise ValueError("#*# lines without Klipper's SAVE_CONFIG marker")
        return text, None
    head = text[:pos + len(AUTOSAVE_HEADER)]
    body = text[len(head):]
    if "\n#*# " in text[:pos] or AUTOSAVE_HEADER.strip() in body:
        raise ValueError("the SAVE_CONFIG block is damaged")
    body = body.rstrip("\n")
    return head, autosave_lines(body.split("\n") if body else [])

def join_autosave(head, block):
    """split_autosave's parts back as text, the block in Klipper's format
    (one "#*#" line between sections)"""
    pre, chunks = block
    lines = list(pre)
    if chunks:
        lines.append("\n#*#\n".join("\n".join(c) for k, c in chunks))
    return head + ("\n".join(lines) + "\n" if lines else "")

def take_sections(text, keys):
    """printer.cfg's text without the SAVE_CONFIG sections named in keys
    (section_key): (new text, [(key, lines)] taken, the key of the section
    that followed the first one taken or ""). Nothing above the block
    changes. ValueError as split_autosave."""
    head, block = split_autosave(text)
    if block is None:
        return text, [], ""
    pre, chunks = block
    taken = [c for c in chunks if c[0] in keys]
    if not taken:
        return text, [], ""
    kept = [c for c in chunks if c[0] not in keys]
    after = chunks[chunks.index(taken[0]) + 1:]
    nxt = next((k for k, c in after if k not in keys), "")
    return join_autosave(head, (pre, kept)), taken, nxt

def put_sections(text, taken, nxt=""):
    """printer.cfg's text with the sections taken (take_sections) in its
    SAVE_CONFIG block again: before the section nxt when it is there, else
    at its end; a block with Klipper's marker is added at the end of the
    file when there is none. ValueError as split_autosave."""
    head, block = split_autosave(text)
    if block is None:
        head = text + ("" if not text or text.endswith("\n") else "\n") \
            + AUTOSAVE_HEADER
        block = ([], [])
    pre, chunks = block
    at = next((i for i, c in enumerate(chunks) if c[0] == nxt),
              len(chunks)) if nxt else len(chunks)
    return join_autosave(head, (pre, chunks[:at] + list(taken)
                                + chunks[at:]))

def saved_text(name, config_file, taken, nxt, when):
    """A plugin's moved-aside sections file (SAVED_DIR_NAME/<name>.cfg)"""
    out = ["# Kiln OS: plugin %s's calibration, the SAVE_CONFIG sections"
           % (name,),
           "# Klipper saved for it in %s, moved here when the"
           % (config_file,),
           "# plugin was turned off (%s). ENABLE_PLUGIN NAME=%s puts them"
           % (when, name),
           "# back. docs/plugin-api.md \"Probe plugins\"."]
    if nxt:
        out.append("# next: %s" % (nxt,))
    out.append("\n#*#\n".join("\n".join(c) for k, c in taken))
    return "\n".join(out) + "\n"

def read_saved(text):
    """saved_text's file: ([(key, lines)], next)"""
    nxt = ""
    lines = []
    for line in text.split("\n"):
        if line.startswith("# next: "):
            nxt = section_key(line[len("# next: "):])
        elif line.startswith("#*#"):
            lines.append(line)
    return autosave_lines(lines)[1], nxt

def split_tuning_probe(text):
    """A tuning file's (or a kept file's) text as (its lines without the
    [probe] sections, the [probe] sections' lines, [] when none; lines
    before the first section stay with the file)"""
    kept, section, inside = [], [], False
    for line in text.split("\n"):
        m = re.match(r"^\s*\[([^]]+)\]", line)
        if m:
            inside = section_key(m.group(1)) == 'probe'
        (section if inside else kept).append(line)
    while section and not section[-1].strip():
        section.pop()
    return kept, section

def read_printer_cfg(path):
    """printer.cfg's text for an edit; ValueError when too big to be
    sure of all of it"""
    text = read_regular(path, PRINTER_CFG_LIMIT + 1)
    if len(text.encode("utf-8")) > PRINTER_CFG_LIMIT:
        raise ValueError("bigger than %d bytes" % (PRINTER_CFG_LIMIT,))
    return text

def effective_lines(text):
    """The lines Klipper acts on (no comments, no blank lines)."""
    return [l.strip() for l in (text or "").splitlines()
            if l.strip() and not l.lstrip().startswith(('#', ';'))]

def write_active(plugins_file, shipped_dir=SHIPPED_DIR, user_dir=USER_DIR,
                 found=None, catalog_file=CATALOG_FILE, ifs_flag=None,
                 device=None):
    """Write plugins-active.cfg from plugins.cfg as it is now. Returns
    (active names, skipped, the file's text before (None when it wasn't
    there), its text now). OSError when it can't be written."""
    if device is None:
        device = read_device()
    if found is None:
        found = scan(shipped_dir, user_dir, catalog_file=catalog_file,
                     device=device)
    names, lines = read_enabled(plugins_file)
    active, skipped = plan(names, found, (shipped_dir, user_dir), ifs_flag)
    path = active_path(plugins_file)
    try:
        before = read_regular(path)
    except (OSError, ValueError):
        before = None
    text = active_text(lines, skipped, found)
    write_if_changed(path, text)
    # plugin API 1.23: the probe slot, on a printer that has one
    probe = probe_text(device, names, active, skipped, found)
    if probe is not None:
        write_if_changed(probe_path(plugins_file), probe)
    return active, skipped, before, text

def read_quiet(path):
    """A file's text, None when it can't be read"""
    try:
        return read_regular(path)
    except (OSError, ValueError):
        return None

def uses_active(factory_cfg=FACTORY_CFG):
    """Whether the factory config includes plugins-active.cfg. True when
    it can't be read (not this image's layout: tests, a plain Klipper)."""
    try:
        return "plugins-activ" in read_regular(factory_cfg)
    except (OSError, ValueError):
        return True

def before_config_read(printer=None):
    """Host Klipper patch 0009 calls this before Klipper reads its config
    (every start, RESTART, FIRMWARE_RESTART): plugins-active.cfg from
    plugins.cfg as it is now, so a hand edit applies at the restart, also
    when the last start stopped before [ad5x_plugins]. The paths of the
    last start in this process, else the defaults (the first start)."""
    src = dict(plugins_file=os.path.join(CONFIG_DIR, 'plugins.cfg'),
               shipped_dir=SHIPPED_DIR, user_dir=USER_DIR,
               factory_cfg=FACTORY_CFG, catalog_file=CATALOG_FILE,
               ifs_flag=None)
    src.update(_ACTIVE_SOURCE)
    if not uses_active(src.pop('factory_cfg')):
        return
    # the device files of the last start, else the ones the config names
    # (plugin API 1.22)
    files = src.pop('device_files', None)
    if not files:
        config_file = None
        if printer is not None:
            config_file = printer.get_start_args().get('config_file')
        files = config_device_files(
            config_file or os.path.join(CONFIG_DIR, 'printer.cfg'))
    src['device'] = read_device(*files)
    try:
        write_active(**src)
    except OSError as e:
        logging.info("ad5x_plugins: can't write %s: %s",
                     active_path(src['plugins_file']), e)

def _module_names(d):
    """Top-level importable names in a directory: name.py files and
    package directories."""
    try:
        entries = sorted(os.listdir(d))
    except OSError:
        return []
    out = []
    for fn in entries:
        if fn.endswith('.py') and MODULE_RE.match(fn[:-3]):
            out.append(fn[:-3])
        elif MODULE_RE.match(fn) and os.path.isfile(
                os.path.join(d, fn, '__init__.py')):
            out.append(fn)
    return out

def _cfg_sections(path):
    """Section names of a plugin.cfg as Klipper reads them (exact: a
    different spelling is another section), [] when unreadable."""
    try:
        text = read_regular(path)
    except (OSError, ValueError):
        return []
    text = "\n".join(line.split('#', 1)[0] for line in text.split('\n'))
    parser = configparser.RawConfigParser(
        strict=False, inline_comment_prefixes=(';', '#'))
    try:
        parser.read_string(text, path)
    except configparser.Error:
        return []
    return [s for s in parser.sections() if not s.startswith('include ')]

def collisions(names, found, ifs_flag=None):
    """Messages for names two running plugins (plan, plugins.cfg order)
    both bring, where one silently loses: a Moonraker component or a
    python/ library (the first plugin's is used), a Klipper config section
    (the later plugin's options replace the earlier one's; not reported
    when the later plugin requires the earlier one, which then is meant)."""
    msgs = []
    owners = {'component': {}, 'library': {}, 'section': {}}
    for name in plan(names, found, ifs_flag=ifs_flag)[0]:
        info = found[name]
        d = info['dir']
        kinds = (
            ('component', _module_names(os.path.join(
                d, 'moonraker', 'components')) if info['components'] else []),
            ('library', _module_names(os.path.join(d, 'python'))
             if info['python'] else []),
            ('section', [sec for path in cfg_files(
                d, info.get('parts_on', ())) for sec in _cfg_sections(path)]))
        for kind, items in kinds:
            for item in items:
                first = owners[kind].setdefault(item, name)
                if first == name:
                    continue
                if kind == 'component':
                    msgs.append("Plugins %s and %s both have Moonraker "
                                "component %s: Moonraker loads %s's"
                                % (first, name, item, first))
                elif kind == 'library':
                    msgs.append("Plugins %s and %s both have python/%s: "
                                "%s's is imported" % (first, name, item,
                                                      first))
                elif first not in info['requires']:
                    msgs.append("Plugins %s and %s both define [%s]: %s's "
                                "options replace %s's" % (first, name, item,
                                                          name, first))
                    owners[kind][item] = name
    return msgs

def ifs_owners(names, found):
    """Enabled plugins that drive the IFS themselves (owns_ifs)."""
    return [n for n in names if n in found and found[n]['owns_ifs']
            and not found[n]['error']]

def sync_ifs_mcu(names, found, mcu_dir=IFS_MCU_DIR, flag=IFS_KLIPPER_FLAG,
                 cfg=GENERIC_IFS_CFG):
    """Link Kiln's IFS pins (cfg) into mcu_dir while the IFS answers as
    Klipper (flag) and no enabled plugin owns the IFS; remove the link
    otherwise. True when it changed. OSError when mcu_dir can't be
    written."""
    want = os.path.exists(flag) and not ifs_owners(names, found)
    link = os.path.join(mcu_dir, os.path.basename(cfg))
    if want == os.path.lexists(link):
        return False
    if want:
        os.symlink(cfg, link)
    else:
        os.unlink(link)
    return True

def moonraker_text(names, found, ifs_flag=None, pinned_dir=None,
                   files=None):
    """The [include] list of the enabled plugins' moonraker.conf files.
    A pinned plugin's file without its own [update_manager] goes to
    pinned_dir/<name>.conf (added to files, path -> text) and is included
    from there: a file of its own, so a section two plugins have (or the
    [update_manager] below) is merged by Moonraker, not a duplicate."""
    if pinned_dir is None:
        pinned_dir = PINNED_MOONRAKER_DIR
    if files is None:
        files = {}
    lines = [MOONRAKER_HEADER.rstrip("\n")]
    updates = False
    for name in plan(names, found, ifs_flag=ifs_flag)[0]:
        info = found[name]
        if not info['moonraker']:
            continue
        path = os.path.join(info['dir'], 'moonraker.conf')
        try:
            text = read_regular(path)
        except (OSError, ValueError) as e:
            logging.warning("ad5x_plugins: %s skipped: %s", path, e)
            continue
        pinned = info.get('pinned') and without_update_manager(
            text, info['dir'])
        if pinned is not None and pinned is not False:
            # Pinned from the catalog: without its own update manager
            own = os.path.join(pinned_dir, name + ".conf")
            files[own] = pinned
            lines += ["# %s (pinned: its own [update_manager] left out)"
                      % (path,), "[include %s]" % (own,)]
            updates |= any(sect.startswith("update_manager")
                           for sect, _ in config_sections(pinned)[1:])
            continue
        updates |= any(sect.startswith("update_manager")
                       for sect, _ in config_sections(text)[1:])
        lines.append("[include %s]" % (path,))
    if updates:
        # Plugins kept up to date by Moonraker: this system has no package
        # manager for Moonraker's system updates.
        lines += ["[update_manager]", "enable_system_updates: False"]
    return "\n".join(lines) + "\n"

def write_moonraker(path, names, found, ifs_flag=None):
    """Write the Moonraker list at path and the pinned plugins' files
    (moonraker_text) in .kiln-pinned/ next to it, then remove old ones
    there. Runs as the klipper user (S62moonraker's step drops to it:
    the folder is klipper's). True if anything changed."""
    pdir = os.path.join(os.path.dirname(path), PINNED_DIR_NAME)
    files = {}
    text = moonraker_text(names, found, ifs_flag, pdir, files)
    try:
        st = os.lstat(pdir)
    except FileNotFoundError:
        st = None
    is_dir = st is not None and stat.S_ISDIR(st.st_mode)
    changed = False
    if files:
        if st is None:
            os.mkdir(pdir, 0o755)
        elif not is_dir:
            # Never written through a link (or into something else)
            raise OSError("%s isn't a folder" % (pdir,))
        for p, t in sorted(files.items()):
            changed |= write_if_changed(p, t)
    # The list before the clean-up: it never names a file already gone
    changed |= write_if_changed(path, text)
    if is_dir:
        for fn in os.listdir(pdir):
            p = os.path.join(pdir, fn)
            if fn.endswith(".conf") and p not in files:
                os.unlink(p)
                changed = True
    return changed

def drop_to_owner(folder):
    """As root, become the owner of folder (its group, no other groups)
    for good when that isn't root: the Moonraker list step at boot
    writes into klipper's config folder, and root mustn't follow anything
    placed there. A link counts as its own owner's (lstat). A root-owned
    folder (tests, the image check) needs no drop."""
    if os.geteuid() != 0:
        return
    st = os.lstat(folder)
    if st.st_uid == 0:
        return
    os.setgroups([])
    os.setgid(st.st_gid)
    os.setuid(st.st_uid)
    try:
        import pwd
        os.environ["HOME"] = pwd.getpwuid(st.st_uid).pw_dir
    except (ImportError, KeyError):
        pass

def plugin_paths(names, found, ifs_flag=None):
    """(python dirs, Moonraker component dirs) of the enabled plugins that
    run (plan), in plugins.cfg order."""
    python, components = [], []
    for name in plan(names, found, ifs_flag=ifs_flag)[0]:
        info = found[name]
        if info['python']:
            python.append(os.path.join(info['dir'], 'python'))
        if info['components']:
            components.append(os.path.join(info['dir'], 'moonraker',
                                           'components'))
    return python, components

def env_text(names, found):
    """Shell assignments for S62moonraker (plugin directory names are
    checked against NAME_RE, so they need no quoting beyond this)."""
    python, components = plugin_paths(names, found)
    return "AD5X_PLUGIN_PYTHON='%s'\nAD5X_MOONRAKER_COMPONENTS='%s'\n" % (
        ":".join(python), ":".join(components))

def catalog_meta(path):
    """(os_line, serial) of a catalog file; (None, 0) when it can't be read
    or has none (catalogs before plugin API 1.17 have neither)."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None, 0
    if not isinstance(data, dict):
        return None, 0
    line, serial = data.get('os_line'), data.get('serial')
    if not isinstance(line, str) or not OS_LINE_RE.match(line):
        line = None
    if not isinstance(serial, int) or isinstance(serial, bool) or serial < 0:
        serial = 0
    return line, serial

def effective_catalog(image, download):
    """The catalog file to use: download when it is for the image's
    os_line, has a higher serial and offers plugins; else image."""
    if not download:
        return image
    line, serial = catalog_meta(image)
    dline, dserial = catalog_meta(download)
    if line and dline == line and dserial > serial and \
            read_catalog(download, ''):
        return download
    return image

def catalog_info(image, download=None):
    """printer.ad5x_plugins.catalog_info: which catalog is used (source
    "image" or "download"), its os_line and serial, and the address
    UPDATE_PLUGIN_CATALOG fetches."""
    if download is None:
        download = CATALOG_DOWNLOAD if image == CATALOG_FILE else ''
    used = effective_catalog(image, download)
    line, serial = catalog_meta(used)
    image_line = catalog_meta(image)[0]
    return {'source': 'download' if used != image else 'image',
            'os_line': line or '', 'serial': serial,
            'url': CATALOG_URL.format(line=image_line) if image_line else ''}

# DER DigestInfo prefix of a SHA-256 hash (RFC 8017, 9.2 note 1)
SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")

def rsa_verify(data, sig, key):
    """RSA PKCS#1 v1.5 SHA-256 signature check (RFC 8017 RSASSA-PKCS1-v1_5
    verify): the whole encoded block is built and compared, nothing in it
    is parsed. key: {"n": modulus in hex, "e": exponent}."""
    try:
        n, e = int(key['n'], 16), int(key['e'])
    except (KeyError, TypeError, ValueError):
        return False
    k = (n.bit_length() + 7) // 8
    if n < (1 << 2047) or e < 3 or len(sig) != k:
        return False
    s = int.from_bytes(sig, 'big')
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, 'big')
    t = SHA256_DIGEST_INFO + hashlib.sha256(data).digest()
    expected = b'\x00\x01' + b'\xff' * (k - len(t) - 3) + b'\x00' + t
    return hmac.compare_digest(em, expected)

def http_get(url, limit, timeout):
    """The body of an https GET (file:// for tests), at most limit bytes."""
    if not url.startswith(('https://', 'file://')):
        raise ValueError("not an https address: %s" % (url,))
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': 'Kiln-OS'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(limit + 1)
    if len(body) > limit:
        raise ValueError("%s is larger than %d bytes" % (url, limit))
    return body

def cache_busted(url, stamp):
    """url with a query that misses a web cache (https only: a file://
    address has no query)"""
    if not url.startswith('https://'):
        return url
    return "%s%skiln=%d" % (url, '&' if '?' in url else '?', stamp)

def fetch_catalog(image=CATALOG_FILE, download=CATALOG_DOWNLOAD,
                  key_file=CATALOG_KEY_FILE, url=None,
                  timeout=CATALOG_FETCH_TIMEOUT, retry_delay=None,
                  sleep=time.sleep):
    """UPDATE_PLUGIN_CATALOG's work (run as "ad5x_plugins.py
    catalog-fetch"): fetch the catalog for the image's os_line and its
    signature, check both, keep it at download when it is newer than the
    one used now. A signature that doesn't match is fetched once more
    (CATALOG_RETRY_DELAY). Returns the message; ValueError/OSError when it
    is refused or can't be fetched (nothing changed then)."""
    line, _ = catalog_meta(image)
    if not line:
        raise ValueError("this system's catalog has no os_line: plugin "
                         "list updates need Kiln OS with plugin API 1.17")
    url = url or CATALOG_URL.format(line=line)
    if retry_delay is None:
        retry_delay = CATALOG_RETRY_DELAY
    with open(key_file) as f:
        key = json.load(f)
    body = http_get(url, CATALOG_MAX_BYTES, timeout)
    sig = http_get(url + ".sig", 4096, timeout)
    note = ""
    if not rsa_verify(body, sig, key):
        sleep(retry_delay)
        again = cache_busted(url, int(time.time()))
        body = http_get(again, CATALOG_MAX_BYTES, timeout)
        sig = http_get(cache_busted(url + ".sig", int(time.time())), 4096,
                       timeout)
        if not rsa_verify(body, sig, key):
            raise ValueError("the plugin list from %s isn't signed by Kiln "
                             "OS's key (fetched twice, %d s apart): not used"
                             % (url, retry_delay))
        note = " (signature matched on the second fetch)"
    try:
        data = json.loads(body.decode('utf-8'))
    except ValueError:
        raise ValueError("the plugin list from %s isn't valid JSON" % (url,))
    dline = data.get('os_line') if isinstance(data, dict) else None
    serial = data.get('serial') if isinstance(data, dict) else None
    if dline != line:
        raise ValueError("the plugin list from %s is for Kiln OS %s, this "
                         "is %s: not used" % (url, dline, line))
    if not isinstance(serial, int) or isinstance(serial, bool):
        raise ValueError("the plugin list from %s has no serial" % (url,))
    current = catalog_meta(effective_catalog(image, download))[1]
    if serial <= current:
        return "plugin list up to date (%d)%s" % (current, note)
    folder = os.path.dirname(download)
    os.makedirs(folder, exist_ok=True)
    tmp = download + ".new"
    with open(tmp, 'wb') as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    with open(download + ".sig.new", 'wb') as f:
        f.write(sig)
    os.replace(download + ".sig.new", download + ".sig")
    os.replace(tmp, download)
    if effective_catalog(image, download) != download:
        raise ValueError("the plugin list from %s offers no valid plugins: "
                         "not used" % (url,))
    return "plugin list updated: %d -> %d (%d plugins)%s" % (
        current, serial, len(read_catalog(download, '')), note)

def head_commit(plugin_dir):
    """The commit a git install has checked out, read from .git (no git:
    root reads it too, see is_pinned); '' when it can't be told."""
    git = os.path.join(plugin_dir, '.git')
    try:
        head = read_regular(os.path.join(git, 'HEAD')).strip()
    except (OSError, ValueError):
        return ''
    if COMMIT_RE.match(head):
        return head
    if not head.startswith('ref: refs/'):
        return ''
    ref = head[5:]
    try:
        value = read_regular(os.path.join(git, *ref.split('/'))).strip()
        return value if COMMIT_RE.match(value) else ''
    except (OSError, ValueError):
        pass
    try:
        packed = read_regular(os.path.join(git, 'packed-refs'))
        for line in packed.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1] == ref and \
                    COMMIT_RE.match(parts[0]):
                return parts[0]
    except (OSError, ValueError):
        pass
    return ''

def read_catalog(path, download=None):
    """name -> {title, description, url, requires_os, author, commit,
    community, old_urls, devices, hardware, parts} of the catalog's valid
    entries (https git URLs;
    file:// for tests; commit, when given, 40 hex digits); a missing file
    is empty. community: not from one of Kiln's own repositories.
    download: a fetched catalog used instead of path when it is newer
    (effective_catalog); None: CATALOG_DOWNLOAD for the image's catalog,
    none for any other path (tests), '' none.
    old_urls: where the repository was before it moved or was renamed
    (UPDATE_PLUGIN moves a pinned install's origin from one of them to
    url); URLs that aren't https/file:// are left out."""
    if download is None:
        download = CATALOG_DOWNLOAD if path == CATALOG_FILE else ''
    path = effective_catalog(path, download)
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    entries = data.get('plugins') if isinstance(data, dict) else None
    for p in entries if isinstance(entries, list) else []:
        if not isinstance(p, dict):
            continue
        name, url = p.get('name'), p.get('url')
        commit = p.get('commit') or ''
        if not isinstance(name, str) or not NAME_RE.match(name) or \
                not isinstance(url, str) or \
                not url.startswith(('https://', 'file://')) or \
                not isinstance(commit, str) or \
                (commit and not COMMIT_RE.match(commit)):
            continue
        out[name] = {'title': str(p.get('title') or name),
                     'description': str(p.get('description') or ''),
                     'url': url,
                     'requires_os': str(p.get('requires_os') or ''),
                     'author': str(p.get('author') or ''),
                     'commit': commit,
                     'community': not url.startswith(OFFICIAL_URL_PREFIXES),
                     'old_urls': old_urls(p.get('old_urls'))}
        # plugin API 1.22: Kiln's tags for the plugin (devices, hardware,
        # parts), which win over its plugin.json for a catalog install; a
        # malformed one is left out (tools/test_plugin_catalog.py checks)
        for key, val, err in declare_fields(p):
            out[name][key] = None if err else val
    return out

def old_urls(value):
    """A catalog entry's old_urls: the https (file:// for tests) URLs of a
    list, anything else left out."""
    if not isinstance(value, list):
        return []
    return [u for u in value if isinstance(u, str)
            and u.startswith(('https://', 'file://')) and '\n' not in u]

def is_pinned(plugin_dir):
    """Whether INSTALL_PLUGIN installed this plugin pinned to a catalog
    commit (PIN_GIT_KEY in its .git/config). A clone made by hand is not.
    Read from the file, not with git: root reads it at boot (S62moonraker)
    and git refuses a repository another user owns."""
    try:
        text = read_regular(os.path.join(plugin_dir, '.git', 'config'))
    except (OSError, ValueError):
        return False
    section, key = PIN_GIT_KEY.split('.')
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('['):
            inside = line.lower() == '[%s]' % (section,)
        elif inside and '=' in line:
            k, v = line.split('=', 1)
            if k.strip().lower() == key and v.strip().lower() == 'true':
                return True
    return False

SECTION_RE = re.compile(r"^\[[^\]]+\]")
# Moonraker's config reader (confighelper.py _parse_file): a section is
# r"\s*\[([^]]+)\]" after the inline comment (" #" or " ;") is cut
MOONRAKER_SECTION_RE = re.compile(r"\s*\[([^]]+)\]")
# Moonraker's user: a "~" in a plugin's moonraker.conf is this home
MOONRAKER_HOME = "/home/klipper"
# Next to moonraker-plugins.conf: pinned plugins' moonraker.conf without
# their own [update_manager], one file each (write_moonraker)
PINNED_DIR_NAME = ".kiln-pinned"
PINNED_MOONRAKER_DIR = os.path.join(CONFIG_DIR, PINNED_DIR_NAME)

def config_sections(text):
    """A Moonraker config file's sections as Moonraker reads them: a list
    of (section name, {option: (value, [line numbers])}), the part before
    the first section first with name "". Comments, inline comments
    (" #"/" ;" after a space), indented continuation lines and lower-case
    option names as in Moonraker's _parse_file. Each section also has its
    line numbers under the key None."""
    out = [("", {None: []})]
    opt_indent, last = -1, None
    for i, raw in enumerate(text.splitlines()):
        sect, opts = out[-1]
        if not raw.strip() or raw.lstrip()[0] in "#;":
            opts[None].append(i)
            continue
        line = raw.expandtabs(4)
        m = re.search(r" +[#;]", line)
        if m is not None:
            line = line[:m.start()]
        line = re.sub(r" \\(#|;)", r" \1", line)
        indent = len(line) - len(line.lstrip())
        if opt_indent != -1 and indent > opt_indent:
            # A value over several lines
            opts[None].append(i)
            if last is not None:
                value, at = opts[last]
                opts[last] = (value + "\n" + line.strip(), at + [i])
            continue
        m = MOONRAKER_SECTION_RE.match(line)
        if m is not None:
            opt_indent, last = -1, None
            # The name as Moonraker has it: "[ include x]" is no include
            out.append((m.group(1), {None: [i]}))
            continue
        opt_indent = indent
        parts = re.split(r"[:=]", line, maxsplit=1)
        key, value = parts[0], parts[1] if len(parts) > 1 else ""
        last = key.strip().lower()
        opts[last] = (value.strip(), [i])
        opts[None].append(i)
    return out

def moonraker_path(value, home=MOONRAKER_HOME):
    """A path option as Moonraker's update manager reads it (expanduser
    for its user: "~" is home, "~name" that user's home), None when it
    isn't one."""
    if value.startswith("~"):
        user, slash, rest = value[1:].partition("/")
        if user:
            try:
                import pwd
                base = pwd.getpwnam(user).pw_dir
            except (ImportError, KeyError):
                return None
        else:
            base = home
        value = base + slash + rest
    if not value.startswith("/") or "\n" in value:
        return None
    return value

def own_entry_path(value, plugin_dir, home=MOONRAKER_HOME):
    """Whether an [update_manager] section's path names the plugin's own
    folder (config/plugins/NAME is a link to it)."""
    path = moonraker_path(value, home)
    return path is not None and (os.path.realpath(path)
                                 == os.path.realpath(plugin_dir))

def without_update_manager(text, plugin_dir, home=MOONRAKER_HOME):
    """A pinned plugin's moonraker.conf for Moonraker (plugin API 1.11):
    the [update_manager ...] section that updates the plugin itself (its
    path is the plugin's folder) left out, since Moonraker would check out
    the plugin's branch past the catalog's commit. Its other sections stay,
    other [update_manager]s too (mainsail-kiln's [update_manager mainsail]
    updates the Mainsail interface). Relative [include]s are made absolute
    (the text goes to a file of its own outside the plugin's folder).
    None when nothing is left out."""
    lines = text.splitlines()
    drop, dropped = set(), False
    for sect, opts in config_sections(text)[1:]:
        if sect == "update_manager" or sect.startswith("update_manager "):
            value = opts.get("path", ("", []))[0]
            if own_entry_path(value, plugin_dir, home):
                drop.update(opts[None])
                dropped = True
        elif sect.startswith("include "):
            inc = sect[8:].strip()
            if inc and not inc.startswith("/"):
                lines[opts[None][0]] = "[include %s]" % (
                    os.path.join(plugin_dir, inc),)
    if not dropped:
        return None
    return "\n".join(l for i, l in enumerate(lines) if i not in drop) + "\n"

def same_repo(a, b):
    """Whether two git URLs name the same repository (a trailing ".git" or
    "/" and the host's case aside). None when either is empty."""
    def norm(u):
        u = u.strip().rstrip('/')
        if u.endswith('.git'):
            u = u[:-4]
        head, sep, rest = u.partition('://')
        host, slash, path = rest.partition('/')
        return head.lower() + sep + host.lower() + slash + path
    if not a or not b:
        return None
    return norm(a) == norm(b)

def touches_moonraker(info):
    """A plugin whose switch changes what Moonraker loads."""
    return bool(info) and (info['moonraker'] or info['python']
                           or info['components'])

def write_if_changed(path, text):
    """Write text atomically unless the file already holds it. True if
    written."""
    try:
        if read_regular(path) == text:
            return False
    except (OSError, ValueError):
        pass
    # A new file, never one that is there (a link or a FIFO in klipper's
    # folder would be written through, or wait, as root at boot)
    tmp = path + ".tmp"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o666)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    return True

def has_root(plugin_dir):
    """The plugin ships root scripts (root/install.sh, update.sh or
    uninstall.sh)."""
    return any(os.path.isfile(os.path.join(plugin_dir, 'root', h))
               for h in ROOT_HOOKS)

def pack_root(root_dir, limit=ROOT_TAR_MAX):
    """(tar, sha256): the plugin's root/ folder as the uncompressed tar the
    root update agent unpacks (lib/plugin-root.sh). The same files always
    give the same bytes: names in order, no times or owners, modes 0755
    (folders, files with an execute bit) or 0644, so the sha256 says whether
    root/ changed since root made its copy (its .sha256). ValueError for
    anything but folders and plain files (a link, a FIFO) and over limit
    bytes; OSError when a file can't be read."""
    if os.path.islink(root_dir):
        raise ValueError("root/ is a link")
    buf = io.BytesIO()
    tar = tarfile.open(fileobj=buf, mode='w', format=tarfile.USTAR_FORMAT)
    def add(rel):
        for name in sorted(os.listdir(os.path.join(root_dir, rel))):
            path = os.path.join(rel, name) if rel else name
            full = os.path.join(root_dir, path)
            st = os.lstat(full)
            ti = tarfile.TarInfo(path)
            ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 0, 0, 0, "", ""
            if stat.S_ISDIR(st.st_mode):
                ti.type, ti.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(ti)
                add(path)
            elif stat.S_ISREG(st.st_mode):
                ti.mode = 0o755 if st.st_mode & 0o111 else 0o644
                # no link followed, no FIFO waited for (opened, then checked)
                fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, 'rb') as f:
                    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                        raise ValueError("root/%s changed while read" % path)
                    data = f.read(limit + 1)
                ti.size = len(data)
                tar.addfile(ti, io.BytesIO(data))
            else:
                raise ValueError("root/%s is not a plain file or folder "
                                 "(links, FIFOs and devices are refused)"
                                 % (path,))
            if buf.tell() > limit:
                raise ValueError("root/ is over %d MB" % (limit >> 20,))
    add("")
    tar.close()
    data = buf.getvalue()
    if len(data) > limit:
        raise ValueError("root/ is over %d MB" % (limit >> 20,))
    return data, hashlib.sha256(data).hexdigest()

def root_from_git(plugin_dir):
    """Whether the plugin's root/ is what its git checkout holds: the
    plugin folder is a git clone and git sees nothing changed, new or
    ignored in root/. Files put there any other way (uploaded in Fluidd's
    file manager, copied by hand) make it False, and so does a git that
    can't answer."""
    if not os.path.isdir(os.path.join(plugin_dir, '.git')):
        return False
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    env.setdefault('HOME', '/home/klipper')
    try:
        res = subprocess.run(
            ['git', '-C', plugin_dir, 'status', '--porcelain', '--ignored',
             '--untracked-files=all', '--', 'root'],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return res.returncode == 0 and not res.stdout.strip()

# Submodules (issue #69): a plugin that carries another project as a git
# submodule (afc-kiln: AFC-Klipper-Add-On, read through module_dirs) gets
# it with INSTALL_PLUGIN and UPDATE_PLUGIN, so Klipper's first start needs
# no network. The plugin's folder is a trust boundary: its .gitmodules is
# checked first (https URLs only, relative ones resolved against the
# plugin's own URL and kept on its host, paths inside the plugin), and git
# runs with SUBMODULE_PROTOCOLS as the only transports allowed.
def submodule_env(protocols=None):
    """Environment additions for git commands that may fetch submodules:
    only SUBMODULE_PROTOCOLS (or protocols) allowed, URLs taken as not
    typed by a person (git's own rule for submodules), never a prompt."""
    return {'GIT_ALLOW_PROTOCOL': protocols or SUBMODULE_PROTOCOLS,
            'GIT_PROTOCOL_FROM_USER': '0', 'GIT_TERMINAL_PROMPT': '0'}

def submodule_git(plugin_dir):
    """git for submodule commands in plugin_dir. The file and ext::
    transports are also refused in git's config (GIT_ALLOW_PROTOCOL from
    submodule_env overrides this, so it holds without it too)."""
    return ['git', '-c', 'protocol.file.allow=never',
            '-c', 'protocol.ext.allow=never', '-C', plugin_dir]

def has_submodules(plugin_dir):
    return os.path.lexists(os.path.join(plugin_dir, '.gitmodules'))

def submodule_update_argv(plugin_dir):
    """git submodule update --init --recursive for the plugin; shallow
    (--depth 1) when the plugin's own clone is."""
    argv = submodule_git(plugin_dir) + ['submodule', '--quiet', 'update',
                                        '--init', '--recursive']
    if os.path.exists(os.path.join(plugin_dir, '.git', 'shallow')):
        argv += ['--depth', '1']
    return argv

def git_output(text):
    """git's output without the lines about git-sh-i18n--envsubst: the
    image leaves that program out (post-build.sh), and git submodule's
    shell part asks for it only for its usage text, at each start."""
    return "\n".join(l for l in text.splitlines()
                     if "sh-i18n--envsubst" not in l).strip()

def run_git(argv, extra_env=None, timeout=GIT_LOCAL_TIMEOUT, data=None):
    """(rc, output) of a short git command (stdout and stderr together);
    rc None when git can't run or takes longer than timeout."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    env.update(extra_env or {})
    env.setdefault('HOME', '/home/klipper')
    try:
        res = subprocess.run(
            argv, input=data, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, env=env, timeout=timeout,
            stdin=None if data is not None else subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return None, str(e)
    return res.returncode, git_output(res.stdout.decode('utf-8',
                                                        'replace'))

def submodule_state(plugin_dir):
    """git submodule status --recursive (local, no network): which commit
    each submodule is at, or "" when the plugin has none (or git can't
    tell). Compared before and after UPDATE_PLUGIN."""
    if not has_submodules(plugin_dir):
        return ""
    rc, out = run_git(submodule_git(plugin_dir)
                      + ['submodule', 'status', '--recursive'],
                      submodule_env())
    return out if rc == 0 else ""

def resolve_submodule_url(url, parent):
    """A .gitmodules URL as git fetches it: a relative one (./x, ../x)
    resolved against the plugin's own URL parent the way git does (each
    ../ drops one folder of it). None when it can't be resolved: no
    parent, or more ../ than parent has folders (it would leave the
    host)."""
    if not url.startswith(('./', '../')):
        return url
    m = re.match(r'^([A-Za-z][A-Za-z0-9+.-]*://[^/]*)(/.*)?$', parent or '')
    if not m:
        return None
    base = m.group(1)
    path = [p for p in (m.group(2) or '').split('/') if p]
    rest = url
    while rest.startswith(('./', '../')):
        if rest.startswith('../'):
            if not path:
                return None
            path.pop()
            rest = rest[3:]
        else:
            rest = rest[2:]
    parts = [p for p in rest.split('/') if p]
    if not parts or any(p in ('.', '..') for p in parts):
        return None
    return base + '/' + '/'.join(path + parts)

def read_gitmodules(plugin_dir):
    """{name: {'path', 'url', 'update', ...}} from the plugin's .gitmodules
    as git reads it (git config: no include directives with -f). {} when
    there is none. ValueError when it can't be read (a link, not UTF-8,
    git refuses it)."""
    path = os.path.join(plugin_dir, '.gitmodules')
    if not os.path.lexists(path):
        return {}
    if os.path.islink(path):
        raise ValueError("it is a link")
    try:
        text = read_regular(path)
    except OSError as e:
        raise ValueError(str(e))
    rc, out = run_git(['git', 'config', '-f', '-', '-z', '--get-regexp',
                       r'^submodule\.'], data=text.encode('utf-8'))
    if rc == 1 and not out:
        return {}
    if rc != 0:
        raise ValueError("git can't read it: %s" % (out[-200:],))
    subs = {}
    for item in out.split('\0'):
        if not item:
            continue
        key, _, val = item.partition('\n')
        name, _, var = key[len('submodule.'):].rpartition('.')
        if name:
            subs.setdefault(name, {})[var] = val
    return subs

def submodule_errors(plugin_dir, parent=None):
    """Why INSTALL_PLUGIN / UPDATE_PLUGIN won't fetch the plugin's
    submodules: one text per problem in its .gitmodules, [] when it has
    none or all are fine. parent: the plugin's own git URL (what relative
    submodule URLs are resolved against). Allowed: URLs of
    SUBMODULE_PROTOCOLS (https://), and ./ ../ relative ones that resolve
    to one on the plugin's own host; paths inside the plugin; no
    "update = !command"."""
    try:
        subs = read_gitmodules(plugin_dir)
    except ValueError as e:
        return [".gitmodules: %s" % (e,)]
    schemes = tuple(p + '://' for p in SUBMODULE_PROTOCOLS.split(':') if p)
    errors = []
    for name in sorted(subs):
        sub = subs[name]
        url, path = sub.get('url', ''), sub.get('path', '')
        what = "submodule '%s'" % (name,)
        if not url:
            errors.append("%s has no url" % (what,))
        elif any(ord(c) < 32 for c in url):
            errors.append("%s: its url has control characters" % (what,))
        else:
            full = resolve_submodule_url(url, parent)
            if full is None:
                errors.append("%s: url '%s' leads out of the plugin's host "
                              "or has no https URL to be relative to"
                              % (what, url))
            elif not full.startswith(schemes):
                errors.append("%s: url '%s' is not https:// (only https "
                              "submodules are fetched)" % (what, url))
        parts = path.replace('\\', '/').split('/')
        if not path or path.startswith('/') or '\\' in path or any(
                p in ('', '.', '..') for p in parts) or \
                parts[0].lower() == '.git' or any(
                ord(c) < 32 for c in path):
            errors.append("%s: path '%s' is not a folder inside the plugin"
                          % (what, path))
        if sub.get('update', '').startswith('!'):
            errors.append("%s: update = !command is refused" % (what,))
    return errors

def write_new(path, data):
    """data (bytes) into path as a new file, renamed into place: a link or
    a FIFO someone put at path is replaced, never written through."""
    tmp = os.path.join(os.path.dirname(path),
                       "." + os.path.basename(path) + ".tmp")
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)

def unlink_quiet(path):
    try:
        os.unlink(path)
    except OSError:
        pass

# Klipper host (plugin API 1.13)
def one_line(text, limit=HOST_REASON_MAX):
    """text on one line (whitespace runs as one space), at most limit
    characters"""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 3] + "..."

def read_bytes(path, limit=READ_LIMIT):
    """read_regular's bytes (a plugin module's file for its sha256)"""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        chunks, size = [], 0
        while size < limit:
            chunk = os.read(fd, min(1 << 16, limit - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
    finally:
        os.close(fd)
    return b"".join(chunks)

def default_host(device_json=DEVICE_JSON):
    """The device's default Klipper host (device.json klipper_host):
    'kiln-host' only when it says so, else 'klippy' (also without the
    file: an image from before v1.3.0 or another build)"""
    try:
        dev = json.loads(read_regular(device_json, 1 << 16))
    except (OSError, ValueError):
        return 'klippy'
    if isinstance(dev, dict) and dev.get('klipper_host') == 'kiln-host':
        return 'kiln-host'
    return 'klippy'

def host_switch(path=KILN_HOST_ENABLE, device_json=DEVICE_JSON):
    """The owner's kiln-host switch, three states: (on, explicit). On:
    path there; off: path + '.off' there (KILN_HOST_OFF, the screen and
    POST enable=false write it; it keeps its bin= and ready_timeout=
    lines); neither: the device's default (default_host), explicit
    False. An owner's choice beats the default and survives updates
    (/data is kept)."""
    if os.path.lexists(path):
        return True, True
    if os.path.lexists(path + '.off'):
        return False, True
    return default_host(device_json) == 'kiln-host', False

def host_options(path=KILN_HOST_ENABLE, device_json=DEVICE_JSON):
    """The kiln-host switch's options: None when it is off (host_switch),
    else (options, error). The file may be empty or hold
    "bin=/path/kiln-host" and "ready_timeout=SECONDS" lines ('#' starts a
    comment); on by the device's default there is no file: no options."""
    on, explicit = host_switch(path, device_json)
    if not on:
        return None
    if not explicit:
        return {}, None
    try:
        text = read_regular(path, 1 << 12)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        return {}, "can't be read: %s" % (e,)
    opts = {}
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        key, eq, val = line.partition('=')
        key, val = key.strip(), val.strip()
        if not eq or key not in ('bin', 'ready_timeout'):
            return opts, "'%s' is not bin= or ready_timeout=" % (
                one_line(line, 60),)
        if key == 'bin' and not HOST_BIN_RE.match(val):
            return opts, "bin= must be an absolute path"
        if key == 'ready_timeout':
            lo, hi = HOST_READY_LIMITS
            if not val.isdigit() or not lo <= int(val) <= hi:
                return opts, "ready_timeout= must be %d to %d seconds" % (
                    lo, hi)
            val = int(val)
        opts[key] = val
    return opts, None

def host_bin(opts, bins=KILN_HOST_BINS):
    """The kiln-host binary: the switch's bin=, else the first of bins
    that is there (the image's, a copy made by hand), else the image's"""
    if opts.get('bin'):
        return opts['bin']
    for b in bins:
        if os.path.isfile(b):
            return b
    return bins[0]

def _as_klipper():
    """subprocess arguments that drop root to user klipper ({} when not
    root or there is no such user)"""
    if os.geteuid() != 0:
        return {}
    try:
        import pwd
        pw = pwd.getpwnam('klipper')
    except (ImportError, KeyError):
        return {}
    return {'user': pw.pw_uid, 'group': pw.pw_gid, 'extra_groups': []}

class _klipper_ids:
    """While in it: effective user and groups klipper's when root (no
    such user, or not root: unchanged), as Klipper would read its config.
    A root that may not change its ids (a container or emulator without
    the capabilities) reads as itself: unchanged, nothing raised."""
    def __enter__(self):
        self.saved = None
        ids = _as_klipper()
        if ids:
            saved = os.getgroups()
            try:
                os.setgroups([])
                os.setegid(ids['group'])
                os.seteuid(ids['user'])
            except OSError as e:
                self._restore(saved)
                logging.info("ad5x_plugins: reading as root, not klipper: %s",
                             e)
            else:
                self.saved = saved
        return self
    @staticmethod
    def _restore(groups):
        for step in (lambda: os.seteuid(0), lambda: os.setegid(0),
                     lambda: os.setgroups(groups)):
            try:
                step()
            except OSError:
                pass
    def __exit__(self, *exc):
        if self.saved is not None:
            self._restore(self.saved)
        return False

def native_ports(binary, timeout=HOST_CHECK_TIMEOUT):
    """(ports, None) from "kiln-host --native-ports" (run as klipper):
    module -> {'plugin', 'sha256', 'version'}; (None, why) when the
    binary is missing, doesn't run or answers something else."""
    if not os.path.isfile(binary):
        return None, "%s is missing" % (binary,)
    if not os.access(binary, os.X_OK):
        return None, "%s is not executable" % (binary,)
    try:
        p = subprocess.run([binary, '--native-ports'],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout, cwd='/',
                           env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'},
                           **_as_klipper())
    except subprocess.TimeoutExpired:
        return None, "%s --native-ports gave no answer in %d s" % (
            binary, timeout)
    except OSError as e:
        return None, "%s doesn't run: %s" % (binary, e)
    if p.returncode != 0:
        err = p.stderr.decode('utf-8', 'replace').strip().splitlines()
        return None, "%s --native-ports failed (exit %d)%s" % (
            binary, p.returncode, ": " + err[-1] if err else "")
    try:
        ports = json.loads(p.stdout.decode('utf-8'))
    except ValueError:
        ports = None
    if not isinstance(ports, dict) or record_ports(ports) != ports:
        return None, "%s --native-ports: not a table of ports" % (binary,)
    return ports, None

def record_ports(ports):
    """The well-formed entries of a native-port table (module name ->
    {'plugin': str, 'sha256': 64 hex digits, 'version': str})"""
    out = {}
    if not isinstance(ports, dict):
        return out
    for mod, e in ports.items():
        if MODULE_RE.match(mod) and isinstance(e, dict) and len(e) == 3 \
                and isinstance(e.get('sha256'), str) \
                and SHA256_RE.match(e['sha256']) \
                and isinstance(e.get('plugin'), str) \
                and isinstance(e.get('version'), str):
            out[mod] = e
    return out

def unported(binary, timeout=HOST_CHECK_TIMEOUT):
    """(table, None) from "kiln-host --unported" (run as klipper, like
    --native-ports): {'modules', 'sensor_types', 'heater_sensor_types'},
    each a list of names: the klippy modules whose sections kiln-host
    refuses at load, the sensor types it refuses anywhere and those it
    refuses as a heater's sensor. (None, why) when the binary doesn't
    answer that (an older kiln-host without --unported refuses the
    option; another format; no answer in time): the config sections are
    then not checked before kiln-host starts, kiln-host itself still
    refuses them (exit 3)."""
    try:
        p = subprocess.run([binary, '--unported'],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout,
                           cwd='/', env={'PATH': '/usr/bin:/bin',
                                         'LANG': 'C.UTF-8'},
                           **_as_klipper())
    except subprocess.TimeoutExpired:
        return None, "%s --unported gave no answer in %d s" % (
            binary, timeout)
    except OSError as e:
        return None, "%s doesn't run: %s" % (binary, e)
    if p.returncode != 0:
        return None, "%s doesn't know --unported (exit %d)" % (
            binary, p.returncode)
    try:
        table = json.loads(p.stdout.decode('utf-8'))
    except ValueError:
        table = None
    table = record_unported(table)
    if table is None:
        return None, "%s --unported: not a list of unported names" % (
            binary,)
    return table, None

UNPORTED_KEYS = ('modules', 'sensor_types', 'heater_sensor_types')

def record_unported(table):
    """A well-formed --unported table (format 1: a list of names under
    each of UNPORTED_KEYS), without the format key; None otherwise"""
    if not isinstance(table, dict) or table.get('format', 1) != 1:
        return None
    out = {}
    for key in UNPORTED_KEYS:
        names = table.get(key)
        if not isinstance(names, list) or not all(
                isinstance(n, str) and n and len(n) <= 64 and
                not any(c.isspace() for c in n) for n in names):
            return None
        out[key] = sorted(set(names))
    return out

# The config Klipper reads, as klippy's configfile.py reads it (for the
# section check before kiln-host starts): "#" starts a comment anywhere,
# [include PATTERN] relative to the including file, sorted glob matches,
# a pattern without matches skipped (Klipper stops on a missing file
# without glob characters; here it is just not read), printer.cfg's
# SAVE_CONFIG block last. At most CONFIG_FILES_MAX files.
CONFIG_FILES_MAX = 256
CONFIG_HEADER_RE = re.compile(r"^\[(?P<header>.+)\]")
CONFIG_OPTION_RE = re.compile(r"^(?P<key>[^:=\s][^:=]*?)\s*[:=]\s*"
                              r"(?P<value>.*)$")
AUTOSAVE_MARKER = "#*# <---------------------- SAVE_CONFIG"
HEATER_SECTION_RE = re.compile(r"^(extruder\d*|heater_bed|heater_generic)$")

def _config_lines(path, text, sections, seen, autosave=False, first=1):
    """Read one config file's lines (text) into sections (name -> {'at':
    [(file, line)], 'opts': {option: (value, file, line)}}, in Klipper's
    order: a section read again adds to the first), following includes;
    seen: the files read (real paths); first: text's first line number"""
    import glob
    cur = None
    for i, raw in enumerate(text.split('\n'), first):
        if autosave:
            if not raw.startswith("#*#"):
                continue
            raw = raw[3:].strip()
        line = raw.split('#', 1)[0]
        if not line.strip() or line.lstrip().startswith(';'):
            continue
        m = CONFIG_HEADER_RE.match(line)
        if m is not None:
            header = m.group('header').strip()
            if not header:
                cur = None
                continue
            if header.startswith('include '):
                cur = None
                spec = os.path.join(os.path.dirname(path),
                                    header[8:].strip())
                for fn in sorted(glob.glob(spec)):
                    _config_file(fn, sections, seen)
                continue
            cur = sections.setdefault(header, {'at': [], 'opts': {}})
            cur['at'].append((path, i))
            continue
        if cur is None or line[:1].isspace():
            continue
        m = CONFIG_OPTION_RE.match(line)
        if m is not None:
            value = re.split(r"\s;", m.group('value'), maxsplit=1)[0].strip()
            cur['opts'][m.group('key').strip().lower()] = (value, path, i)

def _config_file(path, sections, seen):
    real = os.path.realpath(path)
    if real in seen or len(seen) >= CONFIG_FILES_MAX:
        return
    seen.add(real)
    try:
        text = read_regular(path)
    except (OSError, ValueError):
        return
    _config_lines(path, text, sections, seen)

def read_config_sections(config_file, extra_files=()):
    """The sections Klipper would read from config_file (printer.cfg)
    and its includes, then from each of extra_files not read already
    (the running plugins' plugin.cfg: an older layout, or a printer.cfg
    that doesn't reach them, still has them checked). (sections, the
    files read)"""
    sections, seen = {}, set()
    _config_file(config_file, sections, seen)
    try:
        text = read_regular(config_file)
    except (OSError, ValueError):
        text = ""
    if AUTOSAVE_MARKER in text:
        before, after = text.split(AUTOSAVE_MARKER, 1)
        _config_lines(config_file, after, sections, seen, autosave=True,
                      first=before.count('\n') + 1)
    for fn in extra_files:
        _config_file(fn, sections, seen)
    return sections, seen

def _config_place(path, line, plugin_dirs, config_dir):
    """(plugin name or None, the file as the reason shows it: plugins/
    NAME/... for a plugin's file, relative to the config folder for a
    file there, else the full path, with :line)"""
    real = os.path.realpath(path)
    for name, d in plugin_dirs.items():
        d = os.path.realpath(d)
        if inside(real, d):
            return name, "plugins/%s/%s:%d" % (
                name, os.path.relpath(real, d).replace(os.sep, '/'), line)
    cdir = os.path.realpath(config_dir)
    if inside(real, cdir):
        return None, "%s:%d" % (os.path.relpath(real, cdir), line)
    return None, "%s:%d" % (path, line)

def section_problems(sections, table, plugin_dirs, config_dir):
    """[(plugin name or None, why)] for each section kiln-host would
    refuse (table: --unported): a klippy module without a port (the
    section's first word), a sensor type it refuses (sensor_type in any
    section), or one it refuses as a heater's sensor (in [extruder*],
    [heater_bed], [heater_generic ...])"""
    out = []
    modules = set(table['modules'])
    sensors = set(table['sensor_types'])
    heater_sensors = set(table['heater_sensor_types'])
    for name, sect in sections.items():
        mod = name.split()[0]
        if mod in modules:
            plugin, where = _config_place(sect['at'][0][0], sect['at'][0][1],
                                          plugin_dirs, config_dir)
            out.append((plugin, "[%s] (%s) is not ported to kiln-host yet"
                        % (name, where)))
            continue
        st = sect['opts'].get('sensor_type')
        if st is None:
            continue
        value, path, line = st
        if value in sensors:
            what = "sensor type %s" % (value,)
        elif value in heater_sensors and HEATER_SECTION_RE.match(mod):
            what = "a heater's sensor of type %s" % (value,)
        else:
            continue
        plugin, where = _config_place(path, line, plugin_dirs, config_dir)
        out.append((plugin, "[%s] (%s): %s is not ported to kiln-host yet"
                    % (name, where, what)))
    return out

def problem_text(problems, limit=3):
    """section_problems as one reason: "PLUGIN: why" (or just why for
    the owner's own config), the first limit, then how many more"""
    parts = ["%s: %s" % (p, why) if p else why
             for p, why in problems[:limit]]
    if len(problems) > limit:
        parts.append("and %d more" % (len(problems) - limit,))
    return "; ".join(parts)

def kiln_host_problem(name, info, ports):
    """Why a plugin (scan's info) can't run on kiln-host, None when it can.
    In this order: plugin.json hosts without kiln-host; for a plugin
    without hosts, Kiln's own knowledge (KLIPPY_ONLY); module_dirs (Python
    modules loaded on demand); an extras/ module or package without a
    native port (ports, native_ports) or not the file version the port
    follows (its sha256). A plugin of config, macros and Moonraker parts
    passes here (its config sections are checked with the rest of the
    config: section_problems); its python/ libraries are only for its own
    Python modules and Moonraker parts, so they don't count. hosts with
    kiln-host is the author's word, not a permission: the modules are
    checked all the same."""
    hosts = info.get('hosts')
    if hosts is not None and 'kiln-host' not in hosts:
        return "its plugin.json hosts lists %s only" % (", ".join(hosts),)
    if hosts is None and name in KLIPPY_ONLY:
        return KLIPPY_ONLY[name]
    if info.get('module_dirs'):
        return "its module_dirs (%s) run on Python klippy only" % (
            ", ".join(os.path.relpath(d, info['dir']).replace(os.sep, '/')
                      for d in info['module_dirs']),)
    ext = os.path.join(info['dir'], 'extras')
    if not os.path.isdir(ext):
        return None
    for mod, fn in extras_modules(ext):
        if not MODULE_RE.match(mod):
            continue
        path = os.path.join(ext, fn)
        port = ports.get(mod)
        if port is None or os.path.isdir(path):
            return "extras/%s%s has no port to kiln-host" % (
                fn, "/" if os.path.isdir(path) else "")
        try:
            sha = hashlib.sha256(read_bytes(path)).hexdigest()
        except OSError as e:
            return "extras/%s: %s" % (fn, e)
        if sha != port['sha256']:
            return ("extras/%s is not the version kiln-host's port follows "
                    "(%s %s)" % (fn, port['plugin'], port['version']))
    return None

def config_device_files(config_file):
    """The device files (read_device's three) that config_file's
    [ad5x_plugins] section, else its [kiln_plugins] one, names
    (device_file, device_features_file, features_file), each the default
    when not set: the plugin list written before Klipper reads its config
    (S61klipper, the first config read in a process) is for the printer
    the section will read (plugin API 1.22)."""
    sections = read_config_sections(config_file)[0]
    sec = sections.get('ad5x_plugins') or sections.get('kiln_plugins') or {}
    opts = sec.get('opts', {})
    return tuple(opts[k][0] if k in opts else d for k, d in (
        ('device_file', DEVICE_JSON),
        ('device_features_file', DEVICE_FEATURES),
        ('features_file', FEATURES_FILE)))

def cli_device(plugins_file, config_file=None):
    """read_device() for the command line before Klipper starts: the
    device files of the config (config_file, default printer.cfg next to
    plugins_file), read as Klipper's user"""
    if config_file is None:
        config_file = os.path.join(
            os.path.dirname(os.path.abspath(plugins_file)), 'printer.cfg')
    with _klipper_ids():
        return read_device(*config_device_files(config_file))

def choose_host(plugins_file, klippy_dir=IMAGE_KLIPPY_DIR,
                enable_file=KILN_HOST_ENABLE, shipped_dir=SHIPPED_DIR,
                user_dir=USER_DIR, catalog_file=CATALOG_FILE, ifs_flag=None,
                bins=KILN_HOST_BINS, ports_of=native_ports,
                unported_of=unported, config_file=None,
                device_json=DEVICE_JSON, device=None):
    """S61klipper's choice before Klipper starts, as the record it keeps
    (HOST_FILE): {'host', 'reason', 'fallback', 'bin', 'ready_timeout',
    'native_ports', 'unported', 'default' (the switch isn't set: the
    device's default turned it on), and 'unported_note' when the sections
    weren't checked}; None when the kiln-host switch is off (host_switch).
    kiln-host only when the switch file is usable, Klipper is the image's
    (klippy_dir: not a daily package), kiln-host's binary runs, every
    plugin that runs (plan: skipped ones don't) can run there and no
    section of the config Klipper reads (config_file, default printer.cfg
    next to plugins_file, its includes and every running plugin's
    plugin.cfg) is one kiln-host refuses (kiln-host --unported; not
    checked when the binary doesn't answer that, 'unported' None); else
    Python klippy and why (the first of those that fails; every plugin
    that can't, each with its reason, then the refused sections)."""
    opts = host_options(enable_file, device_json)
    if opts is None:
        return None
    opts, err = opts
    rec = {'host': 'klippy', 'reason': '', 'fallback': False, 'bin': '',
           'ready_timeout': opts.get('ready_timeout', HOST_READY_TIMEOUT),
           'native_ports': {}, 'unported': None,
           'default': not host_switch(enable_file, device_json)[1]}
    if err:
        rec['reason'] = one_line("%s: %s" % (enable_file, err))
        return rec
    if os.path.realpath(klippy_dir) != os.path.realpath(IMAGE_KLIPPY_DIR):
        rec['reason'] = one_line(
            "Klipper runs from a daily package (%s); kiln-host follows the "
            "image's Klipper" % (klippy_dir,))
        return rec
    rec['bin'] = host_bin(opts, bins)
    ports, why = ports_of(rec['bin'])
    if why:
        rec['reason'] = one_line("kiln-host: " + why)
        return rec
    rec['native_ports'] = ports
    if device is None:
        device = cli_device(plugins_file, config_file)
    found = scan(shipped_dir, user_dir, catalog_file=catalog_file,
                 device=device)
    active = plan(read_enabled(plugins_file)[0], found,
                  (shipped_dir, user_dir), ifs_flag)[0]
    problems = []
    for name in active:
        why = kiln_host_problem(name, found[name], ports)
        if why:
            problems.append((name, why))
    rec['unported'], why = unported_of(rec['bin'])
    if why:
        rec['unported_note'] = one_line(why)
    else:
        config_dir = os.path.dirname(os.path.abspath(plugins_file))
        if config_file is None:
            config_file = os.path.join(config_dir, 'printer.cfg')
        dirs = {n: found[n]['dir'] for n in active}
        # S61klipper asks as root: read only what Klipper's user can read
        with _klipper_ids():
            sections = read_config_sections(
                config_file, [path for n in active for path in cfg_files(
                    found[n]['dir'], found[n].get('parts_on', ()))])[0]
        # A plugin named already: its sections add nothing
        named = set(n for n, _ in problems)
        problems += [(p, why) for p, why in section_problems(
            sections, rec['unported'], dirs, config_dir)
            if p is None or p not in named]
    if problems:
        rec['reason'] = one_line(problem_text(problems))
        return rec
    rec['host'] = 'kiln-host'
    return rec

def fallback_record(why, plugins_file, klippy_dir=IMAGE_KLIPPY_DIR,
                    **kw):
    """The record after kiln-host stopped (why: how): the choice made
    again first, so a plugin enabled while kiln-host ran (ENABLE_PLUGIN,
    then its RESTART, which kiln-host refuses) gives Python klippy and the
    plugin's reason, not a fallback. Only when the choice is still
    kiln-host: Python klippy with why, 'fallback' True. None when the
    switch is off by now."""
    rec = choose_host(plugins_file, klippy_dir, **kw)
    if rec is not None and rec['host'] == 'kiln-host':
        rec.update(host='klippy', fallback=True,
                   reason=one_line(fallback_reason(why)))
    return rec

def fallback_reason(why):
    """S61klipper's why as the reason: kiln-host's own last line (exit 3:
    the section it refuses and its file) after "(exit N): ", without the
    "(included from ...)" chain (kiln-host.err has it), so the reason
    stays short enough to end with what is refused"""
    why = " ".join(str(why).split())
    why = re.sub(r" \(included from [^()]*\)", "", why)
    m = re.match(r"^(.*?) \(exit (\d+): (?:kiln-host: )?(.*)\)$", why)
    if m is not None:
        why = "%s (exit %s): %s" % m.groups()
    return why

def host_warning_text(reason, fallback=False, err_file=HOST_ERR_FILE):
    """Klipper's warning when the switch is on but Python klippy runs;
    after kiln-host stopped (a fallback) it points at kiln-host's own
    output"""
    text = ("kiln-host is switched on, but this printer runs on Python "
            "klippy: %s%s Printing works as usual." % (
                reason, "" if reason.endswith(".") else "."))
    if fallback:
        text += " Details: %s" % (err_file,)
    return text

def write_host_record(rec, path=HOST_FILE):
    write_new(path, (json.dumps(rec, sort_keys=True) + "\n").encode())

def read_host(path=HOST_FILE):
    """S61klipper's record of the host it started: (host, reason, record).
    ('klippy', '', None) when there is none (the kiln-host switch is off,
    or Klipper was started some other way) or it is unusable."""
    try:
        rec = json.loads(read_regular(path))
    except (OSError, ValueError):
        return 'klippy', '', None
    if not isinstance(rec, dict) or rec.get('host') not in HOSTS \
            or not isinstance(rec.get('reason', ''), str):
        return 'klippy', '', None
    return rec['host'], rec.get('reason', ''), rec

def _alive(pid):
    """Whether process pid runs (not gone, not a zombie)"""
    try:
        with open("/proc/%d/stat" % (pid,), "rb") as f:
            st = f.read()
    except OSError:
        return False
    return st[st.rfind(b")") + 2:][:1] not in (b"Z", b"X", b"")

def host_wait(pid, sock_path, timeout, interval=1.):
    """S61klipper's watch: wait until the host pid serves its API socket
    as ready. One connection, asked "info" (as Moonraker asks it) every
    interval seconds. (0, "") ready; (1, "") the process ended; (3, why)
    an error or shutdown state, or not ready within timeout seconds (not
    2: that is the CLI's "unknown mode", S61klipper's plugins_cli asks the
    image's copy then)."""
    import socket
    import time
    deadline = time.monotonic() + timeout
    s, buf = None, b""
    try:
        while True:
            if not _alive(pid):
                return 1, ""
            if time.monotonic() >= deadline:
                return 3, "kiln-host not ready after %d s" % (timeout,)
            try:
                if s is None:
                    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    s.settimeout(2.)
                    s.connect(sock_path)
                    buf = b""
                s.sendall(b'{"id": 1, "method": "info", "params": {}}\x03')
                while b"\x03" not in buf:
                    chunk = s.recv(1 << 14)
                    if not chunk or len(buf) > READ_LIMIT:
                        raise OSError("connection closed")
                    buf += chunk
                msg, _, buf = buf.partition(b"\x03")
                res = json.loads(msg.decode('utf-8')).get('result')
                state = res.get('state') if isinstance(res, dict) else None
            except (OSError, ValueError, AttributeError):
                if s is not None:
                    s.close()
                s, state = None, None
            if state == 'ready':
                return 0, ""
            if state in ('error', 'shutdown'):
                message = res.get('state_message')
                return 3, one_line("kiln-host at startup: %s: %s" % (
                    state, message if isinstance(message, str) else ""))
            time.sleep(interval)
    finally:
        if s is not None:
            s.close()

class AD5XPlugins:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.gcode = self.printer.lookup_object('gcode')
        self.plugins_file = config.get(
            'plugins_file', os.path.join(CONFIG_DIR, 'plugins.cfg'))
        self.moonraker_file = config.get(
            'moonraker_file', os.path.join(CONFIG_DIR,
                                           'moonraker-plugins.conf'))
        self.shipped_dir = config.get('shipped_dir', SHIPPED_DIR)
        self.user_dir = config.get('user_dir', USER_DIR)
        self.staging_dir = config.get('staging_dir', STAGING_DIR)
        self.catalog_file = config.get('catalog_file', CATALOG_FILE)
        # plugin API 1.17: a fetched catalog (UPDATE_PLUGIN_CATALOG)
        self.catalog_download = config.get('catalog_download', None)
        self.catalog_key_file = config.get('catalog_key_file',
                                           CATALOG_KEY_FILE)
        self.restart_file = config.get('moonraker_restart_file',
                                       MOONRAKER_RESTART_FILE)
        self.ifs_mcu_dir = config.get('ifs_mcu_dir', IFS_MCU_DIR)
        self.ifs_klipper_flag = config.get('ifs_klipper_flag',
                                           IFS_KLIPPER_FLAG)
        self.generic_ifs_cfg = config.get('generic_ifs_cfg', GENERIC_IFS_CFG)
        self.factory_cfg = config.get('factory_cfg', FACTORY_CFG)
        # Root scripts: root's copies, the root update agent's folder
        self.roots_dir = config.get('plugins_root_dir', PLUGINS_ROOT_DIR)
        self.agent_dir = config.get('agent_dir', AGENT_DIR)
        # The Klipper host S61klipper started and why (plugin API 1.13)
        self.host_file = config.get('host_file', HOST_FILE)
        self.host, self.host_reason, self.host_record = read_host(
            self.host_file)
        # The printer (plugin API 1.22): device.json, the answers of its
        # probe, the feature registry
        self.device_files = (
            config.get('device_file', DEVICE_JSON),
            config.get('device_features_file', DEVICE_FEATURES),
            config.get('features_file', FEATURES_FILE))
        self.device = read_device(*self.device_files)
        self.confirm_file = os.path.join(self.user_dir, CONFIRM_NAME)
        # plugin API 1.23: probe plugins' calibration moved aside
        self.saved_dir = config.get('saved_dir', os.path.join(
            os.path.dirname(self.plugins_file), SAVED_DIR_NAME))
        self.root_done = None
        self.root_updates = []
        self._read_catalog()
        # The last install/update/remove result survives the Klipper restart
        # that enabling a plugin makes (the screen shows it after)
        self.job_file = os.path.join(self.user_dir, '.last-job.json')
        self.job = {'name': '', 'action': '', 'state': 'idle',
                    'message': ''}
        try:
            with open(self.job_file) as f:
                saved = json.load(f)
            if isinstance(saved, dict) and saved.get('state') in (
                    'done', 'failed'):
                self.job.update({k: str(saved.get(k, '')) for k in
                                 ('name', 'action', 'state', 'message')})
        except (OSError, ValueError):
            pass
        self.proc = None
        self.found = self._scan()
        # A plugin cloned by hand shows up without a command: the status
        # (the touch screen's Plugins page, Fluidd) rescans when the user
        # plugin folder changed, checked at most every DIR_CHECK seconds
        self.user_dir_mtime = dir_mtime(self.user_dir)
        self.next_dir_check = 0.
        # Enabled at this start (plugins.cfg as Klipper read it)
        self.loaded = read_enabled(self.plugins_file)[0]
        # Of those, the ones that run and the ones skipped (plan)
        self.active, self.skipped = plan(self.loaded, self.found,
                                         (self.shipped_dir, self.user_dir),
                                         self.ifs_klipper_flag)
        self.warnings = []
        self.modules = {}
        # Modules of the plugins' module_dirs, imported when first needed:
        # name -> (plugin, folder)
        self.lazy = {}
        # The plugin driving the IFS at this start ("": Kiln's [ifs])
        self.ifs_owner = (ifs_owners(self.active, self.found) or [""])[0]
        # Also while Klipper isn't ready: a plugin whose config stops
        # Klipper can be disabled from the console (also when the error is
        # raised below, by the IFS owner check or a plugin's extras)
        for cmd in ("ENABLE_PLUGIN", "DISABLE_PLUGIN", "LIST_PLUGINS"):
            self.gcode.register_command(cmd, getattr(self, "cmd_" + cmd),
                                        when_not_ready=True,
                                        desc=getattr(self, "cmd_%s_help" % cmd))
        self._start_active()
        self._start_host()
        self._check_ifs_owner(config)
        self._check_probe(config)
        self._load_extras(config)
        self.printer.register_event_handler("klippy:ready",
                                            self._handle_ready)
        for cmd in ("INSTALL_PLUGIN", "UPDATE_PLUGIN", "REMOVE_PLUGIN",
                    "UPDATE_PLUGIN_CATALOG"):
            self.gcode.register_command(cmd, getattr(self, "cmd_" + cmd),
                                        desc=getattr(self, "cmd_%s_help" % cmd))
    # Startup
    def _scan(self):
        self.device = read_device(*self.device_files)
        return scan(self.shipped_dir, self.user_dir, self.roots_dir,
                    self.catalog_file, self.catalog_download, self.device)
    def _warn(self, msg):
        logging.warning("ad5x_plugins: %s", msg)
        self.warnings.append(msg)
        pconfig = self.printer.lookup_object('configfile', None)
        if pconfig is not None and hasattr(pconfig, 'runtime_warning'):
            pconfig.runtime_warning(msg)
    def _start_active(self):
        """One warning per skipped plugin; plugins-active.cfg brought up to
        date (patch 0009 wrote it just before this config read, S61klipper
        at boot: normally it already is)."""
        self.uses_active = uses_active(self.factory_cfg)
        # An older ad5x.cfg reads plugins.cfg itself: the config is loaded
        parts = ("config, extras and Moonraker part" if self.uses_active
                 else "extras and Moonraker part")
        for name in self.loaded:
            if name in self.skipped:
                self._warn("Plugin %s skipped: %s. Its %s are not loaded "
                           "(DISABLE_PLUGIN NAME=%s)"
                           % (name, self.skipped[name], parts, name))
        # Two plugins with the same component, library or section: one
        # loses without an error, so say which
        for msg in collisions(self.loaded, self.found,
                              self.ifs_klipper_flag):
            self._warn(msg)
        _ACTIVE_SOURCE.update(plugins_file=self.plugins_file,
                              shipped_dir=self.shipped_dir,
                              user_dir=self.user_dir,
                              factory_cfg=self.factory_cfg,
                              catalog_file=self.catalog_file,
                              ifs_flag=self.ifs_klipper_flag,
                              device_files=self.device_files)
        if not self.uses_active:
            return
        probe = probe_path(self.plugins_file)
        probe_before = read_quiet(probe)
        try:
            before, text = write_active(
                self.plugins_file, self.shipped_dir, self.user_dir,
                self.found, ifs_flag=self.ifs_klipper_flag,
                device=self.device)[2:]
        except OSError as e:
            logging.info("ad5x_plugins: can't write %s: %s",
                         active_path(self.plugins_file), e)
            return
        if before is not None and \
                effective_lines(before) != effective_lines(text):
            self._warn("Plugins changed after Klipper read %s; RESTART to "
                       "load them as plugins.cfg says" % (ACTIVE_NAME,))
        elif probe_before is not None and effective_lines(probe_before) \
                != effective_lines(read_quiet(probe)):
            self._warn("The probe changed after Klipper read %s; RESTART "
                       "to load it as plugins.cfg says" % (PROBE_NAME,))
    def _start_host(self):
        """The host S61klipper started (its record, only with the
        kiln-host switch on): a warning with the reason when that is
        Python klippy, else a log line"""
        if self.host_record is None:
            return
        fallback = self.host_record.get('fallback')
        if self.host == 'klippy' and self.host_reason and (
                fallback or not self.host_record.get('default')):
            self._warn(host_warning_text(self.host_reason, fallback))
        elif self.host == 'klippy' and self.host_reason:
            # kiln-host on by the device's default only, and something
            # (a plugin, a config section) keeps Python klippy: no warning
            # for a choice the owner never made; host_reason has it
            logging.info("ad5x_plugins: Python klippy, not kiln-host (the "
                         "device's default): %s", self.host_reason)
        else:
            logging.info("ad5x_plugins: Klipper host %s (S61klipper's "
                         "choice)", self.host)
    def _host_warning(self, gcmd, name, info):
        """ENABLE_PLUGIN on kiln-host: a plugin that can't run there takes
        Klipper's next start (its RESTART too) to Python klippy; say so.
        Its modules, then its plugin.cfg's sections (with the --unported
        table of this start; not when there was none)"""
        if self.host != 'kiln-host' or self.host_record is None:
            return
        why = kiln_host_problem(name, info, record_ports(
            self.host_record.get('native_ports')))
        table = record_unported(self.host_record.get('unported'))
        if not why and table is not None:
            config_dir = os.path.dirname(os.path.abspath(self.plugins_file))
            files = cfg_files(info['dir'], info.get('parts_on', ()))
            sections = read_config_sections(files[0], files[1:])[0]
            problems = section_problems(sections, table,
                                        {name: info['dir']}, config_dir)
            why = problem_text([(None, w) for _, w in problems])
        if why:
            gcmd.respond_info(
                "Plugin %s can't run on kiln-host (%s): Klipper's next start "
                "runs Python klippy" % (name, why))
    def _write_active(self):
        """plugins-active.cfg from plugins.cfg now; the plugins that run."""
        if not self.uses_active:
            return plan(read_enabled(self.plugins_file)[0], self.found,
                        ifs_flag=self.ifs_klipper_flag)[0]
        try:
            return write_active(self.plugins_file, self.shipped_dir,
                                self.user_dir, self.found,
                                ifs_flag=self.ifs_klipper_flag,
                                device=self.device)[0]
        except OSError as e:
            logging.info("ad5x_plugins: can't write %s: %s",
                         active_path(self.plugins_file), e)
            return plan(read_enabled(self.plugins_file)[0], self.found,
                        ifs_flag=self.ifs_klipper_flag)[0]
    def _sync_ifs_mcu(self, names):
        try:
            return sync_ifs_mcu(names, self.found, self.ifs_mcu_dir,
                                self.ifs_klipper_flag, self.generic_ifs_cfg)
        except OSError as e:
            logging.info("ad5x_plugins: can't update %s: %s",
                         self.ifs_mcu_dir, e)
            return False
    def _check_ifs_owner(self, config):
        """A plugin that owns the IFS: with Kiln's [ifs] off and Kiln's
        IFS pins left out. Kiln's IFS pins back when no plugin owns it.
        plan already skipped an owner while the IFS doesn't answer as
        Klipper, and a second one (the first in plugins.cfg drives the
        IFS)."""
        owners = ifs_owners(self.active, self.found)
        # plugins.cfg edited by hand since the link was set: Klipper has
        # read the old pins; fixed for the next start
        if self._sync_ifs_mcu(self.active):
            raise config.error(
                "The IFS changed hands (%s); RESTART to load its pins"
                % ("plugin " + owners[0] if owners
                   else "Kiln's IFS module",))
        if owners and self.printer.lookup_object('ifs', None) is not None:
            raise config.error(
                "Plugin %s drives the IFS: its plugin.cfg must set "
                "[ifs] enable: False" % (owners[0],))
    def _check_probe(self, config):
        """plugin API 1.23: a plugin that provides the probe is on but
        can't run. probe-active.cfg left Kiln's stock probe out (it could
        drive the nozzle into the bed on a printer fitted with another
        probe): Klipper stops here, with why."""
        if not self.device.get('probe_config'):
            return
        wanted = probe_providers(self.loaded, self.found)
        if wanted and not probe_providers(self.active, self.found):
            raise config.error(
                "Plugin %s provides the probe but can't run: %s. Kiln's "
                "stock probe is not loaded in its place. Fix that, or "
                "DISABLE_PLUGIN NAME=%s to go back to the stock probe"
                % (wanted[0], self.skipped.get(wanted[0], "skipped"),
                   wanted[0]))
    def _load_extras(self, config):
        core = os.path.dirname(os.path.abspath(__file__))
        # Libraries the plugins bring (python/), after Klipper's own
        for d in plugin_paths(self.loaded, self.found,
                              self.ifs_klipper_flag)[0]:
            if d not in sys.path:
                sys.path.append(d)
        wanted = {}
        lazy = {}
        # lower-case module name -> (plugin, "folder/file")
        seen = {}
        for name in self.active:
            info = self.found[name]
            dirs = []
            if info['extras']:
                dirs.append((os.path.join(info['dir'], 'extras'), wanted))
            for d in info.get('module_dirs', []):
                rel = os.path.relpath(d, info['dir']).replace(os.sep, '/')
                if not os.path.isdir(d):
                    self._warn("Plugin %s: module folder %s is missing, its "
                               "modules are not loaded" % (name, rel))
                elif not inside(d, info['dir']):
                    self._warn("Plugin %s: module folder %s leads out of the "
                               "plugin folder (a link), its modules are not "
                               "loaded" % (name, rel))
                else:
                    dirs.append((d, lazy))
            for ext, into in dirs:
                rel = os.path.relpath(ext, info['dir']).replace(os.sep, '/')
                for mod, fn in extras_modules(ext):
                    if not MODULE_RE.match(mod):
                        continue
                    if into is lazy and not inside(os.path.join(ext, fn),
                                                   info['dir']):
                        self._warn("Plugin %s: %s/%s leads out of the plugin "
                                   "folder (a link), not loaded" % (
                                       name, rel, fn))
                        continue
                    if is_core_module(mod, core):
                        raise config.error(
                            "Plugin %s: %s/%s has the name of a Klipper "
                            "module; rename it" % (name, rel, fn))
                    # names that differ only in case are one name here
                    other = seen.get(mod.lower())
                    if other is not None:
                        raise config.error(
                            "Plugins %s and %s both have a module %s"
                            % (other[0], name, mod) if other[0] != name else
                            "Plugin %s has module %s twice (%s/%s, %s)"
                            % (name, mod, rel, fn, other[1]))
                    seen[mod.lower()] = (name, "%s/%s" % (rel, fn))
                    into[mod] = (name, ext)
        # The plugins' extras/ dirs join the extras package path (after
        # Klipper's own), so plugin modules and packages import as
        # extras.<module> and import each other. A RESTART starts over:
        # the last start's dirs and modules are dropped first.
        path = sys.modules['extras'].__path__
        for d in _PLUGIN_EXTRAS_DIRS:
            if d in path:
                path.remove(d)
        for full in list(sys.modules):
            if full.split('.')[0] == 'extras' and len(full.split('.')) > 1 \
                    and full.split('.')[1] in _PLUGIN_MODULES:
                del sys.modules[full]
        del _PLUGIN_EXTRAS_DIRS[:]
        _PLUGIN_MODULES.clear()
        for name, ext in list(wanted.values()) + list(lazy.values()):
            if ext not in path:
                path.append(ext)
                _PLUGIN_EXTRAS_DIRS.append(ext)
        # imported later (or by another module): dropped at the next start
        _PLUGIN_MODULES.update(lazy)
        self.lazy = lazy
        for mod, (name, ext) in sorted(wanted.items()):
            full = 'extras.' + mod
            _PLUGIN_MODULES.add(mod)
            try:
                module = importlib.import_module(full)
            except Exception as e:
                sys.modules.pop(full, None)
                logging.exception("ad5x_plugins: loading %s from %s", mod,
                                  ext)
                raise config.error("Plugin %s: extras/%s failed to load: "
                                   "%s" % (name, mod, e))
            self.modules[mod] = module
            logging.info("ad5x_plugins: loaded %s from plugin %s", mod, name)
        if not self.modules and not self.lazy:
            return
        # printer.load_object() only looks in klippy/extras: also find the
        # plugin modules (a plugin module may load another's section)
        self._klipper_load_object = self.printer.load_object
        self.printer.load_object = self._load_object
        # Objects for the plugin modules' config sections, as Klipper's
        # loader makes them for its own
        for section in config.get_prefix_sections(''):
            sname = section.get_name()
            if sname.split()[0] in self.modules or \
                    sname.split()[0] in self.lazy:
                self._load_object(config, sname)
    def _module(self, config, mod):
        """The plugin module named mod, importing a module_dirs one the
        first time it is needed; None for a module no plugin has."""
        module = self.modules.get(mod)
        if module is not None or mod not in self.lazy:
            return module
        name, ext = self.lazy[mod]
        full = 'extras.' + mod
        try:
            module = importlib.import_module(full)
        except Exception as e:
            sys.modules.pop(full, None)
            logging.exception("ad5x_plugins: loading %s from %s", mod, ext)
            rel = os.path.relpath(ext, self.found[name]['dir'])
            raise config.error("Plugin %s: %s/%s failed to load: %s" % (
                name, rel.replace(os.sep, '/'), mod, e))
        self.modules[mod] = module
        logging.info("ad5x_plugins: loaded %s from plugin %s (%s)", mod,
                     name, ext)
        return module
    def _load_object(self, config, section, *default):
        parts = section.split()
        module = self._module(config, parts[0]) if parts else None
        if module is None or self.printer.lookup_object(
                section, None) is not None:
            return self._klipper_load_object(config, section, *default)
        init = getattr(module, 'load_config_prefix' if len(parts) > 1
                       else 'load_config', None)
        if init is None:
            if default:
                return default[0]
            raise config.error("Unable to load module '%s'" % (section,))
        obj = init(config.getsection(section))
        self.printer.add_object(section, obj)
        return obj
    def _handle_ready(self):
        # Keep the Moonraker list in step (a system update may have added
        # or dropped a plugin's moonraker.conf). Moonraker reads it at its
        # next start.
        self._write_moonraker(self.loaded)
        # Root scripts of the enabled plugins: update.sh where root/ changed
        self._check_root_updates()
    def _write_moonraker(self, names):
        try:
            return write_moonraker(self.moonraker_file, names, self.found,
                                   self.ifs_klipper_flag)
        except OSError as e:
            logging.info("ad5x_plugins: can't write %s: %s",
                         self.moonraker_file, e)
            return False
    # plugins.cfg
    def _write_enabled(self, enable=(), disable=()):
        """Add include lines for enable, drop the lines of disable (and
        duplicate lines of any plugin); other lines are kept as they are."""
        lines = read_enabled(self.plugins_file)[1]
        if lines is None:
            lines = PLUGINS_HEADER.splitlines()
        out, seen = [], set()
        for line in lines:
            m = INCLUDE_RE.match(line)
            if m is not None:
                name = m.group('name')
                if name in disable or name in seen:
                    continue
                seen.add(name)
            out.append(line)
        for name in enable:
            if name not in seen:
                out.append("[include %s/plugi[n].cfg]"
                           % (self.found[name]['dir'],))
        write_if_changed(self.plugins_file, "\n".join(out) + "\n")
        names = read_enabled(self.plugins_file)[0]
        self._sync_ifs_mcu(self._write_active())
        return names
    # plugin API 1.23: a probe plugin's calibration in printer.cfg
    def _saved_path(self, name):
        return os.path.join(self.saved_dir, name + ".cfg")
    def _config_file(self):
        """printer.cfg as Klipper started with it, None when unknown"""
        args = getattr(self.printer, 'get_start_args', None)
        path = (args() if args is not None else {}).get('config_file')
        return path if isinstance(path, str) and path else None
    def _save_pending(self):
        pconfig = self.printer.lookup_object('configfile', None)
        try:
            return bool(pconfig.get_status(
                self.printer.get_reactor().monotonic()).get(
                    'save_config_pending'))
        except Exception:
            return False
    def _autosave_sync(self, drop=(), add=()):
        """Klipper's own copy of the SAVE_CONFIG block like printer.cfg
        now, so a SAVE_CONFIG before the restart (RESTART=0) writes it as
        it is. Klipper's configfile internals: skipped when not there."""
        pconfig = self.printer.lookup_object('configfile', None)
        fc = getattr(getattr(pconfig, 'autosave', None), 'fileconfig', None)
        if fc is None:
            return
        try:
            for sec in list(fc.sections()):
                if section_key(sec) in drop:
                    fc.remove_section(sec)
            if add:
                fc.read_string("\n".join(line[4:] for k, c in add
                                          for line in c) + "\n")
        except Exception:
            logging.exception("ad5x_plugins: Klipper's SAVE_CONFIG copy")
    def _refuse_pending(self, gcmd, name, what):
        if self._save_pending():
            raise gcmd.error(
                "Plugin %s not %s: printer.cfg's SAVE_CONFIG block changes "
                "for its calibration, and Klipper has SAVE_CONFIG changes not "
                "written yet. SAVE_CONFIG (or RESTART to drop them) first, "
                "then try again" % (name, what))
    def _move_aside(self, gcmd, name, info, what="disabled"):
        """Before plugin name goes off: its saved_sections out of
        printer.cfg's SAVE_CONFIG block into SAVED_DIR_NAME/<name>.cfg
        (Klipper would stop on sections nothing reads). A message for the
        console, "" when nothing moved; gcmd.error (the plugin stays on)
        when they are there and can't be moved."""
        keys = set(section_key(s) for s in
                   (info or {}).get('saved_sections', ()))
        path = self._config_file()
        if not keys or path is None:
            return ""
        try:
            text = read_printer_cfg(path)
            new, taken, nxt = take_sections(text, keys)
        except (OSError, ValueError) as e:
            raise gcmd.error(
                "Plugin %s not %s: can't read the SAVE_CONFIG block of %s "
                "(%s) to move its calibration aside" % (name, what, path, e))
        if not taken:
            return ""
        self._refuse_pending(gcmd, name, what)
        saved = self._saved_path(name)
        try:
            os.makedirs(self.saved_dir, exist_ok=True)
            base = os.path.splitext(os.path.basename(path))[0]
            first = re.compile(re.escape(base) + r"-\d{8}_\d{6}\.cfg$")
            if not any(first.match(f) for f in os.listdir(self.saved_dir)):
                # printer.cfg as it was, the first time
                write_new(os.path.join(self.saved_dir, "%s-%s.cfg" % (
                    base, time.strftime("%Y%m%d_%H%M%S"))),
                    text.encode("utf-8"))
            write_new(saved, saved_text(
                name, path, taken, nxt,
                time.strftime("%Y-%m-%d %H:%M")).encode("utf-8"))
            write_new(path, new.encode("utf-8"))
        except OSError as e:
            raise gcmd.error("Plugin %s not %s: can't move its calibration "
                             "aside: %s" % (name, what, e))
        self._autosave_sync(drop=keys)
        names = ", ".join("[%s]" % (c[0][4:].strip()[1:-1],)
                          for k, c in taken)
        logging.info("ad5x_plugins: %s: %s moved from %s to %s", name,
                     names, path, saved)
        return ("Plugin %s: its calibration %s moved out of %s's SAVE_CONFIG "
                "block to %s; ENABLE_PLUGIN NAME=%s puts it back"
                % (name, names, os.path.basename(path), saved, name))
    def _put_back_check(self, gcmd, name, info):
        """ENABLE_PLUGIN, before anything changes: refused while Klipper
        has SAVE_CONFIG changes waiting and the calibration would go
        back"""
        if os.path.isfile(self._saved_path(name)) and \
                info.get('saved_sections') and self._config_file():
            self._refuse_pending(gcmd, name, "enabled")
    def _put_back(self, name, info):
        """After plugin name went on: its sections moved aside back into
        printer.cfg's SAVE_CONFIG block, unless printer.cfg has any of
        them (calibrated again since: printer.cfg's win, the file moved
        aside stays). A message for the console, "" when nothing to do."""
        saved = self._saved_path(name)
        keys = set(section_key(s) for s in info.get('saved_sections', ()))
        path = self._config_file()
        if not keys or path is None or not os.path.isfile(saved):
            return ""
        try:
            every, nxt = read_saved(read_regular(saved))
            taken = [c for c in every if c[0] in keys]
            text = read_printer_cfg(path)
            there = split_autosave(text)[1]
        except (OSError, ValueError) as e:
            return ("Plugin %s: its calibration in %s didn't go back into "
                    "%s: %s" % (name, saved, path, e))
        have = [k for k, c in (there or ([], []))[1] if k in keys]
        if have:
            logging.info("ad5x_plugins: %s: %s has %s, %s kept aside",
                         name, path, have, saved)
            return ("Plugin %s: %s has its calibration ([%s]), calibrated "
                    "again since it was moved aside: that one is used; the "
                    "old one stays in %s" % (name, os.path.basename(path),
                                            "], [".join(have), saved))
        if not taken:
            return ""
        try:
            write_new(path, put_sections(text, taken, nxt).encode("utf-8"))
        except (OSError, ValueError) as e:
            return ("Plugin %s: its calibration in %s didn't go back into "
                    "%s: %s" % (name, saved, path, e))
        if len(taken) == len(every):
            unlink_quiet(saved)
        self._autosave_sync(add=taken)
        logging.info("ad5x_plugins: %s: %s back in %s", name, saved, path)
        return ("Plugin %s: its calibration %s is back in %s's SAVE_CONFIG "
                "block" % (name, ", ".join("[%s]" % (c[0][4:].strip()[1:-1],)
                                           for k, c in taken),
                           os.path.basename(path)))
    # The stock probe's z_offset in the setup wizard's tuning file
    # ([kiln_setup] tuning_sections: probe; SAVE_CONFIG puts it there).
    # Klipper reads that file whatever the probe is: with a probe plugin
    # on it would stop on the section (no pin), or give a plugin's own
    # [probe] the stock probe's z_offset. So the section follows the
    # probe: aside (PROBE_TUNING_NAME in saved_dir) while a plugin is the
    # probe, back when the stock probe is; a plugin's own [probe] there
    # the other way round, in its own file.
    def _probe_tuning_file(self):
        """The tuning file a [probe] z_offset is saved in, None when this
        printer has none (no probe slot, no [kiln_setup] naming probe)"""
        if not self.device.get('probe_config'):
            return None
        setup = self.printer.lookup_object('kiln_setup', None)
        path = getattr(setup, 'tuning_file', None)
        if not path or 'probe' not in getattr(setup, 'tuning_sections', ()):
            return None
        return path
    def _probe_tuning_saved(self, owner):
        """Where owner's [probe] is kept: a plugin's name, None Kiln's
        stock probe (no plugin's name has a dot)"""
        return os.path.join(self.saved_dir, PROBE_TUNING_NAME if owner
                            is None else "probe-tuning.%s.cfg" % (owner,))
    def _probe_tuning_check(self, gcmd, name, info, what):
        """Before a probe plugin goes on or off: refused while Klipper
        has a [probe] option waiting for SAVE_CONFIG. Saved after the
        switch it would land in the tuning file for the other probe."""
        if info is not None and 'probe' not in info.get('provides', ()):
            return
        if self._probe_tuning_file() is None:
            return
        pconfig = self.printer.lookup_object('configfile', None)
        try:
            items = pconfig.get_status(
                self.printer.get_reactor().monotonic()).get(
                    'save_config_pending_items') or {}
        except Exception:
            # no configfile status (Klipper's internals): nothing known
            # to wait
            logging.exception("ad5x_plugins: SAVE_CONFIG's pending items")
            items = {}
        if any(section_key(sec) == 'probe' for sec in items):
            raise gcmd.error(
                "Plugin %s not %s: Klipper has a [probe] z_offset not saved "
                "yet, which would be saved for the other probe after the "
                "switch. SAVE_CONFIG (or RESTART to drop it) first, then "
                "try again" % (name, what))
    def _probe_tuning_swap(self, old, new):
        """The probe changes from old to new (a plugin's name, None the
        stock probe): the tuning file's [probe] section goes to old's
        kept file, new's kept one comes back. (old's section was moved
        aside, new's was put back). OSError when a file can't be
        written; the tuning file is written last but one, so a failure
        leaves the section where Klipper reads it or in both places."""
        path = self._probe_tuning_file()
        if path is None:
            return False, False
        text = read_quiet(path) or ""
        kept, section = split_tuning_probe(text)
        back_file = self._probe_tuning_saved(new)
        back = split_tuning_probe(read_quiet(back_file) or "")[1]
        if not section and not back:
            return False, False
        if section:
            os.makedirs(self.saved_dir, exist_ok=True)
            who = "plugin %s's probe" % (old,) if old else "the stock probe"
            write_new(self._probe_tuning_saved(old), "\n".join([
                "# Kiln OS: the [probe] section of %s, saved for %s."
                % (path, who),
                "# Kept here while another probe is the printer's "
                "(moved %s); put" % (time.strftime("%Y-%m-%d %H:%M"),),
                "# back when %s is the probe again. docs/plugin-api.md"
                % (who,),
                "# \"Probe plugins\"."] + section + [""]).encode("utf-8"))
        while kept and not kept[-1].strip():
            kept.pop()
        if back:
            kept += ([""] if kept else []) + back
        write_new(path, ("\n".join(kept) + "\n" if kept
                         else "").encode("utf-8"))
        if back:
            unlink_quiet(back_file)
        logging.info("ad5x_plugins: [probe] in %s: %s -> %s (aside %s, "
                     "back %s)", path, old or "stock", new or "stock",
                     bool(section), bool(back))
        return bool(section), bool(back)
    def _probe_tuning_on(self, name, info):
        """After the checks, as probe plugin name goes on: a message for
        the console, "" nothing to do. OSError: can't be done (the
        plugin must stay off)."""
        if 'probe' not in info.get('provides', ()):
            return ""
        aside, back = self._probe_tuning_swap(None, name)
        tuning = os.path.basename(self._probe_tuning_file() or "")
        out = []
        if aside:
            out.append("the stock probe's saved z_offset ([probe] in %s) is "
                       "kept in %s while it is the probe; DISABLE_PLUGIN "
                       "NAME=%s puts it back" % (
                           tuning, self._probe_tuning_saved(None), name))
        if back:
            out.append("its own [probe] is back in %s" % (tuning,))
        return "Plugin %s: %s" % (name, "; ".join(out)) if out else ""
    def _probe_tuning_off(self, gcmd, name, info, what="disabled"):
        """Before probe plugin name goes off (info None: its folder is
        gone, taken as the probe when the stock probe's section is kept
        aside): a message for the console, "" nothing to do; gcmd.error
        (the plugin stays on) when it can't be done."""
        if info is None:
            if not os.path.isfile(self._probe_tuning_saved(None)):
                return ""
        elif 'probe' not in info.get('provides', ()):
            return ""
        try:
            aside, back = self._probe_tuning_swap(name, None)
        except OSError as e:
            raise gcmd.error("Plugin %s not %s: can't put the stock probe's "
                             "saved z_offset back: %s" % (name, what, e))
        tuning = os.path.basename(self._probe_tuning_file() or "")
        out = []
        if back:
            out.append("the stock probe's saved z_offset is back in %s"
                       % (tuning,))
        if aside:
            out.append("its own [probe] in %s is kept in %s" % (
                tuning, self._probe_tuning_saved(name)))
        return "Plugin %s: %s" % (name, "; ".join(out)) if out else ""
    # Commands
    def _check_idle(self, gcmd):
        ps = self.printer.lookup_object('print_stats', None)
        if ps is not None and ps.get_status(
                self.printer.get_reactor().monotonic()).get(
                    'state') in BUSY_STATES:
            raise gcmd.error("Plugins can't be switched during a print "
                             "(Klipper restarts)")
    def _apply(self, gcmd, enable=(), disable=(), restart=None):
        """Write plugins.cfg, restart Moonraker if its parts changed, then
        Klipper (RESTART=0: later). gcmd None: from a background job (root's
        answer came); restart then says whether to restart."""
        respond = (gcmd.respond_info if gcmd is not None
                   else self.gcode.respond_info)
        if restart is None:
            restart = gcmd.get_int('RESTART', 1)
        try:
            names = self._write_enabled(enable, disable)
        except OSError as e:
            msg = "Can't write %s: %s" % (self.plugins_file, e)
            if gcmd is not None:
                raise gcmd.error(msg)
            raise Exception(msg)
        changed = self._write_moonraker(names)
        if changed or any(touches_moonraker(self.found.get(n))
                          for n in list(enable) + list(disable)):
            self._restart_moonraker(gcmd)
        if restart:
            respond("Restarting Klipper")
            if gcmd is not None:
                self.gcode.run_script_from_command("RESTART")
            else:
                self.gcode.run_script("RESTART")
        else:
            respond("Takes effect at the next RESTART")
    def _restart_moonraker(self, gcmd=None):
        """Ask the root update agent to restart Moonraker (it reads the
        plugins' Moonraker parts at its start)."""
        try:
            with open(self.restart_file, "w") as f:
                f.write("plugins\n")
            msg = "Moonraker restarts for the plugin's Moonraker part"
        except OSError as e:
            logging.info("ad5x_plugins: %s: %s", self.restart_file, e)
            msg = "The Moonraker part changes when Moonraker restarts (reboot)"
        if gcmd is not None:
            gcmd.respond_info(msg)
        else:
            self.gcode.respond_info(msg)
    # Catalog plugins: git in the background
    def _read_catalog(self):
        """self.catalog: the catalog as this printer offers it
        (shown_catalog); self.catalog_all: every entry, for is_official"""
        self.catalog_all = read_catalog(self.catalog_file,
                                        self.catalog_download)
        self.catalog = shown_catalog(self.catalog_all, self.device)
    def _catalog_entry(self, gcmd):
        name = gcmd.get('NAME').strip().lower()
        self._read_catalog()
        hidden = self.catalog_all.get(name)
        if name not in self.catalog and hidden is not None:
            raise gcmd.error("Plugin %s is made for %s; the AD5X doesn't "
                             "offer it" % (name, made_for(hidden['devices'])))
        if name not in self.catalog:
            raise gcmd.error("'%s' is not in the plugin catalog. Offered: %s"
                             % (name, ", ".join(sorted(self.catalog))
                                or "none"))
        return name, self.catalog[name]
    def _start_job(self, gcmd, name, action, argv, done, extra_env=None):
        if self.job['state'] == 'running':
            raise gcmd.error("Busy: %s %s" % (self.job['action'],
                                              self.job['name']))
        try:
            self._spawn(name, action, argv, done, extra_env)
        except OSError as e:
            raise gcmd.error("Can't run git: %s" % (e,))
        gcmd.respond_info(self.job['message'])
    def _spawn(self, name, action, argv, done, extra_env=None,
               message=None):
        """Run argv in the background as the job (name, action); done(rc,
        output) gives its result when it ends (or GIT_TIMEOUT passes). A
        done may start the next step with _spawn (the submodules after a
        clone): that one reports itself. OSError when argv can't run (the
        job is left as it was then)."""
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
        env.update(extra_env or {})
        env.setdefault('HOME', '/home/klipper')
        # A session of its own: a timeout kills git and what it started
        # (git submodule runs clones, which run git-remote-https)
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, env=env, start_new_session=True)
        self.job = {'name': name, 'action': action, 'state': 'running',
                    'message': message or "%s %s..." % (action, name)}
        self.job_done = done
        reactor = self.printer.get_reactor()
        self.job_end = reactor.monotonic() + GIT_TIMEOUT
        reactor.register_timer(self._poll_job, reactor.monotonic() + .5)
    def _poll_job(self, eventtime):
        rc = self.proc.poll()
        if rc is None:
            if eventtime < self.job_end:
                return eventtime + .5
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                self.proc.kill()
            rc = self.proc.wait()
            out = "timed out"
        else:
            out = git_output(self.proc.stdout.read().decode('utf-8',
                                                            'replace'))
        self.proc.stdout.close()
        self.proc = None
        job = self.job
        try:
            msg = self.job_done(rc, out.strip())
            state = 'done'
        except Exception as e:
            msg, state = str(e), 'failed'
        self.gcode.respond_info("%s %s: %s" % (job['action'], job['name'],
                                               msg))
        # done may have started the next job (ENABLE_PLUGIN ROOT=1 after an
        # install, the submodules after a clone): that one reports itself
        if self.job is job:
            self.job.update({'state': state, 'message': msg})
            self._save_job()
        return self.printer.get_reactor().NEVER
    def _save_job(self):
        try:
            write_if_changed(self.job_file, json.dumps(self.job))
        except OSError as e:
            logging.info("ad5x_plugins: %s: %s", self.job_file, e)
    # Root scripts: requests to the root update agent
    def _root_copy(self, name):
        return os.path.join(self.roots_dir, name)
    def _root_request(self, gcmd, name, action, done):
        """Ask root to run the plugin's root/<action>.sh (install, update,
        uninstall; lib/plugin-root.sh). In the background, like the git
        jobs (printer.ad5x_plugins.job): done(answer) is called with root's
        answer ("ok", "failed: ...", "timed out", "refused: ..."), or with
        a failure after ROOT_WAIT without one. done reports the end
        (_end_job); an exception there fails the job with its text."""
        if self.job['state'] == 'running':
            raise self.printer.command_error("Busy: %s %s" % (
                self.job['action'], self.job['name']))
        # Another printer may have no root update agent yet (S68ad5x-
        # update-agent runs on the AD5X only): said at once, not after
        # ROOT_WAIT or as a missing file. The AD5X is unchanged.
        if not self.device['ad5x'] and not os.path.isdir(self.agent_dir):
            raise self.printer.command_error(
                "Plugin %s: its root/%s.sh can't run on this printer: "
                "Kiln OS has no root update agent here yet (%s missing)"
                % (name, action, self.agent_dir))
        tar = os.path.join(self.agent_dir, "plugin-%s.tar" % (name,))
        request = os.path.join(self.agent_dir, "plugin-request")
        sha = ""
        try:
            if action != 'uninstall':
                data, sha = pack_root(os.path.join(
                    self.found[name]['dir'], 'root'))
        except (KeyError, OSError, ValueError) as e:
            raise self.printer.command_error(
                "Plugin %s: its root/ folder can't be packed: %s"
                % (name, e))
        # plugin API 1.22: for a plugin that runs on this printer by its
        # owner's confirmation, the key of the confirmed copy: root marks
        # its copy with it, and runs the plugin's boot scripts only while
        # the plugin is that copy (lib/plugin-root.sh)
        info = self.found.get(name) or {}
        key = info.get('confirm_key', '') if info.get('confirm') and \
            action != 'uninstall' else ''
        try:
            # an answer to an older request (Klipper restarted meanwhile)
            unlink_quiet(os.path.join(self.agent_dir, "plugin-status"))
            if action != 'uninstall':
                write_new(tar, data)
            write_new(request, ("%s\n%s\n%s\n%s" % (
                action, name, sha, key + "\n" if key else "")).encode())
        except OSError as e:
            unlink_quiet(tar)
            raise self.printer.command_error(
                "Can't ask root to run %s's root/%s.sh: %s"
                % (name, action, e))
        self.job = {'name': name, 'action': 'root ' + action,
                    'state': 'running',
                    'message': "running root/%s.sh as root..." % (action,)}
        self.root_done = done
        reactor = self.printer.get_reactor()
        self.root_end = reactor.monotonic() + ROOT_WAIT
        reactor.register_timer(self._poll_root, reactor.monotonic() + 1.)
        msg = "Plugin %s: %s" % (name, self.job['message'])
        if gcmd is not None:
            gcmd.respond_info(msg)
        else:
            self.gcode.respond_info(msg)
    def _poll_root(self, eventtime):
        status = os.path.join(self.agent_dir, "plugin-status")
        try:
            answer = (read_regular(status, 512).strip().splitlines()
                      or ["failed: empty answer"])[0]
        except FileNotFoundError:
            answer = None
        except (OSError, ValueError) as e:
            answer = "failed: root's answer can't be read (%s)" % (e,)
        if answer is None:
            if eventtime < self.root_end:
                return eventtime + 1.
            answer = ("failed: no answer from root in %d s (is "
                      "S68ad5x-update-agent running?)" % (ROOT_WAIT,))
        # Klipper's own files: the request and the tar are gone when root
        # took them; still there, root never saw them
        name = self.job['name']
        for f in ("plugin-status", "plugin-request", "plugin-%s.tar" % name):
            unlink_quiet(os.path.join(self.agent_dir, f))
        done, self.root_done = self.root_done, None
        try:
            done(answer)
        except Exception as e:
            self._end_job('failed', str(e))
        return self.printer.get_reactor().NEVER
    def _end_job(self, state, msg):
        """The job's end: state done or failed, saved, in the console."""
        self.job.update({'state': state, 'message': msg})
        self._save_job()
        self.gcode.respond_info("%s %s: %s" % (self.job['action'],
                                               self.job['name'], msg))
    def _root_gate(self, gcmd, name, info):
        """A plugin with root scripts is enabled only with ROOT=1."""
        if info['root'] and not gcmd.get_int('ROOT', 0):
            raise gcmd.error(
                "Plugin %s runs code as root (its root/ scripts run as root "
                "when it is enabled, updated and disabled). Read them "
                "first (%s/root); to go ahead: ENABLE_PLUGIN NAME=%s ROOT=1"
                % (name, info['dir'], name))
    def _check_root_updates(self):
        """At klippy:ready: an enabled plugin whose root/ is not what root
        has a copy of (a plugin update since) gets its update.sh run, one
        plugin after the other, when root/ is what git checked out or the
        plugin is shipped; otherwise a warning (ENABLE_PLUGIN ROOT=1 runs
        it). An enabled plugin with root scripts but no root copy (enabled
        before it had them) gets a warning."""
        self.root_updates = []
        for name in self.active:
            info = self.found[name]
            if not info['root']:
                continue
            if not info['root_installed']:
                self._warn("Plugin %s has root scripts that were never "
                           "installed: DISABLE_PLUGIN NAME=%s, then "
                           "ENABLE_PLUGIN NAME=%s ROOT=1" % (name, name, name))
                continue
            try:
                changed = self._root_changed(name, info)
            except (OSError, ValueError) as e:
                self._warn("Plugin %s: its root/ folder can't be packed, "
                           "no update.sh: %s" % (name, e))
                continue
            if not changed:
                continue
            # Run by itself only what the plugin's author shipped (git, the
            # image); files uploaded or copied in wait for ROOT=1
            if info['source'] == 'shipped' or root_from_git(info['dir']):
                self.root_updates.append(name)
            else:
                self._warn("Plugin %s: its root/ changed outside git "
                           "(uploaded or copied in), so update.sh doesn't "
                           "run by itself. Read %s/root, then: ENABLE_PLUGIN "
                           "NAME=%s ROOT=1" % (name, info['dir'], name))
        if self.root_updates:
            reactor = self.printer.get_reactor()
            reactor.register_timer(self._next_root_update,
                                   reactor.monotonic() + 1.)
    def _root_changed(self, name, info):
        """Whether the plugin's root/ differs from root's copy (.sha256).
        OSError or ValueError when root/ can't be packed."""
        sha = pack_root(os.path.join(info['dir'], 'root'))[1]
        try:
            have = read_regular(os.path.join(self._root_copy(name),
                                             '.sha256'), 128).strip()
        except (OSError, ValueError):
            have = ""
        return have != sha
    def _update_done(self, answer):
        if answer == 'ok':
            self._end_job('done', "root/update.sh ok")
        else:
            self._end_job('failed', "root/update.sh %s" % (answer,))
    def _next_root_update(self, eventtime):
        if self.job['state'] == 'running':
            return eventtime + 2.
        if not self.root_updates:
            return self.printer.get_reactor().NEVER
        name = self.root_updates.pop(0)
        try:
            self._root_request(None, name, 'update', self._update_done)
        except Exception as e:
            self._warn("Plugin %s: update.sh not run: %s" % (name, e))
        if self.root_updates:
            return eventtime + 2.
        return self.printer.get_reactor().NEVER
    def _restart_after(self, info, msg):
        """Restart what a changed enabled plugin needs; returns msg."""
        msg += "; restarting Klipper"
        self.job.update({'state': 'done', 'message': msg})
        self._save_job()
        # An update may have made it an IFS owner, or not, or unusable
        self._sync_ifs_mcu(self._write_active())
        if touches_moonraker(info):
            self._restart_moonraker()
        self.gcode.run_script("RESTART")
        return msg
    cmd_INSTALL_PLUGIN_help = ("Install a plugin from the catalog: NAME= "
                               "[ENABLE=1 [ROOT=1] [FORCE=1]]")
    def _pin(self, d, commit, then, name, action, cleanup=None):
        """Pinned catalog entries (plugin API 1.11): check out commit in d
        (detached HEAD), fetching it from origin first when the clone or
        fetch didn't bring it (not on a branch). then() continues the job;
        failures call cleanup() (if given) and raise. Local changes are
        kept unless they collide."""
        def fail(msg):
            if cleanup:
                cleanup()
            raise Exception(msg)
        checkout = ["git", "-C", d, "checkout", "-q", "--detach", commit]
        rc, out = run_git(checkout)
        if rc == 0:
            return then()
        rc2, _ = run_git(["git", "-C", d, "cat-file", "-e",
                          commit + "^{commit}"])
        if rc2 == 0:
            fail("can't check out the catalog's commit %s: %s"
                 % (commit[:7], out[-300:]))
        def fetched(rc, out):
            if rc != 0:
                fail("the catalog's commit %s isn't on the plugin's "
                     "repository: %s" % (commit[:7], out[-300:]))
            rc, out = run_git(checkout)
            if rc != 0:
                fail("can't check out the catalog's commit %s: %s"
                     % (commit[:7], out[-300:]))
            return then()
        try:
            self._spawn(name, action, ["git", "-C", d, "fetch", "-q",
                                       "origin", commit], fetched, None,
                        "%s %s: fetching %s..." % (action, name,
                                                   commit[:7]))
        except OSError as e:
            fail("Can't run git: %s" % (e,))
        return "fetching the catalog's commit %s" % (commit[:7],)
    def cmd_INSTALL_PLUGIN(self, gcmd):
        name, entry = self._catalog_entry(gcmd)
        enable = gcmd.get_int('ENABLE', 0)
        root = gcmd.get_int('ROOT', 0)
        dest = os.path.join(self.user_dir, name)
        if os.path.exists(dest):
            raise gcmd.error("Plugin %s is installed already "
                             "(UPDATE_PLUGIN / REMOVE_PLUGIN)" % (name,))
        if not api_compatible(entry['requires_os']):
            raise gcmd.error("Plugin %s needs plugin API %s; this system "
                             "has %s" % (name, entry['requires_os'],
                                         PLUGIN_API_VERSION))
        force = gcmd.get_int('FORCE', 0)
        # plugin API 1.22: the catalog's plugins that don't fit this
        # printer aren't installed from it (never on the AD5X)
        self.device = read_device(*self.device_files)
        if not self.device['ad5x']:
            srt = sort_plugin(entry['devices'], entry['hardware'],
                              self.device)
            if srt['group'] == 'addable':
                raise gcmd.error("Plugin %s needs %s; this printer has "
                                 "none" % (name, ", ".join(srt['missing'])))
            if srt['group'] == 'other':
                raise gcmd.error(
                    "Plugin %s is made for %s"
                    % (name, made_for(entry['devices']))
                    if srt['reason'] == 'device' else
                    "Plugin %s is not for this printer's hardware (%s)"
                    % (name, ", ".join(srt['missing'])))
        if enable:
            self._check_idle(gcmd)
        tmp = os.path.join(self.staging_dir, name)
        shutil.rmtree(tmp, ignore_errors=True)
        # Left by an install before STAGING_DIR (cut by a power loss)
        shutil.rmtree(os.path.join(self.user_dir, ".install-" + name),
                      ignore_errors=True)
        def done(rc, out):
            if rc != 0:
                shutil.rmtree(tmp, ignore_errors=True)
                raise Exception("git clone failed: %s" % (out[-300:],))
            if not entry['commit']:
                return cloned()
            return self._pin(tmp, entry['commit'], cloned, name, "install",
                             lambda: shutil.rmtree(tmp, ignore_errors=True))
        def cloned():
            if entry['commit']:
                # Marks a pinned install (UPDATE_PLUGIN follows the
                # catalog's commit); a clone made by hand has no mark and
                # stays free (git pull, its own update manager)
                run_git(["git", "-C", tmp, "config", PIN_GIT_KEY, "true"])
            meta = read_metadata(tmp, name)
            if meta['error']:
                shutil.rmtree(tmp, ignore_errors=True)
                raise Exception("not a valid plugin: %s" % (meta['error'],))
            if not has_submodules(tmp):
                return installed()
            # Its submodules too, before it goes into place: a failure
            # leaves nothing behind, as a failed clone does
            errors = submodule_errors(tmp, entry['url'])
            if errors:
                shutil.rmtree(tmp, ignore_errors=True)
                raise Exception("submodules refused: %s" % ("; ".join(
                    errors),))
            try:
                self._spawn(name, "install", submodule_update_argv(tmp),
                            submodules_done, submodule_env(),
                            "install %s: submodules..." % (name,))
            except OSError as e:
                shutil.rmtree(tmp, ignore_errors=True)
                raise Exception("Can't run git: %s" % (e,))
            return "cloned, fetching its submodules"
        def submodules_done(rc, out):
            if rc != 0:
                shutil.rmtree(tmp, ignore_errors=True)
                raise Exception("git submodule update failed: %s"
                                % (out[-300:],))
            return installed()
        def installed():
            try:
                os.rename(tmp, dest)
            except OSError as e:
                # staging_dir on another file system (a changed setup):
                # copied, then the staging copy removed
                if e.errno != errno.EXDEV:
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise
                shutil.move(tmp, dest)
            self.found = self._scan()
            has_root = name in self.found and self.found[name]['root']
            if enable and (root or not has_root):
                # Saved first: enabling restarts Klipper (with root scripts,
                # after root's answer: that job reports itself)
                self.job.update({'state': 'done',
                                 'message': "installed and enabled"})
                self._save_job()
                self.gcode.run_script("ENABLE_PLUGIN NAME=%s%s%s" % (
                    name, " ROOT=1" if root else "",
                    " FORCE=1" if force else ""))
                if has_root:
                    return "installed, enabling"
                return "installed and enabled"
            if has_root:
                return ("installed, not enabled: it runs code as root (its "
                        "root/ scripts). Read them, then ENABLE_PLUGIN "
                        "NAME=%s ROOT=1" % (name,))
            return "installed (ENABLE_PLUGIN NAME=%s)" % (name,)
        for d in (self.user_dir, self.staging_dir):
            try:
                os.makedirs(d, exist_ok=True)
            except OSError as e:
                raise gcmd.error("Can't create %s: %s" % (d, e))
        self._start_job(gcmd, name, "install",
                        ["git", "clone", "-q", entry['url'], tmp], done)
    cmd_UPDATE_PLUGIN_CATALOG_help = ("Fetch the newest signed plugin list "
                                      "for this Kiln OS (plugin API 1.17)")
    def cmd_UPDATE_PLUGIN_CATALOG(self, gcmd):
        download = self.catalog_download
        if download is None:
            download = CATALOG_DOWNLOAD if self.catalog_file == CATALOG_FILE \
                else ''
        if not download:
            raise gcmd.error("No catalog_download set: plugin list updates "
                             "are off")
        argv = [sys.executable, os.path.abspath(__file__), "catalog-fetch",
                self.catalog_file, download, self.catalog_key_file]
        url = gcmd.get('URL', None)
        if url is not None:
            # tests (file://); the address is checked like the default one
            argv.append(url)
        def done(rc, out):
            out = out.strip()
            if rc != 0:
                raise Exception(out[-300:] or "the plugin list check failed")
            self.found = self._scan()
            self._read_catalog()
            return out
        self._start_job(gcmd, "catalog", "check", argv, done)
    cmd_UPDATE_PLUGIN_help = ("Update an installed plugin (git pull, or the "
                              "catalog's pinned commit): NAME=")
    def cmd_UPDATE_PLUGIN(self, gcmd):
        name = gcmd.get('NAME').strip().lower()
        d = os.path.join(self.user_dir, name)
        if not os.path.isdir(os.path.join(d, '.git')):
            raise gcmd.error("Plugin %s isn't a git install in %s"
                             % (name, self.user_dir))
        on = name in read_enabled(self.plugins_file)[0]
        if on:
            self._check_idle(gcmd)
        # plugin API 1.22: a plugin that runs on this printer by its
        # owner's confirmation is switched off first (its root/
        # uninstall.sh runs), so the owner is asked again for the new copy
        self.found = self._scan()
        info = self.found.get(name)
        if on and info is not None and info['confirm'] and \
                info['confirmed']:
            def off():
                self._save_confirm(name)
                self._write_enabled(disable=[name])
                self._write_moonraker(read_enabled(self.plugins_file)[0])
            msg = ("Plugin %s runs here by your confirmation: switched off "
                   "for the update; ENABLE_PLUGIN NAME=%s FORCE=1 after it "
                   "confirms the new copy" % (name, name))
            if os.path.isdir(self._root_copy(name)):
                def done(answer):
                    off()
                    self._end_job('done' if answer == 'ok' else 'failed',
                                  "root/uninstall.sh %s; %s" % (answer, msg))
                    self._update(None, name, d, True, reask=True)
                self._root_request(gcmd, name, 'uninstall', done)
                return
            try:
                off()
            except OSError as e:
                raise gcmd.error("Can't switch plugin %s off: %s" % (name,
                                                                     e))
            gcmd.respond_info(msg)
            self._update(gcmd, name, d, True, reask=True)
            return
        self._update(gcmd, name, d, on)
    def _job(self, gcmd, name, action, argv, done):
        """_start_job, or from a background step (gcmd None): the job
        started here, its first message in the console"""
        if gcmd is not None:
            return self._start_job(gcmd, name, action, argv, done)
        self._spawn(name, action, argv, done)
        self.gcode.respond_info(self.job['message'])
    def _update(self, gcmd, name, d, on, reask=False):
        """UPDATE_PLUGIN's work; gcmd None: from a background step (root's
        answer). on: Klipper restarts after a change; reask: the plugin
        was switched off for it (a confirmed one), Klipper restarts even
        when nothing changed"""
        def error(msg):
            return gcmd.error(msg) if gcmd is not None else Exception(msg)
        respond = (gcmd.respond_info if gcmd is not None
                   else self.gcode.respond_info)
        # Installed pinned from the catalog (plugin API 1.11): fetch, then
        # the catalog's commit. A clone made by hand isn't pinned. Kiln's
        # own plugins (plugin API 1.17: pinned in the catalog too) get
        # pinned here when they come from the catalog's repository, so an
        # install made before they were pinned follows the catalog after
        # its next update.
        self._read_catalog()
        entry = self.catalog.get(name)
        pin_now = bool(entry and entry['commit'] and not is_pinned(d)
                       and not entry['community'])
        commit = entry['commit'] if entry and (is_pinned(d) or pin_now) \
            else ''
        if commit:
            rc, origin = run_git(["git", "-C", d, "config", "--get",
                                  "remote.origin.url"])
            if rc == 0 and same_repo(origin, entry['url']) is False and any(
                    same_repo(origin, u) for u in entry['old_urls']):
                # The repository moved or was renamed (the catalog names
                # its old URL): the install follows it and stays pinned.
                # Moonraker then sees the origin the plugin's own
                # [update_manager] names, as after a fresh install.
                rc, out = run_git(["git", "-C", d, "remote", "set-url",
                                   "origin", entry['url']])
                if rc != 0:
                    raise error("Plugin %s: can't move its origin to "
                                "%s: %s" % (name, entry['url'], out[-200:]))
                respond("Plugin %s moved: %s -> %s" % (
                    name, origin.strip(), entry['url']))
                origin = entry['url']
            if rc != 0 or same_repo(origin, entry['url']) is False:
                commit = ''
        def rev(what="--short"):
            try:
                return subprocess.check_output(
                    ["git", "-C", d, "rev-parse", what, "HEAD"],
                    stderr=subprocess.DEVNULL).decode().strip()
            except (OSError, subprocess.CalledProcessError):
                return "?"
        before, before_full = rev(), rev("--verify")
        subs_before = submodule_state(d)
        after = []
        def back():
            # Nothing pulled: nothing to go back from
            if after and after[0] != before:
                return self._go_back(d, before_full)
            return ""
        def done(rc, out):
            if rc != 0:
                raise Exception("git pull failed: %s" % (out[-300:],))
            after.append(rev())
            if not has_submodules(d):
                return updated()
            # Its submodules at the commits the new version names; a
            # failure puts the previous version back
            rc, origin = run_git(["git", "-C", d, "config", "--get",
                                  "remote.origin.url"])
            errors = submodule_errors(d, origin if rc == 0 else None)
            if errors:
                raise Exception("submodules refused: %s%s" % (
                    "; ".join(errors), back()))
            # URLs changed in .gitmodules apply to submodules there already
            rc, out = run_git(submodule_git(d) + [
                'submodule', '--quiet', 'sync', '--recursive'],
                submodule_env())
            if rc != 0:
                raise Exception("git submodule sync failed: %s%s" % (
                    out[-300:], back()))
            try:
                self._spawn(name, "update", submodule_update_argv(d),
                            submodules_done, submodule_env(),
                            "update %s: submodules..." % (name,))
            except OSError as e:
                raise Exception("Can't run git: %s%s" % (e, back()))
            if after[0] == before:
                return "up to date (%s), checking its submodules" % (
                    after[0],)
            return "pulled %s -> %s, fetching its submodules" % (
                before, after[0])
        def submodules_done(rc, out):
            if rc != 0:
                raise Exception("git submodule update failed: %s%s" % (
                    out[-300:], back()))
            return updated()
        def updated():
            self.found = self._scan()
            subs_changed = submodule_state(d) != subs_before
            if after[0] == before and not subs_changed:
                if reask:
                    return self._restart_after(self.found.get(name),
                                               "up to date (%s)" % (
                                                   after[0],))
                return "up to date (%s)" % (after[0],)
            if after[0] == before:
                msg = "submodules updated (%s)" % (after[0],)
            else:
                msg = "updated %s -> %s" % (before, after[0])
            if on:
                return self._restart_after(self.found.get(name), msg)
            return msg
        if commit:
            def pinned():
                if pin_now:
                    run_git(["git", "-C", d, "config", PIN_GIT_KEY, "true"])
                return done(0, "")
            def fetched(rc, out):
                if rc != 0:
                    raise Exception("git fetch failed: %s" % (out[-300:],))
                return self._pin(d, commit, pinned, name, "update")
            self._job(gcmd, name, "update",
                      ["git", "-C", d, "fetch", "-q",
                       "--no-recurse-submodules", "origin"], fetched)
            return
        # Submodules only in the step after, with only https allowed
        self._job(gcmd, name, "update",
                  ["git", "-C", d, "pull", "-q", "--ff-only",
                   "--no-recurse-submodules"], done)
    def _go_back(self, d, commit):
        """After a failed submodule step of UPDATE_PLUGIN: the plugin back
        at commit (the version before the pull; local changes kept, as
        git reset --keep does) with its submodules where they were, no
        network used. The text to add to the failure."""
        if commit in ("", "?"):
            return "; the new version stays (its previous commit unknown)"
        rc, out = run_git(["git", "-C", d, "reset", "-q", "--keep", commit])
        if rc != 0:
            return ("; couldn't go back to the previous version (%s): %s"
                    % (commit[:7], out[-200:]))
        self.found = self._scan()
        # No transport allowed: only commits already there are checked out
        local = submodule_env("none")
        rc1, out1 = run_git(submodule_git(d) + [
            'submodule', '--quiet', 'sync', '--recursive'], local)
        rc2, out2 = run_git(submodule_git(d) + [
            'submodule', '--quiet', 'update', '--no-fetch', '--recursive'],
            local)
        if rc1 != 0 or rc2 != 0:
            return ("; the previous version (%s) is back, but its "
                    "submodules may not be: %s" % (commit[:7],
                                                   (out2 or out1)[-200:]))
        return "; the previous version (%s) is back" % (commit[:7],)
    cmd_REMOVE_PLUGIN_help = "Disable and delete an installed plugin: NAME="
    def cmd_REMOVE_PLUGIN(self, gcmd):
        self.found = self._scan()
        name = gcmd.get('NAME').strip().lower()
        info = self.found.get(name)
        d = os.path.join(self.user_dir, name)
        if info is None or info['source'] != 'user' or not os.path.isdir(d):
            raise gcmd.error("Plugin %s isn't installed in %s (shipped "
                             "plugins can only be disabled)"
                             % (name, self.user_dir))
        if self.job['state'] == 'running' and self.job['name'] == name:
            raise gcmd.error("Busy: %s %s" % (self.job['action'], name))
        enabled = read_enabled(self.plugins_file)[0]
        on = name in enabled
        users = [n for n in enabled if n != name
                 and name in self.found.get(n, {}).get('requires', ())]
        if users:
            raise gcmd.error("Plugin %s is needed by %s: disable that first"
                             % (name, ", ".join(users)))
        root = os.path.isdir(self._root_copy(name))
        if on or root:
            self._check_idle(gcmd)
        if on:
            # plugin API 1.23: its calibration out of printer.cfg first
            # (kept aside: installed again and enabled, it comes back)
            self._probe_tuning_check(gcmd, name, info, "removed")
            moved = self._move_aside(gcmd, name, info, "removed")
            if moved:
                gcmd.respond_info(moved)
            moved = self._probe_tuning_off(gcmd, name, info, "removed")
            if moved:
                gcmd.respond_info(moved)
        if root:
            # root/uninstall.sh first (root's copy), then the removal,
            # whatever it answered
            def done(answer):
                msg = "removed" if answer == 'ok' else \
                    "removed; root/uninstall.sh %s" % (answer,)
                if os.path.isdir(self._root_copy(name)):
                    msg += (". Root's copy of its root/ is still there: "
                            "DISABLE_PLUGIN NAME=%s runs uninstall.sh "
                            "again" % (name,))
                self._remove_now(None, name, info, on, msg,
                                 'done' if answer == 'ok' else 'failed')
            self._root_request(gcmd, name, 'uninstall', done)
            return
        self._remove_now(gcmd, name, info, on, "removed", 'done')
    def _remove_now(self, gcmd, name, info, on, msg, state):
        """REMOVE_PLUGIN's removal: off, deleted, Klipper restarted if it
        was on. gcmd None: from root's answer (a background job).
        Switched off first, then deleted: a folder that can't be deleted
        (files root made in it) leaves the plugin off and its folder (or
        what is left of it) in place, never on with half its files; the
        job says so and how to delete it. Klipper keeps running."""
        d = os.path.join(self.user_dir, name)
        names = None
        if on:
            try:
                names = self._write_enabled(disable=[name])
            except OSError as e:
                err = ("Plugin %s not removed: can't write %s: %s"
                       % (name, self.plugins_file, e))
                if gcmd is not None:
                    raise gcmd.error(err)
                raise Exception(err)
        try:
            shutil.rmtree(d)
        except OSError as e:
            # msg: "removed", or "removed; ..." with root's answer
            rest = msg[len("removed"):] if msg.startswith("removed") else ""
            msg = ("%snot deleted: %s can't be deleted (%s); delete it "
                   "as root: rm -rf %s%s"
                   % ("switched off, " if on else "", d, e, d, rest))
            state = 'failed'
            logging.warning("ad5x_plugins: REMOVE_PLUGIN %s: %s", name, e)
        else:
            # plugin API 1.22: its confirmation goes with it
            try:
                self._save_confirm(name)
            except OSError as e:
                logging.info("ad5x_plugins: %s: %s", self.confirm_file, e)
        self.found = self._scan()
        self.job = {'name': name, 'action': 'remove', 'state': state,
                    'message': msg}
        self._save_job()
        respond = (gcmd.respond_info if gcmd is not None
                   else self.gcode.respond_info)
        respond("Plugin %s %s" % (name, msg))
        if on:
            if self._write_moonraker(names) or touches_moonraker(info):
                self._restart_moonraker(gcmd)
            respond("Restarting Klipper")
            if gcmd is not None:
                self.gcode.run_script_from_command("RESTART")
            else:
                self.gcode.run_script("RESTART")
    # Plugin API 1.22: which printers
    def _save_confirm(self, name, key=None):
        """The owner's confirmation of this copy of the plugin (key), or
        none (key None). OSError when it can't be saved."""
        data = read_confirmed(self.confirm_file)
        if key:
            data[name] = key
        elif name not in data:
            return
        else:
            del data[name]
        write_if_changed(self.confirm_file,
                         json.dumps(data, indent=2, sort_keys=True) + "\n")
    def _device_gate(self, gcmd, name, info):
        """ENABLE_PLUGIN on a printer that isn't the AD5X (nothing on the
        AD5X): refused when a need doesn't hold (FORCE=1 doesn't change
        that), when it needs its owner's confirmation and FORCE=1 isn't
        given, or while a feature it needs isn't known yet. True when this
        ENABLE_PLUGIN confirms it."""
        if self.device['ad5x']:
            return False
        missing, pending, _ = needs_check(info['hardware'] or {},
                                          self.device)
        if missing:
            raise gcmd.error("Plugin %s needs %s; this printer has none"
                             % (name, ", ".join(missing)))
        confirm = bool(info['confirm'] and not info['confirmed'])
        if confirm and not gcmd.get_int('FORCE', 0):
            raise gcmd.error("Plugin %s: %s To turn it on anyway: "
                             "ENABLE_PLUGIN NAME=%s FORCE=1"
                             % (name, confirm_text(info), name))
        if pending:
            raise gcmd.error("Plugin %s: waiting for %s to be detected; "
                             "try again once it is" % (
                                 name, ", ".join(pending)))
        if confirm and not info['confirm_key']:
            raise gcmd.error("Plugin %s: its files can't be read, so this "
                             "copy can't be confirmed" % (name,))
        return confirm
    def _confirm_enabled(self, gcmd, name, info):
        """FORCE=1 for a plugin that is on in plugins.cfg but skipped
        until confirmed: the confirmation saved (with root scripts after
        root's install.sh, or update.sh when root has a copy, said ok),
        then Klipper restarts"""
        if info['root']:
            self._root_gate(gcmd, name, info)
            restart = gcmd.get_int('RESTART', 1)
            action = 'update' if info['root_installed'] else 'install'
            def done(answer):
                if answer != 'ok':
                    raise Exception("root/%s.sh %s; not confirmed"
                                    % (action, answer))
                self._save_confirm(name, info['confirm_key'])
                # scanned again: the confirmed plugin runs (plan)
                self.found = self._scan()
                self._end_job('done', "root/%s.sh ok; %s confirmed for "
                              "this printer" % (action, name))
                self._apply(None, restart=restart)
            self._root_request(gcmd, name, action, done)
            return
        try:
            self._save_confirm(name, info['confirm_key'])
        except OSError as e:
            raise gcmd.error("Can't save the confirmation in %s: %s"
                             % (self.confirm_file, e))
        # scanned again: plugins-active.cfg has it from now on
        self.found = self._scan()
        gcmd.respond_info("Plugin %s confirmed for this printer" % (name,))
        self._apply(gcmd)
    cmd_ENABLE_PLUGIN_help = ("Enable a plugin and restart Klipper: NAME= "
                              "[ROOT=1] [FORCE=1] [RESTART=0]")
    def cmd_ENABLE_PLUGIN(self, gcmd):
        self.found = self._scan()
        name = gcmd.get('NAME').strip().lower()
        info = self.found.get(name)
        if info is None:
            raise gcmd.error("Unknown plugin '%s'. Available: %s" % (
                name, ", ".join(sorted(self.found)) or "none"))
        enabled = read_enabled(self.plugins_file)[0]
        if name in enabled:
            if info['confirm'] and not info['confirmed'] and \
                    not info['error'] and info['compatible']:
                # plugin API 1.22: on, but skipped on this printer until
                # its owner confirms it (FORCE=1)
                self._device_gate(gcmd, name, info)
                self._check_idle(gcmd)
                self._confirm_enabled(gcmd, name, info)
                return
            if info['root'] and info['root_installed'] and \
                    self._root_changed(name, info):
                # root/ changed in a way that doesn't run by itself
                # (_check_root_updates): ROOT=1 runs update.sh now
                self._check_idle(gcmd)
                self._root_gate(gcmd, name, info)
                self._root_request(gcmd, name, 'update', self._update_done)
                return
            gcmd.respond_info("Plugin %s is already enabled" % (name,))
            return
        if info['error']:
            raise gcmd.error("Plugin %s: %s" % (name, info['error']))
        if not info['compatible']:
            raise gcmd.error("Plugin %s needs plugin API %s; this system "
                             "has %s" % (name, info['requires_os'],
                                         PLUGIN_API_VERSION))
        # plugin API 1.22: its hardware, its printers (never on the AD5X)
        confirm = self._device_gate(gcmd, name, info)
        missing = [r for r in info['requires'] if r not in enabled]
        if missing:
            raise gcmd.error("Plugin %s needs %s: enable it first" % (
                name, ", ".join(missing)))
        clash = [c for c in enabled if c in info['conflicts'] or name in
                 self.found.get(c, {}).get('conflicts', ())]
        if clash:
            raise gcmd.error("Plugin %s can't be on together with %s: "
                             "disable it first" % (name, ", ".join(clash)))
        if info['owns_ifs']:
            owners = ifs_owners(enabled, self.found)
            if owners:
                raise gcmd.error("Plugin %s can't be on together with %s: "
                                 "both drive the IFS and only one can; "
                                 "disable %s first" % (name, owners[0],
                                                       owners[0]))
            if not os.path.exists(self.ifs_klipper_flag):
                raise gcmd.error(
                    "Plugin %s drives the IFS, which needs the IFS on "
                    "Klipper firmware (/data/ad5x/ifs-klipper.enable, then "
                    "reboot)" % (name,))
        if 'probe' in info['provides']:
            # plugin API 1.23: one probe, in the printer's probe slot
            if not self.device.get('probe_config'):
                raise gcmd.error("Plugin %s %s" % (name, NO_PROBE_SLOT))
            others = probe_providers(enabled, self.found)
            if others:
                raise gcmd.error(
                    "Plugin %s can't be on together with %s: both provide "
                    "the printer's probe and only one can; disable %s "
                    "first" % (name, others[0], others[0]))
        self._check_idle(gcmd)
        self._put_back_check(gcmd, name, info)
        self._probe_tuning_check(gcmd, name, info, "enabled")
        self._root_gate(gcmd, name, info)
        self._host_warning(gcmd, name, info)
        if info['root']:
            # root/install.sh first; plugins.cfg only after it said ok
            restart = gcmd.get_int('RESTART', 1)
            def done(answer):
                if answer != 'ok':
                    raise Exception("root/install.sh %s; the plugin stays "
                                    "off" % (answer,))
                if confirm:
                    self._save_confirm(name, info['confirm_key'])
                    self.found = self._scan()
                self._end_job('done', "root/install.sh ok; %s %s enabled "
                              "(%s)" % (name, info['version'], info['source']))
                # (an OSError here fails the job: the plugin stays off)
                for back in (self._probe_tuning_on(name, info),
                             self._put_back(name, info)):
                    if back:
                        self.gcode.respond_info(back)
                self._apply(None, enable=[name], restart=restart)
            self._root_request(gcmd, name, 'install', done)
            return
        if confirm:
            try:
                self._save_confirm(name, info['confirm_key'])
            except OSError as e:
                raise gcmd.error("Can't save the confirmation in %s: %s"
                                 % (self.confirm_file, e))
            # scanned again: plugins-active.cfg has it from now on
            self.found = self._scan()
        # plugin API 1.23: the stock probe's saved z_offset out of the
        # tuning file first (Klipper reads it with any probe)
        try:
            moved = self._probe_tuning_on(name, info)
        except OSError as e:
            raise gcmd.error("Plugin %s not enabled: can't move the stock "
                             "probe's saved z_offset aside: %s" % (name, e))
        gcmd.respond_info("Plugin %s %s enabled (%s)%s" % (
            name, info['version'], info['source'],
            ", confirmed for this printer" if confirm else ""))
        if moved:
            gcmd.respond_info(moved)
        # plugin API 1.23: its calibration moved aside back in printer.cfg
        back = self._put_back(name, info)
        if back:
            gcmd.respond_info(back)
        self._apply(gcmd, enable=[name])
    cmd_DISABLE_PLUGIN_help = ("Disable a plugin and restart Klipper: NAME= "
                               "[RESTART=0]")
    def cmd_DISABLE_PLUGIN(self, gcmd):
        self.found = self._scan()
        name = gcmd.get('NAME').strip().lower()
        enabled = read_enabled(self.plugins_file)[0]
        # root has a copy of its root/ (enabled with ROOT=1): uninstall.sh
        root = NAME_RE.match(name) is not None and os.path.isdir(
            self._root_copy(name))
        if name not in enabled:
            if root:
                # off already (an uninstall that was refused, or the plugin
                # removed since): its root part goes now
                self._check_idle(gcmd)
                def done(answer):
                    self._end_job('done' if answer == 'ok' else 'failed',
                                  "root/uninstall.sh %s" % (answer,))
                self._root_request(gcmd, name, 'uninstall', done)
                return
            if name not in self.found:
                raise gcmd.error("Unknown plugin '%s'" % (name,))
            gcmd.respond_info("Plugin %s is not enabled" % (name,))
            return
        users = [n for n in enabled if n != name
                 and name in self.found.get(n, {}).get('requires', ())]
        if users:
            raise gcmd.error("Plugin %s is needed by %s: disable that first"
                             % (name, ", ".join(users)))
        self._check_idle(gcmd)
        # plugin API 1.23: its calibration out of printer.cfg first
        self._probe_tuning_check(gcmd, name, self.found.get(name),
                                 "disabled")
        moved = self._move_aside(gcmd, name, self.found.get(name))
        if moved:
            gcmd.respond_info(moved)
        moved = self._probe_tuning_off(gcmd, name, self.found.get(name))
        if moved:
            gcmd.respond_info(moved)
        if root:
            # root/uninstall.sh first (root's copy), then the plugin is
            # off, whatever it answered
            restart = gcmd.get_int('RESTART', 1)
            def done(answer):
                msg = "disabled" if answer == 'ok' else \
                    "disabled; root/uninstall.sh %s" % (answer,)
                if os.path.isdir(self._root_copy(name)):
                    msg += (". Root's copy of its root/ is still there: "
                            "DISABLE_PLUGIN NAME=%s runs uninstall.sh "
                            "again" % (name,))
                self._end_job('done' if answer == 'ok' else 'failed', msg)
                self._apply(None, disable=[name], restart=restart)
            self._root_request(gcmd, name, 'uninstall', done)
            return
        gcmd.respond_info("Plugin %s disabled" % (name,))
        self._apply(gcmd, disable=[name])
    cmd_LIST_PLUGINS_help = "List the plugins (shipped and own) and which are on"
    def cmd_LIST_PLUGINS(self, gcmd):
        self.found = self._scan()
        enabled = read_enabled(self.plugins_file)[0]
        lines = ["Plugin API %s" % (PLUGIN_API_VERSION,)]
        for name in sorted(set(self.found) | set(enabled)):
            info = self.found.get(name)
            on = name in enabled
            if info is None:
                lines.append("[on]  %s: missing, skipped" % (name,))
                continue
            notes = []
            if info['error']:
                notes.append(info['error'])
            elif not info['compatible']:
                notes.append("needs plugin API %s" % (info['requires_os'],))
            if info['requires']:
                notes.append("requires " + ", ".join(info['requires']))
            if info['conflicts']:
                notes.append("conflicts with " + ", ".join(info['conflicts']))
            if info['owns_ifs']:
                notes.append("drives the IFS")
            if info['saved_sections'] and os.path.isfile(
                    self._saved_path(name)):
                notes.append("calibration moved aside: ENABLE_PLUGIN puts "
                             "it back")
            if info['root']:
                notes.append("root scripts installed" if
                             info['root_installed'] else
                             "runs code as root: ENABLE_PLUGIN ROOT=1")
            if not self.device['ad5x']:
                notes.extend(self._printer_notes(info))
            if name in self.skipped and on:
                notes.append("skipped" if info['error'] or not
                             info['compatible'] else
                             "skipped: " + self.skipped[name])
            if on != (name in self.loaded):
                notes.append("until RESTART")
            lines.append("%s %s %s (%s%s): %s%s" % (
                "[on] " if on else "[off]", name, info['version'] or "-",
                info['source'], ", " + info['author'] if info['author']
                else "", info['description'] or "-",
                " [%s]" % ("; ".join(notes),) if notes else ""))
        lines.append("ENABLE_PLUGIN NAME=<name> / DISABLE_PLUGIN NAME=<name>")
        gcmd.respond_info("\n".join(lines))
    def _printer_notes(self, info):
        """LIST_PLUGINS' notes on this printer (plugin API 1.22; never on
        the AD5X)"""
        srt, notes = info['sort'], []
        if srt['group'] == 'addable':
            notes.append("needs extra hardware: " + ", ".join(
                srt['missing']))
        elif srt['group'] == 'other':
            notes.append("made for " + made_for(info['devices'])
                         if srt['reason'] == 'device' else
                         "not for this printer's hardware: "
                         + ", ".join(srt['missing']))
        if srt['pending']:
            notes.append("waiting for " + ", ".join(srt['pending']))
        if info['confirm'] == 'undeclared' and not info['confirmed']:
            notes.append("doesn't say which printers: ENABLE_PLUGIN "
                         "FORCE=1")
        elif info['confirm'] == 'other' and not info['confirmed']:
            notes.append("ENABLE_PLUGIN FORCE=1")
        elif info['confirmed']:
            notes.append("confirmed for this printer")
        if info['parts_on']:
            notes.append("parts " + ", ".join(info['parts_on']))
        return notes
    def _rescan_if_changed(self, eventtime):
        if eventtime < self.next_dir_check:
            return
        self.next_dir_check = eventtime + DIR_CHECK
        mtime = dir_mtime(self.user_dir)
        if mtime != self.user_dir_mtime:
            self.user_dir_mtime = mtime
            self.found = self._scan()
    def get_status(self, eventtime):
        self._rescan_if_changed(eventtime)
        return {
            'api_version': PLUGIN_API_VERSION,
            'enabled': list(self.loaded),
            'available': {
                n: dict({k: i[k] for k in ('source', 'description',
                                           'version', 'author', 'url',
                                           'requires_os', 'compatible',
                                           'owns_ifs', 'root',
                                           'root_installed', 'pinned',
                                           'update', 'commit')},
                        # plugin API 1.23: what it takes over, its
                        # calibration and whether that is moved aside
                        provides=list(i['provides']),
                        saved_sections=list(i['saved_sections']),
                        saved_aside=bool(i['saved_sections']) and
                        os.path.isfile(self._saved_path(n)),
                        # plugin API 1.11: not Kiln OS's own (installed
                        # by hand, or a community catalog entry)
                        community=not is_official(n, i['source'],
                                                  self.catalog_all),
                        # plugin API 1.22: on this printer
                        **self._printer_keys(i))
                for n, i in self.found.items()},
            'ifs_owner': self.ifs_owner,
            # plugin API 1.17: which catalog is used and its serial
            'catalog_info': catalog_info(self.catalog_file,
                                         self.catalog_download),
            'catalog': {
                n: dict({k: v for k, v in e.items()
                         if k != 'old_urls'},
                        compatible=api_compatible(e['requires_os']),
                        installed=n in self.found
                        and self.found[n]['source'] == 'user',
                        # plugin API 1.22: its group on this printer
                        **self._catalog_keys(e))
                for n, e in self.catalog.items()},
            'job': dict(self.job),
            'warnings': list(self.warnings),
            # plugin API 1.13: the Klipper host of this start and why
            # ("" when the owner's choice was used)
            'host': self.host,
            'host_reason': self.host_reason,
            # plugin API 1.22: the printer the groups are for
            'device': {'id': self.device['id'], 'ad5x': self.device['ad5x'],
                       'compatible': list(self.device['compatible'])}}
    def _sort_keys(self, srt):
        return {'group': srt['group'], 'missing': list(srt['missing']),
                # plugin API 1.22: each missing need's alternatives
                'missing_choices': [list(c) for c in
                                    srt['missing_choices']],
                'reason': srt['reason'], 'pending': list(srt['pending']),
                'uses_missing': list(srt['uses_missing'])}
    def _printer_keys(self, info):
        """available.<name>'s keys for this printer (plugin API 1.22)"""
        out = self._sort_keys(info['sort'])
        # devices: the effective declaration (null: names no printer), for
        # "Made for the {printer}" on a plugin installed by hand
        out.update(devices=list(info['devices']) if info['devices']
                   is not None else None,
                   legacy=info['legacy'], declared=info['declared'],
                   confirm=info['confirm'], confirmed=info['confirmed'],
                   blocked=info['blocked'] or '',
                   parts={fn: fn in info['parts_on']
                          for fn in sorted(info['parts'] or {})})
        return out
    def _catalog_keys(self, entry):
        """catalog.<name>'s keys for this printer (plugin API 1.22); an
        entry with devices or hardware is declared (owner 2026-12-10)"""
        declared = entry.get('devices') is not None or \
            entry.get('hardware') is not None
        out = self._sort_keys(sort_plugin(entry.get('devices'),
                                          entry.get('hardware'),
                                          self.device))
        out.update(declared=declared,
                   legacy=not declared and is_legacy(entry['requires_os']))
        return out

def load_config(config):
    obj = AD5XPlugins(config)
    # Kiln's name too (docs/devices.md, "Kiln names"): [ad5x_plugins] is also
    # printer.kiln_plugins on the AD5X, for good; another printer's config has
    # [kiln_plugins] (kiln_plugins.py) and only that name
    if config.get_name() == "ad5x_plugins":
        config.get_printer().add_object("kiln_plugins", obj)
    return obj

def main(argv):
    """S62moonraker, before Moonraker starts: write the Moonraker include
    list, or print the plugins' library and component directories.
    S61klipper, before Klipper starts: write plugins-active.cfg (next to
    PLUGINS_CFG; prints the skipped plugins), link Kiln's IFS pins, or not.
    S61klipper with the kiln-host switch on (docs/kiln-host.md): choose
    the Klipper host (prints "kiln-host BINARY READY_TIMEOUT" or "klippy",
    writes HOST_FILE, says why on stderr; KLIPPY_DIR is the klippy that
    would run, default the image's), wait for kiln-host (pid PID) to be
    ready on its API socket (exit 0; 1: it ended; 3: it isn't, why on
    stdout), or record why kiln-host stopped before Python klippy starts
    (the choice made again: a plugin enabled meanwhile is the reason then).
    usage: ad5x_plugins.py moonraker [PLUGINS_CFG [OUT]]
           ad5x_plugins.py env [PLUGINS_CFG]
           ad5x_plugins.py klipper [PLUGINS_CFG]
           ad5x_plugins.py ifs-mcu [PLUGINS_CFG]
           ad5x_plugins.py host [PLUGINS_CFG [KLIPPY_DIR]]
           ad5x_plugins.py host-wait PID SOCKET TIMEOUT
           ad5x_plugins.py host-fallback REASON PLUGINS_CFG [KLIPPY_DIR]"""
    modes = ("moonraker", "env", "klipper", "ifs-mcu", "host", "host-wait",
             "host-fallback", "catalog-fetch")
    nargs = {"host-wait": (5, 5), "host-fallback": (4, 5), "host": (2, 4),
             "catalog-fetch": (2, 6)}
    lo, hi = nargs.get(argv[1] if len(argv) > 1 else "", (2, 4))
    if len(argv) < 2 or argv[1] not in modes or not lo <= len(argv) <= hi \
            or (argv[1] == "host-wait" and not (
                argv[2].isdigit() and argv[4].isdigit())):
        sys.stderr.write("usage: ad5x_plugins.py moonraker [PLUGINS_CFG "
                         "[OUT]] | env [PLUGINS_CFG] | klipper "
                         "[PLUGINS_CFG] | ifs-mcu [PLUGINS_CFG] | host "
                         "[PLUGINS_CFG [KLIPPY_DIR]] | host-wait PID SOCKET "
                         "TIMEOUT | host-fallback REASON PLUGINS_CFG "
                         "[KLIPPY_DIR] | catalog-fetch [IMAGE [DOWNLOAD "
                         "[KEY [URL]]]]\n")
        return 2
    if argv[1] == "catalog-fetch":
        # UPDATE_PLUGIN_CATALOG's background step (klippy and kiln-host)
        args = dict(zip(("image", "download", "key_file", "url"),
                        argv[2:]))
        try:
            sys.stdout.write(fetch_catalog(**args) + "\n")
        except (OSError, ValueError) as e:
            sys.stdout.write("%s\n" % (e,))
            return 1
        return 0
    if argv[1] == "host-wait":
        rc, why = host_wait(int(argv[2]), argv[3], int(argv[4]))
        if why:
            sys.stdout.write(why + "\n")
        return rc
    if argv[1] == "host-fallback":
        rec = fallback_record(argv[2], argv[3], *argv[4:5])
        if rec is None:
            unlink_quiet(HOST_FILE)
            return 0
        write_host_record(rec)
        sys.stderr.write("klipper: Python klippy instead of kiln-host: %s\n"
                         % (rec['reason'],))
        return 0
    plugins_file = argv[2] if len(argv) > 2 else os.path.join(
        CONFIG_DIR, 'plugins.cfg')
    if argv[1] == "host":
        rec = choose_host(plugins_file, *argv[3:4])
        if rec is None:
            unlink_quiet(HOST_FILE)
            sys.stdout.write("klippy\n")
            return 0
        write_host_record(rec)
        if rec.get('unported_note'):
            sys.stderr.write("klipper: config sections not checked before "
                             "kiln-host: %s\n" % (rec['unported_note'],))
        if rec['host'] == 'kiln-host':
            how = ("on by default on this printer, %s" % (DEVICE_JSON,)
                   if rec.get('default') else
                   "switched on in %s" % (KILN_HOST_ENABLE,))
            sys.stderr.write("klipper: kiln-host %s (%s)\n"
                             % (rec['bin'], how))
            sys.stdout.write("kiln-host %s %d\n" % (rec['bin'],
                                                     rec['ready_timeout']))
        else:
            sys.stderr.write("klipper: Python klippy, not kiln-host: %s\n"
                             % (rec['reason'],))
            sys.stdout.write("klippy\n")
        return 0
    if argv[1] == "klipper":
        skipped = write_active(plugins_file, SHIPPED_DIR, USER_DIR,
                               device=cli_device(plugins_file))[1]
        for name in read_enabled(plugins_file)[0]:
            if name in skipped:
                sys.stdout.write("plugin %s skipped: %s\n"
                                 % (name, skipped[name]))
        return 0
    if argv[1] == "ifs-mcu":
        found = scan(SHIPPED_DIR, USER_DIR, device=cli_device(plugins_file))
        names = plan(read_enabled(plugins_file)[0], found)[0]
        sync_ifs_mcu(names, found, IFS_MCU_DIR, IFS_KLIPPER_FLAG,
                     GENERIC_IFS_CFG)
        owners = ifs_owners(names, found)
        if owners:
            sys.stdout.write("IFS driven by plugin %s\n" % (owners[0],))
        return 0
    if argv[1] == "env":
        names = read_enabled(plugins_file)[0]
        sys.stdout.write(env_text(names, scan(
            SHIPPED_DIR, USER_DIR, device=cli_device(plugins_file))))
        return 0
    out = argv[3] if len(argv) > 3 else os.path.join(
        CONFIG_DIR, 'moonraker-plugins.conf')
    # S62moonraker runs this as root: all of it is the config folder's
    # owner's (klipper's) to do
    drop_to_owner(os.path.dirname(os.path.abspath(out)))
    names = read_enabled(plugins_file)[0]
    found = scan(SHIPPED_DIR, USER_DIR, device=cli_device(plugins_file))
    write_moonraker(out, names, found)
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
