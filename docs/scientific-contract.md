# 科学口径与数据来源

## 首个模板

`mzi-width-sweep`：固定波段、TE0输入、两臂长度；每个名义宽度都包括上臂−error、0、+error三种工况，下臂保持对应名义宽度。

名义设计的驱动条件在各工艺角点保持一致。此模板没有每角点重新寻找最佳相位的步骤。

## 指标

本模板固定P3为目标输出，P4为泄漏输出。功率需要相对入射TE0功率归一化。

\[
ER(\lambda,c)=10\log_{10}(P_3(\lambda,c)/P_4(\lambda,c))
\]

\[
IL(\lambda,c)=-10\log_{10}(P_3(\lambda,c))
\]

`er_min_db`是名义工况的全采样波段最小ER；`il_max_db`是名义工况最大主输出插损。

\[
\Delta ER_{max}=\max_{\lambda,c\in\{-e,+e\}}|ER(\lambda,c)-ER(\lambda,0)|
\]

`passes`只表示这三个数满足用户配置的数值门槛。它不是物理收敛、制造容差签核或实验验证状态。不能用两条曲线各自的最小ER相减来计算配对变化。

## 解析演示

`demo.py`使用公开写在代码中的玩具干涉模型。相位敏感性函数、损耗和振幅失衡是为软件验证设定的，不来自用户的OCM60、PDK、论文或仿真数据。

所有演示结果必须保留：

```json
{"provenance":"analytic-demo","validation_status":"demo_only"}
```

演示用于检查状态机、预算、图表、指标计算和数据追踪，不用于决定真实器件宽度。

## 原生Lumerical桥

真实桥打开用户上传的FDTD工程，使用本地显式映射修改两臂宽度并读取输出数据集。它保留工程原有的材料、源、温度、驱动与其他设置；不能自动证明这些设置符合目标。

P3/P4功率在已有数据范围内线性采样到规范的波长网格，禁止外推。原生监视器网格与功率保存在执行器的 `native-spectra.json`。这类功率插值不能替代窄谱特征检查、复S参数模型或模式转换分析。

真实结果保留：

```json
{"provenance":"lumerical","validation_status":"needs_review"}
```

需要后续建立的独立门槛包括：材料与截面确认、模式追踪、端口参考面、网格/PML/仿真时长收敛、暗口分辨率、多模完整性、热边界和热光映射。

## 参考

- [FDTD convergence](https://optics.ansys.com/hc/en-us/articles/360034915833-Convergence-testing-process-for-FDTD-simulations)
- [EME convergence](https://optics.ansys.com/hc/en-us/articles/360037172994-Convergence-testing-process-for-EME-simulations)
- [Mode expansion and normalization](https://optics.ansys.com/hc/en-us/articles/360034902433-Using-and-understanding-Mode-Expansion-Monitors)
- [Thermal-to-optical workflow](https://optics.ansys.com/hc/en-us/articles/360042833673-Thermally-tuned-waveguide-FDE)

## v0.3 保真度和成本

L0 显式紧凑模型标记 compact-physics-l0 / demo_only。SOI 220 nm 启发的
色散模型、损耗、高阶模和热耦合均为公开近似，未对任何 PDK、FDTD 或
实测拟合。隐藏反向臂差是额外验证，不替代三角点定义。L0 每次成本 1，
L1 每次 10，L2 每次 100；显式计划由 Go 核验测点数量与授权成本。
L1 的 FDE / HEAT 是预检骨架，未跑的结果标记 not_run；可选几何依赖
缺失要报 dependency_missing。晋级必须满足全部适用门禁，解析模型
仅允许跳过不适用的求解器收敛遥测。不存在自动保真度降级。

### Open L1 scalar FDMS / EIM and TMM

Explicit demo execution with L1_fast_physics selects l1-fdms-tmm and retains
needs_review. A 220 nm symmetric Si/SiO2 slab TE dispersion root provides the
vertical effective index; the lateral scalar Dirichlet operator is solved
with SciPy eigsh. Material fractions per finite-difference cell preserve
sub-grid width variation. The squared eigenvector overlap with a centered
500 nm access guide is a straight-interface estimate, not bend-conversion
or vector-mode power. A fixed unequal output coupler and modal phase produce
the spectra. The steady Fourier heat equation uses harmonic interface
conductivity, fixed-temperature exterior boundaries, a 3 um source at 1 um
height, and 8 um nominal pitch. Reported P_pi uses bulk Si thermo-optic
coefficient and unity overlap, so is an illustration of this boundary model.
Numerical residual alone is not a validated chip or mesh-convergence claim.
B6 uses this open heat solve when dependencies are present and otherwise
marks dependency_missing. B5 remains a labeled proxy benchmark.
