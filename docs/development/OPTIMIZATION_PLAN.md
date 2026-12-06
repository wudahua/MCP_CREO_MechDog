# MCP_CREO_MechDog 后续优化计划与进度追踪表

> **基线版本**：`v0.61.0`（`main` @ `512b2926`，2026-12-06）  
> **使用方式**：每完成一项，将 `[ ]` 改为 `[x]` 并在底部「进度日志」记录日期与对应 commit / 证据。涉及代码或门禁元数据的阶段合入 `main` 时，按 [RELEASING.md](RELEASING.md) 走发版或文档直通流程。

---

## 总览进度

| 阶段 | 主题 | 进度 | 风险等级 | 预计收益 | 当前状态 |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **Phase 1** | 仓库与本地环境快清理 | 4 / 4 | 低 | 回收碎片 & 本地空间、清除遗留分支、建安全清理工具 | **已完成（开发分支）** |
| **Phase 2** | 目录结构与发布包再瘦身 | 0 / 3 | 中低 | `tools/` 清爽化、`docs/` & 源码包进一步瘦身 | 待开始 |
| **Phase 3** | 核心超长文件拆分与编译提速 | 0 / 4 | 中 | 降低 AI/人工上下文负担、加速 C++ 增量编译 | 待开始 |
| **Phase 4** | 高优 P1 稳定性修复与补测 | 0 / 4 | 中 | 解决会话 `-11` / 草图挂起 / 切除误报等核心痛点 | 待开始 |

---

## Phase 1：仓库与本地环境快清理（已完成）

- [x] **T1.1 处置遗留分支 `codex/bug-243-nested-link-gate`**
  - **执行结果**：已将 `d72e49b7`（`BUG-243: check nested link labels in the release record gate`）cherry-pick 至 `codex/dev-117-phase1-cleanup`（`df08afff`），`test_release_records.py` 44/44 通过，并删除本地旧分支 `codex/bug-243-nested-link-gate`（远端旧分支待合入 `main` 后按需删除）。

- [x] **T1.2 清理 `.git` 碎片与垃圾对象**
  - **执行结果**：执行 `git gc --prune=now`，松散对象 2,393 个（23.64 MiB）与 1 个异常临时对象（48.95 KiB）全部回收，pack 对象从 55.91 MiB 压缩至 **25.74 MiB**（`count: 0`、`packs: 1`、`garbage: 0`）。

- [x] **T1.3 清理 `build/` 历史临时测试产物**
  - **执行结果**：通过 `tools/cleanup_local_artifacts.py --clean-build --apply` 安全移除 13 项历史测试目录/临时报告与已上传的 `release-0.61.0/`（释放 **15.99 MB**），运行时必需的 `creo_worker.exe`、`creo_blend_*.dll`、`constants.json`、`source.sha256`、`unit_test_*.json`、`worker.obj` 全部保留完好。

- [x] **T1.4 盘点 `models/`（1.09 GB）并新增安全清理脚本**
  - **执行结果**：新增 `tools/cleanup_local_artifacts.py` 与 `tests/unit/test_cleanup_local_artifacts.py`（默认 `--dry-run`，硬性保护 `protected_named` 用户/业务模型）。盘点结果：总计 1,462 目录（1,093.22 MB），其中 **900 个具名模型（847.31 MB，含 `frigate`、`txt_monitor_stand_asm`、`hexapod_final_asm` 等）受保护绝不删除**，**562 个自动化/匿名测试模型（245.91 MB）** 可随时执行 `.venv\Scripts\python.exe tools\cleanup_local_artifacts.py --clean-models --apply` 一键安全清理。

---

## Phase 2：目录结构与发布包再瘦身

- [ ] **T2.1 整理 `tools/` 下 195 个 `test_*.py` 实机脚本**
  - **现状**：`tools/` 根目录有 241 个 `.py`（其中 195 个为 `test_*.py`），在 `0.61.0` 源码包中占 4.10 MB（超过 `src/` 的 2.81 MB）。
  - **动作**：将历史实机脚本归拢到 `tools/live_tests/`（或按版本归档早期一次性脚本），让 `tools/` 根目录只保留构建、检查、打包与发版工具。
  - **验收**：所有文档/脚本引用同步更新，`dev_check.py` 与 `check_doc_links.py` 零报错。

- [ ] **T2.2 归档 `0.60.0` 之前已完结的 `docs/work-items/`**
  - **现状**：`docs/work-items/` 共 353 个文件 / 2.55 MB，占整个 `docs/` 体积的 74%。
  - **动作**：沿用 [DEV-116](../work-items/DEV-116.md) 的 Git tag 归档方案，将早于 `0.60.0` 且已关闭的历史工作卡迁出主干，仅保留当前活跃与 `0.60.x+` 工作卡。
  - **验收**：`check_backlog_counts.py`、`check_doc_links.py`、`check_release_records.py` 全部通过。

- [ ] **T2.3 清理无引用旧 `docs/validation_*.json`**
  - **现状**：`docs/validation_install_fix.json` 已零引用；另有 9 个 `0.2.x` 时期的 `validation_*.json` 仅被旧摘要脚本或 `server.py` 部分引用。
  - **动作**：删除零引用的 `validation_install_fix.json`，核查其余 9 个文件是否可并入历史归档并同步清理冗余引用。
  - **验收**：全量单元测试与文档链接检查通过。

---

## Phase 3：核心超长文件拆分与编译提速（工程提效）

- [ ] **T3.1 拆分 `native/generic.cpp`（13,017 行）与 `native/advanced.cpp`（4,121 行）并支持增量编译**
  - **现状**：当前单编译单元编出 50.5 MB `build/worker.obj`，改一行 C++ 需全量重编。
  - **动作**：按建模域（草图 / 实体特征 / 钣金 / 曲面 / 装配 / 查询）拆为独立 `.cpp` 翻译单元，改造 `tools/build_native.py` 支持按文件增量编译。
  - **验收**：全量与增量编译均通过，单测 + 核心实机回归（含 `test_bug246_feat125_live.py`）全过，单文件改动的重编耗时显著下降。

- [ ] **T3.2 拆分 `src/creo_mechdog/schema.py`（4,851 行）**
  - **现状**：所有操作的参数 Schema 集中在单文件，修改和阅读成本高。
  - **动作**：按工具域拆为 `src/creo_mechdog/schemas/` 子包，`schema.py` 保留聚合导出以保证外部导入 100% 兼容。
  - **验收**：全量单元测试（5,145+ 用例）通过，无循环导入。

- [ ] **T3.3 拆分 `src/creo_mechdog/server.py`（4,602 行）**
  - **现状**：MCP 工具声明、参数转发、回执组装高度耦合在单文件。
  - **动作**：按领域拆分工具处理器模块，`server.py` 仅保留服务入口与注册表装配。
  - **验收**：全量单元测试 + `creo_capabilities` / MCP 工具列表快照与拆分前完全一致。

- [ ] **T3.4 评估并按需拆分其余 2,000+ 行核心模块**
  - **对象**：`generic_bridge.py`（2,994 行）、`bridge.py`（2,899 行）、`reconciliation.py`（2,427 行）、`operation_results.py`（2,323 行）、`capabilities.py`（2,121 行）。
  - **动作**：优先随业务改动顺手拆分，避免无收益的大规模纯搬家。
  - **验收**：每次拆分保持对应模块单测全绿。

---

## Phase 4：高优 P1 稳定性缺陷修复与补测（可与上面穿插）

- [ ] **T4.1 修复 [BUG-214](../work-items/BUG-214.md)：Creo 会话连接 `-11` 明确提示重启 Creo**
  - **目标**：会话拒绝连接（`-11`）时给出清晰的“需重启 Creo 会话”恢复指引，替代模糊的 `recheck_required`。

- [ ] **T4.2 修复 [BUG-220](../work-items/BUG-220.md)：多圆弧草图偏差拒收后 `sketch` 阶段挂起 175+ s**
  - **目标**：排查 `GEOMETRY_DEVIATION_REJECTED` 后的清理/返回链与非正交圆弧 `snap_endpoints` 偏移，确保拒收后秒级干净退出。

- [ ] **T4.3 修复 [BUG-217](../work-items/BUG-217.md)：远距起切 `extrude(mode="cut")` 误报 `no_material_removed`**
  - **目标**：抽特征树复现多轮廓/放样体远距切除场景，修复误判或补齐显式诊断。

- [ ] **T4.4 补齐 `v0.61.0` 未测范围验收**
  - **清单**：独立解压 `MCP_CREO_MechDog-0.61.0-source.zip` 跑全量单测；Creo 9 / Creo 12.4 实机回归；WorkBuddy 黑盒验收 [BUG-246](../work-items/BUG-246.md) / [FEAT-125](../work-items/FEAT-125.md)。

---

## 进度日志

| 日期 | 任务编号 | 变更摘要 | 关联 Commit / 证据 | 状态 |
| :--- | :---: | :--- | :--- | :---: |
| 2026-12-06 | 初始化 | 基于 `v0.61.0` 全仓体检生成优化计划表 | `main` @ `512b2926` | 已建档 |
| 2026-12-06 | T1.1 | cherry-pick `BUG-243`（嵌套链接门禁）并清理本地旧分支 | `df08afff`（`test_release_records` 44/44） | 已完成 |
| 2026-12-06 | T1.2 | `git gc --prune=now` 回收 2,393 松散对象 + 1 垃圾对象，`.git` 对象压至 25.74 MiB | 本地验证 `count: 0, garbage: 0` | 已完成 |
| 2026-12-06 | T1.3–T1.4 | 新增 `tools/cleanup_local_artifacts.py` + 单测，清理 `build/` 13 项（15.99 MB），盘点 `models/` 保护 900 具名模型 | `DEV-117`（`codex/dev-117-phase1-cleanup`） | 已完成 |
