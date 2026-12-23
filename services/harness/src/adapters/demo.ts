import {demoV2} from "../v2.js";
import type { PlannerAdapter, PlanRequest, PlanResponse, RuntimeStatus } from '../types.js';

export class DemoAdapter implements PlannerAdapter {
  id = 'demo' as const;
  status(): RuntimeStatus { return { id: this.id, name: 'Demo · 离线规划', available: true, detail: '固定模板规划；不调用模型。演示求解结果必须标为 analytic-demo。' }; }
  async plan(request: PlanRequest, signal: AbortSignal): Promise<PlanResponse> {
    signal.throwIfAborted();
    if(request.spec_version==="2.0")return demoV2(request);
    const widths = [1.35, 1.5, 1.75, 2].slice(0, Math.min(4, Math.floor(request.budget.max_trials / 3)));
    const assumptions = [
      '离线规划器使用固定 MZI 模板，不从自然语言推断任意器件。',
      '1500–1600 nm、200 μm 臂长及 ER/IL 目标来自演示模板，不是论文提取或实测结果。',
      '目标端口固定 P3；单臂误差角点沿用名义驱动；此方案未包含真实热光标定。',
    ];
    if (request.workflow === 'reproduce') assumptions.push('当前只有资料元数据，全文解析和论文忠实复现尚未实现。');
    const parent = request.parent_evidence;
    if (parent) {
      const evidence = parent.result
        ? `${parent.result.provenance} / ${parent.result.validation_status}，记录了 ${parent.result.metrics.length} 个宽度的指标`
        : `派生时状态为 ${parent.status}，没有已归档指标`;
      assumptions.push(`父实验 ${parent.run_id}：${evidence}。本轮离线规划使用固定采样模板。`);
    }
    if (request.frozen_spec) {
      return {runtime:'demo',summary:'离线固定对照：只改变候选臂宽，保留父实验的冻结条件。',spec:{...request.frozen_spec,widths_um:widths,max_trials:3*widths.length,...(request.frozen_spec.fidelity_tier?{max_cost_units:3*widths.length*({L0_analytic:1,L1_fast_physics:10,L2_high_fidelity_lumerical:100}[request.frozen_spec.fidelity_tier])}:{}),assumptions}};
    }
    return {
      runtime: 'demo',
      summary: `已建立 ${widths.length} 个臂宽、每个 3 个工艺角点的模板实验计划（共 ${widths.length * 3} 次）。${request.execution_mode === 'demo' ? '运行将生成明确标注的解析演示数据。' : '实际求解需要配置并验证本地 Lumerical 适配器。'}`,
      spec: {
        version: '1.0', template: 'mzi-width-sweep', wavelength_nm: { start: 1500, stop: 1600, points: 101 },
        widths_um: widths, arm_length_um: 200, width_error_nm: 10, input_mode: 'TE0',
        metric: 'output_contrast', drive_policy: 'fixed_nominal',
        goals: { nominal_er_db: 30, max_delta_er_db: 5, max_il_db: 1 },
        max_trials: widths.length * 3, execution_mode: request.execution_mode,
        ...(request.source_asset_id ? { source_asset_id: request.source_asset_id } : {}), assumptions,
      },
    };
  }
}
