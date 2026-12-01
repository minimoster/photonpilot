# 工作台设计

当前视觉参考为`lab-workbench-reference-v2.png`，由ImageGen按实验室工作台方向生成。旧版`workbench-reference.png`保留作设计演进记录。两张都是界面概念，不是科学数据或真实运行截图。

GitHub 当前已发布完整可运行源码，两张参考 PNG 暂未上传；它们保留在之前交付的 `PhotonPilot_v0.2.0.zip` 中。前端运行不依赖这些图片，补齐前请使用原 ZIP 做视觉对照。上传状态见 [repository-delivery.md](../repository-delivery.md)。

## 视觉方向

- 深石墨默认主题、冷灰浅色可切换，青绿用于当前主操作。
- 44px统一工具栏、220px实验谱系、弹性主画布、340px Pi面板；侧栏可折叠，面板独立滚动。
- 光谱与实验数据作为视觉中心，候选抽屉、游标读数、历史Diff与Pi计划确认相互联动。
- 字体以系统无衬线中文和现代拉丁字体为主，细线图标统一。
- 曲线和运行状态必须来自API；参考图中的数值、文字瑕疵和示意在线状态不作为实现事实。

## 生成提示词摘要

Professional PhotonPilot photonics laboratory workbench, flat 16:10 desktop UI, Simplified Chinese, graphite dark background #0D0F12, panels #14171C, floating surfaces #1C2026, thin separators and tabular numbers. Compact toolbar, true experiment lineage, a large central spectrum and cursor with candidate drawer, unified Pi flow with editable contract and confirmation. One teal primary action, no marketing slogan, no dashboard card grid, no invented field heatmap or resource telemetry. Concept numbers are illustrative and source is explicitly ANALYTIC / DEMO.

应用界面使用React组件和API交互重建，不把整张图片当网页背景。生成稿没有独立照片、插画或产品素材；标准图标使用图标库，数据曲线由数据驱动绘制。视觉验收状态单独记录，不用生成稿代替运行截图。

实际视觉与交互验收见仓库根目录 `design-qa.md`。

参考图中的双行工具区在实现时按用户要求收敛为桌面统一顶栏；固定曲线、假日期、示意Worker和表格数值不会复制到产品。参数与阈值以API返回的Spec为准，诊断仅说明实际数值观察。细节见`../workbench-v2.md`。
