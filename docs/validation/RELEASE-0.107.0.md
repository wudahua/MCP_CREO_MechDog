# 发布记录 v0.107.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（重编 `creo_worker.exe`）。上一版本：0.106.1（`v0.106.1`，提交 `e48754897dbe8d859519c1f0e602e2f593157a79`）。

## 验收范围

发布分支 `codex/p5-integrate-231-232-233` 经 `--no-ff` 合入本地 `main` 并冻结本记录、`docs/releases/0.107.0.json`、版本元数据与种子哈希后形成最终发布提交。最终发布提交号、全量单测 `run_id` 与源码指纹记录于包外门禁证据文件（不在冻结包内伪写自引用摘要）。环境：Windows x64 / Python 3.12 / MSVC / Creo 10.0.0.0（`creo_release_numeric=42`）+ SolidWorks 2026（`34.0.0.5070` / `MCP_Solidworks_Mechdog` `v0.26.0` `b3a3266`）。本版交付 **3** 项：`FEAT-231`、`FEAT-232`、`FEAT-233`。

## 验证

冻结源码后在干净发布 worktree（`provenance.dirty=false`，独立 `.venv`）依次执行发布硬安全门禁：

| 项目 | 结果 |
| --- | --- |
| 台账、文档链接、漂移与原生布局 | `tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_native_layout.py` 执行核对 |
| 门禁 1：记录与版本元数据一致 | `tools/check_release_records.py --version 0.107.0` 在源码包写出前通过；源码包写出后另以 `--source-zip` 核对包内快照 |
| 门禁 2：种子包 SHA256 确定性 | 首遍 `tools/package_seeds.py --allow-record-mismatch` 取摘要 `f20a97a137d4e461ab50d3821887426cf84f51fd5a76c02ccb383d5a4df1265a` 回填 `docs/seed_package.json`；正式路径复建 SHA256 完全一致，sidecar 自动生成 |
| 门禁 3：全量单元测试与源码绑定 | 全量单测通过口径由本轮实跑报告绑定：`tools/test_unit.py` 在最终干净发布提交上运行并写 `build/unit_test_report.json`（要求 `version="0.107.0"`、`success=true`、`dirty=false`、`failures=0`、`errors=0`），由 `tools/package.py` 绑定受测提交与源码指纹（若实测未满足则不发布） |
| 门禁 4：源码打包与干净树冒烟 | `tools/package.py --seed-archive <seed.zip> --output <source.zip>` 通过版本/种子/记录/单测证据预检、ZIP 内记录门禁与 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟 |
| Creo 10 单端与跨端实机验证 | Creo 10 实机 `tools/test_feat231_sheetmetal_live.py` 3/3、`tools/test_feat232_surface_live.py` 3/3、`tools/test_feat233_surface_live.py` 6/6 全过（全部 `saved_file_reloaded_and_verified=true`）；SW 2026（`v0.26.0`）↔ Creo 10 MechDog 21 件 Core 实机 18/18 门禁件 `geometry_equivalent`（`ortabacakservotutucu0xyz` 经修补后直通 SW 重导出 IR，体积误差 `4.25e-08`），4 项真实 SW 导出 Profile 1.1.0 曲面 IR 实机 `geometry_equivalent`（误差 `1.32e-16` ~ `1.16e-09`） |
| 代码格式与定向回归 | `ruff check`/`ruff format --check` 0 告警；`test_crosscad_surface_extensions.py` + `test_crosscad_surface_exchange.py` + `test_crosscad_sheetmetal.py`（28/28 OK） |

**未测范围与已知边界**：

- SW 2026（`v0.26.0`）侧存在尚未修复的上游导出缺口（`alt_servo_tutucu`/`altbacakxyz`/`roservo` `anchor_unresolved`、`sheet_metal`/`edge_flange`/`sketch_3d`/`surface_loft` 导出及 Profile 1.1.0 版本头），已记录为 SW 侧独立反馈文档。
- `AyakXYZ` 偏心放样按预期保留同轴限制 GAP；本机 Creo 会话未手动加载常驻放样回调时，实体 `loft` 需先启用 `creo_callback_status`；Creo 12.4/9/13 实机与全部 `tools/blackbox` 场景未在本版重跑。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.107.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- |
| FEAT-231 | 已实现并经 Creo 10 实机验证（`sheet_metal`/`sketched_bend`/`edge_flange` 3/3 通过，展开长差异显式告警） | 0.107.0 | v0.107.0 | 已完成（0.107.0 交付） | 高级折弯/释放槽保持 fail-closed；SW 侧 `edge_flange`/`sketched_bend` 自动导出待 SW 侧补齐。 |
| FEAT-232 | 已实现并经 Creo 10 实机验证（`sketch_3d`/`surface_loft`/基准面 `trim_surface` 3/3 通过） | 0.107.0 | v0.107.0 | 已完成（0.107.0 交付） | 已与 FEAT-233 统一收口于 `surface_exchange.py`。 |
| FEAT-233 | 已实现并经 Creo 10 与 SW 2026（`v0.26.0`）真实导出 IR 实机验证（6/6 单端 + 4/4 跨端 `geometry_equivalent`） | 0.107.0 | v0.107.0 | 已完成（0.107.0 交付） | Profile 1.1.0 36 词表（C1 30/36，兼容 Profile 1.0.0）；SW 侧需显式输出 `profile_version="1.1.0"`。 |

## 附件

- `MCP_CREO_MechDog-0.107.0-source.zip`
- `MCP_CREO_MechDog-0.107.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.107.0-seed-library.zip`
- `MCP_CREO_MechDog-0.107.0-seed-library.zip.sha256`

种子包 SHA256 为 `f20a97a137d4e461ab50d3821887426cf84f51fd5a76c02ccb383d5a4df1265a`（`docs/seed_package.json` 同步记录该值；12 枚种子，两次独立构包字节一致）。源码包摘要记录在其同名 `.sha256` sidecar 文件中，种子包摘要记录在其同名 sidecar 中；发布时四个文件逐一上传。目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.107.0 。远端四附件、sidecar 与 body 自证核对：发布后执行，当前未验证。

## 相对上一正式包核对（上一版本：0.106.1）

核对基准为 `v0.106.1` 标签源码（`e48754897dbe8d859519c1f0e602e2f593157a79`）及发布记录登记的原生二进制摘要。本版仅在 `native/generic_api.h`、`native/generic_refs.cpp`、`native/generic_run.cpp` 新增 5 行标签清理并重编 `creo_worker.exe`；loader 与 callback 源码未改，注册路径不变。

| 项目 | v0.106.1 | 本版 0.107.0 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party/**` 原字节（含 `json.hpp`、第三方许可） | 2 个文件 | `git diff v0.106.1 -- native/third_party` 为空，逐字节未变 | 无变化；第三方头与许可无需迁移 |
| loader generation / 回调 loader 指纹 | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102` | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`（未变） | loader 源码与 ABI 未变，注册目录名不变 |
| loader DLL SHA256 | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1` | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1` | 未变 |
| callback DLL SHA256 | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8` | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8`（未改 Blend 回调源码） | 未变；注册入口仍是 `build/blend_callback_protk.dat` |
| worker EXE SHA256 | `cf3a158f488b241c004ee37a2a1bc560fda96f3d046f64b46da455d4d77e06f9`（14,969,856 bytes） | `8b08863f186c9a82ac90d8cc91dcf20674e32be56d212ef53715ac908ad384b7`（14,969,856 bytes，本版重编） | **worker 已更新**：`FEAT-231` 原生标签清理在 worker 内生效，升级后必须重启 MCP 并重启/重连 Creo |
| `protk.dat` 与注册路径 | `build/blend_callback_protk.dat` 指向 loader `88414c13…` 目录 | 同一路径与 generation 键不变 | 无需迁移 `protk.dat`；需重启 MCP 服务与 Creo |

## 发布后核对（骨架）

- 目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.107.0 。发布后执行 `tools/check_release_assets.py --tag v0.107.0` 与 `tools/check_release_records.py --version 0.107.0 --post-release`，并回填 `docs/development/RELEASE-POSTCHECK-2026-11-07.md` 与 `docs/releases/0.107.0.json`（更新为 `verified`）。
