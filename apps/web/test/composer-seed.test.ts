import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { canToggleCommandPalette } from '../src/App.tsx';
import PiPanel, {
  defaultRuntimeForSpec,
  nextSeedPatch,
  resolveDelayedRuntime,
  type ComposerSeed,
} from '../src/components/PiPanel.tsx';
import type { Run, RuntimeStatus, Spec, SpecV2 } from '../src/types.ts';

const bothRuntimes = (): RuntimeStatus[] => [
  { id: 'demo', name: '离线演示', available: true, detail: 'offline' },
  { id: 'pi', name: 'Pi Agent', available: true, detail: 'ready' },
];

const demoOnlyRuntimes = (): RuntimeStatus[] => [
  { id: 'demo', name: '离线演示', available: true, detail: 'offline' },
  { id: 'pi', name: 'Pi Agent', available: false, detail: 'not configured' },
];

function makeRun(id: string, overrides: Partial<Run> = {}): Run {
  const spec: SpecV2 = {
    version: '2.0',
    template: 'universal-lumerical-v2',
    execution_mode: 'demo',
    engine: 'mode_eme',
    device_pack: 'mmi_splitter',
    project_source: { mode: 'parameterized_builder', builder_id: 'mmi_splitter', stack_id: 'soi_220nm' },
    wavelength_nm: { start: 1500, stop: 1600, points: 3 },
    parameters: [{ name: 'mmi_length', target_object: 'mmi_body', property: 'x span', unit: 'um', bounds: [20, 60] }],
    candidates: [{ id: 'c1', values: { mmi_length: 30 } }],
    corners: [{ id: 'nominal', offsets: {} }],
    max_trials: 1,
    goals_v2: [{ id: 'loss', metric: 'IL_max_db', comparator: 'lte', threshold: 3.6, unit: 'dB' }],
  };
  return {
    id,
    project_id: 'prj_1',
    title: `Run ${id}`,
    request: 'Optimize MMI splitter',
    workflow: 'design',
    runtime: 'demo',
    execution_mode: 'demo',
    status: 'completed',
    budget: { max_trials: 12, timeout_seconds: 300 },
    require_review: true,
    created_at: '2026-12-26T00:00:00Z',
    updated_at: '2026-12-26T00:01:00Z',
    spec: spec as unknown as Spec,
    ...overrides,
  };
}

test('same seed.key with refreshed runtimes array reference does not overwrite user draft or parent', () => {
  const parent = makeRun('run_parent_1');
  const seed: ComposerSeed = {
    key: 1,
    request: '基于运行 run_parent_1 继续优化',
    parent,
    specVersion: '2.0',
    engine: 'mode_eme',
    devicePack: 'mmi_splitter',
  };

  const first = nextSeedPatch(seed, undefined, bothRuntimes());
  assert.ok(first);
  assert.equal(first.request, seed.request);
  assert.equal(first.parent?.id, 'run_parent_1');
  assert.equal(first.runtime, 'demo'); // preserves parent runtime
  assert.equal(first.pendingDefaultRuntime, false);

  // Simulates 15s polling creating a brand-new runtimes array reference while seed.key is unchanged
  const afterPoll = nextSeedPatch(seed, seed.key, bothRuntimes());
  assert.equal(afterPoll, null);
});

test('delayed runtimes initialize default runtime once without clobbering user draft or manual runtime choice', () => {
  const newPlanSeed: ComposerSeed = { key: 1, request: '' };

  // Seed arrives before /runtimes finishes
  const initialPatch = nextSeedPatch(newPlanSeed, undefined, []);
  assert.ok(initialPatch);
  assert.equal(initialPatch.runtime, 'demo');
  assert.equal(initialPatch.pendingDefaultRuntime, true);

  // Still empty runtimes -> no update
  assert.equal(resolveDelayedRuntime(initialPatch.pendingDefaultRuntime, initialPatch.specVersion, []), null);

  // /runtimes arrives later with Pi available -> resolves to pi once
  const resolved = resolveDelayedRuntime(initialPatch.pendingDefaultRuntime, initialPatch.specVersion, bothRuntimes());
  assert.equal(resolved, 'pi');

  // Once settled (pendingDefaultRuntime becomes false) or user manually picked runtime, later polls do not override
  assert.equal(resolveDelayedRuntime(false, '2.0', bothRuntimes()), null);

  // Offline demo-only environment still resolves to demo
  assert.equal(defaultRuntimeForSpec('2.0', demoOnlyRuntimes()), 'demo');
  // Spec v1.0 prefers demo when both available, falls back to pi if only pi is available
  assert.equal(defaultRuntimeForSpec('1.0', bothRuntimes()), 'demo');
  assert.equal(
    defaultRuntimeForSpec('1.0', [
      { id: 'demo', name: '离线演示', available: false, detail: 'off' },
      { id: 'pi', name: 'Pi Agent', available: true, detail: 'ready' },
    ]),
    'pi',
  );
});

test('new seed.key applies cleanly for subsequent + or derive actions, and undefined seed is a no-op', () => {
  const firstSeed: ComposerSeed = { key: 1, request: '' };
  const p1 = nextSeedPatch(firstSeed, undefined, bothRuntimes());
  assert.ok(p1);
  assert.equal(p1.request, '');
  assert.equal(p1.parent, undefined);
  assert.equal(p1.runtime, 'pi');

  // Consumed / cleared seed (e.g. after submit or project switch) produces no patch
  assert.equal(nextSeedPatch(undefined, 1, bothRuntimes()), null);

  // Subsequent derive on a different run produces a new seed.key and applies
  const secondRun = makeRun('run_heat_2', { runtime: 'pi' });
  const secondSeed: ComposerSeed = {
    key: 2,
    request: '基于运行 run_heat_2 优化热串扰',
    parent: secondRun,
    specVersion: '2.0',
    engine: 'heat',
    devicePack: 'thermal_phase_shifter',
  };
  const p2 = nextSeedPatch(secondSeed, 1, bothRuntimes());
  assert.ok(p2);
  assert.equal(p2.request, secondSeed.request);
  assert.equal(p2.parent?.id, 'run_heat_2');
  assert.equal(p2.engine, 'heat');
  assert.equal(p2.devicePack, 'thermal_phase_shifter');
  assert.equal(p2.runtime, 'pi');
  assert.equal(p2.pendingDefaultRuntime, false);
});

test('Cmd/Ctrl+K shortcut stays available with active seed while blocked by open modals or IME', () => {
  // Allowed in normal / seeded state
  assert.equal(canToggleCommandPalette(false, false, false, false), true);
  // Allowed to toggle CommandPalette closed when CommandPalette itself is open
  assert.equal(canToggleCommandPalette(false, true, false, false), true);
  // Blocked when an App dialog is open
  assert.equal(canToggleCommandPalette(true, false, false, false), false);
  // Blocked when another native <dialog open> is present
  assert.equal(canToggleCommandPalette(false, false, true, false), false);
  // Blocked during IME composition
  assert.equal(canToggleCommandPalette(false, false, false, true), false);
});

test('PiPanel renders initial default runtime from available runtimes on SSR mount', () => {
  const noop = () => {};
  const html = renderToStaticMarkup(createElement(PiPanel, {
    assets: [],
    runtimes: bothRuntimes(),
    workers: [],
    events: [],
    eventsConnected: false,
    eventsFinished: false,
    connected: true,
    busy: false,
    onCreate: async () => {},
    onApprove: async () => {},
    onCancel: noop,
    onIterate: noop,
    onEnvironment: noop,
    onUpload: noop,
    onCommand: noop,
    onClose: noop,
  }));
  assert.match(html, /<option value="pi" selected="">Pi Agent<\/option>/);
});
