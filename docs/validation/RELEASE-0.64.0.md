# 发布记录 v0.64.0

2026-12-10 MINOR，公开工具 123，内置种子 12 枚。上一版本：0.63.0（`v0.63.0`，提交 `8629d1f8171125b094281baffd289ffeea88cb8d`）。

## 验收范围

基于 `codex/guard-ir-recipes-refactor` 合入 `main` 后的工作树（发布提交见 `v0.64.0` 标签）。Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）。本版交付三项重构条目：[FEAT-139](../work-items/FEAT-139.md)（C++ 执行入口状态守卫）、[FEAT-140](../work-items/FEAT-140.md)（独立批量 JSON IR 工具 `creo_execute_ir` 与 C++ `ProGeomitem` 语义解析器 `semantic_ref`）与 [DEV-124](../work-items/DEV-124.md)（复杂自由曲面工艺配方懒加载 `creo_get_recipe` 与默认 System Prompt 精简）。Creo 9 / Creo 12.4 实机与 GUI 手动草绘态交互不在本轮已测范围。

## 验证

在冻结源码后运行 `tools/dev_check.py --skip-unit`、`tools/check_backlog_counts.py`、`tools/check_release_records.py --version 0.64.0` 与全量单元测试 `tools/test_unit.py --report <本轮报告路径>`（作为 `--unit-report` 传入 `tools/package.py` 校验通过）。

| 项目 | 结果 |
| --- | --- |
| Lint / 未格式化 | 0 / 0（841 Python + 103 C++ 文件） |
| 离线验收（`test_update_check` / `test_model_reconciliation` / `test_mcp`） | 3 / 3 PASS（公开工具 123） |
| 台账与发布记录门禁 | `consistent: true`（407 唯一 ID，0 问题） |
| 全量单元测试（`tools/test_unit.py`） | 全量单测通过（含本版新增 23 项单测） |

Creo 10 实机验收（Creo 10.0.0.0 release 42）：

- **非法 IR 零副作用拦截**：缺 `units` 的 IR 被 `creo_execute_ir` 离线直接拒绝（`IR_INVALID_UNITS`，`native_called=false`）。
- **批量 IR + C++ `semantic_ref` 无 ID 语义选边倒圆 + 保存重载**：model `ir_live_202751`（job `cd10752ea4e04d69a796fa5e310da0b4`），80×50×20 mm 长方体 + R3 顶边圆角仅使用 `bbox_mm` + `length_mm=80` + `adjacent_normals=[[0,0,1],[0,1,0]]`，C++ 解析 `status="RESOLVED"` 命中 `id=61`；重载实测体积 `79845.486201 mm³`（理论 `79845.4867 mm³`，误差 `0.000476 mm³`），`saved_file_reloaded_and_verified=true`，`guard.lock_acquired=true`、`creo_mode_name="part"`。
- **语义选边歧义拒绝 `AMBIGUOUS` + 回滚**：job `148c9299e52e456ea712a709545e9b78` 仅传 `length_mm=80` 命中 5 边，C++ 拒绝并报 `AMBIGUOUS`，`rollback_succeeded=true`，模型维持 `ready` / `rev 1`。
- **C++ 原生互斥锁 `ERR_EXECUTION_LOCKED` 前置拦截**：外部进程预占 `Local\MCP_CREO_MechDog_Exec_64f6fb22979e3477`，job `2639bea8d2704400818e97905570b2d8` 返回 `ERR_EXECUTION_LOCKED`、`guard.pre_flight_rejection=true`、`guard.mutation_started=false`、`model_unchanged=true`，释放后模型仍为 `ready` / `rev 1`。
- **工艺配方懒加载**：`creo_get_recipe()` 返回 5 份配方索引，按需拉取 `boundary_blend` 返回 3186 字符正文。

未测范围：Creo GUI 手动停留在草绘模式（`PRO_MODE_SKETCHER`）触发 `ERR_SKETCH_ACTIVE` 的交互实机复核；Creo 9 与 Creo 12.4 实机；WorkBuddy 黑盒验收。

## 逐 ID 状态核对

[主台账](../BACKLOG.md) · [开发入口](../DEVELOPMENT.md) · [版本说明](../release-notes/RELEASE_NOTES_0.64.0.md)

| ID | 技术状态 | 交付版本 | 实际 Release | 卡首页 | 主台账 | 差异说明 |
| --- | --- | --- | --- | --- | --- | --- |
| [FEAT-139](../work-items/FEAT-139.md) | 已有修复但待验收 | 0.64.0 | v0.64.0 | 已有修复但待验收 | 已有修复但待验收 | 互斥锁前置拦截与单测已过 Creo 10 实机；GUI 手动草绘态与 Creo 9/12.4 待验。 |
| [FEAT-140](../work-items/FEAT-140.md) | 已有修复但待验收 | 0.64.0 | v0.64.0 | 已有修复但待验收 | 已有修复但待验收 | 批量 IR 与 `semantic_ref` 已过 Creo 10 实机（`RESOLVED` 重载 + `AMBIGUOUS` 回滚）；Creo 9/12.4 与 WorkBuddy 待验。 |
| [DEV-124](../work-items/DEV-124.md) | 已有修复但待验收 | 0.64.0 | v0.64.0 | 已有修复但待验收 | 已有修复但待验收 | 配方懒加载与精简 System Prompt 已过离线门禁与实机拉取；WorkBuddy 上下文实测待验。 |

## 附件

- `MCP_CREO_MechDog-0.64.0-source.zip`
- `MCP_CREO_MechDog-0.64.0-source.zip.sha256`
- `MCP_CREO_MechDog-0.64.0-seed-library.zip`
- `MCP_CREO_MechDog-0.64.0-seed-library.zip.sha256`

种子包 SHA256 为 `645962590f3645fa61f27f005de1b890ad922faa2447aa19c573640df5cc30d2`，12 枚种子共 30 个文件，两次独立构包一致。源码包与种子包的摘要分别位于同名 sidecar。发布后核对：四附件已于 2026-12-10 从 Release 页逐个下载复核，`tools/check_release_assets.py --tag v0.64.0` 退出码 0，两个 sidecar 与 ZIP 摘要一致。[GitHub Release](https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.64.0)

## 相对上一正式包核对（上一版本：0.63.0）

上一正式源码包已按 v0.63.0 发布后核对记录验证。两版之间第三方头与许可及常驻回调 DLL 无变更；原生 C++ 新增 `operation_guard.cpp` 与 `semantic_geom_resolver.cpp`，重编译后的 `creo_worker.exe` 哈希更新如下。

| 项目 | 本机核对值 | 对 0.63.0 用户的影响 |
| --- | --- | --- |
| 第三方头与许可 | `json.hpp` 与 `LICENSE.nlohmann-json` 相对 `v0.63.0` 无变更 | 原文件随包分发 |
| loader DLL | `d24cfbac7442efd7cd02c8b3980703d6be34c282d7b1161cb587dba0a23f2b59` | 与上一版一致，直接复用 |
| callback DLL | `89ac5e9909fe9af137cc3f05e2a498b89d18a23f6131d36a7ea60bde621659f3` | 与上一版一致，直接复用 |
| worker EXE | `54d3d49bd01f4209d64bad4169f8e870dbc85438e6a6e7122c3233e8094268ee` | 因守卫与语义解析原生改动更新，升级后自动增量重编 |
| `protk.dat` 与注册路径 | 与上一版一致 | 升级重启 MCP 服务即可，沿用现有原生注册 |
