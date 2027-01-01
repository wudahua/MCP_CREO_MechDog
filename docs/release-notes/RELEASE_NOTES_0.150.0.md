# MCP_CREO_MechDog 0.150.0

上一版本：0.149.0（提交 `51700d33b592d870f0afa117162a6180dc9862a9`）。本版 **0.150.0**（2027-01-01 MINOR，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，从 0.149.0 升级无需重编 creo_worker.exe 或回调 DLL。交付 `FEAT-290`、`FEAT-291`。

- 在 creo_inspect_stl 中设置 recognize_geometry=true 并确认 length_unit，可对最多 50000 面的完整单壳 STL 识别端面、圆柱、截锥及孔阵列候选。默认读取与分页保持原样。
- 离线 Python 函数 build_stl_disc_plan 使用可信回执及独立记录的 STL SHA-256，生成新零件的原生孔与轴阵列计划。仅支持底面中心位于原点、轴向为 +Z 的规则圆盘，默认 dry_run=true。
- PR #42 和 #43 提供 Creo 10 合成件保存重载记录。本次集成复核 38 项离线测试，未复跑实机，未验证噪声扫描件、任意配准及其他 Creo 版本。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.150.0.md)。
