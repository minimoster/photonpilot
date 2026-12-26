import assert from 'node:assert/strict';
import { test } from 'node:test';
import { availableCorners, availableWidths, candidateIntegrity, compareCompatibility, compareMetrics, nearestPoint, numericalObservations, pairedSpectrumDifference, parameterMatrix, spectrumIntegrity, validSpectraAtCorner, worstContrastShift } from '../src/lab-data.ts';
import type { Point, Run, Spectrum } from '../src/types.ts';

const point = (wavelength_nm: number, er_db: number, p3 = 0.8): Point => ({ wavelength_nm, er_db, p3, p4: p3 / 10 ** (er_db / 10), il_db: -10 * Math.log10(p3) });
const spectrum = (values = [10, 30, 20]): Spectrum => ({ width_um: 1.5, corner_nm: 0, points: values.map((v, i) => point(1500 + i * 50, v)) });
function run(id: string): Run {
  return {
    id, project_id: 'p', title: id, request: 'test', workflow: 'improve', runtime: 'demo', execution_mode: 'demo', status: 'completed', budget: { max_trials: 3, timeout_seconds: 60 }, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
    spec: { version: '1.0', template: 'mzi-width-sweep', wavelength_nm: { start: 1500, stop: 1600, points: 3 }, widths_um: [1.5], arm_length_um: 200, width_error_nm: 10, input_mode: 'TE0', metric: 'output_contrast', drive_policy: 'fixed_nominal', goals: { nominal_er_db: 10, max_delta_er_db: 5, max_il_db: 1 }, max_trials: 3, execution_mode: 'demo' },
    result: { provenance: 'analytic-demo', validation_status: 'demo_only', summary: 'fixture', metrics: [{ width_um: 1.5, er_min_db: 10, il_max_db: -10 * Math.log10(0.8), er_change_max_db: 3, passes: true }], spectra: [-10, 0, 10].map(corner => ({ ...spectrum([10, 30, 20].map(value => value + Math.sign(corner) * 3)), corner_nm: corner })) },
  };
}

test('nearest wavelength uses actual samples, resolves ties downward and does not sort the input', () => {
  const points = [point(1600, 20), point(1500, 10), point(1550, 30), point(NaN, 40)];
  assert.equal(nearestPoint(points, 1525)?.wavelength_nm, 1500);
  assert.equal(nearestPoint(points, 1551)?.er_db, 30);
  assert.equal(nearestPoint(points, 1900)?.wavelength_nm, 1600);
  assert.equal(points[0].wavelength_nm, 1600);
  assert.equal(nearestPoint([], 1500), undefined);
  assert.equal(nearestPoint(points, NaN), undefined);
});

test('paired spectral differences use matched wavelengths, not differences of independent minima', () => {
  const diff = pairedSpectrumDifference(spectrum([15, 22, 29]), spectrum([10, 30, 20]));
  assert.equal(diff.paired, true);
  assert.deepEqual(diff.points.map(p => p.delta), [5, -8, 9]);
  assert.equal(diff.maxAbsDelta, 9);
  assert.notEqual(diff.maxAbsDelta, 15 - 10);
});

test('unmatched grids, duplicate wavelengths, and different corners do not get fabricated deltas', () => {
  const shifted = spectrum(); shifted.points[1].wavelength_nm = 1551;
  const duplicate = spectrum(); duplicate.points[1].wavelength_nm = 1500;
  const corner = { ...spectrum(), corner_nm: 10 };
  for (const invalid of [shifted, duplicate, corner]) {
    const result = pairedSpectrumDifference(invalid, spectrum());
    assert.equal(result.paired, false);
    assert.equal(result.maxAbsDelta, null);
    assert.deepEqual(result.points, []);
  }
});

test('cross-run comparisons reject different drive policies, wavelength grids and provenance', () => {
  for (const change of ['drive', 'band', 'source', 'actual-grid']) {
    const a = run('current'), b = run('baseline');
    if (change === 'drive') b.spec!.drive_policy = 'retune_each_corner';
    if (change === 'band') b.spec!.wavelength_nm.stop = 1650;
    if (change === 'source') { b.result!.provenance = 'lumerical'; b.result!.validation_status = 'needs_review'; }
    if (change === 'actual-grid') b.result!.spectra[0].points[1].wavelength_nm = 1551;
    const result = compareCompatibility(a, b);
    assert.equal(result.compatible, false, change);
    assert(result.reasons.length > 0);
    assert.equal(compareMetrics(a, b)[0].deltas, null);
  }
});

test('aligned runs return signed current-minus-baseline metric deltas and keep changed goals visible', () => {
  const a = run('current'), b = run('baseline');
  a.result!.spectra = [-10, 0, 10].map(corner => ({ width_um: 1.5, corner_nm: corner, points: [12, 32, 22].map((value, index) => point(1500 + 50 * index, value + Math.sign(corner) * 2, 0.82)) }));
  a.result!.metrics[0] = { width_um: 1.5, er_min_db: 12, il_max_db: -10 * Math.log10(0.82), er_change_max_db: 2, passes: true };
  a.spec!.goals.nominal_er_db = 12;
  assert.equal(compareCompatibility(a, b).compatible, true);
  assert(compareCompatibility(a, b).warnings.some(w => w.includes('目标门槛')));
  const row = compareMetrics(a, b)[0];
  assert.equal(row.deltas?.er_min_db, 2);
  assert.equal(row.deltas?.er_change_max_db, -1);
  assert(Math.abs(row.deltas!.il_max_db - (-10 * Math.log10(0.82 / 0.8))) < 1e-10);
});

test('numerical diagnostics use the current spec targets and never infer a modal mechanism', () => {
  const a = run('current'); a.spec!.goals.nominal_er_db = 35; a.result!.metrics[0].passes = false;
  const observations = numericalObservations(a);
  assert.match(observations[0].title, /^0 \/ 1/);
  assert.equal(observations.find(o => o.id === 'er')?.tone, 'warning');
  assert.match(observations.find(o => o.id === 'er')!.detail, /35 dB/);
  assert(!observations.some(o => /高阶模|串模|辐射损耗/.test(o.detail)));
  assert(observations.find(o => o.request)?.request?.includes('供我审核'));
});

test('parameter matrix distinguishes missing corner data from zero-valued results', () => {
  const a = run('current'); a.result!.spectra = a.result!.spectra.filter(s => s.corner_nm !== -10);
  const rows = parameterMatrix(a);
  assert.equal(rows.length, 3);
  assert.equal(rows.find(r => r.cornerNm === 0)?.samples, 3);
  assert.equal(rows.find(r => r.cornerNm === 0)?.minER, 10);
  assert.equal(rows.find(r => r.cornerNm === -10)?.returned, false);
  assert.equal(rows.find(r => r.cornerNm === -10)?.minER, null);
});

test('tolerance deltas remain unavailable when either run is missing signed corner evidence', () => {
  for (const side of ['current', 'baseline']) {
    const a = run('current'), b = run('baseline');
    const incomplete = side === 'current' ? a : b;
    incomplete.result!.spectra = incomplete.result!.spectra.filter(s => s.corner_nm === 0);
    const assessment = compareCompatibility(a, b);
    assert.equal(assessment.compatible, false);
    assert(assessment.reasons.some(reason => reason.includes('角点')));
    assert.equal(compareMetrics(a, b)[0].deltas, null);
  }
});

test('two identically shifted raw grids still fail their saved Spec grid', () => {
  const a = run('current'), b = run('baseline');
  for (const r of [a, b]) for (const s of r.result!.spectra) for (const p of s.points) p.wavelength_nm -= 50;
  assert.equal(compareCompatibility(a, b).compatible, false);
  assert.equal(compareMetrics(a, b)[0].deltas, null);
});

test('diagnostics preserve the selected/spec denominator and explicitly count missing candidates', () => {
  const a = run('current'); a.spec!.widths_um = [1.5, 1.75]; a.spec!.max_trials = 6; a.budget.max_trials = 6;
  for (const selection of [[], [1.5, 1.75]]) {
    const observations = numericalObservations(a, selection);
    assert.match(observations[0].title, /^1 \/ 2/);
    assert.equal(observations[0].tone, 'warning');
    assert.match(observations[0].detail, /缺失或无效 1/);
  }
  a.result!.metrics[0].er_min_db = NaN;
  assert.match(numericalObservations(a)[0].title, /^0 \/ 2/);
  assert.match(numericalObservations(a)[0].detail, /缺失或无效 2/);
});

test('an invalid worst sample is not dropped to make matrix extrema look better', () => {
  const a = run('current');
  a.result!.spectra.find(s => s.corner_nm === 0)!.points[0].er_db = NaN;
  const row = parameterMatrix(a).find(r => r.cornerNm === 0)!;
  assert.equal(row.status, 'invalid');
  assert.equal(row.returned, false);
  assert.equal(row.samples, 3);
  assert.equal(row.validSamples, 2);
  assert.equal(row.minER, null);
  assert.equal(row.maxIL, null);
  assert.match(numericalObservations(a)[0].detail, /缺失或无效 1/);
  assert.equal(compareMetrics(a, run('baseline'))[0].deltas, null);
});

test('finite but inconsistent raw-power-derived metrics are treated as invalid evidence', () => {
  const a = run('current');
  a.result!.spectra[0].points[0].er_db += 4;
  assert.equal(compareCompatibility(a, run('baseline')).compatible, false);
  assert.equal(parameterMatrix(a)[0].status, 'invalid');
});

test('extra metric rows outside the common Spec widths cannot receive a delta', () => {
  const a = run('current'), b = run('baseline');
  for (const r of [a, b]) r.result!.metrics.push({ ...r.result!.metrics[0], width_um: 1.75 });
  assert.equal(compareMetrics(a, b).find(row => row.widthUm === 1.75)?.deltas, null);
});

test('backend-accepted floating point differences preserve valid data and canonical width/corner selection', () => {
  const a = run('approximate'), b = run('exact');
  const epsilon = 5e-7; // Go ValidateResult accepts absolute errors <= 1e-5.
  for (const s of a.result!.spectra) {
    s.width_um += epsilon;
    s.corner_nm += epsilon;
    for (const p of s.points) {
      p.wavelength_nm += epsilon;
      p.er_db += epsilon;
      p.il_db += epsilon;
    }
  }
  const metric = a.result!.metrics[0];
  metric.width_um += epsilon;
  metric.er_min_db += 2 * epsilon;
  metric.il_max_db += 2 * epsilon;
  metric.er_change_max_db += epsilon;

  assert.equal(candidateIntegrity(a, 1.5).valid, true);
  assert.equal(candidateIntegrity(a, 1.5).metric?.width_um, 1.5);
  assert.deepEqual(availableWidths(a), [1.5]);
  assert.deepEqual(availableCorners(a), [-10, 0, 10]);
  assert(parameterMatrix(a).every(row => row.returned));
  assert.equal(compareCompatibility(a, b).compatible, true);
  assert.equal(compareMetrics(a, b).length, 1);
  assert(compareMetrics(a, b)[0].deltas);
  assert.match(numericalObservations(a)[0].title, /^1 \/ 1/);

  const displayed = validSpectraAtCorner(a, 0);
  assert.equal(displayed.length, 1);
  assert.equal(displayed[0].width_um, 1.5);
  assert.equal(displayed[0].corner_nm, 0);
  assert.equal(displayed[0].points[0].wavelength_nm, 1500 + epsilon);
  assert.equal(a.result!.spectra[1].width_um, 1.5 + epsilon); // Canonicalizing identity must not mutate evidence.
  const metadataOnly = { ...spectrum(), width_um: 1.5 + epsilon, corner_nm: epsilon };
  assert.equal(pairedSpectrumDifference(metadataOnly, spectrum()).paired, true);
});

test('result tolerance neither merges a dense valid grid nor permits a different declared grid', () => {
  const a = run('dense'), b = run('shifted-dense');
  for (const r of [a, b]) {
    r.spec!.wavelength_nm = { start: 1500, stop: 1500.01, points: 2001 };
    r.result!.spectra = [-10, 0, 10].map(corner => ({ width_um: 1.5, corner_nm: corner, points: Array.from({ length: 2001 }, (_, index) => point(1500 + 0.01 * index / 2000, 10 + Math.sign(corner) * 3)) }));
  }
  assert.equal(candidateIntegrity(a, 1.5).valid, true);
  assert.equal(pairedSpectrumDifference(a.result!.spectra[1], a.result!.spectra[1]).paired, true);
  assert.equal(pairedSpectrumDifference(a.result!.spectra[1], a.result!.spectra[1]).points.length, 2001);

  b.spec!.wavelength_nm.start += 5e-6;
  b.spec!.wavelength_nm.stop += 5e-6;
  for (const s of b.result!.spectra) for (const p of s.points) p.wavelength_nm += 5e-6;
  assert.equal(candidateIntegrity(b, 1.5).valid, true);
  assert.equal(compareCompatibility(a, b).compatible, false);
  assert.equal(compareMetrics(a, b)[0].deltas, null);
  assert.equal(pairedSpectrumDifference(a.result!.spectra[1], b.result!.spectra[1]).paired, false);

  a.result!.spectra[1].points[1].wavelength_nm = a.result!.spectra[1].points[0].wavelength_nm;
  assert.equal(spectrumIntegrity(a.result!.spectra[1], a.spec!).valid, false);
});

test('persisted energy-conservation failure retains original curve and gate warning', () => {
  const a = run('energy-overflow');
  const result = a.result!;
  for (const s of result.spectra) s.points = s.points.map(p => point(p.wavelength_nm, p.er_db, 1.02));
  result.metrics[0] = { ...result.metrics[0], il_max_db: -10 * Math.log10(1.02), passes: false, numeric_passes: true,
    physics_ok: false, failed_gates: ['energy_conservation'] };
  result.physics_status = 'physically_invalid';
  result.evidence_bundle = { rubric_version: 'mzi-gates-v1', verdict: 'rejected', claims: [],
    artifact_sha256: '0'.repeat(64), gates: [{ gate_id: 'energy_conservation', status: 'fail', measured: 1.122, threshold: 1.001, message: 'excess power' }] };
  assert.equal(candidateIntegrity(a, 1.5).valid, true);
  const display = validSpectraAtCorner(a, 0);
  assert.equal(display.length, 1);
  assert.equal(display[0].points[0].p3, 1.02);
  const warning = numericalObservations(a).find(o => o.id === 'physics-gates');
  assert.equal(warning?.tone, 'warning');
  assert.match(warning!.detail, /energy_conservation：fail/);
  assert.equal(candidateIntegrity(a, 1.5).metric?.passes, false);
  const invalid = result.spectra.find(s=>s.corner_nm===0)!;
  invalid.points[0] = point(1500, 10, 1e6+1);
  assert.equal(spectrumIntegrity(invalid, a.spec!).valid, false);
});

test('worst contrast locates signed same-wavelength changes, never independent extrema', () => {
  const current = run('shift');
  current.result!.spectra[0].points[1] = point(1550, 23);
  current.result!.metrics[0].er_change_max_db = 7;
  current.result!.metrics[0].passes = false;
  const expected = { width: 1.5, corner: -10, wavelength: 1550, nominal: 30, delta: -7 };
  assert.deepEqual(worstContrastShift(current), expected);
  assert.deepEqual(worstContrastShift(current, [1.5]), expected);
  assert.equal(worstContrastShift(current, [2]), undefined);
  current.result!.spectra[0].points[1] = point(1550, 37);
  assert.deepEqual(worstContrastShift(current), { ...expected, delta: 7 });
});

test('jump to worst shift rejects mismatched, corrupt or incomplete evidence', () => {
  for (const defect of ['shift', 'gap', 'conflict', 'duplicate']) {
    const current = run(defect);
    const spectrum = current.result!.spectra[0];
    if (defect === 'shift') spectrum.points[1].wavelength_nm += 5e-6;
    if (defect === 'gap') spectrum.points.pop();
    if (defect === 'conflict') current.result!.metrics[0].er_change_max_db = 0;
    if (defect === 'duplicate') current.result!.spectra.push(spectrum);
    assert.equal(candidateIntegrity(current, 1.5).valid, false, defect);
    assert.equal(worstContrastShift(current), undefined, defect);
  }
  assert.equal(worstContrastShift(undefined), undefined);
});
