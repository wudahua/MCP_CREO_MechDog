# RELEASE-0.130.1 发布记录

上一版本：0.130.0（提交 `dac8ce5a5269b041b485b972123c2512ee30917b`）。2026-12-29 PATCH，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇。纯 Python / `.gitattributes` / 文档与测试变更，无需重编 `creo_worker.exe` 与常驻回调 DLL。

## 交付摘要（PR #27 合入）

- `FEAT-264`：新增纯 Python 离线核验 `src/creo_mechdog/blind_hole_check.py`（`check_blind_hole_z`）与 8 组单测 `tests/unit/test_blind_hole_check.py`，消费单零件 `creo_probe_points` 回执校对 `+Z` 射线原点、成对交点、相对区间与世界坐标，区分 `PASS` / `BLIND_CLOSED`（含 `cap_mm`） / `PROFILE_MISMATCH` / `UNKNOWN`。
- `BUG-409`：`.gitattributes` 逐个保留 9 份既有 CRLF 种子验证报告原字节（新 JSON 仍用 LF，`8887f9c7`），并在 `tests/unit/test_stl_export_solid_gate.py` 补 `patch.object(bridge, "ROOT", tmp_path)` 隔离模拟提交写出的 `toolkit-channel.json`（`348d60d4`），修复 Windows R9 检出与测试残留误报。

GitHub Release：https://github.com/wudahua/MCP_CREO_MechDog/releases/tag/v0.130.1

- `MCP_CREO_MechDog-0.130.1-source.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.1-source.zip.sha256`。
- `MCP_CREO_MechDog-0.130.1-seed-library.zip` 的摘要见同名 sidecar `MCP_CREO_MechDog-0.130.1-seed-library.zip.sha256`。确定性种子包两次构建 SHA256 均为 `f75670378473c2bceb8e8e5d8b63faf3dc725e29a47c55d2f0696448177fad47`。

远端核对状态：发布后执行，当前未验证（发布后立即回填远端 Release ID、提交号、标签对象及四附件 SHA256）。

## 逐 ID 状态核对

| ID | 类型 | 状态 | 交付版本 | 实际 Release | 交付摘要与核验 |
| --- | --- | --- | --- | --- | --- |
| FEAT-264 | FEAT | 已完成（0.130.1 交付） | 0.130.1 | v0.130.1 | PR #27 新增 `check_blind_hole_z` 离线核验平底盲孔 `+Z` 材料区间及 8 组单测，零原生与工具面变更。 |
| BUG-409 | BUG | 已完成（0.130.1 交付） | 0.130.1 | v0.130.1 | `.gitattributes` 保留 9 份 CRLF 种子报告原字节并隔离 `test_stl_export_solid_gate.py` `bridge.ROOT`，修复 Windows R9。 |

## 验证与前版核对

- 开发基线：`main @ bee2edc06221f14087228441b880ef522f292fae`（合入 PR #27；前版 `v0.130.0` 提交 `dac8ce5a5269b041b485b972123c2512ee30917b`）。
- 实机环境：纯 Python PATCH，无 C++ 原生变更；PR #27 描述记录 Creo 10 对 0.128.10 历史回执与实验法兰五线只读核验通过。
- 离线门禁：使用 full 工具集运行 `tools/dev_check.py`，全量单测通过，无失败或错误（以最终发布提交绑定的洁净检出 `unit_report_clean.json` 为准，发布后回填精确计数值与解压目录独立全测结果）。
- 未测范围：未重编 `creo_worker.exe` 与常驻回调 DLL，未重跑 Creo 9 / Creo 12.4 验收。

| 文件 | 本机 SHA256（与 0.130.0 相同，未重编） |
| --- | --- |
| creo_blend_loader.dll | 654d956e39f115860f3dc8e159a25c27f787898373ba81c9830b1ad75e665a3e |
| creo_blend_sync.dll | f6f13573d4c21d67a6977bf41f085b9187e0dcf7cd9950cfa88aab0c413b37b7 |
| creo_worker.exe | 8d50662e2008689368326e6c9022d60355d1e78e1bf9d48b0181619229f6f1e1 |
