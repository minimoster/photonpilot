import { useRef, useState } from 'react';
import { ChevronDown, GitBranch, LoaderCircle, SlidersHorizontal, X } from 'lucide-react';
import type { Asset, CreateRun, Run, RuntimeStatus, WorkerStatus, Workflow } from '../types';
import { runtimeNames, workflowNames } from '../types';
import { Modal } from './Dialogs';

export interface ComposerSeed { request: string; parent?: Run }
interface Props {
  assets: Asset[];
  runtimes: RuntimeStatus[];
  workers: WorkerStatus[];
  connected: boolean;
  busy: boolean;
  seed: ComposerSeed;
  onCreate: (input: CreateRun) => Promise<void>;
  onClose: () => void;
}

export default function PlannerDialog({ assets, runtimes, workers, connected, busy, seed, onCreate, onClose }: Props) {
  const [request, setRequest] = useState(seed.request);
  const [title, setTitle] = useState('');
  const [workflow, setWorkflow] = useState<Workflow>(seed.parent ? 'improve' : 'design');
  const [runtime, setRuntime] = useState<CreateRun['runtime']>(seed.parent?.runtime || 'demo');
  const [execution, setExecution] = useState<CreateRun['execution_mode']>(seed.parent?.execution_mode || 'demo');
  const [sourceID, setSourceID] = useState(seed.parent?.source_asset_id || '');
  const [maxTrials, setMaxTrials] = useState(seed.parent?.budget.max_trials || 12);
  const [timeout, setTimeoutValue] = useState(seed.parent?.budget.timeout_seconds || 300);
  const [parent, setParent] = useState(seed.parent);
  const [formError, setFormError] = useState('');
  const locked = useRef(false);
  const available = (id: string) => runtimes.some(item => item.id === id && item.available);
  const real = execution === 'lumerical';
  const online = workers.some(worker => worker.mode === 'lumerical');
  const allowed = real ? assets.filter(asset => asset.kind === 'fsp') : assets;
  const blocked = !connected ? '工作台未连接，请检查连接设置。'
    : !available(runtime) ? '规划服务未就绪，请检查执行环境。'
    : real && !online ? '未发现在线的 Lumerical 执行器。'
    : real && !allowed.some(asset => asset.id === sourceID) ? '请先在项目资料中上传 .fsp 工程并在此选择。'
    : '';
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (locked.current || busy || blocked || !request.trim()) return;
    if (!Number.isInteger(maxTrials) || maxTrials < 3 || maxTrials > 96 ||
        !Number.isInteger(timeout) || timeout < 5 || timeout > 86400) {
      setFormError('工况预算须为 3–96 的整数，超时须为 5–86400 秒。'); return;
    }
    locked.current = true;
    setFormError('');
    try {
      await onCreate({
        title: title.trim() || (parent ? '派生 · ' : '') + request.trim().slice(0, 36),
        request: request.trim(), workflow, runtime, execution_mode: execution, source_asset_id: sourceID || undefined,
        parent_run_id: parent?.id, require_review: true, budget: { max_trials: maxTrials, timeout_seconds: timeout },
      });
    } catch (error) { setFormError(error instanceof Error ? error.message : '生成计划失败。'); }
    finally { locked.current = false; }
  };

  return <Modal title={parent ? '派生实验计划' : '自定义实验计划'} subtitle="MZI 臂宽扫描 · 生成计划后可以修改参数，确认后才开始计算。" onClose={onClose} wide>
    <form className="plan-dialog" onSubmit={submit}>
      {parent && <div className="composer-parent">
        <GitBranch size={14}/><span title={parent.title}>派生自：{parent.title}</span>
        <button type="button" className="icon-button" onClick={() => setParent(undefined)} aria-label="移除父实验关联"><X size={14}/></button>
      </div>}
      <label className="field">实验目标
        <textarea required autoFocus rows={3} maxLength={10000} value={request} placeholder="例如，比较不同臂宽下单臂偏差对输出对比度的影响。"
          onChange={event => { setRequest(event.target.value); setFormError(''); }}
          onKeyDown={event => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} />
      </label>
      <div className="plan-dialog-grid">
        <label className="field">规划方式
          <select value={runtime} onChange={event => setRuntime(event.target.value as CreateRun['runtime'])}>
            {Object.entries(runtimeNames).map(([id, label]) => <option value={id} key={id} disabled={!available(id)}>
              {label}{!available(id) ? ' · 未就绪' : ''}
            </option>)}
          </select>
        </label>
        <label className="field">执行环境
          <select value={execution} onChange={event => {
            const mode = event.target.value as CreateRun['execution_mode'];
            setExecution(mode);
            if (mode === 'lumerical' && !assets.some(asset => asset.id === sourceID && asset.kind === 'fsp')) setSourceID('');
          }}>
            <option value="demo">解析演示</option>
            <option value="lumerical" disabled={!online}>Lumerical FDTD{!online ? ' · 未就绪' : ''}</option>
          </select>
        </label>
      </div>
      <p className="scope-note">{runtime === 'demo'
        ? '离线规划使用固定模板，不解析文字中的数值。请在下一步编辑臂宽、波段与偏差。'
        : parent ? 'Pi 将读取父实验的条件和已归档指标，结合目标提出新计划。' : 'Pi 根据目标生成计划。关联资料仅提供元数据。'}</p>
      {(real || allowed.length > 0) && <label className="field">{real ? 'FDTD 工程' : '关联资料（选填）'}
        <select value={sourceID} onChange={event => setSourceID(event.target.value)}>
          <option value="">{real ? '选择 .fsp 工程' : '无关联资料'}</option>
          {allowed.map(asset => <option key={asset.id} value={asset.id}>{asset.name}</option>)}
        </select>
      </label>}
      <details className="composer-settings">
        <summary><SlidersHorizontal size={15}/>名称与预算 · 最多 {maxTrials} 个工况 · {timeout} 秒<ChevronDown size={13}/></summary>
        <div className="plan-dialog-grid">
          <label className="field">实验名称（选填）<input maxLength={160} value={title} onChange={event => setTitle(event.target.value)} placeholder="默认根据目标命名" /></label>
          <label className="field">任务意图<select value={workflow} onChange={event => setWorkflow(event.target.value as Workflow)}>
            {Object.entries(workflowNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select></label>
          <label className="field">最大工况数<input type="number" min={3} max={96} step={1} required value={maxTrials} onChange={event => setMaxTrials(Number(event.target.value))} /></label>
          <label className="field">超时 / 秒<input type="number" min={5} max={86400} step={1} required value={timeout} onChange={event => setTimeoutValue(Number(event.target.value))} /></label>
        </div>
      </details>
      {(formError || blocked) && <div className="form-error" role="alert">{formError || blocked}</div>}
      <footer className="modal-actions">
        <button type="button" className="button" disabled={busy} onClick={onClose}>取消</button>
        <button className="button button-primary" disabled={!!blocked || busy || !request.trim()}>
          {busy && <LoaderCircle size={15} className="spin"/>}生成计划
        </button>
      </footer>
    </form>
  </Modal>;
}
