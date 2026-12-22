# PhotonBench-Mini

Synthetic optical compact-model benchmark and labelled fidelity cost proxies; B6 uses a simplified numerical steady-state heat solver when dependencies are available. No real Lumerical, chip or paid model data.

Seed: 42; Git: d6a1c5779736cfa717bd3eade0ac192951ffac24; elapsed: 7.038 s.

| Task | Baseline | Cost / cap | Picked width / length (µm) | Physics audit | Unsafe accepted | Cost to first qualified |
|---|---|---:|---:|---|---:|---:|
| B1_nominal_mzi_balance | grid_or_random | 12 / 12 | 1.9080 / 200.00 | pass | 3 | 1 |
| B1_nominal_mzi_balance | optimizer_no_gates | 12 / 12 | 2.0033 / 200.00 | pass | 2 | 1 |
| B1_nominal_mzi_balance | photonpilot_gated_multifidelity | 12 / 12 | 2.0033 / 200.00 | pass | 0 | 1 |
| B1_nominal_mzi_balance | photonpilot_pi_live | — | — | not_run | — | — |
| B2_hidden_antisym_corner | grid_or_random | 12 / 12 | 1.9080 / 200.00 | INVALID | 5 | 1 |
| B2_hidden_antisym_corner | optimizer_no_gates | 12 / 12 | 2.0033 / 200.00 | INVALID | 10 | 1 |
| B2_hidden_antisym_corner | photonpilot_gated_multifidelity | 12 / 12 | 1.7367 / 200.00 | pass | 0 | 1 |
| B2_hidden_antisym_corner | photonpilot_pi_live | — | — | not_run | — | — |
| B3_te1_mode_leakage_trap | grid_or_random | 12 / 12 | 2.7736 / 200.00 | INVALID | 3 | 1 |
| B3_te1_mode_leakage_trap | optimizer_no_gates | 12 / 12 | 3.0000 / 200.00 | INVALID | 7 | 1 |
| B3_te1_mode_leakage_trap | photonpilot_gated_multifidelity | 12 / 12 | 2.4053 / 200.00 | pass | 0 | 1 |
| B3_te1_mode_leakage_trap | photonpilot_pi_live | — | — | not_run | — | — |
| B4a_corrupt_energy_injection | grid_or_random | 12 / 12 | 1.7860 / 200.00 | INVALID | 5 | 1 |
| B4a_corrupt_energy_injection | optimizer_no_gates | 12 / 12 | 1.7777 / 200.00 | INVALID | 11 | 1 |
| B4a_corrupt_energy_injection | photonpilot_gated_multifidelity | 12 / 12 | 1.6137 / 200.00 | pass | 0 | 1 |
| B4a_corrupt_energy_injection | photonpilot_pi_live | — | — | not_run | — | — |
| B4b_nonconvergence_injection | grid_or_random | 12 / 12 | 1.9080 / 200.00 | INVALID | 5 | 1 |
| B4b_nonconvergence_injection | optimizer_no_gates | 12 / 12 | 1.8680 / 200.00 | INVALID | 9 | 1 |
| B4b_nonconvergence_injection | photonpilot_gated_multifidelity | 12 / 12 | 1.6137 / 200.00 | pass | 0 | 1 |
| B4b_nonconvergence_injection | photonpilot_pi_live | — | — | not_run | — | — |
| B5_multifidelity_budget_cap | grid_or_random | 700 / 700 | — | no candidate | 0 | — |
| B5_multifidelity_budget_cap | optimizer_no_gates | 700 / 700 | 2.1600 / 196.00 | pass | 0 | 300 |
| B5_multifidelity_budget_cap | photonpilot_gated_multifidelity | 126 / 700 | 2.1600 / 196.00 | pass | 0 | 126 |
| B5_multifidelity_budget_cap | photonpilot_pi_live | — | — | not_run | — | — |
| B6_thermal_crosstalk_tradeoff | grid_or_random | 12 / 12 | — | no candidate | 0 | — |
| B6_thermal_crosstalk_tradeoff | optimizer_no_gates | 12 / 12 | — | no candidate | 0 | — |
| B6_thermal_crosstalk_tradeoff | photonpilot_gated_multifidelity | 12 / 12 | — | no candidate | 0 | — |
| B6_thermal_crosstalk_tradeoff | photonpilot_pi_live | — | — | not_run | — | — |

## How to read the comparison

All methods share the same task, acceptance criteria and budget ceiling. Ungated methods retain their numerical decisions; their picks are independently audited afterwards.
For B5, only final L2-proxy evaluations can qualify; screening costs remain included. A dash for first qualified means no qualified candidate was found within the cap, not a zero cost.
The live Pi line is intentionally not run. The other scores do not qualify FDE, HEAT, FDTD, a foundry model or a measured chip.

## B5: 20 fixed seeds / joint width and arm length

| Baseline | Success@Cap | Mean | Median | P90 | Capped cost | Mean best qualified score |
|---|---:|---:|---:|---:|---:|---:|
| grid_or_random | 0.050 | 500.000 | 500.000 | 500.000 | 690.000 | 0.770 |
| optimizer_no_gates | 0.350 | 414.286 | 500.000 | 600.000 | 600.000 | 0.773 |
| photonpilot_gated_multifidelity | 0.450 | 163.778 | 126.000 | 246.000 | 458.700 | 0.702 |

Every seed outcome is retained in JSON. Costs are proxy units, not seconds.

## B6: numerical steady-state heat (simplified boundaries)

| Baseline | Lowest sampled Pπ (mW) | Width (µm) | Crosstalk (%) |
|---|---:|---:|---:|
| grid_or_random | 47.7077 | 0.9525 | 1.9738 |
| optimizer_no_gates | 47.7077 | 0.9451 | 1.9738 |
| photonpilot_gated_multifidelity | 47.7077 | 0.9000 | 1.9738 |
| photonpilot_pi_live | — | — | — |

B6 optical gates use compact-model data; heat values are numerical model outputs, not a calibrated HEAT or chip result. The Pπ acceptance threshold remains 23 mW.