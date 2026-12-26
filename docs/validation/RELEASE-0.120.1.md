# 发布记录：MCP_CREO_MechDog 0.120.1

- **版本**：`0.120.1`（PATCH）
- 上一版本：0.120.0（Tag `v0.120.0`，Commit `433a6faeefe6f250e08be096c788ee8a230f912f`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.120.1
- **远端核对状态**：发布后执行，当前未验证。
- **原生构建**：本版无 C++ 逻辑改动，无需重编 `creo_worker.exe`（仅对 `v0.120.0` 遗留的 4 个文件 `native/generic_inspection.cpp`、`native/ir_source_export.cpp`、`native/ir_source_section.cpp`、`native/section_regions.h` 补做 `clang-format` 空白/换行对齐，使 `tools/dev_check.py` 达成 0 回归）。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.120.1-source.zip` | 正式源码包（摘要记录在同名 `.zip.sha256` sidecar 文件中） |
| `MCP_CREO_MechDog-0.120.1-source.zip.sha256` | 源码包 SHA256 sidecar 文件 |
| `MCP_CREO_MechDog-0.120.1-seed-library.zip` | 内置种子包（SHA256 `221c87b15a3d8b5b3370359fed67108de6230611e63bb51be3c85441b91a5a48`，摘要记录在同名 `.zip.sha256` sidecar 文件中） |
| `MCP_CREO_MechDog-0.120.1-seed-library.zip.sha256` | 种子包 SHA256 sidecar 文件 |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-371 | BUG | 已关闭 | 0.120.1 | v0.120.1 | PS5 `v0.120.0` 复核 Q-04：`creo_execute_ir` `compact`/`summary`/`poll` 离线拒收分支聚合 `error_summary`/`gap_summary`、截断最多 20 条样例并附 `truncated_*_count`（含 7,800 B 字节安全阀），新增 `detect_skeleton_ir` 识别 `*.ir_skeleton.json`（553 条错误样本实测 3,326 B，`full` 保持 162,260 B）。 |
| BUG-372 | BUG | 已关闭 | 0.120.1 | v0.120.1 | PS5 `v0.120.0` 复核 Q-05 与仓库卫生清理：修正 `recipes/index.json` 过期摘要、对齐 `SKILL.md`/`crosscad_interop.md`/`CAPABILITY_MATRIX.md` 至 `0.120.1`、修正 §9.1/§5 矛盾、新增 `*.ir_skeleton.json` 止损规则、修复 `compact` 更新检查提示误导、在 `tools/check_doc_drift.py` 加配方摘要守卫，并清理 5 个已合入旧分支与 3 个旧 detached worktree。 |

## 离线验收证据

- **Q-04 实测字节数（552 节点骨架 JSON，553 条错误 = 1 `INVALID_UNITS` + 552 `UNKNOWN_NODE_TYPE`）**：
  - `response_detail="compact"`：`3,326` 字节（`errors_shown=20`、`truncated_error_count=533`、`suspected_skeleton_ir=true`）。
  - `response_detail="summary"`：`3,326` 字节（`errors_shown=20`、`truncated_error_count=533`、`suspected_skeleton_ir=true`）。
  - `response_detail="full"`：`162,260` 字节（`errors_shown=553`，完整明细向后兼容）。
- **离线门禁**：
  - 定向单测（`test_v01201_ir_compact_and_docs_sync`、`test_doc_drift`、`test_update_check`、`test_feedback0190_update_guidance`、`test_v0108_feedback_fixes`、`test_v0113_excavator_feedback_fixes`、`test_recipe_loader`、`test_compact_tool_surface`）：68/68 通过。
  - `tools/dev_check.py`（Ruff 0、clang-format 0、全量单测 0 失败 0 错误）与 `check_backlog_counts.py`、`check_doc_links.py`、`check_doc_drift.py`、`check_worktree_clean.py` 在合入发布时逐项核验。
  - 全量单元测试报告将在合并至 `main` 后通过 `tools/test_unit.py --report` 绑定至 `tools/package.py` 并于发布后回填。

## 未测范围

- 本版为纯 Python / Skill / 文档 PATCH，未重编 `creo_worker.exe`，也未执行 Creo 实机建模回归与全量 56 场景黑盒。
- PS5 反馈 Q-01 / Q-02 / Q-03（复杂自由曲面与多体编辑原生/C1 能力缺口）保留在后续中长期路线图，不在本版范围。
