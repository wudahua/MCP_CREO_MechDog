# RELEASE-0.144.0 发布记录

上一版本：0.143.0（提交 `803c50b1de8bd2112ab84ed9f3eff68cbaada496`）。本版 **0.144.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（surface_quality.cpp、surface_quality_core.h、point_probe.cpp、assembly_constraints.cpp、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-282`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.144.0

- `MCP_CREO_MechDog-0.144.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.144.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.144.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.144.0-seed-library.zip.sha256`。种子包 SHA256 为 `1ae6536126104ad76e8505c15f0c913dbda3134639730c19e05515ce2f84ea20`。

2026-12-31 已验证 Release 505147502 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.144.0 --version 0.144.0` 为 exit 0）。官方全量单测 6770 项、跳过 18 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-282 | FEAT | 已完成（0.144.0 交付） | 0.144.0 | v0.144.0 | 原生曲面定点/射线求值与法向标架、装配配对最小间隙防浮空体检、JPEG 局部聚焦预览与 PS5 V5.2 法向贴合 23 件总装验收；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.143.0` 的交付边界：交付并归档 FEAT-282：新增原生曲面定点/射线求值与局部法向标架查询（实体面与面组 Quilt，未命中/歧义 Fail-Closed）、装配指定组件对最小间隙防浮空体检（返回 min_distance_mm 与 ok/too_close/floating_gap）、JPEG 预览局部聚焦取景（focus_box_mm/focus_components/padding_ratio 与视图纯旋转恢复回读），并完成 PS5 DualSense V5.2 按真实曲面法向倾斜嵌合的 23 件实体总装实机验收（Creo 10 ProFit 干涉 0 对、14 对关键间隙 0.30–0.50 mm 全部 ok）。 含 C++ 原生变更（surface_quality.cpp、surface_quality_core.h、point_probe.cpp、assembly_constraints.cpp、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
