# FEAT-131：inspection_summary 增加圆角/倒角半径清单，支撑逐半径对照

类型：功能

优先级：P2

状态：开发中

目标版本：0.62.2（候选）

来源与关联：`2026-12-09-CREO-0.62.1-已有零件放样不可用与边选择歧义即失败.md` P2-b 建议；关联 P2-c（P01 体积差 21.4% 复核将用该清单辅助归因）。

分类依据：反馈明确要求，方案已确认，填「开发中」。

## 问题或目标

现状：`creo_get_job` 的 `inspection_summary` 只有 `merged_counts.cylindrical_face_groups` 计数，无「模型里有哪些圆角/倒角、各多大」的清单。TXT 级验收（如 R45.72×4 / R19.05×4 / R10.16×8）只能人工对表；漏建圆角（P2-b 的 0.313 mm 包络偏差）无法在工具层发现。

目标：`inspection_summary` 新增 `round_chamfer_inventory`：按特征列出 kind（round/chamfer）、feature_id、label、size_mm（圆角半径 / 倒角尺寸）、reference 计数；支持聚合视图（按半径分组计数）。缺其他证据时不自动判定建模正确，仅提供对照数据。

## 范围

- `native/generic_inspection.cpp`：遍历特征树识别 round/chamfer 特征并提取尺寸参数。
- `model_queries.py inspection_summary` 组装与 compact 通道透出。
- 不含：干涉检查、TXT 自动比对。

## 验收标准

| 环境 / 用例 | 命令或操作 | 可判断的预期结果 |
| --- | --- | --- |
| Windows / Python | `tools/dev_check.py` 与针对性单测 | inventory 组装/聚合与空模型行为通过 |
| 本机 Creo 10 | 对含 R5.08、R12.7、倒角 2.54×45° 的既有模型跑 inspect | 清单逐特征列出半径/尺寸与数量，数值与建模输入一致 |

## 实现与证据

待实现后回填。
