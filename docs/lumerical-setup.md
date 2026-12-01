# 在现有Lumerical工作站上接入

## 目标

先用一个已经手工跑通的 `.fsp` 工程完成一次可复查基线。该桥尚未在本次构建环境里调用真实Lumerical许可证；不要直接把离线测试当作工作站验证。

## 1. 安装Python执行器

在工作站克隆仓库。Python3.11+：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e workers/lumerical
```

若使用PyLumerical：

```powershell
pip install -e "workers/lumerical[lumerical]"
```

也可以将 `LUMERICAL_PYTHON_PATH` 指向本机安装器提供的 `lumapi.py` 目录。PyLumerical依赖实际Lumerical安装和许可证；pip包不包含求解引擎。

## 2. 准备原工程

- 两臂应具有唯一对象路径，且能明确映射宽度和长度属性。
- 入射源已经设置为目标TE0、目标端口与正确方向。
- 两个输出数据集必须是相对入射功率归一化的TE0功率；检查字段名、模式列与方向。
- 原工程的波段覆盖任务波段；先做人工基线和必要收敛检查。
- 本版本只改变映射的两臂宽度，保持已有驱动条件。

这不是任意 `.fsp` 的自动理解器。结构组内的脚本参数、弯曲波导宽度、不同监视器格式需要实现对应受测适配。

## 3. 写本地映射文件

复制 `workers/lumerical/config/mapping.example.json` 到工作站本地，例如 `E:\PPIC\PhotonPilot\mapping.json`，核对所有字段。示例对象路径和数据集名是占位映射，不能当成你工程的真实对象名称。

`mode_index`必须对应TE0；不能仅因它等于0就认为已经验证。材料、端口、模式与监视器归一化确认应记录在实验说明里。

## 4. 启动Worker

```powershell
$env:CONTROL_PLANE_URL="http://127.0.0.1:8080"
$env:WORKER_TOKEN="在本机设置与服务端相同的独立Worker凭证"
$env:WORKER_MODE="lumerical"
$env:WORKER_ID="lab-fdtd-worker"
$env:LUMERICAL_MAPPING_FILE="E:\PPIC\PhotonPilot\mapping.json"
$env:PHOTONPILOT_WORK_DIR="E:\PPIC\PhotonPilot\runs"
photonpilot-worker
```

通过界面上传 `.fsp`，选择它作为任务来源，并选择真实Lumerical执行。Worker凭活动租约下载这一个文件，没有整个项目文件库的读取权限。

## 5. 第一轮只做最小验证

先选择一个名义宽度和完整三个角点。比较：

1. 直接在Lumerical里运行的原始结果。
2. 执行器保存的逐角点工程。
3. 原生输出光谱。
4. API报告中的重新采样功率和ER/IL。

确认参数修改读回、输出方向、模式列、功率单位都一致，再扩大扫描范围。此流程通过后再接自动优化与热光模型。

## 文件与停止

每个lease有独立工作目录，保留 `job.json`、`solver.log`、`result.json`、source SHA、逐角点工程、映射快照和原生光谱。操作系统凭证、模型密钥和worker token不传递给求解子进程。

父Worker心跳检查取消与预算，停止本次任务的进程组。不同Lumerical版本可能具有不同进程树，需在真实工作站测试求解引擎停止及许可证释放；后端不会接受取消后的迟到结果。

## 官方文档

- [PyLumerical安装](https://lumerical.docs.pyansys.com/version/stable/getting_started/index.html)
- [Lumerical Python API](https://optics.ansys.com/hc/en-us/articles/38660003331859-Lumerical-Python-API-Reference)
- [Interop Server](https://optics.ansys.com/hc/en-us/articles/15499581457811-Interop-Server-Remote-API)
