# MCP_CREO_MechDog 0.112.0 版本说明

发布日期：2026-12-25 · 版本类型：MINOR · 上一版本：`0.111.0`

## 本版亮点（Phase 4 架构治理与台账收官）

1. **受控长任务安全取消与通道中断恢复状态机（`FEAT-021`）**：`creo_cancel_job` 新增 `auto_recover` 与 `reason` 参数，取消运行中任务时同步终止活跃热守护 `creo_worker.exe daemon` 并清理 `build/worker_daemon.json`，通过非阻塞 `toolkit.lock` 探测输出 `channel_recovery` 恢复回执；对全新未保存模型（`revision==0`）支持安全回收（`abandon_new`），对已有模型写活动坚持 Fail-Closed（保留 `unknown_outcome`）。Creo 10 实机中途取消无僵尸进程且下一次建模一次通过（`V=24000.0 mm³`）。
2. **D19 `creo-ir/1.0` 旧路由正式退场（`FEAT-236`）**：`v0.104.0` 完整发版周期已过且 `crosscad-ir/1.0` / `crosscad-ir/1.1` 已覆盖核心 32/36 节点与几何锚点，正式移除 `creo_execute_ir` 的 `creo-ir/1.0` 执行路由并改为离线 Fail-Closed 拒收（`IR_SCHEMA_VERSION_REMOVED`），指引迁移至统一 MechDog Exchange Profile；黑盒 `s04`/`s30` 同步迁移至 `crosscad-ir/1.0`。
3. **原生 `PRO_E_HELICAL_SWEEP` 评估结项（`FEAT-181`）**：核查 Creo 10.0.0.0 与 Creo 13.4.0.0 SDK 头文件确认无 `ProHelicalSweep.h`、无特征类型宏与枚举定义（仅 `ProElemId.h:3973-3986` 13 个无文档整数宏），正式结项维持已实机验证的 `helical_sweep` 路线。
4. **草图外环合并非流形守卫硬化**：修复 `contour_union.py` 对单点外切圆的退化放行，Creo 10 全量 **56/56** 公开 MCP 黑盒场景通过。

## 升级提示

- 本版本无 C++ 原生变更，升级后无需重编 `creo_worker.exe`，直接更新 Python 源码并重启 MCP 服务即可。
- 完整验收记录见 [RELEASE-0.112.0.md](../validation/RELEASE-0.112.0.md)；全量单元测试通过，Creo 10 实机专项与 56 场景全量黑盒通过。
