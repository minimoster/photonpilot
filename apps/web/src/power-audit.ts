/** Read-only checks on an uploaded normalized power table, never a solver Run. */
export type Device = 'mmi' | 'mzi';
export type CheckKey = 'mmi_il' | 'mmi_imbalance' | 'p3_er' | 'p4_er'
  | 'cold_contrast' | 'hot_contrast' | 'cold_il' | 'hot_il';
export type CheckStatus = 'within' | 'outside' | 'incomplete' | 'observed';
export interface PowerCheck {
  key: CheckKey; status: CheckStatus; db?: number; wavelength_nm?: number;
  operator: 'lte' | 'gte' | 'observe'; limit_db?: number;
}
export interface PowerPoint {
  wavelength_nm: number; p3: number; p4: number;
  ratio_db: number; il_db: number;
}
export interface PowerSeries {
  state: 'passive' | 'cold' | 'hot';
  target?: 'sum' | 'p3' | 'p4';
  drive_mw?: number;
  missing_nm: number[];
  points: PowerPoint[];
}
export interface PowerAudit {
  schema_version: 'power-audit/1';
  source: { asset_id?: string; project_id?: string; name: string; sha256: string };
  device: Device;
  model_id: string;
  provenance: 'analytic-demo' | 'external';
  validation_status: 'demo_only' | 'needs_review';
  grid_points: number;
  status: Exclude<CheckStatus, 'observed'>;
  checks: PowerCheck[];
  spectra: PowerSeries[];
}

export const sampleIndex = (wavelength: number, count: number) => Math.round((wavelength - 1500) * (count - 1) / 100);

/** Do not visually interpolate across gaps or join distinct operating states. */
export function segments(points: PowerPoint[], count: number) {
  const parts: PowerPoint[][] = [];
  let last = -2;
  for (const point of points) {
    const index = sampleIndex(point.wavelength_nm, count);
    if (index !== last + 1) parts.push([]);
    parts[parts.length - 1].push(point);
    last = index;
  }
  return parts;
}

export function seriesName(series: PowerSeries): string {
  if (series.state === 'passive') return 'MMI 双输出';
  const state = series.state === 'cold' ? '未加热' : '加热';
  return series.target
    ? state + ' · ' + series.drive_mw + ' mW → ' + series.target.toUpperCase()
    : state + ' · 缺少整组数据';
}

export const checkNames: Record<CheckKey, string> = {
  mmi_il: '总输出插损最大值', mmi_imbalance: '分光不均衡度最大值',
  p3_er: 'P₃ 同口消光比', p4_er: 'P₄ 同口消光比',
  cold_contrast: '未加热 · 最低对比度', hot_contrast: '加热 · 最低对比度',
  cold_il: '未加热 · 最大插损', hot_il: '加热 · 最大插损',
};
export const statusText: Record<CheckStatus, string> = {
  within: '满足', outside: '未满足', incomplete: '数据不全', observed: '记录值',
};


export interface AuditCursor { field: 'ratio_db' | 'il_db'; index: number }

/** The spectral traces are not the same-port ER. Only jump to plotted quantities. */
export function cursorFor(check: PowerCheck, count: number): AuditCursor | undefined {
  if (check.wavelength_nm === undefined || check.key.endsWith('_er')) return;
  return { field: check.key.endsWith('_il') ? 'il_db' : 'ratio_db', index: sampleIndex(check.wavelength_nm, count) };
}

export function initialCursor(report: PowerAudit): AuditCursor {
  for (const check of report.checks) {
    const cursor = cursorFor(check, report.grid_points);
    if (cursor && check.status === 'outside') return cursor;
  }
  return { field: 'ratio_db', index: (report.grid_points - 1) / 2 };
}

export function finding(report: PowerAudit): string {
  if (report.status === 'incomplete') return '采样不完整，需补齐光谱';
  const failures = report.checks.filter(item => item.status === 'outside');
  if (!failures.length) return '已满足当前数值门槛';
  if (failures.length > 1) return failures.length + ' 项未满足数值门槛';
  const { key, wavelength_nm, operator, limit_db } = failures[0];
  const band = key === 'cold_contrast' || key === 'hot_contrast';
  const context = band ? (key === 'cold_contrast' ? '未加热时，' : '加热时，') : '';
  const metric = band ? '对比度' : checkNames[key].replace('最大值', '');
  return context + wavelength_nm + ' nm 的' + metric + (operator === 'lte' ? '超过 ' : '低于 ') + limit_db + ' dB';
}
