"""Static figures for the research report (matplotlib, PNG + the CSV they plot).

Palette: fixed categorical order (blue, orange, aqua) from the project's
validated reference palette; one hue for single-series charts; light surface,
recessive grid, legends whenever there are two or more series.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894"]
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"


def _style(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, color=TEXT, fontsize=11, loc="left")
    ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)


def tightness(rows: list[dict[str, Any]], ablations: list[str], path: Path, title: str) -> None:
    data, labels = [], []
    for ablation in ablations:
        values = [math.log10(r["upper"] / r["truth_total"]) for r in rows
                  if r["kind"] == "bound" and r["ablation"] == ablation and r.get("oracle_success")
                  and r["certified"] and r["truth_total"] and r["truth_total"] > 0]
        if values:
            data.append(values)
            labels.append(f"{ablation}\n(n={len(values)})")
    if not data:
        return
    fig, ax = plt.subplots(figsize=(max(6, 1.1 * len(data)), 3.6), dpi=150)
    parts = ax.boxplot(data, patch_artist=True, widths=0.5, showfliers=True,
                       flierprops={"marker": "o", "markersize": 3, "markerfacecolor": SERIES[0],
                                   "markeredgewidth": 0, "alpha": 0.5},
                       medianprops={"color": TEXT, "linewidth": 1.5})
    for box in parts["boxes"]:
        box.set_facecolor(SERIES[0] + "55")
        box.set_edgecolor(SERIES[0])
    ax.set_xticks(range(1, len(labels) + 1), labels)
    _style(ax, title, "log10(certified upper / true rows)  (0 = exact)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def coverage(table: list[dict[str, Any]], path: Path, title: str) -> None:
    names = [row["ablation"] for row in table if row.get("static_safe") is not None]
    if not names:
        return
    rows = [row for row in table if row.get("static_safe") is not None]
    keys = [("static_safe", "certified safe (static)"), ("static_violation", "certified violation (static block)"),
            ("shadow", "shadow / undecidable")]
    fig, ax = plt.subplots(figsize=(max(6, 1.0 * len(names)), 3.6), dpi=150)
    bottom = [0.0] * len(rows)
    for (key, label), colour in zip(keys, SERIES):
        values = [100 * (row[key] or 0) for row in rows]
        ax.bar(names, values, bottom=bottom, color=colour, label=label, width=0.6, edgecolor="white", linewidth=2)
        bottom = [b + v for b, v in zip(bottom, values)]
    ax.set_ylim(0, 100)
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3)
    _style(ax, title, "% of invariant checks")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def grouped_bars(categories: list[str], series: dict[str, list[float | None]], path: Path, title: str,
                 ylabel: str, log: bool = False) -> None:
    if not categories or not series:
        return
    fig, ax = plt.subplots(figsize=(max(6, 0.9 * len(categories) * max(1, len(series))), 3.8), dpi=150)
    width = 0.8 / len(series)
    for i, ((name, values), colour) in enumerate(zip(series.items(), SERIES)):
        xs = [j + (i - (len(series) - 1) / 2) * width for j in range(len(categories))]
        ax.bar(xs, [v if v is not None else 0 for v in values], width=width * 0.92, color=colour, label=name)
    ax.set_xticks(range(len(categories)), categories, rotation=30, ha="right")
    if log:
        ax.set_yscale("log")
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=8)
    _style(ax, title, ylabel)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def line(xs: list[float], series: dict[str, list[float | None]], path: Path, title: str, ylabel: str,
         xlabel: str) -> None:
    fig, ax = plt.subplots(figsize=(6, 3.6), dpi=150)
    for (name, values), colour in zip(series.items(), SERIES):
        points = [(x, v) for x, v in zip(xs, values) if v is not None]
        if points:
            ax.plot([p[0] for p in points], [p[1] for p in points], color=colour, linewidth=2, marker="o",
                    markersize=5, label=name)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel(xlabel, color=MUTED, fontsize=9)
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=8)
    _style(ax, title, ylabel)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
