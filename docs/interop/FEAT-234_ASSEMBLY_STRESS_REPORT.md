# FEAT-234 24 件 MechDog 整机装配实机压测报告摘要

- **测试日期**：2026-12-24
- **版本与环境**：`MCP_CREO_MechDog v0.109.0` / Windows x64 / Python 3.12 / Creo Parametric 10.0.0.0（`release_numeric=42`）
- **实机脚本**：[`tools/live_tests/test_v0109_phase1_live.py`](../../tools/live_tests/test_v0109_phase1_live.py)（原始机器报告保留在本地忽略目录 `build/feat234_stress_summary.json`，不入库）

## 1. 装配规模与架构

- **整机组件数**：**24** 个实例（6 个独立参数化零件族：`md_chassis`×1、`md_hip`×4、`md_upper_leg`×4、`md_lower_leg`×4、`md_foot`×4、`md_servo_mod`×7）
- **编译与执行管线**：`compile_assembly_fixed`（Stage 0 全量 24 件固定位姿组装）→ `compile_assembly_mates`（Stage 1–4 分阶段配合：4 组 `concentric` + 4 组 `coincident` + 4 组 `ext/lock` = **12 项配合**）→ `final_reload` 保存校验 → 故障注入 + `checkpoint` 回滚恢复验证。
- **整机实测体积**：`419,684.46 mm³`（前后一致，零漂移）

## 2. 耗时、内存与分阶段通过率

| 指标 | 实测值 | 说明 |
| --- | --- | --- |
| 6 零件族建模耗时 | `35.365 s` | 全部 `saved_file_reloaded_and_verified=true` |
| 24 件固定位姿装配（Stage 0） | `19.569 s` | `job_id=3813199d9bb448e7b2de900fb6f8e1f5`，平均 `0.815 s/件` |
| 分阶段配合总耗时（12 项） | `86.997 s` | 平均 `7.25 s/项`（含提交、再生与结果回读） |
| 压测全流程总耗时 | `168.899 s` | 含 6 零件建构、24 件总装、12 项配合、故障注入、对账恢复与最终重载 |
| Python 峰值追踪内存 | `135.54 MB` | `tracemalloc` 峰值 |
| Creo `xtop.exe` 内存占用 | `881.27 → 904.67 MB`（`+23.40 MB`） | 24 件总装 + 12 项配合后增量温和，无内存泄漏或卡死 |

| 配合阶段 | 计划项数 | 通过项数 | 通过率 | 阶段耗时 |
| --- | ---: | ---: | ---: | ---: |
| Stage 1: `concentric` | 4 | 4 | **100%** | `28.902 s` |
| Stage 2: `coincident` | 4 | 4 | **100%** | `30.099 s` |
| Stage 4: `ext`（`lock`） | 4 | 4 | **100%** | `27.979 s` |
| **合计** | **12** | **12** | **100%** | **`86.997 s`** |

## 3. Checkpoint 回滚恢复验证与本轮修复的状态机缺陷

- **压测发现的状态机缺陷**：在常驻热 `creo_worker.exe` 守护进程模式下，若一次无效约束作业干净失败并退出 runner（`status="failed"` 且已写出 `native_result.json`），原 `reconciliation_parts/state.py` 仅检查 `native_owner.json` 记录的 worker PID 是否存活，误将仍处于空闲待命的热守护进程判为“上一 worker 未停止”，导致 `creo_reconcile_model` 的所有恢复动作（`ack_no_mutation` / `ack_failure` / `restore_baseline`）全部被锁死。
- **本轮修复**：在 `src/creo_mechdog/reconciliation_parts/state.py` 中，当 `runner` 已停止、`job.status == "failed"`（严格终态失败，不放宽 `running`/`unknown_outcome`）、`owner` 携带热守护 `session_fingerprint` 且 `native_result.json` 已落盘时，判定该次作业的原生执行已完成，允许正常执行 checkpoint 对账恢复。
- **验证结果**：12 项配合后保存 `final_reload` 检查点（`job_id=26507e704efa48cfbe54bbaa2fe68adc`）→ 注入非法组件名约束失败 → 通过 `reconcile(mode="apply", action="ack_no_mutation")` 解锁并保持 24 组件完整 → 最终 `regenerate(verify_mode="final_reload")` 通过（`job_id=4d7f5ffdc1214422a94983f7e47ea6f6`，`saved_file_reloaded_and_verified=true`）。
