# FEAT-126 拉伸支持原生 `depth_type="to_next"` 与方向二 `depth2_type="to_next"`

分类：**已有修复但待验收**（0.61.4）。P2。来源：2026-12-08 Creo 10 / 0.61.3 护卫舰实建反馈（P2-a，TXT 14.1 艉底椭圆支座向下盲拉带拔模、反方向“到下一个相交面”贴合曲面船底）。

## 实现内容

- `src/creo_mechdog/schemas/solid.py`（`ExtrudeOp`）与 `src/creo_mechdog/server_parts/tools_sketch_solid.py`（`creo_extrude`）：
  - `depth_type` 扩展为 `"blind" | "through_all" | "to_next"`（实体加料/切除可用，拒绝 `mode="surface"` 与 `direction="symmetric"`）；
  - 新增 `depth2_type: "blind" | "to_next" | None = None`（与方向二 `depth2` 互斥，实体加料/切除且非对称、非 `through_all` 可用）。
- `native/generic_solid.cpp`：接入 `PRO_EXT_DEPTH_TO_NEXT`（`524288`）与 `PRO_EXT_DEPTH_FROM_NEXT`（`256`），`to_next` 侧不写盲深值。
- `native/generic_refs.cpp`（`body_options`）：未显式指定 `scope` 的 `mode="cut"` 若使用 `depth_type="to_next"` 或 `depth2_type="to_next"`，自动绑定 `PRO_BODY_USE_SELECTED` 到默认实体（Creo 10 实测 `PRO_BODY_USE_ALL` 下 `to_next` 切除会生成 0 体积特征）。
- `native/generic_hole.cpp`（`extrude_depth_report`）与 `src/creo_mechdog/results/annotations.py` / `cut_geometry_context.py` / `server_parts/capabilities.py`：回读特征树正确输出并保留 `effective_depth_type="to_next"` 与 `effective_depth2_type="to_next"`，不伪造盲深度，并在能力摘要 `extrude_depth_types` 中声明 `"to_next"`。

## 验收方式与实机记录

- 单测 `tests/unit/test_feat126_extrude_to_next.py`（4 项）与 `tests/unit/test_t01_capability_contracts.py`（12 项）全绿；
- Creo 10（`release_numeric=42`）实机验证通过：
  - 加料作业 `08d8e7ba3a314e3890c5e4ceddd05fe0`（`model_id=c25b8a1e7e044e29be1a1c5428c60472`）：`ext_boss_next`（`depth_type="to_next"`）增材 `+6000.00 mm³`（理论 20×20×15=6000），`ext_draft_next`（`depth=10, draft_angle=-5, depth2_type="to_next"`）增材 `+10482.09 mm³`，特征树回读 `effective_depth_type="to_next"` / `effective_depth2_type="to_next"`，`saved_file_reloaded_and_verified=true`；
  - 未显式指定 `scope` 的切除作业 `04b62ddc4dac4c51ad99bbd187cc550b`：`ext_cut_next`（`depth_type="to_next"`）切除 `-2000.00 mm³`（理论 10×10×20=2000），回读 `effective_depth_type="to_next"`，`saved_file_reloaded_and_verified=true`；
- WorkBuddy 实机黑盒验收通过：`wb_feat126_verify`（job `241b751289f448dfbfc326d50b2947c7`）总体积 `214,482.09 mm³`（200,000 + 6,000 + 10,482.09 − 2,000），`effective_depth_type="to_next"` 与 `effective_depth2_type="to_next"` 均准确回读，`saved_file_reloaded_and_verified=true`；待 Creo 9/12.4 验收；
- `tools/dev_check.py` 全量通过。
