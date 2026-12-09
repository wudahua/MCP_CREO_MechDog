# MCP_CREO_MechDog 0.61.7

2026-12-09 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.5（`v0.61.6` 标签因单测快照隔离修复未发布 GitHub Release，本版承接全部内容并补齐测试隔离）。

## 修复内容

- **`mirror_plane` 与特征镜像二维反射自动翻转 `thin_side`**：`plan_mirror.py` 在 `adapt_mirrored_extrudes()` 与 `adapt_feature_mirrors()` 跨主平面镜像草图发生二维反射（`flip_u ^ flip_v`）时，自动将单侧薄壁 `thin_side` 在 `"side_one"` ↔ `"side_two"` 间互换并记录 `flipped_thin_side=true`，修复镜像薄壁静默外扩一个壁厚以及由此引发的镜像盲切切空问题。[BUG-253](../work-items/BUG-253.md)
- **放样 / 种子放样失败附带实测 Z 区间与 `>180°` 反绕弧定位**：`native/generic_verify.cpp` 在种子放样端面未到达报错中输出 `measured Z=[lo, hi] mm vs requested section Z=[min_z, max_z] mm`；`generic_bridge.py` 在放样失败时自动扫描 `loft_seed`/`seed_binding`/`loft` 截面圆弧，若存在 `>180°` 扫角则追加截面名、圆弧名、实算扫角与 `dir=-1 vs dir=1` 提示。[BUG-254](../work-items/BUG-254.md)
- **`creo_capabilities` 会话已验证能力计数修复**：修复 `capability_pages._session_verified_path()` 引用不存在的 `bridge.BUILD` 导致 `build/session_verified_ops.json` 未落盘的问题，补充 `_FAMILY_OPERATION_ALIASES` 操作→家族映射并在 `runtime_callable_summary` 暴露 `verified_in_session_ops`。[BUG-255](../work-items/BUG-255.md)
- **多操作计划校验报错统一附带 `[label='...']`**：`validation_errors.py`（`ValidationMCPServer.call_tool` 与 `operation_validation_error`）及 `schema.py` 在多操作计划校验失败时于报错行末尾追加 `[label='<label>']`，解决计划展开后 `operations[i]` 索引偏移难以定位的问题。[BUG-256](../work-items/BUG-256.md)

## 升级与适用范围

本版包含原生 C++ 改动（`native/generic_verify.cpp`），从 0.61.5 升级后需重启 MCP 服务并在首次运行时自动增量重编译 `build/creo_worker.exe`；常驻回调 loader/callback DLL 无变更，无需重新注册。公开工具数为 120。

本版在 Windows x64 / Python 3.12.10 / Creo 10.0.0.0（release 42）上通过全量单元测试、离线门禁、Creo 10 实机几何验收与 WorkBuddy 纯黑盒四项复验；Creo 9 与 Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.61.7.md)
