#!/usr/bin/env python3
"""kiln_lanes (moonraker/components/kiln_lanes.py) on a tool changer: the
lane_data records from Klipper's kiln_materials (tool n = lane n+1, its
filament switch as the IFS's loaded channels), picked by Klipper's object
list; the AD5X's IFS path unchanged; on stand-ins for Moonraker.

usage: python3 tools/test_kiln_lanes_tools.py
"""
import asyncio
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "kiln_lanes", os.path.join(ROOT, "moonraker", "components",
                               "kiln_lanes.py"))
kl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kl)
# Kiln's lanes on a printer with four (IFS slots or tools); kl.KEYS is
# every lane Kiln may write, up to 16 behind an IFS splitter
FOUR_LANES = ["lane%d" % s for s in kl.SLOTS]

fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


def mat(t=None, color=None, temp=None, **kw):
    m = {'type': t, 'color': color, 'temp': temp, 'spool_id': None,
         'vendor': None, 'name': None, 'filament_id': None, 'bed_temp': None}
    m.update(kw)
    return m


KM = {'tools': {'0': mat('PLA', '#FF0000', 220.),
                '1': mat('PETG', '#00FF00', 250., spool_id=7,
                         vendor='Acme'),
                '2': mat('ABS', None, 250.), '3': mat()},
      'present': [0, 1, 3]}

# --- The view ---
m, ifs = kl.tool_view(KM)
check("tools as slots 1-4", sorted(m['slots']) == ['1', '2', '3', '4']
      and m['slots']['2']['type'] == 'PETG')
check("present as loaded channels", ifs == {'connected': True,
                                           'loaded_channels': [1, 2, 4]})
check("no switch: no loaded channels (every typed tool a lane)",
      kl.tool_view({'tools': KM['tools'], 'present': None})[1] == {})
c = kl.slot_content(m, ifs)
check("T0 -> lane1, tool 0 (%s)" % (c['lane1'],),
      c['lane1']['lane'] == '0' and c['lane1']['material'] == 'PLA'
      and c['lane1']['nozzle_temp'] == 220
      and c['lane1']['filament_id'] == 'PKLNPLA')
check("T1's spool details", c['lane2']['spool_id'] == 7
      and c['lane2']['vendor_name'] == 'Acme')
check("T2's switch reads empty: an empty lane", c['lane3']['material'] == ''
      and c['lane3']['nozzle_temp'] == 0)
check("T3 no type: an empty lane", c['lane4']['material'] == '')

# --- Which source ---
check("C5 objects: tools", kl.uses_tools(['kiln_materials', 'toolhead'], {}))
check("AD5X objects: IFS", not kl.uses_tools(
    ['ifs_materials', 'ifs', 'toolhead'],
    {'ifs_materials': {}, 'kiln_materials': {'tools': None}}))
check("AD5X with an IFS plugin: neither", not kl.uses_tools(['toolhead'], {})
      and not kl.uses_tools(['toolhead'], {'kiln_materials': {}}))
check("no object list: the status keys",
      kl.uses_tools(None, {'kiln_materials': {}}))


# --- The component, end to end ---
class DB:
    def __init__(self):
        self.data = {}

    async def get_batch(self, ns, keys):
        return {k: self.data[k] for k in keys if k in self.data}

    async def insert_batch(self, ns, recs):
        self.data.update(recs)

    async def delete_batch(self, ns, keys):
        for k in keys:
            self.data.pop(k, None)


class KApis:
    def __init__(self, objects, status):
        self.objects, self.status, self.cb = objects, status, None

    async def get_object_list(self, default=None):
        return self.objects

    async def query_objects(self, objs, default=None):
        return {name: self.status[name] for name in objs
                if name in self.status}

    async def subscribe_objects(self, objs, cb):
        self.cb = cb
        out = {}
        for name, fields in objs.items():
            st = self.status.get(name, {})
            out[name] = dict(st) if fields is None else \
                {f: st.get(f) for f in fields}
        return out


class Server:
    error = Exception

    def __init__(self, kapis, db):
        self.kapis, self.db = kapis, db

    def load_component(self, config, name):
        return self.db

    def lookup_component(self, name):
        return self.kapis

    def register_event_handler(self, ev, fn):
        self.ready = fn


class Config:
    def __init__(self, server):
        self.server = server

    def get_server(self):
        return self.server


def component(objects, status):
    db = DB()
    srv = Server(KApis(objects, status), db)
    comp = kl.load_component(Config(srv))
    asyncio.run(srv.ready())
    return comp, srv, db


comp, srv, db = component(['kiln_materials', 'toolhead'],
                          {'kiln_materials': KM})
check("C5: four signed records (%s)" % (sorted(db.data),),
      sorted(db.data) == FOUR_LANES and all(r['writer'] == 'kiln'
                                         for r in db.data.values()))
check("C5: lane2 is T1's PETG", db.data['lane2']['material'] == 'PETG'
      and db.data['lane2']['lane'] == '1'
      and db.data['lane2']['color'] == '#00FF00')
# T3 gets a type (its switch already reads filament): an update with only
# the changed field
tools = dict(KM['tools'])
tools['3'] = mat('TPU', '#0000FF', 230.)
asyncio.run(srv.kapis.cb({'kiln_materials': {'tools': tools}}, 1.))
check("update: T3 TPU -> lane4", db.data['lane4']['material'] == 'TPU'
      and db.data['lane4']['nozzle_temp'] == 230)
check("... T2 still empty (switch)", db.data['lane3']['material'] == '')
asyncio.run(srv.kapis.cb({'kiln_materials': {'present': [0, 1, 2, 3]}},
                         2.))
check("update: T2's switch reads filament: lane3 ABS",
      db.data['lane3']['material'] == 'ABS')
check("scan_time set on change", db.data['lane4']['scan_time'] != '')

# The AD5X: ifs_materials as before (kiln_materials answered empty)
IFSM = {'slots': {'1': mat('PLA', '#FFFFFF', 220.), '2': mat(),
                  '3': mat(), '4': mat()}}
comp, srv, db = component(['ifs_materials', 'ifs', 'toolhead'],
                          {'ifs_materials': IFSM,
                           'ifs': {'connected': True,
                                   'loaded_channels': [1]}})
check("AD5X: IFS slots as before", comp.tools is None
      and db.data['lane1']['material'] == 'PLA'
      and db.data['lane1']['lane'] == '0'
      and db.data['lane2']['material'] == '')
asyncio.run(srv.kapis.cb({'kiln_materials': {'tools': None}}, 1.))
check("AD5X: a kiln_materials field changes nothing",
      db.data['lane1']['material'] == 'PLA')

# --- A plugin that provides the lanes (plugin API 1.27) ---
HH = {'enabled': ['kiln-happy-hare'],
      'available': {'kiln-happy-hare': {'provides': []}}}
LANES = {'enabled': ['mmu-lanes'],
         'available': {'mmu-lanes': {'provides': ['lanes']},
                       'other': {'provides': ['lanes']}}}
check("lanes_plugin: the enabled one that provides lanes",
      kl.lanes_plugin(LANES) == 'mmu-lanes')
check("lanes_plugin: none without provides lanes, or not enabled",
      kl.lanes_plugin(HH) is None and kl.lanes_plugin(
          {'enabled': [], 'available': LANES['available']}) is None
      and kl.lanes_plugin({'enabled': ['x'], 'available': {
          'x': {'provides': ['probe']}}}) is None)
check("lanes_plugin: a status it can't read is None",
      kl.lanes_plugin(None) is None and kl.lanes_plugin({}) is None
      and kl.lanes_plugin({'enabled': 'x', 'available': {}}) is None)
# Happy Hare on the AD5X ([ifs] enable: False, no provides): Klipper
# answers the subscription with empty fields for missing objects (the
# stand-in does too); Kiln's four lanes stay, empty, as before 1.27
comp, srv, db = component(['toolhead', 'ad5x_plugins'],
                          {'ad5x_plugins': HH})
check("a plugin without provides lanes, neither object: Kiln's four empty"
      " lanes (%s)" % (sorted(db.data),), sorted(db.data) == FOUR_LANES
      and all(r['writer'] == 'kiln' and r['material'] == ''
              for r in db.data.values()))
comp, srv, db = component(['toolhead', 'kiln_plugins'],
                          {'kiln_plugins': LANES})
check("a plugin provides the lanes (kiln_plugins): nothing written (%s)"
      % (db.data,), db.data == {} and comp.off == 'mmu-lanes')
check("... and no subscription", srv.kapis.cb is None)


def with_db(objects, status, data):
    db = DB()
    db.data.update(data)
    srv = Server(KApis(objects, status), db)
    comp = kl.load_component(Config(srv))
    srv.db = db
    asyncio.run(srv.ready())
    return comp, srv, db


# Kiln's records from before the plugin came: removed; the plugin's stay
old = kl.build_lanes(*kl.tool_view(KM))
other = {'lane': '0', 'material': 'PLA', 'writer': 'mmu-lanes'}
comp, srv, db = with_db(['toolhead', 'ad5x_plugins'],
                        {'ad5x_plugins': LANES},
                        dict(old, lane1=other, T0={'x': 1}))
check("a plugin takes over: Kiln's records removed, others kept (%s)"
      % (sorted(db.data),), sorted(db.data) == ['T0', 'lane1']
      and db.data['lane1'] == other)
# The plugin off again (next Klipper start): Kiln writes again
comp.server.kapis.objects = ['kiln_materials', 'ad5x_plugins']
comp.server.kapis.status = {'kiln_materials': KM,
                            'ad5x_plugins': dict(LANES, enabled=[])}
asyncio.run(srv.ready())
check("plugin off again: Kiln's lanes back (%s)" % (sorted(db.data),),
      db.data['lane2']['writer'] == 'kiln'
      and db.data['lane1']['writer'] == 'kiln')
# No object list: the subscription decides, as before (the AD5X's IFS)
comp, srv, db = component(None, {'ifs_materials': IFSM,
                                 'ifs': {'connected': True,
                                         'loaded_channels': [1]}})
check("no object list: the IFS as before",
      db.data['lane1']['material'] == 'PLA')

print("all passed" if not fails else "%d failed" % fails)
sys.exit(1 if fails else 0)
