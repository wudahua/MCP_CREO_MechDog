# RELEASE-0.155.0 发布记录

上一版本：0.154.1（提交 `db6dca3b48c2676737e7f678eba741d0888363a8`）。本版 **0.155.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/generic_round.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-300`、`FEAT-301`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.155.0

- `MCP_CREO_MechDog-0.155.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.155.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.155.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.155.0-seed-library.zip.sha256`。种子包 SHA256 为 `6c8202fbc8a7537ca65ee4023ed2285650cc12e2ff6b304e869326fba1668c3b`。

2027-01-02 已验证 Release 507364395 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.155.0 --version 0.155.0` 为 exit 0）。官方全量单测 6950 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-300 | FEAT | 已完成（0.155.0 交付） | 0.155.0 | v0.155.0 | 修复 native/generic_round.cpp 多边 variable_radii 独立控制点求值，新增 parting_helpers.py 与 PS5 DualSense V7 23 件真机流线分色总装（Creo 10 ProFit 0 干涉、24/24 间隙全 ok）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |
| FEAT-301 | FEAT | 已完成（0.155.0 交付） | 0.155.0 | v0.155.0 | 新增薄壁分壳/螺柱/尖头方向键/爆炸装配助手 enclosure_helpers.py 与薄壁外壳配方第 4 节，完成 PS5 DualSense V8 26 件可拆 2.0 mm 薄壁工程总装、全量拔模 DFM 与双爆炸图（Creo 10 ProFit 0 干涉、30/30 间隙全 ok）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.154.1` 的交付边界：交付并归档 FEAT-300 与 FEAT-301：修复 round(variable_radii=...) 多边独立控制点求值（支持对称自由曲面相切链变半径圆角），新增离线分壳与共形雕塑助手 parting_helpers.py 与薄壁分壳/螺柱/尖头方向键/爆炸装配助手 enclosure_helpers.py，更新消费电子与薄壁外壳配方，并完成 PS5 DualSense V7（23 件流线分色）与 V8（26 件可拆 2.0 mm 薄壁内构、全量拔模 DFM、纤细方向键与双爆炸视图，Creo 10 ProFit 干涉 0 对、30/30 间隙全 ok）实机闭环。 含 C++ 原生变更（native/generic_round.cpp），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
