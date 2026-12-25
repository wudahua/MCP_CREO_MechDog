# 发布记录：MCP_CREO_MechDog 0.112.3

- **版本**：`0.112.3`（PATCH）
- 上一版本：0.112.2（Tag `v0.112.2`，Commit `bb266449d856a912c9dc77b8a47be1b7ab8e1ad0`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.3
- **远端核对状态**：已验证（Release `496983250`，创建于 `2026-12-25T05:45:40Z` / 发布于 `2026-12-25T05:46:48Z`，附注标签 `v0.112.3` → 对象 `ef5c58b51e65d2c25aa38cea23ffc327e8726d5d` → 目标提交 `aad695cc63aad51d682ed7aaadfc734adf2ec64e`；远端核对明细见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python 变更，无 C++ 原生变更，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.112.3-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.112.3-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.112.3-seed-library.zip` | 12 枚内置混合种子库（SHA256 `06b885fa42eb2cde76806f996151bb52fb30ff3d9840c7c9b2cffbf44dbb2efe`） |
| `MCP_CREO_MechDog-0.112.3-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-353 | BUG | 已关闭 | 0.112.3 | v0.112.3 | `compiler.py` 支持 SW 规范 `helix.defined_by`（`pitch_and_revolution`/`height_and_revolution`/`height_and_pitch`）与历史短别名，并使 `curve_pattern` 优先读取 `end`；Creo 10 实机 `c1_helix_sw_enum` 与 `c1_curve_pattern_plate` 均 `succeeded` 且 `saved_file_reloaded_and_verified=true`。 |
| BUG-354 | BUG | 已关闭 | 0.112.3 | v0.112.3 | `exporter.py` 支持真实 Creo 10 `PRO_FEAT_DATUM_SURF` 首壁（`SMT_THICKNESS`）→ `sheet_metal` 与平面填充面 → `surface_fill`（`1.1`）/ `surface_planar`（`1.0`）；实机导出 `norm_ok=true`、`sw_ir_schema_errors=[]`。 |
| BUG-355 | BUG | 已关闭 | 0.112.3 | v0.112.3 | `exporter.py` 在 `FEAT-235` 设计意图导出中保留 `refs` 并补齐 `entity_index1`/`entity_index2`/`entity_index`；SW 2026 实机通过 `n1` 全部 8 条约束，`feat235_profile_only` 双跳回环 Hop 0→1→2 全部 `geometry_equivalent`。 |

## 实机与离线验收证据

1. 纯 MIT 定向单测：`test_crosscad_*.py`（182/182 OK）与 `test_phase1_crosscad_p5`（9/9 OK）。
2. SW 2026（`v0.26.11` / `253dccd`）↔ Creo 10 实机双向/双跳：`ortabacakservotutucu0xyz`（重导出体积误差 `4.27e-08`）、`surf_fill_thick`（`2.65e-16`）、`surf_offset_thick`（`2.65e-16`）、`feat235_profile_only`（Hop 0→1 体积误差 `3.57e-16`、Hop 0→2 `0.0`）全部通过冻结 `core_strict` 容差；`c1_helix_sw_enum` 体积误差 `5.28e-05`、面积 `3.53e-05`、CG `5.57e-07 m`、主惯性矩 `8.48e-05` 通过。
3. 全量门禁：`tools/dev_check.py` 全量单元测试通过（`run_id=9d8edb0def0449f1994d5af18c4ebd3d`，源码指纹 `9e202638d6f93b03fa103b48ad68004beeea347547b53cf01fa3a3bab1d2b86e`，6122 项，0 失败 0 错误 14 跳过；Ruff 0 问题、clang-format 0 未格式化）；`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_release_records.py --version 0.112.3`、`tools/check_worktree_clean.py` 全部退出码 0。

## 已知边界与未测范围

- 开放台账维持 `FEAT-123` 与 `FEAT-032` 两项 PTC SDK 硬边界保留项；本版无 C++ 原生变更。
- `src/creo_mechdog/crosscad/sheetmetal_map.py:33` 目前仍按 FEAT-231 仅允许 `{"id","type","frame","profile"}`，带 D4 审计 `ref` 的 `sheet_metal` 草图将在后续评估放宽。
- SW 2026 `v0.26.11` 上游残余缺陷（`alt_servo_tutucu`/`altbacakxyz`/`roservo`、无 `ref` `sketch.frame` 违背 D4、`test_v0220_step_phase4.py:125` `quiddity`、`move_copy_body` 缺 `translate`、`point_on` 约束、`BendLines`/`Helix` 导出等）已归档至 `20261225+SW34.0.0+MCP0.26.11+跨端联调选区锚点残余、草图框架与设计意图接收缺口.md`。
