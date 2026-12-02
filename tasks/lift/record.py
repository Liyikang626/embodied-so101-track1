"""Record every Lift attempt and replay a compact, pickle-free physics trajectory.

Run from the repository root with ``python -m tasks.lift.record --help``.
The evaluator's success flag is authoritative; diagnostics never change physics.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess

import mujoco as mj
import numpy as np

from project.env import Bench
from project.scene import HALF
from . import expert


ROOT = Path(__file__).resolve().parents[2]
CONTACT_BODIES = ("right_gripper_link", "right_moving_jaw_so101_v1_link")


def snapshot(env):
    red = env.data.body("red")
    bottom = red.xpos[2] - HALF * np.abs(red.xmat.reshape(3, 3)[2]).sum()
    contacts = [env.contact("red", body) for body in CONTACT_BODIES]
    gripper = env.data.body("right_gripper_link")
    grasp_point = gripper.xpos + gripper.xmat.reshape(3, 3) @ expert.GRASP_POINT
    distance = np.linalg.norm(grasp_point - red.xpos)
    return float(bottom), contacts, float(distance)


def provenance():
    paths = (
        "tasks/lift/expert.py", "tasks/lift/grasp.py", "tasks/lift/record.py",
        "tasks/lift/test_expert.py", "tasks/lift/contact_audit.py",
        "tasks/lift/search.py",
        "project/env.py", "project/scene.py", "project/cameras.py",
        "project/joints.py", "assets/so101.zip", "uv.lock",
    )
    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        code_dirty = bool(subprocess.check_output(
            ["git", "status", "--porcelain", "--", *paths],
            cwd=ROOT, text=True,
        ).strip())
    except (OSError, subprocess.CalledProcessError):
        head, code_dirty = None, None
    return {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "author": "B (Codex assisted)",
        "reviewer": "pending independent team review",
        "git_head": head,
        "code_commit": head if code_dirty is False else None,
        "code_worktree_dirty": code_dirty,
        "system": platform.platform(),
        "python": platform.python_version(),
        "packages": {p: version(p) for p in ("mujoco", "numpy", "gymnasium")},
        "source_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in paths if (ROOT / name).is_file()
        },
    }


def save_frame(renderer, env, path, side=False):
    # The undistorted overhead camera is for diagnosis, never a policy input.
    from PIL import Image

    camera = "overhead"
    if side:
        camera = mj.MjvCamera()
        camera.lookat[:] = env.data.body("red").xpos
        camera.distance = 0.45
        camera.azimuth = 110
        camera.elevation = -10
    renderer.update_scene(env.data, camera=camera)
    Image.fromarray(renderer.render()).save(path)


def collect(args):
    args.out.parent.mkdir(parents=True, exist_ok=True)
    env = Bench("lift")
    policy = getattr(expert, args.policy)
    renderer = mj.Renderer(env.model, height=480, width=640) if args.frames else None
    rows, representatives = [], set()
    trace_seed = args.seed if args.trace_seed is None else args.trace_seed
    try:
        for seed in range(args.seed, args.seed + args.episodes):
            obs, _ = env.reset(seed=seed)
            bottom, contacts, distance = snapshot(env)
            initial_red = env.data.body("red").xpos.copy()
            traced = seed == trace_seed
            trace = {
                "qpos": [env.data.qpos.copy()], "qvel": [env.data.qvel.copy()],
                "time": [env.data.time], "bottom": [bottom], "contacts": [contacts],
                "actions": [],
            }
            if renderer and traced:
                save_frame(renderer, env, args.out.with_name(f"{args.out.stem}-seed{seed}-initial.png"))
            max_bottom, min_distance = bottom, distance
            bilateral_steps, first_bilateral, lost_after_bilateral = 0, None, False
            while True:
                action = np.asarray(policy(env, obs), dtype=np.float64).copy()
                obs, _, success, timeout, _ = env.step(action)
                bottom, contacts, distance = snapshot(env)
                max_bottom = max(max_bottom, bottom)
                min_distance = min(min_distance, distance)
                if all(contacts):
                    bilateral_steps += 1
                    if first_bilateral is None:
                        first_bilateral = env.steps
                        if renderer and traced:
                            save_frame(renderer, env, args.out.with_name(f"{args.out.stem}-seed{seed}-grasp.png"))
                elif first_bilateral is not None:
                    lost_after_bilateral = True
                if traced:
                    trace["actions"].append(action)
                    trace["qpos"].append(env.data.qpos.copy())
                    trace["qvel"].append(env.data.qvel.copy())
                    trace["time"].append(env.data.time)
                    trace["bottom"].append(bottom)
                    trace["contacts"].append(contacts)
                if success or timeout:
                    break
            diagnostics = expert.diagnostics(env)
            # Observable categories are diagnostic heuristics, not success criteria.
            failure = None
            if not success:
                failure = (
                    "insufficient_height" if all(contacts) else
                    "slip" if lost_after_bilateral else
                    "unreachable" if first_bilateral is None and any(
                        error > 0.02 for error in diagnostics.get("ik_position_errors", [])
                    ) else "missed_grasp"
                )
            row = {
                "seed": seed, "steps": env.steps, "success": bool(success),
                "termination": "success" if success else "time_limit",
                "initial_red_xyz_m": initial_red.tolist(),
                "final_bottom_m": bottom, "max_bottom_m": max_bottom,
                "final_contacts": contacts, "bilateral_contact_steps": bilateral_steps,
                "first_bilateral_step": first_bilateral,
                "lost_contact_after_bilateral": lost_after_bilateral,
                "min_grasp_point_distance_m": min_distance, "failure": failure,
                "diagnostics": diagnostics,
            }
            if renderer:
                category = "success" if success else "failure"
                if category not in representatives or traced:
                    path = args.out.with_name(f"{args.out.stem}-seed{seed}-{category}.png")
                    save_frame(renderer, env, path)
                    row["frame"] = path.name
                    side_path = path.with_name(path.stem + "-side.png")
                    save_frame(renderer, env, side_path, side=True)
                    row["side_frame"] = side_path.name
                    representatives.add(category)
            if traced:
                path = args.out.with_name(f"{args.out.stem}-seed{seed}.npz")
                np.savez_compressed(
                    path, seed=np.int64(seed), success=np.bool_(success),
                    **{key: np.asarray(value) for key, value in trace.items()},
                )
                row["trajectory"] = {
                    "path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()
                }
            rows.append(row)
            print(f"seed={seed} success={bool(success)} steps={env.steps} failure={failure}", flush=True)
    finally:
        if renderer:
            renderer.close()
        env.close()
    payload = {
        "task": "lift", "policy": f"tasks.lift.expert:{args.policy}", "interface": "privileged_expert",
        "data_source": "shared MuJoCo bench; no demonstration training data",
        "provenance": provenance(),
        "config": {"control_dt_s": 0.02, "max_steps": 300,
                   "grasp_point_local_m": expert.GRASP_POINT.tolist(),
                   "closed_gripper_rad": expert.CLOSED,
                   "pregrasp_height_m": expert.PREGRASP_HEIGHT,
                   "algorithm": "ik_relative_two_pose" if args.policy == "act" else "ik_vertical_lift",
                   "vertical_ablation_lift_height_m": expert.LIFT_HEIGHT,
                   "vertical_ablation_phase_end_steps": list(expert.PHASE_ENDS),
                   "tail_start_step": expert.TAIL_START_STEP if args.policy == "act" else None,
                   "tail_durations_steps": list(expert.TAIL_DURATIONS) if args.policy == "act" else None,
                   "tail_arm_offsets_rad": expert.TAIL_ARM_OFFSETS.tolist() if args.policy == "act" else None,
                   "tail_gripper_rad": list(expert.TAIL_GRIPPER) if args.policy == "act" else None,
                   "tail_end_fraction": expert.TAIL_END_FRACTION if args.policy == "act" else None,
                   "tail_jaw_margin_rad": expert.TAIL_JAW_MARGIN if args.policy == "act" else None,
                   "success": "red bottom >= 0.05 m and simultaneous contact with both right jaws",
                   "seed_start": args.seed, "seeds": [r["seed"] for r in rows]},
        "successes": sum(r["success"] for r in rows), "n": len(rows),
        "failure_counts": dict(Counter(r["failure"] for r in rows if r["failure"])),
        "failure_classification": "Failed episodes: simultaneous bilateral contact at the end but bottom below 0.05 m = insufficient_height; otherwise bilateral contact observed then lost = slip; otherwise no bilateral contact and any planned waypoint IK position error > 0.02 m = unreachable; otherwise missed_grasp. These are observable diagnostic categories; inspect traces before causal claims.",
        "episodes": rows,
    }
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"{payload['successes']}/{payload['n']} successes; saved {args.out}")


def replay(path, atol):
    with np.load(path, allow_pickle=False) as trace:
        env = Bench("lift")
        try:
            env.reset(seed=int(trace["seed"]))
            action_count = len(trace["actions"])
            if not 1 <= action_count <= 300:
                raise ValueError("Trajectory must contain 1..300 actions")
            max_error = 0.0
            success = False
            for index in range(action_count + 1):
                if index:
                    _, _, success, timeout, _ = env.step(trace["actions"][index - 1])
                    if (success or timeout) and index != action_count:
                        raise AssertionError("Episode terminates before recorded final action")
                bottom, contacts, _ = snapshot(env)
                for key, actual in (
                    ("qpos", env.data.qpos), ("qvel", env.data.qvel),
                    ("time", env.data.time), ("bottom", bottom),
                ):
                    expected = trace[key][index]
                    error = float(np.max(np.abs(actual - expected)))
                    max_error = max(max_error, error)
                    np.testing.assert_allclose(actual, expected, rtol=0, atol=atol, err_msg=f"{key} step {index}")
                np.testing.assert_array_equal(contacts, trace["contacts"][index])
            if success != bool(trace["success"]):
                raise AssertionError("Replayed success differs from recorded success")
            if not (success or timeout):
                raise AssertionError("Recorded trajectory does not finish the episode")
            print(json.dumps({"replay": str(path), "seed": int(trace["seed"]),
                              "steps": action_count, "success": bool(success),
                              "max_absolute_error": max_error, "atol": atol}, indent=2))
        finally:
            env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0, help="0 development; 1000 evaluation; 2000 frozen final")
    parser.add_argument("--episodes", type=int, default=20)
    parser.add_argument("--policy", choices=("act", "vertical_act"), default="act")
    parser.add_argument("--out", type=Path, default=Path("tasks/lift/results/expert-development.json"))
    parser.add_argument("--trace-seed", type=int, help="save a replayable NPZ; default is the first seed")
    parser.add_argument("--frames", action="store_true", help="render initial/grasp and top/side outcome frames")
    parser.add_argument("--replay", type=Path, help="verify a saved trajectory by reset and real physics steps")
    parser.add_argument("--atol", type=float, default=1e-7, help="absolute trajectory replay tolerance")
    args = parser.parse_args()
    if args.episodes <= 0 or args.atol < 0:
        parser.error("--episodes must be positive and --atol nonnegative")
    if args.trace_seed is not None and not args.seed <= args.trace_seed < args.seed + args.episodes:
        parser.error("--trace-seed must be in the requested seed interval")
    if args.replay:
        replay(args.replay, args.atol)
    else:
        collect(args)


if __name__ == "__main__":
    main()
