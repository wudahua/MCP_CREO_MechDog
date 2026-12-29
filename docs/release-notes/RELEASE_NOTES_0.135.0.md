# MCP_CREO_MechDog 0.135.0

上一版本：0.134.0（提交 `da1c5ff9198ad5a437d57cfaf151761ec63048ec`）。本版 **0.135.0**（2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。含 C++ 原生变更，须重编 creo_worker.exe（无需重编常驻回调 DLL）。交付 `FEAT-271`。

- **Task 1.1A 在线接缝 G2**：`creo_inspect_surface_quality` 支持不传离线快照直接采集接缝两侧一/二阶导数并输出 `seam.sampled_g2`（最大绝对曲率差、带 `relative_epsilon_per_mm` 防除零保护的相对差、最差站坐标与覆盖率）（`FEAT-271`）。
- **Task 1.1B 裁剪面域 K/H 曲率、加厚风险与 Draft 拔模**：传入 `faces` 即可仅统计 `ProSurfaceUvpntVerify` 面域内样本，输出高斯曲率 K、平均曲率 H、形状分布、局部最小凹曲率半径与加厚风险分级，以及基于单位化 `pull_direction` 的逐面拔模角与倒扣统计（`FEAT-271`）。
- **原生端点探针修复**：修复 `ProSurfaceUvpntVerify` 在边界容差带返回 `PRO_UV_AMBIGUOUS` 被误判为外侧导致接缝 4 个端点站丢失的问题（改为 `1e-3 / 5e-3 / 1e-2` 递进内移探测并投影回精确端点切面，不放宽 G1/G2 判定阈值）（`FEAT-271`）。
- **路线图与基准**：补齐工业曲面路线图（原分支临时编号 `FEAT-270`，因 `v0.134.0` 占用重编号为 `FEAT-271`）、PS5 DualSense 参考几何基准（`examples/ps5_dualsense/`）与实机驱动 `tools/live_tests/test_feat271_surface_quality_live.py`（`FEAT-271`）。
- **验证边界**：实机验收在 **Creo 12.4.0.0**（`release_numeric=44`，非 Creo 10）完成（Run 4 41/41、Run 5 44/44、合并 `v0.134.0` 后复验 44/44 全通过）；Creo 10 未测。Task 1.2 及阶段 2–5 仍开放，未探针能力保持 Fail-Closed。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.135.0.md)。
