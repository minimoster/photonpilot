import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// Runs the actual Go API, Pi service (offline mode), Python worker and Vite proxy.
// No external model, solver license or persistent user workspace is touched.
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
if (existsSync(join(root, '.env'))) process.loadEnvFile(join(root, '.env'));
const temp = await mkdtemp(join(tmpdir(), 'photonpilot-smoke-'));
async function port() {
  const server = createServer();
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  const result = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return result;
}
const apiPort = await port(), harnessPort = await port(), webPort = await port();
const apiToken = randomBytes(32).toString('hex');
const origin = `http://127.0.0.1:${webPort}`;
const proc = spawn(process.execPath, ['scripts/dev.mjs', '--host', '127.0.0.1', '--port', String(webPort)], {
  cwd: root, stdio: ['ignore', 'pipe', 'pipe'], env: {
    ...process.env,
    PHOTONPILOT_ADDR: `127.0.0.1:${apiPort}`,
    HARNESS_ADDR: '127.0.0.1', HARNESS_PORT: String(harnessPort),
    CONTROL_PLANE_URL: `http://127.0.0.1:${apiPort}`,
    HARNESS_URL: `http://127.0.0.1:${harnessPort}`,
    API_TOKEN: apiToken, HARNESS_TOKEN: randomBytes(32).toString('hex'), WORKER_TOKEN: randomBytes(32).toString('hex'),
    DATA_DIR: join(temp, 'api'), PHOTONPILOT_WORK_DIR: join(temp, 'worker'),
    WORKER_ID: 'integration-demo', WORKER_MODE: 'demo', WEB_ORIGIN: origin,
    ENABLE_PI: '0', PI_API_KEY: '', LUMERICAL_MAPPING_FILE: '',
  },
});
let log = '', exited = false;
proc.on('exit', () => { exited = true; });
proc.on('error', error => { log += error.message; exited = true; });
for (const stream of [proc.stdout, proc.stderr]) stream.on('data', chunk => { log = (log + chunk.toString()).slice(-12000); });
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function request(path, options = {}) {
  const response = await fetch(`${origin}/api${path}`, {
    ...options, headers: { Authorization: `Bearer ${apiToken}`, Origin: origin, ...options.headers },
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error(`${options.method || 'GET'} ${path}: ${response.status} ${await response.text()}`);
  return response;
}
async function json(path, options) { return (await request(path, options)).json(); }
function post(path, data) { return json(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }); }
async function until(fn, timeout = 30000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (exited) throw new Error('Development stack exited unexpectedly');
    const value = await fn();
    if (value) return value;
    await delay(150);
  }
  throw new Error('Integration condition timed out');
}
try {
  await until(async () => {
    try { return (await fetch(`${origin}/api/health`, { signal: AbortSignal.timeout(1000) })).ok; } catch { return false; }
  }, 60000);
  assert.match(await (await fetch(origin)).text(), /PhotonPilot/);
  assert.equal((await json('/health')).status, 'ok');
  const runtimes = await json('/runtimes');
  assert.equal(runtimes.find(x => x.id === 'demo')?.available, true);
  assert.equal(runtimes.find(x => x.id === 'pi')?.available, false);
  await until(async () => (await json('/workers')).some(x => x.id === 'integration-demo' && x.mode === 'demo'));
  assert.equal((await fetch(`${origin}/api/projects`)).status, 401, 'Proxy must preserve user authentication');
  const denied = await fetch(`${origin}/api/projects`, { headers: { Authorization: `Bearer ${apiToken}`, Origin: 'https://untrusted.invalid' } });
  assert.equal(denied.status, 403, 'Origin guard must remain active through the proxy');
  console.log('PASS: stack startup, proxy, Pi capability status, user authentication and Origin guard');

  const project = await post('/projects', { name: 'Integration MZI', description: 'Synthetic test; no private research data.' });
  const source = 'PhotonPilot integration fixture. This is not a paper or FDTD result.\n';
  const form = new FormData();
  form.append('file', new Blob([source], { type: 'text/plain' }), 'integration-notes.txt');
  const asset = await json(`/projects/${project.id}/assets`, { method: 'POST', body: form });
  assert.equal(asset.sha256, createHash('sha256').update(source).digest('hex'));
  assert.equal(await (await request(`/assets/${asset.id}/content`)).text(), source);

  const run = await post(`/projects/${project.id}/runs`, {
    title: 'MZI offline integration', request: 'Evaluate nominal and ±10 nm single-arm width corners.',
    workflow: 'improve', runtime: 'demo', execution_mode: 'demo',
    budget: { max_trials: 12, timeout_seconds: 30 },
  });
  const finished = await until(async () => {
    const current = await json(`/runs/${run.id}`);
    if (current.status === 'failed' || current.status === 'cancelled') throw new Error(`Unexpected run state ${current.status}: ${current.error || ''}`);
    return current.status === 'completed' ? current : null;
  });
  assert.equal(finished.result.provenance, 'analytic-demo');
  assert.equal(finished.result.validation_status, 'demo_only');
  assert.equal(finished.result.evidence_bundle.verdict, 'supported');
  assert.match(finished.result.evidence_bundle.artifact_sha256, /^[a-f0-9]{64}$/);
  assert.equal(finished.result.evidence_bundle.gates.length, 5);
  assert.equal(finished.result.evidence_bundle.gates.find(g => g.gate_id === 'solver_convergence').status, 'skipped');
  assert.equal(finished.spec.max_trials, 12);
  assert.equal(finished.result.metrics.length, 4);
  assert.equal(finished.result.spectra.length, 12);
  assert.ok(finished.result.spectra.every(x => x.points.length === 101));
  assert.ok(finished.result.spectra.every(x => x.points.every(p => Number.isFinite(p.er_db) && Number.isFinite(p.il_db))));
  const report = await json(`/runs/${run.id}/report`);
  assert.equal(report.run.id, run.id);
  assert.ok(report.assets.some(x => x.id === asset.id));
  assert.ok(report.events.some(x => x.type === 'completed'));
  const events = await (await request(`/runs/${run.id}/events`)).text();
  assert.match(events, /event: run_event/);
  const frames = events.split('\n').filter(x => x.startsWith('data:')).map(x => JSON.parse(x.slice(5).trim()));
  assert.ok(frames.some(x => x.type === 'completed'));
  const lastID = Math.max(...frames.map(x => x.id));
  const replay = await (await request(`/runs/${run.id}/events`, { headers: { 'Last-Event-ID': String(lastID) } })).text();
  assert.equal(replay.includes('data:'), false, 'SSE resume must not replay already received events');
  console.log('PASS: project, asset SHA-256/download, planning, queue, Python execution, 12 spectra, report, SSE resume');

  const draft = await post(`/projects/${project.id}/runs`, {
    title: 'Reviewed child experiment', request: 'Derive a narrower MZI width scan from the baseline.',
    workflow: 'improve', runtime: 'demo', execution_mode: 'demo',
    budget: { max_trials: 12, timeout_seconds: 30 }, parent_run_id: run.id, require_review: true,
  });
  const review = await until(async () => {
    const current = await json(`/runs/${draft.id}`);
    if (current.status === 'failed') throw new Error(current.error || 'Review planning failed');
    return current.status === 'awaiting_review' ? current : null;
  });
  assert.equal(review.parent_run_id, run.id);
  assert.equal(review.parent_evidence.run_id, run.id);
  assert.equal(review.parent_evidence.result.provenance, 'analytic-demo');
  assert.equal(review.parent_evidence.result.validation_status, 'demo_only');
  assert.deepEqual(review.parent_evidence.result.metrics, finished.result.metrics);
  assert.deepEqual(review.parent_evidence.conditions.goals, finished.spec.goals);
  assert.deepEqual(review.parent_evidence.conditions.widths_um, finished.spec.widths_um);
  assert.deepEqual(review.parent_evidence.conditions.wavelength_nm, finished.spec.wavelength_nm);
  assert.equal(review.parent_evidence.result.spectra, undefined);
  assert.ok(review.spec.assumptions.some(note => note.includes(run.id) && note.includes('analytic-demo')));
  assert.equal(review.require_review, true);
  await delay(2200); // Allow the live worker a claim cycle: review must not be executable.
  assert.equal((await json(`/runs/${draft.id}`)).status, 'awaiting_review');
  const badApproval = await fetch(`${origin}/api/runs/${draft.id}/approve`, {
    method: 'POST', headers: { Authorization: `Bearer ${apiToken}`, Origin: origin, 'Content-Type': 'application/json' },
    body: JSON.stringify({ spec: { ...review.spec, execution_mode: 'lumerical' } }),
  });
  assert.equal(badApproval.status, 400, 'Reviewed spec must not change the authorized solver mode');
  assert.equal((await json(`/runs/${draft.id}`)).status, 'awaiting_review');
  const approvedSpec = { ...review.spec, widths_um: [1.5, 1.75, 2], max_trials: 9, wavelength_nm: { ...review.spec.wavelength_nm, points: 51 } };
  assert.equal((await post(`/runs/${draft.id}/approve`, { spec: approvedSpec })).status, 'queued');
  const duplicateApproval = await fetch(`${origin}/api/runs/${draft.id}/approve`, {
    method: 'POST', headers: { Authorization: `Bearer ${apiToken}`, Origin: origin, 'Content-Type': 'application/json' }, body: '{}',
  });
  assert.equal(duplicateApproval.status, 409, 'Approval must only transition a review once');
  const child = await until(async () => {
    const current = await json(`/runs/${draft.id}`);
    if (current.status === 'failed') throw new Error(current.error || 'Reviewed execution failed');
    return current.status === 'completed' ? current : null;
  });
  assert.equal(child.parent_run_id, run.id);
  assert.equal(child.spec.max_trials, 9);
  assert.equal(child.result.spectra.length, 9);
  assert.ok(child.result.spectra.every(x => x.points.length === 51));
  const childReport = await json(`/runs/${draft.id}/report`);
  assert.deepEqual(childReport.run.parent_evidence, review.parent_evidence);
  assert.ok(childReport.events.some(x => x.type === 'approved'));
  console.log('PASS: parent lineage, review blocks execution, frozen mode, edited approval, one-time queue, 9 reviewed spectra');

  const l0 = await post(`/projects/${project.id}/runs`, {
    title:'Compact fidelity budget',request:'Offline physics contract',workflow:'design',runtime:'demo',execution_mode:'demo',
    budget:{max_trials:12,timeout_seconds:30,max_cost_units:12},lineage_max_trials:36,require_review:true,
  });
  const l0Review=await until(async()=> {
    const x=await json(`/runs/${l0.id}`);
    if(x.status==='failed') throw new Error(x.error);
    return x.status==='awaiting_review'?x:null;
  });
  const l0Spec={...l0Review.spec,widths_um:[1.95],max_trials:3,width_error_nm:2,fidelity_tier:'L0_analytic',max_cost_units:12};
  await post(`/runs/${l0.id}/approve`,{spec:l0Spec});
  const l0Done=await until(async()=>{
    const x=await json(`/runs/${l0.id}`);
    if(x.status==='failed')throw new Error(x.error);
    return x.status==='completed'?x:null;
  });
  assert.equal(l0Done.result.provenance,'compact-physics-l0');
  assert.equal(l0Done.result.estimated_unit_cost,1);
  assert.equal(l0Done.result.evidence_bundle.gates.find(g=>g.gate_id==='heldout_corner_check').status,'pass');
  for (const cap of [6,18]) {
    const d=await post(`/projects/${project.id}/runs`,{title:'Scoped fidelity derivative',request:'Keep frozen conditions',workflow:'improve',runtime:'demo',execution_mode:'demo',parent_run_id:l0.id,budget:{max_trials:cap,timeout_seconds:30,max_cost_units:cap}});
    const q=await until(async()=>{const x=await json(`/runs/${d.id}`);if(x.status==='failed')throw new Error(x.error);return x.status==='awaiting_review'?x:null;});
    assert.equal(q.spec.fidelity_tier,'L0_analytic');assert.equal(q.spec.max_cost_units,q.spec.max_trials);assert.ok(q.spec.max_cost_units<=cap);
    assert.equal((await post(`/runs/${d.id}/approve`,{})).status,'queued');
    await post(`/runs/${d.id}/cancel`,{});
  }
  console.log('PASS: explicit compact L0 worker, cost cap and two differently budgeted derivatives');

  if (process.env.PHOTONPILOT_TEST_L1==='1') {
    const l1=await post(`/projects/${project.id}/runs`,{title:'Open L1 numerical test',request:'EIM and thermal',workflow:'design',runtime:'demo',execution_mode:'demo',budget:{max_trials:3,timeout_seconds:60,max_cost_units:30},require_review:true});
    const plan=await until(async()=>{const x=await json(`/runs/${l1.id}`);if(x.status==='failed')throw new Error(x.error);return x.status==='awaiting_review'?x:null;});
    await post(`/runs/${l1.id}/approve`,{spec:{...plan.spec,widths_um:[1.95],max_trials:3,width_error_nm:2,wavelength_nm:{start:1500,stop:1600,points:3},fidelity_tier:'L1_fast_physics',max_cost_units:30}});
    const done=await until(async()=>{const x=await json(`/runs/${l1.id}`);if(x.status==='failed')throw new Error(x.error);return x.status==='completed'?x:null;});
    assert.equal(done.result.provenance,'l1-fdms-tmm');assert.equal(done.result.validation_status,'needs_review');assert.ok(done.result.mode_data.length>0);
    assert.equal(done.result.evidence_bundle.gates.find(g=>g.gate_id==='solver_convergence').status,'pass');
    console.log('PASS: actual open numerical L1 through local Go and worker, no commercial solver');
  }
  async function reviewedV2(engine, parent) {
    const draft = await post(`/projects/${project.id}/runs`, {
      title: engine, request: parent ? 'Test INTERCONNECT ring from parent MMI' : 'Model MMI splitter',
      workflow: 'design', runtime: 'demo', execution_mode: 'demo', spec_version: '2.0',
      parent_run_id: parent?.id, require_review: true, budget: {max_trials:4, timeout_seconds:60}
    });
    const waitFor = status => until(async () => {
      const run = await json(`/runs/${draft.id}`);
      if (run.status === 'failed') throw new Error(run.error);
      return run.status === status ? run : null;
    });
    const plan = await waitFor('awaiting_review');
    assert.equal(plan.spec.engine, engine);
    if (parent) {
      assert.equal(plan.parent_evidence.run_id, parent.id);
      const {role,asset_id,sha256} = parent.result.produced_artifacts[0];
      assert.deepEqual(plan.spec.upstream_artifacts, [{role,asset_id,sha256}]);
    }
    assert.equal((await post(`/runs/${draft.id}/approve`, {})).status, 'queued');
    const done = await waitFor('completed');
    assert.equal(done.result.provenance, 'analytic-demo');
    assert.equal(done.result.validation_status, 'demo_only');
    assert.match(done.result.evidence_bundle.artifact_sha256, /^[a-f0-9]{64}$/);
    const report = await json(`/runs/${draft.id}/report`);
    assert.deepEqual(report.run.result, done.result);
    assert.ok(report.events.some(e => e.type === 'approved'));
    if (parent) assert.match(JSON.stringify(report.events), /Tier-1.*Tier-2.*IL_max_db=/);
    return done;
  }
  const mmi = await reviewedV2('mode_eme');
  const model = mmi.result.produced_artifacts[0];
  assert.equal(model.role, 'sparam_compact_model');
  const bytes = await (await request(`/assets/${model.asset_id}/content`)).arrayBuffer();
  assert.equal(createHash('sha256').update(Buffer.from(bytes)).digest('hex'), model.sha256);
  await reviewedV2('interconnect', mmi);
  console.log('PASS: reviewed v2 MMI -> .sparam -> INTERCONNECT ring, diagnosis and reports');

  const pending = await post(`/projects/${project.id}/runs`, {
    title: 'Cancellation integration', request: 'Run an offline MZI batch.',
    workflow: 'design', runtime: 'demo', execution_mode: 'demo', budget: { max_trials: 12, timeout_seconds: 30 },
  });
  const cancelled = await post(`/runs/${pending.id}/cancel`, {});
  assert.equal(cancelled.status, 'cancelled');
  await delay(300);
  assert.equal((await json(`/runs/${pending.id}`)).status, 'cancelled');
  assert.equal((await post(`/runs/${pending.id}/cancel`, {})).status, 'cancelled');
  console.log('PASS: cancellation remains terminal and repeat cancellation is idempotent');
  console.log('Integration smoke passed. This checks real local services; browser rendering, live Pi models and Lumerical remain separate gates.');
} catch (error) {
  console.error(error.message);
  // Do not dump credentials from process logs, even on startup errors.
  console.error(log.replaceAll(apiToken, '[redacted]'));
  process.exitCode = 1;
} finally {
  if (!exited) proc.kill('SIGTERM');
  await until(async () => exited, 5000).catch(() => {});
  if (!exited) proc.kill('SIGKILL');
  await rm(temp, { recursive: true, force: true });
}
