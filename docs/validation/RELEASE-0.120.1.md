# 发布记录：MCP_CREO_MechDog 0.120.1

- **版本**：`0.120.1`（PATCH）
- 上一版本：0.120.0（Tag `v0.120.0`，Commit `433a6faeefe6f250e08be096c788ee8a230f912f`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.120.1
- **远端核对状态**：已核对通过（2026-12-26，`tools/check_release_assets.py --tag v0.120.1` 退出码 0；Release ID `498465719`，`createdAt=2026-12-26T13:52:08Z`，`publishedAt=2026-12-26T13:52:36Z`，附注标签 `f5c18f053c328dea0323e7e03175d541faa88af2`，目标提交 `2412bbd27277f6e06b7d981de8adf54e7776c76b`，详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版无 C++ 逻辑改动，无需重编 `creo_worker.exe`（仅对 `v0.120.0` 遗留的 4 个文件 `native/generic_inspection.cpp`、`native/ir_source_export.cpp`、`native/ir_source_section.cpp`、`native/section_regions.h` 补做 `clang-format` 空白/换行对齐，使 `tools/dev_check.py` 达成 0 回归）。

## 四件发布附件

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.120.1-source.zip` | 6,370,368 | `f147ab5d819b94c4b8acc8221c57dadefe72a9928b3ed92b4a2e2977ba9c07b5` |
| `MCP_CREO_MechDog-0.120.1-source.zip.sha256` | 102 | `0ce025eed9effa72e4d8a339ffdd3633c598162f6c1188dad2b8ee39057ee783` |
| `MCP_CREO_MechDog-0.120.1-seed-library.zip` | 672,554 | `221c87b15a3d8b5b3370359fed67108de6230611e63bb51be3c85441b91a5a48` |
| `MCP_CREO_MechDog-0.120.1-seed-library.zip.sha256` | 108 | `dee3c7fa95fa853962a62dab6e11a9c539fe5fc3fad150005740d4f6549a3f02` |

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
  - `tools/dev_check.py`（提交前分支 `db1a0901` 实测退出码 0：Ruff 0、`clang-format` 0［含 4 个 `v0.120.0` 遗留原生文件空白对齐］、6,228 项全量单测通过/0 失败/0 错误/14 跳过）与 `check_backlog_counts.py`、`check_doc_links.py`、`check_doc_drift.py`、`check_worktree_clean.py` 均通过。
  - 全量单元测试报告（在干净隔离 worktree `2412bbd27277f6e06b7d981de8adf54e7776c76b` 独立 `.venv` 实跑，`dirty=false`，`run_id=3f7b15842d6e4660ba718165f19cd8be`，源码指纹 `993779d35e5472094efc7cbbc803703dea7ae9b91cdfbbf40c07c8677cd82b6a`，`source_file_count=1044`）：**6,220 项通过，0 失败，0 错误，22 跳过**（耗时 `493.625s`）；`tools/package.py` 内 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,410 文件）；`tools/check_release_assets.py --tag v0.120.1` 退出码 0（`v0.120.1: four assets downloaded and verified; both sidecars match; release body self-proof verified`）。

## 未测范围

- 本版为纯 Python / Skill / 文档 PATCH，未重编 `creo_worker.exe`，也未执行 Creo 实机建模回归与全量 56 场景黑盒。
- PS5 反馈 Q-01 / Q-02 / Q-03（复杂自由曲面与多体编辑原生/C1 能力缺口）保留在后续中长期路线图，不在本版范围。
