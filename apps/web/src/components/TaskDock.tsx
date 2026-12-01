import { useEffect, useState } from 'react';
import { Activity, ArrowUpRight, ChevronUp, CircleDashed } from 'lucide-react';
import type { Run } from '../types';
import { isPending, statusNames } from '../types';

const priority: Record<string, number> = { running: 0, queued: 1, planning: 2, awaiting_review: 3 };
function elapsed(created: string, now: number) {
  const seconds = Math.max(0, Math.floor((now - Date.parse(created)) / 1000));
  if (!Number.isFinite(seconds)) return '—';
  if (seconds < 60) return seconds + 's';
  if (seconds < 3600) return Math.floor(seconds / 60) + 'm ' + seconds % 60 + 's';
  return Math.floor(seconds / 3600) + 'h ' + Math.floor(seconds % 3600 / 60) + 'm';
}

/** The task capsule describes recorded state, never estimated solver progress. */
export default function TaskDock({ runs, onSelect }: { runs: Run[]; onSelect: (id: string) => void }) {
  const pending = runs.filter(run => isPending(run.status)).sort((a, b) => priority[a.status] - priority[b.status] || Date.parse(a.created_at) - Date.parse(b.created_at));
  const [now, setNow] = useState(Date.now());
  const current = pending[0];
  useEffect(() => {
    if (!current) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [current?.id]);
  if (!current) return null;
  return <section className="task-dock" aria-label="本项目待处理实验"><button className="task-capsule" onClick={() => onSelect(current.id)} title={'定位实验：' + current.title}><span className={'task-capsule-icon status-' + current.status}>{current.status === 'awaiting_review' ? <CircleDashed size={14} /> : <Activity size={14} />}</span><strong>{statusNames[current.status]}</strong><span className="task-capsule-name">{current.title}</span><span>{current.spec ? current.spec.max_trials + ' 个工况' : '计划生成中'}</span><span className="task-elapsed">总历时 {elapsed(current.created_at, now)}</span><ArrowUpRight size={12} /></button>{pending.length > 1 && <details className="task-dock-more"><summary>另有 {pending.length - 1} 项<ChevronUp size={12} /></summary><div>{pending.slice(1).map(run => <button key={run.id} onClick={event => { onSelect(run.id); event.currentTarget.closest('details')?.removeAttribute('open'); }}><span className={'status-' + run.status}>{statusNames[run.status]}</span><strong>{run.title}</strong></button>)}</div></details>}</section>;
}
