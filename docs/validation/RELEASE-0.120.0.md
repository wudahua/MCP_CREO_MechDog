# 发布记录：MCP_CREO_MechDog 0.120.0

- **版本**：`0.120.0`（MINOR）
- 上一版本：0.119.0（Tag `v0.119.0`，Commit `785301674417ad2c1befea604fa6ee0ebdb45cf1`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.120.0
- **远端核对状态**：已核对通过（2026-12-26，`tools/check_release_assets.py --tag v0.120.0` 退出码 0；Release ID `498156252`，`createdAt=2026-12-26T07:29:13Z`，`publishedAt=2026-12-26T07:29:38Z`，附注标签 `7a16e3e799ddf6db8d96b988b5aa179d9bd6b150`，目标提交 `433a6faeefe6f250e08be096c788ee8a230f912f`，详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版包含 C++ 原生源码变更（`native/section_regions.h`、`native/ir_source_section.cpp`、`native/ir_source_export.cpp`、`native/generic_inspection.cpp`），已在本机 Creo 10.0.0.0（`release_numeric=42`）重编 `build/creo_worker.exe`（本地 SHA256 `00E9181EE3E06D2869966AC84BADBBDC36C28D83438ADE093761F80AFA555BE4`，不随源码包分发）。

## 四件发布附件

| 附件 | 字节数 | 远端 API SHA256 |
| --- | ---: | --- |
| `MCP_CREO_MechDog-0.120.0-source.zip` | 6,359,314 | `65c35ba44e472b21f8f50041b0b9ac71ea7616f7a41b1d801677484012aa4493` |
| `MCP_CREO_MechDog-0.120.0-source.zip.sha256` | 102 | `0585710387fd77dced1a99a702f78724effbc03d8c6349365cb0363f28e86e62` |
| `MCP_CREO_MechDog-0.120.0-seed-library.zip` | 672,554 | `ee7108c6560be53883b39db3c488d45ead569d7df62f99de9a3e58c05e469e02` |
| `MCP_CREO_MechDog-0.120.0-seed-library.zip.sha256` | 108 | `94df48fc6db01a57068f9e41b2a8cad3d9dad9f1749e24b911448b50a357142c` |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-369 | BUG | 已关闭 | 0.120.0 | v0.120.0 | 完成 C++ 多环/交叠 `region_anchors`、纯曲面 `quilts[]` 基准直出（`exporter_version="1.3.0"`）、临时副本 `ProPatternElemtreeCreate`（不污染源件）+ `vertex_centroid_mm`/`head_axis_ref`、`analysis_doc.py` 局部孔检查误报修复，并通过 Creo 10.0.0.0 挖掘机底盘 5/5 真实零件零手改 JSON `geometry_verified`（含 532/532 面车架主件）。 |
| FEAT-257 | FEAT | 部分交付（0.120.0 原生回执与挖掘机 79 实例总装子项） | 0.120.0 | v0.120.0 | `generic_inspection.cpp` 内置 `inertia` 使异步 `creo_get_job` 4 视图直接收敛 `geometry_verified`；挖掘机单文件 6 文档 `exc_undercarriage_asm` 断点续建零重复建叶、重开核对 79/79 实例位姿误差 `0.0 mm / 2e-6°`（`vol_rel_err=3.59e-6`、`cg_err=0.00827 mm`）；待拉伸/圆角/阵列/显式约束参数联动扩展与独立机器 B / SW 消费端复核。 |

## 实机与离线验收证据

1. **Creo 10.0.0.0 实机验收（全部临时模型，零用户源件改动，零 SW 调用）**：
   - `tools/live_tests/test_v0120_native_gaps_live.py`：`all_passed=true`（报告 `build/v0120_native_gaps_live_report.json`）：
     - Case 1（多环/交叠 `region_anchors`）：缩放 `exc_chassis_frame` `n3/n4` 大圆套五边形与 6 组交叠轮廓原生导出及顺序交换重建均 `geometry_verified`；边界点/缺锚点/冲突排除均离线阻断。
     - Case 2（原生纯曲面 `quilts[]` 基准直出）：`rt_surface_revolve`（`600π mm²`）与 `surface_fill`（`800 mm²`）免 `source_inspection` 补丁直通 `geometry_verified`、`volume=NOT_APPLICABLE`。
     - Case 3（异步回执自带 `inertia`）：`rebuild_job_id=026dbd7fb922439686f941fe2fa64d98`，4 种异步视图免补调 `creo_get_mass_properties` 直接 `geometry_verified`。
   - `tools/live_tests/test_v0119_plan_v2_live.py`：**4/4 PASS**（报告 `build/v0119_plan_v2_live_report.json`：Case 1 CLI `geometry_verified`、Case 2 改参闭环、Case 3 阶段 2 几何保真、Case 4 嵌套 3 层装配）。
   - `tools/live_tests/test_v0120_excavator_section7_live.py`（挖掘机履带底盘第 7 节全量验收，零手改 JSON）：
     - 导出审计（`build/v0120_excavator/export_audit.json`）：5 零件 + 总装 `6/6` `ready_to_build`、`gaps=0`；其中 5 个圆周阵列原生直出 `pattern_type="axis"`，车架 2 个直线阵列原生直出 `pattern_type="direction"`、`spacing_dir1_mm=350.0`。
     - 5/5 零件全部 `geometry_verified`（均 `saved_file_reloaded_and_verified=true`、`core_strict` 5 项全 PASS，报告 `build/v0120_excavator/parts4_report.json`、`chassis_report.json`）：
       - `exc_drive_hub_04`（`d0dc2c3273b84b559ee48345885133ca`，`179.125s`）：`vol_err=3.74e-16`、`area=4.42e-16`、`bbox=0.0`、`cg=1.39e-17 m`、`iner=4.49e-7`，面/边 `252/252`、`502/502`，局部 `1/1 PASS`。
       - `exc_idler_wheel`（`bcbbf54ddc634fd58f7fe5f4b83ab773`，`17.031s`）：`vol_err=5.97e-5`、`area=6.29e-5`、`bbox=0.0`、`cg=7.30e-6 m`、`iner=4.52e-5`，面/边 `91/94`、`212/200`（拓扑差异单列），局部 `5/5 PASS`。
       - `exc_sprocket_wheel03`（`e9ddc785ac56412bb003da419657b8a7`，`116.39s`）：`vol_err=2.31e-16`、`area=2.15e-16`、`bbox=0.0`、`cg=3.47e-18 m`、`iner=2.25e-8`，面/边 `290/290`、`910/910`，局部 `5/5 PASS`。
       - `exc_track_shoe05`（`fbd05c32d12446d0b7c99bce21ae9857`，`12.219s`）：`vol_err=3.08e-16`、`area=4.22e-16`、`bbox=0.0`、`cg=5.72e-17 m`、`iner=6.30e-16`，面/边 `52/52`、`166/166`，局部 `3/3 PASS`。
       - `exc_chassis_frame`（`962859c6e2da45fb99fac62b81e0ab45`，`240.031s`）：`vol_err=2.98e-10`、`area=1.42e-11`、`bbox=0.0`、`cg=6.92e-10 m`、`iner=1.93e-9`，面/边 `532/532`、`1704/1704`，局部 `10/10 PASS`。
     - 单文件 6 文档 `exc_undercarriage_asm`（导出 `5b2c8df0dde444869f9ee0a8a78061b8`，`1,150,307 B`；报告 `build/v0120_excavator_section7_report.json`；重建 `5109e6e5c771492bad90b7ec6230364b@2`）：Run 1 完成首叶 `c_3281cec5a32344fa_0`（`203.532s`）后暂停，Run 2 续建余下 4 叶（`17.046s / 116.641s / 188.953s / 12.422s`）与根总装（`74.875s`），零重复建叶；重开核对 **79/79 实例 `geometry_verified`**（`max_trans_err_mm=0.0`、`max_rot_angle_err_deg=2e-6`），总装 `vol_rel_err=3.59e-6`、`cg_err_mm=0.00827 mm`。
2. **离线门禁**：
   - `test_v0120_native_gaps.py`：14/14 OK；`test_crosscad*.py`：215/215 OK；`ruff check` 与改动文件 `ruff format --check`：0 问题。
   - `check_doc_links.py`、`check_doc_drift.py`、`check_backlog_counts.py`：均通过。
   - 全量 `tools/test_unit.py`（发布提交 `433a6faeefe6f250e08be096c788ee8a230f912f`，`run_id=417e73335bf24ecc93b1417b51134e61`，源码指纹 `2e0ee0914e80e29a7c8091533058a6510b3b55d6fdf1487d4255ea82d53261d4`，工作区因既有未跟踪 `.md` 文件标记 `dirty=true`）：**6220 项通过，0 失败，0 错误，14 跳过**（耗时 `455.531s`）；`tools/package.py` 内 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟通过（1407 文件）；`tools/check_release_assets.py --tag v0.120.0` 退出码 0（`v0.120.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`）。

## 已知边界与未测范围

- 开放台账收敛为 3 项：`FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项，以及 `FEAT-257` 部分交付项。
- 尚未执行：独立机器 B 跨机验证、SolidWorks 消费端互通、装配配合关系（`mates`）、其余参数联动类型扩展（拉伸深度/圆角/阵列/显式约束）以及全量 56 场景黑盒。
- `exc_idler_wheel` 拓扑差异为 `91/94` 面、`212/200` 边（5 项 `core_strict` 几何指标与 5/5 局部检查全过）。
- 本版全程零 SolidWorks 调用。
