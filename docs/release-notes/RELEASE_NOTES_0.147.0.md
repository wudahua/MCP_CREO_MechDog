# MCP_CREO_MechDog 0.147.0

上一版本：0.146.0（提交 `6ba1d7d93c69b5a7c08f841d9f137521ea31b678`）。本版 **0.147.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/geometry_selectors.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `BUG-418`、`BUG-419`、`FEAT-287`。

- tools/package.py 源码包白名单补齐 examples/**/*.py/*.md 与 tests/unit/fixtures/ 夹具，并在 smoke_test_unpacked_archive 增加全量 tests/unit/test_*.py 导入闭包门禁与面板夹具冒烟（`BUG-418`）。
- crosscad/mate_map.py validate_mate_anchor 新增 circle 锚点分支，coincident/concentric 编译为 insert 同轴圆柱约束，混用或缺少半径/方向时显式拒绝不静默降级为平面（`BUG-419`）。
- creo_execute_plan 新增顶层 dry_run 离线预检（含缓存面片 bbox 预检），原生 geometry_selectors.cpp 增加 bbox_rejected_surfaces 精确越界诊断并同步文档，完善 session_assembly 分页字段、质量属性/新建装配文档说明、last_write_job/last_read_job 追溯及 endpoint_welding 退化线段邻接弧漂移告警（`FEAT-287`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.147.0.md)。
