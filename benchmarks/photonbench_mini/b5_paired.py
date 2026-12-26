"""Offline synthetic B5 gate ablation. Run with python -m benchmarks.photonbench_mini.b5_paired."""
import json
from dataclasses import replace
from statistics import median

from .runner import BASELINES, B5_UNGATED, COST, DependencyMissing, TASKS, run_task

ORIGINAL = next(t for t in TASKS if t.id.startswith("B5"))
# Frozen before evaluation. Only the synthetic evaluator reads these peak locations.
HOLDOUT = replace(ORIGINAL, b5_centers=((1.86, 174.), (1.91, 179.), (1.94, 181.)))
ARMS = {"off": B5_UNGATED, "on": BASELINES[2]}


def outcome(run):
    status = run["status"]
    if status == "ok" and run["attempts"] == 0:
        status = "not_run"
    if status != "ok":
        return dict(status=status, reason=run.get("reason"),
                    attempts=run.get("attempts"), cost_used=run.get("cost_used"))
    result = {key: run[key] for key in (
        "status", "first_qualified_cost", "attempts", "cost_used", "unsafe_accepted"
    )}
    if result["unsafe_accepted"]:
        result["first_qualified_cost"] = None
        result["termination"] = "unsafe_accepted"
    elif result["first_qualified_cost"] is not None:
        result["termination"] = "success"
    else:
        result["termination"] = "budget_exhausted" if run["cost_used"] == run["budget"] else "stalled"
    return result


def run_arm(task, method, seed):
    progress = dict(attempts=0, cost_used=0)
    try:
        run = run_task(task, method, seed, progress=progress)
    except (DependencyMissing, FloatingPointError) as exc:
        status = "dependency_missing" if isinstance(exc, DependencyMissing) else "error"
        return outcome(dict(status=status, reason=str(exc), **progress))
    return outcome(run)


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
    counts = {key: sum(r.get("termination", r["status"]) == key for r in rows)
              for key in ("budget_exhausted", "stalled", "dependency_missing", "error", "not_run")}
    costs = {}
    for key in ("attempts", "cost_used"):
        known = [r[key] for r in rows if r.get(key) is not None]
        costs["known_" + key] = sum(known) if known else None
        costs[key] = sum(known) if len(known) == len(rows) else None
    return dict(executed=len(executed), unexecuted=counts["not_run"],
                no_solution=counts["budget_exhausted"] + counts["stalled"],
                success_rate=len(hits)/len(executed) if executed else None,
                median_first_qualified_cost=median(hits) if hits else None,
                unsafe_accepted=sum(r["unsafe_accepted"] for r in executed),
                **counts, **costs)


def group(task):
    pairs = []
    for seed in range(20):
        arms = {name: run_arm(task, method, seed) for name, method in ARMS.items()}
        pairs.append(dict(seed=seed, **arms, gated_result=compare(**arms)))
    results = [p["gated_result"] for p in pairs]
    statuses = {p[k]["status"] for p in pairs for k in ARMS}
    if statuses in ({"ok"}, {"not_run"}):
        status = statuses.pop()
    else:
        status = "partial" if "ok" in statuses else "failed"
    return dict(status=status, centers_um=task.b5_centers, budget=task.budget, pairs=pairs,
                gated_counts={k: results.count(k) for k in ("win", "loss", "tie", "unpaired")},
                totals={k: summarize([p[k] for p in pairs]) for k in ARMS})


if __name__ == "__main__":
    original, holdout = group(ORIGINAL), group(HOLDOUT)
    statuses = {original["status"], holdout["status"]}
    status = statuses.pop() if len(statuses) == 1 else "partial"
    print(json.dumps(dict(status=status, provenance="analytic-demo", demo_only=True, proxy_costs=COST,
                          rule="Synthetic L2 only. Earlier safe numeric pass wins. Two misses tie. "
                               "Median over hits. Unsafe numeric acceptance stops the arm.",
                          original=original, holdout=holdout), indent=2))
    if status != "ok":
        raise SystemExit(1)
