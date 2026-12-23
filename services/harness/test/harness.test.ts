import assert from 'node:assert/strict';
import { test } from 'node:test';
import { once } from 'node:events';
import { DemoAdapter } from '../src/adapters/demo.js';
import { PiAdapter } from '../src/adapters/pi.js';
import { packageInstalled, optionalImport } from '../src/adapters/common.js';
import { parseRequest, parseResponse, parseSpec } from '../src/schema.js';
import { PlannerService } from '../src/service.js';
import { createHarnessServer } from '../src/server.js';
import { createDomainTools } from '../src/domain-tools.js';
import type { PlannerAdapter, PlanRequest } from '../src/types.js';

const request = (patch: Partial<PlanRequest> = {}): PlanRequest => ({
  run_id: 'run-test-1', request: '比较 MZI 四个宽度的容差', workflow: 'improve', runtime: 'demo',
  execution_mode: 'demo', budget: { max_trials: 12, timeout_seconds: 300 }, ...patch,
});
const demo = new DemoAdapter();
const proposal = async (input = request()) => demo.plan(input, new AbortController().signal);

test('demo produces bounded typed plans without model access', async () => {
  const result = await new PlannerService({}).plan(request());
  assert.equal(result.runtime, 'demo');
  assert.deepEqual(result.spec.widths_um, [1.35, 1.5, 1.75, 2]);
  assert.equal(result.spec.max_trials, 12);
  assert.equal(result.spec.drive_policy, 'fixed_nominal');
});

test('demo respects a reduced budget and marks paper assumptions', async () => {
  const input = request({ workflow: 'reproduce', budget: { max_trials: 6, timeout_seconds: 30 } });
  const result = await proposal(input);
  assert.equal(result.spec.widths_um.length, 2);
  assert.equal(result.spec.max_trials, 6);
  assert.match(result.spec.assumptions!.join(' '), /全文解析/);
  assert.doesNotThrow(() => parseResponse(result, input));
});

test('unknown runtime, malformed budget, invalid numbers are rejected', async () => {
  assert.throws(() => parseRequest({ ...request(), runtime: 'silently-use-demo' }), /unsupported/);
  assert.throws(() => parseRequest({ ...request(), budget: { max_trials: 0, timeout_seconds: 1 } }), /out of range/);
  const p = await proposal();
  assert.throws(() => parseSpec({ ...p.spec, arm_length_um: NaN }, request()), /out of range/);
  assert.throws(() => parseSpec({ ...p.spec, widths_um: [1, 1] }, request()), /unique/);
  assert.throws(() => parseSpec({ ...p.spec, wavelength_nm: { start: 1600, stop: 1500, points: 101 } }, request()), /increase/);
});

test('planner cannot expand budget, change mode, source asset, or policy', async () => {
  const p = await proposal();
  assert.throws(() => parseSpec({ ...p.spec, max_trials: 15 }, request()), /out of range/);
  assert.throws(() => parseSpec({ ...p.spec, max_trials: 3 }, request()), /must equal/);
  assert.throws(() => parseSpec({ ...p.spec, execution_mode: 'lumerical' }, request()), /authorized execution/);
  assert.throws(() => parseSpec({ ...p.spec, source_asset_id: 'private-other-project' }, request()), /unauthorized source/);
  assert.throws(() => parseSpec({ ...p.spec, drive_policy: 'retune_each_corner' }, request()), /unsupported/);
  assert.throws(() => parseSpec({ ...p.spec, command: 'shell command' }, request()), /unsupported fields/);
});

test('planned trial count is exact even when the request budget has unused capacity', async () => {
  const input = request({ budget: { max_trials: 15, timeout_seconds: 300 } });
  const p = await proposal(input);
  assert.equal(p.spec.widths_um.length, 4);
  assert.equal(parseSpec(p.spec, input).max_trials, 12);
  assert.throws(() => parseSpec({ ...p.spec, max_trials: 15 }, input), (error: any) => error.code === 'TRIAL_COUNT_MISMATCH');
});

test('provider output must be one JSON object and runtime remains fixed', async () => {
  const p = await proposal();
  assert.equal(parseResponse(`\`\`\`json\n${JSON.stringify(p)}\n\`\`\``, request()).runtime, 'demo');
  assert.throws(() => parseResponse('Here is a result: ' + JSON.stringify(p), request()), /one valid JSON/);
  assert.throws(() => parseResponse({ ...p, runtime: 'pi' }, request()), /different runtime/);
});

test('unavailable provider fails explicitly and never calls demo', async () => {
  const service = new PlannerService({});
  await assert.rejects(service.plan(request({ runtime: 'pi' })), (error: any) => error.code === 'RUNTIME_UNAVAILABLE');
  assert.throws(() => parseRequest({ ...request(), runtime: 'codex' }), /unsupported/);
});

test('duplicate run requests share one provider call; different input conflicts', async () => {
  let calls = 0;
  const adapter: PlannerAdapter = { id: 'demo', status: () => demo.status(), async plan(r, s) { calls++; await new Promise(resolve => setTimeout(resolve, 20)); return demo.plan(r, s); } };
  const service = new PlannerService({}, { adapters: [adapter] });
  const [a, b] = await Promise.all([service.plan(request()), service.plan(request())]);
  assert.deepEqual(a, b);
  assert.equal(calls, 1);
  await service.plan(request());
  assert.equal(calls, 1);
  await assert.rejects(service.plan(request({ request: 'changed inputs' })), /different plan inputs/);
});

test('timeout aborts the provider and returns a bounded public error', async () => {
  let aborted = false;
  const adapter: PlannerAdapter = { id: 'demo', status: () => demo.status(), plan: (_r, signal) => new Promise((_resolve, reject) => signal.addEventListener('abort', () => { aborted = true; reject(new Error('private provider credential')); }, { once: true })) };
  const service = new PlannerService({}, { adapters: [adapter], timeoutMs: 20 });
  await assert.rejects(service.plan(request()), (error: any) => error.code === 'PLAN_TIMEOUT' && !error.message.includes('credential'));
  assert.equal(aborted, true);
});

test('raw SDK errors cannot leak secrets to callers', async () => {
  const adapter: PlannerAdapter = { id: 'demo', status: () => demo.status(), async plan() { throw new Error('Authorization: Bearer private-secret-xyz'); } };
  await assert.rejects(new PlannerService({}, { adapters: [adapter] }).plan(request()), (error: any) => error.code === 'PROVIDER_FAILED' && !error.message.includes('private-secret'));
});

test('a slow provider keeps its concurrency slot after a timeout until it settles', async () => {
  let finish!: (value: unknown) => void;
  const adapter: PlannerAdapter = { id: 'demo', status: () => demo.status(), plan: () => new Promise(resolve => { finish = resolve; }) };
  const service = new PlannerService({}, { adapters: [adapter], timeoutMs: 20, maxConcurrent: 1 });
  await assert.rejects(service.plan(request()), (error: any) => error.code === 'PLAN_TIMEOUT');
  await assert.rejects(service.plan(request()), (error: any) => error.code === 'RUN_DRAINING');
  await assert.rejects(service.plan(request({ run_id: 'another-run' })), (error: any) => error.code === 'HARNESS_BUSY');
  finish(await proposal());
  await new Promise(resolve => setImmediate(resolve));
});

test('an already disconnected caller does not start a provider or leave a rejected promise', async () => {
  let called = false;
  const adapter: PlannerAdapter = { id: 'demo', status: () => demo.status(), async plan() { called = true; throw new Error('must not run'); } };
  const controller = new AbortController(); controller.abort();
  await assert.rejects(new PlannerService({}, { adapters: [adapter] }).plan(request(), controller.signal), (error: any) => error.code === 'PLAN_TIMEOUT');
  assert.equal(called, false);
});

test('Pi domain tools require the contract, validate proposals and bound corrections', async () => {
  const input = request({ runtime: 'pi' });
  const domain = createDomainTools(input, new AbortController().signal);
  const read = domain.tools.find(t => t.name === 'read_simulation_contract')!;
  const propose = domain.tools.find(t => t.name === 'propose_experiment')!;
  const p = await proposal(request());
  const args = { summary: p.summary, spec: p.spec };
  await assert.rejects(propose.execute('call-0', args), /Read the authorized/);
  assert.throws(() => domain.result(), /did not submit/);
  const context = await read.execute('call-1', {});
  assert.match(context.content[0]!.text, /max_trials/);
  await assert.rejects(propose.execute('call-2', { ...args, spec: { ...args.spec, max_trials: 30 } }), /out of range/);
  await propose.execute('call-3', args);
  assert.equal(domain.result().runtime, 'pi');
  await propose.execute('call-4', args);
  await assert.rejects(propose.execute('call-5', args), /budget exhausted/);
});

const parentEvidence = {
  run_id: 'run-parent', status: 'completed', execution_mode: 'demo',
  conditions: {
    widths_um: [1.5],
    wavelength_nm: { start: 1500, stop: 1600, points: 101 }, arm_length_um: 200, width_error_nm: 10,
    goals: { nominal_er_db: 30, max_delta_er_db: 5, max_il_db: 1 },
  },
  result: {
    provenance: 'analytic-demo', validation_status: 'demo_only',
    metrics: [{ width_um: 1.5, er_min_db: 29.125, il_max_db: 0.7, er_change_max_db: 3.3, passes: false }],
  },
} satisfies NonNullable<PlanRequest['parent_evidence']>;

test('derived plans read only their bound snapshot, including missing results', async () => {
  const parent = { run_id: 'unfinished', status: 'running', execution_mode: 'demo' } as const;
  const input = parseRequest(request({ runtime: 'pi', parent_evidence: parent }));
  const session = createDomainTools(input, new AbortController().signal);
  const tool = (name: string) => session.tools.find(t => t.name === name)!;
  await tool('read_simulation_contract').execute('1', {});
  const p = await proposal();
  await assert.rejects(tool('propose_experiment').execute('2', { spec: p.spec, summary: p.summary }), /parent result/);
  const response = await tool('read_result_summary').execute('3', {});
  assert.deepEqual(JSON.parse(response.content[0]!.text), parent);
  await assert.rejects(tool('read_result_summary').execute('4', {}), /already read/);
  const controller = new AbortController();
  controller.abort();
  const aborted = createDomainTools(input, controller.signal).tools.find(t => t.name === 'read_result_summary')!;
  await assert.rejects(aborted.execute('5', {}), { name: 'AbortError' });
  for (const bad of [{ ...parentEvidence, status: 'running' }, { ...parentEvidence, execution_mode: 'lumerical' },
    { ...parentEvidence, result: { ...parentEvidence.result, spectra: [] } }, { ...parent, token: 'unexpected' }]) {
    assert.throws(() => parseRequest({ ...request(), parent_evidence: bad }), /evidence/);
  }
});

for (const v2 of [false,true]) for (const derived of [false, true]) {
test(`installed Pi SDK v2=${v2} runs a ${derived ? 'derived' : 'root'} plan with its scoped tools`, { skip: !packageInstalled('@earendil-works/pi-coding-agent') }, async t => {
  const sdk = await optionalImport('@earendil-works/pi-coding-agent');
  const ai = await optionalImport('@earendil-works/pi-ai');
  const env = { ENABLE_PI: '1', PI_PROVIDER: 'anthropic', PI_MODEL: 'selected-from-local-catalog', PI_API_KEY: 'offline-test-key-not-a-real-credential', HARNESS_TOKEN: 'internal-control-secret' };
  const originalCreate = sdk.ModelRuntime.create.bind(sdk.ModelRuntime);
  t.mock.method(sdk.ModelRuntime, 'create', async (options: unknown) => {
    const runtime = await originalCreate(options);
    env.PI_MODEL = runtime.getModels('anthropic')[0].id;
    return runtime;
  });
  const p = await proposal();
  const root=await proposal(request({spec_version:'2.0'}));
  const parent={run_id:'parent-2',engine:'mode_eme',device_pack:'mmi_splitter',candidate_results:[{candidate_id:'a',corner_id:'nominal',metrics_map:{IL_max_db:4},failed_gates:['insufficient_eme_modes']}]};
  const repair={parent_run_id:'parent-2',simulation_valid:false,setup_issues:['insufficient_eme_modes'],recommended_action:'fix_setup',solver_settings:{num_modes:32}};
  const calls=derived?[
    ['read_simulation_contract',{}],['read_result_summary',{}],['read_physics_diagnostics',{}],
    ['diagnose_and_propose_next',{diagnosis:{...repair,recommended_action:'parameter_tuning'}}],
    ['diagnose_and_propose_next',{diagnosis:repair}]
  ]:[['read_simulation_contract',{}],['propose_experiment',{summary:root.summary,spec:root.spec}]];
  let turns = 0;
  t.mock.method(sdk.ModelRuntime.prototype, 'streamSimple', (model: any, context: any) => {
    const serialized = JSON.stringify(context);
    assert(!serialized.includes(env.PI_API_KEY));
    assert(!serialized.includes(env.HARNESS_TOKEN));
    const expectedTools = ['propose_experiment', 'read_simulation_contract'];
    if (derived) expectedTools.push('read_result_summary');
    if(!v2)assert.deepEqual(ai.getCurrentTools(context.messages).map((tool: any) => tool.name).sort(), expectedTools.sort());
    turns++;
    const submitTurn = v2?calls.length:derived ? 3 : 2;
    if (!v2 && derived && turns === submitTurn) {
      const evidence = context.messages.find((m: any) => m.role === 'toolResult' && m.toolName === 'read_result_summary');
      assert.deepEqual(JSON.parse(evidence.content[0].text), parentEvidence);
    }
    const call=calls[turns-1];
    const content = v2 && call ? [{type:'toolCall',id:'v2-'+turns,name:call[0],arguments:call[1]}] : turns === 1
      ? [{ type: 'toolCall', id: 'read-1', name: 'read_simulation_contract', arguments: {} }]
      : derived && turns === 2
        ? [{ type: 'toolCall', id: 'parent-1', name: 'read_result_summary', arguments: {} }]
      : turns === submitTurn
        ? [{ type: 'toolCall', id: 'propose-1', name: 'propose_experiment', arguments: { summary: p.summary, spec: p.spec } }]
        : [{ type: 'text', text: 'The typed proposal has been submitted.' }];
    const stopReason = turns <= submitTurn ? 'toolUse' : 'stop';
    const message = { role: 'assistant', content, api: model.api, provider: model.provider, model: model.id, usage: { input: 1, output: 1, cacheRead: 0, cacheWrite: 0, totalTokens: 2, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } }, stopReason, timestamp: Date.now() };
    const stream = ai.createAssistantMessageEventStream();
    stream.push({ type: 'start', partial: message });
    stream.push({ type: 'done', reason: stopReason, message });
    return stream;
  });
  const result = await new PlannerService(env, { adapters: [new PiAdapter(env)] }).plan(v2?parseRequest(request({runtime:'pi',spec_version:'2.0',...(derived?{parent_evidence:parent as any,frozen_spec:root.spec as any}:{})})):request({ runtime: 'pi', parent_evidence: derived ? parentEvidence : undefined }));
  if(v2){
    assert.deepEqual(result.spec,derived?{...root.spec,solver_settings:{num_modes:32}}:root.spec);
    return;
  }
  assert.equal(result.runtime, 'pi');
  assert.equal(result.spec.max_trials, 12);
  assert.equal(turns, derived ? 4 : 3);
});
}

test('HTTP service authenticates, bounds payloads, and returns a usable plan', async () => {
  const server = createHarnessServer(new PlannerService({}), 'test-shared-service-secret');
  server.listen(0, '127.0.0.1'); await once(server, 'listening');
  const address = server.address(); assert(address && typeof address !== 'string');
  const base = `http://127.0.0.1:${address.port}`;
  const auth = { Authorization: 'Bearer test-shared-service-secret', 'Content-Type': 'application/json' };
  try {
    assert.equal((await fetch(`${base}/health`)).status, 200);
    assert.equal((await fetch(`${base}/v1/runtimes`)).status, 401);
    const runtimes = await fetch(`${base}/v1/runtimes`, { headers: auth });
    assert.equal(runtimes.status, 200); assert.equal((await runtimes.json() as any[]).length, 2);
    assert.equal((await fetch(`${base}/v1/plan`, { method: 'POST', headers: { ...auth, Origin: 'https://evil.example' }, body: JSON.stringify(request()) })).status, 403);
    assert.equal((await fetch(`${base}/v1/plan`, { method: 'POST', headers: auth, body: 'invalid json' })).status, 400);
    assert.equal((await fetch(`${base}/v1/plan`, { method: 'POST', headers: auth, body: JSON.stringify({ ...request(), request: 'a'.repeat(300_000) }) })).status, 413);
    const res = await fetch(`${base}/v1/plan`, { method: 'POST', headers: auth, body: JSON.stringify(request()) });
    assert.equal(res.status, 200);
    const result: any = await res.json(); assert.equal(result.spec.execution_mode, 'demo');
  } finally { await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve())); }
});


test('scoped Pi domain round: inspect, diagnose, optimize, learned evidence, preserves frozen spec', async () => {
  const spec=(await proposal()).spec;
  const q=request({runtime:'pi',project_id:'project-a',frozen_spec:spec,parent_evidence:{run_id:'parent',status:'completed',execution_mode:'demo'}});
  const d=createDomainTools(q,new AbortController().signal,{
    async inspect(id) {
      if(id!=='parent')throw new Error('scope denied');
      return {run_id:id,parent_run_id:'',status:'completed',history:[{width_um:2,score:2,physics_status:'screened'}],lessons:[],diagnostics:{worst_paired_wavelength_nm:1550}};
    },
    async suggest(history,n) {
      assert.deepEqual(history,[{width_um:2,score:2,physics_status:'screened'}]);
      assert.equal(n,1);
      return [{widths_um:[2.1],predicted_mean:2.3,uncertainty:0.1,reason:'fixture'}];
    },
  });
  const call=async (name:string,args:unknown)=>d.tools.find(x=>x.name===name)!.execute('call',args);
  await call('read_simulation_contract',{});
  await assert.rejects(call('inspect_run',{run_id:'foreign'}),/scope denied/);
  await call('inspect_run',{run_id:'parent'});
  const found=await call('read_physics_diagnostics',{run_id:'parent'});
  assert.match((await call('read_lessons',{run_id:'parent'})).content[0].text,/lessons/);
  assert.match(found.content[0].text,/1550/);
  await call('propose_next_experiment',{parent_run_id:'parent',count:1});
  assert.deepEqual(d.result().spec.wavelength_nm,spec.wavelength_nm);
  assert.deepEqual(d.result().spec.widths_um,[2.1]);
  assert.equal(d.result().spec.max_trials,3);
});


test('v2 FDTD ripple trap blocks tuning and valid evidence invokes bounded optimizer',async()=>{
  const {createV2Tools}=await import('../src/v2.js');
  const root=await proposal(request({spec_version:'2.0'}));
  for(const invalid of [true,false]){
    const frozen_spec={...root.spec,engine:'fdtd'};
    const parent_evidence={run_id:'parent-7',engine:'fdtd',device_pack:'mmi_splitter',candidate_results:[
      {candidate_id:'a',corner_id:'nominal',metrics_map:{IL_max_db:4,auto_shutoff_level:invalid?.01:.000001},failed_gates:invalid?['spectral_ripple']:[]}
    ]};
    const domain=await createV2Tools(parseRequest({...request(),spec_version:'2.0',frozen_spec,parent_evidence}),new AbortController().signal);
    const call=(name:string,args={})=>domain.tools.find(x=>x.name===name)!.execute('id',args);
    const tuning={diagnosis:{parent_run_id:'parent-7',simulation_valid:true,setup_issues:[],recommended_action:'parameter_tuning',
      bottlenecks:['loss'],loss_attribution:'Possible radiation',hypothesis:'parent-7 IL_max_db=4 shorter MMI should reduce radiation and IL'}};
    await call('read_simulation_contract');
    await assert.rejects(call('diagnose_and_propose_next',tuning));
    await call('read_result_summary');
    await call('read_physics_diagnostics');
    if(invalid){
      await assert.rejects(call('diagnose_and_propose_next',tuning));
      await call('diagnose_and_propose_next',{diagnosis:{parent_run_id:'parent-7',simulation_valid:false,setup_issues:['ripple'],recommended_action:'fix_setup',solver_settings:{simulation_time_fs:4000}}});
      assert.deepEqual(domain.result().spec,{...frozen_spec,solver_settings:{simulation_time_fs:4000}});
    }else{
      await call('diagnose_and_propose_next',tuning);
      assert.equal(domain.result().spec.max_trials,12);
    }
  }
});
