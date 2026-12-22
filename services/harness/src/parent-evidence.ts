import { Type, type Static } from 'typebox';
import { Check } from 'typebox/value';
import { HarnessError } from './types.js';

const closed = { additionalProperties: false } as const;
const id = Type.String({ minLength: 1, maxLength: 128 });
const metric = Type.Object({
  width_um: Type.Number(), er_min_db: Type.Number(), il_max_db: Type.Number(),
  er_change_max_db: Type.Number(), passes: Type.Boolean(), numeric_passes: Type.Optional(Type.Boolean()), physics_ok: Type.Optional(Type.Boolean()), failed_gates: Type.Optional(Type.Array(Type.String())),
}, closed);
const result = Type.Object({
  provenance: Type.Union([Type.Literal('analytic-demo'), Type.Literal('compact-physics-l0'), Type.Literal('l1-fdms-tmm'), Type.Literal('lumerical')]),
  validation_status: Type.Union([Type.Literal('demo_only'), Type.Literal('needs_review')]),
  metrics: Type.Array(metric, { minItems: 1, maxItems: 32 }),
}, closed);
const conditions = Type.Object({
  wavelength_nm: Type.Object({ start: Type.Number(), stop: Type.Number(), points: Type.Integer() }, closed),
  widths_um: Type.Array(Type.Number(), { minItems: 1, maxItems: 32 }),
  arm_length_um: Type.Number(), width_error_nm: Type.Number(), source_asset_id: Type.Optional(id),
  goals: Type.Object({ nominal_er_db: Type.Number(), max_delta_er_db: Type.Number(), max_il_db: Type.Number() }, closed),
}, closed);
const evidence = Type.Object({
  run_id: id,
  status: Type.Union([
    Type.Literal('planning'), Type.Literal('awaiting_review'), Type.Literal('queued'), Type.Literal('running'),
    Type.Literal('completed'), Type.Literal('failed'), Type.Literal('cancelled'),
  ]),
  execution_mode: Type.Union([Type.Literal('demo'), Type.Literal('lumerical')]),
  result: Type.Optional(result),
  conditions: Type.Optional(conditions),
}, closed);

export type ParentEvidence = Static<typeof evidence>;

export function parseParentEvidence(value: unknown): ParentEvidence {
  if (!Check(evidence, value)) throw new HarnessError('INVALID_PLAN', 'Invalid parent evidence fields');
  if (value.result) {
    const demo = value.execution_mode === 'demo';
    if (!value.conditions || value.status !== 'completed' || !(demo ? ['analytic-demo','compact-physics-l0','l1-fdms-tmm'].includes(value.result.provenance) : value.result.provenance==='lumerical')
      || value.result.validation_status !== (demo && value.result.provenance!=='l1-fdms-tmm' ? 'demo_only' : 'needs_review')) {
      throw new HarnessError('INVALID_PLAN', 'Parent evidence source or status is inconsistent');
    }
  }
  return value;
}
