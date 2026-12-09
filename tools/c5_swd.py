#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Host side of the Creator 5 main board SWD probe (tools/c5_swd_probe).

usage: c5_swd.py [--probe URL] [--elf ELF] COMMAND [ARGS]

The probe is an ESPHome XIAO ESP32-C6 wired to the main board's SWD pins
(docs/creator5/swd-probe.md). Login: C5_SWD_USER / C5_SWD_PASSWORD from
the environment. The ELF (klipper.elf of the build on the board) turns
addresses into symbols.

Commands:
  info                    link check: IDCODE, CPUID, halted?, AP IDRs
  status                  the watcher's state and its last snapshot
  arm [--ms N] [--addr A --mask M] [--eq VALUE]
                          watch a word; default: SysTick VAL unchanged
                          for 40 ms (Klipper's timer system stopped). On
                          the trigger the probe turns the motor outputs
                          off, halts the core and keeps a snapshot.
  disarm
  halt                    the same safe halt, now
  report                  decode the last snapshot (halted core): core
                          registers, exception frames on the stack,
                          Klipper's timer list, the DTCM diagnostics
  read ADDR|SYMBOL [N]    N words
  write ADDR VALUE
  pcsample [N]            PC samples of the running core, by function
  reset                   release the halt and reset the board
Exit status: 0 done, 1 the probe reported an error, 2 usage.
"""
import argparse
import base64
import bisect
import collections
import json
import os
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request

DTCM_OVERRUN = 0x20000100  # stepglue_overrun_rec {why, value, took_max}
DTCM_CONTROL = 0x20000180  # CONTROL_DIAG {steps, gap_max, gap_at, last}
OVERRUN_WHY = {0: "none", 1: "control silent", 2: "step too long",
               3: "late sample"}
EXC_RETURNS = {0xFFFFFFE1, 0xFFFFFFE9, 0xFFFFFFED, 0xFFFFFFF1,
               0xFFFFFFF9, 0xFFFFFFFD}


# ---- ELF symbols --------------------------------------------------------
class Symbols:
    """Function and object symbols of a 32-bit little-endian ELF."""

    def __init__(self, path=None):
        self.by_name = {}
        self.funcs = []   # sorted (addr, size, name), Thumb bit cleared
        if path:
            self._load(path)
        self._starts = [f[0] for f in self.funcs]

    def _load(self, path):
        with open(path, "rb") as f:
            data = f.read()
        if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
            raise ValueError("%s: not a 32-bit little-endian ELF" % path)
        shoff, = struct.unpack_from("<I", data, 0x20)
        shentsize, shnum = struct.unpack_from("<HH", data, 0x2E)
        secs = [struct.unpack_from("<IIIIIIIIII", data, shoff + i * shentsize)
                for i in range(shnum)]
        for sec in secs:
            if sec[1] != 2:  # SHT_SYMTAB
                continue
            strtab = secs[sec[6]]
            for off in range(sec[4], sec[4] + sec[5], 16):
                name_off, value, size, info, _o, shndx = struct.unpack_from(
                    "<IIIBBH", data, off)
                kind = info & 0xF
                if kind not in (0, 1, 2) or shndx == 0:  # NOTYPE, OBJECT, FUNC
                    continue
                end = data.index(b"\0", strtab[4] + name_off)
                name = data[strtab[4] + name_off:end].decode()
                if not name or name.startswith("$"):  # mapping symbols
                    continue
                if kind == 2:
                    value &= ~1
                    self.funcs.append((value, size, name))
                self.by_name.setdefault(name, (value, size))
                # LTO renames file-local symbols: SchedStatus.lto_priv.0
                if ".lto_priv." in name:
                    self.by_name.setdefault(name.split(".lto_priv.")[0],
                                            (value, size))
        self.funcs.sort()

    def lookup(self, addr):
        """'func+0x12' for an address inside a known function, else None."""
        addr &= ~1
        i = bisect.bisect_right(self._starts, addr) - 1
        if i < 0:
            return None
        start, size, name = self.funcs[i]
        if addr >= start + max(size, 2):
            return None
        return "%s+0x%x" % (name, addr - start)

    def fmt(self, addr):
        s = self.lookup(addr)
        return "0x%08x %s" % (addr, s) if s else "0x%08x" % addr

    def address(self, text):
        try:
            return int(text, 0)
        except ValueError:
            if text not in self.by_name:
                raise SystemExit(
                    "unknown symbol %s (is --elf right?)" % text) from None
            return self.by_name[text][0]


# ---- probe link ---------------------------------------------------------
class Probe:
    def __init__(self, url, user, password):
        self.url = url.rstrip("/")
        self.auth = None
        if user:
            token = base64.b64encode(("%s:%s" % (user, password)).encode())
            self.auth = "Basic " + token.decode()

    def call(self, path, post=False, **params):
        q = urllib.parse.urlencode({k: v for k, v in params.items()
                                    if v is not None})
        req = urllib.request.Request(
            "%s/c5/%s%s" % (self.url, path, "?" + q if q else ""),
            data=b"" if post else None, method="POST" if post else "GET")
        if self.auth:
            req.add_header("Authorization", self.auth)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            raise SystemExit("probe: HTTP %d %s" % (e.code, body)) from None
        except (urllib.error.URLError, OSError) as e:
            raise SystemExit("probe %s: %s" % (self.url, e)) from None

    def words(self, addr, n):
        out = []
        while n > 0:
            k = min(n, 256)
            r = self.call("read", addr="0x%x" % addr, n=k)
            out += [int(w, 16) for w in r["words"]]
            addr += 4 * k
            n -= k
        return out


class MemCache:
    """Word reads through the probe, in 256 byte blocks, cached."""

    def __init__(self, probe):
        self.probe = probe
        self.blocks = {}

    def word(self, addr):
        base = addr & ~0xFF
        if base not in self.blocks:
            self.blocks[base] = self.probe.words(base, 64)
        return self.blocks[base][(addr - base) >> 2]


# ---- decoding (pure: tested in test_c5_swd.py) --------------------------
def hexes(d):
    return {k: int(v, 16) for k, v in d.items()}


def exception_frames(sp, stack_words, max_frames=4):
    """Hardware exception frames above sp: each EXC_RETURN pushed by a
    handler's prologue sits right below the frame it returns through.
    stack_words: the words from sp upward. Returns (addr, frame dict)."""
    frames = []
    names = ("r0", "r1", "r2", "r3", "r12", "lr", "pc", "xpsr")
    for i, w in enumerate(stack_words):
        if w not in EXC_RETURNS or w & 4:  # thread mode on PSP: not ours
            continue
        if i + 1 + 8 > len(stack_words):
            break
        regs = dict(zip(names, stack_words[i + 1:i + 9]))
        if regs["xpsr"] & (1 << 24) == 0:  # T bit must be set
            continue
        regs["exc_return"] = w
        regs["fp_frame"] = not (w & 0x10)
        frames.append((sp + 4 * (i + 1), regs))
        if len(frames) >= max_frames:
            break
    return frames


def walk_timers(read_word, head, now, limit=64):
    """Klipper's timer list from head: (addr, func, waketime, ticks from
    now). Stops at NULL, a loop, or limit."""
    out, seen, t = [], set(), head
    while t and t not in seen and len(out) < limit:
        seen.add(t)
        nxt, func, wake = read_word(t), read_word(t + 4), read_word(t + 8)
        diff = (wake - now + 2**31) % 2**32 - 2**31
        out.append((t, func, wake, diff))
        t = nxt
    return out, (t in seen and t != 0)


def ipsr_name(ipsr):
    fixed = {0: "thread", 2: "NMI", 3: "HardFault", 4: "MemManage",
             5: "BusFault", 6: "UsageFault", 11: "SVCall", 12: "DebugMon",
             14: "PendSV", 15: "SysTick"}
    return fixed.get(ipsr, "IRQ%d" % (ipsr - 16))


# ---- commands -----------------------------------------------------------
def report(probe, syms, snap, out=sys.stdout):
    regs, words = hexes(snap["regs"]), hexes(snap["words"])
    def p(*a):
        print(*a, file=out)
    ipsr = regs["xpsr"] & 0x1FF
    special = regs["special"]
    p("halted in %s, PRIMASK %d, BASEPRI 0x%02x" % (
        ipsr_name(ipsr), special & 1, (special >> 8) & 0xFF))
    p("  pc  %s" % syms.fmt(regs["pc"]))
    p("  lr  %s" % syms.fmt(regs["lr"]))
    p("  sp  0x%08x  msp 0x%08x  psp 0x%08x" % (
        regs["sp"], regs["msp"], regs["psp"]))
    p("  " + " ".join("r%d=%08x" % (i, regs["r%d" % i]) for i in range(13)))
    for k in ("icsr", "shcsr", "cfsr", "hfsr", "syst_ctrl", "syst_load",
              "syst_val", "nvic_iabr0", "nvic_iabr1", "nvic_iabr2",
              "nvic_ispr0", "nvic_ispr1", "nvic_ispr2", "rcu_rstsck"):
        p("  %-11s 0x%08x" % (k, words[k]))
    p("control step: steps %d, longest gap %d at %d, last %d" % (
        words["ctl_steps"], words["ctl_gap_max"], words["ctl_gap_at"],
        words["ctl_last"]))
    p("overrun record: %s, value %d, longest step %d" % (
        OVERRUN_WHY.get(words["overrun_why"], words["overrun_why"]),
        words["overrun_value"], words["overrun_took_max"]))

    mem = MemCache(probe)
    sp = regs["sp"]
    top = syms.by_name.get("_stack_end", (sp + 1024, 0))[0]
    n = max(0, min((top - sp) // 4, 1024))
    stack = probe.words(sp, n) if n else []
    p("stack: %d words from sp to %s" % (
        n, "_stack_end" if "_stack_end" in syms.by_name else "sp+1 KiB"))
    frames = exception_frames(sp, stack)
    if regs["lr"] in EXC_RETURNS and not regs["lr"] & 4:
        # A handler that has not pushed LR yet: its frame is at sp if
        # it pushed nothing else either
        frames = exception_frames(sp - 4, [regs["lr"]] + stack[:8]) + frames
    for addr, f in frames:
        p("  exception frame at 0x%08x (EXC_RETURN 0x%08x%s)" % (
            addr, f["exc_return"], ", FP" if f["fp_frame"] else ""))
        p("    interrupted pc %s" % syms.fmt(f["pc"]))
        p("    interrupted lr %s" % syms.fmt(f["lr"]))
        p("    in %s" % ipsr_name(f["xpsr"] & 0x1FF))
    code = [(sp + 4 * i, w) for i, w in enumerate(stack)
            if syms.lookup(w) and w & 1]
    if code:
        p("  code addresses on the stack (return addresses, maybe):")
        for addr, w in code[:40]:
            p("    0x%08x: %s" % (addr, syms.fmt(w)))

    if "SchedStatus" in syms.by_name:
        ss = syms.by_name["SchedStatus"][0]
        head, last = mem.word(ss), mem.word(ss + 4)
        flags = mem.word(ss + 8)
        p("SchedStatus: timer_list 0x%08x last_insert 0x%08x "
          "tasks_status %d tasks_busy %d shutdown %d" % (
              head, last, flags & 0xFF, (flags >> 8) & 0xFF,
              (flags >> 16) & 0xFF))
        timers, looped = walk_timers(mem.word, head, words["dwt_cyccnt"])
        for t, func, wake, diff in timers:
            p("  timer 0x%08x %-40s wake 0x%08x (%+d ticks)" % (
                t, syms.lookup(func) or "0x%08x" % func, wake, diff))
        if looped:
            p("  (the list loops)")
    else:
        p("no SchedStatus symbol: pass --elf")


def pcsample(probe, syms, n, out=sys.stdout):
    r = probe.call("pcsample", n=n)
    pcs = [int(v, 16) for v in r["pc"]]
    count = collections.Counter(
        (syms.lookup(pc) or "0x%08x" % pc).split("+")[0] for pc in pcs)
    for name, k in count.most_common():
        print("%5d  %s" % (k, name), file=out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--probe", default=os.environ.get(
        "C5_SWD_PROBE", "http://c5-swd-probe.local"))
    ap.add_argument("--elf")
    ap.add_argument("command")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--ms", type=int)
    ap.add_argument("--addr")
    ap.add_argument("--mask")
    ap.add_argument("--eq")
    a = ap.parse_args(argv)
    syms = Symbols(a.elf)
    probe = Probe(a.probe, os.environ.get("C5_SWD_USER"),
                  os.environ.get("C5_SWD_PASSWORD", ""))
    cmd = a.command
    if cmd in ("info", "status", "disarm", "halt", "reset"):
        r = probe.call(cmd, post=cmd in ("disarm", "halt", "reset"))
        print(json.dumps(r, indent=1))
        return 0 if r.get("ok", True) and "error" not in r else 1
    if cmd == "arm":
        addr = "0x%x" % syms.address(a.addr) if a.addr else None
        r = probe.call("arm", post=True, addr=addr, mask=a.mask, ms=a.ms,
                       mode="eq" if a.eq is not None else None, value=a.eq)
        print(json.dumps(r))
        return 0
    if cmd == "report":
        r = probe.call("status")
        if not r.get("snapshot"):
            print("no snapshot yet (state: %s)" % r.get("state"))
            return 1
        print("state:", r["state"])
        report(probe, syms, r["snapshot"])
        return 0
    if cmd == "read" and a.args:
        addr = syms.address(a.args[0])
        n = int(a.args[1], 0) if len(a.args) > 1 else 1
        for i, w in enumerate(probe.words(addr, n)):
            print("0x%08x: 0x%08x" % (addr + 4 * i, w))
        return 0
    if cmd == "write" and len(a.args) == 2:
        r = probe.call("write", post=True, addr="0x%x" % syms.address(
            a.args[0]), value=a.args[1])
        print(json.dumps(r))
        return 0
    if cmd == "pcsample":
        pcsample(probe, syms, int(a.args[0]) if a.args else 256)
        return 0
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
