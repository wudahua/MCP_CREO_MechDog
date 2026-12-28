# RELEASE-0.128.3 发布记录

- **版本**：`0.128.3`（PATCH）- 上一版本：`0.128.2`（Tag `v0.128.2`，Commit `dffd7e95574e7901829c83a8c281c4c5c3728ccf`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.3
- **远端核对状态**：已发布并完成远端四附件验证（Release `500333452`，发布时间 `2026-12-28T04:05:41Z`，Tag `v0.128.3` 指向 `7751b07a16f929900587fc6049affa2221a11f8b`；`tools/check_release_assets.py --tag v0.128.3` 退出码 0，四附件 ID/大小与两个 ZIP SHA256 已回填至 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md) 的 `### v0.128.3 发布后核对`）。
- **原生构建**：纯 Python / 测试 / 文档变更，无需重编 `creo_worker.exe`。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.3-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.3-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.3-seed-library.zip`（确定性 SHA256 `65014f1d1884a6fa995f05e250c08bfd971c24d023aaf0f492818b87c802c1ea`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.3-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-392 | BUG | 已完成（0.128.3 交付） | 0.128.3 | v0.128.3 | `compiler.py` `_profile_local_center_2d` 补齐 `ellipse` 与 `cx`/`cy` `rectangle` 中心提取。Creo 10 `catia_loft_combine_adapter`（免回调种子放样路线）`PASS_CORE_STRICT`（`volume_rel=2.25e-6`）。 |
| BUG-393 | BUG | 已完成（0.128.3 交付） | 0.128.3 | v0.128.3 | `compiler.py` 为 `rib` 支持 `symmetric` 别名并将法向/CATIA 默认垂直筋降级为原生薄壁 `extrude(depth_type="to_next")`。Creo 10 `catia_shelled_rib_bracket` `PASS_CORE_STRICT`（`volume_rel=6.57e-10`）。 |
| DEV-146 | DEV | 已完成（0.128.3 交付） | 0.128.3 | v0.128.3 | 升锁 `crosscad-ir@v1.2.1`，`mate_map.py` 新增 `enrich_cylinder_anchors_from_inspections`。Creo 10 `catia_block_pin_assembly` 5/5 节点含原生约束 `PASS_CORE_STRICT`（`volume_rel=2.18e-9`）。 |

## 相对上一正式包核对（上一版本：0.128.2）

| 项目 | 上一版（0.128.2） | 本版（0.128.3） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | 未改 | 未改 | 纯 Python 变更，沿用 `0.128.0` worker |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

- 全量单测通过：已于干净隔离 LF 发布工作树 `D:\my\.wt-creo-0.128.3`（commit `7751b07a`，`dirty=false`）运行 `tools/test_unit.py` 并通过 `tools/package.py --unit-report` 绑定核验（`run_id=230c4431628c4472a5ccf23a7356c29f`，`tests_run=6345`，`failures=0`，`errors=0`，`skipped=22`，`success=true`）。
- 台账与开放范围：`BUG-392`、`BUG-393`、`DEV-146` 已移入 `docs/BACKLOG_COMPLETED.md`，`docs/BACKLOG.md` 开放项维持 **3** 项（`FEAT-123`、`FEAT-032`、`FEAT-257`）。
- 未测范围：发版阶段未重跑 Creo 9/12.4 对照与全量 56 场景公开黑盒；未在常驻回调加载态重测 `creo_loft` 直插路径。
