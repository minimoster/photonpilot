# PhotonPilot v2 engineering plan

M0 defines the wire format and Go policy. Use this document together with
[the Spec schema](../packages/contracts/experiment.v2.schema.json) (JSON Schema
2020-12). The [v1 contract](implementation-contract.md) still governs v1,
authorization, state transitions, leases, timeouts, cancellation and lineage.
All names below are case-sensitive. JSON numbers must be finite.

## Delivery gates

| Milestone | Scope and exit evidence |
|---|---|
| M0 | Versioned contract, Go review and evidence, engine claims, project-scoped artifact transfer, Python source suffix. Retain the 1d42c18 fixture digest and run both repository checks. |
| M1 | Python v2 parser and fixed adapter registry. Validate explicit tuples, SI conversions, engine capability and builder/stack IDs before launch. Add offline golden fixtures for one and multiple corners, cancellation and missing adapters. |
| M2 | MODE FDE/EME/varFDTD and FDTD adapters for families A–C. Preserve raw fields/spectra, complex S columns, modes, grid, source hash, material versions and normalization. Compare single trials with manual native exports per engine. |
| M3 | HEAT and INTERCONNECT plus families D–E. Verify HEAT → optical and optical → circuit transfer against known maps and port-ordered compact models. Require explicit coordinate and reference-plane checks. |
| M4 | Pi harness structured planning, frozen direct-parent summaries, bounded suggestions, engine discovery and refusal on unsupported combinations. Replay approval, cancellation and budget exhaustion. |
| M5 | Workbench v2 editor, stack and mapping review, explicit trial/cost preview, persisted result tables, S/thermal/circuit and artifact views. Browser-test edited approval and derived runs with empty evidence states. |
| M6 | Six licensed workstation baselines, convergence and process-corner checks, isolation, timeout and license-release drills, compatibility and release audit. Record unresolved gates per engine and device. |

The five device families group 17 literal `device_pack` IDs. These are routing
examples. Each worker must publish and check its actual adapter support.

| Family | IDs | Typical engines |
|---|---|---|
| A · waveguides | strip_waveguide, rib_waveguide, waveguide_bend, waveguide_crossing, layer_transition | mode_fde, mode_eme, mode_varfdtd, fdtd |
| B · splitters and couplers | y_branch, mmi_splitter, directional_coupler, adiabatic_coupler | mode_eme, mode_varfdtd, fdtd |
| C · I/O and gratings | edge_coupler_ssc, grating_coupler, bragg_grating | mode_fde, mode_eme, fdtd |
| D · active and resonant | mzi_interferometer, thermal_phase_shifter, microring_resonator | heat, mode_fde, mode_varfdtd, fdtd, interconnect |
| E · integration | interconnect_circuit, custom_project | interconnect or the explicitly mapped native engine |

## Control plane and execution

Use the existing POST /api/projects/{id}/runs envelope with `spec_version:"2.0"`,
`require_review:true` and a budget of 1–576 trials. Go forwards spec_version to
/v1/plan and rejects a version mismatch. Omission preserves legacy defaults
(3–96 trials). Go forces review for every v2 proposal. Only POST
/api/runs/{id}/approve queues a reviewed run. Approval revalidates the entire
replacement, same-project assets, original mode, source and budget. Controlled
lineage freezes experiment conditions including goals, settings, mappings,
upstream references and corners. Vary candidate tuples and their trial count
within the reservation. Parent evidence includes engine, device_pack and at most
32 completed trial rows with provenance and validation_status. Keep nominal
drive and target ports fixed, compare wavelength-matched samples.

Both POST /worker/register and /worker/claim accept optional `engines:string[]`.
Each nonempty list restricts eligible v2 engines. Omission on both preserves
mode-only claims. An unsupported plan must fail explicitly before execution.
Pi proposes data only. Builders and object/property names resolve through local
operator-approved typed mappings. Never evaluate model strings, uploaded scripts
or manifests as code. Use isolated work directories and argument arrays.

## Spec 2.0

Required fields are shown below. The optical grid can be omitted for heat.

```json
{
  "version":"2.0","template":"universal-lumerical-v2",
  "execution_mode":"demo","engine":"mode_fde","device_pack":"strip_waveguide",
  "project_source":{"mode":"parameterized_builder","builder_id":"strip","stack_id":"soi_220nm"},
  "wavelength_nm":{"start":1500,"stop":1600,"points":3},
  "parameters":[{"name":"width","target_object":"core","property":"x span","unit":"nm","bounds":[400,600]}],
  "candidates":[{"id":"a","values":{"width":500}}],
  "corners":[{"id":"nominal","offsets":{}}],
  "max_trials":1,
  "goals_v2":[{"id":"index","metric":"neff","comparator":"gte","threshold":2}]
}
```

- execution_mode is demo or lumerical. Uploaded projects use
  `{"mode":"uploaded_asset","asset_id":"asset_X"}` plus identical top-level
  source_asset_id. Builder mode requires builder_id and no asset. Optional
  stack_id is soi_220nm, sin_400nm or custom. Native fdtd uses .fsp, all MODE
  engines .lms, heat .ldev, interconnect .icp.
- Positive wavelength endpoints in nm, 1–10001 points inclusive, equal endpoints
  exactly for one point. Optional assumptions (≤32 strings). Optional fidelity_tier
  and max_cost_units travel together under v1 cost rules. Default demo L0_analytic
  costs 1 per trial, explicit demo L1_fast_physics costs 10, native
  L2_high_fidelity_lumerical costs 100.
- 1–16 unique parameters, optional inclusive bounds in the declared unit.
  1–64 unique candidates each supply every parameter once. 1–9 unique corners
  add sparse offsets in the same units before bounds checking. nominal is
  mandatory with zero offsets. max_trials equals candidates × corners. No
  Cartesian expansion of parameter values.
- Optional solver_settings contains only mesh_accuracy (integer 1–8),
  simulation_time_fs (>0), auto_shutoff_min (0,1], num_modes (integer 1–128)
  and boundary_condition (string). Optional port_mappings (≤128) contain
  `{port_id,monitor_object,result_dataset,mode_index,direction?}`, unique IDs,
  1-based mode index ≤128 and direction forward or backward.
- 1–16 unique goal IDs. comparator is inclusive lte or gte. Optional strings
  unit, port_in, port_out and optional band_nm [low,high] within the grid.
  Use distinct metric keys for distinct port/band reductions. Text identifiers
  are nonblank, ≤160 characters. Optional upstream_artifacts (≤64) below.
  Go enforces cross-field equalities, ownership and budget beyond the schema.

## Result 2.0

The worker POSTs the existing completion envelope with this result shape. This
example is synthetic. One row is required per unique (candidate_id,corner_id).

```json
{
  "schema_version":"2.0","provenance":"analytic-demo",
  "validation_status":"demo_only","summary":"Synthetic index fixture",
  "candidate_results":[{
    "candidate_id":"a","corner_id":"nominal","metrics_map":{"neff":2.4},
    "goal_verdicts":{"index":true},"loss_breakdown":{},
    "numeric_passes":true,"physics_ok":false,"failed_gates":[]
  }]
}
```

Required envelope and row fields as above except optional loss_breakdown and
Go-owned physics_ok and failed_gates. metrics_map and loss_breakdown are
string → number maps (≤128 keys). goal_verdicts maps every goal ID to its
boolean comparison with metrics_map[metric]. numeric_passes is their AND.
Summary is nonblank ≤12000 bytes. Provenance/status pairs are analytic-demo /
demo_only, open-numerical / needs_review and lumerical / needs_review.
Optional fidelity_tier and estimated_unit_cost must agree with the plan.
Optional solver_adapter is a string and model_assumptions and diagnosis are
string arrays. Additional optional payloads use the following exact shapes.

```json
{
  "solver_telemetry":{"status":"converged","residual":0.00001,"diverged":false},
  "s_matrix":[{"candidate_id":"a","corner_id":"nominal","wavelength_nm":1550,
    "port_in":"p1","outputs":{"p1":[0.1,0],"p2":[0,0.9]}}],
  "mode_table":[{"mode_index":1,"neff":2.4,"overlap":0.99}],
  "thermal_summary":{"min_k":293,"max_k":318,"domain_ok":true},
  "circuit_summary":{"metrics_map":{"il_db":0.3}},
  "diagnosis":["Illustrative optional fields only"]
}
```

Only emit observed quantities. Summary tables are run-level. Retain full
per-trial datasets and units in artifacts. Each S column is unique per trial,
wavelength and input. Supply every output including reflection as power-normalized
[real,imaginary] amplitudes. Go rejects split columns, malformed rows, incorrect
goal verdicts and column power above 1.002.

Go emits physics_status and evidence_bundle with rubric_version
`universal-gates-v2`, claims [{metric:"universal_numeric_screen",gate_ids}],
gates [{gate_id,status,measured,threshold,message}], artifact_sha256 and verdict.
Hash Go compact typed JSON {spec,source_sha256?,result} after normalization,
excluding evidence_bundle. Omit the bundle on first submission. If supplied it
must match the complete recomputation including SHA. Gate order is fixed.

1. solver_convergence checks converged status, diverged=false and normalized
   residual in [0,0.001]. Missing telemetry requires review.
2. passive_energy_passivity checks maximum supplied Σ|Sij|² per input.
3. mode_or_boundary_integrity checks positive effective indices, 1-based
   mode numbers and overlap in [0,1]. Missing evidence requires review.
4. thermal_safety_and_domain checks positive ordered Kelvin extrema and domain_ok.
   Material safety limits still require review.
5. goal_verdict_consistency recomputes every comparator and numeric_passes.

Failed physical checks yield rejected / physically_invalid. Otherwise M0 returns
inconclusive / needs_review with physics_ok false pending independent convergence
and coverage. validation_status remains unchanged. Missing S or inapplicable
thermal evidence is skipped. A numeric pass alone grants no sign-off.

## Cross-engine assets

POST /worker/runs/{id}/artifacts as multipart field file with Worker Bearer,
X-Worker-Id and X-Lease-Token. Go checks the lease before transfer and at commit.
201 returns Asset with run_id, project_id, id, size, name, kind, sha256 and
created_at. Both upload routes use MAX_ASSET_BYTES (default 268435456). Configure
the Python download limit consistently. Use produced_artifacts on Result and
upstream_artifacts on Spec, both arrays of `{role,asset_id,sha256}`. SHA is
64 lowercase hex characters, optional only upstream. Pin digests when chaining.
Completion requires the producing run, project, extension and digest to match.
Approved downstream workers GET /worker/runs/{id}/artifacts/{asset} with the
same lease headers and verify X-Content-SHA256. Source uses the existing /source.

| Role | File | Required producer metadata for downstream adapters |
|---|---|---|
| temperature_map | .mat | HEAT coordinates, orientation, units, Kelvin field, domain mask, fixed drive and trial |
| sparam_compact_model | .sparam | optical port and mode order, reference planes, wave normalization, complex convention and frequency axis for INTERCONNECT |
| project_manifest | project_manifest.json | source and sibling hashes, engine/version, stack, materials, trial IDs, raw dataset references, units, transforms and settings |

Each handoff creates a separately reviewed run. Refuse mismatched coordinate
systems or missing normalization. Never infer a successful solver launch from
asset acceptance. M0 validates references and byte digests. Content-level
scientific checks belong to the receiving adapter and independent review.
