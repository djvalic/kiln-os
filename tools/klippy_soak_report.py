#!/usr/bin/env python3
"""A long idle Klipper run, summed up from klippy.log: whether each MCU kept
its connection and timing (docs/creator5/mainboard-firmware.md, stage A
exit criteria: "a 24-hour idle connection with no 'Timer too close' and no
lost messages").

usage: klippy_soak_report.py KLIPPY_LOG [--mcu NAME ...]
       [--max-retransmit BYTES] [--max-task SECONDS]

Reads the log's once-a-second Stats lines and its events, and prints per
MCU:
  - the time covered and the number of samples;
  - bytes retransmitted and invalid bytes received (their growth over the
    run; Klipper's counters only grow);
  - the MCU's task time (mcu_task_avg, its largest value);
  - its clock frequency as the host estimates it (first, last, range, in
    ppm of the first);
and for the whole log: every shutdown, "Timer too close", "Lost
communication", "restarted" (creator5_restart_check) and "Resetting
prediction variance" line, each counted, with the first one shown; and
the range of every temperature_sensor/heater reading.

Exit status: 0 when the run is clean, 1 when it isn't (any of: a
shutdown, Timer too close, lost communication, a restart, retransmitted
bytes over --max-retransmit (default 0) or invalid bytes for any MCU,
mcu_task_avg over --max-task), 2 on usage errors or an empty log.
Klipper's restarts (FIRMWARE_RESTART, RESTART) start the counters again;
the report covers the log from its last "Start printer" line.

Copyright (C) 2026  Kiln OS contributors

This file may be distributed under the terms of the GNU GPLv3 license.
"""
import argparse
import re
import sys

EVENTS = (
    ("shutdown", re.compile(r"Transition to shutdown state: (.*)")),
    ("timer_too_close", re.compile(r"Timer too close")),
    ("lost_communication", re.compile(r"Lost communication with MCU")),
    ("restarted", re.compile(r"MCU '[^']+' restarted")),
    ("clock_reset", re.compile(r"Resetting prediction variance")),
)
BAD_EVENTS = ("shutdown", "timer_too_close", "lost_communication",
              "restarted")
START = re.compile(r"^Start printer at ")
STATS = re.compile(r"^(?:INFO:root:)?Stats ([0-9.]+): (.*)$")


def parse_stats(rest):
    """'gcodein=0 mcu: a=1 b=2 bed: temp=24.1' -> {'': {...}, 'mcu': {...},
    'bed': {...}}"""
    groups, cur = {'': {}}, ''
    for tok in rest.split():
        if tok.endswith(':') and '=' not in tok:
            cur = tok[:-1]
            groups.setdefault(cur, {})
        elif '=' in tok:
            k, v = tok.split('=', 1)
            try:
                groups[cur][k] = float(v)
            except ValueError:
                groups[cur][k] = v
    return groups


def read(path):
    with open(path, errors='replace') as f:
        lines = f.read().splitlines()
    start = 0
    for i, line in enumerate(lines):
        if START.search(line):
            start = i
    return lines[start:]


def summarize(lines, mcus=None):
    samples, events = [], {k: [] for k, _ in EVENTS}
    for line in lines:
        m = STATS.match(line)
        if m:
            samples.append((float(m.group(1)), parse_stats(m.group(2))))
            continue
        for key, rx in EVENTS:
            if rx.search(line):
                events[key].append(line.strip())
                # "Transition to shutdown state: Lost communication..."
                # repeats the line before it: one shutdown, not two events
                break
    mcu_names = set()
    temps = {}
    for _, g in samples:
        for name, kv in g.items():
            if 'freq' in kv and 'bytes_retransmit' in kv:
                mcu_names.add(name)
            elif 'temp' in kv and isinstance(kv['temp'], float):
                temps.setdefault(name, []).append(kv['temp'])
    if mcus:
        mcu_names &= set(mcus)
    per_mcu = {}
    for name in sorted(mcu_names):
        rows = [(t, g[name]) for t, g in samples if name in g]
        first, last = rows[0][1], rows[-1][1]
        freqs = [kv['freq'] for _, kv in rows if kv.get('freq')]
        tasks = [kv.get('mcu_task_avg', 0.) for _, kv in rows]
        f0 = freqs[0] if freqs else 0.
        per_mcu[name] = {
            'from': rows[0][0], 'to': rows[-1][0], 'samples': len(rows),
            'retransmit': last.get('bytes_retransmit', 0.)
            - first.get('bytes_retransmit', 0.),
            'invalid': last.get('bytes_invalid', 0.)
            - first.get('bytes_invalid', 0.),
            'task_max': max(tasks) if tasks else 0.,
            'freq_first': f0, 'freq_last': freqs[-1] if freqs else 0.,
            'freq_ppm': ((max(freqs) - min(freqs)) / f0 * 1e6) if f0 else 0.,
        }
    return {'samples': len(samples), 'events': events, 'mcus': per_mcu,
            'temps': {k: (min(v), max(v)) for k, v in sorted(temps.items())}}


def verdict(rep, max_retransmit, max_task):
    problems = []
    for key in BAD_EVENTS:
        if rep['events'][key]:
            problems.append("%s: %d" % (key, len(rep['events'][key])))
    for name, m in rep['mcus'].items():
        if m['retransmit'] > max_retransmit:
            problems.append("%s retransmitted %d bytes" % (
                name, m['retransmit']))
        if m['invalid']:
            problems.append("%s: %d invalid bytes" % (name, m['invalid']))
        if max_task is not None and m['task_max'] > max_task:
            problems.append("%s: mcu_task_avg up to %.6f s" % (
                name, m['task_max']))
    return problems


def report(rep, problems):
    out = []
    for name, m in rep['mcus'].items():
        hours = (m['to'] - m['from']) / 3600.
        out.append("%s: %.2f h, %d samples; retransmitted %d bytes, %d "
                   "invalid; mcu_task_avg max %.6f s; freq %d -> %d "
                   "(range %.1f ppm)" % (
                       name, hours, m['samples'], m['retransmit'],
                       m['invalid'], m['task_max'], m['freq_first'],
                       m['freq_last'], m['freq_ppm']))
    for key, _ in EVENTS:
        ev = rep['events'][key]
        if ev:
            out.append("%s: %d, first: %s" % (key, len(ev), ev[0][:160]))
    for name, (lo, hi) in rep['temps'].items():
        out.append("%s: %.1f to %.1f C" % (name, lo, hi))
    out.append("CLEAN" if not problems else
               "NOT CLEAN: " + "; ".join(problems))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("log")
    ap.add_argument("--mcu", action="append",
                    help="only this MCU (Stats name: mcu, eboard, ...)")
    ap.add_argument("--max-retransmit", type=int, default=0)
    ap.add_argument("--max-task", type=float, default=None)
    args = ap.parse_args(argv)
    try:
        lines = read(args.log)
    except OSError as e:
        print("error: %s" % (e,), file=sys.stderr)
        return 2
    rep = summarize(lines, args.mcu)
    if not rep['samples'] or not rep['mcus']:
        print("error: no Stats lines for an MCU in %s" % (args.log,),
              file=sys.stderr)
        return 2
    problems = verdict(rep, args.max_retransmit, args.max_task)
    print(report(rep, problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
