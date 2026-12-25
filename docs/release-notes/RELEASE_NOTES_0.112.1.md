# MCP_CREO_MechDog 0.112.1 版本说明

发布日期：2026-12-25 · 版本类型：PATCH · 上一版本：0.112.0

## 本版亮点（文档收口、仓库清理与 FEAT-101 常驻回调实机闭环）

1. **`FEAT-101` 常驻回调 DLL 实机闭环验证与参数注解修复**：
   - 修复独立 MCP 工具 `creo_surface_loft` 中 `boundary_conditions` 的参数类型注解（`list[dict[str, str]]` → `list[dict[str, Any]]`），确保浮点 `stretch∈(0,5]` 正常通过签名校验。
   - 在 Creo Parametric 10.0.0.0 激活常驻回调 DLL（`readiness=ready`、`reason=live_identity_verified`、`resident_panel.runtime_ready=true`）后，新增并全绿跑通实机回归 `tools/live_tests/test_feat101_resident_panel_live.py`：
     - 2 截面无导线 vs 2 截面 + 2 弯曲导线对比（面积 `2117.919 → 2790.208 mm²`，`+672.289 mm²`，`precheck.blocking=false`）；
     - 3 截面平滑 + 2 弯曲导线多边界曲面（`2854.707 mm²`）→ `creo_measure_surface_curvature`（144 点，最大绝对主曲率 `0.033298 /mm`，最小曲率半径 `30.0322 mm`）→ `thicken(2.0, symmetric)` 实体化（`V=5710.173 mm³`，相对误差 `0.00013`，全部 `saved_file_reloaded_and_verified=true`）；
     - 实证 G2 `curvature` 连续、`normal`、导线 `tangent` 与越界 `stretch` 按 PTC SDK `Probbl.h` 上限于提交前精准 Fail-Closed 拒收（零新作业创建），且 Creo 10 对已完成边界混合特征调用 `creo_dump_feature_tree` 仍返回 `toolkit_code=-18`（`PRO_TK_INVALID_TYPE`）。
   - `FEAT-101` 已正式归档至完成档案，开放台账收敛至 2 项受 PTC SDK 硬边界阻塞的保留项（`FEAT-123`、`FEAT-032`）。
2. **文档残留清理与 6 项核心新 op 参考语法补齐**：
   - 对齐 `docs/CAPABILITY_MATRIX.md` 第 9 域表述至 `v0.112.0` 实际状态（C1 `32/36`、`creo_cancel_job` 已交付、`creo-ir/1.0` 已退场）；
   - 在 `docs/reference/` 分域文档与 `docs/REFERENCE_SYNTAX.md` 索引中补齐 `import_geometry`、`drawing_view`/`drawing_projection`（剖视/局部放大）、`drawing_table(bom_model)`、`round.variable_radii`、`mirror(associative=true)`、`creo_cancel_job(auto_recover)` 及 `boundary_conditions.stretch` 最小合法示例。
3. **仓库卫生整理**：
   - 安全移除 2 个干净旧 worktree（`MCP_CREO_MechDog_feat232`、`MCP_CREO_MechDog_feat233`）与 11 个已完全合入 `main` 的本地旧分支（未使用 `-D` 强删）。

## 升级提示

- 本版本无 C++ 原生源码变更；Python 侧仅修正 `creo_surface_loft` 独立工具 `boundary_conditions` 签名并补充实机回归与文档，更新源码后重启 MCP 服务即可。
- 完整验收记录见 [RELEASE-0.112.1.md](../validation/RELEASE-0.112.1.md)；全量单元测试通过，Creo 10 常驻回调实机专项 `test_feat101_resident_panel_live.py` 全部通过。
