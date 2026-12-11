# MCP_CREO_MechDog 0.65.0 版本说明

2026-12-11 MINOR · 公开工具 **124**（新增 `creo_delete_feature`）· 内置种子 **12** 枚 · 上一版本：0.64.1。

本版集中修复 2026-12-11 实机与跨软件建模反馈中的高优先级稳定性与可用性问题，涵盖装配上色、薄壁旋转、边/面几何选择器、阵列回执与单步特征删除五大领域。

## 一、核心缺陷修复（P0 / P1）

- **装配组件上色 `creo_recolor_assembly` 死锁根治（[BUG-273](../work-items/BUG-273.md)）**：将 `native/appearance.h` 中 5 个跨编译单元共享状态变量由 `static` 改为 C++17 `inline`，消除 `generic_run.cpp` 与 `generic_dispatch.cpp` 各自持有私有副本导致的“基线恒为空、必报 `has no appearance baseline` 且 `refresh_baseline=true` 无效”死锁；未上色零件装配后可 1 个 job 直接完成组件分色并双向回读 `abs_err=0.0`。
- **`creo_revolve` 用 `sketch_points` 轴零变形守卫与草图一致性（[BUG-272](../work-items/BUG-272.md)）**：修复向已有草图插入构造中心线时误调 `autodim` 导致闭合薄壁截面静默变形的问题（改为 `ProSectionSolve` + 实体漂移守卫 ≤1e-4 mm 并回传 `sketch_points_axis_drift_mm`）；统一 `execute_plan` 内嵌草图亚微米微缝（≤5e-7 mm）预演行为；`creo_datum_axis` 支持 `{kind:'datum_plane', label:'TOP'}` 自动归一化为 `datum_feature`。
- **薄壁旋转退化圆弧精准诊断与 `compact` 回执透出（[BUG-274](../work-items/BUG-274.md)）**：薄壁旋转失败不再误报“必须闭合轮廓”，自动扫描草图并点名 `radius <= offset` 的退化圆弧与 `thin_side` 切换建议；补齐 `compact_sections.py` / `results/limits.py` 白名单使 `creo_get_job(detail='compact', sections=['operations'])` 完整透出阵列/旋转/抽壳新字段；未提交失败新模型在仅存 `accept_live` 时仍开放一键 `discard_new`；澄清 `envelope_basis_note`、`to_next` 加料支持、多特征阵列编组与单特征 dump 语义。
- **单引用圆角失败诊断与能力披露补齐（[BUG-271](../work-items/BUG-271.md)）**：补充单引用圆角失败 `failed_reference_index=0`/`native_error_code` 与相邻面有效宽度 `approx_width_mm` 的 `radius_too_large` 判定，`creo_capabilities` 暴露 `loft_callable_now`/`callback_free_alternative`/`autostart_config_key`。

## 二、建模与查询能力增强

- **单侧薄壁旋转与独立删特征工具（[FEAT-144](../work-items/FEAT-144.md)）**：`RevolveOp` / `creo_revolve` 补齐 `thin_side`（`both` / `side_one` / `side_two`，对齐 `creo_extrude`）；新增独立顶层工具 `creo_delete_feature`（封装 `feature_state` 的 `delete`/`suppress`/`resume`，公开工具 123→124）。
- **阵列回执、抽壳几何选面与面过滤（[FEAT-145](../work-items/FEAT-145.md)）**：`creo_axis_pattern` 回读并输出实际旋转轴 `axis_origin_mm`/`axis_direction`、`instance_count`、`angles_deg`、`leader_has_cut` 与含切除却正体积变化的 `unexpected_volume_sign` 告警；`creo_shell.remove_surfaces` 支持 `{kind:'cylinder', radius_mm, axis}` / `{kind:'surface_filter', ...}` 自动匹配两半圆柱并回传 `resolved_remove_surface_ids`；`creo_inspect_model(section='surfaces')` 新增 `surface_filter`、`compact` 摘要新增 `primary_envelope_key`；`creo_execute_plan(response_detail='compact')` 附带轻量 `operations_summary`。
- **边过滤去重、圆角只读预演与零件六向极值（[FEAT-141](../work-items/FEAT-141.md)、[FEAT-142](../work-items/FEAT-142.md)、[FEAT-143](../work-items/FEAT-143.md)）**：`edge_filter` 新增 `merge_same_circle` 合并通孔两段半圆弧与常见误写选择器纠错；`round`/`chamfer` 新增只读 `dry_run=true` 预演；零件级 `inspect_model` 发布六向 `bounding_box_extremes`。

## 三、验收摘要与未测范围

- **Creo 10.0.0.0（release 42）实机与 WorkBuddy 黑盒**：9 张工作卡均已完成 Creo 10 实机建模验证（保存→擦除→重载 `saved_file_reloaded_and_verified=true`），其中 `BUG-272`/`BUG-273`/`BUG-274`/`FEAT-144`/`FEAT-145` 已通过 WorkBuddy 6 场景全绿黑盒验收。
- **离线门禁**：全量单元测试、风格基线（`lint_findings=0`、`unformatted_files=0`）、离线 MCP/更新/对账验收、台账与文档链接门禁全通过。
- **未测范围**：Creo 9 / Creo 12.4 实机尚未运行；`FEAT-141/142/143`、`BUG-271` 的 WorkBuddy 黑盒待后续验收。详情见 [发布记录 v0.65.0](../validation/RELEASE-0.65.0.md)。

## 四、升级提示

本版更新了原生 C++ 执行器源码（`native/`），覆盖源码后需在目标机运行 `python bridge.py build` 重新编译 `creo_worker.exe` 并重启 MCP 服务；常驻回调与 loader DLL 无变更，无需重新注册。
