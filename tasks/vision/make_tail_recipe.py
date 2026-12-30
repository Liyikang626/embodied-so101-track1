"""Offline calibration script: record the Lift-tail lifting primitive as a tool-relative trajectory.

Run from the repository root: ``uv run --locked python tasks/vision/make_tail_recipe.py``.
It uses the privileged expert in the simulator ONLY to produce a fixed constant
asset; the deployable policy loads the resulting .npz and never touches the env.

Runs the privileged right-arm pick + Lift tail in the sort bench for seed 1000
(red cube at ~0.303, 0.264) and stores, for each of the 75 tail control steps,
the gripper-link pose relative to the pose at step 135 and the commanded jaw
opening.  The resulting ``tasks/vision/tail_recipe.npz`` is a fixed calibrated
constant loaded by the deployable Sort policy (no simulator access at runtime).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
from project.env import Bench
from tasks.vision.robot import RobotModel, interp_rows
from tasks.vision.pick import PickPlan
from tasks.lift.expert import (TAIL_ARM_OFFSETS, TAIL_GRIPPER, TAIL_END_FRACTION, TAIL_JAW_MARGIN)

T = 210
robot = RobotModel("sort")

def fk(q, side):
    robot.set_state(q)
    b = robot.data.body(robot.model.body(f"{side}_gripper_link").id)
    return b.xpos.copy(), b.xmat.reshape(3, 3).copy()

env = Bench("sort"); env.reset(seed=1000)
red = env.data.body("red").xpos.copy()
q0 = env.data.qpos[env.addr].copy()
plan = PickPlan(robot, "right", q0, red[:2])
rows = np.vstack([plan.approach_rows(50), plan.descend_rows(55), plan.close_rows(30, total=50)])
for r in rows:
    env.step(np.clip(robot.joints.to_radians(robot.joints.to_native(r)), robot.joints.low, robot.joints.high))
q135 = env.data.qpos[env.addr].copy()
p0, R0 = fk(q135, "right")
arm = robot.arm_actuators["right"]; grip = robot.gripper_actuator["right"]
t0 = q135.copy(); t0[arm] += TAIL_ARM_OFFSETS[0]; t0[grip] = TAIL_GRIPPER[0]; t0 = np.clip(t0, robot.low, robot.high)
t1 = q135.copy(); t1[arm] += TAIL_ARM_OFFSETS[1]; t1[grip] = TAIL_GRIPPER[1]; t1 = np.clip(t1, robot.low, robot.high)
second = t0 + TAIL_END_FRACTION * (t1 - t0); second[grip] -= TAIL_JAW_MARGIN; second = np.clip(second, robot.low, robot.high)
tail = np.vstack([interp_rows(robot, q135, t0, 37, compensate=False), interp_rows(robot, t0, second, 70, compensate=False)])
rel_p, rel_R, grip_cmd = [], [], []
for r in tail[:T - 135]:
    env.step(np.clip(robot.joints.to_radians(robot.joints.to_native(r)), robot.joints.low, robot.joints.high))
    q = env.data.qpos[env.addr].copy()
    p, R = fk(q, "right")
    rel_p.append(R0.T @ (p - p0))
    rel_R.append(R0.T @ R)
    grip_cmd.append(float(r[grip]))
out = "tasks/vision/tail_recipe.npz"
np.savez(out, rel_p=np.array(rel_p), rel_R=np.array(rel_R), grip_cmd=np.array(grip_cmd))
print("saved", out, "steps", len(rel_p), "final red", env.data.body("red").xpos.round(4),
      "contacts", env.contact("red", "right_gripper_link"), env.contact("red", "right_moving_jaw_so101_v1_link"))
