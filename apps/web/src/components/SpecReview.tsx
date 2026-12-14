import { useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, CircleDashed, ClipboardCheck, Cpu, LockKeyhole, Pencil, Play, Undo2 } from 'lucide-react';
import { statusNames, type ParentEvidence, type Run, type Spec, type WorkerStatus } from '../types';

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
  return <dl className="plan-summary"><div><dt>波长范围</dt><dd>{spec.wavelength_nm.start}–{spec.wavelength_nm.stop}<small>nm</small></dd></div><div><dt>臂宽候选</dt><dd>{spec.widths_um.join(' / ')}<small>μm</small></dd></div><div><dt>干涉臂长</dt><dd>{spec.arm_length_um}<small>μm</small></dd></div><div><dt>模式 / 偏差</dt><dd>{spec.input_mode} · ±{spec.width_error_nm}<small>nm</small></dd></div><div><dt>工况数量</dt><dd>{spec.widths_um.length} × 3 = {spec.max_trials}</dd></div><div><dt>驱动方式</dt><dd>{spec.drive_policy === 'fixed_nominal' ? '固定名义驱动' : spec.drive_policy}</dd></div><div><dt>名义对比度</dt><dd>≥ {spec.goals.nominal_er_db}<small>dB</small></dd></div><div><dt>变化 / 插损</dt><dd>≤ {spec.goals.max_delta_er_db} · IL ≤ {spec.goals.max_il_db}<small>dB</small></dd></div></dl>;
}

export function ParentResult({ evidence }: { evidence: ParentEvidence }) {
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

export default function SpecReview({ run, planSummary, workers, busy, connected, onApprove }: { run: Run & { spec: Spec }; planSummary?: string; workers: WorkerStatus[]; busy: boolean; connected: boolean; onApprove: (spec: Spec) => Promise<void> }) {
  const original = run.spec;
  const [fields, setFields] = useState<Fields>(() => fieldsFrom(original));
  const [editing, setEditing] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const locked = useRef(false);
  const parsed = useMemo(() => reviewedSpec(original, fields, run.budget.max_trials), [original, fields, run.budget.max_trials]);
  const initial = fieldsFrom(original);
  const effective = parsed.spec ? fieldsFrom(parsed.spec) : fields;
  const changes = (Object.keys(fields) as (keyof Fields)[]).filter(key => effective[key] !== initial[key]);
  const compatibleWorkers = workers.filter(worker => worker.mode === run.execution_mode && !['offline', 'unavailable'].includes(worker.status) && Date.now() - Date.parse(worker.last_seen) < 90_000);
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
  }}><section className="plan-card"><header><h2>实验计划 <span>{editing ? '编辑中' : '可编辑'}</span></h2><button type="button" className="text-button edit-parameters" disabled={editing && !!parsed.error} onClick={() => setEditing(!editing)} aria-label={editing ? '查看摘要，收起参数编辑' : '编辑参数'} aria-expanded={editing} title={editing ? '收起编辑' : '编辑参数'}>{editing ? <ChevronDown size={15} /> : <Pencil size={15} />}{editing ? "查看摘要" : "编辑参数"}</button></header>{editing ? <div className="plan-fields"><label className="field full">候选臂宽 / μm<input required value={fields.widths} onChange={event => edit('widths', event.target.value)} placeholder="1.35, 1.5, 1.75, 2" /><small>每个臂宽执行名义与 ±偏差 3 个工况</small></label>{(['start', 'stop', 'points', 'length', 'error', 'er', 'delta', 'il'] as const).map(key => <label className="field" key={key}>{fieldLabels[key]}<input type="number" required min={key === 'points' ? 3 : key === 'start' || key === 'stop' ? 200 : key === 'length' ? 1 : key === 'error' ? 0.01 : 0} max={key === 'points' ? 2001 : key === 'start' || key === 'stop' || key === 'length' ? 10000 : 100} step={key === 'points' ? 1 : 'any'} value={fields[key]} onChange={event => edit(key, event.target.value)} /></label>)}<div className="plan-fixed full"><LockKeyhole size={12} /><span>TE₀ · 固定名义驱动 · {run.execution_mode === 'demo' ? '解析模型' : 'Lumerical FDTD'}<br />规划模式、执行环境与关联资料保持当前授权。</span></div>{!!changes.length && <button className="text-button full" type="button" onClick={() => { setFields(fieldsFrom(original)); setSubmitError(''); }}><Undo2 size={12} />恢复原始计划</button>}</div> : <PlanSummary spec={parsed.spec || original} />}</section>
    <section className="preflight-card"><header><h2>执行前检查</h2></header><div><ClipboardCheck size={14} /><span>参数与预算</span><strong className={parsed.error ? 'warning-text' : 'success-text'}>{parsed.error ? '待修正' : changes.length ? '确认时复核' : '已校验'}</strong></div><div><Cpu size={14} /><span>匹配执行器</span><strong className={compatibleWorkers.length ? 'success-text' : 'muted'}>{compatibleWorkers.length ? compatibleWorkers.length + ' 个在线' : '暂无在线'}</strong></div><p>{run.execution_mode === 'demo' ? '解析演示 · 只计算固定驱动下的两口对比度与插损。' : '请先检查工程、网格、PML 和资源配置。'}{!compatibleWorkers.length && ' 当前确认后将等待执行器。'}</p></section>
    {run.parent_evidence && <>
      {run.runtime === 'pi' && planSummary && <section className="plan-card"><header><h2>Pi 规划说明</h2></header><p>{planSummary}</p></section>}
      <ParentResult evidence={run.parent_evidence} />
      {run.parent_evidence.conditions && <button className="text-button copy-conditions" type="button" onClick={copyConditions}>
        沿用父实验的扫描参数和门槛
      </button>}
    </>}
    {parsed.error && <div className="form-error" role="alert">{parsed.error}</div>}{submitError && <div className="form-error" role="alert">{submitError}</div>}
    <button className="button button-primary approve-button" disabled={busy || !connected || !parsed.spec}><Play size={16} />{busy ? '正在提交…' : '确认并执行'}<span>{parsed.spec?.max_trials ?? original.max_trials} 个工况</span></button>
    {!!changes.length && <details className="pi-details review-diff"><summary>规范变更 <span>{changes.length} 项</span></summary><div>{changes.map(key => <div key={key}><strong>{fieldLabels[key]}</strong><del>{initial[key]}</del><ins>{effective[key] || '未填写'}</ins></div>)}</div></details>}
    <details className="pi-details"><summary>原始计划与假设</summary>{!!original.assumptions?.length && <ul className="assumption-list">{original.assumptions.map((assumption, index) => <li key={index}>{assumption}</li>)}</ul>}<pre>{JSON.stringify(original, null, 2)}</pre></details>
    <div className="review-footnote"><CircleDashed size={12} /><span>等待确认期间不会提交求解任务。</span>{!changes.length && <Check size={12} />}</div>
  </form>;
}
