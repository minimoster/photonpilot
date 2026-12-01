# PhotonPilot Lab Workbench v0.2

## Design decision

The workbench centers the experiment rather than a dashboard summary. The selected concept is `docs/design/lab-workbench-reference-v2.png` (included in the original v0.2 ZIP; GitHub asset transfer is pending), generated for this redesign. It is a visual reference only: its curves, historical dates, readouts and numerical table are illustrative and must not be copied as result data.

The design uses a compact toolbar, collapsible experiment lineage, an observation canvas and a unified Pi panel. Desktop content stays within `100dvh`; each panel scrolls independently. Dark is the default laboratory theme; light uses the same structure and interactions. Numbers use tabular figures. Thin dividers, neutral surfaces and a single context-dependent primary action replace nested dashboard cards.

## Real interactions and their data contracts

| Interaction | Source of truth | Behavior |
| --- | --- | --- |
| Experiment lineage | `Run.parent_run_id` persisted by Go | Deriving a new experiment records its actual parent. Independent legacy runs remain roots. Visual adjacency is never invented ancestry. |
| Plan review | `Run.require_review` + `awaiting_review` | New web requests require review. The worker cannot claim a pending plan. |
| Editable contract | Stored `Spec`, frozen Run authorization | User edits are submitted as a complete spec to `/approve`; Go validates dimensions, budgets, fixed drive/mode and source before queuing. |
| Approval audit | `approved` event with before/after spec | The event history records what was approved, including edits. This is a spec diff, not a fabricated generated solver script. |
| Spectral cursor | Stored `Spectrum.points` | Cursor readouts use sampled wavelengths and actual P3/P4/ER/IL. Nearest-sample selection is explicit; no invented field image is attached. |
| Candidate highlighting | Stored width candidates and selected corner | Candidate rows and curves share the same selection. Non-selected curves become visually subdued, not removed from the result. |
| Historical comparison | Two persisted Run records | Compare parameters and available results; detect incompatible provenance, grids or frozen measurement settings before calculating paired numerical changes. |
| Runtime capsule | Worker records + current project's runs | Show available worker modes/counts and known project tasks. Do not infer physical core counts, license seats or total system concurrency. |
| Task strip | Actual pending run state and timestamps | Keep waiting, planning, queued and running tasks reachable while viewing history; label elapsed time as total time since creation. Terminal results stay in the lineage. No synthetic convergence curve, inferred completion percentage or unsupported pause control. |

## Review state machine

```mermaid
stateDiagram-v2
    [*] --> planning
    planning --> awaiting_review: web request requires review
    awaiting_review --> queued: approve validated spec
    awaiting_review --> cancelled: cancel
    planning --> failed: planning error
    planning --> cancelled: cancel
    queued --> running: atomic worker claim
    queued --> cancelled: cancel
    running --> completed: validated result
    running --> failed: execution error
    running --> cancelled: cancel
```

Existing API clients may explicitly use the original automatic-queue flow by omitting/setting `require_review` to false. The new web workbench requests review. Waiting reviews survive control-plane restarts; approval and cancellation are serialized by the store. A second approval returns 409 rather than changing an executing experiment.

## Limits of the physical interface

The current native bridge executes an operator-mapped `.fsp` through FDTD. The UI must not offer varFDTD, EME, HEAT, mesh levels or solver choices that the execution contract does not support. A compact provenance stamp can open actual run/source metadata, but it cannot manufacture a workstation-local file path that the API never recorded.

The existing experiment schema validates units, numerical bounds, corner counts, budgets and fixed measurement settings. It does not contain enough information to certify PML clearance, mesh convergence, material correctness, peak RAM, solve duration or multi-mode completeness. Those checks are shown as unavailable until the worker reports evidence for them.

A low ER at one wavelength is an observation, not a unique diagnosis. Phase error, amplitude imbalance, higher-order modes, reflections and numerical setup can produce overlapping symptoms. The first iteration actions therefore prepare a new reviewed experiment request; they do not assert a causal mechanism from an ER curve alone.

## Next worker capabilities to add

Extend a versioned worker capability/result contract before enabling additional visual controls:

- Geometry/mesh artifacts with solver, coordinate system, units and source hash.
- Mode-resolved field datasets with wavelength, polarization, normalization, component and slice plane.
- Timestamped convergence samples with their native physical meaning and optional native progress fraction.
- Measured resource use, separately from an estimator's model/version and error range.
- Explicit solver capabilities for pause/resume; cancellation alone must not be relabeled as pause.

These additions need target-workstation fixtures before enabling visualizations. Keep the evidence with the run so a later browser session can reproduce the same view.

## Acceptance

Code verification is recorded in [verification.md](verification.md). Visual and browser acceptance is a separate gate in [design-qa.md](../design-qa.md); build success does not substitute for it.
