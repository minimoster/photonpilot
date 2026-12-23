export { createV2Tools } from './v2.js';
import { Type } from 'typebox';
import { createEvidenceIO, type EvidenceIO, type Inspection } from './evidence-io.js';
import { parseResponse } from './schema.js';
import type { PlanRequest, PlanResponse } from './types.js';
import { HarnessError } from './types.js';

const finite = Type.Number();
export const proposalParameters = Type.Object({
  summary: Type.String({ minLength: 1, maxLength: 4000 }),
  spec: Type.Object({
    version: Type.Literal('1.0'), template: Type.Literal('mzi-width-sweep'),
    wavelength_nm: Type.Object({ start: finite, stop: finite, points: Type.Integer({ minimum: 3, maximum: 2001 }) }, { additionalProperties: false }),
    widths_um: Type.Array(Type.Number({ minimum: 0.3, maximum: 10 }), { minItems: 1, maxItems: 12 }),
    arm_length_um: finite, width_error_nm: finite,
    input_mode: Type.Literal('TE0'), metric: Type.Literal('output_contrast'), drive_policy: Type.Literal('fixed_nominal'),
    goals: Type.Object({ nominal_er_db: finite, max_delta_er_db: finite, max_il_db: finite }, { additionalProperties: false }),
    max_trials: Type.Integer({ minimum: 3, maximum: 120 }),
    execution_mode: Type.Union([Type.Literal('demo'), Type.Literal('lumerical')]),
    fidelity_tier: Type.Optional(Type.Union([Type.Literal('L0_analytic'),Type.Literal('L1_fast_physics'),Type.Literal('L2_high_fidelity_lumerical')])),
    max_cost_units: Type.Optional(Type.Integer({minimum:1,maximum:1000000})),
    source_asset_id: Type.Optional(Type.Union([Type.String(), Type.Null()])),
    assumptions: Type.Array(Type.String({ minLength: 1, maxLength: 1000 }), { maxItems: 20 }),
  }, { additionalProperties: false }),
}, { additionalProperties: false });

/** Domain tools only manipulate in-memory proposals; they never execute a solver. */
export function createDomainTools(request: PlanRequest, signal: AbortSignal, io?: EvidenceIO) {
  let accepted: PlanResponse | undefined;
  let reads = 0;
  let proposals = 0;
  let evidenceRead = false;
  const parent = request.parent_evidence;
  const frozen=request.frozen_spec;
  const scoped=Boolean(parent&&frozen&&request.project_id);
  const evidence=io??createEvidenceIO(request,signal);
  let inspected:Inspection|undefined, diagnosed=false;
  const idArgs=Type.Object({run_id:Type.String({minLength:1,maxLength:128})},{additionalProperties:false});
  const response=(value:unknown)=>({content:[{type:'text' as const,text:JSON.stringify(value)}],details:{}});
  function ensureID(args:unknown) {
    signal.throwIfAborted();
    const obj=args as {run_id?:unknown};
    if (!obj || Object.keys(obj).length!==1 || typeof obj.run_id!=='string'|| !/^[A-Za-z0-9_-]{1,128}$/.test(obj.run_id)) throw new HarnessError('INVALID_RUN','Expected one valid run_id');
    return obj.run_id;
  }
  const tools = [
    {
      name: 'read_simulation_contract', label: 'Read simulation contract',
      description: 'Read the authorized template, immutable execution policy, budget and source metadata before proposing an experiment.',
      parameters: Type.Object({}, { additionalProperties: false }),
      executionMode: 'sequential' as const,
      execute: async () => {
        signal.throwIfAborted();
        if (++reads > 2) throw new HarnessError('TOOL_BUDGET', 'Contract read budget exhausted');
        const contract = {
          template: 'mzi-width-sweep', mode: request.execution_mode,
          source_asset_id: request.source_asset_id ?? null, assets_metadata_only: request.assets ?? [],
          max_trials: request.budget.max_trials, corners_per_width: 3,
          immutable: { input_mode: 'TE0', metric: 'output_contrast', drive_policy: 'fixed_nominal', desired_port: 'P3' },
          implementation_scope: 'MZI width-sweep planning with host-provided evidence. No paper text extraction or solver execution.',
          ...(parent ? { parent_run_id: parent.run_id } : {}),
          defaults: { wavelength_nm: { start: 1500, stop: 1600, points: 101 }, widths_um: [1.35, 1.5, 1.75, 2], arm_length_um: 200, width_error_nm: 10, goals: { nominal_er_db: 30, max_delta_er_db: 5, max_il_db: 1 } },
        };
        return { content: [{ type: 'text' as const, text: JSON.stringify(contract) }], details: { read: true } };
      },
    },
    ...(parent ? [{
      name: 'read_result_summary', label: 'Read parent experiment evidence',
      description: 'Read the fixed direct parent snapshot for this plan. Result metrics are available only when recorded at derivation.',
      parameters: Type.Object({}, { additionalProperties: false }),
      executionMode: 'sequential' as const,
      execute: async () => {
        signal.throwIfAborted();
        if (evidenceRead) throw new HarnessError('TOOL_BUDGET', 'Parent evidence was already read');
        evidenceRead = true;
        return { content: [{ type: 'text' as const, text: JSON.stringify(parent) }], details: { run_id: parent.run_id } };
      },
    }] : []),
    ...(scoped ? [
      {name:'inspect_run',label:'Inspect scoped run',description:'Read only the Go-authorized ancestor run and its evidence',parameters:idArgs,executionMode:'sequential' as const,
        execute:async (_id:string,args:unknown)=>{
          const id=ensureID(args); inspected=await evidence.inspect(id);diagnosed=false;
          const {history:_history,lessons:_lessons,diagnostics:_diagnostics,...view}=inspected;
          return response(view);
        }},
      {name:'read_physics_diagnostics',label:'Read physics diagnostics',description:'Read worst paired wavelength and failing gates for a previously inspected run',parameters:idArgs,executionMode:'sequential' as const,
        execute:async (_id:string,args:unknown)=>{
          const id=ensureID(args);if(!inspected||inspected.run_id!==id)throw new HarnessError('EVIDENCE_REQUIRED','Inspect this run first');
          diagnosed=true;
          return response({run_id:id,diagnostics:inspected.diagnostics??null,heldout_corner:inspected.evidence_bundle?.gates.find(g=>g.gate_id==='heldout_corner_check')??null,failing_gates:inspected.evidence_bundle?.gates.filter(g=>g.status==='fail'||g.status==='needs_review')??[],gaps:'Absent telemetry and unmeasured corners are hypotheses, not solved facts'});
        }},
      {name:'read_lessons',label:'Read evidence-backed lessons',description:'Read persisted lessons for the inspected lineage only',parameters:idArgs,executionMode:'sequential' as const,
        execute:async (_id:string,args:unknown)=>{
          const id=ensureID(args);
          if(!inspected||inspected.run_id!==id)throw new HarnessError('EVIDENCE_REQUIRED','Inspect this run first');
          return response({run_id:id,lessons:inspected.lessons});
        }},
      {name:'propose_next_experiment',label:'Propose bounded next experiment',description:'Use the deterministic optimizer to propose width candidates; Go retains approval and budgets',parameters:Type.Object({parent_run_id:Type.String({minLength:1,maxLength:128}),count:Type.Integer({minimum:1,maximum:12})},{additionalProperties:false}),executionMode:'sequential' as const,
        execute:async (_id:string,args:unknown)=>{
          signal.throwIfAborted();
          const a=args as {parent_run_id:string;count:number};
          if(!a||Object.keys(a).length!==2||!Number.isInteger(a.count)||a.count<1||a.count>12||a.count*3>request.budget.max_trials||a.parent_run_id!==parent?.run_id)throw new HarnessError('INVALID_PLAN','Parent or trial count is outside the approved scope');
          if(!frozen||!inspected||inspected.run_id!==a.parent_run_id||!diagnosed||!reads)throw new HarnessError('EVIDENCE_REQUIRED','Read the contract, inspect the direct parent, then read its diagnostics');
          if(++proposals>3)throw new HarnessError('TOOL_BUDGET','Proposal correction budget exhausted');
          const candidates=await evidence.suggest(inspected.history,a.count);
          const widths_um=candidates.map(c=>c.widths_um[0]);
          const summary='父实验 '+a.parent_run_id+'；确定性优化器仅建议臂宽，所有冻结条件保持不变，预测与缺失物理项待验证。';
          accepted=parseResponse({summary,spec:{...frozen,widths_um,max_trials:3*widths_um.length,...(frozen.fidelity_tier?{max_cost_units:3*widths_um.length*({L0_analytic:1,L1_fast_physics:10,L2_high_fidelity_lumerical:100}[frozen.fidelity_tier])}:{}),assumptions:[summary]}},request);
          return response({parent_run_id:a.parent_run_id,requires_review:true,candidates});
        }},
    ] : []),
    {
      name: 'propose_experiment', label: 'Validate experiment proposal',
      description: 'Validate and submit one complete experiment proposal under the immutable contract. Validation failures must be corrected. No simulation is started by this tool.',
      parameters: proposalParameters,
      executionMode: 'sequential' as const,
      execute: async (_toolCallId: string, args: unknown) => {
        signal.throwIfAborted();
        if (scoped) throw new HarnessError('FROZEN_PLAN','Budgeted derived runs must use propose_next_experiment');
        if (reads === 0) throw new HarnessError('CONTRACT_REQUIRED', 'Read the authorized simulation contract first');
        if (parent && !evidenceRead) throw new HarnessError('EVIDENCE_REQUIRED', 'Read the parent result summary first');
        if (++proposals > 3) throw new HarnessError('TOOL_BUDGET', 'Proposal correction budget exhausted');
        accepted = parseResponse(args, request);
        return { content: [{ type: 'text' as const, text: JSON.stringify({ accepted: true, planned_trials: accepted.spec.max_trials, requires_control_plane_validation: true }) }], details: { accepted: true } };
      },
    },
  ];
  return {
    tools,
    result: () => { if (!accepted) throw new HarnessError('NO_PROPOSAL', 'Pi did not submit a valid experiment through propose_experiment', 502); return structuredClone(accepted); },
    counts: () => ({ reads, proposals }),
  };
}
