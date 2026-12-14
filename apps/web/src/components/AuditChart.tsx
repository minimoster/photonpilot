import { useEffect, useRef, useState } from 'react';
import { sampleIndex, segments, seriesName, type AuditCursor, type PowerAudit } from '../power-audit';

const nm = (value: number) => Number(value.toFixed(4));
const display = (value?: number) => value === undefined ? '—' : value.toFixed(3);

export default function AuditChart({ report, cursor, onCursor }: {
  report: PowerAudit; cursor: AuditCursor; onCursor: (next: AuditCursor) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(630);
  const { field, index } = cursor;
  const setField = (field: AuditCursor['field']) => onCursor({ index, field });
  const setIndex = (next: number) => { if (next !== index) onCursor({ index: next, field }); };
  const mmi = report.device === 'mmi';
  const label = mmi ? '分光不均衡度' : '目标口对比度';
  const active = field === 'ratio_db' ? label : '插损';
  const { spectra, grid_points: count } = report;
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(250, Math.floor(entry.contentRect.width))));
    if (ref.current) observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);

  const key = mmi ? field === 'ratio_db' ? 'mmi_imbalance' : 'mmi_il' : field === 'ratio_db' ? 'cold_contrast' : 'cold_il';
  const limit = report.checks.find(item => item.key === key)?.limit_db;
  const values = spectra.flatMap(series => series.points.map(point => point[field]));
  if (limit !== undefined) values.push(limit);
  const min = Math.min(...values), max = Math.max(...values);
  const padding = Math.max((max - min) * .08, .01);
  const low = min - padding, high = max + padding;
  const left = width < 420 ? 52 : 64, right = 24, top = 14, height = 180;
  const x = (wl: number) => left + (wl - 1500) * (width - left - right) / 100;
  const y = (db: number) => top + height * (high - db) / (high - low);
  const wavelength = 1500 + index * 100 / (count - 1);
  const fmt = (value: number) => Number(value.toFixed(high - low < 1 ? 3 : 1));
  return <section className="audit-chart" aria-label="导入光谱">
    <div className="chart-options">
      <button aria-pressed={field === 'ratio_db'} onClick={() => setField('ratio_db')}>{label}</button>
      <button aria-pressed={field === 'il_db'} onClick={() => setField('il_db')}>插损</button>
      <span>{limit === undefined ? '单位 dB' : '点线：' + limit + ' dB'}</span>
    </div>
    <div ref={ref} className="audit-plot">
      <svg viewBox={'0 0 ' + width + ' 227'} role="img" aria-label={'全带' + active + '（dB），横轴波长（nm），缺失点断开'}
        onPointerMove={event => {
          const rect = event.currentTarget.getBoundingClientRect();
          const progress = ((event.clientX - rect.left) / rect.width * width - left) / (width - left - right);
          setIndex(Math.round(Math.max(0, Math.min(1, progress)) * (count - 1)));
        }}>
        {[0, 1, 2, 3, 4].map(i => {
          const db = low + (high - low) * i / 4;
          return <g key={i}><line x1={left} x2={width - right} y1={y(db)} y2={y(db)} stroke="var(--line-soft)"/>
            <text x={left - 10} y={y(db) + 4} textAnchor="end">{fmt(db)}</text></g>;
        })}
        {(width > 390 ? [1500, 1525, 1550, 1575, 1600] : [1500, 1550, 1600]).map(wl =>
          <text key={wl} x={x(wl)} y={215} textAnchor="middle">{wl}</text>)}
        {limit !== undefined && <line x1={left} x2={width - right} y1={y(limit)} y2={y(limit)} stroke="var(--muted)" strokeDasharray="2 4" strokeWidth="1.25"/>}
        <line x1={x(wavelength)} x2={x(wavelength)} y1={top} y2={height + top} stroke="var(--line)"/>
        {spectra.map((series, i) => {
          const selected = series.points.find(p => sampleIndex(p.wavelength_nm, count) === index);
          return <g key={series.state} className={'trace trace-' + i}>
            {segments(series.points, count).map(part => part.length === 1 ?
              <circle key={part[0].wavelength_nm} cx={x(part[0].wavelength_nm)} cy={y(part[0][field])} r="2.5" fill="currentColor"/> :
              <polyline key={part[0].wavelength_nm} stroke="currentColor" fill="none" strokeWidth="2"
                strokeDasharray={i ? '8 3' : undefined} points={part.map(p => x(p.wavelength_nm) + ',' + y(p[field])).join(' ')} />)}
            {selected && <circle cx={x(wavelength)} cy={y(selected[field])} r="4" stroke="var(--panel)" strokeWidth="1.5" fill="currentColor"/>}
          </g>;
        })}
      </svg>
    </div>
    <label className="audit-cursor"><span>λ = {nm(wavelength)} nm</span>
      <input type="range" min={0} max={count - 1} value={index} aria-label="复核波长游标" aria-valuetext={nm(wavelength) + ' nm'} onChange={event => setIndex(Number(event.target.value))}/>
    </label>
    <div className="audit-readings">{spectra.map((series, i) => {
      const point = series.points.find(p => sampleIndex(p.wavelength_nm, count) === index);
      return <div key={series.state}><i className={'trace trace-' + i}/><span>{seriesName(series)}</span>
        <strong>{point ? display(point[field]) + ' dB' : '缺样'}</strong>
        {point && <small>P₃ {point.p3.toPrecision(5)}　P₄ {point.p4.toPrecision(5)}</small>}
      </div>;
    })}</div>
  </section>;
}
