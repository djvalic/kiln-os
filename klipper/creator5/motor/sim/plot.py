# SPDX-License-Identifier: GPL-3.0-or-later
"""Plot the CSVs simplefoc_sim writes (docs/creator5/simplefoc.md).

usage: python3 plot.py <csv dir> [png dir]   (needs numpy and matplotlib)
"""
import csv
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"


def load(d, name):
    with open(os.path.join(d, name + ".csv")) as f:
        rows = list(csv.DictReader(f))
    return {k: [float(r[k]) for r in rows] for k in rows[0]}


def style(ax, ylabel):
    ax.set_ylabel(ylabel)
    ax.grid(True, color="#dddddd", linewidth=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def main():
    src = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else src

    c = load(src, "current_step_bw1000")
    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(c["t"], c["iq_ref"], color=ORANGE, lw=2, label="iq target")
    ax.plot(c["t"], c["iq"], color=BLUE, lw=2, label="iq (model)")
    ax.plot(c["t"], c["id"], color=AQUA, lw=2, label="id (model)")
    style(ax, "A")
    ax.set_xlabel("s")
    ax.set_title("Current steps, rotor held, 1 kHz current loop")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "current_step.png"), dpi=120)

    for move in ("fast", "medium"):
        fig, axes = plt.subplots(3, 1, figsize=(8, 8), sharex=True)
        for mode, col in (("interp_ff", BLUE), ("openloop", ORANGE),
                          ("staircase", YELLOW)):
            f = load(src, f"follow_{move}_{mode}")
            axes[0].plot(f["t"], f["err_um"], color=col, lw=1.5, label=mode)
        axes[0].set_ylim(-400, 400)
        style(axes[0], "position error, um")
        axes[0].legend(frameon=False, ncol=3)
        axes[0].set_title(f"Step following, {move} move (staircase clipped)")
        f = load(src, f"follow_{move}_interp_ff")
        axes[1].plot(f["t"], f["iq_ref"], color=ORANGE, lw=1.5,
                     label="iq target")
        axes[1].plot(f["t"], f["iq"], color=BLUE, lw=1.5, label="iq (model)")
        axes[1].plot(f["t"], f["id"], color=AQUA, lw=1.5, label="id (model)")
        style(axes[1], "A (interp_ff)")
        axes[1].legend(frameon=False, ncol=3)
        axes[2].plot(f["t"], f["obs_kv_err_deg"], color=ORANGE, lw=1,
                     label="flux from KV")
        axes[2].plot(f["t"], f["obs_psi_err_deg"], color=BLUE, lw=1,
                     label="flux set")
        ax2 = axes[2]
        style(ax2, "observer error, el. deg")
        ax2.set_ylim(-180, 180)
        ax2.legend(frameon=False, ncol=2)
        ax2.set_xlabel("s")
        fig.tight_layout()
        fig.savefig(os.path.join(out, f"follow_{move}.png"), dpi=120)

    fig, axes = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    for name, col, lab in (("observer_handover_psi", BLUE, "flux set"),
                           ("observer_handover_kv", ORANGE, "flux from KV")):
        o = load(src, name)
        axes[0].plot(o["t"], o["speed_revs"], color=col, lw=1.5, label=lab)
        axes[1].plot(o["t"], o["obs_err_deg"], color=col, lw=1, label=lab)
    axes[0].plot(o["t"], o["target_revs"], color="#888888", lw=1.5, ls="--",
                 label="target")
    style(axes[0], "speed, rev/s")
    axes[0].legend(frameon=False, ncol=3)
    axes[0].set_title("MXLEMMING observer in the loop after hand-over at 0.6 s")
    style(axes[1], "angle error, el. deg")
    axes[1].set_xlabel("s")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "observer_handover.png"), dpi=120)


if __name__ == "__main__":
    main()
