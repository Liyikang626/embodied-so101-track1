"""Physical criterion and controller regression checks for member B's Lift work.

Run from the repository root with:
    uv run --locked python -m unittest tasks.lift.test_expert
"""

import unittest
from unittest.mock import patch

import mujoco as mj
import numpy as np

from project.env import Bench
from project.scene import HALF
from .expert import LiftExpert, act
from .grasp import GraspIK


FIXED_JAW = "right_gripper_link"
MOVING_JAW = "right_moving_jaw_so101_v1_link"


class LiftCriteriaTests(unittest.TestCase):
    def setUp(self):
        self.env = Bench("lift")
        self.env.reset(seed=0)

    def place_cube(self, bottom):
        # Construct a diagnostic state, then let the actual shared criterion
        # read MuJoCo's updated position and orientation.
        self.env.data.joint("red_free").qpos[:3] = [0.45, 0.20, bottom + HALF]
        mj.mj_forward(self.env.model, self.env.data)

    def test_airborne_cube_without_grasp_is_rejected(self):
        self.place_cube(0.10)
        self.assertFalse(self.env.contact("red", FIXED_JAW))
        self.assertFalse(self.env.contact("red", MOVING_JAW))
        self.assertFalse(self.env.satisfies())

    def test_each_unilateral_contact_is_rejected(self):
        self.place_cube(0.10)
        for only_jaw in (FIXED_JAW, MOVING_JAW):
            with self.subTest(only_jaw=only_jaw):
                with patch.object(
                    self.env, "contact", side_effect=lambda a, b: b == only_jaw
                ):
                    self.assertFalse(self.env.satisfies())

    def test_two_contacts_below_required_height_are_rejected(self):
        self.place_cube(0.049)
        with patch.object(self.env, "contact", return_value=True):
            self.assertFalse(self.env.satisfies())
        # A rotated cube may have its centre above 65 mm while a corner is
        # still below the required 50 mm clearance.
        joint = self.env.data.joint("red_free")
        joint.qpos[2] = 0.071
        joint.qpos[3:] = [np.cos(np.pi / 8), np.sin(np.pi / 8), 0, 0]
        mj.mj_forward(self.env.model, self.env.data)
        with patch.object(self.env, "contact", return_value=True):
            self.assertFalse(self.env.satisfies())


class LiftControllerTests(unittest.TestCase):
    def setUp(self):
        self.env = Bench("lift")
        self.obs, _ = self.env.reset(seed=0)

    def test_ik_preserves_live_physics_and_returns_bounded_action(self):
        self.env.step(self.obs[self.env.addr].copy())
        snapshot = {
            "qpos": self.env.data.qpos.copy(),
            "qvel": self.env.data.qvel.copy(),
            "ctrl": self.env.data.ctrl.copy(),
            "time": self.env.data.time,
            "steps": self.env.steps,
        }
        result = GraspIK(self.env).solve(
            self.env.data.body("red").xpos + [0.0, 0.0, 0.075]
        )
        self.assertTrue(self.env.action_space.contains(result.action))
        self.assertTrue(np.isfinite(result.action).all())
        self.assertTrue(np.isfinite(result.position_error_m))
        self.assertTrue(np.isfinite(result.orientation_error_rad))
        for field in ("qpos", "qvel", "ctrl"):
            np.testing.assert_array_equal(getattr(self.env.data, field), snapshot[field])
        self.assertEqual(self.env.data.time, snapshot["time"])
        self.assertEqual(self.env.steps, snapshot["steps"])

    def test_ik_on_one_arm_preserves_other_arm_targets(self):
        dual = Bench("sort")
        obs, _ = dual.reset(seed=0)
        seed = obs[dual.addr].copy()
        result = GraspIK(dual, side="left").solve(
            [0.119, 0.24, 0.06], seed_action=seed
        )
        self.assertEqual(result.action.shape, (12,))
        self.assertTrue(dual.action_space.contains(result.action))
        np.testing.assert_array_equal(result.action[6:], seed[6:])

    def test_reusable_right_controller_preserves_left_arm_through_tail(self):
        dual = Bench("sort")
        obs, _ = dual.reset(seed=0)
        controller = LiftExpert(dual, side="right", cube="green")
        hold = obs[dual.addr].copy()
        try:
            compensated = controller.compensate(hold, dual)
            np.testing.assert_array_equal(compensated[:6], hold[:6])
            for _ in range(170):
                dual.step(hold)
            anchor = np.clip(dual.data.qpos[dual.addr],
                             dual.action_space.low, dual.action_space.high)
            action = controller.action(dual)
            self.assertTrue(dual.action_space.contains(action))
            # Preserve the targets held throughout the prefix, rather than
            # issuing a new target equal to the other arm's sagged pose.
            np.testing.assert_array_equal(action[:6], controller.start[:6])
            self.assertGreater(np.linalg.norm(action[6:] - anchor[6:]), 1e-5)
        finally:
            dual.close()

    def test_reusable_left_green_controller_uses_its_own_stage_clock(self):
        dual = Bench("sort")
        obs, _ = dual.reset(seed=0)
        hold = obs[dual.addr].copy()
        try:
            for _ in range(10):
                dual.step(hold)
            untouched_right = dual.data.ctrl[6:].copy()
            controller = LiftExpert(dual, side="left", cube="green")
            np.testing.assert_array_equal(controller.cube, dual.data.body("green").xpos)
            self.assertEqual(controller.ik.body_id, dual.model.body("left_gripper_link").id)
            for _ in range(60):
                action = controller.action(dual)
                self.assertTrue(dual.action_space.contains(action))
                np.testing.assert_array_equal(action[6:], untouched_right)
                dual.step(action)
            controller.action(dual)
            # Global step 70 is only this helper's step 60: a newly created
            # helper must still be approaching, not skip ahead to descent.
            self.assertEqual(dual.steps, 70)
            self.assertEqual(controller.phase, "approach")
        finally:
            dual.close()

    def test_action_is_bounded_and_reset_is_deterministic(self):
        first = act(self.env, self.obs)
        self.assertTrue(self.env.action_space.contains(first))
        self.assertTrue(np.isfinite(first).all())
        # This also checks that an old controller attached to an environment
        # cannot leak its previous episode's trajectory through a reset.
        self.env.step(first)
        second_obs, _ = self.env.reset(seed=0)
        second = act(self.env, second_obs)
        np.testing.assert_array_equal(first, second)

    def test_reset_to_new_seed_discards_previous_episode_tail(self):
        obs = self.obs
        # Advance beyond the point where the controller measures its relative
        # tail anchor, then reuse this same environment for a different cube.
        for _ in range(171):
            obs, _, _, _, _ = self.env.step(act(self.env, obs))
        reused_obs, _ = self.env.reset(seed=1)
        fresh = Bench("lift")
        fresh_obs, _ = fresh.reset(seed=1)
        try:
            for _ in range(171):
                reused_action = act(self.env, reused_obs)
                fresh_action = act(fresh, fresh_obs)
                np.testing.assert_array_equal(reused_action, fresh_action)
                reused_obs, _, _, _, _ = self.env.step(reused_action)
                fresh_obs, _, _, _, _ = fresh.step(fresh_action)
            np.testing.assert_array_equal(reused_obs, fresh_obs)
        finally:
            fresh.close()

    def test_seed_zero_rollout_obeys_horizon_and_real_success_criterion(self):
        obs = self.obs
        for _ in range(300):
            action = act(self.env, obs)
            self.assertTrue(self.env.action_space.contains(action))
            obs, reward, success, timeout, info = self.env.step(action)
            self.assertTrue(np.isfinite(obs).all())
            self.assertEqual(info["success"], success)
            self.assertEqual(reward, float(success))
            if success or timeout:
                break
        self.assertTrue(success, "Development seed 0 must achieve the shared physical Lift criterion")
        self.assertFalse(timeout)
        self.assertLessEqual(self.env.steps, 300)
        self.assertAlmostEqual(self.env.data.time, self.env.steps * 0.02, places=9)
        red = self.env.data.body("red")
        bottom = red.xpos[2] - HALF * np.abs(red.xmat.reshape(3, 3)[2]).sum()
        self.assertGreaterEqual(bottom, 0.05)
        self.assertTrue(self.env.contact("red", FIXED_JAW))
        self.assertTrue(self.env.contact("red", MOVING_JAW))
        self.assertTrue(self.env.satisfies())


if __name__ == "__main__":
    unittest.main()
