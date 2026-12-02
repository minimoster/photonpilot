# PhotonPilot v0.2 design QA

## Desktop parent-evidence flow · 2026-12-02

On Windows, a fresh Chrome session at 1536 × 960 opened an empty project,
generated and approved an offline plan, then derived a child from the completed
run. The review panel displayed four widths. For each width, the displayed ER,
paired |ΔER| and IL matched the API snapshot at the displayed precision.
Approval completed the child, with zero uncaught browser errors during the flow.
[Screenshot of the child awaiting approval](docs/design/parent-evidence-review.png)

## Original cloud visual review

**Full design comparison: blocked in the original cloud environment**

Date: 2026-12-01 (Asia/Shanghai)

## Target and implementation

- Selected reference: [lab-workbench-reference-v2.png](docs/design/lab-workbench-reference-v2.png), generated for this redesign and inspected before implementation.
- Implementation: React/TypeScript in `apps/web`, with real API state, editable plans, spectra and experiment lineage.
- Intended visual system: one compact desktop toolbar, 220 px collapsible lineage, an observation canvas, 340 px collapsible Pi panel, restrained task capsule and independent panel scrolling inside `100dvh`.
- Default Lab Dark and optional Light share the same structure. Neutral surfaces, fine dividers, tabular numerical type and a context-dependent primary action replace the former dashboard cards.
- Intentional differences: the desktop implementation combines navigation into a single 44 px toolbar. All curves, dates, statuses, counts and comparisons come from persisted records. The generated reference's illustrative data are not product fixtures. Geometry, fields and solver telemetry remain explicit missing-data states until real artifacts are available.

## Blocking evidence

The supported `sites-preview` command reported a running preview. After correcting the local Go compiler path, the required cloud browser URL `http://terminal.local:4173/` still rendered **“Site Unavailable — Unable to access this site.”** The browser issue report recorded HTTP 403. This repeated the initial delivery's preview-channel failure, without exposing the application's DOM or a usable runtime screenshot. The preview was stopped; no browser or network controls were bypassed.

The design reference is available in the repository and its binary integrity has been verified, but a matching-viewport application capture is not. Image publication does not change this blocked QA result. Desktop visual fidelity, mobile layout, actual keyboard behavior, rendered chart interactions, downloads through the browser and browser-console inspection remain **unverified**. This report does not claim a pixel comparison or passed browser acceptance.

## Checks completed independently

- Workspace TypeScript checks and production builds.
- Data tests for actual-sample cursor lookup, paired spectra, comparison compatibility, missing candidates/corners, invalid samples and metric consistency.
- Source review of the single-screen layout, dark/light tokens, panel collapse, keyboard controls, labels, session-only credentials and source provenance.
- Source-review fixes: one primary plan action, readable parameter type, darker Light-theme curve colors, cleaned-up SSE retries, preserving the Pi draft when collapsed, and preventing asynchronous submission from switching the user's project back.
- Go state-machine tests for pending review, edited approval, immutable authorization, parent lineage, restart recovery and approval/cancellation races.
- Local HTTP integration through the actual Vite proxy, Go API, TypeScript offline planner and Python worker, including a reviewed child experiment. This verifies the application protocol, not the rendered UI. See [verification.md](docs/verification.md).

## Required next visual pass

On a machine with a working browser preview, run `npm run dev` and complete this acceptance pass:

1. Compare desktop layout to the reference at its dimensions, then check 1440 px and 390 px widths. Keep analytic provenance visible. Confirm the page itself does not scroll and panels remain usable.
2. Check both Lab Dark and Light, including curve contrast, selected rows, focus rings, long experiment names and an empty workspace.
3. Generate the first offline plan, edit parameters, confirm that the worker stays idle before approval, then confirm and inspect the resulting spectra.
4. Derive a child experiment, switch branches, select a comparison with Cmd/Ctrl click, and verify compatible versus incompatible grid messaging.
5. Move the spectral cursor, change ER/IL/power and process corner, select candidate rows, and resize the drawer by pointer and keyboard.
6. Collapse and reopen Pi with unsent input and edited review parameters. Switch projects while a plan is being created and verify that focus stays in the chosen project.
7. Use Cmd/Ctrl+K, arrows, Enter and Escape; check restored focus. Open environment/asset dialogs, upload a harmless file and download the JSON report.
8. While viewing history, use the task capsule to locate a pending experiment. Cancel it and verify terminal status. Check offline/reconnect states and the browser console.
9. Save actual screenshots and fix observed issues. Mark this report `passed` only after the visual comparison and interactions succeed.

No runtime screenshot is included because none was successfully captured. The generated image is a design reference.
