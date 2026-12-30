"""Geometric RGB Sort policy (deployable: RGB + joint state + prompt only).

Both arms work in parallel (colour-zone mapping: right arm moves the red cube
to the right zone, left arm moves the green cube to the left zone):

1. Step 0: segment red and green in the calibrated front RGB, map them to
   table coordinates.  Each arm plans a compressed Lift-style pick of its cube
   (approach 50, descend 55, close 30 steps) and executes it in parallel.
2. Step 135: observe the measured joint state of both arms.  Replay a fixed
   tool-relative lifting trajectory (``tasks/vision/tail_recipe.npz``, recorded
   offline from the privileged Lift tail: reorientation + 38 retract steps) on
   each arm via IK, lifting both cubes to about 80-100 mm while squeezing the
   jaws.  This works for either arm because the primitive is expressed in the
   gripper frame rather than in arm-specific joint offsets.
3. Step 210: observe the joint state again, reconstruct each gripper pose
   kinematically, and sweep both cubes above their zone centres.  The jaws are
   then opened and the cubes drop into the middle of the large target zones.

No physics, contact or object pose is read; the held-cube offset in the
gripper frame is the same calibrated linear function of jaw opening used by
the Stack policy.
"""

from pathlib import Path

import numpy as np

from tasks.vision.pick import PickPlan
from tasks.vision.robot import GRASP_POINT, RobotModel, smoothstep
from tasks.vision.segment import locate

SIDES = ("left", "right")
CUBE_OF = {"left": "green", "right": "red"}
ZONE_XY = {
    "left": np.array([0.121, 0.250]),   # centre of x=[0.038, 0.204], y=[0.168, 0.332]
    "right": np.array([0.479, 0.250]),  # centre of x=[0.396, 0.562], y=[0.168, 0.332]
}
RECIPE = Path(__file__).resolve().parents[1] / "vision" / "tail_recipe.npz"
EPISODE_LIMIT = 300

APPROACH_STEPS = 50
DESCEND_STEPS = 55
CLOSE_STEPS = 30
CLOSE_TOTAL = 50
REORIENT_START = APPROACH_STEPS + DESCEND_STEPS + CLOSE_STEPS  # 135
RECIPE_STEPS = 75
TAKEOVER_STEP = REORIENT_START + RECIPE_STEPS                  # 210

# Held-cube offset in the gripper-link frame as a linear function of jaw
# opening (calibrated offline; same model as tasks/stack/policy.py).
HELD_FLOOR = np.array([0.0053, -0.0093, -0.1099])
HELD_SLOPE = np.array([0.0541, 0.0, 0.0959])
HELD_OPENING_REF = 0.20

# Zone delivery parameters.
HIGH_Z = 0.085
SWEEP_SPEED = 0.008   # m per step
MIN_SWEEP = 10
CLOSE_RATE = 0.006
GRIP_FLOOR = 0.225
DWELL = 2
OPEN_STEPS = 5
RETREAT_STEPS = 3
RETREAT_HEIGHT = 0.050
OPEN_GRIPPER = 0.65


class Policy:
    image_keys = ("front",)

    def __init__(self):
        self.robot = RobotModel("sort")
        with np.load(RECIPE) as data:
            self.rel_p = data["rel_p"].copy()
            self.rel_R = data["rel_R"].copy()
            self.grip_cmd = data["grip_cmd"].copy()
        self.reset()

    def reset(self):
        self.step = 0
        self.last_cmd = None

    def get_action(self, observation):
        state = self.robot.state_radians(observation["state"])
        if self.step == 0:
            rows = self._start(observation["images"]["front"], state)
        elif self.step == REORIENT_START:
            rows = self._lift(state)
        elif self.step == TAKEOVER_STEP:
            rows = self._transport(state)
        else:  # defensive: hold the last commanded target
            rows = np.tile(self.last_cmd, (max(1, EPISODE_LIMIT - self.step), 1))
        self.step += len(rows)
        self.last_cmd = rows[-1].copy()
        return self.robot.to_native(rows).astype("float32")

    get_actions = get_action

    # -- helpers -----------------------------------------------------------
    def _link_pose(self, state, side):
        """Gripper-link pose for one arm from a full measured joint vector."""
        self.robot.set_state(state)
        body = self.robot.data.body(
            self.robot.model.body(f"{side}_gripper_link").id
        )
        return body.xpos.copy(), body.xmat.reshape(3, 3).copy()

    @staticmethod
    def _combine(rows_left, rows_right):
        n = max(len(rows_left), len(rows_right))
        out = np.empty((n, 12), dtype=np.float64)
        for i in range(n):
            left = rows_left[min(i, len(rows_left) - 1)]
            right = rows_right[min(i, len(rows_right) - 1)]
            out[i, :6] = left[:6]
            out[i, 6:] = right[6:]
        return out

    # -- phase 1: localise and pick both cubes in parallel ------------------
    def _start(self, image, state):
        red = locate(image, "red")
        green = locate(image, "green")
        estimates = {
            "red": red["xy"] if red is not None else np.array([0.30, 0.25]),
            "green": green["xy"] if green is not None else np.array([0.30, 0.21]),
        }
        rows = {}
        for side in SIDES:
            plan = PickPlan(self.robot, side, state, estimates[CUBE_OF[side]])
            rows[side] = np.vstack([
                plan.approach_rows(APPROACH_STEPS),
                plan.descend_rows(DESCEND_STEPS),
                plan.close_rows(CLOSE_STEPS, total=CLOSE_TOTAL),
            ])
        # PickPlan rows are already gravity-compensated for their own side.
        return self._combine(rows["left"], rows["right"])

    # -- phase 2: tool-relative lifting primitive on both arms --------------
    def _lift(self, state):
        rows = {side: [] for side in SIDES}
        seeds = {side: np.asarray(state, dtype=np.float64).copy() for side in SIDES}
        bases = {side: self._link_pose(state, side) for side in SIDES}
        for k in range(RECIPE_STEPS):
            for side in SIDES:
                p0, R0 = bases[side]
                rel_p = self.rel_p[k]
                R_t = R0 @ self.rel_R[k]
                p_t = p0 + R0 @ rel_p
                target = p_t + R_t @ GRASP_POINT
                res = self.robot.solve(
                    side, target, seed=seeds[side],
                    gripper=float(self.grip_cmd[k]), local_point=GRASP_POINT,
                    approach=-R_t[:, 2], closing_axis=R_t[:, 0],
                )
                seeds[side] = res.action
                rows[side].append(res.action)
        return self._combine(np.array(rows["left"]), np.array(rows["right"]))

    # -- phase 3: carry both cubes to their zones and release ---------------
    def _transport(self, state):
        robot = self.robot
        plan = {}
        for side in SIDES:
            p_link, rotation = self._link_pose(state, side)
            grip = robot.gripper_actuator[side]
            opening = float(state[grip])
            local = HELD_FLOOR + HELD_SLOPE * (opening - HELD_OPENING_REF)
            p0 = p_link + rotation @ local
            high_z = max(HIGH_Z, float(p0[2]))
            target = np.array([ZONE_XY[side][0], ZONE_XY[side][1], high_z])
            plan[side] = {
                "q": np.asarray(state, dtype=np.float64).copy(),
                "opening": opening,
                "local": local,
                "R": rotation,
                "p0": p0,
                "target": target,
                "rows": [],
            }
        n_sweep = max(
            MIN_SWEEP,
            max(
                int(np.ceil(np.linalg.norm(d["target"] - d["p0"]) / SWEEP_SPEED))
                for d in plan.values()
            ),
        )

        def step_all(point_of, opening_mode):
            for side in SIDES:
                d = plan[side]
                if opening_mode == "sweep":
                    d["opening"] = max(GRIP_FLOOR, d["opening"] - CLOSE_RATE)
                elif opening_mode == "open":
                    d["opening"] = min(
                        OPEN_GRIPPER,
                        d["opening"] + (OPEN_GRIPPER - GRIP_FLOOR) / OPEN_STEPS,
                    )
                else:
                    d["opening"] = OPEN_GRIPPER
                res = robot.solve(
                    side, point_of(side, d), seed=d["q"],
                    gripper=d["opening"], local_point=d["local"],
                    approach=-d["R"][:, 2], closing_axis=d["R"][:, 0],
                )
                d["q"] = res.action
                d["rows"].append(res.action)

        # Sweep above the zone centres.
        for i in range(n_sweep):
            f = smoothstep((i + 1) / n_sweep)
            step_all(
                lambda side, d: d["p0"] + f * (d["target"] - d["p0"]), "sweep"
            )
        # Dwell, release and retreat.
        for _ in range(DWELL):
            step_all(lambda side, d: d["target"], "sweep")
        for _ in range(OPEN_STEPS):
            step_all(lambda side, d: d["target"], "open")
        for i in range(RETREAT_STEPS):
            f = smoothstep((i + 1) / RETREAT_STEPS)
            step_all(
                lambda side, d: d["target"]
                + np.array([0.0, 0.0, RETREAT_HEIGHT * f]),
                "retreat",
            )
        rows = self._combine(np.array(plan["left"]["rows"]),
                             np.array(plan["right"]["rows"]))
        # All transport rows are raw joint targets: add gravity feed-forward
        # for both arms once.
        rows = np.array([robot.compensate(r, sides=None) for r in rows])
        remaining = max(0, EPISODE_LIMIT - self.step - len(rows))
        if remaining:
            hold = robot.compensate(rows[-1], sides=None)
            rows = np.vstack([rows, np.tile(hold, (remaining, 1))])
        return rows
