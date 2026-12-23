import type { ParentEvidence } from './parent-evidence.js';

export const runtimeIds = ['demo', 'pi'] as const;
export type RuntimeId = typeof runtimeIds[number];
export type ExecutionMode = 'demo' | 'lumerical';
export interface PlanRequest {
  spec_version?: '1.0'|'2.0';
  project_manifest?: {asset_id:string;source_sha256:string;objects:{name:string;type:string}[];truncated:boolean};
  parentV2?: {run_id:string;engine:string;device_pack:string;candidate_results:Array<{candidate_id:string;corner_id:string;metrics_map:Record<string,number>;failed_gates:string[];loss_breakdown?:Record<string,number>}>};
  frozenV2?: SpecV2;
  run_id: string;
  request: string;
  workflow: 'improve' | 'reproduce' | 'design';
  runtime: RuntimeId;
  execution_mode: ExecutionMode;
  budget: { max_trials: number; timeout_seconds: number; max_cost_units?: number };
  source_asset_id?: string;
  assets?: Array<{ run_id?:string; id: string; name: string; kind?: string; size?: number; sha256?: string }>;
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
export interface SpecV2 {
  version:'2.0'; template:'universal-lumerical-v2'; engine:string; device_pack:string;
  max_trials:number; execution_mode:ExecutionMode; source_asset_id?:string;
  project_source:{mode:string;builder_id?:string;asset_id?:string;stack_id?:string};
  parameters:{name:string;bounds:[number,number]}[];
  candidates:{id:string;values:Record<string,number>}[];
  corners:{id:string;offsets:Record<string,number>}[];
  goals_v2:{id:string;metric:string;threshold:number;comparator:'lte'|'gte'}[];
  solver_settings?:Record<string,number|string>;
  upstream_artifacts?:{asset_id:string;sha256?:string}[];
  max_cost_units?:number;
}
export interface PlanResponse {
  spec: ExperimentSpec | SpecV2;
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
