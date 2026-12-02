"""Replay a Lift trajectory and audit the actual forces at a chosen frame.

Example:
    python -m tasks.lift.contact_audit --trajectory trace.npz --out contacts.json --step 190

Use --first-bilateral to inspect the first frame with both jaws in contact.
The audit only resets the shared Bench and replays its recorded actions. It
does not restore saved qpos, change contact parameters, or run the expert.
"""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform

import mujoco as mj
import numpy as np

from project.env import Bench
from project.scene import HALF


ROOT = Path(__file__).resolve().parents[2]
JAWS = ("right_gripper_link", "right_moving_jaw_so101_v1_link")


def _force_on_body(env, contact_index, body_id):
    contact = env.data.contact[contact_index]
    body1, body2 = env.model.geom_bodyid[[contact.geom1, contact.geom2]]
    if body_id not in (body1, body2):
        raise ValueError("The requested body does not participate in this contact")
    wrench = np.zeros(6)
    mj.mj_contactForce(env.model, env.data, contact_index, wrench)
    # MuJoCo's contact normal points from geom1 toward geom2. The returned
    # contact-frame wrench acts on geom2; its opposite acts on geom1.
    # contact.frame stores the world-space contact axes as ROWS, so the
    # contact-to-world transform is frame.T, not frame.
    sign = 1 if body2 == body_id else -1
    force_world = sign * (contact.frame.reshape(3, 3).T @ wrench[:3])
    return force_world, wrench, sign


def _source_versions():
    paths = (
        "tasks/lift/contact_audit.py", "project/env.py", "project/scene.py",
        "project/cameras.py", "project/joints.py", "assets/so101.zip", "uv.lock",
    )
    return {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "system": platform.platform(),
        "python": platform.python_version(),
        "packages": {name: version(name) for name in ("mujoco", "numpy", "gymnasium")},
        "source_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in paths
        },
    }


def audit(trajectory, step=190, first_bilateral=False):
    """Return a JSON-ready audit after physical action replay, with no state edits."""
    trajectory = Path(trajectory)
    digest = hashlib.sha256(trajectory.read_bytes()).hexdigest()
    with np.load(trajectory, allow_pickle=False) as trace:
        seed_array = trace["seed"]
        if seed_array.shape != () or not np.issubdtype(seed_array.dtype, np.integer):
            raise ValueError("Trajectory seed must be an integer scalar")
        seed = int(seed_array)
        actions = np.asarray(trace["actions"], dtype=np.float64)
        if actions.ndim != 2 or not 1 <= len(actions) <= 300:
            raise ValueError("Trajectory actions must have shape (T, 6), with 1 <= T <= 300")
        if not np.isfinite(actions).all():
            raise ValueError("Trajectory actions must be finite")
        if not first_bilateral and not 1 <= step <= len(actions):
            raise ValueError(f"--step must be between 1 and {len(actions)}")

        env = Bench("lift")
        try:
            env.reset(seed=seed)
            if actions.shape[1:] != (env.model.nu,):
                raise ValueError("Trajectory action width does not match Bench('lift')")
            selected = None
            for index, action in enumerate(actions, start=1):
                _, _, success, timeout, _ = env.step(action)
                bilateral = all(env.contact("red", jaw) for jaw in JAWS)
                if (first_bilateral and bilateral) or (not first_bilateral and index == step):
                    selected = index
                    break
                if success or timeout:
                    break
            if selected is None:
                reason = "no bilateral contact" if first_bilateral else "episode ended before requested step"
                raise ValueError(f"Cannot select audit frame: {reason}")

            # A saved state is an integrity check, never the replay mechanism.
            replay_errors = {}
            for key, actual in (("qpos", env.data.qpos), ("qvel", env.data.qvel), ("time", env.data.time)):
                if key in trace:
                    expected = trace[key][selected]
                    error = float(np.max(np.abs(actual - expected)))
                    if not np.isfinite(error) or error > 1e-7:
                        raise ValueError(f"Replayed {key} differs from the trace at step {selected}: {error}")
                    replay_errors[key] = error

            red_id = env.model.body("red").id
            gripper = env.data.body("right_gripper_link")
            rotation = gripper.xmat.reshape(3, 3)
            rows = []
            sums = {jaw: np.zeros(3) for jaw in JAWS}
            for contact_index, contact in enumerate(env.data.contact):
                body_ids = env.model.geom_bodyid[[contact.geom1, contact.geom2]]
                body_names = [env.model.body(int(body_id)).name for body_id in body_ids]
                if red_id not in body_ids:
                    continue
                jaw = next((name for name in body_names if name in JAWS), None)
                if jaw is None:
                    continue
                force, wrench, sign = _force_on_body(env, contact_index, red_id)
                sums[jaw] += force
                rows.append({
                    "contact_index": contact_index,
                    "jaw_body": jaw,
                    "geom_ids_1_2": [int(contact.geom1), int(contact.geom2)],
                    "body_names_1_2": body_names,
                    "point_world_m": contact.pos.tolist(),
                    "point_gripper_local_m": (rotation.T @ (contact.pos - gripper.xpos)).tolist(),
                    "distance_m": float(contact.dist),
                    "counted_by_bench_contact": bool(contact.dist <= 0),
                    "friction_coefficients": contact.friction.tolist(),
                    "contact_frame_world_rows": contact.frame.reshape(3, 3).tolist(),
                    "wrench_on_geom2_contact_frame_N_Nm": wrench.tolist(),
                    "red_geom_sign": sign,
                    "force_on_red_world_N": force.tolist(),
                })

            red = env.data.body("red")
            bottom = red.xpos[2] - HALF * np.abs(red.xmat.reshape(3, 3)[2]).sum()
            total = sum(sums.values(), np.zeros(3))
            return {
                "trajectory": {"path": str(trajectory), "sha256": digest},
                "seed": seed,
                "step": selected,
                "selection": "first_bilateral" if first_bilateral else "requested_step",
                "simulation_time_s": float(env.data.time),
                "provenance": _source_versions(),
                "replay_max_absolute_error": replay_errors,
                "red_center_world_m": red.xpos.tolist(),
                "red_bottom_m": float(bottom),
                "bilateral_contact": all(env.contact("red", jaw) for jaw in JAWS),
                "satisfies_shared_criterion": bool(env.satisfies()),
                "force_convention": "F_on_red_world = sign * contact.frame.T @ contact_wrench[:3]; sign = +1 when red is geom2, -1 when red is geom1. Positive world z points upward. Only red-jaw contacts are summed; table contact and gravity are excluded.",
                "jaw_forces_on_red_world_N": {jaw: force.tolist() for jaw, force in sums.items()},
                "summed_jaw_force_on_red_world_N": total.tolist(),
                "summed_jaw_force_on_red_z_N": float(total[2]),
                "contacts": rows,
            }
        finally:
            env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trajectory", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--step", type=int, default=190, help="post-step frame index, from 1 through T")
    selection.add_argument("--first-bilateral", action="store_true")
    args = parser.parse_args()
    try:
        payload = audit(args.trajectory, args.step, args.first_bilateral)
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "out": str(args.out), "seed": payload["seed"], "step": payload["step"],
        "jaw_contacts": len(payload["contacts"]),
        "summed_jaw_force_on_red_world_N": payload["summed_jaw_force_on_red_world_N"],
    }, indent=2))


if __name__ == "__main__":
    main()
