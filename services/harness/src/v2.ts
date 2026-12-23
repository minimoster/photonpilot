import { Type, type TSchema } from 'typebox';
import { Check } from 'typebox/value';
import { offlineV2 } from './evidence-io.js';
import { validateV2, v2Schema } from './schema.js';
import { HarnessError, type PlanRequest, type PlanResponse, type SpecV2 } from './types.js';
type Pack = {
    supported_engines: string[];
    builder_ids: string[];
    supported_stacks: string[];
};
const closed = { additionalProperties: false };
const empty = Type.Object({}, closed);
const text = Type.String({ minLength: 1, maxLength: 800 });
const diagnosis = Type.Object({
    parent_run_id: text, simulation_valid: Type.Boolean(), setup_issues: Type.Array(text, { maxItems: 16 }),
    recommended_action: Type.Union(['fix_setup', 'mesh_convergence', 'parameter_tuning', 'promote_solver', 'export_cml'].map(v => Type.Literal(v))),
    solver_settings: Type.Optional(Type.Unsafe(v2Schema.properties.solver_settings)),
    engine: Type.Optional(text), bottlenecks: Type.Optional(Type.Array(text, { minItems: 1, maxItems: 16 })),
    loss_attribution: Type.Optional(text), hypothesis: Type.Optional(text)
}, closed);
function reject(message: string): never { throw new HarnessError('INVALID_PLAN', message); }
export async function createV2Tools(r: PlanRequest, signal: AbortSignal) {
    const packs = await offlineV2('list_device_packs', {}, signal) as Record<string, Pack>;
    const parent = r.parentV2;
    const frozen = r.frozenV2;
    let read = false, seen = false, checked = false, accepted: PlanResponse | undefined, attempts = 0;
    const gates = [...new Set(parent?.candidate_results.flatMap(row => row.failed_gates))];
    const faults = gates.filter(g => /converg|shutoff|ripple|insufficient.*mode|boundary|passiv|truncat|diverg/i.test(g));
    for (const row of parent?.candidate_results ?? []) {
        const m = row.metrics_map;
        if ((m.auto_shutoff_level ?? 0) > Number(frozen?.solver_settings?.auto_shutoff_min ?? 1e-5))
            faults.push('auto_shutoff');
        if ((m.spectral_ripple_db ?? 0) > (m.ripple_limit_db ?? Infinity))
            faults.push('spectral_ripple');
        if ((m.num_modes ?? Infinity) < (m.required_modes ?? 0))
            faults.push('insufficient_eme_modes');
        if ((m.boundary_truncated ?? 0) > 0)
            faults.push('boundary_truncation');
        if ((m.total_output_power_ratio ?? 0) > 1.001)
            faults.push('passivity');
    }
    function submit(spec: SpecV2, summary: string) {
        const s = validateV2(spec, r);
        const p = packs[s.device_pack];
        if (!p?.supported_engines.includes(s.engine) || (s.project_source.builder_id && !p.builder_ids.includes(s.project_source.builder_id)) || (s.project_source.stack_id && !p.supported_stacks.includes(s.project_source.stack_id)))
            reject('Unsupported engine, stack or builder');
        accepted = { runtime: r.runtime, spec: s, summary };
        return { accepted: true, require_review: true, planned_trials: s.max_trials };
    }
    function tool(name: string, description: string, parameters: TSchema, fn: (a: any) => unknown) {
        return { name, label: name, description, parameters, executionMode: 'sequential' as const, execute: async (_id: string, a: unknown) => {
                signal.throwIfAborted();
                if (!Check(parameters, a) || accepted || (!read && name !== 'read_simulation_contract'))
                    reject('Read contract first and supply typed arguments');
                return { content: [{ type: 'text' as const, text: JSON.stringify(await fn(a)) }], details: {} };
            } };
    }
    const tools = [
        tool('read_simulation_contract', 'Read immutable scope and supported engines', empty, () => {
            read = true;
            return { templates: ['mzi-width-sweep', 'universal-lumerical-v2'], v1: 'fixed_nominal TE0', engines: v2Schema.properties.engine.enum, device_packs: Object.keys(packs), budget: r.budget, execution_mode: r.execution_mode, source_asset_id: r.source_asset_id, assets: r.assets, manifest_asset_id: r.project_manifest?.asset_id, require_review: true, solver_launch: false };
        }),
        tool('inspect_project_manifest', 'Read authorized associated manifest metadata only', empty, () => r.project_manifest ?? null),
        tool('read_device_playbook', 'Read supported engines, parameter mappings and symptom to knob rules', Type.Object({ device_pack: text }, closed), a => Object.hasOwn(packs, a.device_pack) ? packs[a.device_pack] : reject('Unknown pack')),
    ];
    if (parent && frozen) {
        tools.push(tool('read_result_summary', 'Read direct parent and frozen geometry', empty, () => {
            seen = true;
            return { parent, frozen };
        }), tool('read_physics_diagnostics', 'Read failing gates before diagnosis', empty, () => {
            if (!seen)
                reject('Read parent first');
            checked = true;
            return { gates, faults };
        }), tool('diagnose_and_propose_next', 'Submit setup repair or a testable physical hypothesis citing parent ID and metric=value', Type.Object({ diagnosis }, closed), async ({ diagnosis: d }) => {
            if (!checked || ++attempts > 3 || d.parent_run_id !== parent.run_id)
                reject('Read direct parent and gates first');
            const spec = structuredClone(frozen);
            const action = d.recommended_action;
            const settings = d.solver_settings ?? {};
            if (!d.simulation_valid || faults.length || d.setup_issues.length) {
                if (d.simulation_valid || !d.setup_issues.length || action !== 'fix_setup' || !Object.keys(settings).some(k => settings[k] !== spec.solver_settings?.[k]) || d.engine || d.hypothesis || d.loss_attribution || d.bottlenecks)
                    reject('Fix setup only; freeze geometry');
                spec.solver_settings = { ...spec.solver_settings, ...settings };
            }
            else {
                if (!d.bottlenecks || !d.loss_attribution || !d.hypothesis?.includes(parent.run_id) || !parent.candidate_results.some(row => Object.entries(row.metrics_map).some(([k, v]) => d.hypothesis.split(/[,;\s]+/).includes(k + '=' + v))))
                    reject('Cite a measured parent metric=value and physical hypothesis');
                if (action === 'parameter_tuning') {
                    const history = frozen.candidates.map(c => {
                        const rows = parent.candidate_results.filter(x => x.candidate_id === c.id);
                        const metrics = Object.fromEntries(frozen.goals_v2.flatMap(g => {
                            const values = rows.map(x => x.metrics_map[g.metric]);
                            return values.length && values.every(Number.isFinite) ? [[g.metric, (g.comparator === 'lte' ? Math.max : Math.min)(...values as number[])]] : [];
                        }));
                        return { values: c.values, metrics, failed_gates: rows.flatMap(x => x.failed_gates), engine: frozen.engine };
                    });
                    const parameters = spec.parameters.map(p => {
                        const offsets = spec.corners.map(c => c.offsets[p.name] ?? 0);
                        return { ...p, bounds: [p.bounds[0] - Math.min(...offsets), p.bounds[1] - Math.max(...offsets)] };
                    });
                    const result = await offlineV2('suggest_v2_candidates', { parameters, history, goals_v2: spec.goals_v2, budget: Math.min(12, Math.floor(r.budget.max_trials / spec.corners.length)), seed: 42 }, signal) as Pick<SpecV2, 'candidates'>;
                    spec.candidates = result.candidates;
                    spec.max_trials = spec.candidates.length * spec.corners.length;
                }
                else if (action === 'mesh_convergence') {
                    spec.solver_settings = { ...spec.solver_settings, mesh_accuracy: Number(spec.solver_settings?.mesh_accuracy ?? 2) + 1 };
                }
                else if (action === 'promote_solver' && !gates.length && frozen.engine.startsWith('mode_') && ['fdtd', 'interconnect'].includes(d.engine)) {
                    spec.engine = d.engine;
                }
                else if (action !== 'export_cml' || gates.length)
                    reject('Unsupported or unsafe action');
            }
            return submit(spec, JSON.stringify(d));
        }));
    }
    else
        tools.push(tool('propose_experiment', 'Submit complete v2 proposal', Type.Object({ summary: text, spec: Type.Unsafe(v2Schema) }, closed), a => submit(a.spec, a.summary)));
    return { tools, result: () => accepted ?? reject('No accepted v2 proposal') };
}
export function demoV2(r: PlanRequest): PlanResponse {
    const parent = r.parentV2;
    if (parent && !r.source_asset_id && r.execution_mode === 'demo' &&
        parent.engine === 'mode_eme' && parent.device_pack === 'mmi_splitter' && /interconnect/i.test(r.request)) {
        const model = r.assets?.find(a => a.run_id === parent.run_id && a.name.endsWith('.sparam'));
        const loss = parent.candidate_results[0]?.metrics_map.IL_max_db;
        if (!model?.sha256 || !Number.isFinite(loss) || parent.candidate_results.some(row => row.failed_gates.length))
            return reject('Repair parent gates or supply a parent compact model before promotion');
        return { runtime: 'demo', summary: 'analytic-demo / demo_only. Tier-1 no reported failures, convergence unverified. Tier-2 ' +
            parent.run_id + ' IL_max_db=' + loss + '. Test whether coupling permits ring FSR >= 2 nm.', spec: validateV2({
            version: '2.0', template: 'universal-lumerical-v2', engine: 'interconnect', device_pack: 'microring_resonator',
            execution_mode: 'demo', max_trials: 1, wavelength_nm: {start:1540,stop:1560,points:21},
            project_source: {mode:'parameterized_builder',builder_id:'add_drop_ring',stack_id:'soi_220nm'},
            parameters: [
                {name:'radius_um',target_object:'ring_wg',property:'radius',unit:'um',bounds:[3,200]},
                {name:'kappa',target_object:'coupler_1',property:'coupling coefficient 1',unit:'1',bounds:[0.01,0.95]}
            ],
            candidates:[{id:'ring',values:{radius_um:15,kappa:0.22}}], corners:[{id:'nominal',offsets:{}}],
            goals_v2:[{id:'fsr',metric:'fsr_nm',comparator:'gte',threshold:2}],
            upstream_artifacts:[{role:'sparam_compact_model',asset_id:model.id,sha256:model.sha256}]
        }, r) };
    }
    if (r.parentV2 || r.source_asset_id || r.execution_mode !== 'demo')
        reject('Offline v2 example requires a demo builder root');
    return { runtime: 'demo', summary: 'analytic-demo / demo_only MMI example', spec: validateV2({
            version: '2.0', template: 'universal-lumerical-v2', engine: 'mode_eme', device_pack: 'mmi_splitter', execution_mode: 'demo', max_trials: 1,
            wavelength_nm: { start: 1500, stop: 1600, points: 101 }, project_source: { mode: 'parameterized_builder', builder_id: 'mmi_splitter', stack_id: 'soi_220nm' },
            parameters: [{ name: 'mmi_length', target_object: 'mmi_body', property: 'x span', unit: 'um', bounds: [5, 250] }], candidates: [{ id: 'a', values: { mmi_length: 32.5 } }], corners: [{ id: 'nominal', offsets: {} }], goals_v2: [{ id: 'loss', metric: 'IL_max_db', comparator: 'lte', threshold: 3.6 }]
        }, r) };
}
