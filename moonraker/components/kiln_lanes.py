# The IFS slots in Moonraker's database, namespace "lane_data", for slicers
# (on a tool changer, the Creator 5, the tools: see "Tool changers" below)
#
# OrcaSlicer's Moonraker printer agent (nightlies after 2.4.2, Preferences >
# Developer > "Use printer agents instead of print hosts") reads
# /server/database/item?namespace=lane_data to fill its filament list with
# what is loaded, the same data AFC writes. One record per IFS slot:
#   lane1..lane<n>: {"lane": "0".."<n-1>"  (the slicer tool: slot 1 = T0, as
#                                     IFS_MAP_TOOL's default map)
#                  "material": "PLA" ("" = no filament or no type set)
#                  "color": "#RRGGBB", "nozzle_temp": 220, "bed_temp": 0,
#                  "filament_id": "PKLNPLA" (the slot's own, or Kiln's for
#                  the IFS types below),
#                  "spool_id" (the slot's, else null),
#                  "vendor_name", "name" (the slot's, only when set),
#                  "scan_time" (UTC, "%Y-%m-%dT%H:%M:%SZ", set
#                  when the slot's content changes after the first write),
#                  "writer": "kiln"}
# The slot's spool details come from IFS_SET_MATERIAL SPOOL_ID= VENDOR=
# NAME= FILAMENT_ID= BED_TEMP= (plugin API 1.12, issue #101): spool_id,
# vendor_name, name, filament_id and bed_temp as set, FILAMENT_ID exactly
# as sent (an id from Orca's own library, e.g. "OFDSrzZ8"). Without a
# FILAMENT_ID, filament_id is the OrcaSlicer filament id of Kiln's profile
# for the slot's type (kiln-orca, profiles/tools/gen.py FILAMENT_IDS: keep
# both the same). OrcaSlicer then
# picks that exact profile, a user preset too; without the key (a custom
# type, an empty slot) it matches "material" against its system presets
# only.
# Kept up to date from Klipper's ifs_materials (IFS_SET_MATERIAL, the touch
# screen) and ifs.loaded_channels (a slot without filament is empty, its
# spool details left out as its type and colour are).
# No "vendor" or "spool_name" key: Kiln writes the slot's vendor and name
# under "vendor_name" and "name" (the lane_data names).
#
# One writer (issue #101; the lane status spec, "One writer per machine",
# github.com/prestonbrown/lane-status-spec SPEC.md section 5): without AFC,
# Kiln is the only writer of lane1..lane<n> and signs each record with
# "writer": "kiln". Each write replaces the whole record: any key Kiln
# doesn't write (HelixScreen's helix_*, FF_NFC's ff_nfc_uid, another
# writer's "writer", ...) is gone at the next write. The touch screen
# (HelixScreen from v1.2.0-alpha.5, at plugin API 1.12 or newer) and
# FF_NFC send their edits through IFS_SET_MATERIAL instead of writing
# lane_data. Written at each klippy ready (the takeover: every record that
# isn't exactly Kiln's is rewritten) and when a slot changes; there is no
# periodic check. scan_time is Kiln's: kept from Kiln's own record (also
# an unsigned one from a release before signing), "" in a record taken
# over from another writer.
# No "lss_version": that names the spec's full profile (lane_name,
# loaded, null-filled empty lanes, a lane_status object), which Kiln
# doesn't publish.
#
# AFC (AFC-Klipper-Add-On, the afc-kiln plugin) writes lane_data itself,
# one record per AFC lane (afc-kiln: T0..T3 for the same four slots). So
# when Klipper has an "AFC" object (its [AFC] section; Klipper names the
# object as the section is written and loads extras/AFC.py for it only by
# that spelling, so the check is case-sensitive), Kiln doesn't sync and
# deletes the lane<n> records it wrote (own_record: signed "kiln", or an
# unsigned one with only Kiln's keys from a release before signing); any
# other record stays. Checked again at each klippy ready: AFC can come or
# go with a Klipper restart.
#
# A plugin that provides the lanes (plugin.json "provides": ["lanes"],
# plugin API 1.27; enabled, in the plugin manager's printer.ad5x_plugins
# or printer.kiln_plugins): the plugin manages the filament and its
# lane_data, so Kiln writes nothing and deletes the lane1..lane4 records it
# wrote (own_record), as with AFC; the plugin's own records, or any other,
# stay. Checked again at each klippy ready (a plugin comes or goes with a
# Klipper restart). Only that says so: a plugin that drives the IFS
# without it (Happy Hare, [ifs] enable: False) still gets Kiln's lanes,
# empty ones when Klipper has no slots to read.
#
# Tool changers: without [ifs], the same records come from Klipper's
# kiln_materials ([kiln_materials], each tool's material: KILN_SET_MATERIAL
# T=), tool n as lane n+1 ("lane": "n", the slicer tool), its filament
# switch as the IFS's loaded_channels (kiln_materials present: a tool
# whose switch reads no filament is an empty lane). Lanes beyond lane4 are
# not written (SLOTS). A plugin that manages the filament says so with
# "provides": ["lanes"] (above).
#
# [kiln_lanes]
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from __future__ import annotations
import asyncio
import copy
import logging
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from ..confighelper import ConfigHelper

NAMESPACE = "lane_data"
# Slots: printer.ifs_materials channel_count, 4, or up to 16 behind an IFS
# splitter. KEYS: every record Kiln may have written.
SLOTS = (1, 2, 3, 4)
MAX_SLOTS = 16
KEYS = [f"lane{s}" for s in range(1, MAX_SLOTS + 1)]
# IFS slot type -> OrcaSlicer filament_id of Kiln's filament profile
FILAMENT_IDS = {
    "PLA": "PKLNPLA", "SILK": "PKLNSLK", "PLA-CF": "PKLNPCF",
    "PETG": "PKLNPET", "PETG-CF": "PKLNPGC", "ABS": "PKLNABS",
    "TPU": "PKLNTPU",
}
# Klipper's object for AFC-Klipper-Add-On's [AFC] section
AFC_OBJECT = "AFC"
# the signature on Kiln's records (lane status spec: "writer", producer name)
WRITER = "kiln"
# the keys of a record Kiln writes (all of them; nothing else is kept)
OWN_KEYS = frozenset(("writer", "lane", "material", "color", "nozzle_temp",
                      "bed_temp", "filament_id", "spool_id", "vendor_name",
                      "name", "scan_time"))
# a record of a Kiln release before signing (no "writer")
LEGACY_KEYS = OWN_KEYS - {"writer"}
# what a record says about the slot (all but writer and scan_time)
CONTENT_KEYS = ("lane", "material", "color", "nozzle_temp", "bed_temp",
                "filament_id", "spool_id", "vendor_name", "name")


def filament_id(material: Any) -> Optional[str]:
    """Kiln's OrcaSlicer filament id for a slot type (any case, spaces
    around ignored), None for a custom type or an empty slot."""
    if not isinstance(material, str):
        return None
    return FILAMENT_IDS.get(material.strip().upper())


def _text(v: Any) -> Optional[str]:
    return v if isinstance(v, str) and v else None


def _int(v: Any) -> Optional[int]:
    if isinstance(v, int) and not isinstance(v, bool) and v > 0:
        return v
    return None


def slot_content(materials: Dict[str, Any],
                 ifs: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Kiln's own content per lane, from printer.ifs_materials and
    printer.ifs: lane, material, color, nozzle_temp, filament_id (Kiln's
    for the type, None for a custom type or an empty slot), and the slot's
    spool details (1.12, None when not set or the slot is empty):
    slot_filament_id, spool_id, vendor_name, name, bed_temp."""
    slots = materials.get("slots") or {}
    present: Optional[List[int]] = None
    if ifs.get("connected") and ifs.get("loaded_channels") is not None:
        present = list(ifs["loaded_channels"])
    try:
        count = int(materials.get("channel_count") or len(SLOTS))
    except (TypeError, ValueError):
        count = len(SLOTS)
    count = max(1, min(MAX_SLOTS, count))
    content = {}
    for s in range(1, count + 1):
        m = slots.get(str(s)) or {}
        mtype = m.get("type") or ""
        if present is not None and s not in present:
            mtype = ""
        temp = m.get("temp") if mtype else None
        content[f"lane{s}"] = {
            "lane": str(s - 1),
            "material": mtype,
            "color": (m.get("color") or "") if mtype else "",
            "nozzle_temp": int(round(temp)) if temp else 0,
            "filament_id": filament_id(mtype),
            "slot_filament_id": _text(m.get("filament_id")) if mtype
            else None,
            "spool_id": _int(m.get("spool_id")) if mtype else None,
            "vendor_name": _text(m.get("vendor")) if mtype else None,
            "name": _text(m.get("name")) if mtype else None,
            "bed_temp": _int(m.get("bed_temp")) if mtype else None,
        }
    return content


def lane_record(content: Dict[str, Any], scan_time: str) -> Dict[str, Any]:
    """The whole record Kiln stores for a lane, from its content
    (slot_content): signed, the slot's spool details, its FILAMENT_ID
    exactly as set, else Kiln's id for the type, else no filament_id key;
    vendor_name and name only when set; bed_temp 0 and spool_id None when
    not set."""
    rec: Dict[str, Any] = {
        "writer": WRITER,
        "lane": content["lane"],
        "material": content["material"],
        "color": content["color"],
        "nozzle_temp": content["nozzle_temp"],
        "bed_temp": content.get("bed_temp") or 0,
        "spool_id": content.get("spool_id"),
    }
    for key in ("vendor_name", "name"):
        if content.get(key) is not None:
            rec[key] = content[key]
    fid = content.get("slot_filament_id") or content["filament_id"]
    if fid is not None:
        rec["filament_id"] = fid
    rec["scan_time"] = scan_time
    return rec


def signed(rec: Any) -> bool:
    """True when rec is signed by Kiln."""
    return isinstance(rec, dict) and rec.get("writer") == WRITER


def kilns(rec: Any) -> bool:
    """True when rec is Kiln's: signed, or unsigned with only Kiln's keys
    (written by a Kiln release before signing)."""
    if signed(rec):
        return True
    return (isinstance(rec, dict) and "writer" not in rec
            and set(rec) <= LEGACY_KEYS)


def same_content(a: Any, b: Dict[str, Any]) -> bool:
    """True when record a says the same about the slot as record b (keys
    other than Kiln's not counted)."""
    return isinstance(a, dict) and all(
        a.get(k) == b.get(k) and (k in a) == (k in b) for k in CONTENT_KEYS)


def build_record(old: Any, content: Dict[str, Any], changed: bool, now: str,
                 last: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The record Kiln stores in place of old. changed: the slot's content
    moved since Kiln's last pass (scan_time now). last: the record Kiln
    wrote or kept for the lane at its last pass, None at the first (after
    a Moonraker start), where scan_time comes from old when it is Kiln's
    (kilns; now when the slot changed meanwhile) and is "" in a record
    taken over from another writer."""
    rec = lane_record(content, "")
    if changed:
        rec["scan_time"] = now
    elif last is not None:
        scan = last.get("scan_time")
        rec["scan_time"] = scan if isinstance(scan, str) else ""
    elif kilns(old):
        scan = old.get("scan_time")
        if not same_content(old, rec):
            rec["scan_time"] = now
        elif isinstance(scan, str):
            rec["scan_time"] = scan
    return rec


def build_records(records: Dict[str, Any],
                  content: Dict[str, Dict[str, Any]],
                  prev: Optional[Dict[str, Dict[str, Any]]], now: str,
                  last: Optional[Dict[str, Any]] = None
                  ) -> Dict[str, Dict[str, Any]]:
    """The lanes to write: Kiln's record for each lane where the stored one
    (records, as read from the database) differs from it, in any key. prev
    is Kiln's content at its last pass (None before the first), last the
    records that pass left."""
    out = {}
    for key, c in content.items():
        old = records.get(key)
        changed = prev is not None and prev.get(key) != c
        rec = build_record(old, c, changed, now,
                           (last or {}).get(key) if prev is not None
                           else None)
        if rec != old:
            out[key] = rec
    return out


def has_afc(objects: Any) -> bool:
    """True when Klipper's object list (printer.objects.list) has AFC's
    main object. Exact name: AFC's lanes, units and hubs are other objects
    ("AFC_stepper lane1", "AFC_BoxTurtle Turtle_1") that come with it."""
    return isinstance(objects, (list, tuple)) and AFC_OBJECT in objects


def own_record(key: str, rec: Any) -> bool:
    """True when rec, stored under key, is Kiln's: signed "kiln", or
    unsigned with only Kiln's keys (a release before signing; not AFC's,
    which has "td" and "extruder_index" under an AFC lane named lane1),
    with Kiln's tool for that key."""
    if key not in KEYS or not isinstance(rec, dict):
        return False
    if rec.get("lane") != str(KEYS.index(key)):
        return False
    return kilns(rec)


def tool_view(km: Dict[str, Any]
              ) -> "tuple[Dict[str, Any], Dict[str, Any]]":
    """printer.kiln_materials (a tool changer's tools) as the
    (ifs_materials, ifs) pair slot_content reads: tool n is slot n+1, its
    filament switch (present) the IFS's loaded_channels."""
    tools = km.get("tools") or {}
    slots = {str(int(k) + 1): v for k, v in tools.items()
             if isinstance(k, str) and k.isdigit()}
    present = km.get("present")
    ifs: Dict[str, Any] = {}
    if isinstance(present, list):
        ifs = {"connected": True,
               "loaded_channels": [n + 1 for n in present
                                   if isinstance(n, int)]}
    return {"slots": slots}, ifs


def uses_tools(objects: Any, status: Dict[str, Any]) -> bool:
    """True on a tool changer: Klipper has kiln_materials and no
    ifs_materials. Klipper's object list decides (a subscription answers
    an object it doesn't have with empty fields); without one, the status
    keys."""
    have = objects if isinstance(objects, (list, tuple)) else status
    return "kiln_materials" in have and "ifs_materials" not in have


# The plugin manager's Klipper objects (the AD5X's name first)
PLUGIN_OBJECTS = ("ad5x_plugins", "kiln_plugins")


def lanes_plugin(status: Any) -> Optional[str]:
    """The enabled plugin that provides the lanes (plugin API 1.27), from
    the plugin manager's status (its enabled and available), else None."""
    if not isinstance(status, dict):
        return None
    enabled = status.get("enabled")
    available = status.get("available")
    if not isinstance(enabled, list) or not isinstance(available, dict):
        return None
    for name in enabled:
        info = available.get(name)
        provides = info.get("provides") if isinstance(info, dict) else None
        if isinstance(provides, list) and "lanes" in provides:
            return name
    return None


def build_lanes(materials: Dict[str, Any], ifs: Dict[str, Any],
                prev: Optional[Dict[str, Dict[str, Any]]] = None,
                now: str = "") -> Dict[str, Dict[str, Any]]:
    """The records (one per slot) Kiln writes into an empty namespace."""
    content = slot_content(materials, ifs)
    return {key: build_record(None, c, prev is not None
                              and prev.get(key) != c, now)
            for key, c in content.items()}


class KilnLanes:
    def __init__(self, config: ConfigHelper) -> None:
        self.server = config.get_server()
        self.db = self.server.load_component(config, "database")
        self.materials: Dict[str, Any] = {}
        self.ifs: Dict[str, Any] = {}
        # A tool changer's printer.kiln_materials (no IFS), else None
        self.tools: Optional[Dict[str, Any]] = None
        # Kiln's content at the last pass, None before the first; the
        # records Kiln wrote or kept at that pass
        self.content: Optional[Dict[str, Dict[str, Any]]] = None
        self.stored: Optional[Dict[str, Any]] = None
        # Klipper has AFC (at the last klippy ready): lane_data is AFC's
        self.afc = False
        # An enabled plugin provides the lanes (its name; plugin API 1.27):
        # lane_data isn't Kiln's either
        self.off: Optional[str] = None
        self.lock = asyncio.Lock()
        self.server.register_event_handler(
            "server:klippy_ready", self._on_ready)

    async def _on_ready(self) -> None:
        kapis = self.server.lookup_component("klippy_apis")
        objects = await kapis.get_object_list(default=None)
        if objects is None:
            logging.info("kiln_lanes: no object list from Klipper, "
                         "taken as without AFC")
        self.afc = has_afc(objects)
        self.off = await self._lanes_plugin(kapis, objects)
        self.tools = None
        if self.afc or self.off:
            self.materials = {}
            self.ifs = {}
            self.content = None
            self.stored = None
            if self.afc:
                logging.info("kiln_lanes: AFC in Klipper, lane_data left "
                             "to AFC")
            else:
                logging.info(f"kiln_lanes: plugin {self.off} provides the "
                             "lanes, lane_data left to it")
            await self._remove_own()
            return
        objs = {"ifs_materials": None,
                "ifs": ["connected", "loaded_channels"],
                "kiln_materials": ["tools", "present"]}
        try:
            status = await kapis.subscribe_objects(objs, self._on_status)
        except self.server.error as e:
            logging.info(f"kiln_lanes: no IFS in Klipper ({e})")
            return
        if uses_tools(objects, status):
            # A tool changer: the tools' materials
            self.tools = dict(status.get("kiln_materials") or {})
            self.materials, self.ifs = tool_view(self.tools)
        elif "ifs_materials" not in status:
            logging.info("kiln_lanes: no [ifs] or [kiln_materials] in "
                         "Klipper, lane_data unused")
            return
        else:
            self.materials = status.get("ifs_materials") or {}
            self.ifs = status.get("ifs") or {}
        # the takeover: every lane rewritten that isn't Kiln's record
        await self._sync()

    async def _lanes_plugin(self, kapis: Any, objects: Any
                            ) -> Optional[str]:
        """The enabled plugin that provides the lanes, asked of the plugin
        manager's object (None without one, or when Klipper doesn't
        answer)"""
        for name in PLUGIN_OBJECTS:
            if isinstance(objects, (list, tuple)) and name not in objects:
                continue
            try:
                res = await kapis.query_objects(
                    {name: ["enabled", "available"]}, None)
            except Exception as e:
                logging.info(f"kiln_lanes: no plugin list from {name} ({e})")
                return None
            if isinstance(res, dict) and isinstance(res.get(name), dict):
                return lanes_plugin(res[name])
        return None

    async def _on_status(self, status: Dict[str, Any],
                         eventtime: float) -> None:
        if self.afc or self.off:
            return
        changed = False
        if self.tools is not None:
            if "kiln_materials" not in status:
                return
            self.tools.update(status["kiln_materials"])
            self.materials, self.ifs = tool_view(self.tools)
            changed = True
        elif "ifs_materials" in status:
            self.materials.update(status["ifs_materials"])
            changed = True
        if "ifs" in status and self.tools is None:
            self.ifs.update(status["ifs"])
            changed = True
        if not changed or not self.materials:
            return
        if slot_content(self.materials, self.ifs) == self.content:
            return
        await self._sync()

    async def _sync(self) -> None:
        """Read the records, write Kiln's whole record for each lane where
        the stored one differs (none: no write). Nothing with AFC."""
        async with self.lock:
            # checked under the lock: a pass waiting on _remove_own's
            if self.afc or self.off:
                return
            content = slot_content(self.materials, self.ifs)
            try:
                records = await self.db.get_batch(NAMESPACE, KEYS)
            except Exception:
                logging.exception("kiln_lanes: lane_data not readable")
                return
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            records = records or {}
            lanes = build_records(records, content, self.content, now,
                                  self.stored)
            if lanes:
                try:
                    await self.db.insert_batch(NAMESPACE, lanes)
                except Exception:
                    logging.exception("kiln_lanes: lane_data not written")
                    return
                logging.debug(f"kiln_lanes: {lanes}")
            # Fewer slots than before (a splitter's unit gone): Kiln's own
            # records of the slots that are gone go too
            gone = [k for k in KEYS if k not in content
                    and own_record(k, records.get(k))]
            if gone:
                try:
                    await self.db.delete_batch(NAMESPACE, gone)
                    for k in gone:
                        records.pop(k, None)
                except Exception:
                    logging.exception("kiln_lanes: lane_data not deleted")
            self.content = content
            self.stored = {k: copy.deepcopy(lanes.get(k, records.get(k)))
                           for k in KEYS}

    async def _remove_own(self) -> None:
        """Delete the lane<n> records Kiln wrote (own_record),
        so AFC's are the only ones; any other record stays."""
        async with self.lock:
            try:
                records = await self.db.get_batch(NAMESPACE, KEYS)
            except Exception:
                logging.exception("kiln_lanes: lane_data not readable")
                return
            own = [k for k in KEYS if own_record(k, (records or {}).get(k))]
            if not own:
                return
            try:
                await self.db.delete_batch(NAMESPACE, own)
            except Exception:
                logging.exception("kiln_lanes: lane_data not deleted")
                return
            logging.info(f"kiln_lanes: removed its records {own} (AFC)")


def load_component(config: ConfigHelper) -> KilnLanes:
    return KilnLanes(config)
