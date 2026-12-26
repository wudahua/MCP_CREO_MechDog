# 发布记录：MCP_CREO_MechDog 0.118.0

- **版本**：`0.118.0`（MINOR）
- 上一版本：0.117.0（Tag `v0.117.0`，Commit `0e645d1feb05e60bab79fae248de777d9de6e3d8`）
- **发布日期**：2026-12-26
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.118.0
- **远端核对状态**：已验证（2026-12-26，Release `497887005`；`tools/check_release_assets.py --tag v0.118.0` 从远端逐个下载复核并退出码 0，输出 `v0.118.0: four assets downloaded and verified; both sidecars match; release body self-proof verified`；详情见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版包含 C++ 原生源码变更（`native/ir_source_section.cpp`、`native/ir_source_export.cpp`），已在本机 Creo 10.0.0.0（`release_numeric=42`）重编 `build/creo_worker.exe`（本地 SHA256 `b3ee9947decec8fe2d1a8574a48e5bcc4e3a8649bffc72136f7276a51b38ca31`，`identity_status=verified`，不随源码包分发）。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.118.0-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.118.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.118.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `f36cb77cbd66e68ee93739d11c89fa065c9078cf2ee42d58ec1a2b3315907342`） |
| `MCP_CREO_MechDog-0.118.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-369 | BUG | 部分交付（0.118.0 原生与实机子项） | 0.118.0 | v0.118.0 | C++ `export_ir_source` 升级至 `1.2.0`：接入 `ProSectionEntityReferenceGet`/`coord_sys_pair` 系统轴原生标记、`PRO_E_SEC_USE_SKETCH` 直连父草图、圆角/倒角/抽壳历史态优先采样、被吞并面 `history_after_self` extent 回滚、`depth_to_ref`/`depth_from_ref`、`full_round` 3 面历史与 `mirror` 原生导出。Creo 10 实机 `test_v0118_reverse_ir_live.py` 验证带孔板/回转/`full_round`+`mirror`/`up_to_surface` 全过（均 `saved_file_reloaded_and_verified=true`）；待挖掘机 5 零件实机与重叠多环 `region_anchors`。 |
| BUG-370 | BUG | 已关闭 | 0.118.0 | v0.118.0 | 钣金与曲面自洽回环经 Creo 10 实机闭环：`sheet_metal`（`80×50×2 mm` 重建 `7999.999999999998 mm³`，`job_id=090b7c0389374142b447e08d4bb5195f`）与 `surface_fill`（`job_id=1b558e8c95774d23be3fb4589de8aa16`）导出→归一化→重建全通过（均 `saved_file_reloaded_and_verified=true`）。 |
| FEAT-257 | FEAT | 部分交付（0.118.0 装配修复与实机子项） | 0.118.0 | v0.118.0 | 修复实机暴露的 `analysis_doc.py` 大小写 `child_sources` 查找与 `assembly_map.py` `source.doc_key` 支持；Creo 10 实机通过空目录单文件重建（`e20fbb9050db4d8ab06370f894d7f684`）、副本改参 `R=8→9→8 mm`（`ΔV=-1068.1415022205329 mm³`，`91b73ad4`/`bfb48816`）及 3 文档单文件装配闭包（`27141.592653589785 mm³` 零误差，`430675c0`）；待挖掘机 79 件总装压测。 |

## 实机与离线验收证据

1. **Creo 10.0.0.0 实机 5/5 场景验证**（`tools/live_tests/test_v0118_reverse_ir_live.py`，均 `saved_file_reloaded_and_verified=true`）：
   - Case 1（阶段 1B+3 隔离带孔板）：`src=373e8e1b172a441d8c421125dea29c0d` → `export=8e3d9ba8c40e4070823faa735317eaea` → `rebuild=e20fbb9050db4d8ab06370f894d7f684`；`exporter_version="1.2.0"`、`PRO_E_SEC_USE_SKETCH` × 3、圆角 `history_sample`、`coord_sys_pair` × 12、`baseline_verdict="geometry_equivalent"`。
   - Case 2a/2b/2c（阶段 2 回转/`full_round`+`mirror`/`up_to_surface` 独立复跑通过）：回转（`56a11fee`→`3dc66b46`、`geometry_equivalent`）；`full_round` 3 面历史 + `mirror(part)`（`fc51568f`→`d4cdae76`→`7a6ea1f7`、`geometry_equivalent`）；`up_to_surface`（`be843c1a`→`677fb5dd`、`depth_to_ref_count=1`、`history_sample`、`normalize_ok=true`）。
   - Case 3（`BUG-370` 钣金与曲面填充往返）：`sheet_metal` `80×50×2 mm`（`60fba194`→`1e240998`→`090b7c03`，`doc_valid=true`，`7999.999999999998 mm³`）；`surface_fill`（`a833bb97`→`a646ae4e`→`1b558e8c`，`normalize_ok=true`）。
   - Case 4（阶段 4 参数化改参闭环）：带孔板 `d25` 改孔 `R=8→9→8 mm`（`bc437876`→`91b73ad4`→`bfb48816`），实测 `ΔV=-1068.1415022205329 mm³`（理论 `-1068.1415022205297`，误差 `3.2e-12 mm³`），恢复原值逐位一致 `75978.76140340505 mm³`。
   - Case 5（阶段 4 单文件 3 文档装配闭包）：`src_asm=22d879a6` → `export=fbf1818b` → 2 子件内嵌重建 → `rebuilt_asm=430675c0`，源/重建总体积均 `27141.592653589785 mm³`。
2. **离线检查**：新增 `Stage1BAndStage2NativeShapesTests`，`ruff`/`clang-format`/`check_doc_links.py`/`check_doc_drift.py`/`check_backlog_counts.py` 均通过。
3. **发版门禁**：全量 `tools/test_unit.py`（发布提交 `2735d07db1964ca3306bb2378277e80f9532b0de`，`run_id=aa0c2ed301d6412d94803530674ee41d`，源码指纹 `b0d944c95f9e9e72fc83fd27acfc6027e46cf67bbddb1d11abf1334a133cfa5f`，工作区因 10 项既有未跟踪 `.md` 文件标记 `dirty=true`，`6177` 项运行 / `14` 项跳过 / `0` 失败 / `0` 错误）与 `CLEAN_TREE_SMOKE_MODULES` 5 套件源码包解压冒烟（`tools/package.py` 内实跑）均已通过。

## 已知边界与未测范围

- 开放台账为 4 项：`FEAT-123`（`PRO_FEAT_THREAD`）与 `FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）两项 PTC SDK 硬边界保留项，以及 `BUG-369`、`FEAT-257` 两项部分交付项。
- 挖掘机 5 零件（含 130 节点车架）及 79 件 `exc_undercarriage_asm` 真实工业件全量重导出与实机直通未在本版执行；重叠多环 `region_anchors` 采样尚未实现。
- Windows 下极短间隔连跑时 `toolkit-channel.json` 偶发 `[WinError 5]` 锁竞争（单独复跑 Case 2 一次性通过）。
- 全量 56 场景黑盒本轮未重跑；本版全程零 SolidWorks 调用。
