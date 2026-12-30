"""Geometric RGB Lift policy (deployable: RGB + joint state + prompt only).

At the first step the red cube is segmented in the calibrated front RGB and
mapped to table coordinates.  A fixed expert IK schedule (approach, descend,
close) is planned from that estimate and executed open-loop.  At step 170 the
measured joint state is observed again and the contact-preserving wrist
reorientation + retract (the same relative offsets as the privileged Lift
expert) is applied.  Only two camera frames per episode are needed.
"""

import numpy as np

from tasks.lift.expert import (
    TAIL_ARM_OFFSETS,
    TAIL_DURATIONS,
    TAIL_END_FRACTION,
    TAIL_GRIPPER,
    TAIL_JAW_MARGIN,
)
from tasks.vision.pick import PickPlan
from tasks.vision.robot import RobotModel, interp_rows
from tasks.vision.segment import locate

APPROACH_STEPS = 70
DESCEND_STEPS = 70
CLOSE_TOTAL = 50
CLOSE_STEPS = 30
TAIL_START_STEP = 170  # same switch step as tasks.lift.expert.LiftExpert
EPISODE_LIMIT = 300


class Policy:
    image_keys = ("front",)

    def __init__(self):
        self.robot = RobotModel("lift")
        self.reset()

    def reset(self):
        self.step = 0
        self.last_action = None

    def get_action(self, observation):
        state = self.robot.state_radians(observation["state"])
        if self.step == 0:
            rows = self._start(observation["images"]["front"], state)
        elif self.step == TAIL_START_STEP:
            rows = self._tail(state)
        else:  # defensive: hold the last commanded target
            rows = np.tile(self.last_action, (max(1, EPISODE_LIMIT - self.step), 1))
        self.step += len(rows)
        self.last_action = rows[-1]
        return self.robot.to_native(rows).astype("float32")

    get_actions = get_action

    def _start(self, image, state):
        estimate = locate(image, "red")
        if estimate is None:
            # No red blob: keep the arm still and wait for the next observation.
            return np.tile(state, (1, 1))
        self.estimate = estimate
        plan = PickPlan(self.robot, "right", state, estimate["xy"])
        rows = np.vstack([
            plan.approach_rows(APPROACH_STEPS),
            plan.descend_rows(DESCEND_STEPS),
            plan.close_rows(CLOSE_STEPS, total=CLOSE_TOTAL),
        ])
        assert len(rows) == TAIL_START_STEP - self.step
        return rows

    def _tail(self, measured):
        robot = self.robot
        side = "right"
        arm = robot.arm_actuators[side]
        grip = robot.gripper_actuator[side]
        tail_start = np.asarray(measured, dtype=np.float64).copy()
        targets = []
        for offset, opening in zip(TAIL_ARM_OFFSETS, TAIL_GRIPPER):
            target = tail_start.copy()
            target[arm] += offset
            target[grip] = opening
            targets.append(np.clip(target, robot.low, robot.high))
        first, second = targets
        second = first + TAIL_END_FRACTION * (second - first)
        second[grip] -= TAIL_JAW_MARGIN
        targets[1] = np.clip(second, robot.low, robot.high)
        reorient, retract = TAIL_DURATIONS
        rows = [
            interp_rows(robot, tail_start, targets[0], reorient, compensate=False),
            interp_rows(robot, targets[0], targets[1], retract, compensate=False),
        ]
        used = TAIL_START_STEP + reorient + retract
        if used < EPISODE_LIMIT:
            rows.append(np.tile(targets[1], (EPISODE_LIMIT - used, 1)))
        return np.vstack(rows)
