import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  cursorFor, finding, initialCursor, sampleIndex, segments, seriesName,
  type PowerAudit, type PowerPoint, type PowerCheck,
} from '../src/power-audit.ts';

const point = (wavelength_nm: number): PowerPoint => ({
  wavelength_nm, p3: .8, p4: .0008, ratio_db: 30, il_db: -10 * Math.log10(.8),
});
const check: PowerCheck = {
  key: 'cold_contrast', operator: 'gte', limit_db: 27, status: 'outside', db: 26.02, wavelength_nm: 1599.8,
};
const report: PowerAudit = {
  schema_version: 'power-audit/1', source: { name: 'example.csv', sha256: 'a'.repeat(64) },
  device: 'mzi', model_id: 'example', provenance: 'analytic-demo', validation_status: 'demo_only',
  grid_points: 501, status: 'outside', checks: [check], spectra: [],
};

test('the audit plot breaks paths at internal gaps, including single isolated samples', () => {
  for (const n of [101, 501, 1001]) {
    const pts = [0, 1, 3, 5, 6].map(i => point(1500 + i * 100 / (n - 1)));
    assert.deepEqual(segments(pts, n).map(group => group.length), [2, 1, 2]);
    assert.equal(sampleIndex(1550, n), (n - 1) / 2);
    assert.equal(sampleIndex(1600, n), n - 1);
    assert.deepEqual(segments([], n), []);
  }
});

test('finding and chart link to the actual offending sample, not to an interpolated center', () => {
  assert.match(finding(report), /未加热.*1599.8.*低于 27 dB/);
  assert.deepEqual(initialCursor(report), { field: 'ratio_db', index: 499 });
  assert.deepEqual(cursorFor({ ...check, key: 'hot_il' }, 501), { field: 'il_db', index: 499 });
  const incomplete = { ...report, status: 'incomplete' as const };
  assert.match(finding(incomplete), /不完整/);
  assert.equal(cursorFor({ ...check, status: 'incomplete', wavelength_nm: undefined }, 501), undefined);
});

test('same-port ER is never plotted as a target/leakage curve or a synthetic drive', () => {
  const er: PowerCheck = { ...check, key: 'p3_er', wavelength_nm: 1550, limit_db: 32 };
  assert.equal(cursorFor(er, 501), undefined);
  assert.deepEqual(initialCursor({ ...report, checks: [er] }), { field: 'ratio_db', index: 250 });
  assert.match(seriesName({ state: 'hot', points: [], missing_nm: [1550] }), /缺少整组/);
  assert.match(seriesName({ state: 'cold', drive_mw: 0, target: 'p4', points: [], missing_nm: [] }), /未加热.*0 mW.*P4/);
});
