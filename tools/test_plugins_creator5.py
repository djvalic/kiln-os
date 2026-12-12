#!/usr/bin/env python3
"""Plugins on the Creator 5 (docs/creator5/plugins.md): its Klipper config
and the plugin manager on its device.json, no printer needed.

- Config: creator5.cfg has the plugin manager as [kiln_plugins] (never
  [ad5x_plugins]), its factory_cfg is creator5.cfg's installed path, and
  plugins-active.cfg is included right after it, last in the file; the
  plugin manager's own config reader finds the section there and takes
  the file for one that includes plugins-active.cfg.
- The plugin manager (tools/plugin_harness.py) on the Creator 5's
  device.json and the feature registry, made from
  buildroot/board/creator5/device.toml by kiln_device.py as the build
  does, with the image's shipped plugins and plugin catalog:
  - the catalog plugins sorted for this printer: notify, obico and
    timelapse fit; the IFS plugins (happy-hare, afc) and the AD5X's own
    are for another printer, and INSTALL_PLUGIN refuses them;
  - the shipped plugins (zmod-compat, nopoop, bambufy-compat, recommend,
    nozzle-guard) are the AD5X's: ENABLE_PLUGIN refuses them, FORCE=1
    turns on all but nozzle-guard, which needs the bed weighing board
    (probe.load_cell), FORCE=1 or not;
  - a plugin for any printer ("*") or for the Creator 5 is turned on and
    loaded, its extras too; one for any printer that needs filament.ifs
    is refused; a legacy plugin (no devices) needs FORCE=1;
  - a plugin that drives the IFS (owns_ifs) is refused (the IFS never
    answers as Klipper here);
  - the same image's plugins on the AD5X (no device.json): every one
    fits, as before.

usage: python3 tools/test_plugins_creator5.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import plugin_harness as kiln  # noqa: E402

ad5x_plugins = kiln.ad5x_plugins
C5_CFG = os.path.join(ROOT, "klipper", "creator5", "creator5.cfg")
C5_TOML = os.path.join(ROOT, "buildroot", "board", "creator5", "device.toml")
KILN_DEVICE = os.path.join(ROOT, "buildroot", "board", "common",
                           "kiln_device.py")
SHIPPED = os.path.join(ROOT, "klipper", "plugins")
CATALOG = os.path.join(ROOT, "klipper", "plugin-catalog.json")
INSTALLED_CFG = "/usr/share/kiln/klipper/creator5/creator5.cfg"

# zmod-compat before bambufy-compat, which needs it
AD5X_SHIPPED = ["zmod-compat", "bambufy-compat", "nopoop", "recommend"]
FIT = ["notify", "obico", "timelapse"]
IFS_PLUGINS = ["afc", "happy-hare"]

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def test_config():
    with open(C5_CFG) as f:
        text = f.read()
    heads = [ln.strip() for ln in text.splitlines() if ln.startswith("[")]
    check("config: creator5.cfg has [kiln_plugins], not [ad5x_plugins]",
          "[kiln_plugins]" in heads and "[ad5x_plugins]" not in heads)
    inc = "[include /home/klipper/printer_data/config/plugins-activ[e].cfg]"
    check("config: plugins-active.cfg right after [kiln_plugins], last",
          heads[-2:] == ["[kiln_plugins]", inc], heads[-3:])
    sections = ad5x_plugins.read_config_sections(C5_CFG)[0]
    opts = sections.get("kiln_plugins", {}).get("opts", {})
    check("config: factory_cfg is creator5.cfg's installed path",
          opts.get("factory_cfg", [None])[0] == INSTALLED_CFG, opts)
    check("config: the plugin manager finds its device files there "
          "(the defaults)",
          ad5x_plugins.config_device_files(C5_CFG) == (
              ad5x_plugins.DEVICE_JSON, ad5x_plugins.DEVICE_FEATURES,
              ad5x_plugins.FEATURES_FILE))
    check("config: creator5.cfg counts as including plugins-active.cfg",
          ad5x_plugins.uses_active(C5_CFG))
    with open(os.path.join(ROOT, "klipper", "extras", "kiln_plugins.py")) as f:
        check("config: [kiln_plugins] is the plugin manager's module",
              "from .ad5x_plugins import load_config" in f.read())


def device_files(tmp):
    dev = os.path.join(tmp, "device.json")
    feats = os.path.join(tmp, "features.json")
    for args, out in ((["json", C5_TOML], dev), (["features"], feats)):
        p = subprocess.run([sys.executable, KILN_DEVICE] + args,
                           capture_output=True, text=True, check=True)
        with open(out, "w") as f:
            f.write(p.stdout)
    # the runtime features as the Pro's probe answers them (no chamber
    # heater on the tested unit)
    run = os.path.join(tmp, "device-features.json")
    with open(run, "w") as f:
        json.dump({"chamber.heater": False, "chamber.door": True,
                   "fan.exhaust": False, "fan.circulation": False,
                   "light.chamber": True}, f)
    return dev, run, feats


def rig(tmp, c5=True):
    r = kiln.Rig(tmp)
    shutil.rmtree(r.shipped)
    shutil.copytree(SHIPPED, r.shipped)
    shutil.copy(CATALOG, os.path.join(tmp, "catalog.json"))
    if c5:
        r.device_file, r.device_features_file, r.features_file = \
            device_files(tmp)
    return r


def status(r):
    return r.mod.get_status(0.)


def make(r, name, meta, cfg="", extras=None):
    base = dict({"name": name, "version": "1.0.0", "description": name,
                 "requires_os": "1.22"}, **meta)
    kiln.make_plugin(r.user, name, base, cfg=cfg, extras=extras)


def test_creator5(tmp):
    r = rig(tmp).start()
    st = status(r)
    check("C5: the plugin manager sees the Creator 5",
          st["device"]["id"] == "creator5" and not st["device"]["ad5x"]
          and "flashforge,creator5" in st["device"]["compatible"],
          st["device"])
    cat = st["catalog"]
    for n in FIT:
        check("C5: catalog %s fits this printer" % n,
              cat.get(n, {}).get("group") == "fits", cat.get(n))
    for n in IFS_PLUGINS:
        check("C5: catalog %s is for another printer" % n,
              cat.get(n, {}).get("group") == "other", cat.get(n))
        res = r.gc("INSTALL_PLUGIN", NAME=n)
        check("C5: INSTALL_PLUGIN %s refused" % n,
              res.startswith("error") and "AD5X" in res, res)
    for n in AD5X_SHIPPED:
        res = r.gc("ENABLE_PLUGIN", NAME=n, RESTART="0")
        check("C5: ENABLE_PLUGIN %s refused (the AD5X's)" % n,
              res.startswith("error") and n not in r.enabled(), res)
    res = r.gc("ENABLE_PLUGIN", NAME="nozzle-guard", RESTART="0", FORCE="1")
    check("C5: nozzle-guard refused with FORCE=1 too (probe.load_cell)",
          res.startswith("error") and "probe.load_cell" in res
          and "nozzle-guard" not in r.enabled(), res)
    res = r.gc("ENABLE_PLUGIN", NAME="recommend", RESTART="0", FORCE="1")
    check("C5: FORCE=1 turns on an AD5X plugin its owner confirms",
          res == "ok" and "recommend" in r.enabled(), res)
    r.gc("DISABLE_PLUGIN", NAME="recommend", RESTART="0")

    # plugins of the owner's: any printer, the Creator 5, an IFS need
    make(r, "anyprinter", {"devices": ["*"], "hardware": ["camera"]},
         cfg="[anyprinter_mod]\n",
         extras={"anyprinter_mod.py":
                 "class M:\n    def __init__(self, config):\n"
                 "        self.name = config.get_name()\n"
                 "def load_config(config):\n    return M(config)\n"})
    make(r, "forc5", {"devices": ["flashforge,creator5"]})
    make(r, "needsifs", {"devices": ["*"], "hardware": ["filament.ifs"]})
    make(r, "legacy", {"requires_os": "1.3"})
    make(r, "drivesifs", {"devices": ["*"], "owns_ifs": True})
    r.start()
    for n in ("anyprinter", "forc5"):
        res = r.gc("ENABLE_PLUGIN", NAME=n, RESTART="0")
        check("C5: ENABLE_PLUGIN %s" % n, res == "ok" and n in r.enabled(),
              res)
    res = r.gc("ENABLE_PLUGIN", NAME="drivesifs", RESTART="0", FORCE="1")
    check("C5: a plugin that drives the IFS refused (no IFS on Klipper)",
          res.startswith("error") and "drives the IFS" in res
          and "drivesifs" not in r.enabled(), res)
    res = r.gc("ENABLE_PLUGIN", NAME="needsifs", RESTART="0", FORCE="1")
    check("C5: a plugin that needs filament.ifs refused, FORCE=1 too",
          res.startswith("error") and "needsifs" not in r.enabled(), res)
    res = r.gc("ENABLE_PLUGIN", NAME="legacy", RESTART="0")
    check("C5: a legacy plugin needs FORCE=1",
          res.startswith("error") and "legacy" not in r.enabled(), res)
    res = r.gc("ENABLE_PLUGIN", NAME="legacy", RESTART="0", FORCE="1")
    check("C5: a legacy plugin with FORCE=1",
          res == "ok" and "legacy" in r.enabled(), res)
    r.sections = {"anyprinter_mod": {}}
    r.start()
    check("C5: the plugin's extras loaded",
          "anyprinter_mod" in r.printer.objects, sorted(r.printer.objects))
    with open(os.path.join(r.cfgdir, "plugins-active.cfg")) as f:
        active = f.read()
    check("C5: plugins-active.cfg has the three plugins, no warning",
          all("/%s/plugi[n].cfg]" % n in active
              for n in ("anyprinter", "forc5", "legacy"))
          and "# skipped" not in active and not status(r)["warnings"],
          active + "\n" + repr(status(r)["warnings"]))


def test_ad5x(tmp):
    r = rig(tmp, c5=False).start()
    st = status(r)
    check("AD5X: no device.json is the AD5X", st["device"]["ad5x"],
          st["device"])
    groups = {n: e.get("group") for n, e in st["catalog"].items()}
    check("AD5X: every catalog plugin fits",
          set(groups.values()) <= {"fits", None}, groups)
    for n in AD5X_SHIPPED:
        res = r.gc("ENABLE_PLUGIN", NAME=n, RESTART="0")
        check("AD5X: ENABLE_PLUGIN %s" % n, res == "ok", res)


def main():
    tmp = tempfile.mkdtemp(prefix="kiln-plugins-c5-")
    try:
        test_config()
        test_creator5(os.path.join(tmp, "c5"))
        test_ad5x(os.path.join(tmp, "ad5x"))
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
