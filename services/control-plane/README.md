# Go control plane

This service owns project state, immutable uploaded files, typed experiment plans,
worker leases, cancellation, events and exports. Pi is the sole agent framework.
The `demo` runtime is a deterministic offline fixture, not a second framework.
The Pi harness proposes plans;
they do not gain worker credentials or direct solver access.

## Run

Requires Go 1.24 or later. There are no third-party Go dependencies.

```bash
export WORKER_TOKEN="$(openssl rand -hex 32)"
# Use different random values for each role in a shared deployment.
export HARNESS_TOKEN="$(openssl rand -hex 32)"
export HARNESS_URL="http://127.0.0.1:8090"
go run ./cmd/server
```

The harness and worker must receive their corresponding tokens. The repository
development launcher coordinates them automatically. User-facing routes are
under `/api`; `/health` is also available. Worker routes are available under
`/api/worker` and `/worker`.

| Variable | Default / meaning |
| --- | --- |
| `PHOTONPILOT_ADDR` | `127.0.0.1:8080` |
| `DATA_DIR` | `.data` |
| `API_TOKEN` | Optional only on loopback; bearer credential for project APIs |
| `WORKER_TOKEN` | Required, at least 16 characters; distinct worker credential |
| `HARNESS_URL` | `http://127.0.0.1:8090` |
| `HARNESS_TOKEN` | Credential for calls to the harness; distinct from other tokens |
| `WEB_ORIGIN` | Comma-separated allowlist; defaults to local Vite origins |

A non-loopback bind requires `API_TOKEN` with at least 16 characters. This is
single-workspace authentication, **not** production multi-tenant RBAC. Inbound
TLS belongs at the deployment boundary. Never place tokens in source control.
Token-free local mode also restricts the HTTP Host to localhost/loopback to
prevent DNS rebinding. The Vite development proxy uses `changeOrigin: true`.

## Execution contract

1. A run is durably stored as `planning`.
2. The selected harness returns a typed plan. An unavailable provider fails
   explicitly; the API never silently substitutes the demo provider.
3. The Go validator locks execution mode and source asset to the user request,
   checks units/ranges, and requires three corners per width within budget.
4. Runs created with `require_review: true` pause in `awaiting_review`. The user
   approves the stored plan or edits and approves a validated replacement before
   it can be queued. Omission of this flag preserves automatic queueing.
5. A matching worker atomically claims a queued run and receives a random lease.
6. Heartbeats renew a 90-second lease, bounded by the run's execution timeout.
7. Results are checked for completeness, provenance, normalized passive powers,
   ER/IL arithmetic and paired corner differences before being stored.

`completed` means the requested execution and data checks completed. It is not
foundry signoff or independent scientific validation. Demo outputs remain
`analytic-demo / demo_only`; real solver outputs remain
`lumerical / needs_review`.

Metric definitions: `er_min_db` and `il_max_db` are nominal-corner extrema;
`er_change_max_db` is the maximum absolute ER difference over paired wavelengths
and both error corners. Desired output is fixed to P3 for this template.

Cancelling a run permanently fences completion. A matching worker heartbeat
returns `cancelled: true`; the worker must stop the underlying process. Expired
leases fail without requeueing a possibly still-running external solver.
Planning interrupted by a control-plane restart fails explicitly. Review plans
and queued jobs survive restart; running jobs retain persisted leases and can resume heartbeats
before expiry. This is workflow recovery, not an FDTD solver checkpoint.

## Review and experiment lineage

`POST /api/projects/{id}/runs` accepts optional `require_review` and
`parent_run_id`. A parent must already exist in the same project; its entire
ancestor chain is checked for cycles and project ownership. Parent selection
cannot be changed after creation and does not automatically inherit a source,
spec or budget.

`POST /api/runs/{id}/approve` takes `{}` to approve the stored plan, or
`{"spec": ...}` with a complete replacement spec. Only a run currently in
`awaiting_review` can be approved. Edited plans retain the original execution
mode and source asset, and are validated against the original run budget.
Invalid edits return 400 and leave the pending plan unchanged; repeat approval
or approval of a running or terminal run returns 409.

Approval and its queue transition are atomic with cancellation and worker
claiming. The `approved` audit event retains the before/after specs and whether
they changed. Audit actor `api_user` denotes the shared user API role; this
initial authentication model does not identify individual reviewers. Approval
requires user API credentials and cannot be performed with a worker token.

## Scoped source download

`GET /api/worker/runs/{run_id}/source` requires the worker bearer token plus
`X-Worker-Id` and `X-Lease-Token` headers. It only serves the source asset assigned
to that active run. Worker credentials are rejected by ordinary project/file
routes. Lumerical mode currently requires an uploaded `.fsp` source project.

## Storage and operational limits

- The local store rewrites one JSON snapshot per transaction, fsyncs it and
  atomically replaces `state.json`. Failed writes do not mutate in-memory state.
- **Run exactly one control-plane process per data directory.** This store is
  intentionally small and inspectable; it has no multi-process locking,
  replication, database indexes or high-volume event retention.
- Uploads are limited to 20 MiB. Files use generated IDs on disk, not supplied
  paths; SHA-256 and the sanitized original name are stored as metadata.
- Files are downloaded as attachments and never executed by this service.
- A future PostgreSQL implementation and transactional outbox can replace this
  store while preserving the API and lease semantics.
- Back up `state.json` and `assets/` together while the service is stopped.
- API_TOKEN grants all project access in this initial single-workspace version.

## Verification

```bash
go test -race ./...
go vet ./...
```

Tests cover atomic concurrent claiming, stale-lease rejection, cancellation
fencing, idempotent completion, SSE replay, token separation, origin checks,
scoped asset access, plan privilege freezing, budget enforcement, review gating,
edited-plan audit records, parent lineage validation, concurrent approval and
cancellation, review persistence, recovery and numerical result consistency.
They use a local harness fixture;
no paid model API or Lumerical installation is required.

The canonical integration contract is
[`../../docs/implementation-contract.md`](../../docs/implementation-contract.md).
