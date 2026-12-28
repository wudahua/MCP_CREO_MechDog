# RELEASE-0.128.2 发布记录

- **版本**：`0.128.2`（PATCH）- 上一版本：`0.128.1`（Tag `v0.128.1`，Commit `282de09daabd2a0c304bbc3976c20553f9f499ef`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.2
- **远端核对状态**：已发布并完成远端四附件验证（Release `500258396`，发布时间 `2026-12-28T02:29:33Z`，Tag `v0.128.2` 指向 `dffd7e95574e7901829c83a8c281c4c5c3728ccf`；`tools/check_release_assets.py --tag v0.128.2` 退出码 0，四附件 ID/大小与两个 ZIP SHA256 已回填至 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md) 的 `### v0.128.2 发布后核对`）。
- **原生构建**：纯 Python / 测试 / 文档变更，无需重编 `creo_worker.exe`。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.0`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.2-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.2-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.2-seed-library.zip`（确定性 SHA256 `86399c61248d00d00a668cfd6852824998c9d1f5f6fde68374138e4f6a614a03`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.2-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-389 | BUG | 已完成（0.128.2 交付） | 0.128.2 | v0.128.2 | `compiler.py` 使 `solidworks` 来源的 `hole(point, axis, through=True)` 与 `catia` 一样设置 `into_material=True`（`creo` 来源保持 `False`）。Creo 10 `sw_plate_with_hole_fillet` `job=5e32dd2a8c1a4860ae7be6d3b048757d` `PASS_CORE_STRICT`（`volume_rel=3.12e-9`）。 |
| BUG-390 | BUG | 已完成（0.128.2 交付） | 0.128.2 | v0.128.2 | `compiler.py` 将 `var_fillet` 3D `control_points[].point` 先发射 `datum_points` 再传 `datum_point_feature` 对象。Creo 10 `catia_block_with_var_fillet` `job=f236766fd1ab46d583ae7610cbab1ae7` `PASS_CORE_STRICT`（`volume_rel=1.11e-5`）。 |
| BUG-391 | BUG | 已完成（0.128.2 交付） | 0.128.2 | v0.128.2 | `refs_map.py` 将 `kind="circle"`+`near` 边锚点映射为 `edge: {kind: "edge_filter", curve_type: "circle", merge_same_circle: True}`。Creo 10 `sw_revolved_flanged_shaft` `job=99f49ef4c4704de7920677e1694fea52` `PASS_CORE_STRICT`（`volume_rel=7.12e-10`）。 |

## 相对上一正式包核对（上一版本：0.128.1）

| 项目 | 上一版（0.128.1） | 本版（0.128.2） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | 未改 | 未改 | 纯 Python 变更，沿用 `0.128.0` worker |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

- 全量单测通过：已于干净隔离 LF 发布工作树 `D:\my\.wt-creo-0.128.2`（commit `dffd7e95`，`dirty=false`）运行 `tools/test_unit.py` 并通过 `tools/package.py --unit-report` 绑定核验（`run_id=def0b1f9206d4bb0b243ef3b8a731715`，`tests_run=6342`，`failures=0`，`errors=0`，`skipped=22`，`success=true`）。
- 台账与开放范围：`BUG-389`、`BUG-390`、`BUG-391` 已移入 `docs/BACKLOG_COMPLETED.md`，`docs/BACKLOG.md` 开放项维持 **3** 项（`FEAT-123`、`FEAT-032`、`FEAT-257`）。
- 未测范围：发版阶段未重跑 Creo 9/12.4 对照与全量 56 场景公开黑盒。
