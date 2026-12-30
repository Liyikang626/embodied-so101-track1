"""Frozen evaluation of the custom obstacle + instruction dual-arm sorting task.

Runs every controller on the same frozen schedule of (seed, instruction,
barrier) episodes and writes per-episode records plus aggregate summaries to
JSON.  All attempts stay in the denominator.

    uv run --locked python -m tasks.custom.evaluate
    uv run --locked python -m tasks.custom.evaluate --methods replan fixed_order
    uv run --locked python -m tasks.custom.evaluate --n 6 --start 1000   # quick dev
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from .controller import METHODS, TaskController
from .env import CustomBench
from .scene import DEV_VARIANTS, TEST_VARIANTS

RESULTS_DIR = Path(__file__).resolve().parent / "results"
DEFAULT_OUT = RESULTS_DIR / "custom_eval.json"

# Frozen evaluation schedule: seeds 2000-2021.  Every pair of
# (instruction A/B) x (barrier variant) appears once: "none" (sanity check),
# the six development barrier layouts, and four held-out layouts that were
# never used to tune controller constants (new wall y-extents / combinations).
FROZEN_VARIANTS = ("none",) + tuple(v for v in DEV_VARIANTS if v != "none") + tuple(TEST_VARIANTS)
FROZEN_START = 2000
FROZEN_N = 2 * len(FROZEN_VARIANTS)  # 22


def frozen_schedule(start=FROZEN_START, n=FROZEN_N):
    rows = []
    for i in range(n):
        variant = FROZEN_VARIANTS[(i // 2) % len(FROZEN_VARIANTS)]
        rows.append({
            "seed": start + i,
            "instruction": "A" if i % 2 == 0 else "B",
            "barrier": variant,
            "unseen_barrier": variant in TEST_VARIANTS,
        })
    return rows


def classify(env, success, timeout, ctrl):
    """Primary failure category plus supporting flags."""
    rep = env.terminal_report()
    cubes = rep["cubes"]
    flags = {
        "cube_barrier_contact": rep["collision_counts"]["cube_barrier"] > 0
        or any(c["barrier_contact"] for c in cubes.values()),
        "arm_barrier_contact": rep["collision_counts"]["arm_barrier"] > 0,
        "arm_arm_contact": rep["collision_counts"]["arm_arm"] > 0,
        "wrong_zone": any(
            c["in_zone"][z] and z != c["instructed_zone"]
            for c in cubes.values() for z in c["in_zone"]
        ),
        "both_in_instructed_zones": all(c["in_instructed_zone"] for c in cubes.values()),
        "dropped": any(a["lost_events"] > 0 for a in ctrl.report()["arms"].values()),
        "replanned": any(a["replans"] > 0 for a in ctrl.report()["arms"].values()),
    }
    if success:
        reason = "success"
    elif flags["wrong_zone"] and not flags["cube_barrier_contact"]:
        reason = "wrong_zone"
    elif flags["cube_barrier_contact"]:
        reason = "cube_barrier_collision"
    elif flags["dropped"]:
        reason = "dropped_cube"
    elif timeout:
        reason = "timeout_incomplete"
    elif flags["both_in_instructed_zones"]:
        reason = "not_stable_or_withdrawn"
    else:
        reason = "other"
    return reason, flags


def run_episode(env, method, seed, instruction, barrier, unseen=False):
    env.reset(seed=seed, options={"instruction": instruction, "barrier": barrier})
    ctrl = TaskController(env, method=method)
    obs = env.data.qpos.copy()
    success = timeout = False
    t0 = time.time()
    while True:
        action = ctrl.act(env, obs)
        obs, _, success, timeout, _ = env.step(action)
        if success or timeout:
            break
    elapsed = time.time() - t0
    reason, flags = classify(env, success, timeout, ctrl)
    rep = env.terminal_report()
    creport = ctrl.report()
    return {
        "method": method,
        "seed": seed,
        "instruction": instruction,
        "mapping": env.mapping,
        "barrier": barrier,
        "unseen_barrier": bool(unseen),
        "red_xy": env.episode_layout["red_xy"],
        "green_xy": env.episode_layout["green_xy"],
        "success": bool(success),
        "steps": int(env.steps),
        "timeout": bool(timeout),
        "failure_reason": reason,
        "flags": flags,
        "collisions": rep["collision_counts"],
        "first_collision_step": rep["first_collision_step"],
        "zones_end": rep["zones_end"],
        "cubes_end": {
            c: {"pos": v["pos"], "in_zone": v["in_zone"],
                "instructed_zone": v["instructed_zone"]}
            for c, v in rep["cubes"].items()
        },
        "assignment": {s: {"cube": a["cube"], "zone": a["zone"]}
                       for s, a in creport["arms"].items()},
        "order": creport["order"],
        "route_initial": {s: a["route_initial"] for s, a in creport["arms"].items()},
        "route_final": {s: a["route_final"] for s, a in creport["arms"].items()},
        "replans": sum(a["replans"] for a in creport["arms"].values()),
        "retries": sum(a["retries"] for a in creport["arms"].values()),
        "lost_events": sum(a["lost_events"] for a in creport["arms"].values()),
        "controller_events": creport["controller_events"],
        "arm_final_modes": {s: a["mode"] for s, a in creport["arms"].items()},
        "wall_time_s": round(elapsed, 2),
    }


def summarize(rows, key_fields=("method",)):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in key_fields)].append(r)

    def stats(rs):
        n = len(rs)
        succ = [r for r in rs if r["success"]]
        steps = [r["steps"] for r in rs]
        clean = [r for r in succ if r["collisions"]["cube_barrier"] == 0]
        out = {
            "n": n,
            "successes": len(succ),
            "success_rate": round(len(succ) / n, 4) if n else 0.0,
            "clean_successes": len(clean),
            "clean_success_rate": round(len(clean) / n, 4) if n else 0.0,
            "mean_steps_all": round(sum(steps) / n, 1) if n else None,
            "median_steps_all": round(sorted(steps)[n // 2], 1) if n else None,
            "mean_steps_success": (
                round(sum(r["steps"] for r in succ) / len(succ), 1) if succ else None
            ),
            "cube_barrier_collision_rate": round(
                sum(r["collisions"]["cube_barrier"] > 0 for r in rs) / n, 4
            ) if n else 0.0,
            "arm_barrier_contact_rate": round(
                sum(r["collisions"]["arm_barrier"] > 0 for r in rs) / n, 4
            ) if n else 0.0,
            "arm_arm_contact_rate": round(
                sum(r["collisions"]["arm_arm"] > 0 for r in rs) / n, 4
            ) if n else 0.0,
            "replanned_episodes": sum(r["replans"] > 0 for r in rs),
            "failure_reasons": dict(sorted(
                {k: sum(r["failure_reason"] == k for r in rs)
                 for k in {r["failure_reason"] for r in rs}}.items()
            )),
        }
        return out

    result = {}
    for key in sorted(groups):
        result["|".join(str(k) for k in key)] = stats(groups[key])
    return result


def markdown_tables(summary):
    lines = []
    lines.append("### Overall")
    lines.append("| method | n | success | success % | clean success % | mean steps (all) | mean steps (success) | cube-barrier episodes | arm-barrier episodes |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for m in METHODS:
        s = summary["by_method"].get(m)
        if not s:
            continue
        lines.append(
            f"| {m} | {s['n']} | {s['successes']} | {100 * s['success_rate']:.1f} | "
            f"{100 * s['clean_success_rate']:.1f} | "
            f"{s['mean_steps_all']} | {s['mean_steps_success']} | "
            f"{100 * s['cube_barrier_collision_rate']:.1f}% | "
            f"{100 * s['arm_barrier_contact_rate']:.1f}% |"
        )
    for title, key in (("Per instruction", "by_instruction"),
                       ("Per barrier variant", "by_barrier"),
                       ("Seen vs unseen barrier", "by_split")):
        lines.append("")
        lines.append(f"### {title}")
        sub = summary[key]
        combos = sorted({k.split("|")[1] for k in sub}) if "|" in next(iter(sub), "") else [""]
        header = "| method | " + " | ".join(combos) + " |"
        lines.append(header)
        lines.append("|---|" + "---:|" * len(combos))
        for m in METHODS:
            cells = []
            for c in combos:
                k = f"{m}|{c}" if c else m
                s = sub.get(k)
                cells.append(
                    f"{s['successes']}/{s['n']} ({100 * s['success_rate']:.0f}%), "
                    f"{s['mean_steps_all']} st" if s else "-"
                )
            lines.append(f"| {m} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--methods", nargs="+", default=list(METHODS), choices=list(METHODS))
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--start", type=int, default=FROZEN_START)
    p.add_argument("--n", type=int, default=FROZEN_N)
    p.add_argument("--seeds", type=int, nargs="*", help="explicit seed list (overrides --start/--n)")
    p.add_argument("--only-barrier", default=None)
    p.add_argument("--only-instruction", default=None)
    p.add_argument("--no-write", action="store_true")
    args = p.parse_args()

    if args.seeds:
        schedule = [{"seed": s,
                     "instruction": args.only_instruction or ("A" if i % 2 == 0 else "B"),
                     "barrier": args.only_barrier or FROZEN_VARIANTS[(i // 2) % len(FROZEN_VARIANTS)],
                     "unseen_barrier": False}
                    for i, s in enumerate(args.seeds)]
        for row in schedule:
            row["unseen_barrier"] = row["barrier"] in TEST_VARIANTS
    else:
        schedule = frozen_schedule(args.start, args.n)
        if args.only_barrier:
            schedule = [r for r in schedule if r["barrier"] == args.only_barrier]
        if args.only_instruction:
            schedule = [r for r in schedule if r["instruction"] == args.only_instruction]

    env = CustomBench()
    rows = []
    t0 = time.time()
    for method in args.methods:
        for sched in schedule:
            row = run_episode(env, method, sched["seed"], sched["instruction"],
                              sched["barrier"], sched["unseen_barrier"])
            rows.append(row)
            print(
                f"{method:15s} seed={row['seed']} {row['instruction']} {row['barrier']:12s} "
                f"success={int(row['success'])} steps={row['steps']:3d} "
                f"reason={row['failure_reason']:24s} "
                f"coll=cube{row['collisions']['cube_barrier']}/arm{row['collisions']['arm_barrier']}"
                f"/arms{row['collisions']['arm_arm']} lost={row['lost_events']}",
                flush=True,
            )
    summary = {
        "by_method": summarize(rows, ("method",)),
        "by_instruction": summarize(rows, ("method", "instruction")),
        "by_barrier": summarize(rows, ("method", "barrier")),
        "by_split": summarize(rows, ("method", "unseen_barrier")),
    }
    result = {
        "task": "custom",
        "protocol": {
            "schedule": "frozen seeds 2000+; instruction x barrier factorial",
            "frozen_variants": list(FROZEN_VARIANTS),
            "dev_variants": list(DEV_VARIANTS),
            "unseen_variants": list(TEST_VARIANTS),
            "episode_cap": 300,
            "success_rule": "both cubes fully inside instructed zones, resting and still for 10 consecutive control steps, no cube-barrier contact",
        },
        "methods": list(args.methods),
        "episodes": rows,
        "summary": summary,
        "wall_time_s": round(time.time() - t0, 1),
    }
    md = markdown_tables(summary)
    result["markdown"] = md
    if not args.no_write:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("\n" + md)
    print(f"\nwall time {result['wall_time_s']} s; wrote {args.out if not args.no_write else '(not written)'}")


if __name__ == "__main__":
    main()
