#!/usr/bin/env python3
"""The speaker's player and the Creator 5's sound start script
(docs/sound.md).

- /usr/bin/ad5x-sound (buildroot/package/ad5x-system/bin/ad5x-sound):
  - the speaker from /run/ad5x-sound.conf: PWM= (or AD5X_SOUND_PWM) is the
    AD5X's piezo and wins, ALSA= a sound card, neither no speaker;
  - PWM, the AD5X: a tone, a MIDI file's melody, volume 0 and stop write
    the same sysfs files with the same values at the same (fake) times as
    the player before the ALSA backend (the file at git revision BASE,
    default e558870, upstream's v1.3.0-rc3), so the AD5X plays
    exactly as before.
  - ALSA: the samples (length, silence between the notes, the square
    wave's pitch and level, volume 0 silent) and what aplay is given, with
    a fake aplay that keeps its arguments and its input.
- S35kiln-sound (buildroot/board/creator5/sound): with every program a stub
  that logs its arguments, on the AD5X nothing at all; on the Creator 5
  with the card and aplay the conf file says ALSA=default and the card's
  nodes go to group klipper; without the card or aplay no conf file.

usage: python3 tools/test_kiln_sound.py [BASE]
"""
import importlib.machinery
import importlib.util
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAYER = os.path.join(ROOT, "buildroot", "package", "ad5x-system", "bin",
                      "ad5x-sound")
PLAYER_REL = "buildroot/package/ad5x-system/bin/ad5x-sound"
SCRIPT = os.path.join(ROOT, "buildroot", "board", "creator5", "sound",
                      "S35kiln-sound")
LIB = os.path.join(ROOT, "buildroot", "package", "ad5x-system", "lib")
SOUNDS = os.path.join(ROOT, "klipper", "sounds")

fails = 0


def check(name, cond, detail=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and detail:
        print("     " + str(detail).replace("\n", "\n     "))
    fails += not cond


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class Clock:
    """time.monotonic and time.sleep without waiting."""

    def __init__(self):
        self.now = 1000.

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.now += max(0., s)


def pwm_writes(mod, tmp, argv):
    """What the player writes to the PWM channel for argv: [(time, file,
    value)], and how it ended."""
    log, clock = [], Clock()
    chan = os.path.join(tmp, "pwm13")
    os.makedirs(chan, exist_ok=True)
    conf = os.path.join(tmp, "ad5x-sound.conf")
    with open(conf, "w") as f:
        f.write("PWM=%s\n" % chan)
    mod.CONF = conf
    mod.PIDFILE = os.path.join(tmp, "player.pid")
    # the module's own time: a fake one, the real one untouched
    mod.time = Clock()
    mod.time.time = None

    def w(self, name, value):
        log.append((round(mod.time.now - 1000., 6), name, str(value)))
    mod.Pwm._w = w
    end = "ok"
    try:
        mod.main(["ad5x-sound"] + argv)
    except SystemExit as e:
        end = "exit %r" % (e.code,)
    return log, end


def test_pwm_unchanged(tmp, base):
    old_src = os.path.join(tmp, "ad5x-sound.old")
    try:
        text = subprocess.run(["git", "-C", ROOT, "show",
                               "%s:%s" % (base, PLAYER_REL)],
                              capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError) as e:
        check("pwm: the player at %s" % base, False, e)
        return
    with open(old_src, "wb") as f:
        f.write(text)
    mids = sorted(os.path.join(SOUNDS, n) for n in os.listdir(SOUNDS)
                  if n.endswith(".mid"))
    cases = [["tone", "1000", "200"], ["tone", "440", "50", "--volume", "30"],
             ["tone", "880", "100", "--volume", "0"],
             ["tone", "5", "100"], ["tone", "25000", "100"],
             ["tone", "1000", "20000"], ["stop"]]
    cases += [["play", m] for m in mids]
    if mids:
        cases.append(["play", mids[0], "--volume", "40", "--track", "0"])
    for argv in cases:
        # import time is shared: each module gets its own clock in turn
        new = load(PLAYER, "ad5x_sound_new")
        got = pwm_writes(new, os.path.join(tmp, "n"), argv)
        old = load(old_src, "ad5x_sound_old")
        want = pwm_writes(old, os.path.join(tmp, "o"), argv)
        check("pwm: %s writes as before (%d writes)"
              % (" ".join(os.path.basename(a) for a in argv), len(want[0])),
              got == want and len(want[0]) > 0 or (argv == ["stop"]
                                                  and got == want),
              "new %r\nold %r" % (got[0][:6], want[0][:6]))
    sys.modules.pop("ad5x_sound_new", None)
    sys.modules.pop("ad5x_sound_old", None)


def test_speaker(tmp):
    mod = load(PLAYER, "ad5x_sound_sel")
    conf = os.path.join(tmp, "sel.conf")
    mod.CONF = conf
    os.environ.pop("AD5X_SOUND_PWM", None)

    def pick(text, env=None):
        if text is None:
            if os.path.exists(conf):
                os.unlink(conf)
        else:
            with open(conf, "w") as f:
                f.write(text)
        if env:
            os.environ["AD5X_SOUND_PWM"] = env
        try:
            return mod.speaker(50)
        except SystemExit as e:
            return "exit: %s" % e.code
        finally:
            os.environ.pop("AD5X_SOUND_PWM", None)

    s = pick("PWM=pwmchip0/pwm13\n")
    check("speaker: PWM= is the PWM channel under /sys/class/pwm",
          isinstance(s, mod.Pwm) and s.path == "/sys/class/pwm/pwmchip0/pwm13")
    s = pick("ALSA=default\n")
    check("speaker: ALSA= is the card", isinstance(s, mod.Alsa)
          and s.device == "default" and s.level == int(.5 * 16383))
    s = pick("ALSA=default\nPWM=pwmchip0/pwm13\n")
    check("speaker: PWM= wins over ALSA=", isinstance(s, mod.Pwm))
    s = pick("ALSA=default\n", env="/x/pwm1")
    check("speaker: AD5X_SOUND_PWM wins", isinstance(s, mod.Pwm)
          and s.path == "/x/pwm1")
    s = pick(None)
    check("speaker: no conf file, no speaker",
          isinstance(s, str) and "no speaker" in s, s)
    s = pick("ALSA=\n")
    check("speaker: an empty ALSA=, no speaker",
          isinstance(s, str) and "no speaker" in s, s)


def samples(data):
    return struct.unpack("<%dh" % (len(data) // 2), data)


def test_pcm():
    mod = load(PLAYER, "ad5x_sound_pcm")
    rate = mod.RATE
    data = b"".join(mod.pcm([(0., 1., 1000.)], 1000))
    s = samples(data)
    check("pcm: a 1 s tone is 48000 samples", len(s) == rate, len(s))
    flips = sum(1 for a, b in zip(s, s[1:]) if a != b)
    check("pcm: 1000 Hz is 2000 edges a second", abs(flips - 1999) <= 1,
          flips)
    check("pcm: the level is +-1000", set(s) == {1000, -1000}, set(s))
    data = b"".join(mod.pcm([(.5, .25, 440.), (1., .1, 880.)], 500))
    s = samples(data)
    check("pcm: silence before and between the notes, none after",
          len(s) == int(1.1 * rate) and not any(s[:rate // 2])
          and any(s[rate // 2:rate // 2 + 100])
          and not any(s[int(.75 * rate):rate]) and any(s[rate:]), len(s))
    data = b"".join(mod.pcm([(0., .2, 440.)], 0))
    check("pcm: level 0 is silence of the same length",
          len(data) == 2 * int(.2 * rate) and not any(data))
    data = b"".join(mod.pcm([(0., .1, 10.), (.1, .1, 30000.)], 1000))
    check("pcm: outside 20 Hz-20 kHz is silence",
          len(data) == 2 * int(.2 * rate) and not any(data))
    data = b"".join(mod.pcm([(0., .1, 440.), (mod.MAX_SECONDS + 1, 1., 440.)],
                            1000))
    check("pcm: nothing after MAX_SECONDS", len(data) == 2 * int(.1 * rate))
    a = mod.Alsa("default", 100)
    check("alsa: volume 100 is half of full scale", a.level == 16383)
    check("alsa: volume 0 is level 0", mod.Alsa("default", 0).level == 0)


def test_aplay(tmp):
    mod = load(PLAYER, "ad5x_sound_aplay")
    fake = os.path.join(tmp, "aplay")
    out = os.path.join(tmp, "aplay.out")
    with open(fake, "w") as f:
        f.write("#!/bin/sh\nprintf '%%s\\n' \"$@\" > %s.args\ncat > %s\n"
                % (out, out))
    os.chmod(fake, 0o755)
    mod.APLAY = fake
    conf = os.path.join(tmp, "aplay.conf")
    with open(conf, "w") as f:
        f.write("ALSA=default\n")
    mod.CONF = conf
    mod.PIDFILE = os.path.join(tmp, "aplay.pid")
    mod.main(["ad5x-sound", "tone", "1000", "250", "--volume", "50"])
    with open(out + ".args") as f:
        args = f.read().split()
    with open(out, "rb") as f:
        data = f.read()
    check("aplay: raw S16_LE mono 48 kHz to the conf's PCM from stdin",
          args == ["-q", "-D", "default", "-t", "raw", "-f", "S16_LE", "-c",
                   "1", "-r", "48000", "-B", "100000", "-"], args)
    s = samples(data)
    check("aplay: 250 ms of the tone at volume 50",
          len(s) == 12000 and set(s) == {8191, -8191}, (len(s), set(s)))
    check("aplay: the pid file is gone after", not os.path.exists(mod.PIDFILE))
    midi = sorted(n for n in os.listdir(SOUNDS) if n.endswith(".mid"))[0]
    mod.main(["ad5x-sound", "play", os.path.join(SOUNDS, midi)])
    events = mod.melody(*mod.parse_midi(open(os.path.join(SOUNDS, midi),
                                             "rb").read()))
    want = int(round((events[-1][0] + events[-1][1]) * mod.RATE))
    with open(out, "rb") as f:
        n = len(f.read()) // 2
    check("aplay: %s is as long as its melody (%d samples)" % (midi, want),
          n == want, n)
    # Stopped (Klipper's SOUND_STOP, a new sound): aplay goes at once, not
    # after what it holds. This aplay never reads, so the player blocks.
    with open(fake, "w") as f:
        f.write("#!/bin/sh\necho $$ > %s.pid\nexec sleep 30\n" % out)
    # a copy of the player with the test's paths
    copy = os.path.join(tmp, "ad5x-sound.copy")
    with open(PLAYER) as f:
        text = f.read()
    text = text.replace('CONF = "/run/ad5x-sound.conf"', 'CONF = %r' % conf)
    text = text.replace('PIDFILE = "/run/ad5x-sound/player.pid"',
                        'PIDFILE = %r' % mod.PIDFILE)
    text = text.replace('APLAY = "/usr/bin/aplay"', 'APLAY = %r' % fake)
    with open(copy, "w") as f:
        f.write(text)
    if os.path.exists(out + ".pid"):
        os.unlink(out + ".pid")
    p = subprocess.Popen([sys.executable, copy, "tone", "440", "10000"])
    for _ in range(100):
        if os.path.exists(out + ".pid") and os.path.getsize(out + ".pid"):
            break
        time.sleep(.05)
    time.sleep(.3)
    with open(out + ".pid") as f:
        apid = int(f.read())
    t0 = time.monotonic()
    p.send_signal(signal.SIGTERM)
    try:
        rc = p.wait(5)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = "hung"
    took = time.monotonic() - t0
    try:
        os.kill(apid, 0)
        alive = True
    except OSError:
        alive = False
    check("aplay: SIGTERM ends the player and aplay at once",
          rc == 0 and not alive and took < 2, (rc, alive, took))


# --- S35kiln-sound ---------------------------------------------------

STUBS = "chgrp chmod chown mkdir rm cat kill".split()


def run_script(tmp, codename, card=True, aplay=True, action="start"):
    w = os.path.join(tmp, "s35")
    shutil.rmtree(w, ignore_errors=True)
    stubs, snd, run, lib = (os.path.join(w, d)
                            for d in ("stubs", "snd", "run", "lib"))
    for d in (stubs, snd, run, lib):
        os.makedirs(d)
    shutil.copy(os.path.join(LIB, "printer.sh"), lib)
    log = os.path.join(w, "calls")
    for n in STUBS:
        p = os.path.join(stubs, n)
        real = shutil.which(n) or ""
        with open(p, "w") as f:
            # rm, mkdir: the real ones, inside the test's folder only
            if n in ("rm", "mkdir"):
                f.write('#!/bin/sh\necho "%s $*" >> %s\nexec %s "$@"\n'
                        % (n, log, real))
            else:
                f.write('#!/bin/sh\necho "%s $*" >> %s\n' % (n, log))
        os.chmod(p, 0o755)
    if card:
        for n in ("pcmC0D0p", "controlC0", "timer"):
            os.symlink("/dev/null", os.path.join(snd, n))
    fake_aplay = os.path.join(w, "aplay")
    if aplay:
        with open(fake_aplay, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(fake_aplay, 0o755)
    rel = os.path.join(w, "os-release")
    with open(rel, "w") as f:
        f.write("VERSION_CODENAME=%s\n" % codename)
    env = {"PATH": stubs, "AD5X_LIB": lib, "KILN_OS_RELEASE": rel,
           "KILN_SND": snd, "KILN_RUN": run, "KILN_APLAY": fake_aplay}
    p = subprocess.run(["/bin/sh", SCRIPT, action], env=env,
                       capture_output=True, text=True, check=False)
    calls = open(log).read().splitlines() if os.path.exists(log) else []
    conf = os.path.join(run, "ad5x-sound.conf")
    conf = open(conf).read() if os.path.exists(conf) else None
    calls = [c.replace(w, "W") for c in calls]
    return p.returncode, p.stdout, calls, conf


def test_script(tmp):
    for codename in ("AD5X", ""):
        for action in ("start", "stop"):
            rc, out, calls, conf = run_script(tmp, codename, action=action)
            check("S35kiln-sound: %s on os-release %r: nothing"
                  % (action, codename),
                  rc == 0 and out == "" and calls == [] and conf is None,
                  (rc, out, calls, conf))
    for codename in ("Creator5", "Creator5Pro"):
        rc, out, calls, conf = run_script(tmp, codename)
        groups = [c for c in calls if c.startswith("chgrp")]
        check("S35kiln-sound: %s: ALSA=default" % codename,
              rc == 0 and conf == "ALSA=default\n", (rc, out, conf))
        check("S35kiln-sound: %s: the card's nodes to group klipper"
              % codename,
              groups == ["chgrp klipper W/snd/%s" % n for n in
                         ("pcmC0D0p", "controlC0", "timer")]
              and "chown klipper:klipper W/run/ad5x-sound" in calls, calls)
    rc, out, calls, conf = run_script(tmp, "Creator5", card=False)
    check("S35kiln-sound: no card: no conf file, one line",
          rc == 0 and conf is None and "no sound card" in out
          and not [c for c in calls if c.startswith(("chgrp", "chown"))],
          (rc, out, calls))
    rc, out, calls, conf = run_script(tmp, "Creator5", aplay=False)
    check("S35kiln-sound: no aplay: no conf file, one line",
          rc == 0 and conf is None and "no " in out and "aplay" in out,
          (rc, out, calls))
    rc, out, calls, conf = run_script(tmp, "Creator5", action="stop")
    check("S35kiln-sound: stop without a player: nothing",
          rc == 0 and out == "" and calls == [], (rc, out, calls))
    text = open(SCRIPT).read()
    check("S35kiln-sound: rm only in the ${VAR:?} form",
          all("${" in line and ":?}" in line
              for line in text.splitlines() if line.strip().startswith("rm ")))


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "e558870"
    tmp = tempfile.mkdtemp(prefix="kiln-sound-")
    try:
        test_speaker(tmp)
        test_pcm()
        test_aplay(tmp)
        test_pwm_unchanged(tmp, base)
        test_script(tmp)
    finally:
        shutil.rmtree(tmp)
    print("%d failed" % fails if fails else "all passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
