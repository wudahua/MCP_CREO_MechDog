# 发布记录 v0.108.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（重编 `creo_worker.exe`）。上一版本：0.107.0（`v0.107.0`，提交 `aa625399b891c5577ab01db58601068abdf29dc4`）。

## 验收范围

发布分支 `codex/v01080-feedback-fixes` 合入本地 `main` 并冻结本记录、`docs/releases/0.108.0.json`、版本元数据与种子哈希后形成最终发布提交。最终发布提交号、全量单测 `run_id` 与源码指纹记录于包外门禁证据文件（不在冻结包内伪写自引用摘要）。环境：Windows x64 / Python 3.12 / MSVC / Creo 10.0.0.0（`creo_release_numeric=42`）。本版交付 **4** 项：`BUG-348`、`BUG-349`、`BUG-350`、`FEAT-243`。

## 验证

冻结源码后在干净发布提交上依次执行发布硬安全门禁：

| 项目 | 结果 |
| --- | --- |
| 台账、文档链接、漂移与原生布局 | `tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_native_layout.py` 执行核对 |
| 门禁 1：记录与版本元数据一致 | `tools/check_release_records.py --version 0.108.0` 在源码包写出前通过；源码包写出后另以 `--source-zip` 核对包内快照 |
| 门禁 2：种子包 SHA256 确定性 | 首遍 `tools/package_seeds.py --allow-record-mismatch` 取摘要 `4192d47dd793801f7662d4e21864b8b180c8e1622d4f15831019dddc64fed4fd` 回填 `docs/seed_package.json`；正式路径复建 SHA256 完全一致，sidecar 自动生成 |
| 门禁 3：全量单元测试与源码绑定 | 全量单测通过口径由本轮实跑报告绑定：`tools/test_unit.py` 在最终干净发布提交上运行并写单测报告（要求 `version="0.108.0"`、`success=true`、`dirty=false`、`failures=0`、`errors=0`），由 `tools/package.py` 绑定受测提交与源码指纹 |
| 门禁 4：源码打包与干净树冒烟 | `tools/package.py --seed-archive <seed.zip> --output <source.zip>` 通过版本/种子/记录/单测证据预检、ZIP 内记录门禁与 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟 |
| Creo 10 实机验证 | `tools/live_tests/test_v0108_feedback_fixes_live.py` 全项通过：`BUG-350` `datum_plane.name` + `datum_axis` + `axis_pattern`（`job_id=52a3797bd82d421db798978794a096ae`，`V=5859.07 mm³`）、JPEG 隐藏曲线导出（`job_id=cad9a7e924bd44629de71823f349972f`）与 `BUG-348` CrossCAD `merge_result=false` + `combine`（`job_id=b0b0c6091a7446b79c26a87047e5fea2`，`V=7461.28 mm³` 零误差），全部 `saved_file_reloaded_and_verified=true` |
| 代码格式与定向回归 | `ruff`、`clang-format` 与 `tests/unit/test_v0108_feedback_fixes.py`（10/10 OK）、`tests/unit/test_crosscad_*.py`（177/177 OK）全部通过 |

**未测范围与已知边界**：

- 自由曲面 IR 多段轨迹 `surface_sweep`、`trim_surface` 同图下游链与原生 `mirror(kind="body")` 保留为后续演进项；
- Creo 12.4/9/13 实机与全部 `tools/blackbox` 场景未在本版重跑。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.108.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- |
| BUG-348 | 已修复并经单测与 Creo 10 实机验证（多体映射、信封/草稿版本/样条兼容与大批量圆角顺序容错） | 0.108.0 | v0.108.0 | 已完成（0.108.0 交付） | 历史裸图仍保持严格 `ALLOWED_SCHEMA_VERSIONS` 契约，仅信封解包归一化 `0.8.0-draft`。 |
| BUG-349 | 已修复并经单测验证（`surface_trim` 预展开、`creo_capabilities` 跨类精确回退与 recipe 去弃用） | 0.108.0 | v0.108.0 | 已完成（0.108.0 交付） | 无遗留差异。 |
| BUG-350 | 已修复并重编 `creo_worker.exe` 经 Creo 10 实机验证（`datum_plane.name`、样条兜底、`sweep` 诊断与 JPEG 递归隐藏曲线） | 0.108.0 | v0.108.0 | 已完成（0.108.0 交付） | 仅 Creo 10 实机复测，Creo 12.4 未在本地复测。 |
| FEAT-243 | 已实现并经单测验证（同源 Skill 读取、启动安全自动同步器与 `creo-modeling` 0.108.0 手册） | 0.108.0 | v0.108.0 | 已完成（0.108.0 交付） | 无遗留差异。 |

## 附件

- `MCP_CREO_MechDog-0.108.0-source.zip`
- `MCP_CREO_MechDog-0.108.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.108.0-seed-library.zip`
- `MCP_CREO_MechDog-0.108.0-seed-library.zip.sha256`

种子包 SHA256 为 `4192d47dd793801f7662d4e21864b8b180c8e1622d4f15831019dddc64fed4fd`（`docs/seed_package.json` 同步记录该值；12 枚种子，两次独立构包字节一致）。源码包摘要记录在其同名 `.sha256` sidecar 文件中，种子包摘要记录在其同名 sidecar 中；发布时四个文件逐一上传。目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.108.0 。远端四附件、sidecar 与 body 自证核对：发布后执行，当前未验证。

## 相对上一正式包核对（上一版本：0.107.0）

核对基准为 `v0.107.0` 标签源码（`aa625399b891c5577ab01db58601068abdf29dc4`）及发布记录登记的原生二进制摘要。本版修改 `native/generic_refs.cpp`、`native/geometry_selectors.cpp`、`native/mirror_draft_sweep.cpp`、`native/preview.h` 并重编 `creo_worker.exe`；loader 与 callback 源码未改，注册路径不变。

| 项目 | v0.107.0 | 本版 0.108.0 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party/**` 原字节（含 `json.hpp`、第三方许可） | 2 个文件 | `git diff v0.107.0 -- native/third_party` 为空，逐字节未变 | 无变化；第三方头与许可无需迁移 |
| loader generation / 回调 loader 指纹 | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102` | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`（未变） | loader 源码与 ABI 未变，注册目录名不变 |
| loader DLL SHA256 | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1` | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1` | 未变 |
| callback DLL SHA256 | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8` | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8`（未改 Blend 回调源码） | 未变；注册入口仍是 `build/blend_callback_protk.dat` |
| worker EXE SHA256 | `8b08863f186c9a82ac90d8cc91dcf20674e32be56d212ef53715ac908ad384b7`（14,969,856 bytes） | `a0d2bfa504c408bb5f04785f344cab6482c58b926e9a7346bb310a872f2bce43`（14,972,928 bytes，本版重编） | **worker 已更新**：`BUG-350` 原生修复在 worker 内生效，升级后必须重启 MCP 并重启/重连 Creo |
| `protk.dat` 与注册路径 | `build/blend_callback_protk.dat` 指向 loader `88414c13…` 目录 | 同一路径与 generation 键不变 | 无需迁移 `protk.dat`；需重启 MCP 服务与 Creo |

## 发布后核对（骨架）

- 目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.108.0 。发布后执行 `tools/check_release_assets.py --tag v0.108.0` 与 `tools/check_release_records.py --version 0.108.0 --post-release`，并回填 `docs/development/RELEASE-POSTCHECK-2026-11-07.md` 与 `docs/releases/0.108.0.json`（更新为 `verified`）。
