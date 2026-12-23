# Implementation contract v0.4 (Spec v1.0 + Universal v2.0)

This file is the integration contract for the PhotonPilot Lab Workbench. All HTTP JSON uses snake_case. The Go control plane owns domain state and persistence. Agent runtimes only propose typed plans. The Python worker owns solver execution. Every synthetic result is explicitly `analytic-demo`, never Lumerical data. Spec v1.0 (`mzi-width-sweep`) job semantics, review transitions, and `mzi-gates-v1` evidence encoding remain 100% preserved alongside Universal Spec v2.0 (`universal-lumerical-v2`).

For the full v2 schema and milestone gates, see [the v2 engineering plan](plan-v2-all-in-one.md) and [`packages/contracts/experiment.v2.schema.json`](../packages/contracts/experiment.v2.schema.json).

## Layout and ownership

- `apps/web`: React + TypeScript + Vite frontend.
- `services/control-plane`: Go API, durable local store, jobs, assets, event stream.
- `services/harness`: TypeScript domain harness built on Pi as the single agent framework; deterministic `demo` mode for offline tests.
- `workers/lumerical`: Python worker, analytic demo, Lumerical integration seam.
- `packages/contracts`: versioned schemas; root owns these and integration scripts/docs.

## API (base /api)

JSON response bodies are direct objects or arrays, not `{data:...}`. Errors: `{error: string, code: string}`.

- GET `/health`: `{status:"ok",version:"0.2.0",store:"file"}`
- GET/POST `/projects`: Project[] / create `{name,description}` -> Project (201).
- GET `/projects/{id}`: Project.
- GET/POST `/projects/{id}/assets`: Asset[] / multipart `file` -> Asset (201), MAX_ASSET_BYTES (default 256 MiB).
- GET `/assets/{id}/content`: download original bytes.
- GET `/projects/{id}/runs`: Run[].
- POST `/projects/{id}/runs`: `{title,request,workflow,runtime,execution_mode,budget,source_asset_id?,parent_run_id?,require_review?}` -> Run (202). workflow `improve|reproduce|design`; runtime `demo|pi` (demo is an offline deterministic test mode, not a second framework); execution_mode `demo|lumerical`. budget defaults `{max_trials:12,timeout_seconds:300}`. `require_review` defaults to `false` for compatibility. Optional `parent_run_id` must refer to an existing run and an acyclic ancestor chain in the same project; it can only be selected at creation. Scientific goal requests are suggestions until a typed plan validates.
- GET `/runs/{id}`: Run.
- POST `/runs/{id}/approve`: `{spec?:Spec}` -> updated Run (200). User API authentication only. `{}` approves the stored plan; a supplied `spec` replaces the complete plan after validation. Only `require_review:true` runs in `awaiting_review` can be approved. See review semantics below.
- POST `/runs/{id}/cancel`: updated Run. Terminal jobs stay terminal; repeat cancel is idempotent.
- GET `/runs/{id}/events`: SSE `event: run_event` with Event JSON, reconnect Last-Event-ID. Fetch-based streaming with Authorization header is acceptable; polling run detail is fallback.
- GET `/runs/{id}/report`: JSON export with run, events, assets (no file contents or credentials).
- GET `/runtimes`: RuntimeStatus[]. Harness capability discovery proxied; unavailable configured providers must be shown honestly, never silently converted to demo.
- GET `/workers`: WorkerStatus[].

Project `{id,name,description,created_at}`.
Asset `{id,project_id,name,kind,size,sha256,created_at}`.
Run `{id,project_id,title,request,workflow,runtime,execution_mode,status,budget,source_asset_id?,parent_run_id?,require_review,spec?,result?,error?,created_at,updated_at}`.
Run status `planning|awaiting_review|queued|running|completed|failed|cancelled`.
Event `{id,run_id,type,message,created_at,data?}`; id monotonically increasing integer. Event types include `planning|plan_ready|awaiting_review|approved|queued|started|progress|completed|failed|cancelled`.
RuntimeStatus `{id,name,available,detail}`.
WorkerStatus `{id,name,mode,status,last_seen}`.

Spec: `{version:"1.0",template:"mzi-width-sweep",wavelength_nm:{start:1500,stop:1600,points:101},widths_um:[1.35,1.5,1.75,2],arm_length_um:200,width_error_nm:10,input_mode:"TE0",metric:"output_contrast",drive_policy:"fixed_nominal",goals:{nominal_er_db:30,max_delta_er_db:5,max_il_db:1},max_trials:12,execution_mode:"demo"}`. Allow `source_asset_id` and `assumptions:string[]`. All dimensions/ranges/budgets validated by Go and worker; exactly 3 corners per width. No schema field is permission to execute arbitrary code.
Result `{provenance:"analytic-demo"|"lumerical",validation_status:"demo_only"|"needs_review",summary,metrics:Metric[],spectra:Spectrum[]}`.
Metric `{width_um,er_min_db,il_max_db,er_change_max_db,passes}`.
Spectrum `{width_um,corner_nm,points:Point[]}`; Point `{wavelength_nm,p3,p4,er_db,il_db}`.
Results contain all nominal/-error/+error spectra. Desired port fixed P3 for this demo. Metric calculations run in Python, use paired wavelength ER differences and frozen nominal phase. This synthetic model is NOT a model of OCM60 or the user's chip.

## Plan review and run lineage

For `require_review:true`, a successfully validated plan is durably saved as
`awaiting_review` with `plan_ready` and `awaiting_review` events. This state has
no worker lease and cannot be claimed. The execution timeout begins when a
worker claims an approved run, not while the user is reviewing it. Clients
without `require_review`, or with `false`, keep the original direct
`planning -> queued` behavior.

Approval uses one store transaction to check the current state, validate the
approved spec, save it, append an `approved` audit event, and transition to
`queued` with a `queued` event. `approved.data` contains
`{actor_kind:"api_user",edited:boolean,before_spec:Spec,after_spec:Spec}`. The
current shared API credential identifies the user API role, not an individual
person. Audit records are included in SSE replay and report exports.

An edited spec must retain the run's authorized `execution_mode` and
`source_asset_id`. Changes to either return 400 `immutable_policy`; a missing,
foreign, or incompatible authorized source also prevents approval. All
scientific ranges, exact three-corners-per-width counts, spectral limits and
the **original run budget** are checked again. Invalid scientific plans return
400 `invalid_spec` without modifying the pending plan or writing approval
events. Approval cannot change the run budget, parent or review policy. A
supplied spec is a complete replacement, not a JSON merge patch.

Approval of a planning, queued, running or terminal run, or one that did not
require review, returns 409. Repeated or concurrent approval can create only
one queue transition. If cancellation wins the transaction race, approval
cannot resurrect the run. If approval wins first, cancellation still fences
subsequent claims and completion under the existing cancellation rules.
Running plans cannot be edited; create a new run to revise an experiment.

`parent_run_id` records experiment lineage; it does not automatically copy a
source asset, budget, spec or result. The caller supplies the new run's own
request and execution policy. Parent selection is immutable after creation;
unknown parents, cross-project parents or ancestors, and cycles return 400
`invalid_parent`. A parent may be in any status. Waiting for approval, its
stored spec, review policy and lineage survive a control-plane restart.

## Harness HTTP (default 127.0.0.1:8090)

### Direct-parent evidence

For a newly derived run, Go freezes `parent_evidence` in the same transaction
that validates `parent_run_id`. The Run, its exported report and the internal
plan request contain this same optional object. Public create and approve
requests accept no evidence override. Root runs and older records omit it.

- `run_id`, `status` and `execution_mode` identify the direct parent at creation.
- When the parent has a spec, `conditions` contains `wavelength_nm`, `widths_um`,
  `arm_length_um`, `width_error_nm`, `goals` and optional `source_asset_id`.
- A completed parent with recorded metrics supplies `result` containing
  `provenance`, `validation_status` and up to 32 `metrics` rows in the existing
  metric format. Absent results mean no metrics were available at derivation.
- Pi exposes the argument-free `read_result_summary` for this request only and
  requires a successful read before accepting a derived proposal. The model
  receives bounded scientific fields. The control plane retains raw spectra,
  worker text, project files and service credentials.

### Endpoints

- GET `/health`: status.
- GET `/v1/runtimes`: RuntimeStatus[].
- POST `/v1/plan`: `{run_id,request,workflow,runtime,execution_mode,budget,source_asset_id?,assets?:Asset[],parent_evidence?}` -> `{spec:Spec,summary:string,runtime:string}`. Errors non-2xx `{error,code}`. Configurable `HARNESS_TOKEN` Bearer shared service auth; `/health` can be public. No backend or worker tokens available to LLM tools. Real providers constrained to structured planning with no shell/file write tools by default.

## Worker HTTP protocol to Go

Bearer `WORKER_TOKEN` is separate from user `API_TOKEN`.
- POST `/worker/register`: `{id,name,mode:"demo"|"lumerical"}` -> WorkerStatus.
- POST `/worker/claim`: `{worker_id,mode}` -> `{run:Run|null,lease_token?:string}`. Atomic claim, only queued jobs matching mode; returns lease_token.
- POST `/worker/runs/{id}/heartbeat`: `{worker_id,lease_token,message?}` -> `{cancelled:boolean}`. Renews lease; unknown/stale leases rejected.
- POST `/worker/runs/{id}/events`: `{worker_id,lease_token,type,message,data?}` -> Event.
- POST `/worker/runs/{id}/complete`: `{worker_id,lease_token,result}` -> Run.
- POST `/worker/runs/{id}/fail`: `{worker_id,lease_token,error}` -> Run.
- GET `/worker/runs/{id}/source`: download the run's authorized source with Worker Bearer auth plus `X-Worker-Id` and `X-Lease-Token`; only the active matching lease can read it. The worker verifies `X-Content-SHA256` against the downloaded bytes before executing.

Worker loop polls claim with bounded waits and heartbeat; interruption/cancellation cannot later mark completed. Completion and failure require matching lease. API never auto-restarts a possibly still-running external solver. Expired leases become failed with explicit reason. On process restart in-flight planning becomes failed; awaiting-review plans and queued work retain their states. Running jobs can renew persisted leases until expiry.

## Local config

Go: `PHOTONPILOT_ADDR=127.0.0.1:8080`, `DATA_DIR=./.data`, `HARNESS_URL=http://127.0.0.1:8090`, `HARNESS_TOKEN`, `API_TOKEN`, `WORKER_TOKEN`, `WEB_ORIGIN=http://localhost:5173`.
Harness: `HARNESS_ADDR=127.0.0.1`, `HARNESS_PORT=8090`, `HARNESS_TOKEN`; provider credentials only from local env.
Worker: `CONTROL_PLANE_URL=http://127.0.0.1:8080`, `WORKER_TOKEN`, `WORKER_MODE=demo`, `WORKER_ID`.
Frontend: same-origin `/api` via Vite proxy to Go; token entered by user and kept only in browser session storage, never hardcoded. Default local developer mode permits empty API_TOKEN on loopback only; worker auth must be nonempty for work endpoints.

## Scope and honesty

This is a runnable foundation. Full paper extraction/reproduction, calibrated physical models, production multi-tenant RBAC, external databases/queues, and real chip validation are explicit follow-up work. No fake lab data or success claims. Explicitly unavailable provider/solver returns actionable configuration errors. The project uses Pi as the single agent framework after comparing modern harnesses. Do not add a multi-framework selector or introduce LangGraph.

## Result physics evidence (rubric mzi-gates-v1)

Completed runs include a control-plane-owned evidence bundle with the gate list,
a claim bound to the five gate IDs, a SHA-256 over Go's compact JSON of the typed
spec, optional source asset SHA and normalized result excluding the bundle, and
a verdict. The worker's local artifact hash is over its Python JSON
representation, so the two encodings must not be compared byte-for-byte.
Independent Go result validation runs before storage. Where optional gate
evidence fails, the run is physically_invalid and candidate passes are false;
numeric_passes retains the unqualified arithmetic criterion. Malformed core
spectra are rejected at ingestion. Older stored results remain readable.
Missing TE1 and held-out data are skipped. Missing Lumerical telemetry or
native coverage requires review, and real solver results remain inconclusive
even when their available checks pass. No fabricated telemetry or sign-off.

## Opt-in controlled lineage

The user API may set a positive root-level `lineage_max_trials`. The Go store
atomically reserves each submitted run's full authorized trial budget,
including failed or cancelled reservations (no refund or implicit retry).
Children cannot change the cap and must retain the direct parent's wavelength
grid, input/metric/drive, arm length, corner magnitude, goals, execution mode
and source asset. Go forces review and rechecks immutability at approval.
Legacy runs with no cap preserve the v0.2 route.

The Harness-token-only internal endpoint is scoped to an active planning
request and its same-project ancestors. It never returns raw spectra, files or
credentials. Pi tools inspect the direct parent, read bounded diagnostics and
call a fixed offline width suggester. The host sends bounded typed JSON,
removes service/model keys from the subprocess environment, and passes
arguments separately. Lessons are persisted evidence references, not chat text.

## Universal v2.0 additions (6 engines, 5 families, cross-engine DAG)

- **Run creation (`POST /api/projects/{id}/runs`)**: accepts optional `spec_version: "2.0"` (trial budget `1–576`; Go enforces `require_review: true` for all v2 runs). Uploaded native sources accept `.fsp` (`fdtd`), `.lms` (`mode_fde`, `mode_eme`, `mode_varfdtd`), `.ldev` (`heat`), and `.icp` (`interconnect`).
- **Worker engine capabilities**: `POST /worker/register` and `POST /worker/claim` accept optional `engines: string[]` (`fdtd | mode_fde | mode_eme | mode_varfdtd | heat | interconnect`). `GET /api/workers` exposes `WorkerStatus.engines` so the workbench matches online workers per engine.
- **Cross-engine artifact transfer**:
  - `POST /worker/runs/{id}/artifacts`: lease-fenced multipart upload (`.mat`, `.sparam`, `.json`, max `MAX_ASSET_BYTES`, default 256 MiB) returning `Asset` with `run_id` and `sha256`.
  - `GET /worker/runs/{id}/upstream/{asset}` (and `/artifacts/{asset}`): lease-fenced download with `X-Content-SHA256` verification for approved `upstream_artifacts`.
  - `GET /api/assets/{id}/content`: authenticated user download for both uploaded sources and worker-produced artifacts shown in the UI.
- **Result v2.0 & physics review (`universal-gates-v2`)**: `Result` carries `schema_version: "2.0"`, `candidate_results` (per unique `(candidate_id, corner_id)` with `metrics_map`, `goal_verdicts`, optional `loss_breakdown`, `numeric_passes`, Go-owned `physics_ok` and `failed_gates`), and optional persisted payloads (`solver_telemetry`, `s_matrix`, `mode_table`, `thermal_summary`, `circuit_summary`, `produced_artifacts`, `diagnosis`). Provenance/status pairs are `analytic-demo / demo_only`, `open-numerical / needs_review`, and `lumerical / needs_review`. Go recomputes all 5 `universal-gates-v2` gates (`solver_convergence`, `passive_energy_passivity`, `mode_or_boundary_integrity`, `thermal_safety_and_domain`, `goal_verdict_consistency`) and signs `evidence_bundle.artifact_sha256`.
- **Direct-parent v2 snapshot & two-tier diagnosis**: for v2 children, `ParentEvidence` freezes `engine`, `device_pack`, `provenance`, `validation_status`, and up to 32 `candidate_results` rows. When Pi invokes `diagnose_and_propose_next`, the structured Tier-1/Tier-2 diagnosis JSON is persisted in the `plan_ready` event message and rendered in the Workbench review & diagnosis views without inventing telemetry or physical diagnoses.
