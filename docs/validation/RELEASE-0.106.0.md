# 发布记录 v0.106.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（重编 `creo_worker.exe`）。上一版本：0.105.0（`v0.105.0`，提交 `9458110cf9ab360a0e1f0ef65de3ee5b7b8ff331`）。

## 验收范围

发布分支 `codex/bug-341-sunglasses-feedback`（基于 `main` `7c3ff604`），经 `--no-ff` 合入本地 `main` 并冻结本记录、`docs/releases/0.106.0.json`、版本元数据与种子哈希后形成最终发布提交。最终发布提交号、全量单测 `run_id` 与源码指纹记录于包外门禁证据文件（不在冻结包内伪写自引用摘要；本文件中的全量单测通过结论以同轮在干净 worktree 实跑且绑定提交/指纹的报告为凭）。环境：Windows x64 / Python 3.12.10 / MSVC / Creo 10.0.0.0（`creo_release_numeric=42`）。本版交付 **8** 项：`BUG-341`、`BUG-342`、`FEAT-240`、`BUG-343`、`FEAT-241`、`FEAT-242`、`BUG-344`、`BUG-345`。

## 验证

冻结源码后在干净发布 worktree（`provenance.dirty=false`，独立 `.venv` 安装 `requirements-dev.txt`）依次执行发布硬安全门禁；原生 C++ 变更已在主检出以 MSVC 重编并在 Creo 10 实机做建模/几何/回滚/导出验证。

| 项目 | 结果 |
| --- | --- |
| 台账、文档链接与漂移 | `tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_native_layout.py` 及 `tools/dev_check.py` 执行核对 |
| 门禁 1：记录与版本元数据一致 | `tools/check_release_records.py --version 0.106.0` 在源码包写出前通过；源码包写出后另以 `--source-zip` 核对包内快照 |
| 门禁 2：种子包 SHA256 确定性 | 首遍 `tools/package_seeds.py --allow-record-mismatch` 取摘要 `H_seed` 回填 `docs/seed_package.json`、本记录与 POSTCHECK；正式路径复建（不带 `--allow-record-mismatch`）SHA256 与 `H_seed` 完全一致，sidecar 自动生成 |
| 门禁 3：全量单元测试与源码绑定 | 全量单测通过口径由本轮实跑报告绑定：`tools/test_unit.py` 在最终干净发布提交上运行并写 `build/unit_test_report.json`（要求 `version="0.106.0"`、`success=true`、`dirty=false`、`failures=0`、`errors=0`），由 `tools/package.py` 绑定受测提交与源码指纹（若实测未满足则不发布） |
| 门禁 4：源码打包与干净树冒烟 | `tools/package.py --seed-archive <seed.zip> --output <source.zip>` 通过版本/种子/记录/单测证据预检、ZIP 内记录门禁与 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟 |
| DEV-075 官方源码包独立全量单测 | 发布批准与打包阶段核验项：将官方 `source.zip` 解压到全新临时目录（无 `.git/`）用独立 venv 跑 `tools/test_unit.py`，结论与 git 工作树报告分开记录于包外门禁证据（解压树允许 `git_unavailable`） |
| 太阳镜反馈原生实机回归（Creo 10.0.0.0） | `thicken(new_body=true)` 两壳独立体 2 实体各 440 mm³、`redefine_solidify_body` 拒绝并回滚成功、周期 B 样条精确闭环与面积假漂移消除、`surface_trim` 草图工具、按 id 镜像回放、`sweep` 起点核验两分支、JPEG 轴线隐藏并恢复；证据摘要见[版本说明](../release-notes/RELEASE_NOTES_0.106.0.md) |

**未测范围与已知边界**：

- 反馈环境 Creo `12.4.0.0` 未在本机实机复测（本机仅 Creo `10.0.0.0`）；12.4 上 L 形裁剪 quilt 原生镜像报 `ProFeatureWithoptionsCreate=-1` 的具体场景未在本机复现（本机普通曲面 quilt 镜像成功）。升级后请反馈方以 `creo_server_info` 实测 `code_root` 复测。
- `sweep` 的 `trajectory_start`/`flip_trajectory` 采用请求核验契约：对 Creo 内核固定起扫端的轨迹无法强制翻转，不可达时明确报 `SWEEP_TRAJECTORY_START_NOT_ACHIEVED` 并附实测 `section_frame`；`mirror` 不支持 `kind='body'`。
- `creo_execute_plan` 工具级无 `dry_run`（仅 op 级 `round`/`chamfer`/`sheetmetal_bend` 支持）；`creo-ir/1.0` 弃用警告按 D19 保留；Creo 9/13 实机与全部 `tools/blackbox` 场景未在本版重跑。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.106.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- |
| BUG-341 | 已实现并经单测与 Creo 10 实机验证（两壳独立体、面积/厚度语义、`new_body_verified=true` 与空体清理） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | `symmetric` 为总壁厚；`new_body` 限 `mode='add'`；不支持 `PRO_E_BODY` 后改走 `redefine_solidify_body`（已明确拒绝）。 |
| BUG-342 | 已实现并经单测与 Creo 10 实机验证（纯 id 特征镜像回放成功、失败上下文 `input_echo`/`operations_scope_note`） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | `kind='body'` 不支持；Creo 12.4 裁剪 quilt 的 `ProFeatureWithoptionsCreate=-1` 未在本机复现，已记录替代路径。 |
| FEAT-240 | 已实现并经单测与 Creo 10 实机验证（周期转夹持点态误差 ~8.9e-15 mm、7 点周期闭环、`b_spline` 关键字命中） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | `periodic` 不与 `through_points`/切矢/离散混用；非周期 knots 长度须为 N+p+1。 |
| BUG-343 | 已实现并经单测与 Creo 10 实机验证（原生/Python 面积差 ~2e-13 mm²、无假漂移、`same_entity` 标识与 runtime 页预算修复） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | `sketch_shifted` 1 nm 噪声下限；单开放曲线两端自配仍如实列出但标 `same_entity=true`。 |
| FEAT-241 | 已实现并经单测与 Creo 10 实机验证（草图 tool 自动帘面裁剪 `3600→1200` mm²） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | 草图 tool 仅支持 `keep_near_point` 且不可叠加 `offset_mm`。 |
| FEAT-242 | 已实现并经单测与 Creo 10 实机验证（`end` 起点可达 `verified=true`、`start` 不可达快速失败附实测标架、两份 recipe 编译校验通过） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | Creo 内核固定起扫端时不能保证翻转，采用诚实报错替代盲试。 |
| BUG-344 | 已实现并经 Creo 10 实机 JPEG 导出验证（`axis_display=YES` 起、图上无轴、`restore_status='restored'`） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | 仅隐藏导出当次原本可见的 `PRO_AXIS`，不影响用户原本已隐藏的轴状态。 |
| BUG-345 | 已实现并经单测（含新增 `test_feedback1224_sunglasses_fixes.py`）与字段投影验证（essential 面积/体字段、bbox 标识、手册同步） | 0.106.0 | v0.106.0 | 已完成（0.106.0 交付） | `bbox` 保持历史保守值但显式标 `bbox_basis`，紧包络仍读顶层 `bounding_box_mm`。 |

## 附件

- `MCP_CREO_MechDog-0.106.0-source.zip`
- `MCP_CREO_MechDog-0.106.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.106.0-seed-library.zip`
- `MCP_CREO_MechDog-0.106.0-seed-library.zip.sha256`

种子包 SHA256 为 `80bbe47e1889c84ba4f4e6e7bdad1f86e2ab467af4ed7ccf041fba9b77706e81`（`docs/seed_package.json` 同步记录该值；种子库 12 枚种子，文本成员经 `seed_file_bytes` 换行归一，`compatible_server_version` 对齐为 `0.106.0`，包内路径前缀升级为 `0.106.0` 故与上版摘要不同），两次独立构包字节一致。源码包摘要记录在其同名 `.sha256` sidecar 文件中，种子包摘要记录在其同名 sidecar 中；两个 sidecar 是各自 ZIP 摘要的文本文件（内容为 `<完整 SHA256>  <文件名>`），发布时四个文件逐一上传。目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.106.0 。远端四附件、sidecar 与 body 自证核对：发布后执行，当前未验证。

## 相对上一正式包核对（上一版本：0.105.0）

核对基准为 `v0.105.0` 标签源码（`9458110cf9ab360a0e1f0ef65de3ee5b7b8ff331`）及发布记录登记的原生二进制摘要。本版修改 `native/` 下 8 个源文件/头文件并重编 `creo_worker.exe`；loader 源码未改，loader generation 键不变；注册路径沿用 `build/blend_callback_protk.dat`（指向 loader generation 目录）。

| 项目 | v0.105.0 | 本版 0.106.0 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party/**` 原字节（含 `json.hpp`、第三方许可） | 2 个文件 | `git diff v0.105.0 -- native/third_party` 为空，逐字节未变 | 无变化；第三方头与许可无需迁移 |
| loader generation / 回调 loader 指纹 | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102` | `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`（未变） | loader 源码与 ABI 未变，注册目录名不变 |
| loader DLL SHA256 | 构建登记与注册目录同 SHA256 | `831c0fd54584adaa60e443cb4a7983ea7c07bac5861a9478d2ae0303d7fa40a1`（当前注册 `loader.dll` 实算同值） | loader 二进制未变；无需更换注册目录 |
| callback DLL SHA256 | 依构建代际目录登记 | `c59d191fa82cebdfcd8ee4600c66bad5b9a21574f1430a2f1cea3415e898b9e8`（当前注册 `callback.dll` 实算；未改 Blend 回调源码接口） | 回调未改则沿用既有注册路径；注册入口仍是 `build/blend_callback_protk.dat` |
| worker EXE SHA256 | `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`（14,945,280 bytes） | `404524cd179fd14915e38acaef2585e8ba12cfed2e55f7ee947ac3b19cf02938`（14,969,856 bytes，本版重编） | **worker 已更新**：`thicken`、`sweep`、`surface_trim` 等修复在 worker 内生效，必须重启/重连 Creo 使新 worker 被加载（开发分支实机已通过重启后的新 worker 验证） |
| `protk.dat` 与注册路径 | `build/blend_callback_protk.dat` 指向 loader `88414c13…` 目录 | 同一路径与 generation 键不变 | 无需迁移 `protk.dat`；升级后须重启 MCP 服务并重启/重连 Creo 以加载新 Python 与新 worker（若沿用运行中的 Creo，常驻 worker 仍是旧二进制） |

## 发布后核对（骨架）

- 合入本地 `main` 的提交与远端 `main` 提交（远端推送待用户批准后执行）：本地准备阶段尚未推送。
- 版本标签 `v0.106.0`：本地与远端创建均待用户批准推送与发布流程阶段执行；指向发布提交（以最终 `main` 提交为准）。
- GitHub Release 链接与发布状态：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.106.0 （当前未创建，状态：待批准后发布）。
- 远端附件与 SHA256 核对结果（四个附件逐项一致，含 sidecar 内容与对应 ZIP 摘要）：发布后执行，当前未验证。远端核对通过后回填 `docs/development/RELEASE-POSTCHECK-2026-11-07.md` 的 `## v0.106.0` 段与 `docs/releases/0.106.0.json`（`remote_verification` 更新为 `verified`）。
