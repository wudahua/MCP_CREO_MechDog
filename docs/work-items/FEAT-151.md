# FEAT-151：带空闲休眠与无感降级的常驻热连接 Worker（daemon）与批量同单收敛

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.67.0

来源与关联：关联 [FEAT-139](FEAT-139.md)、[FEAT-140](FEAT-140.md)、[DEV-125](DEV-125.md)、[FEAT-150](FEAT-150.md)。

## 改动内容

- **C++ 常驻热连接模式**：新增 `native/worker_daemon.h` / `native/worker_daemon.cpp`，在 `native/worker.cpp` 注册 `daemon <pipe_name> <idle_seconds> <state_file>` 子命令，并在 `native/generic_run.cpp` 实现 `reset_generic_job_state()` 全量跨单状态清零与 `run_generic_with_session(job, shared_process)` 连接复用（跳过每次 4.70 s `ProEngineerConnect`；默认连续 90 s 无作业自动 `ProEngineerDisconnect` 退出）。
- **Python 热连接客户端与无感降级**：新增 `src/creo_mechdog/worker_daemon.py` 并接入 `src/creo_mechdog/generic_bridge.py` `_run_worker_with_watchdog()`，支持二进制 SHA256 变更自动重启旧 daemon、排除 `drawing`/`reconciliation`，任意异常或通信断开均 100% 无感回退至单次 `creo_worker.exe generic` 冷启动；登记 `native_build.py` `NATIVE_TUS` 与 `server.py` `_SOURCE_NAMES`。
- **批量同单指引收敛**：精简更新 `server.py` `instructions`（<= 950 字符）与 `src/creo_mechdog/recipes/ir_and_semantic_refs.md`，明确多特征同单首选 `creo_execute_plan`（声明式实体/曲面可用 `creo_execute_ir`），结合 `edge_filter(merge_same_circle=true)` / `semantic_ref`、内联短等待与放样前 `creo_capabilities` 检查减少拆单返工。

## 验证与未测范围

- 离线：`tests/unit/test_worker_daemon.py` 5/5、`tests/unit/test_recipe_loader.py` 5/5 通过。
- Creo 10.0.0.0 实机（2026-12-11，release 42）：
  - `tools/mcp_gate.py --live --confirm-session-usable` 4/4 通过，`connect_ms` 由 `4,698 ms` 降至 `0 ms`（`warm_hits=4/4`）；热连接命中后 `readonly_round_dry_run` `7,180→2,294 ms`（3.13x）、`ir_box_semantic_ref_fillet` `8,637→3,912 ms`（2.21x）、`consecutive_semantic_ref_fillet` `7,493→2,852 ms`（2.63x，`native_total_ms=1,188 ms`）。
  - 同一热连接 daemon 上连续执行「建体成功（`71566850…`）→ 歧义 `semantic_ref` 失败回滚（`153aa786…`，`rollback_succeeded=true`）→ 再倒圆成功（`8ed7dc6b…`，`rev 2`，`3,702 ms`，`saved_file_reloaded_and_verified=true`）」状态零串扰，随后 `shutdown_daemon()` 优雅退出返回 `true`。
- 未测范围：90 s 自然空闲自动休眠定时实机观测、Creo 9 / Creo 12.4 实机与 WorkBuddy 黑盒验收。
