import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
if (existsSync(join(root, '.env'))) process.loadEnvFile(join(root, '.env'));
const checks = [['Node', process.execPath, ['--version']], ['Go', process.env.GO_BIN || 'go', ['version']], ['Python', process.env.PYTHON_BIN || 'python3', ['--version']]];
for (const [label, command, args] of checks) {
  const result = spawnSync(command, args, { encoding: 'utf8' });
  console.log(`${label}: ${result.status === 0 ? result.stdout.trim() || result.stderr.trim() : 'unavailable; configure executable path'}`);
}
console.log(`Dependencies: ${existsSync(join(root, 'node_modules')) ? 'installed' : 'run npm install'}`);
console.log(`Agent framework: Pi; live model ${process.env.ENABLE_PI === '1' ? 'opted in' : 'disabled (offline demo is available)'}`);
console.log(`Pi provider/model: ${process.env.PI_PROVIDER && process.env.PI_MODEL ? 'configured' : 'not configured'}`);
console.log(`Pi credential: ${process.env.PI_API_KEY ? 'present; never printed' : 'not configured'}`);
console.log(`Native solver mapping: ${process.env.LUMERICAL_MAPPING_FILE ? 'configured; needs workstation verification' : 'not configured'}`);
console.log('This diagnostic does not contact model providers or check out a Lumerical license.');
