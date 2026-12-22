import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { CSSProperties, KeyboardEvent, PointerEvent as ReactPointerEvent, RefObject } from 'react';
import { Activity, ArrowRight, Check, ChevronDown, CircleDot, Download, GitCompare, GripHorizontal, Info, Layers3, Network, ScanLine, Table2, TriangleAlert, Waves } from 'lucide-react';
import type { Run, Spectrum } from '../types';
import { availableCorners, availableWidths, candidateIntegrity, compareCompatibility, compareMetrics, compareSpec, finitePoints, nearestPoint, numericalObservations, parameterMatrix, validSpectraAtCorner, spectrumColors } from '../lab-data';
import type { PlotMetric, SpectrumField } from '../lab-data';

export type CanvasTab = 'geometry' | 'spectra' | 'fields' | 'matrix';
export interface ExperimentCanvasProps {
  run?: Run;
  compareRun?: Run;
  tab: CanvasTab;
  onTabChange: (tab: CanvasTab) => void;
  selectedWidths: number[];
  onWidthsChange: (widths: number[]) => void;
  cornerNm: number;
  onCornerChange: (corner: number) => void;
  onCompare: () => void;
  onIterate: (request: string) => void;
  onExport: () => void;
  busy?: boolean;
}

const tabs: { id: CanvasTab; name: string; icon: typeof Waves }[] = [
  { id: 'geometry', name: '结构与网格', icon: Network },
  { id: 'spectra', name: '光谱对比', icon: Activity },
  { id: 'fields', name: '模式与光场', icon: CircleDot },
  { id: 'matrix', name: '参数矩阵', icon: Table2 },
];
const fmt = (value: number | undefined | null, digits = 2) => value !== undefined && value !== null && Number.isFinite(value) ? value.toFixed(digits) : '—';
const signed = (value: number | undefined | null, digits = 2) => value === undefined || value === null || !Number.isFinite(value) ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;
const cornerLabel = (corner: number) => corner === 0 ? '名义 0 nm' : `${corner > 0 ? '+' : ''}${corner} nm`;
const isChosen = (selected: number[], width: number) => selected.length === 0 || selected.includes(width);

function useBox(ref: RefObject<HTMLDivElement | null>, fallback = { width: 760, height: 360 }, enabled = true) {
  const [box, setBox] = useState(fallback);
  useEffect(() => {
    if (!enabled || !ref.current) return;
    const element = ref.current;
    const update = () => {
      const rect = element.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) setBox({ width: Math.round(rect.width), height: Math.round(rect.height) });
    };
    update();
    const observer = new ResizeObserver(update); observer.observe(element);
    return () => observer.disconnect();
  }, [ref, enabled]);
  return box;
}

export default function ExperimentCanvas(props: ExperimentCanvasProps) {
  const { run, compareRun, tab, onTabChange, selectedWidths, onWidthsChange, cornerNm, onCornerChange, onCompare, onExport, onIterate, busy } = props;
  const canvasRef = useRef<HTMLDivElement>(null);
  const { height } = useBox(canvasRef, { width: 760, height: 720 });
  const [metric, setMetric] = useState<PlotMetric>('er');
  const [drawer, setDrawer] = useState<'candidates' | 'comparison' | 'observations'>(compareRun ? 'comparison' : 'candidates');
  const [drawerHeight, setDrawerHeight] = useState(218);
  const drag = useRef<{ y: number; height: number } | null>(null);
  const maxDrawer = Math.max(144, Math.min(480, height - 330));
  const actualDrawerHeight = Math.min(drawerHeight, maxDrawer);
  const widths = useMemo(() => availableWidths(run), [run]);
  const corners = useMemo(() => availableCorners(run), [run]);
  const activeCorner = corners.includes(cornerNm) ? cornerNm : corners.includes(0) ? 0 : corners[0] ?? cornerNm;
  const comparison = useMemo(() => compareCompatibility(run, compareRun), [run, compareRun]);
  useEffect(() => { if (compareRun) setDrawer('comparison'); }, [compareRun?.id]);
  useEffect(() => { if (corners.length && activeCorner !== cornerNm) onCornerChange(activeCorner); }, [corners.length, activeCorner, cornerNm, onCornerChange]);

  const selectWidth = (width: number, additive = false) => {
    if (!additive) { onWidthsChange(selectedWidths.length === 1 && selectedWidths[0] === width ? [] : [width]); return; }
    const base = selectedWidths.length ? selectedWidths : widths;
    const next = base.includes(width) ? base.filter(w => w !== width) : [...base, width];
    onWidthsChange(next.length === widths.length ? [] : next.length ? next : [width]);
  };
  const resize = (value: number) => setDrawerHeight(Math.max(144, Math.min(maxDrawer, value)));
  const resizeKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'ArrowUp') resize(actualDrawerHeight + (event.shiftKey ? 48 : 16));
    else if (event.key === 'ArrowDown') resize(actualDrawerHeight - (event.shiftKey ? 48 : 16));
    else if (event.key === 'Home') resize(144);
    else if (event.key === 'End') resize(maxDrawer);
    else return;
    event.preventDefault();
  };
  const compare = () => { onTabChange('spectra'); onCompare(); };
  return <div className="experiment-canvas" ref={canvasRef}>
    <div className="ec-panel" id="lab-canvas-panel" role="tabpanel" aria-labelledby={`lab-view-${tab}`}>
      <header className="ec-view-header">
        <div className="ec-view-title"><h2>{tab === 'spectra' ? `宽度与容差 / ${metric === 'er' ? 'ER' : metric === 'il' ? 'IL' : 'P₃ · P₄'}` : tabs.find(t => t.id === tab)?.name}</h2><span className="ec-run-label" title={run?.title}>{run ? run.title : '尚未选择实验'}</span></div>
        <div className="ec-view-actions"><span className={`ec-provenance ${run?.result?.provenance === 'lumerical' ? 'native' : ''}`}>{run?.result ? run.result.provenance === 'analytic-demo' ? 'ANALYTIC · DEMO' : run.result.provenance === 'compact-physics-l0' ? 'COMPACT · L0 演示' : run.result.provenance==='l1-fdms-tmm'?'FDMS / TMM · L1 待复核':'LUMERICAL · 待复核' : run ? '等待数据' : 'NO DATA'}</span><button type="button" className="ec-icon-button" title="选择运行对照" aria-label="选择运行对照" onClick={compare} disabled={!run || busy}><GitCompare size={16} /></button><button type="button" className="ec-icon-button" title="导出当前运行记录" aria-label="导出当前运行记录" onClick={onExport} disabled={!run || busy}><Download size={16} /></button></div>
      </header>
      {tab === 'spectra' ? <div className="ec-spectrum-workspace">
        <SpectraView run={run} compareRun={compareRun} selectedWidths={selectedWidths} onSelectWidth={selectWidth} onWidthsChange={onWidthsChange} corner={activeCorner} corners={corners} onCornerChange={onCornerChange} metric={metric} onMetricChange={setMetric} />
        <section className="ec-data-drawer" style={{ height: actualDrawerHeight } as CSSProperties} aria-label="实验数据抽屉">
          <div className="ec-drawer-resizer" role="separator" aria-label="调整数据抽屉高度，使用上下方向键" aria-orientation="horizontal" aria-valuemin={144} aria-valuemax={maxDrawer} aria-valuenow={Math.round(actualDrawerHeight)} tabIndex={0} onKeyDown={resizeKey}
            onPointerDown={event => { if (event.button !== 0) return; event.preventDefault(); drag.current = { y: event.clientY, height: actualDrawerHeight }; event.currentTarget.setPointerCapture(event.pointerId); }}
            onPointerMove={event => { if (drag.current) resize(drag.current.height + drag.current.y - event.clientY); }}
            onPointerUp={event => { drag.current = null; if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId); }} onPointerCancel={() => { drag.current = null; }}><GripHorizontal size={18} /><span>拖动调整 · ↑ ↓</span></div>
          <div className="ec-drawer-tabs"><div role="tablist" aria-label="数据抽屉内容"><button type="button" role="tab" aria-selected={drawer === 'candidates'} className={drawer === 'candidates' ? 'active' : ''} onClick={() => setDrawer('candidates')}>候选参数 <span>{run?.result?.metrics.length ?? 0}</span></button><button type="button" role="tab" aria-selected={drawer === 'comparison'} className={drawer === 'comparison' ? 'active' : ''} onClick={() => compareRun ? setDrawer('comparison') : compare()} disabled={!run}>运行对照 {compareRun && <span className={!comparison.compatible ? 'warning' : ''}>{comparison.compatible ? 'DIFF' : '参考'}</span>}</button><button type="button" role="tab" aria-selected={drawer === 'observations'} className={drawer === 'observations' ? 'active' : ''} onClick={() => setDrawer('observations')}>数值观察</button></div><span className="ec-drawer-hint">{drawer === 'candidates' ? '点击行聚焦曲线 · Shift 多选' : drawer === 'comparison' ? '差值 = 当前 − 基线' : '建议只预填，运行前仍需确认'}</span></div>
          <div className="ec-drawer-content">
            {drawer === 'candidates' && <CandidateTable run={run} selectedWidths={selectedWidths} onSelectWidth={selectWidth} widths={widths} />}
            {drawer === 'comparison' && <RunComparison run={run} baseline={compareRun} onCompare={onCompare} />}
            {drawer === 'observations' && <Observations run={run} selectedWidths={selectedWidths} onIterate={onIterate} busy={busy} />}
          </div>
        </section>
      </div> : tab === 'geometry' ? <GeometryView run={run} onSpectra={() => onTabChange('spectra')} onExport={onExport} busy={busy} /> : tab === 'fields' ? <FieldsView run={run} onSpectra={() => onTabChange('spectra')} onExport={onExport} busy={busy} /> : <MatrixView run={run} selectedWidths={selectedWidths} onInspect={(width, corner) => { onWidthsChange([width]); onCornerChange(corner); onTabChange('spectra'); }} />}
    </div>
  </div>;
}

interface Curve { key: string; width: number; field: SpectrumField; spectrum: Spectrum; baseline: boolean; color: string }

function SpectraView({ run, compareRun, selectedWidths, onSelectWidth, onWidthsChange, corner, corners, onCornerChange, metric, onMetricChange }: {
  run?: Run; compareRun?: Run; selectedWidths: number[]; onSelectWidth: (width: number, additive?: boolean) => void; onWidthsChange: (widths: number[]) => void;
  corner: number; corners: number[]; onCornerChange: (corner: number) => void; metric: PlotMetric; onMetricChange: (metric: PlotMetric) => void;
}) {
  const plotRef = useRef<HTMLDivElement>(null);
  const clipId = `ec-clip-${useId().replace(/:/g, '')}`;
  const [cursor, setCursor] = useState<{ runId: string; wavelength: number } | null>(null);
  const widths = useMemo(() => availableWidths(run), [run]);
  const allWidths = useMemo(() => [...widths, ...availableWidths(compareRun).filter(w => !widths.includes(w))], [widths, compareRun]);
  const currentSpectra = useMemo(() => validSpectraAtCorner(run, corner), [run, corner]);
  const baselineSpectra = useMemo(() => validSpectraAtCorner(compareRun, corner), [compareRun, corner]);
  const box = useBox(plotRef, { width: 760, height: 360 }, currentSpectra.length > 0);
  const incomplete = useMemo(() => run?.result ? (run.spec?.widths_um ?? []).map(width => ({ width, ...candidateIntegrity(run, width) })).filter(row => !row.valid) : [], [run]);
  const assessment = useMemo(() => compareCompatibility(run, compareRun), [run, compareRun]);
  const primary = selectedWidths.length ? currentSpectra.find(s => selectedWidths.includes(s.width_um)) : currentSpectra[0];
  const primaryPoints = useMemo(() => primary ? finitePoints(primary) : [], [primary]);
  const allCurrentPoints = useMemo(() => currentSpectra.flatMap(s => finitePoints(s)), [currentSpectra]);
  const lowX = allCurrentPoints.length ? Math.min(...allCurrentPoints.map(p => p.wavelength_nm)) : 0;
  const highX = allCurrentPoints.length ? Math.max(...allCurrentPoints.map(p => p.wavelength_nm)) : 1;
  const desiredWavelength = cursor && cursor.runId === run?.id ? cursor.wavelength : (lowX + highX) / 2;
  const readout = nearestPoint(primaryPoints, Math.max(lowX, Math.min(highX, desiredWavelength)));
  const curves = useMemo<Curve[]>(() => {
    const fields: SpectrumField[] = metric === 'er' ? ['er_db'] : metric === 'il' ? ['il_db'] : ['p3', 'p4'];
    return [{ spectra: currentSpectra, baseline: false }, { spectra: baselineSpectra, baseline: true }].flatMap(({ spectra, baseline }) => spectra.flatMap(s => fields.map(field => ({ key: `${baseline ? 'b' : 'c'}-${s.width_um}-${field}`, width: s.width_um, field, spectrum: { ...s, points: finitePoints(s) }, baseline, color: spectrumColors[Math.max(0, allWidths.indexOf(s.width_um)) % spectrumColors.length] }))));
  }, [metric, currentSpectra, baselineSpectra, allWidths]);
  const threshold = metric === 'er' ? run?.spec?.goals.nominal_er_db : metric === 'il' ? run?.spec?.goals.max_il_db : undefined;
  const scale = useMemo(() => {
    const values = curves.flatMap(c => c.spectrum.points.filter(p => p.wavelength_nm >= lowX && p.wavelength_nm <= highX).map(p => p[c.field]));
    if (threshold !== undefined && Number.isFinite(threshold)) values.push(threshold);
    if (!values.length) return { low: 0, high: 1, ticks: [0, 0.25, 0.5, 0.75, 1] };
    const min = metric === 'power' ? Math.min(0, ...values) : Math.min(...values);
    const max = metric === 'power' ? Math.max(1, ...values) : Math.max(...values);
    const padding = Math.max((max - min) * 0.06, metric === 'power' ? 0.03 : 0.1);
    const rough = (max - min + 2 * padding) / 4;
    const magnitude = 10 ** Math.floor(Math.log10(rough));
    const step = ([1, 2, 2.5, 5, 10].find(n => n >= rough / magnitude) ?? 10) * magnitude;
    const low = metric === 'power' ? 0 : Math.floor((min - padding) / step) * step;
    const high = Math.ceil((max + padding) / step) * step;
    return { low, high, ticks: Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => low + i * step) };
  }, [curves, threshold, lowX, highX, metric]);
  const plotWidth = Math.max(box.width, 280), plotHeight = Math.max(box.height, 180);
  const left = plotWidth < 500 ? 45 : 56, right = 18, top = 18, bottom = 43;
  const innerWidth = plotWidth - left - right, innerHeight = plotHeight - top - bottom;
  const x = (lambda: number) => left + (lambda - lowX) / Math.max(highX - lowX, 1e-6) * innerWidth;
  const y = (value: number) => top + (scale.high - value) / Math.max(scale.high - scale.low, 1e-6) * innerHeight;
  const paths = useMemo(() => curves.map(curve => ({ ...curve, path: curve.spectrum.points.map((point, index) => `${index ? 'L' : 'M'}${(left + (point.wavelength_nm - lowX) / Math.max(highX - lowX, 1e-6) * innerWidth).toFixed(2)},${(top + (scale.high - point[curve.field]) / Math.max(scale.high - scale.low, 1e-6) * innerHeight).toFixed(2)}`).join(' ') })), [curves, left, lowX, highX, innerWidth, innerHeight, scale]);
  const xTickCount = plotWidth < 450 ? 4 : 6;
  const xTicks = Array.from({ length: xTickCount }, (_, index) => lowX + (highX - lowX) * index / (xTickCount - 1));
  const cursorFromPointer = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (!run || !primaryPoints.length) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width * plotWidth;
    if (px < left || px > plotWidth - right) return;
    const point = nearestPoint(primaryPoints, lowX + (px - left) / innerWidth * (highX - lowX));
    if (point) setCursor({ runId: run.id, wavelength: point.wavelength_nm });
  };
  const selectedIndex = readout ? primaryPoints.findIndex(p => p.wavelength_nm === readout.wavelength_nm) : 0;

  return <section className="ec-chart-section" aria-label="真实结果光谱与读数">
    <div className="ec-chart-controls"><div className="ec-metric-switch" aria-label="光谱指标">{(['er', 'il', 'power'] as const).map(value => <button type="button" className={metric === value ? 'active' : ''} aria-pressed={metric === value} onClick={() => onMetricChange(value)} key={value}>{value === 'er' ? 'ER' : value === 'il' ? 'IL' : 'P₃ / P₄'}</button>)}</div><div className="ec-corner-switch" aria-label="工艺偏差角点">{corners.map(value => <button type="button" className={corner === value ? 'active' : ''} aria-pressed={corner === value} onClick={() => onCornerChange(value)} key={value}>{cornerLabel(value)}</button>)}</div><span className="ec-chart-definition">{run?.spec?.drive_policy === 'fixed_nominal' ? '固定名义驱动' : run?.spec?.drive_policy ?? '等待规范'} · P₃ 目标输出</span></div>
    {incomplete.length > 0 && <div className="ec-integrity-warning" title={incomplete.map(row => `w=${row.width} μm：${row.reasons.join('；')}`).join('\n')}><TriangleAlert size={13} /><span>{incomplete.length} 个候选数据不完整或不一致；无效光谱未绘制、汇总判定已停用。</span></div>}
    {currentSpectra.length ? <>
      <div className="ec-legend" aria-label="选择要强调的名义宽度">{widths.map((width, index) => <button type="button" className={!isChosen(selectedWidths, width) ? 'muted' : ''} aria-pressed={isChosen(selectedWidths, width)} title="单击聚焦；Shift / Ctrl 多选" onClick={event => onSelectWidth(width, event.shiftKey || event.ctrlKey || event.metaKey)} key={width}><i style={{ background: spectrumColors[index % spectrumColors.length] }} /><span>w = {fmt(width)} <small>μm</small></span></button>)}{selectedWidths.length > 0 && <button type="button" className="ec-reset-selection" onClick={() => onWidthsChange([])}>显示全部</button>}{metric === 'power' && <span className="ec-line-key">实线 P₃ / 短虚线 P₄</span>}</div>
      <div className="ec-plot" ref={plotRef}>
        <svg viewBox={`0 0 ${plotWidth} ${plotHeight}`} role="img" aria-label={`当前运行 ${metric === 'er' ? '消光比' : metric === 'il' ? '插入损耗' : '归一化输出功率'}光谱；角点 ${cornerLabel(corner)}，可用下方波长滑块读取实际采样点`} onPointerMove={cursorFromPointer}>
          <title>当前运行的原始光谱；淡色为未选候选，长虚线为所选基线运行</title>
          <defs><clipPath id={clipId}><rect x={left} y={top} width={innerWidth} height={innerHeight} /></clipPath></defs>
          {scale.ticks.map(value => <g key={value}><line className="ec-grid-line" x1={left} x2={plotWidth - right} y1={y(value)} y2={y(value)} /><text className="ec-axis-label" x={left - 10} y={y(value) + 4} textAnchor="end">{fmt(value, metric === 'power' || Math.abs(scale.high - scale.low) < 5 ? 2 : 1)}</text></g>)}
          {xTicks.map(value => <g key={value}><line className="ec-grid-line vertical" x1={x(value)} x2={x(value)} y1={top} y2={plotHeight - bottom} /><text className="ec-axis-label" x={x(value)} y={plotHeight - bottom + 21} textAnchor="middle">{fmt(value, highX - lowX < 10 ? 1 : 0)}</text></g>)}
          <rect className="ec-axis-border" x={left} y={top} width={innerWidth} height={innerHeight} />
          {threshold !== undefined && <g clipPath={`url(#${clipId})`}><line className="ec-threshold" x1={left} x2={plotWidth - right} y1={y(threshold)} y2={y(threshold)} /><rect className="ec-threshold-label-bg" x={plotWidth - right - 192} y={y(threshold) - 21} width={187} height={17} rx={2} /><text className="ec-threshold-label" x={plotWidth - right - 7} y={y(threshold) - 8} textAnchor="end">{metric === 'er' ? '名义 ER 目标 ≥' : '名义 IL 上限 ≤'} {threshold} dB{corner !== 0 ? ' · 参考' : ''}</text></g>}
          <g clipPath={`url(#${clipId})`}>
            {paths.filter(p => p.baseline).map(curve => <path key={curve.key} d={curve.path} fill="none" stroke={curve.color} strokeWidth={1.5} strokeDasharray={curve.field === 'p4' ? '8 4 2 4' : '7 5'} opacity={isChosen(selectedWidths, curve.width) ? 0.55 : 0.15} />)}
            {paths.filter(p => !p.baseline).map(curve => <path key={curve.key} d={curve.path} fill="none" stroke={curve.color} strokeWidth={isChosen(selectedWidths, curve.width) ? 2.2 : 1.6} strokeDasharray={curve.field === 'p4' ? '3 4' : undefined} opacity={isChosen(selectedWidths, curve.width) ? 1 : 0.2} strokeLinejoin="round" strokeLinecap="round" />)}
            {readout && <line className="ec-cursor-line" x1={x(readout.wavelength_nm)} x2={x(readout.wavelength_nm)} y1={top} y2={plotHeight - bottom} />}
            {readout && curves.filter(c => !c.baseline && isChosen(selectedWidths, c.width)).map(curve => { const point = nearestPoint(curve.spectrum.points, readout.wavelength_nm); return point ? <circle key={`dot-${curve.key}`} cx={x(point.wavelength_nm)} cy={y(point[curve.field])} r={3.1} stroke={curve.color} className="ec-sample-dot" strokeWidth={1.7} /> : null; })}
          </g>
          <text className="ec-axis-title" x={16} y={top + innerHeight / 2} textAnchor="middle" transform={`rotate(-90 16 ${top + innerHeight / 2})`}>{metric === 'er' ? 'ER (dB)' : metric === 'il' ? 'IL (dB)' : 'P / Pᵢₙ'}</text>
          <text className="ec-axis-title" x={left + innerWidth / 2} y={plotHeight - 3} textAnchor="middle">λ (nm)</text>
        </svg>
      </div>
      {compareRun && <div className={`ec-comparison-strip ${assessment.compatible ? '' : 'warning'}`}><span className="ec-dashed-key" /><span title={compareRun.title}>基线：{compareRun.title}</span><span>{!baselineSpectra.length ? '基线在该角点没有可绘制的完整光谱' : assessment.compatible ? '数值口径对齐 · 长虚线' : '条件不同 · 仅参考叠加，不计算改善量'}</span></div>}
      <div className="ec-readout" aria-label="对应宽度、角点、波长的实际数据读数"><label><span>读数</span><select aria-label="选择读数对应的名义宽度" value={primary?.width_um ?? ''} onChange={event => onWidthsChange([Number(event.target.value)])}>{!primary && <option value="" disabled>选中候选无有效数据</option>}{currentSpectra.map(s => <option value={s.width_um} key={s.width_um}>w = {fmt(s.width_um)} μm</option>)}</select><ChevronDown size={12} /></label><span className="ec-readout-corner">{cornerLabel(corner)}</span><strong>λ = {fmt(readout?.wavelength_nm, 2)} <small>nm</small></strong><span>P₃ = <b>{fmt(readout?.p3, 5)}</b></span><span>P₄ = <b>{fmt(readout?.p4, 5)}</b></span><span>ER <b>{fmt(readout?.er_db)} <small>dB</small></b></span><span>IL <b>{fmt(readout?.il_db, 3)} <small>dB</small></b></span></div>
      <div className="ec-scrubber"><span>{fmt(primaryPoints[0]?.wavelength_nm, 0)}</span><input type="range" aria-label="波长采样点游标" aria-valuetext={`${fmt(readout?.wavelength_nm, 2)} nm；w ${fmt(primary?.width_um)} μm；${cornerLabel(corner)}`} disabled={!primaryPoints.length} min={0} max={Math.max(0, primaryPoints.length - 1)} step={1} value={Math.max(0, selectedIndex)} onChange={event => { const point = primaryPoints[Number(event.target.value)]; if (point && run) setCursor({ runId: run.id, wavelength: point.wavelength_nm }); }} /><span>{fmt(primaryPoints.at(-1)?.wavelength_nm, 0)} nm</span><span className="ec-sample-note">实际采样 · {primaryPoints.length} 点</span></div>
    </> : <EmptyData icon={Waves} title={run?.result ? '数据不完整，未绘制曲线' : run ? run.status === 'failed' ? '本次运行未返回光谱' : '等待本次实验的光谱' : '选择实验，开始读取证据'} detail={run?.result ? '当前角点没有与规范一致的完整光谱。没有丢弃坏点后连接曲线，请在参数矩阵和数值观察中检查缺失证据。' : run?.error || (run ? '这里只显示执行器返回的实际数据。任务完成后，曲线与下方指标会一同更新。' : '从左侧实验沿革选择一项运行，或在 Pi 面板提交目标并审核实验计划。')} />}
  </section>;
}

function CandidateTable({ run, selectedWidths, onSelectWidth, widths }: { run?: Run; selectedWidths: number[]; onSelectWidth: (width: number, additive?: boolean) => void; widths: number[] }) {
  if (!run?.result) return <div className="ec-empty-row"><Table2 size={19} /><span>尚无候选指标。计划参数不会被当作仿真结果。</span></div>;
  const expected = run.spec?.widths_um ?? widths;
  return <><table className="ec-data-table ec-candidate-table"><thead><tr><th aria-label="选择候选">#</th><th>臂宽 w <small>(μm)</small></th><th>ER min <small>(dB)</small></th><th>ΔER max <small>(dB)</small></th><th>IL max <small>(dB)</small></th><th>目标</th></tr></thead><tbody>{expected.map((width, index) => {
    const checked = candidateIntegrity(run, width);
    const m = checked.valid ? checked.metric : undefined;
    return <tr key={width} className={selectedWidths.includes(width) ? 'selected' : ''} tabIndex={0} aria-selected={selectedWidths.includes(width)} aria-label={`聚焦 ${width} 微米候选曲线${checked.valid ? '' : '，数据不完整'}`} title={checked.reasons.join('；')} onClick={event => onSelectWidth(width, event.shiftKey || event.ctrlKey || event.metaKey)} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelectWidth(width, event.shiftKey || event.ctrlKey || event.metaKey); } }}><td><span className="ec-index">{index + 1}</span></td><td><i className="ec-series-dot" style={{ background: spectrumColors[Math.max(0, widths.indexOf(width)) % spectrumColors.length] }} /><strong>{fmt(width)}</strong></td><td className={m && run.spec && m.er_min_db < run.spec.goals.nominal_er_db ? 'miss' : ''}>{fmt(m?.er_min_db)}</td><td className={m && run.spec && m.er_change_max_db > run.spec.goals.max_delta_er_db ? 'miss' : ''}>{fmt(m?.er_change_max_db)}</td><td className={m && run.spec && m.il_max_db > run.spec.goals.max_il_db ? 'miss' : ''}>{fmt(m?.il_max_db, 3)}</td><td><span className={`ec-target-state ${m?.passes ? 'pass' : ''}`}>{m?.passes ? <Check size={12} /> : <CircleDot size={11} />}{!checked.valid ? '数据不完整' : m?.passes ? '满足' : '未满足'}</span></td></tr>;
  })}</tbody></table><div className="ec-table-footnote">ER / IL 为名义工况波段极值；ΔER 为 ±偏差对名义的逐波长最大绝对变化。{run.spec && <> 当前目标：ER ≥ {run.spec.goals.nominal_er_db} · ΔER ≤ {run.spec.goals.max_delta_er_db} · IL ≤ {run.spec.goals.max_il_db} dB。</>}</div></>;
}

function RunComparison({ run, baseline, onCompare }: { run?: Run; baseline?: Run; onCompare: () => void }) {
  const [showUnchanged, setShowUnchanged] = useState(false);
  const assessment = compareCompatibility(run, baseline);
  const specs = compareSpec(run?.spec, baseline?.spec);
  const metrics = compareMetrics(run, baseline);
  if (!baseline) return <div className="ec-empty-row"><GitCompare size={18} /><span>选择另一次实际运行，检查规范与数值差异。</span><button type="button" className="ec-text-button" onClick={onCompare} disabled={!run}>选择运行 <ArrowRight size={13} /></button></div>;
  return <div className="ec-comparison-detail"><div className="ec-diff-heading"><div><span>当前</span><strong title={run?.id}>{run?.title ?? '未选择'}</strong><ArrowRight size={13} /><span>基线</span><strong title={baseline.id}>{baseline.title}</strong></div><button type="button" className="ec-text-button" onClick={onCompare}>更换对照</button></div><div className={`ec-diff-status ${assessment.compatible ? 'aligned' : 'warning'}`}>{assessment.compatible ? <Check size={14} /> : <TriangleAlert size={14} />}<span>{assessment.compatible ? '数值定义与采样口径对齐；差值不构成物理改善的独立证明。' : assessment.reasons.join(' ')}</span></div>{assessment.warnings.map(warning => <div className="ec-diff-warning" key={warning}><Info size={13} />{warning}</div>)}<div className="ec-diff-subhead"><h3>实验规范 <span>{specs.filter(s => s.changed).length} 项变化</span></h3><label><input type="checkbox" checked={showUnchanged} onChange={event => setShowUnchanged(event.target.checked)} />显示不变项</label></div>{specs.length ? <table className="ec-data-table ec-diff-table"><thead><tr><th>参数</th><th>基线</th><th>当前</th></tr></thead><tbody>{specs.filter(s => showUnchanged || s.changed).map(row => <tr className={row.changed ? 'changed' : ''} key={row.key}><td>{row.label}</td><td>{row.baseline}</td><td>{row.current}</td></tr>)}{!showUnchanged && !specs.some(s => s.changed) && <tr><td colSpan={3}>已保存的规范字段相同。</td></tr>}</tbody></table> : <p className="ec-muted-line">至少一项运行尚无已保存的规范。</p>}<div className="ec-diff-subhead"><h3>指标差异 <span>当前 − 基线 / dB</span></h3></div>{metrics.length ? <table className="ec-data-table ec-diff-table"><thead><tr><th>宽度 / 指标</th><th>基线</th><th>当前</th><th>差值</th></tr></thead><tbody>{metrics.flatMap(row => ([['er_min_db', '名义 ER'], ['er_change_max_db', '最大 ΔER'], ['il_max_db', '名义 IL']] as const).map(([key, label]) => <tr key={`${row.widthUm}-${key}`}><td><strong>{fmt(row.widthUm)} μm</strong> · {label}</td><td>{fmt(row.baseline?.[key], key === 'il_max_db' ? 3 : 2)}</td><td>{fmt(row.current?.[key], key === 'il_max_db' ? 3 : 2)}</td><td className={row.deltas ? '' : 'ec-muted-cell'}>{row.deltas ? signed(row.deltas[key], key === 'il_max_db' ? 3 : 2) : row.current && row.baseline ? '未配对' : '缺少候选'}</td></tr>))}</tbody></table> : <p className="ec-muted-line">等待两次运行返回真实指标。</p>}</div>;
}

function Observations({ run, selectedWidths, onIterate, busy }: { run?: Run; selectedWidths: number[]; onIterate: (request: string) => void; busy?: boolean }) {
  const observations = numericalObservations(run, selectedWidths);
  if (!observations.length) return <div className="ec-empty-row"><Info size={18} /><span>没有可用于数值观察的结果与目标。当前视图不会推测物理机理。</span></div>;
  return <div className="ec-observations">{observations.map(observation => <div className={`ec-observation ${observation.tone}`} key={observation.id}><span className="ec-observation-icon">{observation.tone === 'warning' ? <TriangleAlert size={15} /> : observation.tone === 'good' ? <Check size={15} /> : <Activity size={15} />}</span><div><h3>{observation.title}</h3><p>{observation.detail}</p></div>{observation.request && <button type="button" className="ec-text-button" onClick={() => onIterate(observation.request!)} disabled={busy}>请求复核计划 <ArrowRight size={13} /></button>}</div>)}</div>;
}

function GeometryView({ run, onSpectra, onExport, busy }: { run?: Run; onSpectra: () => void; onExport: () => void; busy?: boolean }) {
  if (!run?.spec) return <EmptyData icon={Network} title="等待结构规范" detail="实验计划生成后，这里展示已保存的尺寸与源工程关联。当前没有可据以绘制版图的空间几何数据。" />;
  const spec = run.spec;
  const dimensions = [
    ['名义干涉臂宽度', `${spec.widths_um.join(' / ')} μm`], ['两臂长度', `${spec.arm_length_um} μm`], ['单臂工艺偏差', `±${spec.width_error_nm} nm`], ['输入模式（计划）', spec.input_mode], ['波长范围', `${spec.wavelength_nm.start}–${spec.wavelength_nm.stop} nm`], ['波长采样', `${spec.wavelength_nm.points} 点`], ['驱动策略', spec.drive_policy], ['计划工况', `${spec.max_trials} = ${spec.widths_um.length} 个宽度 × 3 个角点`],
  ];
  const source = spec.source_asset_id || run.source_asset_id;
  return <div className="ec-secondary-view"><div className="ec-spec-heading"><Layers3 size={18} /><div><h3>{spec.template}</h3><p>SPEC v{spec.version} · 已保存的规范</p></div><span className="ec-state-tag">尺寸已记录</span></div><dl className="ec-dimensions">{dimensions.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl><section className="ec-evidence-gap"><Network size={28} /><h3>几何与网格数据尚未接入</h3><p>{source ? '已关联源工程，但当前结果协议没有返回对象坐标、截面轮廓或求解网格。' : '当前计划没有关联源工程，仅有参数化实验规范。'} 这些尺寸不足以重建实际版图。</p><dl><div><dt>源文件 ID</dt><dd>{source || '未关联'}</dd></div><div><dt>结构 / 网格</dt><dd>无几何数组 · 无网格统计</dd></div></dl><div className="ec-evidence-actions"><button type="button" className="ec-outline-button" onClick={onSpectra}>返回光谱 <ArrowRight size={14} /></button><button type="button" className="ec-text-button" disabled={busy} onClick={onExport}><Download size={14} />导出实验记录</button></div></section>{!!spec.assumptions?.length && <section className="ec-spec-assumptions"><h3>计划中记录的假设</h3><ul>{spec.assumptions.map((assumption, index) => <li key={index}>{assumption}</li>)}</ul></section>}</div>;
}

function FieldsView({ run, onSpectra, onExport, busy }: { run?: Run; onSpectra: () => void; onExport: () => void; busy?: boolean }) {
  return <div className="ec-field-view"><div className="ec-field-state"><ScanLine size={34} /><span className="ec-state-tag">FIELD DATA · 未提供</span><h3>本次结果没有模式或场分布数据</h3><p>现有结果协议仅返回 P₃ / P₄ 光谱与数值指标。没有 E / H 场数组、空间坐标或本征模式数据，因此这里不绘制示意场图。</p>{run?.spec && <div className="ec-field-input"><span>计划输入模式</span><strong>{run.spec.input_mode}</strong><span>不等于已验证模式纯度</span></div>}<div className="ec-field-requirements"><h4>接入后需要保留的证据</h4><span>场分量与坐标单位</span><span>模式编号与归一化</span><span>波长、截面与源运行</span><span>网格与收敛记录</span></div><div className="ec-evidence-actions"><button type="button" className="ec-outline-button" onClick={onSpectra}>返回光谱 <ArrowRight size={14} /></button><button type="button" className="ec-text-button" disabled={!run || busy} onClick={onExport}><Download size={14} />导出实验记录</button></div></div></div>;
}

function MatrixView({ run, selectedWidths, onInspect }: { run?: Run; selectedWidths: number[]; onInspect: (width: number, corner: number) => void }) {
  const rows = parameterMatrix(run);
  if (!rows.length) return <EmptyData icon={Table2} title="等待参数矩阵" detail="已保存的实验规范将决定每个宽度及其三个工艺角点；返回数据会独立标记。" />;
  return <div className="ec-matrix-view"><div className="ec-matrix-summary"><span><strong>{run!.spec!.widths_um.length}</strong> 个名义宽度</span><span><strong>3</strong> 个角点 / 宽度</span><span><strong>{rows.filter(r => r.returned).length} / {rows.length}</strong> 组光谱已返回</span></div><div className="ec-matrix-scroll"><table className="ec-data-table"><thead><tr><th>宽度 <small>(μm)</small></th><th>单臂偏差 <small>(nm)</small></th><th>采样点</th><th>该角点 ER min <small>(dB)</small></th><th>该角点 IL max <small>(dB)</small></th><th>结果</th><th /></tr></thead><tbody>{rows.map(row => <tr key={`${row.widthUm}-${row.cornerNm}`} className={selectedWidths.includes(row.widthUm) ? 'selected' : ''}><td><strong>{fmt(row.widthUm)}</strong></td><td>{row.cornerNm === 0 ? '0 · 名义' : signed(row.cornerNm, 0)}</td><td>{row.status === 'missing' ? '—' : `${row.validSamples} / ${run!.spec!.wavelength_nm.points}`}</td><td>{fmt(row.minER)}</td><td>{fmt(row.maxIL, 3)}</td><td><span title={row.reason} className={`ec-target-state ${row.returned ? 'pass' : ''}`}>{row.returned ? '已核验' : row.status === 'invalid' ? '不完整 / 无效' : '无数据'}</span></td><td><button type="button" className="ec-text-button" disabled={!row.returned} onClick={() => onInspect(row.widthUm, row.cornerNm)}>查看 <ArrowRight size={12} /></button></td></tr>)}</tbody></table></div><p className="ec-table-footnote">矩阵展示每个角点自身的光谱极值；候选目标表的 ER / IL 只使用名义角点，两者口径不同。</p></div>;
}

function EmptyData({ icon: Icon, title, detail }: { icon: typeof Waves; title: string; detail: string }) {
  return <div className="ec-empty-data"><Icon size={30} strokeWidth={1.4} /><h3>{title}</h3><p>{detail}</p></div>;
}

