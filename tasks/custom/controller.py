"""Controllers for the obstacle + instruction dual-arm sorting task.

Three controllers share one closed-loop executor (rate-limited IK transport
with gravity compensation and live cube-relative offsets, adapted from the
Lift/Stack pattern); they differ only in how the instruction and the barrier
enter the plan:

``replan``          ours: parses the instruction to assign colour -> zone ->
                    arm, plans an A* route around the barrier walls at carry
                    height, and re-plans online (larger clearance) if a
                    barrier contact is detected.  The second arm is released
                    once the first arm has carried its cube into the goal zone
                    (dual-arm pipelining without overlapping workspace).
``aware_straight``  ablation: parses the instruction correctly but always
                    executes the straight pick -> place segment (no obstacle
                    awareness, no re-planning).
``fixed_order``     baseline: ignores the instruction (always canonical
                    red -> right with the right arm, green -> left with the
                    left arm, left arm first) and always goes straight.

Executor stages per arm:
wait -> approach (joint-space to a pregrasp IK pose) -> descend (vertical IK)
-> close (2-stage gripper ramp) -> reorient (joint-space offset that seats the
cube in the jaws; adapted from the Lift expert's tail pose, side-specific
wrist roll) -> lift -> transport (waypoints at carry height) -> place ->
open -> retreat -> done.  Failures fall back to recover / park.

The executor only ever changes physical state through ``env.step``.
"""

import mujoco as mj
import numpy as np

from project.scene import HALF
from tasks.lift.grasp import GRASP_LOCAL, OPEN_GRIPPER, GraspIK

from .planner import DEFAULT_CLEARANCE, plan_route, route_length
from .scene import in_start_region

# Grasp-point calibration copied from the Lift expert: the mesh pads differ
# from the collision convex hull, so the grasp point is shifted 10 mm in +x
# (closing direction) and -3 mm in z relative to the nominal cube centre.
GRASP_POINT = GRASP_LOCAL + np.array([0.010, 0.0, -0.003])
# Closing-axis branch per arm with the vertical approach.  On the other branch
# wrist_flex saturates near 1.66 rad, which cuts the middle-zone reach, so the
# left arm closes from local -x (world +x axis) and the right arm from the
# 180 deg-rolled branch (world -x axis).
CLOSING_AXIS = {"left": (1.0, 0.0, 0.0), "right": (-1.0, 0.0, 0.0)}
JAWS = {
    "left": ("left_gripper_link", "left_moving_jaw_so101_v1_link"),
    "right": ("right_gripper_link", "right_moving_jaw_so101_v1_link"),
}
PLACE_XY = {"left": (0.121, 0.250), "right": (0.479, 0.250)}

# Lift expert tail offsets, re-tuned for the middle-zone grasp branches:
# shoulder offsets from TAIL_ARM_OFFSETS[0]; wrist_flex -0.30 and a
# side-specific wrist_roll (development seeds 1000-1004) seat the cube against
# the jaws so it stays pinched for the whole carry (the Lift tail roll +0.412
# lets it slide out after ~45 steps).
REORIENT_OFFSETS = {
    "left": np.array([-0.04708571715251636, 0.485355485396783, 0.04469368093875534,
                      -0.30, 0.60]),
    "right": np.array([-0.04708571715251636, 0.485355485396783, 0.04469368093875534,
                       -0.30, -0.80]),
}
REORIENT_GRIP = 0.4211
REORIENT_STEPS = 25
SEAT_GRIP = 0.355         # tighten to this seated pinch before lifting
SEAT_MAX_STEPS = 45

CARRY_Z = HALF + 0.035    # cube-centre height while carried (35 mm off the table)
PREGRASP_HEIGHT = 0.035   # joint-space approach pose above the cube centre
PREGRASP_SHIFT = 0.015    # fallback: shift pregrasp toward the arm base
DESCEND_OPEN = 0.48       # narrow pre-grasp opening: limits jaw footprint
PLACE_Z = HALF + 0.002    # release target just above the table
RELEASE_AT_CARRY = True   # drop from carry height instead of descending
GRIP_FLOOR = 0.24         # tuned on dev seeds: lighter final pinch (0.185 extrudes the cube)
CLOSE_FAST = 0.030
CLOSE_SLOW_FROM = 0.45
CLOSE_SLOW = 0.006        # gentle tightening near the cube
CARRY_CLOSE_RATE = 0.006  # keep tightening while carrying (as in Stack)
OPEN_RATE = 0.060
RATE_FREE = 0.060
RATE_DESCEND = 0.030
RATE_CARRY = 0.060
RATE_PLACE = 0.040

METHODS = ("replan", "aware_straight", "fixed_order")


class ArmPlan:
    def __init__(self, env, side, cube, zone, place_xy, route, pregrasp_action):
        self.side = side
        self.cube = cube
        self.zone = zone
        self.place = np.array(place_xy, dtype=float)
        self.route = [np.asarray(w, dtype=float) for w in route]
        self.initial_route = list(self.route)
        self.pregrasp_action = pregrasp_action
        sl = slice(0, 6) if side == "left" else slice(6, 12)
        self.q_cmd = env.data.ctrl[sl].copy()      # 6-vector: 5 arm joints + gripper
        self.grip_cmd = DESCEND_OPEN
        self.mode = "wait"
        self.phase_steps = 0
        self.wp = 0
        self.retries = 0
        self.replans = 0
        self.lost_events = 0
        self.events = []
        self.pick_xy = None
        self.seen = {"cube_barrier": 0, "arm_barrier": 0}
        self.approach = np.array([0.0, 0.0, -1.0])
        self.closing = np.array(CLOSING_AXIS[side], dtype=float)
        self.reorient_start = None
        self.lift_target = None

    @property
    def slice(self):
        return slice(0, 6) if self.side == "left" else slice(6, 12)


class TaskController:
    def __init__(self, env, method="replan"):
        if method not in METHODS:
            raise ValueError(f"method must be one of {METHODS}")
        self.method = method
        self.env = env
        self.variant = env.variant
        self.mapping = dict(env.mapping)
        self.events = []
        if method == "fixed_order":
            assign = {"red": "right", "green": "left"}
            self.fixed_sequence = True
        else:
            assign = dict(self.mapping)
            self.fixed_sequence = False
        self.arms = {}
        self.iks = {s: GraspIK(env, side=s) for s in ("left", "right")}
        for cube in ("red", "green"):
            zone = assign[cube]
            side = "left" if zone == "left" else "right"
            pick_xy = env.data.body(cube).xpos[:2].copy()
            place_xy = PLACE_XY[zone]
            if method == "replan":
                other = env.data.body(
                    "green" if cube == "red" else "red"
                ).xpos[:2].copy()
                route = plan_route(pick_xy, place_xy, self.variant,
                                   cube_obstacles=[other],
                                   clearance=DEFAULT_CLEARANCE)
            else:
                route = [tuple(place_xy)]
            plan = ArmPlan(env, side, cube, zone, place_xy, route,
                           self._solve_pregrasp(env, side, cube))
            plan.pick_xy = pick_xy
            self.arms[side] = plan
        if self.fixed_sequence:
            self.order = ["left", "right"]
        else:
            # Shorter pick->place route first so the other arm is released early.
            self.order = sorted(
                ("left", "right"),
                key=lambda s: (
                    route_length(self.arms[s].pick_xy, self.arms[s].route),
                    s,
                ),
            )
        self.first = self.order[0]
        self.second = self.order[1]
        self.released_second = False

    # ------------------------------------------------------------- geometry
    def _pregrasp_candidates(self, env, side, cube_pos):
        base_x = 0.119 if side == "left" else 0.481
        toward_base = 1.0 if base_x > cube_pos[0] else -1.0
        return [
            cube_pos + [0.0, 0.0, PREGRASP_HEIGHT],
            cube_pos + [toward_base * PREGRASP_SHIFT, 0.0, PREGRASP_HEIGHT],
            cube_pos + [0.0, 0.0, 0.025],
        ]

    def _solve_pregrasp(self, env, side, cube):
        """IK action for the approach pose above ``cube`` on the chosen branch."""
        ik = self.iks[side]
        cube_pos = env.data.body(cube).xpos.copy()
        seeds = self._seed_actions(side)
        best = None
        for target in self._pregrasp_candidates(env, side, cube_pos):
            for seed in seeds:
                r = ik.solve(target, seed_action=seed, gripper=DESCEND_OPEN,
                             closing_axis=CLOSING_AXIS[side], local_point=GRASP_POINT,
                             max_iterations=250, position_tolerance=0.0015,
                             orientation_tolerance=0.03)
                if r.converged:
                    return r.action.copy()
                if best is None or r.position_error_m < best.position_error_m:
                    best = r
        return best.action.copy()

    def _seed_actions(self, side):
        ik = self.iks[side]
        seeds = []
        for roll in (0.6, -0.6):
            seed = np.zeros(ik.model.nu)
            seed[ik.arm_actuators] = np.array(
                [0.9 if side == "left" else -0.9, 0.5, -0.4, 1.4, roll]
            )
            seeds.append(seed)
        seeds.append(np.zeros(ik.model.nu))
        return seeds

    # ------------------------------------------------------------------- API
    def act(self, env, observation=None):
        full = np.concatenate([self.arms["left"].q_cmd, self.arms["right"].q_cmd])
        if self.arms[self.first].mode == "wait":
            self.arms[self.first].mode = "approach"
            self.arms[self.first].phase_steps = 0
            self.events.append((env.steps, "start_arm", self.first))
        if not self.released_second:
            first = self.arms[self.first]
            second = self.arms[self.second]
            if second.mode == "wait":
                first_clear = first.mode in ("place", "open", "retreat", "done",
                                             "failed", "park")
                if first_clear or env.steps >= 150:
                    second.mode = "approach"
                    second.phase_steps = 0
                    self.released_second = True
                    self.events.append((env.steps, "release_arm", second.side))
        for side in self.order:
            arm = self.arms[side]
            if arm.mode == "wait":
                continue
            full[arm.slice] = self._arm_step(env, arm, full)
        # Gravity compensation for both arms (as in the Lift/Stack experts).
        corr = full.copy()
        for side in ("left", "right"):
            ik = self.iks[side]
            scratch = ik.scratch
            scratch.qpos[:] = env.data.qpos
            scratch.qpos[env.addr] = full
            scratch.qvel[:] = 0
            mj.mj_forward(env.model, scratch)
            corr[ik.arm_actuators] += (
                scratch.qfrc_bias[ik.dof_indices]
                / env.model.actuator_gainprm[ik.arm_actuators, 0]
            )
        return np.clip(corr, env.action_space.low, env.action_space.high)

    # ----------------------------------------------------------- per-arm step
    def _arm_step(self, env, arm, full):
        side = arm.side
        ik = self.iks[side]
        body = env.data.body(f"{side}_gripper_link")
        gpos = body.xpos
        Rg = body.xmat.reshape(3, 3)
        point = gpos + Rg @ GRASP_POINT
        cube_pos = env.data.body(arm.cube).xpos.copy()
        jaws = JAWS[side]
        live = Rg.T @ (cube_pos - gpos)
        live = GRASP_POINT + np.clip(live - GRASP_POINT, -0.03, 0.03)
        held = all(env.contact(arm.cube, j) for j in jaws)
        cube_hits = sum(1 for _, c in env.collision["cube_barrier"] if c == arm.cube)
        arm_hits = sum(1 for _, s in env.collision["arm_barrier"] if s == side)
        new_barrier_contact = (
            cube_hits > arm.seen["cube_barrier"] or arm_hits > arm.seen["arm_barrier"]
        )
        arm.seen["cube_barrier"] = cube_hits
        arm.seen["arm_barrier"] = arm_hits
        mode = arm.mode

        # ------------------------------------------------------- transitions
        if mode == "approach":
            q_now = env.data.qpos[ik.qpos_indices]
            q_goal = arm.pregrasp_action[ik.arm_actuators]
            if (arm.phase_steps >= 2 and np.max(np.abs(q_now - q_goal)) < 0.08) or arm.phase_steps > 80:
                self._set_mode(env, arm, "descend")
        elif mode == "descend":
            if np.linalg.norm(point - cube_pos) < 0.004 or arm.phase_steps > 22:
                arm.grip_cmd = DESCEND_OPEN
                self._set_mode(env, arm, "close")
        elif mode == "close":
            if held and arm.grip_cmd <= 0.36:
                if not self._confirm_grasp(env, arm):
                    self._recover(env, arm, "grasp_not_confirmed")
                else:
                    arm.pick_xy = cube_pos[:2].copy()
                    arm.reorient_start = env.data.qpos[ik.qpos_indices].copy()
                    self._set_mode(env, arm, "reorient")
            elif arm.grip_cmd <= GRIP_FLOOR + 1e-9 or arm.phase_steps > 70:
                arm.grip_cmd = GRIP_FLOOR
                if held:
                    arm.pick_xy = cube_pos[:2].copy()
                    arm.reorient_start = env.data.qpos[ik.qpos_indices].copy()
                    self._set_mode(env, arm, "reorient")
                else:
                    self._recover(env, arm, "close_without_contact")
        elif mode == "reorient":
            if arm.phase_steps >= REORIENT_STEPS:
                self._capture_carry_orientation(env, arm)
                self._set_mode(env, arm, "seat")
        elif mode == "seat":
            # Hold the arm at the (table-blocked) reorient pose while the jaws
            # tighten to the seated pinch before any lift motion.
            if arm.grip_cmd <= SEAT_GRIP or arm.phase_steps >= SEAT_MAX_STEPS:
                ik2 = self.iks[side]
                arm.q_cmd[:5] = env.data.qpos[ik2.qpos_indices].copy()
                arm.lift_target = self._choose_lift_target(env, arm)
                self._set_mode(env, arm, "lift")
        elif mode == "lift":
            near_target = np.linalg.norm(cube_pos - arm.lift_target) < 0.014
            high_enough = cube_pos[2] >= CARRY_Z - 0.008 and arm.lift_target[2] <= CARRY_Z
            if near_target or high_enough or arm.phase_steps > 30:
                if held and cube_pos[2] > HALF + 0.012:
                    self._set_mode(env, arm, "transport")
                else:
                    self._recover(env, arm, "lift_lost_cube")
        elif mode == "transport":
            if not held:
                self._recover(env, arm, "transport_lost_cube")
            elif new_barrier_contact and self.method == "replan":
                self._replan(env, arm, "barrier_contact")
            else:
                wp = arm.route[arm.wp]
                dxy = np.hypot(cube_pos[0] - wp[0], cube_pos[1] - wp[1])
                if (dxy < 0.012 and abs(cube_pos[2] - CARRY_Z) < 0.018) or arm.phase_steps > 80:
                    arm.phase_steps = 0
                    arm.wp += 1
                    if arm.wp >= len(arm.route):
                        self._set_mode(env, arm, "open" if RELEASE_AT_CARRY else "place")
        elif mode == "place":
            reached = (
                cube_pos[2] < HALF + 0.006
                or env.cube_table_contact(arm.cube)
                or arm.phase_steps > 30
            )
            if reached:
                self._set_mode(env, arm, "open")
        elif mode == "open":
            if arm.phase_steps >= 8 and arm.grip_cmd >= 0.64:
                self._set_mode(env, arm, "retreat")
        elif mode == "retreat":
            if point[2] >= PLACE_Z + 0.035 or arm.phase_steps >= 10:
                self._set_mode(env, arm, "done")
        elif mode == "reopen":
            if arm.phase_steps >= 8 or arm.grip_cmd >= 0.64:
                self._set_mode(env, arm, "approach")
        elif mode == "park":
            q_now = env.data.qpos[ik.qpos_indices]
            if np.max(np.abs(q_now)) < 0.06 or arm.phase_steps > 50:
                self._set_mode(env, arm, "failed")

        mode = arm.mode
        if mode in ("done", "failed"):
            return arm.q_cmd

        # --------------------------------------------------- target per mode
        if mode == "approach":
            return self._joint_approach(env, arm)
        if mode == "park":
            return self._joint_park(env, arm)
        if mode == "reorient":
            return self._reorient(env, arm)
        if mode == "seat":
            q = arm.q_cmd.copy()
            arm.grip_cmd = max(GRIP_FLOOR, arm.grip_cmd - CARRY_CLOSE_RATE)
            q[5] = arm.grip_cmd
            arm.q_cmd = q
            arm.phase_steps += 1
            return q
        if mode == "reopen":
            target = np.r_[arm.pick_xy, CARRY_Z]
            arm.grip_cmd = min(OPEN_GRIPPER, arm.grip_cmd + OPEN_RATE)
            arm.phase_steps += 1
            return self._ik_step(env, arm, full, target, GRASP_POINT, DESCEND_OPEN,
                                 rate=RATE_DESCEND)
        if mode == "descend":
            arm.grip_cmd = DESCEND_OPEN
            return self._ik_step(env, arm, full, cube_pos, GRASP_POINT, DESCEND_OPEN,
                                 rate=RATE_DESCEND)
        if mode == "close":
            if arm.grip_cmd > CLOSE_SLOW_FROM:
                arm.grip_cmd = max(CLOSE_SLOW_FROM, arm.grip_cmd - CLOSE_FAST)
            else:
                arm.grip_cmd = max(GRIP_FLOOR, arm.grip_cmd - CLOSE_SLOW)
            return self._ik_step(env, arm, full, cube_pos, GRASP_POINT, arm.grip_cmd,
                                 rate=RATE_DESCEND)
        if mode == "lift":
            arm.grip_cmd = max(GRIP_FLOOR, arm.grip_cmd - CARRY_CLOSE_RATE)
            return self._ik_step(env, arm, full, arm.lift_target, live, arm.grip_cmd,
                                 rate=RATE_CARRY)
        if mode == "transport":
            arm.grip_cmd = max(GRIP_FLOOR, arm.grip_cmd - CARRY_CLOSE_RATE)
            wp = arm.route[arm.wp]
            target = np.array([wp[0], wp[1], CARRY_Z])
            return self._ik_step(env, arm, full, target, live, arm.grip_cmd,
                                 rate=RATE_CARRY)
        if mode == "place":
            arm.grip_cmd = max(GRIP_FLOOR, arm.grip_cmd - CARRY_CLOSE_RATE)
            target = np.r_[arm.place, PLACE_Z]
            return self._ik_step(env, arm, full, target, live, arm.grip_cmd,
                                 rate=RATE_PLACE)
        if mode == "open":
            arm.grip_cmd = min(OPEN_GRIPPER, arm.grip_cmd + OPEN_RATE)
            hold_z = CARRY_Z if RELEASE_AT_CARRY else PLACE_Z
            target = np.r_[arm.place, hold_z]
            return self._ik_step(env, arm, full, target, GRASP_POINT, arm.grip_cmd,
                                 rate=RATE_PLACE)
        if mode == "retreat":
            arm.grip_cmd = OPEN_GRIPPER
            hold_z = CARRY_Z if RELEASE_AT_CARRY else PLACE_Z
            target = np.r_[arm.place, hold_z + 0.045]
            return self._ik_step(env, arm, full, target, GRASP_POINT, OPEN_GRIPPER,
                                 rate=RATE_CARRY)
        return arm.q_cmd

    # ------------------------------------------------------------- helpers
    def _set_mode(self, env, arm, mode):
        arm.mode = mode
        arm.phase_steps = 0
        arm.events.append((env.steps, mode))

    def _capture_carry_orientation(self, env, arm):
        """Fix the carry IK orientation to the measured reoriented pose.

        The reorient target pushes the shoulder into the table (the cube is
        still resting on it), so the commanded pose is not the physical one;
        the measured gripper frame is what the carry must keep.
        """
        ik = self.iks[arm.side]
        R0 = env.data.body(f"{arm.side}_gripper_link").xmat.reshape(3, 3).copy()
        arm.approach = -R0[:, 2]
        arm.closing = R0[:, 0]
        # The reorient drags the cube ~2 cm on the table; lift straight up from
        # where the cube actually is and re-plan the route from there.
        cube_xy = env.data.body(arm.cube).xpos[:2].copy()
        arm.pick_xy = cube_xy
        if self.method == "replan":
            other = env.data.body("green" if arm.cube == "red" else "red").xpos
            obstacles = [other[:2]] if other[2] < 0.05 else []
            arm.route = plan_route(cube_xy, arm.place, self.variant,
                                   cube_obstacles=obstacles,
                                   clearance=DEFAULT_CLEARANCE)

    def _confirm_grasp(self, env, arm):
        cube_pos = env.data.body(arm.cube).xpos.copy()
        held = all(env.contact(arm.cube, j) for j in JAWS[arm.side])
        return held and abs(cube_pos[2] - HALF) < 0.01

    def _recover(self, env, arm, reason):
        arm.lost_events += 1
        arm.events.append((env.steps, "lost", reason))
        cube_xy = env.data.body(arm.cube).xpos[:2].copy()
        # If the cube already rests in its instructed zone, accept it.
        if env.in_zone_resting(arm.cube, arm.zone):
            arm.events.append((env.steps, "dropped_in_zone"))
            self._set_mode(env, arm, "park")
            return
        arm.pick_xy = cube_xy
        if arm.retries >= 2 or not in_start_region(*cube_xy):
            arm.events.append((env.steps, "unrecoverable"))
            self._set_mode(env, arm, "park")
            return
        arm.retries += 1
        other = env.data.body("green" if arm.cube == "red" else "red").xpos
        obstacles = [other[:2]] if other[2] < 0.05 else []
        if self.method == "replan":
            arm.route = plan_route(cube_xy, arm.place, self.variant,
                                   cube_obstacles=obstacles,
                                   clearance=DEFAULT_CLEARANCE)
        arm.wp = 0
        arm.seen["cube_barrier"] = sum(
            1 for _, c in env.collision["cube_barrier"] if c == arm.cube
        )
        arm.seen["arm_barrier"] = sum(
            1 for _, s in env.collision["arm_barrier"] if s == arm.side
        )
        arm.approach = np.array([0.0, 0.0, -1.0])
        arm.closing = np.array(CLOSING_AXIS[arm.side], dtype=float)
        arm.pregrasp_action = self._solve_pregrasp(env, arm.side, arm.cube)
        arm.q_cmd[5] = arm.grip_cmd
        arm.events.append((env.steps, "retry", arm.retries))
        self._set_mode(env, arm, "reopen")

    def _replan(self, env, arm, reason):
        arm.replans += 1
        arm.seen["cube_barrier"] = sum(
            1 for _, c in env.collision["cube_barrier"] if c == arm.cube
        )
        arm.seen["arm_barrier"] = sum(
            1 for _, s in env.collision["arm_barrier"] if s == arm.side
        )
        cube_xy = env.data.body(arm.cube).xpos[:2].copy()
        clearance = DEFAULT_CLEARANCE + 0.02 * arm.replans
        other = env.data.body("green" if arm.cube == "red" else "red").xpos
        obstacles = [other[:2]] if other[2] < 0.05 else []
        route = plan_route(cube_xy, arm.place, self.variant,
                           cube_obstacles=obstacles, clearance=clearance)
        arm.route = route
        arm.wp = 0
        arm.phase_steps = 0
        arm.events.append((env.steps, "replan", reason, round(clearance, 3),
                           [(round(float(x), 3), round(float(y), 3)) for x, y in route]))
        self.events.append((env.steps, "replan", arm.side, reason))

    def _choose_lift_target(self, env, arm):
        """Lift straight up if that pose is reachable, else raise toward the route.

        The reorient can drag the cube to the edge of the arm's workspace; a
        vertical lift from there is infeasible, so blend toward the first
        route waypoint while raising.
        """
        cube_pos = env.data.body(arm.cube).xpos.copy()
        wp = arm.route[0]
        candidates = [
            np.array([cube_pos[0], cube_pos[1], CARRY_Z]),
            np.array([0.7 * cube_pos[0] + 0.3 * wp[0], 0.7 * cube_pos[1] + 0.3 * wp[1], CARRY_Z]),
            np.array([0.5 * cube_pos[0] + 0.5 * wp[0], 0.5 * cube_pos[1] + 0.5 * wp[1], CARRY_Z]),
        ]
        ik = self.iks[arm.side]
        full = np.concatenate([self.arms["left"].q_cmd, self.arms["right"].q_cmd])
        body = env.data.body(f"{arm.side}_gripper_link")
        Rg = body.xmat.reshape(3, 3)
        live = Rg.T @ (cube_pos - body.xpos)
        live = GRASP_POINT + np.clip(live - GRASP_POINT, -0.03, 0.03)
        for target in candidates:
            r = ik.solve(target, seed_action=full, gripper=arm.grip_cmd,
                         approach=arm.approach, closing_axis=arm.closing,
                         local_point=live, max_iterations=80,
                         position_tolerance=0.002, orientation_tolerance=0.05)
            if r.converged:
                return target
        return candidates[0]

    def _joint_approach(self, env, arm):
        """Rate-limited joint-space move to the pre-grasp IK action."""
        arm.grip_cmd = DESCEND_OPEN
        desired = arm.pregrasp_action[arm.slice].copy()
        q = arm.q_cmd.copy()
        dq = desired[:5] - q[:5]
        maxd = float(np.max(np.abs(dq)))
        if maxd > RATE_FREE:
            q[:5] += dq * (RATE_FREE / maxd)
        else:
            q[:5] = desired[:5]
        q[5] = DESCEND_OPEN
        arm.q_cmd = q
        arm.phase_steps += 1
        return q

    def _joint_park(self, env, arm):
        """Return the arm to its reset pose, out of the shared workspace."""
        arm.grip_cmd = DESCEND_OPEN
        q = arm.q_cmd.copy()
        dq = -q[:5]
        maxd = float(np.max(np.abs(dq)))
        if maxd > RATE_FREE:
            q[:5] += dq * (RATE_FREE / maxd)
        else:
            q[:5] = 0.0
        q[5] = DESCEND_OPEN
        arm.q_cmd = q
        arm.phase_steps += 1
        return q

    def _reorient(self, env, arm):
        """Smooth joint-space offset (Lift tail idea) that seats the cube."""
        k = arm.phase_steps
        q = arm.q_cmd.copy()
        target = arm.reorient_start + REORIENT_OFFSETS[arm.side]
        f = min(1.0, (k + 1) / REORIENT_STEPS)
        f = f * f * (3 - 2 * f)
        q[:5] = arm.reorient_start + f * (target - arm.reorient_start)
        q[5] = REORIENT_GRIP
        arm.q_cmd = q
        arm.grip_cmd = REORIENT_GRIP
        arm.phase_steps += 1
        return q

    def _ik_step(self, env, arm, full, target, local, grip, rate):
        ik = self.iks[arm.side]
        r = ik.solve(
            target, seed_action=full, gripper=grip,
            approach=arm.approach, closing_axis=arm.closing, local_point=local,
            max_iterations=60, position_tolerance=0.0015, orientation_tolerance=0.03,
        )
        desired = r.action[arm.slice].copy()
        q = arm.q_cmd.copy()
        dq = desired[:5] - q[:5]
        maxd = float(np.max(np.abs(dq)))
        if maxd > rate:
            q[:5] += dq * (rate / maxd)
        else:
            q[:5] = desired[:5]
        q[5] = grip
        arm.q_cmd = q
        arm.phase_steps += 1
        return q

    # ------------------------------------------------------------ reporting
    def report(self):
        def clean(x):
            if isinstance(x, (np.floating, float)):
                return round(float(x), 3)
            if isinstance(x, (np.integer, int)):
                return int(x)
            return str(x)

        return {
            "method": self.method,
            "order": list(self.order),
            "arms": {
                s: {
                    "cube": a.cube,
                    "zone": a.zone,
                    "route_initial": [clean_xy(p) for p in a.initial_route],
                    "route_final": [clean_xy(p) for p in a.route],
                    "mode": a.mode,
                    "retries": a.retries,
                    "replans": a.replans,
                    "lost_events": a.lost_events,
                    "events": [[int(e[0])] + [clean(x) for x in e[1:]]
                               for e in a.events],
                }
                for s, a in self.arms.items()
            },
            "controller_events": [[int(e[0])] + [str(x) for x in e[1:]]
                                  for e in self.events],
        }


def clean_xy(p):
    return [round(float(p[0]), 3), round(float(p[1]), 3)]


def make_controller(env, method="replan"):
    return TaskController(env, method=method)
