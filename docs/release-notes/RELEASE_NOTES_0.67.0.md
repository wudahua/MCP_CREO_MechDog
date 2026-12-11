# MCP_CREO_MechDog 0.67.0 版本说明

2026-12-11 MINOR · 公开工具 **125** · 内置种子 **12** 枚 · 上一版本：0.66.0。

本版同时交付**建模全链路提速（热连接 Worker + 内联短等待 + 只读免截图 + 真机测速门禁）**与 **2026-12-11 娃娃机 16 零件/49 实例装配实测反馈修复（孔特征同计划 `feature_face`/`point_on_face` 定位、端点选择器 `nearest_candidates`、圆角/倒角体积量级断言与回调排查清单）**。

## 一、建模提速与真机测速门禁

- **常驻热连接 Worker Daemon（[FEAT-151](../work-items/FEAT-151.md)）**：
  - 新增 `creo_worker.exe daemon` 模式（`native/worker_daemon.h/.cpp`、`src/creo_mechdog/worker_daemon.py`），通过本机命名管道复用单次 `ProEngineerConnect` 会话，将单单连接握手耗时从 **~4.70 s 降至 0 ms**。
  - 三道安全护栏：每单入口 `reset_generic_job_state()` 全量复位跨单全局状态；默认连续 90 s 无新作业自动 `ProEngineerDisconnect` 优雅退出；二进制变更或管道异常时 100% 无感降级回原单次冷启动模式。
  - 收敛默认 `instructions` 与 `ir_and_semantic_refs.md` 配方，明确多特征同单首选 `creo_execute_plan` / `creo_execute_ir`。
- **提交有界内联短等待、只读免截图与版本漂移直显（[FEAT-150](../work-items/FEAT-150.md)）**：
  - 新增 `src/creo_mechdog/inline_wait.py` 并接入 `server.invoke()`（`creo_execute_plan`/`creo_execute_ir` 支持显式 `wait_seconds`，默认 12 s、上限 25 s、传 0 立即返回），12 s 内完成直接一步返回终态回执（`inline_completed=true`，顶层透出 `saved_file_reloaded_and_verified` 与 `rollback_succeeded`），省去 90% 的 `creo_get_job` 轮询轮次；超时平滑退回 `running` + `job_id`。
  - 对只读/`dry_run` 作业跳过无用的 `display_preview` 光栅截图（`preview_ms=0`）；`creo_server_info` 新增 `startup_version`、`source_version` 与 `source_changed_since_startup`。
- **真机几何回归与分阶段毫秒测速门禁（[DEV-125](../work-items/DEV-125.md)）**：
  - 新增 `tools/mcp_gate.py`（`--offline` 零副作用准入 + `--live --confirm-session-usable` 实机 4 组试片回归与毫秒级阶段计时）及原生 `timings_ms` 埋点。

## 二、孔定位与选择器防错配增强

- **孔特征支持同计划前序特征面与点位定位（[FEAT-152](../work-items/FEAT-152.md)）**：
  - `native/generic_refs.cpp` 新增 `{kind: "feature_face", feature, face}` 与 `{kind: "point_on_face", point_mm, normal?}` 平面引用。
  - `hole.placement` 使用 `point_on_face` 时可省略 `reference1`/`reference2`，原生自动选取正交系统基准面并由 `point_mm` 计算偏移，彻底打通“挤出 + 打孔”同计划一次提交。
- **端点选择器空匹配返回最近候选与圆角/倒角体积量级断言（[FEAT-153](../work-items/FEAT-153.md)）**：
  - `geometry_selector(target="edge", endpoints_mm=...)` 0 匹配时返回 top 3 `nearest_candidates`（含 ID、端点、长度与距离）并写入错误消息。
  - `RoundOp`/`ChamferOp` 与 `creo_round` 新增 `expected_material_delta_mm3: {"min", "max"}` 区间断言，越界时原子回滚，拦截“符号正确但选错棱组”的静默错配。
- **孔引用槽位报错与回调排查清单（[BUG-275](../work-items/BUG-275.md)）**：
  - `HoleOp` 离线与原生报错均明确指明槽位（`hole.placement`/`reference1`/`reference2`）与 `accepted_forms`，`creo_capabilities(references).by_tool.creo_hole` 补充正反例；`direct_blend_callback` 新增 `callback_readiness_reason` 与三行 `manual_setup_checklist`。

## 三、验收摘要与未测范围

- **Creo 10.0.0.0（release 42）实机验收**：
  - `tools/mcp_gate.py --live` 4/4 全过，热连接 `connect_ms` 由 `4,698 ms` 降至 `0 ms`，连续建模单耗时由 `7,493 ms` 降至 `2,852 ms`（2.63x），只读 `dry_run` 由 `7,180 ms` 降至 `2,294 ms`（3.13x）；跨单「成功 → 失败回滚 → 再成功」状态零串扰。
  - 同计划 `sketch + extrude + hole(feature_face) + hole(point_on_face)` 一次成功（`28,159.1151 mm³` 解析逐位一致、`inline_completed=true`、重载 `true`）；端点失配 `nearest_candidates` 与 `expected_material_delta_mm3` 越界回滚/命中通过均实机验证。
- **离线门禁**：全量单元测试（5,357 项通过，14 项跳过，0 失败）、风格基线（0 lint / 0 unformatted）、离线 MCP/更新/对账验收、台账与文档链接门禁全通过。
- **未测范围**：Creo 9 / Creo 12.4 实机、90 s 自然空闲定时退出观测与 WorkBuddy 黑盒复测。详情见 [发布记录 v0.67.0](../validation/RELEASE-0.67.0.md)。

## 四、升级提示

本版新增 `native/worker_daemon.cpp` 并更新了 `native/generic_run.cpp`、`native/worker.cpp`、`native/generic_refs.cpp`、`native/generic_hole.cpp`、`native/geometry_selectors.cpp`、`native/generic_dispatch.cpp`，升级后需运行 `python bridge.py build` 重新编译 `creo_worker.exe` 并重启 MCP 服务；常驻回调与 loader DLL 无变更，无需重新注册。
