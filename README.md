# PhotonPilot · Lab Workbench v0.2

**PhotonPilot 帮助硅光工程师根据上一轮实验的光谱和指标，决定下一批要验证的器件参数。** Pi 提出计划，工程师审核参数，Go 调度任务，Python 执行求解并保留原始数据。

这是一个可运行的项目基础版本，首个垂直场景是 **MZI 干涉臂宽度与单臂 ±10 nm 容差评估**。用户输入目标后，系统生成受约束实验规范；核对或修改参数并确认后，才会排队执行、计算配对指标并导出完整记录。

**唯一 Agent 框架：Pi。** Codex 是后续开发这个仓库的工具，不是产品里的另一个运行框架。`demo` 是没有模型调用的确定性测试模式。

## 快速开始

需要 Node.js 22.19+（推荐 24）、Go 1.24+、Python 3.11+。首版演示不需要模型密钥、不需要 Lumerical 许可证。

```bash
# 解压交付包后，进入 photonpilot 目录
cd photonpilot
npm ci
npm run doctor
npm run dev
```

打开 `http://localhost:5173`。启动器会编译并启动 Go API、Pi Harness 服务、离线 Python Worker 和 Vite 前端，服务间临时凭证只保存在进程环境中。

在右侧 Pi 面板输入目标并使用离线演示模式生成计划；没有项目时会创建首个项目。核对参数后点击“确认并执行”，完成后可查看全波段曲线、候选方案和执行记录。示例数据来自明确写出的解析玩具模型，**不是 Lumerical、OCM60、论文复现或流片实测结果**。

如果本机的 `go` 不是 Go 编译器，或 Python 不在 PATH，可通过 `GO_BIN`、`PYTHON_BIN` 指定路径。Windows 推荐 PowerShell；真实仿真数据目录可设在 `E:\PPIC\PhotonPilot\runs`。

## 已经实现

| 模块 | 当前能力 |
| --- | --- |
| 科研工作台 | 单屏深色/浅色工作台、真实实验谱系、计划确认与编辑、光谱游标、联动候选表、历史对比、指令栏 |
| Go 控制面 | HTTP API、单进程持久化、谱系与批准审计、原子任务领取、租约、预算、取消、SSE 重放、凭证隔离 |
| Pi 领域 Harness | 原生 AgentSession、模型选择、受约束领域工具、计划校验、回合/工具预算、超时和并发控制 |
| Python Worker | 认证轮询、租约心跳、独立任务进程、超时/取消、全角点计算、结果提交 |
| 演示闭环 | 目标 → 计划 → 参数确认 → 队列 → 解析计算 → 指标核验 → 可下载报告 / 派生实验 |
| 原生 FDTD 接口 | 已有 `.fsp` + 本地对象/监视器映射，逐角点运行并提取功率；需要真实工作站验证 |
| 开发交付 | 分层代码、跨语言检查、GitHub Actions、容器配置、架构记录、Codex 接手任务 |

## 工作台操作

- **生成与确认：** 新网页请求使用 `require_review=true`。计划进入待确认状态时，Worker不能领取；修改后的完整参数在批准时重新校验。
- **从结果派生实验。** 打开已完成实验，点击“派生下一次实验”。在新计划的“父实验依据”中展开候选臂宽、名义最小 ER、最大插损和配对 |ΔER|。选择 Pi 时，模型读取同一份指标和工况。离线模式沿用固定模板，适合核对数据流。
- **光谱联动：** 切换ER、IL或P3/P4及工艺角点；用游标读取实际波长采样点，点击候选行强调对应曲线。
- **历史对比：** 通过比较入口或Ctrl/Cmd点击选择另一个运行。规范差异与原始数据分开显示；不兼容或不完整的数据不生成改善差值。
- **快捷指令：** Ctrl/Cmd+K 查找实验、切换视图、上传资料或执行其他工作台动作；Escape关闭。
- **来源与状态：** 演示来源保持可见，任务状态、在线Worker数量和事件均来自API；未接入的网格、场分布与收敛遥测不填示意数据。

设计与交互决策见 [workbench-v2.md](docs/workbench-v2.md)。

## 当前边界

- 上传 PDF 已可保存与关联，**全文解析、页码级证据提取和忠实论文复现尚未实现**。
- 三种任务入口共用一个 `mzi-width-sweep` 模板，还没有任意器件从零设计能力。
- Pi 已实现真实 SDK 接入和领域工具；本仓库的离线验收不消费外部模型 API，因此不等于真实模型效果评测。
- 每次派生由用户发起。Go 保存直接父实验在派生当时的参数与结果摘要。后续规划包括自动参数搜索、跨批次总预算与跨会话检索。
- 原生 FDTD 桥接代码不代表已经在你的 PDK、Lumerical 版本和许可证上完成验证。
- 默认持久化为单进程文件事务存储；尚未实现 PostgreSQL、多租户 RBAC、SSO、生产集群与许可服务器调度。

## 架构

```mermaid
flowchart TB
  UI["React 实验工作台"] --> API["Go 控制面"]
  API --> PI["Pi 领域 Harness"]
  PI --> CONTRACT["受约束实验规范"]
  CONTRACT --> API
  API --> JOB["持久任务与租约"]
  JOB --> WORKER["Python 执行器"]
  WORKER --> DEMO["解析演示"]
  WORKER --> FDTD["本地 Lumerical FDTD"]
  DEMO --> METRICS["原始功率与配对指标"]
  FDTD --> METRICS
  METRICS --> API
  API --> UI
```

Go 保留最终授权：Agent 不能改变执行模式、增加试验预算、替换 source asset，或将演示结果标成真实仿真。

## 目录

```text
apps/web/                  React + TypeScript + Vite
services/control-plane/    Go API、任务与持久化
services/harness/          Pi SDK、领域工具与计划协议
workers/lumerical/         Python 执行器、指标、FDTD 桥
packages/contracts/        JSON Schema 与共享样例
docs/                     架构、设计、部署、科学口径与后续任务
infra/                    可选容器部署文件
scripts/                  启动、检查与环境诊断
```

## 启用真正的 Pi 模型调用

将 `.env.example` 复制为 `.env`，使用自己的供应商配置：

```dotenv
ENABLE_PI=1
PI_PROVIDER=你的供应商ID
PI_MODEL=你的模型ID
PI_API_KEY=在本机填写
```

重启 `npm run dev`，在任务设置中选择 Pi 实验规划。供应商与模型必须存在于锁定版本的 Pi 模型注册表中。密钥不要放在 `VITE_*`、前端源码、上传文档或 Git 中。

Pi 原生工具流程：

1. `read_simulation_contract` 获取器件模板、冻结项、预算与角点定义。
2. 派生计划先调用只读工具 `read_result_summary`，获取父实验的记录，再用 `propose_experiment` 提交结构化计划。
3. Agent 可在有限工具次数内修正错误计划。
4. 只有工具提交的有效计划会交给 Go。

框架版本与详细配置见 [Pi Harness](services/harness/README.md)。

## 接入你的 Lumerical 工作站

先在有许可证的机器上运行 [执行器接入流程](docs/lumerical-setup.md)。真实模式要求上传原工程，并由操作者明确配置两臂对象、宽度/长度属性及 TE0 输出数据集。

真实工作站上的环境变量示意：

```dotenv
WORKER_MODE=lumerical
WORKER_ID=lab-fdtd-worker
CONTROL_PLANE_URL=http://你的服务地址:8080
WORKER_TOKEN=与服务端一致的独立执行器凭证
LUMERICAL_MAPPING_FILE=E:\PPIC\PhotonPilot\mapping.json
PHOTONPILOT_WORK_DIR=E:\PPIC\PhotonPilot\runs
```

结果的 `validation_status` 保留为 `needs_review`。功率格式校验与物理收敛验证是不同的工作。

## 检查项目

```bash
npm run check
npm run test:integration
```

`check` 包含 TypeScript 类型检查、前端数据与 Harness 测试、前端/服务构建、Go 测试与 vet、Python 科学指标与执行器测试。`test:integration` 在临时数据目录启动四个真实本地服务，检查认证、上传、规划、待确认隔离、参数批准、父子实验、计算、结果、事件重放和取消；结束后清理临时数据，不调用外部模型或真实求解器。

Go 竞态检查可单独运行：

```bash
cd services/control-plane
go test -race ./...
```

Windows Chrome 已跑通空工作区创建、计划审批、结果派生与候选指标核对。可查看[实际审核界面](docs/design/parent-evidence-review.png)、[浏览器验收记录](design-qa.md)和[工程验证记录](docs/verification.md)。

## 继续交给 Codex

后续优先验证真实工作站基线与模型读取证据的质量，再评估固定预算下的参数搜索，最后扩展生产存储与权限。开发入口见 [AGENTS.md](AGENTS.md) 和 [接手文档](docs/codex-handoff.md)。

进一步阅读：

- [架构与边界](docs/architecture.md)
- [选择 Pi 的决策记录](docs/adr-001-pi-harness.md)
- [HTTP 与执行器协议](docs/implementation-contract.md)
- [科学指标定义](docs/scientific-contract.md)
- [本地与容器部署](docs/deployment.md)
- [前端设计说明](docs/design/README.md)

## 数据与保密

实验、上传文件和凭证默认保存在被 Git 忽略的本地目录；不要提交 PDK、私有论文附件、原始芯片工程或模型密钥。当前仓库只包含源代码、公开参考链接、合成样例和设计参考。

尚未选定开源许可：仓库授权由所有者后续决定。第三方依赖保留其各自许可。
