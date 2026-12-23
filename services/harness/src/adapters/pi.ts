import { HarnessError } from '../types.js';
import type { Env, PlannerAdapter, PlanRequest, RuntimeStatus } from '../types.js';
import { SYSTEM_PROMPT, buildPrompt } from '../prompt.js';
import { enabled, isolatedWorkspace, optionalImport, packageInstalled } from './common.js';
import { createDomainTools, createV2Tools } from '../domain-tools.js';

export class PiAdapter implements PlannerAdapter {
  id = 'pi' as const;
  constructor(private env: Env) {}
  status(): RuntimeStatus {
    const configured = enabled(this.env, 'ENABLE_PI') && Boolean(this.env.PI_PROVIDER && this.env.PI_MODEL && this.env.PI_API_KEY);
    const installed = packageInstalled('@earendil-works/pi-coding-agent');
    return { id: this.id, name: 'Pi Agent Harness', available: configured && installed, detail: !installed ? '未安装 Pi SDK；运行 npm install 安装 optionalDependencies。' : configured ? '已配置 Pi 实验规划，首次请求验证凭据。派生计划可读取父实验指标。' : '需要 ENABLE_PI=1、PI_PROVIDER、PI_MODEL、PI_API_KEY。' };
  }
  async plan(request: PlanRequest, signal: AbortSignal): Promise<unknown> {
    if (!this.status().available) throw new HarnessError('RUNTIME_UNAVAILABLE', this.status().detail, 503);
    return isolatedWorkspace(async cwd => {
      const sdk = await optionalImport('@earendil-works/pi-coding-agent');
      signal.throwIfAborted();
      const modelRuntime = await sdk.ModelRuntime.create({ authPath: `${cwd}/agent/auth.json`, modelsPath: `${cwd}/agent/models.json`, allowModelNetwork: false, signal });
      await modelRuntime.setRuntimeApiKey(this.env.PI_PROVIDER, this.env.PI_API_KEY, { signal });
      const model = modelRuntime.getModel(this.env.PI_PROVIDER, this.env.PI_MODEL);
      if (!model) throw new HarnessError('MODEL_UNAVAILABLE', 'PI_PROVIDER / PI_MODEL is not in the pinned Pi model registry', 503);
      const settingsManager = sdk.SettingsManager.inMemory({ compaction: { enabled: false }, retry: { enabled: false, provider: { maxRetries: 0 } }, cacheWarming: 'off' });
      // Host-owned resources: absolutely no discovery of user/project extensions,
      // skills, hooks, or MCP servers. Mirrors upstream's full-control SDK example.
      const loader = {
        getExtensions: () => ({ extensions: [], errors: [], runtime: sdk.createExtensionRuntime() }),
        getSkills: () => ({ skills: [], diagnostics: [] }),
        getPrompts: () => ({ prompts: [], diagnostics: [] }),
        getThemes: () => ({ themes: [], diagnostics: [] }),
        getAgentsFiles: () => ({ agentsFiles: [] }),
        getSystemPrompt: () => request.spec_version==="2.0"?buildPrompt(request):SYSTEM_PROMPT, getSystemPromptSource: () => undefined,
        getAppendSystemPrompt: () => [], getAppendSystemPromptSources: () => [],
        extendResources: () => {}, reload: async () => {},
      };
      const domain = request.spec_version==="2.0"?await createV2Tools(request,signal):createDomainTools(request, signal);
      const toolNames = domain.tools.map(tool => tool.name);
      const stepLimit = request.spec_version==="2.0"?10:request.frozen_spec ? 9 : request.parent_evidence ? 6 : 5;
      const { session, modelFallbackMessage } = await sdk.createAgentSession({
        cwd, agentDir: `${cwd}/agent`, model, modelRuntime,
        tools: toolNames, noTools: 'builtin',
        customTools: domain.tools.map(t => sdk.defineTool(t)), resourceLoader: loader,
        settingsManager, sessionManager: sdk.SessionManager.inMemory(cwd), thinkingLevel: 'off',
      });
      let output = '';
      let turns = 0;
      let toolCalls = 0;
      let violation = false;
      const abort = () => { void session.abort(); };
      signal.addEventListener('abort', abort, { once: true });
      const unsubscribe = session.subscribe((event: any) => {
        if ((event.type === 'tool_execution_start' && (++toolCalls > stepLimit || !toolNames.includes(event.toolName))) || (event.type === 'turn_start' && ++turns > stepLimit)) { violation = true; abort(); }
        if (event.type === 'message_update' && event.assistantMessageEvent?.type === 'text_delta') {
          output += event.assistantMessageEvent.delta;
          if (output.length > 100_000) { violation = true; abort(); }
        }
      });
      try {
        if (modelFallbackMessage) throw new HarnessError('MODEL_UNAVAILABLE', 'Pi attempted a model fallback; select an explicitly supported model', 503);
        signal.throwIfAborted();
        await session.prompt(buildPrompt(request));
        signal.throwIfAborted();
        if (violation) throw new HarnessError('TOOL_DENIED', 'Planner exceeded its domain-tools / output / turn budget', 502);
        return domain.result();
      } finally {
        signal.removeEventListener('abort', abort); unsubscribe();
        await session.dispose();
      }
    });
  }
}
