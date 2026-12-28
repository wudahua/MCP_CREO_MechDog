# RELEASE-0.128.7 发布记录

- **版本**：`0.128.7`（PATCH）- 上一版本：`0.128.6`（Tag `v0.128.6`，Commit `ea28c483c66786d8075d969ea233df49489d6347`）
- **发布日期**：2026-12-28
- **GitHub Release**：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.128.7
- **远端核对状态**：Release `500703665`，Tag `v0.128.7`（附注标签对象 `c6c5ab18795e6865bb5026be3eae40c0cbe313a9`）指向 `7df6f045c755f82671c8b878aef6e32dc6407185`，发布时间 `2026-12-28T10:39:21Z`。四附件核验通过（`tools/check_release_assets.py --tag v0.128.7` exit 0），见 [POSTCHECK](../development/RELEASE-POSTCHECK-2026-11-07.md)。
- **原生构建**：Creo 10 SDK，已重编 `creo_worker.exe`（SHA256 `873f9ff77e40b29c8116f90ae085052ebebda5c74f1ecd1a68727e7a3149943d`）。
- **服务声明**：`creo_server_info.crosscad` 保持 `conformance_level="L2"`、Profile `1.2.0`（`crosscad-ir@v1.2.1`）。

## 四件发布附件

- 源码归档：`MCP_CREO_MechDog-0.128.7-source.zip` 的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.7-source.zip.sha256` 中（包内不记录自身 SHA256）。
- 种子库归档：`MCP_CREO_MechDog-0.128.7-seed-library.zip`（确定性 SHA256 `175c5581f62a7becb15ee64aecab423fa6b4fd18e484bcdc169c8b52a07aacb3`，两次构建一致并已回填 `docs/seed_package.json`）的 SHA256 摘要记在同名 sidecar 文件 `MCP_CREO_MechDog-0.128.7-seed-library.zip.sha256` 与 `docs/seed_package.json` 中。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| BUG-396 | BUG | 已完成（0.128.7 交付） | 0.128.7 | v0.128.7 | STL 发布前核对最终网格与 Creo 内核体积，超限拒绝发布。未采样偏差返回空值。 |
| BUG-397 | BUG | 已完成（0.128.7 交付） | 0.128.7 | v0.128.7 | 放样在准入阶段被拒时按原生证据释放面板保护，compact 增加受控对账工具。 |
| BUG-398 | BUG | 已完成（0.128.7 交付） | 0.128.7 | v0.128.7 | 周期样条端点和轮廓预检移出全局锁，使用空间索引与计算预算，统一全 1 权重行为。 |

## Creo 10.0.0.0 实机验收摘要

- `disc`（未指定材料圆盘，`model_id=56284baab0274d9b9e4a1bb65877db49`，建模作业 `50819e9ba92848d392505b698618f84c`，STL 作业 `73763e6057e3494e98bdcd1461b67dbf`）：成功。
- `ring`（80 控制点周期 B 样条实体，`model_id=7bea2fbd74844bbba3b56adfe8e41900`，建模作业 `8a07c44d61954c25945512e48d83d277`，STL 作业 `c06ddac79e2a47c6a693102554a2d7c4`）：成功。
- `flange`（5 通孔 + 1 盲孔法兰，`model_id=4693bb8344a6402b9599d2ad9ae08ede`，建模作业 `00ae85fc99554d2dac62fdfee9b5a212`，STL 作业 `b6abb50107b5407ba7430e94e1510c6c`）：成功。
- `coarse`（同法兰，`chord_height_mm=4.0`，`model_id=f88405775e434199bf8c3ab2605d564e`，建模作业 `a712f726134441c595d5c880a811a7cc`，STL 作业 `bc67994cb0ff40a880dc37478949bdd3`）：发布前拦截（`mesh=65718.511024, kernel=72760.542506`）。
- `compact` 默认 21 工具，已实机调用 `creo_reconcile_model(mode="inspect", live=False)`。

## 相对上一正式包核对（上一版本：0.128.6）

原生 STL 和作业保护代码变更，需重编 worker。第三方许可、回调源码和注册路径未改动。

## 门禁绑定与未测范围

全量单测通过，6361 项，失败 0，错误 0，跳过 14，耗时 `421.984s`。源码包解压后通过 5 组冒烟测试（1485 文件）。绑定报告 `run_id=8834c1105a8f452a8ccb58f82627fd86`，`source_fingerprint=4321feb6ebeeebc6d738e5ae52b59f33c0f9502090bcf6a2e9c937da7442ddd0`。

未测 Creo 9/12、SolidWorks 和 CATIA。
