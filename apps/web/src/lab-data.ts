import type { Metric, Point, Run, Spec, Spectrum } from './types';

export type SpectrumField = 'er_db' | 'il_db' | 'p3' | 'p4';
export type PlotMetric = 'er' | 'il' | 'power';
export const spectrumColors = ['#31d7cc', '#5b9cff', '#eeb75b', '#be85f5', '#ed829e', '#90c973', '#5cc5e5', '#db9670', '#8f99ef', '#c3c66b', '#64bba3', '#ce8fce'].map((color, index) => `var(--curve-${index + 1}, ${color})`);

const finite = (value: number) => Number.isFinite(value);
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
  const expected = run?.spec?.widths_um ?? [];
  return distinct([...expected, ...(run?.result?.spectra.map(s => specIdentity(s.width_um, expected) ?? s.width_um) ?? []), ...(run?.result?.metrics.map(m => specIdentity(m.width_um, expected) ?? m.width_um) ?? [])]);
}

export function availableCorners(run?: Run): number[] {
  const expected = run?.spec ? [-run.spec.width_error_nm, 0, run.spec.width_error_nm] : [];
  return distinct(run?.result?.spectra.map(s => specIdentity(s.corner_nm, expected) ?? s.corner_nm) ?? []);
}

export function spectrumAt(run: Run | undefined, widthUm: number, cornerNm: number): Spectrum | undefined {
  return run?.result?.spectra.find(s => contractNear(s.width_um, widthUm) && contractNear(s.corner_nm, cornerNm));
}

export function finitePoints(spectrum: Spectrum): Point[] {
  return spectrum.points.filter(p => finite(p.wavelength_nm) && finite(p.er_db) && finite(p.il_db) && finite(p.p3) && finite(p.p4)).slice().sort((a, b) => a.wavelength_nm - b.wavelength_nm);
}

function validPoint(point: Point): boolean {
  return [point.wavelength_nm, point.p3, point.p4, point.er_db, point.il_db].every(finite)
    && point.p3 >= 1e-300 && point.p4 >= 1e-300 && point.p3 <= 1.00001 && point.p4 <= 1.00001 && point.p3 + point.p4 <= 1.001
    && contractNear(point.er_db, 10 * Math.log10(point.p3 / point.p4)) && contractNear(point.il_db, -10 * Math.log10(point.p3));
}

export interface SpectrumIntegrity { valid: boolean; reason?: string }
/** Check every expected sample; silently dropping an invalid extreme would improve the result. */
export function spectrumIntegrity(spectrum: Spectrum | undefined, spec: Spec): SpectrumIntegrity {
  if (!spectrum) return { valid: false, reason: '缺少该工艺角点的原始光谱' };
  const grid = spec.wavelength_nm;
  if (![grid.start, grid.stop, grid.points].every(finite) || grid.stop <= grid.start || !Number.isInteger(grid.points) || grid.points < 2) return { valid: false, reason: '实验规范中的波长网格无效' };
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
  if (!run?.spec || !run.result) return [];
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
  if (!run?.spec || !run.result) return { valid: false, reasons: ['缺少实验规范或结果'] };
  const spec = run.spec;
  const canonicalWidth = specIdentity(widthUm, spec.widths_um);
  if (canonicalWidth === undefined) return { valid: false, reasons: ['该宽度不唯一地对应已保存的实验规范'] };
  const metrics = run.result.metrics.filter(m => contractNear(m.width_um, canonicalWidth));
  const metric = metrics.length === 1 ? metrics[0] : undefined;
  if (!metric) reasons.push(metrics.length ? '候选指标重复' : '缺少候选指标');
  else if (![metric.er_min_db, metric.il_max_db, metric.er_change_max_db].every(finite)) reasons.push('候选指标包含无效数值');
  const expectedCorners = [-spec.width_error_nm, 0, spec.width_error_nm];
  const group = run.result.spectra.filter(s => contractNear(s.width_um, canonicalWidth));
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
    if (!contractNear(metric.er_min_db, erMin) || !contractNear(metric.il_max_db, ilMax) || !contractNear(metric.er_change_max_db, delta) || metric.passes !== passes) reasons.push('汇总指标与完整三角点原始光谱或目标判定不一致');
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
}

/** Compatibility here means aligned numerical definitions, not physical validation. */
export function compareCompatibility(current?: Run, baseline?: Run): ComparisonAssessment {
  const reasons: string[] = [], warnings: string[] = [];
  const matchedWidths = (current?.spec?.widths_um ?? []).filter(w => baseline?.spec?.widths_um.some(v => close(v, w)));
  if (!current?.spec || !baseline?.spec) reasons.push('至少一项运行没有已保存的实验规范。');
  if (!current?.result || !baseline?.result) reasons.push('至少一项运行没有返回结果。');
  if (current?.id && current.id === baseline?.id) reasons.push('选中了同一项运行，请选择另一项基线。');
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
  const assessment = compareCompatibility(current, baseline);
  const widths = distinct([...(current?.result?.metrics.map(m => specIdentity(m.width_um, current.spec?.widths_um ?? []) ?? m.width_um) ?? []), ...(baseline?.result?.metrics.map(m => specIdentity(m.width_um, baseline.spec?.widths_um ?? []) ?? m.width_um) ?? [])]);
  return widths.map(widthUm => {
    const a = current?.result?.metrics.find(m => contractNear(m.width_um, widthUm));
    const b = baseline?.result?.metrics.find(m => contractNear(m.width_um, widthUm));
    const paired = assessment.compatible && assessment.matchedWidths.some(width => close(width, widthUm)) && candidateIntegrity(current, widthUm).valid && candidateIntegrity(baseline, widthUm).valid;
    const delta = a && b && paired ? { er_min_db: a.er_min_db - b.er_min_db, il_max_db: a.il_max_db - b.il_max_db, er_change_max_db: a.er_change_max_db - b.er_change_max_db } : null;
    return { widthUm, current: a, baseline: b, deltas: delta && Object.values(delta).every(finite) ? delta : null };
  });
}

export interface NumericalObservation { id: string; tone: 'neutral' | 'warning' | 'good'; title: string; detail: string; request?: string }
export function numericalObservations(run?: Run, selectedWidths: number[] = []): NumericalObservation[] {
  if (!run?.spec || !run.result) return [];
  const spec = run.spec;
  const expectedWidths = distinct((selectedWidths.length ? selectedWidths : spec.widths_um).map(width => specIdentity(width, spec.widths_um) ?? width));
  const checked = expectedWidths.map(width => ({ width, ...candidateIntegrity(run, width) }));
  const missing = checked.filter(row => !row.valid);
  const metrics = checked.flatMap(row => row.valid && row.metric ? [row.metric] : []);
  const passed = metrics.filter(m => m.passes).length;
  const observations: NumericalObservation[] = [{ id: 'targets', tone: missing.length ? 'warning' : passed === expectedWidths.length ? 'good' : 'neutral', title: `${passed} / ${expectedWidths.length} 个选中候选满足数值门槛`, detail: `已核验 ${metrics.length} / ${expectedWidths.length}；缺失或无效 ${missing.length}；有效但未通过 ${metrics.length - passed}。只有完整三角点与一致的原始光谱进入判定。` }];
  if (missing.length) observations.push({ id: 'missing', tone: 'warning', title: `${missing.length} 个候选无法完成数值核验`, detail: missing.map(row => `w=${row.width} μm：${row.reasons.join('；')}`).join('。') });
  if (!metrics.length) return observations;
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
  if (!run?.spec) return [];
  const corners = distinct([-run.spec.width_error_nm, 0, run.spec.width_error_nm]);
  return run.spec.widths_um.flatMap(widthUm => corners.map(cornerNm => {
    const matches = run.result?.spectra.filter(s => contractNear(s.width_um, widthUm) && contractNear(s.corner_nm, cornerNm)) ?? [];
    const spectrum = matches[0];
    const integrity = matches.length > 1 ? { valid: false, reason: '同一角点有重复光谱' } : spectrumIntegrity(spectrum, run.spec!);
    const points = spectrum?.points ?? [];
    return { widthUm, cornerNm, samples: points.length, validSamples: points.filter(validPoint).length, minER: integrity.valid ? Math.min(...points.map(p => p.er_db)) : null, maxIL: integrity.valid ? Math.max(...points.map(p => p.il_db)) : null, returned: integrity.valid, status: !spectrum ? 'missing' as const : integrity.valid ? 'valid' as const : 'invalid' as const, ...(integrity.reason ? { reason: integrity.reason } : {}) };
  }));
}
