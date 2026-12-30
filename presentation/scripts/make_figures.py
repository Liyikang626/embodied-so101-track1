"""Build the figures and still images used in the presentation deck.

Usage:
    uv run --locked --with matplotlib python presentation/scripts/make_figures.py
"""

from pathlib import Path
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mujoco as mj
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image

SCRIPT = Path(__file__).resolve()
_base = SCRIPT.parents[2]
REPO = _base / "repo" if (_base / "repo" / "project").is_dir() else _base
FIGURES = SCRIPT.parents[1] / "figures"
sys.path.insert(0, str(REPO))

from project.env import Bench  # noqa: E402

INK = "#172e39"
TEAL = "#006e69"
TEAL_SOFT = "#9bd0ca"
MUTED = "#49616a"
GRID = "#dde6e4"
RUST = "#b0622a"
HOLD = "#a9b8bc"
NAVY = "#2b4a58"
LIGHT = "#eaf3f0"

TASKS = ("Lift", "Stack", "Sort")
RESULTS = SCRIPT.parents[1] / "reproduction" / "mac-564fe3e"


def metrics(task):
    return json.loads((REPO / "results" / f"{task.lower()}.json").read_text())["episode_macro_mae"]


def successes(path):
    rows = json.loads(path.read_text())["episodes"]
    assert [row["seed"] for row in rows] == list(range(1000, 1020))
    return sum(row["success"] for row in rows)


OFFLINE = {
    label: [metrics(t)[key] for t in TASKS]
    for label, key in [("Hold", "hold"), ("State only", "state"), ("State + front RGB", "state_rgb")]
}
CLOSED = {
    "Privileged expert": [successes(RESULTS / f"expert-{t.lower()}.json") for t in TASKS],
    "Geometric RGB control": [successes(RESULTS / f"policy-{t.lower()}.json") for t in TASKS],
    "Ridge regression": [successes(REPO / "results/platform" / f"ridge-{t.lower()}.json") for t in TASKS],
}


def style_axis(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=10.5, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.9)
    ax.set_axisbelow(True)


def grouped_bars(ax, series, colors, ylim, fmt, ylabel, label_indices, bold_last=True):
    n = len(series)
    width = 0.24 if n == 3 else 0.26
    x = np.arange(len(TASKS))
    offsets = (np.arange(n) - (n - 1) / 2) * width
    for index, (name, values) in enumerate(series.items()):
        bars = ax.bar(x + offsets[index], values, width * 0.9, label=name,
                      color=colors[name], edgecolor="none", zorder=3)
        for bar, value in zip(bars, values):
            if index not in label_indices:
                continue
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + ylim * 0.018,
                    fmt(value), ha="center", va="bottom", fontsize=9.2, color=INK,
                    fontweight="bold" if bold_last and index == n - 1 else "normal")
    ax.set_xticks(x)
    ax.set_xticklabels(TASKS, fontsize=11, color=INK)
    ax.set_ylim(0, ylim)
    ax.set_ylabel(ylabel, fontsize=10.5, color=MUTED)
    style_axis(ax)


def build_closed_loop(ax):
    colors = {"Privileged expert": NAVY, "Geometric RGB control": TEAL, "Ridge regression": RUST}
    grouped_bars(ax, CLOSED, colors, 23, lambda v: f"{int(v)}", "closed-loop successes (out of 20)",
                 label_indices=(0, 1, 2), bold_last=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.10), ncol=3, frameon=False,
              fontsize=9.6, handlelength=1.1, columnspacing=1.1)


def build_offline(ax):
    colors = {"Hold": HOLD, "State only": TEAL_SOFT, "State + front RGB": TEAL}
    grouped_bars(ax, OFFLINE, colors, 3.55, lambda v: f"{v:.3f}", "episode-macro MAE (native units)",
                 label_indices=(0, 2))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.10), ncol=3, frameon=False,
              fontsize=9.6, handlelength=1.1, columnspacing=1.1)


def make_results_figures():
    fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.0), dpi=220)
    fig.patch.set_facecolor("white")
    build_offline(axes[0])
    build_closed_loop(axes[1])
    fig.subplots_adjust(left=0.65 / 11.6, right=1 - 0.25 / 11.6, top=1 - 0.62 / 4.0,
                        bottom=0.62 / 4.0, wspace=0.24)
    path = FIGURES / "fig_results.png"
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    print("wrote", path)


def make_pipeline():
    fig = plt.figure(figsize=(13.6, 3.15), dpi=220)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 30)
    ax.axis("off")
    boxes = [
        ("Shared MuJoCo bench", "SO-101 URDF · 2 ms physics\n20 ms control · 300-step cap", "light"),
        ("Observation", "front RGB (480×640)\njoint state (+ task prompt)", "teal"),
        ("Policy under test", "privileged expert · geometric\nRGB controller · ridge baseline", "teal"),
        ("Action", "bounded joint targets\ndataset units → rad → clip", "ink"),
        ("Shared evaluation", "seeds 1000–1019, same layouts\nevery attempt counted", "light"),
    ]
    width, height, y0 = 17.0, 17.5, 7.2
    centers = [10.2, 30.1, 50.0, 69.9, 89.8]
    for (title, body, kind), cx in zip(boxes, centers):
        x0 = cx - width / 2
        face = {"light": LIGHT, "teal": TEAL, "ink": INK}[kind]
        edge = {"light": "#c3d6d2", "teal": TEAL, "ink": INK}[kind]
        box = FancyBboxPatch((x0, y0), width, height, boxstyle="round,pad=0,rounding_size=1.6",
                             linewidth=1.4, edgecolor=edge, facecolor=face, zorder=2)
        ax.add_patch(box)
        fg = "white" if kind != "light" else INK
        sub = "#d7e9e6" if kind == "teal" else ("#cfdae0" if kind == "ink" else MUTED)
        ax.text(cx, y0 + height - 3.4, title, ha="center", va="center", fontsize=10.0,
                color=fg, fontweight="bold", zorder=3)
        ax.text(cx, y0 + height / 2 - 2.4, body, ha="center", va="center", fontsize=8.1,
                color=sub, linespacing=1.55, zorder=3)
    for left, right in zip(centers[:-1], centers[1:]):
        arrow = FancyArrowPatch((left + width / 2 + 0.35, y0 + height / 2),
                                (right - width / 2 - 0.35, y0 + height / 2),
                                arrowstyle="-|>", mutation_scale=11, linewidth=1.6,
                                color=MUTED, zorder=1)
        ax.add_patch(arrow)
    ax.text(50, 2.9, "Visual policies receive front RGB, joint state and a task prompt. Only the expert has access to object poses.",
            ha="center", va="center", fontsize=9.0, color=MUTED, style="italic")
    path = FIGURES / "fig_pipeline.png"
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    print("wrote", path)


def make_scene_stills():
    """Overhead stills of the three task environments at seed 1000 (initial state)."""
    for task in ("lift", "stack", "sort"):
        env = Bench(task)
        env.reset(seed=1000)
        renderer = mj.Renderer(env.model, height=480, width=640)
        try:
            renderer.update_scene(env.data, camera="overhead")
            image = renderer.render()
        finally:
            renderer.close()
        path = FIGURES / f"scene_{task}.png"
        Image.fromarray(image).save(path)
        print("wrote", path)


def make_crops():
    views = Image.open(REPO / "results/platform/views.jpg").convert("RGB")
    w, h = views.size
    row = h // 8  # 8 stacked rows of 640x266 in the course figure
    views.crop((0, 0, w, row - 3)).save(FIGURES / "calib_pose.png")
    views.crop((0, row, w, 2 * row - 3)).save(FIGURES / "sim_vs_real_lift_front.png")
    print("wrote calibration crops from views.jpg")


def main():
    FIGURES.mkdir(parents=True, exist_ok=True)
    make_results_figures()
    make_pipeline()
    if "--charts-only" not in sys.argv:
        make_scene_stills()
        make_crops()


if __name__ == "__main__":
    main()
