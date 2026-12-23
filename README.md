# PhotonPilot · Lab Workbench v0.4 (Universal v2.0 + Legacy MZI v1.0)

**PhotonPilot 帮助硅光工程师在统一的可追溯工作台中规划、审核、执行与诊断多物理场光子仿真实验。** Pi 提出受约束实验计划与两级诊断，工程师审核并编辑参数，Go 控制面管理状态机、租约、预算与物理门禁复核，Python Worker 调度 Lumerical 六大引擎（或离线/开源代理）并保留原始光谱与跨引擎产物。

仓库同时支持 **Universal Spec v2.0**（6 大求解引擎 × 5 类器件包 × 跨引擎 `.mat`/`.sparam` DAG）与 **Legacy Spec v1.0**（经典 `mzi-width-sweep` 臂宽与 ±10 nm 单臂容差场景）。

**唯一 Agent 框架：Pi。** Codex/Antigravity 是开发本仓库的工程工具，不是产品中的另一个 Agent 框架。`demo` 是不调用外部模型的离线确定性测试模式。

## 快速开始

需要 Node.js 22.19+（推荐 24）、Go 1.24+、Python 3.11+。离线演示无需模型密钥，也无需商业 Lumerical 许可证。

```bash
cd photonpilot
npm ci
npm run doctor
npm run dev
```

打开 `http://localhost:5173`。启动器会启动 Go 控制面、Pi Harness 服务、离线 Python Worker 与 Vite 前端，临时凭证仅保存在本地进程环境中。

- 在右侧 **Pi 面板** 选择 `Spec v2.0`（支持 6 引擎 + 5 类器件包 + SOI 220nm/SiN 400nm 构建栈或上传原生工程）或 `MZI v1.0`。
- 所有网页提交均强制 `require_review: true`；生成的计划停留在 `awaiting_review`，经审核（可编辑候选表、工艺角点、白名单求解器设置与目标）后由 Go `/approve` 端点排队执行。
- 离线演示产物明确标注 `analytic-demo` / `demo_only`；开源数值 L1 产物标注 `open-numerical` / `needs_review`；**均不代表商业 Lumerical 求解结果、OCM60 标定数据或流片实测结果**。

如果本机 `go` 或 Python 不在 PATH，可通过 `GO_BIN`、`PYTHON_BIN` 指定。Windows 推荐 PowerShell；真实仿真工作目录可设为 `E:\PPIC\PhotonPilot\runs`。

## 六大求解引擎与五类器件包（Spec v2.0）

| 求解引擎 (`engine`) | 原生工程后缀 | 核心能力 | 典型产物 |
| --- | --- | --- | --- |
| `fdtd` | `.fsp` | 3D 全波时域电磁仿真、宽带复杂 S 矩阵与损耗预算分解 | `.sparam` |
| `mode_fde` | `.lms` | 波导截面本征模 $n_{\text{eff}}, n_g$、TE 偏振纯度、弯曲损耗与热光 `.mat` 耦合 | `mode_table` |
| `mode_eme` | `.lms` | 双向本征模展开（MMI、长锥形、绝热耦合、Si-SiN 层间过渡） | `.sparam` |
| `mode_varfdtd` | `.lms` | 2.5D 变分时域平面宽带验证 | `.sparam` |
| `heat` | `.ldev` | 稳态热传导、$P_\pi$、最高加热温度（750 K 门禁）与邻臂热串扰 | `.mat` (`temperature_map`) |
| `interconnect` | `.icp` | 基于 `.sparam` 紧凑模型的微环谐振腔、热光 MZI 开关与 WDM 电路 | `circuit_summary` |

五类器件包（17 个字面 `device_pack` ID，配合 `soi_220nm` / `sin_400nm` 参数化构建器，零 LLM 代码生成）：

- **A · 波导与路由**：`strip_waveguide`, `rib_waveguide`, `waveguide_bend`, `waveguide_crossing`, `layer_transition`
- **B · 分束器与耦合器**：`y_branch`, `mmi_splitter`, `directional_coupler`, `adiabatic_coupler`
- **C · I/O 耦合与光栅**：`edge_coupler_ssc`, `grating_coupler`, `bragg_grating`
- **D · 有源热光与谐振器件**：`mzi_interferometer`, `thermal_phase_shifter`, `microring_resonator`
- **E · 系统电路与自定义工程**：`interconnect_circuit`, `custom_project`（上传 `.fsp`/`.lms`/`.ldev`/`.icp` 透传，原生模式需操作者审核 `LUMERICAL_MAPPING_FILE`）

## 跨引擎 `.mat` / `.sparam` 产物传递

- **HEAT → MODE FDE**：HEAT 导出带坐标系、单位、Kelvin 温度场与驱动功率元数据的 MATLAB Level 5 `.mat` 文件，上传至控制面记录 SHA-256；下游 MODE FDE 凭租约下载并校验 SHA-256 后计算热光 $\Delta n_{\text{eff}}(P)$、光学 $P_\pi$ 与金属加热器近场吸收损耗。
- **FDTD / MODE EME / varFDTD → INTERCONNECT**：无源光学引擎导出 power-normalized、升序 Hz 频率轴且通过无源性门禁（$\max \sum |S_{ij}|^2 \le 1.002$）的 `.sparam` 紧凑模型；下游 INTERCONNECT 校验元数据与无波段外推后执行电路综合。
- 每次跨引擎交接都创建独立待审运行，禁止隐式执行。

## Lab Workbench v2 科研工作台

- **多引擎规划器与能力匹配**：在 Pi 面板按 6 引擎与 5 大家族器件包组织选择，匹配原生工程后缀（`.fsp`/`.lms`/`.ldev`/`.icp`）或材料栈（`SOI 220nm` / `SiN 400nm`），并按 `worker.engines` 实时匹配在线执行器。
- **Spec v2.0 动态审核编辑器**：支持表格化编辑 `parameters` 边界、`candidates` 元组、`corners` 偏差、白名单 `solver_settings` 与 `goals_v2`，展示 `upstream_artifacts` SHA-256 指纹，并在批准前与 Go 同口径校验边界、总工况与成本预算。
- **多模态科学画布**：
  - **S 矩阵与损耗预算**：切换任意端口对（$|S_{ij}|^2$ dB / 线性功率 / 展开相位 / 群延时 ps）与工艺角点，交互游标精确对齐实测采样点（绝不插值），并展示 `TE0 净透射 / 高阶模泄漏 / 反射 / 辐射` 损耗预算条。
  - **模式与色散 (`mode_fde`)**：展示 $n_{\text{eff}}, n_g$、TE 偏振纯度 %、传输/弯曲损耗与 `mode_table`（未提供 2D E/H 场数组时绝不伪造场图）。
  - **热光与电路 (`heat` / `interconnect`)**：展示 $T_{\min}/T_{\max}$、750 K 安全门禁、$\Delta T$、$P_\pi$ vs 热串扰 Pareto 权衡散点，以及谐振腔 FSR / Q / ER / IL / 3 dB 带宽 / 群延时汇总。
  - **两级诊断与产物卡**：区分 **Tier-1 仿真有效性门禁**（`universal-gates-v2` 5 项门禁与 `solver_telemetry`）与 **Tier-2 器件物理瓶颈/可证伪假设**；物理门禁否决时仍保留原始曲线供排错，绝不隐藏数据或标记达标；支持一键下载 `.sparam`/`.mat` 及 **“采纳建议派生下一轮待审实验”**。
  - **跨运行对比护栏**：自动拦截跨引擎、跨规范版本、跨波段网格或跨来源的非法差值计算。

## 架构与边界

```mermaid
flowchart TB
  UI["React Lab Workbench v2"] --> API["Go 控制面 (状态/租约/v1+v2 物理门禁)"]
  API --> PI["Pi 领域 Harness (两级诊断 + 约束规划)"]
  PI --> CONTRACT["Spec v1.0 / v2.0 (require_review=true)"]
  CONTRACT --> API
  API --> JOB["原子领取 / 引擎能力匹配 / 跨引擎产物 SHA-256"]
  JOB --> WORKER["Python 执行器"]
  WORKER --> DEMO["analytic-demo (L0) / open-numerical (L1)"]
  WORKER --> NATIVE["本地 Lumerical (FDTD / MODE / HEAT / INTERCONNECT)"]
  DEMO --> RES["Result v1.0 / v2.0 + .sparam / .mat"]
  NATIVE --> RES
  RES --> API
  API --> UI
```

### 当前诚实边界（请勿误读为已完成实机标定）

- **商业 Lumerical 实机验证（M6 门禁）尚未完成**：六大引擎适配器在离线 `analytic-demo`、纯 Python/NumPy 代理与 mock `lumapi` 环境下通过了单元测试与 Go-Python HTTP 集成测试，但**尚未在带许可证的 Lumerical 工作站上完成真实求解基线、网格收敛对比与强制进程树终止后的许可证释放演练**。
- **实机原生结果保留 `needs_review`**：数值/格式校验不等于物理收敛认证。
- **Pi 真实外部模型评测**：本仓库离线检查与集成测试不调用外部 LLM API，不宣称未执行的线上模型基准分数。
- **文档上传与存储**：上传 PDF/文档仅作证据附件保存，全文解析与论文自动复现不在当前范围；默认存储为单进程文件事务（未包含 PostgreSQL/多租户 RBAC）。

## 启用真实 Pi 模型与 Lumerical 工作站

复制 `.env.example` 为 `.env` 配置 Pi（密钥仅留服务端，绝不进入浏览器或 Git）：

```dotenv
ENABLE_PI=1
PI_PROVIDER=你的供应商ID
PI_MODEL=你的模型ID
PI_API_KEY=在本机填写
```

接入本地 Lumerical 工作站（6 引擎能力注册、manifest 自省与 M6 核验清单）请见 [Lumerical 工作站接入指南](docs/lumerical-setup.md)。

## 本地验证

```bash
npm run check
npm run test:integration
```

`npm run check` 执行 TypeScript 类型检查、前端数据/UI 与 Harness 单元测试、Vite/TS 生产构建、Go `test` + `vet` 及 Python 全套 v1/v2 单元测试。`npm run test:integration` 在临时目录拉起完整本地四进程栈，验证认证、上传、规划、待审隔离、编辑批准、父子谱系、执行、报告导出、SSE 续传与取消。

进一步阅读：

- [v2 工程计划与协议细节](docs/plan-v2-all-in-one.md)
- [HTTP 与执行器契约](docs/implementation-contract.md)
- [Lumerical 六引擎工作站接入](docs/lumerical-setup.md)
- [Lab Workbench 设计原则](docs/workbench-v2.md)
- [系统架构](docs/architecture.md) & [贡献与交接说明](docs/codex-handoff.md)
