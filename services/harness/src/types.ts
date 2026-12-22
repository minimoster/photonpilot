import type { ParentEvidence } from './parent-evidence.js';

export const runtimeIds = ['demo', 'pi'] as const;
export type RuntimeId = typeof runtimeIds[number];
export type ExecutionMode = 'demo' | 'lumerical';
export interface PlanRequest {
  run_id: string;
  request: string;
  workflow: 'improve' | 'reproduce' | 'design';
  runtime: RuntimeId;
  execution_mode: ExecutionMode;
  budget: { max_trials: number; timeout_seconds: number; max_cost_units?: number };
  source_asset_id?: string;
  assets?: Array<{ id: string; name: string; kind?: string; size?: number; sha256?: string }>;
  parent_evidence?: ParentEvidence;
  project_id?: string;
  frozen_spec?: ExperimentSpec;
}
export interface ExperimentSpec {
  version: '1.0';
  template: 'mzi-width-sweep';
  wavelength_nm: { start: number; stop: number; points: number };
  widths_um: number[];
  fidelity_tier?: 'L0_analytic' | 'L1_fast_physics' | 'L2_high_fidelity_lumerical';
  max_cost_units?: number;
  arm_length_um: number;
  width_error_nm: number;
  input_mode: 'TE0';
  metric: 'output_contrast';
  drive_policy: 'fixed_nominal';
  goals: { nominal_er_db: number; max_delta_er_db: number; max_il_db: number };
  max_trials: number;
  execution_mode: ExecutionMode;
  source_asset_id?: string;
  assumptions?: string[];
}
export interface PlanResponse {
  spec: ExperimentSpec;
  summary: string;
  runtime: RuntimeId;
}
export interface RuntimeStatus { id: RuntimeId; name: string; available: boolean; detail: string }
export interface PlannerAdapter {
  id: RuntimeId;
  status(): Promise<RuntimeStatus> | RuntimeStatus;
  plan(request: PlanRequest, signal: AbortSignal): Promise<unknown>;
}
export type Env = Record<string, string | undefined>;

export class HarnessError extends Error {
  constructor(public code: string, message: string, public status = 400) { super(message); this.name = 'HarnessError'; }
}
