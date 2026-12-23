export interface Project { id: string; name: string; description: string; created_at: string }
export interface Asset { id: string; project_id: string; run_id?: string; name: string; kind: string; size: number; sha256: string; created_at: string }
export type RunStatus = 'planning' | 'awaiting_review' | 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
export type RuntimeID = 'demo' | 'pi';
export type ExecutionMode = 'demo' | 'lumerical';
export type Workflow = 'improve' | 'reproduce' | 'design';
export type FidelityTier = 'L0_analytic' | 'L1_fast_physics' | 'L2_high_fidelity_lumerical';
export type EngineID = 'fdtd' | 'mode_fde' | 'mode_eme' | 'mode_varfdtd' | 'heat' | 'interconnect';
export type StackID = 'soi_220nm' | 'sin_400nm' | 'custom';
export type DevicePackID =
  | 'strip_waveguide' | 'rib_waveguide' | 'waveguide_bend' | 'waveguide_crossing' | 'layer_transition'
  | 'y_branch' | 'mmi_splitter' | 'directional_coupler' | 'adiabatic_coupler'
  | 'edge_coupler_ssc' | 'grating_coupler' | 'bragg_grating'
  | 'mzi_interferometer' | 'thermal_phase_shifter' | 'microring_resonator'
  | 'interconnect_circuit' | 'custom_project';

export interface Budget { max_trials: number; timeout_seconds: number; max_cost_units?: number }
export interface WavelengthGrid { start: number; stop: number; points: number }
export interface ProjectSource {
  mode: 'uploaded_asset' | 'parameterized_builder';
  asset_id?: string;
  builder_id?: string;
  stack_id?: StackID;
}
export interface ParameterDef {
  name: string;
  target_object: string;
  property: string;
  unit: string;
  bounds?: [number, number];
}
export interface CandidateTuple { id: string; values: Record<string, number> }
export interface CornerDef { id: string; offsets: Record<string, number> }
export interface SolverSettings {
  mesh_accuracy?: number;
  simulation_time_fs?: number;
  auto_shutoff_min?: number;
  num_modes?: number;
  boundary_condition?: string;
}
export interface PortMapping {
  port_id: string;
  monitor_object: string;
  result_dataset: string;
  mode_index: number;
  direction?: 'forward' | 'backward';
}
export type ArtifactRole = 'temperature_map' | 'sparam_compact_model' | 'project_manifest';
export interface ArtifactRef { role: ArtifactRole; asset_id: string; sha256?: string }
export interface GoalV2 {
  id: string;
  metric: string;
  comparator: 'lte' | 'gte';
  threshold: number;
  unit?: string;
  port_in?: string;
  port_out?: string;
  band_nm?: [number, number];
}

export interface Spec {
  version: string;
  template: string;
  execution_mode: ExecutionMode;
  max_trials: number;
  fidelity_tier?: FidelityTier;
  max_cost_units?: number;
  assumptions?: string[];
  source_asset_id?: string;
  // Spec v1.0 fields (mzi-width-sweep)
  wavelength_nm: WavelengthGrid;
  widths_um: number[];
  arm_length_um: number;
  width_error_nm: number;
  input_mode: string;
  metric: string;
  drive_policy: string;
  goals: { nominal_er_db: number; max_delta_er_db: number; max_il_db: number };
  // Spec v2.0 fields (universal-lumerical-v2)
  engine?: EngineID;
  device_pack?: DevicePackID;
  project_source?: ProjectSource;
  parameters?: ParameterDef[];
  candidates?: CandidateTuple[];
  corners?: CornerDef[];
  solver_settings?: SolverSettings;
  port_mappings?: PortMapping[];
  upstream_artifacts?: ArtifactRef[];
  goals_v2?: GoalV2[];
}

export interface SpecV2 {
  version: '2.0';
  template: 'universal-lumerical-v2';
  execution_mode: ExecutionMode;
  max_trials: number;
  engine: EngineID;
  device_pack: DevicePackID;
  project_source: ProjectSource;
  wavelength_nm?: WavelengthGrid;
  parameters: ParameterDef[];
  candidates: CandidateTuple[];
  corners: CornerDef[];
  solver_settings?: SolverSettings;
  port_mappings?: PortMapping[];
  upstream_artifacts?: ArtifactRef[];
  goals_v2: GoalV2[];
  fidelity_tier?: FidelityTier;
  max_cost_units?: number;
  assumptions?: string[];
  source_asset_id?: string;
}

export interface Metric { width_um: number; er_min_db: number; il_max_db: number; er_change_max_db: number; passes: boolean; numeric_passes?: boolean; physics_ok?: boolean; failed_gates?: string[] }
export interface Point { wavelength_nm: number; p3: number; p4: number; er_db: number; il_db: number }
export interface Spectrum { width_um: number; corner_nm: number; points: Point[] }
export interface PhysicsGate { gate_id: string; status: 'pass' | 'fail' | 'skipped' | 'needs_review'; measured: number | null; threshold: number | null; message: string }
export interface PhysicsEvidence { rubric_version: string; claims: { metric: string; gate_ids: string[] }[]; gates: PhysicsGate[]; artifact_sha256: string; verdict: 'supported' | 'rejected' | 'inconclusive' }
export interface SolverTelemetry { status?: string; residual?: number | null; diverged?: boolean | null }

export interface CandidateResult {
  candidate_id: string;
  corner_id: string;
  metrics_map: Record<string, number>;
  goal_verdicts: Record<string, boolean>;
  loss_breakdown?: Record<string, number>;
  numeric_passes: boolean;
  physics_ok: boolean;
  failed_gates: string[];
}
export interface SMatrixSample {
  candidate_id: string;
  corner_id: string;
  wavelength_nm: number;
  port_in: string;
  outputs: Record<string, [number, number]>;
}
export interface ModeRow { mode_index: number; neff: number; overlap: number }
export interface ThermalSummary { min_k: number; max_k: number; domain_ok: boolean }
export interface CircuitSummary { metrics_map: Record<string, number> }

export interface AgentDiagnosis {
  parent_run_id: string;
  simulation_valid: boolean;
  setup_issues: string[];
  recommended_action: 'fix_setup' | 'mesh_convergence' | 'parameter_tuning' | 'promote_solver' | 'export_cml';
  solver_settings?: SolverSettings;
  engine?: EngineID;
  bottlenecks?: string[];
  loss_attribution?: string;
  hypothesis?: string;
}

export type ResultProvenance = 'analytic-demo' | 'compact-physics-l0' | 'l1-fdms-tmm' | 'open-numerical' | 'lumerical';

export interface Result {
  schema_version?: string;
  physics_status?: 'screened' | 'physically_invalid' | 'needs_review';
  evidence_bundle?: PhysicsEvidence;
  fidelity_tier?: FidelityTier;
  estimated_unit_cost?: number;
  solver_adapter?: string;
  model_assumptions?: string[];
  solver_telemetry?: SolverTelemetry;
  provenance: ResultProvenance;
  validation_status: 'demo_only' | 'needs_review';
  summary: string;
  // Result v1.0 fields
  metrics: Metric[];
  spectra: Spectrum[];
  // Result v2.0 fields
  candidate_results?: CandidateResult[];
  s_matrix?: SMatrixSample[];
  mode_table?: ModeRow[];
  thermal_summary?: ThermalSummary;
  circuit_summary?: CircuitSummary;
  produced_artifacts?: ArtifactRef[];
  diagnosis?: string[];
}

export interface ResultV2 extends Omit<Result, 'metrics' | 'spectra'> {
  schema_version: '2.0';
  candidate_results: CandidateResult[];
  metrics?: Metric[];
  spectra?: Spectrum[];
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
  lineage_max_trials?: number;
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
  // v1 fields
  result?: Pick<Result, 'provenance' | 'validation_status' | 'metrics'>;
  conditions?: Pick<Spec, 'wavelength_nm' | 'widths_um' | 'arm_length_um' | 'width_error_nm' | 'goals' | 'source_asset_id'>;
  // v2 fields
  engine?: EngineID;
  device_pack?: DevicePackID;
  candidate_results?: CandidateResult[];
  provenance?: ResultProvenance;
  validation_status?: Result['validation_status'];
}

export interface RunEvent { id: number; run_id: string; type: string; message: string; created_at: string; data?: unknown }
export interface RuntimeStatus { id: RuntimeID; name: string; available: boolean; detail: string }
export interface WorkerStatus { id: string; name: string; mode: ExecutionMode; status: string; last_seen: string; engines?: EngineID[] }
export interface CreateRun {
  title: string;
  request: string;
  workflow: Workflow;
  runtime: RuntimeID;
  execution_mode: ExecutionMode;
  budget: Budget;
  source_asset_id?: string;
  parent_run_id?: string;
  require_review?: boolean;
  spec_version?: '1.0' | '2.0';
  lineage_max_trials?: number;
}

export const isSpecV2 = (spec?: Spec | SpecV2 | null): spec is SpecV2 => Boolean(spec && spec.version === '2.0');
export const isResultV2 = (result?: Result | ResultV2 | null): result is ResultV2 => Boolean(result && (result.schema_version === '2.0' || Array.isArray(result.candidate_results)));
export const isActive = (status: RunStatus) => ['planning', 'queued', 'running'].includes(status);
export const isPending = (status: RunStatus) => isActive(status) || status === 'awaiting_review';
export const runtimeNames: Record<RuntimeID, string> = { demo: '离线演示', pi: 'Pi Agent' };
export const workflowNames: Record<Workflow, string> = { improve: '已有工程改善', reproduce: '资料复现', design: '目标驱动设计' };
export const statusNames: Record<RunStatus, string> = { planning: '规划中', awaiting_review: '等待确认', queued: '等待执行', running: '执行中', completed: '执行完成', failed: '执行失败', cancelled: '已取消' };

export interface EngineMeta {
  id: EngineID;
  label: string;
  shortLabel: string;
  ext: 'fsp' | 'lms' | 'ldev' | 'icp';
  description: string;
}

export const ENGINE_META: Record<EngineID, EngineMeta> = {
  fdtd: { id: 'fdtd', label: 'FDTD (3D 时域电磁)', shortLabel: 'FDTD', ext: 'fsp', description: '全波三维电磁仿真，适合高折射率突变、光栅与宽带 S 参数提取' },
  mode_fde: { id: 'mode_fde', label: 'MODE FDE (截面本征模)', shortLabel: 'MODE FDE', ext: 'lms', description: '波导截面有效折射率、群折射率、偏振纯度与弯曲损耗求解' },
  mode_eme: { id: 'mode_eme', label: 'MODE EME (双向本征模展开)', shortLabel: 'MODE EME', ext: 'lms', description: '长锥形、MMI、层间过渡与周期结构的高效传输与扫描' },
  mode_varfdtd: { id: 'mode_varfdtd', label: 'MODE varFDTD (2.5D 变分时域)', shortLabel: 'varFDTD', ext: 'lms', description: '平面硅光器件快速宽带验证与耦合分析' },
  heat: { id: 'heat', label: 'HEAT (热传导与热光)', shortLabel: 'HEAT', ext: 'ldev', description: '稳态热分布、Pπ、最高加热温度与邻臂热串扰求解，可导出 .mat' },
  interconnect: { id: 'interconnect', label: 'INTERCONNECT (光子电路)', shortLabel: 'INTERCONNECT', ext: 'icp', description: '基于 .sparam 紧凑模型的谐振腔、MZI 开关与 WDM 系统电路仿真' },
};
export const ALL_ENGINES: EngineID[] = ['fdtd', 'mode_fde', 'mode_eme', 'mode_varfdtd', 'heat', 'interconnect'];

export interface DevicePackMeta {
  id: DevicePackID;
  label: string;
  defaultBuilder?: string;
  supportedEngines: EngineID[];
  supportedStacks: StackID[];
}
export interface DevicePackFamily {
  id: 'A' | 'B' | 'C' | 'D' | 'E';
  label: string;
  packs: DevicePackMeta[];
}

export const DEVICE_PACK_FAMILIES: DevicePackFamily[] = [
  {
    id: 'A',
    label: 'A · 波导与路由',
    packs: [
      { id: 'strip_waveguide', label: '条形波导 (strip_waveguide)', defaultBuilder: 'strip_waveguide', supportedEngines: ['mode_fde', 'mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'rib_waveguide', label: '脊形波导 (rib_waveguide)', defaultBuilder: 'rib_waveguide', supportedEngines: ['mode_fde', 'mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'waveguide_bend', label: '波导弯曲 (waveguide_bend)', defaultBuilder: 'waveguide_bend', supportedEngines: ['mode_fde', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'waveguide_crossing', label: '波导交叉 (waveguide_crossing)', defaultBuilder: 'waveguide_crossing', supportedEngines: ['mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'layer_transition', label: 'Si-SiN 层间过渡 (layer_transition)', defaultBuilder: 'layer_transition', supportedEngines: ['mode_fde', 'mode_eme', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
    ],
  },
  {
    id: 'B',
    label: 'B · 分束器与耦合器',
    packs: [
      { id: 'y_branch', label: 'Y 分束器 (y_branch)', defaultBuilder: 'y_branch', supportedEngines: ['mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'mmi_splitter', label: 'MMI 分束器 (mmi_splitter)', defaultBuilder: 'mmi_splitter', supportedEngines: ['mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'directional_coupler', label: '定向耦合器 (directional_coupler)', defaultBuilder: 'directional_coupler', supportedEngines: ['mode_fde', 'mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'adiabatic_coupler', label: '绝热耦合器 (adiabatic_coupler)', defaultBuilder: 'adiabatic_coupler', supportedEngines: ['mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
    ],
  },
  {
    id: 'C',
    label: 'C · I/O 耦合与光栅',
    packs: [
      { id: 'edge_coupler_ssc', label: '端面模斑转换器 (edge_coupler_ssc)', defaultBuilder: 'edge_coupler_ssc', supportedEngines: ['mode_fde', 'mode_eme', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'grating_coupler', label: '光栅耦合器 (grating_coupler)', defaultBuilder: 'grating_coupler', supportedEngines: ['mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'bragg_grating', label: '布拉格光栅 (bragg_grating)', defaultBuilder: 'bragg_grating', supportedEngines: ['mode_eme', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
    ],
  },
  {
    id: 'D',
    label: 'D · 有源热光与谐振器件',
    packs: [
      { id: 'mzi_interferometer', label: 'MZI 干涉仪 (mzi_interferometer)', defaultBuilder: 'mzi_interferometer', supportedEngines: ['mode_eme', 'mode_varfdtd', 'fdtd', 'interconnect'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'thermal_phase_shifter', label: '热光移相器 (thermal_phase_shifter)', defaultBuilder: 'thermal_phase_shifter', supportedEngines: ['heat', 'mode_fde'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'microring_resonator', label: '微环谐振腔 (microring_resonator)', defaultBuilder: 'microring_resonator', supportedEngines: ['interconnect', 'mode_varfdtd', 'fdtd'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
    ],
  },
  {
    id: 'E',
    label: 'E · 系统电路与自定义工程',
    packs: [
      { id: 'interconnect_circuit', label: '光子集成电路 (interconnect_circuit)', defaultBuilder: 'interconnect_circuit', supportedEngines: ['interconnect'], supportedStacks: ['soi_220nm', 'sin_400nm'] },
      { id: 'custom_project', label: '自定义上传工程 (custom_project)', supportedEngines: ['fdtd', 'mode_fde', 'mode_eme', 'mode_varfdtd', 'heat', 'interconnect'], supportedStacks: ['soi_220nm', 'sin_400nm', 'custom'] },
    ],
  },
];

export const ALL_DEVICE_PACKS: Record<DevicePackID, DevicePackMeta> = Object.fromEntries(
  DEVICE_PACK_FAMILIES.flatMap(family => family.packs.map(pack => [pack.id, pack])),
) as Record<DevicePackID, DevicePackMeta>;

export const STACK_LABELS: Record<StackID, string> = {
  soi_220nm: 'SOI 220 nm',
  sin_400nm: 'SiN 400 nm',
  custom: '自定义材料栈',
};

export function isWorkerOnline(worker: WorkerStatus, now = Date.now()): boolean {
  return !['offline', 'unavailable'].includes(worker.status) && now - Date.parse(worker.last_seen) < 90_000;
}

export function workerSupportsEngine(worker: WorkerStatus, mode: ExecutionMode, engine?: EngineID, now = Date.now()): boolean {
  if (!isWorkerOnline(worker, now) || worker.mode !== mode) return false;
  if (!engine || !worker.engines?.length) return true;
  return worker.engines.includes(engine);
}

export function assetMatchesEngine(asset: Asset, engine: EngineID): boolean {
  const ext = ENGINE_META[engine].ext;
  return asset.kind.toLowerCase() === ext || asset.name.toLowerCase().endsWith('.' + ext);
}
