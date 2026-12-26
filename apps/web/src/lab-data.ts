import type {
  AgentDiagnosis,
  Budget,
  CandidateResult,
  EngineID,
  FidelityTier,
  Metric,
  PhysicsGate,
  Point,
  Result,
  Run,
  RunEvent,
  SolverTelemetry,
  Spec,
  SpecV2,
  Spectrum,
} from './types';
import { ENGINE_META, isResultV2, isSpecV2 } from './types';

export type SpectrumField = 'er_db' | 'il_db' | 'p3' | 'p4';
export type PlotMetric = 'er' | 'il' | 'power';
export type SMatrixPlotMode = 'db' | 'linear' | 'phase' | 'group_delay';
export const spectrumColors = ['#31d7cc', '#5b9cff', '#eeb75b', '#be85f5', '#ed829e', '#90c973', '#5cc5e5', '#db9670', '#8f99ef', '#c3c66b', '#64bba3', '#ce8fce'].map((color, index) => `var(--curve-${index + 1}, ${color})`);

const C_M_S = 299_792_458;
const POWER_FLOOR = 1e-12;
const DIGEST_RE = /^[0-9a-f]{64}$/;
const VALID_ENGINES = new Set<string>(['fdtd', 'mode_fde', 'mode_eme', 'mode_varfdtd', 'heat', 'interconnect']);
const VALID_ARTIFACT_ROLES = new Set<string>(['temperature_map', 'sparam_compact_model', 'project_manifest']);
const TIER_COSTS: Record<FidelityTier, number> = { L0_analytic: 1, L1_fast_physics: 10, L2_high_fidelity_lumerical: 100 };

const finite = (value: number) => Number.isFinite(value);
const validText = (value: unknown) => typeof value === 'string' && value.trim().length > 0 && [...value].length <= 160;
// Go ValidateResult uses an absolute 1e-5 tolerance for result/Spec and derived values.
// This is not a grid spacing: declared cross-run grids and duplicate samples stay strict.
const contractNear = (a: number, b: number) => finite(a) && finite(b) && Math.abs(a - b) <= 1e-5;
// Within a sweep, require the same recorded samples as the Python worker.
export const sameSample = (a: number, b: number) => finite(a) && finite(b) && Math.abs(a - b) <= 1e-8;
const close = (a: number, b: number, tolerance = 1e-7) => finite(a) && finite(b) && Math.abs(a - b) <= tolerance;
const distinct = (values: number[]) => [...new Set(values.filter(finite))].sort((a, b) => a - b);
function specIdentity(value: number, expected: number[]): number | undefined {
  const matches = expected.filter(candidate => contractNear(candidate, value));
  return matches.length === 1 ? matches[0] : undefined;
}

/** Snap to a measured sample. Never interpolate a readout or cross-run difference. */
export function nearestPoint(points: readonly Point[], wavelengthNm: number): Point | undefined {
  if (!finite(wavelengthNm)) return undefined;
  let nearest: Point | undefined;
  for (const point of points) {
    if (!finite(point.wavelength_nm)) continue;
    const distance = Math.abs(point.wavelength_nm - wavelengthNm);
    if (!nearest || distance < Math.abs(nearest.wavelength_nm - wavelengthNm) || (distance === Math.abs(nearest.wavelength_nm - wavelengthNm) && point.wavelength_nm < nearest.wavelength_nm)) nearest = point;
  }
  return nearest;
}

export function availableWidths(run?: Run): number[] {
  if (isSpecV2(run?.spec)) return [];
  const expected = run?.spec?.widths_um ?? [];
  return distinct([...expected, ...(run?.result?.spectra?.map(s => specIdentity(s.width_um, expected) ?? s.width_um) ?? []), ...(run?.result?.metrics?.map(m => specIdentity(m.width_um, expected) ?? m.width_um) ?? [])]);
}

export function availableCorners(run?: Run): number[] {
  if (isSpecV2(run?.spec)) return [];
  const expected = run?.spec ? [-run.spec.width_error_nm, 0, run.spec.width_error_nm] : [];
  return distinct(run?.result?.spectra?.map(s => specIdentity(s.corner_nm, expected) ?? s.corner_nm) ?? []);
}

export function spectrumAt(run: Run | undefined, widthUm: number, cornerNm: number): Spectrum | undefined {
  return run?.result?.spectra?.find(s => contractNear(s.width_um, widthUm) && contractNear(s.corner_nm, cornerNm));
}

export function finitePoints(spectrum: Spectrum): Point[] {
  return spectrum.points.filter(p => finite(p.wavelength_nm) && finite(p.er_db) && finite(p.il_db) && finite(p.p3) && finite(p.p4)).slice().sort((a, b) => a.wavelength_nm - b.wavelength_nm);
}

function validPoint(point: Point): boolean {
  return [point.wavelength_nm, point.p3, point.p4, point.er_db, point.il_db].every(finite)
    // Structural integrity matches Go/Python; physical energy failure is
    // separately carried by evidence_bundle and must remain inspectable.
    && point.p3 >= 1e-300 && point.p4 >= 1e-300 && point.p3 <= 1e6 && point.p4 <= 1e6
    && contractNear(point.er_db, 10 * Math.log10(point.p3 / point.p4)) && contractNear(point.il_db, -10 * Math.log10(point.p3));
}

export interface SpectrumIntegrity { valid: boolean; reason?: string }
/** Check every expected sample; silently dropping an invalid extreme would improve the result. */
export function spectrumIntegrity(spectrum: Spectrum | undefined, spec: Spec): SpectrumIntegrity {
  if (!spectrum) return { valid: false, reason: '缺少该工艺角点的原始光谱' };
  const grid = spec.wavelength_nm;
  if (!grid || ![grid.start, grid.stop, grid.points].every(finite) || grid.stop <= grid.start || !Number.isInteger(grid.points) || grid.points < 2) return { valid: false, reason: '实验规范中的波长网格无效' };
  if (spectrum.points.length !== grid.points) return { valid: false, reason: `采样点不完整：${spectrum.points.length} / ${grid.points}` };
  for (let index = 0; index < spectrum.points.length; index++) {
    const point = spectrum.points[index];
    const expected = grid.start + (grid.stop - grid.start) * index / (grid.points - 1);
    if (!contractNear(point.wavelength_nm, expected)) return { valid: false, reason: '实际波长网格与已保存的实验规范不一致' };
    if (index > 0 && point.wavelength_nm <= spectrum.points[index - 1].wavelength_nm) return { valid: false, reason: '实际波长必须严格递增，不能重复或倒序' };
    if (!validPoint(point)) return { valid: false, reason: '原始功率或对比度 / 插损 含无效数值，或派生值与功率不一致' };
  }
  return { valid: true };
}

/** Canonicalize only width/corner identity; measured wavelengths and powers stay untouched. */
export function validSpectraAtCorner(run: Run | undefined, corner: number): Spectrum[] {
  if (!run?.spec || !run.result || isSpecV2(run.spec) || !Array.isArray(run.result.spectra)) return [];
  const spec = run.spec;
  const canonicalCorner = specIdentity(corner, [-spec.width_error_nm, 0, spec.width_error_nm]);
  if (canonicalCorner === undefined) return [];
  return spec.widths_um.flatMap(width => {
    const matches = run.result!.spectra.filter(s => specIdentity(s.width_um, spec.widths_um) === width && contractNear(s.corner_nm, canonicalCorner));
    if (matches.length !== 1 || !spectrumIntegrity(matches[0], spec).valid) return [];
    return [{ ...matches[0], width_um: width, corner_nm: canonicalCorner }];
  });
}

export interface CandidateIntegrity { valid: boolean; reasons: string[]; metric?: Metric }
export function candidateIntegrity(run: Run | undefined, widthUm: number): CandidateIntegrity {
  const reasons: string[] = [];
  if (!run?.spec || !run.result || isSpecV2(run.spec) || !Array.isArray(run.result.metrics)) return { valid: false, reasons: ['缺少实验规范或结果'] };
  const spec = run.spec;
  const canonicalWidth = specIdentity(widthUm, spec.widths_um);
  if (canonicalWidth === undefined) return { valid: false, reasons: ['该宽度不唯一地对应已保存的实验规范'] };
  const metrics = run.result.metrics.filter(m => contractNear(m.width_um, canonicalWidth));
  const metric = metrics.length === 1 ? metrics[0] : undefined;
  if (!metric) reasons.push(metrics.length ? '候选指标重复' : '缺少候选指标');
  else if (![metric.er_min_db, metric.il_max_db, metric.er_change_max_db].every(finite)) reasons.push('候选指标包含无效数值');
  const expectedCorners = [-spec.width_error_nm, 0, spec.width_error_nm];
  const group = (run.result.spectra ?? []).filter(s => contractNear(s.width_um, canonicalWidth));
  const spectra: Spectrum[] = [];
  if (group.length !== 3) reasons.push(`原始角点数量不完整：${group.length} / 3`);
  for (const corner of expectedCorners) {
    const matches = group.filter(s => contractNear(s.corner_nm, corner));
    if (matches.length !== 1) { reasons.push(`${corner > 0 ? '+' : ''}${corner} nm 角点${matches.length ? '重复' : '缺失'}`); continue; }
    const integrity = spectrumIntegrity(matches[0], spec);
    if (!integrity.valid) reasons.push(`${corner > 0 ? '+' : ''}${corner} nm：${integrity.reason}`);
    spectra.push(matches[0]);
  }
  if (!reasons.length && spectra.length === 3) {
    const nominal = spectra[1].points;
    if (nominal.some((p, i) => !sameSample(p.wavelength_nm, spectra[0].points[i].wavelength_nm)
      || !sameSample(p.wavelength_nm, spectra[2].points[i].wavelength_nm))) {
      reasons.push('偏差工况与名义工况的采样波长不一致');
    }
    if (spectra.some(s => specIdentity(s.width_um, spec.widths_um) !== canonicalWidth)
        || (metric && specIdentity(metric.width_um, spec.widths_um) !== canonicalWidth)) {
      reasons.push('原始记录无法唯一对应到一个候选宽度');
    }
  }
  if (!reasons.length && metric && spectra.length === 3) {
    const nominal = spectra[1].points;
    const erMin = Math.min(...nominal.map(p => p.er_db));
    const ilMax = Math.max(...nominal.map(p => p.il_db));
    const delta = Math.max(...nominal.flatMap((p, index) => [Math.abs(spectra[0].points[index].er_db - p.er_db), Math.abs(spectra[2].points[index].er_db - p.er_db)]));
    const passes = erMin >= spec.goals.nominal_er_db && ilMax <= spec.goals.max_il_db && delta <= spec.goals.max_delta_er_db;
    if (!contractNear(metric.er_min_db, erMin) || !contractNear(metric.il_max_db, ilMax) || !contractNear(metric.er_change_max_db, delta) || (metric.numeric_passes ?? metric.passes) !== passes) reasons.push('汇总指标与完整三角点原始光谱或目标判定不一致');
  }
  return { valid: reasons.length === 0, reasons, metric: metric ? { ...metric, width_um: canonicalWidth } : undefined };
}

export interface ContrastShift {
  width: number;
  corner: number;
  wavelength: number;
  delta: number;
  nominal: number;
}

/** Locate the largest absolute *paired* shift, but retain its sign for the readout.
 * A missing or shifted sample cannot be replaced by an independent band minimum. */
export function worstContrastShift(run: Run | undefined, selected: number[] = []): ContrastShift | undefined {
  if (!run?.spec || !run.result) return;
  let worst: ContrastShift | undefined;
  for (const width of run.spec.widths_um) {
    if (selected.length && !selected.includes(width)) continue;
    if (!candidateIntegrity(run, width).valid) continue;
    const nominal = spectrumAt(run, width, 0)?.points;
    if (!nominal) continue;
    const offset = run.spec.width_error_nm;
    const corners = [-offset, offset].map(corner => ({ corner, points: spectrumAt(run, width, corner)?.points }));
    for (const { corner, points } of corners) {
      for (const [index, point] of (points ?? []).entries()) {
        const delta = point.er_db - nominal[index].er_db;
        if (!worst || Math.abs(delta) > Math.abs(worst.delta)) {
          worst = { width, corner, wavelength: point.wavelength_nm, delta, nominal: nominal[index].er_db };
        }
      }
    }
  }
  return worst;
}

export interface PairedDifference {
  paired: boolean;
  reason?: string;
  points: { wavelength_nm: number; current: number; baseline: number; delta: number }[];
  maxAbsDelta: number | null;
}

/** Exact matching wavelengths and the same width/corner are mandatory for Δ. */
export function pairedSpectrumDifference(current: Spectrum, baseline: Spectrum, field: SpectrumField = 'er_db'): PairedDifference {
  const reject = (reason: string): PairedDifference => ({ paired: false, reason, points: [], maxAbsDelta: null });
  if (!contractNear(current.width_um, baseline.width_um) || !contractNear(current.corner_nm, baseline.corner_nm)) return reject('名义宽度或工艺角点不同，未计算配对差异。');
  if (!current.points.length || current.points.length !== baseline.points.length) return reject('光谱采样点数量不同或为空，未计算配对差异。');
  const a = [...current.points].sort((x, y) => x.wavelength_nm - y.wavelength_nm);
  const b = [...baseline.points].sort((x, y) => x.wavelength_nm - y.wavelength_nm);
  const points: PairedDifference['points'] = [];
  for (let index = 0; index < a.length; index++) {
    const p = a[index], q = b[index];
    if (!close(p.wavelength_nm, q.wavelength_nm) || !validPoint(p) || !validPoint(q)) return reject('波长网格不同或含无效数值；没有插值后冒充同波长配对。');
    if (index > 0 && (p.wavelength_nm <= a[index - 1].wavelength_nm || q.wavelength_nm <= b[index - 1].wavelength_nm)) return reject('波长网格包含重复采样点，配对不唯一。');
    points.push({ wavelength_nm: p.wavelength_nm, current: p[field], baseline: q[field], delta: p[field] - q[field] });
  }
  return { paired: true, points, maxAbsDelta: Math.max(...points.map(p => Math.abs(p.delta))) };
}

export interface ComparisonAssessment {
  compatible: boolean;
  reasons: string[];
  warnings: string[];
  matchedWidths: number[];
  matchedPairs?: { candidate_id: string; corner_id: string }[];
}

/** Compatibility here means aligned numerical definitions, not physical validation. */
export function compareCompatibility(current?: Run, baseline?: Run): ComparisonAssessment {
  const reasons: string[] = [], warnings: string[] = [];
  if (!current?.spec || !baseline?.spec) reasons.push('至少一项运行没有已保存的实验规范。');
  if (!current?.result || !baseline?.result) reasons.push('至少一项运行没有返回结果。');
  if (current?.id && current.id === baseline?.id) reasons.push('选中了同一项运行，请选择另一项基线。');

  const currentV2 = isSpecV2(current?.spec);
  const baselineV2 = isSpecV2(baseline?.spec);
  if (current?.spec && baseline?.spec && (currentV2 || baselineV2)) {
    if (!currentV2 || !baselineV2) {
      reasons.push('模板或规范版本不同（Spec v1.0 与 Spec v2.0 不直接计算差值）。');
      return { compatible: false, reasons, warnings, matchedWidths: [], matchedPairs: [] };
    }
    const a = current.spec as SpecV2, b = baseline.spec as SpecV2;
    if (a.engine !== b.engine) reasons.push(`求解引擎不同（${a.engine} 与 ${b.engine}），禁止跨引擎直接相减。`);
    if (a.device_pack !== b.device_pack) reasons.push(`器件包不同（${a.device_pack} 与 ${b.device_pack}），口径不可直接配对。`);
    if (a.execution_mode !== b.execution_mode) reasons.push('执行模式不同。');
    const wa = a.wavelength_nm, wb = b.wavelength_nm;
    if (Boolean(wa) !== Boolean(wb) || (wa && wb && (!close(wa.start, wb.start) || !close(wa.stop, wb.stop) || wa.points !== wb.points))) {
      reasons.push('波段或波长采样网格不同，未插值配对。');
    }
    const cornersA = new Set(a.corners.map(c => c.id));
    const cornersB = new Set(b.corners.map(c => c.id));
    if (cornersA.size !== cornersB.size || [...cornersA].some(id => !cornersB.has(id))) {
      warnings.push('工艺角点集合不同，仅对共同角点做参考比较。');
    }
    if (a.project_source.mode !== b.project_source.mode || a.project_source.stack_id !== b.project_source.stack_id || (a.source_asset_id ?? current.source_asset_id) !== (b.source_asset_id ?? baseline.source_asset_id)) {
      warnings.push('工程来源或材料栈不同；此视图不能证明两份工程具有相同物理设置。');
    }
    if (JSON.stringify(a.solver_settings ?? {}) !== JSON.stringify(b.solver_settings ?? {})) {
      warnings.push('求解器设置（网格/模式数/截断等）已变化，差值包含数值设置差异。');
    }
    if (JSON.stringify(a.goals_v2) !== JSON.stringify(b.goals_v2)) {
      warnings.push('目标门槛已改变，目标判定需要分别阅读。');
    }
    let matchedPairs: { candidate_id: string; corner_id: string }[] = [];
    if (current.result && baseline.result) {
      if (current.result.provenance !== baseline.result.provenance) reasons.push('结果来源不同，解析演示、开源数值与 Lumerical 数据不作改善量比较。');
      if (current.result.validation_status !== baseline.result.validation_status) reasons.push('结果验证状态不同。');
      const rowsA = current.result.candidate_results ?? [];
      const rowsB = baseline.result.candidate_results ?? [];
      const bKey = new Set(rowsB.map(r => `${r.candidate_id}::${r.corner_id}`));
      matchedPairs = rowsA.filter(r => bKey.has(`${r.candidate_id}::${r.corner_id}`)).map(r => ({ candidate_id: r.candidate_id, corner_id: r.corner_id }));
      if (!matchedPairs.length) reasons.push('没有共同的 (candidate_id, corner_id) 试验行，无法配对计算差值。');
    }
    return { compatible: reasons.length === 0, reasons, warnings, matchedWidths: [], matchedPairs };
  }

  const matchedWidths = (current?.spec?.widths_um ?? []).filter(w => baseline?.spec?.widths_um?.some(v => close(v, w)));
  if (current?.spec && baseline?.spec) {
    const a = current.spec, b = baseline.spec;
    if (a.template !== b.template || a.version !== b.version) reasons.push('模板或规范版本不同。');
    if (!close(a.wavelength_nm.start, b.wavelength_nm.start) || !close(a.wavelength_nm.stop, b.wavelength_nm.stop) || a.wavelength_nm.points !== b.wavelength_nm.points) reasons.push('波段或波长采样网格不同。');
    if (a.drive_policy !== b.drive_policy) reasons.push('驱动策略不同，不能按同一冻结条件比较。');
    if (a.metric !== b.metric || a.input_mode !== b.input_mode) reasons.push('指标定义或输入模式不同。');
    if (!close(a.width_error_nm, b.width_error_nm)) reasons.push('工艺偏差幅度不同，容差指标不直接配对。');
    if (a.execution_mode !== b.execution_mode) reasons.push('执行模式不同。');
    if (!close(a.arm_length_um, b.arm_length_um)) warnings.push('两次运行的干涉臂长度不同，差异同时包含臂长变化。');
    if ((a.source_asset_id ?? current.source_asset_id) !== (b.source_asset_id ?? baseline.source_asset_id)) warnings.push('关联源工程不同；此视图不能证明两份工程具有相同物理设置。');
    if (Object.keys(a.goals).some(key => a.goals[key as keyof Spec['goals']] !== b.goals[key as keyof Spec['goals']])) warnings.push('目标门槛已改变，目标判定需要分别阅读。');
  }
  if (current?.result && baseline?.result) {
    if (current.result.provenance !== baseline.result.provenance) reasons.push('结果来源不同，解析演示与 Lumerical 数据不作改善量比较。');
    if (current.result.validation_status !== baseline.result.validation_status) reasons.push('结果验证状态不同。');
    if (!matchedWidths.length) reasons.push('没有共同的名义宽度，无法按宽度配对。');
    for (const width of matchedWidths) {
      for (const [label, selectedRun] of [['当前', current], ['基线', baseline]] as const) {
        const integrity = candidateIntegrity(selectedRun, width);
        if (!integrity.valid) reasons.push(`${label} w=${width} μm 数据不完整或无效：${integrity.reasons.join('；')}。`);
      }
    }
  }
  return { compatible: reasons.length === 0, reasons, warnings, matchedWidths };
}

export interface SpecDifference { key: string; label: string; baseline: string; current: string; changed: boolean }
export function compareSpec(current?: Spec, baseline?: Spec): SpecDifference[] {
  if (!current || !baseline) return [];
  if (isSpecV2(current) || isSpecV2(baseline)) {
    const fmtGrid = (s: Spec) => s.wavelength_nm ? `${s.wavelength_nm.start}–${s.wavelength_nm.stop} nm / ${s.wavelength_nm.points} 点` : '无光学网格';
    const fmtSource = (s: Spec) => isSpecV2(s)
      ? (s.project_source.mode === 'uploaded_asset' ? `上传工程 ${s.project_source.asset_id}` : `构建器 ${s.project_source.builder_id}${s.project_source.stack_id ? ' · ' + s.project_source.stack_id : ''}`)
      : (s.source_asset_id || 'MZI 参数化');
    const fields: [string, string, (s: Spec) => string][] = [
      ['version', '规范版本 / 模板', s => `v${s.version} · ${s.template}`],
      ['engine', '求解引擎', s => isSpecV2(s) ? ENGINE_META[s.engine].shortLabel : 'v1 MZI'],
      ['device_pack', '器件包', s => isSpecV2(s) ? s.device_pack : 'mzi-width-sweep'],
      ['project_source', '工程来源', fmtSource],
      ['wavelength_nm', '波长 / 采样', fmtGrid],
      ['parameters', '优化参数', s => isSpecV2(s) ? s.parameters.map(p => `${p.name} (${p.unit})`).join(', ') : `widths_um (${s.widths_um.join('/')})`],
      ['candidates', '候选数量', s => isSpecV2(s) ? `${s.candidates.length} 个 (${s.candidates.map(c => c.id).join(', ')})` : `${s.widths_um.length} 个宽度`],
      ['corners', '工艺角点', s => isSpecV2(s) ? s.corners.map(c => c.id).join(', ') : `0 / ±${s.width_error_nm} nm`],
      ['solver_settings', '求解器设置', s => isSpecV2(s) && s.solver_settings ? JSON.stringify(s.solver_settings) : '默认'],
      ['goals', '性能目标', s => isSpecV2(s) ? s.goals_v2.map(g => `${g.metric} ${g.comparator === 'lte' ? '≤' : '≥'} ${g.threshold}`).join(' · ') : `ER≥${s.goals.nominal_er_db} ΔER≤${s.goals.max_delta_er_db} IL≤${s.goals.max_il_db}`],
      ['max_trials', '计划工况', s => `${s.max_trials}`],
      ['execution_mode', '执行模式', s => s.execution_mode],
      ['fidelity_tier', '保真度层级', s => s.fidelity_tier || '默认'],
    ];
    return fields.map(([key, label, format]) => ({ key, label, baseline: format(baseline), current: format(current), changed: format(baseline) !== format(current) }));
  }
  const fields: [string, string, (spec: Spec) => string][] = [
    ['template', '模板', s => s.template],
    ['wavelength_nm', '波长 / 采样', s => `${s.wavelength_nm.start}–${s.wavelength_nm.stop} nm / ${s.wavelength_nm.points} 点`],
    ['widths_um', '名义宽度', s => `${s.widths_um.join(' / ')} μm`],
    ['arm_length_um', '干涉臂长度', s => `${s.arm_length_um} μm`],
    ['width_error_nm', '单臂偏差', s => `±${s.width_error_nm} nm`],
    ['input_mode', '输入模式', s => s.input_mode],
    ['drive_policy', '驱动策略', s => s.drive_policy],
    ['metric', '指标定义', s => s.metric],
    ['goals.nominal_er_db', '名义对比度门槛', s => `≥ ${s.goals.nominal_er_db} dB`],
    ['goals.max_delta_er_db', '对比度最大变化门槛', s => `≤ ${s.goals.max_delta_er_db} dB`],
    ['goals.max_il_db', '名义 IL 门槛', s => `≤ ${s.goals.max_il_db} dB`],
    ['max_trials', '计划工况', s => `${s.max_trials}`],
    ['execution_mode', '执行模式', s => s.execution_mode],
    ['source_asset_id', '源文件 ID', s => s.source_asset_id || '未关联'],
  ];
  return fields.map(([key, label, format]) => ({ key, label, baseline: format(baseline), current: format(current), changed: format(baseline) !== format(current) }));
}

export interface MetricDifference {
  widthUm: number;
  current?: Metric;
  baseline?: Metric;
  deltas: { er_min_db: number; il_max_db: number; er_change_max_db: number } | null;
}
export function compareMetrics(current?: Run, baseline?: Run): MetricDifference[] {
  if (isSpecV2(current?.spec) || isSpecV2(baseline?.spec)) return [];
  const assessment = compareCompatibility(current, baseline);
  const widths = distinct([...(current?.result?.metrics?.map(m => specIdentity(m.width_um, current.spec?.widths_um ?? []) ?? m.width_um) ?? []), ...(baseline?.result?.metrics?.map(m => specIdentity(m.width_um, baseline.spec?.widths_um ?? []) ?? m.width_um) ?? [])]);
  return widths.map(widthUm => {
    const a = current?.result?.metrics?.find(m => contractNear(m.width_um, widthUm));
    const b = baseline?.result?.metrics?.find(m => contractNear(m.width_um, widthUm));
    const paired = assessment.compatible && assessment.matchedWidths.some(width => close(width, widthUm)) && candidateIntegrity(current, widthUm).valid && candidateIntegrity(baseline, widthUm).valid;
    const delta = a && b && paired ? { er_min_db: a.er_min_db - b.er_min_db, il_max_db: a.il_max_db - b.il_max_db, er_change_max_db: a.er_change_max_db - b.er_change_max_db } : null;
    return { widthUm, current: a, baseline: b, deltas: delta && Object.values(delta).every(finite) ? delta : null };
  });
}

export interface V2MetricDiffRow {
  candidate_id: string;
  corner_id: string;
  metric: string;
  baseline: number | null;
  current: number | null;
  delta: number | null;
}

export function compareV2Metrics(current?: Run, baseline?: Run): V2MetricDiffRow[] {
  const assessment = compareCompatibility(current, baseline);
  const rowsA = current?.result?.candidate_results ?? [];
  const rowsB = baseline?.result?.candidate_results ?? [];
  if (!rowsA.length && !rowsB.length) return [];
  const mapA = new Map(rowsA.map(r => [`${r.candidate_id}::${r.corner_id}`, r]));
  const mapB = new Map(rowsB.map(r => [`${r.candidate_id}::${r.corner_id}`, r]));
  const pairKeys = [...new Set([...mapA.keys(), ...mapB.keys()])];
  const metricKeys = [...new Set([
    ...(isSpecV2(current?.spec) ? current.spec.goals_v2.map(g => g.metric) : []),
    ...rowsA.flatMap(r => Object.keys(r.metrics_map)),
    ...rowsB.flatMap(r => Object.keys(r.metrics_map)),
  ])].slice(0, 12);
  const out: V2MetricDiffRow[] = [];
  for (const key of pairKeys) {
    const [candidate_id, corner_id] = key.split('::');
    const a = mapA.get(key);
    const b = mapB.get(key);
    for (const metric of metricKeys) {
      const va = a && finite(a.metrics_map[metric]) ? a.metrics_map[metric] : null;
      const vb = b && finite(b.metrics_map[metric]) ? b.metrics_map[metric] : null;
      out.push({
        candidate_id,
        corner_id,
        metric,
        baseline: vb,
        current: va,
        delta: assessment.compatible && va !== null && vb !== null ? va - vb : null,
      });
    }
  }
  return out;
}

export interface NumericalObservation { id: string; tone: 'neutral' | 'warning' | 'good'; title: string; detail: string; request?: string }
export function numericalObservations(run?: Run, selectedWidths: number[] = []): NumericalObservation[] {
  if (!run?.spec || !run.result || isSpecV2(run.spec)) return [];
  const spec = run.spec;
  const expectedWidths = distinct((selectedWidths.length ? selectedWidths : spec.widths_um).map(width => specIdentity(width, spec.widths_um) ?? width));
  const checked = expectedWidths.map(width => ({ width, ...candidateIntegrity(run, width) }));
  const missing = checked.filter(row => !row.valid);
  const metrics = checked.flatMap(row => row.valid && row.metric ? [row.metric] : []);
  const passed = metrics.filter(m => m.passes).length;
  const observations: NumericalObservation[] = [{ id: 'targets', tone: missing.length ? 'warning' : passed === expectedWidths.length ? 'good' : 'neutral', title: `${passed} / ${expectedWidths.length} 个选中候选满足数值门槛`, detail: `已核验 ${metrics.length} / ${expectedWidths.length}；缺失或无效 ${missing.length}；有效但未通过 ${metrics.length - passed}。只有完整三角点与一致的原始光谱进入判定。` }];
  if (missing.length) observations.push({ id: 'missing', tone: 'warning', title: `${missing.length} 个候选无法完成数值核验`, detail: missing.map(row => `w=${row.width} μm：${row.reasons.join('；')}`).join('。') });
  if (run.result.evidence_bundle) {
    const evidence = run.result.evidence_bundle;
    const titles = { supported: '物理门禁：当前证据支持数值筛选', rejected: '物理门禁：否决，不计入达标', inconclusive: '物理门禁：证据不足，待复核' } as const;
    observations.unshift({ id: 'physics-gates', tone: evidence.verdict === 'supported' ? 'neutral' : 'warning', title: titles[evidence.verdict], detail: evidence.gates.map(g => g.gate_id + '：' + g.status).join('；') + '。证据 SHA‑256：' + evidence.artifact_sha256.slice(0, 12) });
  }
  if (!metrics.length || (run.result.physics_status === 'physically_invalid' && !metrics.some(m => m.physics_ok))) return observations;
  const lowER = metrics.reduce((a, b) => a.er_min_db < b.er_min_db ? a : b);
  const highIL = metrics.reduce((a, b) => a.il_max_db > b.il_max_db ? a : b);
  const highDelta = metrics.reduce((a, b) => a.er_change_max_db > b.er_change_max_db ? a : b);
  const review = (goal: string) => `基于运行 ${run.id} 的已保存规范与结果，${goal}。保持输入模式、目标输出和名义驱动策略；请先给出下一轮参数与工况预算供我审核，不要直接执行，也不要仅凭两口对比度曲线推断模式或损耗机理。`;
  return [...observations,
    { id: 'er', tone: lowER.er_min_db < spec.goals.nominal_er_db ? 'warning' : 'neutral', title: `最低名义对比度：${lowER.er_min_db.toFixed(2)} dB`, detail: `w = ${lowER.width_um} μm；全采样波段的名义最小值，目标 ≥ ${spec.goals.nominal_er_db} dB。`, request: review(`关注 w=${lowER.width_um} μm 的名义对比度薄弱波段，提出一个有对照的局部复核方案`) },
    { id: 'variation', tone: highDelta.er_change_max_db > spec.goals.max_delta_er_db ? 'warning' : 'neutral', title: `对比度最大变化：${highDelta.er_change_max_db.toFixed(2)} dB`, detail: `w = ${highDelta.width_um} μm；±${spec.width_error_nm} nm 与名义工况在相同波长逐点比较，门槛 ≤ ${spec.goals.max_delta_er_db} dB。`, request: review(`围绕 w=${highDelta.width_um} μm 的工艺敏感性提出局部参数复核，并保留原运行作为对照`) },
    { id: 'il', tone: highIL.il_max_db > spec.goals.max_il_db ? 'warning' : 'neutral', title: `最大名义 IL：${highIL.il_max_db.toFixed(3)} dB`, detail: `w = ${highIL.width_um} μm；目标输出 P3 的名义最大插损，门槛 ≤ ${spec.goals.max_il_db} dB。`, request: review(`检查 w=${highIL.width_um} μm 的 P3 归一化功率和 IL 目标，列出仍缺少的物理证据`) },
  ];
}

export interface MatrixRow { widthUm: number; cornerNm: number; samples: number; validSamples: number; minER: number | null; maxIL: number | null; returned: boolean; status: 'valid' | 'missing' | 'invalid'; reason?: string }
export function parameterMatrix(run?: Run): MatrixRow[] {
  if (!run?.spec || isSpecV2(run.spec)) return [];
  const corners = distinct([-run.spec.width_error_nm, 0, run.spec.width_error_nm]);
  return run.spec.widths_um.flatMap(widthUm => corners.map(cornerNm => {
    const matches = run.result?.spectra?.filter(s => contractNear(s.width_um, widthUm) && contractNear(s.corner_nm, cornerNm)) ?? [];
    const spectrum = matches[0];
    const integrity = matches.length > 1 ? { valid: false, reason: '同一角点有重复光谱' } : spectrumIntegrity(spectrum, run.spec!);
    const points = spectrum?.points ?? [];
    return { widthUm, cornerNm, samples: points.length, validSamples: points.filter(validPoint).length, minER: integrity.valid ? Math.min(...points.map(p => p.er_db)) : null, maxIL: integrity.valid ? Math.max(...points.map(p => p.il_db)) : null, returned: integrity.valid, status: !spectrum ? 'missing' as const : integrity.valid ? 'valid' as const : 'invalid' as const, ...(integrity.reason ? { reason: integrity.reason } : {}) };
  }));
}

// ============================================================================
// Spec v2.0 / Result v2.0 Pure Scientific Selectors & Validators
// ============================================================================

export function availableV2Candidates(run?: Run): string[] {
  const fromSpec = isSpecV2(run?.spec) ? run.spec.candidates.map(c => c.id) : [];
  const fromResult = run?.result?.candidate_results?.map(r => r.candidate_id) ?? [];
  return [...new Set([...fromSpec, ...fromResult])];
}

export function availableV2Corners(run?: Run): string[] {
  const fromSpec = isSpecV2(run?.spec) ? run.spec.corners.map(c => c.id) : [];
  const fromResult = run?.result?.candidate_results?.map(r => r.corner_id) ?? [];
  const all = [...new Set([...fromSpec, ...fromResult])];
  return all.sort((a, b) => (a === 'nominal' ? -1 : b === 'nominal' ? 1 : a.localeCompare(b)));
}

export interface PortPair { port_in: string; port_out: string; label: string }
export function availablePortPairs(result?: Result): PortPair[] {
  if (!result?.s_matrix?.length) return [];
  const seen = new Set<string>();
  const pairs: PortPair[] = [];
  for (const sample of result.s_matrix) {
    for (const portOut of Object.keys(sample.outputs)) {
      const key = `${sample.port_in}->${portOut}`;
      if (seen.has(key)) continue;
      seen.add(key);
      pairs.push({ port_in: sample.port_in, port_out: portOut, label: `S(${portOut}, ${sample.port_in})` });
    }
  }
  return pairs.sort((a, b) => {
    const aRefl = a.port_in === a.port_out ? 1 : 0;
    const bRefl = b.port_in === b.port_out ? 1 : 0;
    return aRefl - bRefl || a.port_in.localeCompare(b.port_in) || a.port_out.localeCompare(b.port_out);
  });
}

export interface SMatrixPoint {
  wavelength_nm: number;
  real: number;
  imag: number;
  power: number;
  mag_db: number;
  phase_rad: number;
  unwrapped_phase_rad: number;
  group_delay_ps: number | null;
}

/** Extract S-parameter dB, linear power, unwrapped phase and exact adjacent-sample group delay (ps). */
export function sMatrixSeries(
  result: Result | undefined,
  candidateId: string,
  cornerId: string,
  portIn: string,
  portOut: string,
): SMatrixPoint[] {
  if (!result?.s_matrix?.length) return [];
  const raw = result.s_matrix
    .filter(s => s.candidate_id === candidateId && s.corner_id === cornerId && s.port_in === portIn && Array.isArray(s.outputs[portOut]) && s.outputs[portOut].length === 2)
    .map(s => {
      const [re, im] = s.outputs[portOut];
      return { wavelength_nm: s.wavelength_nm, real: re, imag: im };
    })
    .filter(p => finite(p.wavelength_nm) && p.wavelength_nm > 0 && finite(p.real) && finite(p.imag))
    .sort((a, b) => a.wavelength_nm - b.wavelength_nm);

  if (!raw.length) return [];
  const points: SMatrixPoint[] = [];
  let unwrapped = 0;
  for (let i = 0; i < raw.length; i++) {
    const { wavelength_nm, real, imag } = raw[i];
    const power = real * real + imag * imag;
    const mag_db = 10 * Math.log10(Math.max(power, POWER_FLOOR));
    const phase_rad = Math.atan2(imag, real);
    if (i === 0) {
      unwrapped = phase_rad;
    } else {
      const prevPhase = points[i - 1].phase_rad;
      let delta = phase_rad - prevPhase;
      while (delta > Math.PI) delta -= 2 * Math.PI;
      while (delta < -Math.PI) delta += 2 * Math.PI;
      unwrapped += delta;
    }
    points.push({ wavelength_nm, real, imag, power, mag_db, phase_rad, unwrapped_phase_rad: unwrapped, group_delay_ps: null });
  }
  if (points.length >= 2) {
    // tau_g = (lambda^2 / (2 * pi * c)) * (dphi / dlambda) using central differences on persisted samples.
    // Sign follows exp(+i*beta*L) convention used in worker S-matrices so positive propagation gives positive delay.
    for (let i = 0; i < points.length; i++) {
      const left = points[Math.max(0, i - 1)];
      const right = points[Math.min(points.length - 1, i + 1)];
      const dLambdaNm = right.wavelength_nm - left.wavelength_nm;
      if (dLambdaNm <= 1e-12) { points[i].group_delay_ps = null; continue; }
      const dPhi = right.unwrapped_phase_rad - left.unwrapped_phase_rad;
      const wl = points[i].wavelength_nm;
      // (nm^2 * 1e-18) / (2*pi*c) * (rad / (nm * 1e-9)) * 1e12 = (wl^2 / (2*pi*c*1e-3)) * (dPhi / dLambdaNm)
      const tauPs = Math.abs((wl * wl / (2 * Math.PI * C_M_S * 1e-3)) * (dPhi / dLambdaNm));
      points[i].group_delay_ps = finite(tauPs) ? tauPs : null;
    }
  }
  return points;
}

export function nearestSMatrixPoint(points: readonly SMatrixPoint[], wavelengthNm: number): SMatrixPoint | undefined {
  if (!finite(wavelengthNm)) return undefined;
  let nearest: SMatrixPoint | undefined;
  for (const point of points) {
    if (!finite(point.wavelength_nm)) continue;
    const distance = Math.abs(point.wavelength_nm - wavelengthNm);
    if (!nearest || distance < Math.abs(nearest.wavelength_nm - wavelengthNm) || (distance === Math.abs(nearest.wavelength_nm - wavelengthNm) && point.wavelength_nm < nearest.wavelength_nm)) {
      nearest = point;
    }
  }
  return nearest;
}

export function sMatrixPeakColumnPower(result?: Result): number | null {
  if (!result?.s_matrix?.length) return null;
  let peak = 0;
  for (const sample of result.s_matrix) {
    let sum = 0;
    for (const [re, im] of Object.values(sample.outputs)) {
      if (finite(re) && finite(im)) sum += re * re + im * im;
    }
    if (sum > peak) peak = sum;
  }
  return peak;
}

export interface LossBudgetSegment {
  key: string;
  label: string;
  fraction: number;
  percent: number;
  color: string;
}

const LOSS_BUDGET_META: Record<string, { label: string; color: string; order: number }> = {
  transmission_te0: { label: 'TE₀ 净透射', color: 'var(--accent, #28d6c4)', order: 0 },
  higher_order_leakage: { label: '高阶模泄漏', color: 'var(--warning, #e6c27b)', order: 1 },
  reflection: { label: '反射回波', color: '#5b9cff', order: 2 },
  radiation_loss: { label: '辐射与其余损耗', color: 'var(--danger, #efa09a)', order: 3 },
};

/** Build loss-budget stacked bar segments strictly from persisted loss_breakdown fractions. */
export function lossBudgetSegments(row?: CandidateResult): LossBudgetSegment[] {
  const breakdown = row?.loss_breakdown;
  if (!breakdown) return [];
  const fractionKeys = ['transmission_te0', 'higher_order_leakage', 'reflection', 'radiation_loss'];
  const entries = Object.entries(breakdown).filter(([k, v]) => (fractionKeys.includes(k) || (v >= 0 && v <= 1.005 && !k.includes('db'))) && finite(v) && v >= 0);
  if (!entries.length) return [];
  return entries
    .sort(([a], [b]) => (LOSS_BUDGET_META[a]?.order ?? 99) - (LOSS_BUDGET_META[b]?.order ?? 99) || a.localeCompare(b))
    .map(([key, fraction]) => ({
      key,
      label: LOSS_BUDGET_META[key]?.label ?? key,
      fraction,
      percent: fraction * 100,
      color: LOSS_BUDGET_META[key]?.color ?? '#91a0ae',
    }));
}

export interface ParetoPoint {
  candidate_id: string;
  corner_id: string;
  x: number;
  y: number;
  numeric_passes: boolean;
  physically_invalid: boolean;
  failed_gates: string[];
  pareto: boolean;
}
export interface ParetoData {
  xMetric: string;
  yMetric: string;
  xLabel: string;
  yLabel: string;
  xLowerBetter: boolean;
  yLowerBetter: boolean;
  availableMetrics: string[];
  points: ParetoPoint[];
}

const METRIC_LABELS: Record<string, { label: string; lowerBetter: boolean }> = {
  p_pi_mw: { label: 'Pπ (mW)', lowerBetter: true },
  crosstalk_pct: { label: '热串扰 (%)', lowerBetter: true },
  crosstalk_ratio: { label: '热串扰比', lowerBetter: true },
  crosstalk_max_db: { label: '串扰 (dB)', lowerBetter: true },
  max_t_heater_k: { label: '最高温度 (K)', lowerBetter: true },
  delta_t_core_k: { label: '波导温升 ΔT (K)', lowerBetter: false },
  tau_us: { label: '热时间常数 τ (μs)', lowerBetter: true },
  IL_max_db: { label: '最大插损 IL (dB)', lowerBetter: true },
  insertion_loss_db: { label: '插损 IL (dB)', lowerBetter: true },
  imbalance_max_db: { label: '分光不平衡度 (dB)', lowerBetter: true },
  ER_min_db: { label: '最小消光比 ER (dB)', lowerBetter: false },
  extinction_ratio_db: { label: '消光比 ER (dB)', lowerBetter: false },
  ER_change_max_db: { label: '最大 ΔER (dB)', lowerBetter: true },
  return_loss_min_db: { label: '最小回损 RL (dB)', lowerBetter: false },
  bandwidth_1db_nm: { label: '1 dB 带宽 (nm)', lowerBetter: false },
  bandwidth_3db_nm: { label: '3 dB 带宽 (nm)', lowerBetter: false },
  loss_db_cm: { label: '传输损耗 (dB/cm)', lowerBetter: true },
  bend_loss_db: { label: '弯曲损耗 (dB)', lowerBetter: true },
  neff: { label: '有效折射率 neff', lowerBetter: false },
  ng: { label: '群折射率 ng', lowerBetter: false },
  te_fraction: { label: 'TE 偏振纯度', lowerBetter: false },
  q_factor: { label: 'Q 因子', lowerBetter: false },
  fsr_nm: { label: '自由光谱范围 FSR (nm)', lowerBetter: false },
  group_delay_ps: { label: '群延时 (ps)', lowerBetter: true },
};

export function metricDisplayLabel(metric: string): string {
  return METRIC_LABELS[metric]?.label ?? metric;
}

function metricLowerBetter(metric: string, spec?: Spec): boolean {
  if (isSpecV2(spec)) {
    const goal = spec.goals_v2.find(g => g.metric === metric);
    if (goal) return goal.comparator === 'lte';
  }
  if (metric in METRIC_LABELS) return METRIC_LABELS[metric].lowerBetter;
  return /loss|il|imbalance|crosstalk|delta|error|p_pi|temp|max_t|tau|residual|tail/i.test(metric);
}

/** Extract Pareto scatter from persisted v2 candidate_results; invalid rows stay visible but never Pareto-optimal. */
export function paretoScatter(run?: Run, cornerId = 'nominal', xMetric?: string, yMetric?: string): ParetoData | null {
  if (!run?.result || !isResultV2(run.result) || !run.result.candidate_results.length) return null;
  const rows = run.result.candidate_results.filter(r => r.corner_id === cornerId);
  const pool = rows.length ? rows : run.result.candidate_results;
  const metricSet = new Set<string>();
  for (const row of pool) {
    for (const [k, v] of Object.entries(row.metrics_map)) {
      if (finite(v)) metricSet.add(k);
    }
  }
  const availableMetrics = [...metricSet];
  if (availableMetrics.length < 2) return null;

  const pickPair = (): [string, string] => {
    const preferredPairs: [string, string][] = [
      ['p_pi_mw', 'crosstalk_pct'],
      ['p_pi_mw', 'crosstalk_ratio'],
      ['p_pi_mw', 'max_t_heater_k'],
      ['IL_max_db', 'imbalance_max_db'],
      ['IL_max_db', 'ER_min_db'],
      ['insertion_loss_db', 'extinction_ratio_db'],
      ['IL_max_db', 'crosstalk_max_db'],
      ['IL_max_db', 'bandwidth_1db_nm'],
      ['loss_db_cm', 'bend_loss_db'],
      ['neff', 'loss_db_cm'],
    ];
    for (const [x, y] of preferredPairs) {
      if (metricSet.has(x) && metricSet.has(y)) return [x, y];
    }
    return [availableMetrics[0], availableMetrics[1]];
  };

  const [defX, defY] = pickPair();
  const xKey = xMetric && metricSet.has(xMetric) ? xMetric : defX;
  const yKey = yMetric && metricSet.has(yMetric) && yMetric !== xKey ? yMetric : (defY !== xKey ? defY : availableMetrics.find(m => m !== xKey) ?? defY);
  const xLower = metricLowerBetter(xKey, run.spec);
  const yLower = metricLowerBetter(yKey, run.spec);
  const runInvalid = run.result.physics_status === 'physically_invalid';

  const points: ParetoPoint[] = pool
    .filter(r => finite(r.metrics_map[xKey]) && finite(r.metrics_map[yKey]))
    .map(r => {
      const physically_invalid = runInvalid || r.failed_gates.length > 0;
      return {
        candidate_id: r.candidate_id,
        corner_id: r.corner_id,
        x: r.metrics_map[xKey],
        y: r.metrics_map[yKey],
        numeric_passes: r.numeric_passes,
        physically_invalid,
        failed_gates: r.failed_gates,
        pareto: false,
      };
    });

  const eligible = points.filter(p => !p.physically_invalid);
  for (const p of eligible) {
    const dominated = eligible.some(q => {
      if (q === p) return false;
      const betterOrEqX = xLower ? q.x <= p.x : q.x >= p.x;
      const betterOrEqY = yLower ? q.y <= p.y : q.y >= p.y;
      const strictlyBetter = (xLower ? q.x < p.x : q.x > p.x) || (yLower ? q.y < p.y : q.y > p.y);
      return betterOrEqX && betterOrEqY && strictlyBetter;
    });
    p.pareto = !dominated;
  }

  return {
    xMetric: xKey,
    yMetric: yKey,
    xLabel: metricDisplayLabel(xKey),
    yLabel: metricDisplayLabel(yKey),
    xLowerBetter: xLower,
    yLowerBetter: yLower,
    availableMetrics,
    points,
  };
}

export interface TwoTierDiagnosis {
  tier1: {
    status: 'pass' | 'fail' | 'needs_review';
    verdictLabel: string;
    failedGates: PhysicsGate[];
    reviewGates: PhysicsGate[];
    allGates: PhysicsGate[];
    setupIssues: string[];
    telemetry?: SolverTelemetry;
    artifactSha?: string;
    peakColumnPower: number | null;
  };
  tier2: {
    hasStructured: boolean;
    bottlenecks: string[];
    lossAttribution?: string;
    hypothesis?: string;
    recommendedAction?: AgentDiagnosis['recommended_action'];
    suggestedEngine?: EngineID;
    suggestedSettings?: SpecV2['solver_settings'];
    workerNotes: string[];
    parentRunId?: string;
  };
  followUpRequest: string;
  suggestedEngine?: EngineID;
}

export function tryParseAgentDiagnosis(raw?: string): AgentDiagnosis | null {
  if (!raw || !raw.trim().startsWith('{')) return null;
  try {
    const obj = JSON.parse(raw) as Partial<AgentDiagnosis>;
    if (typeof obj.parent_run_id === 'string' && typeof obj.simulation_valid === 'boolean' && Array.isArray(obj.setup_issues) && typeof obj.recommended_action === 'string') {
      return obj as AgentDiagnosis;
    }
  } catch { /* Non-JSON plan summary is expected for root runs. */ }
  return null;
}

export function buildTwoTierDiagnosis(run?: Run, events: readonly RunEvent[] = []): TwoTierDiagnosis | null {
  if (!run) return null;
  const result = run.result;
  const evidence = result?.evidence_bundle;
  const planEvent = [...events].reverse().find(e => e.type === 'plan_ready');
  const parsed = tryParseAgentDiagnosis(planEvent?.message);

  const allGates = evidence?.gates ?? [];
  const failedGates = allGates.filter(g => g.status === 'fail');
  const reviewGates = allGates.filter(g => g.status === 'needs_review');
  const setupIssues = [...(parsed?.setup_issues ?? [])];
  if (result?.solver_telemetry?.diverged && !setupIssues.some(s => /diverg/i.test(s))) {
    setupIssues.push('求解器遥测报告发散 (diverged=true)，先修正网格/边界/时间设置。');
  }

  const tier1Failed = result?.physics_status === 'physically_invalid' || evidence?.verdict === 'rejected' || failedGates.length > 0 || parsed?.simulation_valid === false;
  const tier1Status: 'pass' | 'fail' | 'needs_review' = tier1Failed ? 'fail' : (evidence?.verdict === 'supported' && reviewGates.length === 0 ? 'pass' : 'needs_review');
  const verdictLabel = tier1Status === 'fail'
    ? 'Tier-1 物理/数值门禁否决（不可直接采信参数优化结论）'
    : tier1Status === 'pass'
      ? 'Tier-1 基础门禁通过'
      : 'Tier-1 待人工复核（尚未独立验证物理收敛）';

  const workerNotes = result?.diagnosis ?? [];
  const bottlenecks = parsed?.bottlenecks ?? [];
  const suggestedEngine = parsed?.engine ?? (isSpecV2(run.spec) ? run.spec.engine : undefined);

  const engineName = isSpecV2(run.spec) ? ENGINE_META[run.spec.engine].shortLabel : 'MZI';
  const packName = isSpecV2(run.spec) ? run.spec.device_pack : 'mzi-width-sweep';
  const artifactsNote = result?.produced_artifacts?.length
    ? ` 可引用已产生产物：${result.produced_artifacts.map(a => `${a.role}(${a.asset_id}${a.sha256 ? ', sha256=' + a.sha256.slice(0, 12) : ''})`).join('；')}。`
    : '';
  let followUpRequest: string;
  if (tier1Failed) {
    const reasons = [...failedGates.map(g => g.gate_id), ...setupIssues].join('、') || '仿真门禁未通过';
    followUpRequest = `基于运行 ${run.id}（${engineName} / ${packName}），Tier-1 仿真有效性检查未通过（${reasons}）。请冻结器件几何，仅修正求解器设置（网格、截断、模式数或边界条件）并生成下一轮待审实验计划。`;
  } else if (parsed?.hypothesis) {
    followUpRequest = `基于运行 ${run.id}（${engineName} / ${packName}），采纳诊断动作 ${parsed.recommended_action}，围绕假设「${parsed.hypothesis}」生成下一轮受约束待审实验计划。${artifactsNote}`;
  } else if (workerNotes.length) {
    followUpRequest = `基于运行 ${run.id}（${engineName} / ${packName}），结合诊断提示（${workerNotes[0]}），在保持预算与物理边界约束下提出下一轮待审参数验证方案。${artifactsNote}`;
  } else {
    followUpRequest = `基于运行 ${run.id}（${engineName} / ${packName}）的已归档指标与物理门禁状态，提出下一轮受约束待审实验计划（不直接执行）。${artifactsNote}`;
  }

  return {
    tier1: {
      status: tier1Status,
      verdictLabel,
      failedGates,
      reviewGates,
      allGates,
      setupIssues,
      telemetry: result?.solver_telemetry,
      artifactSha: evidence?.artifact_sha256,
      peakColumnPower: sMatrixPeakColumnPower(result),
    },
    tier2: {
      hasStructured: Boolean(parsed),
      bottlenecks,
      lossAttribution: parsed?.loss_attribution,
      hypothesis: parsed?.hypothesis,
      recommendedAction: parsed?.recommended_action,
      suggestedEngine: parsed?.engine,
      suggestedSettings: parsed?.solver_settings,
      workerNotes,
      parentRunId: parsed?.parent_run_id ?? run.parent_run_id,
    },
    followUpRequest,
    suggestedEngine,
  };
}

// ============================================================================
// Spec v2.0 Draft Validation (Go ValidateSpecV2 parity for SpecReview)
// ============================================================================

export interface SpecV2ValidationResult {
  valid: boolean;
  errors: string[];
  trials: number;
  estimatedCostUnits: number | null;
}

export function validateSpecV2Draft(draft: SpecV2, original: SpecV2, budget: Budget): SpecV2ValidationResult {
  const errors: string[] = [];
  if (draft.version !== '2.0' || draft.template !== 'universal-lumerical-v2') {
    errors.push('规范版本或模板不是 universal-lumerical-v2。');
  }
  if (!VALID_ENGINES.has(draft.engine)) {
    errors.push(`不支持的求解引擎：${draft.engine}。`);
  }
  if (draft.execution_mode !== original.execution_mode) {
    errors.push('审核阶段不能更改已授权的执行模式 (execution_mode)。');
  }
  if ((draft.source_asset_id ?? '') !== (original.source_asset_id ?? '')) {
    errors.push('审核阶段不能更改已授权的源文件 (source_asset_id)。');
  }
  const src = draft.project_source;
  if (!src || (src.mode !== 'uploaded_asset' && src.mode !== 'parameterized_builder')) {
    errors.push('工程来源模式无效。');
  } else if (src.mode === 'uploaded_asset') {
    if (!validText(src.asset_id) || src.asset_id !== draft.source_asset_id || src.builder_id) {
      errors.push('上传工程模式下 project_source.asset_id 必须与 source_asset_id 一致且不含 builder_id。');
    }
  } else {
    if (!validText(src.builder_id) || src.asset_id || draft.source_asset_id) {
      errors.push('参数化构建模式下必须指定 builder_id 且不能附带上传资产。');
    }
  }

  // Wavelength grid
  const wl = draft.wavelength_nm;
  if (draft.engine !== 'heat' || wl !== undefined) {
    if (!wl || !finite(wl.start) || !finite(wl.stop) || wl.start <= 0 || wl.stop < wl.start || !Number.isInteger(wl.points) || wl.points < 1 || wl.points > 10001 || (wl.points === 1) !== (wl.start === wl.stop)) {
      errors.push('波长网格无效：起止须为正数、采样点 1–10001 整数，且单点时起止须相等。');
    }
  }

  // Parameters
  const paramMap = new Map<string, SpecV2['parameters'][number]>();
  if (!draft.parameters.length || draft.parameters.length > 16) {
    errors.push('优化参数数量须在 1–16 之间。');
  }
  for (const p of draft.parameters) {
    if (!validText(p.name) || paramMap.has(p.name)) {
      errors.push(`参数名称无效或重复：${p.name || '(空)'}。`);
      continue;
    }
    if (!validText(p.target_object) || !validText(p.property) || !validText(p.unit)) {
      errors.push(`参数 ${p.name} 缺少目标对象、属性或单位。`);
    }
    if (p.bounds !== undefined) {
      if (p.bounds.length !== 2 || !finite(p.bounds[0]) || !finite(p.bounds[1]) || p.bounds[0] > p.bounds[1]) {
        errors.push(`参数 ${p.name} 的上下界无效。`);
      }
    }
    paramMap.set(p.name, p);
  }

  // Corners
  const cornerIds = new Set<string>();
  if (!draft.corners.length || draft.corners.length > 9) {
    errors.push('工艺角点数量须在 1–9 之间。');
  }
  for (const corner of draft.corners) {
    if (!validText(corner.id) || cornerIds.has(corner.id)) {
      errors.push(`角点 ID 无效或重复：${corner.id || '(空)'}。`);
      continue;
    }
    cornerIds.add(corner.id);
    for (const [key, offset] of Object.entries(corner.offsets ?? {})) {
      if (!paramMap.has(key) || !finite(offset)) {
        errors.push(`角点 ${corner.id} 包含未知参数或无效偏差：${key}。`);
      } else if (corner.id === 'nominal' && offset !== 0) {
        errors.push('nominal 名义角点的所有参数偏差必须为 0。');
      }
    }
  }
  if (!cornerIds.has('nominal')) {
    errors.push('必须保留 nominal 名义角点。');
  }

  // Candidates & bounds check across every corner
  const candIds = new Set<string>();
  if (!draft.candidates.length || draft.candidates.length > 64) {
    errors.push('候选数量须在 1–64 之间。');
  }
  for (const cand of draft.candidates) {
    if (!validText(cand.id) || candIds.has(cand.id)) {
      errors.push(`候选 ID 无效或重复：${cand.id || '(空)'}。`);
      continue;
    }
    candIds.add(cand.id);
    if (Object.keys(cand.values).length !== paramMap.size) {
      errors.push(`候选 ${cand.id} 的参数列数量与参数表不一致。`);
    }
    for (const [name, p] of paramMap.entries()) {
      const base = cand.values[name];
      if (!finite(base)) {
        errors.push(`候选 ${cand.id} 缺少有效数值：${name}。`);
        continue;
      }
      for (const corner of draft.corners) {
        const eff = base + (corner.offsets[name] ?? 0);
        if (!finite(eff) || (p.bounds && (eff < p.bounds[0] || eff > p.bounds[1]))) {
          errors.push(`候选 ${cand.id} 在角点 ${corner.id} 下 ${name}=${eff} 超出边界 [${p.bounds?.[0]}, ${p.bounds?.[1]}]。`);
        }
      }
    }
  }

  // Trials & cost budgets
  const trials = draft.candidates.length * draft.corners.length;
  const maxAllowed = Math.min(budget.max_trials, 576);
  if (trials < 1 || trials > maxAllowed) {
    errors.push(`总工况数 ${trials}（${draft.candidates.length} 候选 × ${draft.corners.length} 角点）超出本轮预算上限 ${maxAllowed}。`);
  }
  let estimatedCostUnits: number | null = null;
  if (draft.fidelity_tier) {
    const unitCost = TIER_COSTS[draft.fidelity_tier];
    estimatedCostUnits = trials * unitCost;
    const costCap = draft.max_cost_units ?? budget.max_cost_units;
    if (costCap !== undefined && estimatedCostUnits > costCap) {
      errors.push(`预计消耗 ${estimatedCostUnits} 成本单位（${trials} × ${unitCost}），超过成本上限 ${costCap}。`);
    }
  }

  // Solver settings whitelist
  const ss = draft.solver_settings;
  if (ss) {
    if (ss.mesh_accuracy !== undefined && (!Number.isInteger(ss.mesh_accuracy) || ss.mesh_accuracy < 1 || ss.mesh_accuracy > 8)) {
      errors.push('mesh_accuracy 须为 1–8 的整数。');
    }
    if (ss.simulation_time_fs !== undefined && (!finite(ss.simulation_time_fs) || ss.simulation_time_fs <= 0)) {
      errors.push('simulation_time_fs 须大于 0。');
    }
    if (ss.auto_shutoff_min !== undefined && (!finite(ss.auto_shutoff_min) || ss.auto_shutoff_min <= 0 || ss.auto_shutoff_min > 1)) {
      errors.push('auto_shutoff_min 须在 (0, 1] 范围内。');
    }
    if (ss.num_modes !== undefined && (!Number.isInteger(ss.num_modes) || ss.num_modes < 1 || ss.num_modes > 128)) {
      errors.push('num_modes 须为 1–128 的整数。');
    }
    if (ss.boundary_condition !== undefined && ss.boundary_condition !== '' && !validText(ss.boundary_condition)) {
      errors.push('boundary_condition 须为 1–160 字符的非空文本。');
    }
  }

  // Upstream artifacts
  for (const art of draft.upstream_artifacts ?? []) {
    if (!VALID_ARTIFACT_ROLES.has(art.role) || !validText(art.asset_id) || (art.sha256 && !DIGEST_RE.test(art.sha256))) {
      errors.push(`上游产物引用无效：${art.asset_id || art.role}。`);
    }
  }

  // Goals v2
  const goalIds = new Set<string>();
  if (!draft.goals_v2.length || draft.goals_v2.length > 16) {
    errors.push('性能目标 goals_v2 数量须在 1–16 之间。');
  }
  for (const g of draft.goals_v2) {
    if (!validText(g.id) || goalIds.has(g.id)) {
      errors.push(`目标 ID 无效或重复：${g.id || '(空)'}。`);
      continue;
    }
    goalIds.add(g.id);
    if (!validText(g.metric) || (g.comparator !== 'lte' && g.comparator !== 'gte') || !finite(g.threshold)) {
      errors.push(`目标 ${g.id} 缺少有效指标、比较符或门槛数值。`);
    }
    if (g.band_nm !== undefined) {
      if (g.band_nm.length !== 2 || !finite(g.band_nm[0]) || !finite(g.band_nm[1]) || g.band_nm[0] > g.band_nm[1] || (wl && (g.band_nm[0] < wl.start || g.band_nm[1] > wl.stop))) {
        errors.push(`目标 ${g.id} 的子波段 band_nm 超出实验波长网格。`);
      }
    }
  }

  return { valid: errors.length === 0, errors, trials, estimatedCostUnits };
}
