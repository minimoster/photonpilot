import { Check, CircleDashed, LoaderCircle, Square, TriangleAlert } from 'lucide-react';
import type { RunStatus } from '../types';
import { isActive, statusNames } from '../types';

export function StatusBadge({ status }: { status: RunStatus }) {
  const Icon = status === 'completed' ? Check : status === 'failed' ? TriangleAlert : status === 'cancelled' ? Square : status === 'awaiting_review' ? CircleDashed : LoaderCircle;
  return <span className={'status status-' + status}><Icon size={12} className={isActive(status) ? 'spin' : undefined} />{statusNames[status]}</span>;
}

export function formatTime(value: string, full = false) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('zh-CN', full
    ? { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }
    : { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
}

export function formatBytes(bytes: number) {
  return bytes < 1024 ? bytes + ' B' : bytes < 1024 * 1024 ? (bytes / 1024).toFixed(1) + ' KB' : (bytes / 1024 / 1024).toFixed(1) + ' MB';
}
