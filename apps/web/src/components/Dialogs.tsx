import { useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { BookOpen, Check, Cpu, Download, FileText, FlaskConical, GitCompareArrows, KeyRound, LoaderCircle, Plus, Upload, X } from 'lucide-react';
import type { Asset, Run, RuntimeStatus, WorkerStatus } from '../types';
import { ENGINE_META, isSpecV2, isWorkerOnline } from '../types';
import { getToken, setToken } from '../api';
import { formatBytes, formatTime, StatusBadge } from './RunStatus';

export const exampleRequest = '比较 1.35、1.5、1.75、2 μm 四种 MZI 干涉臂宽度。干涉臂长 200 μm，波段 1500–1600 nm，TE0 输入。分别计算名义和单臂 ±10 nm 工况，保持名义驱动不变。名义最低对比度目标 30 dB，最大对比度变化不超过 5 dB，名义插损不超过 1 dB。';

export function Modal({ title, subtitle, onClose, children, wide = false }: { title: string; subtitle?: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
    const element = ref.current;
    if (element && !element.open) element.showModal();
    return () => { if (element?.open) element.close(); if (previous?.isConnected) previous.focus(); };
  }, []);
  return <dialog ref={ref} className={'modal' + (wide ? ' modal-wide' : '')} aria-label={title} onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === ref.current) onClose(); }}><div className="modal-inner"><header className="modal-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div><button className="icon-button" onClick={onClose} aria-label="关闭对话框"><X size={17} /></button></header>{children}</div></dialog>;
}

export function ProjectDialog({ onClose, onCreate }: { onClose: () => void; onCreate: (name: string, description: string) => Promise<void> }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const locked = useRef(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (locked.current) return;
    locked.current = true; setBusy(true); setError('');
    try { await onCreate(name.trim(), description.trim()); onClose(); }
    catch (e) { setError(e instanceof Error ? e.message : '创建失败'); }
    finally { locked.current = false; setBusy(false); }
  };
  return <Modal title="新建研究项目" subtitle="资料、实验与派生记录共享同一个项目。" onClose={onClose}><form onSubmit={submit}><label className="field">项目名称<input autoFocus required maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="例如：SOI 220nm MMI 与热光移相器研究" /></label><label className="field">项目说明 <span>选填</span><textarea rows={3} maxLength={2000} value={description} onChange={e => setDescription(e.target.value)} placeholder="器件、研究目标与当前阶段" /></label>{error && <div className="form-error" role="alert">{error}</div>}<footer className="modal-actions"><button type="button" className="button" onClick={onClose}>取消</button><button className="button button-primary" disabled={busy || !name.trim()}>{busy ? <LoaderCircle size={14} className="spin" /> : <Plus size={14} />}创建项目</button></footer></form></Modal>;
}

export function TokenDialog({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [value, setValue] = useState(getToken());
  return <Modal title="连接设置" subtitle="访问令牌只保存在当前浏览器会话。" onClose={onClose}><form onSubmit={event => { event.preventDefault(); setToken(value.trim()); onSaved(); onClose(); }}><label className="field">控制面 API 访问令牌<input autoFocus type="password" autoComplete="off" value={value} onChange={event => setValue(event.target.value)} placeholder="本机开发模式可留空" /></label><div className="notice"><KeyRound size={17} /><p>这里填写 API_TOKEN。模型密钥与执行器令牌在服务端配置。</p></div><footer className="modal-actions"><button type="button" className="button" onClick={onClose}>取消</button><button className="button button-primary"><Check size={14} />保存并重连</button></footer></form></Modal>;
}

export function GuideDialog({ onClose }: { onClose: () => void }) {
  return <Modal title="工作台使用指南" subtitle="先规划，再确认；跨引擎全链路留痕。" onClose={onClose}>
    <div className="guide-content">
      <BookOpen size={25} />
      <h3>Spec v2.0 多引擎与 v1.0 兼容流程</h3>
      <ol>
        <li>在右侧 Pi 面板选择规范版本（<strong>Spec v2.0</strong> 支持 FDTD / MODE FDE / MODE EME / varFDTD / HEAT / INTERCONNECT 六大引擎与 5 类器件包；<strong>MZI v1.0</strong> 保留经典臂宽容差流程）。</li>
        <li>选择参数化构建材料栈（SOI 220 nm / SiN 400 nm）或上传匹配后缀的原生工程（<code>.fsp</code> / <code>.lms</code> / <code>.ldev</code> / <code>.icp</code>）。</li>
        <li>生成待审计划后，在审核卡中编辑候选参数表、工艺角点、白名单求解器设置与目标，确认后由 Go 排队执行。</li>
        <li>在画布查看 S 参数（dB / 线性 / 相位 / 群延时）、损耗预算分解、模式色散、热光与电路汇总、Pareto 权衡及两级诊断卡，并一键采纳建议派生下一轮待审实验。</li>
      </ol>
      <h3>复核外部光谱</h3>
      <p>打开左侧“光谱复核”，下载 MMI 或 MZI 示例 CSV。按表头填入线性功率，上传后可查看最差波长、缺失采样与数值门槛。复核只读取文件，不创建计算任务。</p>
      <h3>键盘与历史对比</h3>
      <p>Cmd / Ctrl + K 打开指令栏，Escape 关闭。按住 Cmd / Ctrl 点击另一项实验可设为比较基线；跨引擎或不同网格的运行仅展示参考，不计算非法差值。</p>
      <h3>科学诚实与结果来源</h3>
      <p>所有合成结果均明确标为 <code>analytic-demo</code> / <code>DEMO ONLY</code>；开源数值、外部导入与原生 Lumerical 结果保留 <code>needs_review</code> 直到完成独立物理收敛验证。物理门禁否决时仍保留原始光谱供排错，且不计入达标或 Pareto 最优。</p>
    </div>
    <footer className="modal-actions"><button className="button button-primary" onClick={onClose}>返回工作台</button></footer>
  </Modal>;
}

export function CompareDialog({ run, runs, compareID, onSelect, onClose }: { run: Run; runs: Run[]; compareID?: string; onSelect: (id: string) => void; onClose: () => void }) {
  const [query, setQuery] = useState('');
  const candidates = runs.filter(item => item.id !== run.id && (item.title + ' ' + item.id).toLowerCase().includes(query.toLowerCase()));
  return <Modal title="选择比较基线" subtitle={'当前实验：' + run.title} onClose={onClose}>
    <label className="field">查找实验<input autoFocus value={query} onChange={event => setQuery(event.target.value)} placeholder="实验名称或 ID" /></label>
    <div className="compare-options">
      {candidates.length ? candidates.map(item => {
        const tag = item.spec && isSpecV2(item.spec) ? `${ENGINE_META[item.spec.engine].shortLabel} · ${item.spec.device_pack}` : 'MZI v1.0';
        return <button className={'compare-option' + (compareID === item.id ? ' selected' : '')} key={item.id} onClick={() => { onSelect(item.id); onClose(); }}>
          <GitCompareArrows size={17} />
          <span><strong>{item.title}</strong><small>{tag} · {formatTime(item.created_at, true)} · {item.result ? item.result.provenance : item.spec ? '计划已生成，暂无结果' : '等待计划'}</small></span>
          <StatusBadge status={item.status} />
        </button>;
      }) : <p className="empty-copy">{runs.length > 1 ? '没有匹配的实验。' : '至少需要两次实验。先从当前实验派生一个新版本。'}</p>}
    </div>
    <footer className="modal-actions">{compareID && <button className="button" onClick={() => { onSelect(''); onClose(); }}>退出比较</button>}<button className="button" onClick={onClose}>关闭</button></footer>
  </Modal>;
}

export function AssetsDialog({ assets, canUpload, busy, onUpload, onDownload, onClose }: { assets: Asset[]; canUpload: boolean; busy: boolean; onUpload: () => void; onDownload: (asset: Asset) => void; onClose: () => void }) {
  return <Modal title="项目资料与产物" subtitle="保存工程 (.fsp/.lms/.ldev/.icp)、跨引擎产物 (.sparam/.mat/.json) 与论文资料，记录 SHA-256 指纹。上限 256 MiB。" onClose={onClose} wide>
    <div className="asset-table">
      {assets.length ? assets.map(asset => <div className="asset-detail-row" key={asset.id}>
        <FileText size={19} />
        <div>
          <strong>{asset.name}</strong>
          <p>{formatBytes(asset.size)} · {asset.kind || 'file'}{asset.run_id ? ` · 产自 ${asset.run_id}` : ''} · {formatTime(asset.created_at, true)}</p>
          <code title={asset.sha256}>SHA-256 {asset.sha256}</code>
        </div>
        <button className="icon-button" onClick={() => onDownload(asset)} aria-label={'下载 ' + asset.name}><Download size={16} /></button>
      </div>) : <div className="empty-copy">尚未上传资料。添加原生工程（.fsp/.lms/.ldev/.icp）或论文后，可以在实验规划时关联。</div>}
    </div>
    <footer className="modal-actions"><button className="button" onClick={onClose}>关闭</button><button className="button button-primary" onClick={onUpload} disabled={!canUpload || busy}><Upload size={14} />上传资料</button></footer>
  </Modal>;
}

export function EnvironmentDialog({ runtimes, workers, onRefresh, onToken, onClose }: { runtimes: RuntimeStatus[]; workers: WorkerStatus[]; onRefresh: () => void; onToken: () => void; onClose: () => void }) {
  return <Modal title="执行环境" subtitle="规划能力与六大求解引擎执行器状态均来自控制面实时记录。" onClose={onClose} wide>
    <h3 className="dialog-section-label">规划</h3>
    <div className="environment-list">
      {(['pi', 'demo'] as const).map(id => {
        const item = runtimes.find(runtime => runtime.id === id);
        return <div className="environment-row" key={id}>
          <FlaskConical size={18} />
          <div><strong>{id === 'pi' ? 'Pi Agent' : '离线演示模板'}</strong><p>{item?.detail || '尚未收到服务状态'}</p></div>
          <span className={'connection-label' + (item?.available ? ' online' : '')}>{item?.available ? '可用' : '未就绪'}</span>
        </div>;
      })}
    </div>
    <h3 className="dialog-section-label">执行器与引擎能力</h3>
    <div className="environment-list">
      {workers.length ? workers.map(worker => <div className="environment-row" key={worker.id}>
        <Cpu size={19} />
        <div>
          <strong>{worker.name}</strong>
          <p>{worker.mode === 'demo' ? '离线/开源求解器' : 'Lumerical 原生执行器'} · {worker.status}<br />最后心跳 {formatTime(worker.last_seen, true)}</p>
          {worker.engines && worker.engines.length > 0 && <div className="worker-engine-tags">
            {worker.engines.map(eng => <span key={eng} className="engine-tag">{ENGINE_META[eng]?.shortLabel || eng}</span>)}
          </div>}
        </div>
        <span className={'connection-label' + (isWorkerOnline(worker) ? ' online' : '')}>{isWorkerOnline(worker) ? '在线' : '离线'}</span>
      </div>) : <p className="empty-copy">没有执行器记录。启动本地 Worker 后会自动显示其注册的引擎能力列表。</p>}
    </div>
    <p className="environment-footnote">CPU、内存与商业许可证占用尚未接入。真实 Lumerical 求解需在授权工作站完成 M6 基线核验。</p>
    <footer className="modal-actions"><button className="button" onClick={onToken}><KeyRound size={14} />连接设置</button><button className="button" onClick={onRefresh}>刷新状态</button><button className="button button-primary" onClick={onClose}>完成</button></footer>
  </Modal>;
}
