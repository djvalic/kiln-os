#!/usr/bin/env python3
"""S68ad5x-update-agent's requests per printer (lib/printer.sh,
docs/creator5/start-scripts.md, docs/plugins.md).

One round of the agent ("S68ad5x-update-agent once", and the Rust agent's
"step install-app") with one request in its folder, run with the test's
own folders (AD5X_DATA, AD5X_INITD, ...), the file tools of this computer
and stubs for everything that acts on the printer (init scripts, reboot,
the ad5x-* tools, kiln-agent, chown; wget answers as an idle printer's
Moonraker):

- the AD5X (os-release AD5X, none, no file): the script and the same
  script with its printer gate taken out (tools/test_printer_gate.py's
  degate, which is the script as it was before the gate) answer the same,
  run the same programs, log the same and leave the same files, for every
  request, a plugin's root install.sh that runs included;
- the Creator 5: the AD5X's requests (installs, kernel-retry,
  boot-recovery, return-stock, memory-mode, ifs-firmware, the daily
  package step) are taken away and refused, and none of the AD5X's
  programs runs; every other request (the plugins' root scripts,
  restart-moonraker, service, reboot, shutdown, webui, kiln-host) is
  answered as on the AD5X.

Not as root: a plugin's install.sh runs for real (it writes one file in
the test's folder).

usage: python3 tools/test_agent_printer.py [--shell SH]
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_printer_gate as gate  # noqa: E402

AGENT = os.path.join(gate.INITD, "S68ad5x-update-agent")

# This computer's tools the agent uses on files (the printer's BusyBox has
# them too)
REAL = """
awk basename cat chmod cp cut dirname env find grep head id kill ln ls
mkdir mktemp mv readlink rm rmdir sed setsid sh sha256sum sleep sort tail
tar touch tr wc
""".split()
# Programs that would act on the printer: they log their arguments
STUBS = """
chown start-stop-daemon reboot poweroff sync zcat ad5x-update ad5x-kernel
ad5x-boot-recovery ad5x-mcu kiln-agent ad5x-passwd
""".split()
ANSWERS = {
    "ad5x-memory": "done: extended memory on, takes effect at the next start",
    "ad5x-webui": "done: web interface fluidd",
}
INIT_SCRIPTS = ["S61klipper", "S62moonraker", "S63nginx", "S64ad5x-camera",
                "S70helixscreen"]

SUM = "a" * 64
AD5X_REQUESTS = [
    ("install (update)", "install",
     "kiln-os-v1.3.0-update.zip\n%s\n" % SUM,
     {"kiln-os-v1.3.0-update.zip": "zip"}),
    ("install (daily package)", "install",
     "klipper-20261212.tar.gz\n%s\n" % SUM,
     {"klipper-20261212.tar.gz": "tgz"}),
    ("kernel-retry", "kernel-retry", "", {}),
    ("boot-recovery", "boot-recovery", "", {}),
    ("return-stock", "return-stock", "", {}),
    ("memory-mode", "memory-mode", "on\n", {}),
    ("ifs-firmware", "ifs-firmware", "stock\n", {}),
]
SHARED_REQUESTS = [
    ("restart-moonraker", "restart-moonraker", "", {}),
    ("service restart klipper", "service", "restart klipper\n", {}),
    ("service stop helixscreen", "service", "stop helixscreen\n", {}),
    ("webui", "webui", "fluidd\n", {}),
    ("kiln-host", "kiln-host", "on\n", {}),
    ("reboot", "reboot", "", {}),
    ("shutdown", "shutdown", "", {}),
    ("plugin request, bad", "plugin-request", "install\n\n\n", {}),
    ("plugin uninstall", "plugin-request", "uninstall\nmyplugin\n\n", {}),
    # install.sh writes MARK (the work folder's) when it runs
    ("plugin install with root/install.sh", "plugin-request", "PLUGIN", {}),
]
REFUSED = "refused: this image has no %s on this printer (the AD5X's only)"

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + detail.replace("\n", "\n     "))
    fails += not cond


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def setup(tmp):
    bin_ = os.path.join(tmp, "bin")
    os.makedirs(bin_)
    for t in REAL:
        p = shutil.which(t)
        if p is None:
            raise SystemExit("test_agent_printer: no %s here" % t)
        os.symlink(p, os.path.join(bin_, t))
    for s in STUBS + list(ANSWERS):
        write(os.path.join(bin_, s),
              '#!/bin/sh\nprintf "%%s\\n" "%s $*" >> "$TEST_CALLS"\n%s'
              'exit 0\n' % (s, "echo '%s'\n" % ANSWERS[s] if s in ANSWERS
                            else ""), 0o755)
    # the date in the logs: always the same
    write(os.path.join(bin_, "date"), "#!/bin/sh\necho 2026-12-12 12:00:00\n",
          0o755)
    # Moonraker of an idle printer whose Klipper is ready
    write(os.path.join(bin_, "wget"), """#!/bin/sh
printf '%s\\n' "wget $*" >> "$TEST_CALLS"
case "$*" in
*server/info*) echo '{"result": {"klippy_state": "ready"}}' ;;
*print_stats*) echo '{"result": {"status": {"print_stats": {"state": "standby"}}}}' ;;
*idle_timeout*) echo '{"result": {"status": {"idle_timeout": {"state": "Idle"}}}}' ;;
esac
""", 0o755)
    lib = os.path.join(tmp, "lib")
    shutil.copytree(gate.LIB, lib)
    rels = {}
    for key, content in (("AD5X", 'NAME="Kiln OS"\nVERSION_CODENAME="AD5X"\n'),
                         ("Creator5",
                          'NAME="Kiln OS"\nVERSION_CODENAME="Creator5"\n'),
                         ("Creator5Pro",
                          'NAME="Kiln OS"\nVERSION_CODENAME="Creator5Pro"\n'),
                         ("none", 'NAME="Kiln OS"\n')):
        rels[key] = os.path.join(tmp, "os-release." + key)
        write(rels[key], content)
    rels["no file"] = os.path.join(tmp, "os-release.missing")
    new = os.path.join(tmp, "new", "S68ad5x-update-agent")
    old = os.path.join(tmp, "old", "S68ad5x-update-agent")
    with open(AGENT) as f:
        text = f.read()
    write(new, text, 0o755)
    write(old, gate.degate(text), 0o755)
    return bin_, lib, rels, new, old


def plugin_tar(mark):
    """(tar bytes, sha256) of a root/ folder whose install.sh writes mark"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        data = ("#!/bin/sh\necho \"installed $PLUGIN $KILN_ACTION\" > %s\n"
                % mark).encode()
        info = tarfile.TarInfo("install.sh")
        info.size, info.mode = len(data), 0o755
        t.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    return raw, hashlib.sha256(raw).hexdigest()


def run_once(shell, tmp, bin_, lib, rel, script, req, content, extra,
             args=("once",)):
    work = tempfile.mkdtemp(dir=tmp)
    data = os.path.join(work, "data")
    d = os.path.join(data, "ad5x", "kiln-update")
    for sub in (d, os.path.join(data, "ad5x", "kiln-log"),
                os.path.join(data, "ad5x", "plugins-root", "init.d"),
                os.path.join(work, "initd")):
        os.makedirs(sub)
    calls = os.path.join(work, "calls")
    open(calls, "w").close()
    for s in INIT_SCRIPTS:
        write(os.path.join(work, "initd", s),
              '#!/bin/sh\nprintf "%%s\\n" "%s $*" >> "$TEST_CALLS"\n' % s,
              0o755)
    mark = os.path.join(work, "mark")
    if content == "PLUGIN":
        raw, sha = plugin_tar(mark)
        with open(os.path.join(d, "plugin-myplugin.tar"), "wb") as f:
            f.write(raw)
        content = "install\nmyplugin\n%s\n" % sha
    if req is not None:
        write(os.path.join(d, req), content)
    for name, text in extra.items():
        write(os.path.join(d, name), text)
    env = {
        "PATH": bin_, "HOME": work, "LANG": "C", "TEST_CALLS": calls,
        "KILN_OS_RELEASE": rel, "AD5X_LIB": lib, "AD5X_DATA": data,
        "AD5X_INITD": os.path.join(work, "initd"),
        "AD5X_PLUGIN_ROOT_OWNER": str(os.getuid()),
        "AD5X_PLUGIN_ROOT_RUN": os.path.join(work, "prrun"),
        "AD5X_TEST_ROOT_UID": str(os.getuid()),
        "AD5X_IFS_PID": os.path.join(work, "ifs.pid"),
        "AD5X_RECOVERY_WLOCK": os.path.join(work, "wlock"),
        "AD5X_MCU_FW": os.path.join(work, "mcu"),
        "AD5X_POWEROFF_MARK": os.path.join(work, "poweroff"),
        "AD5X_SCREEN_PID": os.path.join(work, "screen.pid"),
    }
    p = subprocess.run([shell, script] + list(args), env=env, cwd=work,
                       capture_output=True, text=True, timeout=120,
                       check=False)
    # the IFS firmware switch's job runs on in the background until it
    # removes its pid file
    for _ in range(500):
        if not any(n.startswith("ifs.pid") for n in os.listdir(work)):
            break
        time.sleep(0.02)

    def norm(text):
        # mktemp's names differ in every run
        # the work folder, the script's (new/, old/) and the line the
        # shell's own errors name (the gate moved it); a plugin's root
        # files hold the work folder, so their sha256 differs too
        text = text.replace(work, "W").replace(os.path.dirname(script), "S")
        text = re.sub(r"^(S/\S+): \d+: ", r"\1: N: ", text, flags=re.M)
        text = re.sub(r"\b[0-9a-f]{64}\b", "SHA256", text)
        return re.sub(r"/([rs])\.[A-Za-z0-9]{6}", r"/\1.X", text)

    def rd(path):
        try:
            with open(path) as f:
                return norm(f.read())
        except OSError:
            return None
    with open(calls) as f:
        called = sorted(norm(f.read()).splitlines())
    res = {
        "rc": p.returncode,
        "out": norm(p.stdout),
        "status": rd(os.path.join(d, "status")),
        "plugin-status": rd(os.path.join(d, "plugin-status")),
        "calls": called,
        "left": sorted(os.listdir(d)),
        "agent.log": rd(os.path.join(data, "ad5x", "kiln-log", "agent.log")),
        "plugins-root.log": rd(os.path.join(data, "ad5x", "kiln-log",
                                            "plugins-root.log")),
        "mark": rd(mark),
        "root copy": sorted(os.listdir(os.path.join(
            data, "ad5x", "plugins-root"))),
    }
    shutil.rmtree(work, ignore_errors=True)
    return res


def diff(a, b):
    return {k: (a[k], b[k]) for k in a if a[k] != b[k]}


def main():
    shell = "/bin/sh"
    if sys.argv[1:2] == ["--shell"] and len(sys.argv) > 2:
        shell = os.path.abspath(sys.argv[2])
    if os.geteuid() == 0:
        print("test_agent_printer: not as root (see the header)")
        return 2
    tmp = tempfile.mkdtemp(prefix="kiln-agent-printer-")
    try:
        bin_, lib, rels, new, old = setup(tmp)
        step = ("step", "install-app", "klipper-20261212.tar.gz", SUM)
        cases = [(n, r, c, e, ("once",))
                 for n, r, c, e in AD5X_REQUESTS + SHARED_REQUESTS]
        cases.append(("step install-app", None, "", {
            "klipper-20261212.tar.gz": "tgz"}, step))
        ad5x = {}
        for key in ("AD5X", "none", "no file"):
            for name, req, content, extra, args in cases:
                a = run_once(shell, tmp, bin_, lib, rels[key], new, req,
                             content, extra, args)
                b = run_once(shell, tmp, bin_, lib, rels[key], old, req,
                             content, extra, args)
                ad5x.setdefault(name, a)
                check("AD5X (os-release %s): %s as without the gate"
                      % (key, name), a == b, repr(diff(a, b))[:600])
        # the plugin's install.sh did run on the AD5X (the comparison
        # means something)
        r = ad5x["plugin install with root/install.sh"]
        check("AD5X: the plugin's install.sh ran",
              r["mark"] == "installed myplugin install\n"
              and r["plugin-status"] == "ok\n" and "myplugin" in r["root copy"],
              repr(r)[:600])
        for key in ("Creator5", "Creator5Pro"):
            for name, req, content, extra, args in cases:
                c = run_once(shell, tmp, bin_, lib, rels[key], new, req,
                             content, extra, args)
                if name in [n for n, _, _, _ in SHARED_REQUESTS]:
                    check("%s: %s as on the AD5X" % (key, name),
                          c == ad5x[name], repr(diff(c, ad5x[name]))[:600])
                    continue
                what = "install" if req in (None, "install") else req
                bad = [x for x in c["calls"] if x.split()[0] in
                       gate.AD5X_PROGRAMS + ("zcat",)]
                left = sorted(extra)
                ok = (c["rc"] == 0 and c["status"] == REFUSED % what + "\n"
                      and not bad and c["left"] == left + ["status"]
                      and "the AD5X's only" in (c["agent.log"] or ""))
                check("%s: %s refused, no AD5X program" % (key, name), ok,
                      repr(c)[:600])
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
