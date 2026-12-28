# RELEASE-0.128.5 发布记录

- **版本**：`0.128.5`（PATCH）- 上一版本：`0.128.4`（Tag `v0.128.4`，Commit `8b07641389b92e749b02e374bce4d60fec5c9f5b`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.5
- **远端核对状态**：Release `500457795`，Tag `v0.128.5` 指向 `84f21174d943c5915d39e959ca9f64c761f7d109`，发布时间 2026-12-28T06:41:42Z。四附件核验通过，见 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md)。
- **原生构建**：纯 Python / 测试 / 文档变更，无需重编 `creo_worker.exe`。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.5-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.5-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.5-seed-library.zip`（确定性 SHA256 `7104d2cbc057aa85a1a3e9976b95e4441386d44b6890c85b191f5dd085c0fd9d`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.5-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-394 | BUG | 已完成（0.128.5 交付） | 0.128.5 | v0.128.5 | 修复 CrossCAD-IR 1.2 装配导出。显式写出装配类型、行主序和固定配合，支持按原模型名绑定包内路径，按圆柱轴线定位同轴配合，统一浮点零的符号。 |

## 相对上一正式包核对（上一版本：0.128.4）

| 项目 | 上一版（0.128.4） | 本版（0.128.5） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | 未改 | 未改 | 纯 Python 变更，沿用 `0.128.0` worker |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

Creo 10 原生双组件、三条约束保存重载通过。

全量单测通过，6347 项，失败 0，错误 0，跳过 23。源码包解压后通过 5 组冒烟测试。报告 `c07df23cf60343a9b6f3e62e92d4a5d5`。

未测 Creo 9/12、SolidWorks 和 CATIA。
