import { createServer } from 'node:http';
import type { IncomingMessage, Server, ServerResponse } from 'node:http';
import { createHash, timingSafeEqual } from 'node:crypto';
import { HarnessError } from './types.js';
import { parseRequest } from './schema.js';
import { PlannerService } from './service.js';

const MAX_BODY = 256 * 1024;

export function constantTimeToken(received: string, expected: string): boolean {
  return timingSafeEqual(createHash('sha256').update(received).digest(), createHash('sha256').update(expected).digest());
}

export function createHarnessServer(service = new PlannerService(), token = process.env.HARNESS_TOKEN ?? ''): Server {
  const server = createServer((req, res) => { void handle(req, res).catch(() => { if (!res.headersSent) reply(res, 500, { error: 'Internal harness error', code: 'INTERNAL' }); else res.end(); }); });
  server.requestTimeout = 15_000;
  server.headersTimeout = 10_000;
  server.keepAliveTimeout = 5_000;
  async function handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const path = new URL(req.url ?? '/', 'http://localhost').pathname;
    try {
      if (req.method === 'GET' && path === '/health') { reply(res, 200, { status: 'ok', version: '0.2.0', service: 'agent-harness' }); return; }
      // This is an internal service. Browser callers must use the Go control plane.
      if (req.headers.origin) throw new HarnessError('FORBIDDEN_ORIGIN', 'Call the harness through the control plane', 403);
      if (token && !constantTimeToken(req.headers.authorization ?? '', `Bearer ${token}`)) throw new HarnessError('UNAUTHORIZED', 'Valid harness service token required', 401);
      if (req.method === 'GET' && path === '/v1/runtimes') { reply(res, 200, await service.runtimes()); return; }
      if (req.method === 'POST' && path === '/v1/plan') {
        if (!(req.headers['content-type'] ?? '').toLowerCase().startsWith('application/json')) throw new HarnessError('CONTENT_TYPE', 'Content-Type application/json required', 415);
        const request = parseRequest(await readJSON(req));
        const controller = new AbortController();
        const disconnected = () => { if (!res.writableEnded) controller.abort(); };
        res.on('close', disconnected);
        try { reply(res, 200, await service.plan(request, controller.signal)); }
        finally { res.off('close', disconnected); }
        return;
      }
      throw new HarnessError('NOT_FOUND', 'Route not found', 404);
    } catch (error) {
      const failure = error instanceof HarnessError ? error : new HarnessError('INTERNAL', 'Internal harness error', 500);
      if (!res.headersSent && !res.destroyed) reply(res, failure.status, { error: failure.message, code: failure.code });
    }
  }
  return server;
}

function reply(res: ServerResponse, status: number, data: unknown) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
  res.end(JSON.stringify(data));
}

function readJSON(req: IncomingMessage): Promise<unknown> {
  const declared = Number(req.headers['content-length'] ?? 0);
  if (!Number.isFinite(declared) || declared > MAX_BODY) { req.resume(); return Promise.reject(new HarnessError('BODY_TOO_LARGE', 'Plan request exceeds 256 KiB', 413)); }
  return new Promise((resolve, reject) => {
    let bytes = 0;
    const chunks: Buffer[] = [];
    let settled = false;
    req.on('data', (chunk: Buffer) => {
      if (settled) return;
      bytes += chunk.length;
      if (bytes > MAX_BODY) { settled = true; chunks.length = 0; reject(new HarnessError('BODY_TOO_LARGE', 'Plan request exceeds 256 KiB', 413)); return; }
      chunks.push(chunk);
    });
    req.once('end', () => {
      if (settled) return;
      settled = true;
      try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))); }
      catch { reject(new HarnessError('INVALID_JSON', 'Request body must be valid JSON', 400)); }
    });
    req.once('error', () => { if (!settled) { settled = true; reject(new HarnessError('REQUEST_ABORTED', 'Request stream was interrupted', 400)); } });
    req.once('aborted', () => { if (!settled) { settled = true; reject(new HarnessError('REQUEST_ABORTED', 'Request stream was interrupted', 400)); } });
  });
}
