# 给后续Codex的接手说明

## v0.3 本地交付入口

- M1：五项物理检查、Go 独立复核、带 SHA-256 的证据包。失败候选不计入达标，缺失遥测不冒充通过。
- M2：同项目谱系只读接口、Pi 领域工具、LHS/GP-EI 建议与累计工况预算。根实验以正整数 lineage_max_trials 显式开启；Go 按获准工况预留预算，取消或失败不自动退款。
- M3：保留旧解析演示；新增 compact_mzi_v1、三层成本与晋级。L1 FDE/HEAT 仅预检；L2 保留原生桥，真实运行须另行验收。
- M4：[CLI 与 MCP](cli-and-mcp.md)。MCP 不调用求解器、不执行脚本、不写文件。
- M5：[PhotonBench-Mini](../benchmarks/photonbench_mini/README.md)。六题、三个离线基线与一个 not_run 的真实 Pi 对照。报告位于 benchmarks/photonbench_mini/results。

实机待核验：按指定设计图看本机 UI；在有许可证的工作站先做小规模 FDE/HEAT 或单宽度 FDTD 的可核查基线；用真实模型验证多轮策略和引用。跨保真度代理得分不能替代原生求解与流片实测。

以下为 v0.2 留档。已实现能力以上方状态为准。

## 首先读什么

1. `AGENTS.md`
2. `README.md`、`docs/architecture.md`
3. `docs/implementation-contract.md`、`docs/scientific-contract.md`
4. `services/harness/README.md`
5. `docs/verification.md`和`design-qa.md`
6. `docs/workbench-v2.md`：新工作台、待确认计划与历史对比的真实能力边界

唯一Agent框架是Pi；不要重新做Codex/Claude/DeepSeek多框架选择器。可以研究其他框架的优秀实现方式，但产品继续在Pi中扩展。

## 当前可运行路径

`npm ci && npm run dev`启动四个进程。默认解析demo不需要模型密钥或求解器。真实Pi请求需要显式配置；真实FDTD需要工作站、许可证、原工程和映射。

当前核心是一次计划与批量实验。项目还没有声称完整论文复现、任意器件设计和自动多轮优化。

工作台保存待确认计划与实验谱系。用户发起派生时，Go 保存父实验快照，Pi 规划工具和审核页读取同一组候选指标。离线规划使用固定采样模板。

## 下一步任务（按顺序）

### 本轮优化取舍

| 参考实现 | 在 PhotonPilot 中的落点 | 验收方式 |
| --- | --- | --- |
| [LangGraph 的线程检查点](https://docs.langchain.com/oss/python/langgraph/persistence) | Go 在创建子实验的事务里固定父实验快照 | 改变父实验状态并重启，子实验仍显示派生时的记录 |
| [Pi 自定义工具](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/sdk/05-tools.ts) | 仅对派生规划注册只读 `read_result_summary` | 用真实 SDK 和模拟模型检查工具集合、调用顺序及模型收到的指标 |
| [OpenAI Agents SDK 的运行追踪](https://openai.github.io/openai-agents-python/tracing/) | 用已有 run ID 将规划说明、父实验证据和审批事件串进同一份报告 | 从子实验报告定位父实验，逐行与原始指标对比 |

### P0：工作台浏览器验收

GitHub 已包含可运行源码和两张设计参考 PNG，图片完整性已核验，临时导入工作流和分片目录已从当前分支清除。可直接使用`docs/design/lab-workbench-reference-v2.png`做同视口视觉对照；图片发布不等于浏览器验收通过。上传记录见`docs/repository-delivery.md`。

Windows Chrome 已验证桌面空工作区、审核、派生与父指标展示。后续对照设计图验证移动布局、深浅主题、键盘指令、历史对比、曲线游标、抽屉拖动、资料上传及导出。实际运行截图与验收范围见 [design-qa.md](../design-qa.md)。

### P0：真实工作站基线

交付：在用户已有MZI `.fsp` 上完成一个宽度的三角点验证。

验收：native原始功率、逐角点工程和API指标与人工基线一致；记录软件/材料/映射版本；验证取消、超时和许可证释放；保持needs_review直到收敛检查落实。

### P1：评估 Pi 如何使用父实验结果

已实现单个直接父实验的结果反馈。Go 保存派生时的状态，Pi 的 `read_result_summary` 从这份快照读取数据，含未完成工况。已有计划可在工作台与导出报告中查看依据。

下一步用指定供应商建立配对评测。分别给出已完成、无指标、来源改变和目标门槛改变的父实验，逐项检查模型引用的运行 ID、数值、单位、来源和下一轮采样理由。

### P1：数值优化工具

先在解析模型上接一个可复现优化器，随后应用于经验证的Lumerical参数。增加 `propose_next_experiment`，让Go共享父研究任务的累计预算。

验收：同预算对照固定枚举/随机搜索，记录全部候选和失败点；连续任务取消有效；不通过改动冻结条件提升分数；最终候选独立复核。

### P1：文档到证据

实现PDF/Markdown解析，将页码、段落、表格、图号和参数来源持久化。先支持参数充分的指定器件论文。

验收：每个提取参数指向来源；缺失参数显式出现；上传文档不能改变工具权限；原文内容只有在明确授权的模型任务中进入外部模型。

### P2：模板与多求解器

逐个增加FDE、EME、HEAT、INTERCONNECT适配。每个适配都有真实工作站golden fixture；复数S参数必须保存端口、模式、波长、参考面与归一化信息。

### P2：生产数据层

PostgreSQL事务队列、对象存储、组织/项目RBAC、OIDC登录、审计、速率限制。先保持现有状态机行为，再增加多实例故障测试。

## 可直接复制的开发任务

> 根据“评估 Pi 如何使用父实验结果”设计固定样例和评分表。分别记录读取证据、准确引用数字、解释工艺角点与提出可验证假设的表现，保留原始响应及模型版本。

## 改动纪律

- 不覆盖用户工程与原始数据。
- 不把demo输出包装成真实测量。
- API协议变化时同步Go/TS/Python/前端/schema。
- 不使用任意shell作为Agent的默认通用工具。
- 只将可重复测试、带来源的结果写入经验记忆。
- 选定一个任务做完，再扩大范围。

## v0.3.1 本地交接（2026-12-22）

WP1–WP5 按顺序提交，详细验收见 [verification.md](verification.md)。当前是本地分支，未推送。B5 仍是代理保真基准（20 个固定种子）；开放 L1 是标记为 needs_review 的 EIM/有限差分/TMM 与简化热传导，不能冒充原生 Lumerical。优先做真实 MODE/HEAT 对照与网格收敛，而非扩大不合格样本的结论。Windows 可设 PHOTONPILOT_L1_PYTHON 为可信的 .venv-physics/Scripts/python.exe，仅 L1 子进程使用；普通 Worker 保持原解释器。运行 L1 集成检查时另设 PHOTONPILOT_TEST_L1=1。

## v2 M0

See [the v2 contract](plan-v2-all-in-one.md). Go accepts universal proposals,
approves reviewed plans and verifies worker uploads and results. HTTP v2 tests
use a fixture harness. Production Pi planning, UI, Python universal adapters,
artifact content interpretation and licensed workstation baselines are pending
M1–M6. Do not route v2 jobs to legacy workers during mixed deployments.

### M1 native foundation

Run `photonpilot-cli introspect --source device.lms --output project_manifest.json`
from the installed worker. Output must be new. The isolated CLI reads top-level
metadata without switching an analyzed project to layout, running or saving.
Object roles and engine hints use names/types. Nested group traversal, host-specific
property names, log formats, license checkout and release after forced process-tree
termination still need licensed fixtures. Opening a hidden host probes CAD access
only. Enrich inspection metadata with confirmed stack, axes, units, transforms,
trial IDs and sibling hashes when exporting cross-engine results.

M2/M3 register trusted adapters in engines.runner.ADAPTERS. The registry starts
empty. Go treats empty engine lists as mode-only claims, so an unsupported job can
be claimed and rejected before launch. Use separate queues until Go distinguishes
explicit empty capabilities from omitted capabilities. Each adapter supplies its
approved mapping, solver region and solve/extract callback to run_trials and stages
approved files in work_dir/artifacts. Keep one writer per lease directory. Resume
only after independently establishing that no solve is still active. Checkpoints
are local, never automatically transferred between leases. Telemetry takes linear
power vectors and Kelvin samples from the adapter. No native solves were validated
in M1.

Local v261 follow-up (2026-12-23): the worker environment opened and closed
FDTD, MODE, DEVICE and INTERCONNECT via bundled lumapi. CLI inspection of fresh
FDTD, FDE, EME, varFDTD, HEAT and ONA layouts preserved all six file hashes.
FDTD mesh accuracy and simulation time passed setnamed/getnamed readback.
No solve, forced shutdown or solver-license release drill was performed.

### M2 passive engines, v2 gates, and Device Packs A/B/C

Implemented the four passive optical adapters (`mode_fde`, `mode_eme`, `mode_varfdtd`, `fdtd`), Lumerical/INTERCONNECT `.sparam` writer/passivity checker (`engines/sparam.py`), declarative passive device packs A/B/C + `custom_project` (`device_packs/`), parameterized `lumapi` builders (`soi_220nm`, `sin_400nm`, zero LLM codegen), offline deterministic `analytic-demo` surrogates (plus `open-numerical` SciPy L1 path when installed, never silently downgraded), unified v2 solver routing (`solvers/__init__.py`, `execute.py`, `worker.py`), and `physics_gates_v2.py` with live HTTP-verified Go `reviewPhysicsV2` parity.

Unverified assumptions pending M6 licensed workstation baselines: native `lumapi` solve/extract method signatures (`addfde`, `addeme`, `addvarfdtd`, `addfdtd`, `findmodes`, `frequencysweep`, `setemeanalysis`, `emepropagate`, `FDTD::ports::<p>` S-matrix and expansion datasets, and `status` auto-shutoff fields) were verified against mock `lumapi` hosts only—no licensed commercial Lumerical solve was executed in M2. Native `custom_project` uploaded assets remain refused unless an explicit operator-reviewed `LUMERICAL_MAPPING_FILE` (`approved_parameters`) is provided. `.venv-physics` was not present in this checkout; default Python fallback was verified and L1 SciPy mode raises `DependencyMissing` cleanly without silently downgrading to L0. Live `.sparam` import into INTERCONNECT and `heat`/`interconnect` engines are deferred to M3.

### M3 active HEAT, INTERCONNECT, cross-engine .mat/.sparam DAG, and Device Packs D/E

Implemented the remaining two Lumerical engine adapters (`engines/heat_solver.py` for `.ldev` DEVICE HEAT and `engines/interconnect_solver.py` for `.icp` INTERCONNECT), pure-Python MATLAB Level 5 `.mat` temperature map I/O (`engines/thermal_map.py`), lease-fenced cross-engine upstream artifact download (`GET /worker/runs/{id}/upstream/{asset}` in Go + `Client.upstream_artifact` & `Worker.run_job` SHA-256 verification in Python), thermo-optic `.mat` import in `engines/mode_fde_solver.py` (computing $\Delta n_{\text{eff}}(P)$, optical $P_\pi$, and metal heater proximity absorption loss), extended `solvers/l1_fdms.py` thermal FVM for variable `pitch_um` and air trenches ($k_{\text{air}}=0.026\text{ W/m}\cdot\text{K}$), and Device Packs D & E (`thermal_phase_shifter`, `microring_resonator`, `interconnect_circuit`) with builders (`device_packs/builders_active.py`) and playbooks.

Unverified assumptions pending M6 licensed workstation baselines: native `DEVICE` (`addheatsolver`, `addtemperaturebc`, `adduniformheat`, `addtemperaturemonitor`, `HEAT::thermal`, `HEAT::status`) and `INTERCONNECT` (`addelement`, `connect`, `s parameters filename`, `ONA_1` transmission/FSR/Q/3dB bandwidth/group delay datasets) method signatures and `MODE` `addtemperature`/`importdataset` thermo-optic coupling were verified against mock `lumapi` hosts only—no licensed commercial DEVICE or INTERCONNECT solve was run in M3. SciPy was not installed in the default Python interpreter used during verification; L1 SciPy thermal mode raises `DependencyMissing` cleanly without silently downgrading to `analytic-demo`, while the offline demo 2D FVM solver (NumPy direct + pure-Python SOR fallback) and live Go-Python HTTP DAG tests were verified end-to-end.

### M4 planning, diagnosis and offline benchmarks

Go selects the v2 planning branch with `spec_version: "2.0"` and always requires review. It supplies frozen v2 conditions and the direct parent snapshot for derivatives. Parent snapshots currently contain at most 32 candidate/corner rows. The harness uses recorded gates and numeric diagnostics when present. Missing telemetry cannot establish convergence. Diagnosis JSON travels in the existing plan summary. A setup correction changes solver settings only. Existing budgeted lineages enforce sameFrozen in Go, so settings or engine changes require a separate reviewed branch outside that fixed lineage. CML export is advice only. DemoAdapter provides a fixed analytic-demo / demo_only MMI builder root. Pi uses the Python worker registry and optimizer via bounded local stdin. The harness deployment therefore needs the repository contracts, Python worker source and PYTHON_BIN.

Use `python -m photonpilot_worker.cli bench --suite v2` with workers/lumerical/src on PYTHONPATH. The read-only CLI commands `suggest_v2_candidates` and `evaluate_v2_gates` take one JSON object on stdin (1 MiB limit), matching MCP arguments. `list_device_packs` takes no input. Benchmark V1 tests optimizer refusal, complemented by the harness FDTD fault regression. V2–V5 use offline models labeled analytic-demo / demo_only. The ring test uses through-port extinction as the critical coupling proxy. No live Pi provider, licensed solver, or physical convergence was verified.

### M5 Lab Workbench v2 React UI, multi-solver scientific views, diagnosis card & docs

Upgraded `apps/web` to full `Spec v2.0` / `Result v2.0` support while preserving 100% compatibility for legacy `Spec v1.0` (`mzi-width-sweep`) runs and dark/light CSS themes:

- Added full v2 TypeScript definitions (`types.ts`) and pure scientific selectors + Go-parity `validateSpecV2Draft` validator (`lab-data.ts`) covering S-matrix dB/linear/unwrapped-phase/group-delay series, loss-budget breakdown segments, Pareto scatter (keeping physically invalid rows visible and never Pareto-optimal), two-tier diagnosis parsing, and strict cross-engine/grid comparison guardrails.
- Upgraded `PiPanel.tsx`, `SpecReview.tsx`, `Dialogs.tsx`, `ExperimentTree.tsx`, and `App.tsx` with 6-engine & 5-family device pack selectors, matching native extension filtering (`.fsp`/`.lms`/`.ldev`/`.icp`) vs parameterized stacks (`soi_220nm`/`sin_400nm`), `worker.engines` capability matching, editable dynamic v2 tables (`parameters`, `candidates`, `corners`, whitelisted `solver_settings`, `goals_v2`, `upstream_artifacts` SHA badges), and `require_review: true` enforcement.
- Upgraded `ExperimentCanvas.tsx` with adaptive v2 views (S-matrix & loss-budget bar, Mode & dispersion table/KPIs, Thermal & circuit summaries, interactive Pareto scatter, and the Two-Tier Agent Diagnosis card with `.sparam`/`.mat` download links and one-click **"采纳建议派生下一轮待审实验"** lineage seeding).
- Aligned `README.md`, `docs/lumerical-setup.md`, and `docs/implementation-contract.md` to v0.4 / v2.0 without claiming unrun licensed Lumerical workstation benchmarks (pending M6). Interactive headless/live browser visual QA across all 6 engines on live licensed workstation fixtures remains part of M6 verification.
