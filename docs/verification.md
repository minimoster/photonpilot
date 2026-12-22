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
