import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
if (existsSync(join(root, '.env'))) process.loadEnvFile(join(root, '.env'));
const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm';
const go = process.env.GO_BIN || 'go';
const python = process.env.PYTHON_BIN || (spawnSync('python3', ['--version']).status === 0 ? 'python3' : 'python');
const checks = [
  [npm, ['run', 'typecheck'], root],
  [npm, ['test'], root],
  [npm, ['run', 'build'], root],
  [go, ['test', './...'], join(root, 'services/control-plane')],
  [go, ['vet', './...'], join(root, 'services/control-plane')],
  [python, ['-m', 'unittest', 'discover', '-s', 'workers/lumerical/tests', '-v'], root],
];
for (const [command, args, cwd] of checks) {
  console.log(`\n[check] ${command} ${args.join(' ')}`);
  const result = spawnSync(command, args, { cwd, env: { ...process.env, PYTHONPATH: join(root, 'workers/lumerical/src') }, stdio: 'inherit', shell: process.platform === 'win32' && command.endsWith('.cmd') });
  if (result.error || result.status !== 0) { console.error(result.error?.message || 'Check failed'); process.exit(result.status || 1); }
}
console.log('\nAll local checks passed. Live model and Lumerical validation are separate integration gates.');
