---
name: creo-mechdog-dev
description: 为 MCP_CREO_MechDog 项目开发、修复或评估 CrossCAD 数据交换、任务回执、离线验证与 Creo TOOLKIT Pro* API 与建模操作，核对官方 SDK 依据并接入现有实现。不用于纯黑盒验收、一般建模调用（只调用 MCP 建模时用 creo-modeling）或无关项目开发。
---

# Creo MCP 开发

先按用户目标分流，用户指定的只读、离线、禁止建模等限制优先。

- 纯黑盒测试或只写通用测试提示词时，仅依据公开契约与用户给定资料，不自动检查工程或启动服务。DEV-140 已取消强制 WorkBuddy 抽检。
- 项目评估、查证或根据实现编写修复任务时可只读核对源码、差异和历史证据，不改台账、不启动服务。
- 开发时依照下文登记与测试。跨端任务遵守[交换规范](../../../docs/interop/MECHDOG_EXCHANGE_PROFILE.md)，双仓独立进程，仅交换获准的数据，不跨仓导入代码或复制 SDK。分别记录候选版本、原文件和 payload 摘要、转换损失、作业、目标模型及修订。接受后只查原作业，busy 立即返回，未知结果先对账，禁止自动重投。保存重开、几何、可编辑约束、装配配合逐项取证，离线或单端通过不能证明双端实测。

此 skill 面向 Git 检出的本项目。先读仓库 [AGENTS](../../../AGENTS.md)、[开发入口](../../../docs/DEVELOPMENT.md)，从唯一台账定位已有条目；开发新增工作先登记。规则以仓库当前文件和用户当次指令为准，不以历史验收代替当前状态。

默认维护者有软件工程经验但不熟悉机械/Creo。说明方案、进度和交付时，先按 [白话改动说明](../../../docs/development/CREO_CHANGE_EXPLANATION.md) 讲用户目标、前后行为、修改因果、独立验收依据和未证明范围，首次解释必要术语，再给源码/API/日志追溯；篇幅随任务缩放。区分软件契约、CAD 实测和机械工程判断，不用测试数量或 AI 自评替代可核对证据。

技术核验由开发 AI 承担：能从源码、SDK、参照数据和原生测量查证的内容自行核对，不让维护者代建参照特征、确认树节点/引用或判定几何是否正确。涉及手写/修改元素树时，按指南第 5 节的“开发 AI 自行完成参照取样与重建验证”执行闭环；在授权范围内连续完成并汇报。权限不足或证据缺失如实标未验证，只询问必要授权、目标或无法自动确定的设计输入，不把技术验证转交用户。

按任务读取[中文 TOOLKIT 指南](../../../docs/development/CREO_TOOLKIT_GUIDE.md)：

- **查 API 或评估可行性**：读第 2–3 节。本机目标版本头文件 → 对应官方说明 → 官方示例 → 仓库实现。用 `rg` 和现有 `tools/sdk_decl.py` 定位；声明助手不提供所有权、错误码或元素树的完整依据。区分 C TOOLKIT 与 Object TOOLKIT C++。
- **对象、遍历、装配引用或字符串**：按需读 [API 使用模式](../../../docs/development/CREO_TOOLKIT_API_PATTERNS.md)，核对模型所有者/类型/ID、回调结束语义、组件路径、返回类型和缓冲区约定。按实际声明区分正式 API、示例辅助代码与项目助手，不按前缀或记忆套用。
- **新增或修复操作**：读第 4 节，核对输入/能力登记、桥接保护、原生分派和包含、结果投影及测试接线；只修改实际涉及的层。
- **曲面、元素树或跨 SDK 兼容**：读第 5 节，先找参照与独立验收目标，核对原始树/取值，再做单变量对照、引用重绑和重建验收；使用常量符号与实际依赖门控。没有完整文档时查证缺口，不猜值，不要求维护者确认技术正确性。曲面节点开发或 CrossCAD 曲面互转另读 [曲面开发与跨端互操作备忘](../../../docs/development/SURFACE_INTEROP_PLAYBOOK.md)（v2.0：PR #110 护栏、Creo P0/P1/P2 清单、A/B 两级验收与三档路线、精选 `S01/S02/S03/S06` + `S12`）。
- **自动建模、改型或原生交付能力的验收**：按需读 [设计意图与验收](../../../docs/development/CREO_MODELING_ACCEPTANCE.md)，把目标映射到实际几何、坐标、装配依赖和保存后证据；区分执行与提交效果、预览与工程结论。沿用当前 C TOOLKIT 通道和实机验收方法，不直接运行外部案例的后端、会话或教材下载流程。
- **验证与交付**：读第 6 节。分别说明官方依据、当前实现、本次离线检查和历史/本次实测；头文件存在与编译成功均不代表运行或几何成功。
- **性能与缓存单测确定性（BUG-311）**：性能/缓存类离线单测不得默认写死依赖宿主存储/杀软的墙钟耗时倍数门槛（如 `< 0.5x`，普通 Windows 环境下 `os.stat` 元数据开销即可导致确定性失败）；默认必须断言确定性机制指标（命中零读盘、索引解析次数 1→0、输出等价），墙钟基准门槛仅通过显式环境变量开启（`CREO_MCP_ENFORCE_PERF_BENCH=1`，并尊重 `CREO_MCP_SKIP_PERF_BENCH=1`），关键套件纳入 `tools/package.py` 的 `CLEAN_TREE_SMOKE_MODULES` 解压冒烟。

## 曲面增量开发与 Fail-Closed 约束（FEAT-271）

- **动手前查重（单一事实源）**：新增或修改曲面能力前，先核对 [FEAT-271](../../../docs/work-items/FEAT-271_INDUSTRIAL_SURFACE.md)、[能力地图](../../../docs/CAPABILITY_MATRIX.md) 与 `src/creo_mechdog/capabilities.py`（不依赖静态 commit 列表）。严格区分公开 MCP 工具（如 `creo_curve_from_points`、`creo_inspect_surface_quality`、`creo_surface_loft`、`creo_surface_round`）、计划 `op`（如 `composite_curve`、`surface_extend`）、参数（如 `boundary_conditions[].stretch`）与几何引用原语（`geometry_selector`/`semantic_ref`），直接复用或扩展已有入口，不新建同义接口。
- **Fail-Closed 红线与错误码语义**：Loft `normal`/`curvature`（G2）、独立 `quilt_offset`、原生 VSS、非平面 Fill 在探针与独立几何测量证实之前必须保持显式拒绝；不得用 `surface_offset` 偏置壁、柔性建模偏置或 Loft 配方冒充对应原生能力，也不得静默降级为近似几何。对返回 `ProError` 的调用逐项检查并保留原始枚举/错误码、API 名、阶段与 `ProErrorlist`，按官方语义区分预期哨兵码（如 `PRO_TK_CONTINUE`、`PRO_TK_E_NOT_FOUND`）与真实错误（见 [API 使用模式](../../../docs/development/CREO_TOOLKIT_API_PATTERNS.md) 第 3、7 节）；真实错误立即终止并回滚写操作，只读测量缺数据时保持 `excluded`/`incomplete`/`unknown`/`null`，不得伪造 `0` 或 `pass`。
- **无人工 GUI 依赖的元素树推进顺序**：不要求维护者在 Creo UI 手工准备或检查 `.prt` 种子。遇到未知元素树按「本机 `$sdkRoot\includes\*.h` + `online_help\creo_toolkit\` + `protk_appls\` → 参照树 XML 导出与单变量对照（`read_reference_tree.py` / `ProFeatureElemtreeExtract`） → 最小 `ProErrorlist` 探针」推进，同一假设失败 2 次立即换路线。优先纯 Element Tree；确需 Seed/UDF 时由开发 AI 自行取样、记录指纹并完成引用重绑与重建闭环。绕开缺失算子的替代建模策略归 `creo-modeling` 配方，不得包装为目标原生算子交付。
- **独立算子验收与 PS5 基准**：每个曲面增量须先通过独立解析几何（平面/圆柱/球面/鞍面/相切接缝等）、保存重载与失败回滚验收，不用单次综合建模替代算子级验证。涉及复杂曲面综合 Benchmark 时，统一以 [PS5 Benchmark 参考](../../../examples/ps5_dualsense/README.md) 与 [reference_geometry.json](../../../examples/ps5_dualsense/reference_geometry.json) 为唯一事实源（右半模 `X >= 0`、局部最小凹曲率半径三级风险门槛、握把局部坐标架），不在 skill 中复制副本。
- **CrossCAD 曲面互操作守则（v2.0 / PR #110）**：导出 `thicken.side` 必显式（禁止省略时静默取 `both`），`surface_offset` 统一用布尔 `reversed`（禁用 `reverse`）；未标定 G1/G2 连续性在 L2 显式报 `GAP_EXT_PRECONDITION_FAILED`；开放片体输出 `output_kind="open_sheet"` 与实测 `open_sheet_metrics`（禁用对称推算或填 `0` 替代缺测）；缝合须真实透传 `knit_tolerance`，严禁静默放大容差；沿用既有五目录与 A/B 两级验收（A 级解析/功能面，B 级无头 FreeCAD/OCCT 中立裁判），不新建重型 COM 采样或平行 `surface_trials/` 目录。

仅查资料时不启动服务、不编译或连接 Creo。本机原生构建、建模和异常恢复按 [AGENTS 的常设授权](../../../AGENTS.md#配置许可与本机实机常设授权)执行。常量生成物、SDK 及官方整册资料留在本机，不复制进源码或附件。

自动匹配由宿主决定；显式使用可写 `$creo-mechdog-dev`。
