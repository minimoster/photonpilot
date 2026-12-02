import { Type } from 'typebox';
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
    source_asset_id: Type.Optional(Type.Union([Type.String(), Type.Null()])),
    assumptions: Type.Array(Type.String({ minLength: 1, maxLength: 1000 }), { maxItems: 20 }),
  }, { additionalProperties: false }),
}, { additionalProperties: false });

/** Domain tools only manipulate in-memory proposals; they never execute a solver. */
export function createDomainTools(request: PlanRequest, signal: AbortSignal) {
  let accepted: PlanResponse | undefined;
  let reads = 0;
  let proposals = 0;
  let evidenceRead = false;
  const parent = request.parent_evidence;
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
    {
      name: 'propose_experiment', label: 'Validate experiment proposal',
      description: 'Validate and submit one complete experiment proposal under the immutable contract. Validation failures must be corrected. No simulation is started by this tool.',
      parameters: proposalParameters,
      executionMode: 'sequential' as const,
      execute: async (_toolCallId: string, args: unknown) => {
        signal.throwIfAborted();
        if (reads === 0) throw new HarnessError('CONTRACT_REQUIRED', 'Read the authorized simulation contract first');
        if (parent && !evidenceRead) throw new HarnessError('EVIDENCE_REQUIRED', 'Read the parent result summary first');
        if (++proposals > 3) throw new HarnessError('TOOL_BUDGET', 'Proposal correction budget exhausted');
        accepted = parseResponse(args, request);
        return { content: [{ type: 'text' as const, text: JSON.stringify({ accepted: true, planned_trials: accepted.spec.widths_um.length * 3, requires_control_plane_validation: true }) }], details: { accepted: true } };
      },
    },
  ];
  return {
    tools,
    result: () => { if (!accepted) throw new HarnessError('NO_PROPOSAL', 'Pi did not submit a valid experiment through propose_experiment', 502); return structuredClone(accepted); },
    counts: () => ({ reads, proposals }),
  };
}
