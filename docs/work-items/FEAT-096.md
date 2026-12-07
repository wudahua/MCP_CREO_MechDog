# FEAT-096：近邻查询的距离来源披露与曲线边精确距离

类型：功能

优先级：P1

状态：已有修复但待验收

目标版本：0.54.0（第二轮已交付）；剩余未排期

分类：**已有修复但待验收**。0.52.0 交付 `near` 回执的距离来源、最近点与计距/跳过计数（`31f4b1d2`）；精确曲线距离仍待接入 Toolkit 单通道。 发布记录

来源与关联：本轮报告（`inspect_model(near=…)` 对有限直线段/圆弧计距，缺这两类几何数据的边被跳过；曲面距离算到包围盒，查询点落在盒内返回 0，故“四张面距离都是 0”无法证明四张面都经过该点，30.2 mm 不足以证明无更近交线）。关联 [FEAT-076](FEAT-076.md)、[FEAT-085](FEAT-085.md)。

## 问题或目标

`_record_distance`（[model_queries.py](../../src/creo_mechdog/model_queries.py)）对边只计算有限直线段（`start`/`end`）或圆弧（`arc`）距离，缺这两类几何数据的边（长样条等）被跳过；曲面的距离算到包围盒，查询点落在盒内即返回 0。调用方无法区分“真实距离为 0”与“未计距 / 粗筛值”。

## 范围

- `near` 查询回执补充：可计距边数、跳过边数、每条最近候选的 `distance_source`（`segment` / `arc` / `curve` / `surface_bbox`）与最近点坐标。
- 曲面距离明确标为粗筛值（`surface_bbox`），不当作精确面距。
- 保留现有只读快照查询路径；精确曲线（样条）距离若需 Toolkit 测量，显式走原有单通道，不隐式建立连接。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与 `tests/unit/test_*.py` 回归 | 无新增问题；新增距离来源/跳过计数契约回归通过 |
| 本机 Creo 10 / 匹配 SDK | 直线、半圆弧、长样条、裁剪曲面夹具 | 已知点落在长曲线上能找到该边，最近点坐标与独立参考相符；几何数据缺失时回执显示排序覆盖了多少条边 |

## 实现与证据

- 2026-11-29（Python 披露，未提交）：`src/creo_mechdog/model_queries.py` 的 `_record_distance` 改为返回距离、`distance_source`（`segment` / `arc` / `surface_bbox` / `surface_origin`）与最近点；`inspect_page` 的 `near` 回执补 `near_filter.skipped_total` / `measured_total`，每条候选附 `distance_source` 与 `nearest_point`，曲面距离经 `surface_bbox` 标为粗筛值。
- 单元测试：`tests/unit/test_feedback0360_fixes.py::Feat076EdgeSelectorAndNearQueryTests` 新增 2 例（距离来源/最近点/跳过计数、曲面粗筛标注），专项 14/14 通过；Ruff check/format 通过。
- 未实现：精确曲线（样条）距离需 Toolkit 测量，仍待接入原有单通道；本机 Creo 10 实机与 Creo 9/12.4、WorkBuddy 黑盒未验。


## 2026-12-01：未计距边 ID

0.52.0 外部复验在 664 条边中跳过 276 条，查询不能给出这些边的距离。边查询现按快照顺序列出最多 512 条有整数 ID 的未计距记录，并以 `skipped_edge_ids_truncated` 标记还有 ID。读旧快照也可使用新字段。有限样条曲线距离和 R177.8 交线圆角的后续验收见 [BUG-205 修复计划](BUG-205.md)。

曲线距离候选：本机 Creo 10 SDK 的 `ProEdge.h` 声明 `ProEdgeParamEval` 对给定点返回边的归一化参数，文档也提示该 API 主要用于落在边上或极靠近边的点。实机先用 `ProEdgeXyzdataEval` 回读位置，对照远离边、端点和带多个局部极值的样条，并核对英寸模型的坐标转换。若内核投影不足以保证近邻顺序，再验证折线粗筛加局部精化及其误差报告。


## 本机实现范围

先让保存快照覆盖有限样条边。原生检查沿已知模型单位的非直线、非圆弧实体边采样，并保存原生单位坐标折线。Python 复用快照和线段投影换算为毫米近似最近点，明确输出 `curve_polyline`；精确内核测量和原模型四条交线验收继续单列。预置采样开销和快照体积上限，采样失败不跨缺失区间连线。验收使用可独立求值的样条实体，确认旧执行器会跳过目标边，再检查新执行器排序、离边距离、端点和文件保存重载。


### Creo 10 实机结果

Windows / Creo 10.0.0.0 / release 42。基线提交 `3175b996`，工作树 `dirty=true`，本次执行器源码 `366647e812fc19acc4525c75022ecfc5a4900abd558bae581c438d50574b7966`，二进制 SHA256 `4f125704a64b02a17b3dc3bdf9e273815bc9133da6da1a7b3467cae5ad162d6b`。

- 同一控制点的闭合三次 Bézier 截面沿 Z 拉伸 3 mm，体积实测 300.0001 mm³。旧执行器 job `ee4e75d2…` 跳过两条曲线边，落在曲线上的查询点误报最近直边约 3.06 mm。
- 新执行器 job `0827f8ed…` 保存重载通过。以独立公式计算的近点为基准，边 61 排第一，贴边与离边 2 mm 的查询分别返回 0.001533 mm 与 2.000001 mm，12/12 条边参与计距。端点外查询也命中有限曲线端点。报告 `build/feat096_curve_near_repaired_0827f8ed.json`。
- 用刷新作业 `01de5eeb…` 给旧快照补采，保存文件字节、SHA256 和 revision 1 均保持原值，随后边 61 可查。离线另验英寸换算及坏点整边跳过。
- 原生 API 读取给定归一化参数处的模型坐标。当前每边 65 点，每快照最多尝试 1024 条非解析边，并在读取时将折线与解析边统一换算为毫米。查询不连接 Toolkit。原始 R177.8 交线、真实英寸模型与精确内核最近点未验。[PTC Toolkit 说明](https://support.ptc.com/help/creo_toolkit/protoolkit_pma/r11.0/usascii/creo_toolkit/api/dita/1206.html)
- 命令：`bridge.py build`；`tools/guarded_live_run.py --guard-root D:/my/MCP_CREO_MechDog --run ".venv/Scripts/python.exe tools/live_tests/test_feat096_curve_near.py --confirm-session-usable --refresh-model-id 3ee71e91c2004bc588f614091b8f6955"`。基线使用相同驱动的 `--baseline`。

### 最终统一检查

Windows / Python 3.12.10，基线 `3175b996a90fbe7e85b4c3f136ee7d87844072a5`，`dirty=true`，最终受测源码 SHA256 `53ec4c345dbceccee236166380c77c5ab090d60d936faafe22f7fffa7c435c75`。运行 `tools/dev_check.py --work-item FEAT-096`，三项离线集成通过，单测执行 4753 项、跳过 7 项、无失败或错误。台账与链接检查、`git diff --check` 通过。统一检查记录在 `build/development_check.json`，原生实机证据见上文及相关工作卡。

## 2026-12-01：精确边最近点只读作业 `edge_nearest`

快照 `near` 查询继续保持只读折线，不隐式连接 Creo；新增显式单通道只读作业 `edge_nearest`（公开工具 `creo_measure_edge_nearest`，Python 入口 `generic_bridge.measure_edge_nearest`），用 `ProEdgeXyzdataEval` 采样定位全部局部极小，黄金分割精化并做 Newton 抛光，同时给出 `ProEdgeParamEval` 内核结果作对照；回执每边含 `distance_mm`、`nearest_point_mm`、`parameter`、`method`、`polyline_distance_mm`、`polyline_overestimate_mm`（带符号）、`local_minima[]`、`endpoints[]` 与 `kernel_param_eval{parameter, raw_parameter, distance_mm, point_mm, code}`。可选 `edges` 限定边、`limit`、`samples`（8–512）、`local_minima_limit`、`max_distance_mm`；`edges`/`limit`/`samples`/`local_minima_limit`/`max_distance_mm`/`point` 在 pydantic 强转前拒绝字符串与布尔。新增 `native/edge_nearest.cpp`，`generic.cpp` 分发并列入不需重生成的 kind；`INSPECTION_ONLY_OPERATIONS`、`REGISTERED_OPERATIONS`、`capabilities.families()["edge_nearest"]` 同步；公开工具数 115→116。新增单测 `tests/unit/test_edge_nearest_contract.py` 10 项；受影响 9 个单测文件共 128 项通过；Ruff 通过。

实机（Windows / Creo 10.0.0.0 / release 42，基线 `3175b996`、`dirty=true`、源码指纹 `7789ae8b51b11420`、worker SHA256 `a6529a0f0de3857c`）：`tools/live_tests/test_feat096_edge_nearest.py --confirm-session-usable` 全部通过。夹具为拱形三次 Bézier（控制点 `[10,20],[30,100],[50,100],[70,20]`，顶点 (40,80)）+ 60×10 矩形，对称拉伸 20（z∈[-10,10]），体积 59999.99 mm³，`saved_file_reloaded_and_verified=true`，12 条边全部计距，两条样条边被识别（`edge_type` 12/19）。报告 `build/feat096_edge_nearest_6b64d0c5.json`：

- 端点：查询 (80,20,10) → 样条端点 (70,20,10)，距离 10.000000000；`ProEdgeParamEval` 对端点外点返回越界参数 -0.009756，回执报夹取后的 `parameter` 并保留 `raw_parameter`。
- 弯曲处（采样点之间）：(40.5,110,10) → 30.003264263，`newton_polish`；黄金分割与内核参数一致到 2e-9，折线高估 0.000902 mm。
- 同边双候选：(41,60,10) → 两个局部极小 14.733219（t=0.2685）与 16.487424（t=0.7218）；折线在凹侧**低估** 0.004946 mm，只读快照查询同样偏低 0.004946 mm。
- 跨边平局：(40,95,0) → 上下两条样条边均 18.027756377（√325）。
- 直线自检：(40,5,0) → 11.180339887（√125），折线误差 0。
- 与独立 Bézier oracle 的距离差 ≤7e-5 mm、近点差 ≤0.008 mm，来自 Creo 草图样条与控制多边形 Bézier 的约 1e-4 mm 几何差，非算法误差。

未验：原始 R177.8 四条交线与圆角（缺原始模型）、英寸实机、Creo 9。

### 第二轮最终统一检查

Windows / Python 3.12.10，基线 `3175b996a90fbe7e85b4c3f136ee7d87844072a5`，`dirty=true`，`dev_check` 受测源码 SHA256 `43c9058cca17433f271e1efd2dafed9ad14e28ae76e1acfe4076065cbd3dd4cf`，单测源码指纹 `6161286fd52694cd`（git 跟踪源码 736 文件）。`tools/dev_check.py --work-item FEAT-096`：Ruff 0 发现、0 个未格式化文件（79 个 C++ / 647 个 Python）；3 项离线集成通过；全量单测运行 4788 项、跳过 6 项（均为环境原因：符号链接权限、MSVC 独立辅助程序、归档 job 缺失）、无失败或错误。`tools/check_backlog_counts.py`（304 = BUG 157 / FEAT 101 / DEV 46，分类一致）、`tools/check_doc_links.py`、`git diff --check` 通过。提交前对 7 个改动文件运行 ruff format / clang-format（仅空白与换行，`edge_nearest.cpp` 逐行核对无 token 变化），随后 `bridge.py build` 重建执行器，SHA256 仍为 `a6529a0f0de3857c…`（与上文实机所用二进制逐字节一致），因此实机证据对应最终二进制；实机所用源码指纹 `7789ae8b51b11420` 为格式化前的指纹。记录 `build/development_check.json`、`build/unit_test_report.json`。
