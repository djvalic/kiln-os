#!/usr/bin/env python3
"""plugin.json "provides" (klipper/common/extras/ad5x_plugins.py): the
roles a plugin takes over, probe (plugin API 1.23) and lanes (1.27), each
needing a requires_os at least its version, and at most one enabled plugin
per role (plan()).

usage: python3 tools/test_plugin_provides.py
"""
import importlib
import logging
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
extras = types.ModuleType("extras")
extras.__path__ = [os.path.join(ROOT, "klipper", "common", "extras")]
sys.modules["extras"] = extras
pl = importlib.import_module("extras.ad5x_plugins")

logging.disable(logging.CRITICAL)
fails = 0


def check(name, cond):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    fails += not cond


check("lanes is a role", pl.parse_provides(["lanes"], (1, 27))
      == (["lanes"], None))
check("both roles, sorted, once each",
      pl.parse_provides(["probe", "lanes", "probe"], (1, 27))
      == (["lanes", "probe"], None))
roles, err = pl.parse_provides(["lanes"], (1, 23))
check("lanes with requires_os 1.23: an error (%s)" % (err,),
      roles == [] and err == "lanes needs requires_os 1.27 or later")
check("probe with requires_os 1.23: as before",
      pl.parse_provides(["probe"], (1, 23)) == (["probe"], None))
roles, err = pl.parse_provides(["filament"], (1, 27))
check("an unknown role names the known ones (%s)" % (err,),
      roles == [] and "lanes" in err and "probe" in err)


def info(provides=()):
    return {'error': None, 'compatible': True, 'blocked': None,
            'owns_ifs': False, 'requires': [], 'conflicts': [],
            'provides': list(provides)}


found = {'a': info(['lanes']), 'b': info(['lanes']), 'c': info(['probe']),
         'd': info(['probe'])}
active, skipped = pl.plan(['a', 'c', 'b', 'd'], found)
check("one plugin per role, the first listed (%s, %s)" % (active, skipped),
      active == ['a', 'c']
      and skipped['b'] == ("provides the filament lanes, and so does a,"
                           " listed before it in plugins.cfg; only one"
                           " plugin can")
      and skipped['d'].startswith("provides the probe, and so does c,"))
active, skipped = pl.plan(['a', 'c'], found)
check("a lanes plugin and a probe plugin together: both run",
      active == ['a', 'c'] and skipped == {})

print("all passed" if not fails else "%d failed" % (fails,))
sys.exit(1 if fails else 0)
