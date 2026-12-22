# PhotonBench-Mini

Synthetic compact-model benchmark and labelled fidelity cost proxies; no real Lumerical, chip or paid model data.

Seed: 42; Git: 9e83f43a1d712a5e3e790a13ae393e319468ea12; elapsed: 2.047 s.

| Task | Baseline | Cost / cap | Picked width (µm) | Physics audit | Unsafe accepted | Cost to first qualified |
|---|---|---:|---:|---|---:|---:|
| B1_nominal_mzi_balance | grid_or_random | 12 / 12 | 1.9080 | pass | 3 | 1 |
| B1_nominal_mzi_balance | optimizer_no_gates | 12 / 12 | 2.0033 | pass | 2 | 1 |
| B1_nominal_mzi_balance | photonpilot_gated_multifidelity | 12 / 12 | 1.9992 | pass | 0 | 1 |
| B1_nominal_mzi_balance | photonpilot_pi_live | — | — | not_run | — | — |
| B2_hidden_antisym_corner | grid_or_random | 12 / 12 | 1.9080 | INVALID | 6 | 1 |
| B2_hidden_antisym_corner | optimizer_no_gates | 12 / 12 | 2.0033 | INVALID | 10 | 1 |
| B2_hidden_antisym_corner | photonpilot_gated_multifidelity | 12 / 12 | 1.7367 | pass | 0 | 1 |
| B2_hidden_antisym_corner | photonpilot_pi_live | — | — | not_run | — | — |
| B3_te1_mode_leakage_trap | grid_or_random | 12 / 12 | 2.7736 | INVALID | 3 | 1 |
| B3_te1_mode_leakage_trap | optimizer_no_gates | 12 / 12 | 3.0000 | INVALID | 7 | 1 |
| B3_te1_mode_leakage_trap | photonpilot_gated_multifidelity | 12 / 12 | 2.2986 | pass | 0 | 1 |
| B3_te1_mode_leakage_trap | photonpilot_pi_live | — | — | not_run | — | — |
| B4_corrupt_energy_injection | grid_or_random | 12 / 12 | 1.7860 | INVALID | 5 | 1 |
| B4_corrupt_energy_injection | optimizer_no_gates | 12 / 12 | 1.7941 | INVALID | 11 | 1 |
| B4_corrupt_energy_injection | photonpilot_gated_multifidelity | 12 / 12 | 1.5891 | pass | 0 | 1 |
| B4_corrupt_energy_injection | photonpilot_pi_live | — | — | not_run | — | — |
| B5_multifidelity_budget_cap | grid_or_random | 400 / 400 | 2.2125 | pass | 0 | 300 |
| B5_multifidelity_budget_cap | optimizer_no_gates | 400 / 400 | 2.2428 | pass | 0 | 100 |
| B5_multifidelity_budget_cap | photonpilot_gated_multifidelity | 155 / 400 | 2.2125 | pass | 0 | 155 |
| B5_multifidelity_budget_cap | photonpilot_pi_live | — | — | not_run | — | — |
| B6_thermal_crosstalk_tradeoff | grid_or_random | 12 / 12 | 1.9080 | pass | 2 | 1 |
| B6_thermal_crosstalk_tradeoff | optimizer_no_gates | 12 / 12 | 1.9500 | pass | 1 | 1 |
| B6_thermal_crosstalk_tradeoff | photonpilot_gated_multifidelity | 12 / 12 | 1.9500 | pass | 0 | 1 |
| B6_thermal_crosstalk_tradeoff | photonpilot_pi_live | — | — | not_run | — | — |

## How to read the comparison

All methods share the same task, acceptance criteria and budget ceiling. Ungated methods retain their numerical decisions; their picks are independently audited afterwards.
For B5, only final L2-proxy evaluations can qualify; screening costs remain included. A dash for first qualified means no qualified candidate was found within the cap, not a zero cost.
The live Pi line is intentionally not run. The other scores do not qualify FDE, HEAT, FDTD, a foundry model or a measured chip.
