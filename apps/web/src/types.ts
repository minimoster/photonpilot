export interface Project { id: string; name: string; description: string; created_at: string }
export interface Asset { id: string; project_id: string; name: string; kind: string; size: number; sha256: string; created_at: string }
export type RunStatus = 'planning' | 'awaiting_review' | 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
export type RuntimeID = 'demo' | 'pi';
export type ExecutionMode = 'demo' | 'lumerical';
export type Workflow = 'improve' | 'reproduce' | 'design';
export interface Budget { max_trials: number; timeout_seconds: number; max_cost_units?: number }
export interface Spec {
  version: string;
  template: string;
  wavelength_nm: { start: number; stop: number; points: number };
  widths_um: number[];
  fidelity_tier?: 'L0_analytic' | 'L1_fast_physics' | 'L2_high_fidelity_lumerical';
  max_cost_units?: number;
  arm_length_um: number;
  width_error_nm: number;
  input_mode: string;
  metric: string;
  drive_policy: string;
  goals: { nominal_er_db: number; max_delta_er_db: number; max_il_db: number };
  max_trials: number;
  execution_mode: ExecutionMode;
  assumptions?: string[];
  source_asset_id?: string;
}
export interface Metric { width_um: number; er_min_db: number; il_max_db: number; er_change_max_db: number; passes: boolean; numeric_passes?: boolean; physics_ok?: boolean; failed_gates?: string[] }
export interface Point { wavelength_nm: number; p3: number; p4: number; er_db: number; il_db: number }
export interface Spectrum { width_um: number; corner_nm: number; points: Point[] }
export interface PhysicsGate { gate_id: string; status: 'pass' | 'fail' | 'skipped' | 'needs_review'; measured: number | null; threshold: number | null; message: string }
export interface PhysicsEvidence { rubric_version: string; claims: { metric: string; gate_ids: string[] }[]; gates: PhysicsGate[]; artifact_sha256: string; verdict: 'supported' | 'rejected' | 'inconclusive' }
export interface Result {
  physics_status?: 'screened' | 'physically_invalid' | 'needs_review';
  evidence_bundle?: PhysicsEvidence;
  fidelity_tier?: Spec['fidelity_tier'];
  estimated_unit_cost?: number;
  provenance: 'analytic-demo' | 'compact-physics-l0' | 'l1-fdms-tmm' | 'lumerical';
  validation_status: 'demo_only' | 'needs_review';
  summary: string;
  metrics: Metric[];
  spectra: Spectrum[];
}
export interface Run {
  id: string;
  project_id: string;
  title: string;
  request: string;
  workflow: Workflow;
  runtime: RuntimeID;
  execution_mode: ExecutionMode;
  status: RunStatus;
  budget: Budget;
  source_asset_id?: string;
  parent_run_id?: string;
  parent_evidence?: ParentEvidence;
  require_review?: boolean;
  spec?: Spec;
  result?: Result;
  error?: string;
  created_at: string;
  updated_at: string;
}
export interface ParentEvidence {
  run_id: string;
  status: RunStatus;
  execution_mode: ExecutionMode;
  result?: Pick<Result, 'provenance' | 'validation_status' | 'metrics'>;
  conditions?: Pick<Spec, 'wavelength_nm' | 'widths_um' | 'arm_length_um' | 'width_error_nm' | 'goals' | 'source_asset_id'>;
}
export interface RunEvent { id: number; run_id: string; type: string; message: string; created_at: string; data?: unknown }
export interface RuntimeStatus { id: RuntimeID; name: string; available: boolean; detail: string }
export interface WorkerStatus { id: string; name: string; mode: ExecutionMode; status: string; last_seen: string }
export interface CreateRun { title: string; request: string; workflow: Workflow; runtime: RuntimeID; execution_mode: ExecutionMode; budget: Budget; source_asset_id?: string; parent_run_id?: string; require_review?: boolean }
export const isActive = (status: RunStatus) => ['planning', 'queued', 'running'].includes(status);
export const isPending = (status: RunStatus) => isActive(status) || status === 'awaiting_review';
export const runtimeNames: Record<RuntimeID, string> = { demo: '离线演示', pi: 'Pi Agent' };
export const workflowNames: Record<Workflow, string> = { improve: '已有工程改善', reproduce: '资料复现', design: '目标驱动设计' };
export const statusNames: Record<RunStatus, string> = { planning: '规划中', awaiting_review: '等待确认', queued: '等待执行', running: '执行中', completed: '执行完成', failed: '执行失败', cancelled: '已取消' };
