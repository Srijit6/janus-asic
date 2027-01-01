#!/usr/bin/env python3
"""Make all figures with data: docs/images/roles.svg, margin_uart.svg, margin_spi.svg. Needs matplotlib.

roles.svg comes from the model, and it runs here. The margin plots use docs/data/margin_*.csv, which test/sweep/run.py
measures on the RTL: `tools/plots.py --measure` does the measurement first. All data is simulated."""
import csv
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                     # noqa: E402
from matplotlib.patches import Patch, Rectangle     # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sw"))
from janus.asm import assemble                      # noqa: E402
from janus.model import A, B, REF, Bus, Engine, Fault   # noqa: E402

INK, SOFT, GRID, BLUE, GRAY, RED, YELLOW = "#191919", "#666666", "#e6e6e6", "#257de0", "#a9a9a9", "#d03b3b", "#f2a600"
plt.rcParams.update({"font.family": ["Liberation Sans", "DejaVu Sans"], "font.size": 10, "text.color": INK, "svg.hashsalt": "janus",
                     "axes.edgecolor": GRID, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT})


def save(fig, name):
    fig.savefig(ROOT / "docs" / "images" / f"{name}.svg", metadata={"Date": None}, facecolor="white")
    plt.close(fig)


def roles():
    p = assemble((ROOT / "programs" / "spi_cpha0.jan").read_text())
    names = sorted(p.lines, key=p.lines.get)

    def record(me, fault=None):
        es = {r: Engine(p.words, p.times, role=r, name=r, fault=fault if r == A else None) for r in (A, B, REF)}
        bus = Bus(list(es.values()))
        es[A].send(0x9C), es[A].send(0, 1), es[B].send(0x53), es[B].send(0xFF)
        lev, own = [], []
        for _ in range(740):
            drive = {pin: oe for pin, oe, v in es[me].outputs()}
            bus.step()
            lev.append(list(bus.levels)), own.append([bool(drive.get(i)) for i in range(4)])
        return lev, own, es
    # The saboteur sends the third rise of SCK in the loop 14 cycles early. The program permits 6 cycles.
    src = (ROOT / "programs" / "spi_cpha0.jan").read_text().splitlines()
    lead = [i for i, s in enumerate(p.src) if s and "SCK lead" in src[s - 1]]
    fault = Fault("shift", lead[1], 2, -14)
    panels = [("Role A: the controller", A, None), ("Role B: the device", B, None),
              ("Referee: checks both sides, drives nothing", REF, None),
              ("Saboteur: role A with one early edge", A, fault)]
    fig, axes = plt.subplots(4, 1, figsize=(10, 9.2), sharex=True)
    for ax, (title, me, flt) in zip(axes, panels):
        lev, own, es = record(me, flt)
        for i, n in enumerate(names):
            y0, x = (3 - i) * 1.5, range(len(lev))
            for mine, col, w in ((False, GRAY, 1.3), (True, BLUE, 2)):
                ys = [y0 + lev[t][i] if own[t][i] == mine else float("nan") for t in x]
                ax.step([t / 60 for t in x], ys, color=col, lw=w, where="post")
            ax.text(-0.15, y0 + 0.5, n, ha="right", va="center", color=SOFT)
        if flt:
            (pc, line, cause, err), = es[B].log[:1]
            assert es[REF].log == es[B].log and cause == "EARLY"
            good, _, _ = record(me)
            t = next(t for t in range(len(lev)) if lev[t][line] != good[t][line])
            y0 = (3 - line) * 1.5
            ax.add_patch(Rectangle((t / 60 - 0.13, y0 - 0.17), 0.26, 1.34, fill=False, ec=RED, lw=1.8))
            title += f". B and the referee record {cause}, {err} cycles, at event {pc}"
        else:
            assert not any(e.log for e in es.values())
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
        ax.set_yticks([]), ax.set_xlim(0, 12.3)
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    axes[-1].set_xlabel("time, microseconds (simulated with the model, SPI mode 0, SCK 1 MHz)")
    fig.legend(handles=[plt.Line2D([], [], color=BLUE, lw=2, label="driven by this engine"),
                        plt.Line2D([], [], color=GRAY, lw=1.3, label="not driven by this engine")],
               loc="upper right", ncols=2, frameon=False, fontsize=9.5)
    fig.tight_layout(rect=(0.03, 0, 1, 0.975))
    save(fig, "roles")


def table(name):
    with open(ROOT / "docs" / "data" / f"{name}.csv") as f:
        return list(csv.DictReader(f))


def margin_uart():
    rows = table("margin_uart")
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    look = {"0": ("#cce3fd", "", "pass"), "1": (YELLOW, "!", "data correct, violation recorded"), "2": (RED, "x", "data not correct")}
    tols = sorted({int(r["tolerance_cycles"]) for r in rows})
    for r in rows:
        c, mark, _ = look[r["result"]]
        x, y = int(r["sender_bit_cycles"]) - 100, tols.index(int(r["tolerance_cycles"]))
        ax.add_patch(Rectangle((x - 0.47, y - 0.46), 0.94, 0.92, fc=c, ec="none"))
        ax.text(x, y, mark, ha="center", va="center", color=INK if mark == "!" else "white", fontsize=9)
    ax.set_xlim(-10.6, 10.6), ax.set_ylim(-0.6, len(tols) - 0.4)
    ax.set_xticks(range(-10, 11, 2), [f"{x:+d} %" if x else "0" for x in range(-10, 11, 2)])
    ax.set_yticks(range(len(tols)), tols)
    ax.set_xlabel("error of the bit time of the sender"), ax.set_ylabel("tolerance of the receiver, cycles")
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("UART, 100 cycles for each bit, loopback self-test (simulated RTL)", loc="left", fontsize=11, pad=30)
    ax.legend(handles=[Patch(fc=c, label=f"{t}  {m}".strip() if m else t) for c, m, t in look.values()], loc="lower left",
              bbox_to_anchor=(-0.01, 1.0), ncols=3, frameon=False, fontsize=9.5)
    fig.tight_layout()
    save(fig, "margin_uart")


def margin_spi():
    rows = table("margin_spi")
    src = (ROOT / "programs" / "spi_cpha0.jan").read_text()
    p = assemble(src)
    fig, ax = plt.subplots(figsize=(8.4, 4.6))
    for y, r in enumerate(reversed(rows)):
        at, lo, hi, a, b = [int(r[k]) if r[k] else None for k in ("at", "min", "max", "first_pass", "last_pass")]
        ax.plot([a, b], [y, y], color=BLUE, lw=7, solid_capstyle="butt", zorder=2)
        if hi is None:
            ax.annotate("", (b + 5, y), (b - 0.5, y), arrowprops=dict(arrowstyle="-|>", color=BLUE, lw=2), zorder=2)
        for v in (lo, hi):
            if v is not None:
                ax.plot([v, v], [y - 0.36, y + 0.36], color=INK, lw=1.5, zorder=3)
        ax.plot(at, y, "o", ms=8, mfc="white", mec=INK, mew=1.5, zorder=4)
        ax.text((b if hi is None else max(b, hi)) + (6.5 if hi is None else 2), y, f"{a} to {b if hi is not None else 'no limit'}", va="center",
                fontsize=9, color=SOFT)
    label = []
    for r in reversed(rows):
        s = src.splitlines()[p.src[int(r["address"])] - 1].split(" at ")[0].split(":")[-1]
        label.append(f"{' '.join(s.split())}  ({r['address']})")
    ax.set_yticks(range(len(rows)), label, color=INK)
    ax.set_xlabel("drive time after the reference edge, cycles of 16.7 ns"), ax.set_xlim(-2, 112)
    ax.tick_params(length=0)
    ax.grid(axis="x", color=GRID, lw=0.8), ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("SPI mode 0: which drive times the other side accepts (simulated RTL)", loc="left", fontsize=11, pad=30)
    ax.legend(handles=[plt.Line2D([], [], color=BLUE, lw=7, label="measured pass range"),
                       plt.Line2D([], [], color=INK, lw=1.5, label="limit in the program"),
                       plt.Line2D([], [], color=INK, marker="o", mfc="white", ms=8, lw=0, label="programmed time")],
              loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncols=3, frameon=False, fontsize=9.5)
    fig.tight_layout()
    save(fig, "margin_spi")


if "--measure" in sys.argv:
    subprocess.run(["python3", str(ROOT / "test" / "sweep" / "run.py")], check=True)
roles()
margin_uart()
margin_spi()
print("wrote docs/images/roles.svg, margin_uart.svg, margin_spi.svg")
