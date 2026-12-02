"""Reusable privileged grasp kinematics for the shared SO-101 model.

All targets use metres and all actions use radians. IK runs on a separate
``MjData``; it never teleports the robot, edits a cube, or advances physics.
Only ``env.step(action)`` is allowed to move the real episode.
"""

from dataclasses import dataclass

import mujoco as mj
import numpy as np


ARM_JOINTS = (
    "shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll",
)
# The dummy gripper_frame_link is on the fixed finger's inner surface.
# A nominal 30 mm cube centre lies 15 mm further along gripper local +x.
# This is a visual-mesh reference: the collision convex hull changes the pad
# plane and force direction, which must be checked in actual rollouts.
FIXED_INNER_X = -0.0079
CUBE_HALF = 0.015
GRASP_LOCAL = np.array([FIXED_INNER_X + CUBE_HALF, -0.000218121, -0.090])
OPEN_GRIPPER = 0.65


@dataclass(frozen=True)
class IKResult:
    action: np.ndarray
    position_error_m: float
    orientation_error_rad: float
    iterations: int
    converged: bool


def _unit(vector):
    vector = np.asarray(vector, dtype=np.float64)
    norm = np.linalg.norm(vector)
    if vector.shape != (3,) or not np.isfinite(vector).all() or norm < 1e-10:
        raise ValueError("Expected a finite, nonzero 3-vector")
    return vector / norm


def _rotation_error(current, desired):
    """World-frame logarithm of desired @ current.T, with a short quaternion."""
    quaternion = np.empty(4)
    mj.mju_mat2Quat(quaternion, (desired @ current.T).reshape(9))
    if quaternion[0] < 0:
        quaternion *= -1
    length = np.linalg.norm(quaternion[1:])
    if length < 1e-12:
        return 2 * quaternion[1:]
    return quaternion[1:] * (2 * np.arctan2(length, quaternion[0]) / length)


class GraspIK:
    """Position/orientation DLS IK, usable on either arm by C and D as well.

    ``solve`` returns a complete action in the environment's actuator order;
    all joints on the other arm are preserved. ``approach`` is the direction
    in which the fingers point (local -z), not the gripper body's +z axis.
    ``closing_axis`` is the fixed-to-moving jaw normal (local +x). Its default
    aligns the jaws with an axis-aligned cube, keeping the 15 mm half-width
    used in ``GRASP_LOCAL`` valid.
    """

    def __init__(self, env, side="right"):
        if side not in ("left", "right"):
            raise ValueError("side must be left or right")
        self.env = env
        self.model = env.model
        self.scratch = mj.MjData(self.model)
        self.body_id = self.model.body(f"{side}_gripper_link").id
        self.arm_actuators = np.array([
            self.model.actuator(f"{side}_{name}").id for name in ARM_JOINTS
        ])
        joints = self.model.actuator_trnid[self.arm_actuators, 0]
        self.qpos_indices = self.model.jnt_qposadr[joints]
        self.dof_indices = self.model.jnt_dofadr[joints]
        self.gripper_actuator = self.model.actuator(f"{side}_gripper").id
        all_joints = self.model.actuator_trnid[:, 0]
        self.action_qpos = self.model.jnt_qposadr[all_joints]
        self.low, self.high = self.model.jnt_range[all_joints].T.copy()
        self.jacp = np.zeros((3, self.model.nv))
        self.jacr = np.zeros((3, self.model.nv))

    def solve(
        self,
        cube_center,
        seed_action=None,
        gripper=OPEN_GRIPPER,
        approach=(0.0, 0.0, -1.0),
        closing_axis=(1.0, 0.0, 0.0),
        local_point=GRASP_LOCAL,
        max_iterations=100,
        position_tolerance=0.001,
        orientation_tolerance=0.025,
        orientation_weight=0.08,
        damping=0.003,
        max_joint_step=0.18,
    ):
        """Place the grasp point at ``cube_center`` with bounded joint targets.

        ``seed_action`` can be a previous IK solution to keep a Cartesian path
        on the same branch. Failure to converge is reported explicitly; a
        clipped best-effort action is still returned for diagnostics.
        """
        target = np.asarray(cube_center, dtype=np.float64)
        point_local = np.asarray(local_point, dtype=np.float64)
        if target.shape != (3,) or not np.isfinite(target).all():
            raise ValueError("cube_center must be a finite 3-vector")
        if point_local.shape != (3,) or not np.isfinite(point_local).all():
            raise ValueError("local_point must be a finite 3-vector")
        z_axis = -_unit(approach)
        x_axis = _unit(closing_axis)
        x_axis = _unit(x_axis - np.dot(x_axis, z_axis) * z_axis)
        desired = np.column_stack((x_axis, np.cross(z_axis, x_axis), z_axis))

        action = np.asarray(
            self.env.data.qpos[self.action_qpos] if seed_action is None else seed_action,
            dtype=np.float64,
        ).copy()
        if action.shape != (self.model.nu,) or not np.isfinite(action).all():
            raise ValueError("seed_action must match the environment action shape")
        action = np.clip(action, self.low, self.high)
        action[self.gripper_actuator] = np.clip(
            gripper, self.low[self.gripper_actuator], self.high[self.gripper_actuator]
        )
        self.scratch.qpos[:] = self.env.data.qpos
        self.scratch.qvel[:] = 0
        best = None
        for iteration in range(max_iterations + 1):
            self.scratch.qpos[self.action_qpos] = action
            mj.mj_forward(self.model, self.scratch)
            body = self.scratch.body(self.body_id)
            rotation = body.xmat.reshape(3, 3)
            point = body.xpos + rotation @ point_local
            delta_position = target - point
            delta_rotation = _rotation_error(rotation, desired)
            position_error = float(np.linalg.norm(delta_position))
            angle_error = float(np.linalg.norm(delta_rotation))
            score = position_error**2 + (orientation_weight * angle_error)**2
            converged = (
                position_error <= position_tolerance
                and angle_error <= orientation_tolerance
            )
            result = IKResult(
                action.copy(), position_error, angle_error, iteration, converged
            )
            if best is None or score < best[0]:
                best = score, result
            if converged:
                return result
            if iteration == max_iterations:
                break
            mj.mj_jac(
                self.model, self.scratch, self.jacp, self.jacr, point, self.body_id
            )
            jacobian = np.vstack((
                self.jacp[:, self.dof_indices],
                orientation_weight * self.jacr[:, self.dof_indices],
            ))
            residual = np.r_[delta_position, orientation_weight * delta_rotation]
            increment = np.linalg.solve(
                jacobian.T @ jacobian + damping**2 * np.eye(len(ARM_JOINTS)),
                jacobian.T @ residual,
            )
            scale = max(1.0, np.max(np.abs(increment)) / max_joint_step)
            action[self.arm_actuators] = np.clip(
                action[self.arm_actuators] + increment / scale,
                self.low[self.arm_actuators], self.high[self.arm_actuators],
            )
        return best[1]
