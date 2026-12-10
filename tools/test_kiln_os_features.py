#!/usr/bin/env python3
"""Moonraker's kiln_os: which features a printer has, side by side with a
base commit's kiln_os (before the printer description).

Both copies are loaded with Moonraker's modules stubbed. For every
os-release (none, no codename, AD5X, Creator5, Creator5Pro, another) and
printer description (none, each printer's and variant's as the build
merges them, board/common/printer-desc.sh):
  - the /machine/kiln_os/info features (with and without the update
    agent, kiln_lanes and a 512 MiB board) and the 409 answer of every
    feature (not_on_this_printer);
  - on an image as the build makes it (the AD5X's description with the
    AD5X's codename or none, or no description at all, as images before
    it), and on the Creator 5's (its description, Creator5 or
    Creator5Pro): the same as the base commit's;
  - each printer's features are the ones its description's capabilities
    give (FEATURE_CAPABILITIES).

usage: python3 tools/test_kiln_os_features.py [BASE]   (default 99bf1f6)
"""
import asyncio
import os
import pathlib
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL = "moonraker/components/kiln_os.py"
BOARD = os.path.join(ROOT, "buildroot", "board")
BASE = "99bf1f6"

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def stub_package():
    """moonraker.common, moonraker.utils.exceptions and the update
    manager's base_deploy, as far as kiln_os needs them at import"""
    for name in ("mr", "mr.components", "mr.utils",
                 "mr.components.update_manager"):
        m = types.ModuleType(name)
        m.__path__ = []
        sys.modules[name] = m
    common = types.ModuleType("mr.common")

    class RequestType:
        GET = 1
        POST = 2
        DELETE = 4
        GET_POST = 3

        def __getattr__(self, k):
            return 0
    common.RequestType = RequestType
    sys.modules["mr.common"] = common
    exc = types.ModuleType("mr.utils.exceptions")

    class AgentError(Exception):
        pass
    exc.AgentError = AgentError
    sys.modules["mr.utils.exceptions"] = exc
    bd = types.ModuleType("mr.components.update_manager.base_deploy")

    class BaseDeploy:
        pass
    bd.BaseDeploy = BaseDeploy
    sys.modules["mr.components.update_manager.base_deploy"] = bd


def load(name, source):
    mod = types.ModuleType("mr.components." + name)
    mod.__package__ = "mr.components"
    mod.__file__ = name + ".py"
    sys.modules[mod.__name__] = mod
    exec(compile(source, name + ".py", "exec"), mod.__dict__)
    return mod


def merged(name):
    p = subprocess.run(["sh", "-c", '. "$1"; kiln_desc_merge "$2" "$3"', "sh",
                        os.path.join(BOARD, "common", "printer-desc.sh"),
                        BOARD, name],
                       capture_output=True, text=True, check=True)
    return "# Kiln OS printer description (test)\n" + p.stdout


class Server:
    def __init__(self, lanes):
        self.lanes = lanes

    def lookup_component(self, name, default=None):
        return object() if (name == "kiln_lanes" and self.lanes) else default


def answers(mod, tmp, osr, desc, updates, lanes, mem):
    """(features of /info, {feature: 409 or None})"""
    o = os.path.join(tmp, "os-release")
    d = os.path.join(tmp, "printer.conf")
    for path, text in ((o, osr), (d, desc)):
        if os.path.exists(path):
            os.unlink(path)
        if text is not None:
            with open(path, "w") as f:
                f.write(text)
    mod.OS_RELEASE = pathlib.Path(o)
    if hasattr(mod, "PRINTER_DESC"):
        mod.PRINTER_DESC = pathlib.Path(d)
    mod.read_memory_conf = lambda: {"HW_MEM_MIB": "512"} if mem else {}
    mod.read_kiln_version = lambda: {"VERSION": "v9", "COMMIT": "", "DATE": ""}
    mod.read_api_version = lambda: "1.0"
    mod.read_model = lambda: None
    cls = next(v for v in vars(mod).values()
               if isinstance(v, type) and hasattr(v, "_handle_info"))
    me = types.SimpleNamespace(updates=updates, server=Server(lanes))

    async def get_channel():
        return "stable"
    me.get_channel = get_channel
    info = asyncio.run(cls._handle_info(me, None))
    refused = {}
    for f in list(mod.FEATURES) + ["updates", "lane_data", "memory_mode"]:
        try:
            mod.not_on_this_printer(f)
            refused[f] = None
        except Exception as e:
            refused[f] = getattr(e, "status_code", None) or str(e)[:40]
    return info["features"], refused


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else BASE
    stub_package()
    old_src = subprocess.run(["git", "-C", ROOT, "show", "%s:%s" % (base, REL)],
                             capture_output=True, text=True, check=True).stdout
    with open(os.path.join(ROOT, REL)) as f:
        new_src = f.read()
    old = load("kiln_os_old", old_src)
    new = load("kiln_os_new", new_src)
    descs = {"none": None, "ad5x": merged("ad5x"),
             "creator5": merged("creator5"),
             "creator5-pro": merged("creator5/creator5-pro")}
    releases = {"no file": None, "no codename": "NAME=x\n",
                "AD5X": 'NAME=x\nVERSION_CODENAME="AD5X"\n',
                "Creator5": 'NAME=x\nVERSION_CODENAME="Creator5"\n',
                "Creator5Pro": 'NAME=x\nVERSION_CODENAME="Creator5Pro"\n',
                "Other": 'NAME=x\nVERSION_CODENAME="Other"\n'}
    # What the build makes (and the images before the description)
    real = {("no file", "none"), ("no codename", "none"), ("AD5X", "none"),
            ("no file", "ad5x"), ("no codename", "ad5x"), ("AD5X", "ad5x"),
            ("Creator5", "none"), ("Creator5Pro", "none"),
            ("Creator5", "creator5"), ("Creator5Pro", "creator5"),
            ("Creator5Pro", "creator5-pro"), ("Other", "none")}
    combos = [(u, la, m) for u in (False, True) for la in (False, True)
              for m in (False, True)]
    with tempfile.TemporaryDirectory(prefix="kiln-os-features-") as tmp:
        for (rk, dk) in sorted(real):
            bad = []
            for u, la, m in combos:
                a = answers(old, tmp, releases[rk], descs[dk], u, la, m)
                b = answers(new, tmp, releases[rk], descs[dk], u, la, m)
                if a != b:
                    bad.append("updates=%s lanes=%s 512=%s: %r -> %r"
                               % (u, la, m, a, b))
            check("os-release %s, description %s: features and 409s as %s "
                  "(%d runs)" % (rk, dk, base, len(combos)),
                  not bad, "\n".join(bad[:3]))
        caps = new.FEATURE_CAPABILITIES
        for dk in ("ad5x", "creator5", "creator5-pro"):
            d = dict(line.split("=", 1) for line in descs[dk].splitlines()
                     if line.startswith("KILN_"))
            want = [f for f in list(new.FEATURES)
                    + ["updates", "lane_data", "memory_mode"]
                    if f not in caps
                    or d["KILN_HAS_" + caps[f]].strip("'") == "yes"]
            got, refused = answers(new, tmp, releases["Other"], descs[dk],
                                   True, True, True)
            check("description %s: its capabilities give its features" % dk,
                  got == want and all((refused[f] is None) == (f in want)
                                      for f in refused),
                  (got, want))
        check("the AD5X's description: every capability-tied feature",
              all(f in answers(new, tmp, releases["AD5X"], descs["ad5x"],
                               True, True, True)[0] for f in caps))
        check("AD5X_ONLY_FEATURES: the same names, in the same order",
              new.AD5X_ONLY_FEATURES == old.AD5X_ONLY_FEATURES)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
