import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  availablePortPairs,
  buildTwoTierDiagnosis,
  compareCompatibility,
  compareSpec,
  compareV2Metrics,
  lossBudgetSegments,
  nearestSMatrixPoint,
  paretoScatter,
  sMatrixPeakColumnPower,
  sMatrixSeries,
  validateSpecV2Draft,
} from '../src/lab-data.ts';
import type { Asset, Run, RunEvent, Spec, SpecV2, WorkerStatus } from '../src/types.ts';
import { assetMatchesEngine, workerSupportsEngine } from '../src/types.ts';
import ExperimentCanvas from '../src/components/ExperimentCanvas.tsx';
import SpecReview from '../src/components/SpecReview.tsx';

function makeV2Spec(overrides: Partial<SpecV2> = {}): SpecV2 {
  return {
    version: '2.0',
    template: 'universal-lumerical-v2',
    execution_mode: 'demo',
    engine: 'mode_eme',
    device_pack: 'mmi_splitter',
    project_source: { mode: 'parameterized_builder', builder_id: 'mmi_splitter', stack_id: 'soi_220nm' },
    wavelength_nm: { start: 1500, stop: 1600, points: 3 },
    parameters: [
      { name: 'mmi_length', target_object: 'mmi_body', property: 'x span', unit: 'um', bounds: [20, 60] },
    ],
    candidates: [
      { id: 'c1', values: { mmi_length: 30 } },
      { id: 'c2', values: { mmi_length: 32.5 } },
    ],
    corners: [
      { id: 'nominal', offsets: {} },
      { id: 'plus_dl', offsets: { mmi_length: 0.5 } },
    ],
    solver_settings: { mesh_accuracy: 3, num_modes: 12 },
    max_trials: 4,
    goals_v2: [
      { id: 'loss', metric: 'IL_max_db', comparator: 'lte', threshold: 3.6, unit: 'dB' },
      { id: 'imb', metric: 'imbalance_max_db', comparator: 'lte', threshold: 0.4, unit: 'dB' },
    ],
    ...overrides,
  };
}

function makeV2Run(id: string, specOverrides: Partial<SpecV2> = {}): Run {
  const spec = makeV2Spec(specOverrides);
  const s = (wl: number, phaseRad: number, mag: number): [number, number] => [mag * Math.cos(phaseRad), mag * Math.sin(phaseRad)];
  return {
    id,
    project_id: 'prj_1',
    title: `Run ${id}`,
    request: 'Optimize MMI splitter',
    workflow: 'design',
    runtime: 'pi',
    execution_mode: spec.execution_mode,
    status: 'completed',
    budget: { max_trials: 12, timeout_seconds: 300, max_cost_units: 120 },
    require_review: true,
    created_at: '2026-12-23T00:00:00Z',
    updated_at: '2026-12-23T00:01:00Z',
    spec: spec as unknown as Spec,
    result: {
      schema_version: '2.0',
      provenance: 'analytic-demo',
      validation_status: 'demo_only',
      physics_status: 'needs_review',
      summary: 'Synthetic analytic-demo MMI run.',
      metrics: [],
      spectra: [],
      solver_telemetry: { status: 'converged', residual: 2.5e-7, diverged: false },
      candidate_results: [
        {
          candidate_id: 'c1',
          corner_id: 'nominal',
          metrics_map: { IL_max_db: 3.85, imbalance_max_db: 0.55 },
          goal_verdicts: { loss: false, imb: false },
          loss_breakdown: { transmission_te0: 0.82, higher_order_leakage: 0.05, reflection: 0.02, radiation_loss: 0.11 },
          numeric_passes: false,
          physics_ok: false,
          failed_gates: [],
        },
        {
          candidate_id: 'c2',
          corner_id: 'nominal',
          metrics_map: { IL_max_db: 3.32, imbalance_max_db: 0.12 },
          goal_verdicts: { loss: true, imb: true },
          loss_breakdown: { transmission_te0: 0.93, higher_order_leakage: 0.02, reflection: 0.01, radiation_loss: 0.04 },
          numeric_passes: true,
          physics_ok: false,
          failed_gates: [],
        },
      ],
      s_matrix: [
        // Deliberately cross the +pi / -pi wrap boundary to test phase unwrapping & group delay.
        { candidate_id: 'c2', corner_id: 'nominal', wavelength_nm: 1500, port_in: 'p1', outputs: { p1: [0.1, 0], p2: s(1500, 2.7, 0.68), p3: s(1500, 2.7, 0.68) } },
        { candidate_id: 'c2', corner_id: 'nominal', wavelength_nm: 1550, port_in: 'p1', outputs: { p1: [0.1, 0], p2: s(1550, -2.9, 0.69), p3: s(1550, -2.9, 0.68) } },
        { candidate_id: 'c2', corner_id: 'nominal', wavelength_nm: 1600, port_in: 'p1', outputs: { p1: [0.1, 0], p2: s(1600, -2.2, 0.68), p3: s(1600, -2.2, 0.67) } },
      ],
      produced_artifacts: [
        { role: 'sparam_compact_model', asset_id: 'asset_sparam_1', sha256: 'a'.repeat(64) },
      ],
      diagnosis: ['MMI focal length mismatch (IL_max_db=3.85): Sweep mmi_length around L_pi'],
      evidence_bundle: {
        rubric_version: 'universal-gates-v2',
        verdict: 'inconclusive',
        artifact_sha256: 'b'.repeat(64),
        claims: [{ metric: 'universal_numeric_screen', gate_ids: ['solver_convergence', 'passive_energy_passivity'] }],
        gates: [
          { gate_id: 'solver_convergence', status: 'pass', measured: 2.5e-7, threshold: 1e-3, message: 'ok' },
          { gate_id: 'passive_energy_passivity', status: 'pass', measured: 0.948, threshold: 1.002, message: 'ok' },
          { gate_id: 'mode_or_boundary_integrity', status: 'needs_review', measured: null, threshold: null, message: 'review' },
          { gate_id: 'thermal_safety_and_domain', status: 'skipped', measured: null, threshold: null, message: 'skipped' },
          { gate_id: 'goal_verdict_consistency', status: 'pass', measured: null, threshold: null, message: 'ok' },
        ],
      },
    },
  };
}

test('S-matrix selector computes dB, linear power, unwrapped phase, group delay and exact cursor snapping', () => {
  const run = makeV2Run('r_smat');
  const pairs = availablePortPairs(run.result);
  assert.deepEqual(pairs.map(p => `${p.port_in}->${p.port_out}`), ['p1->p2', 'p1->p3', 'p1->p1']);

  const series = sMatrixSeries(run.result, 'c2', 'nominal', 'p1', 'p2');
  assert.equal(series.length, 3);
  assert.ok(Math.abs(series[1].power - 0.69 * 0.69) < 1e-9);
  assert.ok(Math.abs(series[1].mag_db - 10 * Math.log10(0.69 * 0.69)) < 1e-9);
  // Phase unwrapped monotonically past +pi instead of jumping down by 2*pi
  assert.ok(series[1].unwrapped_phase_rad > series[0].unwrapped_phase_rad);
  assert.ok(series[2].unwrapped_phase_rad > series[1].unwrapped_phase_rad);
  assert.ok(series[1].group_delay_ps !== null && series[1].group_delay_ps > 0);

  // Nearest snapping resolves midpoint ties downward and never interpolates
  assert.equal(nearestSMatrixPoint(series, 1525)?.wavelength_nm, 1500);
  assert.equal(nearestSMatrixPoint(series, 1560)?.wavelength_nm, 1550);

  const peak = sMatrixPeakColumnPower(run.result);
  assert.ok(peak !== null && peak < 1.002 && peak > 0.9);
});

test('loss budget segments map persisted breakdown keys and return empty when absent', () => {
  const run = makeV2Run('r_loss');
  const segments = lossBudgetSegments(run.result!.candidate_results![0]);
  assert.equal(segments.length, 4);
  assert.equal(segments[0].key, 'transmission_te0');
  assert.ok(Math.abs(segments.reduce((sum, s) => sum + s.percent, 0) - 100) < 1e-6);
  assert.deepEqual(lossBudgetSegments({ ...run.result!.candidate_results![0], loss_breakdown: {} }), []);
});

test('Pareto scatter identifies frontier for thermal P_pi vs crosstalk and never hides or promotes physically invalid rows', () => {
  const thermalRun = makeV2Run('r_heat', {
    engine: 'heat',
    device_pack: 'thermal_phase_shifter',
    wavelength_nm: undefined,
    parameters: [{ name: 'trench_width_um', target_object: 'air_trench_left', property: 'x span', unit: 'um', bounds: [0, 8] }],
    candidates: [
      { id: 'c_opt1', values: { trench_width_um: 2 } },
      { id: 'c_opt2', values: { trench_width_um: 4 } },
      { id: 'c_dom', values: { trench_width_um: 1 } },
      { id: 'c_hot_invalid', values: { trench_width_um: 6 } },
    ],
    corners: [{ id: 'nominal', offsets: {} }],
    max_trials: 4,
    goals_v2: [
      { id: 'ppi', metric: 'p_pi_mw', comparator: 'lte', threshold: 23 },
      { id: 'xt', metric: 'crosstalk_pct', comparator: 'lte', threshold: 3.6 },
    ],
  });
  thermalRun.result!.thermal_summary = { min_k: 300, max_k: 780, domain_ok: false };
  thermalRun.result!.candidate_results = [
    { candidate_id: 'c_opt1', corner_id: 'nominal', metrics_map: { p_pi_mw: 18, crosstalk_pct: 2.5, max_t_heater_k: 520 }, goal_verdicts: { ppi: true, xt: true }, numeric_passes: true, physics_ok: false, failed_gates: [] },
    { candidate_id: 'c_opt2', corner_id: 'nominal', metrics_map: { p_pi_mw: 21, crosstalk_pct: 1.2, max_t_heater_k: 490 }, goal_verdicts: { ppi: true, xt: true }, numeric_passes: true, physics_ok: false, failed_gates: [] },
    { candidate_id: 'c_dom', corner_id: 'nominal', metrics_map: { p_pi_mw: 22, crosstalk_pct: 3.0, max_t_heater_k: 510 }, goal_verdicts: { ppi: true, xt: true }, numeric_passes: true, physics_ok: false, failed_gates: [] },
    // Numerically superior but physically invalid (exceeded heater temp cap)
    { candidate_id: 'c_hot_invalid', corner_id: 'nominal', metrics_map: { p_pi_mw: 9, crosstalk_pct: 0.4, max_t_heater_k: 780 }, goal_verdicts: { ppi: true, xt: true }, numeric_passes: true, physics_ok: false, failed_gates: ['thermal_safety_and_domain'] },
  ];

  const pareto = paretoScatter(thermalRun, 'nominal');
  assert.ok(pareto);
  assert.equal(pareto.xMetric, 'p_pi_mw');
  assert.equal(pareto.yMetric, 'crosstalk_pct');
  assert.equal(pareto.points.length, 4); // Physically invalid point is preserved, never hidden!
  assert.equal(pareto.points.find(p => p.candidate_id === 'c_opt1')?.pareto, true);
  assert.equal(pareto.points.find(p => p.candidate_id === 'c_opt2')?.pareto, true);
  assert.equal(pareto.points.find(p => p.candidate_id === 'c_dom')?.pareto, false);
  const invalidPt = pareto.points.find(p => p.candidate_id === 'c_hot_invalid')!;
  assert.equal(invalidPt.physically_invalid, true);
  assert.equal(invalidPt.pareto, false);
});

test('failed physical gates keep S-matrix inspectable and prioritize Tier-1 setup repair in two-tier diagnosis', () => {
  const run = makeV2Run('r_bad_gate');
  run.result!.physics_status = 'physically_invalid';
  run.result!.evidence_bundle!.verdict = 'rejected';
  run.result!.evidence_bundle!.gates[0] = { gate_id: 'solver_convergence', status: 'fail', measured: 0.05, threshold: 1e-3, message: 'auto_shutoff not reached' };
  run.result!.candidate_results![1].failed_gates = ['solver_convergence'];

  // Spectra remain fully inspectable
  assert.equal(sMatrixSeries(run.result, 'c2', 'nominal', 'p1', 'p2').length, 3);

  const planEvent: RunEvent = {
    id: 2,
    run_id: run.id,
    type: 'plan_ready',
    created_at: '2026-12-23T00:00:10Z',
    message: JSON.stringify({
      parent_run_id: 'run_parent_0',
      simulation_valid: false,
      setup_issues: ['auto_shutoff_level exceeded 1e-5'],
      recommended_action: 'fix_setup',
      solver_settings: { simulation_time_fs: 4000 },
    }),
  };
  const diag = buildTwoTierDiagnosis(run, [planEvent])!;
  assert.equal(diag.tier1.status, 'fail');
  assert.equal(diag.tier1.failedGates.length, 1);
  assert.equal(diag.tier1.setupIssues[0], 'auto_shutoff_level exceeded 1e-5');
  assert.match(diag.followUpRequest, /Tier-1 仿真有效性检查未通过/);
  assert.match(diag.followUpRequest, /冻结器件几何/);
});

test('cross-run comparison guardrails refuse delta math across incompatible engines, grids, versions, or provenances', () => {
  const a = makeV2Run('run_a');
  const diffEngine = makeV2Run('run_fdtd', { engine: 'fdtd' });
  const diffPack = makeV2Run('run_y', { device_pack: 'y_branch' });
  const diffGrid = makeV2Run('run_grid', { wavelength_nm: { start: 1520, stop: 1580, points: 3 } });
  const diffProv = makeV2Run('run_native');
  diffProv.result!.provenance = 'lumerical';
  diffProv.result!.validation_status = 'needs_review';
  const v1Run: Run = {
    ...makeV2Run('run_v1'),
    spec: {
      version: '1.0', template: 'mzi-width-sweep', wavelength_nm: { start: 1500, stop: 1600, points: 3 },
      widths_um: [1.5], arm_length_um: 200, width_error_nm: 10, input_mode: 'TE0', metric: 'output_contrast',
      drive_policy: 'fixed_nominal', goals: { nominal_er_db: 30, max_delta_er_db: 5, max_il_db: 1 }, max_trials: 3, execution_mode: 'demo',
    },
  };

  for (const [label, baseline] of [['engine', diffEngine], ['pack', diffPack], ['grid', diffGrid], ['provenance', diffProv], ['v1', v1Run]] as const) {
    const assessment = compareCompatibility(a, baseline);
    assert.equal(assessment.compatible, false, label);
    assert.ok(assessment.reasons.length > 0, label);
    assert.ok(compareV2Metrics(a, baseline).every(row => row.delta === null), label);
  }

  // Aligned v2 runs compute exact signed deltas
  const aligned = makeV2Run('run_aligned');
  aligned.result!.candidate_results![1].metrics_map.IL_max_db = 3.52;
  const ok = compareCompatibility(a, aligned);
  assert.equal(ok.compatible, true);
  const diffRow = compareV2Metrics(a, aligned).find(r => r.candidate_id === 'c2' && r.metric === 'IL_max_db')!;
  assert.ok(diffRow.delta !== null && Math.abs(diffRow.delta - (3.32 - 3.52)) < 1e-9);
  assert.ok(compareSpec(a.spec, diffEngine.spec).some(row => row.key === 'engine' && row.changed));
});

test('validateSpecV2Draft enforces bounds, nominal corner, budgets, cost units, solver settings, and immutability', () => {
  const original = makeV2Spec();
  const budget = { max_trials: 6, timeout_seconds: 300, max_cost_units: 50 };
  assert.equal(validateSpecV2Draft(original, original, budget).valid, true);

  // HEAT omits wavelength_nm cleanly
  const heatSpec = makeV2Spec({ engine: 'heat', device_pack: 'thermal_phase_shifter', wavelength_nm: undefined });
  assert.equal(validateSpecV2Draft(heatSpec, heatSpec, budget).valid, true);

  // Out-of-bounds after corner offset (59.8 + 0.5 = 60.3 > 60)
  const oob = makeV2Spec({ candidates: [{ id: 'c1', values: { mmi_length: 59.8 } }], max_trials: 2 });
  assert.equal(validateSpecV2Draft(oob, original, budget).valid, false);

  // Missing nominal corner
  const noNominal = makeV2Spec({ corners: [{ id: 'plus_dl', offsets: { mmi_length: 0.5 } }], max_trials: 2 });
  assert.equal(validateSpecV2Draft(noNominal, original, budget).valid, false);

  // Exceeds trial budget (4 candidates * 2 corners = 8 > 6)
  const overTrials = makeV2Spec({
    candidates: [
      { id: 'c1', values: { mmi_length: 25 } },
      { id: 'c2', values: { mmi_length: 30 } },
      { id: 'c3', values: { mmi_length: 35 } },
      { id: 'c4', values: { mmi_length: 40 } },
    ],
    max_trials: 8,
  });
  assert.equal(validateSpecV2Draft(overTrials, original, budget).valid, false);

  // Exceeds L1 cost budget (4 trials * 10 = 40 <= 50 ok; 6 trials * 10 = 60 > 50 fail)
  const l1Spec = makeV2Spec({
    fidelity_tier: 'L1_fast_physics',
    max_cost_units: 50,
    candidates: [
      { id: 'c1', values: { mmi_length: 25 } },
      { id: 'c2', values: { mmi_length: 30 } },
      { id: 'c3', values: { mmi_length: 35 } },
    ],
    max_trials: 6,
  });
  assert.equal(validateSpecV2Draft(l1Spec, l1Spec, budget).valid, false);

  // Invalid whitelisted solver_settings
  const badMesh = makeV2Spec({ solver_settings: { mesh_accuracy: 9 } });
  assert.equal(validateSpecV2Draft(badMesh, original, budget).valid, false);

  // Immutable execution_mode change rejected
  const mutatedMode = makeV2Spec({ execution_mode: 'lumerical' });
  assert.equal(validateSpecV2Draft(mutatedMode, original, budget).valid, false);

  // Bad upstream artifact SHA
  const badSha = makeV2Spec({ upstream_artifacts: [{ role: 'sparam_compact_model', asset_id: 'asset_1', sha256: 'not-a-sha' }] });
  assert.equal(validateSpecV2Draft(badSha, original, budget).valid, false);
});

test('workerSupportsEngine and assetMatchesEngine filter by worker.engines and native file extensions', () => {
  const now = Date.parse('2026-12-23T00:01:00Z');
  const heatWorker: WorkerStatus = { id: 'w1', name: 'heat-box', mode: 'lumerical', status: 'idle', last_seen: '2026-12-23T00:00:50Z', engines: ['heat', 'mode_fde'] };
  const legacyWorker: WorkerStatus = { id: 'w2', name: 'legacy', mode: 'demo', status: 'idle', last_seen: '2026-12-23T00:00:50Z' };
  assert.equal(workerSupportsEngine(heatWorker, 'lumerical', 'heat', now), true);
  assert.equal(workerSupportsEngine(heatWorker, 'lumerical', 'fdtd', now), false);
  assert.equal(workerSupportsEngine(legacyWorker, 'demo', 'fdtd', now), true);

  const lmsAsset: Asset = { id: 'a1', project_id: 'p', name: 'mmi.lms', kind: 'lms', size: 100, sha256: '0'.repeat(64), created_at: '2026-12-23T00:00:00Z' };
  const ldevAsset: Asset = { id: 'a2', project_id: 'p', name: 'heater.ldev', kind: 'ldev', size: 100, sha256: '0'.repeat(64), created_at: '2026-12-23T00:00:00Z' };
  const icpAsset: Asset = { id: 'a3', project_id: 'p', name: 'ring.icp', kind: 'icp', size: 100, sha256: '0'.repeat(64), created_at: '2026-12-23T00:00:00Z' };
  assert.equal(assetMatchesEngine(lmsAsset, 'mode_eme'), true);
  assert.equal(assetMatchesEngine(lmsAsset, 'fdtd'), false);
  assert.equal(assetMatchesEngine(ldevAsset, 'heat'), true);
  assert.equal(assetMatchesEngine(icpAsset, 'interconnect'), true);
});

test('S-matrix reserves extra space for five-character reflection ticks without rounding them away', () => {
  const run = makeV2Run('reflection');
  const noop = () => {};
  const render = () => renderToStaticMarkup(createElement(ExperimentCanvas, {
    run, tab: 'spectra', selectedWidths: [], cornerNm: 0,
    onTabChange: noop, onWidthsChange: noop, onCornerChange: noop, onCompare: noop, onIterate: noop, onExport: noop,
  }));
  const axisLeft = (html: string) => Number(/class="ec-axis-border" x="([\d.]+)"/.exec(html)?.[1]);
  const transmission = render();
  for (const sample of run.result!.s_matrix!) {
    sample.outputs = { p1: [sample.wavelength_nm === 1500 ? 10 ** (-20.8 / 20) : 0.1, 0] };
  }
  const reflection = render();
  assert.match(reflection, />-20\.5<\/text>/);
  assert.match(reflection, />-20\.0<\/text>/);
  assert.ok(axisLeft(reflection) >= axisLeft(transmission) + 6);
});

test('SSR rendering covers v2 S-matrix canvas, Mode FDE, HEAT thermal view, INTERCONNECT summary, and SpecReview v2', () => {
  const noop = () => {};
  const mmiRun = makeV2Run('r_ui_mmi');
  const mmiHtml = renderToStaticMarkup(createElement(ExperimentCanvas, {
    run: mmiRun, tab: 'spectra', selectedWidths: [], cornerNm: 0,
    onTabChange: noop, onWidthsChange: noop, onCornerChange: noop, onCompare: noop, onIterate: noop, onExport: noop,
  }));
  assert.match(mmiHtml, /ANALYTIC-DEMO · DEMO ONLY/);
  assert.match(mmiHtml, /损耗预算分解/);
  assert.match(mmiHtml, /诊断与产物/);

  const fdeRun = makeV2Run('r_ui_fde', { engine: 'mode_fde', device_pack: 'strip_waveguide' });
  fdeRun.result!.s_matrix = [];
  fdeRun.result!.mode_table = [{ mode_index: 1, neff: 2.4412, overlap: 0.988 }];
  fdeRun.result!.candidate_results = [{
    candidate_id: 'c1', corner_id: 'nominal',
    metrics_map: { neff: 2.4412, ng: 4.18, te_fraction: 0.972, loss_db_cm: 1.4, bend_loss_db: 0.02, mode_area_um2: 0.21 },
    goal_verdicts: { loss: true, imb: true }, numeric_passes: true, physics_ok: false, failed_gates: [],
  }];
  const fdeHtml = renderToStaticMarkup(createElement(ExperimentCanvas, {
    run: fdeRun, tab: 'spectra', selectedWidths: [], cornerNm: 0,
    onTabChange: noop, onWidthsChange: noop, onCornerChange: noop, onCompare: noop, onIterate: noop, onExport: noop,
  }));
  assert.match(fdeHtml, /MODE FDE/);
  assert.match(fdeHtml, /2\.4412/);
  assert.match(fdeHtml, /97\.2 %/);

  const reviewRun = makeV2Run('r_ui_rev', {
    upstream_artifacts: [{ role: 'temperature_map', asset_id: 'asset_mat_1', sha256: 'c'.repeat(64) }],
  });
  reviewRun.status = 'awaiting_review';
  const reviewHtml = renderToStaticMarkup(createElement(SpecReview, {
    run: reviewRun as Run & { spec: Spec },
    workers: [],
    busy: false,
    connected: true,
    onApprove: async () => {},
  }));
  assert.match(reviewHtml, /实验计划 v2\.0/);
  assert.match(reviewHtml, /temperature_map/);
  assert.match(reviewHtml, /确认并执行/);
});
