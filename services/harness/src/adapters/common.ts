import { existsSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import type { Env } from '../types.js';

// The Pi SDK exports only an ESM import condition; require.resolve reports a false negative.
export function packageInstalled(name: string): boolean { try { return existsSync(fileURLToPath(import.meta.resolve(name))); } catch { return false; } }
// Optional SDKs are lazy-loaded. Offline/demo startup is independent of them.
export async function optionalImport(name: string): Promise<Record<string, any>> { return import(name) as Promise<Record<string, any>>; }
export async function isolatedWorkspace<T>(fn: (cwd: string) => Promise<T>): Promise<T> {
  const cwd = await mkdtemp(join(tmpdir(), 'photonpilot-plan-'));
  try { return await fn(cwd); } finally { await rm(cwd, { recursive: true, force: true }); }
}
export function enabled(env: Env, key: string): boolean { return env[key] === '1' || env[key] === 'true'; }
