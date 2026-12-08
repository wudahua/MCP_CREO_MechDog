# MCP_CREO_MechDog 0.61.2

2026-12-08 PATCH，公开工具 120，内置种子 12 枚。上一版本：0.61.1。

## 跨进程会话已验证族统计修复（MCP-9）

- 修复 `creo_capabilities` 的 `verified_in_session_count` / `verified_in_session_families` 在分离 runner 子进程下恒为 0 的问题：在 `capability_pages.py` 新增原子持久化文件 `build/session_verified_ops.json`，由 `generic_bridge.py` 与 `bridge_parts/job_submit.py` 在作业成功时以 `persist=True` 记录带时间戳的操作名，MCP 服务主进程读取时按服务启动时间 `_SESSION_STARTED_AT` 过滤旧会话历史记录，并对损坏或缺失的状态文件保持容错。[BUG-246](../work-items/BUG-246.md)
- 修复 `capability_pages._compact()` 在剥离了 `operations` 字段的精简字典上匹配能力族的问题，改为对照原始 `families[name]["operations"]` 匹配，使非同名能力族（如 `sheetmetal` 匹配 `sheetmetal_flange`）也能正确计入本会话已验证族。[BUG-246](../work-items/BUG-246.md)

## 升级与适用范围

本版仅修改 Python 层（无原生 C++ 改动），从 0.61.1 升级无需重新编译原生执行器，更新源码并重启 MCP 服务即可生效。公开工具数为 120。

本版在 Windows x64 / Python 3.12.10 上通过全量单元测试与离线门禁验证；WorkBuddy 实机黑盒复验及 Creo 9 / Creo 12.4 实机仍按工作卡跟踪。[本版发布记录](../validation/RELEASE-0.61.2.md)
