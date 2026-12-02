# PhotonPilot · Pi domain harness

PhotonPilot uses **Pi as its sole Agent framework**. This service embeds the current `@earendil-works/pi-coding-agent` SDK and gives its native agent loop request-scoped photonics tools. Go owns authorization, persistence, budgets and jobs; Python owns solver execution and numerical metrics.

`demo` is a deterministic offline fixture for developing the rest of the application. It is not another Agent framework, does not call a model, and must never produce results labelled as Lumerical data.

## Why Pi

The product needs a small, embeddable agent runtime with explicit models, context, tool registration, streaming events and session lifecycle. Pi gives direct access to those boundaries. PhotonPilot adds domain contracts, a bounded tool policy and scientific evaluation around it. The repository does not carry parallel Codex / Claude Code / DeepSeek Harness runtimes.

Codex may be used by the developer to continue building this repository; that is a development workflow, separate from the Agent framework inside the product.

## Native Pi loop

1. The host parses the task and freezes its execution mode, budget and source asset.
2. `ModelRuntime` selects the explicitly configured provider/model and a runtime-only credential.
3. An isolated `AgentSession` receives host-owned context and an explicit tool allowlist.
4. `read_simulation_contract` returns the allowed template, dimensions, corners, metrics and metadata.
5. For a derived plan, `read_result_summary` returns the direct parent's saved conditions, status and any recorded metrics. It takes no run ID and can be called once.
6. `propose_experiment` checks a typed proposal. The Agent can correct a rejected proposal within a small tool budget.
7. The host accepts only a validated tool submission. A persuasive text answer alone is not a plan.
8. Go validates the proposal again before creating solver work.

Root plans allow five turns and five tool calls. Derived plans allow six of each to accommodate the parent read. Both allow up to two contract reads and three proposal attempts within the overall deadline. Provider retries, cache warming and background model-catalog network refresh are disabled. No shell, file editing, browsing, user extensions or automatically discovered MCP servers are enabled. The service makes no claim that the proposed design has been simulated or optimized.

## Runtime modes

| Mode | Implementation | Prerequisites |
| --- | --- | --- |
| `pi` | Pi 1.7.0 native SDK, domain tools and bounded agent loop | Explicit enable, supported provider/model and API key |
| `demo` | Deterministic MZI template fixture | None |

Pi's legacy `@mariozechner` scope is deprecated. This repository uses the official `@earendil-works` packages and pins their versions. A configured Pi status means the local configuration exists; authentication and quota are checked on the first live request. Offline tests do not consume model API credit.

## Run

From the repository root:

```sh
npm install
npm run dev --workspace @photonpilot/harness
```

HTTP defaults to `127.0.0.1:8090`. The main repository launcher supplies matching service credentials. When starting components separately, set the same `HARNESS_TOKEN` on Go and this service. A non-loopback bind requires a token of at least 24 characters.

| Variable | Meaning |
| --- | --- |
| `HARNESS_ADDR`, `HARNESS_PORT` | Internal listen address and port |
| `HARNESS_TOKEN` | Shared service credential; excluded from model inputs |
| `HARNESS_TIMEOUT_MS` | Plan deadline, default 120000, range 1000–600000 |
| `HARNESS_MAX_CONCURRENT` | Active plan limit, default 2, range 1–8 |
| `ENABLE_PI=1` | Explicit opt-in to live Pi calls |
| `PI_PROVIDER` | Provider ID in the pinned Pi model registry |
| `PI_MODEL` | Explicit model ID available to your provider account |
| `PI_API_KEY` | That provider's API key, injected into `ModelRuntime` only |

No live model is enabled merely because Pi is installed. Never place credentials in frontend `VITE_*` variables, uploaded documents, Git, or prompts. Changing the model provider within Pi does not change the Agent framework.

## API

- `GET /health`: public process health, no configuration secrets.
- `GET /v1/runtimes`: returns Pi configuration status and the offline fixture.
- `POST /v1/plan`: request contract in `../../docs/implementation-contract.md`.
- Both `/v1` routes require `HARNESS_TOKEN` when configured; browser callers go through Go.

Validation checks finite numbers, field names, fixed metric/mode/drive policy, authorized asset and three corners per width within the trial budget. Proposal schemas contain no executable code. Same-id/same-input retries share one active request or a bounded completed-result cache; different inputs with the same id return 409. A timed-out provider retains its concurrency slot until it acknowledges cancellation; retries cannot start another copy while it is stopping. This cache is not durable across restarts; Go owns durable run state.

The spec's `max_trials` is the exact planned count (`3 × widths_um.length`), which may be less than the request's authorized budget. Pi's first template uses a deliberately narrow planning profile: 1–12 widths at 0.3–10 µm, wavelengths 1000–2000 nm, 3–2001 wavelength samples, arm length 1–10000 µm and width error 0.1–100 nm. These are planning limits, not a claim about a foundry process or every geometry the worker could support.

## Context and tool boundaries

Pi uses a **host-owned ResourceLoader**, in-memory settings and conversation state, an explicit model, and an empty isolated workspace. User/project instructions, extensions, skills, hooks and MCP servers are not discovered. `noTools: "builtin"` plus an explicit allowlist enables the registered tools for the current request. The model never receives Go API/worker credentials.

This internal service is not a full OS sandbox or tenant-isolation system. Future solver tools should call Go's authorized APIs from host code; avoid adding an unrestricted shell or raw Lumerical arbitrary-Python endpoint to the Agent.

## Current scientific scope

All three entry modes use one tested `mzi-width-sweep` contract. A `reproduce` request currently receives **asset metadata only**, not parsed PDF contents. The plan must record that full-text extraction and faithful reproduction remain pending. Uploaded files are not implicitly read by Pi.

Follow-up work includes document extraction with page-level evidence, vetted template selection, retrieval tools, persistent multi-turn research sessions, evaluation of model citations, optimization tools, and human review of scientific assumptions. These extend the Pi domain harness rather than introducing additional Agent frameworks.

## Verification

```sh
npm run typecheck --workspace @photonpilot/harness
npm run test --workspace @photonpilot/harness
```

Tests cover native domain-tool semantics, budget/mode/asset tampering, NaN and invalid output, explicit unavailable Pi, duplicate suppression, timeout cancellation, HTTP auth/body bounds, and secret redaction. When the optional SDK is installed, tests run real three-turn root and four-turn derived Pi sessions against a mocked model stream, verify the tool allowlist and received evidence, and exclude service credentials from model context. The suite makes no live model API calls. Live Pi model calls and physical Lumerical results require separate credentialed validation.

## Primary references

- [Pi SDK](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/sdk.md)
- [Pi full-control example](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/sdk/12-full-control.ts)
- [Pi custom tools](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/sdk/05-tools.ts)
- [Pi credential and model runtime](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/sdk/09-api-keys-and-oauth.ts)

References checked 2026-12-01; API signatures also checked against the installed Pi 1.7.0 declarations.
