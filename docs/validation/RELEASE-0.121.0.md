# 发布记录：MCP_CREO_MechDog 0.121.0

- **版本**：`0.121.0`（MINOR）
- 上一版本：0.120.1（Tag `v0.120.1`，Commit `2412bbd27277f6e06b7d981de8adf54e7776c76b`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.121.0
- **远端核对状态**：已核对通过（2026-12-26，`tools/check_release_assets.py --tag v0.121.0` 退出码 0；Release ID `498520801`，`createdAt=2026-12-26T14:49:27Z`，`publishedAt=2026-12-26T14:49:46Z`，附注标签 `be0588febdcb8d64f9a44ed5792b6f102353a5cf`，目标提交 `bdfbdc0f5c5e1eddf9c886752d1d393df6fefd54`，详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版无 C++ 源码改动，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.121.0-source.zip` | 6,407,934 | `d6f6428c6a9d70d6fd356090f460f4feb2a3dfe625bfbf6326ca52ab217769bc` |
| `MCP_CREO_MechDog-0.121.0-source.zip.sha256` | 102 | `7f9b9c666f258ea5fd4961cb294208eb90eb4b33a9b8efe7913b36523cded73a` |
| `MCP_CREO_MechDog-0.121.0-seed-library.zip` | 672,554 | `6ce3e5c4b18d3a6b9f118981d553550f244d3c189422a26edd8bd81f4818f435` |
| `MCP_CREO_MechDog-0.121.0-seed-library.zip.sha256` | 108 | `4d5a3820ce384beb510491d07a8cb09660134112e96c75ab00206d2b2e57720f` |

`MCP_CREO_MechDog-0.121.0-source.zip` 的 SHA256 摘要同时记在同名 sidecar 文件 `MCP_CREO_MechDog-0.121.0-source.zip.sha256` 中；`MCP_CREO_MechDog-0.121.0-seed-library.zip` 的 SHA256 摘要同时记在同名 sidecar 文件 `MCP_CREO_MechDog-0.121.0-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-257 | FEAT | 部分交付 | 0.121.0 | v0.121.0 | 阶段 4B 参数联动扩展（双侧拉伸 `depth`/`depth2`、圆角/倒角 `radius`/`distance`/`distance2`/`angle` 与消费角柱面回退校验、线性/圆周阵列 `count`/`spacing`/`angle` 与 `verify_pattern_edit_topology`、草图显式驱动尺寸 `FEAT-235` 确定性同步与重放及 `apply_graph_parameter_edit`）；保留独立机器 B / SW 消费端跨端复核余项。 |
| FEAT-258 | FEAT | 已关闭 | 0.121.0 | v0.121.0 | 展开 `sheetmetal_flange` 嵌套 `nested_fields`（`FlangeMiterCuts`/`FlangeRelief`/`FlangeCornerRelief`）、新增 180° 闭合卷边实体等效配方 `sheetmetal_closed_hem`（内置配方增至 15 篇），并完成 Creo 10.0.0.0 全量 56/56 公开 MCP 黑盒回归（`run_id=e21456`，`320.578s`）。 |

## Creo 10 实机验收证据

### 1. `tools/live_tests/test_v0121_feat257_param_edit_live.py`（总耗时 `88.99s`，4/4 全通过）

| 用例 | 来源导出 | 改参路径 | 体积变化（mm³） | 误差 / 拓扑 | 恢复误差（mm³） | 重载校验 |
| --- | --- | --- | --- | --- | ---: | --- |
| Case 1 双侧拉伸 `depth` | `n2_depth=20.0` | `20 → 30 → 20` | `96,600.0 → 128,800.0 → 96,600.0` | Z 跨度 `30 → 40 mm` | `0.0` | `true` |
| Case 1 双侧拉伸 `depth2` | `n2_depth2=10.0` | `10 → 15 → 10` | `96,600.0 → 112,700.0 → 96,600.0` | 等深双侧拦截 `AMBIGUOUS_EXTRUDE_DEPTH_SIDES` | `0.0` | `true` |
| Case 2 单边圆角 `radius` | `n3_radius=4.0` | `4 → 6 → 4` | `64,331.3271 → 64,245.4867 → 64,331.3271` | `ΔV=-85.8405`（理论 `-85.8407`，差 `0.000273 mm³`），`locator_verified=true` | `0.0` | `true` |
| Case 3 线性阵列 `count`/`spacing` | `n5_count=3`, `n5_spacing=25.0` | `3→4`, `25→20` → 恢复 | `57,643.8055 → 56,858.4073 → 57,643.8055` | `ΔV=-785.3982`，`bbox_span_delta=[0,0,0]`，`cyl_delta=+2`（6→8 半圆柱面），`face_delta=+2`（12→14） | `0.0` | `true` |
| Case 4 草图显式驱动尺寸 | `n1_dim0_length`（绑定导出图） | `60 → 80 → 60` | `36,000.0 → 48,000.0 → 36,000.0` | X 跨度 `60 → 80 mm`；非驱动/未绑定均拦截 `PARAM_NOT_DRIVABLE` | `0.0` | `true` |

### 2. 全量 56 场景公开 MCP 黑盒回归

- 命令：`.\.venv\Scripts\python.exe -m tools.blackbox --all`（Creo 10.0.0.0，隔离 worktree `D:\tmp\creo_v01210_wt`）
- 结果：**`run_id=e21456`，56/56 通过，0 失败，0 跳过，0 错误，耗时 `320.578s`**。

## 离线门禁

- 定向单测：`tests/unit/test_v0121_feat257_param_edit.py`、`tests/unit/test_v0121_sheetmetal_capabilities_and_hem_recipe.py`、`test_recipes_v089`、`test_recipe_loader`、`test_feat180_chamfer_coplanar_and_capabilities` 全通过。
- 样式与文档门禁：`ruff check` 0 错误、`ruff format --check` 881 文件干净、`clang-format` 130 C++ 文件干净、`check_backlog_counts.py`、`check_doc_links.py`（339 链接 0 失效）与 `check_doc_drift.py` 均通过。
- 全量单元测试报告（在干净隔离 worktree `bdfbdc0f5c5e1eddf9c886752d1d393df6fefd54` 独立 `.venv` 实跑，`dirty=false`，`run_id=be61866557d04571b933b6b405c76f0e`，源码指纹 `1d7895c41cf94f09dfb7aaedd72242696505bdfd33210f839e4455505ba4893f`，`source_file_count=1047`）：**6,246 项通过，0 失败，0 错误，14 跳过**（耗时 `454.797s`）；`tools/package.py` 内 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1,417 文件）；`tools/check_release_assets.py --tag v0.121.0` 退出码 0（`v0.121.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`）。

## 未测范围

- `FEAT-257` 独立机器 B / SolidWorks 消费端跨端复核尚未执行。
- 本版未重编 `creo_worker.exe`，也未在 Creo 9 / 12.4 上复测。
