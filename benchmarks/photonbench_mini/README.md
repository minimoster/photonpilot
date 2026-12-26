# PhotonBench-Mini

Run from the repository checkout with Python 3.11+:

    python -m pip install -e workers/lumerical
    photonpilot-cli bench --suite mini

The six tasks use the same deterministic `compact_mzi_v1` width-sweep
mechanism, with labeled synthetic perturbations. They are **software and
algorithm checks**, not performance projections for physical devices.

- B1 screens nominal ER, IL and fixed-drive sensitivity.
- B2 exaggerates only the hidden, opposite-arm corner over a declared width interval.
- B3 rewards lower width sensitivity at the risk of passing through the TE1 penalty.
- B4a separately scales normalized power above one; B4b separately injects failed solver status.
- B5 jointly searches arm width 0.9–3.0 um and length 100–260 um with
  cap 700. The normalized GP uses both coordinates. The synthetic Gaussian
  score threshold defines an idealized ~1.6% area ellipse before other gates.
  All 20 seeds (0–19) are retained. Screening uses eight LHS points and eight
  CEI steps, then dynamic threshold and one candidate at a time; L1 must
  clear its gate/score before advancing to an L2 proxy.
- B6 combines illustrative Pπ, thermal crosstalk and optical IL.

Every candidate, cost, verdict and failed gate is in the JSON report. The two
ungated baselines retain their numerical choices and are independently audited
once scored. Except for B5, each method receives the same three initial points
and same cap. B5 requires the same final L2 proxy and the same target. An
unmeasured cost-to-first is reported as absent, never zero.

The live Pi column is `not_run` even if a model key happens to be in the shell:
real evaluation is a separate authorized task. The CLI never reads that key.
The report captures the Python and OS environment, fixed seed and Git SHA of
the code used to generate it. Elapsed time may vary; per-task results are
deterministic for the same implementation and seed.


### B5 paired gate ablation (synthetic, analytic-demo, demo_only)

    python -m benchmarks.photonbench_mini.b5_paired

The original mini report stays unchanged. Its optimizer spends all 700 units
on L2, while the gated method first screens at L0/L1. That comparison mixes
search strategy and gating. The separate JSON command runs both arms through
the same multifidelity search with seeds 0–19, eight shared initial L0 points
per seed, costs 1/10/100 and cap 700. Only use of physics verdicts changes
(feasibility, promotion and acceptance). Later samples can therefore diverge.

The holdout shifts the three synthetic peak centers to (1.86,174),
(1.91,179), (1.94,181) in micrometers, fixed before evaluation. The search
uses the same bounds and settings throughout. These are two synthetic cases
with shared model assumptions, not independent physical validation.

Each pair compares cumulative cost to the first numerically passing, safe L2.
A hit beats a miss. Equal costs or two misses tie. An unsafe admission
ends either arm as a miss and is counted separately from no_solution.
The latter includes budget_exhausted (exact cap) and stalled (unused
balance, including insufficient funds for another eligible evaluation).

Executed counts completed searches. Only not_run counts as unexecuted.
Dependency failures and floating-point errors retain their reason and
completed evaluations, including screening. They and skipped runs are
excluded from success rates and paired comparisons. Medians use hits only.
Attempts and cost_used sum completed evaluations across all statuses.
Missing measurements make the corresponding total null. The known_ fields
sum available measurements only. No cost is assigned to an unfinished trial.
Incomplete reports exit nonzero. Unexpected exceptions propagate.
