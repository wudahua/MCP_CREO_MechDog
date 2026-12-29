# RELEASE-0.132.0 发布记录

上一版本：0.131.2（提交 `d6d56fcf4dcbdeb0d9c5b84e7c38b10a381df899`）。本版 **0.132.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。纯 Python 变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。交付 `FEAT-269`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.132.0

- `MCP_CREO_MechDog-0.132.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.132.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.132.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.132.0-seed-library.zip.sha256`。种子包 SHA256 为 `c5118dc40499541e1997ed465afee4b54833a42023826c10372fccc7e5b7620e`。

2026-12-29 已验证 Release 502174853 的四个附件、两份校验文件及正文。官方全量单测 6478 项、跳过 22 项、0 失败 0 错误，详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-269 | FEAT | 已完成（0.132.0 交付） | 0.132.0 | v0.132.0 | 单圆弧/单槽草图 `autodim` 与点轴 `through_all` 通孔 `both_sides=True` 编译改进，以及 MVP-10 Creo 10 实机 L4 运行器；8/8 任务 16 份回执（6/8 两步全绿，2/8 如实 `geometry_only`/`B_adapter_codec`），CrossCAD-IR PR #64 CI 双绿。 |

## 验证与前版核对

实机证据来自合入分支 `codex/feat269-mvp10-live`（提交 `a8314133`，基于 `0.131.1` 运行时叠加本分支 Python 改动，Creo 10.0.0.0）产出的 16/16 份 `crosscad-edit-trial/0` 回执（上游 CrossCAD-IR [PR #64](https://github.com/wudahua/CrossCAD-IR/pull/64)，提交 `bf4efd6` gate 3.10 / 3.12 双绿；`crosscad_ir.cli edit-trial verify` 16 文件 0 错误、`trials/SUMMARY.md` 60/60 零漂移）。8 项任务 Step 1 全部 `task_satisfied`，其中 6 项（`mvp_02`、`mvp_04`、`mvp_05`、`mvp_06`、`mvp_07`、`mvp_10`）Step 2 清会话无状态二改同样 `task_satisfied`；`mvp_08` 与 `mvp_09` 的 Step 2 如实判为 `geometry_only`（`B_adapter_codec`），未出现 `silent_loss_detected`。

本版相对 `v0.131.2` 不改动 `native/` 与 C++ 源码，无需重编 `creo_worker.exe` 或常驻回调 DLL，`native/third_party` 原字节、回调指纹与注册路径相对 `v0.131.2` 不变（无需重新注册）。未重跑 Creo 12.4 与 Creo 9 实机对照；上游 PR #64 的 `mvp_08`/`mvp_09` Step 2 原生参数关联能力仍未闭合，按已知边界如实披露。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
