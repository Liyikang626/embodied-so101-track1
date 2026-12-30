"""Geometric RGB Stack policy (deployable: RGB + joint state + prompt only).

Pipeline (three front-camera observations per episode):
1. Step 0: segment red and green cubes in the calibrated front RGB; map both
   to table coordinates.  Plan a compressed Lift-style pick of the red cube:
   approach (50), descend (55), close (30) -> 135 steps.
2. Step 135: observe the measured joint state.  Run the Lift expert's
   contact-preserving wrist reorientation (37 steps) followed by the first 38
   steps of its retract, which squeezes the jaws and lifts the cube to about
   80-110 mm.  Takeover step: 210.
3. Step 210: observe the measured joint state again; reconstruct the gripper
   link pose and therefore the held cube centre kinematically.  Execute a
   fixed-duration Cartesian trajectory: rise to the transport height, sweep
   above the estimated green cube, dwell, descend to stacking height, open
   the jaws, retreat upward and hold.

No physics, contact or object pose is read.  The held-cube offset in the
gripper frame is modelled as a calibrated linear function of the jaw opening
(``HELD_FLOOR`` + ``HELD_SLOPE`` * (opening - 0.20)); it was fitted offline on
ground-truth simulation rollouts and never read from the simulator at runtime.
"""

import numpy as np

from tasks.lift.expert import (
    TAIL_ARM_OFFSETS,
    TAIL_END_FRACTION,
    TAIL_GRIPPER,
    TAIL_JAW_MARGIN,
)
from tasks.vision.pick import PickPlan
from tasks.vision.robot import RobotModel, interp_rows, smoothstep
from tasks.vision.segment import locate

SIDE = "right"
EPISODE_LIMIT = 300

# Pick prefix (compressed from the Lift expert schedule).
APPROACH_STEPS = 50
DESCEND_STEPS = 55
CLOSE_STEPS = 30
CLOSE_TOTAL = 50
REORIENT_FULL = 37
RETRACT_FULL = 70
RETRACT_PARTIAL = 38
REORIENT_START = APPROACH_STEPS + DESCEND_STEPS + CLOSE_STEPS       # 135
TAKEOVER_STEP = REORIENT_START + REORIENT_FULL + RETRACT_PARTIAL    # 210

# Held-cube offset in the right_gripper_link frame as a function of the jaw
# opening (rad, measured).  Fitted offline on ground-truth rollouts.
HELD_FLOOR = np.array([0.0053, -0.0093, -0.1099])
HELD_SLOPE = np.array([0.0541, 0.0, 0.0959])
HELD_OPENING_REF = 0.20
OPENING_LAG = 0.13   # first-order jaw tracking filter for the opening model

# Transport / placement parameters (fixed-duration Cartesian trajectory).
CLOSE_RATE = 0.006   # jaw tightening per step while carrying
GRIP_FLOOR = 0.225
LIFT_Z = 0.090       # transport height of the red cube centre
LIFT_SPEED = 0.004   # m per step
SWEEP_SPEED = 0.004  # m per step
DOWN_SPEED = 0.0025  # m per step
MIN_LIFT_STEPS = 8
MIN_DWELL = 6
OPEN_STEPS = 6
RETREAT_STEPS = 6
RETREAT_HEIGHT = 0.080
PLACE_EXTRA = 0.001
OPEN_GRIPPER = 0.65
STACK_Z = 0.015 + 0.030  # red cube centre when stacked on a green cube


class Policy:
    image_keys = ("front",)

    def __init__(self):
        self.robot = RobotModel("stack")
        self.reset()

    def reset(self):
        self.step = 0
        self.last_cmd = None
        self.green_xy = None

    def get_action(self, observation):
        state = self.robot.state_radians(observation["state"])
        if self.step == 0:
            rows = self._start(observation["images"]["front"], state)
        elif self.step == REORIENT_START:
            rows = self._tail(state)
        elif self.step == TAKEOVER_STEP:
            rows = self._transport(state)
        else:  # defensive: hold the last commanded target
            rows = np.tile(self.last_cmd, (max(1, EPISODE_LIMIT - self.step), 1))
        self.step += len(rows)
        self.last_cmd = rows[-1].copy()
        return self.robot.to_native(rows).astype("float32")

    get_actions = get_action

    # -- phase 1-2: localise and pick -------------------------------------
    def _start(self, image, state):
        red = locate(image, "red")
        green = locate(image, "green")
        fallback = np.array([0.48, 0.25])
        if red is None:
            red = {"xy": fallback}
        if green is None:
            green = {"xy": fallback + [0.0, 0.03]}
        self.red_xy = red["xy"]
        self.green_xy = green["xy"]
        plan = PickPlan(self.robot, SIDE, state, self.red_xy)
        return np.vstack([
            plan.approach_rows(APPROACH_STEPS),
            plan.descend_rows(DESCEND_STEPS),
            plan.close_rows(CLOSE_STEPS, total=CLOSE_TOTAL),
        ])

    # -- phase 3: Lift-expert reorientation + partial retract ----------------
    def _tail(self, measured):
        robot = self.robot
        arm = robot.arm_actuators[SIDE]
        grip = robot.gripper_actuator[SIDE]
        start = np.asarray(measured, dtype=np.float64).copy()
        first = start.copy()
        first[arm] += TAIL_ARM_OFFSETS[0]
        first[grip] = TAIL_GRIPPER[0]
        first = np.clip(first, robot.low, robot.high)
        second = start.copy()
        second[arm] += TAIL_ARM_OFFSETS[1]
        second[grip] = TAIL_GRIPPER[1]
        second = np.clip(second, robot.low, robot.high)
        second = first + TAIL_END_FRACTION * (second - first)
        second[grip] -= TAIL_JAW_MARGIN
        second = np.clip(second, robot.low, robot.high)
        reorient = interp_rows(robot, start, first, REORIENT_FULL, compensate=False)
        retract = interp_rows(robot, first, second, RETRACT_FULL, compensate=False)
        return np.vstack([reorient, retract[:RETRACT_PARTIAL]])

    # -- phase 4: transport above green, place, open, retreat ---------------
    def _transport(self, state):
        robot = self.robot
        robot.set_state(state)
        body = robot.model.body(f"{SIDE}_gripper_link").id
        link = robot.data.body(body)
        rotation = link.xmat.reshape(3, 3).copy()
        approach = -rotation[:, 2]
        closing_axis = rotation[:, 0]
        grip = robot.gripper_actuator[SIDE]

        opening_meas = float(state[grip])
        local = HELD_FLOOR + HELD_SLOPE * (opening_meas - HELD_OPENING_REF)
        p0 = link.xpos + rotation @ local
        high_z = max(LIFT_Z, float(p0[2]))
        gx, gy = self.green_xy
        target_lift = np.array([p0[0], p0[1], high_z])
        target_above = np.array([gx, gy, high_z])
        target_place = np.array([gx, gy, STACK_Z + PLACE_EXTRA])
        target_retreat = target_place + np.array([0.0, 0.0, RETREAT_HEIGHT])

        rows = []
        q = np.asarray(state, dtype=np.float64).copy()
        opening = opening_meas
        point = p0.copy()

        def step_to(target, opening_now):
            nonlocal q, opening_meas, local
            opening_meas = opening_meas + OPENING_LAG * (opening_now - opening_meas)
            local = HELD_FLOOR + HELD_SLOPE * (opening_meas - HELD_OPENING_REF)
            res = robot.solve(
                SIDE, target, seed=q, gripper=opening_now, local_point=local,
                approach=approach, closing_axis=closing_axis,
            )
            q = res.action
            rows.append(robot.compensate(q, sides=[SIDE]))

        def move_to(target, steps, tighten=True):
            nonlocal point, opening
            begin = point.copy()
            for i in range(steps):
                f = smoothstep((i + 1) / steps)
                p = begin + f * (target - begin)
                if tighten:
                    opening = max(GRIP_FLOOR, opening - CLOSE_RATE)
                step_to(p, opening)
            point = target.copy()

        # 1) Rise to the transport height above the pick location.
        n_lift = max(MIN_LIFT_STEPS, int(np.ceil(abs(high_z - p0[2]) / LIFT_SPEED)))
        move_to(target_lift, n_lift)
        # 2) Sweep horizontally above the estimated green cube.
        distance = float(np.linalg.norm(target_above - target_lift))
        n_sweep = max(MIN_DWELL, int(np.ceil(distance / SWEEP_SPEED)))
        move_to(target_above, n_sweep)
        # 3) Dwell so the carried cube settles above the target.
        for _ in range(MIN_DWELL):
            opening = max(GRIP_FLOOR, opening - CLOSE_RATE)
            step_to(target_above, opening)
        # 4) Descend vertically to the stacking height.
        n_down = max(4, int(np.ceil(abs(high_z - target_place[2]) / DOWN_SPEED)))
        move_to(target_place, n_down)
        # 5) Release: open the jaws while holding the placement pose.
        for _ in range(OPEN_STEPS):
            opening = min(
                OPEN_GRIPPER, opening + (OPEN_GRIPPER - GRIP_FLOOR) / OPEN_STEPS
            )
            step_to(target_place, opening)
        # 6) Retreat straight up and hold until the episode limit.
        for i in range(RETREAT_STEPS):
            f = smoothstep((i + 1) / RETREAT_STEPS)
            step_to(target_place + f * (target_retreat - target_place), OPEN_GRIPPER)
        remaining = max(0, EPISODE_LIMIT - self.step - len(rows))
        if remaining:
            hold = robot.compensate(q, sides=[SIDE])
            rows.extend(hold.copy() for _ in range(remaining))
        return np.array(rows)
