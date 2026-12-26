# MCP_CREO_MechDog 0.120.1 版本说明

发布日期：2026-12-26 · 版本类型：PATCH · 上一版本：0.120.0

## 本版亮点（PS5 复核快赢项 Q-04 / Q-05 与文档/提示漂移治理）

本版为**纯 Python / Skill / 文档 PATCH 变更，无需重编 `creo_worker.exe`**；公开工具仍为 130 个，默认工具面维持 `compact=20`，内置种子 12 枚。基于 2026-12-26 PS5 `v0.120.0` 复核反馈一次性修复 Q-04 与 Q-05 快赢项，并完成仓库历史分支/worktree 卫生清理。

1. **`creo_execute_ir` 离线拒收 `compact`/`summary` 压缩与骨架识别（`BUG-371` / Q-04）**：
   - `src/creo_mechdog/crosscad/compiler.py` 新增 `detect_skeleton_ir`，当大多数节点包含 `ir_category` + `params` 且缺失扁平 `type`（常伴随顶层缺失 `units`）时，在拒收顶层写入 `suspected_skeleton_ir: true`、`skeleton_ir_stats` 与明确 `hint`，提示其为非可执行特征骨架，需源端补全草图几何并导出标准 `crosscad-ir/1.0` 或 `1.1`。
   - `src/creo_mechdog/server_parts/tools_model.py` 新增 `_compact_ir_rejection_payload`，在 `response_detail` 为 `"compact"`、`"summary"` 或 `"poll"`（含 `dry_run=true`）时输出按码聚合的 `error_summary` / `gap_summary`、`total_*_count`、最多前 20 条样例与 `truncated_*_count`（`compatibility` 超 20 条时改为状态计数摘要，含 7,800 B 字节安全阀）。
   - 553 条错误骨架样本实测：`compact` / `summary` 回执均 **3,326 B**（原 `full` 为 162,260 B，压缩 98.0%，远低于 8 KB 上限）；`response_detail="full"` 保持完整明细，完全向后兼容。
2. **配方 / Skill / `compact` 更新提示 / 能力地图对齐与漂移守卫（`BUG-372` / Q-05）**：
   - `src/creo_mechdog/recipes/index.json`：将 `ir_and_semantic_refs` 的过期摘要（`"C1 18-Node"` 与 `"legacy creo-ir/1.0 (deprecated..."`）更新为 `C1 32/36` 与 `creo-ir/1.0` 已于 `0.112.0` 移除；将 `surface_merge_solidify` 的工具指向修正为 `creo_execute_plan`。
   - `.agents/skills/creo-modeling/SKILL.md` 与 `references/crosscad_interop.md`：基线版本同步至 `0.120.1`（对齐服务端 `creo_get_recipe(topic="skill:SKILL.md")` 同源输出）；统一文内版本口径、修正 §9.1 迁移表与 §5（C1 32/36）矛盾（`sketch_3d`、`surface_loft`、`surface_offset`、`surface_fill`、`surface_revolve`、`surface_sweep`、`helix`、`curve_pattern`），并新增 `*.ir_skeleton.json` 快速识别与止损规则。
   - `src/creo_mechdog/update_check.py` 与 `src/creo_mechdog/server.py`：当工具面处于 `compact`（`creo_check_update` 未暴露）且更新检查限流/失败时，改为明确提示等待后台缓存自动刷新，或切换到 `CREO_MCP_TOOL_PROFILE=full` 后再调用 `creo_check_update(force=true)`；`full` 模式保留原提示。
   - `docs/CAPABILITY_MATRIX.md`：同步第 9 域总览表与正文至 `0.120.1`（开放待办从 `2 项` 修正为 `1 项`，移除已归档 `BUG-369`，补录 `0.119.0`/`0.120.0` `creo-analysis/1`、多环 `region_anchors`、纯曲面 `quilts[]`、回执 `inertia` 与 79 实例挖掘机验收成果）。
   - `tools/check_doc_drift.py`：新增 `recipes/index.json` 过期摘要守卫（拦截 `"C1 18-Node"`、`"legacy creo-ir/1.0 (deprecated"` 与 `"deprecation warning retained per D19"` 回潮）。
3. **仓库卫生清理**：
   - 经 `git branch --merged main` 核实后，使用 `git branch -d` 安全删除 5 个已合入旧本地分支：`codex/v01140-rover-feedback-fixes`、`codex/v01170-offline-reverse-ir`、`codex/v01180-native-reverse-ir-live`、`codex/v01190-offline-verify-asm-channel`、`codex/v01200-native-regions-quilts-inertia`。
   - 核实无实质内容改动后，安全移除 3 个旧 detached worktree：`D:/tmp/creo_p5_b1_wt`、`D:/tmp/creo_rel_01060_wt`、`D:/tmp/creo_release_v01050_wt`。

## 升级提示、门禁与未测范围

- **无 C++ 逻辑变更，升级后无需重编 `creo_worker.exe`**；直接更新 Python 源码并重启 MCP 服务即可生效。（仅对 `v0.120.0` 遗留的 4 个原生文件 `native/generic_inspection.cpp`、`native/ir_source_export.cpp`、`native/ir_source_section.cpp`、`native/section_regions.h` 执行了 `clang-format` 空白/换行对齐，使 `tools/dev_check.py` 达成 0 回归，零逻辑改动。）
- 本版全量单测已通过（以本版绑定的 `tools/test_unit.py` 报告与发布后回填为准）；`tools/dev_check.py`、`check_backlog_counts.py`、`check_doc_links.py`、`check_doc_drift.py` 与 `check_worktree_clean.py` 均通过，完整记录见 [RELEASE-0.120.1.md](../validation/RELEASE-0.120.1.md)。
- 未测范围：本轮为纯 Python / Skill / 文档 PATCH，未重编 `creo_worker.exe`，也未重跑 Creo 实机建模与全量 56 场景黑盒；PS5 反馈中的自由曲面原生能力缺口（Q-01/Q-02/Q-03）属中长期路线图，不在本版范围内。
