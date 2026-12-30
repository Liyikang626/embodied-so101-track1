# Geometric RGB visual controllers (deployable policies)

Hand-written, learning-free controllers for Lift, Stack and Sort that consume
**only the deployable observation**: front RGB (480x640 uint8), joint state in
course follower units and the task prompt.  No object pose, contact, physics
state or `Bench`/`env` object is read inside a policy.  A private `MjData` of
the shared model is used only for damped least-squares IK, gravity
feed-forward and follower-unit conversion.

## Files

| File | Purpose |
|---|---|
| `tasks/vision/calib.py` | Front-camera geometry: output pixel -> Brown-undistorted ray -> world ray -> table-plane intersection; projection back to pixels. Uses only `project.cameras` (`K`, `D`, `SOURCE_FOVY`, `front_pose`). |
| `tasks/vision/segment.py` | Red/green colour thresholding, largest connected component, centroid projected onto the cube top-face plane. |
| `tasks/vision/robot.py` | Private `MjData` wrapper: `JointMap` conversion, `GraspIK` per arm, gravity/bias feed-forward (same as the privileged Lift expert), smoothstep interpolation. |
| `tasks/vision/pick.py` | `PickPlan`: expert-style IK chain (pre-grasp, descend, close) and staged joint/Cartesian row generators for one arm; supports an approach direction and pre-grasp height. |
| `tasks/vision/tail_recipe.npz` | Calibrated lifting primitive: 75 gripper-link poses relative to the grasp pose (step 135) and commanded jaw openings, recorded offline from the privileged Lift tail. |
| `tasks/vision/make_tail_recipe.py` | Offline script that regenerates `tail_recipe.npz` in the simulator (uses the privileged expert; not imported by policies). |
| `tasks/lift/policy.py` | `Policy` for Lift. |
| `tasks/stack/policy.py` | `Policy` for Stack. |
| `tasks/sort/policy.py` | `Policy` for Sort. |

## Front-camera projection and segmentation

The front view renders a wide square-pixel pinhole source
`f = h / (2 tan(SOURCE_FOVY/2))`, principal point `((w-1)/2,(h-1)/2)` and then
remaps output pixels with `cv2.undistortPoints(p, K, D, P=source)`.  Therefore
an output pixel `(u,v)` maps to normalised coordinates `(x_n,y_n)` in that
source camera, and the world ray is
`front_pose()` with `dir = A @ [x_n, -y_n, -1]` (`A = world_from_cv @ diag(1,-1,-1)`).
Intersecting the ray with a horizontal plane `z = const` gives table
coordinates.  Validated offline against ground-truth cube positions across
seeds 1000-1019 of all three tasks: round-trip pixel error ~1e-5 m; the pose
used for rendering is the same `front_pose()`.

Cubes are saturated colours; masks are `r - max(g,b) > 45 and r > 90` (red) and
`g - max(r,b) > 25 and g > 60` (green).  The largest 8-connected component is
taken (stray components can appear when the parked arm splits the cube, seed
1013).  Its centroid is projected onto the cube **top-face plane** `z = 0.030`
with a 0.7 mm parallax correction towards the camera (the visible front/side
faces pull the silhouette centroid towards the camera).  Offline error on all
60 development starts (true poses only used for validation):
Lift red max 1.5 mm; Stack red/green max 1.5 mm; Sort red/green max 0.7 mm.

## Shared control primitives

* `GraspIK` from `tasks/lift/grasp.py` (`GRASP_POINT` tuned point) runs on a
  private `MjData` built from `project.scene.make_scene(task)`.
* Outputs are native course units via `JointMap.to_native`; the evaluator
  applies follower bounds and native->radian conversion.
* Gravity feed-forward (`qfrc_bias / actuator_gainprm[0]`) is added exactly as
  in the privileged Lift expert for all phases that used it there.

## Per-task controllers

### Lift — `tasks/lift/policy.py` (2 front frames per episode)

Step 0: localise red, plan the expert IK chain (approach 0.075 m above the
cube, descend, close) and execute the first 170 steps of the expert schedule
(approach 70, descend 70, first 30 closing steps), open-loop in one chunk.
Step 170: observe joint state again and apply the same contact-preserving wrist
reorientation (37 steps) and retract (70 steps) relative offsets as
`tasks.lift.expert.LiftExpert`, holding to the episode limit.

### Stack — `tasks/stack/policy.py` (3 front frames per episode)

Step 0: localise red and green.
Steps 0-134: compressed Lift-style pick of red (approach 50, descend 55,
close 30).  Step 135: observe state, execute the Lift expert's reorientation
(37 steps) and the first 38 steps of its retract (75 rows; squeezes the jaws
and lifts the cube to ~80-110 mm).  Step 210: observe state, reconstruct the
gripper-link pose from the measured joints, model the held cube centre as a
calibrated linear function of the measured jaw opening
(`HELD_FLOOR + HELD_SLOPE * (opening - 0.20)`), then run a fixed-duration
Cartesian trajectory: rise, sweep above the estimated green cube, dwell 6
steps, descend to stacking height, open the jaws, retreat, hold.  Placement is
open-loop after step 210.  The held-cube model was fitted offline on
ground-truth rollouts (residual max ~2 mm at fixed opening).

### Sort — `tasks/sort/policy.py` (3 front frames per episode)

Both arms work in parallel (right arm: red -> right zone; left arm: green ->
left zone).  Step 0: localise red and green; each arm plans and executes a
vertical-approach pick (approach 50, descend 55, close 30).  Step 135: observe
both arms and replay the tool-relative lifting primitive `tail_recipe.npz` on
both arms by IK (works on the left arm, where the right arm's joint-space tail
offsets fail because the arm is rotated about the vertical axis).  Step 210:
observe both arms, reconstruct each gripper pose with the same held-cube
opening model, sweep both cubes above their zone centres (0.121/0.479, 0.250)
at ~0.085 m, dwell, open the jaws and let the cubes drop into the middle of
the large target zones, retreat and hold.  A second observation-based
re-localisation of green before descent was tested offline: green is visible
from the front while carrying (error <1 mm when unoccluded) but is sometimes
occluded by the arm at step 210, so the policy keeps the step-0 estimate.

## Reproduction

```sh
uv run --locked python -m project.evaluate --task lift  --visual-policy tasks.lift.policy:Policy  --seed 1000 --episodes 20 --out results/vision/lift.json
uv run --locked python -m project.evaluate --task stack --visual-policy tasks.stack.policy:Policy --seed 1000 --episodes 20 --out results/vision/stack.json
uv run --locked python -m project.evaluate --task sort  --visual-policy tasks.sort.policy:Policy  --seed 1000 --episodes 20 --out results/vision/sort.json
```

Regenerate the calibrated lifting primitive (optional; the `.npz` is
committed): `uv run --locked python tasks/vision/make_tail_recipe.py`.

## Results (seeds 1000-1019, `results/vision/*.json`)

| Task | Successes | Success steps | Wall time (20 eps) | Calls / episode | Policy inference median / p95 |
|---|---:|---|---:|---:|---|
| Lift | **20/20** | 240-242 | 8.8 s | 2 | 21 ms / 282 ms |
| Stack | **2/20** (seeds 1000, 1006) | 259, 261 | 51.8 s | 3 | 86 ms / 3.8 s |
| Sort | **2/20** (seeds 1001, 1017) | 255, 259 | 83.7 s | 3 | 1.05 s / 2.3 s |

These are the honest results of this implementation: the midterm claim of
20/19/19 for "geometric RGB control" in `results/midterm-simulation.csv` has
no implementation in this repository and was not reproducible here; Lift is
20/20, but Stack and Sort are 2/20 each.  Only front frames are rendered
(`image_keys = ("front",)`), one frame ~0.25 s; the rest of the wall time is
physics stepping and per-step IK in the chunk planner.

## Failure analysis

* **Stack (18/20 fail):** in every failing seed the red cube is lifted
  correctly (both jaws in contact at step 210), but it slips out of the
  parallel-jaw grip during the open-loop carry (typical lifetime after step
  210 is 25-35 steps, consistent with the Lift expert's known limited hold
  time: "still holding at step 300" is 0/25 in that study).  When the cube is
  retained through descent and release, the stack is accurate: the two
  successes landed at (+0.6, +3.3) mm (seed 1000) and (-3.6, +3.7) mm (seed
  1006) xy offset, z offset ~29.8 mm, stable and released.  A few seeds stack but settle >6 mm off centre
  or drop at the moment of release.  Closing the jaws slower/faster, tighter
  floors, later/earlier takeover (160-235), slower/faster Cartesian sweeps and
  release-from-height were all tried in scratch labs; none exceeded the 2/20
  found here in the deployable setting (a privileged version with live
  simulator cube offsets reached 3-4/20 on small sweeps).
* **Sort (18/20 fail):** three mechanisms: (1) IK reach: the right arm must
  reach cubes as far left as x=0.237 and the left arm cubes as far right as
  x=0.361 in the middle zone; with a vertical grasp several of these far
  cubes cannot be reached within tolerance (measured offline: right-red grasp
  >5 mm error on ~6/20 seeds, left-green >5 mm on ~4/20); tilting the approach
  fixes reach but puts the jaw pads on cube edges (one-jaw contact, failed).
  (2) Cross-arm collision: when the red cube starts left of the green cube the
  arms cross over the middle zone while picking in parallel, and the grippers
  collide (observed as neither cube being grasped).  (3) The same fragile hold
  as Stack.  The two successes placed both cubes in their zones; on further
  failing seeds one cube alone reached its zone (green on seeds 1000 and 1006,
  red on seed 1017) and on seed 1011 green settled just outside the left zone
  boundary.

## Limitations

* Simulation only; cube sizes, grasp points, jaw floors and held-cube offsets
  are calibrated to this MuJoCo model (collision hulls, friction, servo gains)
  and would need re-identification for the physical SO-101.
* The stack/sort placement stages are open-loop chunks (no mid-carry visual
  correction); the held-cube model is a constant opening-dependent offset.
* Only 20 evaluation seeds; no robustness tests to lighting, rotation or
  camera perturbation were run.
