import type { RunEvent } from './types';

const base = import.meta.env?.VITE_API_BASE_URL || '/api';
const tokenKey = 'photonpilot-api-token';
export const getToken = () => sessionStorage.getItem(tokenKey) || '';
export const setToken = (value: string) => value ? sessionStorage.setItem(tokenKey, value) : sessionStorage.removeItem(tokenKey);

function headers(extra?: HeadersInit): Headers {
  const value = new Headers(extra);
  const token = getToken();
  if (token) value.set('Authorization', `Bearer ${token}`);
  return value;
}

export class APIError extends Error {
  constructor(message: string, public status: number, public code: string) { super(message); this.name = 'APIError'; }
}

async function checkedFetch(path: string, options: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, { ...options, headers: headers(options.headers), signal: options.signal || AbortSignal.timeout(30_000) });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new APIError('无法连接控制面。请检查服务是否启动，然后重试。', 0, 'network_error');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { error?: string; code?: string };
    const message = response.status === 401 ? '访问令牌无效或未配置，请在连接设置中更新。' : body.error || `请求失败（HTTP ${response.status}）`;
    throw new APIError(message, response.status, body.code || 'request_failed');
  }
  return response;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  return (await checkedFetch(path, options)).json() as Promise<T>;
}
export const post = <T>(path: string, body: unknown) => api<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

export async function download(path: string, filename: string) {
  const blob = await (await checkedFetch(path)).blob();
  saveBlob(blob, filename);
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** SSE uses fetch so the session-only API token is never embedded in a URL. */
export async function streamEvents(runID: string, lastID: number, onEvent: (event: RunEvent) => void, signal: AbortSignal) {
  const response = await checkedFetch(`/runs/${encodeURIComponent(runID)}/events`, { signal, headers: lastID ? { 'Last-Event-ID': String(lastID) } : undefined });
  if (!response.headers.get('Content-Type')?.includes('text/event-stream')) throw new APIError('服务未返回有效的事件流。', response.status, 'invalid_event_stream');
  if (!response.body) throw new Error('事件流不可用');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (!signal.aborted) {
      const { done, value } = await reader.read();
      if (done) break;
      // Normalize after concatenation: a CRLF delimiter can span network chunks.
      buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, '\n');
      let boundary: number;
      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const data = block.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        if (!data) continue;
        try {
          const event = JSON.parse(data) as RunEvent;
          if (event.run_id === runID && Number.isFinite(event.id)) onEvent(event);
        } catch { /* Ignore malformed frames without interrupting the job stream. */ }
      }
    }
  } finally { reader.releaseLock(); }
}
