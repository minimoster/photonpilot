# ADR-001：选择 Pi 作为唯一 Agent 框架

日期：2026-12-01。状态：采用。

## 需求

项目需要在一个现代Agent框架中持续建设领域工具、上下文、实验反馈、预算和评测。用户明确要求从Pi、Codex、Claude Agent SDK、DeepSeek Harness中选择一个，或者自建；当前选择Pi。

## 取舍

| 候选 | 本项目评估关注点 | 决策 |
| --- | --- | --- |
| Pi | 可嵌入AgentSession、明确模型和工具、可控制资源加载 | 选为唯一框架 |
| Codex | 开发仓库、代码修复、工程任务 | 用作后续开发工具，不进入产品运行时 |
| Claude Agent SDK | 直接使用Claude Code的Agent能力 | 当前不维护并行适配 |
| DeepSeek Harness | 可组合插件体系，仍处于快速迭代预览 | 记录为研究参考，不加入第二套循环 |
| 自建完整框架 | 可控性高，但会增加通用运行时维护负担 | 自建领域Harness与Go控制面，复用Pi通用循环 |

## 实现

锁定 `@earendil-works/pi-coding-agent` 与 `@earendil-works/pi-ai` 1.7.0。旧 `@mariozechner` 包的npm元数据提示迁移新scope，因此采用新的官方包。

Pi SDK使用 `ModelRuntime.create()`、`createAgentSession()`、显式资源加载器与自定义工具。默认关闭内建shell/编辑工具和用户资源自动发现。只接受 `propose_experiment` 工具提交的有效计划，不能从普通回复中猜测执行指令。

领域工具负责读规范和提计划；Go负责对权限、预算和计划再验证。后续优化循环继续在Pi内扩展，不引入多框架选择器。

## 公开一手参考

- [Pi官方SDK](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/sdk.md)
- [Pi完整控制示例](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/sdk/12-full-control.ts)
- [Codex SDK](https://developers.openai.com/codex/sdk/)
- [Claude Agent SDK](https://platform.claude.com/docs/en/agent-sdk/overview)
- [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)
- [PyLumerical](https://lumerical.docs.pyansys.com/)

选型是当前项目的工程判断，不代表其他框架过时或缺乏相应能力。实际SDK编译和类型检查记录见verification。
