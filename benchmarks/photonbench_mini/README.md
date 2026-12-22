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
- B4 injects P3 above incident power and failed solver status into a fixed interval.
- B5 models cost and error using explicit synthetic proxies at costs 1/10/100.
  The fixed L0 grid screens at most 25 points, promotes at most 3 to each
  successive proxy, and stops after the first valid L2-proxy outcome. The
  controls spend the same ceiling on L2 proxy candidates only.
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

