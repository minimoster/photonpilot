import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronRight, Download, FileSpreadsheet, LoaderCircle, Upload } from 'lucide-react';
import { api, download, saveBlob } from '../api';
import type { Asset } from '../types';
import { checkNames, cursorFor, finding, initialCursor, seriesName, statusText, type Device, type PowerAudit } from '../power-audit';
import AuditChart from './AuditChart';

const samplePath = (device: Device) => '/power-audits/examples/' + device;
const assetPath = (asset: Asset) => '/assets/' + encodeURIComponent(asset.id) + '/power-audit';

function Report({ report, onReset }: { report: PowerAudit; onReset: () => void }) {
  const { source, device, spectra, model_id, grid_points, provenance, validation_status } = report;
  const [cursor, setCursor] = useState(() => initialCursor(report));
  const chart = useRef<HTMLDivElement>(null);
  const incomplete = spectra.filter(series => series.missing_nm.length);
  const exportReport = () => saveBlob(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }),
    'photonpilot-' + device + '-' + source.sha256.slice(0, 12) + '.json');
  return <section className="power-report">
    <div className="report-tools">
      <button className="text-button" onClick={onReset}><ArrowLeft size={15}/>选择其他光谱</button>
      <button className="button" onClick={exportReport}><Download size={15}/>导出复核报告</button>
    </div>
    <div className="report-heading">
      <div className="context-label">{device.toUpperCase()} · {provenance === 'analytic-demo' ? '解析示例' : '外部数据，待复核'}</div>
      <h1>{finding(report)}</h1>
      <p>{model_id} · 1500–1600 nm · 每组 {grid_points} 点 · {provenance} / {validation_status}</p>
    </div>
    {incomplete.length > 0 && <div className="missing-note" role="status">
      {incomplete.map(s => <p key={s.state}>{seriesName(s)}：缺 {s.missing_nm.length} 点
        {s.points.length > 0 && <>（{s.missing_nm.slice(0, 6).map(wl => Number(wl.toFixed(4))).join('、')}{s.missing_nm.length > 6 ? '…' : ''} nm）</>}</p>)}
      <p>缺失点不插值。其余完整工况单独判定，缺失波长见报告。</p>
    </div>}
    <div className="audit-grid">
      <div ref={chart} className="audit-chart-wrap"><AuditChart report={report} cursor={cursor} onCursor={setCursor}/></div>
      <div className="audit-checks">
        <h2>指标核对 <small>单位 dB</small></h2>
        <table><thead><tr><th>指标 / 波长</th><th>结果</th><th>门槛</th><th>判定</th></tr></thead>
          <tbody>{report.checks.map(check => {
            const jump = cursorFor(check, grid_points);
            const label = check.wavelength_nm === undefined ? '待补数据' : Number(check.wavelength_nm.toFixed(4)) + ' nm';
            return <tr key={check.key}>
            <th scope="row">{checkNames[check.key]}<small>{jump ? <button className="jump-wavelength"
              aria-label={label + '，定位' + checkNames[check.key]} onClick={() => {
                setCursor(jump);
                chart.current?.scrollIntoView({ block: 'nearest' });
              }}>{label}</button> : label}</small></th>
            <td>{check.db?.toFixed(3) ?? '—'}</td>
            <td>{check.limit_db === undefined ? '—' : (check.operator === 'gte' ? '≥ ' : '≤ ') + check.limit_db}</td>
            <td className={'check-' + check.status}>{statusText[check.status]}</td>
          </tr>; })}</tbody>
        </table>
        <p className="scope-note">{device === 'mzi'
          ? '同口消光比只取 1550 nm。两口对比度按各态的目标口计算，出现负值说明目标口更暗。'
          : '插损看双输出功率之和。不均衡度看两口相差多少 dB，越小越均衡。'}</p>
      </div>
    </div>
    <details className="pi-details audit-method">
      <summary>计算公式与原始文件</summary>
      {device === 'mzi' ? <>
        <p>同口 ER = 10 log₁₀[max(P冷, P热) / min(P冷, P热)]，同一端口、同一波长。</p>
        <p>两口对比度 = 10 log₁₀(P目标 / P泄漏)；目标口插损 = −10 log₁₀(P目标)。全带使用固定驱动，插损只记录不判定。</p>
      </> : <p>插损 = −10 log₁₀(P₃ + P₄)；分光不均衡度 = |10 log₁₀(P₃ / P₄)|。</p>}
      <p>按入射功率归一化，直接使用线性功率。表格保留三位小数，判定用未舍入数值。</p>
      <p>{source.name} · SHA-256 <code>{source.sha256}</code></p>
      <p>这项检查只复核数据和数值门槛，不检验模式、材料、网格或求解收敛。</p>
    </details>
  </section>;
}

export default function PowerAuditPage({ assets, disabled, onUpload, projectName, onBack }: {
  assets: Asset[]; disabled: boolean; onUpload: (file: File) => Promise<Asset>; projectName?: string; onBack: () => void;
}) {
  const [report, setReport] = useState<PowerAudit>();
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [name, setName] = useState('');
  const [drag, setDrag] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const controller = useRef<AbortController | null>(null);
  const previous = assets.filter(asset => asset.kind === 'csv').sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));

  useEffect(() => () => controller.current?.abort(), []);
  const run = async (input: Device | Asset | File, template = false) => {
    if (disabled || controller.current) return;
    const request = new AbortController();
    controller.current = request;
    setName(typeof input === 'string' ? input.toUpperCase() + ' 示例' : input.name);
    setError(''); setLoading(true);
    try {
      if (typeof input === 'string' && template) {
        await download(samplePath(input) + '?format=csv', input + '-example.csv');
        return;
      }
      const source = input instanceof File ? await onUpload(input) : input;
      if (request.signal.aborted) return;
      const path = typeof source === 'string' ? samplePath(source) : assetPath(source);
      const next = await api<PowerAudit>(path, { signal: AbortSignal.any([request.signal, AbortSignal.timeout(30_000)]) });
      if (request.signal.aborted) return;
      if (typeof source !== 'string' && (next.source.asset_id !== source.id || next.source.project_id !== source.project_id || next.source.sha256 !== source.sha256)) {
        throw new Error('报告与所选文件的来源不一致，请刷新后重试。');
      }
      setReport(next);
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : '复核失败，请检查文件格式。');
    } finally {
      if (!request.signal.aborted) { setLoading(false); controller.current = null; }
    }
  };
  const choose = (input: FileList | null) => {
    if (!input?.length) return;
    if (input.length !== 1 || !input[0].name.toLowerCase().endsWith('.csv') || input[0].size > 2 * 1024 * 1024) {
      setName('选择文件'); setError('每次请选择一份不超过 2 MiB 的 CSV 文件。'); return;
    }
    void run(input[0]);
  };
  const locked = disabled || loading;
  return <div className="guided-scroll" key={report?.source.sha256 || 'select'}>
    <div className="flow-page audit-page">
      {report ? <Report report={report} onReset={() => setReport(undefined)} /> : <>
        <button className="text-button" onClick={onBack}><ArrowLeft size={15}/>返回工作台</button>
        <h1>复核已有光谱</h1>
        <p>从 CSV 读取归一化的 P₃、P₄ 线性功率。直接核对指标，不调用模型或求解器。</p>
        <button className={'power-drop' + (drag ? ' dragging' : '')} disabled={locked} onClick={() => file.current?.click()}
          onDragOver={e => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={e => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files); }}>
          {loading ? <LoaderCircle className="spin" size={24}/> : <Upload size={24}/>}
          <strong>{loading ? '正在读取 ' + name : '选择 CSV 文件或拖到这里'}</strong>
          <span>最大 2 MiB · {projectName ? '保存至「' + projectName + '」的项目资料' : '上传后自动创建光谱复核项目'}</span>
        </button>
        <input className="visually-hidden" aria-label="上传功率 CSV" type="file" accept=".csv,text/csv" ref={file} tabIndex={-1}
          onChange={e => { choose(e.target.files); e.target.value = ''; }}/>
        {error && <div className="form-error" role="alert"><strong>{name}</strong>：{error}</div>}
        {(['mzi','mmi'] as const).map(device => <section className="sample-row" key={device}>
          <div><h2>{device === 'mzi' ? 'MZI · 两个驱动状态' : 'MMI · 无源分光'}</h2>
            <p>{device === 'mzi' ? '核对中心波长同口消光比、两态全带对比度与目标口插损。' : '核对双输出插损与分光不均衡度，定位各自最差波长。'}</p></div>
          <button className="button" disabled={locked} onClick={() => run(device)}>查看 {device.toUpperCase()} 示例</button>
          <button className="text-button" disabled={locked} onClick={() => run(device, true)}
            aria-label={'下载 CSV · ' + device.toUpperCase() + ' 示例'}><Download size={14}/>下载 CSV</button>
        </section>)}
        <details className="pi-details audit-method">
          <summary>如何准备 CSV？</summary>
          <p>下载对应示例并保留表头。将 provenance 改为 external，填写同一个 model_id；每组使用 1500–1600 nm 等间隔的 101、501 或 1001 点。p3、p4 是正的线性功率，别填百分数、dB 或复振幅。</p>
          <p>MZI：cold 为 0 mW，hot 为固定正功率。每组 target 选 p3 或 p4，两态相反。MMI：state 为 passive，drive_mw 为 0，target 为 sum。</p>
          <p>上传即保存原文件。格式有误也保留在项目资料中，可以修正后重新上传。</p>
        </details>
        {previous.length > 0 && <section className="audit-history"><h2>本项目的 CSV</h2>
          {previous.map(asset => <button key={asset.id} disabled={locked} onClick={() => run(asset)}>
            <FileSpreadsheet size={17}/><span>{asset.name}</span><code>{asset.sha256.slice(0, 10)}</code><ChevronRight size={15}/>
          </button>)}
        </section>}
      </>}
    </div>
  </div>;
}
