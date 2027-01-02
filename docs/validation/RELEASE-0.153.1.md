# RELEASE-0.153.1 发布记录

上一版本：0.153.0（提交 `4b5140f8f6235dcbe39921d3364910203009885b`）。本版 **0.153.1**（2027-01-02 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。升级后须重编 `creo_worker.exe`，无需重编常驻回调 DLL。交付 `BUG-422`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.153.1

- `MCP_CREO_MechDog-0.153.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.153.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.153.1-seed-library.zip.sha256`。种子包 SHA256 为 `782bc76c92b1659e015ff7ba26a0c247c5297790315a626c39852c476725b54c`。

2027-01-02 已验证 Release 507134763 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.153.1 --version 0.153.1` 为 exit 0）。官方全量单测 6925 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-422 | BUG | 已完成（0.153.1 交付） | 0.153.1 | v0.153.1 | 锁定 CrossCAD-IR v1.4.5，导入圆角时预筛光滑接缝并消除同一相切链上的重复引用，仅将实际失败计入跳边；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.153.0` 的交付边界：锁定 CrossCAD-IR v1.4.5，导入圆角时分别提示光滑接缝与相切链重复引用，避免误报降级。 升级后须重编 `creo_worker.exe`，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## Creo 10 实机复测

在 Windows x64、Creo 10.0.0.0 上通过公开 MCP 回放历史 link。原包含未声明的 `fillet_policy`，离线拒收。仅去除此字段的副本保留全部 16 条引用。4 条光滑缝和 6 条同链重复引用单列，6 条有效引用全部成功，保存重载通过，未触发降级。仅选 4 条光滑缝且关闭相切传播时，同样保存重载通过。体积相对误差为 0.673 ppm。原基线缺少紧包围盒，几何总判定为 `UNKNOWN`。未复测其他 Creo 版本。
