# RELEASE-0.128.4 发布记录

- **版本**：`0.128.4`（PATCH）- 上一版本：`0.128.3`（Tag `v0.128.3`，Commit `7751b07a16f929900587fc6049affa2221a11f8b`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.4
- **远端核对状态**：已发布并完成远端四附件验证（Release `500367928`，发布时间 `2026-12-28T04:51:40Z`，Tag `v0.128.4` 指向 `8b07641389b92e749b02e374bce4d60fec5c9f5b`；`tools/check_release_assets.py --tag v0.128.4` 退出码 0，四附件 ID/大小与两个 ZIP SHA256 已回填至 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md) 的 `### v0.128.4 发布后核对`）。
- **原生构建**：纯 Python / 测试 / 文档变更，无需重编 `creo_worker.exe`。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.4-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.4-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.4-seed-library.zip`（确定性 SHA256 `71481249a014e661c2f45ed99524ef1b59607df9934da2abe7d82986db88201c`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.4-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| DEV-147 | DEV | 已完成（0.128.4 交付） | 0.128.4 | v0.128.4 | `mate_map.py` 新增并导出 `enrich_mate_anchors_from_inspections`（补齐 `cylinder` `radius`/`dir` 与 `plane` `normal`）。Creo 10 `sw_flanged_bushing_assembly`（`volume_rel=2.65e-12`）与 `sw_multi_mate_bracket_assembly`（6 类配合，`volume_rel=1.25e-8`）均 `PASS_CORE_STRICT`。 |

## 相对上一正式包核对（上一版本：0.128.3）

| 项目 | 上一版（0.128.3） | 本版（0.128.4） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | 未改 | 未改 | 纯 Python 变更，沿用 `0.128.0` worker |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

- 全量单测通过：已于干净隔离 LF 发布工作树 `D:\my\.wt-creo-0.128.4`（commit `8b076413`，`dirty=false`）运行 `tools/test_unit.py` 并通过 `tools/package.py --unit-report` 绑定核验（`run_id=32dba7aeed4f4d06932d06143c32dc61`，`tests_run=6346`，`failures=0`，`errors=0`，`skipped=22`，`success=true`）。
- 台账与开放范围：`DEV-147` 已移入 `docs/BACKLOG_COMPLETED.md`，`docs/BACKLOG.md` 开放项维持 **3** 项（`FEAT-123`、`FEAT-032`、`FEAT-257`）。
- 未测范围：发版阶段未重跑 Creo 9/12.4 对照与全量 56 场景公开黑盒。
