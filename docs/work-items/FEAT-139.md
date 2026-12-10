# FEAT-139：C++ 执行入口状态守卫与防崩溃（互斥锁 / 草绘拦截 / 活跃模型检查）

分类：**已有修复但待验收** · 优先级：P1 · 目标版本：0.64.0

## 背景与目标

参考 `OperationGuard.cs` 的前置拒绝（Pre-flight Rejection）与已发起修改后失败（Mutation Started）分离机制，在 PTC Creo Pro/TOOLKIT 原生执行器 `creo_worker.exe` 入口增加进程级互斥执行锁、草绘挂起态拦截与活跃模型/句柄校验，返回结构化错误码，防止残留 worker 并发踩踏或草绘态强行建模导致崩溃。

## 改动内容

- 新增 `native/operation_guard.h` / `native/operation_guard.cpp`：
  - `NativeExecutionMutex`：Win32 Named Mutex（按会话/构建目录 FNV-1a 隔离命名，支持接管 `WAIT_ABANDONED` 遗留锁），抢占失败返回 `ERR_EXECUTION_LOCKED`。
  - `check_sketcher_not_active`：调用官方 SDK `ProModeCurrentGet`（`ProMode.h`）检测 `PRO_MODE_SKETCHER`，拦截并返回 `ERR_SKETCH_ACTIVE`。
  - `check_active_model_guard` / `check_target_model_handle`：校验活跃模型与目标句柄类型（`ERR_NO_ACTIVE_MODEL` / `ERR_WRONG_MODEL_TYPE` / `ERR_MODEL_HANDLE_INVALID`）。
- 接入 `native/generic_run.cpp`、`native/drawing.cpp`、`native/worker.cpp` 与 Python 侧 `results/errors.py`、`results/annotations.py`、`generic_bridge.py`：前置拒绝自动标注 `model_unchanged=true`，保持健康模型为 `ready` 且不递增 `revision`。

## 验证与剩余范围

- 离线：`tests/unit/test_operation_guard.py` 4/4 通过。
- Creo 10 实机（2026-12-10，release 42）：正常建模回执 `guard.lock_acquired=true`、`creo_mode_name="part"`（job `cd10752e…`）；外部进程预占互斥锁触发 `ERR_EXECUTION_LOCKED`、`pre_flight_rejection=true`、`model_unchanged=true` 且模型保持 `ready` / `rev 1`（job `2639bea8…`）。
- 剩余范围：Creo GUI 手动停留在草绘模式触发 `ERR_SKETCH_ACTIVE` 的交互实机复核，以及 Creo 9 / 12.4 实机。
