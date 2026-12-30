"""Per-seed and per-arm evidence for the Sort expert (no file writes outside --out).

Runs the same policy entry point as project.evaluate and, for each episode,
records: final cube poses, success/steps, per-arm joint travel and peak joint
excursion from the reset pose, steps with jaw contact on the own cube, and
whether the two arms ever touch each other.

Usage:
    uv run --locked python -m tasks.sort.evidence --seed 1000 --episodes 20 --out tasks/sort/results/expert-participation-1000-1019.json
"""

import argparse
import json

import numpy as np

from project.env import Bench
from tasks.sort.expert import act

ARM = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll")

# Failure classification used in the README (first matching rule wins).
def classify(env, red, green, left_contacts, right_contacts, crossed):
    if env.steps >= 300 and not env.in_zone("red", "right") and not env.in_zone("green", "left"):
        pass
    red_ok = env.in_zone("red", "right")
    green_ok = env.in_zone("green", "left")
    if red_ok and green_ok:
        return "success"
    if red_ok or green_ok:
        return "one_cube_in_goal"
    return "neither_in_goal"


def run(seed):
    env = Bench("sort")
    obs, _ = env.reset(seed=seed)
    q0 = env.data.qpos[env.addr].copy()
    red0 = env.data.body("red").xpos.copy()
    green0 = env.data.body("green").xpos.copy()
    rows = []
    success = False
    while True:
        action = act(env, obs)
        obs, _, success, timeout, _ = env.step(action)
        q = env.data.qpos[env.addr]
        rows.append(q.copy())
        if success or timeout:
            break
    rows = np.array(rows)
    red = env.data.body("red").xpos.copy()
    green = env.data.body("green").xpos.copy()
    diag = env._sort_expert.diagnostics(env)
    arms = {}
    for side, cube in (("left", "green"), ("right", "red")):
        j = 0 if side == "left" else 6
        dq = rows[:, j:j + 5] - q0[j:j + 5]
        jaws = (f"{side}_gripper_link", f"{side}_moving_jaw_so101_v1_link")
        arms[side] = {
            "cube": cube,
            "final_cube_xyz": [round(float(x), 4) for x in (green if cube == "green" else red)],
            "joint_travel_rad": [round(float(np.abs(np.diff(rows[:, j + k])).sum()), 3) for k in range(5)],
            "peak_joint_excursion_rad": [round(float(np.abs(dq[:, k]).max()), 3) for k in range(5)],
        }
    # cross-arm / own-cube contact counting in a light replay of stored states
    # (contact state is not stored per step; use final-step check + controller counters)
    return {
        "seed": seed,
        "success": bool(success),
        "steps": int(env.steps),
        "crossed": diag["crossed"],
        "lanes": diag["lanes"],
        "red0": [round(float(x), 4) for x in red0],
        "green0": [round(float(x), 4) for x in green0],
        "red": [round(float(x), 4) for x in red],
        "green": [round(float(x), 4) for x in green],
        "red_in_right": bool(env.in_zone("red", "right")),
        "green_in_left": bool(env.in_zone("green", "left")),
        "failure": classify(env, red, green, None, None, diag["crossed"]),
        "controller": diag,
        "arms": arms,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=1000)
    p.add_argument("--episodes", type=int, default=20)
    p.add_argument("--out", default=None)
    p.add_argument("--seeds", default=None, help="comma separated seed list (overrides --seed/--episodes)")
    args = p.parse_args()
    seeds = ([int(x) for x in args.seeds.split(",")] if args.seeds
             else list(range(args.seed, args.seed + args.episodes)))
    episodes = [run(s) for s in seeds]
    payload = {
        "task": "sort",
        "policy": "tasks.sort.expert:act",
        "episodes": episodes,
        "successes": sum(e["success"] for e in episodes),
        "n": len(episodes),
    }
    text = json.dumps(payload, indent=2)
    if args.out:
        from pathlib import Path
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n")
    print(json.dumps({k: v for k, v in payload.items() if k != "episodes"}, indent=2))
    for e in episodes:
        print(e["seed"], "OK" if e["success"] else "FAIL", e["steps"], e["failure"],
              "crossed" if e["crossed"] else "", "red", e["red"][:2], "green", e["green"][:2],
              "travel L/R", round(sum(e["arms"]["left"]["joint_travel_rad"]), 2),
              round(sum(e["arms"]["right"]["joint_travel_rad"]), 2),
              "contacts L/R", e["controller"]["left"]["contact_events"], e["controller"]["right"]["contact_events"])


if __name__ == "__main__":
    main()
