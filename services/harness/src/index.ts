import { createHarnessServer } from './server.js';
import { PlannerService } from './service.js';

const host = process.env.HARNESS_ADDR ?? '127.0.0.1';
const port = Number(process.env.HARNESS_PORT ?? '8090');
const token = process.env.HARNESS_TOKEN ?? '';
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid HARNESS_PORT');
if (!['127.0.0.1', '::1', 'localhost'].includes(host) && token.length < 24) throw new Error('Non-loopback harness requires a HARNESS_TOKEN of at least 24 characters');
const server = createHarnessServer(new PlannerService(), token);
server.listen(port, host, () => console.info(`PhotonPilot harness listening on http://${host}:${port}`));
server.on('error', error => { console.error(`Harness startup failed: ${error instanceof Error ? error.name : 'Error'}`); process.exitCode = 1; });
for (const signal of ['SIGTERM', 'SIGINT'] as const) process.once(signal, () => { server.close(); const timer = setTimeout(() => process.exit(0), 5000); timer.unref(); });
