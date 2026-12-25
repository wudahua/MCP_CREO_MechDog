# 发布记录：MCP_CREO_MechDog 0.112.0

- **版本**：`0.112.0`（MINOR）
- 上一版本：0.111.0（Tag `v0.111.0`，Commit `5a94104bf9c5b1fcc8f2ceff6174504620123dfb`）
- **发布日期**：2026-12-25
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.112.0
- **远端核对状态**：已于 2026-12-25 通过 `tools/check_release_assets.py --tag v0.112.0` 下载并核对四附件与 Release 正文自证（`remote_verification = "verified"`，详见 `docs/development/RELEASE-POSTCHECK-2026-11-07.md`）。
- **原生构建**：本版无 C++ 原生变更，复用 `v0.111.0` 已编译 `build/creo_worker.exe`（SHA256 `4b591f6726181449fad8d2b02a2027fc76089819b05033db3702785013c44bb4`）。

## 四件发布附件

| 附件 | 说明 |
| --- | --- |
| `MCP_CREO_MechDog-0.112.0-source.zip` | 源码包（SHA256 摘要见其同名 `.sha256` sidecar 文件，不写入冻结源码包内） |
| `MCP_CREO_MechDog-0.112.0-source.zip.sha256` | 源码包 SHA256 sidecar |
| `MCP_CREO_MechDog-0.112.0-seed-library.zip` | 12 枚内置混合种子库（SHA256 `81422978c32d0d6c37442c21a3f6a9a8195e60461235614d736dccd3f49aab1a`） |
| `MCP_CREO_MechDog-0.112.0-seed-library.zip.sha256` | 种子库 SHA256 sidecar |

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-021 | FEAT | 已关闭 | 0.112.0 | v0.112.0 | `creo_cancel_job(auto_recover=..., reason=...)` 补齐热守护终止、`toolkit.lock` 非阻塞探测、`channel_recovery` 回执与安全回收未保存模型；Creo 10 实机取消 `9a92c6d4` 零僵尸且后续建模 `d4f4b889` 一次通过（`V=24000.0 mm³`）。 |
| FEAT-236 | FEAT | 已关闭 | 0.112.0 | v0.112.0 | 按 D19 退场 `creo_execute_ir` 旧 `creo-ir/1.0` 路由（离线拒收 `IR_SCHEMA_VERSION_REMOVED`），迁移黑盒 `s04`/`s30` 至 `crosscad-ir/1.0`；177/177 `test_crosscad_*.py` 与 Creo 10 实机 `158bbb28`（`V=5974.25 mm³`）通过。 |
| FEAT-181 | FEAT | 已关闭（评估结项） | 0.112.0 | v0.112.0 | 核查 Creo 10/13.4 SDK `ProElemId.h:3973-3986` 证实无 `ProHelicalSweep.h`/特征类型宏/枚举定义，正式结项维持已过 `s21`/`BUG-330` 实机验收的 `helical_sweep` 路线。 |

## 实机验收证据（Creo Parametric 10.0.0.0，`release_numeric=42`）

1. `tools/live_tests/test_v0112_phase4_live.py`（全部 `saved_file_reloaded_and_verified=true`）：
   - `FEAT-021`（运行中取消 + 恢复 + 后续建模）：取消 `job_id=9a92c6d4ec3c4624ab32a40db47f795e`（`zombie_workers=0`、`toolkit_lock_free=true`、`auto_reconcile_action=abandon_new`），紧接着提交 `job_id=d4f4b889a68d472ca7fa926f533dc849` 一次通过（`V=24000.00 mm³`）。
   - `FEAT-236`（D19 退场与 `crosscad-ir/1.0` 实机）：`creo-ir/1.0` 离线拒收 `IR_SCHEMA_VERSION_REMOVED`，`crosscad-ir/1.0` 实机 `job_id=158bbb2835204011b8b7c3d3b88c39ce` 通过（`V=5974.25 mm³`）。
2. `tools/blackbox/` 全量 56 场景：**56/56** 全部通过（`run_id=2e4bb1` 54/56，修复 `contour_union` 单点外切圆守卫后 `run_id=66157b` `s28`/`s36` 2/2 通过，全部 `saved_file_reloaded_and_verified=true`）。
3. 离线门禁：`tools/dev_check.py` 全量单元测试通过（0 失败 0 错误，Ruff 0 问题、clang-format 0 未格式化）。

## 已知边界与未测范围

- 开放台账仅余 3 项受 PTC SDK 硬边界约束的保留项：`FEAT-123`（`PRO_FEAT_THREAD`）、`FEAT-032`（`PRO_GENPAT_CRV_DRIVEN`）、`FEAT-101`（`Probbl.h` G2 曲率与 `resident_panel` 实机联调）。
- 未在 Creo 9 / Creo 12.4 重复实机验证（按 `DEV-140` 验收口径）。
