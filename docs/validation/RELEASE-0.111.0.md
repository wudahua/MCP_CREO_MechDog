# 发布记录：MCP_CREO_MechDog 0.111.0

- **版本**：`0.111.0`（MINOR）
- 上一版本：0.110.0（Tag `v0.110.0`，Commit `321becbd1efd60f5296be7bf3d9cee3d22e6e196`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.111.0
- **远端核对状态**：已于 2026-12-25 通过 `tools/check_release_assets.py --tag v0.111.0` 下载并核对四附件与 Release 正文自证（`remote_verification = "verified"`，详见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：重编 `build/creo_worker.exe`（SHA256 `4b591f6726181449fad8d2b02a2027fc76089819b05033db3702785013c44bb4`），`blend_loader` / `blend_callback` 协议与注册路径未变。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.111.0-source.zip` | 源码包（SHA256 摘要见其同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.111.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.111.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `0dea011997f85b2ed0bfcda04908379cc1ff82bf934c9e263362cc096a5a0961`） |
| `MCP_CREO_MechDog-0.111.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-040 | FEAT | 已关闭 | 0.111.0 | v0.111.0 | `round` 新增 `variable_radii` + `transitions`（`PRO_ROUND_TYPE_VARIABLE` + `ProEdgeXyzdataEval` 自动参考基准点）；Creo 10 实机 `3d37a045` R2→R6→R2 变半径圆角 `ΔV=-297.32 mm³` 与黑盒 `s15`–`s18`/`s46`–`s49` 全通过。 |
| FEAT-013 | FEAT | 已关闭 | 0.111.0 | v0.111.0 | 工程图新增剖视图（`ProXSectionPlanarCreate` + `ProDrawingView2DSectionSet`）、局部放大图（`ProDrawingViewDetailCreate`）与装配自动 BOM（`drawing_table.bom_model`）；Creo 10 实机 `0275cb1d` + PDF 导出与黑盒 `s56` 全通过。 |
| FEAT-124 | FEAT | 已关闭 | 0.111.0 | v0.111.0 | 装配新增多实例同源零件冻结快照复用缓存（`reuse_snapshot=true`）与 `reload_components` 去重零漂移校验；Creo 10 实机 `b54cd390`（10 实例 `5.89 s`）+ `330de02a`（`V=10000→15000 mm³`）与黑盒 `s22`–`s23`/`s52`–`s53` 全通过。 |
| FEAT-119 | FEAT | 已关闭 | 0.111.0 | v0.111.0 | 钣金折边新增角部让空 `corner_relief`（`PRO_E_SMT_CORNER_RELIEF`）；Creo 10 实机 `0aab09b2` 首壁→双相邻折边+角部让空+斜接切口→下游切除→展平/折回闭环（`V=13265.91 mm³`）与黑盒 `s24`/`s55` 全通过。 |

## 实机验收证据（Creo Parametric 10.0.0.0，`release_numeric=42`）

1. `tools/live_tests/test_v0111_phase3_live.py`（全部 `saved_file_reloaded_and_verified=true`）：
   - `FEAT-040`（变半径圆角 R2→R6→R2）：`job_id=3d37a045ac804825b5b24ec53505ee17`，`V=72000.00→71702.68 mm³`（`ΔV=-297.32 mm³`）
   - `FEAT-124`（10 实例同源冻结快照复用 + 去重重载）：`job_id=b54cd390e24e49d299a4fad4ca189615`（`5.89 s`）+ `job_id=330de02a07624786bb87fb52e99e5431`（`V=10000.00→15000.00 mm³`）
   - `FEAT-013`（工程图剖视图 + 局部放大图 + 装配自动 BOM + PDF 导出）：`job_id=0275cb1d9a954d029ddca44a2f1f09bf`
   - `FEAT-119`（钣金首壁 + 双相邻折边含 `corner_relief`/`miter_cuts` + 下游切除 + 展平/折回）：`job_id=0aab09b299c542dca1cc28784bb29e78`，`V=13265.91 mm³`
2. `tools/blackbox/`：17 项关联场景（`s15`–`s18`/`s22`–`s24`/`s46`–`s50`/`s52`–`s56`）全部通过（`run_id=578c00` 16/17 + `run_id=93ddea` `s18` 1/1，全部 `saved_file_reloaded_and_verified=true`）。
3. 离线门禁：`tools/dev_check.py` 全量单元测试通过（0 失败 0 错误，Ruff 0 问题、clang-format 0 未格式化）。

## 已知边界与未测范围

- `FEAT-123`（独立修饰螺纹 `PRO_FEAT_THREAD`）：Creo 10 实机探针（`c18bd18e`/`5d01647f`，`flip=false/true`）按 `ProThread.h` 建树并成功创建特征，但再生后被内核置 `status=6`（`unregenerated`），诚实保留 Fail-Closed（螺纹孔请使用 `hole(standard=...)`）。
- `FEAT-032`（原生曲线驱动阵列 `PRO_GENPAT_CRV_DRIVEN`）：Creo 10 实机探针（`f9fef7ba` 拉伸 leader、`bf1d3f29` 孔 leader）在无交互原点绑曲线上下文下再生仍将 leader 置 `status=6`（`unregenerated`），诚实保留 Fail-Closed（曲线阵列请使用 `curve_array_extrude`）。
- 未在 Creo 9 / Creo 12.4 重复实机验证（按 `DEV-140` 验收口径）。
