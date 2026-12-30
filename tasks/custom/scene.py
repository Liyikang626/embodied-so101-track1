"""Obstacle + instruction dual-arm sorting scene.

Adapts the shared SO-101 Sort bench (same table, tape, zones, arms, cubes and
actuators) without modifying ``project/scene.py``.  Two additions:

* a fixed **barrier** (one or two vertical walls, 80 mm tall) on the tape
  boundaries between the middle (start) zone and the left/right goal zones,
  whose y-extent varies by named variant;
* a reset sampler that draws the two cubes from the part of the middle zone
  that both arms can reach with a vertical grasp (see ``START_RADIUS``) and
  assigns one of two color-to-zone instructions.

Geometry (metres, operator-side left corner is the origin):

* zones (shared): left x[.038,.204], middle x[.222,.378], right x[.396,.562],
  all y[.168,.332]; cubes 30 mm, half-size ``HALF``.
* barrier walls: 12 mm thick, 80 mm tall, centred on x=.213 (left boundary)
  and x=.387 (right boundary), each spanning y in ``[y_front, .34]``.
* arm bases: left (0.119, 0.025), right (0.481, 0.025).
"""

import mujoco as mj
import numpy as np

from project.cameras import WRIST_XYAXES, add_front
from project.joints import JOINTS
from project.scene import HALF, Y, ZONES, make_robot

# Colour -> goal zone instructions.  "A" is the canonical Sort completion
# (green left, red right); "B" swaps the two colours.
INSTRUCTIONS = {
    "A": {"red": "right", "green": "left"},
    "B": {"red": "left", "green": "right"},
}
INSTRUCTION_ORDER = ("A", "B")

# Both-arm vertical-grasp reach: a cube centre must be within this xy distance
# of BOTH arm base axes.  Measured by IK sweeps over the middle zone at grasp
# height and at the 30 mm carry height (see tasks/custom/README.md).
START_RADIUS = 0.275
ARM_BASE_XY = {"left": (0.119, 0.025), "right": (0.481, 0.025)}
BOUNDARY_X = {"left": 0.213, "right": 0.387}
WALL_THICKNESS = 0.012
WALL_HEIGHT = 0.08
WALL_COLOR = [0.22, 0.24, 0.30, 1.0]

# Barrier variants: side -> (y_front, y_back) of the wall on that boundary.
# The straight pick->zone path crosses the boundary at y ~ 0.20-0.24, so every
# wall below blocks it; the routed path must pass in front of ``y_front``.
BARRIER_VARIANTS = {
    "none": {},
    "left_front": {"left": (0.20, 0.34)},
    "right_front": {"right": (0.20, 0.34)},
    "both_front": {"left": (0.20, 0.34), "right": (0.20, 0.34)},
    "left_long": {"left": (0.17, 0.34)},
    "right_long": {"right": (0.17, 0.34)},
    "both_long": {"left": (0.17, 0.34), "right": (0.17, 0.34)},
    # Held-out barrier positions (never used to choose controller constants).
    "left_mid": {"left": (0.19, 0.32)},
    "right_mid": {"right": (0.19, 0.32)},
    "both_mixed": {"left": (0.20, 0.34), "right": (0.17, 0.34)},
    "both_short": {"left": (0.21, 0.33), "right": (0.21, 0.33)},
}
VARIANT_ORDER = tuple(BARRIER_VARIANTS)
DEV_VARIANTS = (
    "none", "left_front", "right_front", "both_front",
    "left_long", "right_long", "both_long",
)
TEST_VARIANTS = ("left_mid", "right_mid", "both_mixed", "both_short")


def barrier_boxes(variant):
    """Collision footprints of a variant: list of (x, y0, y1, half_thickness)."""
    if variant not in BARRIER_VARIANTS:
        raise ValueError(f"unknown barrier variant {variant!r}")
    return [
        (BOUNDARY_X[side], y0, y1, WALL_THICKNESS / 2)
        for side, (y0, y1) in BARRIER_VARIANTS[variant].items()
    ]


def barrier_geom_names(variant):
    return [f"barrier_{side}" for side in BARRIER_VARIANTS[variant]]


_MODEL_CACHE = {}


def make_scene(variant="none"):
    """Compile the shared SO-101 bench plus the barrier walls of ``variant``."""
    if variant in _MODEL_CACHE:
        return _MODEL_CACHE[variant]
    barrier_boxes(variant)  # validates the name
    spec = mj.MjSpec()
    spec.option.timestep = 0.002
    world = spec.worldbody
    world.add_geom(
        name="table", type=mj.mjtGeom.mjGEOM_BOX,
        pos=[0.60, 0.30, -0.02], size=[0.60, 0.30, 0.02],
        rgba=[0.8, 0.8, 0.8, 1],
    )
    world.add_light(pos=[0.30, 0.15, 0.8], dir=[0, 0, -1])
    world.add_camera(
        name="overhead", pos=[0.30, 0.25, 0.8], quat=[1, 0, 0, 0], fovy=50
    )
    add_front(world)
    # Visual-only tape, identical to project.scene.make_scene("sort").
    for x in (0.029, 0.213, 0.387, 0.571):
        start = 0 if x in (0.213, 0.387) else 0.15
        world.add_geom(
            type=mj.mjtGeom.mjGEOM_BOX,
            pos=[x, (start + 0.35) / 2, 0.0001],
            size=[0.009, (0.35 - start) / 2, 0.0001],
            rgba=[0.03, 0.03, 0.03, 1], contype=0, conaffinity=0,
        )
    for y in (0.159, 0.341):
        world.add_geom(
            type=mj.mjtGeom.mjGEOM_BOX,
            pos=[0.3, y, 0.00012], size=[0.28, 0.009, 0.0001],
            rgba=[0.03, 0.03, 0.03, 1], contype=0, conaffinity=0,
        )
    for label, (low, high) in ZONES.items():
        world.add_site(
            name=label, type=mj.mjtGeom.mjGEOM_BOX,
            pos=[(low + high) / 2, sum(Y) / 2, 0.0002],
            size=[(high - low) / 2, (Y[1] - Y[0]) / 2, 0.0002],
            rgba=[0.25, 0.3, 0.36, 0.2],
        )
    # Barrier walls (the custom addition).
    for side, (y0, y1) in BARRIER_VARIANTS[variant].items():
        world.add_geom(
            name=f"barrier_{side}",
            type=mj.mjtGeom.mjGEOM_BOX,
            pos=[BOUNDARY_X[side], (y0 + y1) / 2, WALL_HEIGHT / 2],
            size=[WALL_THICKNESS / 2, (y1 - y0) / 2, WALL_HEIGHT / 2],
            rgba=WALL_COLOR,
        )
    for side in ("left", "right"):
        x = ARM_BASE_XY[side][0]
        frame = world.add_frame(pos=[x, 0.025, 0], quat=[2**-0.5, 0, 0, 2**-0.5])
        robot = make_robot()
        robot.body("camera_link").add_camera(name="wrist", xyaxes=WRIST_XYAXES, fovy=50)
        spec.attach(robot, prefix=f"{side}_", frame=frame)
        for joint in JOINTS:
            name = f"{side}_{joint}"
            actuator = spec.add_actuator(
                name=name, target=name, trntype=mj.mjtTrn.mjTRN_JOINT
            )
            actuator.set_to_position(30.0, kv=0.8)
            actuator.forcelimited = True
            actuator.forcerange = [-2.94, 2.94]
    for cube in ("red", "green"):
        body = world.add_body(name=cube, pos=[0.30, 0.22, HALF])
        body.add_freejoint(name=f"{cube}_free")
        body.add_geom(
            name=f"{cube}_box", type=mj.mjtGeom.mjGEOM_BOX,
            size=[HALF] * 3, mass=0.020,
            rgba=[0.85, 0.1, 0.1, 1] if cube == "red" else [0.1, 0.7, 0.1, 1],
        )
    model = spec.compile()
    model.opt.integrator = mj.mjtIntegrator.mjINT_IMPLICITFAST
    for i in range(model.ngeom):
        name = model.body(model.geom_bodyid[i]).name
        if name.startswith("left_"):
            model.geom_contype[i], model.geom_conaffinity[i] = 4, 3
        elif name.startswith("right_"):
            model.geom_contype[i], model.geom_conaffinity[i] = 2, 5
    for i in range(model.nu):
        dof = model.jnt_dofadr[model.actuator_trnid[i, 0]]
        model.dof_armature[dof] = 0.01
    _MODEL_CACHE[variant] = model
    return model


def in_start_region(x, y):
    """True if (x, y) lies in the middle zone and within both arms' reach."""
    lo, hi = ZONES["middle"]
    if not (lo + HALF <= x <= hi - HALF and Y[0] + HALF <= y <= Y[1] - HALF):
        return False
    return all(
        np.hypot(x - bx, y - by) <= START_RADIUS for bx, by in ARM_BASE_XY.values()
    )


def sample_cubes(seed):
    """Seeded placement of red/green in the reachable part of the middle zone.

    Same rejection-sampling rule as project.scene.reset_scene (centres uniform
    in the region, gap > 2*HALF + 0.002), restricted to the lens where both
    arms can grasp vertically.
    """
    rng = np.random.default_rng(seed)
    lo, hi = ZONES["middle"]
    placed = []
    for _ in ("red", "green"):
        while True:
            xy = rng.uniform([lo + HALF, Y[0] + HALF], [hi - HALF, Y[1] - HALF])
            if not in_start_region(*xy):
                continue
            if all(np.max(np.abs(xy - other)) > 2 * HALF + 0.002 for other in placed):
                break
        placed.append(xy)
    return {"red": placed[0], "green": placed[1]}
