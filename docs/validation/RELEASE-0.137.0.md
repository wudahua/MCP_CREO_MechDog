# RELEASE-0.137.0 发布记录

上一版本：0.136.0（提交 `2e58ca8ed2f77a3d3acd4952b195c87ff388ebea`）。本版 **0.137.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。部分交付 `FEAT-271` 阶段 2（Task 2.1 + Task 2.2）。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.137.0

- `MCP_CREO_MechDog-0.137.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.137.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.137.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.137.0-seed-library.zip.sha256`。种子包 SHA256 为 `5c8751c88d7024ce18ec2ca041f79ebe7da341eeabbb920d0027ebf4d9825516`。

2026-12-30 已验证 Release 503661172 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.137.0 --version 0.137.0` 为 exit 0）。官方全量单测 6594 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-271 | FEAT | 部分交付（0.135.0 交付 Task 1.1A/1.1B；0.136.0 交付 Task 1.2 方案 A；0.137.0 交付阶段 2 Task 2.1 公开 `intersect_curve` 与受限 `surface_curve_offset`、完成 Task 2.2 VSS 探针与 Creo 10 `trajpar` GAP 留痕；其余阶段开放） | 0.137.0 | v0.137.0 | 部分交付阶段 2：Task 2.1 公开转正 `intersect_curve`（Quilt–Quilt 多分支/单解/最近中点防平局 + Quilt–基准面锁定 `PRO_SURFACE`）与受限公开 `surface_curve_offset`（显式 `kernel_normal_to_surface` 法向偏移），Creo 10 实机 15/15 探针与 7/7 公开黑盒 E2E 通过；Task 2.2 完成私有 VSS 离线契约/探针与 Creo 10 实机 4/6 建树通过、2/6 截面 `trajpar` 关系式 API 硬缺口 GAP 留痕并保持 Fail-Closed；`project_curve_chain`、测地偏移、`wireframe_chain_loft`、`normal`/`curvature` G2、VSS 及阶段 3–5 仍开放；详见[工作卡](../work-items/FEAT-271_INDUSTRIAL_SURFACE.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.136.0` 的交付边界：合入 `codex/feat-271-task21-3d-wireframe`（公开 `intersect_curve` 与受限公开 `surface_curve_offset`）与 `codex/feat-271-task22-vss`（原生 VSS 离线契约/探针与 Creo 10 实机 GAP 留痕，保持 Fail-Closed）。含 C++ 原生变更，须重编 `creo_worker.exe`（无需重编常驻回调 DLL）。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

实机验证（Windows x64 / **Creo Parametric 10.0.0.0**）：
- **FEAT-271 Task 2.1**：探针驱动 `tools/live_tests/test_feat271_task21_wireframe_live.py --live --confirm-session-usable` 15/15 全绿；公开黑盒驱动 `tools/live_tests/test_feat271_task21_public_e2e.py --live --confirm-session-usable` 7/7 全绿（Quilt–Quilt 与 Quilt–基准面求交、`±6 mm` 法向偏移、保存重载与已保存模型断言失败回滚均通过，未开放能力 0 排队拒绝）。
- **FEAT-271 Task 2.2**：在 Creo 10 基准双三维曲线件（`grip_spine` + `grip_guide`，`saved_file_reloaded_and_verified=true`）上完成独立 C++ Toolkit 探针，证实 4/6 纯树建树分支通过、2/6 截面 `trajpar` 关系式绑定分支因 `ProSection` 不在 `ProRelObjType` 中导致特征级 `ProRelset` 无法驱动截面变径（面积恒为 `9470.332754 mm²`、五站直径无变化），保持 Fail-Closed 并保留 `variable_section_sweep` 多截面 Loft 配方回退。
- **未测范围**：Creo 9 与 Creo 12.4.0.0 未执行本版实机；`FEAT-271` 阶段 3–5 与 `normal`/`curvature` G2、多面投影、测地偏移、四边线网放样及原生 VSS 仍未开放并保持 Fail-Closed。
