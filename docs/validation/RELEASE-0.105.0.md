# 发布记录 v0.105.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，无 C++ 原生变更（沿用 `v0.104.0` 同源码 `creo_worker.exe`）。上一版本：0.104.0（`v0.104.0`，提交 `f1d171812f94840aeca6808a33b2d0b7c398496c`）。

## 验收范围

发布分支 `codex/release-0.105.0`（基于 `main` `f30bfc13ee7a56160201721416d9d3c5f648eab2` 合并 P5 分支 `codex/feat-239-region-precision` 提交 `1ca97812aa66a47cc93d7b98bd45f4fb3cb5ceb1`，该提交线性包含 `feat-229`、`feat-237`、`feat-238` 全部成果）。最终发布提交为在干净 worktree 冻结本记录、`docs/releases/0.105.0.json` 与 `version.py` 后的 HEAD；精确 `run_id`、单测计数、源码指纹与源码包摘要记录于包外门禁证据（不在冻结包内伪写自引用摘要）。环境：Windows x64 / Python 3.12.10 / Creo 10.0.0.0 / SolidWorks 2026（`34.0.0`）。本版交付 **5** 项：`FEAT-229`、`FEAT-230`、`FEAT-237`、`FEAT-238`、`FEAT-239`。

## 验证

冻结源码后在干净发布 worktree（`D:\tmp\creo_release_v01050_wt`，独立 `.venv` 安装 `requirements-dev.txt`，`provenance.dirty=false`）依次执行四道硬安全门禁；本版 `native/` 相对 `v0.104.0` 零变更，原生二进制与第三方字节身份核对见下方「相对上一正式包核对」表。

| 项目 | 结果 |
| --- | --- |
| 台账、文档链接与漂移 | `tools/check_backlog_counts.py`、`tools/check_doc_links.py`、`tools/check_doc_drift.py`、`tools/check_native_layout.py` 及 `tools/dev_check.py` 全部执行通过（具体退出码与输出归档包外日志） |
| 门禁 1：记录与版本元数据一致 | `tools/check_release_records.py --version 0.105.0`（CLI 不带 `--unit-report`）在源码包写出前通过；源码包写出后另以 `--source-zip` 核对包内快照 |
| 门禁 2：种子包 SHA256 确定性 | 首遍 `tools/package_seeds.py --allow-record-mismatch` 取摘要回填 `docs/seed_package.json` 与本记录及 POSTCHECK，第二遍正式路径复建（不带 `--allow-record-mismatch`）SHA256 与 `H_seed` 完全一致，sidecar 自动生成 |
| 门禁 3：全量单元测试与源码绑定 | 全量单测通过口径由本轮实跑报告绑定：`tools/test_unit.py` 在最终干净发布提交上运行并固定写 `build/unit_test_report.json`，要求 `version="0.105.0"`、`success=true`、`dirty=false`、`failures=0`、`errors=0`；报告与同轮 `unit_test_run.json` 备份并以 `--unit-report` 传给 `tools/package.py` 绑定（若实测未满足则不发布） |
| 门禁 4：源码打包与干净树冒烟 | `tools/package.py --seed-archive <seed.zip> --unit-report <backup.json> --output <source.zip>` 通过版本/种子/记录/单测证据预检、ZIP 内记录门禁与 `CLEAN_TREE_SMOKE_MODULES` 5 套件解压冒烟 |
| DEV-075 官方源码包独立全量单测 | 将官方 `source.zip` 解压到全新临时目录（无 `.git/`），在解压目录内新建独立 `.venv` 并执行 `python -m pip install -r requirements-dev.txt`，核对 `creo_mechdog.__file__` 位于解压目录后运行 `tools/test_unit.py`；结论与 git 工作树报告分开记录于包外门禁证据 JSON（解压树允许 `git_unavailable`） |
| P5 跨内核实机证据（分支阶段已完成，归档于外部 `crosscad_bridge/reports/p5/`） | P5-B1 正例 8/8 `geometry_equivalent`、负例 5/5 fail-closed；`FEAT-239` 最终 21 件真实零件 20/21 `geometry_equivalent`（95.24%），20/20 `native_executed=true`/`saved_reloaded=true`，17/17 SW 重导出件等价，余 `AyakXYZ` 偏心放样 `loft:GAP_EXT_PRECONDITION_FAILED`；冻结容差与源文件 SHA-256 全程未变 |

**未测范围与已知边界**：

- C1 自动编译为 20/32 节点，其余 10 个零件节点（`sketch_3d`、`helix`、`curve_pattern`、`sheet_metal`、`sketched_bend`、`edge_flange`、`hem`、`surface_loft`、`mirror_body`、`trim_surface`）仍 `CROSSCAD_GAP_REJECTED`；无 `source` 内联子装配固定编译报 `MISSING_PART_SOURCE`。
- `loft` C1 仅限同轴（偏心 ≤0.05 mm）2 截面直纹，`loft` 路线 B 运行期仍要求常驻回调就绪；`AyakXYZ` 偏心放样为本版唯一保留的真实件编译 GAP。`sweep` 仅限固定截面简单平面线弧开放路径，超条件 fail-closed。
- D8 `angle`/`gear` 配合 GAP、`width` 近似及 SW `v0.17.4` 两个上游只读问题（包内 baseline CG/惯量 `null`、`_evaluate_crosscad_tier` 拓扑键名前缀误报）同 `0.104.0` 保留。`creo-ir/1.0` 弃用警告按 D19 保留（`FEAT-236` 条件未满足，未删除）。
- 仅实测 SW 2026（`v0.17.4`）↔ Creo 10.0.0.0，未覆盖 SW 其他版本与 Creo 9/12.4/13 实机对照（DEV-140）；未重跑全部 `tools/blackbox` 场景。本版无 C++ 改动，未重编 `creo_worker.exe`。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.105.0.md) · [Profile 与互转手册](../interop/MECHDOG_EXCHANGE_PROFILE.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- |
| FEAT-229 | 已实现并经单元测试与 SW 2026 ↔ Creo 10 实机验证（同轴 loft 2/2 等价，5/5 负例 fail-closed） | 0.105.0 | v0.105.0 | 已完成（0.105.0 交付） | 仅开放同轴 2 截面直纹子集；多截面/偏心/光滑等仍 GAP，运行期路线 B 需常驻回调。 |
| FEAT-230 | 已实现并经单元测试与 SW 2026 ↔ Creo 10 实机验证（sweep 4/4 等价） | 0.105.0 | v0.105.0 | 已完成（0.105.0 交付） | 高级扭转/引导线/薄壁/非平面分支路径仍 fail-closed GAP。 |
| FEAT-237 | 已实现并经单元测试与真实件复测（`revolve` centerline 复用、`move_copy_body` 单轴旋转、实机运行器修复） | 0.105.0 | v0.105.0 | 已完成（0.105.0 交付） | 多轴同时旋转仍 fail-closed；真实件最终通过率由 FEAT-238/239 迭代至 20/21，指标见发布说明。 |
| FEAT-238 | 已实现并经单元测试与 SW 2026 ↔ Creo 10 复测（阶段 15/21 等价、16/16 保存重载） | 0.105.0 | v0.105.0 | 已完成（0.105.0 交付） | 最终 20/21 结果合并体现在 FEAT-239 复测报告中；几何依据不足的区域序号仍拒收。 |
| FEAT-239 | 已实现并经单元测试与最终 21 件实机复测（20/21 `geometry_equivalent`，20/20 保存重载） | 0.105.0 | v0.105.0 | 已完成（0.105.0 交付） | 余 AyakXYZ 偏心放样保留 GAP；旧纯区域序号输入须由 SW 重导出补足选区几何信息。 |

## 附件

- `MCP_CREO_MechDog-0.105.0-source.zip`
- `MCP_CREO_MechDog-0.105.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.105.0-seed-library.zip`
- `MCP_CREO_MechDog-0.105.0-seed-library.zip.sha256`

种子包 SHA256 为 `c2c2c49ec9f25731318ba3c633fca7931cf5da4a9fe71ddda3661237d6f374e5`（`docs/seed_package.json` 同步记录该值；种子库 12 枚种子，文本成员经 `seed_file_bytes` 换行归一，`compatible_server_version` 对齐为 `0.105.0`），两次独立构包字节一致。源码包摘要记录在其同名 `.sha256` sidecar 文件中，种子包摘要记录在其同名 sidecar 中；两个 sidecar 是各自 ZIP 摘要的文本文件（内容为 `<完整 SHA256>  <文件名>`），发布时四个文件逐一上传。目标 Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.105.0 。远端四附件、sidecar 与 body 自证核对：发布后执行，当前未验证。

## 相对上一正式包核对（上一版本：0.104.0）

核对基准为本地留存的 `v0.104.0` 正式 `MCP_CREO_MechDog-0.104.0-source.zip`（SHA256 `e6074a1a50ac5efcb1d02838765e3d9e69e178b78acb195d733f5f4db33aa908`，与 0.104.0 发布后远端 API digest 一致）及 `v0.104.0` 发布记录登记的原生二进制摘要。本版 `git diff v0.104.0 HEAD -- native` 为空（0 个 `native/` 文件变更），未重编原生二进制。

| 项目 | v0.104.0 | 本版 0.105.0 | 结论 / 注册影响 |
| --- | --- | --- | --- |
| `native/third_party/**` 原字节（含 `json.hpp`、`LICENSE.nlohmann-json`） | 官方 `v0.104.0` `source.zip` 内 2 个文件 | 与 `v0.104.0` `source.zip` 逐字节完全一致（2/2 比对通过） | 无变化；第三方头与许可无需迁移 |
| 回调规范化指纹（`sha256-repo-lf-v1`） | `1fb8391ed94c2c92f6843d445b580603459c1141e8e1f2ce24d9daedbbb4aa6c`（loader 依赖指纹 `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102`） | 相同（`native/` 相对 `v0.104.0` 零文件变更，源文件归一化摘要不变） | 源码级指纹未变；loader generation 键保持 `88414c13…`，已注册 loader 目录路径不变 |
| loader DLL SHA256 | `dc0112b974a16c4edab52bca5b1d19dab565a88032bd5ff54d460fbb335edc26` | `dc0112b974a16c4edab52bca5b1d19dab565a88032bd5ff54d460fbb335edc26`（沿用同一 `v0.104.0` 构建产物，未重链） | 二进制未变；无需重新注册或更换注册目录 |
| callback DLL SHA256 | `d2c40e47d3ee79ecf008d05fcdd013a57bda1e2cb978f3647244f24ba092e98c` | `d2c40e47d3ee79ecf008d05fcdd013a57bda1e2cb978f3647244f24ba092e98c`（沿用同一 `v0.104.0` 构建产物，未重链） | 二进制未变；无回调 ABI 变化 |
| worker EXE SHA256 | `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`（14,945,280 bytes） | `1d7379d5ab8a3c5ab06544dc5e1bc4a37cdd70b013d714915338e7b17ed878d5`（14,945,280 bytes，同源码二进制直接复用，未重编） | 原生执行逻辑与源码完全同 `v0.104.0`；本版新增逻辑全部位于 Python C1 编译器与工具层 |
| `protk.dat` 与注册路径 | loader generation `88414c13b74b661b0b986377d0690415022b5be00012c9d8117b6bc7b7d89102` 目录下 `protk.dat` / `loader.dll` | 相同 generation 键与文件名 | 注册格式、ABI 与相对路径均未变；沿用现有安装注册即可 |
| 实际注册影响 | — | — | 无需重新注册、无需迁移 `protk.dat`、无需因原生二进制重启 Creo；升级后重启 MCP 服务进程以加载本版 Python 代码即可 |
