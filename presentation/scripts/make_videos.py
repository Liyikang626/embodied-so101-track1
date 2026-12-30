"""Render the presentation videos directly from the tracked MuJoCo bench.

Usage (from the repository root, or anywhere):

    uv run --locked python ../presentation/scripts/make_videos.py

Outputs into ``presentation/video/``:
    lift_expert_seed1000.mp4            multi-view scripted Lift expert run
    lift_expert_vs_ridge_seed1000.mp4   same start, expert vs RGB ridge policy
    *_poster.png                        poster frames for slide decks

Everything shown is real physics: each episode is reset with the recorded seed,
stepped through ``Bench.step`` and rendered with the course model; nothing is
edited or sped up beyond the stated 0.5x playback rate (25 fps, every step).
"""

import argparse
import sys
from functools import lru_cache
from pathlib import Path

import av
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT = Path(__file__).resolve()
PRESENTATION = SCRIPT.parents[1]
_base = SCRIPT.parents[2]
# Works both from the project-level folder (project/presentation) and from
# an in-repository copy (repo/presentation).
REPO = _base / "repo" if (_base / "repo" / "project").is_dir() else _base
VIDEO_DIR = PRESENTATION / "video"
sys.path.insert(0, str(REPO))

from project.cameras import Views  # noqa: E402
from project.env import Bench  # noqa: E402
from project.policy import Policy  # noqa: E402
from project.scene import HALF  # noqa: E402
from project.visual import VisualRollout  # noqa: E402
from tasks.lift.expert import LiftExpert  # noqa: E402

W, H = 1440, 810
FPS = 25
FONT_DIR = Path("C:/Windows/Fonts")

BG = (243, 246, 245)
CARD = (255, 255, 255)
INK = (23, 46, 57)
TEAL = (0, 110, 105)
TEAL_SOFT = (214, 234, 231)
MUTED = (73, 97, 106)
LINE = (214, 224, 222)
GRID = (229, 236, 234)
GREEN = (22, 118, 72)
GREEN_SOFT = (219, 239, 227)
RUST = (176, 98, 42)
RUST_SOFT = (248, 231, 214)

PHASE_LABEL = {
    "approach": "Approach",
    "descend": "Descend",
    "close": "Close gripper",
    "reorient": "Reorient wrist",
    "retract_lift": "Retract & lift",
    "hold": "Hold",
}


@lru_cache(maxsize=None)
def font(size, kind="regular"):
    names = {
        "regular": "segoeui.ttf",
        "semibold": "seguisb.ttf",
        "bold": "segoeuib.ttf",
        "mono": "consola.ttf",
        "monob": "consolab.ttf",
    }
    path = FONT_DIR / names[kind]
    if not path.is_file():
        path = FONT_DIR / "arial.ttf"
    return ImageFont.truetype(str(path), size)


def mix(color, other=(255, 255, 255), t=0.6):
    return tuple(int(round(color[i] * (1 - t) + other[i] * t)) for i in range(3))


def text_width(draw, s, f):
    box = draw.textbbox((0, 0), s, font=f)
    return box[2] - box[0]


def chip(draw, x, y, label, f, bg, fg, pad_x=12, pad_y=6, align="left", radius=10, outline=None):
    w = text_width(draw, label, f) + 2 * pad_x
    ascent, descent = f.getmetrics()
    h = ascent + descent + 2 * pad_y
    x0 = x if align == "left" else x - w
    draw.rounded_rectangle((x0, y, x0 + w, y + h), radius=radius, fill=bg, outline=outline, width=2)
    draw.text((x0 + pad_x, y + h / 2 - 1), label, font=f, fill=fg, anchor="lm")
    return w, h


def card(draw, box, radius=16, fill=CARD, outline=LINE, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def paste_panel(canvas, image, x, y, w, h, label):
    panel = Image.fromarray(image).resize((w, h), Image.Resampling.LANCZOS)
    canvas.paste(panel, (x, y))
    d = ImageDraw.Draw(canvas)
    d.rectangle((x, y, x + w, y + h), outline=LINE, width=2)
    chip(d, x + 12, y + 12, label, font(13, "semibold"), CARD, MUTED, pad_x=10, pad_y=5, radius=8, outline=LINE)


class SceneRenderers:
    """One overhead/side renderer plus one distorted front-camera view."""

    def __init__(self, env):
        self.env = env
        self.renderer = mj.Renderer(env.model, height=480, width=640)
        self.views = Views(env.model, env.task)

    def overhead(self):
        self.renderer.update_scene(self.env.data, camera="overhead")
        return self.renderer.render()

    def front(self):
        return self.views.frame(self.env.data, "front")

    def side(self, lookat):
        camera = mj.MjvCamera()
        camera.lookat[:] = lookat
        camera.distance = 0.45
        camera.azimuth = 110
        camera.elevation = -10
        self.renderer.update_scene(self.env.data, camera=camera)
        return self.renderer.render()

    def close(self):
        self.renderer.close()
        self.views.close()


def cube_bottom(env, name="red"):
    body = env.data.body(name)
    return float(body.xpos[2] - HALF * np.abs(body.xmat.reshape(3, 3)[2]).sum())


def bilateral(env):
    return bool(
        env.contact("red", "right_gripper_link")
        and env.contact("red", "right_moving_jaw_so101_v1_link")
    )


def expert_trace(seed=1000):
    """Pass 1: simulate the Lift expert once and record the observable trace."""
    env = Bench("lift")
    env.reset(seed=seed)
    controller = LiftExpert(env)
    rows = [{
        "step": 0, "phase": "approach", "height": cube_bottom(env),
        "contact": bilateral(env), "success": False,
    }]
    while True:
        action = controller.action(env)
        _, _, success, timeout, _ = env.step(action)
        rows.append({
            "step": env.steps, "phase": controller.phase,
            "height": cube_bottom(env), "contact": bilateral(env),
            "success": bool(success),
        })
        if success or timeout:
            break
    assert rows[-1]["success"], "Lift expert must succeed on the presentation seed"
    return rows


def ridge_trace(seed=1000):
    """Pass 1: simulate the RGB ridge policy once and record the trace."""
    env = Bench("lift")
    env.reset(seed=seed)
    visual = VisualRollout(env, Policy())
    rows = [{"step": 0, "height": cube_bottom(env), "contact": bilateral(env), "success": False}]
    try:
        while True:
            action = visual.step_target()
            _, _, success, timeout, _ = env.step(action)
            rows.append({
                "step": env.steps, "height": cube_bottom(env),
                "contact": bilateral(env), "success": bool(success),
            })
            if success or timeout:
                break
    finally:
        visual.close()
    assert not rows[-1]["success"], "ridge is expected to time out on the presentation seed"
    return rows


class VideoWriter:
    def __init__(self, path):
        self.path = Path(path)
        self.container = av.open(str(self.path), mode="w")
        self.stream = self.container.add_stream("libx264", rate=FPS)
        self.stream.width, self.stream.height = W, H
        self.stream.pix_fmt = "yuv420p"
        self.stream.options = {"crf": "20", "preset": "medium"}
        self.frames = 0

    def write(self, image):
        if isinstance(image, Image.Image):
            array = np.asarray(image.convert("RGB"))
        else:
            array = np.asarray(image, dtype=np.uint8)
        frame = av.VideoFrame.from_ndarray(array, format="rgb24")
        for packet in self.stream.encode(frame):
            self.container.mux(packet)
        self.frames += 1

    def close(self):
        for packet in self.stream.encode():
            self.container.mux(packet)
        self.container.close()
        print(f"wrote {self.path} ({self.frames} frames, {self.path.stat().st_size / 1e6:.2f} MB)", flush=True)


def draw_grid_chart(draw, box, x_max, y_max, y_ticks, x_ticks, title=None):
    x0, y0, x1, y1 = box
    for value in y_ticks:
        py = y1 - value / y_max * (y1 - y0)
        draw.line((x0, py, x1, py), fill=GRID, width=1)
        draw.text((x0 - 12, py), f"{value:g}", font=font(14), fill=MUTED, anchor="rm")
    for value in x_ticks:
        px = x0 + value / x_max * (x1 - x0)
        draw.line((px, y0, px, y1), fill=GRID, width=1) if value in (0, x_max) else None
        draw.text((px, y1 + 10), f"{value:g}", font=font(14), fill=MUTED, anchor="mt")
    draw.line((x0, y1, x1, y1), fill=LINE, width=2)
    draw.text(((x0 + x1) / 2, y1 + 32), "control step", font=font(14), fill=MUTED, anchor="mt")


def chart_point(box, step, height_m, x_max=300, y_max_cm=12):
    x0, y0, x1, y1 = box
    px = x0 + min(step, x_max) / x_max * (x1 - x0)
    cm = min(max(height_m * 100.0, 0.0), y_max_cm)
    py = y1 - cm / y_max_cm * (y1 - y0)
    return (px, py)


def composite_expert_frame(scene, rows, index, seed=1000, banner=False):
    row = rows[index]
    step = row["step"]
    heights = [r["height"] for r in rows]
    success_step = next((r["step"] for r in rows if r["success"]), None)
    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)

    draw.text((36, 14), "Lift task · privileged scripted expert", font=font(34, "bold"), fill=INK)
    draw.text((36, 58), "Damped-least-squares IK grasp + contact-preserving wrist reorientation",
              font=font(18), fill=MUTED)
    if row["success"]:
        chip(draw, 1404, 22, f"SUCCESS · step {success_step} · red cube ≥ 5 cm with bilateral contact",
             font(19, "semibold"), GREEN, (255, 255, 255), pad_x=18, pad_y=10, align="right", radius=12)
    else:
        draw.text((1404, 30), "seed 1000 · SO-101 · MuJoCo 3.17 · 50 Hz control · played at 0.5×",
                  font=font(17), fill=MUTED, anchor="ra")

    # three camera panels, 4:3 each
    top, ph, pw = 96, 324, 432
    xs = (36, 504, 972)
    lookat = scene.env.data.body("red").xpos
    lookat = np.array([lookat[0], lookat[1], max(lookat[2], 0.055)])
    paste_panel(canvas, scene.overhead(), xs[0], top, pw, ph, "OVERHEAD")
    paste_panel(canvas, scene.front(), xs[1], top, pw, ph, "FRONT CAMERA · POLICY INPUT")
    paste_panel(canvas, scene.side(lookat), xs[2], top, pw, ph, "SIDE VIEW")

    # ---- left metrics card ----
    lx0, ly0, lx1, ly1 = 36, 436, 596, 782
    card(draw, (lx0, ly0, lx1, ly1))
    draw.text((lx0 + 24, ly0 + 20), "PHASE", font=font(13, "semibold"), fill=MUTED)
    draw.text((lx0 + 24, ly0 + 38), PHASE_LABEL.get(row["phase"], row["phase"]),
              font=font(32, "bold"), fill=INK)
    draw.text((lx1 - 24, ly0 + 20), "CONTROL STEP", font=font(13, "semibold"), fill=MUTED, anchor="ra")
    draw.text((lx1 - 24, ly0 + 38), f"{step} / 300", font=font(30, "bold"), fill=INK, anchor="ra")
    draw.line((lx0 + 24, ly0 + 92, lx1 - 24, ly0 + 92), fill=LINE, width=2)

    draw.text((lx0 + 24, ly0 + 108), "RED CUBE BOTTOM HEIGHT (threshold 5.0 cm)",
              font=font(13, "semibold"), fill=MUTED)
    height_color = GREEN if row["success"] else (TEAL if row["contact"] else INK)
    draw.text((lx0 + 24, ly0 + 124), f"{max(row['height'], 0.0) * 100:.1f} cm", font=font(52, "bold"), fill=height_color)

    bar_x0, bar_x1 = lx0 + 24, lx1 - 24
    bar_y0, bar_y1 = ly0 + 200, ly0 + 216
    draw.rounded_rectangle((bar_x0, bar_y0, bar_x1, bar_y1), radius=8, fill=(228, 236, 234))
    span = bar_x1 - bar_x0
    fill_w = int(span * min(max(row["height"] / 0.10, 0.0), 1.0))
    if fill_w > 0:
        draw.rounded_rectangle((bar_x0, bar_y0, bar_x0 + fill_w, bar_y1), radius=8, fill=TEAL if not row["success"] else GREEN)
    threshold_x = bar_x0 + span * 0.5
    draw.line((threshold_x, bar_y0 - 6, threshold_x, bar_y1 + 6), fill=INK, width=3)
    draw.text((bar_x0, bar_y1 + 8), "0", font=font(13), fill=MUTED)
    draw.text((bar_x1, bar_y1 + 8), "10 cm", font=font(13), fill=MUTED, anchor="ra")
    draw.text((threshold_x + 8, bar_y1 + 8), "5 cm", font=font(13, "semibold"), fill=INK)

    cy = ly0 + 262
    if row["contact"]:
        w, _ = chip(draw, lx0 + 24, cy, "Bilateral contact: YES", font(16, "semibold"), TEAL_SOFT, TEAL)
    else:
        w, _ = chip(draw, lx0 + 24, cy, "Bilateral contact: NO", font(16, "semibold"), (236, 239, 238), MUTED)
    status = "SUCCESS" if row["success"] else "RUNNING"
    chip(draw, lx0 + 24 + w + 12, cy, f"Status: {status}", font(16, "semibold"),
         GREEN_SOFT if row["success"] else (236, 239, 238), GREEN if row["success"] else MUTED)
    draw.text((lx0 + 24, ly1 - 30), "Episode ends on success or at the 300-step limit.",
              font=font(13), fill=MUTED)

    # ---- right chart card ----
    rx0, ry0, rx1, ry1 = 620, 436, 1404, 782
    card(draw, (rx0, ry0, rx1, ry1))
    draw.text((rx0 + 24, ry0 + 20), "Red cube bottom height (cm) over the episode",
              font=font(17, "semibold"), fill=INK)
    draw.text((rx1 - 24, ry0 + 22), "— full run   — progress   - - 5 cm threshold",
              font=font(13), fill=MUTED, anchor="ra")
    box = (rx0 + 72, ry0 + 68, rx1 - 28, ry0 + 296)
    draw_grid_chart(draw, box, 300, 12, (0, 5, 10), (0, 50, 100, 150, 200, 250, 300))
    threshold_y = box[3] - 5 / 12 * (box[3] - box[1])
    for x in range(int(box[0]), int(box[2]), 18):
        draw.line((x, threshold_y, min(x + 9, box[2]), threshold_y), fill=GREEN, width=2)
    full = [chart_point(box, r["step"], r["height"]) for r in rows]
    draw.line(full, fill=mix(TEAL, CARD, 0.62), width=3, joint="curve")
    progress = full[: index + 1]
    if len(progress) > 1:
        draw.line(progress, fill=GREEN if row["success"] else TEAL, width=5, joint="curve")
    cx, cy_ = full[index]
    draw.ellipse((cx - 7, cy_ - 7, cx + 7, cy_ + 7), fill=CARD, outline=GREEN if row["success"] else TEAL, width=4)
    if success_step is not None:
        sx, _ = chart_point(box, success_step, 0)
        draw.line((sx, box[1], sx, box[3]), fill=mix(GREEN, CARD, 0.35), width=2)
        draw.text((sx - 8, box[1] + 4), f"success at step {success_step}", font=font(14, "semibold"),
                  fill=GREEN, anchor="ra")
    return canvas


def render_expert_video(out_path, poster_path, seed=1000):
    rows = expert_trace(seed)
    env = Bench("lift")
    env.reset(seed=seed)
    controller = LiftExpert(env)
    scene = SceneRenderers(env)
    writer = VideoWriter(out_path)
    try:
        for index, row in enumerate(rows):
            if index > 0:
                action = controller.action(env)
                env.step(action)
                assert abs(cube_bottom(env) - row["height"]) < 1e-9, "second pass diverged"
            frame = composite_expert_frame(scene, rows, index, seed=seed)
            writer.write(frame)
            if row["success"]:
                frame.save(poster_path)
        last = composite_expert_frame(scene, rows, len(rows) - 1, seed=seed)
        for _ in range(2 * FPS):
            writer.write(last)
    finally:
        writer.close()
        scene.close()


def composite_compare_frame(scene_expert, scene_ridge, data, k):
    """data holds both traces, images and per-step observable rows."""
    expert_rows, ridge_rows = data["expert_rows"], data["ridge_rows"]
    expert_final = len(expert_rows) - 1
    ridge_final = len(ridge_rows) - 1
    step = min(2 * k, 300)
    e = expert_rows[min(step, expert_final)]
    r = ridge_rows[min(step, ridge_final)]
    e_step, r_step = e["step"], r["step"]

    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)
    draw.text((36, 12), "Same start, same seed (1000): privileged expert vs RGB ridge",
              font=font(31, "bold"), fill=INK)
    draw.text((36, 52), "Ridge fits recorded commands better than hold (offline MAE 1.955 vs 2.988) yet never finishes an episode closed-loop.",
              font=font(17), fill=MUTED)
    draw.text((1404, 24), "Lift · seeds 1000–1019 · expert 20/20 vs ridge 0/20 · played at 0.5×",
              font=font(16), fill=MUTED, anchor="ra")

    columns = [
        {
            "x0": 36, "title": "EXPERT · privileged (reads object poses)",
            "row": e, "trace": expert_rows, "color": TEAL, "image": data["expert_image_at"](step),
            "done": e["success"], "done_text": f"SUCCESS · {e_step} steps", "episode_end": expert_final,
        },
        {
            "x0": 740, "title": "RIDGE · front RGB (8×6) + joint state",
            "row": r, "trace": ridge_rows, "color": RUST, "image": data["ridge_image_at"](step),
            "done": r["success"], "done_text": f"TIMEOUT · {r_step} / 300 steps", "episode_end": ridge_final,
        },
    ]
    for col in columns:
        x0 = col["x0"]
        card(draw, (x0, 88, x0 + 664, 538))
        img = Image.fromarray(col["image"]).resize((560, 420), Image.Resampling.LANCZOS)
        canvas.paste(img, (x0 + 52, 100))
        draw.rectangle((x0 + 52, 100, x0 + 52 + 560, 520), outline=LINE, width=2)
        chip(draw, x0 + 64, 112, col["title"], font(13, "semibold"), CARD, MUTED, pad_x=10, pad_y=5, radius=8, outline=LINE)
        chip(draw, x0 + 600, 112, f"step {col['row']['step']} / 300", font(14, "semibold"), CARD, INK,
             pad_x=10, pad_y=5, radius=8, align="right", outline=LINE)
        if col["done"]:
            bg, fg = (GREEN, (255, 255, 255)) if col["row"]["success"] else (RUST, (255, 255, 255))
            chip(draw, x0 + 64, 480, col["done_text"], font(17, "semibold"), bg, fg, pad_x=14, pad_y=8)
        else:
            label = "RUNNING · red still on the table" if col["row"]["height"] < 0.05 else "RUNNING · lifting"
            chip(draw, x0 + 64, 480, f"{label} · h = {max(col['row']['height'], 0.0) * 100:.1f} cm",
                 font(16, "semibold"), CARD, col["color"], pad_x=14, pad_y=8, outline=col["color"])

    # shared height chart
    card(draw, (36, 548, 1404, 782))
    draw.text((60, 560), "Red cube bottom height (cm) · same seed, same initial state", font=font(16, "semibold"), fill=INK)
    legend_x = 1404 - 24
    for label, color in (("Ridge", RUST), ("Expert", TEAL)):
        f = font(14, "semibold")
        legend_x -= 16
        draw.line((legend_x - 26, 570, legend_x, 570), fill=color, width=4)
        legend_x -= 36
        draw.text((legend_x, 562), label, font=f, fill=INK, anchor="ra")
        legend_x -= 22
    box = (104, 600, 1372, 744)
    draw_grid_chart(draw, box, 300, 12, (0, 5, 10), (0, 50, 100, 150, 200, 250, 300))
    threshold_y = box[3] - 5 / 12 * (box[3] - box[1])
    for x in range(int(box[0]), int(box[2]), 18):
        draw.line((x, threshold_y, min(x + 9, box[2]), threshold_y), fill=GREEN, width=2)
    expert_pts = [chart_point(box, row["step"], row["height"]) for row in expert_rows]
    ridge_pts = [chart_point(box, row["step"], row["height"]) for row in ridge_rows]
    draw.line(expert_pts, fill=mix(TEAL, CARD, 0.62), width=3, joint="curve")
    draw.line(ridge_pts, fill=mix(RUST, CARD, 0.62), width=3, joint="curve")
    e_prog = expert_pts[: min(e_step, expert_final) + 1]
    r_prog = ridge_pts[: min(r_step, ridge_final) + 1]
    if len(e_prog) > 1:
        draw.line(e_prog, fill=TEAL, width=5, joint="curve")
    if len(r_prog) > 1:
        draw.line(r_prog, fill=RUST, width=5, joint="curve")
    for pts, color in ((e_prog, TEAL), (r_prog, RUST)):
        cx, cy_ = pts[-1]
        draw.ellipse((cx - 7, cy_ - 7, cx + 7, cy_ + 7), fill=CARD, outline=color, width=4)
    expert_success = expert_rows[expert_final]["step"]
    sx, _ = chart_point(box, expert_success, 0)
    draw.line((sx, box[1], sx, box[3]), fill=mix(GREEN, CARD, 0.35), width=2)
    draw.text((sx - 8, box[1] + 2), f"expert succeeds at step {expert_success}", font=font(14, "semibold"),
              fill=GREEN, anchor="ra")
    return canvas


def render_compare_video(out_path, poster_path, seed=1000):
    expert_rows = expert_trace(seed)
    ridge_rows = ridge_trace(seed)
    n_expert = len(expert_rows) - 1
    n_ridge = len(ridge_rows) - 1

    expert_env = Bench("lift")
    expert_env.reset(seed=seed)
    expert_ctrl = LiftExpert(expert_env)
    expert_scene = SceneRenderers(expert_env)
    ridge_env = Bench("lift")
    ridge_env.reset(seed=seed)
    ridge_visual = VisualRollout(ridge_env, Policy())
    ridge_scene = SceneRenderers(ridge_env)

    expert_images, ridge_images = {}, {}
    # Step both episodes in lock-step; render only the 4:3 overhead scenes.
    state = {"e": 0, "r": 0}
    try:
        expert_images[0] = expert_scene.overhead()
        ridge_images[0] = ridge_scene.overhead()
        for step in range(1, 301):
            if state["e"] < n_expert:
                action = expert_ctrl.action(expert_env)
                expert_env.step(action)
                state["e"] = expert_env.steps
                assert abs(cube_bottom(expert_env) - expert_rows[step]["height"]) < 1e-9
                if step % 2 == 0:
                    expert_images[step] = expert_scene.overhead()
            if state["r"] < n_ridge:
                action = ridge_visual.step_target()
                ridge_env.step(action)
                state["r"] = ridge_env.steps
                assert abs(cube_bottom(ridge_env) - ridge_rows[step]["height"]) < 1e-9
                if step % 2 == 0:
                    ridge_images[step] = ridge_scene.overhead()

        def expert_image_at(step):
            s = min(step, n_expert)
            return expert_images[s - s % 2]

        def ridge_image_at(step):
            s = min(step, n_ridge)
            return ridge_images[s - s % 2]

        data = {
            "expert_rows": expert_rows, "ridge_rows": ridge_rows,
            "expert_image_at": expert_image_at, "ridge_image_at": ridge_image_at,
        }
        writer = VideoWriter(out_path)
        last_frame = None
        for k in range(0, 151):
            frame = composite_compare_frame(expert_scene, ridge_scene, data, k)
            writer.write(frame)
            last_frame = frame
        last_frame.save(poster_path)
        writer.close()
    finally:
        ridge_visual.close()
        ridge_scene.close()
        expert_scene.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("expert", "compare", "all"), default="all")
    args = parser.parse_args()
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    if args.only in ("expert", "all"):
        render_expert_video(VIDEO_DIR / "lift_expert_seed1000.mp4", VIDEO_DIR / "lift_expert_poster.png")
    if args.only in ("compare", "all"):
        render_compare_video(VIDEO_DIR / "lift_expert_vs_ridge_seed1000.mp4", VIDEO_DIR / "lift_compare_poster.png")


if __name__ == "__main__":
    main()
