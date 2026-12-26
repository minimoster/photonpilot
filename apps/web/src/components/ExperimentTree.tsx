import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Circle, CircleCheck, CircleDashed, FileText, FileChartColumn, FolderOpen, GitBranch, GitCompareArrows, LoaderCircle, Plus, Search, Upload, X } from 'lucide-react';
import type { Asset, Project, Run } from '../types';
import { ENGINE_META, isSpecV2, statusNames } from '../types';
import { formatBytes, formatTime } from './RunStatus';

interface Props {
  projects: Project[];
  projectID: string;
  runs: Run[];
  runID?: string;
  compareID?: string;
  assets: Asset[];
  connected: boolean;
  loading: boolean;
  busy: boolean;
  onProject: (id: string) => void;
  onSelect: (id: string, compare: boolean) => void;
  onNew: () => void;
  onDerive: () => void;
  onCompare: () => void;
  onNewProject: () => void;
  onUpload: () => void;
  onDownload: (asset: Asset) => void;
  onAssets: () => void;
  onClose: () => void;
  audit: boolean;
  onAudit: () => void;
}

export default function ExperimentTree(props: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [filesOpen, setFilesOpen] = useState(true);
  const [query, setQuery] = useState('');
  const list = useRef<HTMLOListElement>(null);
  const ordered = useMemo(() => {
    const sorted = [...props.runs].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
    const known = new Set(sorted.map(run => run.id));
    const seen = new Set<string>();
    const rows: { run: Run; depth: number; children: boolean }[] = [];
    const append = (run: Run, depth: number) => {
      if (seen.has(run.id)) return;
      seen.add(run.id);
      const children = sorted.filter(item => item.parent_run_id === run.id);
      rows.push({ run, depth, children: children.length > 0 });
      if (!collapsed.has(run.id) || query) children.forEach(child => append(child, depth + 1));
    };
    sorted.filter(run => !run.parent_run_id || !known.has(run.parent_run_id)).forEach(run => append(run, 0));
    // Malformed legacy lineage remains inspectable without inventing a parent.
    sorted.filter(run => !seen.has(run.id) && !run.parent_run_id).forEach(run => append(run, 0));
    return query ? rows.filter(({ run }) => (run.title + ' ' + run.id + ' ' + run.request).toLowerCase().includes(query.toLowerCase())) : rows;
  }, [props.runs, collapsed, query]);
  useEffect(() => {
    const ancestors = new Set<string>();
    let parent = props.runs.find(run => run.id === props.runID)?.parent_run_id;
    while (parent && !ancestors.has(parent)) {
      ancestors.add(parent);
      parent = props.runs.find(run => run.id === parent)?.parent_run_id;
    }
    setCollapsed(previous => new Set([...previous].filter(id => !ancestors.has(id))));
    const frame = requestAnimationFrame(() => list.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' }));
    return () => cancelAnimationFrame(frame);
  }, [props.runID]);
  const toggle = (id: string) => setCollapsed(previous => { const next = new Set(previous); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  return <aside className="experiment-sidebar" aria-label="实验谱系与项目资料">
    <nav aria-label="项目操作" className="project-actions">
      <button aria-current={!props.audit && !props.runID ? 'page' : undefined} onClick={props.onNew}>
        <Plus size={17} />新建实验
      </button>
      <button aria-current={props.audit ? 'page' : undefined} onClick={props.onAudit}>
        <FileChartColumn size={17} />光谱复核
      </button>
    </nav>
    <header className="pane-heading"><h2>实验谱系</h2><div><button className="icon-button" onClick={props.onNew} aria-label="新建实验计划" title="新建实验计划" disabled={!props.connected}><Plus size={16} /></button><button className="icon-button" onClick={props.onCompare} aria-label="比较实验" title="选择比较基线" disabled={props.runs.length < 2}><GitCompareArrows size={16} /></button><button className="icon-button sidebar-close" onClick={props.onClose} aria-label="收起实验谱系"><X size={16} /></button></div></header>
    <div className="tree-project"><label htmlFor="project-select">项目</label><div className="select-wrap"><select id="project-select" value={props.projectID} onChange={event => { setCollapsed(new Set()); setQuery(''); props.onProject(event.target.value); }}><option value="" disabled>{props.projects.length ? '选择项目' : '尚未创建项目'}</option>{props.projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select><ChevronDown size={13} /></div><button className="icon-button" onClick={props.onNewProject} aria-label="创建研究项目" title="创建研究项目" disabled={!props.connected}><Plus size={14} /></button></div>
    <label className="tree-search"><Search size={13} /><input aria-label="搜索当前项目实验" value={query} onChange={event => setQuery(event.target.value)} placeholder="查找实验…" />{query && <button className="icon-button" onClick={() => setQuery('')} aria-label="清空搜索"><X size={12} /></button>}</label>
    <div className="tree-scroll">
      <ol className="lineage-list" ref={list}>
        {ordered.map(({ run, depth, children }) => <li className={'lineage-node status-' + run.status + (props.runID === run.id ? ' current' : '') + (props.compareID === run.id ? ' comparing' : '')} key={run.id} style={{ marginInlineStart: Math.min(depth, 6) * 10 }}>
          <div className="lineage-node-row">
            <button className="lineage-toggle" disabled={!children} onClick={() => toggle(run.id)} aria-label={(collapsed.has(run.id) ? '展开 ' : '收起 ') + run.title} aria-expanded={children ? !collapsed.has(run.id) : undefined}>{children ? collapsed.has(run.id) ? <ChevronRight size={12} /> : <ChevronDown size={12} /> : <span />}</button>
            <button className="lineage-select" aria-current={props.runID === run.id ? 'true' : undefined} aria-label={run.title + '，' + statusNames[run.status] + (props.compareID === run.id ? '，比较基线' : '')} title={run.title + '\n' + run.id} onClick={event => props.onSelect(run.id, event.ctrlKey || event.metaKey)}>
              <span className="lineage-status">{run.status === 'completed' ? <CircleCheck size={13} /> : run.status === 'planning' || run.status === 'running' ? <LoaderCircle size={13} className="spin" /> : run.status === 'awaiting_review' || run.status === 'queued' ? <CircleDashed size={13} /> : <Circle size={11} />}</span>
              <span className="lineage-content">
                <span className="lineage-title"><strong>{run.title}</strong>{props.compareID === run.id && <GitCompareArrows size={12} />}</span>
                {run.spec ? (isSpecV2(run.spec) ? <>
                  <span className="lineage-meta">{ENGINE_META[run.spec.engine].shortLabel} · {run.spec.device_pack}</span>
                  {run.spec.wavelength_nm && <span className="lineage-meta">λ = {run.spec.wavelength_nm.start}–{run.spec.wavelength_nm.stop} nm</span>}
                  <span className="lineage-meta">{run.spec.candidates.length}×{run.spec.corners.length} = {run.spec.max_trials} 工况</span>
                </> : <>
                  <span className="lineage-meta">w = {run.spec.widths_um.join(' / ')} μm</span>
                  <span className="lineage-meta">λ = {run.spec.wavelength_nm.start}–{run.spec.wavelength_nm.stop} nm</span>
                  <span className="lineage-meta">TE₀ · {run.spec.max_trials} 个工况</span>
                </>) : <span className="lineage-meta">{statusNames[run.status]} · {run.runtime === 'pi' ? 'Pi' : '离线规划'}</span>}
                <span className="lineage-foot"><time>{formatTime(run.created_at, true)}</time><span>{statusNames[run.status]}</span></span>
              </span>
            </button>
          </div>
        </li>)}
      </ol>
      {props.loading && !props.runs.length ? <div className="tree-empty"><LoaderCircle size={21} className="spin" /><p>正在读取实验记录</p></div> : !ordered.length && <div className="tree-empty"><GitBranch size={24} /><h3>{query ? '没有匹配实验' : '从第一份计划开始'}</h3><p>{query ? '试试实验名称或设计目标。' : '描述目标，确认计划，逐步建立你的实验谱系。'}</p>{!query && <button className="button button-small" onClick={props.onNew} disabled={!props.connected}>新建实验计划</button>}</div>}
    </div>
    {props.runID && <div className="tree-actions"><button className="button button-small" onClick={props.onDerive} disabled={!props.connected || props.busy}><GitBranch size={13} />从当前实验派生</button></div>}
    <section className={'tree-assets' + (filesOpen ? ' open' : '')}><header><button className="tree-assets-label" onClick={() => setFilesOpen(!filesOpen)} aria-expanded={filesOpen}>{filesOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}<FolderOpen size={14} /><strong>项目资料</strong><span>{props.assets.length}</span></button><button className="icon-button" onClick={props.onUpload} aria-label="上传项目资料" title="上传项目资料" disabled={!props.connected || props.busy}><Upload size={13} /></button></header>{filesOpen && <div className="tree-asset-list">{props.assets.slice(0, 4).map(asset => <button className="tree-asset" onClick={() => props.onDownload(asset)} title={'下载 ' + asset.name} key={asset.id}><FileText size={13} /><span>{asset.name}</span><small>{formatBytes(asset.size)}</small></button>)}{!props.assets.length && <button className="tree-upload-empty" onClick={props.onUpload} disabled={!props.connected}>添加工程、论文或跨引擎产物</button>}<button className="text-button tree-all-assets" onClick={props.onAssets}>查看全部资料</button></div>}</section>
    <footer className="tree-footer">本项目 · {props.runs.length} 次实验<span>{props.runs.filter(run => run.status === 'awaiting_review').length} 待确认</span></footer>
  </aside>;
}
