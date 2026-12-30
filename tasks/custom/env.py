"""Gymnasium bench for the obstacle + instruction dual-arm sorting task.

Mirrors ``project.env.Bench`` (same model, action space, 2 ms physics, 20 ms
control, 300-step cap, resting/still checks and 10-step stable streak) and adds
the instruction mapping, barrier variant and collision accounting.
"""

import gymnasium as gym
import mujoco as mj
import numpy as np

from project.scene import HALF, Y, ZONES

from .scene import (
    BARRIER_VARIANTS, INSTRUCTION_ORDER, INSTRUCTIONS, VARIANT_ORDER,
    barrier_geom_names, make_scene, sample_cubes,
)

CUBES = ("red", "green")


class CustomBench(gym.Env):
    def __init__(self, variant=None):
        # variant None -> model has no barrier; reset() recompiles per variant.
        self.model = make_scene("none" if variant is None else variant)
        self.variant = "none" if variant is None else variant
        self.task = "custom"
        self._bind_model()
        self.instruction = None
        self.mapping = None
        self.collision = {}

    def _bind_model(self):
        joints = self.model.actuator_trnid[:, 0]
        self.addr = self.model.jnt_qposadr[joints]
        low, high = self.model.jnt_range[joints].T
        self.action_space = gym.spaces.Box(low, high, dtype=np.float64)
        self.observation_space = gym.spaces.Box(
            -np.inf, np.inf, (self.model.nq,), np.float64
        )

    # ------------------------------------------------------------------ reset
    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        options = options or {}
        s = int(seed) if seed is not None else int(self.np_random.integers(1 << 30))
        instruction = options.get("instruction")
        if instruction is None:
            instruction = INSTRUCTION_ORDER[s % len(INSTRUCTION_ORDER)]
        if instruction not in INSTRUCTIONS:
            raise ValueError(f"unknown instruction {instruction!r}")
        variant = options.get("barrier")
        if variant is None:
            variant = VARIANT_ORDER[(s // len(INSTRUCTION_ORDER)) % len(VARIANT_ORDER)]
        if variant not in BARRIER_VARIANTS:
            raise ValueError(f"unknown barrier variant {variant!r}")
        if variant != self.variant:
            self.model = make_scene(variant)
            self.variant = variant
            self._bind_model()
        self.instruction = instruction
        self.mapping = dict(INSTRUCTIONS[instruction])
        self.data = mj.MjData(self.model)
        placed = sample_cubes(s)
        for cube in CUBES:
            x, y = placed[cube]
            self.data.joint(f"{cube}_free").qpos[:3] = [x, y, HALF]
        mj.mj_forward(self.model, self.data)
        self.steps = self.streak = 0
        self.collision = {
            "cube_barrier": [],   # [(step, cube)]
            "arm_barrier": [],    # [(step, side)]
            "arm_arm": [],        # [(step,)]
        }
        # Geom sets for contact queries.
        names = [self.model.body(self.model.geom_bodyid[g]).name
                 for g in range(self.model.ngeom)]
        self._geoms = {
            "barrier": {self.model.geom(n).id for n in barrier_geom_names(variant)},
            "left": {g for g, n in enumerate(names) if n.startswith("left_")},
            "right": {g for g, n in enumerate(names) if n.startswith("right_")},
            "red": {self.model.geom("red_box").id},
            "green": {self.model.geom("green_box").id},
            "table": {self.model.geom("table").id},
        }
        self.episode_layout = {
            "seed": s,
            "instruction": instruction,
            "mapping": dict(self.mapping),
            "barrier": variant,
            "red_xy": [float(v) for v in placed["red"]],
            "green_xy": [float(v) for v in placed["green"]],
        }
        return self.data.qpos.copy(), {}

    # ------------------------------------------------------------- predicates
    def _touching(self, a_set, b_set):
        for contact in self.data.contact:
            if contact.dist > 0:
                continue
            g1, g2 = int(contact.geom1), int(contact.geom2)
            if (g1 in a_set and g2 in b_set) or (g2 in a_set and g1 in b_set):
                return True
        return False

    def contact(self, body_a, body_b):
        """Same semantics as project.env.Bench.contact (dist <= 0)."""
        a = self.model.body(body_a).id
        b = self.model.body(body_b).id
        for contact in self.data.contact:
            pair = self.model.geom_bodyid[[contact.geom1, contact.geom2]]
            if contact.dist <= 0 and set(pair) == {a, b}:
                return True
        return False

    def cube_barrier_contact(self, cube=None):
        cubes = CUBES if cube is None else (cube,)
        barrier = self._geoms["barrier"]
        return bool(barrier) and any(
            self._touching(self._geoms[c], barrier) for c in cubes
        )

    def arm_barrier_contact(self):
        barrier = self._geoms["barrier"]
        if not barrier:
            return []
        return [s for s in ("left", "right") if self._touching(self._geoms[s], barrier)]

    def arm_arm_contact(self):
        return self._touching(self._geoms["left"], self._geoms["right"])

    def cube_table_contact(self, cube):
        return self._touching(self._geoms[cube], self._geoms["table"])

    def still(self, name):
        velocity = self.data.joint(name + "_free").qvel
        return (
            np.linalg.norm(velocity[:3]) < 0.015 and np.linalg.norm(velocity[3:]) < 0.5
        )

    def _zone_checks(self, name, zone):
        body = self.data.body(name)
        x, y, z = body.xpos
        dx, dy, dz = np.abs(body.xmat.reshape(3, 3)).sum(axis=1) * HALF
        lo, hi = ZONES[zone]
        contained = (
            lo <= x - dx and x + dx <= hi
            and Y[0] <= y - dy and y + dy <= Y[1]
            and abs(z - dz) < 0.003
        )
        return bool(contained), bool(contained and self.still(name))

    def in_zone(self, name, zone):
        return self._zone_checks(name, zone)[1]

    def in_zone_resting(self, name, zone):
        return self._zone_checks(name, zone)[0]

    def satisfies(self):
        return (
            self.in_zone("red", self.mapping["red"])
            and self.in_zone("green", self.mapping["green"])
            and not self.cube_barrier_contact()
        )

    # -------------------------------------------------------------------- step
    def step(self, action):
        if not self.action_space.contains(np.asarray(action, dtype=np.float64)):
            raise ValueError("Expected finite joint targets in model limits (radians)")
        self.data.ctrl[:] = action
        mj.mj_step(self.model, self.data, nstep=10)
        mj.mj_forward(self.model, self.data)
        self.steps += 1
        # Collision bookkeeping (contacts generated during this control step).
        for cube in CUBES:
            if self.cube_barrier_contact(cube):
                self.collision["cube_barrier"].append((self.steps, cube))
        for side in self.arm_barrier_contact():
            self.collision["arm_barrier"].append((self.steps, side))
        if self.arm_arm_contact():
            self.collision["arm_arm"].append((self.steps,))
        self.streak = self.streak + 1 if self.satisfies() else 0
        success = self.streak >= 10
        return (
            self.data.qpos.copy(),
            float(success),
            success,
            self.steps >= 300 and not success,
            {"success": success},
        )

    # ------------------------------------------------------------- diagnostics
    def terminal_report(self):
        cubes = {}
        for cube in CUBES:
            body = self.data.body(cube)
            x, y, z = (float(v) for v in body.xpos)
            zones = {label: bool(self.in_zone_resting(cube, label)) for label in ZONES}
            cubes[cube] = {
                "pos": [round(x, 4), round(y, 4), round(z, 4)],
                "in_zone": zones,
                "instructed_zone": self.mapping[cube],
                "in_instructed_zone": zones[self.mapping[cube]],
                "still": bool(self.still(cube)),
                "barrier_contact": bool(self.cube_barrier_contact(cube)),
            }
        return {
            "zones_end": {
                c: [k for k, v in d["in_zone"].items() if v] for c, d in cubes.items()
            },
            "cubes": cubes,
            "collision_counts": {k: len(v) for k, v in self.collision.items()},
            "first_collision_step": {
                k: (v[0][0] if v else None) for k, v in self.collision.items()
            },
        }
