import { useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, CircleDashed, ClipboardCheck, Cpu, FileCode2, LockKeyhole, Pencil, Play, Plus, Trash2, TriangleAlert, Undo2 } from 'lucide-react';
import {
  ENGINE_META,
  isSpecV2,
  STACK_LABELS,
  statusNames,
  workerSupportsEngine,
  type CandidateTuple,
  type CornerDef,
  type GoalV2,
  type ParameterDef,
  type ParentEvidence,
  type Run,
  type SolverSettings,
  type Spec,
  type SpecV2,
  type WorkerStatus,
} from '../types';
import { tryParseAgentDiagnosis, validateSpecV2Draft } from '../lab-data';

type Fields = { start: string; stop: string; points: string; widths: string; length: string; error: string; er: string; delta: string; il: string };
const fieldsFrom = (spec: Spec): Fields => ({ start: String(spec.wavelength_nm.start), stop: String(spec.wavelength_nm.stop), points: String(spec.wavelength_nm.points), widths: spec.widths_um.join(', '), length: String(spec.arm_length_um), error: String(spec.width_error_nm), er: String(spec.goals.nominal_er_db), delta: String(spec.goals.max_delta_er_db), il: String(spec.goals.max_il_db) });
const fieldLabels: Record<keyof Fields, string> = { start: '起始波长 / nm', stop: '截止波长 / nm', points: '波长采样点', widths: '候选臂宽 / μm', length: '干涉臂长 / μm', error: '单臂偏差 / nm', er: '名义对比度下限 / dB', delta: '对比度变化上限 / dB', il: '名义 IL 上限 / dB' };

function reviewedSpec(original: Spec, fields: Fields, budget: number): { spec?: Spec; error?: string } {
  if (Object.values(fields).some(value => !value.trim())) return { error: '请完整填写计划参数。' };
  const start = Number(fields.start), stop = Number(fields.stop), points = Number(fields.points);
  const widths = fields.widths.split(/[,，、;；\s]+/).filter(Boolean).map(Number);
  const length = Number(fields.length), error = Number(fields.error), er = Number(fields.er), delta = Number(fields.delta), il = Number(fields.il);
  if (![start, stop, points, ...widths, length, error, er, delta, il].every(Number.isFinite)) return { error: '参数必须是有限数值，臂宽请用逗号分隔。' };
  if (start < 200 || start > 10000 || stop > 10000 || stop < start + 0.01) return { error: '波长须在 200–10000 nm 内，截止值至少比起始值大 0.01 nm。' };
  if (!Number.isInteger(points) || points < 3 || points > 2001) return { error: '采样点须为 3–2001 的整数。' };
  if (widths.length < 1 || widths.length > 32 || widths.some(width => width < 0.1 || width > 20 || width - error / 1000 <= 0)) return { error: '请输入 1–32 个有效臂宽（0.1–20 μm），偏差后臂宽须为正值。' };
  if (widths.some((width, index) => widths.slice(0, index).some(previous => Math.abs(previous - width) <= 1e-5))) return { error: '候选臂宽不能重复。' };
  const trials = widths.length * 3;
  if (trials > budget) return { error: '每个臂宽需要 3 个工况，当前 ' + trials + ' 个工况超过预算 ' + budget + '。' };
  if (trials * points > 100000) return { error: '工况数 × 波长采样点不能超过 100000。' };
  if (length < 1 || length > 10000 || error < 0.01 || error > 100) return { error: '臂长须为 1–10000 μm；单臂偏差须为 0.01–100 nm。' };
  if ([er, delta, il].some(value => value < 0 || value > 100)) return { error: '对比度、变化量和 IL 目标须在 0–100 dB 范围内。' };
  return { spec: { ...original, wavelength_nm: { ...original.wavelength_nm, start, stop, points }, widths_um: widths, arm_length_um: length, width_error_nm: error, goals: { ...original.goals, nominal_er_db: er, max_delta_er_db: delta, max_il_db: il }, max_trials: trials } };
}

export function PlanSummary({ spec }: { spec: Spec }) {
  if (isSpecV2(spec)) {
    const src = spec.project_source;
    const sourceText = src.mode === 'uploaded_asset'
      ? `上传工程 ${src.asset_id}`
      : `${src.builder_id}${src.stack_id ? ' · ' + (STACK_LABELS[src.stack_id] || src.stack_id) : ''}`;
    const settingsEntries = Object.entries(spec.solver_settings ?? {}).filter(([, v]) => v !== undefined && v !== '');
    return <dl className="plan-summary">
      <div><dt>求解引擎</dt><dd>{ENGINE_META[spec.engine].label}</dd></div>
      <div><dt>器件包</dt><dd>{spec.device_pack}</dd></div>
      <div><dt>工程来源</dt><dd>{sourceText}</dd></div>
      {spec.wavelength_nm && <div><dt>波长网格</dt><dd>{spec.wavelength_nm.start}–{spec.wavelength_nm.stop}<small>nm</small> · {spec.wavelength_nm.points} 点</dd></div>}
      <div><dt>参数 / 候选</dt><dd>{spec.parameters.map(p => `${p.name}(${p.unit})`).join(', ')} · {spec.candidates.length} 组</dd></div>
      <div><dt>工况数量</dt><dd>{spec.candidates.length} × {spec.corners.length} = {spec.max_trials}{spec.fidelity_tier ? ` · ${spec.fidelity_tier}` : ''}</dd></div>
      <div><dt>工艺角点</dt><dd>{spec.corners.map(c => c.id).join(' / ')}</dd></div>
      {settingsEntries.length > 0 && <div><dt>求解器设置</dt><dd>{settingsEntries.map(([k, v]) => `${k}=${v}`).join(' · ')}</dd></div>}
      <div><dt>性能目标</dt><dd>{spec.goals_v2.map(g => `${g.metric} ${g.comparator === 'lte' ? '≤' : '≥'} ${g.threshold}${g.unit ? ' ' + g.unit : ''}`).join(' · ')}</dd></div>
      {!!spec.upstream_artifacts?.length && <div><dt>上游产物</dt><dd className="sha-list">{spec.upstream_artifacts.map(a => <span key={a.asset_id} className="sha-chip" title={a.sha256 || a.asset_id}>{a.role} · {a.asset_id.slice(0, 10)}{a.sha256 ? ` · ${a.sha256.slice(0, 8)}` : ''}</span>)}</dd></div>}
    </dl>;
  }
  return <dl className="plan-summary">
    <div><dt>波长范围</dt><dd>{spec.wavelength_nm.start}–{spec.wavelength_nm.stop}<small>nm</small></dd></div>
    <div><dt>臂宽候选</dt><dd>{spec.widths_um.join(' / ')}<small>μm</small></dd></div>
    <div><dt>干涉臂长</dt><dd>{spec.arm_length_um}<small>μm</small></dd></div>
    <div><dt>模式 / 偏差</dt><dd>{spec.input_mode} · ±{spec.width_error_nm}<small>nm</small></dd></div>
    <div><dt>工况数量</dt><dd>{spec.widths_um.length} × 3 = {spec.max_trials}</dd></div>
    <div><dt>驱动方式</dt><dd>{spec.drive_policy === 'fixed_nominal' ? '固定名义驱动' : spec.drive_policy}</dd></div>
    <div><dt>性能目标</dt><dd>ER ≥ {spec.goals.nominal_er_db}<small>dB</small></dd></div>
    <div><dt>变化 / 插损</dt><dd>ΔER ≤ {spec.goals.max_delta_er_db} · IL ≤ {spec.goals.max_il_db}<small>dB</small></dd></div>
  </dl>;
}

function PlanNoteCard({ summary }: { summary: string }) {
  const parsed = tryParseAgentDiagnosis(summary);
  if (!parsed) {
    return <section className="plan-card"><header><h3>Pi 规划说明</h3></header><p className="plan-note-copy">{summary}</p></section>;
  }
  return <section className="plan-card">
    <header>
      <h3>Pi 诊断与派生依据 <span>{parsed.recommended_action}</span></h3>
    </header>
    <div className="plan-diag-box">
      <div className={`plan-diag-tier ${parsed.simulation_valid ? 'ok' : 'warn'}`}>
        <strong>Tier-1 仿真有效性：</strong>{parsed.simulation_valid ? '有效' : '存在仿真设置问题'}
        {!!parsed.setup_issues.length && <ul>{parsed.setup_issues.map((issue, idx) => <li key={idx}>{issue}</li>)}</ul>}
      </div>
      {parsed.hypothesis && <p><strong>可证伪假设：</strong>{parsed.hypothesis}</p>}
      {parsed.loss_attribution && <p><strong>损耗/瓶颈归因：</strong>{parsed.loss_attribution}</p>}
      {!!parsed.bottlenecks?.length && <p><strong>瓶颈：</strong>{parsed.bottlenecks.join('；')}</p>}
    </div>
  </section>;
}

export function ParentResult({ evidence }: { evidence: ParentEvidence }) {
  if (evidence.engine || evidence.candidate_results) {
    const rows = evidence.candidate_results ?? [];
    const keys = [...new Set(rows.flatMap(r => Object.keys(r.metrics_map)))].slice(0, 4);
    return <details className="pi-details parent-result">
      <summary>父实验依据 (v2) <span>{rows.length ? `${rows.length} 条试验行` : '派生时无指标'}</span></summary>
      <p><code>{evidence.run_id}</code> · {statusNames[evidence.status]} · {evidence.engine ? ENGINE_META[evidence.engine].shortLabel : '—'} / {evidence.device_pack || '—'}</p>
      {evidence.provenance && <p>{evidence.provenance} · {evidence.validation_status}</p>}
      {rows.length > 0 ? <div className="parent-metrics"><table aria-label="父实验 v2 候选指标">
        <thead><tr><th>候选</th><th>角点</th>{keys.map(k => <th key={k}>{k}</th>)}<th>门禁</th></tr></thead>
        <tbody>{rows.map(row => <tr key={`${row.candidate_id}-${row.corner_id}`}>
          <th scope="row">{row.candidate_id}</th>
          <td>{row.corner_id}</td>
          {keys.map(k => <td key={k}>{Number.isFinite(row.metrics_map[k]) ? row.metrics_map[k].toFixed(3) : '—'}</td>)}
          <td>{row.failed_gates.length ? `否决(${row.failed_gates.length})` : row.numeric_passes ? '数值达标' : '未达标'}</td>
        </tr>)}</tbody>
      </table></div> : <p>创建此计划时，父实验没有已归档的候选指标。</p>}
    </details>;
  }
  const { result, conditions } = evidence;
  return <details className="pi-details parent-result">
    <summary>父实验依据 <span>{result ? result.metrics.length + ' 个候选宽度' : '派生时无指标'}</span></summary>
    <p><code>{evidence.run_id}</code> · {statusNames[evidence.status]}</p>
    {conditions && <>
      <p>{conditions.wavelength_nm.start}–{conditions.wavelength_nm.stop} nm（{conditions.wavelength_nm.points} 点） · 臂长 {conditions.arm_length_um} μm · 单臂偏差 ±{conditions.width_error_nm} nm</p>
      <p>父实验门槛（dB）　对比度 ≥ {conditions.goals.nominal_er_db}，变化 ≤ {conditions.goals.max_delta_er_db}，IL ≤ {conditions.goals.max_il_db}</p>
    </>}
    {result ? <>
      <p>{result.provenance} · {result.validation_status}</p>
      <div className="parent-metrics"><table aria-label="父实验候选指标">
        <thead><tr><th>宽度 μm</th><th>最低对比度</th><th>最大变化</th><th>最大 IL</th><th>达标</th></tr></thead>
        <tbody>{result.metrics.map(m => <tr key={m.width_um}><th scope="row">{m.width_um}</th><td>{m.er_min_db.toFixed(2)}</td><td>{m.er_change_max_db.toFixed(2)}</td><td>{m.il_max_db.toFixed(2)}</td><td>{m.passes ? '是' : '否'}</td></tr>)}</tbody>
      </table></div>
    </> : <p>创建此计划时，父实验没有已归档的候选指标。</p>}
  </details>;
}

function cloneSpecV2(spec: SpecV2): SpecV2 {
  return JSON.parse(JSON.stringify(spec)) as SpecV2;
}

function cleanSolverSettings(ss?: SolverSettings): SolverSettings | undefined {
  if (!ss) return undefined;
  const out: SolverSettings = {};
  if (ss.mesh_accuracy !== undefined && Number.isFinite(ss.mesh_accuracy)) out.mesh_accuracy = ss.mesh_accuracy;
  if (ss.simulation_time_fs !== undefined && Number.isFinite(ss.simulation_time_fs)) out.simulation_time_fs = ss.simulation_time_fs;
  if (ss.auto_shutoff_min !== undefined && Number.isFinite(ss.auto_shutoff_min)) out.auto_shutoff_min = ss.auto_shutoff_min;
  if (ss.num_modes !== undefined && Number.isFinite(ss.num_modes)) out.num_modes = ss.num_modes;
  if (ss.boundary_condition && ss.boundary_condition.trim()) out.boundary_condition = ss.boundary_condition.trim();
  return Object.keys(out).length ? out : undefined;
}

function SpecReviewV2({ run, planSummary, workers, busy, connected, onApprove }: {
  run: Run & { spec: SpecV2 };
  planSummary?: string;
  workers: WorkerStatus[];
  busy: boolean;
  connected: boolean;
  onApprove: (spec: Spec) => Promise<void>;
}) {
  const original = run.spec;
  const [draft, setDraft] = useState<SpecV2>(() => cloneSpecV2(original));
  const [editing, setEditing] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const locked = useRef(false);

  const normalizedDraft = useMemo<SpecV2>(() => {
    const trials = draft.candidates.length * draft.corners.length;
    const ss = cleanSolverSettings(draft.solver_settings);
    const next: SpecV2 = { ...draft, max_trials: trials };
    if (ss) next.solver_settings = ss;
    else delete next.solver_settings;
    return next;
  }, [draft]);

  const validation = useMemo(
    () => validateSpecV2Draft(normalizedDraft, original, run.budget),
    [normalizedDraft, original, run.budget],
  );
  const edited = JSON.stringify(normalizedDraft) !== JSON.stringify(original);
  const compatibleWorkers = workers.filter(worker => workerSupportsEngine(worker, run.execution_mode, normalizedDraft.engine));

  const updateParam = (index: number, patch: Partial<ParameterDef>) => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      const oldName = next.parameters[index].name;
      next.parameters[index] = { ...next.parameters[index], ...patch };
      const newName = next.parameters[index].name;
      if (patch.name !== undefined && oldName !== newName) {
        for (const c of next.candidates) {
          c.values[newName] = c.values[oldName] ?? 0;
          delete c.values[oldName];
        }
        for (const corner of next.corners) {
          if (oldName in corner.offsets) {
            corner.offsets[newName] = corner.offsets[oldName];
            delete corner.offsets[oldName];
          }
        }
      }
      return next;
    });
  };

  const updateCandidate = (index: number, updater: (cand: CandidateTuple) => void) => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      updater(next.candidates[index]);
      return next;
    });
  };

  const addCandidate = () => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      const template = next.candidates.at(-1)?.values ?? Object.fromEntries(next.parameters.map(p => [p.name, p.bounds ? (p.bounds[0] + p.bounds[1]) / 2 : 0]));
      let idx = next.candidates.length + 1;
      let id = `c${idx}`;
      while (next.candidates.some(c => c.id === id)) { idx++; id = `c${idx}`; }
      next.candidates.push({ id, values: { ...template } });
      return next;
    });
  };

  const removeCandidate = (index: number) => {
    setSubmitError('');
    setDraft(prev => {
      if (prev.candidates.length <= 1) return prev;
      const next = cloneSpecV2(prev);
      next.candidates.splice(index, 1);
      return next;
    });
  };

  const updateCorner = (index: number, updater: (corner: CornerDef) => void) => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      updater(next.corners[index]);
      return next;
    });
  };

  const addCorner = () => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      let idx = next.corners.length;
      let id = `corner_${idx}`;
      while (next.corners.some(c => c.id === id)) { idx++; id = `corner_${idx}`; }
      next.corners.push({ id, offsets: {} });
      return next;
    });
  };

  const removeCorner = (index: number) => {
    setSubmitError('');
    setDraft(prev => {
      if (prev.corners[index]?.id === 'nominal' || prev.corners.length <= 1) return prev;
      const next = cloneSpecV2(prev);
      next.corners.splice(index, 1);
      return next;
    });
  };

  const updateGoal = (index: number, patch: Partial<GoalV2>) => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      next.goals_v2[index] = { ...next.goals_v2[index], ...patch };
      return next;
    });
  };

  const addGoal = () => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      let idx = next.goals_v2.length + 1;
      let id = `goal_${idx}`;
      while (next.goals_v2.some(g => g.id === id)) { idx++; id = `goal_${idx}`; }
      next.goals_v2.push({ id, metric: 'IL_max_db', comparator: 'lte', threshold: 1.0 });
      return next;
    });
  };

  const removeGoal = (index: number) => {
    setSubmitError('');
    setDraft(prev => {
      if (prev.goals_v2.length <= 1) return prev;
      const next = cloneSpecV2(prev);
      next.goals_v2.splice(index, 1);
      return next;
    });
  };

  const updateSolverSetting = <K extends keyof SolverSettings>(key: K, raw: string) => {
    setSubmitError('');
    setDraft(prev => {
      const next = cloneSpecV2(prev);
      const ss: SolverSettings = { ...(next.solver_settings ?? {}) };
      if (!raw.trim()) {
        delete ss[key];
      } else if (key === 'boundary_condition') {
        ss.boundary_condition = raw;
      } else {
        ss[key] = Number(raw) as SolverSettings[K];
      }
      next.solver_settings = ss;
      return next;
    });
  };

  return <form className="review-form" onSubmit={async event => {
    event.preventDefault();
    if (locked.current || busy || !validation.valid) return;
    locked.current = true; setSubmitError('');
    try { await onApprove(normalizedDraft as unknown as Spec); }
    catch (error) { setSubmitError(error instanceof Error ? error.message : '确认失败，请重试。'); }
    finally { locked.current = false; }
  }}>
    <section className="plan-card">
      <header>
        <h3>实验计划 v2.0 <span>{editing ? '编辑中' : '可编辑'}</span></h3>
        <button type="button" className="icon-button" onClick={() => setEditing(!editing)} aria-label={editing ? '收起参数编辑' : '编辑 v2 实验参数'} aria-expanded={editing} title={editing ? '收起编辑' : '编辑参数'}>
          {editing ? <ChevronDown size={15} /> : <Pencil size={15} />}
        </button>
      </header>
      {editing ? <div className="v2-editor">
        {draft.wavelength_nm && <fieldset className="v2-section">
          <legend>波长网格 (nm)</legend>
          <div className="v2-inline-3">
            <label className="field">起始<input type="number" step="any" value={draft.wavelength_nm.start} onChange={e => setDraft(p => ({ ...cloneSpecV2(p), wavelength_nm: { ...p.wavelength_nm!, start: Number(e.target.value) } }))} /></label>
            <label className="field">截止<input type="number" step="any" value={draft.wavelength_nm.stop} onChange={e => setDraft(p => ({ ...cloneSpecV2(p), wavelength_nm: { ...p.wavelength_nm!, stop: Number(e.target.value) } }))} /></label>
            <label className="field">采样点<input type="number" min={1} max={10001} step={1} value={draft.wavelength_nm.points} onChange={e => setDraft(p => ({ ...cloneSpecV2(p), wavelength_nm: { ...p.wavelength_nm!, points: Number(e.target.value) } }))} /></label>
          </div>
        </fieldset>}

        <fieldset className="v2-section">
          <legend>参数映射与边界 ({draft.parameters.length})</legend>
          <div className="v2-mini-table-wrap">
            <table className="v2-mini-table" aria-label="v2 参数定义表">
              <thead><tr><th>参数</th><th>对象 / 属性</th><th>单位</th><th>下界</th><th>上界</th></tr></thead>
              <tbody>{draft.parameters.map((p, idx) => <tr key={idx}>
                <td><strong>{p.name}</strong></td>
                <td className="muted">{p.target_object}.{p.property}</td>
                <td>{p.unit}</td>
                <td><input type="number" step="any" aria-label={`${p.name} 下界`} value={p.bounds?.[0] ?? ''} onChange={e => {
                  const val = e.target.value.trim();
                  updateParam(idx, { bounds: val === '' ? undefined : [Number(val), p.bounds?.[1] ?? Number(val)] });
                }} /></td>
                <td><input type="number" step="any" aria-label={`${p.name} 上界`} value={p.bounds?.[1] ?? ''} onChange={e => {
                  const val = e.target.value.trim();
                  updateParam(idx, { bounds: val === '' ? undefined : [p.bounds?.[0] ?? Number(val), Number(val)] });
                }} /></td>
              </tr>)}</tbody>
            </table>
          </div>
        </fieldset>

        <fieldset className="v2-section">
          <legend>候选元组 ({draft.candidates.length}) <button type="button" className="text-button" onClick={addCandidate}><Plus size={11} />新增</button></legend>
          <div className="v2-mini-table-wrap">
            <table className="v2-mini-table" aria-label="v2 候选参数表">
              <thead><tr><th>ID</th>{draft.parameters.map(p => <th key={p.name}>{p.name}<small>({p.unit})</small></th>)}<th /></tr></thead>
              <tbody>{draft.candidates.map((c, idx) => <tr key={idx}>
                <td><input aria-label={`候选 ${idx + 1} ID`} value={c.id} onChange={e => updateCandidate(idx, cand => { cand.id = e.target.value; })} /></td>
                {draft.parameters.map(p => <td key={p.name}>
                  <input type="number" step="any" aria-label={`${c.id} ${p.name}`} value={c.values[p.name] ?? ''} onChange={e => updateCandidate(idx, cand => { cand.values[p.name] = Number(e.target.value); })} />
                </td>)}
                <td><button type="button" className="icon-button" disabled={draft.candidates.length <= 1} onClick={() => removeCandidate(idx)} aria-label={`删除候选 ${c.id}`}><Trash2 size={12} /></button></td>
              </tr>)}</tbody>
            </table>
          </div>
        </fieldset>

        <fieldset className="v2-section">
          <legend>工艺角点 ({draft.corners.length}) <button type="button" className="text-button" onClick={addCorner}><Plus size={11} />新增</button></legend>
          <div className="v2-mini-table-wrap">
            <table className="v2-mini-table" aria-label="v2 工艺角点表">
              <thead><tr><th>角点</th>{draft.parameters.map(p => <th key={p.name}>Δ{p.name}</th>)}<th /></tr></thead>
              <tbody>{draft.corners.map((corner, idx) => <tr key={idx}>
                <td><input aria-label={`角点 ${idx + 1} ID`} disabled={corner.id === 'nominal'} value={corner.id} onChange={e => updateCorner(idx, k => { k.id = e.target.value; })} /></td>
                {draft.parameters.map(p => <td key={p.name}>
                  <input
                    type="number"
                    step="any"
                    disabled={corner.id === 'nominal'}
                    aria-label={`${corner.id} Δ${p.name}`}
                    value={corner.id === 'nominal' ? 0 : (corner.offsets[p.name] ?? 0)}
                    onChange={e => updateCorner(idx, k => {
                      const v = Number(e.target.value);
                      if (v === 0) delete k.offsets[p.name];
                      else k.offsets[p.name] = v;
                    })}
                  />
                </td>)}
                <td><button type="button" className="icon-button" disabled={corner.id === 'nominal' || draft.corners.length <= 1} onClick={() => removeCorner(idx)} aria-label={`删除角点 ${corner.id}`}><Trash2 size={12} /></button></td>
              </tr>)}</tbody>
            </table>
          </div>
        </fieldset>

        <fieldset className="v2-section">
          <legend>求解器白名单设置 (solver_settings)</legend>
          <div className="plan-fields v2-ss-grid">
            <label className="field">mesh_accuracy (1–8)<input type="number" min={1} max={8} step={1} placeholder="默认" value={draft.solver_settings?.mesh_accuracy ?? ''} onChange={e => updateSolverSetting('mesh_accuracy', e.target.value)} /></label>
            <label className="field">num_modes (1–128)<input type="number" min={1} max={128} step={1} placeholder="默认" value={draft.solver_settings?.num_modes ?? ''} onChange={e => updateSolverSetting('num_modes', e.target.value)} /></label>
            <label className="field">simulation_time_fs<input type="number" min={0} step="any" placeholder="默认" value={draft.solver_settings?.simulation_time_fs ?? ''} onChange={e => updateSolverSetting('simulation_time_fs', e.target.value)} /></label>
            <label className="field">auto_shutoff_min (0,1]<input type="number" min={0} max={1} step="any" placeholder="默认" value={draft.solver_settings?.auto_shutoff_min ?? ''} onChange={e => updateSolverSetting('auto_shutoff_min', e.target.value)} /></label>
            <label className="field full">boundary_condition<input placeholder="例如 PML / Symmetric" value={draft.solver_settings?.boundary_condition ?? ''} onChange={e => updateSolverSetting('boundary_condition', e.target.value)} /></label>
          </div>
        </fieldset>

        <fieldset className="v2-section">
          <legend>性能目标 goals_v2 ({draft.goals_v2.length}) <button type="button" className="text-button" onClick={addGoal}><Plus size={11} />新增</button></legend>
          <div className="v2-goals-list">{draft.goals_v2.map((g, idx) => <div className="v2-goal-row" key={idx}>
            <input aria-label={`目标 ${idx + 1} ID`} value={g.id} onChange={e => updateGoal(idx, { id: e.target.value })} placeholder="id" />
            <input aria-label={`目标 ${idx + 1} 指标`} value={g.metric} onChange={e => updateGoal(idx, { metric: e.target.value })} placeholder="metric" />
            <select aria-label={`目标 ${idx + 1} 比较符`} value={g.comparator} onChange={e => updateGoal(idx, { comparator: e.target.value as 'lte' | 'gte' })}>
              <option value="lte">≤ (lte)</option>
              <option value="gte">≥ (gte)</option>
            </select>
            <input type="number" step="any" aria-label={`目标 ${idx + 1} 门槛`} value={g.threshold} onChange={e => updateGoal(idx, { threshold: Number(e.target.value) })} />
            <button type="button" className="icon-button" disabled={draft.goals_v2.length <= 1} onClick={() => removeGoal(idx)} aria-label={`删除目标 ${g.id}`}><Trash2 size={12} /></button>
          </div>)}</div>
        </fieldset>

        {!!draft.upstream_artifacts?.length && <fieldset className="v2-section">
          <legend><FileCode2 size={12} /> 上游产物 SHA-256 锁定 ({draft.upstream_artifacts.length})</legend>
          <div className="sha-list">{draft.upstream_artifacts.map(a => <span key={a.asset_id} className="sha-chip" title={a.sha256 || a.asset_id}>
            <strong>{a.role}</strong> · {a.asset_id}{a.sha256 ? ` · ${a.sha256.slice(0, 12)}` : ''}
          </span>)}</div>
        </fieldset>}

        <div className="plan-fixed">
          <LockKeyhole size={12} />
          <span>{ENGINE_META[original.engine].shortLabel} · {original.device_pack} · {original.execution_mode === 'demo' ? '离线/开源模型' : 'Lumerical 原生'}<br />执行模式与已授权源工程不可在审核阶段修改。</span>
        </div>
        {edited && <button className="text-button" type="button" onClick={() => { setDraft(cloneSpecV2(original)); setSubmitError(''); }}><Undo2 size={12} />恢复原始计划</button>}
      </div> : <PlanSummary spec={normalizedDraft as unknown as Spec} />}
    </section>

    <section className="preflight-card">
      <header><h3>执行前检查 <span>Spec v2 预检</span></h3></header>
      <div><ClipboardCheck size={14} /><span>边界与预算</span><strong className={validation.valid ? 'success-text' : 'warning-text'}>{validation.valid ? (edited ? '待服务端复核' : '已校验') : `${validation.errors.length} 项待修正`}</strong></div>
      <div><Cpu size={14} /><span>匹配 {ENGINE_META[normalizedDraft.engine].shortLabel} 执行器</span><strong className={compatibleWorkers.length ? 'success-text' : 'muted'}>{compatibleWorkers.length ? `${compatibleWorkers.length} 个在线` : '暂无在线'}</strong></div>
      <p>
        预计工况：{draft.candidates.length} 候选 × {draft.corners.length} 角点 = {validation.trials} / {run.budget.max_trials}
        {validation.estimatedCostUnits !== null ? ` · 成本 ${validation.estimatedCostUnits} 单位` : ''}
        {!compatibleWorkers.length ? '。确认后任务将排队等待兼容执行器。' : '。'}
      </p>
    </section>

    {planSummary && (run.runtime === 'pi' || tryParseAgentDiagnosis(planSummary)) && <PlanNoteCard summary={planSummary} />}
    {run.parent_evidence && <ParentResult evidence={run.parent_evidence} />}
    {!validation.valid && <div className="form-error" role="alert"><TriangleAlert size={13} /> {validation.errors.join(' ')}</div>}
    {submitError && <div className="form-error" role="alert">{submitError}</div>}

    <button className="button button-primary approve-button" disabled={busy || !connected || !validation.valid}>
      <Play size={16} />{busy ? '正在提交…' : '确认并执行'}<span>{validation.trials} 个工况</span>
    </button>
    <details className="pi-details">
      <summary>原始计划与假设</summary>
      {!!original.assumptions?.length && <ul className="assumption-list">{original.assumptions.map((assumption, index) => <li key={index}>{assumption}</li>)}</ul>}
      <pre>{JSON.stringify(normalizedDraft, null, 2)}</pre>
    </details>
    <div className="review-footnote"><CircleDashed size={12} /><span>等待确认期间不会提交求解任务。</span>{!edited && <Check size={12} />}</div>
  </form>;
}

export default function SpecReview(props: { run: Run & { spec: Spec }; planSummary?: string; workers: WorkerStatus[]; busy: boolean; connected: boolean; onApprove: (spec: Spec) => Promise<void> }) {
  if (isSpecV2(props.run.spec)) {
    return <SpecReviewV2 {...props} run={props.run as Run & { spec: SpecV2 }} />;
  }
  const { run, planSummary, workers, busy, connected, onApprove } = props;
  const original = run.spec;
  const [fields, setFields] = useState<Fields>(() => fieldsFrom(original));
  const [editing, setEditing] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const locked = useRef(false);
  const parsed = useMemo(() => reviewedSpec(original, fields, run.budget.max_trials), [original, fields, run.budget.max_trials]);
  const initial = fieldsFrom(original);
  const effective = parsed.spec ? fieldsFrom(parsed.spec) : fields;
  const changes = (Object.keys(fields) as (keyof Fields)[]).filter(key => effective[key] !== initial[key]);
  const compatibleWorkers = workers.filter(worker => workerSupportsEngine(worker, run.execution_mode));
  const copyConditions = () => {
    const source = run.parent_evidence?.conditions;
    if (!source) return;
    // Only copy editable fields. Execution mode, budget and authorized project file stay locked.
    setFields(fieldsFrom({ ...original, ...source }));
    setEditing(true);
    setSubmitError('');
  };
  const edit = (key: keyof Fields, value: string) => { setFields(previous => ({ ...previous, [key]: value })); setSubmitError(''); };

  return <form className="review-form" onSubmit={async event => {
    event.preventDefault();
    if (locked.current || busy || !parsed.spec) return;
    locked.current = true; setSubmitError('');
    try { await onApprove(parsed.spec); }
    catch (error) { setSubmitError(error instanceof Error ? error.message : '确认失败，请重试。'); }
    finally { locked.current = false; }
  }}>
    <section className="plan-card">
      <header>
        <h3>实验计划 <span>{editing ? '编辑中' : '可编辑'}</span></h3>
        <button type="button" className="icon-button" disabled={editing && !!parsed.error} onClick={() => setEditing(!editing)} aria-label={editing ? '收起参数编辑' : '编辑实验参数'} aria-expanded={editing} title={editing ? '收起编辑' : '编辑参数'}>
          {editing ? <ChevronDown size={15} /> : <Pencil size={15} />}
        </button>
      </header>
      {editing ? <div className="plan-fields">
        <label className="field full">候选臂宽 / μm<input required value={fields.widths} onChange={event => edit('widths', event.target.value)} placeholder="1.35, 1.5, 1.75, 2" /><small>每个臂宽执行名义与 ±偏差 3 个工况</small></label>
        {(['start', 'stop', 'points', 'length', 'error', 'er', 'delta', 'il'] as const).map(key => <label className="field" key={key}>{fieldLabels[key]}<input type="number" required min={key === 'points' ? 3 : key === 'start' || key === 'stop' ? 200 : key === 'length' ? 1 : key === 'error' ? 0.01 : 0} max={key === 'points' ? 2001 : key === 'start' || key === 'stop' || key === 'length' ? 10000 : 100} step={key === 'points' ? 1 : 'any'} value={fields[key]} onChange={event => edit(key, event.target.value)} /></label>)}
        <div className="plan-fixed full"><LockKeyhole size={12} /><span>TE₀ · 固定名义驱动 · {run.execution_mode === 'demo' ? '解析模型' : 'Lumerical FDTD'}<br />规划模式、执行环境与关联资料保持当前授权。</span></div>
        {!!changes.length && <button className="text-button full" type="button" onClick={() => { setFields(fieldsFrom(original)); setSubmitError(''); }}><Undo2 size={12} />恢复原始计划</button>}
      </div> : <PlanSummary spec={parsed.spec || original} />}
    </section>
    <section className="preflight-card">
      <header><h3>执行前检查 <span>预检</span></h3></header>
      <div><ClipboardCheck size={14} /><span>参数与预算</span><strong className={parsed.error ? 'warning-text' : 'success-text'}>{parsed.error ? '待修正' : changes.length ? '确认时复核' : '已校验'}</strong></div>
      <div><Cpu size={14} /><span>匹配执行器</span><strong className={compatibleWorkers.length ? 'success-text' : 'muted'}>{compatibleWorkers.length ? compatibleWorkers.length + ' 个在线' : '暂无在线'}</strong></div>
      <p>{run.execution_mode === 'demo' ? '解析演示 · 只计算固定驱动下的两口对比度与插损。' : '请先检查工程、网格、PML 和资源配置。'}{!compatibleWorkers.length ? ' 确认后任务将排队。' : ''}</p>
    </section>
    {run.parent_evidence && <>
      {run.runtime === 'pi' && planSummary && <PlanNoteCard summary={planSummary} />}
      <ParentResult evidence={run.parent_evidence} />
      {run.parent_evidence.conditions && <button className="text-button copy-conditions" type="button" onClick={copyConditions}>
        沿用父实验的扫描参数和门槛
      </button>}
    </>}
    {parsed.error && <div className="form-error" role="alert">{parsed.error}</div>}
    {submitError && <div className="form-error" role="alert">{submitError}</div>}
    <button className="button button-primary approve-button" disabled={busy || !connected || !parsed.spec}><Play size={16} />{busy ? '正在提交…' : '确认并执行'}<span>{parsed.spec?.max_trials ?? original.max_trials} 个工况</span></button>
    {!!changes.length && <details className="pi-details review-diff"><summary>规范变更 <span>{changes.length} 项</span></summary><div>{changes.map(key => <div key={key}><strong>{fieldLabels[key]}</strong><del>{initial[key]}</del><ins>{effective[key] || '未填写'}</ins></div>)}</div></details>}
    <details className="pi-details"><summary>原始计划与假设</summary>{!!original.assumptions?.length && <ul className="assumption-list">{original.assumptions.map((assumption, index) => <li key={index}>{assumption}</li>)}</ul>}<pre>{JSON.stringify(original, null, 2)}</pre></details>
    <div className="review-footnote"><CircleDashed size={12} /><span>等待确认期间不会提交求解任务。</span>{!changes.length && <Check size={12} />}</div>
  </form>;
}
