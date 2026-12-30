"""Kinematic helpers shared by the geometric RGB controllers.

Only a private ``MjData`` of the shared bench model is used for damped
least-squares IK, gravity feed-forward and course-unit conversion.  Nothing
here advances physics or reads object/contact state from the live episode.
"""

import mujoco as mj
import numpy as np

from project.joints import JointMap
from project.scene import make_scene
from tasks.lift.grasp import GRASP_LOCAL, OPEN_GRIPPER, GraspIK

CLOSED_GRIPPER = 0.20
# Tuned grasp point: nominal mesh pad offset plus the collision-hull bias.
GRASP_POINT = GRASP_LOCAL + np.array([0.010, 0.0, -0.003])


def smoothstep(fraction):
    fraction = np.clip(fraction, 0.0, 1.0)
    return fraction * fraction * (3 - 2 * fraction)


class RobotModel:
    """Private kinematic model plus mapping between radians and course units."""

    def __init__(self, task):
        self.task = task
        self.model = make_scene(task)
        self.joints = JointMap(task, self.model)
        self.data = mj.MjData(self.model)
        self.sides = ("left", "right") if task == "sort" else ("right",)
        self.nu = self.model.nu
        self.action_qpos = self.model.jnt_qposadr[
            self.model.actuator_trnid[:, 0]
        ]
        self.arm_actuators = {
            side: np.array(
                [
                    self.model.actuator(f"{side}_{n}").id
                    for n in (
                        "shoulder_pan", "shoulder_lift", "elbow_flex",
                        "wrist_flex", "wrist_roll",
                    )
                ]
            )
            for side in self.sides
        }
        self.gripper_actuator = {
            side: self.model.actuator(f"{side}_gripper").id for side in self.sides
        }
        self.ik = {side: GraspIK(self, side=side) for side in self.sides}
        self.gain = self.model.actuator_gainprm[:, 0].copy()
        self.low, self.high = self.model.jnt_range[
            self.model.actuator_trnid[:, 0]
        ].T.copy()

    # -- course units -----------------------------------------------------
    def state_radians(self, state):
        if self.task == "sort":
            if "arm" in state:
                native = np.asarray(state["arm"], dtype=np.float64)
            else:
                native = np.concatenate([
                    np.asarray(state["left_arm"], dtype=np.float64),
                    np.asarray(state["right_arm"], dtype=np.float64),
                ])
        else:
            native = np.asarray(state["right_arm"], dtype=np.float64)
        return self.joints.to_radians(native)

    def to_native(self, chunk_radians):
        chunk = np.asarray(chunk_radians, dtype=np.float64)
        if chunk.ndim == 1:
            chunk = chunk[None, :]
        return np.stack([self.joints.to_native(row) for row in chunk])

    # -- kinematics -------------------------------------------------------
    def set_state(self, q_radians):
        self.data.qpos[self.action_qpos] = q_radians
        self.data.qvel[:] = 0
        mj.mj_forward(self.model, self.data)

    def solve(self, side, target, seed, gripper, local_point=GRASP_POINT, **kwargs):
        return self.ik[side].solve(
            np.asarray(target, dtype=np.float64),
            seed_action=seed,
            gripper=gripper,
            local_point=local_point,
            **kwargs,
        )

    def compensate(self, action, sides=None):
        """Add gravity/bias feed-forward like the privileged Lift expert."""
        action = np.asarray(action, dtype=np.float64).copy()
        self.data.qpos[self.action_qpos] = action
        self.data.qvel[:] = 0
        mj.mj_forward(self.model, self.data)
        for side in (self.sides if sides is None else sides):
            arm = self.arm_actuators[side]
            dofs = self.ik[side].dof_indices
            action[arm] += self.data.qfrc_bias[dofs] / self.gain[arm]
        return np.clip(action, self.low, self.high)


def interp_rows(robot, begin, target, n, compensate=False, sides=None):
    """Smoothstep joint interpolation from begin to target over n steps."""
    begin = np.asarray(begin, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    rows = []
    for i in range(n):
        f = smoothstep((i + 1) / n)
        action = begin + f * (target - begin)
        if compensate:
            action = robot.compensate(action, sides=sides)
        else:
            action = np.clip(action, robot.low, robot.high)
        rows.append(action)
    return np.array(rows)
