#!/usr/bin/env python3
"""klippy_soak_report.py (tools/), the summary of a long idle Klipper run,
on made-up klippy.log files shaped like the ones from the Creator 5's
stage A runs: a clean run, each event that makes a run not clean,
retransmits and invalid bytes counted from the run's start, the report
starting at the last "Start printer", the MCU filter, temperature ranges,
and the exit statuses.

usage: python3 tools/test_klippy_soak_report.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "klippy_soak_report.py")
fails = 0


def check(name, cond, info=""):
    global fails
    print("%s %s" % ("ok  " if cond else "FAIL", name))
    if not cond and info:
        print("     " + str(info).replace("\n", "\n     "))
    fails += not cond


def stats(t, retr=9, inval=0, task=0.000001, freq=600002262, bed=24.1,
          eboard=False):
    s = ("Stats %.1f: gcodein=0  mcu: mcu_awake=0.000 mcu_task_avg=%.6f "
         "mcu_task_stddev=0.000001 bytes_write=1000 bytes_read=2000 "
         "bytes_retransmit=%d bytes_invalid=%d send_seq=100 receive_seq=100"
         " retransmit_seq=2 srtt=0.001 rttvar=0.000 rto=0.025 "
         "ready_bytes=0 upcoming_bytes=0 freq=%d" % (t, task, retr, inval,
                                                    freq))
    if eboard:
        s += (" eboard: mcu_awake=0.001 mcu_task_avg=0.000010 "
              "bytes_retransmit=0 bytes_invalid=0 freq=144000000")
    s += (" bed: temp=%.1f chamber: temp=24.2 sysload=0.20 cputime=10.0 "
          "memavail=200000 print_time=1.0 buffer_time=0.000 print_stall=0"
          % (bed,))
    return s


HEAD = ["Starting Klippy...", "Start printer at Wed Dec  9 08:57:09 2026"
        " (1796806629.7 1212.1)", "Configured MCU 'mcu' (1024 moves)"]
TMP = tempfile.mkdtemp(prefix="soak.")


def run(lines, *args):
    path = os.path.join(TMP, "klippy%d.log" % (len(os.listdir(TMP)),))
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    r = subprocess.run([sys.executable, TOOL, path] + list(args),
                       capture_output=True, text=True, check=False)
    return r.returncode, r.stdout + r.stderr


# A clean 24-hour run: 86400 samples is slow to write; every 60 s is enough
clean = HEAD + [stats(1300. + 60 * i, freq=600002262 + (i % 5),
                      bed=24.0 + (i % 3) * .1) for i in range(1441)]
rc, out = run(clean)
check("clean run: exit 0, CLEAN", rc == 0 and out.strip().endswith("CLEAN"),
      out)
check("clean run: 24 h, samples, no retransmits",
      "mcu: 24.00 h, 1441 samples; retransmitted 0 bytes, 0 invalid" in out,
      out)
check("clean run: freq range in ppm", "freq 600002262 -> 600002262" in out
      and "(range 0.0 ppm)" in out, out)
check("clean run: temperature ranges", "bed: 24.0 to 24.2 C" in out and
      "chamber: 24.2 to 24.2 C" in out, out)

for label, extra, why in (
        ("Timer too close", ["MCU 'mcu' shutdown: Timer too close",
                             "Transition to shutdown state: MCU shutdown"],
         "timer_too_close: 1"),
        ("lost communication", ["Lost communication with MCU 'mcu'",
                                "Transition to shutdown state: Lost "
                                "communication with MCU 'mcu'"],
         "lost_communication: 1"),
        ("a board restart", ["creator5_restart_check: MCU 'mcu' restarted: "
                             "no longer configured"], "restarted: 1"),
        ("any shutdown", ["Transition to shutdown state: ADC out of range"],
         "shutdown: 1")):
    rc, out = run(clean[:500] + extra + clean[500:])
    check("not clean: " + label, rc == 1 and "NOT CLEAN" in out and why in
          out, out)
rc, out = run(clean[:500] + ["Resetting prediction variance 1274.454: "
                             "freq=600002112 diff=-1659647982"] + clean[500:])
check("a clock reset is reported but alone isn't a failure",
      rc == 0 and "clock_reset: 1, first: Resetting prediction" in out, out)

retr = HEAD + [stats(1300. + i, retr=9 + (i >= 50) * 40) for i in range(100)]
rc, out = run(retr)
check("retransmits counted from the run's start (40, not 49)", rc == 1 and
      "retransmitted 40 bytes" in out and "mcu retransmitted 40 bytes" in
      out, out)
rc, out = run(retr, "--max-retransmit", "100")
check("--max-retransmit allows some", rc == 0, out)
rc, out = run(HEAD + [stats(1300. + i, inval=3 * (i >= 10))
                      for i in range(20)])
check("invalid bytes: not clean", rc == 1 and "mcu: 3 invalid bytes" in out,
      out)
rc, out = run(HEAD + [stats(1300. + i, task=0.002 if i == 5 else 0.000001)
                      for i in range(20)], "--max-task", "0.001")
check("--max-task: a task-time spike is not clean",
      rc == 1 and "mcu_task_avg up to 0.002000 s" in out, out)

# Only the part after the last start counts
before = HEAD + [stats(1000. + i) for i in range(5)] + [
    "Transition to shutdown state: Lost communication with MCU 'mcu'",
    "Restarting printer"]
rc, out = run(before + HEAD[1:] + [stats(2000. + i) for i in range(10)])
check("a FIRMWARE_RESTART starts the report again", rc == 0 and
      "10 samples" in out, out)

rc, out = run(HEAD + [stats(1300. + i, eboard=True) for i in range(10)])
check("every MCU in the Stats lines", "mcu: " in out and "eboard: " in out,
      out)
rc, out = run(HEAD + [stats(1300. + i, eboard=True) for i in range(10)],
              "--mcu", "eboard")
check("--mcu: only that one", "eboard: " in out and "\nmcu: " not in
      "\n" + out, out)

rc, out = run(HEAD + ["no stats here"])
check("no Stats lines: exit 2", rc == 2 and "no Stats lines" in out, out)
r = subprocess.run([sys.executable, TOOL, os.path.join(TMP, "none.log")],
                   capture_output=True, text=True, check=False)
check("missing log: exit 2", r.returncode == 2, r.stderr)

print("%s: %d failed" % (os.path.basename(__file__), fails))
sys.exit(1 if fails else 0)
