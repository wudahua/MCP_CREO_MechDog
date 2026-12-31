# RELEASE-0.143.0 发布记录

上一版本：0.142.1（提交 `b634ffed9956b6ad05a934300847b33e25be4d53`）。本版 **0.143.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（appearance.h、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL交付 `FEAT-281`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.143.0

- `MCP_CREO_MechDog-0.143.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.143.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.143.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.143.0-seed-library.zip.sha256`。种子包 SHA256 为 `b9cce6b32ddf85ef113d3909fe064018d2ea2a97c6a0a4a831ee7c6eb6813260`。

2026-12-31 已验证 Release 505018937 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.143.0 --version 0.143.0` 为 exit 0）。官方全量单测 6766 项、跳过 18 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-281 | FEAT | 已完成（0.143.0 交付） | 0.143.0 | v0.143.0 | 光学材质预设、JPEG display_style 渲染模式与 PS5 DualSense V5.1 贴面精修，Creo 10 实机 23 件干涉 0 对；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.142.1` 的交付边界：交付并归档 FEAT-281：装配/零件光学材质预设（recolor_assembly materials、recolor_part material：matte/satin/gloss/piano_black/translucent/emissive/metallic 与显式光学参数，回读新增 optical）、JPEG jpeg_options.display_style（shaded/shaded_with_edges/shaded_with_reflection，会话 display 选项临时切换并恢复），并按壳体曲面解析高度重做 PS5 DualSense V5.1 正面 10 枚贴面按键（23 件总装 Creo 10 ProFit 精确干涉 0 对）。 含 C++ 原生变更（appearance.h、preview.h、generic_dispatch.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
