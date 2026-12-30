"""Privileged dual-arm Sort expert: herding pushes with the closed gripper.

The two arms work in parallel.  Each arm slides its own cube on the table
toward its target zone with a closed, vertical (or reach-adaptive tilted)
gripper whose fixed jaw leads.  The left arm moves the green cube to the
left zone; the right arm moves the red cube to the right zone.

Method (all state changes go through ``Bench.step``):
* At reset the expert plans, for each arm, a gripper orientation that keeps
  the pushing face reachable from "behind" the cube to the push point.  The
  tilt is the smallest ``k`` (fingers point from the shoulder toward the
  cube and down) for which both points converge in ``GraspIK``; vertical
  top-down is preferred when it works.
* Phases: ``behind`` (swing to the start point at pushing height), ``push``
  (follow the live cube with a rate-limited IK target; the push direction
  steers the cube's y back toward its lane), ``retreat`` (lift straight up),
  ``done`` (hold).
* Closed-loop IK is seeded with the previous command, rate limited per step,
  gravity compensated (``qfrc_bias / kp``) and damping-feedforward
  compensated (``kv / kp * dq/dt``) because the servo law is
  ``kp (ctrl - q) - kv qdot``.
* Crossed cubes (red left of green) get separate y lanes so they pass each
  other while being pushed to opposite zones.

This is a simulation expert that reads cube poses from the bench; it is not
an RGB-only deployable policy.
"""

import mujoco as mj
import numpy as np

from tasks.lift.grasp import GRASP_LOCAL, GraspIK

GP = GRASP_LOCAL + np.array([0.010, 0.0, -0.003])
BASE = {"left": np.array([0.119, 0.025]), "right": np.array([0.481, 0.025])}
CUBE = {"left": "green", "right": "red"}
SX = {"left": -1.0, "right": 1.0}
ZONE_LOW = {"left": 0.038, "right": 0.396}
ZONE_HIGH = {"left": 0.204, "right": 0.562}
ZONE_Y = (0.168, 0.332)
HALF = 0.015
KP = 30.0
KV = 0.8
LANE_HALF_GAP = 0.055

CFG = dict(
    rate_free=0.08, rate_push=0.025, rate_retreat=0.08,
    R_approach=0.065, R_push=0.040, z_push=0.022,
    ky=2.0, uy_max=0.35, margin=0.020,
    k_list=(0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9),
    max_push=160,
)


def _rotation(approach, closing_axis):
    """Gripper rotation with local -z along approach and local +x along closing_axis."""
    z = -np.asarray(approach, float)
    z /= np.linalg.norm(z)
    x = np.asarray(closing_axis, float)
    x = x - np.dot(x, z) * z
    x /= np.linalg.norm(x)
    return np.column_stack((x, np.cross(z, x), z))


def _Rz(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


class SortPushArm:
    """One arm of the Sort expert. Owns its 6-dim command and phase."""

    OFFSET = {"left": 0, "right": 6}

    def __init__(self, env, side, cfg=None):
        self.env = env
        self.side = side
        self.cube = CUBE[side]
        self.cfg = dict(CFG)
        if cfg:
            self.cfg.update(cfg)
        self.ik = GraspIK(env, side=side)
        self.jaws = (f"{side}_gripper_link", f"{side}_moving_jaw_so101_v1_link")
        self.off = self.OFFSET[side]
        self.cube0 = env.data.body(self.cube).xpos.copy()
        self.q_cmd = env.data.qpos[env.addr][self.off:self.off + 6].copy()
        self.q_arm = self.q_cmd[:5].copy()
        self.target_y = 0.25
        self.k, self.approach, self.axis, self.R0, self.q0pan = self.plan()
        self.phase = "behind"
        self.phase_steps = 0
        self.contact_seen = False
        self.inside_step = None
        self.max_ik = 0.0
        self.push_steps = 0
        self.contact_events = 0
        self.plan_q = None

    def direction(self, cube_xy):
        sx = SX[self.side]
        uy = float(np.clip(-self.cfg["ky"] * (cube_xy[1] - self.target_y),
                           -self.cfg["uy_max"], self.cfg["uy_max"]))
        u = np.array([sx, uy, 0.0])
        return u / np.linalg.norm(u)

    def plan(self):
        ik = self.ik
        c = self.cube0
        d = c[:2] - BASE[self.side]
        u_arm = d / np.linalg.norm(d)
        u0 = self.direction(c[:2])
        z = self.cfg["z_push"]
        p_behind = np.array([c[0], c[1], z]) - u0 * self.cfg["R_approach"]
        p_push = np.array([c[0], c[1], z]) - u0 * self.cfg["R_push"]
        lead_axis = (-SX[self.side], 0.0, 0.0)
        zero = np.zeros(self.env.model.nu)
        best = None
        ok_best = None
        fallback = None
        for k in self.cfg["k_list"]:
            app = np.array([k * u_arm[0], k * u_arm[1], -1.0])
            for ax in (lead_axis, (0.0, 1.0, 0.0), (0.0, -1.0, 0.0), (-lead_axis[0], 0.0, 0.0)):
                r = ik.solve(p_behind, seed_action=zero, gripper=0.0, approach=app,
                             closing_axis=ax, local_point=GP, max_iterations=150)
                r2 = ik.solve(p_push, seed_action=r.action.copy(), gripper=0.0, approach=app,
                              closing_axis=ax, local_point=GP, max_iterations=150)
                worst_pos = max(r.position_error_m, r2.position_error_m)
                worst_ang = max(r.orientation_error_rad, r2.orientation_error_rad)
                fb = worst_pos + 0.05 * worst_ang + 0.01 * k
                if fallback is None or fb < fallback[0]:
                    fallback = (fb, float(k), app, np.array(ax), r.action.copy())
                if worst_pos < 0.004 and worst_ang < 0.06:
                    score = k + 0.3 * worst_ang + (0.0 if ax == lead_axis else 0.05)
                    if ok_best is None or score < ok_best[0]:
                        ok_best = (score, float(k), app, np.array(ax), r.action.copy())
            if ok_best is not None and ok_best[0] < 0.10:
                break
        best = ok_best if ok_best is not None else fallback
        _, k, app, ax, q0 = best
        # rotation achieved by the plan FK (includes any residual orientation error)
        sc = ik.scratch
        sc.qpos[:] = self.env.data.qpos
        sc.qpos[ik.action_qpos] = q0
        sc.qvel[:] = 0
        mj.mj_forward(self.env.model, sc)
        R0 = sc.body(ik.body_id).xmat.reshape(3, 3).copy()
        return k, app, ax, R0, float(q0[ik.arm_actuators[0]])

    def command(self, env, base_action):
        """Compute the new 6-dim command for this arm given a 12-dim seed."""
        c = self.cfg
        ik = self.ik
        a = ik.arm_actuators
        g = env.data.body(f"{self.side}_gripper_link")
        Rg = g.xmat.reshape(3, 3).copy()
        cube = env.data.body(self.cube).xpos.copy()
        pan = self.q_arm[0] - self.q0pan
        Rd = _Rz(-pan) @ self.R0
        u = self.direction(cube[:2])
        gp_now = g.xpos + Rg @ GP
        if self.phase == "behind":
            target = np.array([cube[0], cube[1], c["z_push"]]) - u * c["R_approach"]
            rate = c["rate_free"]
        elif self.phase == "push":
            target = np.array([cube[0], cube[1], c["z_push"]]) - u * c["R_push"]
            rate = c["rate_push"]
        else:
            target = np.array([gp_now[0], gp_now[1], c["z_push"] + 0.07])
            rate = c["rate_retreat"]
        res = ik.solve(target, seed_action=base_action, gripper=0.0,
                       approach=-Rd[:, 2], closing_axis=Rd[:, 0], local_point=GP,
                       max_iterations=30)
        self.max_ik = max(self.max_ik, res.position_error_m)
        desired = res.action[a]
        dq = desired - self.q_arm
        maxd = float(np.max(np.abs(dq)))
        if maxd > rate:
            desired = self.q_arm + dq * (rate / maxd)
        self.q_arm = np.clip(desired, env.action_space.low[a], env.action_space.high[a])
        self.q_cmd = np.r_[self.q_arm, 0.0]
        self.phase_steps += 1
        gp = g.xpos + Rg @ GP
        touching = any(env.contact(self.cube, j) for j in self.jaws)
        if touching:
            self.contact_seen = True
            self.contact_events += 1
        lo = ZONE_LOW[self.side]
        hi = ZONE_HIGH[self.side]
        m = c["margin"]
        inside = (lo + HALF + m <= cube[0] <= hi - HALF - m
                  and ZONE_Y[0] + HALF + m <= cube[1] <= ZONE_Y[1] - HALF - m)
        if inside and self.inside_step is None:
            self.inside_step = env.steps
        if self.phase == "behind":
            err = np.linalg.norm(gp - target)
            if (touching and self.phase_steps > 2) or (
                    res.position_error_m < 0.004 and err < 0.008 and self.phase_steps > 3) or (
                    self.phase_steps > 6 and maxd < 1e-6 and res.position_error_m < 0.01) or (
                    self.phase_steps > 45):
                self.set_phase("push")
        elif self.phase == "push":
            self.push_steps += 1
            if (inside and self.phase_steps > 4) or self.phase_steps > c["max_push"]:
                self.set_phase("retreat")
        else:
            if self.phase_steps >= 10:
                self.set_phase("done")
        return self.q_cmd, maxd

    def set_phase(self, p):
        self.phase = p
        self.phase_steps = 0


class SortExpert:
    """Dual-arm coordinator: plans lanes, steps both arms, compensates servos."""

    def __init__(self, env, cfg=None):
        self.env = env
        self.cfg = dict(CFG)
        if cfg:
            self.cfg.update(cfg)
        self.left = SortPushArm(env, "left", cfg=self.cfg)
        self.right = SortPushArm(env, "right", cfg=self.cfg)
        green = env.data.body("green").xpos
        red = env.data.body("red").xpos
        crossed = bool(red[0] < green[0])
        if crossed:
            if red[1] <= green[1]:
                self.right.target_y = 0.25 - LANE_HALF_GAP
                self.left.target_y = 0.25 + LANE_HALF_GAP
            else:
                self.right.target_y = 0.25 + LANE_HALF_GAP
                self.left.target_y = 0.25 - LANE_HALF_GAP
        self.crossed = crossed
        self.steps = 0
        # fixed order: one arm at a time avoids arm-arm collisions; the
        # first arm is chosen so its cube can travel past the other one.
        if crossed and abs(red[1] - green[1]) < 0.04:
            self.order = ["left", "right"]
        else:
            self.order = ["right", "left"]
        self.active_idx = 0

    def action(self, env):
        prev = np.concatenate((self.left.q_cmd, self.right.q_cmd))
        base = prev.copy()
        active = self.order[self.active_idx]
        arm = self.left if active == "left" else self.right
        new_six, _ = arm.command(env, base)
        if active == "left":
            base[0:6] = new_six
        else:
            base[6:12] = new_six
        if arm.phase == "done" and self.active_idx + 1 < len(self.order):
            self.active_idx += 1
        full = base.copy()
        a = np.r_[self.left.ik.arm_actuators, self.right.ik.arm_actuators]
        dof = np.r_[self.left.ik.dof_indices, self.right.ik.dof_indices]
        sc = self.left.ik.scratch
        sc.qpos[:] = env.data.qpos
        sc.qpos[env.addr] = full
        sc.qvel[:] = 0
        mj.mj_forward(env.model, sc)
        full[a] += sc.qfrc_bias[dof] / KP
        full[a] += (KV / KP) * (base[a] - prev[a]) / 0.02
        self.steps += 1
        return np.clip(full, env.action_space.low, env.action_space.high)

    def diagnostics(self, env):
        return {
            "crossed": self.crossed,
            "lanes": {"left": self.left.target_y, "right": self.right.target_y},
            "left": {"phase": self.left.phase, "k": self.left.k,
                     "cube0": self.left.cube0.tolist(),
                     "cube": env.data.body("green").xpos.tolist(),
                     "contact_events": self.left.contact_events,
                     "push_steps": self.left.push_steps, "max_ik_error": self.left.max_ik},
            "right": {"phase": self.right.phase, "k": self.right.k,
                      "cube0": self.right.cube0.tolist(),
                      "cube": env.data.body("red").xpos.tolist(),
                      "contact_events": self.right.contact_events,
                      "push_steps": self.right.push_steps, "max_ik_error": self.right.max_ik},
        }


def act(env, observation):
    """Return model-order joint targets in radians (public expert API)."""
    if env.task != "sort":
        raise ValueError("Sort expert requires Bench('sort')")
    if env.steps == 0 or not hasattr(env, "_sort_expert"):
        env._sort_expert = SortExpert(env)
    return env._sort_expert.action(env)
