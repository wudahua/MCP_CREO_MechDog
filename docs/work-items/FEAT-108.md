# FEAT-108：`creo_execute_plan` 计划层对称特征镜像展开（`ExtrudeOp.mirror_plane`）

**分类：已有修复但待验收**（目标版本：0.55.0）

## 目标与范围

1. 针对 Creo TOOLKIT `ProMirror.h` 不支持 `PRO_FEATURE` 特征子树镜像的原生边界，在 `ExtrudeOp` 新增 `mirror_plane: "XY" | "XZ" | "YZ"`。
2. `plan_mirror.adapt_mirrored_extrudes` 在准入前将源草图与拉伸操作展开为原特征 + 镜像草图（`_mir`）与镜像拉伸（`_mir`），自动处理平行镜像面的 `offset`/`direction` 翻转（含 `XZ` 法向 `-Y`）与垂直镜像面的二维坐标及圆弧 `dir`/角度反射，并在回执返回 `mirror_adaptation`。

## 实测与验证证据（2026-12-02）

- **分支与环境**：`codex/feat-106-frigate-mcp-improvements`，Creo 10.0.0.0（release 42）。
- **离线单测**：`tests/unit/test_feat106_to_109.py` 覆盖平行面 `offset`/`direction` 翻转与垂直面圆弧方向反射。
- **Creo 10 实机验收**（`tools/live_tests/test_feat106_to_109_live.py`）：
  - `XZ`（`Y=-30`）凸台指定 `mirror_plane="XZ"` 自动生成 `Y=+30` 对称凸台，整件重心 `CoG.Y = 0.000000`，体积与解析值差 `0.001 mm³`，`saved_file_reloaded_and_verified=True`。
- **未测范围**：非主基准面草图与带显式尺寸约束草图暂不支持（提交前拒绝）；Creo 9 / 12.4 与 WorkBuddy 黑盒待排期。
