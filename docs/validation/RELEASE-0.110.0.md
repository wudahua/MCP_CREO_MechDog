# 发布记录：MCP_CREO_MechDog 0.110.0

- **版本**：`0.110.0`（MINOR）
- 上一版本：0.109.0（Tag `v0.109.0`，Commit `a492bd7d4f431c8ec0474f3f990cc39e52b2340f`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.110.0
- **远端核对状态**：已于 2026-12-25 通过 `tools/check_release_assets.py --tag v0.110.0` 下载并核对四附件与 Release 正文自证（`remote_verification = "verified"`，详见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：重编 `build/creo_worker.exe`（SHA256 `c09f8ab4fcbb8c8285b7928f301374858e040b092815efc1b11d8a707481ff02`），`blend_loader` / `blend_callback` 协议与注册路径未变。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.110.0-source.zip` | 源码包（SHA256 摘要见其同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.110.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.110.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `52c336bb80b2079188e664ece19d764a6beca9317378eb233b90dec5fc6e5977`） |
| `MCP_CREO_MechDog-0.110.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-114 | FEAT | 已关闭 | 0.110.0 | v0.110.0 | `contour_union.py` 混合线/圆/圆弧解析 2D 布尔外环合并 + `feature_state(action="delete")` 默认清理孤立伴随基准面（保留共享与系统基准）；Creo 10 实机 `3b08fb4b`、`b674c1f7`、`360cf954` 与黑盒 `s09`/`s36`/`s42` 全通过。 |
| FEAT-098 | FEAT | 已关闭 | 0.110.0 | v0.110.0 | `mirror(associative=true)` 避开 `PRO_FEATURE` 挂死，以原生回放+`ProRelset` 关系式绑定源/镜像特征及草图活跃尺寸；Creo 10 实机 `cd9b2b15` 修改 `d38: 12→24 mm` 后双侧同步随动（`V=18400→20800 mm³`，`cg_x=0.0 mm`）与黑盒 `s19` 通过。 |
| FEAT-094 | FEAT | 已关闭 | 0.110.0 | v0.110.0 | `import_geometry(mode="add"|"cut"|"new_body")` 接入官方 `ProImportfeatCreate`，配合 `loft_append.py` 实现免常驻回调向已有零件追加 7–8 截面平滑放样（9+ 平滑/7+ 直纹/导线明确 Fail-Closed）；Creo 10 实机 7 截面平滑放样追加 `36000→70393.51 mm³` 与黑盒 `s20`/`s29` 通过。 |
| FEAT-101 | FEAT | 部分交付（保留余项） | 0.110.0 | v0.110.0 | `surface_loft` 扩展 `first_section`/`last_section` `tangent` `stretch∈(0,5]`；G2 `curvature` 与未实测导线切矢依 `Probbl.h` 保持 Fail-Closed，Creo 10 `resident_panel` 实机联调保留在 `BACKLOG.md`。 |

## 实机验收证据（Creo Parametric 10.0.0.0，`release_numeric=42`）

1. `tools/live_tests/test_v0110_phase2_live.py`（全部 `saved_file_reloaded_and_verified=true`）：
   - `FEAT-114a`（圆+矩形耳片解析 2D 布尔）：`job_id=3b08fb4b08724141a38049b89e6357fb`，`V=3266.285 mm³`，`rel_err=0.0`
   - `FEAT-114b`（双圆 8 字解析 2D 布尔）：`job_id=b674c1f7de8f4187bbd0b0ad7e074b8c`，`V=5388.595 mm³`，`rel_err=0.0`
   - `FEAT-114c`（伴随基准面清理）：`job_id=360cf9549d2146e88b063e89dd4dc7ae`，`dp_orphan_removed=true`、`dp_shared_preserved=true`
   - `FEAT-098`（关联式特征镜像）：`job_id=cd9b2b153d30429f921094a9fdab30d8`，`d38: 12→24 mm`，`V=18400.0→20800.0 mm³`，`cg_x=0.0 mm`
   - `FEAT-101`（Creo 10 `element_tree` Fail-Closed 门控 + 自由曲面加厚）：`job_id=6bab0594c22f4b7bba10fd35ebbbf05d`，`V=2781.89 mm³`（注：`resident_panel` 处于 `not_loaded` 状态）
   - `FEAT-094`（7 截面平滑放样免回调追加至既有零件）：`job_id=d943a90003a24fea953e1352fc6d4fcb` + `ProImportfeatCreate`，`V=36000.0→70393.51 mm³`（`+34393.51 mm³`）
2. `tools/blackbox/`（`run_id=e62db2`）：`s09`、`s19`、`s20`、`s29`、`s36`、`s42` 6/6 通过（0 失败，耗时 `46.016 s`）。
3. 离线门禁：`tools/dev_check.py` 全量单元测试通过（0 失败 0 错误，Ruff 0 问题、clang-format 0 未格式化）。

## 已知边界与未测范围

- `FEAT-101`：PTC SDK `Probbl.h` 未提供 G2 `curvature` 连续性枚举（保持 Fail-Closed）；当前 Creo 10 会话未启动 `resident_panel` 常驻回调 DLL，带常驻回调的实机边界混合连续性验证留待常驻 DLL 加载后补跑。
- `FEAT-094`：免常驻回调追加放样受 12 枚内置种子边界约束（直纹 2–6 截面、平滑 2–8 截面、不支持引导线），超限均显式 Fail-Closed 拒绝。
- 未在 Creo 9 / Creo 12.4 重复实机验证（按 `DEV-140` 验收口径）。
