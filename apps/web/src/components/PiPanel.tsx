import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUpRight, Bot, Check, ChevronDown, CircleDashed, Cpu, GitBranch, Info, Layers, LoaderCircle, Paperclip, PanelRightClose, Send, SlidersHorizontal, Sparkles, Square, UserRound, X } from 'lucide-react';
import type { ArtifactRef, Asset, CreateRun, DevicePackID, EngineID, Run, RunEvent, RuntimeStatus, Spec, StackID, WorkerStatus, Workflow } from '../types';
import { ALL_DEVICE_PACKS, ALL_ENGINES, assetMatchesEngine, DEVICE_PACK_FAMILIES, ENGINE_META, isPending, isSpecV2, runtimeNames, STACK_LABELS, workerSupportsEngine, workflowNames } from '../types';
import { exampleRequest } from './Dialogs';
import { formatTime, StatusBadge } from './RunStatus';
import SpecReview, { PlanSummary } from './SpecReview';

export interface ComposerSeed {
  key: number;
  request: string;
  parent?: Run;
  specVersion?: '1.0' | '2.0';
  engine?: EngineID;
  devicePack?: DevicePackID;
  upstreamArtifacts?: ArtifactRef[];
}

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
  onSeedApplied?: (key: number) => void;
  onCreate: (input: CreateRun) => Promise<void>;
  onApprove: (spec: Spec) => Promise<void>;
  onCancel: () => void;
  onIterate: (request: string, options?: Partial<Omit<ComposerSeed, 'key' | 'request'>>) => void;
  onEnvironment: () => void;
  onUpload: () => void;
  onCommand: () => void;
  onClose: () => void;
}

const eventTitles: Record<string, string> = {
  planning: '开始规划',
  plan_ready: '实验规范已生成',
  awaiting_review: '等待用户确认',
  approved: '计划已确认',
  queued: '已进入执行队列',
  started: '开始执行',
  progress: '执行进度',
  artifact: '产物已归档',
  completed: '结果已归档',
  failed: '执行失败',
  cancelled: '任务已取消',
};

function provenanceLabel(provenance: string): string {
  if (provenance === 'analytic-demo') return '解析演示结果 (analytic-demo)';
  if (provenance === 'compact-physics-l0') return '紧凑模型 L0 演示';
  if (provenance === 'l1-fdms-tmm' || provenance === 'open-numerical') return '开源 L1 数值结果';
  return 'Lumerical 原生结果';
}

export interface ComposerSeedPatch {
  specVersion: '1.0' | '2.0';
  request: string;
  parent?: Run;
  upstreamRefs: ArtifactRef[];
  workflow: Workflow;
  runtime: CreateRun['runtime'];
  executionMode: CreateRun['execution_mode'];
  sourceID: string;
  maxTrials: number;
  timeout: number;
  devicePack?: DevicePackID;
  engine?: EngineID;
  sourceMode?: 'parameterized_builder' | 'uploaded_asset';
  stackID?: StackID;
  pendingDefaultRuntime: boolean;
}

export function defaultRuntimeForSpec(specVersion: '1.0' | '2.0', runtimes: RuntimeStatus[]): CreateRun['runtime'] {
  const piReady = runtimes.some(r => r.id === 'pi' && r.available);
  const demoReady = runtimes.some(r => r.id === 'demo' && r.available);
  if (specVersion === '2.0' && piReady) return 'pi';
  if (demoReady) return 'demo';
  return piReady ? 'pi' : 'demo';
}

export function nextSeedPatch(
  seed: ComposerSeed | undefined,
  appliedSeedKey: number | undefined,
  runtimes: RuntimeStatus[],
): ComposerSeedPatch | null {
  if (!seed || seed.key === appliedSeedKey) return null;
  const nextVersion: '1.0' | '2.0' = seed.specVersion ?? (seed.parent?.spec ? (isSpecV2(seed.parent.spec) ? '2.0' : '1.0') : '2.0');
  const patch: ComposerSeedPatch = {
    specVersion: nextVersion,
    request: seed.request,
    parent: seed.parent,
    upstreamRefs: seed.upstreamArtifacts ?? [],
    workflow: seed.parent ? 'improve' : 'design',
    runtime: seed.parent?.runtime || defaultRuntimeForSpec(nextVersion, runtimes),
    executionMode: seed.parent?.execution_mode || 'demo',
    sourceID: seed.parent?.source_asset_id || '',
    maxTrials: seed.parent?.budget.max_trials || 12,
    timeout: seed.parent?.budget.timeout_seconds || 300,
    pendingDefaultRuntime: !seed.parent?.runtime && runtimes.length === 0,
  };
  if (nextVersion === '2.0') {
    const nextPack = seed.devicePack ?? (isSpecV2(seed.parent?.spec) ? seed.parent.spec.device_pack : 'mmi_splitter');
    const nextEngine = seed.engine ?? (isSpecV2(seed.parent?.spec) ? seed.parent.spec.engine : ALL_DEVICE_PACKS[nextPack].supportedEngines[0]);
    patch.devicePack = nextPack;
    patch.engine = nextEngine;
    if (isSpecV2(seed.parent?.spec)) {
      patch.sourceMode = seed.parent.spec.project_source.mode;
      if (seed.parent.spec.project_source.stack_id) patch.stackID = seed.parent.spec.project_source.stack_id;
    } else {
      patch.sourceMode = nextPack === 'custom_project' ? 'uploaded_asset' : 'parameterized_builder';
    }
  }
  return patch;
}

export function resolveDelayedRuntime(
  pendingDefaultRuntime: boolean,
  specVersion: '1.0' | '2.0',
  runtimes: RuntimeStatus[],
): CreateRun['runtime'] | null {
  if (!pendingDefaultRuntime || runtimes.length === 0) return null;
  return defaultRuntimeForSpec(specVersion, runtimes);
}

export default function PiPanel(props: Props) {
  const { run } = props;
  const [specVersion, setSpecVersion] = useState<'2.0' | '1.0'>('2.0');
  const [engine, setEngine] = useState<EngineID>('mode_eme');
  const [devicePack, setDevicePack] = useState<DevicePackID>('mmi_splitter');
  const [sourceMode, setSourceMode] = useState<'parameterized_builder' | 'uploaded_asset'>('parameterized_builder');
  const [stackID, setStackID] = useState<StackID>('soi_220nm');
  const [request, setRequest] = useState('使用 MODE EME 优化 SOI 220nm 1x2 MMI 分束器长度，在 1500–1600 nm 波段内控制插损 ≤ 3.6 dB、分光不平衡度 ≤ 0.4 dB。');
  const [title, setTitle] = useState('');
  const [workflow, setWorkflow] = useState<Workflow>('design');
  const [runtime, setRuntime] = useState<CreateRun['runtime']>(() => defaultRuntimeForSpec('2.0', props.runtimes));
  const [executionMode, setExecutionMode] = useState<CreateRun['execution_mode']>('demo');
  const [sourceID, setSourceID] = useState('');
  const [maxTrials, setMaxTrials] = useState(12);
  const [timeout, setTimeoutValue] = useState(300);
  const [parent, setParent] = useState<Run>();
  const [upstreamRefs, setUpstreamRefs] = useState<ArtifactRef[]>([]);
  const [formError, setFormError] = useState('');
  const textarea = useRef<HTMLTextAreaElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const locked = useRef(false);
  const appliedSeedKey = useRef<number | undefined>(undefined);
  const pendingDefaultRuntime = useRef(props.runtimes.length === 0);
  const runtimesRef = useRef(props.runtimes);
  runtimesRef.current = props.runtimes;
  const onSeedAppliedRef = useRef(props.onSeedApplied);
  onSeedAppliedRef.current = props.onSeedApplied;
  const focusTimer = useRef<number | undefined>(undefined);
  const commandModifier = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl';

  const runtimeReady = !!props.runtimes.find(item => item.id === runtime)?.available;
  const packMeta = ALL_DEVICE_PACKS[devicePack];
  const activeEngine = specVersion === '2.0' ? engine : undefined;
  const matchedWorkers = useMemo(
    () => props.workers.filter(worker => workerSupportsEngine(worker, executionMode, activeEngine)),
    [props.workers, executionMode, activeEngine],
  );
  const onlineRealWorkersForEngine = useMemo(
    () => props.workers.filter(worker => workerSupportsEngine(worker, 'lumerical', activeEngine)),
    [props.workers, activeEngine],
  );
  const effectiveSourceMode = specVersion === '2.0' ? (devicePack === 'custom_project' ? 'uploaded_asset' : sourceMode) : 'uploaded_asset';
  const expectedExt = specVersion === '2.0' ? ENGINE_META[engine].ext : 'fsp';
  const allowedAssets = useMemo(() => {
    if (specVersion === '2.0' && effectiveSourceMode === 'uploaded_asset') {
      return executionMode === 'lumerical' ? props.assets.filter(a => assetMatchesEngine(a, engine)) : props.assets;
    }
    return executionMode === 'lumerical' ? props.assets.filter(a => a.kind === 'fsp' || a.name.toLowerCase().endsWith('.fsp')) : props.assets;
  }, [props.assets, specVersion, effectiveSourceMode, executionMode, engine]);

  const requiresAsset = executionMode === 'lumerical' && (specVersion === '1.0' || effectiveSourceMode === 'uploaded_asset');
  const sourceReady = !requiresAsset || allowedAssets.some(asset => asset.id === sourceID);
  const events = props.events.filter(event => event.run_id === run?.id);

  useEffect(() => () => { if (focusTimer.current !== undefined) clearTimeout(focusTimer.current); }, []);

  useEffect(() => {
    const patch = nextSeedPatch(props.seed, appliedSeedKey.current, runtimesRef.current);
    if (!patch || !props.seed) return;
    appliedSeedKey.current = props.seed.key;
    pendingDefaultRuntime.current = patch.pendingDefaultRuntime;
    setSpecVersion(patch.specVersion);
    setRequest(patch.request);
    setParent(patch.parent);
    setUpstreamRefs(patch.upstreamRefs);
    setTitle('');
    setFormError('');
    setWorkflow(patch.workflow);
    setRuntime(patch.runtime);
    setExecutionMode(patch.executionMode);
    setSourceID(patch.sourceID);
    setMaxTrials(patch.maxTrials);
    setTimeoutValue(patch.timeout);
    if (patch.devicePack) setDevicePack(patch.devicePack);
    if (patch.engine) setEngine(patch.engine);
    if (patch.sourceMode) setSourceMode(patch.sourceMode);
    if (patch.stackID) setStackID(patch.stackID);
    // Keep focus timer outside effect cleanup so consuming the seed does not cancel focus.
    if (focusTimer.current !== undefined) clearTimeout(focusTimer.current);
    focusTimer.current = window.setTimeout(() => textarea.current?.focus(), 0);
    onSeedAppliedRef.current?.(props.seed.key);
  }, [props.seed]);

  useEffect(() => {
    const nextRuntime = resolveDelayedRuntime(pendingDefaultRuntime.current, specVersion, props.runtimes);
    if (!nextRuntime) return;
    pendingDefaultRuntime.current = false;
    setRuntime(nextRuntime);
  }, [props.runtimes, specVersion]);

  useEffect(() => { thread.current?.scrollTo({ top: 0 }); }, [run?.id]);

  const handlePackChange = (nextPack: DevicePackID) => {
    setDevicePack(nextPack);
    const meta = ALL_DEVICE_PACKS[nextPack];
    if (!meta.supportedEngines.includes(engine)) setEngine(meta.supportedEngines[0]);
    if (nextPack === 'custom_project') {
      setSourceMode('uploaded_asset');
    } else if (!meta.supportedStacks.includes(stackID)) {
      setStackID(meta.supportedStacks[0]);
    }
    setFormError('');
  };

  const handleEngineChange = (nextEngine: EngineID) => {
    setEngine(nextEngine);
    if (sourceID && !props.assets.some(a => a.id === sourceID && assetMatchesEngine(a, nextEngine))) {
      setSourceID('');
    }
    setFormError('');
  };

  const minTrials = specVersion === '2.0' ? 1 : 3;
  const maxTrialsLimit = specVersion === '2.0' ? 576 : 96;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (locked.current || props.busy || !request.trim()) return;
    if (!runtimeReady) { setFormError('当前规划模式未就绪，请检查连接或服务配置。'); return; }
    if (!sourceReady) { setFormError(`${ENGINE_META[engine].shortLabel} 上传工程模式需要选择本项目中的 .${expectedExt} 文件。`); return; }
    if (!Number.isInteger(maxTrials) || maxTrials < minTrials || maxTrials > maxTrialsLimit || !Number.isInteger(timeout) || timeout < 5 || timeout > 86400) {
      setFormError(`工况预算须为 ${minTrials}–${maxTrialsLimit} 的整数，超时须为 5–86400 秒。`);
      return;
    }
    let targetRequest = request.trim();
    if (specVersion === '2.0' && runtime === 'pi') {
      const ctxParts = [
        `engine=${engine}`,
        `device_pack=${devicePack}`,
        effectiveSourceMode === 'parameterized_builder' ? `project_source=parameterized_builder(${stackID})` : `project_source=uploaded_asset(${sourceID || 'none'})`,
      ];
      if (upstreamRefs.length) {
        ctxParts.push(`upstream_artifacts=${upstreamRefs.map(a => `${a.role}:${a.asset_id}${a.sha256 ? '@' + a.sha256 : ''}`).join(',')}`);
      }
      if (!targetRequest.includes(`engine=${engine}`)) {
        targetRequest = `${targetRequest}\n[Workbench v2 选择: ${ctxParts.join('; ')}]`;
      }
    }
    if (targetRequest.length > 12000) { setFormError('设计目标超过 12000 字符，请缩短目标。'); return; }

    locked.current = true;
    setFormError('');
    try {
      const sendSourceID = specVersion === '2.0' && effectiveSourceMode === 'parameterized_builder' ? undefined : (sourceID || undefined);
      await props.onCreate({
        title: title.trim() || (parent ? '派生 · ' : '') + (specVersion === '2.0' ? `[${ENGINE_META[engine].shortLabel}] ` : '') + request.trim().slice(0, 32),
        request: targetRequest,
        workflow,
        runtime,
        execution_mode: executionMode,
        source_asset_id: sendSourceID,
        parent_run_id: parent?.id,
        require_review: true,
        spec_version: specVersion,
        budget: { max_trials: maxTrials, timeout_seconds: timeout },
      });
      setRequest(''); setTitle(''); setParent(undefined); setUpstreamRefs([]);
    } catch (error) {
      setFormError(error instanceof Error ? error.message : '生成计划失败。');
    } finally {
      locked.current = false;
    }
  };

  const runBadgeText = run?.spec && isSpecV2(run.spec)
    ? `${ENGINE_META[run.spec.engine].shortLabel} · ${run.execution_mode === 'demo' ? 'DEMO' : 'NATIVE'}`
    : run?.execution_mode === 'demo' ? 'DEMO' : 'FDTD';

  return <aside className="pi-panel" hidden={props.hidden} aria-label="Pi 实验规划与结果解析">
    <header className="pane-heading pi-heading">
      <h2><Sparkles size={17} />Pi 副驾驶</h2>
      <div>
        <button className="icon-button" onClick={props.onEnvironment} title="规划与执行环境" aria-label="查看规划与执行环境"><SlidersHorizontal size={15} /></button>
        <button className="icon-button" onClick={props.onClose} title="收起 Pi 面板" aria-label="收起 Pi 面板"><PanelRightClose size={16} /></button>
      </div>
    </header>
    <div className="pi-thread" ref={thread}>
      {!run ? <div className="pi-welcome">
        <span className="pi-welcome-icon"><Sparkles size={28} /></span>
        <h3>让想法成为可验证的实验</h3>
        <p>支持 Lumerical 六大求解引擎与五类器件包（Spec v2.0），并完整兼容经典 MZI v1.0 流程。先审核计划，再排队求解。</p>
        <div className="pi-prompt-list">
          <button onClick={() => { setSpecVersion('2.0'); setDevicePack('mmi_splitter'); setEngine('mode_eme'); setSourceMode('parameterized_builder'); setStackID('soi_220nm'); setRequest('使用 MODE EME 评估 SOI 220nm 1x2 MMI 分束器长度与工艺角点，目标 IL ≤ 3.6 dB、分光不平衡度 ≤ 0.4 dB。'); setWorkflow('design'); textarea.current?.focus(); }}>
            <Layers size={14} /><span>Spec v2 · MODE EME MMI 分束器示例</span><ArrowUpRight size={13} />
          </button>
          <button onClick={() => { setSpecVersion('2.0'); setDevicePack('thermal_phase_shifter'); setEngine('heat'); setSourceMode('parameterized_builder'); setStackID('soi_220nm'); setRequest('使用 HEAT 评估带空气隔离槽的热光移相器，在最高温度 ≤ 750 K 约束下权衡 Pπ 与邻臂热串扰，并导出温度场 .mat。'); setWorkflow('design'); textarea.current?.focus(); }}>
            <Cpu size={14} /><span>Spec v2 · HEAT 热光移相器权衡</span><ArrowUpRight size={13} />
          </button>
          <button onClick={() => { setSpecVersion('1.0'); setRequest(exampleRequest); setWorkflow('improve'); textarea.current?.focus(); }}>
            <GitBranch size={14} /><span>Spec v1 · 经典 MZI 臂宽与 ±10 nm 容差</span><ArrowUpRight size={13} />
          </button>
        </div>
        <div className="pi-capability">
          <Info size={13} />
          <p>离线演示模式对 v2.0 提供固定 MMI 示例、对 v1.0 提供固定 MZI 模板。启用 Pi Agent 后可规划全部 6 引擎与跨引擎 .mat/.sparam 派生。</p>
        </div>
      </div> : <>
        <div className="pi-message">
          <span className="message-avatar user"><UserRound size={16} /></span>
          <div>
            <header><strong>我</strong><time>{formatTime(run.created_at)}</time></header>
            <div className="user-message">{run.request.length > 500 ? <details><summary>{run.request.slice(0, 180)}…</summary><p>{run.request}</p></details> : run.request}</div>
          </div>
        </div>
        <div className="pi-message">
          <span className="message-avatar"><Bot size={16} /></span>
          <div>
            <header>
              <strong>{run.runtime === 'pi' ? 'Pi' : '离线规划'}</strong>
              <span className="message-runtime">{runBadgeText}</span>
              <time>{formatTime(run.updated_at)}</time>
            </header>
            <p className="assistant-message">
              {run.status === 'planning' ? '正在整理目标并生成受约束实验规范。'
                : run.status === 'awaiting_review' ? '已生成实验计划，请在下方核对或编辑参数后再确认执行。'
                : run.status === 'completed' ? '结果已归档，可在画布核对多模态曲线、门禁状态与诊断建议。'
                : run.status === 'queued' ? '计划已进入队列，等待匹配能力的执行器领取。'
                : run.status === 'running' ? '执行器正在按已确认的计划运行。'
                : run.status === 'failed' ? '本次实验未完成，请查看失败原因与事件记录。'
                : '本次实验已取消。'}
            </p>
          </div>
        </div>
        {run.error && <div className="form-error run-error" role="alert">{run.error}</div>}
        {run.status === 'awaiting_review' && run.spec ? (
          <SpecReview
            key={run.id}
            run={run as Run & { spec: Spec }}
            planSummary={events.find(event => event.type === 'plan_ready')?.message}
            workers={props.workers}
            busy={props.busy}
            connected={props.connected}
            onApprove={props.onApprove}
          />
        ) : <>
          <div className="pi-run-state">
            <StatusBadge status={run.status} />
            <span>{run.spec ? `${run.spec.max_trials} 个工况 · v${run.spec.version}` : `预算 ${run.budget.max_trials} 个工况`}</span>
          </div>
          {run.spec && <details className="pi-details readonly-plan">
            <summary>实验计划 <span>v{run.spec.version} · 只读</span></summary>
            <PlanSummary spec={run.spec} />
            {!!run.spec.assumptions?.length && <ul className="assumption-list">{run.spec.assumptions.map((item, index) => <li key={index}>{item}</li>)}</ul>}
            <details className="raw-spec"><summary>查看完整规范 JSON</summary><pre>{JSON.stringify(run.spec, null, 2)}</pre></details>
          </details>}
          {run.result && <div className="pi-result-note">
            <header>
              <Check size={14} />
              <strong>{provenanceLabel(run.result.provenance)}</strong>
              <span className={run.result.physics_status === 'physically_invalid' ? 'warning-text' : ''}>
                {run.result.physics_status === 'physically_invalid' ? 'PHYSICALLY INVALID' : run.result.validation_status === 'demo_only' ? 'DEMO ONLY' : 'NEEDS REVIEW'}
              </span>
            </header>
            <p>{run.result.summary}</p>
            <button
              className="button button-small"
              onClick={() => {
                if (isSpecV2(run.spec)) {
                  props.onIterate(
                    `基于运行 ${run.id}（${ENGINE_META[run.spec.engine].shortLabel} / ${run.spec.device_pack}）的已归档结果与门禁状态，继续优化候选参数或修正仿真设置，请给出待审计划。`,
                    { parent: run, specVersion: '2.0', engine: run.spec.engine, devicePack: run.spec.device_pack, upstreamArtifacts: run.result?.produced_artifacts },
                  );
                } else {
                  props.onIterate('基于当前实验结果，继续优化候选臂宽，降低工艺偏差引起的 ER 变化。', { parent: run, specVersion: '1.0' });
                }
              }}
              disabled={!props.connected || props.busy}
            ><GitBranch size={13} />派生下一次待审实验</button>
          </div>}
        </>}
        {isPending(run.status) && <button className="text-button cancel-run" onClick={props.onCancel} disabled={props.busy || !props.connected}><Square size={11} />{run.status === 'awaiting_review' || run.status === 'planning' ? '取消此计划' : '取消实验'}</button>}
        <details className="pi-details event-details" open={run.status === 'failed'}>
          <summary>执行事件 <span>{events.length}</span><i className={'stream-dot' + (props.eventsConnected ? ' online' : '')} /></summary>
          <div className="event-list">
            {events.length ? events.map(event => <div className={'event-item event-' + event.type} key={event.id}>
              <CircleDashed size={11} />
              <div>
                <header><strong>{eventTitles[event.type] || event.type}</strong><time>{formatTime(event.created_at)}</time></header>
                <p>{event.message}</p>
                {event.data != null && <details className="event-data"><summary>事件数据</summary><pre>{JSON.stringify(event.data, null, 2)}</pre></details>}
              </div>
            </div>) : <p className="empty-copy">正在连接执行记录…</p>}
          </div>
          <div className="event-stream-label">{props.eventsFinished ? '记录已归档' : props.eventsConnected ? '实时事件流' : '正在连接事件流'}</div>
        </details>
      </>}
    </div>

    <form className="pi-composer" onSubmit={event => void submit(event)}>
      {parent && <div className="composer-parent">
        <GitBranch size={12} />
        <span title={parent.title}>派生自：{parent.title} ({parent.id})</span>
        <button type="button" className="icon-button" onClick={() => { setParent(undefined); setUpstreamRefs([]); }} aria-label="移除父实验关联"><X size={12} /></button>
      </div>}
      {upstreamRefs.length > 0 && <div className="composer-upstream-chips">
        {upstreamRefs.map(art => <span key={art.asset_id} className="sha-chip" title={art.sha256 || art.asset_id}>
          {art.role} · {art.asset_id.slice(0, 12)}{art.sha256 ? ` · ${art.sha256.slice(0, 8)}` : ''}
        </span>)}
      </div>}
      {parent && runtime === 'pi' && <p className="composer-source-note">Pi 将读取父实验的已归档指标与物理门禁状态，进行两级诊断后再生成待审计划。</p>}

      <div className="composer-top">
        <label className="visually-hidden" htmlFor="pi-request">实验目标与修改要求</label>
        <textarea
          ref={textarea}
          id="pi-request"
          required
          rows={3}
          maxLength={10000}
          value={request}
          onChange={event => { setRequest(event.target.value); setFormError(''); }}
          placeholder="输入设计目标、器件参数范围或跨引擎仿真需求…"
          onKeyDown={event => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }}
        />
        <button className="icon-button" type="button" onClick={props.onUpload} aria-label="上传项目资料" title="上传 .fsp/.lms/.ldev/.icp 或资料" disabled={!props.connected || props.busy}><Paperclip size={15} /></button>
      </div>

      <div className="composer-modes">
        <label><span className="visually-hidden">规划模式</span>
          <select value={runtime} onChange={event => { pendingDefaultRuntime.current = false; setRuntime(event.target.value as CreateRun['runtime']); }}>
            {Object.entries(runtimeNames).map(([id, label]) => <option value={id} key={id} disabled={id !== runtime && !props.runtimes.find(item => item.id === id)?.available}>{label}{!props.runtimes.find(item => item.id === id)?.available ? ' · 未就绪' : ''}</option>)}
          </select><ChevronDown size={11} />
        </label>
        <label><span className="visually-hidden">执行环境</span>
          <select value={executionMode} onChange={event => {
            const nextMode = event.target.value as CreateRun['execution_mode'];
            setExecutionMode(nextMode);
            if (nextMode === 'lumerical' && sourceID && !props.assets.some(a => a.id === sourceID && (specVersion === '2.0' ? assetMatchesEngine(a, engine) : a.kind === 'fsp'))) {
              setSourceID('');
            }
          }}>
            <option value="demo">离线/开源模型</option>
            <option value="lumerical" disabled={!onlineRealWorkersForEngine.length && executionMode !== 'lumerical'}>
              Lumerical 原生{!onlineRealWorkersForEngine.length ? ' · 未就绪' : ` · ${onlineRealWorkersForEngine.length} 在线`}
            </option>
          </select><ChevronDown size={11} />
        </label>
      </div>

      <div className="composer-v2-bar">
        <div className="composer-version-toggle" role="group" aria-label="实验规范协议版本">
          <button type="button" className={specVersion === '2.0' ? 'active' : ''} onClick={() => setSpecVersion('2.0')}>Spec v2.0</button>
          <button type="button" className={specVersion === '1.0' ? 'active' : ''} onClick={() => setSpecVersion('1.0')}>MZI v1.0</button>
        </div>
        <span className={'composer-worker-badge' + (matchedWorkers.length ? ' online' : '')} title="按 worker.engines 匹配在线执行器">
          <Cpu size={11} />{matchedWorkers.length ? `${matchedWorkers.length} 匹配执行器` : '暂无匹配执行器'}
        </span>
      </div>

      {specVersion === '2.0' && <div className="composer-v2-selectors">
        <label>
          <span className="visually-hidden">求解引擎</span>
          <select aria-label="选择求解引擎" value={engine} onChange={event => handleEngineChange(event.target.value as EngineID)}>
            {ALL_ENGINES.map(id => {
              const supported = packMeta.supportedEngines.includes(id);
              const count = props.workers.filter(w => workerSupportsEngine(w, executionMode, id)).length;
              return <option key={id} value={id} disabled={!supported}>{ENGINE_META[id].shortLabel} (.{ENGINE_META[id].ext}){count ? ` · ${count} 在线` : ''}{!supported ? ' · 当前器件包不支持' : ''}</option>;
            })}
          </select>
          <ChevronDown size={11} />
        </label>
        <label>
          <span className="visually-hidden">器件包</span>
          <select aria-label="选择器件包" value={devicePack} onChange={event => handlePackChange(event.target.value as DevicePackID)}>
            {DEVICE_PACK_FAMILIES.map(family => <optgroup key={family.id} label={family.label}>
              {family.packs.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}
            </optgroup>)}
          </select>
          <ChevronDown size={11} />
        </label>
      </div>}

      <details className="composer-settings">
        <summary>
          <SlidersHorizontal size={12} />
          {maxTrials} 工况预算 · {Math.round(timeout / 60 * 10) / 10} 分钟{specVersion === '2.0' ? ` · ${effectiveSourceMode === 'parameterized_builder' ? STACK_LABELS[stackID] : '.' + expectedExt}` : ''}
          <ChevronDown size={11} />
        </summary>
        <div className="composer-settings-grid">
          <label className="field full">实验名称 <span>选填</span><input maxLength={160} value={title} onChange={event => setTitle(event.target.value)} placeholder="根据设计目标自动命名" /></label>
          <label className="field full">工作模式
            <select value={workflow} onChange={event => setWorkflow(event.target.value as Workflow)}>
              {Object.entries(workflowNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          {specVersion === '2.0' && <>
            <label className="field">工程来源
              <select value={effectiveSourceMode} disabled={devicePack === 'custom_project'} onChange={event => {
                const next = event.target.value as 'parameterized_builder' | 'uploaded_asset';
                setSourceMode(next);
                if (next === 'parameterized_builder') setSourceID('');
              }}>
                {devicePack !== 'custom_project' && <option value="parameterized_builder">参数化构建器</option>}
                <option value="uploaded_asset">已上传原生工程 (.{expectedExt})</option>
              </select>
            </label>
            {effectiveSourceMode === 'parameterized_builder' ? (
              <label className="field">工艺材料栈
                <select value={stackID} onChange={event => setStackID(event.target.value as StackID)}>
                  {packMeta.supportedStacks.map(st => <option key={st} value={st}>{STACK_LABELS[st]}</option>)}
                </select>
              </label>
            ) : (
              <label className="field">关联工程 (.{expectedExt})
                <select value={sourceID} onChange={event => setSourceID(event.target.value)}>
                  <option value="">{executionMode === 'lumerical' ? `请选择 .${expectedExt} 工程` : '可选上传工程'}</option>
                  {allowedAssets.map(asset => <option key={asset.id} value={asset.id}>{asset.name}</option>)}
                </select>
              </label>
            )}
          </>}
          {specVersion === '1.0' && <label className="field full">关联资料
            <select value={sourceID} onChange={event => setSourceID(event.target.value)}>
              <option value="">{executionMode === 'lumerical' ? '请选择 .fsp 工程' : '无关联资料'}</option>
              {allowedAssets.map(asset => <option key={asset.id} value={asset.id}>{asset.name}</option>)}
            </select>
          </label>}
          <label className="field">最大工况数<input type="number" min={minTrials} max={maxTrialsLimit} step={1} required value={maxTrials} onChange={event => setMaxTrials(Number(event.target.value))} /></label>
          <label className="field">超时 / 秒<input type="number" min={5} max={86400} step={1} required value={timeout} onChange={event => setTimeoutValue(Number(event.target.value))} /></label>
          <p className="full composer-source-note">
            {specVersion === '2.0'
              ? (runtime === 'demo' ? '离线演示 v2 仅提供固定 MMI 构建示例；切换 Pi Agent 后可按所选引擎、材料栈与父实验证据生成完整计划。' : '所有新提交均强制 require_review=true，Go 审核端点通过后才会进入求解队列。')
              : '资料会记录为实验来源。演示模板不自动提取论文或重建工程。'}
          </p>
        </div>
      </details>

      {formError && <div className="form-error" role="alert">{formError}</div>}
      {requiresAsset && !sourceReady && <p className="composer-warning">请在预算设置中关联 .{expectedExt} 工程文件。</p>}
      {specVersion === '2.0' && runtime === 'demo' && (parent || sourceID || executionMode === 'lumerical') && (
        <p className="composer-warning">离线演示 v2 仅支持无父实验、无上传资产的 demo 构建示例；派生或原生工程请切换 Pi Agent 或 MZI v1.0。</p>
      )}
      <div className="composer-footer">
        <button className="command-hint" type="button" onClick={props.onCommand}><kbd>{commandModifier} K</kbd><span>快捷指令</span></button>
        <button className={'button plan-button' + (run?.status === 'awaiting_review' ? '' : ' button-primary')} disabled={props.busy || !props.connected || !runtimeReady || !sourceReady || !request.trim()}>
          {props.busy ? <LoaderCircle size={13} className="spin" /> : <Send size={13} />}生成待审计划
        </button>
      </div>
    </form>
  </aside>;
}
