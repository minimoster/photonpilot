# 给后续Codex的接手说明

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

网页已增加真正的待确认计划和持久实验谱系。`parent_run_id`只记录派生关系；继续迭代仍是用户发起的新计划，不等于模型已自动消费前次结果。不要删除审核状态来简化前端。

## 下一步任务（按顺序）

### P0：工作台浏览器验收

GitHub 已包含可运行源码和两张设计参考 PNG，图片完整性已核验，临时导入工作流和分片目录已从当前分支清除。可直接使用`docs/design/lab-workbench-reference-v2.png`做同视口视觉对照；图片发布不等于浏览器验收通过。上传记录见`docs/repository-delivery.md`。

云预览通道仍返回403，本次重构的实际视觉与浏览器交互未验收。先在可用浏览器中启动完整项目，对照`docs/design/lab-workbench-reference-v2.png`验证桌面/移动布局、深浅主题、键盘指令、审核编辑、派生与历史对比、曲线游标、抽屉拖动、资料上传及导出；不能把生成图当运行截图。

### P0：真实工作站基线

交付：在用户已有MZI `.fsp` 上完成一个宽度的三角点验证。

验收：native原始功率、逐角点工程和API指标与人工基线一致；记录软件/材料/映射版本；验证取消、超时和许可证释放；保持needs_review直到收敛检查落实。

### P1：把结果反馈给Pi

增加 `inspect_run` 与 `read_result_summary` 只读领域工具，以run_id读取Go批准的数据。使用Pi持久会话建立实验上下文，但将权威实验记录保留在Go。

验收：Agent能引用真实run和指标解释结果；对没有数据的判断标为假设；不能读取其他项目资产；token不会进入模型上下文。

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

> 先完整读取AGENTS.md和docs/codex-handoff.md。保持Pi为唯一Agent框架。当前要完成“结果反馈给Pi”这个任务：为Pi新增受约束的inspect_run和read_result_summary工具，通过Go授权接口读取真实实验结果。先列出需要修改的协议与文件，然后实现、补权限/缺失数据/超时测试，运行相关检查。不要修改演示标签，不要声称已经接入未经实机验证的Lumerical。

## 改动纪律

- 不覆盖用户工程与原始数据。
- 不把demo输出包装成真实测量。
- API协议变化时同步Go/TS/Python/前端/schema。
- 不使用任意shell作为Agent的默认通用工具。
- 只将可重复测试、带来源的结果写入经验记忆。
- 选定一个任务做完，再扩大范围。
