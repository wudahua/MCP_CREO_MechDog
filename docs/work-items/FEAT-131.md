# FEAT-131：inspection_summary 增加圆角/倒角半径清单，支撑逐半径对照

分类：**已有修复但待验收**（0.62.2）。P2。

类型：功能

优先级：P2

状态：已有修复但待验收

目标版本：0.62.2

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

实现：`model_queries.py` 新增 `round_chamfer_inventory`——从 inspection payload 逐特征提取 round/chamfer 的尺寸维（type 3=radius / 9=linear / 21=angle）与状态、owned geometry 计数，按 (kind, size, angle) 聚合计数；倒角双边（同一 set 两个角度维同值）时角度入聚合键，异值置 null；挂载于 `inspection_summary()`。存量 payload 已逐特征携带 dimensions，原生无需改动（与范围声明的差异：识别与提取在 Python 侧完成）。变更：提交 `e2b128d1` + `1630bf5d`（双边倒角角度聚合修正，单测 `test_inventory_sizes_mm_and_aggregates` / `test_inventory_chamfer_multi_set_angle_aggregated` / `test_inventory_assembly_and_missing_features` / `test_inventory_unknown_unit_scale_keeps_model_units`）。

验收：

- Windows / Python：上述单测通过；全量 `tools/test_unit.py` 5,222 项通过（`1630bf5d` 树）。
- 本机 Creo 10（live 脚本步骤 8）：compact `creo_inspect_model` 响应 `inspection.round_chamfer_inventory` 列出 4 特征（3 round + 1 chamfer 全 active），聚合 `chamfer 2.54×45°×1 / round 2.0×1 / round 3.0×2`，与建模输入一致；存量模型 sidecar（`jobs/00066f02…/inspection-verified-729ac77a5be18fea.json`）同口径复核。
- 读取口径：摘要位于 inspect 响应 `inspection` 键（`model_summary()` → `result["inspection"]`）；序列化超 32KiB 的 `detail="full"` 走分页路径、无 `inspection_summary` 键，需用 compact 读取。
- 未测范围：Creo 9/12.4 未验；TXT 自动比对不在范围（见范围声明）；WorkBuddy 黑盒未做。
