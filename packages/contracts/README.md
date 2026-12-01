# Shared experiment contract

[`experiment.schema.json`](experiment.schema.json) is a JSON Schema **2020-12**
description of the normalized `ExperimentSpec` passed from planning to execution.
Its identifier is `urn:photonpilot:experiment:1.0`; it has no external `$ref`
dependencies. Pi is the sole agent framework. `demo` identifies an offline
fixture/analytic execution mode, not another framework.

The schema describes an experiment, not a `POST /api/projects/{id}/runs` request
and not the harness response envelope. The public Run API accepts a natural
language request and budget; the harness proposes a spec and the Go service
validates it before a worker can claim it.

## Files and implementations

- [Valid demo fixture](../../examples/mzi-width-sweep.demo.json)
- [Go executable-spec and result validation](../../services/control-plane/internal/controlplane/validation.go)
- [Go request authorization](../../services/control-plane/internal/controlplane/handlers.go)
- [TypeScript planning validation](../../services/harness/src/schema.ts)
- [Python scientific validation](../../workers/lumerical/src/photonpilot_worker/science.py)
- [Integration contract](../../docs/implementation-contract.md)

The fixture is synthetic setup data. It is not an OCM60 model, a paper
reproduction, a measured spectrum or evidence of chip performance.

## Core contract and current Pi profile

The schema root follows the broader Go/Python executable contract. The current
TypeScript planning service exposes a narrower initial photonics profile. The
schema records that intersection as `#/$defs/piPlanningProfile`; it includes the
root schema through a local `$ref` and adds the current planner's tighter bounds.

| Field | Core execution contract | Current Pi planning profile |
| --- | --- | --- |
| Wavelength range | 200–10000 nm | 1000–2000 nm |
| Width candidates | 1–32 | 1–12 |
| Width | 0.1–20 um | 0.3–10 um |
| Width-error magnitude | 0.01–100 nm | 0.1–100 nm |
| Nominal ER goal | 0–100 dB | 0–80 dB |
| ER-change and IL limits | 0–100 dB | 0–30 dB |
| Assumptions | Up to 50; 2000 UTF-8 bytes/item in Go | Up to 20; nonempty, at most 1000 UTF-16 code units/item in TS |

The supplied fixture lies inside both profiles. These differences do not grant
the planner authority to change the caller's source or execution mode.

## Checks a JSON Schema validator does not replace

Always run the language-level validators after schema validation. They enforce:

1. `wavelength_nm.stop >= wavelength_nm.start + 0.01`.
2. Exactly three corners per width:
   `max_trials == 3 * len(widths_um)`.
3. `max_trials <= run.budget.max_trials` and
   `max_trials * wavelength_nm.points <= 100000`.
4. Pairwise width separation greater than `1e-5` um and a positive lower corner:
   `width - width_error_nm / 1000 > 0`.
5. Execution mode and source ID matching the authorized Run. A native source
   must exist, belong to the same project and be an uploaded `.fsp` file.
6. The integer representation and finite-number requirements of the actual
   decoders. JSON Schema treats `12.0` as mathematically integral; the Go JSON
   decoder and Python spec validator require integer fields encoded as integer
   values. Emit `12`, not `12.0`. Do not use NaN or Infinity extensions.
7. String size and normalization. Schema `maxLength` counts Unicode characters;
   Go uses UTF-8 bytes and TypeScript uses UTF-16 code units. Non-ASCII text may
   hit a runtime limit sooner. The TypeScript layer trims strings.
8. Result completeness, raw-power normalization, paired wavelength grids,
   derived ER/IL consistency, fixed desired port, fixed drive and provenance.

TypeScript, Go and Python all require `max_trials` to equal exactly three times
the number of widths. The root schema's `multipleOf: 3` alone cannot express
equality with array length, so the language-level checks remain required.
The final Go validation remains authoritative before queueing.

Pi tool inputs may use `source_asset_id: null` while no source is selected; the
normalized spec omits the field. This schema validates that normalized form.

## Validate the fixture

Run from the repository root with Python's optional `jsonschema` package:

```bash
python -m pip install jsonschema
python - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator

schema = json.loads(Path('packages/contracts/experiment.schema.json').read_text())
fixture = json.loads(Path('examples/mzi-width-sweep.demo.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
validator.validate(fixture)
validator.evolve(schema=schema['$defs']['piPlanningProfile']).validate(fixture)
print('Core contract and current Pi profile: valid')
PY

PYTHONPATH=workers/lumerical/src python - <<'PY'
import json
from pathlib import Path
from photonpilot_worker.science import validate_spec
from photonpilot_worker.demo import simulate

spec = json.loads(Path('examples/mzi-width-sweep.demo.json').read_text())
validate_spec(spec)
result = simulate(spec, delay=0)
assert result['provenance'] == 'analytic-demo'
assert result['validation_status'] == 'demo_only'
print('Python relational checks and analytic demo: valid')
PY
```

Schema validation does not run Lumerical and does not require a model API key.
