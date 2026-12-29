# MCP_CREO_MechDog 0.130.1 版本说明

上一版本：0.130.0。2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇。纯 Python / `.gitattributes` / 文档与测试变更，无需重编 `creo_worker.exe` 或常驻回调 DLL。

## 交付内容（PR #27 合入：`FEAT-264`、`BUG-409`）

- **`FEAT-264`（P1）离线平底盲孔 `+Z` 轴向材料区间核验**：新增纯 Python 函数 `creo_mechdog.blind_hole_check.check_blind_hole_z`，消费已有单零件 `creo_probe_points` 回执，按调用方独立提供的 `model_id`、`revision`、`xy_mm`、`base_z_mm`、`top_z_mm`、`depth_mm`、`tolerance_mm` 校对 `+Z` 射线原点、成对交点、相对区间与世界坐标：
  - 符合预期返回 `PASS / PROFILE_MATCH`；
  - 孔口被顶面封闭返回 `FAIL / BLIND_CLOSED` 并给出 `cap_mm` 封层厚度；
  - 其他深度/底面/空腔不符返回 `FAIL / PROFILE_MISMATCH`；
  - 版本不符、非唯一射线、边界点、奇数未配对交点或测量失败返回 `UNKNOWN`。
  - 新增 8 组单测 `tests/unit/test_blind_hole_check.py`；零工具面、零作业状态、零原生与 CrossCAD-IR 契约变更。
- **`BUG-409`（P2）Windows R9 检出干净性修复**：
  - `.gitattributes` 逐个为 9 份既有 CRLF 种子验证报告标注 `-text !eol` 保留原始字节（新 JSON 仍用 LF），消除 Windows 检出后的 R9 误报（提交 `8887f9c7`）；
  - `tests/unit/test_stl_export_solid_gate.py` 补 `patch.object(bridge, "ROOT", tmp_path)` 并断言占位文件落在临时目录（提交 `348d60d4`），修复 `0.130.0` `BUG-407` 模拟提交向仓库根目录泄漏 `toolkit-channel.json` 导致的 CI R9 失败。

## 实机与边界说明

- `FEAT-264` 仅覆盖单零件、已知顶底面的平底盲孔单条 `+Z` 材料路径；未覆盖斜孔、复杂底面、整孔轮廓或自动特征识别。
- 本版无 C++ 原生变更，未重编 `creo_worker.exe` 与常驻回调 DLL，未重跑 Creo 9 / Creo 12.4 验收。
