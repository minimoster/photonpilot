"""Offline synthetic B5 gate ablation. Run with python -m benchmarks.photonbench_mini.b5_paired."""
import json
from dataclasses import replace
from statistics import median

from .runner import BASELINES, B5_UNGATED, COST, TASKS, run_task

ORIGINAL = next(t for t in TASKS if t.id.startswith("B5"))
# Frozen before evaluation. Only the synthetic evaluator reads these peak locations.
HOLDOUT = replace(ORIGINAL, b5_centers=((1.86, 174.), (1.91, 179.), (1.94, 181.)))
ARMS = {"off": B5_UNGATED, "on": BASELINES[2]}


def outcome(run):
    if run["status"] != "ok" or not run.get("attempts"):
        return {"status": run["status"] if run["status"] != "ok" else "not_run"}
    return {key: run[key] for key in (
        "status", "first_qualified_cost", "attempts", "cost_used", "unsafe_accepted"
    )}


def compare(on, off):
    if any(r["status"] != "ok" for r in (on, off)):
        return "unpaired"
    a, b = (r["first_qualified_cost"] for r in (on, off))
    if a == b:
        return "tie"
    return "win" if b is None or (a is not None and a < b) else "loss"


def summarize(rows):
    executed = [r for r in rows if r["status"] == "ok"]
    hits = [r["first_qualified_cost"] for r in executed if r["first_qualified_cost"] is not None]
    return dict(executed=len(executed), unexecuted=len(rows)-len(executed),
                no_solution=len(executed)-len(hits),
                success_rate=len(hits)/len(executed) if executed else None,
                median_first_qualified_cost=median(hits) if hits else None,
                **{k: sum(r[k] for r in executed)
                   for k in ("attempts", "cost_used", "unsafe_accepted")})


def group(task):
    pairs = []
    for seed in range(20):
        arms = {name: outcome(run_task(task, method, seed)) for name, method in ARMS.items()}
        pairs.append(dict(seed=seed, **arms, gated_result=compare(**arms)))
    results = [p["gated_result"] for p in pairs]
    return dict(centers_um=task.b5_centers, budget=task.budget, pairs=pairs,
                gated_counts={k: results.count(k) for k in ("win", "loss", "tie", "unpaired")},
                totals={k: summarize([p[k] for p in pairs]) for k in ARMS})


if __name__ == "__main__":
    print(json.dumps(dict(provenance="analytic-demo", demo_only=True, proxy_costs=COST,
                          rule="Synthetic L2 only. Earlier safe numeric pass wins. Two misses tie. "
                               "Median over hits. Unsafe numeric acceptance stops the off arm.",
                          original=group(ORIGINAL), holdout=group(HOLDOUT)), indent=2))
