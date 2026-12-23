# 在现有 Lumerical 工作站上接入（v2.0 六引擎套件）

## 目标与诚实状态

本指南用于在具备 Ansys Lumerical 安装与有效许可证的本地工作站接入 PhotonPilot Python 执行器，支持全部 6 个求解引擎与跨引擎 `.mat`/`.sparam` 产物交接。

> **重要说明（M6 门禁待核验）**：当前仓库已通过离线 `analytic-demo`、L1 代理、mock `lumapi` 单元测试与本地文件哈希自省，但**尚未在本构建环境中执行带商业许可证的完整 Lumerical 求解、网格收敛对照或强杀进程后的许可证释放演练**。请务必先按本文第 6 节的最小基线清单逐项核验，切勿将离线测试等同于工作站标定。

## 1. 六大引擎与文件后缀对照

| `engine` | Lumerical 主机 | 原生工程后缀 | 参数化构建支持 | 跨引擎产物角色 |
| --- | --- | --- | --- | --- |
| `fdtd` | `lumapi.FDTD` | `.fsp` | `soi_220nm` / `sin_400nm` | `sparam_compact_model` (`.sparam`) |
| `mode_fde` | `lumapi.MODE` | `.lms` | `soi_220nm` / `sin_400nm` | 读取 `temperature_map` (`.mat`) |
| `mode_eme` | `lumapi.MODE` | `.lms` | `soi_220nm` / `sin_400nm` | `sparam_compact_model` (`.sparam`) |
| `mode_varfdtd` | `lumapi.MODE` | `.lms` | `soi_220nm` / `sin_400nm` | `sparam_compact_model` (`.sparam`) |
| `heat` | `lumapi.DEVICE` | `.ldev` | `soi_220nm` / `sin_400nm` | 导出 `temperature_map` (`.mat`) |
| `interconnect` | `lumapi.INTERCONNECT` | `.icp` | `soi_220nm` / `sin_400nm` | 读取 `sparam_compact_model` (`.sparam`) |

## 2. 安装 Python 执行器与 `lumapi`

在工作站克隆仓库（Python 3.11+）：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e workers/lumerical
# 若需使用本地开源 L1 SciPy 模式：
pip install scipy numpy
```

将 `LUMERICAL_PYTHON_PATH` 指向本机 Lumerical 安装目录下的 `api\python`（包含 `lumapi.py`）。`pylumerical` 仅提供连接接口，不含求解引擎或商业许可证。

## 3. 工程自省（只读，不修改原工程）

上传已有原生工程（`.fsp`/`.lms`/`.ldev`/`.icp`）前，可先在工作站运行只读 CLI 生成结构清单：

```powershell
photonpilot-cli introspect --source device.lms --output project_manifest.json
```

- CLI 不会将已分析工程切换为 layout、不会运行或覆盖原工程，并记录 `source_sha256`。
- 将原工程与同 SHA 的 `project_manifest.json` 上传至同一项目后，Pi 规划阶段可通过 `inspect_project_manifest` 读取受限的对象名称与类型清单（不暴露脚本或系统路径）。

## 4. 参数化构建 vs 自定义上传工程映射

- **参数化构建模式（`parameterized_builder`）**：适用于 5 大器件包家族的 16 个内置器件，直接调用仓库受审计的 `lumapi` 构建器（`soi_220nm` / `sin_400nm`），零 LLM 代码生成，无需手动编写映射文件。
- **自定义上传工程模式（`uploaded_asset` / `custom_project`）**：原生 Lumerical 模式**必须**配置操作者审核过的本地映射文件 `LUMERICAL_MAPPING_FILE`（声明 `approved_parameters`：对象路径、属性名、单位及端口/监视器映射），否则执行器在启动前明确拒绝，绝不执行上传脚本或 LLM 生成代码。

示例可参考 `workers/lumerical/config/mapping.example.json` 并复制到工作站本地路径（如 `E:\PPIC\PhotonPilot\mapping.json`）。

## 5. 启动 Worker 并声明引擎能力

通过 `WORKER_ENGINES`（逗号分隔）仅声明当前工作站具备许可证与已验证适配器的引擎，防止控制面派发不支持的任务：

```powershell
$env:CONTROL_PLANE_URL="http://127.0.0.1:8080"
$env:WORKER_TOKEN="与服务端一致的独立 Worker 凭证"
$env:WORKER_MODE="lumerical"
$env:WORKER_ID="lab-workstation-01"
$env:WORKER_ENGINES="fdtd,mode_fde,mode_eme,mode_varfdtd,heat,interconnect"
$env:LUMERICAL_PYTHON_PATH="C:\Program Files\Lumerical\v261\api\python"
$env:LUMERICAL_MAPPING_FILE="E:\PPIC\PhotonPilot\mapping.json"
$env:PHOTONPILOT_WORK_DIR="E:\PPIC\PhotonPilot\runs"
photonpilot-worker
```

工作台右上角“执行环境”与 Pi 面板会实时按 `worker.engines` 展示在线引擎能力。

## 6. 工作站验证清单（M6 门禁）

在扩大批量扫描前，请按以下顺序在真实授权工作站完成最小单点与单角点对照，并将结果记入 `docs/verification.md`：

1. **单引擎原生读写与基线对照**（依次覆盖 `mode_fde`, `mode_eme`, `mode_varfdtd`, `fdtd`, `heat`, `interconnect`）：
   - 核对 `setnamed` / `getnamed` 尺寸参数读回与 SI 单位换算（`nm`/`um` → `m`，`mW` → `W`）。
   - 将 API 提取的 `neff` / `ng` / 复数 `S` 矩阵 / 温度极值 / ONA 谐振参数与手工在 Lumerical GUI 导出的结果逐点比对。
2. **物理门禁与收敛检查**：
   - 验证 `auto_shutoff_level`、`passive_energy_passivity`（$\max \sum |S_{ij}|^2 \le 1.002$）、FDE `boundary_tail_fraction` 及 HEAT `750 K` 温度门禁能正确触发并保留原始数据供排错。
   - 对首个器件完成网格细化（如 `mesh_accuracy` +1）与 PML/热域边界收敛核验；在此之前结果维持 `needs_review`。
3. **跨引擎产物交接验证**：
   - **HEAT → MODE FDE**：下载 HEAT 产出的 `.mat`，核对坐标系、网格范围、单位与固定驱动功率元数据，确认下游 MODE FDE 校验 `X-Content-SHA256` 后正确读入温度场。
   - **FDTD/EME → INTERCONNECT**：下载 `.sparam`，核对 `wave_normalization: power_normalized`、`frequency_axis: Hz_ascending`、端口顺序、参考面及无波段外推拒绝机制。
4. **隔离、取消与许可证释放演练**：
   - 确认每个租约使用独立 `PHOTONPILOT_WORK_DIR/<lease>` 目录，留存 `job.json`、`solver.log`、`result.json` 与源 SHA，且系统/API/模型凭证不泄露给求解子进程。
   - 在运行中触发“取消实验”和租约超时，核实本地 Lumerical 子进程树完全退出且 FlexLM/Ansys 许可证席位及时释放，迟到结果被 Go 控制面拒绝。

## 官方参考

- [PyLumerical 文档](https://lumerical.docs.pyansys.com/version/stable/getting_started/index.html)
- [Lumerical Python API 参考](https://optics.ansys.com/hc/en-us/articles/38660003331859-Lumerical-Python-API-Reference)
- [Interop Server 远程 API](https://optics.ansys.com/hc/en-us/articles/15499581457811-Interop-Server-Remote-API)
