# RELEASE-0.158.0 发布记录

上一版本：0.157.0（提交 `cfa6c2a6ecdf0507067731e4361e44ba39898554`）。本版 **0.158.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_coordinates.cpp、native/sketch_solver.cpp、native/geometry_selectors.cpp、native/geometry_selectors_filter.cpp、native/import_geometry.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-303`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.158.0

- `MCP_CREO_MechDog-0.158.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.158.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.158.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.158.0-seed-library.zip.sha256`。种子包 SHA256 为 `1146c5d795dee4c916f64803d63f2c7a5646a502fb4de3d831c010c7047403e4`。

2027-01-02 已验证 Release 507615297 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.158.0 --version 0.158.0` 为 exit 0）。官方全量单测 6994 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-303 | FEAT | 已完成（0.158.0 交付） | 0.158.0 | v0.158.0 | 升锁 CrossCAD-IR@v1.5.0（Profile 1.5.0 frozen），交付 RFC-004 P0-1a/P0-1b/P0-2/P0-3/P0-4/P1-3 编译/导出/原生执行能力（L1/L2 70/70，Creo 10 实机 L3 6/6 + L4 2/2 通过，CrossCAD-IR PR #144 已合入）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.157.0` 的交付边界：合入 PR #52（FEAT-303 / CrossCAD-IR RFC-004 Profile 1.5.0 正式升锁）：统一锁定 crosscad-ir @ v1.5.0（Profile 1.5.0 frozen，d276d28），支持 P0-1a 拔模外切、P0-1b 非对称双侧/不等厚双向薄壁组合降级、P0-2 纯净 2D 选区锚点、P0-3 草图 virtual_sharp 虚拟交点与漂移回滚删点、P0-4 full_loop/adjacent_normals 整圈选边、P1-3 base_brep 混合基座导入及 P1-1/P1-2b 诚实 GAP 拒收，官方 L1/L2 70/70 与 Creo 10 实机 L3 6/6 + L4 2/2 闭环（CrossCAD-IR PR #144 已合入）。 含 C++ 原生变更（native/generic_api.h、native/generic_sketch.cpp、native/sketch_coordinates.cpp、native/sketch_solver.cpp、native/geometry_selectors.cpp、native/geometry_selectors_filter.cpp、native/import_geometry.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
