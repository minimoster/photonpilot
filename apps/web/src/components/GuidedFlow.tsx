import { useRef, useState } from 'react';
import { ArrowRight, Check, ChevronRight, CircleDashed, FileChartColumn, GitBranch, LoaderCircle, Settings2, X } from 'lucide-react';
import type { CreateRun, Run, RunEvent, Spec, WorkerStatus } from '../types';
import { isPending, statusNames } from '../types';
import { exampleRequest } from './Dialogs';
import { formatTime } from './RunStatus';
import SpecReview, { PlanSummary } from './SpecReview';

export function FlowSteps({ active }: { active: number }) {
  return <ol className="flow-steps" aria-label="实验流程">
    {['选择实验', '核对参数', '执行计算', '查看结果'].map((label, index) => (
      <li key={label} className={index < active ? 'visited' : ''} aria-current={index === active ? 'step' : undefined}>
        <span>{index < active ? <Check size={14} /> : index + 1}</span>{label}
      </li>
    ))}
  </ol>;
}

/** A topology key for the built-in template, never a rendering of a user project. */
function DeviceKey() {
  return <figure className="device-key">
    <svg viewBox="0 0 480 215" role="img" aria-label="MZI 原理示意。光经分束器进入两臂，只改变上臂的宽度偏差，再合束至 P3 和 P4。">
      <g fill="none" stroke="currentColor" strokeLinecap="round" strokeWidth="4">
        <path d="M18 88 H87 M18 118 H87 M393 88 H462 M393 118 H462" />
        <path d="M105 118 C157 118 136 161 192 161 H288 C344 161 323 118 375 118" />
        <path d="M105 88 C157 88 136 45 192 45 H288 C344 45 323 88 375 88" />
      </g>
      <path d="M180 45 H300" fill="none" stroke="var(--accent)" strokeWidth="10" strokeLinecap="round" />
      <g fill="currentColor"><rect x="78" y="73" width="40" height="60" rx="2"/><rect x="362" y="73" width="40" height="60" rx="2"/></g>
      <g fontSize="14" fill="var(--text)" textAnchor="middle">
        <text x="240" y="25" fill="var(--accent)" fontWeight="600">上臂宽度 w ± Δw</text>
        <text x="240" y="186">下臂宽度 w</text>
        <text x="37" y="72">TE₀</text><text x="447" y="72">P₃</text><text x="447" y="142">P₄</text>
        <text x="98" y="155">分束</text><text x="382" y="155">合束</text>
      </g>
      <g stroke="var(--muted)" strokeWidth=".9">
        <path d="M180 78 V97 M300 78 V97 M180 89 H300" />
        <path d="M187 85 L180 89 L187 93 M293 85 L300 89 L293 93" fill="none" />
      </g>
      <text x="240" y="113" fontSize="14" textAnchor="middle" fill="var(--muted)">L = 200 μm</text>
    </svg>
    <figcaption>模板原理图 · 非仿真版图</figcaption>
  </figure>;
}

export function StartPage({ ready, busy, online, onExample, onCustom, onAudit, onEnvironment }: {
  ready: boolean; busy: boolean; online: boolean;
  onExample: (input: CreateRun) => Promise<void>; onCustom: () => void; onAudit: () => void; onEnvironment: () => void;
}) {
  const [error, setError] = useState('');
  const pending = useRef(false);
  const submit = async () => {
    if (pending.current || !ready || busy) return;
    pending.current = true;
    setError('');
    try {
      await onExample({
        title: 'MZI 上臂宽度容差', request: exampleRequest, workflow: 'improve',
        runtime: 'demo', execution_mode: 'demo', require_review: true,
        budget: { max_trials: 12, timeout_seconds: 300 },
      });
    } catch (e) { setError(e instanceof Error ? e.message : '未能创建计划，请重试。'); }
    finally { pending.current = false; }
  };
  return <div className="guided-scroll">
    <div className="flow-page start-page">
      <FlowSteps active={0} />
      <section className="start-experiment">
        <div className="start-text">
          <div className="context-label">内置实验 · 解析演示</div>
          <h1>MZI 臂宽容差扫描</h1>
          <p>只改变上臂宽度，比较四组设计的输出对比度和插损。先生成计划，核对参数后再计算。</p>
          <dl className="example-facts">
            <div><dt>波长</dt><dd>1500–1600 nm · 101 点</dd></div>
            <div><dt>臂宽</dt><dd>1.35 / 1.50 / 1.75 / 2.00 μm</dd></div>
            <div><dt>上臂偏差</dt><dd>−10 / 0 / +10 nm</dd></div>
          </dl>
          <div className="flow-actions">
            <button className="button button-primary" onClick={submit} disabled={!ready || busy}>
              生成示例计划 <ArrowRight size={16} />
            </button>
            <button className="button" onClick={onCustom} disabled={busy}><Settings2 size={15} />自定义计划</button>
          </div>
          {!ready ? <button className="text-button readiness" onClick={onEnvironment}>{online ? '离线规划未就绪，检查规划服务' : '工作台未连接，检查服务' } <ChevronRight size={14}/></button> :
            <p className="scope-note">示例无需密钥或许可证。自定义计划可连接 Pi 和本地 FDTD。</p>}
          {error && <div role="alert" className="form-error">{error}</div>}
        </div>
        <DeviceKey />
      </section>
      <button className="audit-link" onClick={onAudit}>
        <FileChartColumn size={23} /><span><strong>已有 MMI 或 MZI 光谱？</strong><small>导入 P₃、P₄ 功率，检查指标和缺失点。</small></span>
        <b>复核光谱</b><ArrowRight size={16}/>
      </button>
    </div>
  </div>;
}

const titles: Record<string, string> = {
  planning: '开始规划', plan_ready: '计划生成', awaiting_review: '等待确认', approved: '确认参数',
  queued: '已排队', started: '开始执行', progress: '计算进度', completed: '归档结果', failed: '执行失败', cancelled: '取消任务',
};
export function EventLog({ events, connected, finished, expanded }: {
  events: RunEvent[]; connected: boolean; finished: boolean; expanded?: boolean;
}) {
  return <details className="pi-details event-details" open={expanded}>
    <summary>执行记录 <span>{events.length} 条 · {finished ? '已归档' : connected ? '实时更新' : '连接中'}</span></summary>
    <div className="event-list">{events.map(event => <div className="event-item" key={event.id}>
      <CircleDashed size={12}/><div>
        <header><strong>{titles[event.type] || event.type}</strong><time>{formatTime(event.created_at)}</time></header>
        <p>{event.message}</p>
        {event.data != null && <details className="event-data"><summary>事件数据</summary><pre>{JSON.stringify(event.data, null, 2)}</pre></details>}
      </div>
    </div>)}</div>
  </details>;
}

type StepProps = {
  run: Run; events: RunEvent[]; connected: boolean; finished: boolean; online: boolean; busy: boolean;
  workers: WorkerStatus[]; onApprove: (spec: Spec) => Promise<void>; onCancel: () => void;
  onRetry: () => void; onEnvironment: () => void; onExport: () => void;
};

export function RunStep(props: StepProps) {
  const { run, busy, online, events, workers } = props;
  const review = run.status === 'awaiting_review';
  const closed = run.status === 'failed' || run.status === 'cancelled';
  const waiting = run.status === 'queued';
  const matched = workers.some(worker => worker.mode === run.execution_mode);
  const step = run.status === 'planning' ? 0 : review ? 1 : 2;
  const source = run.execution_mode === 'demo' ? '解析演示' : 'Lumerical FDTD';
  return <div className="guided-scroll"><div className="flow-page current-step">
    {!closed && <FlowSteps active={step}/>}
    <header className="step-title">
      <div>
        <div className="context-label">{source} · {run.runtime === 'pi' ? 'Pi 规划' : '离线模板'}</div>
        <h1>{review ? '核对实验参数' : statusNames[run.status]}</h1>
        <p>{run.title}</p>
      </div>
      {isPending(run.status) && <button className="text-button cancel-run" disabled={busy || !online} onClick={props.onCancel}>
        <X size={14}/>{step < 2 ? '取消计划' : '取消实验'}
      </button>}
    </header>
    {run.error && <div className="form-error" role="alert">{run.error}</div>}
    {review && run.spec ? <SpecReview key={run.id} run={run as Run & {spec: Spec}}
      planSummary={events.find(event => event.type === 'plan_ready')?.message} workers={workers}
      busy={busy} connected={online} onApprove={props.onApprove} /> :
      <div className="run-progress">
        {closed ? <>
          <p>原记录已保留。新建派生计划后，可重新核对参数再执行。</p>
          <div className="flow-actions">
            <button className="button button-primary" onClick={props.onRetry} disabled={busy || !online}><GitBranch size={15}/>派生新计划</button>
            <button className="button" disabled={busy} onClick={props.onExport}>导出记录</button>
          </div>
        </> : <p role="status"><LoaderCircle className="spin" size={16} />
          {waiting && !matched ? '还没有匹配的执行器。连接后将按队列继续。' : waiting ? '参数已确认，等待执行器领取。' :
            run.status === 'planning' ? '正在生成可编辑的实验计划。' : '计算完成后将自动打开光谱和候选表。'}
          {waiting && <button className="text-button" onClick={props.onEnvironment}>查看执行环境</button>}
        </p>}
        {run.spec && <PlanSummary spec={run.spec}/>}
      </div>}
    <details className="pi-details"><summary>实验目标</summary><p>{run.request}</p></details>
    <EventLog events={events} connected={props.connected} finished={props.finished} expanded={closed || run.status === 'running'} />
  </div></div>;
}
