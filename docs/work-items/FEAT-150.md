# FEAT-150：提交有界内联短等待、只读预演免截图与服务版本漂移直显

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.67.0

来源与关联：关联 [DEV-125](DEV-125.md)、[FEAT-151](FEAT-151.md)。

## 改动内容

- **有界内联短等待**：新增 `src/creo_mechdog/inline_wait.py` 并接入 `src/creo_mechdog/server.py` `invoke()`，同时在 `creo_execute_plan` 与 `creo_execute_ir` 暴露可选参数 `wait_seconds`（默认 `12.0` s，上限 `25.0` s，传 `0` 立即返回；支持环境变量 `MECHDOG_INLINE_WAIT_SECONDS` 与 `config.json` `inline_wait_seconds`）。在预算内到达终态时直接返回整合 `compact` 终态回执（`inline_completed=true`，顶层透出 `saved_file_reloaded_and_verified` 与 `rollback_succeeded`）；超时未完平滑退回 `running`/`queued` + `job_id` 与 `inline_completed=false`；对离线 mock 无 `job.json` 场景零等待直出。
- **只读/`dry_run` 免预览截图**：`native/generic_run.cpp` 对 `readonly && !mutated`（非 `export`）跳过 `capture_preview`，回执 `preview.status="skipped"`、`reason="readonly_fast_path"`。
- **服务版本漂移直显**：`src/creo_mechdog/server_parts/tools_server.py` `creo_server_info()` 新增 `startup_version`、`source_version` 与 `source_changed_since_startup`。

## 验证与未测范围

- 离线：`tests/unit/test_inline_wait.py` 5/5、`tests/unit/test_t01_capability_contracts.py` 12/12 通过。
- Creo 10.0.0.0 实机（2026-12-11，release 42）：
  - `creo_execute_ir(..., wait_seconds=15.0)` 一步内联返回终态（job `71566850…` `inline_completed=true`、`status="succeeded"`、`rev 1`、`saved_file_reloaded_and_verified=true`；连续第二单 job `8ed7dc6b…` 端到端 `3,702 ms`、`inline_completed=true`、`rev 2`、`saved_file_reloaded_and_verified=true`）。
  - `readonly_round_dry_run`（job `2829bce7…`）`preview_ms = 0`、`wall_ms` 由 `7,180 ms` 降至 `2,294 ms`（`native_total_ms = 563 ms`），`revision` 保持不变。
- 未测范围：Creo 9 / Creo 12.4 实机与 WorkBuddy 黑盒验收。
