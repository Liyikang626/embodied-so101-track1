"""Privileged Lift expert; physical state changes only through Bench.step.

This controller is for collecting simulation demonstrations. It reads the cube
pose and must not be reported as an RGB-only deployable policy.
"""

import mujoco as mj
import numpy as np

from .grasp import GRASP_LOCAL, GraspIK

# Nominal mesh pads differ from their collision convex hull. This offset is
# an explicit baseline configuration, not a calibrated physical pad pose.
CLOSED = 0.20
GRASP_POINT = GRASP_LOCAL + np.array([0.010, 0.0, -0.003])
PREGRASP_HEIGHT = 0.075
LIFT_HEIGHT = 0.080
PHASE_ENDS = (70, 140, 190, 280)
TAIL_START_STEP = 170
TAIL_DURATIONS = (37, 70)
# Model-based shooting on development seed 0 selected these two relative
# arm poses. The gripper entries are absolute angles, in model radians.
TAIL_ARM_OFFSETS = np.array([
    [-0.04708571715251636, 0.485355485396783, 0.04469368093875534,
     -0.1943474093268043, 0.41214856929298815],
    [0.07216363713198636, -0.86758191387804, -0.8825968775154849,
     1.0874513990968975, -2.371801521581035],
])
TAIL_GRIPPER = (0.42110979849886554, 0.21040860376238574)
TAIL_END_FRACTION = 0.95
TAIL_JAW_MARGIN = 0.025


class VerticalLiftExpert:
    """Staged baseline, evaluated by the unchanged shared success criterion."""

    def __init__(self, env, side="right", cube="red"):
        self.ik = GraspIK(env, side=side)
        self.start_step = env.steps
        self.cube_name = cube
        self.jaws = (
            f"{side}_gripper_link", f"{side}_moving_jaw_so101_v1_link"
        )
        # Hold the other arm's existing commands rather than its sagged pose.
        measured = env.data.qpos[env.addr]
        self.start = env.data.ctrl.copy()
        self.start[self.ik.arm_actuators] = measured[self.ik.arm_actuators]
        self.start[self.ik.gripper_actuator] = measured[self.ik.gripper_actuator]
        self.cube = env.data.body(cube).xpos.copy()
        self.phase = "approach"
        self.results = []
        self.previous_ik = self.start.copy()
        self.max_path_ik_error = 0.0
        self.lift_started_with_contacts = None
        seed = self.start.copy()
        self.targets = []
        for dz, opening in (
            (PREGRASP_HEIGHT, 0.65), (0.0, 0.65),
            (0.0, CLOSED), (LIFT_HEIGHT, CLOSED),
        ):
            goal = self.cube + [0, 0, dz]
            result = self.ik.solve(
                goal, seed_action=seed, gripper=opening, local_point=GRASP_POINT
            )
            self.results.append(result)
            self.targets.append(result.action.copy())
            seed = result.action.copy()

    def action(self, env):
        # The approach interpolates joints; descend/lift interpolate Cartesian
        # points, solving IK on the previous solution's branch.
        names = ("approach", "descend", "close", "lift")
        previous = self.start
        start_step = 0
        elapsed = env.steps - self.start_step
        for target, end, name in zip(self.targets, PHASE_ENDS, names):
            if elapsed < end:
                self.phase = name
                fraction = np.clip(
                    (elapsed - start_step + 1) / (end - start_step), 0, 1
                )
                fraction = fraction * fraction * (3 - 2 * fraction)
                if name == "approach":
                    action = previous + fraction * (target - previous)
                else:
                    height = {
                        "descend": PREGRASP_HEIGHT * (1 - fraction),
                        "close": 0.0, "lift": LIFT_HEIGHT * fraction,
                    }[name]
                    opening = 0.65
                    if name == "close":
                        opening += fraction * (CLOSED - 0.65)
                    elif name == "lift":
                        opening = CLOSED
                        if self.lift_started_with_contacts is None:
                            self.lift_started_with_contacts = all(
                                env.contact(self.cube_name, jaw) for jaw in self.jaws
                            )
                    result = self.ik.solve(
                        self.cube + [0, 0, height], seed_action=self.previous_ik,
                        gripper=opening, local_point=GRASP_POINT,
                    )
                    self.max_path_ik_error = max(
                        self.max_path_ik_error, result.position_error_m
                    )
                    action = result.action
                self.previous_ik = action.copy()
                return self.compensate(action, env)
            previous = target
            start_step = end
        self.phase = "hold"
        return self.compensate(self.previous_ik, env)

    def compensate(self, action, env):
        scratch = self.ik.scratch
        scratch.qpos[env.addr] = action
        scratch.qvel[:] = 0
        mj.mj_forward(env.model, scratch)
        corrected = action.copy()
        arm = self.ik.arm_actuators
        corrected[arm] += (
            scratch.qfrc_bias[self.ik.dof_indices]
            / env.model.actuator_gainprm[arm, 0]
        )
        return np.clip(corrected, env.action_space.low, env.action_space.high)


class LiftExpert(VerticalLiftExpert):
    """Align with IK, establish contact, then rotate and retract to lift.

    The measured joint pose at step 170 anchors both tail poses, so object
    placement still changes the complete trajectory through the IK prefix.
    """

    def __init__(self, env, side="right", cube="red"):
        super().__init__(env, side=side, cube=cube)
        self.tail_start = None
        self.tail_targets = None

    def action(self, env):
        elapsed = env.steps - self.start_step
        if elapsed < TAIL_START_STEP:
            return super().action(env)
        if self.tail_start is None:
            # Measure only the controlled arm. The other arm may sag under
            # its held targets; copying that sag would silently change them.
            measured = env.data.qpos[env.addr]
            self.tail_start = self.start.copy()
            self.tail_start[self.ik.arm_actuators] = measured[self.ik.arm_actuators]
            self.tail_start[self.ik.gripper_actuator] = measured[self.ik.gripper_actuator]
            self.tail_targets = []
            for offset, opening in zip(TAIL_ARM_OFFSETS, TAIL_GRIPPER):
                target = self.tail_start.copy()
                target[self.ik.arm_actuators] += offset
                target[self.ik.gripper_actuator] = opening
                self.tail_targets.append(np.clip(
                    target, env.action_space.low, env.action_space.high
                ))
            # A small inward refinement reduces endpoint saturation and keeps
            # the cube pinched longer; selected using development seeds only.
            first, second = self.tail_targets
            second = first + TAIL_END_FRACTION * (second - first)
            second[self.ik.gripper_actuator] -= TAIL_JAW_MARGIN
            self.tail_targets[1] = np.clip(
                second, env.action_space.low, env.action_space.high
            )
            self.lift_started_with_contacts = all(
                env.contact(self.cube_name, jaw) for jaw in self.jaws
            )
        elapsed -= TAIL_START_STEP
        first, second = TAIL_DURATIONS
        if elapsed < first:
            self.phase = "reorient"
            begin, target, duration, index = (
                self.tail_start, self.tail_targets[0], first, elapsed
            )
        elif elapsed < first + second:
            self.phase = "retract_lift"
            begin, target, duration, index = (
                self.tail_targets[0], self.tail_targets[1], second, elapsed - first
            )
        else:
            self.phase = "hold"
            return self.tail_targets[-1].copy()
        fraction = (index + 1) / duration
        fraction = fraction * fraction * (3 - 2 * fraction)
        return np.clip(
            begin + (target - begin) * fraction,
            env.action_space.low, env.action_space.high,
        )


def act(env, observation):
    """Return model-order joint position targets in radians (public expert API)."""
    if env.task != "lift":
        raise ValueError("Lift expert requires Bench('lift')")
    if env.steps == 0 or not hasattr(env, "_lift_expert"):
        env._lift_expert = LiftExpert(env)
    return env._lift_expert.action(env)


def vertical_act(env, observation):
    """Straight vertical-lift ablation using the same IK/contact prefix."""
    if env.task != "lift":
        raise ValueError("Lift expert requires Bench('lift')")
    if env.steps == 0 or not hasattr(env, "_lift_expert"):
        env._lift_expert = VerticalLiftExpert(env)
    return env._lift_expert.action(env)


def diagnostics(env):
    controller = getattr(env, "_lift_expert", None)
    if controller is None:
        return {}
    # The relative-pose controller only executes the first three IK plans;
    # the fourth plan belongs to the vertical-lift ablation.
    results = controller.results[:3] if isinstance(controller, LiftExpert) else controller.results
    return {
        "phase": controller.phase,
        "ik_position_errors": [float(r.position_error_m) for r in results],
        "ik_angle_errors": [float(r.orientation_error_rad) for r in results],
        "ik_converged": [bool(r.converged) for r in results],
        "max_path_ik_position_error_m": float(controller.max_path_ik_error),
        "lift_started_with_contacts": controller.lift_started_with_contacts,
        "tail_start_rad": (
            controller.tail_start.tolist()
            if getattr(controller, "tail_start", None) is not None else None
        ),
        "tail_targets_rad": (
            [target.tolist() for target in controller.tail_targets]
            if getattr(controller, "tail_targets", None) is not None else None
        ),
    }
