# PhotonPilot Lab Web

React 19、TypeScript 与 Vite 实现的中文光子实验工作台。Agent 核心为 Pi；`demo` 是无需模型密钥的离线模板模式，不是第二套 Agent 框架。

## 本地开发

在仓库根目录安装工作区依赖后：

```bash
npm run dev --workspace @photonpilot/web
npm run typecheck --workspace @photonpilot/web
npm run test --workspace @photonpilot/web
npm run build --workspace @photonpilot/web
```

Vite 默认监听 `127.0.0.1:5173`，支持 `PORT` 环境变量。`/api` 代理到 `CONTROL_PLANE_URL`，默认为 `http://127.0.0.1:8080`。Host 白名单在 Vite 默认允许的 localhost/IP 之外只增加 `terminal.local`。完整开发环境使用根目录启动脚本；开放到其他地址前，应配置控制面的访问令牌。

## 工作台行为

- 桌面为 44 px 统一工具栏、220 px 实验谱系、弹性中央画布、340 px 可折叠 Pi 面板及 24 px 状态栏。整个窗口固定 `100dvh`，各面板独立滚动。
- Lab Dark 与 Light 主题可以切换并保存在浏览器。较窄视口将 Pi 与谱系改为抽屉，将四视图移到横向工具栏。
- 新建计划始终请求 `require_review: true`。状态为 `awaiting_review` 时可修改波段、臂宽、长度、容差、采样与性能目标；确认后才通过批准接口进入队列。
- 审核提交完整 Spec，工况数始终重新计算为 `widths_um.length × 3`，仍受原运行预算限制。执行环境、来源和固定模式不在审核时更换；最终校验由控制面完成。重复或过期批准返回 409 时重新读取运行。
- 派生实验携带 `parent_run_id`，并继承父实验的规划模式、执行环境、关联资料和预算。父 Spec 会附在目标中作为规划上下文，生成的新计划仍须核对。
- 谱系显示真实父子关联。Cmd / Ctrl 点击另一实验可设置对比基线，也可通过“比较实验”按钮选择。光谱与候选表共享宽度选择，Diff 使用两次运行实际返回的规范与结果。
- Cmd / Ctrl + K 打开指令栏，支持方向键、Enter 和 Escape。关闭模态框会恢复先前焦点。
- 项目创建、资料上传 / 下载、报告 JSON 导出、事件流、执行器与 Pi 状态、会话令牌设置均使用实际 API。

折叠 Pi 不会清空当前输入或计划修改。等待审核不计入“本项目运行”数量，也不会显示为正在执行求解。

## 数据边界

`analytic-demo` 结果始终显示演示标识。界面没有内置性能曲线、假历史实验、伪造的场图或资源占用；曲线与指标均来自运行记录。缺少场、网格或真实几何数据时明确显示缺失，不使用装饰图假装仿真产物。

对比模块检查来源、驱动、模式、采样及参数约束，并按实际波长配对。数值门槛判定与物理 / 数值验证分别记录。测试覆盖光谱配对、完整性和不可比数据处理。

## 主要文件

- `src/App.tsx`：工作台状态、工具栏、项目 / 运行轮询与 API 动作。
- `src/api.ts`：认证请求、文件下载与 SSE 拆帧。
- `src/types.ts`：与 Go API 对齐的领域类型。
- `src/hooks/useRunEvents.ts`：可重连的选中运行事件订阅。
- `src/components/ExperimentTree.tsx`：实验谱系、项目切换与资料入口。
- `src/components/PiPanel.tsx`：目标输入、继承上下文、状态与执行事件。
- `src/components/SpecReview.tsx`：参数编辑、真实变更展示与确认前检查。
- `src/components/ExperimentCanvas.tsx`：结构、光谱、场与参数矩阵四个视图，以及联动数据抽屉。
- `src/lab-data.ts`：数据完整性、实际波长配对与对比计算。
- `src/components/CommandPalette.tsx`：可搜索、可键盘操作的指令入口。
- `src/components/TaskDock.tsx`：真实待处理实验状态、已知工况数和总历时；可从历史实验定位回当前任务。
- `src/components/Dialogs.tsx`：项目、资料、环境、比较、连接设置与指南。
- `src/styles.css`：全局主题 token、面板布局、响应式与无动画偏好。
- `src/components/ExperimentCanvas.css`：中央画布独立样式。

API 令牌只存放在 `sessionStorage`，通过请求头发送，不拼接到事件流 URL。模型密钥和 Worker 令牌由各自服务端管理。
