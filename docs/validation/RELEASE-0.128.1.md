# RELEASE-0.128.1 发布记录

- **版本**：`0.128.1`（PATCH）- 上一版本：`0.128.0`（Tag `v0.128.0`，Commit `e9bf064d3658bd2687c0536161280fc0c2513d8b`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.1
- **远端核对状态**：已发布并完成远端四附件验证（Release `500238105`，发布时间 `2026-12-28T02:03:11Z`，Tag `v0.128.1` 指向 `282de09daabd2a0c304bbc3976c20553f9f499ef`；`tools/check_release_assets.py --tag v0.128.1` 退出码 0，四附件 ID/大小与两个 ZIP SHA256 已回填至 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md) 的 `### v0.128.1 发布后核对`）。
- **原生构建**：纯 Python / 测试 / 文档变更，无需重编 `creo_worker.exe`。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.0`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.1-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.1-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.1-seed-library.zip`（确定性 SHA256 `9d7755e1d420038c2b8d91f1b8e4f54b957757a3ebf81ba78f836056bb37abf0`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.1-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-387 | BUG | 已完成（0.128.1 交付） | 0.128.1 | v0.128.1 | `compiler.py` 将 `circular_pattern.equal_spacing` 缺省值改为 `True`（显式 `false` 仍走 `increment_deg`）；两套 4 孔法兰离线编译确认输出 `full_circle=True`。回归单测 `test_circular_pattern_equal_spacing_defaults_true_bug387` 通过。 |
| BUG-388 | BUG | 已完成（0.128.1 交付） | 0.128.1 | v0.128.1 | `compiler.py` `_compile_sweep_into` 放开 `sweep.sketch` 必须紧邻 `sweep`（`pos - 1`）旧限制，仅要求前序声明且不等于 `path`。`core_sweep_non_adjacent_sketch` L2 编译通过。回归单测通过。 |
| DEV-145 | DEV | 已完成（0.128.1 交付） | 0.128.1 | v0.128.1 | `crosscad/__main__.py` `_run_conformance_adapter` 在 L2 对纯固定位姿装配路由至 `compile_assembly_fixed`（确定性占位 `model_id` 注册表），保留单件入口 FEAT-250 拒收口径。38 夹具 L1 15/23、L2 14/1/23 符合预期。 |

## 相对上一正式包核对（上一版本：0.128.0）

| 项目 | 上一版（0.128.0） | 本版（0.128.1） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | 已重编（`0.128.0`） | 未改 | 纯 Python 变更，沿用 `0.128.0` worker，升级后重启 MCP 服务即可 |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

- 全量单测通过：已于干净隔离 LF 发布工作树 `D:\my\.wt-creo-0.128.1`（commit `282de09d`，`dirty=false`）运行 `tools/test_unit.py --report` 并通过 `tools/package.py --unit-report` 绑定核验（`run_id=2b903f1254ba49e8b516ff34faf269fb`，`tests_run=6340`，`failures=0`，`errors=0`，`skipped=22`，`success=true`）。
- 台账与开放范围：`BUG-387`、`BUG-388`、`DEV-145` 已移入 `docs/BACKLOG_COMPLETED.md`，`docs/BACKLOG.md` 开放项维持 **3** 项（`FEAT-123`、`FEAT-032`、`FEAT-257`）。
- 未测范围：发版阶段未重跑 Creo 9/12.4 对照与全量 56 场景公开黑盒；Creo 10 跨端 6+1 实机回放与 2 套 `handoff/creo/` 原生导出将于发版重启服务后立即执行并随 CrossCAD-IR PR 提交。
