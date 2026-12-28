# RELEASE-0.128.6 发布记录

- **版本**：`0.128.6`（PATCH）- 上一版本：`0.128.5`（Tag `v0.128.5`，Commit `84f21174d943c5915d39e959ca9f64c761f7d109`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.6
- **远端核对状态**：Release `500563906`，Tag `v0.128.6`（附注标签对象 `681bd49fd43e540d1d83e1936c8561920529014c`）指向 `ea28c483c66786d8075d969ea233df49489d6347`，发布时间 `2026-12-28T08:32:40Z`。四附件核验通过（`tools/check_release_assets.py --tag v0.128.6` exit 0），见 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md)。
- **原生构建**：修改 `native/ir_source_section.cpp`（`sample_surface` 输出 `surface_orient` 并对 `PRO_SURF_ORIENT_IN` 乘 `-1.0`），已通过 `bridge.py build` 重编 `creo_worker.exe`（SHA256 `10afb55f7c8c283ad9a016faa374863dd9153655e9a152e40795cf3c67faf69a`）。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.6-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.6-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.6-seed-library.zip`（确定性 SHA256 `0b09c32cc91e41edecfd972a312b43bd8a56f5666d5195b81e90a614b6c64529`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.6-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-395 | BUG | 已完成（0.128.6 交付） | 0.128.6 | v0.128.6 | 修复 CrossCAD-IR 1.2 装配导出平面外法向朝向符号、`concentric` 省略 `alignment` 与轴向正半空间归一化，并补齐 `sides[].kind`（`"axis"` / `"face"`）。Creo 10 重导出与自回放 `PASS_CORE_STRICT` 6/6 零偏差。 |

## Creo 10.0.0.0 实机验收摘要

- 只读重导出 `p2a_bushing.asm`（`model_id=95dd2b8da4dd4b20879263556165c53f`，`revision=4`，导出作业 `b4b3f1c3954845729a4712896438e6ef`）：
  - `mount_block` 顶面（`surface_id=58`）：`surface_orient="out"`，`normal=[0.0, 0.0, 1.0]`。
  - `collared_pin` 底面（`surface_id=51`）：`surface_orient="in"`，`normal=[0.0, 0.0, -1.0]`。
  - 归一化后 `assemblies/stepped_bushing.ir.json` 通过 `crosscad_ir.validate()`（0 错误 0 缺口，无 `extensions_required`）：`mate_concentric_2` 无 `alignment`、两侧 `kind="axis"` 且 `dir=[0.0, 0.0, 1.0]`；`mate_coincident_3` 两侧 `kind="face"`、`alignment="anti_aligned"` 且外法向 `[0.0, 0.0, 1.0]` / `[0.0, 0.0, -1.0]`。
- 独立自回放 `PASS_CORE_STRICT`（回放装配 `model_id=000ba1382ae84b4d946d371711ebbb5a`，`revision=5`，配合终态作业 `5f53368c278f4c04a207d2bb831c8b24`，质量作业 `fc2fe56b81a1456f85c661b929b88f11`）：`volume_rel=0.0`、`surface_area_rel=0.0`、`bbox_abs_m=0.0`、`cg_dist_m=0.0`、`principal_inertia_rel=0.0`、`principal_axis_deg=0.0`。

## 相对上一正式包核对（上一版本：0.128.5）

| 项目 | 上一版（0.128.5） | 本版（0.128.6） | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party` 原字节（含 `json.hpp`、第三方许可） | 未变 | 未变 | 一致，无第三方更新 |
| 回调指纹（`sha256-repo-lf-v1`） | 未变 | 未变 | 回调源码未改，无需重新注册回调 |
| `creo_worker.exe` | 沿用 `0.128.0` worker | 已重编（`native/ir_source_section.cpp`），SHA256 `10afb55f7c8c283ad9a016faa374863dd9153655e9a152e40795cf3c67faf69a` | 升级方需使用新 worker 并重连 MCP |
| `protk.dat` / 注册表路径 | 未变 | 未变 | 无影响 |

## 门禁绑定与未测范围

全量单测通过，6347 项，失败 0，错误 0，跳过 22，耗时 `428.766s`。源码包解压后通过 5 组冒烟测试（1480 文件）。绑定报告 `run_id=6661af10d56a45ada1118cd877ac49c3`，`source_fingerprint=fe91218e8c5072a7173cd58abbc80ab46899cf41bf1cae5f940fd18fea4923f9`。

未测 Creo 9/12、SolidWorks 和 CATIA。
