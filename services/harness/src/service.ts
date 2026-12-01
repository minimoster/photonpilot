import { createHash } from 'node:crypto';
import { HarnessError } from './types.js';
import type { Env, PlanRequest, PlannerAdapter, PlanResponse, RuntimeId, RuntimeStatus } from './types.js';
import { parseResponse } from './schema.js';
import { DemoAdapter } from './adapters/demo.js';
import { PiAdapter } from './adapters/pi.js';

export interface PlannerServiceOptions { adapters?: PlannerAdapter[]; timeoutMs?: number; maxConcurrent?: number; cacheEntries?: number }

/** Typed planning with explicit provider selection, bounded execution and duplicate suppression. */
export class PlannerService {
  private adapters: Map<RuntimeId, PlannerAdapter>;
  private active = new Map<string, { hash: string; promise: Promise<PlanResponse> }>();
  // A timed-out provider can take time to acknowledge AbortSignal. Keep its slot
  // and run id reserved until it actually settles, even after the HTTP reply.
  private occupied = new Set<string>();
  private completed = new Map<string, { hash: string; result: PlanResponse }>();
  readonly timeoutMs: number;
  readonly maxConcurrent: number;
  private cacheEntries: number;
  constructor(env: Env = process.env, options: PlannerServiceOptions = {}) {
    const adapters = options.adapters ?? [new DemoAdapter(), new PiAdapter(env)];
    this.adapters = new Map(adapters.map(a => [a.id, a]));
    this.timeoutMs = options.timeoutMs ?? boundedInteger(env.HARNESS_TIMEOUT_MS, 120_000, 1000, 600_000);
    this.maxConcurrent = options.maxConcurrent ?? boundedInteger(env.HARNESS_MAX_CONCURRENT, 2, 1, 8);
    this.cacheEntries = options.cacheEntries ?? 128;
  }
  async runtimes(): Promise<RuntimeStatus[]> { return Promise.all([...this.adapters.values()].map(a => a.status())); }
  async plan(request: PlanRequest, externalSignal?: AbortSignal): Promise<PlanResponse> {
    const hash = createHash('sha256').update(JSON.stringify(request)).digest('hex');
    const completed = this.completed.get(request.run_id);
    const active = this.active.get(request.run_id);
    if (completed || active) {
      if ((completed ?? active)!.hash !== hash) throw new HarnessError('RUN_CONFLICT', 'run_id was already used with different plan inputs', 409);
      return completed ? structuredClone(completed.result) : active!.promise;
    }
    if (this.occupied.has(request.run_id)) throw new HarnessError('RUN_DRAINING', 'Previous attempt is still stopping; retry after it settles', 409);
    if (this.occupied.size >= this.maxConcurrent) throw new HarnessError('HARNESS_BUSY', 'Planner concurrency limit reached; retry later', 429);
    const adapter = this.adapters.get(request.runtime);
    if (!adapter) throw new HarnessError('RUNTIME_UNAVAILABLE', 'Requested runtime is not registered', 503);
    this.occupied.add(request.run_id);
    const promise = this.execute(adapter, request, externalSignal);
    this.active.set(request.run_id, { hash, promise });
    try {
      const result = await promise;
      this.completed.set(request.run_id, { hash, result: structuredClone(result) });
      if (this.completed.size > this.cacheEntries) this.completed.delete(this.completed.keys().next().value!);
      return result;
    } finally { this.active.delete(request.run_id); }
  }
  private async execute(adapter: PlannerAdapter, request: PlanRequest, externalSignal?: AbortSignal): Promise<PlanResponse> {
    let provider: Promise<unknown> | undefined;
    try {
      const status = await adapter.status();
      if (!status.available) throw new HarnessError('RUNTIME_UNAVAILABLE', status.detail, 503);
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), Math.min(this.timeoutMs, request.budget.timeout_seconds * 1000));
      const externalAbort = () => controller.abort();
      externalSignal?.addEventListener('abort', externalAbort, { once: true });
      if (externalSignal?.aborted) controller.abort();
      let detach: (() => void) | undefined;
      const cancelled = new Promise<never>((_, reject) => {
        const abort = () => reject(new HarnessError('PLAN_TIMEOUT', 'Planning was interrupted or exceeded its time budget', 504));
        controller.signal.addEventListener('abort', abort, { once: true });
        detach = () => controller.signal.removeEventListener('abort', abort);
        if (controller.signal.aborted) abort();
      });
      try {
        provider = Promise.resolve().then(() => {
          controller.signal.throwIfAborted();
          return adapter.plan(request, controller.signal);
        });
        const response = await Promise.race([provider, cancelled]);
        return parseResponse(response, request);
      } catch (error) {
        if (error instanceof HarnessError) throw error;
        if (controller.signal.aborted) throw new HarnessError('PLAN_TIMEOUT', 'Planning was interrupted or exceeded its time budget', 504);
        // Provider SDK errors may contain API keys, HTTP headers or raw document text.
        throw new HarnessError('PROVIDER_FAILED', 'Selected runtime failed; verify its version, model, credentials, and quota. No demo fallback was used.', 502);
      } finally {
        clearTimeout(timeout); detach?.(); externalSignal?.removeEventListener('abort', externalAbort);
      }
    } finally {
      if (provider) void provider.then(() => this.occupied.delete(request.run_id), () => this.occupied.delete(request.run_id));
      else this.occupied.delete(request.run_id);
    }
  }
}

function boundedInteger(value: string | undefined, fallback: number, min: number, max: number): number {
  if (value === undefined || value === '') return fallback;
  const n = Number(value);
  if (!Number.isInteger(n) || n < min || n > max) throw new Error('Invalid harness resource configuration');
  return n;
}
