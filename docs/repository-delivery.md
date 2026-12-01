# Repository delivery status

Date: 2026-12-01 (Asia/Shanghai).

## Published source

- Repository: [minimoster/photonpilot](https://github.com/minimoster/photonpilot)
- Visibility: private; default branch: `main`.
- Source publication commit: [daab065](https://github.com/minimoster/photonpilot/commit/daab0656e9840616ea8a05f2b0d391ae0605042e).
- Original verified local source snapshot: `9a582aea0f55346eca3cbf2eb8b42c4f4d1b3950` (v0.2.0).
- All 94 text/source files were uploaded. Their paths, Git modes and blob hashes were checked against the original snapshot with zero mismatches or extra files.
- GitHub Actions [Verify foundation #46639832772](https://github.com/minimoster/photonpilot/actions/runs/46639832772) completed successfully for the source publication commit.

Later documentation-only commits update this delivery record and the optional asset status; the linked commit identifies the checked source import. Browser visual acceptance and native Lumerical validation remain separate gates.

## Optional design reference PNGs

The following two reference images remain in the original `PhotonPilot_v0.2.0.zip`, but are not yet included in the GitHub branch:

- `docs/design/lab-workbench-reference-v2.png`
- `docs/design/workbench-reference.png`

The application does not load these files at runtime. Direct large-blob transfer did not complete. A proposed temporary Actions importer was rejected by automatic approval review because its job would have `contents: write` and could push to `main`; that workflow and its staging directory were not added to the repository. No permission or repository setting was changed.

The PNGs can be added through an ordinary authenticated file upload, or through an explicitly approved temporary import process. Until then, use the original ZIP for image-to-implementation visual comparison; do not claim that browser visual acceptance has passed.

## Clone and run

```sh
git clone https://github.com/minimoster/photonpilot.git
cd photonpilot
npm ci
npm run dev
```

Open `http://localhost:5173`. Private-repository access requires an account already authorized for this repository. Read `docs/codex-handoff.md` before further development.
