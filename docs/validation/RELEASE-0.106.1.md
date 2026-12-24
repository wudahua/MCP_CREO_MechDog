# 发布记录 v0.106.1

2026-12-24 PATCH，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（重编 `creo_worker.exe`）。上一版本：0.106.0（`v0.106.0`，提交 `e8983c55381c47794e20c241f03b5ecffe6635a9`）。

## 验收范围

发布分支 `codex/fix-01061-periodic-weights-axis-hide`（基于 `main` `f9a02141`），经 `--no-ff` 合入本地 `main` 并冻结本记录、`docs/releases/0.106.1.json`、版本元数据与种子哈希后形成最终发布提交。最终发布提交号、全量单测 `run_id` 与源码指纹记录于包外门禁证据文件（不在冻结包内伪写自引用摘要）。环境：Windows x64 / Python 3.12 / MSVC / Creo 10.0.0.0（`creo_release_numeric=42`）。本版交付 **2** 项：`BUG-346`、`BUG-347`。

## 验证

冻结源码后在干净发布 worktree（`provenance.dirty=false`，独立 `.venv`）依次执行发布硬安全门禁：

| 项目 | 结果 |
| --- | --- |
| 台账、文档链接、漂移与原生布局 | `tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_native_layout.py` 执行核对 |
| 门禁 1：记录与版本元数据一致 | `tools/check_release_records.py --version 0.106.1` 在源码包写出前通过；源码包写出后另以 `--source-zip` 核对包内快照 |
| 门禁 2：种子包 SHA256 确定性 | 首遍 `tools/package_seeds.py --allow-record-mismatch` 取摘要 `fac3fdd9f1a9b829d49f7be097c5f843fdab1c609c5b87bc6066b6d7e6be09f0` 回填 `docs/seed_package.json`；正式路径复建 SHA256 完全一致，sidecar 自动生成 |
| 门禁 3：全量单元测试与源码绑定 | 全量单测通过口径由本轮实跑报告绑定：`tools/test_unit.py` 在最终干净发布提交上运行并写 `build/unit_test_report.json`（要求 `version="0.106.1"`、`success=true`、`dirty=false`、`failures=0`、`errors=0`），由 `tools/package.py` 绑定受测提交与源码指纹（若实测未满足则不发布） |
| 门禁 4：源码打包与干净树冒烟 | `tools/package.py --seed-archive <seed.zip> --output <source.zip>` 通过版本/种子/记录/单测证据预检、ZIP 内记录门禁与 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟 |
| DEV-075 官方源码包独立全量单测 | 官方 `source.zip` 解压到全新临时目录（无 `.git/`）用独立 venv 跑 `tools/test_unit.py`，结果与 git 工作树报告分开记录于包外门禁证据 |
| 代码格式与定向回归 | `ruff check`/`ruff format --check`、`clang-format --dry-run --Werror native/preview.h`、`test_feedback1224_sunglasses_fixes.py` + `test_b_spline_schema.py`（26/26 OK，含带非均匀权重 7 点 3 次周期有理样条 51 点最大误差 `< 1e-12`） |

**未测范围与已知边界**：

- 当前会话挂接的旧 MCP 进程为 `0.103.0`，未重启旧进程做 `BUG-347` 预隐藏基准轴 JPEG 导出实机复测；升级后请重启 MCP 服务并重连 Creo 以加载新 `creo_worker.exe`。
- Creo 12.4/9/13 实机与全部 `tools/blackbox` 场景未在本版重跑。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.106.1.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- |
| BUG-346 | 已实现并经单测验证（带权重周期有理 B 样条精确转换、幂等回环、非法权重拒收） | 0.106.1 | v0.106.1 | 已完成（0.106.1 交付） | `weights` 须为长度 `N` 的有限正数序列，按唯一控制点周期扩展。 |
| BUG-347 | 已实现并通过 `clang-format`、`check_native_layout.py` 与 MSVC 重编 `creo_worker.exe` | 0.106.1 | v0.106.1 | 已完成（0.106.1 交付） | 仅隐藏 `ProModelitemIsHidden` 确认原本可见的 `PRO_AXIS`；待重启 MCP 后做预隐藏轴 JPEG 实机复测。 |

## 附件

- `MCP_CREO_MechDog-0.106.1-source.zip`
- `MCP_CREO_MechDog-0.106.1-source.zip.sha256`
- `MCP_CREO_MechDog-0.106.1-seed-library.zip`
- `MCP_CREO_MechDog-0.106.1-seed-library.zip.sha256`

种子包 SHA256 为 `fac3fdd9f1a9b829d49f7be097c5f843fdab1c609c5b87bc6066b6d7e6be09f0`（`docs/seed_package.json` 同步记录该值；12 枚种子，两次独立构包字节一致）。源码包摘要记录在其同名 `.sha256` sidecar 文件中，种子包摘要记录在其同名 sidecar 中；发布时四个文件逐一上传。目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.106.1 。远端四附件、sidecar 与 body 自证核对：发布后执行，当前未验证。

## 相对上一正式包核对（上一版本：0.106.0）

核对基准为 `v0.106.0` 标签源码（`e8983c55381c47794e20c241f03b5ecffe6635a9`）及发布记录登记的原生二进制摘要。本版仅修改 `native/preview.h` 并重编 `creo_worker.exe`；loader 与 callback 源码未改，注册路径不变。

| 项目 | v0.106.0 | 本版 0.106.1 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party/**` 原字节（含 `json.hpp`、第三方许可） | 2 个文件 | `git diff v0.106.0 -- native/third_party` 为空，逐字节未变 | 无变化；第三方头与许可无需迁移 |
| loader generation / 回调 loader 指纹 | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102` | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`（未变） | loader 源码与 ABI 未变，注册目录名不变 |
| loader DLL SHA256 | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1` | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1` | 未变 |
| callback DLL SHA256 | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8` | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8`（未改 Blend 回调源码） | 未变；注册入口仍是 `build/blend_callback_protk.dat` |
| worker EXE SHA256 | `404524cd179fd14915e38acaef2585e8ba12cfed2e55f7ee947ac3b19cf02938`（14,969,856 bytes） | `cf3a158f488b241c004ee37a2a1bc560fda96f3d046f64b46da455d4d77e06f9`（14,969,856 bytes，本版重编） | **worker 已更新**：`BUG-347` 修复在 worker 内生效，升级后必须重启 MCP 并重启/重连 Creo |
| `protk.dat` 与注册路径 | `build/blend_callback_protk.dat` 指向 loader `88414c13…` 目录 | 同一路径与 generation 键不变 | 无需迁移 `protk.dat`；需重启 MCP 服务与 Creo |

## 发布后核对（骨架）

- 目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.106.1 。发布后执行 `tools/check_release_assets.py --tag v0.106.1` 与 `tools/check_release_records.py --version 0.106.1 --post-release`，并回填 `docs/development/RELEASE-POSTCHECK-2026-11-07.md` 与 `docs/releases/0.106.1.json`（更新为 `verified`）。
