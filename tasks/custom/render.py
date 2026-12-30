"""Render overhead snapshots and a table-plane schematic of the custom scene.

    uv run --locked python -m tasks.custom.render
    uv run --locked --with matplotlib python -m tasks.custom.render --schematic
"""

import argparse
from pathlib import Path

import mujoco as mj
import numpy as np

from project.scene import HALF, Y, ZONES

from .env import CustomBench
from .planner import plan_route
from .scene import ARM_BASE_XY, BARRIER_VARIANTS, BOUNDARY_X, INSTRUCTIONS, WALL_HEIGHT, WALL_THICKNESS

OUT = Path(__file__).resolve().parent / "results"


def overhead():
    import cv2

    env = CustomBench()
    renderer = mj.Renderer(env.model, height=420, width=640)
    frames = []
    for variant in ("left_front", "both_front", "both_mixed"):
        env.reset(seed=2000, options={"instruction": "A", "barrier": variant})
        renderer.update_scene(env.data, camera="overhead")
        frames.append(renderer.render().copy())
    renderer.close()
    strip = np.concatenate(frames, axis=1)
    path = OUT / "custom_scene_overhead.png"
    cv2.imwrite(str(path), cv2.cvtColor(strip, cv2.COLOR_RGB2BGR))
    print("wrote", path, strip.shape)


def schematic():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle

    env = CustomBench()
    panels = [("both_front", 2006, "A"), ("left_long", 2008, "A"), ("both_mixed", 2019, "B")]
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.2), sharey=True)
    colors = {"left": "#2a9d8f", "middle": "#8d99ae", "right": "#e76f51"}
    for ax, (variant, seed, instr) in zip(axes, panels):
        env.reset(seed=seed, options={"instruction": instr, "barrier": variant})
        for zname, (lo, hi) in ZONES.items():
            ax.add_patch(Rectangle((lo, Y[0]), hi - lo, Y[1] - Y[0], facecolor=colors[zname],
                                   alpha=0.12, edgecolor=colors[zname], lw=1))
            ax.text((lo + hi) / 2, Y[0] - 0.028, zname, ha="center", fontsize=8)
        for side, (y0, y1) in BARRIER_VARIANTS[variant].items():
            ax.add_patch(Rectangle((BOUNDARY_X[side] - WALL_THICKNESS / 2, y0),
                                   WALL_THICKNESS, y1 - y0, facecolor="0.25", edgecolor="k", lw=0.5,
                                   label=f"wall h={WALL_HEIGHT * 1000:.0f} mm"))
        mapping = INSTRUCTIONS[instr]
        start = {c: env.data.body(c).xpos[:2].copy() for c in ("red", "green")}
        for cube in ("red", "green"):
            p = start[cube]
            ax.plot(*p, "o", ms=8, color=cube, mec="k", mew=0.6)
            zone = mapping[cube]
            side = "left" if zone == "left" else "right"
            place = (0.121 if zone == "left" else 0.479, 0.25)
            other = start["green" if cube == "red" else "red"]
            route = plan_route(p, place, variant, cube_obstacles=[other], clearance=0.015)
            pts = np.vstack([p] + [np.asarray(w) for w in route])
            ax.plot(pts[:, 0], pts[:, 1], "-", color=cube, lw=2, alpha=0.85)
            ax.annotate("", xy=pts[-1], xytext=pts[-2],
                        arrowprops=dict(arrowstyle="->", color=cube, lw=1.6))
            ax.text(pts[-1][0], pts[-1][1] - 0.03, f"{cube}->{zone}", color=cube, fontsize=8,
                    ha="center")
        for side, (bx, by) in ARM_BASE_XY.items():
            ax.plot(bx, by, "s", color="k", ms=4)
            ax.text(bx, by + 0.008, f"{side} arm base", fontsize=7, ha="center")
        ax.set_xlim(0.0, 0.60)
        ax.set_ylim(0.0, 0.37)
        ax.set_aspect("equal")
        ax.set_title(f"{variant}, instruction {instr} (seed {seed})", fontsize=9)
        ax.set_xlabel("x (m)")
        ax.grid(alpha=0.2)
    axes[0].set_ylabel("y (m)")
    fig.tight_layout()
    path = OUT / "custom_routes_schematic.png"
    fig.savefig(path, dpi=150)
    print("wrote", path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--schematic", action="store_true")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.schematic:
        schematic()
    else:
        overhead()


if __name__ == "__main__":
    main()
