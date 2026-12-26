# 发布记录：MCP_CREO_MechDog 0.121.0

- **版本**：`0.121.0`（MINOR）
- 上一版本：0.120.1（Tag `v0.120.1`，Commit `2412bbd27277f6e06b7d981de8adf54e7776c76b`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.121.0
- **远端核对状态**：发布后执行，当前未验证（将在发布完成后通过 `tools/check_release_assets.py --tag v0.121.0` 下载四件附件核对并回填）。
- **原生构建**：本版无 C++ 源码改动，无需重编 `creo_worker.exe`。

## 四件发布附件

`MCP_CREO_MechDog-0.121.0-source.zip` 的 SHA256 摘要记在同目录 sidecar 文件 `MCP_CREO_MechDog-0.121.0-source.zip.sha256` 中（随打包提交生成，发布后核对远端 API digest 并回填）。种子包已确定性重建并核验：`MCP_CREO_MechDog-0.121.0-seed-library.zip` SHA256 为 `6ce3e5c4b18d3a6b9f118981d553550f244d3c189422a26edd8bd81f4818f435`（同步记入 `MCP_CREO_MechDog-0.121.0-seed-library.zip.sha256` 与 `docs/seed_package.json`）。

| 附件 | 字节数 | SHA256 / 来源说明 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.121.0-source.zip` | 打包后记录 | 摘要记在同名 sidecar `MCP_CREO_MechDog-0.121.0-source.zip.sha256` |
| `MCP_CREO_MechDog-0.121.0-source.zip.sha256` | 102 | 随 `package.py` 生成 |
| `MCP_CREO_MechDog-0.121.0-seed-library.zip` | 确定性归档 | `6ce3e5c4b18d3a6b9f118981d553550f244d3c189422a26edd8bd81f4818f435` |
| `MCP_CREO_MechDog-0.121.0-seed-library.zip.sha256` | 108 | 随 `package_seeds.py` 生成 |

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
- 样式与文档门禁：`ruff check` 0 错误、`ruff format --check` 881 文件干净、`clang-format` 130 C++ 文件干净、`check_backlog_counts.py`、`check_doc_links.py`（339 链接 0 失效）与 `check_doc_drift.py` 均通过；合入 `main` 后绑定 `tools/test_unit.py` 全量报告并执行打包与远端核验。

## 未测范围

- `FEAT-257` 独立机器 B / SolidWorks 消费端跨端复核尚未执行。
- 本版未重编 `creo_worker.exe`，也未在 Creo 9 / 12.4 上复测。
