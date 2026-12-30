"""Expert-style pick primitives driven by visual cube estimates."""

import numpy as np

from .robot import (
    CLOSED_GRIPPER,
    GRASP_POINT,
    OPEN_GRIPPER,
    RobotModel,
    interp_rows,
    smoothstep,
)

PREGRASP_HEIGHT = 0.075
LIFT_HEIGHT = 0.080
CUBE_Z = 0.015


class PickPlan:
    """IK chain and staged trajectory for one grasp, seeded at a measured pose.

    All rows are full ``nu``-dimensional joint targets in radians for the
    private kinematic model; other-arm joints are held at ``start`` with
    gravity feed-forward.
    """

    def __init__(self, robot: RobotModel, side, start, cube_xy,
                 grasp_point=GRASP_POINT, approach=(0.0, 0.0, -1.0),
                 closing_axis=(1.0, 0.0, 0.0), pregrasp=PREGRASP_HEIGHT):
        self.robot = robot
        self.side = side
        self.approach_dir = tuple(float(v) for v in approach)
        self.closing_dir = tuple(float(v) for v in closing_axis)
        self.start = np.asarray(start, dtype=np.float64).copy()
        self.center_xy = np.asarray(cube_xy, dtype=np.float64)
        center = np.array([self.center_xy[0], self.center_xy[1], CUBE_Z])
        self.center = center
        self.grasp_point = grasp_point
        self.pregrasp = float(pregrasp)
        self.ik_errors = []
        # Same chain as tasks.lift.expert: pre-grasp, descend, close.
        res_a = robot.solve(
            side, center + [0, 0, self.pregrasp], seed=self.start,
            gripper=OPEN_GRIPPER, local_point=grasp_point,
            approach=self.approach_dir, closing_axis=self.closing_dir,
        )
        res_d = robot.solve(
            side, center, seed=res_a.action,
            gripper=OPEN_GRIPPER, local_point=grasp_point,
            approach=self.approach_dir, closing_axis=self.closing_dir,
        )
        res_c = robot.solve(
            side, center, seed=res_d.action,
            gripper=CLOSED_GRIPPER, local_point=grasp_point,
            approach=self.approach_dir, closing_axis=self.closing_dir,
        )
        self.ik_errors = [
            (r.position_error_m, r.orientation_error_rad, r.converged)
            for r in (res_a, res_d, res_c)
        ]
        self.approach_action = res_a.action.copy()
        self.descend = res_d.action.copy()
        self.close = res_c.action.copy()
        self.previous = self.descend.copy()

    def approach_rows(self, steps):
        return interp_rows(
            self.robot, self.start, self.approach_action, steps,
            compensate=True, sides=[self.side],
        )

    def descend_rows(self, steps, height=None):
        if height is None:
            height = self.pregrasp
        rows = []
        for i in range(steps):
            f = smoothstep((i + 1) / steps)
            z = CUBE_Z + height * (1 - f)
            res = self.robot.solve(
                self.side, [self.center_xy[0], self.center_xy[1], z],
                seed=self.previous, gripper=OPEN_GRIPPER,
                local_point=self.grasp_point, approach=self.approach_dir,
                closing_axis=self.closing_dir,
            )
            self.previous = res.action.copy()
            rows.append(self.robot.compensate(self.previous, sides=[self.side]))
        return np.array(rows)

    def close_rows(self, steps, total=50, start_fraction=0.0):
        """Close from the current opening to CLOSED over ``total`` steps."""
        rows = []
        for i in range(steps):
            f = smoothstep((start_fraction * total + i + 1) / total)
            opening = OPEN_GRIPPER + f * (CLOSED_GRIPPER - OPEN_GRIPPER)
            res = self.robot.solve(
                self.side, self.center, seed=self.previous,
                gripper=opening, local_point=self.grasp_point,
                approach=self.approach_dir, closing_axis=self.closing_dir,
            )
            self.previous = res.action.copy()
            rows.append(self.robot.compensate(self.previous, sides=[self.side]))
        return np.array(rows)

    def lift_rows(self, steps, height=LIFT_HEIGHT, opening=CLOSED_GRIPPER,
                  start_fraction=0.0, end_fraction=1.0):
        """Vertical Cartesian lift of the grasp point, seeding the IK branch."""
        rows = []
        for i in range(steps):
            f = start_fraction + (end_fraction - start_fraction) * smoothstep(
                (i + 1) / steps
            )
            z = CUBE_Z + height * f
            res = self.robot.solve(
                self.side, [self.center_xy[0], self.center_xy[1], z],
                seed=self.previous, gripper=opening,
                local_point=self.grasp_point, approach=self.approach_dir,
                closing_axis=self.closing_dir,
            )
            self.previous = res.action.copy()
            rows.append(self.robot.compensate(self.previous, sides=[self.side]))
        return np.array(rows)

    def move_rows(self, steps, target_xyz, opening=CLOSED_GRIPPER,
                  local_point=None, compensate=True, approach=None,
                  closing_axis=(1.0, 0.0, 0.0), rate=None):
        """Cartesian move of the grasp point to ``target_xyz`` (IK per step).

        With ``rate`` the per-step joint change is limited like a rate-limited
        servo, lengthening the chunk if needed.
        """
        local = self.grasp_point if local_point is None else local_point
        target = np.asarray(target_xyz, dtype=np.float64)
        rows = []
        q = self.previous.copy()
        for i in range(steps):
            f = smoothstep((i + 1) / steps)
            point = self.previous_point + f * (target - self.previous_point)
            kwargs = {}
            if approach is not None:
                kwargs["approach"] = approach
            if closing_axis is not None:
                kwargs["closing_axis"] = closing_axis
            res = self.robot.solve(
                self.side, point, seed=q, gripper=opening,
                local_point=local, **kwargs,
            )
            desired = res.action
            if rate is not None:
                arm = self.robot.arm_actuators[self.side]
                dq = desired[arm] - q[arm]
                m = float(np.max(np.abs(dq)))
                if m > rate:
                    desired = q.copy()
                    desired[arm] = q[arm] + dq * (rate / m)
                    desired[self.robot.gripper_actuator[self.side]] = opening
            q = desired
            rows.append(
                self.robot.compensate(q, sides=[self.side])
                if compensate else np.clip(q, self.robot.low, self.robot.high)
            )
        self.previous = q
        return np.array(rows)

    # Track the IK target point for Cartesian moves; updated by callers that
    # know the current grasp point (see ``set_point``).
    previous_point = None

    def set_point(self, xyz):
        self.previous_point = np.asarray(xyz, dtype=np.float64)
