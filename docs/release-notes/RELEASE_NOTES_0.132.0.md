# MCP_CREO_MechDog 0.132.0

上一版本：0.131.2（提交 `d6d56fcf4dcbdeb0d9c5b84e7c38b10a381df899`）。本版 **0.132.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-269`。

- 编译器 L4 可编辑性（单圆弧 / 单腰形槽草图）：CrossCAD C1 `sketch` 为单条 `arc` 或单条 `slot` 时，`creo_create_sketch` 的 `dimensioning` 由 `coordinates` 改为 `autodim`，不再被 `ProSectionSolveRigid` 锁定几何，从而暴露可编辑的半径/宽度驱动尺寸（支撑 `mvp_07` 等任务 L4 原位改槽宽）。
- 编译器 L4 可编辑性（点轴通孔双向贯穿）：`hole` 编译为 `extrude(mode="cut")` 且 `through=true` 时，由 `direction="negative"` + 条件 `into_material=True` 改为 `depth_type="through_all"` + `both_sides=True`，从固定放置平面向两侧同时贯穿切除；宿主凸台深度加大（如 `mvp_02` `pad_1.depth` 10→16 mm）后仍保持通孔贯穿（`through_holes=true`），非贯穿盲孔切除逻辑不变。
- Wave 4 MVP-10 实机运行器：新增 `tools/live_tests/test_mvp10_tasks_live.py`，覆盖 `trials/mvp_10_tasks/registry.json` 中 Creo 名下 8 项冻结任务的 Step 1 原位 L4 改参、清会话（`creo_erase_session_models`）无状态 Step 2 二次改参、`.prt`/`.asm` 磁盘 SHA-256 链与保存重载核验，输出符合 `crosscad-edit-trial/0` 的回执与三轨记分/防静默丢失字段。
- 实机结果与能力边界：Creo 10.0.0.0 实机已产出 8/8 任务共 16/16 份回执（CrossCAD-IR PR #64，提交 `bf4efd6` 双 CI 绿）：6/8 两步均 `task_satisfied`；`mvp_08`（钣金板厚 Step 2 的 `offset_bend_apex` 未绑定 `SMT_THICKNESS`）与 `mvp_09`（开放片体偏置非原生参数关联，红线 #14 `INDEPENDENT_PLANAR_OFFSET`）两项 Step 2 如实记为 `geometry_only` / `B_adapter_codec`，0 静默丢失。跨软件服务能力声明保持 L2，本版未重跑 Creo 12.4 或 Creo 9 实机对照。
