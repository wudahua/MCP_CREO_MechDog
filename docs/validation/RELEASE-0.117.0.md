# 发布记录：MCP_CREO_MechDog 0.117.0

- **版本**：`0.117.0`（MINOR）
- 上一版本：0.116.0（Tag `v0.116.0`，Commit `774b87d580b2e380fc45470fa050d1cc4f78078e`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.117.0
- **远端核对状态**：已验证（2026-12-25，Release `497406301`；`tools/check_release_assets.py --tag v0.117.0` 从远端逐个下载复核并退出码 0，输出 `v0.117.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`；详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版为纯 Python / 文档变更，无 C++ 原生源码改动，零 SolidWorks 调用，无需重编 `creo_worker.exe`。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.117.0-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.117.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.117.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `8c55245930ac27dbace8ffcfbccd3be3ca110abfd9bb0d4d905c99cf24660dfc`） |
| `MCP_CREO_MechDog-0.117.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-369 | BUG | 部分交付（0.117.0 离线子项） | 0.117.0 | v0.117.0 | `crosscad/__main__.py` 阻断 `normalize-creo` 失败时写残图；`exporter.py` 剥离 `coord_sys` 伴生系统中心线 `e1`/`e2`、`revolve.axis` 对齐复用共线用户中心线、放开全部非对称切除 `std_direction` 兜底与 `GAP_MIXED_TWO_SIDED_EXTRUDE`、修正 `_safe_edge_anchor` 整圆/圆弧口径、装配图补 `"source_cad": "creo"`、`normal_flipped_vs_datum`、前向兼容 `up_to.face`/`full_round`/`mirror` 与 `feature_map`/`intent_accounting`。`hop0` 4 样本离线回放与单测通过；待阶段 1B C++ 原生采样与实机。 |
| BUG-370 | BUG | 部分交付（0.117.0 离线子项） | 0.117.0 | v0.117.0 | `sheetmetal_map.py` 与 `surface_exchange.py` 兼容合法面内旋转右手正交 XY 帧及非几何元数据（`eid`/`ref`/`constraints`/`dimensions`/`sketch_mode`），并保持 `revolve.axis` 局部坐标与既有负例守卫。`hop0` 4 样本离线回放（`rt_sheet_metal`/`rt_surface_fill`/`rt_surface_revolve`）与单测通过；待 Creo 10 实机闭环。 |
| FEAT-257 | FEAT | 部分交付（0.117.0 离线子项） | 0.117.0 | v0.117.0 | 新增 `crosscad/analysis_doc.py`（`creo-analysis/1` 单文件分析信封、`detail="standard"|"forensic"`、`payload_sha256`、残图 `ir.graph=null`、确定性中文摘要、装配闭包/DAG 环校验、`verify_analysis_baseline`），`profile.py` 禁用伴生文件探测，`tools_model.py` `creo_execute_ir` 内联解包并离线拒收 `IR_INVALID_ANALYSIS_ENVELOPE`（维持 `compact=20` 与原签名），CLI 新增原子写/严格解析与 `export-analysis`/`inspect-analysis`/`preflight`。单测通过；待 Creo 10 隔离实机与副本改型联动。 |

## 离线验收证据

1. **真实 `hop0` 历史样本离线回放**（`D:/crosscad_p5_runtime/v01122_sw02611_work/step4_v2/hop0`）：
   - `feat235_plate` [1.0/1.1]：通过（剔除系统轴 4 条）。
   - `rt_sheet_metal` [1.0/1.1]：通过（剔除系统轴 2 条）。
   - `rt_surface_fill` [1.0/1.1]：通过（剔除系统轴 2 条）。
   - `rt_surface_revolve` [1.0]：按预期 `EXPORT_GAP: ['GAP_EXT_PRECONDITION_FAILED']`；[1.1]：通过（剔除系统轴 2 条）。
2. **定向单测与规范检查**：
   - 新增 `tests/unit/test_crosscad_offline_reverse_ir.py` 等 9 个相关测试模块 72/72 通过；`ruff format`/`ruff check` 0 问题；`tools/check_doc_links.py`、`tools/check_doc_drift.py` 与 `tools/check_backlog_counts.py` 均通过。
3. **发版门禁**：全量 `tools/test_unit.py`（发布提交 `0e645d1feb05e60bab79fae248de777d9de6e3d8`，`run_id=5faa580d92a544c492a2a4e8653153cb`，源码指纹 `4b04b9f54cd365cab08da1b608b5d31d26e8bcb6d7517cc490ab086c0d1f6599`，工作区因 10 项既有未跟踪 `.md` 文件标记 `dirty=true`，`6175` 项运行 / `14` 项跳过 / `0` 失败 / `0` 错误）与 `CLEAN_TREE_SMOKE_MODULES` 5 套件源码包解压冒烟（`tools/package.py` 内实跑）均已通过。

## 已知边界与未测范围

- 开放台账为 5 项：`FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项，以及 `BUG-369`、`BUG-370`、`FEAT-257` 三项部分交付项。
- 阶段 1B C++ 原生改造未在本版执行（`native/` 零改动，未重编 `creo_worker.exe`）：`ProSectionEntityReferenceGet` 原生标记、圆角/倒角/抽壳历史优先采样、被吞并面切除历史 `world_extent_along_zdir_mm`、`PRO_E_SEC_USE_SKETCH`。
- 阶段 2 原生 `up_to_surface`/`full_round`/`mirror` 提取、重叠多环 `region_anchors` 与挖掘机 5 零件 Creo 10 实机往返未在本版执行。
- 阶段 3/4 Creo 10 隔离目录单文件/多文档装配实机与 `creo_set_dimensions` 副本改型联动未在本版执行。
- 全量 56 场景黑盒本轮未重跑；本版全程零 SolidWorks 调用。
