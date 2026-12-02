"""Reproduce the model-based search that found the two-pose Lift trajectory.

The first 170 controls come from the expert. Candidate tails are simulated on
private copies of that physically reached state, with the original model.
Every successful candidate is then verified from a fresh Bench reset using
only its complete action sequence. The deployed expert uses frozen parameters
and does not run this search.
"""

import argparse
import copy
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform

import numpy as np

from project.env import Bench
from project.scene import HALF
from .expert import act as prefix_action


PREFIX_STEPS = 170
TAIL_STEPS = 130
JAWS = ("right_gripper_link", "right_moving_jaw_so101_v1_link")
ROOT = Path(__file__).resolve().parents[2]

# First/second arm displacement (5 each), two absolute jaw angles, and the
# two motion durations. Radians and control steps, in model actuator order.
MEAN = np.array([
    0, -0.08, -0.15, 0.15, 0,
    0, -0.15, -0.40, 0.45, 0,
    0.20, 0.05, 30, 70,
], dtype=np.float64)
SCALE = np.array([
    0.10, 0.25, 0.35, 0.55, 0.7,
    0.20, 0.40, 0.50, 0.80, 1.1,
    0.15, 0.15, 15, 15,
], dtype=np.float64)
LOW = np.array([
    -0.4, -0.7, -1.1, -1.5, -2,
    -0.6, -1.0, -1.4, -1.8, -2.5,
    -0.174, -0.174, 8, 15,
], dtype=np.float64)
HIGH = np.array([
    0.4, 0.7, 0.8, 1.5, 2,
    0.6, 0.8, 1.0, 1.8, 2.5,
    0.6, 0.6, 60, 70,
], dtype=np.float64)


def state_metrics(env):
    red = env.data.body("red")
    bottom = red.xpos[2] - HALF * np.abs(red.xmat.reshape(3, 3)[2]).sum()
    contacts = [env.contact("red", jaw) for jaw in JAWS]
    return float(bottom), contacts


def tail_actions(env, start, parameters):
    """Yield the two smooth target transitions, then hold to the horizon."""
    q1, q2 = start.copy(), start.copy()
    q1[:5] += parameters[:5]
    q2[:5] += parameters[5:10]
    q1[5], q2[5] = parameters[10:12]
    q1 = np.clip(q1, env.action_space.low, env.action_space.high)
    q2 = np.clip(q2, env.action_space.low, env.action_space.high)
    n1, n2 = int(parameters[12]), int(parameters[13])
    if n1 <= 0 or n2 <= 0 or n1 + n2 > TAIL_STEPS:
        raise ValueError("Candidate durations exceed the available episode horizon")
    previous = start.copy()
    for target, count in ((q1, n1), (q2, n2), (q2, TAIL_STEPS - n1 - n2)):
        for index in range(count):
            fraction = (index + 1) / count
            fraction = fraction * fraction * (3 - 2 * fraction)
            yield np.clip(
                previous + fraction * (target - previous),
                env.action_space.low, env.action_space.high,
            )
        previous = target


def evaluate_candidate(prefix_env, parameters):
    # This is a separate planning simulation. The physical prefix environment
    # and its MjData are never changed by a candidate trial. The shared model
    # is read-only; Bench.step remains the sole dynamics implementation.
    planning = copy.copy(prefix_env)
    planning.data = copy.copy(prefix_env.data)
    start = prefix_env.data.qpos[prefix_env.addr].copy()
    max_bottom, bilateral_steps, actions = -0.02, 0, []
    success = False
    for action in tail_actions(planning, start, parameters):
        _, _, success, timeout, _ = planning.step(action)
        actions.append(action.copy())
        bottom, contacts = state_metrics(planning)
        if all(contacts):
            bilateral_steps += 1
            max_bottom = max(max_bottom, bottom)
        if success or timeout:
            break
    return {
        "success": bool(success),
        "steps": planning.steps,
        "max_bilateral_bottom_m": max_bottom,
        "bilateral_contact_steps": bilateral_steps,
        "score": max_bottom + 1e-6 * bilateral_steps,
    }, actions


def verify_actions(seed, actions):
    """Perform an independent complete physical rollout, recording its state."""
    env = Bench("lift")
    env.reset(seed=seed)
    bottom, contacts = state_metrics(env)
    trace = {
        "qpos": [env.data.qpos.copy()], "qvel": [env.data.qvel.copy()],
        "time": [env.data.time], "bottom": [bottom], "contacts": [contacts],
        "actions": [],
    }
    success = False
    try:
        for action in actions:
            _, _, success, timeout, _ = env.step(action)
            trace["actions"].append(np.asarray(action).copy())
            bottom, contacts = state_metrics(env)
            trace["qpos"].append(env.data.qpos.copy())
            trace["qvel"].append(env.data.qvel.copy())
            trace["time"].append(env.data.time)
            trace["bottom"].append(bottom)
            trace["contacts"].append(contacts)
            if success or timeout:
                break
        return {
            "seed": seed, "success": bool(success), "steps": env.steps,
            "final_bottom_m": bottom, "final_contacts": contacts,
            "method": "fresh Bench.reset followed only by Bench.step(actions)",
        }, trace
    finally:
        env.close()


def provenance():
    paths = (
        "tasks/lift/search.py", "tasks/lift/expert.py", "tasks/lift/grasp.py",
        "project/env.py", "project/scene.py", "project/cameras.py",
        "project/joints.py", "assets/so101.zip", "uv.lock",
    )
    return {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "author": "B (Codex assisted)",
        "system": platform.platform(), "python": platform.python_version(),
        "packages": {name: version(name) for name in ("mujoco", "numpy", "gymnasium")},
        "source_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in paths
        },
    }


def search(args):
    env = Bench("lift")
    observation, _ = env.reset(seed=args.seed)
    prefix = []
    try:
        for _ in range(PREFIX_STEPS):
            action = prefix_action(env, observation)
            prefix.append(action.copy())
            observation, _, success, timeout, _ = env.step(action)
            if success or timeout:
                raise RuntimeError("Expert prefix terminated before the planning boundary")
        rng = np.random.default_rng(args.search_seed)
        candidates = np.clip(
            rng.normal(MEAN, SCALE, (args.attempts, len(MEAN))), LOW, HIGH
        )
        trials, winner, verified, trace = [], None, None, None
        for index, parameters in enumerate(candidates):
            metrics, tail = evaluate_candidate(env, parameters)
            trials.append({"candidate_index": index, "parameters": parameters.tolist(), **metrics})
            print(
                f"candidate={index} success={metrics['success']} "
                f"bilateral_bottom={metrics['max_bilateral_bottom_m']:.6f} m",
                flush=True,
            )
            if metrics["success"]:
                verified, trace = verify_actions(args.seed, prefix + tail)
                if not verified["success"]:
                    raise AssertionError("Successful planning candidate failed independent full replay")
                winner = index
                break
    finally:
        env.close()
    result = {
        "task": "lift", "method": "single-batch model-based random shooting",
        "provenance": provenance(),
        "config": {
            "seed": args.seed, "search_seed": args.search_seed,
            "maximum_candidates": args.attempts, "prefix_steps": PREFIX_STEPS,
            "mean": MEAN.tolist(), "scale": SCALE.tolist(),
            "parameter_low": LOW.tolist(), "parameter_high": HIGH.tolist(),
            "parameter_order": "delta_pose1[5], delta_pose2[5], gripper1, gripper2, steps1, steps2",
        },
        "attempts": trials, "winning_candidate_index": winner,
        "success": winner is not None, "verification": verified,
    }
    if winner is not None and args.trajectory:
        args.trajectory.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            args.trajectory, seed=np.int64(args.seed), success=np.bool_(True),
            **{key: np.asarray(value) for key, value in trace.items()},
        )
        result["trajectory"] = {
            "path": str(args.trajectory),
            "sha256": hashlib.sha256(args.trajectory.read_bytes()).hexdigest(),
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"verified_success={result['success']}; saved {args.out}")
    return result["success"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0, help="development episode seed")
    parser.add_argument("--search-seed", type=int, default=82)
    parser.add_argument("--attempts", type=int, default=64, help="stop at first verified success")
    parser.add_argument("--out", type=Path, default=Path("runs/lift-search.json"))
    parser.add_argument("--trajectory", type=Path, help="optional complete, replayable NPZ")
    args = parser.parse_args()
    if args.seed < 0 or args.search_seed < 0 or args.attempts <= 0:
        parser.error("seeds must be nonnegative and --attempts must be positive")
    raise SystemExit(0 if search(args) else 1)


if __name__ == "__main__":
    main()
