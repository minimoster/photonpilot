import { HarnessError, runtimeIds } from './types.js';
import { parseParentEvidence } from './parent-evidence.js';
import type { ExperimentSpec, PlanRequest, PlanResponse } from './types.js';

function object(value: unknown, field: string): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new HarnessError('INVALID_PLAN', `${field} must be an object`);
  return value as Record<string, unknown>;
}
function text(value: unknown, field: string, min = 1, max = 10_000): string {
  if (typeof value !== 'string' || value.trim().length < min || value.length > max) throw new HarnessError('INVALID_PLAN', `${field} must be a bounded nonempty string`);
  return value.trim();
}
function numeric(value: unknown, field: string, min: number, max: number, integer = false): number {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < min || value > max || (integer && !Number.isInteger(value))) throw new HarnessError('INVALID_PLAN', `${field} is out of range`);
  return value;
}
function choice<T extends string>(value: unknown, field: string, choices: readonly T[]): T {
  if (typeof value !== 'string' || !choices.includes(value as T)) throw new HarnessError('INVALID_PLAN', `${field} is unsupported`);
  return value as T;
}
function keys(value: Record<string, unknown>, allowed: string[], field: string) {
  if (Object.keys(value).some(key => !allowed.includes(key))) throw new HarnessError('INVALID_PLAN', `${field} contains unsupported fields`);
}

export function parseRequest(value: unknown): PlanRequest {
  const o = object(value, 'request');
  keys(o, ['run_id', 'request', 'workflow', 'runtime', 'execution_mode', 'budget', 'source_asset_id', 'assets', 'parent_evidence', 'project_id', 'frozen_spec'], 'request');
  const budget = object(o.budget, 'budget');
  keys(budget, ['max_trials', 'timeout_seconds','max_cost_units'], 'budget');
  const parsed: PlanRequest = {
    run_id: text(o.run_id, 'run_id', 1, 128), request: text(o.request, 'request', 1, 24_000),
    workflow: choice(o.workflow, 'workflow', ['improve', 'reproduce', 'design']),
    runtime: choice(o.runtime, 'runtime', runtimeIds),
    execution_mode: choice(o.execution_mode, 'execution_mode', ['demo', 'lumerical']),
    budget: { max_trials: numeric(budget.max_trials, 'max_trials', 3, 120, true), timeout_seconds: numeric(budget.timeout_seconds, 'timeout_seconds', 1, 86400, true) },
  };
  if (budget.max_cost_units !== undefined) parsed.budget.max_cost_units=numeric(budget.max_cost_units,'budget.max_cost_units',1,1000000,true);
  if (o.source_asset_id !== undefined && o.source_asset_id !== '') parsed.source_asset_id = text(o.source_asset_id, 'source_asset_id', 1, 128);
  if (o.assets !== undefined) {
    if (!Array.isArray(o.assets) || o.assets.length > 100) throw new HarnessError('INVALID_PLAN', 'assets must be a bounded list');
    parsed.assets = o.assets.map((a: unknown) => {
      const row = object(a, 'asset');
      // Only these metadata fields enter a model prompt; paths and file contents do not.
      return { id: text(row.id, 'asset.id', 1, 128), name: text(row.name, 'asset.name', 1, 255) };
    });
  }
  if (o.parent_evidence !== undefined) parsed.parent_evidence = parseParentEvidence(o.parent_evidence);
  if (o.project_id !== undefined || o.frozen_spec !== undefined) {
    if (!parsed.parent_evidence) throw new HarnessError('INVALID_PLAN', 'Scoped planning requires a parent');
    parsed.project_id=text(o.project_id,'project_id',1,128);
    const frozen=object(o.frozen_spec,'frozen_spec');
    const widths=frozen.widths_um;
    if(!Array.isArray(widths)||!widths.length) throw new HarnessError('INVALID_PLAN','Missing frozen width');
    parsed.frozen_spec=parseSpec({...frozen,widths_um:[widths[0]],max_trials:3,...(frozen.fidelity_tier?{max_cost_units:parsed.budget.max_cost_units}:{})},parsed);
  }
  return parsed;
}

export function parseSpec(value: unknown, request: PlanRequest): ExperimentSpec {
  const o = object(value, 'spec');
  keys(o, ['version', 'template', 'wavelength_nm', 'widths_um', 'arm_length_um', 'width_error_nm', 'input_mode', 'metric', 'drive_policy', 'goals', 'max_trials', 'execution_mode', 'source_asset_id', 'assumptions','fidelity_tier','max_cost_units'], 'spec');
  const w = object(o.wavelength_nm, 'wavelength_nm');
  keys(w, ['start', 'stop', 'points'], 'wavelength_nm');
  const goals = object(o.goals, 'goals');
  keys(goals, ['nominal_er_db', 'max_delta_er_db', 'max_il_db'], 'goals');
  if (!Array.isArray(o.widths_um) || o.widths_um.length < 1 || o.widths_um.length > 12) throw new HarnessError('INVALID_PLAN', 'widths_um must contain 1–12 widths');
  const widths = o.widths_um.map((v, i) => numeric(v, `widths_um[${i}]`, 0.3, 10));
  if (new Set(widths).size !== widths.length) throw new HarnessError('INVALID_PLAN', 'widths_um must be unique');
  const spec: ExperimentSpec = {
    version: choice(o.version, 'version', ['1.0']), template: choice(o.template, 'template', ['mzi-width-sweep']),
    wavelength_nm: { start: numeric(w.start, 'wavelength_nm.start', 1000, 2000), stop: numeric(w.stop, 'wavelength_nm.stop', 1000, 2000), points: numeric(w.points, 'wavelength_nm.points', 3, 2001, true) },
    widths_um: widths, arm_length_um: numeric(o.arm_length_um, 'arm_length_um', 1, 10000),
    width_error_nm: numeric(o.width_error_nm, 'width_error_nm', 0.1, 100),
    input_mode: choice(o.input_mode, 'input_mode', ['TE0']), metric: choice(o.metric, 'metric', ['output_contrast']),
    drive_policy: choice(o.drive_policy, 'drive_policy', ['fixed_nominal']),
    goals: { nominal_er_db: numeric(goals.nominal_er_db, 'nominal_er_db', 0, 80), max_delta_er_db: numeric(goals.max_delta_er_db, 'max_delta_er_db', 0, 30), max_il_db: numeric(goals.max_il_db, 'max_il_db', 0, 30) },
    max_trials: numeric(o.max_trials, 'max_trials', 3, request.budget.max_trials, true),
    execution_mode: choice(o.execution_mode, 'execution_mode', ['demo', 'lumerical']),
  };
  if (o.fidelity_tier !== undefined || o.max_cost_units !== undefined) {
    spec.fidelity_tier=choice(o.fidelity_tier,'fidelity_tier',['L0_analytic','L1_fast_physics','L2_high_fidelity_lumerical']);
    spec.max_cost_units=numeric(o.max_cost_units,'max_cost_units',1,request.budget.max_cost_units??0,true);
    const rate={L0_analytic:1,L1_fast_physics:10,L2_high_fidelity_lumerical:100}[spec.fidelity_tier];
    if (((rate===1)!==(spec.execution_mode==='demo') && !(rate===10&&spec.execution_mode==='demo')) || spec.max_trials*rate>spec.max_cost_units)throw new HarnessError('INVALID_PLAN','Fidelity and authorized cost do not match');
  }
  const effectiveRate=spec.fidelity_tier?{L0_analytic:1,L1_fast_physics:10,L2_high_fidelity_lumerical:100}[spec.fidelity_tier]:spec.execution_mode==='demo'?1:100;
  if (request.budget.max_cost_units!==undefined && spec.max_trials*effectiveRate>request.budget.max_cost_units)throw new HarnessError('INVALID_PLAN','Effective cost exceeds authorized budget');
  if (spec.wavelength_nm.start >= spec.wavelength_nm.stop) throw new HarnessError('INVALID_PLAN', 'wavelength range must increase');
  if (spec.widths_um.length * 3 !== spec.max_trials) throw new HarnessError('TRIAL_COUNT_MISMATCH', 'max_trials must equal exactly three fixed corners per width');
  if (spec.execution_mode !== request.execution_mode) throw new HarnessError('MODE_MISMATCH', 'The planner cannot change the authorized execution mode');
  if (o.source_asset_id !== undefined && o.source_asset_id !== null && o.source_asset_id !== request.source_asset_id) throw new HarnessError('ASSET_MISMATCH', 'The planner cannot select an unauthorized source asset');
  if (request.source_asset_id) spec.source_asset_id = request.source_asset_id;
  if (o.assumptions !== undefined) {
    if (!Array.isArray(o.assumptions) || o.assumptions.length > 20) throw new HarnessError('INVALID_PLAN', 'assumptions must be a bounded string list');
    spec.assumptions = o.assumptions.map((s, i) => text(s, `assumptions[${i}]`, 1, 1000));
  }
  return spec;
}

export function parseResponse(value: unknown, request: PlanRequest): PlanResponse {
  let parsed: unknown = value;
  if (typeof value === 'string') {
    if (value.length > 100_000) throw new HarnessError('INVALID_PLAN', 'Provider output exceeds the response size limit');
    // A single code fence is tolerated; prose wrapping or multiple JSON objects fail closed.
    const trimmed = value.trim().replace(/^```(?:json)?\s*\n([\s\S]*?)\n```$/, '$1');
    try { parsed = JSON.parse(trimmed); } catch { throw new HarnessError('INVALID_PLAN', 'Provider did not return one valid JSON plan'); }
  }
  const o = object(parsed, 'response');
  keys(o, ['spec', 'summary', 'runtime'], 'response');
  if (o.runtime !== undefined && o.runtime !== request.runtime) throw new HarnessError('RUNTIME_MISMATCH', 'Provider reported a different runtime');
  return { spec: parseSpec(o.spec, request), summary: text(o.summary, 'summary', 1, 4000), runtime: request.runtime };
}

const number = { type: 'number' };
export const outputSchema = {
  type: 'object', additionalProperties: false, required: ['spec', 'summary'],
  properties: {
    summary: { type: 'string' },
    spec: {
      type: 'object', additionalProperties: false,
      required: ['version', 'template', 'wavelength_nm', 'widths_um', 'arm_length_um', 'width_error_nm', 'input_mode', 'metric', 'drive_policy', 'goals', 'max_trials', 'execution_mode', 'source_asset_id', 'assumptions'],
      properties: {
        version: { type: 'string', enum: ['1.0'] }, template: { type: 'string', enum: ['mzi-width-sweep'] },
        wavelength_nm: { type: 'object', additionalProperties: false, required: ['start', 'stop', 'points'], properties: { start: number, stop: number, points: { type: 'integer' } } },
        widths_um: { type: 'array', items: number }, arm_length_um: number, width_error_nm: number,
        input_mode: { type: 'string', enum: ['TE0'] }, metric: { type: 'string', enum: ['output_contrast'] }, drive_policy: { type: 'string', enum: ['fixed_nominal'] },
        goals: { type: 'object', additionalProperties: false, required: ['nominal_er_db', 'max_delta_er_db', 'max_il_db'], properties: { nominal_er_db: number, max_delta_er_db: number, max_il_db: number } },
        max_trials: { type: 'integer' }, execution_mode: { type: 'string', enum: ['demo', 'lumerical'] },
        source_asset_id: { type: ['string', 'null'] }, assumptions: { type: 'array', items: { type: 'string' } },
      },
    },
  },
};
