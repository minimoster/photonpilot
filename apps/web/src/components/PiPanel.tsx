import { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Bot, Check, ChevronDown, CircleDashed, GitBranch, Info, LoaderCircle, Paperclip, PanelRightClose, Send, SlidersHorizontal, Sparkles, Square, UserRound, X } from 'lucide-react';
import type { Asset, CreateRun, Run, RunEvent, RuntimeStatus, Spec, WorkerStatus, Workflow } from '../types';
import { isPending, runtimeNames, workflowNames } from '../types';
import { exampleRequest } from './Dialogs';
import { formatTime, StatusBadge } from './RunStatus';
import SpecReview, { PlanSummary } from './SpecReview';

export interface ComposerSeed { key: number; request: string; parent?: Run }
interface Props {
  hidden?: boolean;
  run?: Run;
  assets: Asset[];
  runtimes: RuntimeStatus[];
  workers: WorkerStatus[];
  events: RunEvent[];
  eventsConnected: boolean;
  eventsFinished: boolean;
  connected: boolean;
  busy: boolean;
  seed?: ComposerSeed;
  onCreate: (input: CreateRun) => Promise<void>;
  onApprove: (spec: Spec) => Promise<void>;
  onCancel: () => void;
  onIterate: (request: string) => void;
  onEnvironment: () => void;
  onUpload: () => void;
  onCommand: () => void;
  onClose: () => void;
}
const eventTitles: Record<string, string> = { planning: '开始规划', plan_ready: '实验规范已生成', awaiting_review: '等待用户确认', approved: '计划已确认', queued: '已进入执行队列', started: '开始执行', progress: '执行进度', completed: '结果已归档', failed: '执行失败', cancelled: '任务已取消' };

export default function PiPanel(props: Props) {
  const { run } = props;
  const [request, setRequest] = useState('比较四种干涉臂宽度的 ±10 nm 容差，找出 ER 更稳定的方案。');
  const [title, setTitle] = useState('');
  const [workflow, setWorkflow] = useState<Workflow>('improve');
  const [runtime, setRuntime] = useState<CreateRun['runtime']>('demo');
  const [executionMode, setExecutionMode] = useState<CreateRun['execution_mode']>('demo');
  const [sourceID, setSourceID] = useState('');
  const [maxTrials, setMaxTrials] = useState(12);
  const [timeout, setTimeoutValue] = useState(300);
  const [parent, setParent] = useState<Run>();
  const [formError, setFormError] = useState('');
  const textarea = useRef<HTMLTextAreaElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const locked = useRef(false);
  const commandModifier = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl';
  const runtimeReady = !!props.runtimes.find(item => item.id === runtime)?.available;
  const onlineRealWorker = props.workers.some(worker => worker.mode === 'lumerical' && !['offline', 'unavailable'].includes(worker.status) && Date.now() - Date.parse(worker.last_seen) < 90_000);
  const allowedAssets = executionMode === 'lumerical' ? props.assets.filter(asset => asset.kind === 'fsp' || asset.name.toLowerCase().endsWith('.fsp')) : props.assets;
  const sourceReady = executionMode === 'demo' || allowedAssets.some(asset => asset.id === sourceID);
  const events = props.events.filter(event => event.run_id === run?.id);
  useEffect(() => {
    if (!props.seed) return;
    const seed = props.seed;
    setRequest(seed.request); setParent(seed.parent); setTitle(''); setFormError('');
    setWorkflow(seed.parent ? 'improve' : 'design');
    setRuntime(seed.parent?.runtime || 'demo');
    setExecutionMode(seed.parent?.execution_mode || 'demo');
    setSourceID(seed.parent?.source_asset_id || '');
    setMaxTrials(seed.parent?.budget.max_trials || 12);
    setTimeoutValue(seed.parent?.budget.timeout_seconds || 300);
    const timer = setTimeout(() => textarea.current?.focus(), 0);
    return () => clearTimeout(timer);
  }, [props.seed]);
  useEffect(() => { thread.current?.scrollTo({ top: 0 }); }, [run?.id]);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (locked.current || props.busy || !request.trim()) return;
    if (!runtimeReady) { setFormError('当前规划模式未就绪，请检查连接。'); return; }
    if (!sourceReady) { setFormError('Lumerical FDTD 需要选择本项目中的 .fsp 工程。'); return; }
    if (!Number.isInteger(maxTrials) || maxTrials < 3 || maxTrials > 96 || !Number.isInteger(timeout) || timeout < 5 || timeout > 86400) { setFormError('工况预算须为 3–96 的整数，超时须为 5–86400 秒。'); return; }
    locked.current = true; setFormError('');
    const targetRequest = request.trim();
    if (targetRequest.length > 12000) { setFormError('设计目标超过 12000 字符，请缩短目标。'); locked.current = false; return; }
    try {
      await props.onCreate({ title: title.trim() || (parent ? '派生 · ' : '') + request.trim().slice(0, 36), request: targetRequest, workflow, runtime, execution_mode: executionMode, source_asset_id: sourceID || undefined, parent_run_id: parent?.id, require_review: true, budget: { max_trials: maxTrials, timeout_seconds: timeout } });
      setRequest(''); setTitle(''); setParent(undefined);
    } catch (error) { setFormError(error instanceof Error ? error.message : '生成计划失败。'); }
    finally { locked.current = false; }
  };
  return <aside className="pi-panel" hidden={props.hidden} aria-label="Pi 实验规划与结果解析"><header className="pane-heading pi-heading"><h2><Sparkles size={17} />Pi 副驾驶</h2><div><button className="icon-button" onClick={props.onEnvironment} title="规划与执行环境" aria-label="查看规划与执行环境"><SlidersHorizontal size={15} /></button><button className="icon-button" onClick={props.onClose} title="收起 Pi 面板" aria-label="收起 Pi 面板"><PanelRightClose size={16} /></button></div></header>
    <div className="pi-thread" ref={thread}>
      {!run ? <div className="pi-welcome"><span className="pi-welcome-icon"><Sparkles size={28} /></span><h3>让想法成为可验证的实验</h3><p>描述设计目标或关联已有资料。先一起核对计划，再开始仿真。</p><div className="pi-prompt-list"><button onClick={() => { setRequest(exampleRequest); setWorkflow('improve'); textarea.current?.focus(); }}><GitBranch size={14} /><span>比较 MZI 臂宽与工艺容差</span><ArrowUpRight size={13} /></button><button onClick={() => { setRequest('设计宽带 MZI，在 1500–1600 nm 波段评估名义 ER ≥ 30 dB、单臂 ±10 nm 偏差下最大 ER 变化 ≤ 5 dB 的候选方案。'); setWorkflow('design'); textarea.current?.focus(); }}><Sparkles size={14} /><span>从性能目标建立实验计划</span><ArrowUpRight size={13} /></button></div><div className="pi-capability"><Info size={13} /><p>当前支持 MZI 臂宽扫描。离线演示使用固定模板，生成后可在确认前调整参数。</p></div></div> : <>
        <div className="pi-message"><span className="message-avatar user"><UserRound size={16} /></span><div><header><strong>我</strong><time>{formatTime(run.created_at)}</time></header><div className="user-message">{run.request.length > 500 ? <details><summary>{run.request.slice(0, 180)}…</summary><p>{run.request}</p></details> : run.request}</div></div></div>
        <div className="pi-message"><span className="message-avatar"><Bot size={16} /></span><div><header><strong>{run.runtime === 'pi' ? 'Pi' : '离线规划'}</strong><span className="message-runtime">{run.execution_mode === 'demo' ? 'DEMO' : 'FDTD'}</span><time>{formatTime(run.updated_at)}</time></header><p className="assistant-message">{run.status === 'planning' ? '正在整理目标并生成实验规范。' : run.status === 'awaiting_review' ? '已生成实验计划，请核对参数。' : run.status === 'completed' ? '结果已返回，可以核对光谱与候选方案。' : run.status === 'queued' ? '计划已进入队列，等待匹配执行器。' : run.status === 'running' ? '执行器正在按已确认的计划运行。' : run.status === 'failed' ? '这次实验未完成，请查看失败原因。' : '这次实验已取消。'}</p></div></div>
        {run.error && <div className="form-error run-error" role="alert">{run.error}</div>}
        {run.status === 'awaiting_review' && run.spec ? <SpecReview key={run.id} run={run as Run & { spec: Spec }} planSummary={events.find(event => event.type === 'plan_ready')?.message} workers={props.workers} busy={props.busy} connected={props.connected} onApprove={props.onApprove} /> : <>
          <div className="pi-run-state"><StatusBadge status={run.status} /><span>{run.spec ? run.spec.max_trials + ' 个工况' : '预算 ' + run.budget.max_trials + ' 个工况'}</span></div>
          {run.spec && <details className="pi-details readonly-plan"><summary>实验计划 <span>只读</span></summary><PlanSummary spec={run.spec} />{!!run.spec.assumptions?.length && <ul className="assumption-list">{run.spec.assumptions.map((item, index) => <li key={index}>{item}</li>)}</ul>}<details className="raw-spec"><summary>查看完整规范 JSON</summary><pre>{JSON.stringify(run.spec, null, 2)}</pre></details></details>}
          {run.result && <div className="pi-result-note"><header><Check size={14} /><strong>{run.result.provenance === 'analytic-demo' ? '解析演示结果' : run.result.provenance === 'compact-physics-l0' ? '紧凑模型 L0 演示' : run.result.provenance==='l1-fdms-tmm'?'开源 L1 数值结果':'Lumerical 结果'}</strong><span>{run.result.validation_status === 'demo_only' ? 'DEMO ONLY' : '待复核'}</span></header><p>{run.result.summary}</p><button className="button button-small" onClick={() => props.onIterate('基于当前实验结果，继续优化候选臂宽，降低工艺偏差引起的 ER 变化。')} disabled={!props.connected || props.busy}><GitBranch size={13} />派生下一次实验</button></div>}
        </>}
        {isPending(run.status) && <button className="text-button cancel-run" onClick={props.onCancel} disabled={props.busy || !props.connected}><Square size={11} />{run.status === 'awaiting_review' || run.status === 'planning' ? '取消此计划' : '取消实验'}</button>}
        <details className="pi-details event-details" open={run.status === 'failed'}><summary>执行事件 <span>{events.length}</span><i className={'stream-dot' + (props.eventsConnected ? ' online' : '')} /></summary><div className="event-list">{events.length ? events.map(event => <div className={'event-item event-' + event.type} key={event.id}><CircleDashed size={11} /><div><header><strong>{eventTitles[event.type] || event.type}</strong><time>{formatTime(event.created_at)}</time></header><p>{event.message}</p>{event.data != null && <details className="event-data"><summary>事件数据</summary><pre>{JSON.stringify(event.data, null, 2)}</pre></details>}</div></div>) : <p className="empty-copy">正在连接执行记录…</p>}</div><div className="event-stream-label">{props.eventsFinished ? '记录已归档' : props.eventsConnected ? '实时事件流' : '正在连接事件流'}</div></details>
      </>}
    </div>
    <form className="pi-composer" onSubmit={event => void submit(event)}>
      {parent && <div className="composer-parent"><GitBranch size={12} /><span title={parent.title}>派生自：{parent.title}</span><button type="button" className="icon-button" onClick={() => setParent(undefined)} aria-label="移除父实验关联"><X size={12} /></button></div>}
      {parent && runtime === 'pi' && <p className="composer-source-note">Pi 将把父实验的工况和已归档指标提供给当前配置的模型，用于制定本轮计划。</p>}
      <div className="composer-top"><label className="visually-hidden" htmlFor="pi-request">实验目标与修改要求</label><textarea ref={textarea} id="pi-request" required rows={3} maxLength={10000} value={request} onChange={event => { setRequest(event.target.value); setFormError(''); }} placeholder="输入目标、修改参数或提出下一步实验…" onKeyDown={event => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} /><button className="icon-button" type="button" onClick={props.onUpload} aria-label="上传项目资料" title="上传资料" disabled={!props.connected || props.busy}><Paperclip size={15} /></button></div>
      <div className="composer-modes"><label><span className="visually-hidden">规划模式</span><select value={runtime} onChange={event => setRuntime(event.target.value as CreateRun['runtime'])}>{Object.entries(runtimeNames).map(([id, label]) => <option value={id} key={id} disabled={id !== runtime && !props.runtimes.find(item => item.id === id)?.available}>{label}{!props.runtimes.find(item => item.id === id)?.available ? ' · 未就绪' : ''}</option>)}</select><ChevronDown size={11} /></label><label><span className="visually-hidden">执行环境</span><select value={executionMode} onChange={event => { const mode = event.target.value as CreateRun['execution_mode']; setExecutionMode(mode); if (mode === 'lumerical' && !props.assets.some(asset => asset.id === sourceID && asset.kind === 'fsp')) setSourceID(''); }}><option value="demo">解析模型</option><option value="lumerical" disabled={!onlineRealWorker && executionMode !== 'lumerical'}>Lumerical FDTD{!onlineRealWorker ? ' · 未就绪' : ''}</option></select><ChevronDown size={11} /></label></div>
      <details className="composer-settings"><summary><SlidersHorizontal size={12} />{maxTrials} 个工况预算 · {Math.round(timeout / 60 * 10) / 10} 分钟<ChevronDown size={11} /></summary><div className="composer-settings-grid"><label className="field full">实验名称 <span>选填</span><input maxLength={160} value={title} onChange={event => setTitle(event.target.value)} placeholder="根据设计目标命名" /></label><label className="field full">工作模式<select value={workflow} onChange={event => setWorkflow(event.target.value as Workflow)}>{Object.entries(workflowNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label><label className="field full">关联资料<select value={sourceID} onChange={event => setSourceID(event.target.value)}><option value="">{executionMode === 'lumerical' ? '请选择 .fsp 工程' : '无关联资料'}</option>{allowedAssets.map(asset => <option key={asset.id} value={asset.id}>{asset.name}</option>)}</select></label><label className="field">最大工况数<input type="number" min={3} max={96} step={1} required value={maxTrials} onChange={event => setMaxTrials(Number(event.target.value))} /></label><label className="field">超时 / 秒<input type="number" min={5} max={86400} step={1} required value={timeout} onChange={event => setTimeoutValue(Number(event.target.value))} /></label><p className="full composer-source-note">资料会记录为实验来源。演示模板不自动提取论文或重建工程。</p></div></details>
      {formError && <div className="form-error" role="alert">{formError}</div>}{executionMode === 'lumerical' && !sourceReady && <p className="composer-warning">请在预算设置中关联 .fsp 工程。</p>}
      <div className="composer-footer"><button className="command-hint" type="button" onClick={props.onCommand}><kbd>{commandModifier} K</kbd><span>快捷指令</span></button><button className={'button plan-button' + (run?.status === 'awaiting_review' ? '' : ' button-primary')} disabled={props.busy || !props.connected || !runtimeReady || !sourceReady || !request.trim()}>{props.busy ? <LoaderCircle size={13} className="spin" /> : <Send size={13} />}生成计划</button></div>
    </form>
  </aside>;
}
