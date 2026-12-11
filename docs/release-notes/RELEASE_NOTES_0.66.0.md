# MCP_CREO_MechDog 0.66.0 版本说明

2026-12-11 MINOR · 公开工具 **125**（新增 `creo_set_material`）· 内置种子 **12** 枚 · 上一版本：0.65.0。

本版围绕 2026-12-11 越野车车轮 v1.8 跨软件重建实测暴露的 6 项核心痛点（M1、M2、U1–U4），补齐草图 2D 曲线链偏置实体、薄壁特征侧向探测、独立材质赋值工具、草图提交回执瘦身与大弧/自交顶层告警、特征标签释放复用以及阵列实例节点数拆分。

## 一、核心建模与材质能力新增

- **草图 2D 曲线链偏置实体与薄壁侧向探测（[FEAT-146](../work-items/FEAT-146.md)）**：
  - `creo_create_sketch` 新增 `type="offset"` 实体（[sketch_offset.py](../../src/creo_mechdog/sketch_offset.py)），支持按 `distance`、`side`（`left`/`right`/`toward_point`/`away_from_point` + `side_point`）与 `cap_ends=true`（默认）将开口线/弧链自动偏置并封口为闭合壁板轮廓；凹侧圆角 `R ≤ distance` 自动求相邻偏置段交点收成尖角并在 `offset_receipt.collapsed_arcs` 中回报。零外部脚本即可在 MCP 内直接完成 3 mm 等壁轮辋 S01 回转建模。
  - `creo_revolve` / `creo_extrude` 薄壁特征创建后新增 `material_side_probe` 回执（基于裁剪边 `PRO_EDGE` 采样，回报 `thin_side`、`thickness_mm`、`feature_bbox_mm` 及回转件的 `min_radius_mm`/`max_radius_mm`/`axial_min_mm`/`axial_max_mm`），并在 `compact` 视图透出；薄壁旋转 `R ≤ offset` 失败诊断同步给出 `offset` 实体替代语法。
- **暴露独立材质工具 `creo_set_material`（[FEAT-147](../work-items/FEAT-147.md)）**：
  - 新增公开顶层工具 `creo_set_material`（公开工具 124→125），支持设置材质名、`density_g_cm3` 及可选弹性模量/泊松比，使单零件与多材质装配体的 `creo_get_mass_properties` 可直接计算真实 `mass_g`、惯量与密度加权质心。

## 二、可用性与回执体验优化

- **草图提交回执默认瘦身与大弧/自交顶层告警（[FEAT-148](../work-items/FEAT-148.md)）**：
  - `creo_create_sketch` 与 `creo_update_sketch_geometry` 新增 `response_detail` 并默认 `"compact"`（35 实体轮辋草图提交回执由 ~25.9 KB 降至 1,817 B，完整数据仍保存在 `job.json` 可按需拉取）。
  - 草图提交前检测 `sweep_deg > 180°`（`ARC_MAJOR_SWEEP`）与轮廓自交（`SKETCH_SELF_INTERSECTION`），提升至提交回执顶层 `warnings[]`（不拦截合法大弧）。
- **删除特征支持 `purge_label` 复用标签与阵列节点数拆分（[FEAT-149](../work-items/FEAT-149.md)）**：
  - 墓碑冲突报错新增 `label_blocked_reason='tombstone_of_feature_<id>'`；`creo_delete_feature` / `FeatureStateOp` 新增 `purge_label=true`（仅 `action="delete"` 可用）释放被删标签并回报 `purged_labels`，支持原地同名重建。
  - `creo_inspect_model` 的 `counts` 新增 `pattern_instances`（阵列展开实例数）与 `native_feature_nodes`（`features - pattern_instances`，不含展开实例的特征树节点数）。

## 三、验收摘要与未测范围

- **Creo 10.0.0.0（release 42）实机与 WorkBuddy 黑盒**：4 张工作卡全部通过开发者实机验收（`tools/live_tests/test_feat146_149_live.py` 4/4）与 WorkBuddy 黑盒验收（4 场景 20 个写作业全通过，`saved_file_reloaded_and_verified=true`），覆盖轮辋 S01 零脚本偏置回转（`563,238.20 mm³`）、薄壁 `material_side_probe`（`R=[46.0, 50.0] mm`）、钢/橡胶双材质装配体质量（`70.96 g`、`CG_X=14.5096 mm`）、大弧顶层告警、`purge_label` 同名重建与阵列节点数拆分（`17 / 3 / 14`）。
- **离线门禁**：全量单元测试（5,340 项通过，14 项跳过，0 失败）、风格基线（`lint_findings=0`、`unformatted_files=0`）、离线 MCP/更新/对账验收、台账与文档链接门禁全通过。
- **未测范围**：Creo 9 / Creo 12.4 实机尚未运行。详情见 [发布记录 v0.66.0](../validation/RELEASE-0.66.0.md)。

## 四、升级提示

本版更新了原生 C++ 执行器源码（`native/generic_solid.cpp`、`native/feature_state.cpp`、`native/section_diagnostics.h`），覆盖源码后需在目标机运行 `python bridge.py build` 重新编译 `creo_worker.exe` 并重启 MCP 服务；常驻回调与 loader DLL 无变更，无需重新注册。
