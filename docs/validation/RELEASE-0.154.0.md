# RELEASE-0.154.0 发布记录

上一版本：0.153.1（提交 `6a53641356adbafb4e821acd20bec1f6b6e7b012`）。本版 **0.154.0**（2027-01-02 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（native/project_curve.cpp、native/appearance.h），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。交付 `FEAT-284`。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.154.0

- `MCP_CREO_MechDog-0.154.0-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.0-source.zip.sha256`。
- `MCP_CREO_MechDog-0.154.0-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.154.0-seed-library.zip.sha256`。种子包 SHA256 为 `880a67e994b117a365a85c4ed72ad22a63780a37db2be494a8377892a29210a8`。

2027-01-02 已验证 Release 507236111 的四个附件、两份校验文件及正文（`tools/check_release_assets.py --tag v0.154.0 --version 0.154.0` 为 exit 0）。官方全量单测 6931 项、跳过 14 项、0 失败 0 错误（全量单测通过），详见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-284 | FEAT | 已完成（0.154.0 交付） | 0.154.0 | v0.154.0 | 单实体面投影、语义面光学着色与 PS5 DualSense V6.1/V6.2 精修（反序双 R=8.0 过渡与 48 边圆环图标）；详见[完成档案](../BACKLOG_COMPLETED.md)与发布说明。 |

## 验证与前版核对

本版相对 `v0.153.1` 的交付边界：交付并归档 FEAT-284：扩展 project_curve 支持单曲线草图向单张实体面投影，为 recolor_part 接入快照语义面选择器与重载光学逐面核验，并完成 PS5 DualSense V6.1/V6.2 23 件总装精修（反序双 R=8.0 过渡圆角与 48 边高密圆环图标，Creo 10 ProFit 精确干涉 0 对、24/24 配对间隙达标）。 含 C++ 原生变更（native/project_curve.cpp、native/appearance.h），升级后须重编 creo_worker.exe，无需重编常驻回调 DLL。种子包双构建一致性由 `tools/release_pipeline.py` 在冻结提交上核验；源码包解压冒烟由 `tools/package.py` 在打包后执行。

本记录不宣称全量单测通过；官方全量单测由发布流水线在冻结提交上执行并绑定 `build/unit_test_report.json`，发布后核对见[发布后核对](../development/RELEASE-POSTCHECK-2026-11-07.md)。
