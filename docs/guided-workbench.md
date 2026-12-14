# 从实验问题到可复核的光谱

## 实施前的取舍

现有主线有工作区、单态 MZI 计算与审批。父实验分支在此基础上保存了 Pi 读取的快照。本轮基于这两个提交，保留已有实验、审批和终态隔离。优先解决两个具体问题：首次打开不知道先点哪里；有了两态输出数据，旧的 P3/P4 公式不能回答同一端口的开关消光比。

| 查看的实现 | 采用的做法 | 不引入的东西 |
|---|---|---|
| [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking/) | 每次实验有独立身份，条件、观测、产物可分别核查；结果页优先画布和候选表 | 不部署第二个实验库 |
| [WAI-ARIA Tabs](https://www.w3.org/WAI/ARIA/apg/patterns/tabs/) | 保留快捷键、焦点样式和方向键切换；无数据时先给能走通的操作 | 不把“没有场图”做成主菜单 |
| [ResearchPilot 恢复回归](https://github.com/minimoster/ResearchPilot/blob/cb317ed5414bf69e032b3d5f9288010a01092efb/scholar-agent/backend/internal/api/recovery_flow_test.go) | 已归档的输入保持不变，过时响应不得覆盖新选择；对失败工作给出明确的下一步 | 不自动重启可能仍占许可证的任务 |
| [Pi 领域工具示例](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/sdk/05-tools.ts) | 规划仍通过受约束的工具读取直接父实验摘要、提出规范，用户确认后 Go 才能排队 | 不给模型文件执行权，不新增 Agent 框架 |
| [photonics-layout-cookbook](https://github.com/q3430468220-tech/photonics-layout-cookbook/blob/5eb090080567036e21d8eac6a923b86d4b39f5e7/lumerical_simulations/solvers.py) | 分开处理器件几何、求解器输入和归一化结果，明确单位及来源 | 不把教学工艺当成真实 PDK，不复制仿真数据 |
| [Go encoding/csv](https://pkg.go.dev/encoding/csv) | 对表头、字段数、行号、样本唯一性逐项校验，给出可操作的错误 | 不执行 CSV 内容、不向模型发送原始光谱 |

## 分步实施和验收

1. **先让流程可发现。** 保留 React、TypeScript、Vite、原生 SVG 与 lucide-react。默认浅色，左侧定位项目和历史，中央按当前任务切换。首次进入可以生成示例计划或自定义；审核页按参数核对，提交前无求解；结果页默认显示数据而非空面板。保留深色、快捷键和窄屏路径。
2. **再接入已导出的线性功率。** 沿用 Go 单进程控制面和已有项目资料存储。增加独立的只读数值复核，不给历史 Run 增补虚构的第二个状态。复核绑定原始 CSV 的 SHA-256、器件、模型、采样数、目标端口和驱动。MMI 看总输出插损与分光不均衡；MZI 分列中心同口 ER 和两态全带目标/泄漏比。缺点不补值，不混模型。
3. **保留权责和证据。** 计算任务仍由 Python Worker 执行，Pi 不绕过 Go 审批。导入文件不启动求解、不创建租约，示例必须标记 analytic-demo / demo_only，外部功率标记 external / needs_review。检查导出内容与 UI 是否同源。
4. **从用户入口验收。** 前端类型与组件、Go 数值/接口、Python、Pi 模拟模型、跨服务 smoke；在桌面和窄屏真浏览器走完新建、修改、确认、结果、派生、导入和错误恢复。未在许可工作站跑的项目另列。

不以界面改造替代物理验证。后续优先用操作者提供的工作站导出逐点比对原始端口功率、归一化和相同模型身份，再决定是否扩展到原生多状态求解。
