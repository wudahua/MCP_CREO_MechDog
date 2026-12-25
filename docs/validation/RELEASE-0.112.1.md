# 发布记录：MCP_CREO_MechDog 0.112.1

- **版本**：`0.112.1`（PATCH）
- 上一版本：0.112.0（Tag `v0.112.0`，Commit `06e741dc2e4b42c1f4d664c8420a7e55b89748b9`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.1
- **远端核对状态**：已于 2026-12-25 通过 `tools/check_release_assets.py --tag v0.112.1` 下载并核对四附件与 Release 正文自证（`remote_verification = "verified"`，详见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版无 C++ 原生源码变更；实机验证期间因 `loader fingerprint` 归一化判定重新编译并加载了本地 `creo_worker.exe` / `loader.dll` / `callback.dll`（不随源码包分发）。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.112.1-source.zip` | 源码包（摘要记在同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.112.1-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.112.1-seed-library.zip` | 12 枚内置混合种子库（SHA256 `5ef1bbebb598bc74b4060d4735641ab08a2572c7171266b3957b9bb1651afd4e`） |
| `MCP_CREO_MechDog-0.112.1-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-101 | FEAT | 已关闭 | 0.112.1 | v0.112.1 | 完成 Creo 10 常驻回调 DLL（`readiness=ready`/`live_identity_verified`）实机多边界混合、曲率测量、`thicken` 实体化闭环（`tools/live_tests/test_feat101_resident_panel_live.py` 全绿）及 `creo_surface_loft` `boundary_conditions` 参数注解修复；`Probbl.h` G2 `curvature` 上限与 Creo 10 `Extract=-18` 边界保持 Fail-Closed 并明文固化。 |

## 实机验收证据（Creo Parametric 10.0.0.0，`release_numeric=42`）

1. 常驻回调身份：`creo_callback_status()` 返回 `readiness="ready"`、`reason="live_identity_verified"`、`protocol=4`、`loader_abi=2`、`contract="resident-panel-selection-v4-ticketed-mm"`、`resident_panel.runtime_ready=true`。
2. `tools/live_tests/test_feat101_resident_panel_live.py`（退出码 `0`，全部 `saved_file_reloaded_and_verified=true`）：
   - 场景 1a：2 截面无导线（`job_id=2f09881b292a4839aa8d875e61c5ebc9`，`2117.919 mm²`）vs 2 截面 + 2 弯曲导线（`job_id=4ab11b220472452796e54498441011bc`，`2790.208 mm²`，`Δarea=+672.289 mm²`，`precheck.blocking=false`）；3 截面平滑 + 2 弯曲导线（`job_id=a4d569737b24464a9bc5a5b4185e6f9f`，`feature_id=75`，`quilt_id=81`，`2854.707 mm²`）。
   - 场景 1b：`tangent` `stretch∈[0.5, 1.5, 3.0]` 校验通过；已完成特征 `creo_dump_feature_tree`（`job_id=a204d34123bb4e3ab44ee381fe414485`）实测返回 `toolkit_code=-18`；`resident_panel` 拒绝 `boundary_conditions`、`element_tree` 拒绝 `release_numeric=42`（零新作业）。
   - 场景 2：`creo_measure_surface_curvature`（`job_id=d193193e9b4a46e0b7194ef8fcfeb56f`，144 点，`max_abs_curvature_per_mm=0.033298`，`min_curvature_radius_mm=30.0322 mm`）→ `thicken(2.0, symmetric)`（`job_id=5703ab9ec63b4256ba980a6de5018dc9`，`V=5710.173 mm³`，理论 `area×2=5709.415 mm³`，`rel_err=0.00013`）。
   - 场景 3：G2 `curvature`、`normal`、导线 `tangent`、`stretch=0.0`/`5.5` 与 MCP 入口 `curvature`/`stretch=6.0` 全部在提交前精准 Fail-Closed 拒收（`new_jobs_created=0`）。
3. 离线门禁：`tools/dev_check.py` 全量单元测试通过（0 失败 0 错误，Ruff 0 问题、clang-format 0 未格式化）；`tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_release_records.py --version 0.112.1` 全部退出码 0（随发布绑定报告详见 `main` 上 POSTCHECK 回填）。

## 已知边界与未测范围

- 开放台账仅余 2 项受 PTC SDK 硬边界阻塞的保留项：`FEAT-123`（`PRO_FEAT_THREAD`）、`FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）。
- Creo 10 对已完成边界混合特征仍拒绝 `ProFeatureElemtreeExtract`（`-18`），`boundary_conditions.tangent` + `stretch` 仅在支持元素树提取的宿主（如 Creo 12.4）可用；G2 `curvature` 与导线 `tangent` 受 `Probbl.h` 上限限制保持 Fail-Closed。
- 未在 Creo 9 / Creo 12.4 重复实机验证（按 `DEV-140` 验收口径）。
