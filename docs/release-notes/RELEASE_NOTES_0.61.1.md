# MCP_CREO_MechDog 0.61.1

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.0。

## 原生增量编译与核心模块拆分

- 将原生执行器全部实现 `.cpp` 拆为 46 个独立编译单元（`generic.cpp` 13,017→318 行，最大单 TU `generic_sketch.cpp` 1,990 行，`native/` 无 `.cpp` 文本包含），并改造 `bridge.build_native()` 支持按 TU 依赖闭包 + PCH 增量编译；单 TU 修改重编耗时由全量 17.13 s 降至 5.42 s（约 -68%）。[DEV-118](../work-items/DEV-118.md)
- 按领域拆分核心 Python 模块，保持 facade 再导出与 120 个公开 MCP 工具契约（名称、顺序、描述与入参 schema）逐字节一致：`schema.py` 5,357→805 行（`schemas/` 16 模块）、`server.py` 5,039→414 行（`server_parts/` 工具注册表与 15 个工具域模块）、`bridge.py` 3,318→248 行（`bridge_parts/` 依赖注入边界与 `bridge_runtime` 组合根）、`operation_results.py` 2,583→149 行（`results/`）、`reconciliation.py` 2,581→94 行（`reconciliation_parts/`）、`capabilities.py` 2,174→1,001 行（`capabilities_parts/`）与 `generic_bridge.py` 3,171→2,485 行（`generic_parts/`）。[DEV-118](../work-items/DEV-118.md) · [DEV-119](../work-items/DEV-119.md)

## 稳定性修复与诊断补强

- **草图偏差拒收挂起修复**：修复 `native/generic_sketch.cpp` 在 `GEOMETRY_DEVIATION_REJECTED` 抛出后，正常路径已释放支持选择句柄但未置空、catch 分支二次调用 `ProSelectionFree` 导致 worker 永久阻塞（直至 600 s 看门狗超时）的问题，并确保已提交但被拒收的草图特征均被删除并再生。Creo 10 实机同型拒收由 600 s 挂起收敛为 28.58 s 干净失败，同标签重建 9.19 s 成功。[BUG-220](../work-items/BUG-220.md)
- **`-11` 会话拒绝连接恢复指引**：`TOOLKIT_HINTS[-11]` 与 `note_native_outcome` / `require_ready` 显式输出 `PRO_TK_COMM_ERROR` 与“需重启 Creo 会话”指引，作业回执记为 `session_refused_connection`；Creo 10 自动加载面板回调后 `resident_panel` 连续三轮 5 作业（23/23 断言、保存重载 `true`）均未再现 `-11`。[BUG-214](../work-items/BUG-214.md)
- **`creo_create_sketch` 圆弧输入保真**：新增 `to_plan_payload()` 保留被 `model_dump()` 排除的 `three_points`、`sweep_deg`、`start`/`end` 与 `fallback_to_line` 字段，使 `creo_create_sketch` 在计划二次校验中不再静默跳过退化弧告警与 `arc_direction_resolved`；Creo 10 WorkBuddy 黑盒已验证退化弧、降级、270° 方向来源与开放轮廓拒绝原文。[BUG-246](../work-items/BUG-246.md)
- **远距切除零去料诊断**：在 `cut_geometry_context.suggestions` 补充“前序切割可能已移除该区间”的提示并在 Creo 10 重复切割实机验证生效；两份历史夹具的全新副本直接远切均成功，原 8 条栅缝轮廓根因继续待反馈方复现。[BUG-217](../work-items/BUG-217.md)
- **发布门禁嵌套链接校验**：`release_integrity._LINK_PATTERN` 支持一层嵌套标签（方括号嵌套的 Markdown 链接），避免发布说明中的嵌套链接绕过断链与越界检查。[BUG-243](../work-items/BUG-243.md)

## 仓库目录与发布包瘦身

- 新增 `tools/cleanup_local_artifacts.py`（默认 `--dry-run`，硬性保护 `models/` 具名用户/业务模型）与优化进度表 [OPTIMIZATION_PLAN.md](../development/OPTIMIZATION_PLAN.md)。[DEV-117](../work-items/DEV-117.md)
- 将 127 个未被单测/门禁引用的历史实机脚本迁入 `tools/live_tests/`，通过标签 `archive/pre-workitems-cleanup-v0.61.0` 归档 12 份已关闭工作卡，删除零引用 `docs/validation_install_fix.json`，并修复原生布局门禁对生成文件 `native/constants.inc` 的误判。[DEV-120](../work-items/DEV-120.md)

## 升级与适用范围

从 0.61.0 升级后需重新编译原生执行器（本版拆分并修改 `native/` 编译单元及 `native/generic_sketch.cpp`）并重启 MCP 服务。已有 Python 客户端配置继续可用，公开工具数为 120。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0 上完成增量编译、`test_bug246_feat125_live.py` 4/4 保存重载、`resident_panel` 面板三连三轮、BUG-220 同型拒收与重建、BUG-217 重复切割诊断及 BUG-246 部分 WorkBuddy 黑盒验收。Creo 9、Creo 12.4 实机、FEAT-125 WorkBuddy 黑盒与 BUG-217 原 8 条栅缝轮廓复现仍未覆盖。[本版发布记录](../validation/RELEASE-0.61.1.md)
