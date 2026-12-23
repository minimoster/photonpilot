import { spawn, spawnSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
if (existsSync(join(root, '.env'))) process.loadEnvFile(join(root, '.env'));
const args = process.argv.slice(2);
const value = (name) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : undefined; };
const port = Number(value('--port') || process.env.PORT || 5173);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid web port');
const webHost = value('--host') || '127.0.0.1';
if (!['127.0.0.1', 'localhost', '::1'].includes(webHost) && !process.env.API_TOKEN) {
  throw new Error('Set API_TOKEN before exposing the development proxy on a non-loopback --host.');
}
const go = process.env.GO_BIN || 'go';
const goCheck = spawnSync(go, ['version'], { encoding: 'utf8' });
if (goCheck.status !== 0 || !goCheck.stdout.includes('go version go')) {
  console.error('Go 1.24+ compiler required. Install https://go.dev/dl/ or set GO_BIN to the Go compiler path.');
  process.exit(1);
}
const python = process.env.PYTHON_BIN || (spawnSync('python3', ['--version']).status === 0 ? 'python3' : 'python');
if (spawnSync(python, ['--version']).status !== 0) throw new Error('Python 3.11+ is required');
const env = {
  ...process.env,
  PHOTONPILOT_ADDR: process.env.PHOTONPILOT_ADDR || '127.0.0.1:8080',
  DATA_DIR: resolve(root, process.env.DATA_DIR || '.data/control-plane'),
  HARNESS_ADDR: process.env.HARNESS_ADDR || '127.0.0.1',
  HARNESS_PORT: process.env.HARNESS_PORT || '8090',
  HARNESS_URL: process.env.HARNESS_URL || 'http://127.0.0.1:8090',
  CONTROL_PLANE_URL: process.env.CONTROL_PLANE_URL || 'http://127.0.0.1:8080',
  HARNESS_TOKEN: process.env.HARNESS_TOKEN || randomBytes(32).toString('hex'),
  WORKER_TOKEN: process.env.WORKER_TOKEN || randomBytes(32).toString('hex'),
  WORKER_MODE: process.env.WORKER_MODE || 'demo',
  WORKER_ID: process.env.WORKER_ID || 'local-demo-worker',
  PHOTONPILOT_WORK_DIR: resolve(root, process.env.PHOTONPILOT_WORK_DIR || '.data/worker'),
  PYTHONPATH: join(root, 'workers/lumerical/src'),
  PYTHONUNBUFFERED: '1',
  PORT: String(port),
  WEB_ORIGIN: process.env.WEB_ORIGIN || `http://localhost:${port},http://127.0.0.1:${port},http://terminal.local:${port}`,
};
const bin = join(root, '.data/bin', process.platform === 'win32' ? 'control-plane.exe' : 'control-plane');
mkdirSync(dirname(bin), { recursive: true });
console.log('[PhotonPilot] Building Go control plane…');
// Pass credentials only to the service that consumes them.
function serviceEnv(name) {
  return Object.fromEntries(Object.entries(env).filter(([key]) => {
    if (!/TOKEN|API_KEY|SECRET|PASSWORD/i.test(key)) return true;
    if (name === 'api') return ['API_TOKEN', 'WORKER_TOKEN', 'HARNESS_TOKEN'].includes(key);
    if (name === 'worker') return key === 'WORKER_TOKEN';
    return name === 'pi-harness' && !['API_TOKEN', 'WORKER_TOKEN'].includes(key.toUpperCase());
  }));
}
const build = spawnSync(go, ['build', '-buildvcs=false', '-o', bin, './cmd/server'], { cwd: join(root, 'services/control-plane'), env: serviceEnv('build'), stdio: 'inherit' });
if (build.status !== 0) process.exit(build.status || 1);

const children = [];
let stopping = false;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) if (child.exitCode === null) child.kill('SIGTERM');
  setTimeout(() => { for (const child of children) if (child.exitCode === null) child.kill('SIGKILL'); process.exit(code); }, 3000).unref();
}
function start(name, executable, argv, cwd = root, childEnv = serviceEnv(name)) {
  const child = spawn(executable, argv, { cwd, env: childEnv, stdio: ['ignore', 'pipe', 'pipe'], shell: false });
  children.push(child);
  for (const stream of [child.stdout, child.stderr]) stream.on('data', data => process.stdout.write(`[${name}] ${data}`));
  child.on('error', error => { console.error(`[${name}] ${error.message}`); stop(1); });
  child.on('exit', (code) => { if (!stopping) { console.error(`[${name}] exited (${code})`); stop(code || 1); } });
  return child;
}
async function ready(url, limit = 15000) {
  const until = Date.now() + limit;
  while (Date.now() < until && !stopping) {
    try { if ((await fetch(url, { signal: AbortSignal.timeout(1000) })).ok) return; } catch { /* bounded startup retry */ }
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(`Service did not become ready: ${url}`);
}
process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());
try {
  start('api', bin, []);
  start('pi-harness', process.execPath, ['--import', 'tsx', 'services/harness/src/index.ts']);
  await Promise.all([ready(`${env.CONTROL_PLANE_URL}/api/health`), ready(`${env.HARNESS_URL}/health`)]);
  start('worker', python, ['-m', 'photonpilot_worker.worker']);
  // Vite is only a web development process; never give it provider/service credentials.
  const webEnv = serviceEnv('web');
  start('web', process.execPath, [join(root, 'node_modules/vite/bin/vite.js'), '--host', webHost, '--port', String(port), '--strictPort'], join(root, 'apps/web'), webEnv);
  console.log(`[PhotonPilot] Open http://localhost:${port}; Pi is the sole Agent framework. Default runs are clearly labelled analytic demos.`);
} catch (error) {
  console.error(error.message);
  stop(1);
}
