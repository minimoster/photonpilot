# Repository delivery status

Date: 2026-12-01 (Asia/Shanghai).

## Published project

- Repository: [minimoster/photonpilot](https://github.com/minimoster/photonpilot)
- Visibility: private; default branch: `main`.
- The current branch contains the 94 source/text files and both design reference PNGs: 96 project files in total.
- Source publication commit: [daab065](https://github.com/minimoster/photonpilot/commit/daab0656e9840616ea8a05f2b0d391ae0605042e).
- Original verified local source snapshot: `9a582aea0f55346eca3cbf2eb8b42c4f4d1b3950` (v0.2.0).
- The initial 94 source/text paths, Git modes and blob hashes were checked against that snapshot with zero mismatches or extra files. Later documentation-only commits update publication and asset status.
- GitHub Actions [Verify foundation #46639832772](https://github.com/minimoster/photonpilot/actions/runs/46639832772) completed successfully for the source publication commit.

Browser visual acceptance and native Lumerical validation remain separate gates. Publishing the files does not complete either gate.

## Verified design reference PNGs

Both concept images are present in `docs/design/` and match the original v0.2 ZIP byte for byte. The one-time import checked decoded byte lengths and Git blob SHA values before writing either image.

| Image | Bytes | Git blob SHA |
| --- | ---: | --- |
| [lab-workbench-reference-v2.png](design/lab-workbench-reference-v2.png) | 1,544,388 | `75e8de56836fda4137972647ab92d0bf32f5ae0b` |
| [workbench-reference.png](design/workbench-reference.png) | 1,698,803 | `12d75a59ce5261ba1887994032290290c4974dc1` |

Import evidence: [image import commit](https://github.com/minimoster/photonpilot/commit/19851832a82709fec59e7f6bfdcee3c8da45e8c8) and [image import run](https://github.com/minimoster/photonpilot/actions/runs/46663153676).

The user approved the temporary importer for these two fixed image paths. After verification, `.github/workflows/import-design-assets.yml` and `.photonpilot-upload/` were removed from the current branch. The importer is no longer present as an active workflow; the regular verification workflow remains. Normal Git history retains the import commits and their temporary files.

These PNGs are design concepts, not solver outputs or application screenshots. The web application does not load them at runtime. Use `lab-workbench-reference-v2.png` for the still-pending browser comparison described in `design-qa.md`.

## Clone and run

```sh
git clone https://github.com/minimoster/photonpilot.git
cd photonpilot
npm ci
npm run dev
```

Open `http://localhost:5173`. Private-repository access requires an account already authorized for this repository. Read `docs/codex-handoff.md` before further development.
