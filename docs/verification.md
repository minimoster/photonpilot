# Verification record

## v0.3 offline delivery · 2026-12-22

Worktree base: dcbf781 (the active parent-evidence branch); no remote push.
Five sequential code commits: M1 a4d807e, M2 76ea0d7, M3 b9ed081,
M4 71a7e10, M5 9e83f43. The original worktree and experiment storage
were not modified. Test services used temporary stores.

| Gate | Verified result |
|---|---|
| M1 | Seven Python physics gate cases including corrupt energy, TE1, convergence, hidden opposite-arm, missing telemetry, arithmetic and nominal success. Go rebuilds the verdict; the integration test verifies a persisted evidence hash. |
| M2 | Bounded mocked tool round, same-project inspection, denied foreign scope, evidence-backed lesson and three reservations capped by Go; Python optimizer beats the seeded random control on the three-round synthetic regression. No live model call. |
| M3 | Width sensitivity and hidden-corner regression, honest missing-dependency status, missing/invalid preflight cases, cost admission, and a completed compact L0 run through actual local services. |
| M4 | Four CLI commands and five MCP tools; real child stdio including initialization, list, calls and invalid/escaping inputs. Installed console entry points were exercised. |
| M5 | Six repeatable tasks, 3 offline baselines and a live not_run row. On Windows, installed bench exit 0, 2.77 s wall clock; report generation measured 2.047 s. |

Commands executed: npm run check (Windows Node 24.15.0, Go 1.26.5,
Python 3.14.6), npm run test:integration, and go test -race ./... on WSL2
with Go 1.26.5/GCC. The one Linux process-group regression skipped by the
Windows suite passed when all 33 Python tests were rerun under WSL.
M1, M2, M3 and M4 were checked before entry to each successive milestone.

B2/B3/B4: gated search encountered 8 unsafe candidates per task, none
accepted. Ungated optimizer accepted 10/7/11. B5: identical cost cap 400;
first qualified proxy result cost 155 with gating and promotion, 300 for
the blind grid and 100 for the ungated optimizer's first sample. This fixture
does not establish a general cost advantage over direct optimization.

Not run: native Lumerical propagation, native FDE/HEAT, visualization against
the desktop reference, optional installed gdsfactory/meep geometry integration
and paid/live Pi. The environment had no gdsfactory or meep. Synthetic
physics/telemetry and all B5 fidelity proxies are explicitly labelled and
must not be used as solver/foundry or measurement evidence.

## v0.2 archive

## Parent-evidence change · 2026-12-02

Windows x64 with Node 24.15.0, Go 1.26.5, Python 3.14.6 and Pi SDK 1.7.0.
The cross-language check, service integration smoke test and desktop Chrome
workflow ran locally. The Pi SDK tests use a mock model stream and cover both
the root and derived tool sets. The integration test uses the analytic worker,
compares stored parent metrics with the child evidence, checks the review gate
and compares the snapshot in the exported report. The Windows worker writes
UTF-8 progress logs for units such as µm. Linux process-group coverage runs
on Linux. The desktop interaction and screenshot are recorded in
[design-qa.md](../design-qa.md).

## Original delivery

Date: 2026-12-01 (Asia/Shanghai). This records checks actually run for the PhotonPilot Lab Workbench delivery, separately from configuration files and planned capabilities.

## Environment

- Linux amd64
- Node.js 24.22.3
- Go 1.27.4
- Python 3.12.14
- Pi SDK / model runtime 1.7.0, installed from the pinned npm lockfile
- Vite 7.3.8

Supported minimums in the repository: Node 22.19+, Go 1.24+, Python 3.11+. Windows and Docker were not available for end-to-end verification in this environment.

## Executed checks

| Check | Result | Evidence and scope |
| --- | --- | --- |
| Workspace TypeScript checking | Passed | `npm run check` type-checks both the web app and Pi harness. |
| Frontend scientific data tests | 15 passed | Actual-sample cursor lookup, paired differences, source/grid compatibility, missing candidates and corners, invalid raw/derived values, exclusion of out-of-spec metrics, Go-compatible validation tolerance and distinct dense-grid samples. |
| Pi harness tests | 15 passed, 0 skipped | Includes installed native Pi AgentSession with a mocked model stream and exactly two domain tools; plan/budget/asset checks, timeout, duplicate handling, auth, error redaction. No paid model request. |
| Frontend production build | Passed | TypeScript and Vite build completed; the production bundle was emitted. A successful build does not verify layout. |
| Harness production build | Passed | TypeScript service build completed. |
| Go tests | Passed | 17 top-level tests plus their cases cover leases, concurrent claim, cancellation, recovery, token scopes, origins, file integrity, plan constraints and derived numerical results; new cases cover review isolation, edited approval, valid lineage, approval/cancellation races, review restart recovery and legacy queue compatibility. |
| Go vet | Passed | `go vet ./...`. |
| Go race detector | Passed | `go test -race ./...`. |
| Python tests | 15 passed | Numerical contracts, paired-wavelength ER, fixed port, passive powers, interpolation, provenance, cancellation, timeout, process group stopping and authenticated source integrity. |
| Shared schema and fixture | Passed | Initial schema acceptance remains applicable: the scientific Spec/Result schema is unchanged in v0.2. JSON Schema 2020-12 meta-validation, core/Pi-profile validation and negative fixtures passed in v0.1. The current TypeScript/Python tests and HTTP smoke again exercise the real validators and a 12-spectrum / 4-metric demo. |
| Local multi-service integration | Passed | `npm run test:integration`, described below. |
| Browser visual / interaction QA | Blocked | Required preview returned “Site Unavailable” / HTTP 403 in the cloud browser. See [design-qa.md](../design-qa.md). |
| Docker build and Compose runtime | Not run | Docker unavailable. Dockerfiles and Compose are provided for the next validation pass. |
| Real external model response | Not run | No provider credential was used or billed. |
| Native Lumerical and foundry PDK | Not run | No licensed workstation / operator mapping / private device was available. |
| GitHub source publication | Passed | Private `minimoster/photonpilot`, branch `main`; source import commit `daab0656e9840616ea8a05f2b0d391ae0605042e`. All 94 source/text paths, modes and blob hashes were checked against the verified local snapshot. Both design PNGs have also been restored; the current branch contains 96 project files. See [repository-delivery.md](repository-delivery.md). |
| Design asset transfer and cleanup | Passed | Both PNGs match their original byte lengths and Git blob SHA values. Evidence: [import commit](https://github.com/minimoster/photonpilot/commit/19851832a82709fec59e7f6bfdcee3c8da45e8c8), [import run](https://github.com/minimoster/photonpilot/actions/runs/46663153676). The temporary import workflow and staging directory are absent from the current branch. This verifies file transfer only. |
| GitHub Actions | Passed for source import | [Verify foundation run 46639832772](https://github.com/minimoster/photonpilot/actions/runs/46639832772) completed successfully for the source publication commit. This is CI evidence, not browser or native-solver validation. |

## Local integration flow

The smoke test starts the actual repository development launcher with fresh temporary storage, ephemeral ports, separate credentials and live Pi calls disabled. It checks:

1. Go, TypeScript harness, Python worker and Vite proxy start together.
2. Capability discovery exposes the offline fixture and an unavailable live Pi configuration accurately.
3. Missing user credentials receive 401 and an unapproved Origin receives 403 through the web proxy.
4. A project and harmless text asset can be created, downloaded and SHA-256 verified.
5. A run passes through planning, queue, worker execution and completed state.
6. The result contains four candidates, all twelve nominal/negative/positive spectra, and 101 finite samples per spectrum; provenance remains `analytic-demo` / `demo_only`.
7. Report export preserves the run, its source metadata and completion event.
8. SSE emits the terminal history, and replay after the last received event ID emits no duplicate data.
9. A child run records the completed experiment as its parent and requests `require_review:true`.
10. The live worker cannot claim this plan while it is `awaiting_review`, including after a worker poll cycle.
11. Attempting to change its execution mode during approval returns 400 and preserves the pending plan.
12. A valid approval changes the candidate widths to three values and the spectral sampling to 51 points. The child queues once; repeating approval returns 409.
13. The child completes with nine spectra, 51 points each, the retained parent ID and an `approved` audit event.
14. Cancellation remains terminal and repeating it is idempotent.

These are actual HTTP requests against the running services, not frontend fixtures or mocked backend responses. This does not establish browser rendering correctness, a physical MZI prediction or an optimization result.

The reviewed child intentionally uses a different wavelength grid from its parent (51 versus 101 points). The UI may show the two as a reference overlay, but must not calculate a cross-grid improvement delta. Data regressions separately enforce that rule and reject missing or corrupt evidence rather than silently dropping it.

The full `npm run check` passed after the v0.2 package/health versions and lockfile were updated. The final frontend-only tolerance correction was then rechecked with all 15 web tests, web type-checking and a production build. Within-run validation matches Go's absolute numerical tolerance; that tolerance is not reused to merge duplicate samples or declare two different experiment grids comparable.

## Reproduce

```sh
npm ci
npm run check
npm run test:integration
cd services/control-plane
go test -race ./...
```

Set `GO_BIN` or `PYTHON_BIN` if the compiler/interpreter is not on PATH. The root commands load local `.env`; no credentials are printed. The smoke test forces demo mode and isolates its data even when live configuration exists in `.env`.

## Next acceptance gates

First complete the v0.2 browser checklist, then validate one real nominal `.fsp` against manual Lumerical output on the target workstation. After that, validate a small real Pi planning request and the three physical width corners before adding result-driven multi-turn optimization. Separate numerical transport correctness from mesh, mode, material and thermal calibration.

## v0.3.1 acceptance (2026-12-22, Windows local checkout)

Branch: `feat/v03-physics-closed-loop`, base `dd093a1`. The five work packages were committed in order: WP1 `da88f03`, WP2 `d2a0ffb`, WP3 `fb0d8f8`, WP4 `dc5b691`, WP5 `d6a1c57`. This verification-only commit records results generated against WP5. No Git push or operation on the separate E: checkout was performed.

| Acceptance command | Observed outcome |
|---|---|
| `npm run check` | PASS: TypeScript typecheck/build, web 16/16, harness 18/18, Go tests and vet, Python 38/39 passed with one Linux-only skip. |
| `npm run test:integration` | PASS: actual Go HTTP / harness / Python worker / web proxy path, lineage, 6- and 18-unit child budgets, open numerical L1 evidence and cancellation. |
| `cd services/control-plane && go test ./...` | PASS in the root check; standalone Go test also run. |
| `go test -race ./...` | NOT RUN: Windows Go reports CGO_ENABLED=0 and no GCC on PATH; WSL has GCC but no Go toolchain (the former temporary toolchain is absent). |
| Linux worker regression | PASS: all five WorkerProtocolTests under HermesUbuntu, including the process-group regression skipped on Windows. |
| `python -m photonpilot_worker.cli bench --suite mini` | PASS: 7.038 s; JSON/Markdown refreshed with all 20 B5 seeds; actual numerical B6 enabled. |

### WP1–WP2 regressions

The HTTP completion test persists a finite 1.02 total-power sample as physically invalid and retains its energy failure and Lesson instead of rejecting the payload or accepting forged claims. Three valid candidates remain independently eligible when a fourth exceeds the mode-leakage gate. Effective cost-rate admission is checked even without an explicit tier; the read-only MCP, null arguments, path confinement, lesson tools, and empty optimizer response tests are covered. On the original B1–B4 trap regression, gated unsafe encounters were 1/3/2/3 of 12, unsafe accepted 0 and best qualified scores did not decrease. With the revised smooth B2 and isolated B4a/B4b fixtures, gated encounters (B2/B3/B4a/B4b) are 3/2/3/3; gated unsafe accepted remains zero versus 10/7/11/9 ungated.

### WP3–WP4 benchmark outcomes

`benchmarks/photonbench_mini/results/latest_report.md` is the readable report and `latest_report.json` retains every seed and detailed traces. B5 joint width/length search on 20 fixed seeds, budget 700 proxy cost units:

| Method | Success@Cap | Mean | Median | P90 | Failure-capped mean | Mean best qualified score |
|---|---:|---:|---:|---:|---:|---:|
| Random | 5% | 500 | 500 | 500 | 690 | 0.770 |
| Ungated optimizer | 35% | 414.286 | 500 | 600 | 600 | 0.773 |
| Gated adaptive | 45% | 163.778 | 126 | 246 | 458.7 | 0.702 |

Mean/median/P90 and mean best score above condition on success; failure-capped cost assigns the budget ceiling to every unsuccessful seed. 11/20 gated seeds still fail. B5 is a synthetic optical proxy benchmark, not a real high-fidelity solver comparison. B6 uses actual SciPy steady thermal solves: minimum sampled Pπ 47.7077 mW, crosstalk 1.9738%; no candidate meets the unchanged 23 mW power gate.

The open L1 independent reference at 2 µm width, 200 µm arm length, ±5 nm, 101 wavelength samples is stored in `benchmarks/photonbench_mini/results/l1_fdms_reference.json`. ERmin 31.4003 dB, ILmax 4.8354 dB, ΔERmax 7.6528 dB, hidden held-out corner 7.5397 dB, eigen residual 7.959e-13; candidate rejected. Numerical Pπ 51.1673 mW, crosstalk 2.3240%. The solver uses scalar effective-index finite differences, ideal MMI TMM and a simplified steady thermal cross-section. It is not a full-vector FDE, calibrated HEAT, FDTD, foundry or fabricated-device result. Numerical overlap is a centered interface estimate and cannot prove bend leakage. Mesh convergence and cross-validation against native tools remain pending. Provenance is `l1-fdms-tmm` / `needs_review`; no commercial solver was started, no paid model was called.

Windows used the existing NumPy 2.5.2 / SciPy 1.18.1 installation via the ignored `.venv-physics` Python 3.13 virtual environment (system-site-packages). The supervisor retains its existing Python interpreter; `PHOTONPILOT_L1_PYTHON` selects the trusted L1 subprocess interpreter only. Set `PHOTONPILOT_TEST_L1=1` with that variable for the integration test. For the mini benchmark from the repo root use `PYTHONPATH=workers/lumerical/src` and a Python interpreter containing the optional physics dependencies. Without them the numerical L1 explicitly reports dependency_missing, not a demo fallback. No Meep run, live Pi request, native solver, browser visual QA or optional B5 full physical reference was performed.

## v0.3.2 polish acceptance (2026-12-22)

Checkout D:/VLA/photonpilot-v03, branch `feat/v03-physics-closed-loop`, initial commit `b7e7920`.
Ordered code commits: T1 `e957798` (closed-loop multi-fidelity and multiscale GP), T2 `6783ab2` (thermal subcell model), T3 `2335dc6` (taper and asymmetric overlap), T4 `14f4cf8` (frontend integrity and versions). The final acceptance-only commit stores the reports from T4.
All work was local. No Git push, no command against the prohibited E:/linux/PhotonPilot/photonpilot checkout; its status was deliberately not independently queried. No live model, commercial FDTD/FDE/HEAT, or paid calls.

| Acceptance command | Exit code | Outcome |
|---|---:|---|
| npm run check (PYTHON_BIN = .venv-physics) | 0 | TS types/build, web 17/17, harness 18/18, Go test/vet, Python 41/42 passed, 1 Linux-only skip. |
| Standalone test_l1_fdms.py using .venv-physics | 0 | 4/4: material/eigensolver, thermal smoothness, taper and TE1 regression. |
| python -m photonpilot_worker.cli bench --suite mini (.venv-physics) | 0 | 17.455 s; all fixed seeds and B6 numerical heat, JSON and Markdown refreshed. |
| npm run test:integration with PHOTONPILOT_TEST_L1=1 and PHOTONPILOT_L1_PYTHON=.venv-physics Python | 0 | Actual Go, harness, web proxy and Worker; native open numerical L1 evidence returned; no commercial solver. |
| cd services/control-plane && go test -v ./... | 0 | All Go tests passed. |
| Default Python lacking SciPy: CLI preflight and mini benchmark to separate temp directory | 0 | preflight status dependency_missing, launches_solver=false; B6 all 12 trials of each offline method report dependency_missing, null Pπ, no accepted candidate. |
| T1 optimizer and benchmark tests | 0 | 3/3 optimizer and 4/4 benchmark tests at targeted run; subsequently included in full check. |

The Windows root check skips the Linux-only process-group test; the previous v0.3.1 WSL run covered it. Browser pixel-level QA, live Pi, full-vector FDE, calibrated HEAT, Lumerical, and race checking were not run in this polish. The frontend test exercises the actual chart data selection and warning data, not pixel rendering.

### T1: B5 fixed 20-seed proxy benchmark

`tasks.py` Git blob remains identical to b7e7920: aa205f5d770a39b8e66e6bcf8fda6226527675ec. The score, peak offsets, numerical threshold 0.55 and cost tiers 1/10/100, cap 700 and seeds 0–19 were untouched. Both optimized baselines use the updated multiscale proposal function. The gated method has a failure-fed loop: a fresh hotspot with novelty penalty, L1 and L2 independent trust-region GP refinement, and L0 re-exploration after unsuccessful promotions. It reserves 100 units for L2 and terminates at first qualified L2. Per-seed costs, rounds, utilization and unsafe accepted are retained in latest_report.md/json. No oracle of the target peak is used.

| Method | Success@Cap | Mean hit cost | Median | P90 | Failure-capped mean | Mean best qualified score | Mean utilization |
|---|---:|---:|---:|---:|---:|---:|---:|
| Random | 5% | 500 | 500 | 500 | 690 | 0.770 | 100% |
| Ungated optimizer | 40% | 437.5 | 550 | 600 | 595 | 0.830 | 100% |
| Gated adaptive | 100% | 191.6 | 166 | 166 | 191.6 | 0.857 | 27.3714% |

Gated success was 20/20 versus v0.3.1 9/20. 18 seeds qualified in one round at 166 units and seeds 5/13 recovered from failed initial promotions in two rounds at 422, with zero unsafe accepted and no unsuccessful seed retiring early. Lower budget utilization reflects stopping at a true qualifying L2 proxy, not unused failure budget. Successful-case costs are conditioned on success, and capped costs charge 700 to failures. The gated mean capped cost is 58.23% below v0.3.1 (458.7) and 67.80% below current ungated (595). These are cost proxies, not measured solver speed or generalization outside this synthetic benchmark. B2/B3/B4a/B4b gated unsafe encounters 3/2/3/3 and accepted zero; ungated accepted 10/7/11/9.

### T2: thermal boundary and subcell sensitivity

Actual SciPy spsolve on cell-centred FVM, bottom T=0 and top/side no-flux, fixed 3 x 0.25 um heater and 220 nm thickness; Si volume fraction weighted core averages, harmonic face flux. No fitted Pπ constant.

| Width (um) | Pπ (mW) | Relative crosstalk |
|---:|---:|---:|
| 0.90 | 15.866335 | 16.606676% |
| 0.925 | 15.866921 | 16.606986% |
| 0.95 | 15.867447 | 16.607260% |
| 2.00 | 16.652242 | 17.419434% |
| 2.00, 0.125 um grid | 16.499063 | 17.552010% |

B6 best sampled Pπ 15.866335 mW vs 47.7077 previously; crosstalk now 16.606676% vs 1.9738%, above unchanged 3.6% gate, hence zero B6 accepted. The 2 um grid check changes Pπ by ~0.93%, not comprehensive thermal convergence. The simplified 8 um pitch and insulated boundaries are not a PDK or calibrated lab stack.

### T3: numerical mode overlap and finite taper estimate

The taper transmission is an engineering approximation: 15 um per transition, 5 um illustrative adiabatic scale, eta = 1-b-(1-a-b)/(1+(15/5)^2) where a,b are TE0/TE1 squared overlaps from real eigenvectors; 2 dB/cm assumed propagation loss. TE1 is conservative raw shifted-field overlap, not measured taper transmission. Use fixed 100 nm equivalent transverse-offset stress (not linewidth error or actual bend), explicitly recorded in model_assumptions. No artificial width-dependent monotonic TE1 curve. At 1550 nm, actual projected TE1 at cutoff w=.30 um is 0; at w=2.0/2.6/3.0 um it is 3.6017/2.0024/1.4158%. With 25 nm offset the 3.0 um overlap is ~0.090%, below gate; larger 100 nm stress demonstrates that the gate can fire, not a prediction that fabricated devices have that displacement. This scalar fixed-offset overlap is not monotone increasing with width; the original monotone-width hypothesis is not supported by this model. At 3 um, the centered overlap is essentially zero.

The 101-point reference (2 um x 200 um, ±5 nm) has ERmin 31.400274 dB, ILmax 0.738220 dB (before 4.835436 dB), delta ER max 7.609947 dB, held-out opposite-arm 7.496817 dB, peak TE1 3.633353%, eigen-residual 1.0394e-12, Pπ 16.652242 mW, crosstalk 17.419434%. Rejected by higher-order-mode and hidden-corner gates; provenance l1-fdms-tmm, needs_review. Artifact SHA256 aa6d6b569a10ef01e5216084964fd4b46d369d4e8541480f04042f643be5fa35. No full electromagnetic taper or bend propagation was performed.

T4 regression verifies P3=1.02 retained in real chart selection and the rejected gate warning remains (no false pass); upper bound 1e6 and arithmetic integrity remain enforced. All seven versions plus workspace lockfile entries are 0.3.2.

## v0.4 / v2.0 Multi-Solver & Multi-Device Suite

2026-12-23, Windows AMD64, Python 3.14.6, Go 1.26.5, M6 on e92d550. Offline integration accepted for the tested paths.

| Command | Observed result |
| --- | --- |
| npm run check | Exit 0. TS typecheck/build, web 25/25, harness 21/21, Go test/vet passed. Separate uncached Go run passed 30/30 top-level tests. Python ran 79 in 66.206 s, 75 passed, 3 FDMS dependency skips and 1 Linux process-group skip. No .venv-physics in this checkout. |
| npm run test:integration | Exit 0. Existing v1 MZI, derivative, compact L0 and cancellation flows plus v2 through Vite, Go, TS demo planner and Python. Both v2 plans awaited approval. MODE EME MMI produced a .sparam whose downloaded bytes matched SHA-256. INTERCONNECT ring used the parent ID and digest. Checked diagnosis text, approved events, evidence digest format and exported results. Go/Python parity tests cover evidence calculation. |
| python -m photonpilot_worker.cli bench --suite mini | Exit 0, seven tasks, 19.3199 s. Gated B2/B3/B4a/B4b accepted 0 of 11 encountered traps. B5 first qualified cost 166 gated, 300 ungated, none grid/random. B6 reported dependency_missing, no numerical heat result. Tracked prior benchmark reports preserved. |
| python -m photonpilot_worker.cli bench --suite v2 | Exit 0, seed 42, 5/5 passed across setup repair, EME MMI, grating, thermal Pareto and ring cases. Synthetic analytic-demo / demo_only. |

Audit scope included active lease checks on artifact upload and declared upstream download, structured parameter edit readback, isolated subprocess environments and MCP error handling. No generated LSF execution found. The six-engine, 17-pack registry and mock tests do not exercise every combination. Fixed builder geometry still needs native readback verification. The offline diagnosis is deterministic. Legacy compact-physics-l0 retains its own provenance.

Go and Python reject malformed or nonfinite data and column power above 1.002 before evidence creation. Accepted results with failing physical gates retain spectra, physically_invalid and physics_ok=false. numeric_passes remains the independent comparator result. Missing convergence leaves needs_review absent failures. TS and JSON Schema constrain plans, while result physics is checked in Go and Python.

Pending on licensed hardware are real GUI/Interop licensing, native FDTD/MODE/DEVICE/INTERCONNECT baselines and convergence checks. Live paid LLM benchmarking, optional SciPy L1 and browser visual review remain unverified.
