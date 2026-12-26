import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, BookOpen, Check, Download, FileChartColumn, Focus, FolderPlus, GitBranch, GitCompareArrows, Grid2X2, LoaderCircle, Moon, Network, PanelLeft, PanelRightOpen, Plus, RefreshCw, Search, Settings2, SlidersHorizontal, Sparkles, Sun, Upload, Waves, Wifi, WifiOff, X } from 'lucide-react';
import { api, APIError, download, post } from './api';
import type { ArtifactRef, Asset, CreateRun, Project, Run, RuntimeStatus, Spec, WorkerStatus } from './types';
import { ENGINE_META, isActive, isPending, isSpecV2, statusNames, workerSupportsEngine } from './types';
import ExperimentCanvas from './components/ExperimentCanvas';
import type { CanvasTab } from './components/ExperimentCanvas';
import ExperimentTree from './components/ExperimentTree';
import TaskDock from './components/TaskDock';
import PiPanel from './components/PiPanel';
import type { ComposerSeed } from './components/PiPanel';
import { StartPage } from './components/GuidedFlow';
import PowerAuditPage from './components/PowerAuditPage';
import CommandPalette from './components/CommandPalette';
import type { Command } from './components/CommandPalette';
import { AssetsDialog, CompareDialog, EnvironmentDialog, GuideDialog, ProjectDialog, TokenDialog } from './components/Dialogs';
import { formatTime } from './components/RunStatus';
import { useRunEvents } from './hooks/useRunEvents';

type Dialog = 'project' | 'token' | 'guide' | 'assets' | 'environment' | 'compare' | null;
type Screen = 'run' | 'start' | 'audit';
type Theme = 'dark' | 'light';
const canvasViews: { id: CanvasTab; label: string; icon: typeof Network }[] = [
  { id: 'geometry', label: '结构与网格', icon: Network },
  { id: 'spectra', label: '光谱对比', icon: Waves },
  { id: 'fields', label: '模式与光场', icon: Focus },
  { id: 'matrix', label: '参数矩阵', icon: Grid2X2 },
];
const message = (error: unknown) => error instanceof Error ? error.message : '操作失败，请重试。';
const readPreference = (key: string, fallback: string) => { try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; } };
const savePreference = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* Preferences remain available for this session. */ } };
const sortRuns = (list: Run[]) => [...list].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
const mergeRuns = (incoming: Run[], existing: Run[], projectID: string) => {
  const merged = new Map(incoming.filter(run => run.project_id === projectID).map(run => [run.id, run]));
  for (const run of existing) {
    if (run.project_id !== projectID) continue;
    const other = merged.get(run.id);
    if (!other || Date.parse(run.updated_at) > Date.parse(other.updated_at)) merged.set(run.id, run);
  }
  return sortRuns([...merged.values()]);
};

export function canToggleCommandPalette(
  dialogOpen: boolean,
  commandOpen: boolean,
  hasOtherOpenDialog: boolean,
  isComposing = false,
): boolean {
  return !isComposing && !dialogOpen && (commandOpen || !hasOtherOpenDialog);
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(() => readPreference('photonpilot-theme', 'dark') === 'light' ? 'light' : 'dark');
  const [treeOpen, setTreeOpen] = useState(() => window.innerWidth >= 760);
  const [piOpen, setPiVisible] = useState(() => window.innerWidth >= 1180 && readPreference('photonpilot-pi-open', 'true') !== 'false');
  const [screen, setScreen] = useState<Screen>('run');
  const [narrow, setNarrow] = useState(() => window.innerWidth < 760);
  const [tab, setTab] = useState<CanvasTab>('spectra');
  const treeToggle = useRef<HTMLButtonElement>(null);
  const piToggle = useRef<HTMLButtonElement>(null);
  const setPiOpen = (open: boolean) => {
    if (open && narrow) setTreeOpen(false);
    setPiVisible(open);
  };
  const toggleTree = () => {
    if (!treeOpen && narrow) setPiVisible(false);
    setTreeOpen(!treeOpen);
  };
  const closeTree = () => {
    setTreeOpen(false);
    treeToggle.current?.focus();
  };
  const closePi = () => {
    setPiVisible(false);
    piToggle.current?.focus();
  };
  const [dialog, setDialog] = useState<Dialog>(null);
  const [commandOpen, setCommandOpen] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectID, setProjectID] = useState(() => readPreference('photonpilot-project', ''));
  const [assets, setAssets] = useState<Asset[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [runID, setRunID] = useState('');
  const [compareID, setCompareID] = useState('');
  const [selectedWidths, setSelectedWidths] = useState<number[]>([]);
  const [cornerNm, setCornerNm] = useState(0);
  const [runtimes, setRuntimes] = useState<RuntimeStatus[]>([]);
  const [workers, setWorkers] = useState<WorkerStatus[]>([]);
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [projectLoading, setProjectLoading] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);
  const [composerSeed, setComposerSeed] = useState<ComposerSeed>();
  const seedSeq = useRef(0);
  const nextSeedKey = () => { seedSeq.current += 1; return seedSeq.current; };
  const consumeComposerSeed = useCallback((key: number) => {
    setComposerSeed(current => current?.key === key ? undefined : current);
  }, []);
  const uploadInput = useRef<HTMLInputElement>(null);
  const commandModifier = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl';
  const projectRef = useRef(projectID);
  projectRef.current = projectID;
  const mutationLock = useRef(false);
  const newlyCreatedProjects = useRef(new Map<string, Project>());
  const selectedRun = screen !== 'run' ? undefined : runs.find(run => run.id === runID && run.project_id === projectID) || runs.find(run => run.project_id === projectID);
  const runRef = useRef(selectedRun);
  runRef.current = selectedRun;
  const project = projects.find(item => item.id === projectID);
  const compareRun = compareID !== selectedRun?.id ? runs.find(run => run.id === compareID) : undefined;
  const activeCount = runs.filter(run => isActive(run.status)).length;
  const runningCount = runs.filter(run => run.status === 'running').length;
  const reviewCount = runs.filter(run => run.status === 'awaiting_review').length;
  const mode = selectedRun?.execution_mode || 'demo';
  const activeEngine = selectedRun?.spec && isSpecV2(selectedRun.spec) ? selectedRun.spec.engine : undefined;
  const modeWorkers = workers.filter(worker => workerSupportsEngine(worker, mode, activeEngine));
  const eventStream = useRunEvents(selectedRun?.id);
  const latestEvent = eventStream.events.at(-1);

  useEffect(() => { document.documentElement.dataset.theme = theme; savePreference('photonpilot-theme', theme); }, [theme]);
  useEffect(() => { if (window.innerWidth >= 1180) savePreference('photonpilot-pi-open', String(piOpen)); }, [piOpen]);
  useEffect(() => {
    const media = window.matchMedia('(max-width:759px)');
    const resize = () => { setNarrow(media.matches); setTreeOpen(!media.matches); };
    media.addEventListener('change', resize);
    return () => media.removeEventListener('change', resize);
  }, []);
  useEffect(() => { if (projectID) savePreference('photonpilot-project', projectID); }, [projectID]);
  useEffect(() => { if (!toast) return; const timer = setTimeout(() => setToast(''), 5000); return () => clearTimeout(timer); }, [toast]);
  useEffect(() => {
    const handle = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        const composing = event.isComposing || event.keyCode === 229;
        if (composing) return;
        event.preventDefault();
        const hasOtherOpenDialog = Boolean(document.querySelector('dialog[open]:not(.command-dialog)'));
        if (canToggleCommandPalette(Boolean(dialog), commandOpen, hasOtherOpenDialog, composing)) {
          if (narrow && !commandOpen) setTreeOpen(false);
          setCommandOpen(previous => !previous);
        }
        return;
      }
      if (event.key !== 'Escape' || event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
          event.repeat || dialog || commandOpen || document.querySelector('dialog[open]')) return;
      if (piOpen && window.matchMedia('(max-width:1179px)').matches) closePi();
      else if (treeOpen && narrow) closeTree();
    };
    window.addEventListener('keydown', handle);
    return () => window.removeEventListener('keydown', handle);
  }, [dialog, commandOpen, narrow, piOpen, treeOpen]);
  useEffect(() => { setSelectedWidths([]); setCornerNm(0); }, [selectedRun?.id]);
  useEffect(() => {
    if (isSpecV2(selectedRun?.spec)) return;
    const widths = selectedRun?.spec?.widths_um || selectedRun?.result?.metrics?.map(metric => metric.width_um) || [];
    setSelectedWidths(previous => previous.filter(width => widths.some(candidate => Math.abs(candidate - width) < 1e-5)));
    const corners = selectedRun?.result?.spectra?.map(spectrum => spectrum.corner_nm) || [0];
    setCornerNm(previous => corners.includes(previous) ? previous : 0);
  }, [selectedRun?.spec, selectedRun?.result]);

  const receiveRun = useCallback((run: Run) => {
    if (run.project_id !== projectRef.current) return;
    setRuns(previous => mergeRuns([run], previous, run.project_id));
  }, []);
  const loadGlobal = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const [projectResult, runtimeResult, workerResult] = await Promise.allSettled([api<Project[]>('/projects'), api<RuntimeStatus[]>('/runtimes'), api<WorkerStatus[]>('/workers')]);
      if (projectResult.status === 'rejected') throw projectResult.reason;
      const received = projectResult.value || [];
      received.forEach(item => newlyCreatedProjects.current.delete(item.id));
      const list = [...received, ...newlyCreatedProjects.current.values()];
      setProjects(list);
      setProjectID(current => list.some(item => item.id === current) ? current : list[0]?.id || '');
      setRuntimes(runtimeResult.status === 'fulfilled' ? runtimeResult.value || [] : []);
      setWorkers(workerResult.status === 'fulfilled' ? workerResult.value || [] : []);
      setConnected(true);
      if (!quiet) setError('');
    } catch (failure) {
      setConnected(false); setRuntimes([]); setWorkers([]);
      if (!quiet) setError(message(failure));
    } finally { if (!quiet) setLoading(false); }
  }, []);
  useEffect(() => { void loadGlobal(); const timer = setInterval(() => void loadGlobal(true), 15000); return () => clearInterval(timer); }, [loadGlobal]);

  useEffect(() => {
    if (!projectID) { setRuns([]); setAssets([]); setProjectLoading(false); return; }
    let live = true;
    setRuns(previous => previous.filter(run => run.project_id === projectID));
    setAssets(previous => previous.filter(asset => asset.project_id === projectID));
    setProjectLoading(true);
    const load = async (initial: boolean) => {
      try {
        const [nextRuns, nextAssets] = await Promise.all([api<Run[]>('/projects/' + projectID + '/runs'), api<Asset[]>('/projects/' + projectID + '/assets')]);
        if (!live) return;
        setRuns(previous => mergeRuns(nextRuns || [], previous, projectID)); setAssets(nextAssets || []); setConnected(true);
      } catch (failure) { if (live) { setConnected(false); if (initial) setError(message(failure)); } }
      finally { if (live && initial) setProjectLoading(false); }
    };
    void load(true);
    const timer = setInterval(() => void load(false), 6000);
    return () => { live = false; clearInterval(timer); };
  }, [projectID, refreshKey]);
  useEffect(() => {
    if (!projectID || !activeCount) return;
    let live = true;
    const timer = setInterval(() => {
      void api<Run[]>('/projects/' + projectID + '/runs').then(data => { if (live) setRuns(previous => mergeRuns(data || [], previous, projectID)); }).catch(() => { if (live) setConnected(false); });
    }, 1800);
    return () => { live = false; clearInterval(timer); };
  }, [projectID, activeCount]);
  useEffect(() => {
    if (!latestEvent || latestEvent.run_id !== selectedRun?.id || !['plan_ready', 'awaiting_review', 'approved', 'queued', 'started', 'completed', 'failed', 'cancelled'].includes(latestEvent.type)) return;
    void api<Run>('/runs/' + latestEvent.run_id).then(receiveRun).catch(() => undefined);
  }, [latestEvent, selectedRun?.id, receiveRun]);

  const refresh = () => { void loadGlobal(); setRefreshKey(key => key + 1); };
  const selectProject = (id: string) => { setScreen('run'); setProjectID(id); setRuns([]); setAssets([]); setRunID(''); setCompareID(''); setComposerSeed(undefined); if (narrow) setTreeOpen(false); };
  const selectRun = (id: string, comparing = false) => {
    setScreen('run');
    if (comparing && selectedRun && id !== selectedRun.id) {
      setCompareID(previous => previous === id ? '' : id); setTab('spectra');
    } else { setRunID(id); setTab('spectra'); if (compareID === id) setCompareID(''); }
    if (window.innerWidth < 760) setTreeOpen(false);
  };
  const navigate = (next: Screen) => {
    setScreen(next); setCompareID(''); setTab('spectra');
    if (narrow) setTreeOpen(false);
  };
  const openNewPlan = () => { if (narrow) setTreeOpen(false); setComposerSeed({ key: nextSeedKey(), request: '' }); setPiOpen(true); };
  const iterate = (request: string, options?: Partial<Omit<ComposerSeed, 'key' | 'request'>>) => {
    const parentRun = options?.parent ?? selectedRun;
    if (!parentRun) { openNewPlan(); return; }
    if (narrow) setTreeOpen(false);
    setComposerSeed({ key: nextSeedKey(), request, parent: parentRun, ...options });
    setPiOpen(true);
  };
  const derive = () => {
    if (selectedRun?.spec && isSpecV2(selectedRun.spec)) {
      iterate(
        `基于运行 ${selectedRun.id}（${ENGINE_META[selectedRun.spec.engine].shortLabel} / ${selectedRun.spec.device_pack}）继续优化候选参数或修正仿真设置，请生成下一轮待审计划。`,
        { parent: selectedRun, specVersion: '2.0', engine: selectedRun.spec.engine, devicePack: selectedRun.spec.device_pack, upstreamArtifacts: selectedRun.result?.produced_artifacts },
      );
      return;
    }
    iterate('在当前实验基础上继续优化' + (selectedWidths.length ? ' ' + selectedWidths.join(' / ') + ' μm 臂宽候选' : ' MZI 臂宽候选') + '，降低单臂工艺偏差对 ER 的影响。');
  };
  const showCompare = () => { if (selectedRun) { if (narrow) setTreeOpen(false); setDialog('compare'); } };
  const createProject = async (name: string, description: string) => {
    const created = await post<Project>('/projects', { name, description });
    newlyCreatedProjects.current.set(created.id, created);
    setProjects(previous => [created, ...previous]); selectProject(created.id); setToast('项目已创建');
  };
  const createPlan = async (input: CreateRun) => {
    if (!connected || loading || projectLoading) throw new Error('请等待项目数据就绪后重试。');
    if (mutationLock.current) throw new Error('另一个请求正在提交，请稍候。');
    const originProjectID = projectRef.current;
    mutationLock.current = true; setBusy('plan'); setError('');
    try {
      let target = project;
      if (!target) {
        target = await post<Project>('/projects', { name: '光子器件仿真研究', description: '可追溯的多引擎硅光仿真与工艺容差实验。' });
        newlyCreatedProjects.current.set(target.id, target);
        setProjects(previous => [target!, ...previous]);
      }
      const created = await post<Run>('/projects/' + target.id + '/runs', { ...input, require_review: true });
      if (projectRef.current === originProjectID) {
        projectRef.current = target.id;
        setProjectID(target.id); setRuns(previous => mergeRuns([created], previous, target!.id)); setRunID(created.id); setCompareID(''); setTab('spectra'); setScreen('run'); setPiOpen(true);
        setComposerSeed(originProjectID !== target.id ? { key: nextSeedKey(), request: '' } : undefined);
        setToast('正在生成待审计划，确认前不会进入执行队列');
      } else {
        setToast('已在「' + target.name + '」创建实验计划，当前项目保持不变');
      }
    } finally { mutationLock.current = false; setBusy(''); }
  };
  const approvePlan = async (spec: Spec) => {
    const current = runRef.current;
    if (!current || current.id !== selectedRun?.id || current.status !== 'awaiting_review') throw new Error('此计划已不处于等待确认状态。');
    if (mutationLock.current) throw new Error('确认请求正在提交，请稍候。');
    mutationLock.current = true; setBusy('approve');
    try {
      receiveRun(await post<Run>('/runs/' + current.id + '/approve', { spec }));
    } catch (failure) {
      if (failure instanceof APIError && failure.status === 409) {
        await api<Run>('/runs/' + current.id).then(receiveRun).catch(() => undefined);
        setToast('计划状态已变化，已重新读取当前记录');
      }
      throw failure;
    } finally { mutationLock.current = false; setBusy(''); }
  };
  const cancelRun = async () => {
    const current = runRef.current;
    if (!current || !isPending(current.status) || mutationLock.current) return;
    mutationLock.current = true; setBusy('cancel');
    try { receiveRun(await post<Run>('/runs/' + current.id + '/cancel', {})); setToast('取消请求已记录'); }
    catch (failure) { setError(message(failure)); }
    finally { mutationLock.current = false; setBusy(''); }
  };
  const exportRun = async () => {
    const current = runRef.current;
    if (!current || busy) return;
    setBusy('export');
    try { await download('/runs/' + current.id + '/report', 'photonpilot-' + current.id + '-report.json'); setToast('实验记录已导出'); }
    catch (failure) { setError(message(failure)); }
    finally { setBusy(''); }
  };
  const openUpload = () => { if (narrow) setTreeOpen(false); if (project) uploadInput.current?.click(); else setDialog('project'); };
  const downloadAsset = (asset: Asset) => { void download('/assets/' + asset.id + '/content', asset.name).catch(failure => setError(message(failure))); };
  const downloadArtifact = (artifact: ArtifactRef) => {
    const matched = assets.find(a => a.id === artifact.asset_id);
    const fallbackExt = artifact.role === 'temperature_map' ? '.mat' : artifact.role === 'sparam_compact_model' ? '.sparam' : '.json';
    const filename = matched?.name || `${artifact.asset_id}${fallbackExt}`;
    void download('/assets/' + artifact.asset_id + '/content', filename).catch(failure => setError(message(failure)));
  };
  const upload = async (file?: File) => {
    if (!file || !projectID) return;
    if (file.size > 256 * 1024 * 1024) { setError('文件超过 256 MiB，请选择较小的文件。'); if (uploadInput.current) uploadInput.current.value = ''; return; }
    const targetProject = projectID;
    setBusy('upload');
    try {
      const body = new FormData(); body.append('file', file);
      const asset = await api<Asset>('/projects/' + targetProject + '/assets', { method: 'POST', body });
      if (projectRef.current === asset.project_id) setAssets(previous => [asset, ...previous.filter(item => item.id !== asset.id)]);
      setToast('资料已上传并记录 SHA-256 指纹');
    } catch (failure) { setError(message(failure)); }
    finally { setBusy(''); if (uploadInput.current) uploadInput.current.value = ''; }
  };

  const importPowers = async (file: File) => {
    if (mutationLock.current || busy || loading || projectLoading) throw new Error('工作台正在刷新或提交任务，请稍后再试。');
    const origin = projectRef.current;
    mutationLock.current = true;
    setBusy('audit-upload');
    try {
      let target = project;
      if (!target) {
        target = await post<Project>('/projects', { name: '器件光谱复核', description: '导入的归一化功率与来源记录。' });
        newlyCreatedProjects.current.set(target.id, target);
        setProjects(previous => [target!, ...previous]);
        if (projectRef.current === origin) { projectRef.current = target.id; setProjectID(target.id); }
      }
      const body = new FormData(); body.append('file', file);
      const asset = await api<Asset>('/projects/' + target.id + '/assets', { method: 'POST', body });
      if (projectRef.current === asset.project_id) setAssets(previous => [asset, ...previous.filter(item => item.id !== asset.id)]);
      return asset;
    } finally { mutationLock.current = false; setBusy(''); }
  };

  const commands: Command[] = useMemo(() => [
    { id: 'audit', label: '复核已有光谱', detail: 'MMI / 双态 MZI · 归一化功率 CSV', group: '工作台', icon: FileChartColumn, run: () => navigate('audit') },
    { id: 'new-plan', label: '新建实验计划', detail: '输入目标，生成计划后确认执行', group: '工作台', icon: Plus, run: openNewPlan },
    { id: 'derive', label: '从当前实验派生', detail: selectedRun?.title, group: '工作台', icon: GitBranch, disabled: !selectedRun, run: derive },
    { id: 'compare', label: '比较两个实验', group: '工作台', icon: GitCompareArrows, disabled: !selectedRun || runs.length < 2, run: showCompare },
    { id: 'end-compare', label: '退出实验比较', group: '工作台', icon: X, disabled: !compareRun, run: () => setCompareID('') },
    { id: 'export', label: '导出当前实验 JSON', group: '工作台', icon: Download, disabled: !selectedRun || !!busy, run: () => void exportRun() },
    { id: 'project-new', label: '新建研究项目', group: '工作台', icon: FolderPlus, disabled: !connected, run: () => setDialog('project') },
    { id: 'upload', label: '上传项目资料 / 原生工程', group: '工作台', icon: Upload, disabled: !connected || !!busy, run: openUpload },
    { id: 'assets', label: '查看项目资料与产物', group: '工作台', icon: BookOpen, run: () => setDialog('assets') },
    { id: 'geometry', label: '结构与网格', group: '视图', icon: Network, run: () => { setScreen('run'); setTab('geometry'); } },
    { id: 'spectra', label: '光谱对比 / 多模态视图', group: '视图', icon: Waves, run: () => { setScreen('run'); setTab('spectra'); } },
    { id: 'fields', label: '模式与光场 / 热路汇总', group: '视图', icon: Focus, run: () => { setScreen('run'); setTab('fields'); } },
    { id: 'matrix', label: '参数矩阵', group: '视图', icon: Grid2X2, run: () => { setScreen('run'); setTab('matrix'); } },
    { id: 'theme', label: theme === 'dark' ? '切换到 Light 主题' : '切换到 Lab Dark 主题', group: '设置', icon: theme === 'dark' ? Sun : Moon, run: () => setTheme(value => value === 'dark' ? 'light' : 'dark') },
    { id: 'pi', label: piOpen ? '收起 Pi 面板' : '打开 Pi 面板', group: '设置', icon: Sparkles, run: () => setPiOpen(!piOpen) },
    { id: 'tree', label: treeOpen ? '收起实验谱系' : '打开实验谱系', group: '设置', icon: PanelLeft, run: toggleTree },
    { id: 'environment', label: '查看执行环境', group: '设置', icon: SlidersHorizontal, run: () => setDialog('environment') },
    { id: 'token', label: '配置控制面访问令牌', group: '设置', icon: Settings2, run: () => setDialog('token') },
    { id: 'refresh', label: '刷新工作台数据', group: '设置', icon: RefreshCw, run: refresh },
    { id: 'guide', label: '打开使用指南', group: '设置', icon: BookOpen, run: () => setDialog('guide') },
    ...projects.map(item => ({ id: 'project-' + item.id, label: item.name, detail: item.description, group: '项目', icon: FolderPlus, run: () => selectProject(item.id) })),
    ...runs.map(item => ({ id: 'run-' + item.id, label: item.title, detail: statusNames[item.status] + ' · ' + formatTime(item.created_at, true), group: '本项目实验', icon: GitBranch, run: () => selectRun(item.id) })),
  ], [selectedRun, runs, compareRun, busy, connected, theme, narrow, treeOpen, piOpen, projects, selectedWidths, project]);

  const envLabel = activeEngine ? ENGINE_META[activeEngine].shortLabel : mode === 'demo' ? 'DEMO' : 'FDTD';

  return <div className={'lab-app' + (!treeOpen ? ' tree-collapsed' : '') + (!piOpen ? ' pi-collapsed' : '')} data-theme={theme}>
    <header className="lab-toolbar">
      <button ref={treeToggle} className="icon-button tree-toggle" onClick={toggleTree} aria-label={treeOpen ? '收起实验谱系' : '打开实验谱系'} aria-expanded={treeOpen}><PanelLeft size={17} /></button>
      <div className="lab-brand"><Waves size={23} /><strong>PhotonPilot</strong></div>
      <span className="toolbar-divider" />
      <div className="toolbar-context"><span>{project?.name || '光子实验工作台'}</span>{selectedRun && <><ChevronSeparator /><strong title={selectedRun.title}>{selectedRun.title}</strong></>}</div>
      <nav className="lab-view-switch" role="tablist" aria-label="实验画布视图">
        {canvasViews.map((view, index) => <button key={view.id} id={'lab-view-' + view.id} role="tab" aria-selected={screen === 'run' && tab === view.id} aria-controls="lab-canvas-panel" tabIndex={tab === view.id ? 0 : -1} onClick={() => { setScreen('run'); setTab(view.id); }} onKeyDown={event => {
          let next = index;
          if (event.key === 'ArrowRight') next = (index + 1) % canvasViews.length;
          else if (event.key === 'ArrowLeft') next = (index - 1 + canvasViews.length) % canvasViews.length;
          else if (event.key === 'Home') next = 0;
          else if (event.key === 'End') next = canvasViews.length - 1;
          else return;
          event.preventDefault(); setScreen('run'); setTab(canvasViews[next].id); document.getElementById('lab-view-' + canvasViews[next].id)?.focus();
        }}><view.icon size={16} /><span>{view.label}</span></button>)}
      </nav>
      <div className="toolbar-actions">
        <button className="toolbar-search" onClick={() => setCommandOpen(true)} aria-label="打开指令栏，Cmd 或 Ctrl 加 K"><Search size={14} /><span>搜索或执行指令</span><kbd>{commandModifier} K</kbd></button>
        <button className="environment-pill" onClick={() => setDialog('environment')} title="查看真实执行器与引擎能力"><span className={modeWorkers.length ? 'online' : ''} />{envLabel}<i>·</i>{modeWorkers.length} worker</button>
        <button className="icon-button" onClick={openNewPlan} aria-label="新建实验计划" title="新建实验计划"><Plus size={17} /></button>
        <button className="icon-button" onClick={refresh} disabled={loading} aria-label="刷新数据" title="刷新数据"><RefreshCw size={15} className={loading ? 'spin' : undefined} /></button>
        <button className="icon-button theme-toggle" onClick={() => setTheme(value => value === 'dark' ? 'light' : 'dark')} aria-label={theme === 'dark' ? '切换到浅色主题' : '切换到深色主题'} title={theme === 'dark' ? 'Light' : 'Lab Dark'}>{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}</button>
        <button className="icon-button connection-settings" onClick={() => setDialog('token')} aria-label="连接设置" title="连接设置"><Settings2 size={16} /></button>
        <button ref={piToggle} className={'icon-button pi-toolbar-toggle' + (piOpen ? ' active' : '')} onClick={() => setPiOpen(!piOpen)} aria-label={piOpen ? '收起 Pi 面板' : '打开 Pi 面板'} aria-expanded={piOpen}><Sparkles size={17} /></button>
      </div>
    </header>
    <div className="lab-layout">
      {treeOpen && <><button className="pane-scrim tree-scrim" onClick={closeTree} aria-label="关闭实验谱系" /><ExperimentTree projects={projects} projectID={projectID} runs={runs} runID={selectedRun?.id} compareID={compareID} assets={assets} connected={connected} loading={loading || projectLoading} busy={!!busy} onProject={selectProject} onSelect={selectRun} onNew={openNewPlan} onDerive={derive} onCompare={showCompare} onNewProject={() => setDialog('project')} onUpload={openUpload} onDownload={downloadAsset} onAssets={() => setDialog('assets')} onClose={closeTree} audit={screen === 'audit'} onAudit={() => navigate('audit')} /></>}
      <main className="lab-main" aria-label="实验分析画布">
        {screen === 'audit' ? (
          <PowerAuditPage assets={assets} disabled={!connected || !!busy || loading || projectLoading} onUpload={importPowers} projectName={project?.name} onBack={() => navigate('run')} />
        ) : screen === 'start' || (!selectedRun && !loading && !projectLoading) ? (
          <StartPage ready={connected && runtimes.some(item => item.id === 'demo' && item.available)} busy={!!busy || loading || projectLoading} online={connected} onExample={createPlan} onCustom={openNewPlan} onAudit={() => navigate('audit')} onEnvironment={() => setDialog('environment')} />
        ) : (
          <ExperimentCanvas
            run={selectedRun}
            compareRun={compareRun}
            events={eventStream.events}
            tab={tab}
            onTabChange={setTab}
            selectedWidths={selectedWidths}
            onWidthsChange={setSelectedWidths}
            cornerNm={cornerNm}
            onCornerChange={setCornerNm}
            onCompare={showCompare}
            onIterate={iterate}
            onExport={() => void exportRun()}
            onDownloadArtifact={downloadArtifact}
            busy={!!busy}
            canCompare={runs.length > 1}
          />
        )}
        {screen !== 'audit' && <TaskDock runs={runs} onSelect={id => { setScreen('run'); setRunID(id); setTab('spectra'); setPiOpen(true); }} />}
        {(loading || projectLoading) && !selectedRun && screen !== 'audit' && <div className="canvas-loading" role="status"><LoaderCircle size={22} className="spin" /><span>正在连接实验工作台…</span></div>}
      </main>
      {piOpen && <button className="pane-scrim pi-scrim" onClick={closePi} aria-label="关闭 Pi 面板" />}
      <PiPanel key={projectID || 'new-project'} hidden={!piOpen} run={selectedRun} assets={assets} runtimes={runtimes} workers={workers} events={eventStream.events} eventsConnected={eventStream.connected} eventsFinished={eventStream.finished} connected={connected} busy={!!busy} seed={composerSeed} onSeedApplied={consumeComposerSeed} onCreate={createPlan} onApprove={approvePlan} onCancel={() => void cancelRun()} onIterate={iterate} onEnvironment={() => setDialog('environment')} onUpload={openUpload} onCommand={() => setCommandOpen(true)} onClose={closePi} />
      {!piOpen && <aside className="pi-rail"><button className="icon-button" onClick={() => setPiOpen(true)} aria-label="展开 Pi 副驾驶" title="展开 Pi 副驾驶"><PanelRightOpen size={16} /></button><button className="pi-rail-label" onClick={() => setPiOpen(true)}><Sparkles size={15} />Pi 副驾驶{reviewCount > 0 && <b>{reviewCount}</b>}</button></aside>}
    </div>
    <footer className="lab-statusbar">
      <button className={'status-connection' + (connected ? ' online' : '')} onClick={() => setDialog('token')}>{connected ? <Wifi size={11} /> : <WifiOff size={11} />}<span>{connected ? '控制面已连接' : '控制面未连接'}</span></button>
      <span className="status-separator" />
      <span className="status-current">{screen === 'audit' ? '光谱复核' : selectedRun ? statusNames[selectedRun.status] + (selectedRun.spec ? ' · ' + selectedRun.spec.max_trials + ' 个工况' : '') : '等待新实验'}</span>
      <span className="statusbar-spacer" />
      <span className="project-running"><Activity size={11} />本项目 {runningCount} 运行 · {reviewCount} 待确认</span>
      <span className="status-source">{selectedRun?.result ? selectedRun.result.provenance.toUpperCase() : activeEngine ? `LUMERICAL ${ENGINE_META[activeEngine].shortLabel}` : mode === 'demo' ? 'DEMO WORKSPACE' : 'LUMERICAL FDTD'}</span>
      <button className="status-help" onClick={() => setDialog('guide')}>帮助</button>
      {compareRun && <button className="status-help exit-comparison" onClick={() => setCompareID('')}>退出比较</button>}
    </footer>
    {error && <div className="lab-banner" role="alert"><WifiOff size={15} /><p>{error}</p><button onClick={refresh}>重试</button><button onClick={() => setDialog('token')}>连接设置</button><button className="icon-button" onClick={() => setError('')} aria-label="关闭错误提示"><X size={15} /></button></div>}
    {toast && <div className="lab-toast" role="status"><Check size={14} /><span>{toast}</span><button className="icon-button" onClick={() => setToast('')} aria-label="关闭通知"><X size={12} /></button></div>}
    <input ref={uploadInput} type="file" accept=".fsp,.lms,.ldev,.icp,.sparam,.mat,.json,.pdf,.md,.txt,.csv" className="visually-hidden" tabIndex={-1} aria-label="选择上传资料" onChange={event => void upload(event.target.files?.[0])} />
    {commandOpen && <CommandPalette commands={commands} onClose={() => setCommandOpen(false)} />}
    {dialog === 'project' && <ProjectDialog onClose={() => setDialog(null)} onCreate={createProject} />}
    {dialog === 'token' && <TokenDialog onClose={() => setDialog(null)} onSaved={refresh} />}
    {dialog === 'guide' && <GuideDialog onClose={() => setDialog(null)} />}
    {dialog === 'assets' && <AssetsDialog assets={assets} canUpload={!!project && connected} busy={!!busy} onUpload={openUpload} onDownload={downloadAsset} onClose={() => setDialog(null)} />}
    {dialog === 'environment' && <EnvironmentDialog runtimes={runtimes} workers={workers} onRefresh={refresh} onToken={() => setDialog('token')} onClose={() => setDialog(null)} />}
    {dialog === 'compare' && selectedRun && <CompareDialog run={selectedRun} runs={runs} compareID={compareID} onSelect={id => { setCompareID(id); setTab('spectra'); }} onClose={() => setDialog(null)} />}
  </div>;
}

function ChevronSeparator() { return <span className="context-separator">/</span>; }
