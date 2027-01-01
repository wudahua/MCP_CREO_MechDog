# RELEASE-0.147.0 发布记录

上一版本：0.146.0（提交 `6ba1d7d93c69b5a7c08f841d9f137521ea31b678`）。本版 **0.147.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-418`、`BUG-419`、`FEAT-287`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.147.0

- `MCP_CREO_MechDog-0.147.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.147.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.147.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.147.0-seed-library.zip.sha256`。种子包 SHA256 为 `49475114a63f67458fdaca0bb2dc9a333a41c69fa1c95242516452790161c2d5`。

2027-01-01 已验证 Release 506012693 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.147.0 --version 0.147.0` 为 exit 0）。官方全量单测 6805 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-418 | BUG | 已完成（0.147.0 交付） | 0.147.0 | v0.147.0 | tools/package.py 源码包白名单补齐 examples/**/*.py/*.md 与 tests/unit/fixtures/ 夹具，并在 smoke_test_unpacked_archive 增加全量 tests/unit/test_*.py 导入闭包门禁与面板夹具冒烟；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| BUG-419 | BUG | 已完成（0.147.0 交付） | 0.147.0 | v0.147.0 | crosscad/mate_map.py validate_mate_anchor 新增 circle 锚点分支，coincident/concentric 编译为 insert 同轴圆柱约束，混用或缺少半径/方向时显式拒绝不静默降级为平面；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-287 | FEAT | 已完成（0.147.0 交付） | 0.147.0 | v0.147.0 | creo_execute_plan 新增顶层 dry_run 离线预检（含缓存面片 bbox 预检），原生 geometry_selectors.cpp 增加 bbox_rejected_surfaces 精确越界诊断并同步文档，完善 session_assembly 分页字段、质量属性/新建装配文档说明、last_write_job/last_read_job 追溯及 endpoint_welding 退化线段邻接弧漂移告警；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.146.0` 的交付边界：修复官方源码 ZIP 漏打包 examples/ps5_dualsense/*.py 与 tests/unit/fixtures/ 夹具并新增解压树全量单元测试导入闭包门禁（BUG-418）；修复 CrossCAD 装配 mate_map 缺失 circle 锚点分支导致 coincident(circle, circle) 被静默降级为平面配合的问题（BUG-419）；为 creo_execute_plan 新增顶层 dry_run 离线校验与缓存面片 bbox 预检，在原生 geometry_selectors.cpp 补充 bbox_rejected_surfaces 越界诊断并同步 geometry_selectors.py 文档，同时完善 session_assembly 分页语义字段、质量属性单位说明、creo_new_assembly 新建 model_id 说明、model.json last_write_job/last_read_job 追溯与 endpoint_welding 退化线段邻接弧漂移告警（FEAT-287）。 含 C++ 原生变更（native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
